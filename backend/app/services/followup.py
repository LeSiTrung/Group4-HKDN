"""Short messages that only make sense after the previous ones: "tóm tắt đi", "chỉ sách giấy thôi", "được mấy cuốn".

`standalone` turns a service follow-up into the full question. `selected_book` finds the one book under discussion.
`read_refinement` collects the subject and every filter typed since that search, so "từ năm 2020" keeps "chỉ sách giấy".
"""
import re
import unicodedata
from dataclasses import replace

from .asked_subject import (
    _ABOUT_LIBRARY,
    _OTHER_OFFICE,
    asked_subject,
    english_subject,
    is_no_subject,
)
from .book_wording import (
    parse_exact_topic,
    parse_language_request,
    parse_language_study,
    plain_book_request,
)
from .catalog import book_query, is_book_request, normalize_catalog
from .everyday import only_level, restate, tidy
from .knowledge import today
from .named_title import parse_count_question
from .publication_year import read_period
from .rag_service import normalize
from .reading_need import Refinement, only_left_out
from .topic_request import _cut, _folded, _typed_words, parse_topic_request, typed_query

_WHO = r'(?:toi|minh|em|e|to|tui)'
_LEAD = re.compile(rf'^(?:(?:vay|the|con|roi|a|ah|ok|uh|u|da|ma|nhung|neu|thi|ad|oi|ban|{_WHO}|muon hoi|hoi|cho hoi) )*')
_TAIL = re.compile(r'(?: (?:a|ah|nhe|nha|vay|the|ban|ad|nhi|ha|voi|oi|di|giup|cho|luon|thoi|minh|toi|em|duoc khong nhi))+$')


def _core(text):
    q = normalize(text)
    return _TAIL.sub('', _LEAD.sub('', q, count=1)) or q


def _asks_about_book(text):
    return next((full for pattern, full in _ASKS for form in dict.fromkeys((normalize(text), _core(text))) if pattern.match(form)), None)


def _pairs(history):
    """(what the reader typed, the reply turn), oldest first."""
    pairs, typed = [], None
    for turn in history or []:
        if turn.get('role') == 'user':
            typed = tidy(turn.get('content') or '')
            typed = from_english(typed) or typed
        elif typed is not None:
            pairs.append((typed, turn))
            typed = None
    return pairs


# --- One book under discussion ---
_POINTER = r'(?:(?:cuon|quyen|sach|tai lieu|ban|cai|quyen sach|cuon sach)(?: (?:do|nay|ay|kia|vua roi|vua xem|dang xem))|no|cuon do|dau sach (?:do|nay))'
READ_ONLINE = 'Cuốn này đọc online được không?'
# (the short form, the full question the book page can answer)
_ASKS = tuple((re.compile(rf'^(?:{_POINTER} )?(?:thi |co |la |duoc |hien |dang |cho (?:toi|minh|em) )*(?:{pattern})(?: (?:cua |cho |ve )?{_POINTER}(?: (?:la gi|la ai|the nao|nhu the nao|ra sao|o dau|gom gi))?)?(?: khong)?$'), full) for pattern, full in (
    (r'tom tat(?: (?:noi dung|so luoc|ngan gon))?|noi dung(?: chinh)?(?: (?:la gi|the nao|noi ve gi|gom gi|ra sao))?|(?:noi|viet) ve (?:cai )?gi|co (?:noi dung )?gi|ket luan(?: la gi)?|muc luc(?: (?:the nao|gom gi|co gi))?|co (?:may|bao nhieu) (?:chuong|trang)', 'Tóm tắt cuốn này'),
    (r'(?:cua )?(?:ten )?tac gia(?: (?:la ai|ten gi|nao))?|(?:(?:do|cua) )?ai (?:viet|bien soan|la tac gia)|cua ai', 'Tác giả cuốn này là ai?'),
    (r'(?:xuat ban|in|ra)(?: (?:tu|vao|hoi))? (?:nam nao|nam may|khi nao|bao gio)|nam (?:nao|may|xuat ban)(?: (?:nao|la gi))?', 'Cuốn này xuất bản năm nào?'),
    (r'(?:nha xuat ban|nxb)(?: (?:nao|gi|la gi|ten gi))?', 'Nhà xuất bản cuốn này là gì?'),
    (r'(?:nam |de |xep )?(?:o )?(?:ke|khu|tang|kho|vi tri|cho) nao|(?:nam |de |lay )?o dau|vi tri(?: ke)?|(?:ma|ky hieu) xep gia', 'Cuốn này nằm ở kệ nào?'),
    (r'(?:(?:xin|lay|tao|ghi|cach) )?trich dan(?: (?:theo |kieu |chuan )?ieee)', 'Trích dẫn cuốn này theo IEEE'),
    (r'(?:(?:xin|lay|tao|ghi|cach) )?trich dan(?: (?:theo |kieu |chuan )?apa(?: 7)?)?', 'Trích dẫn cuốn này theo APA'),
    (r'con(?: hang| sach)?(?= khong)|con (?:may|bao nhieu) (?:cuon|ban|quyen)|con (?:ban|cuon) nao|co san', 'Cuốn này còn không?'),
    (rf'(?:doc|xem|tai)(?: (?:online|truc tuyen|toan van|ve|pdf|ban so))+(?: {_POINTER})?(?: duoc)?(?: o dau)?|(?:doc|xem|tai) {_POINTER} (?:online|truc tuyen)(?: duoc)?|(?:cho |xin )?(?:link|lien ket|duong dan)', READ_ONLINE),
    (r'(?:xem )?chi tiet(?: hon)?|thong tin(?: chi tiet)?', 'Tóm tắt cuốn này'),
    (r'(?:ban|file|sach) (?:so|mem|pdf|online|dien tu)(?: co)?|(?:file|pdf|ebook)(?: co)?', READ_ONLINE),
))
_POINTS = re.compile(rf'\b{_POINTER}\b')
_BORROW = re.compile(
    rf'^(?:(?:cho|giup|{_WHO}|muon|can|dang k[iy]|dat|lay|xin|vay) )*(?:muon|dang k[iy]|dat|lay)(?: (?:{_WHO}|luon|ngay|giup))*(?: {_POINTER})(?: (?:ve|luon|duoc|khong|ngay|nhe|nha|a|di))*$')


# "Mượn đi" right after one book. "Muốn đi" and "mượn về nhà được không" are other questions.
_BORROW_SHORT = re.compile(rf'^(?:(?:ok|vay|the|cho|{_WHO}|muon|thi) )*(?:muon|dang k[iy]|dat)(?: (?:luon|ngay|di|nhe|nha|giup|no|cho|{_WHO}|a))+$')


def selected_book(question, history):
    """(book id, the full question) when one book is under discussion and the message is about it, else None."""
    if not history or len(question) > 80 or re.search(r'["“”«»]|\d', re.sub(r'(?i)apa ?7', 'apa', question)):
        return None
    q = normalize(question)
    forms = dict.fromkeys((q, _core(question)))
    if any(_BORROW.match(form) for form in forms) or (_BORROW_SHORT.match(q) and not re.search(r'(?i)\bmuốn đi\b', question)):
        full = 'Mượn cuốn này'
    else:
        full = _asks_about_book(question)
    if full is None:
        return None
    pairs = _pairs(history)
    # Without "cuốn đó" only the reply just above can be meant: "ở đâu" after opening hours is not about a shelf.
    for _, turn in reversed(pairs[-4:] if _POINTS.search(q) else pairs[-1:]):
        ids = turn.get('book_ids') or []
        if ids:
            return (ids[0], full) if len(ids) == 1 else None
    return None


