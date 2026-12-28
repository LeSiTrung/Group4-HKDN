"""Opening hours, holidays and the three campuses."""

import re
import unicodedata
from contextlib import suppress
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .catalog import PENALTY_WORD, unquoted_text
from .group_rooms import GROUP_ROOM
from .knowledge import published_rows, today
from .rag_service import normalize
from .reader_id_guidance import mentioned_reader_credentials, reader_card_guidance
from .replies import is_courtesy, result, source

HOURS_INTENT = re.compile(
    r'\b(mo cua|dong cua|lich phuc vu|gio phuc vu|lich lam viec|thoi gian phuc vu|lam viec khung gio nao|opening hours|'
    r'mo tu may (?:gio|h)|mo may (?:gio|h)|may (?:gio|h) mo|'
    r'dong (?:(?:luc|vao) )?may (?:gio|h)|mo (?:den|toi) may (?:gio|h))\b'
)
HOURS_SOURCE = {
    'title': 'LIC UTH — Hướng dẫn sử dụng thư viện, trang 12',
    'url': 'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf#page=12',
    'checked_at': '2026-11-12',
}
BRANCH_DIRECTORY_SOURCE = {
    'title': 'LIC UTH — Thư viện các cơ sở',
    'url': 'https://lic.ut.edu.vn/',
    'checked_at': '2026-11-12',
}
DEFAULT_CAMPUS_ADDRESSES = {
    '1': 'B301A, lầu 3, khu B, số 2 Võ Oanh, phường Thạnh Mỹ Tây',
    '2': 'P003, khu P, số 10 đường số 12, phường An Khánh',
    '3': 'lầu 1, khu K, số 70 Tô Ký, phường Trung Mỹ Tây',
}
WEEKDAY_LABELS = ('Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ nhật')
WEEKDAY_HOURS = ('07:30–18:30',) * 5 + ('08:30–16:30', 'nghỉ phục vụ')
WEEKLY_LINES = (
    f'• Thứ Hai đến thứ Sáu: {WEEKDAY_HOURS[0]}.\n• Thứ Bảy: {WEEKDAY_HOURS[5]}.\n'
    f'• Chủ nhật và ngày Lễ, Tết: {WEEKDAY_HOURS[6]}.'
)
WEEKLY_LINE = f'Thứ Hai đến thứ Sáu {WEEKDAY_HOURS[0]} · Thứ Bảy {WEEKDAY_HOURS[5]} · Chủ nhật và ngày Lễ, Tết nghỉ phục vụ.'
LIBRARY_CAMPUSES = ('1','2','3')
DAY_OFFSETS = {
    'hom nay': 0, 'bay gio': 0, 'luc nay': 0,
    'sang nay': 0, 'trua nay': 0, 'chieu nay': 0, 'toi nay': 0,
    'mai': 1, 'ngay mai': 1, 'ngay mot': 2, 'ngay kia': 2,
}
HOURS_DAY = r'thu (?:hai|ba|tu|nam|sau|bay|[2-7])|chu nhat|t[2-7]|cn'
LIBRARY_CAMPUS_NAMES = {'1':'thanh my tay|binh thanh|vo oanh','2':'an khanh|thu duc|quan 2','3':'trung my tay|quan 12|to ky'}
CAMPUS_PLACE_NAMES = '|'.join(LIBRARY_CAMPUS_NAMES.values())
HOURS_CLOCK = (
    r'(?:(?:buoi )?(sang|trua|chieu|toi)(?: nay)? )?'
    r'(?:(?:luc|vao) )?(\d{1,2})\s*(?:h|gio)(?:\s*(\d{2})(?: phut)?)?\b'
    r'(?: (?:buoi )?(sang|trua|chieu|toi|am|pm))?\b'
)
_ACCENTED_EVENING_RE = re.compile(r'\btối\b', re.IGNORECASE)
_HOURS_CLOCK_PARSE = re.compile(
    r'\b(?:(?:buoi )?(sang|trua|chieu|eveningcue)(?: (?:nay|qua|mai|chu nhat|cn|t[2-7]|thu (?:[2-7]|hai|ba|tu|nam|sau|bay)))? )?'
    r'(?:(?:luc|vao) )?(\d{1,2})\s*(?:h|gio)(?:\s*(\d{2})(?: phut)?)?\b'
    r'(?: (?:buoi )?(sang|trua|chieu|eveningcue|am|pm))?\b'
)
_HOURS_DAY_EXPR = r'(?:'+HOURS_DAY+r'|hom nay|sang nay|trua nay|chieu nay|toi nay|(?:ngay )?mai|ngay mot|ngay kia)'
_HOURS_CAMPUS_EXPR = (
    r'(?:(?:(?:thu vien )?(?:co so|cs)\s*[123])'
    r'|(?:(?:thu vien )?(?:co so|cs)(?: (?:o|tai))? (?:'+CAMPUS_PLACE_NAMES+r'))'
    r'|(?:(?:thu vien )?(?:'+CAMPUS_PLACE_NAMES+r')))'
)
HOURS_PLACE = r'\b(?:thu vien|'+_HOURS_CAMPUS_EXPR+r')\b'
_FOLLOWUP_LEAD = r'(?:(?:vay|the) con|con|vay|the)'
HOURS_FOLLOWUP = re.compile(r'(?:'+_FOLLOWUP_LEAD+r' )?'+_HOURS_DAY_EXPR+r'(?: '+HOURS_CLOCK+r')?(?: thi sao| khong)?(?: a)?')
HOURS_TIME_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?'+HOURS_CLOCK+r'(?:(?: (?:thi|con|co|van|da))* (?:mo|dong)(?: cua)?)?(?: thi sao| khong| chua)?(?: a)?')
DISPLAYED_SCHEDULE = re.compile(
    r'^(?:lich phuc vu )?(?P<weekday>'+HOURS_DAY+r')'
    r'(?: (?P<date>\d{2} \d{2} \d{4}))?(?: (?:luc )?(?P<hour>\d{2})h(?P<minute>\d{2}))?'
    r' (?:lich chung|thu vien uth|nam (?:trong khung|ngoai) gio phuc vu|tai |co so )')
_DISPLAYED_CLOCK_DIRECT = re.compile(
    r'^(?:co|khong|chua xac nhan duoc) .+? luc (?P<hour>\d{2})h(?P<minute>\d{2}) vao (?P<weekday>'
    + HOURS_DAY + r')(?: (?P<date>\d{2} \d{2} \d{4}))?\b')
_DISPLAYED_CLOSED_DIRECT = re.compile(
    r'^khong co so [123] nghi phuc vu vao (?P<weekday>' + HOURS_DAY
    + r')(?: (?P<date>\d{2} \d{2} \d{4}))? luc (?P<hour>\d{2})h(?P<minute>\d{2})\b')
