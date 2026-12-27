"""Questions a signed-in reader asks about their own loans, limit, history, shelf and account."""
import re

from .circulation import format_vnd, list_user_loans, user_summary
from .rag_service import normalize

_WHO = r'(?:toi|minh|em|e|to|tui)'
_LEAD = re.compile(r'^(?:(?:cho|xin|hoi|ad|oi|a|vay|the|thu vien|ban|biet|xem|giup|kiem tra|muon|nho) )*')
_TAIL = re.compile(r'(?: (?:a|ah|nhe|nha|vay|the|ad|nhi|ha|voi|oi|di))+$')

# Each of these is answered by the list of slips, which carries the due dates, slip numbers and buttons.
_SLIPS = re.compile(
    rf'^(?:(?:hom nay |ngay mai )?(?:{_WHO} )?(?:can|phai|den han) tra (?:nhung |cac )?(?:sach|cuon|quyen) nao(?: hom nay| ngay mai)?'
    rf'|(?:{_WHO} )?(?:co )?(?:dang )(?:muon|giu)(?: (?:nhung|cac|cua thu vien))* (?:gi|sach gi|cuon nao|sach nao|cuon gi|quyen nao)(?: (?:khong|ko|the|roi))*'
    rf'|(?:cuon|sach|quyen|tai lieu)(?: sach)? (?:nao|gi)(?: (?:cua )?{_WHO})?(?: (?:dang muon|muon))? (?:sap|gan|sap sua) (?:den|toi|het|qua) han(?: (?:tra|chua|roi))*'
    rf'|(?:{_WHO} )?co (?:sach|cuon|quyen)(?: sach)? (?:nao )?(?:cua {_WHO} )?(?:da |sap |gan )?(?:den|toi|het|bi qua|qua|bi tre|tre) han(?: (?:khong|chua))?'
    rf'|(?:sach|cuon|quyen) nao (?:cua )?{_WHO} (?:bi |da |dang )?(?:qua|tre|het|sap het|sap den) han(?: (?:roi|chua))?'
    rf'|(?:nhung )?(?:sach|cuon) (?:nao )?(?:bi |dang |da )?(?:qua|tre) han(?: cua {_WHO})(?: (?:la gi|la cuon nao))?'
    rf'|(?:{_WHO} )?(?:bi )?(?:qua|tre) han (?:may|bao nhieu) ngay(?: roi)?'
    rf'|(?:cai )?(?:phieu|phieu muon|dang k[iy]|dang k[iy] muon|yeu cau|yeu cau muon|don muon)(?: sach)? (?:cua )?{_WHO}(?: (?:da|duoc|toi|den|the|ra|o|dang|co|thi|gio|hien))* (?:dau|sao|nao|duyet|xong|xu ly|the nao|roi)(?: (?:roi|chua|khong|vay))*'
    rf'|(?:sach|cuon) {_WHO} (?:da )?(?:dang k[iy]|dat|dat muon|dang k[iy] muon)(?: (?:da|co|toi|den|san|duoc))* (?:dau|chua|sao|nao|san chua)(?: (?:roi|chua))*'
    rf'|(?:{_WHO} )?(?:da )?dang k[iy] (?:muon )?(?:nhung |cac )?(?:sach|cuon) (?:nao|gi)(?: roi)?'
    rf'|(?:cai )?(?:phieu|sach|cuon)(?: {_WHO})?(?: (?:da dang k[iy]|dang k[iy]|dat))?(?: cua {_WHO})? (?:giu (?:den|toi) (?:khi nao|bao gio|ngay nao)|(?:khi nao|bao gio|ngay nao|may ngay)(?: (?:nua|thi|la))* (?:het han(?: giu)?|bi huy|tu huy))'
    rf'|(?:huy|bo)(?: (?:giup|cho|ho))?(?: {_WHO})? (?:dang k[iy]|phieu|dat cho|yeu cau)(?: muon)?(?: (?:giup|cho|cua|ho))?(?: {_WHO})?)$')