# --- Follow-ups about services ---
_FEES = re.compile(r'\b(?:phi tre|tre han|tra tre|qua han|tien phat|phi phat|dong phat|nop phat|bi phat|1\.000d)\b')
_LOANS = re.compile(r'\b(?:muon sach|dang ky muon|muon duoc|cach muon|muon toi da|han tra|thoi han muon|muon ve|gia han|tra sach)\b')
_RENEWALS = re.compile(r'\bgia han\b')
_HOURS = re.compile(r'\b(?:mo cua|gio phuc vu|may gio|lich phuc vu)\b')
_THESES = re.compile(r'\b(?:luan van|khoa luan|luan an|do an)\b')
_ROOMS = re.compile(r'\bphong (?:hoc nhom|hop|tu hoc|thao luan)\b')
_NUMBER = r'(?:\d{1,3}|mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi)'
_SERVICE_FOLLOWUPS = (
    # (what the last questions were about, the follow-up, the full question; None keeps the reader's words)
    (_FEES, re.compile(r'(?:dong|nop|tra tien|thanh toan)(?: (?:phi|tien|phat))? (?:o dau|cho ai|the nao|bang cach nao|cho nao)'), 'Đóng phí trễ hạn ở đâu?'),
    (_FEES, re.compile(r'(?:dong|nop|tra|thanh toan)(?: (?:phi|tien|phat))? (?:online|qua mang|chuyen khoan|truc tuyen|qua vnpay|bang momo|bang the)(?: (?:duoc )?khong)?'), 'Đóng phí trễ hạn online được không?'),
    (_FEES, re.compile(r'(?:khong|chua|k|ko) (?:dong|nop|tra)(?: (?:phi|tien|phat|no))? (?:thi sao|co sao khong|bi gi khong|thi bi gi|duoc khong)'), 'Nợ phí thì có mượn sách tiếp được không?'),
    (_FEES, re.compile(r'(?:khong|chua|k|ko) tra(?: sach)? (?:luon|nua|lai|gi ca)(?: (?:luon|nua))? (?:thi sao|co sao khong|(?:thi )?bi (?:gi|sao)(?: khong)?)'), 'Không trả sách thì bị gì?'),
    (_FEES, re.compile(r'(?:co )?(?:duoc )?(?:mien|giam|xin mien|xin giam)(?: (?:phi|tien|phat))?(?: (?:duoc )?khong)?'), 'Xin giảm phí trễ hạn được không?'),
    (_RENEWALS, re.compile(r'(?:duoc )?(?:toi da )?(?:may|bao nhieu) lan(?: (?:lan|vay))?'), 'Gia hạn được mấy lần?'),
    (_RENEWALS, re.compile(r'(?:them |duoc |them duoc |duoc them )?(?:bao lau|may ngay|bao nhieu ngay)(?: nua)?'), 'Gia hạn thêm được mấy ngày?'),
    (_LOANS, re.compile(r'(?:duoc )?(?:muon )?(?:toi da |duoc )*(?:may|bao nhieu) (?:cuon|quyen|sach)(?: (?:mot|moi) lan| cung luc)?'), 'Mượn được tối đa mấy cuốn?'),
    (_LOANS, re.compile(r'(?:phai |can |lam thu tuc )*(?:mat|ton|doi|cho)(?: doi)? (?:bao lau|may phut|bao nhieu phut|lau khong)'), 'Thủ tục mượn sách mất bao lâu?'),
    (_LOANS, re.compile(r'(?:trong |duoc |giu |muon |toi da )*(?:bao lau|may ngay|bao nhieu ngay|may tuan)'), 'Mượn sách được bao lâu?'),
    (_LOANS, re.compile(r'(?:duoc )?(?:gia han )?(?:may|bao nhieu) lan'), 'Gia hạn được mấy lần?'),
    (_LOANS, re.compile(r'(?:co )?(?:mat|ton|tinh|thu) (?:phi|tien)(?: gi)? khong|(?:co )?mien phi khong|bao nhieu tien|gia (?:bao nhieu|sao)'), 'Mượn sách có mất phí không?'),
    (_LOANS, re.compile(r'(?:lo |lam )*(?:mat|hong|rach|uot)(?: (?:sach|cuon do))?(?: (?:thi sao|thi lam sao|phai lam gi|co den khong|den bao nhieu))?'), 'Làm mất sách thì đền thế nào?'),
    (_LOANS, re.compile(r'(?:can |phai )*(?:mang|dem|chuan bi|co) (?:theo )?(?:gi|giay to gi|the gi|nhung gi)(?: theo)?'), 'Mượn sách cần mang gì?'),
    (_LOANS, re.compile(r'(?:den|toi|ra|qua)? ?(?:nhan|lay)(?: sach)? (?:o dau|cho nao)|(?:den|toi) (?:dau|cho nao) (?:nhan|lay)'), 'Đăng ký mượn xong thì làm gì?'),
    (_LOANS, re.compile(r'tra (?:o dau|cho nao|the nao)|tra lai (?:o dau|the nao)'), 'Trả sách ở đâu?'),
    (_LOANS, re.compile(r'(?:tra )?tre (?:han )?(?:thi sao|co sao khong|bi gi)|(?:qua han|tre han) (?:thi sao|bi gi)'), 'Trả sách trễ thì sao?'),
    (_THESES, re.compile(r'(?:doc|xem)(?: (?:online|truc tuyen|o nha|toan van))* (?:duoc )?(?:khong|the nao|o dau)'), 'Đọc luận văn online được không?'),
    (_THESES, re.compile(r'(?:tai|download|down)(?: (?:ve|xuong|pdf|toan van|ve may))* (?:duoc )?(?:khong|the nao|o dau)'), 'Tải luận văn về máy được không?'),
    (_THESES, re.compile(r'(?:muon|dem|mang) ve(?: nha)?(?: (?:duoc )?khong| the nao)?'), 'Mượn luận văn về nhà được không?'),
    (_LOANS, re.compile(r'(?:huy|bo|thoi)(?: (?:di|khoi|khong muon nua|dang ky|phieu))*|khong muon nua'), 'Hủy đăng ký mượn thế nào?'),
    (_HOURS, re.compile(r'(?:o |tai )?(?:co so|cho|dau|tang|phong|dia chi)(?: nao)?'), 'Thư viện UTH ở đâu?'),
    (_HOURS, re.compile(r'(?:(?:cac |dip )?ngay )?(?:le|tet|le tet)(?: (?:thi|co|sao|the nao|mo|mo cua|nghi|khong|nhu the nao))*'), 'Ngày lễ thư viện có mở cửa không?'),
    (_ROOMS, re.compile(r'(?:dat|dang k[iy]|muon|xin|book)(?: (?:phong|cho|truoc))? (?:sao|lam sao|the nao|nhu nao|nhu the nao|kieu gi|o dau|cho ai)'), 'Đặt phòng học nhóm thế nào?'),
    (_ROOMS, re.compile(r'(?:duoc |chua |toi da |cho )*(?:may|bao nhieu) (?:nguoi|ban|cho)(?: (?:mot|moi) phong)?'), 'Phòng học nhóm chứa được mấy người?'),
    (None, re.compile(r'(?:can |phai |thi )*(?:goi|lien he|hoi|gap|bao|nhan)(?: (?:cho|voi))? (?:ai|so nao|dau|o dau|cho nao)'), 'Liên hệ thư viện bằng cách nào?'),
    (None, re.compile(r'(?:can |phai )*(?:mang|dem) (?:theo )?(?:gi|giay to gi|the gi|nhung gi)'), 'Mượn sách cần mang gì?'),
    (None, re.compile(r'(?:muon|dem|mang) ve(?: nha)?(?: (?:duoc )?khong)'), 'Mượn sách về nhà được không?'),
)
_DAYS_LATE = re.compile(rf'\b(?P<b>{_NUMBER}) (?P<unit>ngay|tuan)\b')
_COPIES = re.compile(rf'(?:tre |qua han |muon )?(?P<a>{_NUMBER}) (?:cuon|quyen)(?: sach)?(?: (?:thi|la|sao|bao nhieu|nhieu|tien|het|the nao))*')
_FEE_CASE = re.compile(rf'(?P<a>{_NUMBER}) (?:cuon|quyen)(?: sach)? (?:tre|qua han|tra tre|cham|tra cham)(?: han)? (?P<b>{_NUMBER}) (?P<unit>ngay|tuan)')


