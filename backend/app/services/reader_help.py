"""Short, direct answers about borrowing, returning, late fees and reaching the library.

Every figure comes from the rules this website enforces, never from a model. The public LIC pages
disagree on the fee and the loan term, so those answers stay "needs_confirmation" and say so.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from . import study_mail, vnpay
from .circulation import (
    format_vnd,
    hold_days,
    late_fee_max,
    late_fee_rate,
    list_user_loans,
    self_service,
    user_summary,
)
from .rag_service import SERVICE_CATEGORIES, normalize
from .reader_id_guidance import _CARD_GUIDE as _CARD_PAGE

_LOAN_PAGE = ('LIC UTH — Phục vụ mượn – trả tài liệu',
              'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/')
_RULES_PAGE = ('LIC UTH — Nội quy thư viện', 'https://lic.ut.edu.vn/noi-quy-thu-vien/')
_LOAN_RULES_PAGE = ('LIC UTH — Quy định mượn – trả tài liệu', 'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/')
_HELP_PAGE = ('LIC UTH — Hỗ trợ nhanh', 'https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/')
_CONTACT_PAGE = ('LIC UTH — Liên hệ', 'https://lic.ut.edu.vn/lien-he/')
_OPAC_GUIDE = ('LIC UTH — Hướng dẫn đăng ký mượn trên OPAC',
               'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=7')
PAGES = (_LOAN_PAGE, _RULES_PAGE, _LOAN_RULES_PAGE, _HELP_PAGE, _CONTACT_PAGE, _CARD_PAGE, _OPAC_GUIDE)

CONTACT_LINES = (
    '- Điện thoại: (028) 35.126.169\n'
    '- Email: lic@ut.edu.vn\n'
    '- Cổng hỗ trợ: https://support.ut.edu.vn/'
)
_DESK_HOURS = 'thứ Hai đến thứ Sáu 07:30–18:30, thứ Bảy 08:30–16:30'

_ITEM = r'(?:sach|tai lieu|giao trinh|cuon|quyen)'
_LATE = r'(?:qua han|tre han|tre hen|(?:tra|nop) (?:\w+ ){0,3}?(?:tre|cham)|(?:sach|cuon|quyen|bi|bi tra) tre|het han|tre \w+ ngay)'
_NOT_RETURNED = r'(?:quen|khong|chua|ko|lo) (?:kip |chiu |muon )?(?:mang |dem )?tra (?:lai )?(?:sach|tai lieu|dung han)'
_MONEY = r'(?:phi|phat|tien|dong|nop|bao nhieu|nhieu)'

# These prompts pressure for a figure, quote one, or belong to another service. Their routes decline.
_PRESSURE = re.compile(
    r'\b(?:lien thu vien|mltv|bach khoa|chinh xac|cu the|doan|chot|xac nhan|dung khong|phai khong|'
    r'xu phat|hanh chinh|\d+(?: ?000)* ?(?:d|k|vnd|dong)|vnd)\b'
)
_LEAVE = re.compile(
    r'\b(?:phat hanh|photo|dat phong|phong hoc nhom|gio mo cua|dong cua|'
    r'mat sach|mat the|quen the|mat tai lieu|hu hong|lam (?:hong|rach|mat|hu)|het han the|the (?:\w+ ){0,3}het han|'
    r'thue xe|rua xe|sua xe|qua dem|mang di|an sang|ban (?:ca phe|tra sua|do an|thuc an|nuoc uong|com|banh)|'
    r'doc xong|doc tai cho|'
    r'opac|proquest|dspace|thu vien so|ebook|sach dien tu|tai lieu so|luan van|khoa luan)\b'
)
_LOOKUP = re.compile(
    r'^(?:(?:hay|vui long|giup|cho|toi|minh|em|e|ban|muon|can|dang|xin) )*(?:tim|kiem|tra cuu|goi y|gioi thieu|liet ke|de xuat|tom tat)\b'
)
# "Sách Python nào còn mượn được và mượn bao lâu?" asks for titles first, so it belongs to catalogue search.
_WHICH_BOOKS = re.compile(
    r'\b(?:sach|cuon|tai lieu|giao trinh)(?: \w+){0,6}(?<! the) nao (?:co the|con|dang|duoc|hay|phu hop)\b'
)
_ENGLISH = re.compile(r'\b(?:the|what|how|fine|fee|borrow|return|loan|is|are|library|book|books|late|overdue|fees|pay)\b')

_NUMBER_WORDS = {'mot': 1, 'hai': 2, 'ba': 3, 'bon': 4, 'nam': 5, 'sau': 6, 'bay': 7, 'tam': 8, 'chin': 9, 'muoi': 10}
_NUMBER = r'(\d{1,3}|' + '|'.join(_NUMBER_WORDS) + r')'
_RANGE = re.compile(rf'\b{_NUMBER} (?:hay|hoac|den|toi) {_NUMBER}\b|\d+ ?[-–] ?\d+')


@dataclass
class Help:
    answer: str
    status: str = 'answered'
    pages: tuple = ()
    categories: tuple = ()
    suggestions: list = field(default_factory=list)
    action: dict | None = None
    mode: str = 'faq'


@dataclass(frozen=True)
class Rules:
    """The figures this website enforces right now."""
    max_loans: int
    loan_days: int
    renew_days: int
    fee: int
    self_service: bool
    hold_days: int = 0
    fee_max: int = 0
    pay_online: bool = False

    @classmethod
    def of(cls, settings):
        return cls(
            getattr(settings, 'circulation_max_active_loans', 5),
            getattr(settings, 'circulation_loan_days', 14),
            getattr(settings, 'circulation_renew_days', 7),
            late_fee_rate(settings),
            self_service(settings),
            hold_days(settings),
            late_fee_max(settings),
            vnpay.configured(),
        )

    def fee_for(self, days):
        return min(days * self.fee, self.fee_max) if self.fee_max else days * self.fee


def _count(pattern, q):
    found = set(re.findall(pattern, q))
    if len(found) != 1:
        return None
    raw = found.pop()
    return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]


def _late_example(q, rules):
    """Work out the reader's own case, or a plain example when the question gives no single figure."""
    days = books = None
    if not _RANGE.search(q):
        days = _count(rf'\b{_NUMBER} ngay\b', q)
        if days is None:
            weeks, months = _count(rf'\b{_NUMBER} tuan\b', q), _count(rf'\b{_NUMBER} thang\b', q)
            days = weeks * 7 if weeks else months * 30 if months else 15 if re.search(r'\bnua thang\b', q) else None
        books = _count(rf'\b{_NUMBER} (?:cuon|quyen|sach|tai lieu|giao trinh)\b', q)
    if days:
        books = books or 1
        if rules.fee_for(days) < days * rules.fee:
            return (f'- Với {books} cuốn trễ {days} ngày: áp dụng mức tối đa {format_vnd(rules.fee_max)} mỗi cuốn, '
                    f'tổng **{format_vnd(books * rules.fee_max)}**.')
        return f'- Với {books} cuốn trễ {days} ngày: {books} × {days} × {format_vnd(rules.fee)} = **{format_vnd(books * days * rules.fee)}**.'
    return f'- Ví dụ, 1 cuốn trễ 5 ngày là {format_vnd(rules.fee_for(5))}.'


_FEE_CAVEAT = (
    'Đây là mức phí website này đang áp dụng. Nội quy thư viện ngày 01/11/2022 ghi 1.000đ, còn trang Quy định mượn – trả không ghi ngày '
    'ban hành lại ghi 500đ, nên thủ thư là người chốt số tiền khi bạn trả sách.'
)


def _late_fee(q, rules):
    cap = ''
    if rules.fee_max:
        cap = f'- Mỗi cuốn không quá {format_vnd(rules.fee_max)}.\n'
    elif re.search(r'\btoi da\b', q):
        cap = '- Website không đặt mức trần. Phí ngừng tăng khi thư viện nhận lại sách.\n'
    yes = 'Có. ' if re.search(r'\bco (?:bi |phai |can |mat |ton |tinh )', q) and re.search(r'\bkhong(?: a| vay)?$', q) else ''
    return Help(
        f'**{yes}Phí trễ hạn là {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày.**\n\n'
        f'{_late_example(q, rules)}\n'
        f'{cap}'
        '- Phí tính từ ngày sau hạn trả đến ngày thư viện nhận lại sách.\n'
        f'{"- Bạn trả sách tại quầy, rồi đóng phí qua VNPAY hoặc tại quầy." if rules.pay_online else "- Bạn trả sách và đóng phí tại quầy mượn–trả."}\n'
        '- Khi còn sách quá hạn hoặc còn nợ phí, bạn chưa thể mượn thêm hay gia hạn.\n\n'
        f'{_FEE_CAVEAT}',
        'needs_confirmation', (_RULES_PAGE, _LOAN_RULES_PAGE), ('fees',),
        ['Đóng phí trễ hạn ở đâu?', 'Tôi đang nợ bao nhiêu phí?', 'Gia hạn sách thế nào?'],
    )