_WHY = re.compile(rf'^(?:tai sao|vi sao|sao|li do|ly do)(?: ma)?(?: {_WHO})?(?: (?:lai|dang|bi))* ?(?:khong|ko|k|chua)(?: (?:the|cho|duoc|{_WHO}))* (?:muon|dang k[iy](?: muon)?|gia han)(?: (?:them|tiep|sach|cuon (?:nay|do|khac)|no|duoc|dc|gi|nao|nua|vay|the|tren web))*$')
_WHY_RENEW = re.compile(r'^(?=.*\bgia han\b)' + _WHY.pattern.lstrip('^'))
_FINED = re.compile(
    rf'^(?:{_WHO} )?(?:con |dang )*no (?:thu vien |phi |tien phat )bao nhieu(?: tien| phi)?$'
    rf'|^(?:tai sao|vi sao|sao|li do|ly do)(?: ma)? (?:{_WHO} )?(?:lai |bi |phai )*(?:phat|tinh phi|dong phi|dong phat|no phi|no tien|co phi|tru tien|dong tien|nop phat)$'
    rf'|^(?:{_WHO} )?(?:bi )?(?:phat|no)(?: phi| tien)? (?:vi|do) (?:sao|dau|gi|cuon nao|sach nao)$')
_HISTORY = re.compile(
    rf'^(?:(?:lich su|danh sach|nhat ky)(?: (?:cac|nhung))?(?: (?:sach|cuon))?(?: da)? (?:muon|muon tra|giao dich)(?: (?:sach|tra|tra sach))?(?: (?:cua )?{_WHO})?(?: (?:o dau|dau|the nao))?'
    rf'|(?:nhung |cac )?(?:sach|cuon|quyen)(?: sach)? (?:nao )?(?:ma )?{_WHO} (?:da|tung) (?:tra|muon|doc|muon va tra)(?: (?:roi|truoc day|truoc do))?'
    rf'|(?:truoc day |truoc gio |tu truoc den nay )?{_WHO} (?:da |tung |da tung )(?:muon|tra|doc) (?:nhung |cac )?(?:sach|cuon|quyen) (?:nao|gi)(?: (?:roi|truoc day|truoc do))?)$')
_QUOTA = re.compile(
    rf'^(?:{_WHO} )(?:con |co the |co |duoc )*(?:duoc )?(?:muon|dang k[iy])(?: (?:duoc|them|toi da|toi))* (?:may|bao nhieu)(?: (?:cuon|quyen|sach))?(?: (?:nua|sach nua))?$')
_MORE = re.compile(
    rf'^(?:gio |bay gio |hien tai |luc nay )?{_WHO} (?:con |co (?:the )?|duoc )*+(?:muon|dang k[iy])(?: (?:muon|sach|cuon khac))* (?:them|tiep|nua|lai)(?: (?:sach|cuon|cuon khac|cuon nua|sach khac))*(?: (?:duoc|dc))?(?: (?:khong|ko|chua|nua khong))$')
_STILL = re.compile(rf'^(?:{_WHO} )(?:da )?tra (?:sach |het )*(?:cho thu vien )?roi(?: (?:ma|day|nhe|do))*$|^(?:{_WHO} )?(?:da )?tra (?:sach )?(?:cho thu vien )?(?:roi )?(?:ma |nhung )?(?:sao |web |he thong |trang web )*(?:van|lai|con)(?: (?:con|bao|ghi|hien|thay|bi))* (?:no|muon|dang muon|qua han|tre han|chua tra|phi|tinh phi)(?: (?:phi|tien|sach|the|vay))*$')
_SHELF = re.compile(
    rf'^(?:(?:tu sach|ke sach|gio sach|danh sach (?:sach )?(?:da luu|yeu thich)|(?:nhung |cac )?(?:sach|cuon)(?: nao)? {_WHO} (?:da )?(?:luu|danh dau|yeu thich|ghim))(?: (?:cua )?{_WHO})?(?: (?:co gi|co nhung gi|co sach gi|co cuon nao|o dau|dau|gom gi|co may cuon))*'
    rf'|(?:ghi chu)(?: (?:cua )?{_WHO})?(?: (?:o dau|dau|la gi|co gi))?)$')
_ACCOUNT = re.compile(
    rf'^(?:(?:ten )?tai khoan (?:cua )?{_WHO}(?: (?:la|ten|dang dung))* (?:gi|nao|ai)|(?:email|mail|ten|ho ten|ten dang nhap)(?: (?:dang nhap|dang ky|tai khoan))? (?:cua )?{_WHO}(?: (?:tren web|o day))? la gi'
    rf'|{_WHO} (?:dang )?(?:dang nhap|dung) (?:bang |voi )?(?:tai khoan|email|ten)(?: nao| gi)|{_WHO} (?:la ai|ten gi|ten la gi)|(?:ban )?(?:co )?(?:biet|nho) (?:ten )?(?:cua )?{_WHO}(?: (?:la ai|ten gi|ten la gi))?(?: khong)?)$')