def standalone(question, history):
    """The full question a short service follow-up stands for, or None."""
    if len(question) > 70 or '\n' in question:
        return None
    core = _core(question)
    case = _FEE_CASE.fullmatch(core)
    if case:
        return f'{case["a"]} cuốn sách trễ hạn {case["b"]} {"tuần" if case["unit"] == "tuan" else "ngày"} thì phí bao nhiêu?'
    pairs = _pairs(history)[-3:]
    if not pairs:
        return None
    asked = [normalize(text) for text, _ in pairs]
    copies, days = _COPIES.fullmatch(core), _DAYS_LATE.search(asked[-1])
    if copies and days and _FEES.search(f'{asked[-1]} {normalize((pairs[-1][1].get("content") or "")[:160])}'):
        # "3 ngày thì bao nhiêu" then "2 cuốn thì sao" is one case.
        return f'{copies["a"]} cuốn sách trễ hạn {days["b"]} {"tuần" if days["unit"] == "tuan" else "ngày"} thì phí bao nhiêu?'
    # The latest question decides; an older one counts only when nothing newer names a subject.
    for text, (_, turn) in zip(reversed(asked), reversed(pairs), strict=True):
        about = f"{text} {normalize((turn.get('content') or '')[:160])}"
        for context, pattern, full in _SERVICE_FOLLOWUPS:
            if (context is None or context.search(about)) and pattern.fullmatch(core) and normalize(full) != normalize(question):
                return full
        # A follow-up of its own ("đọc online được không") does not start a new subject.
        if any(pattern.fullmatch(_core(text)) for _, pattern, _ in _SERVICE_FOLLOWUPS):
            continue
        if len(text.split()) > 3 and not any(context and context.search(about) for context, _, _ in _SERVICE_FOLLOWUPS):
            return None
    return None


# --- Filters on the last search ---
_ASK_LEAD = rf'(?:(?:chi|loc|lay|tim|xem|hien|liet ke|goi y|cho|{_WHO}|muon|can|co|con|nhung|cac|giup|them|loai|uu tien|thich|dang|co the|doi sang|chuyen sang) )*'
_THING = r'(?:(?:cuon|quyen|sach|tai lieu|ket qua|loai|ban|cai|quyen sach)(?: (?:nao|gi))? )?'
_END = r'(?: (?:thoi|khong|ko|nao|a|nua|di|duoc khong|co khong|thi sao|la duoc|nhe|nha|ad|vay|voi|hon))*'
_PRINT = re.compile(rf'{_ASK_LEAD}{_THING}(?:giay|ban giay|ban in|sach in|in){_END}')
_DIGITAL = re.compile(rf'{_ASK_LEAD}{_THING}(?:ban so|tai lieu so|so|online|pdf|ebook|e book|dien tu|doc online|doc duoc online|doc truc tuyen|truc tuyen|tai duoc|toan van){_END}')
_LANGUAGE = re.compile(rf'{_ASK_LEAD}{_THING}(?:bang |ban |viet bang )?tieng (?P<language>anh|viet){_END}')
_SINCE = re.compile(rf'{_ASK_LEAD}{_THING}(?:cua |xuat ban |ra |in )*(?P<way>tu|sau|truoc|trong|nam|moi hon|cu hon)?(?: nam)? ?(?P<year>(?:19|20)\d\d)(?: (?:tro lai day|tro di|den nay|tro ve sau|tro len|ve sau|do lai|den gio))?{_END}')
# "Bỏ sách trước 2010", "không lấy cuốn nào sau 2015"
_LEFT_OUT_YEARS = re.compile(r'(?:(?:thi|vay|cho|giup|em|minh|toi) )*(?:loai bo|bo|loai|tru|khong lay|khong can|khong muon)(?: (?:het|cac|nhung|may|qua|ra|di))* (?:cuon|quyen|sach|tai lieu|ban)(?: (?:nao|cu|xuat ban|ra|in))* (?P<way>truoc|sau) (?:nam )?(?P<year>(?:19|20)\d\d)(?: (?:di|ra|nhe|a|thoi))*')
_RECENT = re.compile(rf'{_ASK_LEAD}{_THING}(?:trong )?(?P<count>\d{{1,2}}) nam (?:gan day|tro lai day|gan nhat|vua qua){_END}')
_LOAN = re.compile(rf'{_ASK_LEAD}{_THING}(?:muon duoc|muon ve(?: nha)?(?: duoc)?|dang k[iy] duoc){_END}')
_NEWER = re.compile(rf'{_ASK_LEAD}{_THING}(?:moi|gan day|cap nhat|moi xuat ban)(?: hon| nhat)?{_END}')
# "Cuốn nào mới nhất" asks about the list on screen, not for a new search.
_IN_THE_LIST = re.compile(r'^(?:(?:trong (?:do|so do|danh sach)|the|vay|thi) )*(?:cuon|quyen|sach|tai lieu|ban) nao moi nhat\b')
_LEVEL = re.compile(rf'{_ASK_LEAD}{_THING}(?:(?:phu hop|danh|thich hop|de hieu|hop)(?: voi)? )*(?:cho )?(?P<level>nguoi moi(?: bat dau| hoc)?|co ban|nhap mon|nang cao|chuyen sau|de hieu|de doc|de hoc|don gian|(?:de|kho)(?= hon)|(?:sinh vien |sv )?nam (?:nhat|1|dau))(?: nhat)?{_END}')
_FIRST_YEAR = re.compile(rf'(?:(?:{_WHO}|la|sinh vien|sv|hoc|dang|moi) )*nam (?:1|nhat|mot|dau)(?: (?:a|thoi|nhe|ne))*')
# "Nên đọc cuốn nào trước": the easiest one of the list.
_FIRST = re.compile(rf'(?:(?:the|vay|thi|{_WHO}|ban|theo ban|nen|can|phai) )*nen (?:doc|hoc|xem|chon|muon) (?:sach )?gi(?: (?:truoc|dau tien|day|a|vay|nhi|bay gio))*|'
                    rf'(?:(?:the|vay|thi|{_WHO}|ban|theo ban|nen|can|phai) )*(?:doc|hoc|xem|chon|muon|bat dau(?: (?:tu|voi))?) (?:tu )?(?:cuon|quyen|sach|tai lieu) nao(?: (?:truoc|dau tien|truoc tien|de|hop|a|vay|nhi|day|thi|nhat|hon|tot))*')
_WHICH_ONE = re.compile(
    rf'(?:(?:trong (?:do|so do|danh sach(?: nay)?|may cuon (?:do|nay))|the|vay|thi|theo ban|ban thay|{_WHO}|nen|doc|chon|muon|xem) )*(?:cuon|quyen|sach|tai lieu|ban) nao (?:(?:thi|la|se|co) )*'
    r'(?:nen (?:doc|chon|muon|hoc|xem)|dang (?:doc|xem)|ok|oke|thich hop|de hieu|de doc|de hoc|co ban|don gian|phu hop|hop|chi tiet|day du|tot|hay|on|moi|cu|kho|nang cao|chuyen sau)(?: (?:hon|nhat|truoc|voi nguoi moi|cho nguoi moi|voi (?:toi|minh|em)|cho (?:toi|minh|em)|bat dau|a|vay|nhi|the))*')