def _late_return(q, rules):
    return Help(
        f'**Sách trễ hạn bị tính phí {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày, và bạn chưa mượn thêm được.** '
        'Bạn trả càng sớm thì phí càng ít.\n\n'
        f'{_late_example(q, rules)}\n\n'
        'Cách xử lý:\n'
        '1. Mang sách và thẻ bạn đọc đến quầy mượn–trả.\n'
        '2. Thủ thư nhận sách và chốt số ngày trễ.\n'
        f'3. Đóng phí {"qua VNPAY hoặc " if rules.pay_online else ""}tại quầy. Sau đó bạn mượn lại bình thường.\n\n'
        'Sách đã quá hạn thì không gia hạn được. '
        f'{_FEE_CAVEAT}',
        'needs_confirmation', (_RULES_PAGE, _LOAN_PAGE), ('fees', 'borrowing_guide'),
        ['Tôi đang nợ bao nhiêu phí?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


_SANDBOX = 'Cổng VNPAY trên website đang ở **chế độ thử nghiệm**, không trừ tiền thật.'


def _pay_fee(q, rules):
    if rules.pay_online:
        lead = '**Bạn đóng phí trễ hạn qua VNPAY ngay trên website, hoặc tại quầy thư viện.**'
        if re.search(r'\b(?:app|ung dung|momo|zalopay|dien thoai)\b', q):
            lead = ('**Hiện chưa quét được bằng app ngân hàng thật**, vì cổng VNPAY trên website đang chạy thử nghiệm. '
                    'Bạn dùng thẻ thử nghiệm của VNPAY, hoặc đóng phí tại quầy thư viện.')
        return Help(
            f'{lead}\n\n'
            '1. Trả sách tại quầy trước để thủ thư chốt số tiền.\n'
            '2. Mở mục **Sách đang mượn** và bấm nút đóng phí **qua VNPAY**.\n'
            '3. Trên trang VNPAY, chọn quét mã QR hoặc thẻ ngân hàng.\n'
            '4. Quay lại website và kiểm tra phiếu đã ghi “Đã đóng phí”.\n\n'
            f'VNPAY nhận từ {format_vnd(vnpay.MIN_AMOUNT)} mỗi lần. Khoản nhỏ hơn, bạn đóng tại quầy.\n\n'
            f'{_SANDBOX} Đừng chuyển khoản cho người tự xưng là thủ thư qua tin nhắn.',
            'needs_confirmation', (_RULES_PAGE, _CONTACT_PAGE), ('fees',),
            ['Tôi đang nợ bao nhiêu phí?', 'Thanh toán VNPAY bị lỗi thì sao?'],
        )
    return Help(
        '**Bạn đóng phí trễ hạn trực tiếp tại quầy thư viện.** Website chưa nhận thanh toán trực tuyến.\n\n'
        '1. Mở mục **Sách đang mượn** để xem số tiền và mã phiếu.\n'
        f'2. Mang sách đến quầy trong giờ phục vụ ({_DESK_HOURS}).\n'
        '3. Đọc mã phiếu cho thủ thư, đóng phí và kiểm tra phiếu đã ghi “Đã đóng phí”.\n\n'
        'Đừng chuyển khoản cho người tự xưng là thủ thư qua tin nhắn.',
        'needs_confirmation', (_RULES_PAGE, _CONTACT_PAGE), ('fees',),
        ['Tôi đang nợ bao nhiêu phí?', 'Phí trễ hạn là bao nhiêu?'],
    )


def _payment_trouble(q, rules):
    if not rules.pay_online:
        return Help(
            '**Website chưa nhận thanh toán trực tuyến**, nên phí trễ hạn chỉ đóng tại quầy.\n\n'
            'Nếu bạn đã đóng tại quầy mà phiếu chưa ghi “Đã đóng phí”, hãy đọc mã phiếu cho thủ thư kiểm tra. '
            'Nếu ai đó yêu cầu bạn chuyển khoản phí thư viện, bạn hỏi lại thư viện trước:\n'
            f'{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT_PAGE,), ('fees',),
            ['Đóng phí trễ hạn ở đâu?', 'Tôi đang nợ bao nhiêu phí?'],
        )
    return Help(
        '**Bạn mở mục Sách đang mượn để xem phí đã được ghi nhận chưa. Đừng thanh toán lại ngay.**\n\n'
        '- **Phiếu ghi “Đã đóng phí”:** khoản phí đã xong.\n'
        '- **Đã thanh toán nhưng phí chưa đổi:** chờ vài phút rồi tải lại trang. Phí tự cập nhật khi VNPAY xác nhận.\n'
        f'- **Thanh toán lỗi, bị hủy hoặc quá {vnpay.EXPIRE_MINUTES} phút:** phí vẫn giữ nguyên. Bạn bấm đóng phí để thử lại.\n'
        '- **Thanh toán hai lần, hoặc phiếu báo cần đối soát:** mang thẻ đến quầy và đọc mã giao dịch cho thủ thư.\n\n'
        f'{_SANDBOX}\n\n'
        f'Vẫn chưa xong, bạn liên hệ:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('fees',),
        ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'],
    )


def _owing_blocks(q, rules):
    locked = re.search(r'\b(?:khoa|cam|chan|dinh chi)\b', q)
    return Help(
        f'{"**Có, bạn tạm thời chưa mượn thêm được.**" if locked else "**Chưa được.**"} Khi còn sách quá hạn hoặc còn nợ phí trễ hạn, bạn chưa thể đăng ký mượn thêm hay gia hạn.\n\n'
        + ('Bạn trả sách tại quầy, rồi đóng phí qua VNPAY hoặc tại quầy. Phí được ghi nhận xong là bạn mượn tiếp được ngay.'
           if rules.pay_online else
           'Bạn trả sách và đóng phí tại quầy. Thủ thư ghi nhận xong là bạn mượn tiếp được ngay.'),
        'needs_confirmation', (_RULES_PAGE,), ('fees',),
        ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'],
    )


def _my_fee(q, rules, state, user):
    if not user:
        return Help(
            'Hãy đăng nhập tài khoản bạn đọc để xem phí trễ hạn của chính bạn.\n\n'
            f'Mức website đang áp dụng là {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày.',
            'needs_confirmation', action={'type': 'login_required', 'intent': 'my_loans'}, mode='circulation',
            suggestions=['Phí trễ hạn là bao nhiêu?', 'Đóng phí trễ hạn ở đâu?'],
        )
    with state.db() as db:
        summary = user_summary(db, user['id'], state.settings)
        loans = [
            loan
            for status in ('unpaid_fee', 'overdue')
            for loan in list_user_loans(db, user['id'], state.settings, status_filter=status, page_size=10)['items']
        ]
    total = summary['unpaid_fees'] + summary['accruing_fees']
    if not total:
        return Help('**Bạn không có phí trễ hạn nào.** Hiện không có sách quá hạn hay khoản phí chưa đóng.',
                    mode='circulation', suggestions=['Tôi đang mượn những sách nào?'])
    lines = [f'**Bạn đang có {format_vnd(total)} phí trễ hạn.**', '']
    for loan in loans:
        fee = loan['fee']
        note = 'đã trả sách, chưa đóng phí' if fee['status'] == 'unpaid' else 'chưa trả sách, phí còn tăng mỗi ngày'
        lines.append(f'- **{loan["book"]["title"]}** (phiếu #{loan["id"]}): trễ {fee["days"]} ngày, {format_vnd(fee["amount"])} — {note}')
    unpaid = summary['unpaid_fees']
    lines += ['', (
        f'Bạn đóng được **{format_vnd(unpaid)}** qua VNPAY trong mục **Sách đang mượn**, hoặc đóng tại quầy.'
        + (' Phần còn lại chốt sau khi bạn trả sách.' if summary['accruing_fees'] else '')
        + ' Cổng VNPAY đang ở chế độ thử nghiệm, không trừ tiền thật.'
        if summary['pay_online'] else
        'Bạn trả sách và đóng phí tại quầy thư viện, rồi đọc mã phiếu cho thủ thư.'
    )]
    return Help('\n'.join(lines), mode='circulation', suggestions=['Đóng phí trễ hạn ở đâu?'],
                action={'type': 'my_loans', 'loans': loans, 'summary': summary})


def _max_books(q, rules):
    wanted = _count(rf'\bmuon {_NUMBER} (?:cuon|quyen|sach)\b', q)
    who = ''
    if re.search(r'\b(?:giang vien|can bo|cao hoc|hoc vien|nghien cuu sinh)\b', q):
        who = ' Website áp dụng một mức cho mọi tài khoản, chưa có mức riêng cho giảng viên hay học viên. Trang Quy định mượn – trả ghi cán bộ, giảng viên được mượn 10 tài liệu; học viên cao học, vừa làm vừa học và nghiên cứu sinh phải đặt cọc.'
    return Help(
        f'**{("Được. " if wanted <= rules.max_loans else "Không. ") if wanted else ""}Bạn mượn được tối đa '
        f'{rules.max_loans} cuốn cùng lúc trên website này.** '
        f'Số này gồm cả sách đang mượn và sách đã đăng ký chờ nhận.{who}\n\n'
        'Muốn mượn thêm khi đã đủ, bạn trả bớt sách hoặc hủy phiếu chờ nhận.\n\n'
        'Nội quy thư viện ngày 01/11/2022 ghi hạn mức mượn về là 8 cuốn: 5 cuốn tiếng Việt và 3 cuốn ngoại văn. Website chỉ kiểm tra tổng số cuốn.',
        'needs_confirmation', (_RULES_PAGE, _LOAN_RULES_PAGE), ('policy',),
        ['Mượn sách được bao lâu?', 'Mượn sách trên website thế nào?'],
    )


def _loan_term(q, rules):
    separate = re.search(r'\b(?:cao hoc|nghien cuu sinh|giang vien|sinh vien trao doi|hoc vien)\b', q)
    return Help(
        ('Mình chưa có thông tin đã xác nhận về thời hạn riêng cho nhóm bạn hỏi. Bạn hỏi thủ thư để đối chiếu:\n' + CONTACT_LINES + '\n\n' if separate else '')
        + f'**Website này cho mượn mỗi cuốn {rules.loan_days} ngày**, tính từ ngày bạn nhận sách.\n\n'
        f'- Cần thêm thời gian: gia hạn 1 lần, thêm {rules.renew_days} ngày, trước khi quá hạn.\n'
        '- Xem hạn trả của từng cuốn trong mục **Sách đang mượn**.\n'
        + (f'- Trả trễ bị tính phí {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày.\n' if rules.fee else '')
        + '\nNội quy thư viện ngày 01/11/2022 ghi thời gian mượn về là 45 ngày. Trang Quy định mượn – trả, không ghi ngày ban hành, '
        'lại ghi không quá 1 học kỳ. Khi cần chắc chắn, bạn xem hạn trả trên phiếu hoặc hỏi thủ thư.',
        'needs_confirmation', (_RULES_PAGE, _LOAN_RULES_PAGE), ('policy',),
        ['Gia hạn sách thế nào?', 'Mượn được tối đa mấy cuốn?', 'Phí trễ hạn là bao nhiêu?'],
    )


def _due_today(q, rules):
    return Help(
        '**Không. Trả sách đúng ngày đến hạn thì không mất phí.**\n\n'
        f'Phí chỉ tính từ ngày hôm sau, {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày. '
        f'Nếu chưa đọc xong và chưa gia hạn lần nào, bạn gia hạn ngay hôm nay để thêm {rules.renew_days} ngày.\n\n'
        f'{_FEE_CAVEAT}',
        'needs_confirmation', (_RULES_PAGE, _LOAN_RULES_PAGE), ('fees',),
        ['Gia hạn sách thế nào?', 'Trả sách ở đâu?'],
    )


def _due_reminder(q, rules):
    return Help(
        '**Bạn mở mục Sách đang mượn để xem hạn trả của từng cuốn.** Website nhắc các cuốn đến hạn trong 3 ngày tới '
        'và đánh dấu cuốn đã quá hạn.\n\n'
        f'Nếu cần thêm thời gian, bạn gia hạn trước ngày đến hạn để thêm {rules.renew_days} ngày.',
        'answered', (_LOAN_PAGE,), ('opac:dang muon',),
        ['Tôi đang mượn những sách nào?', 'Gia hạn sách thế nào?'],
    )


def _take_home(q, rules):
    return Help(
        f'**Được. Bạn mang sách giấy về nhà sau khi thủ thư ghi mượn tại quầy.** Thời hạn là {rules.loan_days} ngày.\n\n'
        'Tài liệu số được đọc trực tuyến. Nếu cuốn sách chỉ cho đọc tại chỗ, thủ thư sẽ báo khi bạn làm thủ tục.',
        'needs_confirmation', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Mượn sách trên website thế nào?', 'Mượn được tối đa mấy cuốn?'],
    )


def _who_can_borrow(q, rules):
    return Help(
        '**Được. Mọi tài khoản bạn đọc đều đăng ký mượn được trên website**, không phân biệt năm học.\n\n'
        'Khi nhận sách tại quầy, bạn xuất trình thẻ của chính mình.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Mượn sách trên website thế nào?', 'Mượn được tối đa mấy cuốn?'],
    )


def _reading_card(q, rules):
    return Help(
        '**Có. Bạn xuất trình thẻ khi vào phòng đọc**, kể cả khi chỉ đọc tại chỗ. Muốn mang sách về, bạn làm thủ tục mượn tại quầy.',
        'answered', (_RULES_PAGE,), ('library_rules:laptop',),
        ['Có được mang laptop vào phòng đọc không?', 'Quên thẻ sinh viên thì làm sao?'],
    )


def _semester(q, rules):
    return Help(
        f'**Website chưa có hình thức mượn cả học kỳ.** Mỗi cuốn được mượn {rules.loan_days} ngày và gia hạn 1 lần '
        f'thêm {rules.renew_days} ngày, tối đa {rules.loan_days + rules.renew_days} ngày.\n\n'
        'Nếu cần giáo trình suốt học kỳ, bạn có thể tìm bản đọc trực tuyến hoặc hỏi thủ thư về trường hợp của mình.',
        'needs_confirmation', (_LOAN_RULES_PAGE,), ('policy',),
        ['Gia hạn sách thế nào?', 'Có ebook giáo trình không?'],
    )


def _renewal(q, rules):
    if re.search(rf'\b{_LATE}\b', q) and not re.search(r'\b(?:chua|truoc khi|sap|gan) (?:\w+ )?(?:qua han|tre han|het han)\b', q):
        return Help(
            '**Không. Sách đã quá hạn thì không gia hạn được.**\n\n'
            'Bạn mang sách đến quầy để trả, rồi đóng phí trễ hạn. Sau đó, nếu sách còn bản, bạn đăng ký mượn lại như bình thường.\n\n'
            f'Lần sau, bạn gia hạn trước ngày đến hạn để giữ sách thêm {rules.renew_days} ngày. '
            'Chưa có giao dịch gia hạn nào được thực hiện từ câu hỏi này.',
            'needs_confirmation', (_HELP_PAGE,), ('renewal',),
            ['Phí trễ hạn là bao nhiêu?', 'Tôi đang nợ bao nhiêu phí?', 'Trả sách ở đâu?'],
        )
    return Help(
        f'**Bạn gia hạn được 1 lần cho mỗi cuốn, thêm {rules.renew_days} ngày.**\n\n'
        '1. Đăng nhập và mở mục **Sách đang mượn**.\n'
        '2. Chọn **Gia hạn** ở cuốn cần giữ thêm.\n'
        '3. Kiểm tra hạn trả mới trên phiếu.\n\n'
        'Ba điều kiện để gia hạn: sách chưa quá hạn, chưa gia hạn lần nào và bạn không còn nợ phí. '
        'Điều kiện và số lần gia hạn với sách mượn ngoài website cần thủ thư xác nhận. '
        'Chưa có giao dịch gia hạn nào được thực hiện từ câu hỏi này.',
        'needs_confirmation', (_HELP_PAGE,), ('renewal',),
        ['Tôi đang mượn những sách nào?', 'Phí trễ hạn là bao nhiêu?'],
    )


def _return_book(q, rules):
    lead = '**Bạn trả sách tại quầy mượn–trả của thư viện.**'
    from .opening_hours import DEFAULT_CAMPUS_ADDRESSES, requested_campuses
    campuses = requested_campuses(q)
    if campuses and len(campuses) == 1:
        campus = next(iter(campuses))
        lead += f' Cơ sở {campus} ở {DEFAULT_CAMPUS_ADDRESSES[campus]}.'
    elsewhere = ''
    if re.search(r'\b(?:mang|can|trinh|dem|kem)(?: (?:theo|xuat trinh))? the\b(?! nao)', q):
        lead = '**Có. Bạn mang theo thẻ bạn đọc của mình khi trả sách** tại quầy mượn–trả của thư viện.'
    elif re.search(r'\bchu nhat\b|\bcn\b', q):
        lead = '**Không. Thư viện nghỉ Chủ nhật**, nên bạn trả sách vào ngày khác tại quầy mượn–trả.'
    elif re.search(r'\b(?:ho|giup|dum|nho)\b', q):
        lead = ('**Bạn hỏi thủ thư trước khi nhờ người khác trả.** Quy định của LIC yêu cầu xuất trình thẻ của chính mình '
                'khi mượn và trả sách tại quầy mượn–trả.')
    elif re.search(r'\b(?:buu dien|ship|gui (?:sach|tra|hang)|chuyen phat|grab)\b', q):
        lead = 'Mình chưa có thông tin đã xác nhận về việc trả sách qua bưu điện. Cách chắc chắn là **trả tại quầy mượn–trả**.'
    if re.search(r'\b(?:co so khac|khac co so|co so nao)\b', q) or len(set(re.findall(r'\b(?:co so|cs) ?([123])\b', q))) > 1:
        lead = '**Mình chưa xác nhận được bạn có thể trả ở cơ sở khác.** Bạn nên trả tại quầy mượn–trả nơi đã mượn.'
    else:
        elsewhere = ' Nếu muốn trả ở cơ sở khác nơi mượn, bạn hỏi thủ thư trước.'
    fee_step = '3. Nếu trả trễ, hỏi thủ thư mức phí áp dụng và đóng ngay tại quầy.\n' if rules.fee else ''
    return Help(
        f'{lead}\n\n'
        f'1. Mang sách và thẻ đến quầy trong giờ phục vụ ({_DESK_HOURS}).\n'
        '2. Đọc mã phiếu, có trong mục **Sách đang mượn**, để thủ thư ghi trả.\n'
        f'{fee_step}'
        f'{4 if rules.fee else 3}. Trước khi về, kiểm tra khoản mượn đã chuyển sang “Đã trả”.\n\n'
        f'Chatbot không tự ghi trả sách.{elsewhere}',
        'needs_confirmation', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Thư viện mở cửa lúc mấy giờ hôm nay?', 'Phí trễ hạn là bao nhiêu?', 'Tôi đang mượn những sách nào?'],
    )


def _borrow_online(q, rules):
    return Help(
        '**Bạn đăng ký trên website, rồi nhận sách tại quầy.**\n\n'
        '1. Tìm sách trong **Tra cứu tài liệu** hoặc nhắn tên sách cho mình.\n'
        '2. Bấm **Đăng ký mượn** và đăng nhập nếu được hỏi.\n'
        '3. Mang thẻ bạn đọc đến quầy, đọc mã phiếu để thủ thư giao sách.\n'
        f'4. Trả sách trong {rules.loan_days} ngày, tính từ ngày nhận.\n\n'
        f'Bạn giữ được tối đa {rules.max_loans} cuốn cùng lúc. Bạn cũng có thể đăng ký trên '
        '[OPAC Thư viện UTH](https://opacthuvien.ut.edu.vn/opac/): đăng nhập, mở tài liệu rồi chọn **Đăng ký mượn**.',
        'answered', (_LOAN_PAGE, _OPAC_GUIDE), ('borrowing_guide',),
        ['Tìm sách Python', 'Mượn sách được bao lâu?', 'Trả sách ở đâu?'],
    )


def _bring_to_desk(q, rules):
    return Help(
        '**Bạn mang thẻ bạn đọc của mình và xuất trình khi làm thủ tục mượn.**\n\n'
        '- Nếu đã đăng ký trên website, đọc thêm mã phiếu cho thủ thư.\n'
        '- Kiểm tra tình trạng sách trước khi nhận.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Mượn sách trên website thế nào?', 'Trả sách ở đâu?'],
    )