_RENAME = re.compile(rf'^(?:{_WHO} )?(?:muon )?(?:doi|sua|thay)(?: lai)? (?:ten|ho ten|email)(?: (?:tai khoan|cua {_WHO}|hien thi|dang nhap))*(?: (?:the nao|o dau|(?:co )?duoc (?:khong|ko)|nhu nao|sao))?$')


def _core(question):
    q = normalize(question)
    return _TAIL.sub('', _LEAD.sub('', q, count=1)) or q


def own_question(question):
    """Which of the reader's own records the question asks for, or None."""
    q, core = normalize(question), _core(question)
    # These two are the questions the others are turned into.
    if len(question) > 120 or '\n' in question.strip() or q in ('toi dang muon nhung sach nao', 'toi dang no bao nhieu phi'):
        return None
    if re.fullmatch(rf'(?:{_WHO} )?(?:xem )?lich su muon(?: tra)?(?: sach)?(?: hoi| trong)? (?:tuan|thang|nam) (?:truoc|nay)', core):
        return 'history'
    if re.fullmatch(rf'(?:quay lai|tro lai|xem lai) (?:danh sach )?(?:sach|cuon|tai lieu) (?:{_WHO} )?dang muon(?: cua {_WHO})?', core):
        return 'slips'
    if re.fullmatch(rf'(?:{_WHO} )?(?:muon )?(?:xem )?(?:danh sach )?sach dang muon va (?:cac )?(?:khoan )?(?:phi|phat|tien phat|phi tre han)(?: cua {_WHO})?', core):
        return 'slips_and_fees'
    return next((name for name, pattern in (
        ('slips', _SLIPS), ('fees', _FINED), ('history', _HISTORY), ('quota', _QUOTA), ('more', _MORE),
        ('why_renew', _WHY_RENEW), ('why', _WHY), ('still', _STILL), ('shelf', _SHELF), ('account', _ACCOUNT), ('rename', _RENAME),
    ) if pattern.match(core) or pattern.match(q)), None)


def _vn(value):
    year, month, day = str(value)[:10].split('-')
    return f'{day}/{month}/{year}'


def _why_blocked(summary):
    parts = []
    if summary['overdue']:
        parts.append(f'còn {summary["overdue"]} cuốn quá hạn')
    if summary['unpaid_fees']:
        parts.append(f'chưa đóng {format_vnd(summary["unpaid_fees"])} phí trễ hạn')
    return ' và '.join(parts)


_NOT_FOR_LOAN = 'tài liệu đó chỉ đọc tại thư viện (luận văn, tạp chí, đĩa), là tài liệu số, hoặc website ghi đã hết bản rỗi.'


def why_not_borrow(limit):
    """For a guest, whose own slips are unknown."""
    return ('**Thường do một trong ba lý do sau:**\n\n'
            '- Bạn còn sách quá hạn hoặc phí trễ hạn chưa đóng.\n'
            f'- Bạn đã giữ đủ {limit} cuốn, tính cả phiếu chờ nhận.\n'
            f'- Cuốn sách không cho mượn: {_NOT_FOR_LOAN}\n\n'
            'Bạn đăng nhập rồi hỏi lại câu này, mình kiểm tra đúng tài khoản của bạn.')


def why_not_renew(summary=None):
    blocked = summary and summary['borrow_block']
    lead = f'**Hiện bạn chưa gia hạn được**, vì {_why_blocked(summary)}.' if blocked else '**Website chỉ gia hạn khi đủ ba điều kiện:**'
    return (f'{lead}\n\n'
            '- Sách chưa quá hạn trả.\n- Cuốn đó chưa gia hạn lần nào.\n- Bạn không còn sách quá hạn và không nợ phí.\n\n'
            + ('Bạn trả sách quá hạn và đóng phí trước nhé.' if blocked else 'Bạn mở **Sách đang mượn** để xem hạn trả và số lần đã gia hạn của từng cuốn. Vẫn vướng thì bạn mang mã phiếu ra quầy.'))