HOURS_CAMPUS_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?(?:(?:o|tai|ben) )?'+_HOURS_CAMPUS_EXPR+r'(?: cua truong)?(?: '+HOURS_CLOCK+r')?(?: thi s(?:ao)?| khong)?(?: a)?')
HOURS_CAMPUS_DAY_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?(?:'
    r'(?:(?:o|tai|ben) )?'+_HOURS_CAMPUS_EXPR+r' (?:(?:vao|ngay) )?'+_HOURS_DAY_EXPR
    +r'|'+_HOURS_DAY_EXPR+r' (?:(?:o|tai) )?'+_HOURS_CAMPUS_EXPR
    +r')(?: '+HOURS_CLOCK+r')?(?: thi sao| khong)?(?: a)?')
HOURS_NOW = r'(?:con|dang) mo(?: cua)?'
LUNCH_HOURS = re.compile(
    r'\b(?:nghi trua|lam viec buoi trua|xuyen trua|thong trua|mo cua buoi trua|mo buoi trua|'
    r'buoi trua.{0,30}(?:co )?(?:mo|dong|nghi)|(?:mo|dong|nghi)(?: cua)? (?:vao )?buoi trua)\b'
)


def asks_library_hours(q):
    return (HOURS_INTENT.search(q)
            or (LUNCH_HOURS.search(q) and re.search(HOURS_PLACE,q))
            or (re.search(HOURS_PLACE,q) and (
                re.search(r'\b(?:phuc vu|lam viec)(?: \w+){0,4} (?:may gio|khung gio nao)\b', q)
                or re.search(r'\bcon kip\b', q) and re.search(HOURS_CLOCK, q)
                or re.search(r'\bcho (?:vao|vo) (?:ngoi )?hoc\b', q) and re.search(rf'\b(?:{_HOURS_DAY_EXPR})\b', q)
                or re.search(r'\bmo (?:(?:luc|vao|tu|den|toi) \d{1,2}|(?:hom nay|ngay mai|ngay mot|ngay kia)\b)',q)
                or re.search(r'\b(?:co mo buoi (?:sang|chieu|toi)|co mo(?!(?: (?:lop|buoi|khoa|tai khoan|the|dich vu|hoi thao|chuong trinh|tap huan|lien|rong)\b))|mo luc nao|mo khong|mo chua|da mo chua|'+HOURS_NOW+r'|co lam viec|co phuc vu|gio lam viec|co nghi|nghi khong|(?:mo|dong) (?:luc|tu|den|toi) may (?:gio|h))\b',q))))


def campus_hours(default, overrides=None, campuses=LIBRARY_CAMPUSES, addresses=None):
    overrides = overrides or {}
    addresses = addresses or {}
    if default == WEEKLY_LINE and len(campuses) > 1:
        # Every campus keeps the same week, so say it once instead of once per address.
        return f'{WEEKLY_LINES}\n\nĐịa chỉ:\n' + '\n'.join(f'• Cơ sở {c}: {addresses[c]}.' for c in campuses if c in addresses)
    lines = []
    for campus in campuses:
        addr = addresses.get(campus)
        label = f'Cơ sở {campus} ({addr})' if addr else f'Cơ sở {campus}'
        lines.append(f'• {label}: {overrides.get(campus, default)}')
    return '\n'.join(lines)


def _campus_directory(load_published):
    addresses = dict(DEFAULT_CAMPUS_ADDRESSES)
    dir_source = BRANCH_DIRECTORY_SOURCE
    directory = [
        row for row in load_published()
        if row['category'] == 'branch_directory' and row['status'] in ('reviewed_public', 'verified')
    ]
    if directory:
        row = max(directory, key=lambda r: r['checked_at'])
        dir_source = source(row)
        for line in row['answer'].splitlines():
            match = re.match(r'^•\s*Cơ sở\s*([123])\s*:\s*(.+?)\s*$', line)
            if match:
                addresses[match[1]] = match[2].rstrip('.')
    return addresses, dir_source


def clock_service(clock, windows):
    for opens,closes in re.findall(r'(\d{2}:\d{2})–(\d{2}:\d{2})',windows):
        if opens<=clock<closes:
            return 'trong khung giờ phục vụ'
    return 'ngoài giờ phục vụ'


def _clock_verdict(clock, window):
    intervals = re.findall(r'(\d{2}:\d{2})–(\d{2}:\d{2})', window)
    if not intervals:
        return False, 'nghỉ phục vụ', f'Không, nghỉ phục vụ (lúc {clock} nằm ngoài giờ phục vụ)'
    for opens, closes in intervals:
        if opens <= clock < closes:
            return True, f'mở cửa đến {closes}', f'Có, mở cửa đến {closes} (trong khung giờ phục vụ {window})'
    first_open = intervals[0][0]
    last_close = intervals[-1][1]
    if clock < first_open:
        return False, 'chưa mở cửa', f'Không, chưa mở cửa lúc {clock} (ngoài giờ phục vụ; khung giờ {window})'
    if clock >= last_close:
        return False, 'đã đóng cửa', f'Không, đã đóng cửa lúc {clock} (ngoài giờ phục vụ; khung giờ {window})'
    return False, 'nằm ngoài giờ phục vụ', f'Không, nằm ngoài giờ phục vụ lúc {clock} (khung giờ {window})'


def _parse_displayed_schedule(content):
    norm_clock = normalized_clock_query(content)
    for pattern in (DISPLAYED_SCHEDULE, _DISPLAYED_CLOCK_DIRECT, _DISPLAYED_CLOSED_DIRECT):
        match = pattern.match(norm_clock)
        if match:
            return match.groupdict()
    return None


def requested_campuses(query):
    branches = set(re.findall(r'\b(?:co so|cs)\s*(\d+)\b',query))
    for match in re.finditer(r'\b(?:co so|cs)\s*(\d+(?:(?: (?:va|voi))? \d+\b(?!\s*(?:gio|h|phut|thang)\b|[:/-]\s*\d))+)',query):
        branches.update(re.findall(r'\d+',match[1]))
    named_branches=set()
    for branch, place in LIBRARY_CAMPUS_NAMES.items():
        if re.search(r'\b(?:'+place+r')\b',query):
            named_branches.add(branch)
    if not branches.issubset(LIBRARY_CAMPUSES) or (branches and named_branches and not named_branches.issubset(branches)):
        return None
    return branches | named_branches


def normalized_clock_query(question):
    return normalize(re.sub(r'(?<=\d):\s*(?=\d)','h',unquoted_text(question)))


def campus_query(question):
    raw = unquoted_text(question)
    raw = re.sub(r'(?<=\d):\s*(?=\d)', 'h', raw)
    raw = re.sub(r'(?<=\d)[/-](?=\d)', 'd', raw)
    return normalize(raw)