_MORE = re.compile(
    rf'{_ASK_LEAD}(?:{_THING}(?:khac|nua|tiep|tiep theo|con lai)|them(?: {_THING.strip()})?|xem them|them nua|tiep(?: theo)?|(?:may|nhung|vai|\d) (?:cuon|quyen|sach|tai lieu) (?:khac|nua)){_END}'
    # "Thêm vài cuốn", "còn cuốn nào không": the list goes on.
    rf'|(?:(?:cho|xem|goi y|tim|lay|{_WHO}|muon|can|voi|a|the|vay) )*them (?:may|nhung|vai|mot vai|mot it|it|\d) (?:cuon|quyen|sach|tai lieu){_END}'
    r'|(?:(?:the|vay|a) )*con (?:cuon|quyen|sach|tai lieu) (?:nao|gi)(?: (?:khong|ko|k|a|nua|vay))+')
# "Có giáo trình không", "cuốn nào có bài tập": the kind of book, not a new subject.
_KIND_NAMES = {'giao trinh': ('giáo trình', ('giáo trình',)), 'bai giang': ('bài giảng', ('bài giảng',)), 'bai tap': ('sách bài tập', ('bài tập', 'trắc nghiệm', 'bài giải', 'lời giải')),
               'luan van': ('luận văn', ('luận văn',)), 'khoa luan': ('khóa luận', ('khóa luận',)), 'do an': ('đồ án', ('đồ án',)), 'luan an': ('luận án', ('luận án',)),
               'tap chi': ('tạp chí', ('tạp chí',))}
_KIND = re.compile(rf'{_ASK_LEAD}{_THING}(?:(?:co|la|kem|dang|kieu) )*(?P<kind>{"|".join(_KIND_NAMES)})(?: (?:tot nghiep|thac si|tien si|khoa hoc|kem theo|loi giai|dap an))*{_END}')
_GRADE = re.compile(r'(?:(?:the|vay|con|co|len|xuong|trinh do|cap do|muc) )*(?P<grade>n[1-5]|[abc][12]|hsk ?\d|topik(?: (?:\d|i|ii))?|toeic|ielts|toefl|vstep)(?: (?:thi sao|khong|nua|a|nhe|co khong|di))*')
_ABOUT = re.compile(rf'^(?:(?:the|vay|con|roi|a|thi|{_WHO}|muon|tim|y) )*(?:ve|mon|chu de|nganh|de tai) (?P<topic>.+?)(?: (?:thi sao|nua|thi the nao|nhe|a|di|voi|co khong))*$')
_SWITCH = re.compile(r'^(?:doi|chuyen) sang (?:chu de |mon )?(?P<topic>.+?)(?: di| nhe| a)?$')
_RETURN_TOPIC = re.compile(r'^(?:quay|tro) lai (?:chu de |mon |sach ve )?(?P<topic>.+?)(?: di| nhe| a)?$')
_CLEAR_FILTER = re.compile(r'^(?:bo|go|xoa) (?:dieu kien|bo loc|loc) (?:ve )?(ngon ngu|tieng anh|tieng viet|nam|nam xuat ban|dinh dang|trinh do)(?: di| nhe| a)?$')
_ALSO = re.compile(r'^(?:(?:the|vay|con) )+(?P<topic>.+?) (?:thi sao|thi the nao)$')
_OPEN_SEARCH = re.compile(rf'^(?:(?:{_WHO}|can|muon|tim|cho|xin|giup|kiem|voi|goi y|mua|co|mot|vai|cuon|quyen) )*(?:sach|tai lieu|giao trinh|cuon sach|sach nao)(?: (?:gi|nao|voi|a|di|duoc khong|tham khao|hay))*$')


def _plain_subject(text):
    """"có sách về nguyên lý máy không" is about "nguyên lý máy". "Sách giấy" and "tài liệu tiếng Anh" describe the copy."""
    if _read_filter(text, Refinement()) or re.search(r'(?i)\b(?:tiếng|tieng) \w+\W*$', text):
        return ''
    asked = asked_subject(text)
    return asked[0] if asked else english_subject(text) if text.isascii() else ''


def sets_level(text):
    """Whether this message asks for easier or harder books."""
    wanted = _read_filter(text, Refinement())
    return bool(wanted and wanted.level)


_AVAILABLE = r'(?:(?:co|hien) )?con (?:co the muon|muon (?:duoc|dc)|ban de muon|san de muon)'
_ORDER = r'(?:(?:sap xep|xep|uu tien|cho) )?(?:cuon |sach )?moi nhat(?: len)? truoc'
_FORMAT = r'(?P<digital>tai lieu so|sach so|(?:sach|tai lieu|ban) dien tu|ban so|ebook)|(?P<printed>ban in|ban giay|sach giay|sach in)'
_CONDITION = re.compile(
    rf'\b(?:{_FORMAT}|(?P<language>(?:bang |ban )?tieng (?:viet|anh))|(?P<available>{_AVAILABLE})|(?P<newest>{_ORDER}|(?:ban )?moi nhat))\b')
_OPENING = re.compile(
    rf'^(?:co (?=(?:sach|tai lieu|giao trinh|ebook) ))?(?:(?:{_WHO}|tim|kiem|cho|xin|goi y|muon|can|giup|vai|nhung|cac|cuon|quyen|lay|xem|loc|sach|tai lieu|nao|ve|chu de|\d{{1,2}}(?= (?:cuon|quyen) )) )*'
    r'(?:(?P<material>giao trinh|luan van|khoa luan) (?:(?:thac si|tien si|tot nghiep) )?(?:ve )?)?')
# "Sách trước năm 2000 về thủy lợi": the years stand in front of the topic.
_YEARS_FIRST = re.compile(r'\b(?:19|20)\d\d(?: tro (?:di|lai|len|ve sau|ve truoc))? ve \w')