def own_reply(state, name, user):
    """Return (answer, status, suggestions) from the reader's own rows."""
    if name == 'rename':
        return (('**Website chưa cho tự đổi tên hoặc email.** Hai thông tin này dùng để đối chiếu phiếu mượn với thẻ bạn đọc.\n\n'
                'Nếu ghi sai, bạn mang thẻ đến quầy để thủ thư kiểm tra. Mật khẩu thì bạn đổi được trong mục **Tài khoản**.'),
                'answered', ['Đổi mật khẩu tài khoản web thế nào?', 'Liên hệ thư viện để được hỗ trợ ở đâu?'])
    with state.db() as db:
        summary = user_summary(db, user['id'], state.settings)
        if name == 'why_renew':
            return why_not_renew(summary), 'answered', ['Tôi đang mượn những sách nào?', 'Đóng phí trễ hạn ở đâu?']
        if name == 'history':
            data = list_user_loans(db, user['id'], state.settings, status_filter='history', page_size=5)
        if name == 'shelf':
            saved = db.execute('SELECT count(*) FROM study_shelf WHERE user_id=?', (user['id'],)).fetchone()[0]
    if name == 'account':
        return (f'Bạn đang đăng nhập với tên **{user["name"]}**. Email đăng nhập nằm trong mục **Tài khoản**, chỉ mình bạn xem được.',
                'answered', ['Đổi mật khẩu tài khoản web thế nào?'])
    if name == 'shelf':
        held = f'**Bạn đã lưu {saved} cuốn vào Tủ sách.**' if saved else '**Tủ sách của bạn đang trống.**'
        return ((f'{held}\n\nMở **Góc học tập**, chọn **Tủ sách** để xem sách theo bộ sưu tập và sửa ghi chú. '
                'Muốn lưu thêm, bạn bấm **Lưu sách** trên thẻ sách.'), 'answered', ['Tôi đang mượn những sách nào?'])
    if name == 'history':
        if not data['items']:
            return ('Bạn chưa có phiếu nào đã trả hoặc đã hủy.', 'answered', ['Tôi đang mượn những sách nào?'])
        lines = [f'**Bạn có {data["total"]} phiếu đã xong.**' + (' Đây là 5 phiếu gần nhất.' if data['total'] > 5 else ''), '']
        for loan in data['items']:
            when = loan.get('returned_at')
            state_text = (f'đã trả {_vn(when)}' if when else 'đã trả') if loan['status'] == 'returned' else 'đã hủy, sách chưa nhận'
            lines.append(f'- **{loan["book"]["title"]}** (phiếu #{loan["id"]}): {state_text}')
        lines += ['', 'Xem đủ trong **Sách đang mượn**, thẻ **Lịch sử mượn trả**.']
        return '\n'.join(lines), 'answered', ['Tôi đang mượn những sách nào?', 'Tôi đang nợ bao nhiêu phí?']
    limit, held = summary['max_active_loans'], summary['active']
    if summary['borrow_block']:
        return ((f'**Hiện bạn chưa mượn thêm được**, vì {_why_blocked(summary)}.\n\n'
                'Bạn trả sách và đóng phí xong là mượn tiếp được ngay.'), 'answered',
                ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'])
    left = max(0, limit - held)
    if left:
        why = f'\n\nNếu một cuốn vẫn không đăng ký được: {_NOT_FOR_LOAN}' if name == 'why' else ''
        return (f'**Bạn mượn thêm được {left} cuốn.** Bạn đang giữ {held}/{limit} cuốn, tính cả phiếu chờ nhận.{why}', 'answered',
                ['Tôi đang mượn những sách nào?', 'Mượn sách trên website thế nào?'])
    return (f'**Bạn đã giữ đủ {limit} cuốn.** Trả bớt sách hoặc hủy phiếu chờ nhận thì mượn thêm được.', 'answered',
            ['Tôi đang mượn những sách nào?', 'Trả sách ở đâu?'])


def still_owing(user):
    note = 'Bạn mở **Sách đang mượn** để xem phiếu đó đang ghi gì:' if user else 'Bạn đăng nhập, mở **Sách đang mượn** để xem phiếu đó đang ghi gì:'
    return (
        '**Trả sách và đóng phí là hai bước riêng**, nên phiếu vẫn báo nợ khi còn thiếu một bước.\n\n'
        f'{note}\n\n'
        '- Vẫn ghi **Đang mượn**: thủ thư chưa ghi nhận sách đã trả. Bạn mang mã phiếu ra quầy để kiểm tra.\n'
        '- Đã ghi **Đã trả** nhưng còn phí: sách trả trễ, khoản phí chưa đóng.\n\n'
        'Giữ lại biên nhận nếu có, và báo quầy trong ngày để dễ đối chiếu.')