def extract_clock_matches(question):
    nfc = unicodedata.normalize('NFC', unquoted_text(question))
    tagged = re.sub(r'(?<=\d):\s*(?=\d)', 'h', nfc)
    # Mark accented "tối" before folding so "tôi" (I) and "tới" (arrive) never shift morning hours.
    tagged = _ACCENTED_EVENING_RE.sub(' eveningcue ', tagged)
    # The number in "cơ sở 1, giờ mở cửa" belongs to the campus.
    folded = re.sub(r'\b(?:co so|cs) ?[123]\b', 'campus', normalize(tagged))
    folded = re.sub(r'\bbuoi toi\b', 'buoi eveningcue', folded)
    folded = re.sub(r'\btoi (nay|qua|mai)\b', r'eveningcue \1', folded)
    return _HOURS_CLOCK_PARSE.findall(folded)


_HOLIDAY_CALENDAR_SOURCE = {
    'title': 'Bộ luật Lao động 2019 — Điều 112, ngày nghỉ lễ',
    'url': 'https://vanban.chinhphu.vn/?docid=198540&lang=vi&pageid=27160',
    'checked_at': '2026-12-20',
}
_HOLIDAY_POLICY_SOURCE = {
    'title': 'LIC UTH — Thời gian phục vụ các ngày lễ',
    'url': 'https://lic.ut.edu.vn/thu-vien-dien-tu/',
    'checked_at': '2026-12-20',
}
_HOLIDAY_CONTACT_SOURCE = {
    'title': 'LIC UTH — Liên hệ thư viện',
    'url': 'https://lic.ut.edu.vn/lien-he/',
    'checked_at': '2026-12-20',
}
# Do not infer adjacent days off, compensatory days, or lunar dates.
_FIXED_HOLIDAY_NAMES = {
    (1, 1): 'Tết Dương lịch', (4, 30): 'Ngày Chiến thắng',
    (5, 1): 'Ngày Quốc tế Lao động', (9, 2): 'Quốc khánh',
}
_HOLIDAY_DMY = re.compile(r'(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?(?![\d/-])')
_HOLIDAY_ISO = re.compile(r'(?<![\d/-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d/-])')
_HOLIDAY_WORD_DATE = re.compile(r'\bngay (\d{1,2}) thang (\d{1,2})(?: nam (\d{4}))?\b')
_LUNAR_CALENDAR = re.compile(r'\b(?:am lich|tet nguyen dan|gio to hung vuong)\b')
_EXPLICIT_HOLIDAY_CORRECTION = re.compile(
    r'(?:(?:khong )?y (?:em|toi|minh) la|sua lai la) (?:ngay )?'
    r'(?:\d{1,2}d\d{1,2}d\d{4}|\d{4}d\d{1,2}d\d{1,2})'
    r'(?: (?:van )?' + _HOURS_CAMPUS_EXPR + r')?(?: nhe| a)?'
)


def _requested_clocks(clock_matches):
    clocks = set()
    for pre_part, hour, minute, post_part in clock_matches:
        part = post_part or pre_part
        hours = int(hour)
        if 1 <= hours < 12 and (part in ('chieu', 'toi', 'eveningcue', 'pm') or part == 'trua' and hours <= 2):
            hours += 12
        elif hours == 12 and part in ('sang', 'am'):
            hours = 0
        clocks.add((hours, int(minute or 0)))
    return clocks


def _requested_weekdays(q):
    labels = {normalize(label): i for i, label in enumerate(WEEKDAY_LABELS)}
    labels.update({f'thu {i+2}': i for i in range(6)})
    labels.update({f't{i+2}': i for i in range(6)})
    labels['cn'] = 6
    return {labels[match] for match in re.findall(r'\b(?:' + HOURS_DAY + r')\b', q)}


def answer_lunar_holiday(q, *, qualify=None):
    """Give an explicit LIC confirmation notice for lunar holidays without invoking fixed solar calendar rules."""
    if not _LUNAR_CALENDAR.search(q) or re.search(r'\b(?:thu vien so|dspace|opac|lien thu vien)\b', q):
        return None
    if not (asks_library_hours(q) or HOLIDAY_SERVICE_HOURS.search(q)):
        return None
    if qualify is not None and not qualify():
        return None
    return result(
        'Theo thông tin công khai của LIC UTH, thư viện nghỉ phục vụ vào các ngày lễ, Tết (bao gồm Tết Nguyên đán và Giỗ Tổ Hùng Vương theo âm lịch). '
        'Vì lịch nghỉ Tết và các ngày lễ âm lịch thay đổi theo từng năm và thông báo nghỉ bù cụ thể của nhà trường, '
        'bạn không nên dựa vào giờ phục vụ thường lệ mà hãy theo dõi thông báo mới nhất hoặc [liên hệ thư viện](https://lic.ut.edu.vn/lien-he/) trước khi đến.',
        'needs_confirmation',
        [_HOLIDAY_POLICY_SOURCE, _HOLIDAY_CONTACT_SOURCE],
    )


