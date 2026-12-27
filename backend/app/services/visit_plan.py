"""Plan a trip to the desk from the reader's own slips, their deadlines and the opening hours of that day."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .circulation import format_vnd, late_fee, list_user_loans
from .knowledge import today
from .opening_hours import (
    _FIXED_HOLIDAY_NAMES,
    DAY_OFFSETS,
    HOURS_SOURCE,
    LIBRARY_CAMPUSES,
    WEEKDAY_HOURS,
    WEEKDAY_LABELS,
    _asked_date,
    _requested_clocks,
    _requested_weekdays,
    campus_query,
    extract_clock_matches,
    requested_campuses,
)
from .rag_service import normalize
from .replies import result, source

_BOOKS = r'(?:sach|cuon|quyen|tai lieu|giao trinh|phieu|do)'
_PICKUP = re.compile(rf'\b(?:lay|nhan)(?: (?:luon|may|cac|mot|hai|\d+|cai))* {_BOOKS}\b')
_RETURN = re.compile(rf'\btra(?: (?:luon|lai|may|cac|mot|hai|\d+|cai))* {_BOOKS}\b')
_GOING = re.compile(r'\b(?:ghe|qua|len|den|toi|tat|chay|di|ra|kip|mang gi|mang theo gi|dem gi|dem theo gi|chuan bi gi)\b')
_BRING = re.compile(r'\b(?:mang|dem|chuan bi|can)(?: (?:theo|nhung|giay to))* gi\b')
# Fees, rules and places have their own replies. "Trả ở cơ sở khác" is a rule, not a trip.
_OTHER = re.compile(r'\b(?:phat|phi|bao nhieu|tre|o dau|cho nao|co so khac|the nao|lam sao|quy dinh|ho|dum|gium|thay|nho|quen|online|thu vien so)\b')
_BRIEF = re.compile(
    r'^(?:(?:hom nay|bay gio|gio|tuan nay|hien tai|cho|xem|giup|nhac) )*(?:(?:toi|minh|em|e) )?(?:'
    r'(?:co )?(?:can|phai|nen) (?:lam|chu y|luu y|xu ly) (?:gi|nhung gi|viec gi)(?: (?:voi|o|cho) thu vien)?'
    r'|(?:co|con) (?:viec|chuyen|nhac nho|thong bao|luu y) (?:gi|nao)(?: (?:voi|o|tu|can lam|can xu ly))*(?: thu vien)?'
    r'|(?:tom tat|tong hop|bao cao) (?:tinh hinh|tinh trang|viec)(?: (?:muon|muon tra|sach|thu vien))*(?: cua (?:toi|minh|em))?'
    r')(?: (?:khong|ko|k|a|nhi|the|vay|nhe|hom nay))*$')
_NO_CAMPUS = 'Website chưa ghi sách nằm ở cơ sở nào, nên bạn hỏi quầy trước khi đi: (028) 35.126.169 hoặc lic@ut.edu.vn.'


def visit_request(question):
    """'brief', 'visit' (names a day or time) or 'bring' (asks what to take along), else None."""
    q = normalize(question)
    if len(question) > 160 or '"' in question or '“' in question:
        return None
    if _BRIEF.match(q):
        return 'brief'
    if not (_PICKUP.search(q) or _RETURN.search(q)) or _OTHER.search(q) or not _GOING.search(q):
        return None
    if _asked_day(question, q) or extract_clock_matches(question):
        return 'visit'
    return 'bring' if _BRING.search(q) else None


def _asked_day(question, q):
    named, _ = _asked_date(question, q)
    if named:
        return named
    offsets = {DAY_OFFSETS[word] for word in re.findall(r'\b(?:' + '|'.join(sorted(DAY_OFFSETS, key=len, reverse=True)) + r')\b', q)}
    if offsets:
        return today() + timedelta(days=max(offsets))
    weekdays = _requested_weekdays(q)
    return today() + timedelta(days=(min(weekdays) - today().weekday()) % 7) if len(weekdays) == 1 else None


def day_windows(db, day, campuses):
    """Opening hours of one day for each campus, with the library's own exceptions first, and the notices behind them."""
    rows = db.execute('SELECT * FROM schedules WHERE weekday=? AND valid_from<=? AND valid_until>=? ORDER BY branch,opens,id',
                      (day.weekday(), day.isoformat(), day.isoformat())).fetchall()
    usual = 'nghỉ phục vụ' if (day.month, day.day) in _FIXED_HOLIDAY_NAMES else WEEKDAY_HOURS[day.weekday()]
    windows, notices = {}, []
    for campus in campuses:
        own = [row for row in rows if row['branch'] == campus]
        if own:
            # The notice covering the fewest days is the exception.
            length = min(date.fromisoformat(r['valid_until']) - date.fromisoformat(r['valid_from']) for r in own)
            own = [r for r in own if date.fromisoformat(r['valid_until']) - date.fromisoformat(r['valid_from']) == length]
            notices += [source(row) for row in own]
        windows[campus] = usual if not own else 'nghỉ phục vụ' if any(r['closed'] for r in own) else '; '.join(f"{r['opens']}–{r['closes']}" for r in own)
    return windows, notices