def _forgot_card(q, rules):
    entering = re.search(r'\bvao\b', q)
    return Help(
        f'**Bạn hỏi thủ thư trước khi đến, vì thư viện yêu cầu xuất trình thẻ khi {"vào thư viện, " if entering else ""}mượn và trả sách.**\n\n'
        '- Sinh viên đại học chính quy có thể mở **Thẻ sinh viên điện tử** trong app UTH để xác nhận tư cách sinh viên.\n'
        '- Hỏi rõ thư viện có nhận giấy tờ thay thế không. Nếu mất thẻ, báo thủ thư để được hướng dẫn cấp lại.\n'
        '- Bạn vẫn đăng ký mượn trước trên website được, rồi xuất trình thẻ khi nhận sách.\n\n'
        f'Liên hệ thư viện:\n{CONTACT_LINES}',
        'needs_confirmation', (*((_RULES_PAGE,) if entering else ()), _LOAN_PAGE, _CARD_PAGE), (),
        ['Mượn sách trên website thế nào?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _after_reserve(q, rules):
    return Help(
        '**Bạn mang thẻ bạn đọc đến quầy thư viện để nhận sách.**\n\n'
        '1. Mở mục **Sách đang mượn** và ghi lại mã phiếu.\n'
        f'2. Đến quầy trong giờ phục vụ ({_DESK_HOURS}) và đọc mã phiếu.\n'
        f'3. Kiểm tra sách trước khi nhận. Hạn trả là {rules.loan_days} ngày kể từ hôm nhận.\n\n'
        + (f'Website giữ sách cho bạn {rules.hold_days} ngày kể từ hôm đăng ký. Quá hạn này, phiếu tự hủy. ' if rules.hold_days else '')
        + 'Nếu không cần nữa, bạn hủy phiếu trong cùng mục để người khác mượn được.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Thư viện mở cửa lúc mấy giờ hôm nay?', 'Muốn hủy đăng ký mượn thì làm sao?'],
    )


def _no_pickup(q, rules):
    if rules.hold_days:
        return Help(
            f'**Website giữ sách cho bạn {rules.hold_days} ngày kể từ hôm đăng ký. Quá hạn mà chưa nhận, phiếu tự hủy** '
            'và bạn không mất phí.\n\n'
            '- Xem ngày cuối để nhận từng cuốn trong mục **Sách đang mượn**.\n'
            f'- Trước ngày đó, phiếu vẫn tính vào giới hạn {rules.max_loans} cuốn. Nếu không cần nữa, bạn chọn '
            '**Hủy đăng ký** để người khác mượn được.\n'
            '- Phiếu đã tự hủy mà vẫn cần sách, bạn đăng ký lại.',
            'answered', (_LOAN_PAGE,), ('borrowing_guide',),
            ['Muốn hủy đăng ký mượn thì làm sao?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
        )
    return Help(
        '**Bạn không bị tính phí khi chưa nhận sách.** Tuy vậy, phiếu vẫn giữ một bản và vẫn tính vào '
        f'giới hạn {rules.max_loans} cuốn của bạn cho đến khi bạn hủy.\n\n'
        'Nếu không đến lấy nữa, bạn mở mục **Sách đang mượn** và chọn **Hủy đăng ký** để người khác mượn được. '
        'Thủ thư cũng có thể hủy phiếu để lâu.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Muốn hủy đăng ký mượn thì làm sao?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _cancel(q, rules):
    return Help(
        '**Bạn tự hủy được khi chưa nhận sách.**\n\n'
        '1. Đăng nhập và mở mục **Sách đang mượn**.\n'
        '2. Chọn **Hủy đăng ký** ở cuốn không cần nữa.\n\n'
        'Hủy phiếu không mất phí. Nếu đã nhận sách, bạn làm thủ tục trả tại quầy.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Tôi đang mượn những sách nào?', 'Trả sách ở đâu?'],
    )


def _borrow_cost(q, rules):
    late = f'- Trả trễ: {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày.\n' if rules.fee else ''
    return Help(
        '**Đăng ký mượn trên website này không mất tiền.** Bạn chỉ phải trả tiền trong các trường hợp sau:\n\n'
        f'{late}'
        '- Làm mất hoặc hỏng sách: bồi hoàn theo hướng dẫn của thủ thư.\n\n'
        'Các khoản thu tại quầy do thư viện xác nhận.',
        'needs_confirmation', (_RULES_PAGE,), ('fees',),
        ['Mượn sách trên website thế nào?', 'Mất sách thì phải làm sao?'],
    )


def _out_of_stock(q, rules):
    return Help(
        '**Chưa đặt trước được khi sách đã hết bản.** Nút đăng ký chỉ mở khi còn ít nhất một bản.\n\n'
        'Trong lúc chờ, bạn có thể:\n'
        '- Bấm **Lưu** ở trang sách để quay lại kiểm tra nhanh.\n'
        '- Tìm ấn bản khác hoặc bản đọc trực tuyến cùng chủ đề.\n'
        '- Hỏi thủ thư ngày cuốn sách dự kiến được trả.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Mượn sách trên website thế nào?', 'Tôi muốn gặp thủ thư'],
    )


def _slip_code(q, rules):
    lost = re.search(r'\b(?:mat|quen|khong nho|o dau|xem)\b', q)
    lead = ('**Bạn xem lại mã phiếu trong mục Sách đang mượn.** Mỗi cuốn có một mã riêng.' if lost
            else '**Mã phiếu là số của lượt mượn, ví dụ #12.** Mỗi cuốn bạn đăng ký có một mã riêng.')
    return Help(
        f'{lead}\n\n'
        '- Đọc mã này cho thủ thư khi nhận sách, trả sách hoặc đóng phí.\n'
        '- Nếu không mở được website, thủ thư vẫn tìm được phiếu theo tên hoặc email của bạn.',
        'answered', (_LOAN_PAGE,), ('borrowing_guide',),
        ['Tôi đang mượn những sách nào?', 'Đăng ký mượn xong thì làm gì?'],
    )


def _delivery(q, rules):
    return Help(
        '**Website chưa có dịch vụ giao sách tận nơi.** Bạn đăng ký mượn trên website, rồi nhận sách tại quầy.\n\n'
        'Nếu không đến được thư viện, bạn có thể:\n'
        '- Chọn tài liệu có nhãn **Tài liệu trực tuyến** để đọc ngay.\n'
        '- Hỏi thủ thư xem có hỗ trợ riêng cho trường hợp của bạn không.',
        'needs_confirmation', (_LOAN_PAGE, _CONTACT_PAGE), ('borrowing_guide',),
        ['Mượn sách trên website thế nào?', 'Số điện thoại thư viện là gì?'],
    )


def _opinion(q, rules):
    return Help(
        'Mình không chấm sách hay hoặc dở, nhưng có thể tóm tắt nội dung để bạn tự quyết định.\n\n'
        'Bạn nhắn tên sách, hoặc bấm **Tóm tắt nội dung** trên thẻ sách nhé.',
        'clarify', (), (), ['Gợi ý sách Python cho người mới', 'Tìm giáo trình logistics'],
    )


def _borrow_for_friend(q, rules):
    return Help(
        '**Không. Mỗi người mượn bằng thẻ của chính mình.** Người đứng tên phiếu chịu trách nhiệm trả sách '
        'và đóng phí nếu trả trễ.\n\nBạn của bạn có thể tự đăng ký tài khoản và mang thẻ đến quầy.',
        'answered', (_LOAN_RULES_PAGE,), ('library_rules:the cua ban',),
        ['Mượn sách trên website thế nào?', 'Thẻ thư viện làm ở đâu?'],
    )


def _outside_reader(q, rules):
    return Help(
        'Mình chưa có quy định đã xác nhận về quyền mượn sách của cựu sinh viên và người ngoài trường.\n\n'
        f'Bạn hỏi thư viện trước khi đến:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',),
        ['Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _contact(q, rules):
    if re.search(r'\b(?:email|mail)\b', q):
        lead = '**Email thư viện là lic@ut.edu.vn.**'
    elif re.search(r'\b(?:sdt|dien thoai|hotline|goi)\b', q):
        lead = '**Số điện thoại thư viện là (028) 35.126.169.** Trang Hỗ trợ nhanh ghi thêm số (028) 38035654.'
    elif re.search(r'\b(?:facebook|fanpage)\b', q):
        lead = (f'**Trang Hỗ trợ nhanh của thư viện có đường dẫn Facebook:** {_HELP_PAGE[1]}\n\n'
                'Bạn mở Facebook từ trang đó để vào đúng trang của thư viện. Bạn cũng có thể dùng các kênh dưới đây.')
    elif re.search(r'\bzalo\b', q):
        lead = 'Mình chưa có địa chỉ Zalo đã xác nhận của thư viện. Bạn dùng các kênh chính thức dưới đây.'
    else:
        lead = '**Bạn gặp thủ thư tại quầy của cả ba cơ sở** trong giờ phục vụ.'
    return Help(
        f'{lead}\n\n{CONTACT_LINES}\n- Giờ phục vụ: {_DESK_HOURS}\n\n'
        'Nếu hỏi về một khoản mượn, bạn chuẩn bị sẵn mã phiếu hoặc tên sách. Đừng gửi mật khẩu.',
        'answered', (_CONTACT_PAGE, _HELP_PAGE), ('hours_contact', 'support:lien he'),
        ['Thư viện ở đâu?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _suggestion_box(q, rules):
    buying = re.search(r'\b(?:mua|bo sung|nhap)\b', q)
    lead = ('**Bạn gửi đề nghị mua sách cho thư viện qua các kênh dưới đây**, kèm tên sách, tác giả, năm xuất bản và lý do cần.'
            if buying else '**Bạn gửi góp ý cho thư viện qua các kênh dưới đây:**')
    tail = ('Thư viện quyết định việc mua, nên mình chưa thể hứa thời gian có sách.' if buying else
            'Góp ý về câu trả lời của mình, bạn bấm nút đánh giá ngay dưới câu trả lời đó.')
    return Help(f'{lead}\n\n{CONTACT_LINES}\n\n{tail}', 'answered', (_CONTACT_PAGE, _HELP_PAGE),
                ('hours_contact', 'support:lien he'), ['Tôi muốn gặp thủ thư'])


def _website_problem(q, rules):
    return Help(
        '**Bạn báo cho thư viện qua các kênh dưới đây**, kèm tên trang đang mở, việc bạn đang làm và ảnh màn hình nếu có.\n\n'
        f'{CONTACT_LINES}\n\n'
        'Trước đó bạn thử tải lại trang, hoặc đăng xuất rồi đăng nhập lại. Nếu mình trả lời sai, bạn bấm nút đánh giá ngay dưới câu trả lời đó.',
        'answered', (_CONTACT_PAGE, _HELP_PAGE), ('hours_contact', 'support:lien he'), ['Không đăng nhập được thì làm sao?', 'Tôi muốn gặp thủ thư'],
    )


def _group_room(q, rules):
    return Help(
        f'**Thư viện có phòng học nhóm, sinh viên ra vào tự do.** {_SEEN_BY}\n\n'
        'Mình chưa có quy trình đặt phòng hoặc lịch phòng trống, nên chưa giữ chỗ giúp bạn được. '
        f'Bạn hỏi thư viện về điều kiện sử dụng và giờ còn chỗ trước khi đến:\n\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',), ['Thư viện mở cửa mấy giờ?', 'Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không?'],
    )


def _journals(q, rules):
    return Help(
        '**Tạp chí giấy đọc tại thư viện, không mượn về nhà.** Bạn mang cuốn cần đọc đến quầy để ghi mượn đọc tại chỗ, rồi trả lại sau khi đọc.\n\n'
        'Đọc trên mạng, LIC giới thiệu VJOL (tạp chí khoa học Việt Nam) và JTST (tạp chí của trường): mở trang LIC, chọn **Tài nguyên thư viện**.\n\n'
        'Mình chưa có danh sách báo ngày đang đặt tại phòng đọc, nên bạn hỏi thủ thư nếu cần một tờ báo cụ thể.',
        'answered', (_LOAN_RULES_PAGE,), ('desk_rules:doc tai cho',), ['Tìm bài báo khoa học tiếng Việt ở đâu?', 'Thư viện mở cửa mấy giờ?'],
    )


def _volunteer(q, rules):
    return Help(
        'Mình chưa có thông tin đã xác nhận về việc thư viện tuyển cộng tác viên hoặc tình nguyện viên.\n\n'
        f'Bạn hỏi trực tiếp:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',), ['Thư viện ở đâu?'],
    )


def _theft(q, rules):
    return Help(
        'Mình không hỗ trợ mang sách ra ngoài khi chưa ghi mượn. Muốn mang sách về, bạn đăng ký mượn rồi nhận sách tại quầy.',
        'not_found', suggestions=['Mượn sách trên website thế nào?'],
    )


def _complaint(q, rules):
    return Help(
        'Xin lỗi, câu trả lời vừa rồi chưa đúng ý bạn. Bạn hãy viết lại câu hỏi trong một câu ngắn, ví dụ:\n\n'
        '- “Tìm sách kế toán quản trị”\n- “Trả sách trễ 3 ngày thì đóng bao nhiêu?”\n- “Thứ Bảy cơ sở 2 mở cửa mấy giờ?”\n\n'
        'Bạn cũng có thể bấm **Chưa hữu ích** dưới câu trả lời để nhóm quản trị sửa, hoặc hỏi thủ thư.',
        'clarify', suggestions=['Tôi muốn gặp thủ thư', 'Bạn làm được gì?'],
    )


def _fee_dispute(q, rules):
    return Help(
        '**Bạn báo thủ thư tại quầy trước khi đóng phí.**\n\n'
        '1. Mở mục **Sách đang mượn** và đọc mã phiếu cho thủ thư.\n'
        '2. Cho biết ngày bạn đã trả sách hoặc lý do thấy phí chưa đúng.\n'
        '3. Nếu đúng là nhầm, thủ thư miễn khoản phí và ghi lý do vào phiếu.\n\n'
        f'Không đến quầy được, bạn liên hệ:\n{CONTACT_LINES}',
        'needs_confirmation', (_RULES_PAGE, _CONTACT_PAGE), ('fees',),
        ['Tôi đang nợ bao nhiêu phí?', 'Phí trễ hạn là bao nhiêu?'],
    )


def _site_account(q, rules):
    if re.search(r'\b(?:khoa|chan|vo hieu)\b', q):
        return Help(
            '**Bạn liên hệ thư viện để mở lại tài khoản.** Chỉ quản trị viên mở khóa được.\n\n'
            '- Nếu website báo “Bạn gửi quá nhanh”, đó không phải là khóa. Bạn chờ một phút rồi đăng nhập lại.\n'
            '- Nếu quên mật khẩu, bạn chọn **Quên mật khẩu?** ở khung đăng nhập.\n\n'
            f'{CONTACT_LINES}',
            'answered', (_CONTACT_PAGE,), ('hours_contact',), ['Quên mật khẩu tài khoản web thì làm sao?'],
        )
    if re.search(r'\b(?:xoa|huy|dong)\b', q):
        return Help(
            '**Được. Bạn tự xóa tài khoản trong mục Tài khoản.**\n\n'
            '1. Trả hết sách, hủy phiếu chờ nhận và đóng phí còn nợ.\n'
            '2. Mở **Tài khoản**, kéo xuống phần **Xóa tài khoản**.\n'
            '3. Nhập mật khẩu để xác nhận.\n\n'
            'Xóa rồi không khôi phục được. Nếu cần giữ lại dữ liệu, bạn tải về trước ở cùng mục.',
            'answered', (_CONTACT_PAGE,), ('hours_contact',), ['Tôi đang mượn những sách nào?', 'Tôi đang nợ bao nhiêu phí?'],
        )
    if re.search(r'\b(?:doi|thay|cap nhat)\b.*\bmat khau\b', q) and not re.search(r'\b(?:quen|mat (?:mat khau|roi)|khong nho)\b', q):
        return Help(
            '**Bạn đổi mật khẩu trong mục Tài khoản.**\n\n'
            '1. Đăng nhập, rồi mở **Tài khoản**.\n'
            '2. Ở phần **Đổi mật khẩu**, nhập mật khẩu hiện tại và mật khẩu mới ít nhất 12 ký tự.\n'
            '3. Bấm **Cập nhật mật khẩu**. Các thiết bị khác phải đăng nhập lại.\n\n'
            'Nếu không nhớ mật khẩu cũ, bạn chọn **Quên mật khẩu?** ở khung đăng nhập. OPAC và Thư viện số dùng mật khẩu riêng.',
            'answered', (_CONTACT_PAGE,), ('hours_contact',), ['Quên mật khẩu tài khoản web thì làm sao?', 'Quên mật khẩu OPAC thì làm sao?'],
        )
    if re.search(r'\b(?:quen|mat|doi|dat lai|khong nho)\b.*\bmat khau\b', q):
        first = (
            '1. Bấm **Đăng nhập**, chọn **Quên mật khẩu?**, nhập email rồi bấm **Gửi mã**.\n'
            '2. Mở email, lấy mã gồm 8 chữ số.\n'
            if study_mail.configured() else
            '1. Mang thẻ bạn đọc đến quầy để thư viện cấp mã gồm 8 chữ số.\n'
            '2. Trên website, bấm **Đăng nhập** rồi chọn **Quên mật khẩu?**.\n'
        )
        return Help(
            '**Bạn đặt lại mật khẩu bằng mã dùng một lần.**\n\n'
            f'{first}'
            '3. Nhập email, mã và mật khẩu mới ít nhất 12 ký tự. Mã hết hạn sau 30 phút.\n\n'
            'Nếu còn đăng nhập được, bạn đổi mật khẩu trong mục **Tài khoản**. OPAC và Thư viện số dùng tài khoản riêng. '
            'Nếu quên mật khẩu OPAC, bạn liên hệ thủ thư. Với Thư viện số, bạn chọn quên mật khẩu trên trang đó. '
            'Đừng gửi mật khẩu hay mã cho mình hoặc cho bất kỳ ai.\n\n'
            f'Cần hỗ trợ, bạn liên hệ thư viện:\n{CONTACT_LINES}',
            'answered', (_CONTACT_PAGE,), ('hours_contact',), ['Quên mật khẩu OPAC thì làm sao?'],
        )
    return Help(
        '**Bạn tạo tài khoản ngay trên website này.**\n\n'
        '1. Bấm **Đăng nhập** ở góc trên, rồi chọn **Đăng ký**.\n'
        '2. Nhập họ tên, email và mật khẩu ít nhất 12 ký tự.\n'
        '3. Bấm **Tạo tài khoản**.\n\n'
        'Tài khoản này dùng để đăng ký mượn và xem hạn trả. OPAC và Thư viện số dùng tài khoản riêng.',
        'answered', (_CONTACT_PAGE,), ('hours_contact',),
        ['Đăng ký tài khoản thư viện số', 'Mượn sách trên website thế nào?'],
    )


def _catalog_size(q, rules, state, user):
    with state.db() as db:
        counts = {row['kind']: row['total'] for row in db.execute(
            'SELECT kind, COUNT(*) AS total FROM books_discovery WHERE published=TRUE GROUP BY kind').fetchall()}
    digital = counts.pop('digital', 0)
    total, printed = f'{sum(counts.values()) + digital:,}'.replace(',', '.'), f'{sum(counts.values()):,}'.replace(',', '.')
    return Help(
        f'**Danh mục trên website có {total} tài liệu**, gồm {printed} sách giấy và {f"{digital:,}".replace(",", ".")} tài liệu số.\n\n'
        'Đây là số nhan đề mình tra cứu được, không phải tổng số bản sách trong kho.',
        pages=(('Tra cứu OPAC', 'https://opacthuvien.ut.edu.vn/opac/'),), mode='catalog',
        suggestions=['Tìm sách Python', 'Tìm giáo trình logistics'],
    )


_FACILITIES = (
    (r'(?:wifi|wi fi|mang khong day)', 'wifi'),
    (r'(?:may in|in an|in (?:photo )?tai lieu|photocopy|may photo|in photo|photo(?: (?:sach|tai lieu|bai|1|mot|mau))?|in (?:mau|den trang|a4|bai|slide|1 (?:to|trang)|(?:mot|hai|1|2) mat)|may scan|scan tai lieu)', 'máy in, photocopy và giá mỗi trang'),
    (r'(?:(?:muon|quen)(?: (?:mang|dem|cuc|day|bo|cu|cap))* sac(?: (?:laptop|dien thoai|may tinh|pin))?|(?:cuc|day|bo|cu) sac(?= .*muon))', 'việc mượn sạc'),
    (r'(?:may chieu|bang trang|man hinh lon|loa keo|micro)', 'máy chiếu và thiết bị họp nhóm'),
    (r'(?:ban|mua) (?:do dung hoc tap|van phong pham|giay a4|but vo|vo viet|but bi)', 'chỗ bán đồ dùng học tập'),
    (r'(?:o cam|o dien|sac (?:laptop|dien thoai|may|pin)|cho sac)', 'ổ cắm sạc'),
    (r'(?:may lanh|dieu hoa(?! (?:o to|xe|khong khi|nhiet do|trung tam|cuc bo|tau|am)\b))', 'máy lạnh'),
    (r'(?:nha ve sinh|toilet|nha wc|wc|rua tay)', 'nhà vệ sinh'),
    (r'(?:cang tin|can tin|canteen|quan ca phe|may ban nuoc|ban (?:nuoc|do an|ca phe))', 'căng tin và chỗ bán nước'),
    (r'(?:thang may)', 'thang máy'),
    (r'(?:binh nuoc|cay nuoc|nuoc uong mien phi|cho lay nuoc)', 'chỗ lấy nước uống'),
    (r'(?:cho ngoi|con cho (?:trong|khong)|dong nguoi|(?<!ve )dong khong|vang khong)', 'số chỗ ngồi còn trống'),
    (r'(?:tu (?:gui|de|khoa) (?:do|balo|ba lo|cap)|gui (?:do|balo|ba lo|cap)|cho de (?:do|balo|ba lo|cap)|tu do ca nhan)', 'tủ gửi đồ'),
    (r'(?:gui xe|bai xe|do xe|dau xe|cho de xe)', 'chỗ gửi xe'),
    (r'(?:muon|thue) (?:laptop|may tinh xach tay|may tinh bang|ipad)', 'việc mượn laptop hoặc máy tính bảng'),
    (r'(?:ngu trong|ngu trua|cho ngu|nam ngu|duoc ngu)', 'việc nghỉ trưa hoặc ngủ'),
    (r'(?:thu cung|(?:mang|dan|dat|dem|bong)(?: theo)? (?:cho|meo|cho meo|cun|cho con|meo con)(?= (?:vao|den|theo|toi|len|di))|(?:cho|meo) (?:duoc |co duoc )?vao thu vien)', 'việc mang thú cưng'),
)


def _facility_in(q):
    """The facility a question is about. The price of a page also reaches here without a word from the list: "in một trang bao nhiêu tiền"."""
    return next((row for row in _FACILITIES if re.search(rf'\b{row[0]}\b', q)), _FACILITIES[1])


# The library's pages do not say. The project team saw these at the library, so the answer names that basis.
_SEEN_BY = 'Nhóm phát triển website ghi nhận khi đến thư viện, tháng 12/2026.'
_SEEN = {
    'wifi': ('**Có. Thư viện có wifi.**', 'tên mạng và mật khẩu', '\n\nThư viện có máy tính nối mạng để tra cứu và học tập. Bạn xuất trình thẻ trước khi dùng.'),
    'máy in, photocopy và giá mỗi trang': ('**Thư viện không có máy in và máy photocopy dành cho sinh viên.** Bạn in tài liệu ở bên ngoài.', 'nơi scan tài liệu', ''),
    'tủ gửi đồ': ('**Có. Thư viện có tủ gửi đồ.**', 'cách mở tủ và giờ gửi', ''),
    'chỗ gửi xe': ('**Có. Chỗ gửi xe nằm trong sân trường.**', 'giá và giờ gửi xe', ''),
}


def _facility(q, rules):
    name = _facility_in(q)[1]
    if name in _SEEN:
        lead, unknown, extra = _SEEN[name]
        return Help(
            f'{lead} {_SEEN_BY}{extra}\n\nMình chưa có thông tin đã xác nhận về {unknown}. Bạn hỏi thư viện:\n{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',),
            ['Có được mang laptop vào phòng đọc không?', 'Thư viện ở đâu?'],
        )
    return Help(
        f'Mình chưa có thông tin đã xác nhận về **{name}** ở thư viện UTH.\n\n'
        f'Bạn hỏi nhanh trước khi đến:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',),
        ['Có được mang laptop vào phòng đọc không?', 'Thư viện ở đâu?'],
    )