def answer_fixed_holiday(state, question, q, offsets, campuses, clock_matches, *, qualify=None):
    """Don't apply a weekly schedule to a fixed public holiday without a dated LIC notice."""
    if _LUNAR_CALENDAR.search(q) or re.search(r'\b(?:thu vien so|dspace|opac|lien thu vien)\b', q):
        return None
    raw = unquoted_text(question)
    dmy_dates = _HOLIDAY_DMY.findall(raw) + _HOLIDAY_WORD_DATE.findall(q)
    dates = {(int(month), int(day), int(year) if year else None) for day, month, year in dmy_dates}
    dates.update((int(month), int(day), int(year)) for year, month, day in _HOLIDAY_ISO.findall(raw))
    explicit_date = bool(dates)
    relative = {today() + timedelta(days=offset) for offset in offsets}
    if not dates:
        dates = {(day.month, day.day, day.year) for day in relative}
    if not any((month, day) in _FIXED_HOLIDAY_NAMES for month, day, _ in dates):
        return None
    if qualify is not None and not qualify():
        return None
    if len(dates) != 1:
        return result('Bạn muốn kiểm tra lịch nghỉ của ngày nào? Hãy gửi một ngày cụ thể kèm năm.', 'clarify')
    month, day, year = next(iter(dates))
    try:
        selected = date(year, month, day) if year is not None else None
    except ValueError:
        return result('Năm bạn nhập không hợp lệ. Bạn hãy ghi lại ngày, tháng và năm.', 'clarify')
    if relative and (len(relative) != 1 or any(
        (value.month, value.day) != (month, day) or (selected is not None and value != selected)
        for value in relative
    )):
        return result('Ngày bạn ghi không khớp với mốc thời gian tương đối. Bạn muốn kiểm tra ngày nào?', 'clarify')
    if not selected and relative:
        selected = next(iter(relative))
    if explicit_date and selected is not None:
        weekdays = _requested_weekdays(q)
        if len(weekdays) == 1 and selected.weekday() not in weekdays:
            return result(
                f'Ngày {selected:%d/%m/%Y} là {WEEKDAY_LABELS[selected.weekday()]}. '
                'Bạn muốn kiểm tra theo ngày này hay theo thứ đã ghi?',
                'clarify',
            )
    clocks = _requested_clocks(clock_matches)
    if len(clocks) > 1 or any(hour > 23 or minute > 59 for hour, minute in clocks):
        return result('Bạn muốn xem lịch vào mấy giờ? Hãy gửi một giờ cụ thể, ví dụ 12:30.', 'clarify')
    clock = next((f'{hour:02d}:{minute:02d}' for hour, minute in clocks), None)
    label = selected.strftime('%d/%m/%Y') if selected else f'{day:02d}/{month:02d}'
    holiday = _FIXED_HOLIDAY_NAMES[month, day]
    requested_time = f' lúc {clock}' if clock else ''
    lines = [f'Ngày {label} là {holiday}.']
    refs = [_HOLIDAY_CALENDAR_SOURCE]
    notices = ()
    if selected:
        day_key = selected.isoformat()
        with state.db() as db:
            notices = db.execute(
                'SELECT * FROM schedules WHERE weekday=? AND valid_from=? AND valid_until=? ORDER BY branch,opens,id',
                (selected.weekday(), day_key, day_key),
            ).fetchall()
    missing = False
    for campus in campuses:
        rows = [row for row in notices if row['branch'] == campus and row['source_url'] and row['verified_by']]
        if not rows:
            missing = True
            lines.append(f'• Cơ sở {campus}: chưa xác nhận lịch riêng{requested_time}.')
            continue
        refs.extend(source(row) for row in rows)
        states = {bool(row['closed']) for row in rows}
        if len(states) > 1:
            missing = True
            lines.append(f'• Cơ sở {campus}: các lịch riêng chưa thống nhất về mở cửa hay nghỉ.')
            continue
        window = 'nghỉ phục vụ' if states == {True} else '; '.join(
            f"{row['opens']}–{row['closes']}" for row in rows
        )
        detail = _clock_verdict(clock, window)[2] if clock else window
        lines.append(f'• Cơ sở {campus}: {detail} (theo lịch riêng cho ngày này).')
    if missing:
        lines.append(
            'Theo thông tin công khai của LIC UTH, thư viện nghỉ vào các ngày lễ. '
            'Không nên dùng giờ làm việc thường lệ để lên lịch đi. '
            'Hãy kiểm tra thông báo riêng hoặc [liên hệ thư viện](https://lic.ut.edu.vn/lien-he/) trước khi đến.'
        )
        if not selected:
            lines.append('Bạn cho mình biết năm để đối chiếu đúng đợt nghỉ.')
        refs.extend((_HOLIDAY_POLICY_SOURCE, _HOLIDAY_CONTACT_SOURCE))
    return result('\n'.join(lines), 'needs_confirmation' if missing else 'answered', refs)


HOLIDAY_SERVICE_HOURS = re.compile(r'\b(?:con|co) phuc vu\b')
_COMPOUND_READER_BOUNDARY = re.compile(
    r'[?;\n]+|,(?=\s+(?:v[àa]|c[òo]n|[đd][ồo]ng th[ờo]i)\b)'
    r'|(?<=\bkh[oô]ng)\s+v[àa]\s+',
    re.IGNORECASE,
)
_COMPOUND_READER_SCOPE_CHANGE = re.compile(
    r'\b(?:chi hoi|bo qua|dung (?:hoi|tra loi)|khong (?:hoi|can hoi|muon hoi|quan tam)|'
    r'sua lai la|y (?:em|toi|minh) la)\b'
)
_COMPOUND_CARD_ENTRY = re.compile(r'\bvao (?:duoc )?khong(?: a)?$')
_COMPOUND_UTH_PLACE = re.compile(
    r'\b(?:uth|dai hoc giao thong van tai (?:(?:thanh pho|tp) ho chi minh|tp hcm)|'
    r'thu vien (?:(?:o|tai) )?(?:co so|cs)\s*[123]|vo oanh|an khanh|to ky)\b'
)
_COMPOUND_OTHER_LIBRARY = re.compile(
    r'\b(?:bach khoa|hcmut|thu vien (?:cua )?(?:truong )?dai hoc (?!giao thong van tai\b))'
)
_READER_EXCLUDED = re.compile(r'^(?:(?:em|minh|toi) )?khong (?:(?:muon|can) )?hoi(?: ve)? (?P<topic>.+)$')
_READER_SELECTED = re.compile(r'^(?:(?:em|minh|toi) )?chi (?:(?:muon|can) )?(?:hoi|biet)(?: ve)? (?=\S)')
_READER_SELECT_BOUNDARY = re.compile(r'[,;.!?]\s*|\s+m[àa]\s+', re.IGNORECASE)
_READER_HOURS_TOPIC = re.compile(r'\b(?:gio (?:mo cua|dong cua|phuc vu|lam viec)|lich (?:mo cua|phuc vu|nghi))\b')


def reader_selection(question, q):
    """Honor a literal 'not asking X, only asking Y' when Y is a supported public service."""
    if (len(question) > 600 or not _READER_EXCLUDED.match(q)
            or '://' in question or unquoted_text(question) != question):
        return None
    for boundary in _READER_SELECT_BOUNDARY.finditer(question):
        text = question[boundary.end():].strip()
        selected = normalize(text)
        lead = _READER_SELECTED.match(selected)
        if not lead:
            continue
        head = _READER_EXCLUDED.fullmatch(normalize(question[:boundary.start()]))
        if not head or len([p for p in _COMPOUND_READER_BOUNDARY.split(text) if p.strip()]) != 1:
            return None
        subject = head['topic']
        discarded_cards = mentioned_reader_credentials(subject)
        discarded_hours = subject == 'gio' or bool(_READER_HOURS_TOPIC.search(subject))
        if (discarded_hours == bool(discarded_cards)
                or _COMPOUND_READER_SCOPE_CHANGE.search(selected[lead.end():])
                or _COMPOUND_OTHER_LIBRARY.search(selected)):
            return None
        selected_cards = mentioned_reader_credentials(selected)
        if ((discarded_hours and selected_cards)
                or (discarded_cards == {'vneid'} and selected_cards == {'app'})):
            return text, 'card'
        if (discarded_cards and not selected_cards and _COMPOUND_UTH_PLACE.search(selected)
                and re.search(HOURS_PLACE, selected) and not GROUP_ROOM.search(selected)):
            return text, 'hours'
        return None
    return None