def combined_search(text):
    """Take independent filters out before parsing the topic. Remove 'bản in' before 'in từ năm ...'."""
    q = normalize(text)
    if (len(text) > 180 or re.search(r'["“”;\n]|://', text)
            or not (_CONDITION.search(q) or _YEARS_FIRST.search(q))
            or re.search(r'\b(?:khong lay|khong can|khong phai|ngoai tru|loai tru|tac gia|nha xuat ban|nxb|co so [123]|hoc tieng|luyen tieng|cho biet|uu tien sach moi tu|so sanh|thu vien so|dang nhap|tai ve|\d+ (?:sach|tai lieu)|tre (?:\d|han)|qua han|(?:bi|da|dang) (?:tre|phat|muon)|muon roi)\b', q)):
        return None
    if _read_filter(text, Refinement()) is not None:
        return None
    pairs = _typed_words(text)
    folded = _folded(pairs)
    flags = {}
    for match in reversed(list(_CONDITION.finditer(folded))):
        flags[match.lastgroup] = match[0]
        pairs = _cut(pairs, folded, match.span())
    rest = ' '.join(word for word, _ in pairs)
    rest = re.sub(r'(?i)^(?:có|co) (?=(?:về|ve|nào|nao) )', '', rest)
    period = read_period(rest)
    if period and not period.bare:
        rest = period.rest
    else:
        period = None
    if period and period.since > today().year:
        return None
    start = _OPENING.match(normalize(rest) + ' ')
    material = start['material']
    if len(flags) + bool(period) + bool(material) < 2 and not (
            'available' in flags or 'printed' in flags or re.search(rf'\b{_ORDER}\b', q) or (period and _YEARS_FIRST.search(q))
            or ('language' in flags and re.match(r'(?:tim |co |cho em |can |goi y )?(?:sach|tai lieu) (?!tieng|hoc|day|luyen|on |ngu phap|van pham|giao tiep|tu vung|tu hoc|phat am|nghe |noi |doc |viet |thi |bai tap)', q) and not parse_language_request(text))):
        return None
    if flags.keys() == {'available'} and not period and not material and re.search(r'\b(?:khong|ko|k)$', q):
        # Asking whether a particular title is available calls for each edition's status.
        return None
    if 'printed' in flags and 'digital' in flags:
        return None
    topic = ' '.join(rest.split()[start[0].count(' '):])
    topic = re.sub(r'(?i)(?:\s+(?:và|va|thôi|thoi|nhé|nhe|nha|ạ|không|khong|ko|(?:giúp|giup|cho)(?: (?:em|mình|minh|tôi|toi))?|với|voi|ad))+$', '', topic)
    topic = re.sub(r'(?i)^(?:mà|và)\s+(?:về\s+)?|[\s,]+(?:(?:dành\s+)?cho\s+(?:sinh viên|sinh vien|sv)(?:\s+(?:năm|nam)\s+\w+)?)?[\s,]*$', '', topic)
    if not topic or normalize(topic) in ('khong', 'ko', 'k', 'thoi', 'co phai') or len(topic) > 90 or is_no_subject(topic) or parse_language_study(text):
        return None
    label, words = _KIND_NAMES[material] if material else ('', ())
    return Refinement(topic, kind='digital' if 'digital' in flags else 'books' if 'printed' in flags else 'all',
                      since=period.since if period else 0, until=period.until if period else 0,
                      language=flags['language'].split()[-1] if 'language' in flags else '',
                      newest='newest' in flags, available='available' in flags, label=label, words=words,
                      count=int(count[1]) if (count := re.search(r'\b(\d{1,2}) (?:cuon|quyen)\b', q)) else 0)


def _read_filter(text, wanted):
    """Add the filter typed in one message to `wanted`, or return None when it is not one."""
    q = normalize(text)
    if clear := _CLEAR_FILTER.fullmatch(q):
        field = clear[1]
        if field.startswith('nam'):
            return replace(wanted, since=0, until=0)
        if field == 'dinh dang':
            return replace(wanted, kind='all')
        if field == 'trinh do':
            return replace(wanted, level='')
        return replace(wanted, language='')
    without = only_left_out(text)
    if without:
        return replace(wanted, without=without)
    # "Khó quá, có cuốn nào dễ hơn không": the remark in front says why.
    q = _ASIDE_FIRST.sub('', q, count=1) or q
    core = _LEAD.sub('', q, count=1) or q
    if len(re.findall(r'\b(?:19|20)\d\d\b', core)) == 2:
        period = read_period(core)
        if period and period.since and period.until and re.fullmatch(_END, ' ' + period.rest if period.rest else ''):
            return replace(wanted, since=period.since, until=period.until)
    for form in dict.fromkeys((q, core)):
        if re.fullmatch(rf'{_ASK_LEAD}{_THING}{_AVAILABLE}{_END}', form):
            return replace(wanted, available=True)
        if re.fullmatch(rf'{_ORDER}{_END}', form):
            return replace(wanted, newest=True)
        if _MORE.fullmatch(form):
            return replace(wanted, more=True)
        if _PRINT.fullmatch(form):
            return replace(wanted, kind='books')
        if _LOAN.fullmatch(form):
            return replace(wanted, kind='loan')
        if _DIGITAL.fullmatch(form):
            return replace(wanted, kind='digital')
        if match := _LANGUAGE.fullmatch(form):
            return replace(wanted, language=match['language'])
        if match := _RECENT.fullmatch(form):
            return replace(wanted, since=today().year - int(match['count']))
        if match := _LEFT_OUT_YEARS.fullmatch(form):
            year = int(match['year'])
            return replace(wanted, since=year, until=0) if match['way'] == 'truoc' else replace(wanted, since=0, until=year)
        if match := _SINCE.fullmatch(form):
            year, way = int(match['year']), match['way']
            if way in ('truoc', 'cu hon'):
                return replace(wanted, until=year - 1, since=wanted.since if wanted.since < year else 0)
            after = way in ('sau', 'moi hon')
            open_ended = after or way == 'tu' or re.search(r'\b(?:tro|den nay|ve sau|do lai|den gio)\b', form)
            upper = wanted.until if wanted.until >= year + after else 0
            return replace(wanted, since=year + after, until=upper if open_ended else year)
        if match := _KIND.fullmatch(form):
            label, words = _KIND_NAMES[match['kind']]
            return replace(wanted, label=label, words=words)
        if _FIRST.fullmatch(form) or _FIRST_YEAR.fullmatch(form):
            return replace(wanted, level='cho người mới bắt đầu')
        if match := _LEVEL.fullmatch(form):
            return replace(wanted, level='nâng cao' if match['level'] in ('nang cao', 'chuyen sau', 'kho') else 'cho người mới bắt đầu')
        if _NEWER.fullmatch(form) and not _IN_THE_LIST.match(q):
            return replace(wanted, newest=True)
    return None


_BARE_LANGUAGE = re.compile(r'(?:sach )?tieng (?:anh|viet)')
_THANKS = re.compile(r'^(?:cam on|thanks?|ok|oke|vang|da|u|uh|hay qua|tot qua|duoc)\b')
# "Mắc quá", "nhiều vậy": said about the list, not a new subject.
_ASIDE = re.compile(r'(?:(?:sao|cung|hoi|toan|thay|nhin|may cuon nay) )*(?:mac|dat|day|mong|cu|nhieu|it|kho|dai|ngan|la|hay|chan)(?: (?:qua|vay|the|ghe|nhi|a|roi|ta|troi))+')
_ASIDE_FIRST = re.compile(rf'^(?:{_ASIDE.pattern}) (?=(?:co|con|cho|tim|lay|cuon|quyen|sach)\b)')
_PICKS_ONE = re.compile(r'^(?:(?:con|co|vay|the|thi|cho|quay lai|xem) )*(?:cuon|quyen|no)\b|\b(?:cuon|quyen|so|thu) (?:\d|nao|nay|do)\b|\b(?:tac gia|cam on|hay nhat|tot nhat)\b')


def _search_topic(text, found):
    """The subject of an ordinary search message, spelled as typed, with the filters it already held."""
    if found and (switch := _SWITCH.fullmatch(normalize(text))):
        start = len(normalize(text)[:switch.start('topic')].split())
        words = text.strip(' .?!').split()
        return Refinement(' '.join(words[start:start + len(switch['topic'].split())]))
    if combined := combined_search(text):
        return combined
    if _PICKS_ONE.search(normalize(text)) and not re.match(r'^(?:(?:tim|cho|co|can|toi|minh|em|muon) )*(?:cuon |quyen )?sach (?!(?:nao|so|thu|nay|do)\b)', normalize(text)):
        return None
    period = read_period(text)
    if period and not period.bare:
        dated = _search_topic(period.rest, found)
        return dated and replace(dated, since=period.since, until=period.until)
    text = restate(text) or plain_book_request(text) or text
    study = parse_language_study(text)
    if study:
        return Refinement(study[0], level=study[1])
    request = parse_topic_request(text)
    if request:
        return Refinement(request.topic, 'digital' if request.kind == 'digital' else 'all', request.year, 0 if request.since else request.year,
                          newest=request.newest, label=request.label, words=request.words)
    language = parse_language_request(text)
    if language:
        return Refinement(language[0], language=language[1])
    named = (parse_exact_topic(text) or ('',))[0] or parse_count_question(text)
    if named:
        return Refinement(named)
    subject = _plain_subject(text)
    if subject:
        return Refinement(subject)
    if is_book_request(text) and not is_no_subject(re.sub(r'(?i)^.*?\b(?:cuốn|cuon|quyển|quyen)\b', '', text)):
        topic = typed_query(text, book_query(text)) or re.sub(r'(?i)^.*?\b(?:sách|sach|giáo trình|giao trinh|tài liệu|tai lieu)\b\s*(?:về\b|ve\b)?', '', text).strip(' .?!')
        return Refinement(topic) if normalize_catalog(topic) and len(topic) <= 80 else None
    if found and len(text.split()) <= 8 and not re.search(r'\d|\b(?:cuon|quyen|nao|khong|gi|sao|dau)\b', normalize(text)):
        return Refinement(text.strip(' .?!'))
    return None