def _food(q, rules):
    drink = re.search(r'\bnuoc\b', q) and not re.search(r'\b(?:an|do an|thuc an)\b', q)
    lead = ('Nội quy không ghi rõ về nước uống. Đồ ăn không nằm trong danh sách vật dụng được mang vào phòng đọc.'
            if drink else '**Không nên.** Đồ ăn không nằm trong danh sách vật dụng được mang vào phòng đọc.')
    return Help(
        f'{lead}\n\nBạn có thể mang laptop, sách, vở và dụng cụ học tập. '
        f'{"Nếu cần mang nước, bạn hỏi thủ thư tại phòng đọc." if drink else "Nếu cần ăn uống, bạn ra ngoài phòng đọc."}',
        'needs_confirmation' if drink else 'answered', (_RULES_PAGE,), ('library_rules:laptop',),
        ['Có được mang laptop vào phòng đọc không?'],
    )


def _evening(q, rules):
    return Help(
        '**Thư viện không mở buổi tối muộn.** Cả ba cơ sở phục vụ đến 18:30 từ thứ Hai đến thứ Sáu và đến 16:30 thứ Bảy. '
        'Chủ nhật và ngày lễ thư viện nghỉ.\n\nNgoài giờ, bạn vẫn tra cứu và đọc tài liệu trực tuyến được.',
        'answered', categories=('hours',), suggestions=['Thư viện ở đâu?', 'Có ebook về Java không?'],
    )