def selected_reader_answer(state, question, q, load_published):
    selection = reader_selection(question, q)
    if not selection:
        return None
    text, topic = selection
    reply = None
    if topic == 'card':
        card = reader_card_guidance(text, (), is_courtesy=is_courtesy)
        if card:
            reply = result(*card)
    else:
        selected = normalize(text)
        if asks_library_hours(selected):
            reply = answer_library_hours(state, text, selected, (), get_published_rows=load_published)
        elif HOLIDAY_SERVICE_HOURS.search(selected):
            branches = requested_campuses(campus_query(text))
            if branches is not None:
                offsets = {DAY_OFFSETS[match] for match in re.findall(
                    r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', selected,
                )}
                reply = answer_fixed_holiday(
                    state, text, selected, offsets,
                    tuple(sorted(branches)) or LIBRARY_CAMPUSES, extract_clock_matches(text),
                )
    return {**reply, '_summary_question': text} if reply is not None else None


def compound_holiday_card(state, question):
    """Compose two explicit public questions (holiday or weekday hours + reader card) cleanly."""
    if len(question) > 600 or '://' in question or unquoted_text(question) != question:
        return None
    parts = [part.strip() for part in _COMPOUND_READER_BOUNDARY.split(question) if part.strip()]
    if len(parts) != 2:
        return None
    folded = [normalize(part) for part in parts]
    if any(_COMPOUND_READER_SCOPE_CHANGE.search(part) for part in folded):
        return None
    hours = [i for i, q in enumerate(folded)
             if (asks_library_hours(q) or HOLIDAY_SERVICE_HOURS.search(q))
             and re.search(HOURS_PLACE, q) and not GROUP_ROOM.search(q)]
    if len(hours) != 1:
        return None
    h = hours[0]
    c = 1 - h
    q = folded[h]
    if not _COMPOUND_UTH_PLACE.search(q) or _COMPOUND_OTHER_LIBRARY.search(q):
        return None
    branches = requested_campuses(campus_query(parts[h]))
    if branches is None:
        return None

    card = None

    def qualify():
        nonlocal card
        card = reader_card_guidance(
            parts[c], (), is_courtesy=is_courtesy,
            library_entry=bool(_COMPOUND_CARD_ENTRY.search(folded[c])),
        )
        return card is not None

    offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', q)}
    hours_reply = answer_fixed_holiday(
        state, parts[h], q, offsets,
        tuple(sorted(branches)) or LIBRARY_CAMPUSES, extract_clock_matches(parts[h]),
        qualify=qualify,
    )
    if hours_reply is None:
        hours_reply = answer_lunar_holiday(q, qualify=qualify)
    if hours_reply is None or card is None:
        return None
    card_answer, card_status, card_refs = card
    sections = [('Giờ phục vụ', hours_reply['answer'], hours_reply['sources']),
                ('Giấy tờ vào thư viện', card_answer, card_refs)]
    if h != 0:
        sections.reverse()
    statuses = {hours_reply['status'], card_status}
    # Keep evidence visible when one of the two sections can answer and the other needs clarification.
    status = 'answered' if statuses == {'answered'} else 'needs_confirmation'
    return result(
        '\n\n'.join(f'**{label}**\n\n{answer}' for label, answer, _ in sections),
        status,
        [ref for _, _, refs in sections for ref in refs],
    )


_WEEK_OFFSET = {'nay': 0, 'sau': 1, 'toi': 1, 'truoc': -1}