# "Lập trình cho người mới", "cho người mới bắt đầu học kế toán": a level and a subject.
_NEWCOMER = r'(?:(?:dành|danh)\s+)?cho\s+(?:người|nguoi)\s+(?:mới|moi)(?:\s+(?:bắt đầu|bat dau))?'
_FOR_NEWCOMERS = (re.compile(rf'(?i)^{_NEWCOMER}(?:\s+(?:học|hoc|với|voi|về|ve))*\s+(?P<topic>\S.*)$'), re.compile(rf'(?i)^(?P<topic>\S.*?)\s+{_NEWCOMER}(?:\s+(?:học|hoc))?$'))


def _level_apart(wanted):
    match = next((found for pattern in _FOR_NEWCOMERS if (found := pattern.match(wanted.topic))), None) if wanted and not wanted.level else None
    return replace(wanted, topic=match['topic'], level='cho người mới bắt đầu') if match else wanted


_THIS_BOOK = r'(?:(?:cuon|quyen|sach|truyen|tai lieu|giao trinh|bo|ban)(?: (?:sach|truyen))? (?:nay|do|kia|ay|vua roi|tren))'
_BOOK_ALONE = re.compile(rf'(?:(?:the|vay|con|thi|{_WHO}|xem|tim|hoi ve|muon hoi|cho|thay|co|bao|can) )*{_THIS_BOOK}(?: (?:thi sao|the nao|nhu the nao|sao|di|a|nhe|vay|voi|giup|ra sao))*')
# What readers ask of a book that no record holds.
_NOT_RECORDED = (
    ('số trang', re.compile(r'\b(?:(?:may|bao nhieu) trang|so trang|day (?:khong|ko|k|may|bao nhieu|co|lam|qua)|mong (?:khong|ko|k))\b')),
    ('giá bán', re.compile(r'\b(?:gia (?:bao nhieu|sao|the nao|bia|tien|ca)|bao nhieu tien|may tien|(?:dat|mac|re) (?:khong|ko|k)|mua (?:lai|o dau|duoc|dut))\b|\bmuon mua\b')),
    ('số tập', re.compile(r'\b(?:may|bao nhieu) (?:tap|phan|quyen|cuon)\b|\b(?:tron bo|du bo)\b')),
    ('bản dịch', re.compile(r'\b(?:ban dich|dich (?:sang|ra)|duoc dich|(?:ban|cuon|quyen) (?:bang )?tieng (?:anh|viet|nhat|trung|han|phap|nga|duc))\b')),
    ('khổ sách và bìa', re.compile(r'\b(?:kho (?:giay|sach)|kich thuoc|to (?:khong|ko)|nang (?:khong|ko|bao nhieu)|bia (?:cung|mem|mau))\b')),
)


WHICH_BOOK = 'Bạn đang hỏi về **cuốn nào**? Bạn nhắn tên sách, hoặc tìm sách trước rồi hỏi tiếp “cuốn này”, mình tra đúng cuốn đó.'


def _without_maps(question):
    """The folded message. "Bản đồ" is a map and folds to the letters of "bản đó", this copy."""
    return normalize(re.sub(r'(?<!\w)bản đồ(?!\w)', ' ', unicodedata.normalize('NFC', question), flags=re.IGNORECASE))


def names_this_book(question):
    """Whether the message speaks of "cuốn này" and names no title."""
    # "Nó" points, "nợ" is a debt and folds to the same letters.
    return bool(len(question) <= 80 and (re.search(rf'\b{_THIS_BOOK}\b', _without_maps(question)) or re.search(r'(?<!\w)nó(?!\w)', unicodedata.normalize('NFC', question).lower())))


def counts_copies_of_this(question):
    """"Sách này còn mấy bản": about one book, by its pointer alone."""
    return names_this_book(question) and bool(re.search(r'\bcon (?:may|bao nhieu) (?:ban|cuon|quyen)\b', normalize(question)))


def only_this_book(question):
    """"Cuốn này", "quyển đó thế nào": nothing but the pointer."""
    return bool(_BOOK_ALONE.fullmatch(_without_maps(question)))


def not_recorded(question):
    """What the message asks about "cuốn này" that no record holds, such as its pages or price, or an empty string."""
    if not names_this_book(question):
        return ''
    q = normalize(question)
    if re.search(r'\b(?:rach|hong|uot|mat|lam mat|phat|den tien|boi thuong|tru tien|bi tru|muon|tra)\b', q) and not re.search(r'\bmua\b', q):
        # A damaged copy or a loan, not what the record says.
        return ''
    return next((name for name, pattern in _NOT_RECORDED if pattern.search(q)), '')


def missing_subject(question):
    """The subject of a search that found nothing, when it can be repeated to the reader as typed. Otherwise an empty string."""
    wanted = _level_apart(_search_topic(question, False)) if len(question) <= 160 else None
    topic = wanted.topic.strip(' .?!') if wanted else ''
    if not 2 <= len(topic) <= 60 or re.search(r'[<>{}`|\\=*_\[\]]|://|\d{6}', topic) or re.search(r'\b(?:khong|ko|k|con|nao|gi|sao|shop|ad)\b', normalize(topic)) or is_no_subject(topic):
        return ''
    return topic


def read_dated_search(question):
    """"Sách python sau 2020" as a search with its years, plus those years. (None, None) when the message has none."""
    if len(question) > 160 or '\n' in question or re.search(r'["“”«»;]|://', question):
        return None, None
    if re.search(r'\b(?:khong (?:lay|phai|can|muon)|ngoai tru|loai tru|tru cuon|dinh chinh)\b', normalize(question)):
        # "Năm 2018, không lấy C++" names one record.
        return None, None
    request, period = parse_topic_request(question), read_period(question)
    if not period or (request and request.year):
        return None, None
    wanted = _search_topic(period.rest, False)
    return wanted and replace(wanted, since=period.since, until=period.until), period