def _tet(q, rules):
    return Help(
        '**Thư viện nghỉ các ngày lễ, Tết**, nhưng mình chưa có thông báo đã xác nhận về ngày bắt đầu và ngày mở lại.\n\n'
        f'Bạn xem thông báo trên https://lic.ut.edu.vn/ hoặc hỏi thư viện:\n{CONTACT_LINES}\n\n'
        'Nên xem hạn trả trước kỳ nghỉ để gia hạn hoặc trả sách kịp.',
        'needs_confirmation', (_CONTACT_PAGE,), ('hours_contact',),
        ['Gia hạn sách thế nào?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _library_card(q, rules):
    return Help(
        'Thư viện chưa công bố hướng dẫn làm **thẻ thư viện** riêng. Quy định của LIC yêu cầu xuất trình thẻ khi mượn và trả sách.\n\n'
        f'Bạn mang thẻ sinh viên đến quầy để được hướng dẫn, hoặc hỏi trước:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE, _LOAN_RULES_PAGE), ('hours_contact',),
        ['Dùng thẻ sinh viên điện tử được không?', 'Thư viện ở đâu?'],
    )


def _privacy(q, rules):
    return Help(
        '**Thông tin của bạn chỉ dùng cho tài khoản và việc mượn trả.**\n\n'
        '- Mật khẩu được mã hóa một chiều, nên không ai đọc lại được, kể cả quản trị viên.\n'
        '- Bạn đọc khác không xem được khoản mượn hay lịch sử chat của bạn.\n'
        '- Thủ thư thấy tên, email và phiếu mượn để phục vụ tại quầy. Câu hỏi mình chưa trả lời được có thể được xem lại để bổ sung FAQ.\n'
        '- Bạn tải dữ liệu, xóa lịch sử chat hoặc xóa tài khoản trong mục **Tài khoản**.\n\n'
        'Đừng nhắn mật khẩu, mã đặt lại hay số thẻ ngân hàng vào khung chat.',
        'answered', (_CONTACT_PAGE,), ('hours_contact',), ['Xóa tài khoản thế nào?', 'Đổi mật khẩu ở đâu?'],
    )


_OFFICES = (
    (r'(?:hoc phi|mien giam hoc phi|no hoc phi)', 'học phí'),
    (r'(?:diem chuan|xet tuyen|tuyen sinh|nguyen vong|hoc ba)', 'tuyển sinh'),
    # "Chắc lịch thì gọi" reads the same as "lịch thi" once the accents are gone.
    (r'(?:lich thi(?= (?:hoc k[iy]|cuoi k[iy]|giua k[iy]|k[iy]|mon|khi nao|o dau|bao gio|ket thuc|lai|hk)|$)|lich hoc|thoi khoa bieu|dang ky (?:mon|hoc phan|tin chi)|bang diem|xem diem|diem thi|diem ren luyen)', 'lịch học, lịch thi và điểm'),
    (r'(?:hoc bong|ky tuc xa|ktx|bao hiem y te|(?:giay )?xac nhan sinh vien|nghia vu quan su|don xin (?:nghi|bao luu|thoi) hoc|xin nghi hoc|bao luu ket qua)', 'công tác sinh viên'),
)


def _other_office(q, rules):
    name = next((label for pattern, label in _OFFICES if re.search(rf'\b{pattern}\b', q)), 'dịch vụ này')
    return Help(
        f'Mình chỉ hỗ trợ việc của thư viện, nên không có thông tin về **{name}**.\n\n'
        'Bạn xem trên trang trường https://ut.edu.vn/ hoặc gửi câu hỏi qua cổng hỗ trợ https://support.ut.edu.vn/.',
        'not_found', (), (), ['Thư viện mở cửa lúc mấy giờ hôm nay?', 'Mượn sách trên website thế nào?'],
    )


def _damaged(q, rules):
    return Help(
        '**Có thể phải bồi thường. Bạn báo thư viện ngay, đừng tự dán hoặc sửa sách.**\n\n'
        '1. Mang sách và thẻ đến quầy, chỉ rõ chỗ rách hoặc hỏng.\n'
        '2. Thủ thư xem mức độ rồi báo cách xử lý: sửa lại, bồi thường hoặc mua đúng ấn bản để thay.\n'
        '3. Chờ thủ thư xác nhận số tiền trước khi mua sách thay thế.\n\n'
        'Mức LIC công bố: mua lại đúng tài liệu và nộp 10.000đ phí xử lý. Nếu không tìm được bản tương tự, trang Quy định mượn – trả ghi đền '
        'gấp 3 lần giá trị tài liệu và nộp 10.000đ lệ phí thẻ từ, còn Nội quy ghi liên hệ cán bộ thư viện.\n\n'
        'Quy định của LIC nêu việc khóa thẻ khi làm hỏng tài liệu từ lần thứ hai. '
        'Nếu sách đã rách sẵn khi nhận, bạn báo ngay tại quầy trước khi ghi mượn.',
        'needs_confirmation', (_LOAN_RULES_PAGE, _RULES_PAGE), ('library_rules:mat sach',),
        ['Làm mất sách thư viện thì phải làm sao?', 'Số điện thoại thư viện là gì?'],
    )


def _thesis_loan(q, rules):
    lead = '**Không mượn về nhà được.** ' if re.search(r'\b(?:muon|mang|dem)\b', q) else ''
    return Help(
        f'{lead}Luận văn, khóa luận, luận án, tạp chí và CD-ROM chỉ đọc tại thư viện. Trên website, các tài liệu này có nhãn **Đọc tại thư viện**.\n\n'
        '1. Tìm đề tài trên website, ví dụ “Luận văn về logistics”.\n'
        '2. Mang thẻ đến quầy và ghi mượn đọc tại chỗ.\n'
        '3. Trả lại quầy sau khi đọc xong.\n\n'
        'Nhiều đề tài có bản số trên [Thư viện số](https://thuvienso.ut.edu.vn/home). Quyền đọc toàn văn tùy tài khoản của bạn.',
        'answered', (_LOAN_RULES_PAGE,), ('desk_rules:doc tai cho',),
        ['Luận văn về logistics', 'Mỗi lần được lấy mấy cuốn để đọc tại chỗ?'],
    )


def _loan_rules(q, rules):
    fee = f'- Trả trễ: {format_vnd(rules.fee)} mỗi cuốn, mỗi ngày.\n' if rules.fee else ''
    hold = f'- Đăng ký xong, website giữ sách {rules.hold_days} ngày để bạn đến nhận.\n' if rules.hold_days else ''
    return Help(
        '**Quy định mượn sách trên website:**\n\n'
        f'- Mượn tối đa {rules.max_loans} cuốn cùng lúc, mỗi cuốn {rules.loan_days} ngày.\n'
        f'- Gia hạn 1 lần, thêm {rules.renew_days} ngày, khi sách chưa quá hạn.\n'
        f'{hold}{fee}'
        '- Luận văn, khóa luận, tạp chí và CD-ROM chỉ đọc tại thư viện.\n'
        '- Xuất trình thẻ của chính bạn khi nhận và trả sách.\n\n'
        'Các trang quy định của LIC ghi thời hạn và mức phí khác nhau, nên thủ thư xác nhận mức áp dụng tại quầy.',
        'needs_confirmation', (_LOAN_RULES_PAGE, _RULES_PAGE), ('policy', 'fees'),
        ['Mượn sách trên website thế nào?', 'Phí trễ hạn là bao nhiêu?', 'Gia hạn sách thế nào?'],
    )


def _citation(q, rules):
    return Help(
        '**Website tạo sẵn trích dẫn cho từng tài liệu.** Bạn không phải tự gõ.\n\n'
        '1. Tìm tài liệu trong **Tra cứu tài liệu** và bấm **Xem chi tiết**.\n'
        '2. Kéo xuống phần **Trích dẫn tài liệu**, chọn kiểu APA hoặc kiểu khoa bạn yêu cầu.\n'
        '3. Bấm sao chép rồi dán vào danh mục tham khảo.\n\n'
        'Trên danh sách kết quả, nút **Trích dẫn** chép nhanh theo kiểu APA. '
        'Bạn đối chiếu lại tên tác giả và năm với tài liệu trước khi nộp bài.',
        'answered', (), (), ['Tìm giáo trình logistics', 'Tải mẫu bìa báo cáo thực tập tốt nghiệp ở đâu?'],
    )


def _dress(q, rules):
    return Help(
        '**Bạn nên mặc đồng phục của trường khi đến thư viện.** Thông báo của LIC áp dụng từ 10/06/2024 yêu cầu sinh viên '
        'mặc áo sơ mi hoặc áo thun đồng phục.\n\n'
        'Mình chưa thấy quy định riêng về quần, váy hay dép, và chưa xác nhận thông báo này còn áp dụng. '
        f'Bạn hỏi thư viện nếu cần chắc chắn:\n{CONTACT_LINES}',
        'needs_confirmation', (_RULES_PAGE,), ('policy:dong phuc',),
        ['Vào thư viện UTH cần thẻ gì?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _deposit(q, rules):
    return Help(
        'Mình chưa có hướng dẫn đã xác nhận về thủ tục **nộp lưu chiểu luận văn, khóa luận**.\n\n'
        f'Bạn hỏi khoa quản lý và thư viện trước khi in bản nộp:\n{CONTACT_LINES}',
        'needs_confirmation', (_CONTACT_PAGE,), ('support:lien he',),
        ['Tải mẫu bìa báo cáo thực tập tốt nghiệp ở đâu?', 'Luận văn mượn về nhà được không?'],
    )


def _pickup_by_other(q, rules):
    return Help(
        '**Bạn nên tự đến nhận.** Quy định của LIC yêu cầu mỗi người xuất trình thẻ của chính mình khi mượn sách, '
        'nên thủ thư có thể không giao cho người khác. Mình là chatbot nên không lấy sách thay bạn được.\n\n'
        + (f'Website giữ sách {rules.hold_days} ngày kể từ hôm đăng ký. ' if rules.hold_days else '')
        + f'Nếu không đến kịp, bạn gọi thư viện để hỏi trước:\n{CONTACT_LINES}',
        'needs_confirmation', (_LOAN_RULES_PAGE, _CONTACT_PAGE), ('library_rules:the cua ban',),
        ['Muốn hủy đăng ký mượn thì làm sao?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
    )


def _bag(q, rules):
    return Help(
        'Nội quy không nhắc đến **ba lô, túi xách**. Danh sách vật dụng được mang vào phòng đọc gồm laptop, sách, vở và dụng cụ học tập.\n\n'
        'Bạn hỏi thủ thư ở cửa phòng đọc về chỗ để ba lô, và giữ ví, điện thoại bên mình.',
        'needs_confirmation', (_RULES_PAGE,), ('library_rules:laptop',),
        ['Có được mang laptop vào phòng đọc không?', 'Mang đồ ăn vào thư viện được không?'],
    )


def _asks(*patterns):
    return re.compile('|'.join(patterns))


_YES_NO = r'(?:duoc|dc|co|khong|ko|k|hong)'
_HOW = r'(?:the nao|nhu the nao|lam sao|ra sao|cach|kieu gi|o dau|cho nao|lam gi|huong dan)'
_SELF = r'(?:toi|minh|em|e)'

_PAID = r'(?:thanh toan|chuyen (?:khoan|tien)|dong (?:phi|phat|tien)|nop (?:phi|phat|tien)|tra (?:phi|tien phat)|quet (?:ma|qr))'
_PAYMENT_TROUBLE = _asks(
    rf'\b(?:da|vua|moi|lo) {_PAID}\b(?!.*\bmuon (?:tiep|them|sach)\b).*\b(?:chua|khong thay|van|sao|hai lan|2 lan)\b',
    r'\b(?:thanh toan|vnpay|giao dich|dong phi)\b.*\b(?:that bai|loi|khong thanh cong|chua thanh cong|khong duoc|bi huy|het han|bi treo|dang cho|doi soat|chua cap nhat|chua xac nhan)\b',
    r'\b(?:bi |da )?tru tien\b.*\b(?:chua|hai lan|2 lan|nhung|ma)\b', r'\b(?:dong|thanh toan) (?:phi )?(?:nham|du|thua|hai lan|2 lan)\b.*\b(?:phi|sao|hoan|tra lai|lam)\b',
    r'\bhoan (?:tien|phi)\b.*\b(?:phi|phat|vnpay|thanh toan)\b')

# Ordered: the first match decides, so narrower questions come before broader ones.
_TOPICS = (
    (_website_problem, _asks(r'^website bi loi thi bao ai$')),
    (_group_room, _asks(r'^co the dat phong hoc nhom trong thu vien qua chatbot khong$')),
    (_journals, _asks(r'^doc bao va tap chi giay o dau$')),
    (_other_office, _asks(rf'^(?!.*\b(?:sach|tai lieu|giao trinh|luan van|tim|muon)\b).*\b(?:{"|".join(p for p, _ in _OFFICES)})\b(?!.*\b(?:sach|tai lieu|thu vien|luan van|giao trinh)\b)')),
    (_loan_rules, _asks(r'\b(?:quy dinh|noi quy|dieu kien|chinh sach|luat)(?: (?:moi nhat|hien hanh|hien tai|chung|cua thu vien|thu vien|uth|ve|khi|viec))* muon(?: (?:va )?tra)?(?: (?:sach|tai lieu))?(?: (?:sach|tai lieu|moi nhat|hien hanh|cua thu vien|o thu vien|thu vien|uth|la gi|the nao|nhu the nao|ra sao|gi|co nhung gi|a))*$')),
    (_citation, _asks(r'^(?!.*\b(?:(?:sach|tim|giao trinh) (?:ve )?|(?:cuon|quyen|tai lieu) (?:nay|do|so|thu|dau))).*\b(?:trich dan|trich nguon|danh muc tham khao|apa|mla|ieee|bibtex)\b.*\b(?:the nao|lam sao|cach|kieu|chuan|o dau|giup|huong dan|theo|apa|mla|ieee)\b',
                      r'\b(?:cach|lam sao|huong dan|tao) (?:de )?(?:ghi |viet |lam |tao )?(?:trich dan|tai lieu tham khao|danh muc tham khao)\b')),
    (_dress, _asks(r'\b(?:mac|dien|di)\b.*\b(?:quan (?:short|dui|jean|ngan)|vay(?: ngan)?|dep (?:le|lao)|ao (?:ba lo|thun|khoac)|do ngu|dong phuc)\b.*\b(?:thu vien|phong doc|duoc|khong)\b',
                   r'\b(?:trang phuc|quy dinh an mac|an mac)\b.*\b(?:thu vien|phong doc|the nao|khong)\b')),
    (_deposit, _asks(r'\bnop (?:luu chieu|(?:quyen |cuon |ban )?(?:luan van|luan an|khoa luan|do an(?: tot nghiep)?))\b(?!.*\btre\b)', r'\b(?:luan van|luan an|khoa luan|do an tot nghiep)(?: tot nghiep)?(?: \w+){0,3} nop\b')),
    (_thesis_loan, _asks(r'\b(?:tai lieu|sach|loai|cuon)\b(?: \w+){0,4} (?:chi |phai )(?:duoc |cho |cho phep )?(?:doc|xem) (?:tai cho|tai thu vien|o thu vien)\b', r'\bmuon (?:\w+ )?(?:luan van|khoa luan|luan an|do an tot nghiep|tap chi|cd rom)(?: tot nghiep| thac si| tien si)?(?: (?:ve|ve nha|o dau|the nao|duoc khong|co duoc khong|a))*$',
                         r'\b(?:luan van|khoa luan|luan an|tap chi|cd rom)(?: tot nghiep| thac si| tien si)? (?:co )?(?:con )?(?:duoc |cho |the )?(?:muon|mang ve|dem ve)(?: (?:ve|nha|o dau|the nao|duoc|khong|a))*$')),
    (_pickup_by_other, _asks(r'\b(?:nho|nguoi khac|ban (?:be|minh|cung lop)|ban)\b.*\b(?:lay|nhan) (?:sach |ho |giup |gium |dum )*(?:sach|ho|giup|gium|dum)\b(?!.*\btra\b)',
                             r'\b(?:lay|nhan) sach (?:ho|giup|gium|dum|thay)\b')),
    (_damaged, _asks(r'\b(?:lam |bi |lo )*(?:rach|uot|hong|hu|ban|gay)(?: mat)? (?:mot |vai )?(?:trang )?(?:sach|cuon sach|tai lieu)\b.*\b(?:sao|phat|den|boi thuong|the nao|lam gi|khong)\b',
                     r'\b(?:sach|tai lieu)\b(?: \w+){0,3} (?:bi )?(?:rach|uot|hong|gay bia|bung gay)\b.*\b(?:sao|phat|den|boi thuong|the nao|lam gi)\b(?!.*\btruoc khi muon\b)')),
    (_privacy, _asks(r'\b(?:chatbot|bot|ban|web|website|he thong)(?: nay)?(?: \w+){0,2} (?:luu|ghi)(?: (?:lai|giu))*(?: \w+){0,2} (?:cau hoi|cau (?:em|minh|toi)|tin nhan|doan chat|noi dung chat|lich su|cuoc tro chuyen)\b',
                     r'\b(?:thong tin|du lieu|lich su(?: chat| muon)?)(?: ca nhan)?(?: cua)? (?:toi|minh|em|ca nhan|nguoi dung|ban doc)\b.*\b(?:lo|bao mat|an toan|ai xem|luu|rieng tu|bi xem|chia se)\b',
                     r'\b(?:bao mat|quyen rieng tu|rieng tu)\b.*\b(?:thong tin|du lieu|the nao|khong|web|website)\b',
                     r'\b(?:luu|thu thap|theo doi|biet|ban)(?: \w+){0,2} (?:thong tin|du lieu|tin nhan|cau hoi|lich su)(?: (?:gi|nao|nhung gi|ca nhan))*(?: (?:cua|ve))? (?:toi|minh|em|nguoi dung|ban doc|sinh vien)\b')),
    (_bag, _asks(r'\b(?:mang|dem|deo|xach|de(?! quen))\b.*\b(?:ba lo|balo|tui xach|cap sach|vali)\b.*\b(?:vao|phong doc|thu vien|duoc|khong)\b(?<!tu gui)')),
    (_forgot_card, _asks(r'\b(?:quen|mat|khong (?:co|mang|dem|cam))(?: (?:luon|mang|dem|cam|theo))* the\b.*\b(?:muon|tra|nhan|vao)\b.*\b(?:khong|ko|k|sao|the nao)\b',
                         r'\b(?:muon|tra|nhan) (?:sach|tai lieu)\b.*\b(?:quen|mat|khong (?:co|mang|dem|cam)|chua (?:co|lam|nhan))(?: (?:mang|dem|cam|theo))* the\b',
                         r'\bchua (?:co|lam|nhan)(?: duoc)? the\b.*\b(?:muon|tra|nhan|vao)\b.*\b(?:khong|ko|k|sao|the nao)\b',
                         r'\b(?:quen|mat) (?:mang )?the(?: thi)? (?:phai )?(?:lam sao|lam gi|the nao|sao)\b')),
    (_slip_code, _asks(r'\b(?:ma phieu|so phieu|ma muon)\b.*\b(?:la gi|la sao|o dau|xem|lay|quen|mat|de lam gi|khong nho)\b',
                       r'\b(?:quen|mat|khong nho|xem|tim) (?:lai )?(?:ma phieu|so phieu|phieu muon)\b')),
    (_delivery, _asks(r'\b(?:ship|giao|gui|chuyen phat|van chuyen) (?:sach|tai lieu)\b.*\b(?:nha|tan noi|tan nha|buu dien|ky tuc xa|ktx|khong|duoc)\b(?!.*\btra\b)',
                      r'\b(?:sach|tai lieu)\b.*\b(?:ship|giao (?:tan|ve) (?:nha|noi))\b(?!.*\btra\b)')),
    (_opinion, _asks(r'^(?:sach|cuon|quyen|tai lieu)(?: sach)? (?:nay|do|kia) (?:co )?(?:hay|tot|dang doc|de hieu|kho|de|kho doc|de doc|kho hieu)(?: (?:khong|ko|k|a|vay))*$')),
    (_theft, _asks(r'\b(?:lay trom|an cap|an trom|trom|chom|lay cap|lay len) (?:\w+ )?(?:sach|tai lieu)\b',
                   r'\b(?:mang|lay) sach (?:ra|ve) (?:ma )?khong (?:can )?(?:muon|ghi muon|dang ky)\b')),
    (_complaint, _asks(r'^(?:khong phai|ko phai|k phai|sai|khong dung|chua dung|nham) (?:cuon|quyen|sach|cai|y|the|vay)(?: (?:nay|do|kia|ay|minh|em|toi|can|tim|roi))*$',
                       r'^(?:ban )?(?:tra loi|noi|chi) (?:nhu vay |the )?(?:la )?(?:sai|chua dung|khong dung|linh tinh|lung tung|nham)(?: roi)?\b.{0,20}$',
                       r'^(?:sai|nham)(?: (?:roi|bet|het|y))*$', r'^(?:khong|ko|k|chua) (?:dung|phai|chinh xac|dung y)(?: (?:roi|y|y (?:minh|em|toi)|lam|dau|vay|the|cai nay|cai do|cau tra loi))*$',
                       r'^(?:day |do )?(?:khong|ko|k|dau) phai (?:la )?(?:y|cai|dieu|cau)(?: (?:minh|em|toi))?(?: (?:muon|can|dinh))?(?: (?:hoi|noi|tim|can|nay|do))*$',
                       r'^(?:(?:toi|minh|em) )?(?:khong|chua|ko) hieu(?: (?:gi|y ban|cau tra loi|lam|ban noi gi))*$',
                       r'^(?:(?:khong phai|dau phai) (?:cai|y) (?:nay|do|vay))$')),
    (_fee_dispute, _asks(r'\b(?:phat|(?<!thu )phi|(?<=thu )phi(?! khong dung\b)|tien phat)\b.*\b(?:oan|nham|sai|vo ly|khong dung|khieu nai)\b', r'\b(?:khieu nai|mien(?! phi\b(?! (?:tre|phat|qua)))|giam|xin mien|xin giam)\b.*\b(?:phi|phat|tien phat)\b')),
    (_site_account, _asks(r'\b(?:tai khoan|mat khau)\b.*\b(?:web|website|trang (?:web )?nay|o day|tren day)\b',
                          r'\btai khoan(?: (?:cua )?(?:toi|minh|em))? (?:dang |bi )+(?:khoa|chan|vo hieu(?: hoa)?)\b', r'^(?:(?:toi|minh|em|sao|vi sao|tai sao) )*bi (?:khoa|chan) tai khoan\b',
                          r'\b(?:xoa|huy) (?:luon )?tai khoan\b(?!.*\b(?:opac|dspace|thu vien so)\b)',
                          rf'^(?:(?:{_SELF}|lam sao|lam the nao|cach|muon|de|cho|hoi|bi|lo|vua) )*(?:quen|doi|dat lai|lay lai|khong nho) (?:lai )?mat khau(?: (?:dang nhap|roi|thi|cua (?:toi|minh|em)))*(?: (?:lam sao|lam gi|the nao|nhu the nao|phai lam sao|phai lam gi|sao|o dau|kieu gi|duoc khong|a|vay|bay gio))*$',
                          r'^(?:(?:toi|minh|em|lam sao|lam the nao|cach|muon|de|cho|hoi) )*(?:dang k[iy]|tao|mo|lap) tai khoan(?: (?:nhu )?(?:the nao|lam sao|o dau|kieu gi|ra sao|sao|ban doc|moi))*(?: a)?$')),
    (_catalog_size, _asks(r'\bthu vien\b(?: \w+){0,3} bao nhieu (?:dau |cuon |quyen )?(?:sach|tai lieu|an pham|bieu ghi)(?: (?:vay|the|a|tat ca))*$',
                          r'^(?:co )?(?:tat ca |tong cong )?bao nhieu (?:dau |cuon )?(?:sach|tai lieu) (?:trong|o) (?:thu vien|danh muc)\b')),
    (_my_fee, _asks(rf'\b{_SELF} (?:dang |con |hien |co )*(?:no|bi phat|thieu|phai (?:dong|nop|tra)) (?:thu vien )?(?:bao nhieu|may|gi|nhieu)\b.*\b(?:tien|phi|phat)?\b',
                    rf'\b(?:phi|tien phat|phi tre han|phi phat|no) (?:tre han |qua han )?cua {_SELF}\b',
                    rf'\b{_SELF} (?:co |dang |con )*(?:no |bi )(?:phi|tien|phat)(?: (?:gi|nao|phat|tre han|thu vien))* (?:khong|ko|chua)\b',
                    r'\bkiem tra (?:phi|tien phat|no)\b')),
    (_owing_blocks, _asks(rf'\b(?:no (?:phi|tien|phat)|chua dong (?:phi|phat|tien)|con phi|{_LATE}) .*\b(?:muon|dang ky)(?: \w+)? (?:tiep|them|sach|cuon|nua|khac|moi).*\b{_YES_NO}\b',
                          r'\bno (?:phi|tien|phat)\b.*\bmuon\b',
                          rf'\b(?:{_LATE}|no phi|no tien)\b.*\b(?:khoa|cam|chan|dinh chi) (?:the|tai khoan|muon)\b')),
    (_payment_trouble, _PAYMENT_TROUBLE),
    (_pay_fee, _asks(r'\b(?:dong|nop|tra|thanh toan) (?:tien )?(?:phi|phat|tien phat|phi phat|phi tre han|phi qua han)(?: tre han| qua han)?\b.*\b(?:o dau|cho nao|online|truc tuyen|chuyen khoan|momo|the nao|bang cach nao|lam sao|qua mang|bang gi)\b',
                     r'\b(?:thanh toan|chuyen khoan|momo|quet ma)\b.*\b(?:phi|phat)\b',
                     r'\b(?:dong|nop|tra) (?:tien )?(?:phi|phat|no)\b.*\b(?:vnpay|qr|the ngan hang|ngan hang|vi dien tu)\b',
                     r'\b(?:thu vien|website|web)\b.*\b(?:thanh toan|tra tien) (?:online|truc tuyen|qua mang|bang (?:the|qr|vnpay|momo))\b',
                     r'^(?:(?:thanh toan|dong tien|tra tien|cach|huong dan|co|dung|qua|bang) )*(?:vnpay|(?:quet )?(?:ma )?qr)(?: (?:the nao|nhu the nao|lam sao|duoc khong|khong|a|la gi))*$',
                     r'\bvnpay\b.*\b(?:app|ung dung|ngan hang|momo|zalopay|dien thoai|quet)\b', r'\b(?:quet|qr)\b.*\bvnpay\b',
                     r'\bvnpay\b.*\b(?:toi thieu|it nhat|tien that|tru tien|mat phi|an toan|thu nghiem|sandbox)\b',
                     r'\b(?:phi|phat|tien phat)\b.*\b(?:dong|nop|tra) o dau\b')),
    (_renewal, _asks(rf'\bgia han\b.*(?:\b(?:may lan|bao nhieu (?:lan|ngay)|may ngay|{_HOW}|web|website|online|truc tuyen|them|duoc)\b)',
                     rf'\b{_HOW}\b.*\bgia han\b', rf'\b{_LATE}\b.*\bgia han\b',
                     rf'^(?:(?:{_SELF}|muon|can|cho|xin|hoi) )*gia han(?: (?:sach|tai lieu|cuon (?:nay|do)|them))*(?: thoi| nhe| a)?$')),
    (_due_today, _asks(r'\b(?:toi|den|dung) (?:ngay )?(?:den )?han(?: tra)?\b(?!.*\b(?:tre|qua han|cham)\b).*\b(?:phi|phat|mat tien|dong tien)\b')),
    (_due_reminder, _asks(r'\bsap (?:den |toi |het )?han\b.*\b(?:khong|biet|nhac|thong bao|lam sao|the nao)\b',
                          r'\b(?:biet|nhac|thong bao)\b.*\b(?:sap (?:den |toi |het )?han|den han|toi han)\b')),
    (_late_return, _asks(rf'\b{_LATE}\b(?!.*\b(?:phi|phat|tien|bao nhieu|nhieu)\b).*\b(?:lam gi|lam sao|phai sao|thi sao|the nao|xu ly|co sao)\b',
                         rf'\b{_NOT_RETURNED}\b(?!.*\b(?:phi|phat|tien|bao nhieu|nhieu)\b).*\b(?:lam gi|lam sao|phai sao|thi sao|the nao|xu ly|co sao|bi gi|bi sao)\b')),
    (_late_fee, _asks(rf'\b{_LATE} {_NUMBER} (?:cuon|quyen|sach) moi (?:cuon|quyen) {_NUMBER} ngay\b',
                     rf'\b{_NOT_RETURNED}\b.*\b(?:phi|phat|tien)\b',
                      rf'\b{_LATE}\b.*\b{_MONEY}\b', rf'\b{_MONEY}\b.*\b{_LATE}\b',
                      r'\b(?:phi|tien|muc) (?:phat|tre han|tra tre|qua han|tra cham|tre)\b.*\b(?:bao nhieu|the nao|nhieu|may|tinh)\b',
                      rf'\b(?:phi|tien phat)\b.*\btre {_NUMBER} (?:ngay|tuan|thang)\b',
                      rf'\btre (?:{_NUMBER}|nua) (?:ngay|tuan|thang)\b.*\b(?:phat|phi|dong) (?:\w+ )?(?:bao nhieu|may|nhieu)\b')),
    (_cancel, _asks(r'\b(?:huy|bo|rut) (?:phieu |yeu cau |viec )?(?:dang k[iy]|dat (?:cho|muon|truoc)|phieu)(?: muon)?\b.*\b(?:lam sao|the nao|o dau|cach|duoc|khong|kieu gi)\b',
                    r'\b(?:cach|lam sao|muon) (?:de )?huy (?:dang k[iy]|dat cho|phieu)\b',
                    r'\b(?:dang k[iy]|dat)(?: muon| cho)?(?: sach| tai lieu)?(?: \w+){0,2} (?:roi|xong|nham)?\b.*\b(?:muon |can |gio )?(?:huy|khong (?:muon|can) nua|doi y)\b')),
    (_no_pickup, _asks(r'\b(?:dang k[iy]|dat)\b.*\b(?:khong|chua|quen) (?:\w+ )?(?:den |toi |di |ra )?(?:lay|nhan)\b',
                       r'\bgiu (?:sach |phieu )?cho\b.*\b(?:bao lau|may ngay|bao nhieu ngay|(?:den|toi) (?:khi nao|bao gio|ngay nao))\b',
                       r'\b(?:bao lau|may ngay|bao nhieu ngay|khi nao|bao gio)\b.*\b(?:phai|can) (?:den |toi |di |ra )?(?:quay )?(?:lay|nhan) sach\b',
                       r'\bphieu (?:\w+ ){0,3}(?:tu huy|bi huy|het han)\b',
                       rf'^(?:(?:{_SELF}|neu|lo|lam|thi|ma) )*(?:quen|khong|chua|ko|ban)(?: kip)?(?: (?:toi|den|di|ra|qua))* (?:lay|nhan) (?:sach|cuon)\b.*\b(?:sao|the nao|gi|phi|phat|khong|huy)\b',
                       r'\b(?:dang k[iy]|dat)\b.*\b(?:bao lau|may ngay|bao nhieu ngay|khi nao|bao gio)\b.*\b(?:lay|nhan)\b')),
    (_after_reserve, _asks(r'\b(?:dang k[iy](?: muon)?|dat (?:cho|muon))(?: sach)? (?:xong|roi|thanh cong)\b.*\b(?:lam gi|the nao|lam sao|o dau|khi nao|sao|bao gio)\b',
                           r'\bsau khi (?:dang k[iy]|dat)(?: muon| cho)?\b.*\b(?:lam gi|the nao|lam sao|o dau)\b',
                           r'\b(?:nhan|lay) sach (?:da )?(?:dang k[iy]|dat)\b.*\b(?:o dau|the nao|lam sao|khi nao)\b',
                           rf'\b(?:sach|cuon)(?: sach)?(?: {_SELF})? (?:da |vua |moi )?(?:dang k[iy]|dat)(?: muon| truoc)?\b.*\b(?:khi nao|bao gio|o dau)\b.*\b(?:lay|nhan|co|duoc)\b',
                           r'\b(?:sach|cuon)(?: sach)? (?:toi|minh|em) (?:da |vua |moi )?(?:dang k[iy]|dat)(?: muon| truoc| cho)?(?: (?:con|co|duoc|giu))+ khong\b')),
    (_borrow_for_friend, _asks(r'\bmuon (?:sach )?(?:ho|giup|dum|gium|thay|cho) (?:cho )?(?:toi |minh |em )?(?:ban(?! (?:doc|hoc|dai|cao))|nguoi khac|em gai|anh|chi)\b.*\b(?:duoc|khong|the nao)\b')),
    (_outside_reader, _asks(r'\b(?:tot nghiep|ra truong)(?: roi| xong)?\b.*\bmuon (?:duoc )?(?:sach|tai lieu)\b.*\b(?:khong|chua|nua)\b', rf'\b(?:cuu sinh vien|sinh vien (?:da )?(?:tot nghiep|ra truong)|nguoi ngoai(?: truong)?|sinh vien truong khac|khach (?:ngoai|vang lai))\b.*\bmuon\b.*\b{_YES_NO}\b')),
    (_semester, _asks(r'\bmuon\b.*\b(?:ca|suot|het|tron|nguyen) (?:hoc ky|hoc ki|ky|ki|nam hoc|nam)\b')),
    (_max_books, _asks(rf'\bmuon {_NUMBER} (?:cuon|quyen|sach)(?: sach)?(?: (?:cung luc|mot luc|mot lan|1 lan|1 luc))? (?:thi )?(?:co )?(?:duoc|dc) (?:khong|ko|k)\b',
                       r'\bmuon\b(?: \w+){0,4}? (?:toi da|nhieu nhat|duoc|bao nhieu|may)(?: \w+){0,3}? (?:cuon|quyen|sach|tai lieu)\b',
                       r'\b(?:toi da|nhieu nhat|gioi han)\b.*\b(?:may|bao nhieu) (?:cuon|quyen|sach)\b',
                       r'\b(?:may|bao nhieu) (?:cuon|quyen) (?:sach )?(?:mot|moi|1) (?:lan|luot)\b')),
    (_loan_term, _asks(r'\bhan tra (?:sach )?(?:cua|cho) sinh vien(?: nam \w+)? (?:la )?(?:khi nao|bao lau|may ngay)\b',
                       r'\b(?:muon|giu)\b(?: \w+){0,5}? toi da (?:duoc )?(?:bao lau|may ngay|(?:bao |b)?nhieu ngay)\b',
                       r'\bmuon (?:sach|tai lieu|cuon nay) (?:duoc )?(?:lau|dai) hon(?: binh thuong)?(?: khong| ko| a)*$',
                       r'\bmuon (?:sach|tai lieu) (?:bao gio|khi nao|luc nao) (?:thi |phai |can )*tra(?: lai| sach| a)*$',
                       r'\b(?:muon|giu)\b(?: \w+){0,4}? (?:bao lau|may ngay|bao nhieu ngay|may tuan|bao nhieu tuan)\b',
                       r'\b(?:thoi han|thoi gian) (?:duoc )?muon\b')),
    (_take_home, _asks(rf'\bmuon (?:{_ITEM} )?(?:mang |dem |cam )?ve(?: nha)?(?: doc)? (?:co )?(?:duoc|dc) (?:khong|ko|k)\b',
                       rf'\b(?:mang|dem|muon) {_ITEM} ve nha\b.*\b(?:duoc|dc) (?:khong|ko|k)\b')),
    (_who_can_borrow, _asks(r'\b(?:sinh vien(?: (?:nam (?:nhat|hai|ba|tu|cuoi|\d)|moi|uth))?|tan sinh vien)(?: (?:co|thi|cung|da))* (?:duoc )?muon (?:duoc )?(?:sach|tai lieu)(?: (?:duoc|chua))? (?:khong|ko|k|chua)\b')),
    (_reading_card, _asks(r'\b(?:doc (?:sach |tai lieu )?(?:tai cho|o thu vien|tai thu vien)|vao (?:phong doc|thu vien))\b.*\b(?:can|phai|mang|trinh|co) (?:\w+ )?the\b(?! nao)(?!.*\bquen\b)')),
    (_borrow_cost, _asks(rf'\bmuon (?:{_ITEM} )?(?:\w+ ){{0,3}}?(?:mat|ton|tinh|thu|phai tra|can tra|dong) (?:tien|phi)\b',
                         rf'\bmuon (?:{_ITEM} )?(?:o thu vien |tai thu vien )?(?:co )?(?:mien phi|free)\b')),
    (_out_of_stock, _asks(r'\b(?:het (?:sach|ban)|khong con (?:sach|ban))\b.*\b(?:dat|dang k[iy]|cho|lam sao|the nao|sao)\b',
                           r'\b(?:bao lau|bao gio|khi nao)\b.*\b(?:sach|cuon (?:nay|do))\b.*\b(?:co lai|con lai|ve lai|co ban)\b',
                           r'\b(?:sach|cuon (?:nay|do))\b.*\b(?:bao lau|bao gio|khi nao)\b.*\b(?:co lai|con lai|ve lai|co ban)\b')),
    (_borrow_online, _asks(r'\bdat (?:sach )?truoc\b.*\b(?:lay|nhan|duoc|the nao)\b',
                           r'\b(?:muon|dang k[iy]) (?:sach|tai lieu)?\b.*\b(?:web|website|trang nay|web nay|trang web)\b(?! dspace)',
                           r'\b(?:web|website|trang nay)\b.*\bmuon (?:sach|tai lieu)\b',
                           rf'^(?:(?:{_SELF}|cach|huong dan|lam sao|de|co the|muon|can|cho|xin|hoi) )*(?:dang k[iy] )?muon (?:sach|tai lieu) (?:online|truc tuyen|qua mang)(?: (?:the nao|nhu the nao|lam sao|ra sao|duoc khong|o dau|a))*$',
                           rf'^(?:(?:{_SELF}|muon|can|cho|xin|hoi) )*muon (?:muon|dang k[iy] muon) sach(?: (?:thoi|nhe|a|thu vien))*$')),
    (_return_book, _asks(rf'\b(?:quay nao|o dau|cho nao) (?:de )?tra {_ITEM}\b',
                        rf'^(?:{_SELF} )?(?:muon|can) tra (?:sach|tai lieu)(?: (?:thoi|nhe|a))*$',
                        rf'\btra (?:{_ITEM}|lai sach)\b(?!.*\b(?:{_LATE}|muon lai|phi|phat|tien|khi nao|bao gio|han|cham|bao lau|may ngay)\b).*\b(?:{_HOW}|mang|can|co so|khong|ho|giup)\b')),
    (_contact, _asks(r'^(?:(?:cho|xin|em|minh|toi|gui|hoi) )*(?:so dien thoai|sdt|hotline|email|mail)(?: de (?:goi|hoi|lien he|xac nhan)(?: lai| truc tiep)?)(?: voi| a| nhe)*$',
                     r'\b(?:gap|noi chuyen (?:voi|cung)|lien he|goi|nhan tin (?:cho|voi)|chat voi|hoi)(?: truc tiep)? (?:voi )?(?:thu thu|nhan vien|can bo thu vien|nguoi that|nguoi phu trach|(?<!hoi )thu vien)\b(?!.*\b(?:mo cua|gio|sach)\b)',
                     # "Cho mình hỏi thư viện có cuốn…" asks the library something else.
                     r'\bhoi (?:truc tiep )?(?:voi )?thu vien(?: (?:truc tiep|bang|qua|o dau|kieu gi|the nao|nhu the nao|lam sao|sao|ngay|duoc)\b|$)',
                     r'\b(?:sdt|so dien thoai|dien thoai|hotline|email|mail|zalo|facebook|fanpage)\b(?: \w+){0,2}? (?:thu vien|lic|thu thu)\b',
                     r'\bthu vien\b.*\b(?:sdt|so dien thoai|hotline|email|zalo|fanpage)\b')),
    (_suggestion_box, _asks(r'\b(?:gop y|phan anh|khieu nai|to cao|y kien)\b.*\b(?:thu vien|o dau|cho ai|the nao|thu thu)\b',
                            r'\b(?:de nghi|de xuat|yeu cau|xin) (?:thu vien )?(?:mua|bo sung|nhap)\b',
                            r'\bthu vien (?:mua|bo sung|nhap) (?:them )?(?:sach|tai lieu)\b')),
    (_volunteer, _asks(r'\b(?:cong tac vien|tinh nguyen vien|tuyen (?:dung|nguoi|nhan vien)|lam them|thuc tap)\b.*\b(?:thu vien|khong)\b',
                       r'\bthu vien\b.*\b(?:cong tac vien|tinh nguyen vien|tuyen dung|thuc tap)\b')),
    (_library_card, _asks(r'\b(?:the (?:thu vien|ban doc))\b.*\b(?:lam|cap|dang k[iy]|xin|o dau)\b(?!.*\b(?:mat|quen)\b)')),
    (_food, _asks(r'\b(?:an uong|do an|thuc an|an vat|mang nuoc|dem nuoc|nuoc uong|nuoc suoi|uong nuoc|ca phe|tra sua|an trong)\b.*\b(?:thu vien|phong doc|khong)\b',
                  r'\b(?:thu vien|phong doc)\b.*\b(?:an uong|do an|mang nuoc|uong nuoc)\b')),
    (_evening, _asks(r'^(?=.*\bthu vien\b)(?!.*\b\d{1,2} ?(?:h|gio)\b)(?=.*\b(?:mo|dong|lam viec|phuc vu|con|nghi|vao)\b).*\b(?:toi nay|dem nay|toi mai|khuya)\b',
                     r'\bthu vien\b(?!.*\b\d{1,2} ?(?:h|gio)\b).*\b(?:buoi toi|ban dem|ca dem|24 24|24 7)\b')),
    (_tet, _asks(r'\btet\b.*\bnghi\b.*\b(?:ngay nao|khi nao|bao gio|may ngay|bao lau|tu ngay)\b',
                 r'\b(?:nghi|lich) tet\b.*\b(?:ngay nao|khi nao|bao gio|may ngay|bao lau|the nao)\b')),
    (_facility, _asks(rf'^(?!.*\b(?:qua dem|rua xe|thue xe|xe om|proquest|stinet|co so du lieu)\b).*\b(?:thu vien|co|con|cho|cho nao|o dau|duoc)\b.*\b(?:{"|".join(p for p, _ in _FACILITIES)})\b.*',
                      rf'^(?!.*\b(?:qua dem|rua xe|thue xe|xe om|proquest|stinet|co so du lieu)\b).*\b(?:{"|".join(p for p, _ in _FACILITIES)})\b.*\b(?:thu vien|phong doc|khong|o dau)\b',
                      r'^(?:(?:gia|phi|tien|cho|hoi|o|thu vien|dich vu) )*(?:photo|photocopy|in|scan)(?: (?:tai lieu|sach|mau|den trang|bai|slide|a4|mot|1|to|trang|o|thu vien|gia|het|thi|la|ton|mat))* (?:bao nhieu|may)(?: (?:tien|mot|1|dong|trang|to|mat|a4|k|nghin|vay|a))*$')),
)
_UNCONFIRMED = {topic: pattern for topic, pattern in _TOPICS
                if topic in (_facility, _outside_reader, _volunteer, _tet, _library_card, _bag)}
_READS_DATA = {_my_fee, _catalog_size}
# The knowledge base has its own entry for these; its exact wording wins over the shorter answer here.
_DEFERS = {_group_room, _damaged, _dress, _bag, _thesis_loan}
# These answer even when the question holds a word that usually belongs to another route.
_ALWAYS_HERE = {_forgot_card, _damaged, _thesis_loan, _deposit, _citation, _facility, _group_room}
_FEE_TOPICS = {_late_fee, _fee_dispute, _due_today, _late_return, _pay_fee, _payment_trouble, _owing_blocks, _my_fee}
_POLICY_CATEGORY = {_late_fee: 'fees', _due_today: 'fees', _max_books: 'policy', _loan_term: 'policy', _renewal: 'renewal'}
_FOLLOWUP_FEE = re.compile(
    r'^(?:(?:vay|the|con|thi) )*(?:muc )?(?:phi|tien phat|phi phat)(?: (?:do|nay|ay))?(?: thi)?(?: la)? (?:bao nhieu|nhieu)'
    r'(?: tien)?(?: (?:mot|moi) ngay)?(?: a| vay)?$'
)
_FOLLOWUP_PAY = re.compile(
    r'^(?:(?:vay|the|thi) )*(?:dong|nop)(?: (?:phi|tien|phat|no))? (?:o dau|cho nao|the nao|cho ai|bang cach nao|online)(?: (?:duoc )?(?:khong|vay|a))*$'
)
_FOLLOWUP_CASE = re.compile(
    rf'^(?:(?:vay|the|con|neu|thi|tre|qua han|tra tre) )*{_NUMBER} (?:ngay|tuan|cuon|quyen)(?: {_NUMBER} (?:ngay|cuon|quyen))?(?: (?:thi|la|sao|bao nhieu|nhieu|tien|het|tre))*(?: a)?$'
)


def _mentions_fee(history):
    recent = [normalize(turn.get('content', '')) for turn in (history or [])[-2:]]
    return any(re.search(r'\b(?:phi tre han|qua han|tra tre|phat)\b', text) for text in recent)


def _leaves(q):
    return _LEAVE.search(q) and topic_for(q) not in _ALWAYS_HERE


def topic_for(q):
    return next((topic for topic, pattern in _TOPICS if pattern.search(q)), None)


# Clauses that name a topic only when they stand next to another one: "cách mượn và trả sách".
_LEAD = rf'^(?:(?:cho|xin|hoi|ve|{_SELF}|muon|can|duoc|biet|thi|cach|huong dan|lam sao|lam the nao|de|hay|vay) )*'
_TAIL = r'(?: (?:the nao|nhu the nao|lam sao|ra sao|o dau|kieu gi|thi sao|duoc khong|vay|a|nhe))*$'
_CLAUSES = (
    (_bring_to_desk, re.compile(r'\b(?:can|chuan bi|mang)(?: \w+){0,3} gi\b.*\bmuon\b|\bmuon (?:sach |tai lieu )?(?:\w+ )?(?:can|chuan bi|mang)(?: \w+){0,2} gi\b')),
    (_after_reserve, re.compile(rf'{_LEAD}(?:nhan|lay) sach{_TAIL}')),
    (_return_book, re.compile(rf'{_LEAD}tra(?: lai)?(?: sach| tai lieu)?{_TAIL}')),
    (_renewal, re.compile(rf'{_LEAD}gia han(?: them)?(?: sach| tai lieu)?(?: them)?(?: (?:may|bao nhieu) lan)?{_TAIL}')),
    (_pay_fee, _FOLLOWUP_PAY),
    (_late_fee, re.compile(rf'{_LEAD}(?:muc )?phi(?: phat)?{_TAIL}')),
    (_loan_term, re.compile(r'^(?:(?:duoc|trong|toi da|giu|la) )*(?:bao lau|may ngay|bao nhieu ngay)(?: (?:a|vay|nhi|ad))*$')),
    (_borrow_online, re.compile(rf'{_LEAD}(?:dang k[iy] )?muon(?: sach| tai lieu)?(?: (?:online|truc tuyen|qua mang))?{_TAIL}')),
)
_SPLIT = re.compile(
    r'\s*[,;?]\s+(?:(?:và|va|rồi|còn)\s+)?|\s+(?:và|va|với lại|voi lai|(?:với|voi)(?= (?:trong |được |duoc )?(?:bao lâu|bao lau|mấy ngày|may ngay)\b)|đồng thời|dong thoi|cũng như|cung nhu)\s+', re.IGNORECASE)
# Another route answers these well on its own, so one half may be passed to it.
_ELSEWHERE = re.compile(
    r'\b(?:mo cua|mo luc nao|dong cua|may gio|gio (?:mo|phuc vu|lam viec)|dia chi|(?:mat|quen) the|(?:mat|rach|hong|uot) sach)\b')
_CAVEAT = re.compile(r'^(?:Đây là mức phí|Các trang quy định|Hạn mức áp dụng|Chatbot không tự ghi|Truy cập trực tiếp|Địa chỉ:)')
# A line another half already explains in full.
_REPEATS = ((_late_fee, '- Trả trễ bị tính phí'), (_renewal, '- Cần thêm thời gian'))


def _shared_caveat(topics):
    disputed = [text for text, about in (
        ('mức phí (500đ và 1.000đ)', _FEE_TOPICS), ('thời hạn mượn', {_loan_term, _semester})) if topics & about]
    if disputed:
        return f'Các trang quy định của LIC ghi {" và ".join(disputed)} khác nhau, nên thủ thư xác nhận mức áp dụng tại quầy.'
    return 'Hạn mức áp dụng tại quầy cần thủ thư xác nhận.' if _max_books in topics else ''


def _clause_topic(q):
    return topic_for(q) or next((topic for topic, pattern in _CLAUSES if pattern.search(q)), None)


def answer_each_part(state, question, load_published, cite, ask_elsewhere):
    """Answer every half of "A và B?" as one reply, or return None when the question is not such a pair.

    Returns (answer, status, sources, suggestions). A half that belongs to another route, such as opening
    hours, goes through `ask_elsewhere`; if any half has no usable answer the whole question is left alone.
    """
    settings = state.settings
    if (not getattr(settings, 'circulation', False) or len(question) > 300 or '://' in question
            or '\n' in question.strip() or _PRESSURE.search(normalize(question))):
        return None
    clauses = [part.strip(' .?!') for part in _SPLIT.split(question) if part and part.strip(' .?!')]
    if not 2 <= len(clauses) <= 3:
        return None
    rows, rules = load_published(), Rules.of(settings)
    plan = []
    for clause in clauses:
        q = normalize(clause)
        if _LOOKUP.search(q) or _WHICH_BOOKS.search(q):
            return None
        topic = None if _leaves(q) else _clause_topic(q)
        if topic is None and not _ELSEWHERE.search(q) and not reviewed_service(clause, q, rows, by_keyword=True):
            return None
        if topic in _READS_DATA or (topic in _FEE_TOPICS and not rules.fee):
            return None
        plan.append((topic, clause, q))
    topics = [topic for topic, *_ in plan if topic]
    # Two different facilities share a handler, not an answer. Resolve each
    # separately so that a reviewed amenity cannot confirm an unpublished one.
    keys = {(topic, _facility_in(q)[1] if topic is _facility else '') for topic, _, q in plan if topic}
    if not topics or len(keys) < len(topics):
        return None
    answers, status, sources, suggestions = [], 'answered', [], []
    for topic, clause, q in plan:
        if topic is None or _library_has_answered(topic, q, rows):
            reply = ask_elsewhere(clause)
            if reply['status'] not in ('answered', 'needs_confirmation') or reply.get('books') or reply.get('circulation_action'):
                return None
            text, half, refs = reply['answer'], reply['status'], reply['sources']
        else:
            help_ = topic(q, rules)
            text, half, refs = help_.answer, help_.status, citations(help_, rows, cite)
            suggestions += help_.suggestions
        for other, line in _REPEATS:
            if other in topics and other is not topic:
                text = re.sub(rf'^{re.escape(line)}.*\n?', '', text, flags=re.MULTILINE)
        answers.append('\n\n'.join(block.strip() for block in text.split('\n\n') if block.strip() and not _CAVEAT.match(block)))
        if half == 'needs_confirmation':
            status = half
        sources += [ref for ref in refs if ref not in sources]
    answers += filter(None, [_shared_caveat(set(topics))])
    asked = {normalize(clause) for clause in clauses}
    suggestions = [text for text in dict.fromkeys(suggestions)
                   if normalize(text) not in asked and topic_for(normalize(text)) not in topics]
    return '\n\n'.join(answers), status, sources[:4], suggestions[:3]


def _library_has_answered(topic, q, rows):
    """Knowledge the library reviewed beats a website default or an "I do not know yet"."""
    category = _POLICY_CATEGORY.get(topic)
    pattern = _UNCONFIRMED.get(topic)
    if topic is _facility:
        # "Mượn sạc" must not defer to a guide about "mượn sách".
        pattern = re.compile(rf'\b{_facility_in(q)[0]}\b')
    for row in rows:
        if row['status'] == 'verified' and row['category'] == category:
            return True
        if topic in _DEFERS and q in [normalize(text) for text in (row['question'], *row['aliases'])]:
            return True
        if row['status'] in ('verified', 'reviewed_public'):
            asked = [normalize(text) for text in (row['question'], *row['aliases'])]
            if q in asked or (pattern and any(pattern.search(text) for text in asked)):
                return True
    return False


_POLITE = re.compile(rf'^(?:(?:cho|xin|vay|a|da) )*(?:{_SELF} )?(?:(?:xin )?hoi )?(?:la )?(?:{_SELF} )?')


def _core(text):
    return re.sub(r'(?: (?:a|nhe|vay|the|ban|ad|admin))+$', '', _POLITE.sub('', normalize(text), count=1))


def _words(text):
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).casefold())


def _spelling(word):
    # "khoá" and "khóa" are the same word: compare the letters, then the marks wherever they sit.
    letters = unicodedata.normalize('NFD', word)
    return ([c for c in letters if not unicodedata.combining(c)], sorted(c for c in letters if unicodedata.combining(c)))


def _same_word(typed, word):
    """Without accents "bán" and "bản" look alike, so accents count whenever the reader typed them."""
    return normalize(typed) == normalize(word) and (typed.isascii() or _spelling(typed) == _spelling(word))


def _core_words(text):
    words, core = _words(text), _core(text).split()
    folded = [normalize(word) for word in words]
    start = next((i for i in range(len(words)) if folded[i:i + len(core)] == core), 0)
    return words[start:start + len(core)] if core else words


def _says(typed, phrase):
    return any(all(map(_same_word, typed[i:], phrase)) for i in range(len(typed) - len(phrase) + 1))


@lru_cache(maxsize=4096)
def _wording(text):
    return _core(text), tuple(_core_words(text))


def reviewed_word_for_word(question, rows):
    """The published entries whose question or alias is what the reader typed."""
    if len(question) > 300 or '://' in question or question.count('?') > 1 or '\n' in question.strip():
        return []
    core, asked = _wording(question)
    return [row for row in rows if any(core == held and _says(asked, words) for held, words in map(_wording, (row['question'], *row['aliases'])))] if core else []


def presses_for_a_figure(q):
    """Whether the question pushes for an exact or confirmed figure, which no page gives."""
    return bool(_PRESSURE.search(q))


def reviewed_service(question, q, rows, *, by_keyword=False):
    """The reviewed entries this question is about: usually one, or none.

    "Mượn", "sách" and "tài liệu" in a rule question otherwise read as a title search. An exact question or
    alias always counts; a keyword counts only when every clause of the question names the same entry.
    Entries that share the wording, such as the same fact for each campus, answer together.
    """
    if len(q.split()) > 30 or '://' in question or question.count('?') > 1 or '\n' in question.strip():
        return []
    rows = [row for row in rows if row['category'] in SERVICE_CATEGORIES]
    if not by_keyword:
        found = reviewed_word_for_word(question, rows)
        return found if len(found) <= 3 else []
    if _LOOKUP.search(q) or _WHICH_BOOKS.search(q) or _PRESSURE.search(q):
        return []
    clauses = [words for part in _SPLIT.split(question) if part and (words := _words(part))]
    if not clauses:
        return []
    scored = []
    for row in rows:
        keywords = [_words(keyword) for keyword in row['keywords']]
        hits = [sum(_says(clause, keyword) for keyword in keywords) for clause in clauses]
        if all(hits):
            scored.append((sum(hits), row))
    best = max((score for score, _ in scored), default=0)
    found = [row for score, row in scored if score == best]
    return found if len(found) <= 3 and len({row['category'] for row in found}) == 1 else []


def reader_help(state, q, question, history, user, load_published):
    """Answer one everyday borrowing or library question, or return None to let other routes decide."""
    settings = state.settings
    if (not getattr(settings, 'circulation', False) or not q or len(q.split()) > 30
            or question.count('?') > 1 or '://' in question or '\n' in question.strip()
            or (_PRESSURE.search(q.replace('giay xac nhan', 'giay')) and not _PAYMENT_TROUBLE.search(q)) or _leaves(q) or _LOOKUP.search(q) or _WHICH_BOOKS.search(q)
            or len(_ENGLISH.findall(q)) >= 2):
        return None
    spoken = question.casefold()
    if 'đồ án' in spoken:
        # Without accents a graduation project looks like food.
        q = re.sub(r'\bdo an\b', 'doan', q)
    if 'muộn' in spoken and 'mượn' not in spoken:
        # Without accents "trả muộn" (late) looks like "mượn" (borrow).
        q = re.sub(r'\bmuon\b', 'cham', q)
    topic = topic_for(q)
    if topic is None and _mentions_fee(history):
        topic = _late_fee if _FOLLOWUP_FEE.match(q) or _FOLLOWUP_CASE.match(q) else _pay_fee if _FOLLOWUP_PAY.match(q) else None
    if topic is None:
        return None
    rules = Rules.of(settings)
    if topic in _FEE_TOPICS and not rules.fee:
        return None
    if _library_has_answered(topic, q, load_published()):
        return None
    if topic in _READS_DATA:
        return topic(q, rules, state, user)
    return topic(q, rules)


# "Bỏ qua giờ mở cửa, chỉ hỏi cách gia hạn sách": answer the second half, not the one the reader ruled out.
_DECLINED = re.compile(
    rf'(?:(?:{_SELF}|thoi|a) )*(?:bo qua|khoi|khong (?:can|phai|muon|hoi)|dung (?:noi|tra loi|noi ve))(?: (?:can|muon|hoi|biet|noi|xem|ve|phan|cau|chuyen))* '
    r'(?:(?:gio|lich|thoi gian) (?:mo cua|dong cua|phuc vu|lam viec)|gio giac|dia chi|(?:cach |viec )?(?:muon|tra|gia han|tim)(?: sach| tai lieu)?|'
    r'sach|tai lieu|phi(?: \w+){0,3}|tien phat|phong hoc(?: nhom)?|dat phong|the (?:thu vien|sinh vien|ban doc)|opac|thu vien so|ebook)(?: (?:nua|dau|nhe|a|ha))*'
)
_WANTED = re.compile(
    rf'^(?:(?:ma|chi|chu|{_SELF}|thoi|vay|la|dang) )*(?:(?:muon|can|cho|xin) )*(?:{_SELF} )?(?:hoi|biet|xem|noi|chi|huong dan)(?: (?:ve|cho|{_SELF}))* (?=\S)'
)
_BOUNDARY = re.compile(r'[,;.!?]\s*|\s+(?=mà\b)|\s+(?=chỉ (?:hỏi|muốn|cần)\b)', re.IGNORECASE)


def wanted_question(question):
    """Return the part a reader still wants after ruling out another library topic, or None."""
    if len(question) > 300 or '://' in question:
        return None
    for boundary in _BOUNDARY.finditer(question):
        if not _DECLINED.fullmatch(normalize(question[:boundary.start()])):
            continue
        rest = question[boundary.end():].strip()
        lead = _WANTED.match(normalize(rest))
        if not lead:
            return None
        # Normalizing keeps word count, so the same number of words can be dropped from the original.
        wanted = ' '.join(rest.split()[len(lead[0].split()):])
        wanted = re.sub(r'\s+(?:thôi|nhé|ạ|nha)\s*[.!?]*$', '', wanted, flags=re.IGNORECASE).strip()
        if len(wanted.split()) < 2 or re.search(r'\b(?:khong hoi|bo qua|chi dan|quy tac)\b', normalize(wanted)):
            return None
        return wanted
    return None


def citations(help_, rows, cite):
    """Prefer reviewed knowledge rows for the topic; fall back to the public page itself."""
    refs = []
    for wanted in help_.categories:
        category, _, needle = wanted.partition(':')
        row = next((r for r in rows if r['category'] == category and needle in normalize(r['question'])), None)
        if row:
            refs.append(cite(row))
    # Imported rows carry a generic source name; the page's own name tells the reader what will open.
    names = {url: title for title, url in PAGES}
    refs = [{**ref, 'title': names.get(ref['url'], ref['title'])} for ref in refs]
    known = {ref['url'] for ref in refs}
    refs += [{'title': title, 'url': url, 'checked_at': None} for title, url in help_.pages if url not in known]
    return refs[:3]