def _asked_date(question, q):
    """The one calendar day a reader names, as (date, came from "tuần sau"), or (None, False).

    "25/12" and "ngày 28" leave out the year or month, so the nearest one is meant.
    """
    now, raw, named = today(), unquoted_text(question), set()
    if re.search(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b.*\bva\b|\bva\b.*\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', q):
        # "Hôm nay và ngày 23/12" names two days.
        return None, False
    week = re.search(r'\b(' + HOURS_DAY + r') tuan (nay|sau|toi|truoc)\b', q)
    if week:
        weekday = next(iter(_requested_weekdays(week[1])))
        return now + timedelta(days=weekday - now.weekday() + 7 * _WEEK_OFFSET[week[2]]), True
    for day, month, year in _HOLIDAY_DMY.findall(raw) + _HOLIDAY_WORD_DATE.findall(q):
        choices = []
        for value in ([int(year)] if year else [now.year - 1, now.year, now.year + 1]):
            with suppress(ValueError):
                choices.append(date(value, int(month), int(day)))
        named.add(min(choices, key=lambda value: abs((value - now).days), default=None))
    if not named and (only := re.search(r'\bngay (\d{1,2})(?! (?:thang )?\d)\b', q)):
        for step in range(3):
            month = now.month + step
            with suppress(ValueError):
                value = date(now.year + (month - 1) // 12, (month - 1) % 12 + 1, int(only[1]))
                if value >= now:
                    named.add(value)
                    break
    chosen = next(iter(named)) if len(named) == 1 else None
    return (chosen, False) if chosen and abs((chosen - now).days) <= 366 else (None, False)


def answer_library_hours(state, question, q, history, *, get_published_rows=None):
    load_published = get_published_rows or (lambda: published_rows(state.db))
    branch_query = campus_query(question)
    calendar_question = question
    clock_query=normalized_clock_query(question)
    clock_matches=extract_clock_matches(question)
    date_pattern = r'\b(?:'+ '|'.join(DAY_OFFSETS) +'|'+HOURS_DAY+r'|ngay le|nghi le|tet)\b'
    if not asks_library_hours(q):
        if _EXPLICIT_HOLIDAY_CORRECTION.fullmatch(branch_query):
            latest_user = next((turn['content'] for turn in reversed(history or []) if turn['role'] == 'user'), '')
            previous_q = normalize(unquoted_text(latest_user))
            if (re.search(HOURS_PLACE, previous_q) and asks_library_hours(previous_q)
                    and not _CAMPUS_SERVICE_EXCLUSIONS.search(previous_q)):
                branches = requested_campuses(branch_query) or requested_campuses(campus_query(latest_user))
                if branches is not None:
                    holiday = answer_fixed_holiday(
                        state, question, q, set(), tuple(sorted(branches)) or LIBRARY_CAMPUSES,
                        clock_matches or extract_clock_matches(latest_user),
                    )
                    if holiday is not None:
                        return holiday
        is_campus_day = bool(HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(clock_query))
        campus_turn = branch_query if (is_campus_day or HOURS_CAMPUS_FOLLOWUP.fullmatch(clock_query)) else None
        date_turn = q if (is_campus_day or HOURS_FOLLOWUP.fullmatch(clock_query)) else None
        if not (campus_turn or date_turn or HOURS_TIME_FOLLOWUP.fullmatch(clock_query)):
            return None
        recent_hours = ''
        schedule = None
        for turn in reversed(history or []):
            if turn['role'] != 'user':
                if not recent_hours:
                    displayed = normalize(re.sub(r'\b\d{1,2}:\d{2}\b', ' ', turn['content']))
                    schedule = _parse_displayed_schedule(turn['content'])
                    if schedule or displayed.startswith((
                        'lich phuc vu ',
                        'thu vien uth ap dung lich chung ',
                        'gio phuc vu thu vien uth ',
                        'dia chi va gio phuc vu thu vien uth ',
                    )):
                        recent_hours = displayed
                continue
            previous = normalize(unquoted_text(turn['content']))
            previous_campus = campus_query(turn['content'])
            previous_clock=normalized_clock_query(turn['content'])
            clock_matches=clock_matches or extract_clock_matches(turn['content'])
            if asks_library_hours(previous):
                branch_query = campus_turn or previous_campus
                q = date_turn or previous
                if not date_turn:
                    calendar_question = turn['content']
                break
            if is_courtesy(previous):
                continue
            if HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(previous_clock):
                campus_turn = campus_turn or previous_campus
                date_turn = date_turn or previous
            elif HOURS_CAMPUS_FOLLOWUP.fullmatch(previous_clock):
                campus_turn = campus_turn or previous_campus
            elif HOURS_FOLLOWUP.fullmatch(previous_clock):
                date_turn = date_turn or previous
            elif not HOURS_TIME_FOLLOWUP.fullmatch(previous_clock):
                return None
        else:
            # A recent displayed schedule can outlast the original question in the six-message window.
            if not recent_hours:
                return None
            branch_query = campus_turn or recent_hours
            q = date_turn or (schedule['weekday'] if schedule else '')
            if schedule:
                if not clock_matches and schedule.get('hour'):
                    clock_matches=[('',schedule['hour'],schedule['minute'],'')]
                if not date_turn and schedule.get('date'):
                    current=today()
                    q=next((term for term,delta in DAY_OFFSETS.items()
                            if (current+timedelta(days=delta)).strftime('%d %m %Y')==schedule['date']),None)
                    if q is None:
                        return result('Bạn muốn xem lịch cho ngày nào?', 'clarify')

    branches = requested_campuses(branch_query)
    if branches is None:
        return result('Bạn muốn xem giờ phục vụ ở cơ sở 1, 2 hay 3?', 'clarify')
    campuses = tuple(sorted(branches)) or LIBRARY_CAMPUSES
    branch = next(iter(branches)) if len(branches)==1 else None
    location = (f' tại cơ sở {branch}' if branch else ' tại cả ba cơ sở' if len(campuses)==3
                else f' tại cơ sở {campuses[0]} và {campuses[1]}')
    references = [HOURS_SOURCE]
    offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:'+ '|'.join(DAY_OFFSETS) +r')\b',q)}
    if (not re.search(date_pattern, q) and re.search(r'\b' + HOURS_NOW + r'\b', q)
            and not (_HOLIDAY_DMY.search(calendar_question) or _HOLIDAY_ISO.search(calendar_question)
                     or _HOLIDAY_WORD_DATE.search(q))):
        offsets = {0}
    asked_day, from_week = _asked_date(calendar_question, q)
    if from_week:
        offsets = {(asked_day - today()).days}
    holiday = answer_fixed_holiday(state, calendar_question, q, offsets, campuses, clock_matches)
    if holiday is not None:
        return holiday

    lunch = LUNCH_HOURS.search(q)
    contact = None
    if lunch or re.search(r'\b(lien he|hoi) o dau\b',q):
        contacts = [row for row in load_published() if row['category']=='hours_contact']
        contact = max(contacts,key=lambda row:row['checked_at'],default=None)
    if lunch:
        answer=f'Hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa{location}. Bạn nên xác nhận trước khi đến vào buổi trưa.'
        if contact:
            answer+='\n\n'+contact['answer']
            references.append(source(contact))
        return result(answer,'needs_confirmation',references)
    if contact:
        return result(contact['answer'],sources=[source(contact)])

    addresses, dir_source = _campus_directory(load_published)
    general = (f'Giờ phục vụ thư viện UTH{location} (theo hướng dẫn LIC 2024/11):\n'
               + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses))
    if re.search(r'\b(?:hai (?:nguon|moc)|ban huong dan khac)\b',q) and '20:30' in unquoted_text(question):
        older=next((row for row in load_published() if row['category']=='hours_reference'
                    and '/uploads/2022/10/' in row['source_url'] and '07:30–20:30' in row['answer']),None)
        if older:
            answer=('Mốc 20:30 nằm ở trang 12 của hướng dẫn LIC lưu trong thư mục 2022/10, '
                    'ở phần giờ phục vụ từ thứ Hai đến thứ Sáu của cơ sở 1. Mốc 18:30 nằm ở trang 12 '
                    'của hướng dẫn lưu trong thư mục 2024/11, ở phần lịch chung từ thứ Hai đến thứ Sáu. '
                    'Bạn nên dùng mốc 18:30 theo lịch chung để lên kế hoạch. Nếu đi vào một ngày cụ thể, '
                    'hãy kiểm tra thông báo của thư viện xem cơ sở đó có lịch riêng hay không.')
            current = re.search(r'\b(hom nay|bay gio|hien nay|hien tai|con ap dung|toi nay|ngay mai)\b', q)
            if current:
                answer += ' Chưa có xác nhận giờ đóng cửa riêng cho ngày bạn hỏi.'
                notices = [r for r in load_published() if r['category'] == 'hours' and r.get('source_url')]
                if len(notices) == 1:
                    answer += ' Thông báo ngoài giờ trước đây không xác nhận mốc 20:30 vẫn áp dụng hiện nay.'
                    references.append(source(notices[0]))
            return result(answer, 'needs_confirmation' if current else 'answered', sources=[source(older),*references])
    with_dir = [*references, dir_source]
    if re.search(r'\b(nguon nao|hai nguon|ban huong dan khac|thuong le|mac dinh)\b',q):
        return result(general,sources=with_dir)
    if re.search(r'\b(ngay le|nghi le|tet)\b',q):
        answer = (
            f'Lịch phục vụ ngày Lễ, Tết{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours('nghỉ phục vụ vào ngày Lễ, Tết.', campuses=campuses, addresses=addresses)
        )
        return result(answer,sources=with_dir)

    q = re.sub(r'\bthu bya\b','thu bay',q)
    days = _requested_weekdays(q)
    clocks = _requested_clocks(clock_matches)
    if len(clocks)>1 or any(hour>23 or minute>59 for hour,minute in clocks):
        return result('Bạn muốn xem giờ phục vụ vào mấy giờ? Hãy gửi một giờ cụ thể, ví dụ 15:30.', 'clarify')
    clock=next((f'{hour:02d}:{minute:02d}' for hour,minute in clocks),None)
    if not clock and offsets=={0} and re.search(r'\b(?:bay gio|luc nay|'+HOURS_NOW+r')\b',q):
        clock=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M')
    midday=clock is not None and '12:00'<=clock<'13:00'
    if asked_day and (from_week or not offsets):
        if days and asked_day.weekday() not in days:
            return result(f'Ngày {asked_day:%d/%m/%Y} là {WEEKDAY_LABELS[asked_day.weekday()]}. '
                          'Bạn muốn kiểm tra theo ngày này hay theo thứ đã ghi?', 'clarify')
        offsets, days = {(asked_day - today()).days}, set()
    elif not offsets and not clock and (len(days) > 1 and not re.search(r'\b(?:den|toi)\b', q)
                                        or not days and re.search(r'\btuan (?:nay|sau|toi)\b', q)):
        # The weekly table already lists every day asked about.
        return result(general, sources=with_dir)
    weekday_range = (
        not offsets
        and not clock
        and days == {0, 4}
        and bool(re.search(r'\b(?:thu (?:hai|2)|t2) (?:den|toi) (?:thu (?:sau|6)|t6)\b', q))
    )
    if weekday_range:
        return result(
            f'Lịch phục vụ Thứ Hai đến Thứ Sáu{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours(f'{WEEKDAY_HOURS[0]}.', campuses=campuses, addresses=addresses),
            sources=with_dir,
        )
    if (len(offsets)>1 or len(days)>1 or (offsets and days)
            or (not asked_day and (re.search(r'\b(hom qua|tuan sau|tuan truoc|ngay \d+|thang \d+)\b',q)
                                   or re.search(r'\b\d{1,2}[/-]\d{1,2}\b',question)))):
        return result('Bạn muốn xem lịch cho hôm nay, ngày mai hay một thứ cụ thể trong tuần?', 'clarify')
    if not offsets and not days:
        if clock:
            if midday:
                midday_notice = (
                    f'Chưa xác nhận được{location} có mở cửa lúc {clock} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses)
                )
                return result(midday_notice,'needs_confirmation',with_dir)
            service_days=[label for label,window in zip(WEEKDAY_LABELS,WEEKDAY_HOURS)
                          if clock_service(clock,window)=='trong khung giờ phục vụ']
            if not service_days:
                return result(
                    f'Không, lúc {clock} nằm ngoài giờ phục vụ{location} vào tất cả các ngày trong tuần.\n'
                    + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                    sources=with_dir,
                )
            when = f'{service_days[0]} đến {service_days[-1]}' if len(service_days) > 2 else ' và '.join(service_days)
            return result(
                f'Có, lúc {clock} nằm trong khung giờ phục vụ{location} vào {when}.\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                sources=with_dir,
            )
        return result(general,sources=with_dir)
    if not offsets:
        weekday = next(iter(days))
        hours = WEEKDAY_HOURS[weekday]
        if clock:
            if midday and weekday!=6:
                midday_notice = (
                    f'Chưa xác nhận được{location} có mở cửa lúc {clock} vào {WEEKDAY_LABELS[weekday]} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(f'{hours} (chưa rõ giờ nghỉ trưa).', campuses=campuses, addresses=addresses)
                )
                return result(midday_notice,'needs_confirmation',with_dir)
            is_open, detail, line_verdict = _clock_verdict(clock, hours)
            if branch:
                if is_open:
                    lead = f'Có, cơ sở {branch} mở cửa lúc {clock} vào {WEEKDAY_LABELS[weekday]} ({detail}, trong khung giờ phục vụ {hours}).'
                elif weekday == 6:
                    lead = f'Không, cơ sở {branch} nghỉ phục vụ vào {WEEKDAY_LABELS[weekday]} (lúc {clock} nằm ngoài giờ phục vụ).'
                else:
                    lead = f'Không, cơ sở {branch} {detail} lúc {clock} vào {WEEKDAY_LABELS[weekday]} (ngoài giờ phục vụ; khung giờ phục vụ là {hours}).'
                return result(
                    lead + '\n' + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11).', campuses=campuses, addresses=addresses),
                    sources=with_dir,
                )
            return result(
                f'{WEEKDAY_LABELS[weekday]}, lúc {clock}{location}: {line_verdict}.\n\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                sources=with_dir,
            )
        return result(
            f'Lịch phục vụ {WEEKDAY_LABELS[weekday]}{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours(f'{hours}.', campuses=campuses, addresses=addresses),
            sources=with_dir,
        )

    selected = today()+timedelta(days=next(iter(offsets)))
    weekday = selected.weekday()
    with state.db() as db:
        rows = db.execute('''SELECT * FROM schedules WHERE weekday=? AND valid_from<=? AND valid_until>=?
                             ORDER BY branch,opens,id''',(weekday,selected.isoformat(),selected.isoformat())).fetchall()
    overrides = {}
    override_windows = {}
    clock_overrides = {}
    for campus in campuses:
        candidates = [row for row in rows if row['branch']==campus]
        if not candidates:
            continue
        spans = [(date.fromisoformat(row['valid_until'])-date.fromisoformat(row['valid_from'])).days for row in candidates]
        shortest = min(spans)
        applicable = [row for row,span in zip(candidates,spans) if span==shortest]
        window = 'nghỉ phục vụ' if any(row['closed'] for row in applicable) else '; '.join(f"{row['opens']}–{row['closes']}" for row in applicable)
        override_windows[campus] = window
        if clock:
            _, _, verdict_line = _clock_verdict(clock, window)
            clock_overrides[campus] = f'{verdict_line}.'
        notes = ' '.join(row['note'] for row in applicable if row['note'])
        overrides[campus]=f'{window}. {notes}'.strip()
        references.extend(source(row) for row in applicable)

    label = f'{WEEKDAY_LABELS[weekday]} {selected:%d/%m/%Y}'
    hours = WEEKDAY_HOURS[weekday]
    use_default = len(overrides) != len(campuses)
    if (use_default and re.search(r'\b(?:ngay le|le loc|nghi le|tet)\b', q)
            and re.search(r'\b(?:goi dien|lien lac|lien he|gui mail|email|hotline)\b', q)):
        guides = [r for r in load_published() if r['category'] == 'hours_contact'
                  and r['status'] in ('verified', 'reviewed_public')]
        notices = [r for r in load_published() if r['category'] == 'hours']
        if len(guides) == 1 and len(notices) == 1 and not overrides:
            return result(f'Mình chưa có lịch ngoại lệ xác nhận giờ mở cửa ngày {selected:%d/%m/%Y}{location}. '
                          'Lịch thường lệ có thể thay đổi vào ngày lễ.\n\n' + guides[0]['answer'],
                          'needs_confirmation', [source(notices[0]), source(guides[0])])
    final_sources = [*(references if use_default else references[1:]), dir_source]
    if clock:
        uncertain = use_default and midday and weekday != 6
        if branch:
            window = override_windows.get(branch, hours)
            has_override = branch in overrides
            if not has_override and midday and weekday != 6:
                midday_notice = (
                    f'Chưa xác nhận được cơ sở {branch} có mở cửa lúc {clock} vào {label} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11, chưa rõ giờ nghỉ trưa).', campuses=campuses, addresses=addresses)
                )
                return result(midday_notice, 'needs_confirmation', final_sources)
            is_open, detail, _ = _clock_verdict(clock, window)
            if is_open:
                lead = f'Có, cơ sở {branch} mở cửa lúc {clock} vào {label} ({detail}, trong khung giờ phục vụ {window}).'
            elif window == 'nghỉ phục vụ':
                lead = f'Không, cơ sở {branch} nghỉ phục vụ vào {label} (lúc {clock} nằm ngoài giờ phục vụ).'
            else:
                lead = f'Không, cơ sở {branch} {detail} lúc {clock} vào {label} (ngoài giờ phục vụ; khung giờ phục vụ là {window}).'
            line_detail = overrides[branch] if has_override else f'{hours} (theo hướng dẫn LIC 2024/11).'
            return result(
                lead + '\n' + campus_hours(line_detail, campuses=campuses, addresses=addresses),
                'answered',
                final_sources,
            )
        _, _, default_verdict = _clock_verdict(clock, hours)
        usual = (
            f'chưa xác nhận được lúc {clock} (hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa; khung giờ {hours}).'
            if uncertain else f'{default_verdict} (theo hướng dẫn LIC 2024/11).'
        )
        if not clock_overrides:
            # Every campus keeps the same hours, so the verdict is said once.
            return result(
                f'{label}, lúc {clock}{location}: {usual}\n\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                'needs_confirmation' if uncertain else 'answered',
                final_sources,
            )
        return result(
            f'{label}, lúc {clock}{location}:\n' + campus_hours(usual, clock_overrides, campuses, addresses=addresses),
            'needs_confirmation' if uncertain else 'answered',
            final_sources,
        )
    if branch and overrides:
        return result(
            f'Lịch phục vụ {label} tại cơ sở {branch}:\n' + campus_hours(overrides[branch], campuses=campuses, addresses=addresses),
            sources=final_sources,
        )
    return result(
        f'Lịch phục vụ {label}{location}:\n'
        + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11).', overrides, campuses, addresses=addresses),
        sources=final_sources,
    )