def read_refinement(question, history):
    """The last search plus every filter since, ending with this message. None when this message is something else."""
    if not history or len(question) > 90 or '\n' in question or re.search(r'["“”«»]', question):
        return None
    pairs = _pairs(history)
    wanted, last = None, _read_filter(question, Refinement())
    back = _RETURN_TOPIC.fullmatch(normalize(question))
    if last is None and not back:
        return None
    filters, shown = [], []
    after_return = 0
    for text, turn in reversed(pairs[-10:]):
        ids = turn.get('list_book_ids') or turn.get('book_ids') or []
        # Replay only the requested search and its contiguous refinements.
        # A switch to a different subject starts a separate set of filters.
        if back:
            if _read_filter(text, Refinement()) is not None and ids:
                filters.append(text)
                continue
            previous = _search_topic(text, True) if ids else None
            if previous and normalize(previous.topic) == back['topic']:
                wanted = previous
                break
            del filters[after_return:]
            continue
        if ids and (back := _RETURN_TOPIC.fullmatch(normalize(text))):
            after_return = len(filters)
            shown += ids
            continue
        step = _read_filter(text, Refinement())
        if step is not None:
            # A filter that left nothing is dropped, so the next one starts from books again.
            filters += [text] if ids else []
            shown += ids
            continue
        if _asks_about_book(text):
            continue
        if _GRADE.fullmatch(normalize(text)):
            # "N4 thì sao" goes on with the language named before.
            shown += ids
            continue
        wanted = _level_apart(_search_topic(text, bool(turn.get('book_ids'))))
        if wanted:
            shown += ids
            break
        # Opening hours or fees in between start another subject. "Cảm ơn" does not.
        if filters and _BARE_LANGUAGE.fullmatch(normalize(filters[-1])):
            break
        if not _PICKS_ONE.search(normalize(text)) and not _THANKS.match(normalize(text)) and not _ASIDE.fullmatch(normalize(text)):
            return None
    if back and not wanted:
        return None
    if not wanted:
        # "Sách tiếng Anh" filters an earlier list. With no earlier list it is the search itself, and so is "tiếng anh".
        opening = next((text for text in reversed(filters) if re.match(r'(?:\w+ ){0,3}(?:sach|giao trinh|tai lieu) tieng (?:anh|viet)', normalize(text))), None)
        if not opening and filters and _BARE_LANGUAGE.fullmatch(normalize(filters[-1])):
            opening = filters[-1]
        if opening:
            wanted = Refinement('tiếng Anh' if 'anh' in normalize(opening).split() else 'tiếng Việt')
            filters.remove(opening)
    if not wanted:
        # The first search scrolled out of the turns kept. Our own reply still names its subject.
        named = next((match[1] for _, turn in reversed(pairs) if turn.get('book_ids')
                      and (match := re.search(r'\bvề \*\*([^*]{2,80})\*\*', turn.get('content') or ''))), '')
        if not named:
            return None
        wanted = Refinement(named)
    if not _RETURN_TOPIC.fullmatch(normalize(question)):
        filters.insert(0, question)
    for text in reversed(filters):
        wanted = _read_filter(text, replace(wanted, more=False))
    return replace(wanted, shown=tuple(dict.fromkeys(shown)))


_PICK = re.compile(r'^(?:(?:con|the|vay|xem|chon|lay|cho|toi|minh|em|muon xem|muon chon) )*(?:cuon|quyen|sach|so|thu|cai|tai lieu)(?: sach)?(?: so| thu)? (?P<number>\d{1,2})(?: (?:thi sao|di|nhe|a|nha|giup|thoi))*$')


def picked_number(question):
    """The number in "cuốn 3" or "xem số 3", when the message asks nothing else about it."""
    q = normalize(question)
    match = _PICK.match(q)
    if match:
        return int(match['number'])
    match = _THIS_ONE.fullmatch(q)
    return _ORDINALS[match['place']] if match and (match['place'] != 'dau' or len(q.split()) > 1) else None


def wants_to_borrow(question):
    """"Mượn luôn", "đăng ký đi": a book is meant, but the message does not say which."""
    return bool(_BORROW_SHORT.match(normalize(question)) and not re.search(r'(?i)\bmuốn đi\b', question))


def opens_search(question):
    """"Tìm sách", "cho mình xin vài cuốn sách": a search without its subject."""
    q = normalize(question)
    return bool(_OPEN_SEARCH.fullmatch(q) and not re.search(r'\b(?:hay|nao|gi)\b', q))


# "Cái đầu tiên", "cái thứ hai" on their own mean a book of the list.
_ORDINALS = {'dau': 1, 'dau tien': 1, 'thu nhat': 1, 'thu hai': 2, 'thu ba': 3, 'thu tu': 4, 'thu nam': 5}
_THIS_ONE = re.compile(rf'(?:(?:con|the|vay|xem|chon|lay|cho|{_WHO}|muon xem|muon chon) )*(?:(?:cai|cuon|quyen|ban|sach) )?(?P<place>{"|".join(sorted(_ORDINALS, key=len, reverse=True))})(?: (?:thi sao|di|nhe|a|nha|giup|thoi))*')
_BARE_NUMBER = re.compile(r'\b(?P<noun>cuốn|cuon|quyển|quyen) (?P<number>\d{1,2})\b(?! (?:năm|nam|ngày|ngay|tháng|thang|tuần|tuan)\b)', re.IGNORECASE)
_ORDINAL_BOOK = re.compile(r'\b(cuốn|cuon|quyển|quyen) ((?:thứ|thu) (?:nhất|nhat|hai|ba|tư|tu|năm|nam))\b', re.IGNORECASE)
_LAST = re.compile(r'\b(?P<noun>cuốn|cuon|quyển|quyen) (?:cuối cùng|cuoi cung|cuối|cuoi|chót|chot)\b', re.IGNORECASE)


def spell_position(question, size):
    """"Tóm tắt cuốn 1" as "Tóm tắt cuốn số 1", and "cuốn cuối" as its number in a list of `size` books."""
    if match := _ORDINAL_BOOK.search(question):
        return _ORDINAL_BOOK.sub(f'{match[1]} số {_ORDINALS[normalize(match[2])]}', question, count=1)
    if _LAST.search(question):
        return _LAST.sub(rf'\g<noun> số {size}', question)
    return _BARE_NUMBER.sub(r'\g<noun> số \g<number>', question)


def keep_shown_list(reply, question, history):
    """A reply about one book keeps the list it was picked from, so "cuốn số 2" still counts in that list."""
    books = reply.get('books') or []
    if len(books) == 1 and not _new_list(question) and len(reply.get('list_book_ids') or []) < 2:
        shown = next((ids for turn in reversed(history or []) for ids in (turn.get('book_ids') or [], turn.get('list_book_ids') or []) if len(ids) > 1), [])
        if books[0].get('id') in shown:
            reply['list_book_ids'] = list(shown)[:5]
    return reply


# --- English follow-ups, answered like the Vietnamese ones ---
_IT = r'(?:it|this|that|this (?:one|book)|that (?:one|book)|the book)'
_ENGLISH = tuple((re.compile(rf'^(?:(?:ok|and|so|please|can you|could you|i want to|i would like to|what about|how about) )*(?:{pattern})(?: please| for me| thanks| thank you)*$'), plain) for pattern, plain in (
    (r'(?:(?:do you have |are there |is there |have you got )?(?:any(?:thing)?|something|some) )?newer(?: ones?| books?)?|(?:the )?(?:newest|latest)(?: ones?| books?)?', 'Có cuốn nào mới hơn không?'),
    (r'(?:(?:do you have |are there |have you got )?any(?:thing)? (?:others?|else|more)|(?:show |give |see )?(?:me )?(?:some )?(?:more|others?)|others?|next)(?: (?:ones?|books?))?', 'Xem thêm'),
    (r'(?:the )?(?:first|1st)(?: (?:one|book))?', 'cuốn số 1'),
    (r'(?:the )?(?:second|2nd)(?: (?:one|book))?', 'cuốn số 2'),
    (r'(?:the )?(?:third|3rd)(?: (?:one|book))?', 'cuốn số 3'),
    (r'(?:the )?(?:fourth|4th)(?: (?:one|book))?', 'cuốn số 4'),
    (r'(?:the )?(?:fifth|5th|last)(?: (?:one|book))?', 'cuốn cuối'),
    (rf'is {_IT} (?:still )?(?:available|in stock|on the shelf)|(?:do you have|are there) (?:any )?copies(?: left)?', 'Cuốn này còn không?'),
    (rf'who (?:wrote|is the author of|writes) {_IT}|who is (?:the|its) author|(?:the )?author', 'Tác giả cuốn này là ai?'),
    (rf'when was {_IT} published|what year(?: was {_IT} published)?', 'Cuốn này xuất bản năm nào?'),
    (rf'(?:how (?:can|do|to) ?(?:i )?|can i |may i )?borrow {_IT}', 'Mượn cuốn này'),
    (rf'(?:summari[sz]e|summary)(?: (?:of )?{_IT})?|what is {_IT} about', 'Tóm tắt cuốn này'),
    (rf'(?:cite|citation|reference)(?: (?:for |of )?{_IT})?|how (?:do|can|to) ?(?:i )?cite {_IT}', 'Trích dẫn cuốn này theo APA'),
    (rf'where is {_IT}|which shelf', 'Cuốn này nằm ở kệ nào?'),
    (rf'can i (?:read|download) {_IT} online|(?:read|download) {_IT}(?: online)?|is there (?:a |an )?(?:pdf|ebook|online version)', READ_ONLINE),
    (r'(?:only |just )?(?:ebooks?|online|digital|pdf)(?: (?:books?|ones?))?(?: only)?', 'Chỉ tài liệu số'),
    (r'(?:only |just )?(?:printed|paper|print|physical)(?: (?:books?|ones?))?(?: only)?', 'Chỉ sách giấy'),
    (r'(?:only |just )?(?:in )?english(?: (?:books?|ones?))?(?: only)?', 'Chỉ tiếng Anh'),
    (r'(?:only |just )?(?:in )?vietnamese(?: (?:books?|ones?))?(?: only)?', 'Chỉ tiếng Việt'),
))