def _open_at(window, clock):
    spans = re.findall(r'(\d{2}:\d{2})–(\d{2}:\d{2})', window)
    return any(opens <= clock < closes for opens, closes in spans) if clock else bool(spans)


def _label(day):
    word = {0: 'Hôm nay', 1: 'Ngày mai'}.get((day - today()).days)
    name = f'{WEEKDAY_LABELS[day.weekday()]} {day:%d/%m/%Y}'
    return f'{word} ({name})' if word else name


def _vn(value):
    return f'{date.fromisoformat(value[:10]):%d/%m/%Y}'


def _hours_text(windows):
    if len(set(windows.values())) == 1:
        only = next(iter(windows.values()))
        where = 'cả ba cơ sở' if len(windows) == 3 else 'cơ sở ' + ' và '.join(windows)
        return f'{where} {"mở " + only if ":" in only else only}'
    return '; '.join(f'cơ sở {campus} {"mở " + text if ":" in text else text}' for campus, text in windows.items())


def _now_clock():
    return datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M')


def _nearest_open(db, wanted, last, campuses):
    """The open day closest to the wanted one, from today up to the last day that still works."""
    days = [today() + timedelta(days=n) for n in range((last - today()).days + 1)]
    for day in sorted(days, key=lambda value: (abs((value - wanted).days), value)):
        if day != wanted and any(_open_at(w, _now_clock() if day == today() else None) for w in day_windows(db, day, campuses)[0].values()):
            return day
    return None


def visit_reply(state, question, user):
    """Answer with a verdict for the asked day, then the slips it concerns and what to bring."""
    kind = visit_request(question)
    if kind is None or not getattr(state.settings, 'circulation', False):
        return None
    if not user:
        if kind == 'bring':
            return None
        ask = 'xem việc cần làm' if kind == 'brief' else 'xem phiếu, hạn giữ sách và giờ mở cửa của ngày bạn định đến'
        return {**result(f'Bạn đăng nhập rồi hỏi lại câu này để mình {ask}. Khi đến quầy, bạn cần thẻ bạn đọc và mã phiếu.',
                         'needs_confirmation', suggestions=['Thư viện mở cửa mấy giờ?', 'Mượn sách trên website thế nào?'], mode='circulation'),
                'circulation_action': {'type': 'login_required', 'intent': 'my_loans'}}
    with state.db() as db:
        data = list_user_loans(db, user['id'], state.settings, status_filter='active', page_size=50)
        answer, loans, suggestions, sources = (
            _brief(db, data, state.settings) if kind == 'brief' else _plan(db, data, state.settings, question))
    return {**result(answer, 'answered', sources, suggestions=suggestions, mode='circulation'),
            'circulation_action': {'type': 'my_loans', 'loans': loans, 'summary': data['summary']}}