_CAMPUS_SERVICE_EXCLUSIONS = re.compile(
    r'\b(?:muon(?! (?:hoi|biet|xem|den|di|tim duong)\b)|tra|gia han|phi|' + PENALTY_WORD + r'|qua han|han tra|phong hoc|hoc nhom|'
    r'may tinh|internet|wifi|the (?:sinh vien|ban doc|thu vien)|dong phuc|opac|dspace|'
    r'thu vien so|sach|tai lieu|luan van|luan an|khoa luan|giao trinh|ebook|'
    r'lien thu vien|mltv|xuat ban|lop |tap huan|huong dan|proquest|stinet|doab|doaj|'
    r'co so du lieu|tai khoan|mat khau|lien he|ho tro|email|sdt|so dien thoai|hotline|gui|dat phong|dat cho|'
    r'photo|scan|in an)\b'
)
_CAMPUS_LOCATION_INTENT = re.compile(
    r'\b(?:o dau|nam o dau|dia chi|vi tri|duong nao|phuong nao|quan nao|phong nao|khu nao|'
    r'lau may|tang may|cho nao|co may co so|co nhung co so nao|co cac co so nao|gom nhung co so nao|'
    r'cac co so|danh sach co so|thong tin(?: ve)?)\b'
)
_EXPLICIT_CAMPUS_CUE = re.compile(r'\b(?:co so|cs\s*\d+|thu vien|uth|lic)\b')