def from_english(question):
    """The Vietnamese follow-up a short English one stands for, or None."""
    if len(question) > 60 or not question.isascii():
        return None
    q = normalize(question.replace("'s", ' is'))
    return next((plain for pattern, plain in _ENGLISH if pattern.match(q)), None)


def _new_list(text):
    """Whether the message searched or filtered, so its result is a list of its own even with one book in it."""
    if _asks_about_book(text) or _PICKS_ONE.search(normalize(text)):
        return False
    return is_book_request(text) or _read_filter(text, Refinement()) is not None


def cut_to_list(question, history):
    """The turns up to the last list shown, when "cuốn số 2" still means that list after a few questions about it."""
    if not history or not re.search(r'\b(?:(?:cuon|quyen|sach|so|thu|tai lieu)(?: sach)? (?:so |thu )?(?:\d{1,2}|mot|hai|ba|tu|nam|nhat|nhi|dau|cuoi)(?: tien| cung)?|so sanh)\b', normalize(question)):
        return None
    pairs = _pairs(history)
    for index in range(len(pairs) - 1, max(-1, len(pairs) - 12), -1):
        text, turn = pairs[index]
        found = turn.get('book_ids') or []
        if not found and _read_filter(text, Refinement()):
            # "Bạn đã xem hết" showed nothing new, so the numbers still belong to the list above it.
            continue
        if len(found) > 1 or (found and index < len(pairs) - 1 and is_book_request(text) and not _asks_about_book(text) and not _PICKS_ONE.search(normalize(text))):
            return None if index == len(pairs) - 1 else [part for typed, reply in pairs[:index + 1] for part in ({'role': 'user', 'content': typed}, reply)]
        normalize(text)
        # Opening hours in between do not replace the list. A new search does, even one that found a single book.
        if _new_list(text) and (turn.get('book_ids') or is_book_request(text)):
            return None
    return None


def asks_for_more(question):
    """"Sách khác", "xem thêm": means nothing without a subject."""
    wanted = _read_filter(question, Refinement()) if len(question) <= 60 else None
    return bool(wanted and wanted.more)


def offer_comparison(question, reply):
    """"So sánh 2 cuốn kinh tế vi mô" lists the books, then one tap compares them."""
    if len(reply.get('books') or ()) < 2 or not re.search(r'\b(?:so sanh|doi chieu)\b', normalize(question)) or 'Đối chiếu theo biểu ghi' in reply['answer']:
        return reply
    ask = 'So sánh cuốn số 1 và cuốn số 2'
    return {**reply, 'answer': f'{reply["answer"]}\n\nBấm **{ask}** để đối chiếu từng mục, hoặc nhắn hai số khác trong danh sách.', 'suggestions': [ask, *(reply.get('suggestions') or [])[:3]]}


def compares(question):
    """Whether the message asks which of several books to take: "cuốn nào dễ hiểu hơn", "nên đọc cuốn nào trước"."""
    if len(question) > 80:
        return False
    return any(pattern.fullmatch(form) for form in dict.fromkeys((normalize(question), _core(question))) for pattern in (_FIRST, _WHICH_ONE))


def continued_search(question, history):
    """"Về kế toán" after "tìm sách" is a full request. So is "còn java thì sao" after a search."""
    pairs = _pairs(history)
    if not pairs or len(question) > 90 or '\n' in question or is_book_request(question):
        return None
    last_text, last_turn = pairs[-1]
    if _asks_about_book(question):
        return None
    year = _read_filter(question, Refinement())
    if year and year.since and last_turn.get('book_ids') and re.search(r'\b(?:tac gia|cua (?:ong|ba|thay|co))\b', normalize(last_text)) and not re.search(r'\d', last_text):
        period = f'năm {year.since}' if year.until else f'từ năm {year.since}'
        return f'{last_text.strip(" .?!")} xuất bản {period}'
    study, grade = parse_language_study(last_text), _GRADE.fullmatch(normalize(question))
    if study and grade:
        return f'Tìm sách {study[0]} {grade["grade"].upper()}'
    volume = re.fullmatch(r'(?:(?:con|co|cho|lay|the) )*(?P<unit>tap|phan|quyen) (?P<number>\d|[ivx]{1,4})(?: (?:thi sao|khong|a|nhe))*', normalize(question))
    if volume and last_turn.get('book_ids'):
        before = _search_topic(last_text, True)
        before = before.topic if before else (continued_search(last_text, history[:-2]) or '').removeprefix('Tìm sách ')
        if before:
            return f'Tìm sách {before} {volume["number"]}'
    if _read_filter(question, Refinement()):
        return None
    level = only_level(last_text)
    opened = level or bool(_OPEN_SEARCH.fullmatch(normalize(last_text)))
    q = normalize(question)
    match = _ABOUT.match(q) if opened or last_turn.get('book_ids') else None
    match = match or (_ALSO.match(q) if last_turn.get('book_ids') else None)
    if not match and last_turn.get('book_ids') and not _ABOUT_LIBRARY.search(question) and not _OTHER_OFFICE.search(question):
        match = _SWITCH.fullmatch(q)
        if match and re.search(r'\b(?:ban|tap|nam|tieng|tac gia|mau|giao dien|che do|co so|\d+)\b', match['topic']):
            return None
    if match:
        topic = match['topic']
    elif opened and len(q.split()) <= 6 and not _OPEN_SEARCH.fullmatch(q) and not re.search(r'\b(?:khong|gi|nao|sao|dau|may|bao nhieu|cam on|thoi)\b', q):
        topic = q
    else:
        return None
    if len(topic) < 2:
        return None
    # The words keep their accents: normalizing never changes the count.
    typed = [word.strip('.,;:!?') for word in question.split() if normalize(word)]
    folded = [normalize(word) for word in typed]
    size = len(topic.split())
    for start in range(len(folded) - size + 1):
        if ' '.join(folded[start:start + size]) == topic:
            subject = ' '.join(typed[start:start + size])
            return None if is_no_subject(subject) else f'Tìm sách {subject}{" cho người mới bắt đầu" if level else ""}'
    return None