def _plan(db, data, settings, question):
    q, summary = normalize(question), data['summary']
    picking, returning = bool(_PICKUP.search(q)), bool(_RETURN.search(q))
    waiting = [loan for loan in data['items'] if loan['status'] == 'reserved'] if picking else []
    borrowed = [loan for loan in data['items'] if loan['status'] == 'checked_out'] if returning else []
    if not waiting and not borrowed:
        have = 'phiếu nào chờ nhận sách' if picking else 'cuốn nào đang mượn'
        return (f'**Bạn chưa có {have}** nên chưa cần đến quầy.', data['items'],
                ['Tôi đang mượn những sách nào?', 'Mượn sách trên website thế nào?'], [])
    day = _asked_day(question, q)
    clocks = _requested_clocks(extract_clock_matches(question))
    clock = f'{min(clocks)[0]:02d}:{min(clocks)[1]:02d}' if len(clocks) == 1 else None
    if clock and not day:
        day = today()
    branches = requested_campuses(campus_query(question))
    campuses = tuple(sorted(branches)) if branches else LIBRARY_CAMPUSES
    lines, sources = [], []
    if day and day < today():
        day = None
    if day:
        windows, notices = day_windows(db, day, campuses)
        sources = [*notices, HOURS_SOURCE]
        moment = clock or (_now_clock() if day == today() else None)
        open_then = any(_open_at(window, moment) for window in windows.values())
        deadline = min((date.fromisoformat(loan['pickup_by'][:10]) for loan in waiting if loan['pickup_by']), default=None)
        late = deadline is not None and day > deadline
        when = _label(day) + (f' lúc {clock}' if clock else '')
        if open_then and not late:
            lines.append(f'**Được. {when}, {_hours_text(windows)}.**')
        else:
            why = (f'phiếu chỉ giữ sách đến {deadline:%d/%m/%Y}' if late else
                   'thư viện đã đóng cửa' if day == today() and not clock and any(_open_at(w, None) for w in windows.values()) else _hours_text(windows))
            other = _nearest_open(db, day, deadline or day + timedelta(days=7), campuses)
            lines.append(f'**Không kịp. {when}, {why}.**' if late else f'**Chưa được. {when}, {why}.**')
            lines.append(f'Ngày gần nhất bạn đến được là **{_label(other)}**, {_hours_text(day_windows(db, other, campuses)[0])}.' if other
                         else 'Không còn ngày mở cửa nào trước hạn giữ sách. Bạn gọi quầy, hoặc hủy phiếu rồi đăng ký lại.')
        if clock and '12:00' <= clock < '13:00' and open_then:
            lines.append('Hướng dẫn của thư viện chưa ghi rõ giờ nghỉ trưa, bạn nên gọi trước.')
        lines.append('')
    for loan in waiting:
        kept = f', giữ đến hết {_vn(loan["pickup_by"])}' if loan['pickup_by'] else ''
        lines.append(f'- Nhận **{loan["book"]["title"]}**: phiếu **#{loan["id"]}**{kept}.')
    owed = summary['unpaid_fees']
    for loan in borrowed:
        late_days = max(0, ((day or today()) - date.fromisoformat(loan['due_date'][:10])).days)
        fee = late_fee(late_days, settings)
        owed += fee
        lines.append(f'- Trả **{loan["book"]["title"]}**: phiếu **#{loan["id"]}**, hạn trả {_vn(loan["due_date"])}'
                     + (f', trễ {late_days} ngày, phí tạm tính {format_vnd(fee)}.' if late_days else ', đúng hạn.'))
    bring = ['thẻ bạn đọc hoặc thẻ sinh viên', 'mã phiếu ở trên', *(['sách cần trả'] if borrowed else []),
             *([f'{format_vnd(owed)} phí trễ hạn'] if owed and borrowed else [])]
    lines += ['', f'**Mang theo:** {", ".join(bring)}.']
    if waiting:
        lines.append(_NO_CAMPUS)
    elif borrowed:
        lines.append('Bạn nên trả tại quầy nơi đã nhận sách.')
    return '\n'.join(lines), [*waiting, *borrowed], ['Hôm nay em cần làm gì?', 'Thư viện mở cửa mấy giờ?'], sources


def _brief(db, data, settings):
    """What needs the reader's attention, most urgent first."""
    now, summary, steps, ask = today(), data['summary'], [], []
    borrowed = [loan for loan in data['items'] if loan['status'] == 'checked_out']
    for loan in borrowed:
        if loan['overdue']:
            steps.append(f'**Trả ngay {loan["book"]["title"]}** (phiếu #{loan["id"]}): trễ {loan["days_overdue"]} ngày, '
                         f'phí tạm tính {format_vnd(late_fee(loan["days_overdue"], settings))}.')
    if summary['unpaid_fees']:
        steps.append(f'**Đóng {format_vnd(summary["unpaid_fees"])} phí trễ hạn** đã chốt. Chưa đóng thì chưa mượn thêm hoặc gia hạn được.')
    waiting = sorted((loan for loan in data['items'] if loan['status'] == 'reserved'), key=lambda loan: loan['pickup_by'] or '9999')
    for loan in waiting:
        kept = f' trước khi hết ngày {_vn(loan["pickup_by"])}' if loan['pickup_by'] else ''
        steps.append(f'**Nhận {loan["book"]["title"]}** (phiếu #{loan["id"]}){kept}.')
    later = []
    for loan in borrowed:
        if loan['overdue']:
            continue
        left = (date.fromisoformat(loan['due_date'][:10]) - now).days
        text = f'**{loan["book"]["title"]}** (phiếu #{loan["id"]}): hạn trả {_vn(loan["due_date"])}, còn {left} ngày'
        if left <= 3:
            steps.append(text + (', gia hạn được.' if loan['can_renew'] else '.'))
        else:
            later.append(f'- {text}.')
    windows, notices = day_windows(db, now, LIBRARY_CAMPUSES)
    if steps:
        lines = [f'**Bạn có {len(steps)} việc cần làm với thư viện:**', '', *(f'{n}. {step}' for n, step in enumerate(steps, 1))]
    else:
        lines = ['**Hôm nay bạn không có việc gì gấp với thư viện.**']
    if later:
        lines += ['', 'Chưa cần xử lý:', *later]
    lines += ['', f'Hôm nay {_hours_text(windows)}.']
    if waiting:
        ask.append('Mai em ghé lấy sách được không?')
    if borrowed:
        ask.append('Mai em ghé trả sách được không?')
    return '\n'.join(lines), data['items'], ask or ['Gợi ý giáo trình logistics'], [*notices, HOURS_SOURCE]