def _has_campus_history(history):
    for turn in reversed((history or [])[-8:]):
        text = normalize(turn.get('content') or '')
        if _EXPLICIT_CAMPUS_CUE.search(text) or requested_campuses(text):
            return True
    return False


def answer_campus_info(state, intent_q, history, *, get_published_rows=None):
    if _CAMPUS_SERVICE_EXCLUSIONS.search(intent_q):
        return None
    load_published = get_published_rows or (lambda: published_rows(state.db))
    branches = requested_campuses(intent_q)
    if branches is None:
        if re.search(r'\b(?:co so|cs)\s*\d+\b', intent_q):
            return result(
                'Thư viện UTH hiện có thông tin đã đối chiếu cho 3 cơ sở (Cơ sở 1, Cơ sở 2 và Cơ sở 3). '
                'Mình chưa có thông tin xác nhận về cơ sở bạn nêu; bạn muốn xem địa chỉ và giờ phục vụ của cơ sở 1, 2 hay 3?',
                'clarify',
            )
        return None
    has_cue = bool(_EXPLICIT_CAMPUS_CUE.search(intent_q))
    is_location_q = bool(_CAMPUS_LOCATION_INTENT.search(intent_q))
    is_campus_followup = bool(HOURS_CAMPUS_FOLLOWUP.fullmatch(intent_q))
    if branches:
        if not (has_cue or (is_campus_followup and _has_campus_history(history))):
            return None
        if not (is_location_q or is_campus_followup or re.fullmatch(
            r'(?:(?:cho (?:toi|minh|em|e) (?:hoi|biet) )?)?(?:(?:thu vien )?(?:co so|cs)\s*[123](?: cua truong(?: uth)?)?|'
            r'(?:thu vien )?(?:co so|cs)(?: (?:o|tai))? (?:' + CAMPUS_PLACE_NAMES + r')(?: cua truong(?: uth)?)?)(?: a)?',
            intent_q,
        )):
            return None
        campuses = tuple(sorted(branches))
    else:
        if not (has_cue and is_location_q):
            return None
        if not re.search(r'\b(?:thu vien|co so)\b', intent_q):
            return None
        campuses = LIBRARY_CAMPUSES

    addresses, dir_source = _campus_directory(load_published)
    branch = campuses[0] if len(campuses) == 1 else None
    location = (f' tại cơ sở {branch}' if branch else ' tại cả ba cơ sở' if len(campuses) == 3
                else f' tại cơ sở {campuses[0]} và {campuses[1]}')
    if branch:
        answer = (
            f'Địa chỉ và giờ phục vụ Thư viện UTH{location}:\n'
            f'• Cơ sở {branch}: {addresses[branch]}.\n'
            f'• Giờ phục vụ (theo hướng dẫn LIC 2024/11): {WEEKLY_LINE}'
        )
    else:
        answer = (
            f'Địa chỉ và giờ phục vụ Thư viện UTH{location}:\n'
            + '\n'.join(f'• Cơ sở {c}: {addresses[c]}.' for c in campuses)
            + f'\n\nGiờ phục vụ chung (theo hướng dẫn LIC 2024/11):\n{WEEKLY_LINES}'
        )
    return result(answer, 'answered', [dir_source, HOURS_SOURCE])
