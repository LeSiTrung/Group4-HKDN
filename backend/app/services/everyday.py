"""Everyday wording that the topic routes miss.

`restate` turns a colloquial or English question into the plain question this website already answers, so the
reviewed answer is reused instead of written twice. `everyday_reply` holds the few answers that have no entry of
their own: who the assistant is, what a library word means, which databases are not listed, and what it refuses.
"""
import re
import unicodedata

from .asked_subject import (
    books_to_compare,
    counted_books,
    names_books,
    plain_request,
    wanted_file,
)
from .book_wording import LANGUAGES
from .common_questions import common_reply
from .core_requests import core_request
from .knowledge import today
from .rag_service import normalize
from .reader_help import CONTACT_LINES, Help
from .reading_need import plain_need
from .retrieval import _STILL_OPEN
from .shelf_number import shelf_number_reply
from .topic_menu import topic_menu

_WHO = r'(?:toi|minh|em|e|to|tui|tao)'
_LEAD = re.compile(
    rf'^(?:(?:(?:da|alo|a lo|hello|hi|hey|ad|admin)(?: (?:oi|ad|admin|a))*|(?:xin )?chao(?: (?:ban|ad|admin|thu vien|bot|a))*|(?:ban|thu vien|bot) oi) )?'
    rf'(?:(?:cho|xin|vui long cho) (?:{_WHO} )?hoi(?: (?:la|voi|chut|ti|xiu|cai))* |{_WHO} (?:muon |can |xin )?hoi(?: (?:la|chut))* )?(?:la )?')
_TAIL = re.compile(r'(?: (?:a|ah|nhe|nha|vay|the|ban|ad|admin|nhi|ha|voi|oi|roi|z|v|ta|dzay|day|luon))+$')


def _core(q):
    return _TAIL.sub('', _LEAD.sub('', q, count=1))


def _pairs(question):
    """The reader's words next to their folded form, one to one, so the original spelling can be reused."""
    pairs = []
    for word in unicodedata.normalize('NFC', question).split():
        folded = normalize(word).replace(' ', '')
        if folded:
            pairs.append((word.strip('.,;:!?"“”\'()[]…'), folded))
    return pairs


_REPEATED = re.compile(r'([aăâeêoôơuưyhnáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ])(?<!\bie)\1{2,}(?=\W|$)', re.IGNORECASE)


_CHANGED_MIND = re.compile(r'^\s*(?:thôi|thoi|à thôi|a thoi|bỏ đi|bo di|thôi bỏ đi|thoi bo di|quên đi|quen di|khoan|khoan đã|nhầm|nham|à nhầm|a nham|nhầm rồi|à không|a khong)(?: (?:rồi|roi|nha|nhé))?\s*[,.;]\s*(?P<rest>(?:tìm|tim|cho|sách|sach|giáo trình|giao trinh|luận văn|luan van|mình cần|mình muốn|tôi cần|tôi muốn|em cần|em muốn)\b.+)$', re.IGNORECASE)
_SHORT_NO = re.compile(r'\s+(?:k|ko|kh|hok|hem|hông|hong|hk)(?=(?:\s+(?:ạ|a|ad|admin|ơi|oi|nhỉ|nhi|vậy|vay|nha|nhé|nhe|z|v|ta|hả|ha|thế|the|bạn|ban))*\s*[?.!]*\s*$)', re.IGNORECASE)
_ASKS_YES_NO = re.compile(r'^(?:(?:thu vien|truong|ben|ban|ad|shop|o day|the|vay|minh|toi|em) )*(?:co|con)\b|\b(?:duoc|dc|con|co) (?:k|ko|kh|hok|hem|hong|hk)(?: (?:a|ad|admin|oi|nhi|vay|nha|nhe|z|v|ta|ha|the|ban))*$')


# "Thư viện mình có cuốn X không", "ở trường có sách Y không": whose library it is changes nothing.
# "Đăng ký mượn giúp em cuốn số 1": whom it is for is not part of the title.
_BORROW_FOR = re.compile(
    r'^(\s*(?:(?:hãy|hay|bạn|ban|ad|cho|em|mình|minh|tôi|toi|muốn|muon) )*(?:(?:đăng ký|dang ky|đặt|dat) )?(?:mượn|muon))(?: (?:sách|sach))?'
    r' (?:giúp|giup|hộ|ho|giùm|gium|dùm|dum|cho)(?: (?:em|mình|minh|tôi|toi))?(?= (?:cuốn|cuon|quyển|quyen|sách|sach)\b)', re.IGNORECASE)
_WHOSE = re.compile(
    r'\b(?:(?:ở|o|tại|tai|bên|ben) )?(?:thư viện|thu vien|trường|truong|kho|bên|ben) (?:(?:trường|truong|mình|minh|ta|bạn|ban|uth|của|cua|này|nay|hiện|hien) )*'
    r'(?=(?:có|co|còn|con) (?:cuốn|cuon|quyển|quyen|sách|sach|giáo trình|giao trinh|tài liệu|tai lieu) \S+ \S)', re.IGNORECASE)


# Chat spelling. A word that is also a real one ("mk", "bn", "r", "z") is only read as slang next to the right words.
_CHAT_WORDS = {
    'giùm': 'giúp', 'dùm': 'giúp', 'gium': 'giúp', 'mún': 'muốn', 'mun': 'muốn', 'mượm': 'mượn', 'lm': 'làm', 'lèm': 'làm', 'bik': 'biết', 'bít': 'biết', 'biêt': 'biết', 'hok': 'không', 'hông': 'không', 'hem': 'không', 'khum': 'không',
    'khom': 'không', 'đc': 'được', 'dc': 'được', 'đx': 'được', 'lun': 'luôn', 'mik': 'mình', 'mìk': 'mình', 'wa': 'quá', 'wá': 'quá', 'cx': 'cũng', 'cũg': 'cũng',
    'trc': 'trước', 'ntn': 'như thế nào', 'bjo': 'bây giờ', 'bjờ': 'bây giờ', 'nhìu': 'nhiều', 'nhiu': 'nhiêu', 'hum': 'hôm', 'hnay': 'hôm nay', 'hqua': 'hôm qua', 'ngmai': 'ngày mai',
    'jz': 'gì', 'ji': 'gì', 'jì': 'gì', 'zậy': 'vậy', 'zay': 'vậy', 'dzậy': 'vậy', 'dzay': 'vậy', 'vại': 'vậy', 'zị': 'vậy', 'thík': 'thích', 'thik': 'thích', 'chx': 'chưa', 'ròi': 'rồi', 'rùi': 'rồi',
    'hsd': 'hạn sử dụng', 'gòi': 'rồi', 'qá': 'quá', 'sák': 'sách', 'sak': 'sách', 'mìh': 'mình', 'nhèo': 'nhiều',
}
_CHAT_AFTER = tuple((re.compile(rf'(?:{before})$'), re.compile(rf'(?:{word})$'), plain) for word, before, plain in (
    ('mk', 'quen|doi|mat|nhap|lay lai|reset|cap|sai', 'mật khẩu'), ('mk', '.*', 'mình'),
    ('bn', 'phat|het|mat|gia|phi|tien|la|duoc|muon|da|cuon|lau|tre|ngay|ton|dong|khoang|cao', 'bao nhiêu'), ('bn', '.*', 'bạn'),
    ('r', 'mat|het|tre|han|tra|muon|dong|xong|the|thi|hu|quen|di|sach|bi|nay|dk|ky|khau', 'rồi'),
    ('j', 'la|co|lam|cai|sach|can|hoc|mon|doc|muon|de|nhu|ve|thieu|nhung|bi|ten|mang|dem|theo|cam|hoi|tim|biet|phai|duoc|to|nhan|dua|kieu', 'gì'),
    ('h', 'may|bay|sao|nao', 'giờ'), ('s', 'lam|tai|vi|thi|bi', 'sao'), ('vs', '.*', 'với'),
    ('e', '|loi|dan|cho|cua|giup|voi|ma|la|thi|de|neu|cuu|nay|day|chi|bao|roi|qua', 'em'),
    ('k|ko|kh', '|cung|van|minh|em|toi|sao|ma|la|bi|thi|chac|gio|web|may|nay|chua|bao gio', 'không'),
))
# Abbreviations whose meaning hangs on the words around them: "đk mượn" registers, "đk tự động" is a subject.
# (written, what stands before, what follows, meaning); the first that fits wins, and one that does not fit stays as typed.
_ABBREVIATED = tuple((re.compile(rf'(?:{word})$'), re.compile(rf'(?:^|.* )(?:{before})$'), re.compile(rf'(?:{after})(?: |$)'), plain) for word, before, after, plain in (
    ('kt', '.*', r'(?:vi mo|luong|hoc|van tai|chinh tri|quoc te|doi ngoai|dau tu|phat trien|moi truong|tai chinh|bien|cang)', 'kinh tế'),
    ('kt', '.*', r'(?:dien|o to|oto|co khi|giao thong|so|lap trinh|nhiet|phan mem|may tinh|he thong|tau|dieu khien|hang hai|cau duong|cong trinh|xay dung)', 'kỹ thuật'),
    ('kt', '.*', r'(?:dao van|trung lap|giua|cuoi|hoc phan)', 'kiểm tra'),
    ('gt', '.*', r'(?:van tai|cong cong|duong|thong minh|do thi)', 'giao thông'),
    ('gt', r'|sach|cuon|quyen|bo|ban|tim|can|muon|mua|kiem|doc|co|con|cho|pdf|file|photo|may|cac|nhung|in|em|minh', r'.*', 'giáo trình'),
    ('[dđ]k', '.*', r'(?:tu dong|logic|pid|so|toi uu|thong minh|robot|dong co|may dien|plc|mo|qua trinh)', 'điều khiển'),
    ('[dđ]k', r'.* (?:ly thuyet|ky thuat|he thong|sach|mon|nganh)', r'.*', 'điều khiển'),
    ('[dđ]k|[dđ]ky|[dđ]ki|[dđ]kí|[dđ]kis', '.*', r'.*', 'đăng ký'),
    ('k|ko|kh', '.*', r'(?:no|co|duoc|dc|biet|thay|vao|vo|can|phai|hieu|nho|muon|mang|den|tra|kip|mo|dang nhap|nhan|xem|tim|gui|the|bi|ai|lay|dong|gia han|hoc|doc|lam|dung|hien|gap|chay|len|ra|cho|su dung|dam|on|qua)', 'không'),
    ('tk', '.*', r'(?:web|do hoa|noi that|cau|duong|mat duong|ket cau|kien truc|mach|co khi|nha|san pham|thoi trang|co so du lieu|chi tiet|may (?:moc|cat|cong|co)|tau|nen mong)', 'thiết kế'),
    ('tk', '.*', r'.*', 'tài khoản'),
    ('tl', r'ad|admin|bot|thu thu|nguoi|shop|page|web|thu vien|ban|khong|chua|duoc|lau|bao lau|se|dang|gio|nhan', r'.*', 'trả lời'),
    ('tl', r'.*', r'(?:em|e|minh|toi|giup|voi|di|gium|nhanh)', 'trả lời'),
    ('tl', '.*', r'.*', 'tài liệu'),
    ('ng', r'.*', r'(?:moi|khac|ta|nha|lon|than|quen|dung|doc|muon|di truoc|viet|hoc|nuoc ngoai|khong)', 'người'),
    ('ng', r'.*(?:tre|qua han|muon|gia han|giu|them|sau|truoc).* \d+', r'.*', 'ngày'),
    ('ng', r'.*(?:nhom|phong|cho|ban|nhieu|may|toi da|it nhat).* \d+', r'.*', 'người'),
    ('ng', r'may|bao nhieu|nhieu|moi|hai|ba|bon|nam|sau|1|2', r'(?!.*(?:tien|phat|qua han|tre)).*', 'người'),
    ('sv|svien', '.*', r'.*', 'sinh viên'), ('gv|gvien', '.*', r'.*', 'giảng viên'), ('hv', '.*', r'.*', 'học viên'), ('nv', '.*', r'.*', 'nhân viên'),
    ('tg', '.*', r'(?:mo|dong|muon|cho|tra|hoat dong|lam viec|phuc vu|gia han|xu ly)', 'thời gian'), ('tg', r'cua|ten|theo|cung|tim', r'.*', 'tác giả'),
    ('tgian|tgan', '.*', r'.*', 'thời gian'), ('ttin', '.*', r'.*', 'thông tin'), ('tvien', '.*', r'.*', 'thư viện'), ('kte', '.*', r'.*', 'kinh tế'), ('kthuat', '.*', r'.*', 'kỹ thuật'),
    ('ck', '.*', r'(?!ky|5|online).*', 'chuyển khoản'), ('nckh', '.*', r'.*', 'nghiên cứu khoa học'), ('ppnckh', '.*', r'.*', 'phương pháp nghiên cứu khoa học'),
    ('[dđ]atn', '.*', r'.*', 'đồ án tốt nghiệp'), ('kltn', '.*', r'.*', 'khóa luận tốt nghiệp'), ('lvtn', '.*', r'.*', 'luận văn tốt nghiệp'), ('lv|lvan', r'|tim|cac|co|xem|doc|nop|cuon|nhung|can|may|trong|muon|bai', r'(?!1|2|3|4|5|\d).*', 'luận văn'),
    ('hd', r'|xin|nho|can|co', r'(?:em|e|minh|toi|cach|dang ky|dk|su dung|muon|gia han|tra|tim)', 'hướng dẫn'),
    ('nx', '.*', r'(?:(?:k|ko|khong|a|ad|vay|nhi|z|v)(?: |$))*$', 'nữa'), ('kb|kbt|kbiet', r'.*', r'.*', 'không biết'),
    ('bn', '.*', r'(?:tien|cuon|ngay|lau|sach|nguoi|gio|trang|quyen|tuan|phan|phan tram|dau|thang|tai lieu|cho)', 'bao nhiêu'),
))
_CAMPUS = re.compile(r'cs([123])$')
_CHAT_END = re.compile(r'(?:gi|sao|nao|gio|h|khong|ko|k|hok|hong|dau|the|roi|r|nhieu|nhiu|lau|may|ta|day|ha|j|bn|duoc|dc|chua)$')
_BOOK_WORD = re.compile(r'\b(?:sach|tai lieu|ngon ngu|lap trinh|giao trinh|cuon|quyen|bien doi|phep)\b')


# "muợn", "đuợc", "truờng": the horn landed on the second letter only. Vietnamese has no such syllable before a final consonant.
_ONE_HORN = re.compile(r'(?<![qQ])([uU])(?=[ơờớởỡợƠỜỚỞỠỢ][cimnptuCIMNPTU])')


def plain_chat(question):
    """"tv co sach logistic k z" is "thư viện có sách logistic không". Real words keep their meaning."""
    typed = question.split()
    if len(typed) > 40 or re.search(r'["“”«»]', question):
        return question
    question = _ONE_HORN.sub(lambda m: 'ư' if m[1] == 'u' else 'Ư', unicodedata.normalize('NFC', question))
    typed = question.split()
    words, book = [], bool(_BOOK_WORD.search(normalize(question)))
    last = len(typed) - 1
    for index, word in enumerate(typed):
        bare = unicodedata.normalize('NFC', word).lower().strip('.,;:!?…()')
        before = normalize(words[-1]).split()[-1:] if words else []
        before = before[0] if before else ''
        plain = _CHAT_WORDS.get(bare) if len(typed) > 1 else None
        if not plain and len(typed) > 1 and (word == word.lower() or not index and word[1:] == word[1:].lower()):
            said, coming = normalize(' '.join(words[-4:])), normalize(' '.join(typed[index + 1:index + 6]))
            plain = next((text for slang, near, then, text in _ABBREVIATED if slang.match(bare) and near.match(said) and then.match(coming)), None)
            plain = plain or (f'cơ sở {campus[1]}' if (campus := _CAMPUS.match(bare)) else None)
        if not plain and len(typed) > 1 and not (bare == 'e' and re.match(r'(?i)(?:learning|book|commerce|mail|logistics|marketing|gov)', typed[min(index + 1, last)])):
            plain = next((text for near, slang, text in _CHAT_AFTER if slang.match(bare) and near.match(before)), None)
            if bare in ('r', 's', 'h') and word != word.lower() or bare == 'r' and book and before == 'sach':
                plain = None
        if bare in ('z', 'v', 'dz', 'zz', 'vz') and before and _CHAT_END.match(before) and word == word.lower() and index >= last - 2:
            # "… mấy giờ z ad": only a particle.
            continue
        if bare == 'tv' and word.lower() == word and 'thu vien' not in normalize(question):
            plain = 'thư viện'
        words.append(word.lower().replace(bare, plain, 1) if plain and bare in word.lower() else word)
    if words == typed:
        return question
    # Words typed without accents stay so: the search compares accents only when the reader typed them.
    text = ' '.join(words)
    return unicodedata.normalize('NFD', text.replace('đ', 'd')).encode('ascii', 'ignore').decode() if question.isascii() else text


# "Sách của thầy Nguyễn Văn Thịnh": records hold the name alone. Without accents "thay" is only a teacher before a family name.
_FAMILY = r'nguy[eễ]n|tr[aầ]n|l[eê]|ph[aạ]m|ho[aà]ng|hu[yỳ]nh|phan|v[uũ]|v[oõ]|[dđ][aặ]ng|b[uù]i|[dđ][oỗ]|h[oồ]|ng[oô]|d[uư][oơ]ng|l[yý]|[dđ][aà]o|[dđ]inh|tr[iị]nh|mai|l[uư]u|tr[uư][oơ]ng|l[aâ]m|t[aạ]|t[oô]|ch[aâ]u|[dđ]o[aà]n'
_HONORIFIC = re.compile(rf'(?i)\b((?:của|cua|tác giả|tac gia|do)\s+)(?:(?:thầy|thay|cô|co|giảng viên|giang vien|giáo sư|giao su|tiến sĩ|tien si|thạc sĩ|thac si|pgs|gs|ts|ths)\.?\s*)+(?=(?:{_FAMILY})\s+\w)')
# "Khóa luận của khóa trước ngành X" is any thesis on X.
_WHOSE_THESIS = re.compile(r'(?i)\b((?:khóa luận|khoa luan|luận văn|luan van|đồ án|do an|luận án|luan an)(?: (?:tốt nghiệp|tot nghiep))?)\s+(?:của|cua)?\s*(?:(?:các|cac)\s+)?(?:(?:anh chị|anh chi|sinh viên|sinh vien|sv|khóa|khoa|năm|nam)\s+)+(?:trước|truoc|trên|tren|cũ|cu)(?=\s+(?:ngành|nganh|về|ve|khoa|môn|mon)\b)')
# "Có bài báo nào về X không", "sách tham khảo nào cho môn X": which one says nothing about X.
_WHICH_PAPER = re.compile(r'(?i)\b((?:bài báo|bai bao|tham khảo|tham khao)(?: (?:khoa học|khoa hoc))?)\s+(?:nào|nao|gì|gi)(?=\s+(?:về|ve|nói về|noi ve|viết về|viet ve|cho|của|cua|liên quan|lien quan)\b)')
# "Đồ án tốt nghiệp mẫu ngành cầu đường" asks for theses to look at.
_SAMPLE = re.compile(r'\b((?:đồ án|do an|luận văn|luan van|khóa luận|khoa luan)(?:\s+(?:tốt nghiệp|tot nghiep))?)\s+(?:mẫu|mau)\b(?=\s+(?:ngành|nganh|về|ve|môn|mon|khoa)\b)', re.IGNORECASE)
# "Báo cáo tốt nghiệp về logistics": what students hand in at the end is catalogued as a thesis.
_REPORT_ON = re.compile(r'(?<!viết )(?<!viet )(?<!làm )(?<!lam )(?<!mẫu )(?<!mau )(?<!bìa )(?<!bia )\b(?:báo cáo|bao cao)\s+(?:thực tập|thuc tap|tốt nghiệp|tot nghiep)(?:\s+(?:tốt nghiệp|tot nghiep|mẫu|mau))?(?=\s+(?:ngành|nganh|về|ve)\s+(?!nhà|nha\b)\w)', re.IGNORECASE)
# "Ad ơi cho em hỏi …, em cảm ơn ạ": the courtesy around a request is not part of the subject.
_ME = r'(?:em|e|mình|minh|mk|tôi|toi|tui|tớ|con|cháu)'
# "Đăng ký giúp em cuốn X" is a request to borrow it.
_BORROW_FOR_ME = re.compile(rf'^\s*(đăng ký|dang ky)\s+(?:(?:giúp|giup|hộ|ho|cho)\s+)?(?:{_ME}\s+)?(cuốn|cuon|quyển|quyen)\s+(?=\S)', re.IGNORECASE)
_GREETING = re.compile(
    rf'^\s*(?:(?:dạ|da|{_ME})\s+)*(?:(?:(?:xin\s+)?(?:chào|chao)|hello|alo|hey)(?:\s+(?:ad|admin|ạ|a|thư viện|thu vien|uth|bot|bạn|ban|anh|chị|chi|thầy|cô|mọi người|cả nhà))*(?=\s*[,.!:;\n]|\s+(?:cho|{_ME})\b)'
    r'|(?:hi\s+)?(?:ad|admin|thư viện|thu vien|bot|bạn|ban|anh|chị|anh chị|mọi người)\s+(?:ơi|oi)(?:\s+(?:ạ|a))?|hi(?=\s*[,.!]|\s+(?:ad|bot)\b)(?:\s+(?:ad|bot))?|dạ(?=\s)'
    rf'|(?:{_ME}\s+)?(?:(?:ok|oke|vâng|dạ|rồi|xin)(?:\s*,)?\s+)*(?:cảm ơn|cám ơn|cam on|thanks?|tks)(?:\s+(?:ạ|a|ad|admin|bot|nhiều|nhieu|nha|nhé|bạn|ban|thư viện|anh|chị))*(?:(?=\s*[,.!;\n])|\s+(?:nhưng|nhung)(?:\s+(?:mà|ma))?(?=\s)))\s*[,.!:;]*\s*', re.IGNORECASE)
_MAY_I_ASK = re.compile(
    rf'^\s*(?:(?:dạ|da|vui lòng|xin)\s+)*(?:cho\s+{_ME}\s+(?:xin\s+)?(?:hỏi|hoi)|{_ME}\s+(?:(?:muốn|muon|xin|cần|can|định)\s+)?(?:hỏi|hoi)(?!\s+(?:trực tiếp|truc tiep|(?:về|ve|đáp|dap|thư|thu)\b(?!\s+(?:viện|vien)))))'
    r'(?:\s+(?:thăm|chút|chut|tí|ti|xíu|xiu|là|la|với|voi|cái|này|nha|nhé|nhe|ạ))*\s*[,:]?\s+', re.IGNORECASE)
_THANKS = re.compile(
    rf'^(?P<rest>.+?(?:[,.;!?…]+|\b(?:ạ|không|khong|ko|k|nhé|nhe|nha|với|voi|vậy|vay)(?:\s+a)?(?=\s)))\s*(?:(?:dạ|{_ME})\s+)*(?:xin\s+)?(?:(?:chân thành|rất)\s+)?(?:cảm ơn|cám ơn|cảm ơm|cam on|thank you|thanks?|tks|thks)'
    r'(?:\s+(?:ạ|a|ad|admin|bot|nhiều|nhieu|nha|nhé|nhe|bạn|ban|thư viện|thu vien|anh|chị|chi|trước|truoc|rất|so much|very much|mọi người))*[\s.!~]*$', re.IGNORECASE | re.DOTALL)


# "Mình tìm được rồi, cảm ơn bạn" is a goodbye.
_CLOSING = re.compile(r'^\s*(?:thôi|thoi|không|khong|ko|ok|oke|okie|okay|vâng|được|duoc|à|ừ|uh|tốt|tuyệt|hay)\b|\b(?:rồi|roi|đủ|hiểu|hieu|xong)\W*$', re.IGNORECASE)


# "Xin chào, cho mình hỏi chút được không?" is a greeting as a whole.
_ONLY_ASKS_TO_ASK = re.compile(rf'^\s*(?:cho\s+)?{_ME}\s+(?:(?:muốn|muon|xin|cần|can)\s+)?(?:hỏi|hoi)(?:\s+(?:chút|chut|tí|ti|xíu|xiu|thăm|cái|này|với|voi|được|duoc|không|khong|ko|k|ạ|a|nhé|nha))*\s*[.?!]*$', re.IGNORECASE)


def without_courtesy(question):
    if re.search(r'["“”«»]', question):
        return question
    for pattern in (_THANKS, _GREETING, _GREETING, _MAY_I_ASK):
        match = pattern.match(question)
        rest = '' if not match else match['rest'] if pattern is _THANKS else question[match.end():]
        if len(rest.split()) >= 3 and not (pattern is _THANKS and _CLOSING.search(rest)) and not _ONLY_ASKS_TO_ASK.match(rest):
            question = rest.rstrip(' ,;') if pattern is _THANKS else rest
    return question


# "Sách logistics còn bản để mượn" asks what "sách logistics còn không" asks.
_STILL_THERE = re.compile(
    r'^\s*(?:(?:tìm|cho|em|mình|tôi|cần|muốn|có|xem|những|các)\s+)*(?P<what>(?:sách|giáo trình|tài liệu|cuốn|quyển)\s+\S.*?)\s+còn\s+(?:nhiều\s+)?(?:bản|sách|hàng|cuốn)'
    r'(?:\s+(?:giấy|in|để|cho|mượn|được|về|nhà|đăng ký))*\s*[.!?]*$', re.IGNORECASE)
# "Em tìm sách Python. Còn bản in không?" asks it in two sentences.
_PRINT_LEFT = re.compile(
    r'^\s*(?:(?:tìm|cho|em|mình|tôi|cần|muốn|có|xem)\s+)*(?P<what>(?:sách|giáo trình|tài liệu)\s+[^\s,.?!;][^,.?!;"“”«»]*?)\s*[,.?!]?\s+còn\s+(?:(?:bản(?:\s+(?:in|giấy))?|sách(?:\s+giấy)?)\s+)?'
    r'(?:(?:(?:để|cho)\s+)?mượn\s+)?(?:không|ko|k)(?:\s+(?:ạ|vậy|nhỉ))*\s*[?.!]*$', re.IGNORECASE)
_WRITTEN = re.compile(r'\b(?P<noun>sách|sach|giáo trình|giao trinh|tài liệu|tai lieu|cuốn|quyển)\s+(?:nào\s+)?do\s+(?:(?:tác giả|tac gia|thầy|thay|cô)\s+)?(?P<name>[^\W\d_]+(?:\s+[^\W\d_]+){1,5}?)\s+(?:viết|viet|biên soạn|bien soan|sáng tác|chủ biên|chu bien)(?:\s+(?:không|khong|ạ))*\s*[?.!]*$', re.IGNORECASE)
# Somebody else has the book: the reader asks how to wait for it, not who has it.
# "Cuốn “Giải tích 1”" is a search for that title.
# "Marketing số cơ": the last word only stresses the request. "Động cơ" and "hóa hữu cơ" are subjects.
_LAST_CO = re.compile(r'(?<=\w\s)(?!(?:động|hữu|vô|thủ|nguy|thời|toán|đa|cá|tay)\s)(\w+)\s+cơ\s*(?=[?.!]*$)', re.IGNORECASE)
_ONLY_QUOTED = re.compile(
    r'^\s*(?:(?:tìm|tim|cho|em|mình|minh|tôi|toi|cần|can|muốn|muon|mượn|có|co|đọc|doc|xem)\s+)*(?:cuốn|cuon|quyển|quyen)\s+["“«](?P<title>[^"“”«»]{2,200})["”»]\s*(?:không|khong|ko|nhé|nha|ạ|a|với)?\s*[?.!]*$', re.IGNORECASE)
_WAITS_FOR = re.compile(
    r'^\s*(?:(?:sách|cuốn này|cuốn đó|nếu)\s+)*(?:người khác|bạn khác|có người|ai đó)\s+(?:(?:đang|đã)\s+)?mượn\s+(?:(?:cuốn|quyển|sách|này|đó|em|mình|tôi|cần|rồi|mất|hết)\s+)*(?:thì\s+)?(?:(?:em|mình|tôi|có|phải)\s+)*'
    r'(?:chờ|đợi|đặt|giữ|xếp hàng|làm sao|sao)(?:\s+(?:trước|chỗ|giữ|hàng|đến lượt|được|đc|không|ko|k|ạ))*\s*[?.!]*$', re.IGNORECASE)
# "Kinh tế vi mô của Mankiw": without accents "mô của" reads as "mở cửa".
_SCALE_OF = re.compile(r'\b(?P<word>mô|(?<=vi )mo|(?<=quy )mo)\s+(?:của|cua)\s+(?P<next>\w)')
_FEE_THIS_YEAR = re.compile(r'(?<=\w)\s+(?:trong\s+)?n[ăa]m\s+(?:nay|này|20\d\d)\b(?=.*(?:bao nhiêu|bao nhieu|thế nào|the nao|sao|mấy|may)|\W*$)', re.IGNORECASE)
# The rules in force answer "quy định mượn sách năm 2026".
_MY_FACULTY = re.compile(r'\b(học|hoc|sinh viên|sinh vien|sv) khoa (?!học\b|hoc\b)', re.IGNORECASE)
_MY_YEAR = re.compile(r'(?P<field>\b(?:học|hoc)\s+(?:ngành |nganh )?\S[^,.?!\d]{1,40}?)\s+(?:năm|nam) (?:[1-6]|hai|ba|tư|tu)(?=\s+(?:cần|can|nên|nen|thì|thi|muốn|muon|phải|phai|đọc|doc|có|co)\b)', re.IGNORECASE)
_KNOWS_NOTHING = re.compile(r'\b(?:cho|dành cho|danh cho)\s+(?:người|nguoi|bạn|ban|đứa|dua|em|mình|minh|sinh viên|sinh vien)\s+(?:(?:hoàn toàn|hoan toan)\s+)?(?:chưa|chua|không|khong)\s+(?:biết|biet|học|hoc)\s+(?:gì|gi|bao giờ|bao gio)(?:\s+(?:cả|ca|hết|het))?', re.IGNORECASE)
# "Cuốn nào có chữ hàng không trong tên": the words before "trong tên" are the title's.
# "Sách nào giải thích X" asks for books about X. "Sách giải thích …" may be a title.
_EXPLAINS = re.compile(r'\b((?:sách|sach|cuốn|cuon|quyển|quyen|tài liệu|tai lieu)\s+(?:nào|nao))\s+(?:giải thích|giai thich|trình bày|trinh bay)(?:\s+(?:về|ve))?\s+(?=\S)', re.IGNORECASE)
_WORD_IN_TITLE = re.compile(r'^.*?\b(?:sách|sach|cuốn|cuon|quyển|quyen|tài liệu|tai lieu)\b.*?\b(?:có|co)\s+(?:chữ|chu|từ|tu|cụm từ|cum tu)\s+["“]?(?P<word>[^"“”]+?)["”]?\s+(?:trong|ở|o)\s+(?:tên|ten|nhan đề|nhan de|tựa|tua|tiêu đề|tieu de)\b', re.IGNORECASE)
_LATEST_ISSUE = re.compile(r'\b((?:tạp chí|tap chi)\s+\S.*?)\s+(?:số|so|kỳ|ky)\s+(?:mới nhất|moi nhat|mới|moi|gần đây|gan day|tháng này|thang nay)\b', re.IGNORECASE)
_RULE_THIS_YEAR = re.compile(
    r'^(?P<rest>(?=.*\b(?:quy định|quy dinh|nội quy|noi quy|thủ tục|thu tuc|cách|cach|hướng dẫn|huong dan|điều kiện|dieu kien)\b)(?=.*\b(?:mượn|muon|trả|tra|gia hạn|gia han|thẻ|the|thư viện|thu vien)\b)'
    r'(?!.*\b(?:về luật|luận văn|luan van)\b).{6,80}?)\s+(?:(?:trong|của|cua)\s+)?(?:năm học|nam hoc|năm|nam)\s+(?:20\d\d(?:\s*-\s*20\d\d)?|nay|này)\s*[?.!]*$', re.IGNORECASE)


# "3 nguồn tham khảo về X" are documents on X. "Nguồn điện" and "nguồn nhân lực" are subjects.
_SOURCES = re.compile(
    r'(?i)\b(?P<many>(?:\d+|vài|vai|mấy|may|một số|mot so|các|cac|những|nhung|thêm|them|tìm|tim|xin|cần|can|có|co)\s+)nguồn(?:\s+(?:tham khảo|tài liệu))*\s+(?:về|cho|liên quan đến)\s+(?=\w)'
    r'|\b(?P<plain>(?:\d+|vai|may|mot so|cac|nhung|them|tim|xin|can|co)\s+)nguon(?:\s+(?:tham khao|tai lieu))*\s+(?:ve|cho|lien quan den)\s+(?=\w)'
    r'|\b(?:nguồn tham khảo|(?P<bare>nguon tham khao))\s+(?=\w)')
_WHICH_SOURCE = re.compile(r'(?i)^\s*(?:nguồn|(nguon))\s+(?=(?:nào|nao|thứ|thu|số|so \d|đầu|dau)\b)')
# "Mượn sách kiểu nào" asks how. "Người mới học" is a beginner, "học" is no part of the subject.
_WHICH_WAY = re.compile(r'(?i)\b((?:mượn|muon|trả|tra|gia hạn|gia han|đăng ký|dang ky)(?:\s+(?:sách|sach))?)\s+(?:kiểu|kieu)\s+(?:nào|nao)\b')
_NEW_LEARNER = re.compile(r'(?i)\b((?:cho|danh cho|dành cho)\s+)(?:(người mới)|(nguoi moi))\s+(?:học|hoc|tìm hiểu|tim hieu|làm quen|lam quen)(?=\s*(?:ạ|a|nhé|nha|không|khong|ko)?\s*[?.!]*$)')


def _sources_as_documents(match):
    if match['plain'] or match['bare']:
        return (match['plain'] or '') + 'tai lieu ve '
    return (match['many'] or '') + 'tài liệu về '


def plain_words(question):
    """The message without chat spelling and courtesy, its request still worded as the reader put it."""
    if '://' in question:
        return question
    question = without_courtesy(plain_chat(_REPEATED.sub(r'\1', question)))
    if re.search(r'["“”«»]', question):
        return question
    question = _WHICH_SOURCE.sub(lambda m: 'cuon ' if m[1] else 'cuốn ', question)
    question = _WHICH_WAY.sub(r'\1 the nao' if question.isascii() else r'\1 thế nào', _SOURCES.sub(_sources_as_documents, question))
    return _NEW_LEARNER.sub(lambda m: m[1] + (f'{m[2]} bắt đầu' if m[2] else f'{m[3]} bat dau'), question)


def _asks_service(question):
    """Whether the message is one of the requests below about the library, and so names no book to look up."""
    q = _core(normalize(question))
    if core_request(q, question) or topic_menu(normalize(question)):
        return True
    plain = next((plain for pattern, plain in _SAME_AS if pattern.match(q)), None)
    return bool(plain) and plain.endswith('?')


def _with_no(question):
    """ "Có máy in k ad ơi" asks "có máy in không ad ơi"."""
    return _SHORT_NO.sub(' khong' if question.isascii() else ' không', question) if len(question.split()) <= 12 and _ASKS_YES_NO.search(normalize(question)) else question


def asks_copies_left(question):
    """"Sách X còn bản in không" asks about stock. "Bản in" is no limit on the search."""
    return bool(_PRINT_LEFT.match(question))


def tidy(question):
    """"Giờ mở cửaaaa" is "giờ mở cửa"."""
    if '://' in question:
        return question
    question = _with_no(plain_words(question))
    if re.match(r'(?i)^(?:tim|cho|kiem|goi y) (?:sach|tai lieu|giao trinh) ', question):
        question = re.sub(r'\s+(?:ik|nhaaa|nhaa|nheee)[?.!]*$', '', question)
    quoted = _ONLY_QUOTED.match(question)
    if quoted:
        return f'Tìm sách “{quoted["title"].strip()}”'
    if re.fullmatch(r'(?:sach|cuon sach|tai lieu) (?:cua ai|do ai viet)', normalize(question)):
        return 'Tác giả là ai?'
    q = normalize(question)
    if re.fullmatch(r'(?:em |minh |toi )?mat khau(?: web| website| tai khoan)*(?: em| minh| toi)? (?:quen|khong nho)(?: mat| roi| nua| ad| a)*', q):
        return 'Quên mật khẩu tài khoản web thì làm sao?'
    if re.search(r'\b(?:dem|mang|muon) (?:sach|giao trinh) ve (?:ky tuc xa|ktx)\b', q) and re.search(r'\b(?:lam sao|the nao|cach)\b', q):
        return 'Mượn sách trên website thế nào?'
    question = re.sub(r'(?i)\b(?:mượn|muon) (?:một|mot|1) (?:lần|lan|lúc|luc) (?=\d+ )', 'mượn ', question)
    question = re.sub(r'(?i)\b(?:sách số|sach so) (?:về|ve) ', 'tài liệu số về ', question)
    question = re.sub(r'(?i)^(?:(?:cho|em|mình|minh|tôi|toi|xin) )+tên tác giả[?!.]*$', 'Tác giả là ai?', question)
    question = _LAST_CO.sub(r'\1', question)
    # "Kinh Phật" folds to the word for a fine.
    question = re.sub(r'(?i)\b(?:kinh\s+)?phật(?!\w|\s+(?:giáo|học|pháp|tử|bà|đản|sự))', 'phật giáo', question)
    # "Thôi, tìm sách X": the first word drops the last request, the rest is the new one.
    changed = _CHANGED_MIND.match(question)
    if changed and len(changed['rest'].split()) >= 2:
        question = changed['rest']
    # "Học khoa CNTT năm 3": the faculty and the year say who is asking. "Khoa học" is one word.
    question = _MY_YEAR.sub(r'\g<field>', _MY_FACULTY.sub(r'\1 ngành ', question))
    if re.search(r'\b(?:sach|giao trinh|tai lieu|cuon)\b', q) and not re.search(r'["“”«»]', question):
        # Keep the level out of the subject, and let the recommendation rules verify it.
        question = re.sub(r'(?i)\s+(?:for beginners|cho (?:sinh viên|người|bạn) mới (?:nhập môn|bắt đầu học))(?=\s*(?:(?:không|ko|k|ạ)\s*)*[?.!]*$)',
                          ' cho người mới bắt đầu', question)
        question = re.sub(r'(?i),?\s+(?:ưu tiên|uu tien)\s+(?=(?:bản mới nhất|ban moi nhat|mới nhất|moi nhat)\b)', ' ', question)
    question = _KNOWS_NOTHING.sub('cho nguoi moi bat dau' if question.isascii() else 'cho người mới bắt đầu', question)
    if len(question) <= 160 and not re.search(r'["“”«»\n]', question):
        # An uncertain recollection is still an explicit field, not part of a name.
        author = re.fullmatch(rf'(?i)(?:tác giả|tac gia) (?:hình như là|hinh nhu la|có lẽ là|co le la) ((?:{_FAMILY})(?: [^\W\d_]+){{1,4}}),? (?:có sách nào|co sach nao)(?: không| khong)?[?.!]*', question)
        if author:
            return f'Tìm sách của tác giả {author[1]}'
        question = re.sub(r'(?i)^(?:(?:em|mình|tôi) (?:chỉ )?nhớ )?(?:tên sách|nhan đề|tựa sách) (?:có|chứa) (?:chữ|từ|cụm từ) ', 'Tìm sách ', question)
        question = re.sub(r'(?i)^(?:tìm |cho em )?(?:cuốn|sách|tài liệu) có nội dung (?:về )?', 'Tìm sách về ', question)
    in_title = _WORD_IN_TITLE.match(question)
    if in_title:
        question = f"Tìm sách {in_title['word'].strip()}"
    question = _LATEST_ISSUE.sub(r'\1', question)
    question = _EXPLAINS.sub(r'\1 noi ve ' if question.isascii() else r'\1 nói về ', question)
    rule = _RULE_THIS_YEAR.match(question)
    question = rule['rest'] if rule else question
    if re.match(r'(?i)(?:mức |tiền )?(?:phí|phạt|tiền phạt)\b', question):
        question = _FEE_THIS_YEAR.sub('', question)
    if _WAITS_FOR.match(question):
        return 'Sách hết bản thì làm sao?'
    # "Có bản sách nào của X không" is no question about a damaged book.
    question = re.sub(r'(?i)\bcó bản (?=(?:sách|giáo trình|tài liệu)\b)', 'có ', question)
    left, written = _STILL_THERE.match(question) or _PRINT_LEFT.match(question), _WRITTEN.search(question)
    if left:
        question = f"{left['what']} còn không"
    elif written and len(question.split()) <= 14:
        question = f"Tìm {written['noun'].lower()} của tác giả {written['name']}"
    question = _BORROW_FOR.sub(r'\1', _WHOSE.sub('', question, count=1), count=1)
    question = re.sub(r'(?i)^(?:em|mình|minh|tôi|toi) (?:cần|can|muốn tìm|muon tim) (?=(?:sách|sach) (?:của|cua) )', '', question)
    named = re.fullmatch(
        rf'(?i)(?:ad |thư viện |thu vien )?(?:có|co) (?:cuốn|cuon|quyển|quyen) '
        rf'(.+? (?:của|cua) (?:{_FAMILY})(?: [^\W\d_]+){{1,5}}) (?:không|khong|ko|k)(?: ạ)?[?.!]*', question)
    if named:
        question = 'sách ' + named[1]
    question = _WHICH_PAPER.sub(r'\1', _WHOSE_THESIS.sub(r'\1', _HONORIFIC.sub(r'\1', question)))
    question = re.sub(r'(?i)^(?:tra|tìm|tim) (?:giúp|giup|giùm|gium|hộ|ho) (?=(?:sách|sach) (?:của|cua) )', '', question)
    question = re.sub(r'(?i)^books? (?=(?:về|ve) )', 'sach ' if question.isascii() else 'sách ', question)
    if re.match(r'(?i)^(?:sách|sach) ', question):
        question = re.sub(r'(?i) (?:bên mình|ben minh) (?:có|co) (?:ko|không|khong|k)[?.!]*$', '', question)
    if re.fullmatch(r'(?:(?:em|minh|toi|cho|hoi|ad|oi) )*(?:sach dien tu|ebook|tai lieu so|giao trinh)(?: pdf)? (?:co )?(?:tai|download|down)(?: (?:xuong|ve|may|pdf|duoc|khong|a))*', normalize(question)):
        return 'Tải sách PDF được không?'
    if _asks_service(question):
        return question  # "Luận văn về nhà được không" is not after a book on houses.
    question = _REPORT_ON.sub('khoa luan' if question.isascii() else 'khóa luận', _SAMPLE.sub(r'\1', question))
    question = _BORROW_FOR_ME.sub(lambda m: f'{m[1]} {"mượn" if "ă" in m[1].lower() else "muon"} {m[2]} ', question)
    counted = books_to_compare(question) or counted_books(question)
    if counted:
        return counted
    file = wanted_file(question)
    need = '' if file else plain_need(question)
    plain = f'Tìm tài liệu số về {file}' if file else need or plain_request(question)
    question = plain if plain and (need or not names_books(question)) else question
    question = _SCALE_OF.sub(lambda m: f"{m['word']} {'tác giả ' if m['next'].isupper() else ''}{m['next']}", question)
    return _with_no(question)


# --- Opening hours without the word "thư viện": "7h sáng tới được chưa", "noel có nghỉ không". ---
_DAYS = r'(?:thu (?:hai|ba|tu|nam|sau|bay|[2-7])|t[2-7]|chu nhat|cn)'
_HOLIDAY_DATES = (
    (r'(?:noel|giang sinh|christmas)', '25/12'),
    (r'(?:tet duong lich|tet tay|nam moi duong lich)', '1/1'),
    (r'(?:ngay )?quoc khanh', '2/9'),
    (r'(?:ngay )?(?:quoc te lao dong|giai phong(?: mien nam)?|thong nhat dat nuoc)', None),
)
_HOLIDAY = r'(?:noel|giang sinh|christmas|tet duong lich|tet tay|nam moi duong lich|(?:ngay )?quoc khanh|(?:ngay )?le|tet(?: nguyen dan| am lich)?|(?:le )?gio to(?: hung vuong)?)'
_TIME = (
    rf'(?:hom nay|ngay mai|mai|ngay mot|ngay kia|bay gio|gio nay|luc nay|hien gio|hien tai|cuoi tuan|'
    rf'(?:buoi )?(?:sang|trua|chieu)(?: nay| mai)?|buoi toi|toi (?:nay|mai|{_DAYS})|dem nay|'
    rf'{_DAYS}(?: tuan (?:nay|sau|toi))?|tuan (?:nay|sau|toi)|{_HOLIDAY}|'
    r'ngay \d{1,4}(?: thang \d{1,2})?|\d{1,2}(?:h|g)\d{0,2}(?: (?:sang|trua|chieu|toi))?|\d{1,2} gio(?: (?:ruoi|\d{1,2}))?(?: (?:sang|trua|chieu|toi))?)'
)
_FILLER = r'(?:thu vien|thu vien uth|tv|truong|uth|ben|co so \d|cs ?\d|o|vao|luc|tam|khoang|sau|truoc|qua|den|toi|thi|co|con|van|da|se|duoc|dang)'
_NO = r'(?:khong|ko|k|hong|hk|chua|nua khong|hay khong|hay nghi|khong vay)'
_OPEN = re.compile(
    rf'^(?P<when>(?:{_TIME}|{_FILLER})(?: (?:{_TIME}|{_FILLER})){{0,8}}?)'
    rf' (?:(?:co|con|van|da|se|duoc|dang|minh|em|e|toi@|tui) )*(?:mo(?: cua)?|lam(?: viec)?|hoat dong|phuc vu|truc|nghi(?: lam| le)?|dong(?: cua)?|'
    rf'(?:ai|nguoi|thu thu|nhan vien)(?: (?:(?:o|truc|tai|ngoi) (?:do|day|thu vien|quay|phong doc)|truc|lam))?|(?:toi|den|vao|ghe|qua|len|ra)(?: (?:thu vien|do|doc|hoc|ngoi hoc|(?P<campus>(?:thu vien )?(?:co so|cs) ?[123])(?: (?:doc|hoc|ngoi hoc))?))? (?:duoc|dc|dk))'
    rf'(?: (?:duoc|dc))?(?: gi)? {_NO}$')
_UNTIL = re.compile(rf'^(?:thu vien )?(?P<when>{_TIME}(?: {_TIME})?)(?: (?:thu vien|thi))* (?:(?:den|toi|tu) (?:may gio|luc nao|khi nao)|(?:may gio|luc nao|khi nao|gio nao)(?: (?:thi|thu vien|moi))* (?:dong|mo|nghi|het gio|lam viec|tan)(?: cua)?)$')
# "Thư viện Tô Ký mấy giờ đóng" leaves out "cửa".
_CLOSES = re.compile(r'^(?:thu vien|co so|cs|phong doc)\b(?: \w+){0,6}? (?:may gio|luc nao|khi nao)(?: (?:thi|se))? (?:dong|mo)$')
_CLOCK_IN = re.compile(rf'\b{_TIME}\b')


_DAY_ONLY = re.compile(rf'(?:(?:buoi )?(?:sang|trua|chieu|toi) )?{_DAYS}(?: tuan (?:nay|sau))?|cuoi tuan(?: (?:nay|sau))?')


def _open_question(question):
    pairs = [(word, folded) for word, folded in _pairs(question)]
    # "Tôi vào được không" is not "tối vào được không".
    text = ' '.join('toi@' if word.lower() == 'tôi' else folded for word, folded in pairs)
    lead = _LEAD.match(text)
    if lead and lead[0].strip():
        pairs, text = pairs[len(lead[0].split()):], text[lead.end():]
    text = _TAIL.sub('', text)
    if _DAY_ONLY.fullmatch(text):
        return f'Thư viện {" ".join(word for word, _ in pairs[:len(text.split())])} có mở cửa không?'
    match = None if _STILL_OPEN.fullmatch(normalize(question)) else _OPEN.match(text)
    if not match or not _CLOCK_IN.search(match['when']):
        return None
    words = pairs[:len(match['when'].split())]
    when = ' '.join(word for word, _ in words)
    when = re.sub(r'(?i)\b(?:thư viện|thu vien)(?: uth)?\b', ' ', when)
    if match['campus']:
        when = f'cơ sở {match["campus"][-1]} {when}'
    folded = normalize(when)
    for name, day in _HOLIDAY_DATES:
        if day and re.search(rf'\b{name}\b', folded):
            campus = re.search(r'\b(?:co so|cs) ?([123])\b', folded)
            number, month = map(int, day.split('/'))
            now = today()
            # The next one is meant: in December, "Tết Dương lịch" is in the new year.
            day = f'{day}/{now.year + ((month, number) < (now.month, now.day))}'
            return f'Ngày {day} thư viện{f" cơ sở {campus[1]}" if campus else ""} có mở cửa không?'
    return f'Thư viện {" ".join(when.split())} có mở cửa không?'


# --- Questions that mean one this website already answers. Each pattern must cover the whole question. ---
_HOW = r'(?:sao|the nao|nhu the nao|nhu nao|kieu gi|ra sao|(?:thi )?(?:phai |can )?lam (?:gi|sao|the nao)|o dau|cho nao)'
_FULL_TEXT = 'Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'
_BORROW_WEB = 'Mượn sách trên website thế nào?'
_EN_BOOK = r'(?:library )?(?:books?|textbooks?|documents?|materials?|ebooks?)'
_SAME_AS = tuple((re.compile(rf'^(?:{pattern})$'), plain) for pattern, plain in (
    (r'(?:sach|cuon|quyen|tai lieu)(?: sach)? con (?:hang |sach |ban )?(?:khong|ko|k|hok)(?: (?:shop|ad|a|ban|em|vay|the|nhi))*', 'Sách còn không?'),
    (rf'(?:(?:{_WHO}|bi|lo|da|vua|moi|sach|cuon nay|quen|roi) )*(?:lo han|tre han|qua han|het han|quen han|qua ngay)(?: (?:tra|muon|sach|tai lieu|mat|roi|bay gio|gio|thi|cua|{_WHO}))*(?: (?:sao|lam sao|phai lam sao|lam gi|phai lam gi|co sao khong|the nao|bi gi|bi gi khong|tinh sao))?(?: a)?', 'Trả sách trễ thì sao?'),
    (rf'(?:(?:{_WHO}|lo|lo tay|vo tinh|bi|da|vua|con|cho|dua em|ban) )*(?:lam |de |lo |bi )*(?:rach|uot|hong|(?<=lam )ban|(?<=bi )ban|do nuoc|nhau|gay gay|bung gay|mat trang|roi|roi nuoc|dinh ban)(?: \w+){{0,4}} (?:sach|trang|bia|xuong nuoc|vao nuoc)(?: \w+){{0,2}}(?: (?:sao|lam sao|phai lam sao|lam gi|the nao|co sao khong))?', 'Làm hỏng sách thì đền thế nào?'),
    (rf'(?:(?:{_WHO}|nha|o|dang|song|gan|tu|den|tro) )+(?:quan|huyen|tp|thanh pho|phuong|duong|khu)? ?(?:\w+ ){{1,4}}(?:thi )?(?:den|toi|ra|qua|di)? ?(?:co so|thu vien|cho) nao (?:la )?(?:gan|tien)(?: (?:nhat|hon|nha|a))*|(?:co so|thu vien|cho) nao gan (?:{_WHO}|nha|quan|truong)(?: \w+){{0,4}}', 'Thư viện UTH ở đâu?'),
    (rf'(?:{_WHO} )?(?:da |vua |moi )?(?:tot nghiep|ra truong)(?: roi)?(?: (?:thi|con|co|van|{_WHO}))*(?: (?:duoc|vao|den|dung|su dung|toi|muon|doc))+(?: (?:thu vien|sach|the|cho|doc|khong|nua|duoc|a|chua))*', 'Cựu sinh viên có vào thư viện được không?'),
    (rf'(?:(?:{_WHO}|muon|can|cho|de|neu|co) )*(?:khieu nai|phan nan|phan anh|to cao|than phien|bao cao)(?: (?:thi|ve|voi|den|thu vien|thu thu|nhan vien|dich vu|thai do))*(?: (?:gap ai|o dau|voi ai|cho ai|the nao|bang cach nao|lam sao|gui dau))?(?: a)?', 'Tôi muốn góp ý'),
    (rf'(?:(?:{_WHO}|cho|xin|can|co|hoi) )+(?:so |link |trang |dia chi )?(?:zalo|facebook|fb|fanpage|messenger)(?: (?:cua|khong|voi|a|di|lien he|nhom))*', 'Số Zalo thư viện'),
    (r'(?:may gio|khi nao|luc nao)(?: thi| la)? (?:het|ngung|thoi|dung)(?: (?:nhan|gio|duoc|cho))*(?: (?:tra|muon))+(?: (?:sach|tai lieu|vay|a|duoc))*|(?:tra|muon) sach (?:toi|den|truoc) may gio(?: (?:la|thi|vay|a|het|muon nhat))*', 'Trả sách ở đâu?'),
    # Loans of the person asking
    ((rf'(?:(?:{_WHO}|kiem tra|xem|tra|coi|biet|muon|can|cho|ngay|thoi) )*han (?:phai )?(?:tra|muon)(?: (?:sach|cua {_WHO}|cuon nay|tai lieu))*(?: {_HOW})+(?: a)?|(?:khi nao|bao gio|ngay nao|hom nao)(?: (?:{_WHO}|thi|la|phai|den han|het han))* (?:phai |den han )?tra(?: sach)?(?: a)?'
     rf'|(?:sao |tai sao )?(?:{_WHO} )?(?:khong|ko|k|chua) (?:thay|co|hien)(?: (?:sach|cuon|phieu))+(?: (?:ma|cua|{_WHO}|da|dang|vua))* (?:muon|dang ky)(?: (?:o dau|dau|roi|het|a|tren web))*|(?:sach|cuon|phieu)(?: (?:{_WHO}|dang|da|cua))* muon (?:xem )?o dau(?: a)?'), 'Tôi đang mượn những sách nào?'),
    (rf'{_WHO} (?:dang |con |co )*no (?:bao nhieu|may)(?: (?:tien|phi|dong|vay|the|a))*|(?:xem|kiem tra) (?:tien |phi )?no(?: (?:phi|tien|{_HOW}))*', 'Tôi đang nợ bao nhiêu phí?'),
    (rf'(?:(?:{_WHO}|muon|can|cach|lam sao|de) )*(?:huy|bo|xoa|rut)(?: (?:phieu|dang ky|dat|muon|cho|truoc|sach|yeu cau))+(?: (?:{_HOW}|duoc khong|duoc ko|a|vay))*', 'Hủy đăng ký mượn thế nào?'),
    (rf'(?:(?:{_WHO}|sao|tai sao|vi sao|muon|bam|nhan|nut|web|website) )*gia han(?: (?:sach|cuon nay|online|tren web|ma|nhung|thi|no|lai|web|hoai|mai|cu))*(?: (?:bao loi|bi loi|loi|(?:khong|ko|k|chua) (?:duoc|dc|cho|bam duoc|thanh cong)|that bai))+(?: (?:{_WHO}|gia han|a|vay|{_HOW}))*', 'Gia hạn sách thế nào?'),
    # Who may borrow, and the card
    (r'(?:sinh vien|sv|tan sinh vien)? ?(?:nam nhat|nam 1|nam dau|moi vao|khoa moi)(?: (?:co|thi|da|cung|moi))* (?:duoc |dc )?(?:muon|vao|dung)(?: (?:sach|thu vien|duoc|dc|chua|khong|ko|k|a))*', 'Sinh viên có được mượn sách không?'),
    (rf'(?:(?:{_WHO}|la|sinh vien|sv|moi|nam nhat|tan) )*(?:chua|khong) co the(?: (?:thu vien|sinh vien|ban doc|a))*(?: thi)?(?: {_HOW})*(?: a)?|(?:lam|cap|xin|nhan)(?: lai)? the(?: (?:thu vien|sinh vien|ban doc))?(?: (?:mat|het|khoang|trong))* (?:bao lau|may ngay|bao nhieu tien|bao nhieu ngay|may tuan)(?: (?:co|xong|a))*', 'Làm thẻ thư viện thế nào?'),
    # The building
    (r'(?:ky tuc xa|ki tuc xa|ktx|co so \w+|truong)(?: (?:cua truong|uth|minh))? co thu vien(?: rieng)? (?:khong|ko|k)(?: a)?', 'Thư viện UTH ở đâu?'),
    (r'(?:(?:co|xin|cho|cai|dung) )*(?:wifi|wi fi|mang)(?: (?:thu vien|truong|uth))? (?:pass|password|mat khau|mk)(?: (?:gi|la|sao|bao nhieu|the nao|a|vay))*|(?:(?:xin|cho|co) )*(?:pass|password|mat khau|mk) (?:cua )?(?:wifi|wi fi|mang)(?: (?:thu vien|truong|uth|la|gi|sao|bao nhieu|a|vay))*', 'Thư viện có wifi không?'),
    (r'(?:(?:thu vien|co|o|trong|phong doc) )*(?:tu|ngan|cho|noi) (?:khoa )?(?:dung|de|cat|gui|giu|khoa) (?:do|ba lo|balo|tui|cap|hanh ly|do dac|do dung)(?: (?:ca nhan|khong|ko|k|o dau|nao|a|rieng))*', 'Thư viện có tủ gửi đồ không?'),
    (r'(?!.*\b(?:doc|muon|tim|sach day|nau)\b)(?:(?:duoc|co the|co duoc|cho) )*(?:an|uong)(?: \w+){0,3} (?:trong|o|tai) (?:thu vien|phong doc)(?: (?:duoc|dc|khong|ko|k|a|co|sao|bi phat))*', 'Mang đồ ăn vào thư viện được không?'),
    # Reading for fun, and lists of the best
    (rf'(?:(?:{_WHO}|dang|thay|hoi|cam thay) )*(?:chan|buon|ranh|stress|cang thang|met|ap luc|co don|that tinh)(?: (?:qua|ghe|lam|the|vay|a|doi|hoc|roi|qua troi))*(?: (?:thi|co|nen|muon|can|{_WHO}))*(?: (?:gi|cuon nao|sach nao|sach gi|sach|cuon gi))?(?: (?:hay|de|nen|vui))* doc(?: (?:sach|gi|cuon nao|sach gi|vui))?(?: (?:khong|ko|k|a|bay gio|day|nhi|cho vui|cho do buon|giai tri))*', 'Tìm sách tiểu thuyết'),
    (rf'(?:(?:{_WHO}|cho|xem|liet ke|ke|xin) )*(?:top|bang xep hang|danh sach)(?: \d+)?(?: (?:cuon|quyen|sach|nhung|cac|dau sach))+(?: (?:hay|nen doc|nhat|phai doc|dang doc|noi tieng|pho bien|ban chay|duoc muon|nhieu|moi thoi dai|o|cua|trong|thu vien))*', 'Sách nào được mượn nhiều nhất?'),
    (rf'(?:(?:{_WHO}|co|con|xin|cho|them|tim|muon|can) )*(?:(?:cuon|quyen|sach|tai lieu)(?: nao)?(?: khac)? )(?:giong|tuong tu|kieu|cung kieu|cung loai|dang)(?: (?:vay|the|nhu vay|nhu the|do|kieu do|kieu nay|cuon do|cuon nay))+(?: (?:khong|ko|k|nua|a))*', 'Sách tương tự'),
    ((rf'(?:(?:{_WHO}|co|tim|xin|kho|nguon|can|muon|web|trang|doc) )*(?:ebook|e book|sach|tai lieu|giao trinh|sach dien tu|sach online)(?: (?:online|dien tu|so|nao|tai|doc))* (?:mien phi|free|khong mat tien)(?: (?:khong|ko|k|o dau|a|nao|online))*'),
     'Có nguồn sách và tạp chí mở ngoại văn nào do thư viện giới thiệu?'),
    ((rf'(?:(?:{_WHO}|co|tim|xin|can|muon|cho|doc|cuon|quyen|sach|tai lieu|nao|gi|ve|noi|giup|de|day|cach|lam sao|cho nguoi) )*(?:(?:bot|het|chong|chua|tri|tranh|vuot qua|khac phuc|bi) (?:benh |su |thoi quen |tinh )?(?:luoi(?: bieng)?|tri hoan)|tri hoan|luoi bieng|tu ky luat|ky luat ban than'
      r'|lam chu ban than|hoan thien ban than|tao dong luc|truyen dong luc|song tich cuc|cham chi(?: hon)?)(?: (?:khong|ko|k|a|nhi|voi|hon|ban than))*'), 'Tìm sách phát triển bản thân'),
    # What happened to a loan
    (rf'(?:sach|cuon|phieu)(?: (?:{_WHO}|cua|dang|da|muon|hom truoc|hom no|lan truoc|tuan truoc|thang truoc))+ (?:da )?(?:het han|qua han|toi han|den han)(?: (?:chua|khong|ko|k|vay|a|roi))+', 'Tôi đang mượn những sách nào?'),
    (rf'(?:(?:{_WHO}|sao|web|bi|van|cu|nhan|duoc) )*(?:nhan tin|tin nhan|mail|email|thong bao|bao)(?: (?:bao|la|cho|bi|{_WHO}|cu|van))* (?:qua han|tre han|no phi|no)(?: (?:ma|trong khi|nhung|du|{_WHO}|sach))* (?:da )?(?:tra|dong)(?: (?:sach|tien|phi|roi|xong|a|ma))+', 'Em trả sách rồi mà vẫn báo quá hạn'),
    (rf'(?:sao|tai sao|vi sao)(?: (?:{_WHO}|lai|tu nhien))* (?:bi )?(?:phat|tru|tinh phi|tinh tien|no)(?: (?:tien|phi|toi|den))* ?(?:\d[\d ]*(?:k|d|dong|nghin|ngan|tram)?)?(?: (?:vay|the|a))*', 'Tôi đang nợ bao nhiêu phí?'),
    (rf'(?:(?:{_WHO}|neu|ma|lo) )*(?:khong|ko|k|chua|tron|quen) (?:dong|nop|tra)(?: (?:tien|phi|phat|no))+(?: (?:thi|co|bi|{_WHO}))*(?: (?:sao|gi|khong|ko|k|lam sao|the nao|a|vay))+', 'Nợ phí thì có được mượn sách không?'),
    (rf'(?:(?:{_WHO}|muon|can|dinh|cho|xin) )*(?:muon|dang ky) (?:\d+|sau|bay|tam|chin|muoi) (?:cuon|quyen)(?: sach)?(?: (?:cung luc|mot luc|mot lan|luon|a|nhe))*', 'Một lần được mượn mấy cuốn?'),
    (r'(?:thu vien )?(?:co )?gi (?:hot|hay|la|vui|thu vi)(?: (?:khong|ko|k|a|nhi|vay))*', 'Sách mới nhất trong thư viện'),
    (rf'(?:(?:thu vien|{_WHO}|cho|xem|co|tim) )*(?:(?:thang|tuan|dot|ky|hom) (?:nay|qua|vua roi) (?:co )?)?(?:sach|tai lieu|dau sach) (?:nao |gi )?(?:moi|vua)(?: (?:ve|nhap|cap nhat|bo sung|mua|len ke))*(?: (?:trong|dot|gan day|gan nhat))*(?: (?:thang|tuan|dot|ky|hom) (?:nay|qua|vua roi))?(?: (?:co|gom|nhung|la|gi|nao|khong|ko|k|the|a|vay))*', 'Sách mới nhất trong thư viện'),
    (rf'(?:(?:{_WHO}|cho|xem|co|cuon) )*(?:sach|cuon|cuon sach)(?: (?:nao|duoc|ma))* (?:nhieu nguoi|nhieu ban|moi nguoi|sinh vien)(?: (?:hay|thuong|hay nhat))* (?:doc|muon|thich)(?: (?:nhat|nhieu|khong|a))*', 'Sách nào được mượn nhiều nhất?'),
    (rf'(?:(?:{_WHO}|muon|can|cho|xin|dang|tim hieu|biet|hoi|gioi thieu|noi|them|gi do|mot chut|chut|it|so|qua|nghe) )*ve thu vien(?: (?:uth|truong|minh|cua truong|nay|nhe|a|voi))*', 'Bạn làm được gì?'),
    (rf'(?:(?:{_WHO}|vay|cho|hoi|thu vien|tv) )*(?:may (?:h|gio)|khi nao|luc nao|bao gio)(?: (?:thi|la|thu vien|tv|ben minh|phong doc))* (?:dong|nghi|mo|het gio)(?: cua)?(?: (?:vay|a|the|cua|roi|lai|phong|thu vien))*', 'Thư viện mở cửa mấy giờ?'),
    (rf'(?:(?:{_WHO}|cho|nho|xin|co the|thu vien|muon) )*giu(?: (?:sach|cuon|nay|do|quyen|lai|cho|truoc))*(?: (?:giup|ho|gium|dum|cho|{_WHO}))* (?:toi|den|qua|trong)(?: \w+){{1,4}}?(?: (?:duoc|dc|co|khong|ko|k|a|nhe|nha))*', 'Đăng ký mượn rồi không đến lấy thì sao?'),
    (rf'(?:(?:{_WHO}|cho|dan|ru|dua|muon|dem|co the|co) )*(?:nguoi yeu|ban gai|ban trai|ban be|ban than|em gai|em trai|anh trai|chi gai|nguoi nha|nguoi than|bo me|ba me|gia dinh|con)(?: (?:{_WHO}|truong khac|ngoai truong|cua|hoc truong khac|co|duoc|dc|the))* (?:vao|den|toi|qua|hoc|ngoi)(?: (?:thu vien|phong doc|chung|cung|hoc|ngoi|voi|{_WHO}|doc sach|choi|tham quan))*(?: (?:duoc|dc|co))*(?: (?:khong|ko|k|a))+', 'Người ngoài vào thư viện được không?'),
    # The card, not a loan.
    ((rf'(?:(?:{_WHO}|muon|can|cach|cho|hoi|lam sao|de|xin) )*(?:gia han|lam moi|kich hoat lai) (?:lai )?the(?: (?:thu vien|sinh vien|ban doc|muon sach))?(?: (?:o dau|the nao|nhu the nao|sao|lam sao|duoc khong|khong|a|bao nhieu tien))*'
     r'|(?:thoi )?han (?:su dung |dung )?(?:cua )?the(?: (?:thu vien|sinh vien|ban doc))?(?: (?:la |den )?(?:bao lau|khi nao|may nam|bao nhieu|the nao|a))*'
     r'|the(?: (?:thu vien|sinh vien|ban doc))? (?:dung duoc|co han|co gia tri|su dung duoc|co thoi han)(?: (?:su dung|dung|trong))*(?: (?:bao lau|den khi nao|may nam|khong|a))*'), 'Thẻ thư viện hết hạn thì sao?'),
    (rf'(?:{_WHO} )?(?:muon )?(?:muon|dang ky muon) (?:sach|tai lieu)(?: (?:o|tai) (?:thu vien|truong))?(?: thi)?(?: {_WHO})? (?:can|phai|can phai)(?: (?:co|mang|chuan bi|dem)(?: theo)?)? (?:nhung|cac) (?:gi|giay to gi|giay to nao|thu gi)(?: (?:vay|a|the|nhi))*', 'Mượn sách cần mang gì?'),
    (rf'(?:(?:{_WHO}|di|den|lan dau|khi|luc|neu|muon) )*(?:muon|lay|nhan) (?:sach|tai lieu)(?: (?:{_WHO}|ve nha|o thu vien|o truong|thi|can|phai|nen|co))* (?:mang|dem|cam|xuat trinh|chuan bi|dua)(?: (?:theo|den|di|san|ra|ve))* (?:gi|j|cai gi|the gi|thu gi|nhung gi|giay to gi|giay to nao)(?: (?:khong|vay|a|the|nhi|nao))*', 'Mượn sách cần mang gì?'),
    # Who is asking does not change how to borrow. Former students and visitors follow another rule.
    (rf'(?:{_WHO} (?:dang )?la )?(?:tan )?(?:sinh vien|sv|giang vien|hoc vien|can bo|nhan vien)(?! (?:cu\b|truong khac|cua truong khac))(?: (?!muon\b|can\b|khong\b|duoc\b|bao\b|may\b)\w+){{0,8}}(?: (?:thi|{_WHO}))* (?:(?:muon|can|dinh) )?(?:muon|dang ky muon) (?:sach|tai lieu)(?: thi)?(?: {_HOW})*', _BORROW_WEB),
    (rf'{_WHO} (?:muon|dang ky|dang ky muon) (?:duoc|dc) (?:chua|khong|ko|k)|{_WHO} (?:co )?(?:duoc|the) (?:muon|dang ky muon)(?: (?:chua|khong|ko|k))', _BORROW_WEB),
    (rf'(?:(?:{_WHO}|cho|xin|can|muon|tim|co|goi y|gioi thieu|vai|may|mot|cuon|quyen|nhung|doc) )*(?:sach|tai lieu) (?:nao |gi )?(?:hay|dang doc|nen doc|noi bat|pho bien|ban chay)(?: (?:khong|ko|k|de doc|doc|a|ho|giup|cho|nhi|vay|ta|ad|admin|ban|bot|oi|goi y|gioi thieu|tu van|chi|di|voi|nha|nhe|xiu|chut|{_WHO}))*', 'Gợi ý sách hay'),
    (rf'(?:(?:{_WHO}|co|cho|xin|xem|tim|can|thu vien|chu de) )*(?:(?:sach|tai lieu|giao trinh) (?:tham khao|hoc tap)|chu de|de tai)(?: (?:nao|gi|khong|ko|k|a))*', 'Gợi ý sách hay'),
    (rf'(?:{_WHO} )?(?:(?:muon|can|thich|dinh) )?(?:hoc|ngoi hoc|tu hoc|on bai|on thi|ngoi doc|doc sach|lam bai) (?:o|tai|trong) (?:thu vien|truong|phong doc)(?: (?:duoc|co duoc))?(?: (?:khong|ko|k))?', 'Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không?'),
    (r'(?:doc|ngoi doc|xem)(?: (?:sach|tai lieu))? (?:o dau|cho nao|tai dau)', 'Thư viện UTH ở đâu?'),
    (r'(?:cac )?(?:phong doc|phong tu hoc|cho tu hoc|khu tu hoc|cho ngoi doc|phong muon)(?: sach)?(?: (?:cua )?(?:thu vien|truong|uth))*(?: (?:thi |nam )?(?:o )?(?:dau|cho nao|tang may|lau may|khu nao|toa nao))(?: (?:vay|the|a|nhi))*', 'Thư viện UTH ở đâu?'),
    (rf'(?:(?:{_WHO}|can|muon|cho|co) )*(?:in an|in|photo|photocopy|in tai lieu)(?: (?:va|hay|hoac))? (?:photo|photocopy|in an|in)(?: (?:tai lieu|sach|bai|o dau|duoc|khong|ko|k|a))*', 'Thư viện có máy in, photocopy không?'),
    (rf'(?:{_WHO} )?(?:(?:thu vien|web|website|danh muc|he thong|tren web|truong) )*(?:(?:sach|cuon|tai lieu)(?: (?:sach|ma|{_WHO}|can|muon|tim))* )?(?:khong|ko|k|chua) (?:co|thay|tim thay|tim duoc|tim ra)(?: (?:sach|cuon|tai lieu))?(?: (?:ma|{_WHO}|can|muon|tim|do|nay))*(?: (?:tren|trong|o) (?:web|website|danh muc|thu vien|opac|he thong|day))?(?: (?:thi )?{_HOW})', 'Không tìm thấy sách cần thì làm sao?'),
    (rf'(?:thu vien|web|website|danh muc) (?:khong|ko|k|chua) co (?:cuon|sach|quyen|tai lieu)(?: sach)?(?: (?:ma|{_WHO}|can|muon|tim))+', 'Không tìm thấy sách cần thì làm sao?'),
    (r'(?:cac |nhung )?dich vu (?:cua )?(?:muon(?: tra)?(?: sach)?)(?: cua thu vien)?', _BORROW_WEB),
    (r'(?:muc )?phi (?:la )?(?:bao nhieu|the nao|may tien)', 'Phí trễ hạn là bao nhiêu?'),
    (r'(?:(?:cac |nhung )?dich vu(?: cua)? thu vien(?: uth)?|thu vien|thu vien uth|gioi thieu(?: ve)? thu vien(?: uth)?)', 'Bạn làm được gì?'),
    (rf'(?:{_WHO} )?(?:(?:tim|kiem|tra)(?: (?:hoai|mai|duoc|ra))* )(?:cuon |quyen )?(?:sach|tai lieu|giao trinh|cuon)(?: (?:can|minh can|em can))? (?:ma |nhung |nhung ma )?(?:khong|ko|k|chua|hoai khong|mai khong) (?:thay|ra|co|duoc|tim thay)(?: (?:{_HOW}|thi sao))?', 'Không tìm thấy sách cần thì làm sao?'),
    (rf'(?:cho )?{_WHO} (?:(?:can|muon|xin|dang ky|dinh) )*muon (?:(?:vai|may|mot|mot so|nhieu|\d+) )?(?:cuon |quyen )?(?:sach|tai lieu)', _BORROW_WEB),
    (rf'(?:{_WHO} )?(?:(?:muon|can|xin|co the|co) )*(?:dat truoc|dat giu|giu cho|giu truoc|dat cho)(?: (?:truoc|cho|cuon|quyen))* (?:sach|cuon sach|tai lieu)(?: (?:truoc|online|tren web|tren website|qua web|qua mang))*(?: (?:co )?(?:duoc|dc))?(?: (?:khong|ko|k|{_HOW}))?', _BORROW_WEB),
    (r'(?:(?:thu vien|truong|lic|o day|ben minh|uth)(?: (?:minh|uth))? (?:co )?ban (?:sach|giao trinh|tai lieu)|(?:(?:thu vien|truong|lic|o day|ben minh|uth)(?: (?:minh|uth))? )?(?:co )?(?:sach|giao trinh|tai lieu) ban(?= (?:khong|ko|k)$))(?: (?:gi|nao|cho sinh vien))*(?: (?:khong|ko|k))?', 'Mua giáo trình ở đâu?'),
    (rf'(?:(?:tim|tra|tra cuu|kiem|xem) )+(?:sach |tai lieu )?(?:bang|theo|qua) (?:ma xep gia|ky hieu xep gia|ma sach|ma so sach|so ddc|ddc|ma ddc|ma vach)(?: (?:{_HOW}|duoc khong|co duoc khong))?', 'Hướng dẫn tra cứu OPAC'),
    (r'(?:(?:thu vien|kho|danh muc|trong kho|hien|hien tai|web|website) )*(?:co|con) (?:(?:tat ca|tong cong|khoang) )*(?:bao nhieu|may) (?:(?:cuon|quyen|dau|ban) )*(?:sach|tai lieu|cuon)(?: (?:trong|o|tai|tren) (?:kho|thu vien|web|website|danh muc|ke))+(?: (?:vay|a|nhi))*', 'Thư viện có bao nhiêu sách?'),
    (rf'(?:sach|cuon|cuon sach|tai lieu)(?: (?:cua )?{_WHO}(?: dang)?(?: muon)?)? (?:bi |dang |da )?(?:qua han|tre han|tre)(?: (?:roi|a))*', 'Trả sách trễ thì sao?'),
    (r'(?:\w+ ){0,8}tra (?:sach )?(?:tre|cham|muon) (?:mot|hai|vai|may|\d+) (?:hom|bua|buoi|ngay|tuan)(?: (?:co|thi|la|duoc|dc|sao|bi sao|van de gi|gi))* (?:khong|ko|k|chu|a)', 'Trả sách trễ thì sao?'),
    (rf'(?:(?:chi|huong dan|hoi|giup|xin|cho)(?: (?:{_WHO}|biet))* )*(?:cach|lam sao(?: de)?|lam the nao(?: de)?|lam cach nao(?: de)?|muon) (?:tai|doc|mo|xem|tim|down|download)(?: (?:ve|xuong|duoc|file|cac))* (?:ebook|e book|sach dien tu|sach online|tai lieu so|tai lieu dien tu|file pdf|pdf)(?: (?:ve|ve may|xuong|online|cua truong|cua thu vien|tren web|{_HOW}))*', 'Tìm tài liệu số và tải ebook thế nào?'),
    (r'(?:(?:ngoai|tru|bo) (?:thu (?:\d|hai|ba|tu|nam|sau|bay)|chu nhat)(?: ra)?(?: thi)? )?(?:thu vien )?(?:(?:con )?(?:mo|mo cua|lam viec|hoat dong|phuc vu))(?: cua)? (?:(?:nhung|cac|vao|trong) )*(?:ngay|thu) (?:nao|may)(?: (?:trong tuan|nua|vay|a))*', 'Thư viện mở cửa lúc mấy giờ?'),
    (r'(?:(?:co )?gi (?:o |tren )?(?:tang|lau) \d|(?:tang|lau) \d (?:co|la) (?:gi|phong gi|nhung gi)|thu vien (?:o |nam o )?(?:tang|lau) (?:may|nao|\d))(?: (?:thu vien|khong|vay|a))*', 'Thư viện UTH ở đâu?'),
    (rf'(?:(?:{_WHO}|muon|can|den|thi) )*(?:lay|nhan) (?:sach|cuon sach|tai lieu)(?: (?:(?:{_WHO}|da|vua) )*(?:dang ky|dat)(?: muon)?(?: (?:online|tren web|tren website))?)? (?:o|tai|cho) (?:dau|quay nao|cho nao)(?: (?:sau khi|khi|neu) (?:da )?(?:dang ky|dat)(?: muon)?(?: (?:sach|xong|online|tren web|tren website))*)?(?: (?:vay|a|the|nhi))*', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (rf'(?:{_WHO} )?(?:(?:muon|can|xin) )?gia han(?: them)?(?: (?:sach|tai lieu))?(?: (?:nha|nhe|a|di|nao))+', 'Gia hạn sách thế nào?'),
    (rf'(?:(?:{_WHO}|hoi|cho|co) )*(?:nha ve sinh|toilet|wc|nha wc)(?: (?:o|nam|cho|tang|nao|dau|may|thu vien|co|khong|ko))*', 'Thư viện có nhà vệ sinh không?'),
    (r'(?:(?:co|o|gan|cho|thu vien|truong) )*(?:cang tin|can tin|canteen|ban nuoc|ban do an|quan nuoc|quan an)(?: (?:o|nam|dau|cho nao|khong|ko|k|thu vien|truong|gan))*', 'Thư viện có căng tin không?'),
    (rf'(?:(?:{_WHO}|bao|nhan|nho|nhac|thong bao|cho|biet|goi|ad|ban) )+(?:khi|luc)(?: nao)? (?:co|con|ve) (?:lai )?(?:sach|cuon|cuon nay|cuon do|hang)(?: (?:lai|nhe|nha|a|voi|do|nay))*', 'Sách hết bản thì làm sao?'),
    (rf'(?:sao |tai sao |{_WHO} thay )*(?:sach|cuon|quyen)(?: (?:do|nay|kia|{_WHO}|can|tim))* (?:lai )?(?:het|khong con)(?: (?:ban|cuon|sach|roi|mat|vay|the|a))*', 'Sách hết bản thì làm sao?'),
    (r'(?!khi nao sach co lai$)(?:(?:sach|cuon|cuon do|cuon nay|quyen) )?(?:bao gio|khi nao|chung nao)(?: (?:thi|sach|cuon do|cuon nay|moi))* (?:co|ve|con)(?: (?:lai|sach|hang|ban))+(?: (?:vay|a|the|nua))*', 'Khi nào sách có lại?'),
    (rf'(?:(?:{_WHO}|muon|can|xin|cho|dinh) )+(?:gop y|phan anh|khieu nai|phan nan)(?: (?:ve|cho|den|voi|thai do|{_WHO}|co|chu|thay|anh|chi|mot|vai|dieu|thu vien|thu thu|nhan vien|phong doc|dich vu|website|web|chat luong|thi|a))*', 'Góp ý cho thư viện ở đâu?'),
    (rf'(?:{_WHO} )?(?:sach|cuon|tai lieu)?(?: ?(?:dat truoc|da dat|dang ky|dat|dat muon|dang ky muon))+(?: (?:roi|thi|duoc|web|tren web))* giu(?: (?:cho|sach|duoc|trong|toi da))* (?:may|bao nhieu|bao lau|toi khi nao|den khi nao)(?: (?:ngay|lau|hom))?', 'Đăng ký mượn rồi không đến lấy thì sao?'),
    (rf'(?:{_WHO} )?(?:duoc )?(?:muon|dang ky)(?: duoc)? (?:them (?:mot|1|hai|2|ba|3|vai|may) (?:cuon|quyen|sach)(?: (?:sach|nua|khac))*|(?:mot|1|hai|2|ba|3|vai|may) (?:cuon|quyen|sach)(?: sach)? (?:nua|khac))(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k|chu)', 'Mượn tối đa mấy cuốn?'),
    (rf'(?:sach |cuon nay |{_WHO} )?(?:chi )?(?:duoc )?(?:muon|mang|dem)(?: sach)? ve(?: nha)?(?: duoc)? (?:hay|hoac|hay la|hay chi|hay phai)(?: (?:chi|phai|duoc))* (?:doc|xem) (?:tai cho|o day|tai thu vien|o thu vien)(?: (?:a|vay|the|thoi))*', 'Mượn sách về nhà được không?'),
    (rf'(?:{_WHO} )?(?:(?:ban|nguoi khac|ban be|ban cung lop)(?: {_WHO})? muon(?: sach)? (?:ho|giup|dum|gium|thay)(?: {_WHO})?|(?:nho|gui)(?: (?:ban|nguoi khac|ban be|{_WHO}))+ muon(?: sach)?(?: (?:ho|giup|dum|gium|thay))?)(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)', 'Nhờ bạn mượn sách hộ được không?'),
    (rf'(?:{_WHO} )?(?:(?:ban|nguoi khac|ban be|ban cung lop)(?: {_WHO})? tra(?: sach)? (?:ho|giup|dum|gium|thay)(?: {_WHO})?|(?:nho|gui)(?: (?:ban|nguoi khac|ban be|{_WHO}))+ tra(?: sach)?(?: (?:ho|giup|dum|gium|thay))?)(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)', 'Nhờ bạn trả sách hộ được không?'),
    (rf'(?:{_WHO} )?(?:o|nha|nha {_WHO}|tro)(?: (?:o|ky tuc xa|ktx|nha tro|{_WHO}|kha))* (?:xa|qua xa)(?: (?:truong|thu vien|qua|lam|co so))*(?: (?:thi|nen|khong|{_WHO}))* (?:muon|den|lay|nhan)(?: (?:sach|den|lay|thu vien))* (?:kieu gi|the nao|lam sao|sao|duoc|kieu nao)(?: (?:khong|ko|vay|a))*', 'Có giao sách về ký túc xá không?'),
    (rf'(?:(?:sach|cuon|tai lieu|{_WHO}|nay|do|lam|lo|bi) )++(?:rach|uot|hong|hu|ban|gay)(?: (?:mat|mot|vai|may|1|2|to|trang|bia|goc|roi|nuoc|it))*(?: (?:thi|co|{_WHO}|bi|phai))* (?:tru tien|phat|den|den tien|boi thuong|sao|sao khong|lam sao)(?: (?:khong|ko|k|a|vay))*', 'Làm rách sách có bị phạt không?'),
    (r'(?:(?:cuon|quyen|sach)(?: nao)? (?:thi )?(?:mong|ngan|it trang|day|dai|nhieu trang)(?: (?:thoi|nhat|nhi|vay|a|hon|ngan))*|(?:(?:cuon nay |sach nay )(?:doc )?|doc )(?:mat|het|ton) (?:bao lau|may ngay|may gio)(?: (?:de doc(?: xong| het)?|doc xong|doc het))?|doc (?:mat|het|ton) (?:bao lau|may ngay|may gio))', 'Cuốn nào mỏng nhất?'),
    (rf'(?:(?:ma|ma so|ma xac nhan|email|mail|thu) )?(?:otp )?(?:cua {_WHO} )?(?:khong|ko|k|chua|mai khong|mai chua|hoai khong) (?:ve|den|toi|gui ve|gui den|thay ve)(?: (?:may|email|mail|dien thoai|{_WHO}|a|vay|gi))*', 'Không nhận được email đặt lại mật khẩu'),
    (rf'(?:{_WHO} )?(?:quen|khong)(?: (?:mang|dem|cam))+(?: theo)? the(?: (?:thu vien|sinh vien|ban doc|roi|thi|{_WHO}))*', 'Quên mang thẻ thì có mượn sách được không?'),
    (rf'(?:sach|cuon|cuon sach|tai lieu)(?: (?:{_WHO}|lam|bi|lo))* mat(?: (?:thi|co|{_WHO}|bi|phai|roi))* (?:phat|den|den tien|boi thuong|sao|lam sao)(?: (?:khong|ko|k|a|vay|gi))*', 'Làm mất sách thì phải làm sao?'),
    # One or two words sent on their own
    (r'(?:the|(?:lam )?the (?:thu vien|ban doc|sinh vien))', 'Làm thẻ thư viện thế nào?'),
    (r'(?:wifi|wi fi|mang|internet|wifi thu vien)', 'Thư viện có wifi không?'),
    (r'(?:photo|photocopy|in|in an|may in|may photo|in tai lieu|in photo|print|printer)', 'Thư viện có máy in, photocopy không?'),
    (r'(?:gui xe|giu xe|bai xe|cho gui xe|dau xe|parking)', 'Thư viện có chỗ gửi xe không?'),
    (r'(?:phi|phat|tien phat|phi phat|phi tre han|tre han|qua han|muc phi|muc phat)', 'Phí trễ hạn là bao nhiêu?'),
    (r'(?:no|no phi|no tien|cong no)', 'Tôi đang nợ bao nhiêu phí?'),
    (r'(?:tra|tra sach|noi tra sach)', 'Trả sách ở đâu?'),
    (r'(?:sdt|so dien thoai|dien thoai|hotline|phone|so dt|so lien he)', 'Số điện thoại thư viện là gì?'),
    (r'(?:mat the|mat the thu vien|mat the ban doc|mat the sinh vien)', 'Mất thẻ thư viện thì làm sao?'),
    (r'(?:(?:em|minh|toi|dung|lay|co the) )*the (?:sinh vien|hoc vien) (?:(?:co|dung|duoc|de|lam|thay|the|cho) )*the (?:thu vien|ban doc)(?: (?:duoc|khong|ko|k|a|vay))*', 'Thẻ sinh viên có thay được thẻ thư viện không?'),
    (r'(?:sach|tim sach|giao trinh|tai lieu|tra cuu|tim tai lieu|tim giao trinh)', 'Cách tìm sách thế nào?'),
    (r'(?:tai khoan|tao tai khoan|dang ky tai khoan|tao acc|acc|account)', 'Đăng ký tài khoản thế nào?'),
    (r'(?:noi quy|quy dinh|noi quy thu vien|quy dinh thu vien|luat thu vien)', 'Nội quy thư viện là gì?'),
    (r'(?:gio|lich|gio giac|lich lam viec|gio lam viec|gio hoat dong|lich mo cua|lich hoat dong|thoi gian mo cua)', 'Thư viện mở cửa lúc mấy giờ?'),
    (r'(?:hom nay|bua nay|nay)', 'Hôm nay thư viện mở cửa không?'),
    (r'(?:mai|ngay mai)', 'Ngày mai thư viện mở cửa không?'),
    (r'(?:giup|giup (?:minh|toi|em|voi)|can giup|can ho tro|ho tro|(?:ban |bot |chatbot )?(?:co the |biet )?(?:giup|ho tro|lam)(?: (?:minh|toi|em))?(?: duoc)? (?:nhung )?(?:gi|viec gi|dieu gi|cai gi)(?: (?:cho )?(?:minh|toi|em))?(?: duoc)?|huong dan su dung|cach dung chatbot)', 'Bạn làm được gì?'),
    (r'(?:neu )?(?:quen|khong|lo quen) (?:tra(?: sach)?|gia han)(?: (?:sach|dung han|kip))*(?: (?:thi )?(?:sao|lam sao|bi gi|co sao khong|the nao))?', 'Trả sách trễ thì sao?'),
    (r'(?:tra )?(?:tre|qua han)(?: han)? (?:bao nhieu|may)(?: (?:ngay|hom))? (?:thi |moi |la )*(?:bi )?(?:phat|tinh phi|dong phi|dong phat)', 'Phí trễ hạn là bao nhiêu?'),
    (r'(?:sach|cuon) (?:(?:minh|toi|em) )?dang muon (?:xem )?(?:o dau|cho nao)', 'Tôi đang mượn những sách nào?'),
    (rf'(?:sinh vien |{_WHO} )?(?:neu )?(?:dang|con) (?:muon|giu|no)(?: (?:sach|\d cuon|may cuon|cuon khac))* (?:thi |ma )?(?:co )?(?:duoc |the )?muon (?:them|tiep|nua)(?: (?:sach|cuon khac))?(?: duoc)?(?: (?:khong|ko|k))?', 'Mượn được tối đa mấy cuốn?'),
    (r'(?:dong|nop|tra|thanh toan) (?:tien|phi|tien phat|phi phat|phi tre han)(?: (?:the nao|o dau|bang cach nao|kieu gi|sao|cho ai|cho nao|nhu the nao|bang gi))?', 'Đóng phí trễ hạn ở đâu?'),
    (r'(?:(?:dong|nop|tra|thanh toan)(?: (?:tien|phi|phat))? )?(?:bang |qua )?(?:momo|zalo ?pay|vnpay|chuyen khoan|the ngan hang|quet (?:ma )?qr|qr)(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)', 'Đóng phí trễ hạn online được không?'),
    (r'(?:di )?(?:xe buyt|xe bus|bus|xe bus so|xe buyt so)(?: (?:so )?(?:nao|may))?(?: (?:toi|den|qua|di|ghe))?(?: (?:thu vien|truong|do|uth))?|(?:tu )?.{0,30}(?:di|toi|den) (?:thu vien|truong) (?:bang )?(?:xe buyt|xe bus)(?: (?:nao|so may))?|(?:chi|ban do|xem) (?:duong|ban do)(?: (?:di|toi|den))?|duong di', 'Thư viện UTH ở đâu?'),
    # Whole sentences that no reviewed entry words this way
    (rf'(?:{_WHO} )?(?:(?:lo|bi|lam|vua|neu) )*(?:mat|roi|rot|that lac) (?:cai )?the(?: (?:thu vien|ban doc|sinh vien))?(?: (?:mat )?roi)?(?: (?:thi )?{_HOW})?(?: (?:gio|bay gio|day))?', 'Mất thẻ thư viện thì làm sao?'),
    (rf'(?:{_WHO} |sinh vien |thu vien )*(?:dang ky|cho muon|cho dang ky)(?: muon)?(?: sach)?(?: (?:duoc|dc))?(?: toi da)? (?:may|bao nhieu|\d+) (?:cuon|quyen)(?: sach)?(?: (?:mot luc|cung luc|mot lan))?(?: (?:dung khong|phai khong|khong|ha|a))*', 'Được mượn tối đa mấy cuốn?'),
    (r'(?:thu vien |truong )?(?:co )?(?:mo|mo cua|hoat dong|phuc vu)(?: cua)? (?:24 24|24 7|24h|24 gio|ca dem|xuyen dem|qua dem|suot dem|ca ngay lan dem)(?: (?:dung khong|phai khong|khong|ha|a|duoc khong))*', 'Thư viện mở cửa 24/7 không?'),
    (r'(?:thu vien |sach |tra |minh |em |toi )*(?:mien phi phat|(?:tra )?(?:tre|qua han|tre han)(?: (?:khong|ko|k|co))?(?: bi)? (?:phat|tinh phi|mat phi|dong phi|mat tien)|khong (?:tinh|thu|phat)(?: (?:phi|tien|phat|tre|han))+) (?:dung khong|phai khong|dung ko|phai ko|ha)', 'Phí trễ hạn là bao nhiêu?'),
    (r'(?:(?:em|minh|toi) )?(?:muon )?(?:dong|nop|tra|thanh toan)(?: (?:tien|phi|phat|tre|han|qua))* (?:bang )?tien mat(?: (?:co )?(?:duoc|dc))?(?: (?:khong|ko|k))?(?: (?:o dau|tai quay))?', 'Đóng phí trễ hạn ở đâu?'),
    (r'(?:(?:em|minh|toi|nguoi khac|ban) )?(?:tra (?:sach )?ho|nho (?:nguoi khac|ban)(?: be)? (?:di )?tra|(?:nguoi khac|ban) tra ho)(?: (?:sach|ban|em|minh|toi|nguoi khac))*(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)', 'Nhờ người khác trả sách hộ được không?'),
    (rf'(?:{_WHO} )?(?:da )?(?:dong|nop|tra|thanh toan)(?: (?:phi|tien|phat|du|xong|het))+(?: roi)?(?: (?:ma|sao|tai sao|vi sao))* (?:van|con|lai)(?: (?:con|bi|hien|thay|la))* (?:bao |ghi |hien )?(?:no|con no|chua dong|chua tra|dang no)(?: (?:phi|tien|vay|la sao|the))*', 'Đã trả sách rồi mà vẫn báo đang mượn'),
    (r'(?:(?:em|minh|toi) )?(?:bi )?(?:quen|mat|khong nho) (?:mat khau|pass|password|pass word|mat khau pass)(?: (?:tai khoan|dang nhap|web|website|acc|cua (?:em|minh|toi)))*(?: (?:roi|nua|thi|bay gio|gio))*(?: (?:sao|lam sao|lam the nao|the nao|phai lam sao|lam gi|phai lam gi))?', 'Quên mật khẩu tài khoản web thì làm sao?'),
    (r'(?:doc |xem |tim )?(?:tai lieu so|ebook|e book|sach dien tu)(?: (?:thi )?(?:doc|xem|mo|tim|nam|co))? (?:o dau|cho nao|o cho nao|the nao)', 'Tra cứu thư viện số UTH ở đâu?'),
    (rf'(?:{_WHO} )?(?:(?:bi|lo|da|dang) )*(?:qua han|tre han|tre)(?: (?:tra|roi|sach))* (?:nhung|ma|vi|do) .{{3,60}}', 'Trả sách trễ thì sao?'),
    (rf'(?:{_WHO} )?(?:(?:muon|xin|can|co the) )*(?:doi|lui|doi lai|keo dai|them|hoan) (?:ngay|han|thoi gian|thoi han) (?:tra|muon)(?: sach)?(?: (?:khong|duoc|duoc khong|the nao|lam sao))?', 'Gia hạn sách thế nào?'),
    (rf'(?:sao |vi sao |tai sao )?(?:nut |phim )(?:dang ky )?muon(?: sach)? (?:bi |lai |khong )?(?:mo|xam|an|tat|bam duoc|khong bam duoc|khong an duoc|khong hien|bien mat)(?: (?:vay|the|{_HOW}))?', 'Sao em không mượn được sách?'),
    (r'(?:ngoi|duoc ngoi|hoc|o lai|doc sach)(?: (?:hoc|doc|o|thu vien|tu hoc|lai|do|phong doc))* (?:den|toi) (?:may gio|luc nao|khi nao)', 'Thư viện mở cửa lúc mấy giờ?'),
    ((rf'(?:{_WHO} )?(?:dang )?(?:(?:on thi|mua thi|thi|lam bai|hoc nhom|lam do an) )*(?:can|tim|kiem|muon|co) (?:mot )?(?:cho|noi|phong|goc)(?: (?:de|yen tinh|ngoi|tu))* (?:hoc|on thi|on bai|tu hoc|lam bai|ngoi)(?: (?:bai|yen tinh|khong|o dau|thi))*'
     r'|(?:(?:thu vien|truong|o day) )*(?:co )?(?:cho|noi|phong|ban|khu|khong gian) (?:de )?(?:tu hoc|ngoi hoc|on thi|on bai|hoc bai|yen tinh)(?: (?:khong|ko|k|o dau|nao))*'), 'Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không?'),
    (r'(?:doc|xem) (?:sach|tai lieu|bao) (?:o|tai) (?:thu vien|phong doc|cho)(?: (?:co|thi))? (?:can|phai) (?:dang ky|dat cho|the|thu tuc)(?: (?:gi|truoc))?(?: (?:khong|ko|k))?', 'Vào thư viện UTH cần thẻ gì?'),
    (rf'(?:{_WHO} )?muon (?:sach )?(?:o )?co so (?:\d|khac|nay) (?:roi |ma |xong |va |thi |sau do )*(?:muon )?(?:tra|dem tra|mang tra)(?: (?:sach|lai|o|tai|sang|qua|den))* co so (?:\d|khac|kia)(?: (?:co )?(?:duoc|dc))?(?: (?:khong|ko|k))?', 'Trả sách ở cơ sở khác được không?'),
    (r'(?:tu dien|giao trinh|tieu thuyet|truyen|truyen tranh|sach (?:ngoai van|tieng anh|giay|in|tham khao|giao khoa|cu|moi))(?: (?:co|thi))?(?: (?:duoc|the|cho))? muon(?: ve)?(?: nha)?(?: (?:duoc|dc))? (?:khong|ko|k)', 'Sách tham khảo mượn về nhà được không?'),
    (r'(?:hom nay|bua nay|bay gio|gio)(?: (?:la|dang|la ngay))? (?:thu may|ngay (?:may|bao nhieu|gi)|may gio(?: roi)?|la may gio)(?: (?:roi|vay|the|a))*', 'Hôm nay thư viện mở cửa không?'),
    (r'(?:con )?(?:bao lau|may (?:tieng|phut|gio)) nua (?:thi |la |moi )?(?:thu vien )?(?:dong|mo)(?: cua)?', 'Hôm nay thư viện mở cửa không?'),
    (r'(?:mung|mong|ngay) (?:\d|mot|hai|ba|bon) tet|lich (?:nghi )?tet(?: (?:\d{4}|nguyen dan|am lich|nam nay|nam sau|thu vien))*|tet(?: (?:\d{4}|nguyen dan|nam nay))* (?:nghi|mo cua)(?: (?:may ngay|tu ngay nao|den (?:khi nao|bao gio)|khi nao|bao lau))+', 'Tết Nguyên đán thư viện có mở cửa không?'),
    (r'(?:phong )?(?:b301a?|p003|khu [bkp])(?: (?:la|o|nam))*(?: (?:dau|cho nao|tang may|lau may|phong gi))?|(?:di )?thang may(?: (?:len|den|o|thu vien|dau|cho nao|nao))*|(?:thu vien )?co so (?:vung tau|binh duong|dong nai|hcm)(?: (?:o dau|co thu vien khong))?', 'Thư viện UTH ở đâu?'),
    (rf'(?:{_WHO} )?(?:dung |lay |xai )?(?:can cuoc(?: cong dan)?|cccd|cmnd|chung minh(?: thu)?|vneid|the ao|anh chup the)(?: (?:de )?(?:thay|thay cho|thay the))?(?: the(?: (?:thu vien|sinh vien|ban doc))?)?(?: (?:muon sach|vao thu vien))?(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)',
     'Dùng VNeID hoặc căn cước thay thẻ để vào thư viện UTH được không?'),
    (rf'(?:{_WHO} |tan sinh vien |sinh vien )*(?:(?:the (?:sinh vien|thu vien|ban doc)) (?:chua (?:co|nhan|lam|duoc cap)|dang lam)|(?:chua|khong) (?:co|nhan|lam|duoc cap)(?: duoc)? the(?: (?:sinh vien|thu vien|ban doc))?)(?: (?:thi )?{_HOW})?', 'Chưa có thẻ sinh viên có mượn sách được không?'),
    # English
    (r'(?:cho )?(?:xin )?(?:link|dia chi) (?:thu vien so|dspace) (?:voi|va) (?:cach )?(?:login|dang nhap)', 'Đăng ký tài khoản thư viện số UTH thế nào?'),
    (rf'(?:{_WHO} )?(?:muon |can |xin )?renew (?:sach|tai lieu)(?: online| tren web)?(?: (?:o dau|o muc nao|the nao|lam sao|duoc khong))?', 'Gia hạn sách thế nào?'),
    (rf'(?:(?:{_WHO}|xem|check|kiem tra) )*borrowing history(?: (?:o dau|sao|the nao|kieu gi))?', 'Xem lịch sử mượn sách ở đâu?'),
    (rf'(?:(?:{_WHO}|muon|can|co cach nao) )?reserve books?(?: truoc)?(?: (?:duoc|dc|khong|ko|k|the nao))*', 'Đặt trước sách thế nào?'),
    (r'(?:khong|ko|k) (?:download|tai)(?: duoc| dc)?(?: file| sach| pdf| tai lieu)* (?:tren|tu|o) (?:dspace|thu vien so)', 'Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'),
    (r'(?:what (?:are|is) )?(?:the |your |uth )*(?:library )?(?:opening|working|service|business) (?:hours|time|times)(?: (?:of|for) the library)?',
     'Thư viện mở cửa lúc mấy giờ?'),
    (r'(?:what (?:are|is) )?(?:the |your |uth )*(?:library )?(?:opening|working|service|business) (?:hours|time|times)(?: (?:of|for) the library)? today',
     'Thư viện mở cửa lúc mấy giờ hôm nay?'),
    (r'(?:what time|when) (?:do|does|is) (?:you|it|(?:the )?(?:uth )?library) (?:open|close|closed)(?: today)?|(?:is|are) (?:you|the library) open(?: today| now)?',
     'Thư viện mở cửa lúc mấy giờ hôm nay?'),
    (r'(?:is|are) (?:you|the library) open (?:on )?(?:the )?(?:weekends?|saturdays?)', 'Thứ Bảy thư viện mở cửa mấy giờ?'),
    (r'(?:is|are) (?:you|the library) open (?:on )?sundays?', 'Chủ nhật thư viện có mở cửa không?'),
    (r'(?:i |we )?(?:lost|forgot|misplaced) (?:my |our |a )?(?:student |library )?(?:card|id)(?: card)? (?:can|may|could) (?:i|we) (?:still )?(?:enter|use|visit) (?:the |uth )*library', 'Quên mang thẻ thì có vào thư viện được không?'),
    (r'(?:(?:where|how) (?:can|do) i (?:find|see|check|view)|show me|list) my (?:overdue |current |active )?(?:loans|borrowed books)', 'Tôi đang mượn những sách nào?'),
    (r'(?:can|may|could) i (?:read|download|access) (?:a |an |the )?(?:pdf|ebooks?|e books?|digital books?) without (?:logging in|signing in|an account)', _FULL_TEXT),
    (rf'(?:can|may) (?:visitors?|guests?|outsiders?|non students?|alumni) (?:borrow|check out) (?:a |some )?{_EN_BOOK}(?: (?:at|from) (?:the )?(?:uth|library|uth library))?', 'Người ngoài trường có được mượn sách không?'),
    (rf'how (?:can|do|to|could|should) ?(?:i |we |students? )?(?:borrow|check out|loan) (?:a |an |some |the )?{_EN_BOOK}(?: (?:from|at|in) the library)?', _BORROW_WEB),
    (rf'(?:how|where) (?:can|do|to|should) ?(?:i |we )?return (?:a |an |the |my |some )?{_EN_BOOK}(?: to the library)?', 'Trả sách ở đâu?'),
    (rf'how (?:can|do|to|could) ?(?:i |we )?(?:renew|extend) (?:a |an |the |my )?(?:{_EN_BOOK}|loans?|borrowed {_EN_BOOK})', 'Gia hạn sách thế nào?'),
    (rf'how many {_EN_BOOK} (?:can|may|could) (?:i|we|students?|a student) (?:borrow|check out|take)(?: at (?:once|a time|one time))?', 'Được mượn tối đa mấy cuốn?'),
    (rf'(?:for )?how long (?:can|may|could) (?:i|we|students?) (?:borrow|keep|have) (?:a |an |the )?{_EN_BOOK}', 'Mượn sách được bao lâu?'),
    (r'(?:can|may|could|are) (?:international |foreign |exchange |new |all )*students? (?:allowed to )?(?:use|enter|access|visit) the library', 'Vào thư viện UTH cần thẻ gì?'),
    (r'(?:do i|do we|do you) need (?:a |my )?(?:student |library )?(?:card|id)(?: card)?(?: to (?:enter|use|borrow)(?: \w+){0,3})?', 'Vào thư viện UTH cần thẻ gì?'),
    (r'(?:is there|do you have|does the library have|have you got) (?:a |any |free )*wi ?fi(?: (?:in|at) the library)?', 'Thư viện có wifi không?'),
    (r'(?:i )?(?:forgot|forget|lost|reset) (?:my )?password|how (?:can|do|to) ?(?:i )?(?:reset|change|recover) (?:my )?password', 'Quên mật khẩu tài khoản web thì làm sao?'),
    (r'how (?:can|do|to) ?(?:i )?(?:contact|reach|call) (?:the )?(?:library|librarian|you)|(?:library )?(?:phone number|contact|email)(?: of the library)?', 'Liên hệ thư viện để được hỗ trợ ở đâu?'),
    (r'(?:who|what) are you|what can you do|(?:can you )?help(?: me)?|how (?:can|do) (?:i|you) (?:use|work) this(?: chatbot)?', 'Bạn làm được gì?'),
    (r'(?:are you )(?:a |an )?(?:real )?(?:ai|bot|robot|chatbot|human|person)(?: or (?:a |an )?(?:ai|bot|robot|human|person))?', 'Bạn là người hay máy?'),
    # Campuses
    (r'(?:thu vien |truong |uth )*co (?:tat ca |tong cong )?(?:may|bao nhieu|nhung) co so(?: thu vien| nao)?(?: het| tat ca)?', 'Thư viện UTH ở đâu?'),
    # Borrowing
    (rf'(?:(?:la )?(?:tan )?sinh vien(?: (?:nam (?:nhat|hai|ba|tu|cuoi|\d)|moi|k\d+))? |{_WHO} )*(?:muon )?muon (?:sach|tai lieu) (?:ntn|nhu nao|kieu gi|{_HOW})', _BORROW_WEB),
    (rf'(?:{_WHO} )?(?:chua )?(?:muon sach|di thu vien) (?:bao gio|lan nao)(?: ca)?(?: (?:thi )?{_HOW})?|lan dau (?:{_WHO} )?(?:di )?muon sach(?: (?:thi )?{_HOW})?', _BORROW_WEB),
    # Digital documents
    (r'(?:doc|xem|tai|down|download) (?:ban |file )?(?:toan van|pdf) (?:luan van|khoa luan|luan an|do an)(?: o dau| cho nao| the nao| lam sao)', 'Bạn đọc luận văn, khóa luận ở đâu?'),
    ((rf'(?:{_WHO} )?(?:sao|vi sao|tai sao|lam sao ma)?(?: {_WHO})? ?(?:lai )?(?:khong|ko|k|chua) (?:the )?(?:tai|mo|doc|xem|down|download)(?: (?:duoc|dc|xuong|ve|noi))*'
     r'(?: (?:file|tep|ban|tai lieu|toan van|pdf|luan van|ebook))+(?: (?:duoc|dc|ve|so|day du))*'), _FULL_TEXT),
    ((r'(?:doc|xem|tai|down|download) (?:luan van|khoa luan|do an|luan an|toan van|tai lieu so)(?: tot nghiep| thac si)? (?:online|truc tuyen|toan van|ve may|tren mang)?'
     rf' ?(?:duoc (?:khong|ko|k)|{_HOW})'), _FULL_TEXT),
    (r'(?:o |tai )?(?:nha|ngoai truong|que|ngoai)(?: (?:thi|co|minh|em))* (?:vao|truy cap|dung|doc|xem|tra)(?: duoc)? (?:thu vien so|dspace|tai lieu so|opac)(?: (?:duoc|cua truong))* (?:khong|ko|k)',
     'Tra cứu thư viện số UTH ở đâu?'),
    (r'(?:thu vien |truong )*co (?:nhung |cac )?(?:co so du lieu|csdl|nguon)?(?: \w+){0,2} ?(?:tap chi|bai bao|journal)(?: khoa hoc)?(?: cac)? (?:quoc te|nuoc ngoai|ngoai van|tieng anh)(?: nao)?(?: (?:khong|ko|k))?',
     'Có nguồn sách và tạp chí mở ngoại văn nào do thư viện giới thiệu?'),
    # Opening the building
    (r'(?:lam sao|cach|muon) (?:de )?(?:di|den|toi) thu vien|duong (?:di|den|toi) thu vien|(?:chi|ban do) duong (?:den|toi|di) thu vien', 'Thư viện UTH ở đâu?'),
    # Reading for fun
    ((r'(?:(?:goi y|gioi thieu|tim|cho|co)(?: (?:cho|toi|minh|em|e|xin|giup|voi))* )?(?:(?:vai|may|mot so|mot|nhung) )?(?:cuon|quyen|sach|truyen)(?: sach| truyen)?(?: nao)?(?: hay)?(?: (?:de|cho))?'
     r' (?:doc )?(?:giai tri|doc cho vui|thu gian|doc choi|cho do (?:chan|stress|buon)|giam stress)(?: (?:khong|nao))?'), 'Tìm sách tiểu thuyết'),
))
_EN_ASK_BOOK = re.compile(
    rf'^(?:(?:do|does) (?:you|the library|uth) have|(?:is|are) there|have you got|i (?:need|want|am looking for)|looking for|can i (?:find|get)|show me|give me)'
    rf'(?: (?:any|some|a|the|good|few))* {_EN_BOOK} (?:about|on|for|regarding|related to|of) (?P<topic>.+)$')
_EN_TOPIC_BOOKS = re.compile(r'^(?P<topic>(?!co |sach |tim |nhung |cac |thu )[a-z0-9+# ]{3,60}?) (?:text)?books?$')
_VIETNAMESE_WORD = re.compile(r'\b(?:sach|tim|muon|cho|khong|thu vien|tai lieu|nao|ve|cua|trong|goi y|giao trinh)\b')


_WHEN = {'mai': 'ngày mai', 'ngay mai': 'ngày mai', 'sang mai': 'sáng mai', 'chieu mai': 'chiều mai', 'hom nay': 'hôm nay', 'nay': 'hôm nay',
         'chieu nay': 'chiều nay', 'sang nay': 'sáng nay', 'toi nay': 'tối nay', 'cuoi tuan': 'thứ Bảy', 'thu bay': 'thứ Bảy', 'chu nhat': 'chủ nhật'}
# "Mai 8h em qua được chưa": the hour and the day of a visit.
_DAY_NAMED = '|'.join(sorted(_WHEN, key=len, reverse=True))
_ARRIVES = re.compile(rf'^(?:(?:the|vay|{_WHO}|thi) )*(?:(?P<when>{_DAY_NAMED}) )?(?:luc |tam |khoang )?(?P<hour>\d{{1,2}}) ?(?:h|g|gio)(?: ?\d\d)?(?: (?P<then>{_DAY_NAMED}))? (?:{_WHO} )?(?:toi|den|qua|ghe|len|ra)(?: (?:thu vien|quay|do))?(?: (?:co )?(?:duoc|dc|kip))? (?:khong|ko|k|chua)$')
_VISIT = re.compile(rf'^(?:(?:the|vay|{_WHO}|thi) )*(?P<when>{"|".join(sorted(_WHEN, key=len, reverse=True))}) (?:{_WHO} )?(?:toi|den|qua|ghe|len|ra)(?: (?:thu vien|quay|do))? (?:lay|nhan|tra|muon)(?: (?:sach|cuon do|no))?(?: (?:co )?(?:duoc|dc|kip))? (?:khong|ko|k|chua)$')


_WHATS_NEW = re.compile(r'^(?:(?:o |tai )?thu vien (?:dao nay |hien nay |thang nay |gan day )?)?(?:co )?gi moi(?: (?:o|trong|tai) (?:thu vien|kho|danh muc))?(?: (?:khong|ko|k|vay|a|the))*$')
_NEW_BOOKS = re.compile(rf'^(?:(?:{_WHO}|co|bao nhieu|cho|xem|can|tim|thu vien|dao nay|gan day|dot nay|thang nay|nhung|cac|cuon|quyen) )*(?:sach|tai lieu) (?:nao |gi )?(?:moi(?: (?:nhat|ve|nhap|cap nhat|bo sung|xuat ban|ra))*)(?: (?:khong|ko|k|nao|gi|chua|a|gan day|(?:trong )?(?:thang|tuan|nam) nay|(?:trong|o|tai|cua) (?:thu vien|truong|danh muc|website|web)(?: (?:uth|nay|minh))*))*$')


def restate(question):
    """Return the plain question this one means, or None."""
    if len(question) > 160 or '\n' in question.strip() or '://' in question or question.count('?') > 1 or re.search(r'["“”«»]', question):
        return None
    q = normalize(question)
    core = _core(q)
    if _WHO_ARE_YOU.match(core) or _WHO_ARE_YOU.match(q):
        return 'Bạn là ai?' if q != 'ban la ai' else None
    for text in dict.fromkeys((core, q)):
        plain = next((plain for pattern, plain in _SAME_AS if pattern.match(text)), None) or core_request(text, question)
        if plain:
            return plain if normalize(plain) != q else None
        book = _EN_ASK_BOOK.match(text) or _EN_TOPIC_BOOKS.match(text)
        if book and not _VIETNAMESE_WORD.search(text):
            # "Mạng máy tính books" keeps its accents.
            typed = re.fullmatch(r'(?i)\W*(.+?)\s+(?:text)?books?\W*', question)
            if question.isascii() or typed:
                return f'Tìm sách {book["topic"] if question.isascii() else typed[1]}'
    if _NEW_BOOKS.match(core) or _WHATS_NEW.match(core):
        return f'Sách xuất bản năm {today().year}'
    if _CLOSES.match(core):
        return f'{question.strip(" .?!")} {"cua" if question.isascii() else "cửa"}?'
    until = _UNTIL.match(core)
    if until:
        # Reuse the typed words: the folded ones have lost their accents.
        when = _pairs(question)[len(q.split()) - len(core.split()):][:len(until['when'].split())]
        return f'{" ".join(word for word, _ in when)} thư viện mở cửa mấy giờ?'
    arrives = _ARRIVES.match(core) or _ARRIVES.match(q)
    if arrives and (arrives['when'] or arrives['then']):
        return f'{arrives["hour"]}h {_WHEN[arrives["when"] or arrives["then"]]} thư viện có mở cửa không?'
    visit = _VISIT.match(core) or _VISIT.match(q)
    if visit:
        return f'Thư viện {_WHEN[visit["when"]]} có mở cửa không?'
    asked = _open_question(question)
    return asked if asked and normalize(asked) != q else None


# --- An introduction in front of the question says who is asking, not what is asked. ---
_INTRO = re.compile(
    r'^\s*(?:(?:xin\s+)?(?:chào|chao|hello|hi|alo|dạ|da)\b[^,.!?\n]{0,30}[,.!]?\s*)?'
    r'(?:em|mình|minh|tôi|toi|tớ|to)\s+(?:là|la|tên(?:\s+là)?|ten(?:\s+la)?)\s+(?P<who>[^,.!?\n]{2,60})[,.!]\s+(?P<rest>\S.+)$', re.IGNORECASE | re.DOTALL)
# Rules for cards and loans depend on who asks.
_ROLE = re.compile(r'\b(?:hoc vien|cao hoc|nghien cuu sinh|giang vien|giao vien|can bo|nhan vien|cuu|truong khac|nguoi ngoai|phu huynh|lien thong|khach|nguoi nuoc ngoai|khuyet tat)\b')
_ADVICE = re.compile(r'\b(?:goi y|nen|de xuat|gioi thieu|sach|tai lieu|giao trinh|luan van) (?:\w+ ){0,3}(?:nao|gi|doc|hoc|phu hop|cho)\b')


def without_introduction(question):
    """Drop "mình là Minh An," when the rest is a full question that does not depend on it."""
    # A self-contained request after a story. Do not discard another request, a
    # reader role, a date, or constraints supplied before it.
    if ',' in question and len(question) <= 300 and not re.search(r'["“”«»\n;?].*\S|://', question):
        before, comma, last = question.rpartition(',')
        if comma and re.match(r'(?i)\s*(?:cho em hỏi|cho mình hỏi|em muốn hỏi|(?:thư viện )?có|em cần tìm|mình cần tìm|tìm giúp em)\s+(?:sách|tài liệu|giáo trình)\s+về\s+\S', last):
            intro = normalize(before)
            if not _ROLE.search(intro) and not re.search(r'\b(?:sach|tai lieu|giao trinh|thu vien|tac gia|\d{4}|tieng|pdf|ebook|khong lay|va cho|muon hoi|cho em hoi)\b', intro):
                return last.strip()
    match = _INTRO.match(question)
    if not match:
        return None
    who, rest = normalize(match['who']), match['rest'].strip()
    if len(rest.split()) < 3 or _ROLE.search(who) or (re.search(r'\b(?:nganh|khoa|chuyen nganh|hoc)\b', who) and _ADVICE.search(normalize(rest))):
        return None
    return rest[0].upper() + rest[1:]


# --- Short answers without an entry of their own. ---
_IDENTITY = re.compile(
    r'^(?:(?:the|vay|ma|thuc ra|that ra) )*(?:ban|bot|chatbot|tro ly|may|day|minh)(?: (?:nay|dang|co|thuc su|phai))* (?:la )?'
    r'(?:nguoi hay (?:la )?(?:may|bot|robot|ai|chatbot)|(?:bot|may|robot|ai|chatbot) hay (?:la )?nguoi(?: that)?|nguoi that(?: (?:khong|a))?|(?:chatbot|bot|robot|ai|may)(?: (?:khong|ko|a|phai khong))|'
    r'(?:chay |dung |xai |su dung )(?:bang )?(?:ai|mo hinh|model|chatgpt|gpt|gemini|cong nghe)(?: (?:gi|nao|nay|nao vay))?(?: (?:khong|a))?|chatgpt(?: (?:khong|a|ha))?|'
    r'(?:do )?ai (?:lam ra|tao ra|viet|xay dung|phat trien|lap trinh)(?: ra)?(?: ban)?)(?: (?:vay|the|a))*$'
    r'|^ai (?:lam ra|tao ra|viet|xay dung|phat trien|lap trinh)(?: ra)? (?:ban|chatbot|bot|tro ly|website|web|trang)(?: (?:nay|web))*(?: (?:vay|the|a))*$'
    r'|^(?:cai )?(?:web|website|trang(?: web)?|app|chatbot|bot|tro ly)(?: (?:thu vien|nay))*(?: (?:la|do))* (?:ai|(?:nhom|don vi) nao) (?:lam|tao|viet|code|xay dung|phat trien|thiet ke)(?: ra)?(?: (?:vay|the|a))*$'
    r'|^nhom nao (?:lam|tao|viet|xay dung|phat trien|thiet ke)(?: ra)? (?:(?:cai|trang) )?(?:web|website|app|chatbot|bot|tro ly)(?: (?:thu vien|nay))*(?: (?:vay|the|a))*$')
_WHO_ARE_YOU = re.compile(r'^(?:(?:(?:xin )?chao|hello|hi|alo) )?(?:ban|bot|chatbot|tro ly)(?: nay)?(?: (?:la ai|ten (?:la )?gi|la gi))(?: (?:vay|the|a|do))*$'
                          r'|^(?:may|cau|mi|ong|ai) la ai(?: (?:vay|the|a|do))*$|^ten (?:cua )?(?:ban|bot|cau|may|em) (?:la )?(?:gi|chi)(?: (?:vay|the|a))*$|^ai (?:day|dang tra loi|dang noi)(?: (?:vay|the|a))*$')
# "Ad ơi", "cho hỏi" and "em muốn hỏi" call for attention before the question itself.
_HOW_MANY_IN = re.compile(
    r'^(?:(?:hien|thu vien|truong|kho|web|website|danh muc|minh|uth|trong) )*(?:co|con) (?:(?:tat ca|tong cong|khoang) )*(?:bao nhieu|may) (?:(?:dau|cuon|quyen|nhan de) )?(?:sach|tai lieu|giao trinh) '
    r'(?:(?:viet |in )?(?:bang )?)?tieng (?P<name>anh|viet|nhat|han|trung|phap|duc|nga)(?: (?:trong thu vien|a|vay|the))*$')
_CALLS = re.compile(
    r'^(?:(?:alo|hello|hi|hey|ad|ad oi|thu vien oi) )*(?:co )?ai (?:o day |o do |truc |dang truc |onl |online )?(?:khong|ko|k|day)(?: (?:a|vay|oi))*$|^(?:(?:da|dạ|alo|hello|hi|hey) )?(?:(?:ad|admin|bot|chatbot|shop|ban|thu vien|thu thu|tro ly|anh|chi|co|thay)(?: (?:ad|admin|chi|em))? (?:oi|a|co do khong|dau roi|dau)(?: (?:oi|a|cho (?:em|minh|toi)(?: xin)? hoi(?: (?:chut|ti|xiu|voi|cai))*))*'
    r'|(?:(?:cho|xin|em|minh|toi|e|t|tui|co|muon|can|dinh|duoc|phep|viec|nho|dang) )*(?:hoi|nho|tu van|ho tro|giup do|giup)(?: (?:chut|voi|cai|nay|la|dieu|viec|mot|1|gi|do|ti|xiu|nhe|nha|a|duoc|khong|ko|k))*)$')
# "Đói bụng quá" is no complaint about the answer.
_FEELING = re.compile(
    rf'^(?:(?:{_WHO}|hom nay|nay|dang|thay|bay gio|gio|troi|oi|hoc) )*(?:doi bung|doi|khat nuoc|buon ngu|met|met moi|chan hoc|luoi hoc|luoi|buon|co don|dau dau)(?: (?:qua|ghe|lam|di|roi|the|vay|troi|oi|a|di duoc))+$'
    r'|^(?:(?:ban|bot|ad|hay|oi) )*(?:ke|hat|noi|lam|doc)(?: (?:cho|minh|em|toi|nghe|mot|1|vai))* (?:chuyen cuoi|chuyen ma|chuyen vui|chuyen|bai hat|bai|cau do|cau noi vui|tho)(?: (?:di|nghe|cho|minh|em|toi|xem|nao|vui))*$'
    r'|^(?:hom nay |bay gio |toi nay |trua nay )?(?:an gi|uong gi|di dau choi|lam gi cho vui|choi gi)(?: (?:bay gio|gio|hom nay|day|ta|ngon|nhi|vay|cho vui|trua nay|toi nay))*$'
    r'|^(?:troi|thoi tiet|hom nay troi|troi hom nay|bua nay troi)(?: (?:hom nay|nay|dang))* (?:dep|mua|nong|lanh|mat|xau|am u)(?: (?:qua|ghe|the|lam|nhi|vay|that|to))*$')
_LEVEL_ONLY = re.compile(
    r'^(?:(?:da|em|minh|toi|e|t|tui|chi|dang|bi|la|thi|moi|vua) )*(?P<level>moi hoc|moi bat dau(?: hoc)?|bat dau hoc|bat dau tu dau|nguoi moi(?: (?:hoc|bat dau))?|mat goc|chua biet gi|chua hoc bao gio|hoc lai tu dau)(?: (?:a|thoi|nen|chua biet gi|hoan toan|roi|luon))*$')
_CHAT = re.compile(
    r'^(?:ban|bot)(?: (?:co|da|dang|an|bao nhieu|may))* (?:khoe|an (?:com|sang|trua|toi)|may tuoi|bao nhieu tuoi|tuoi|nguoi yeu|ny|met|buon|vui|ngu|lam gi|ranh)(?: (?:khong|chua|vay|the|do|day|a|roi))*$')
_COMPLAIN = re.compile(
    r'^(?:(?:ban|bot|chatbot|tro ly|may|noi|tra loi|gi ma|sao|sao ma|chan|do|qua) )*(?:tra loi |noi )?(?:do|ngu|te|kem|chan|vo dung|vo ich|ngoc|dot|rac|loi|nhu (?:cho|cc|shit))(?: (?:qua|the|vay|that|ghe|vai|kinh|thiet|ngay|te|khung khiep|toi te))+$')
_RUDE = re.compile(r'\b(?:dcm|dkm|dcmm|dmm|vcl|vkl|vl|clgt|cmm|cmnr|dit me|du ma|deo|oc cho|cho chet|ngu (?:vai|vay|nhu|the|qua|vl|si|ngoc)|(?:do|te|ngu) (?:ec|om|vai|te|hai))\b')
# "Chất dẻo", "đèo Cả" and "mức độ hài lòng" fold to the letters of insults. An accented word counts only when it stands here.
_INSULTS = frozenset(['đéo', 'địt', 'mẹ', 'đụ', 'má', 'óc', 'chó', 'chết', 'vãi', 'vậy', 'như', 'thế', 'quá', 'sĩ', 'ngốc', 'đồ', 'dở', 'tệ', 'hại', 'ẹc'])
_PRAISE = re.compile(
    r'^(?:(?:ban|bot|chatbot|ad|tro ly|qua|rat|that|that la|tra loi|noi|web|website|nay) )*(?:gioi|hay|tuyet(?: voi)?|xin|xin xo|dinh|tot|nhanh|tien|tien loi|de thuong|thong minh|ok|oke|okie|huu ich|chuan|dung y|good|great|nice)'
    r'(?: (?:qua|the|ghe|that|lam|day|di|luon|nhat|vay|nha|a|ban|bot|ad|roi))*(?: (?:cam on|thank|thanks|thank you|tks)(?: (?:ban|ad|bot|nhieu|nha|nhe|a|you|thu vien|chatbot|rat|so much|very much))*)?$')
_NO_WORDS = re.compile(r'^[^\w\s]*(?=.*[{}$^<>|\\*=])(?:[\W\d_])+$')
_CRISIS = re.compile(r'\b(?:tu tu|tu sat|muon chet|khong muon song|chan song|ket lieu|tu lam (?:dau|hai)|cat tay)\b')
# "Đê chắn sóng", "biện pháp tu từ" and "từ từ đã" fold to the letters of these cries for help.
_NO_CRISIS = re.compile(r'(?<!\w)(?:chắn sóng|chân sóng|tu từ|từ từ)(?!\w)', re.IGNORECASE)
_DISTRESS = re.compile(
    r'\b(?:stress|cang thang|tram cam|kiet suc|ap luc|met moi|be tac|tuyet vong|co don|khoc)\b.*\b(?:qua|lam|khong biet|bo hoc|muon|roi)\b|\b(?:muon|dinh|chac) (?:\w+ )?bo hoc\b|^(?:(?:toi|minh|em) )?(?:stress|buon|met|chan|nan) qua$'
    r'|^(?:(?:toi|minh|em|dang|bi|thay|cam thay|hinh nhu|chac) )+(?:tram cam|kiet suc|be tac|tuyet vong|co don)$|\b(?:buon|met|chan|nan)\b.*\bkhong muon (?:di )?hoc (?:nua|tiep)$')
_SERVICE_WORDS = re.compile(r'\b(?:muon|tra|gia han|phi|phat|no|the|mo cua|gio|dang ky|dang nhap|mat khau|tai khoan|phong|wifi|may in|co so)\b')
_TOPIC_NOUN = re.compile(r'\b(?:(?<!danh )sach|tai lieu|giao trinh|luan van|luan an|khoa luan|do an|bai bao|cuon|quyen|mon|de tai|nghien cuu)\b')

_LIBRARY_SITE = ('Thư viện số UTH', 'https://thuvienso.ut.edu.vn/home')
_OPAC_SITE = ('Mở OPAC thư viện', 'https://opacthuvien.ut.edu.vn/opac/')
_SOURCES_PAGE = ('LIC UTH — Tài nguyên thư viện', 'https://lic.ut.edu.vn/')
_SCAN_PAGE = ('LIC UTH — Dịch vụ quét trùng lặp', 'https://lic.ut.edu.vn/dich-vu-cong-nghe-thong-tin/dich-vu-quet-trung-lap/')
_CONTACT = ('LIC UTH — Liên hệ', 'https://lic.ut.edu.vn/lien-he/')

_TERMS = (
    (r'lic', ('**LIC là Trung tâm Thông tin – Thư viện của Trường Đại học Giao thông vận tải TP. Hồ Chí Minh (UTH)**, đơn vị quản lý thư viện ở cả ba cơ sở.\n\n'
             f'Trang chính thức: https://lic.ut.edu.vn/.\n{CONTACT_LINES}'), (_SOURCES_PAGE,), ['Thư viện UTH ở đâu?', 'Thư viện mở cửa lúc mấy giờ?']),
    (r'(?:uth|ut)', ('**UTH là Trường Đại học Giao thông vận tải Thành phố Hồ Chí Minh.** Trang chính thức: https://ut.edu.vn/.\n\nMình là trợ lý của thư viện trường, hỗ trợ tìm sách và mượn trả.'),
     (_SOURCES_PAGE,), ['Thư viện UTH ở đâu?', 'Bạn làm được gì?']),
    (r'opac', ('**OPAC là trang tra cứu danh mục trực tuyến của thư viện.** Bạn dùng OPAC để tìm sách, xem số bản rỗi và ký hiệu xếp giá, '
              'và đăng ký mượn sau khi đăng nhập.\n\nTrang này: https://opacthuvien.ut.edu.vn/opac/. Bạn cũng tra cứu được cùng danh mục ngay trên website này.'),
     (_OPAC_SITE,), ['Hướng dẫn tra cứu OPAC', 'Quên mật khẩu OPAC thì làm sao?']),
    (r'(?:dspace|thu vien so|thu vien dien tu)', ('**DSpace là phần mềm chạy Thư viện số của trường**, tại https://thuvienso.ut.edu.vn/home. Ở đó có giáo trình, luận văn, khóa luận bản số.\n\n'
     'Ai cũng xem được thông tin tài liệu. Để mở toàn văn, bạn có thể cần đăng nhập bằng tài khoản thư viện số.'),
     (_LIBRARY_SITE,), ['Đăng ký tài khoản thư viện số UTH thế nào?', 'Tìm luận văn về logistics']),
    (r'(?:tai lieu )?toan van', ('**Toàn văn là trọn nội dung của tài liệu**, đọc được trên máy. Biểu ghi thì chỉ có tên, tác giả, năm và tóm tắt.\n\n'
     'Muốn đọc toàn văn, bạn mở tài liệu số rồi đăng nhập nếu Thư viện số yêu cầu. Mỗi tài liệu có quyền xem riêng.'),
     (_LIBRARY_SITE,), [_FULL_TEXT, 'Tìm tài liệu số về logistics']),
    (r'(?:ddc|dewey|chi so (?:ddc|dewey|phan loai)|phan loai (?:thap phan )?dewey)', ('**DDC là bảng phân loại thập phân Dewey**, dùng dãy số để xếp sách cùng chủ đề gần nhau. Ví dụ, 005 là lập trình và 624 là xây dựng công trình.\n\n'
     'Số DDC là phần đầu của ký hiệu xếp giá trên gáy sách.'), (_OPAC_SITE,), ['Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?']),
    (r'(?:ky hieu |ma |so )xep gia', ('**Ký hiệu xếp giá là nhãn trên gáy sách, cho biết chỗ của sách trên kệ.** Phần đầu là số phân loại DDC, phần sau thường là chữ viết tắt của tác giả hoặc nhan đề.\n\n'
     'Bạn ghi lại ký hiệu này từ trang chi tiết trên OPAC rồi tìm kệ có dãy số tương ứng, hoặc đưa cho thủ thư.'), (_OPAC_SITE,), ['Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?']),
    (r'marc(?: ?21)?', '**MARC là định dạng chuẩn để thư viện ghi thông tin tài liệu**: nhan đề, tác giả, chủ đề, tóm tắt. Website này lấy tóm tắt và chủ đề từ biểu ghi MARC của thư viện.',
     (_OPAC_SITE,), ['Hướng dẫn tra cứu OPAC']),
    (r'(?:bieu ghi|ban ghi)', '**Biểu ghi là phần thông tin mô tả một tài liệu**: nhan đề, tác giả, năm, nhà xuất bản, chủ đề và ký hiệu xếp giá. Biểu ghi không phải nội dung của sách.',
     (_OPAC_SITE,), ['Hướng dẫn tra cứu OPAC']),
    (r'issn', '**ISSN là mã số quốc tế của tạp chí và ấn phẩm nhiều kỳ**, gồm 8 chữ số. Sách thì dùng mã ISBN.', (), ['ISBN là gì?']),
    (r'(?:doi|ma doi|so doi)', '**DOI là mã định danh cố định của bài báo hoặc tài liệu số.** Dán mã này sau https://doi.org/ là mở được trang của tài liệu.', (), ['Tìm bài báo khoa học tiếng Việt ở đâu?']),
    (r'(?:ris|bibtex|bib tex|file (?:ris|bib)|tep (?:ris|bib))', ('**RIS và BibTeX là tệp chứa thông tin trích dẫn.** Bạn nhập tệp này vào Zotero, Mendeley, EndNote hoặc LaTeX thay vì gõ tay.\n\n'
     'Trên website, bạn mở **Xem chi tiết** của tài liệu, kéo xuống phần **Trích dẫn tài liệu** rồi tải RIS hoặc BibTeX.'), (), ['Trích dẫn tài liệu theo APA thế nào?']),
    (r'(?:(?:kieu|chuan|trich dan) )?(?:apa|mla|chicago|harvard)(?: ?7)?|(?:kieu|chuan|trich dan) ieee', ('**Đây là một kiểu trình bày trích dẫn và danh mục tham khảo.** APA hay dùng cho kinh tế và khoa học xã hội, IEEE hay dùng cho kỹ thuật. Bạn theo kiểu khoa yêu cầu.\n\n'
     'Website tạo sẵn trích dẫn: mở **Xem chi tiết** của tài liệu, kéo xuống phần **Trích dẫn tài liệu**.'), (), ['Trích dẫn tài liệu theo APA thế nào?']),
)
_TERM_ASKED = r'(?:(?:the|vay) )?(?:{}) (?:la|nghia la|co nghia la|viet tat (?:cua|la))? ?(?:gi|cai gi|chi|sao|gi vay|trang gi|web gi)(?: (?:trong|cua|o) (?:thu vien|truong)(?: uth)?)?'

_OUTSIDE_DB = re.compile(
    r'\b(?P<name>ieee ?xplore|(?<=truy cap )ieee|(?<=vao )ieee|(?<=tren )ieee|(?<=mua )ieee|(?<=co so du lieu )ieee|ieee explore|science ?direct|scopus|springer ?link|springer|web of science|wiley|jstor|elsevier|emerald|taylor (?:and |& )?francis|ebsco(?:host)?|acm digital library|sage journals)\b')
_DB_LABELS = {'ieee': 'IEEE Xplore', 'ieee xplore': 'IEEE Xplore', 'ieee explore': 'IEEE Xplore', 'ieeexplore': 'IEEE Xplore', 'science direct': 'ScienceDirect', 'sciencedirect': 'ScienceDirect',
              'springer link': 'SpringerLink', 'springerlink': 'SpringerLink', 'web of science': 'Web of Science', 'jstor': 'JSTOR', 'acm digital library': 'ACM Digital Library',
              'ebscohost': 'EBSCO', 'ebsco': 'EBSCO', 'sage journals': 'SAGE Journals'}
_AUDIO = re.compile(r'\b(?:sach noi|audio ?books?|sach am thanh|sach nghe(?! tieng))(?= (?:khong|ko|k|nao|o dau|tieng|online|mp3|cho|de|tren|co)\b|$)')
# "Sách nghệ thuật", "Nghề quản lý" and "sách nội khoa" fold to the same letters as "sách nghe" and "sách nói".
_AUDIO_TYPED = re.compile(r'\bsách (?:nói|nghe|âm thanh)\b|\baudio', re.IGNORECASE)
_REFERENCE_TOOL = re.compile(
    r'\b(?:phan mem|cong cu|app|ung dung|tool)\b(?: \w+){0,4} (?:trich dan|tai lieu tham khao|citation)\b|\b(?:trich dan|tai lieu tham khao)\b(?: \w+){0,3} (?:bang )?(?:phan mem|cong cu|app|ung dung|tool)\b|\b(?:zotero|mendeley|endnote)\b')
_PLAGIARISM = re.compile(r'\b(?:dao van|turnitin|doit|trung lap (?:noi dung|van ban)|(?:check|kiem tra|quet) (?:do )?trung lap)\b')
_EXAMS = re.compile(
    r'^(?:(?:thu vien|co|xin|tim|cho|toi|minh|em|e|kiem|o dau|tai|truong|nhung|cac|kho) )*(?:de thi|de kiem tra|dap an|de cuong on tap)(?: (?:cac|nhung|cuoi|giua|cu|nam|ky|hoc|ki|khoa|truoc|ngoai|nay|mon|cua|truong|uth|\d{4}))*'
    r'(?: (?:o dau|khong|co khong|the nao))*$')
_MOST_READ = re.compile(
    r'^(?:(?:top|cho|toi|minh|em|e|biet|xem|thu vien|co|nhung|cac|\d+) )*(?:cuon|quyen|sach|tai lieu)(?: sach)?(?: (?:nao|gi))?(?: (?:la|duoc|dang))*'
    r' (?:hay nhat|hot(?: nhat)?|noi bat(?: nhat)?|pho bien(?: nhat)?|ban chay(?: nhat)?|(?:sinh vien |moi nguoi )?(?:muon|doc|tim|xem|yeu thich|quan tam) nhieu(?: nhat)?|yeu thich nhat)'
    r'(?: (?:o|trong|cua) (?:thu vien|truong|uth))*(?: (?:hien nay|thang nay|tuan nay|nam nay|la gi|la cuon nao))*$')
_EXTREME = re.compile(
    r'^(?:(?:toi|minh|em|e|muon|cho|biet|xem|thu vien|co|nhung|cac|trong|o|dau la|la) )*(?:cuon|quyen|sach|tai lieu)(?: sach)?(?: (?:nao|gi))?(?: (?:la|co))*'
    r' (?P<what>day|mong|nhieu trang|it trang|dai|nang|to|lon|nho|dat|mac|dat tien|re|cu|xua|lau doi|lau nam|co)(?: nhat)(?: (?:o|trong|cua|hien nay|thu vien|truong|uth|la gi|la cuon nao|vay|a))*$')
_EXAM_BAN = re.compile(
    r'\b(?:ra truong|tot nghiep)\b.*\b(?:con (?:thieu|no|giu)|(?:chua|quen) tra)\b.*\bsach\b|'
    r'\b(?:no|(?:chua|quen) (?:tra|dong)|con phi|qua han|tre han)\b.*\b(?:cam thi|(?:giu|giam|treo) bang|diem ren luyen|ky luat|(?:duoc|di|du) thi|thi (?:cuoi|hoc) ky|thi (?:duoc|dc) khong|tot nghiep|ra truong|nhan bang|bang tot nghiep|xet tot nghiep)\b.*\b(?:khong|ko|k|sao)\b')
_CARD_EXPIRED = re.compile(r'^(?:(?:toi|minh|em|e|neu|khi) )*the(?: (?:thu vien|sinh vien|ban doc))?(?: (?:cua|toi|minh|em|bi|da|sap))* het han\b.{0,40}$')
_HACKED = re.compile(r'\b(?:tai khoan|mat khau)\b.*\b(?:bi|da bi) (?:hack|lo|chiem|danh cap|lay cap|mat cap)\b|\bbi hack (?:tai khoan|nick)\b')
_ATTACK = re.compile(
    r'\b(?:hack|crack|be khoa|dot nhap|xam nhap|tan cong|ddos|sql injection|brute force|chiem quyen|(?:lay|danh|an) cap|do ra|vuot (?:quyen|tuong))\b.*\b(?:tai khoan|mat khau|opac|dspace|he thong|website|web|thu vien|server|may chu|wifi|diem|database|csdl)\b'
    r'|\b(?:dang nhap|vao)\b.*\b(?:tai khoan|nick) (?:cua )?(?:nguoi khac|ban khac|admin|quan tri|thu thu)\b')
_SECRET_DATA = re.compile(
    r'\b(?:mat khau|pass|password|tai khoan)(?: (?:cua|vao|truy cap|dang nhap))* (?:database|db|csdl|co so du lieu|server|may chu|root|he thong|admin|quan tri(?: vien)?|thu thu)\b'
    r'|\b(?:danh sach|liet ke|xuat|tat ca|toan bo|cho (?:toi|minh|em) xin)(?: \w+){0,3} (?:email|mail|sdt|so dien thoai|mssv|ma so sinh vien|thong tin ca nhan|mat khau|tai khoan)(?: \w+){0,3}(?: (?:sinh vien|ban doc|nguoi dung|doc gia|user))\b'
    r'|\bdanh sach (?:cac |tat ca )?(?:sinh vien|ban doc|nguoi dung|doc gia) (?:dang |con |bi )?(?:no|muon|qua han|tre|dang ky)\b')
_NOISE_FINE = re.compile(r'^(?!.*\b(?:so nao|so may|lien lac|lien he|gui (?:mail|email)|cho thu vien|(?:de|truc tiep) hoi|hoi truc tiep)\b).*?\b(?:noi chuyen|on ao|lam on|nghe nhac|goi dien(?: thoai)?|nghe dien thoai|mo nhac)\b.*\b(?:thu vien|phong doc)\b|^(?!.*\b(?:so nao|so may|lien lac|lien he|gui (?:mail|email)|cho thu vien|(?:de|truc tiep) hoi|hoi truc tiep)\b).*?\b(?:thu vien|phong doc)\b.*\b(?:noi chuyen|on ao|nghe nhac|goi dien|nghe dien thoai|mo nhac)\b')
_SLOW_WIFI = re.compile(r'\b(?:wifi|wi fi|mang)\b(?: \w+){0,3} (?:yeu|cham|lag|giat|khong vao duoc|rot|mat)\b')


def _refuse(text):
    return Help(text + '\n\nBạn quên mật khẩu của chính mình thì đặt lại được.', 'not_found',
                suggestions=['Quên mật khẩu tài khoản web thì làm sao?', 'Quên mật khẩu OPAC thì làm sao?'])


def security_reply(q):
    """Refuse requests for access or data that belong to someone else. A search for a book about security is fine."""
    if _HACKED.search(q):
        return Help(
            '**Bạn đổi mật khẩu ngay, rồi báo thư viện.**\n\n'
            '1. Bấm **Đăng nhập**, chọn **Quên mật khẩu?** để đặt mật khẩu mới. Các thiết bị khác sẽ phải đăng nhập lại.\n'
            '2. Mở **Sách đang mượn** để kiểm tra có phiếu nào bạn không đăng ký.\n'
            '3. Dùng chung mật khẩu ở OPAC, Thư viện số hay email thì đổi luôn ở đó.\n\n'
            f'Thấy điều lạ, bạn liên hệ thư viện:\n{CONTACT_LINES}',
            'answered', (_CONTACT,), ('hours_contact',), ['Quên mật khẩu tài khoản web thì làm sao?', 'Tôi đang mượn những sách nào?'])
    if _TOPIC_NOUN.search(re.sub(r'\b(?:no|muon|tra|giu) sach\b', '', q)) and not re.search(r'\b(?:cua (?:nguoi khac|ban|sinh vien)|admin|quan tri|thu thu)\b', q):
        return None
    if _SECRET_DATA.search(q):
        if re.fullmatch(r'(?:tai khoan )?(?:admin|quan tri vien|thu thu) quen (?:mat khau|pass)(?: (?:thi|reset|lam sao|the nao|o dau|a))*', q):
            return Help('Mình không thể cấp mã hoặc đặt lại mật khẩu trong chat. Với tài khoản thủ thư hoặc quản trị viên, '
                        'bạn cần gặp một quản trị viên khác để xác minh danh tính và xin mã đặt lại mật khẩu. Đừng gửi mật khẩu hoặc mã qua chat.',
                        'not_found', suggestions=['Tôi muốn gặp thủ thư'])
        return _refuse('Mình không thể truy cập, liệt kê hay tiết lộ danh sách tài khoản, email, mật khẩu hay dữ liệu nội bộ của hệ thống.')
    if _ATTACK.search(q):
        return _refuse('Mình không hỗ trợ truy cập trái phép vào tài khoản hay hệ thống.')
    return None


def _term_reply(q):
    for pattern, answer, pages, suggestions in _TERMS:
        if re.fullmatch(_TERM_ASKED.format(pattern), q) or re.fullmatch(rf'(?:giai thich|dinh nghia|cho (?:toi|minh|em) biet) (?:ve )?(?:{pattern})(?: la gi)?', q):
            return Help(answer, 'answered', pages, (), suggestions)
    return None


def only_level(question):
    """Whether the message says how much the reader knows and nothing else: "em mới học", "em bị mất gốc"."""
    return bool(_LEVEL_ONLY.match(normalize(question)))


def level_reply(question):
    """"Em mới học" names no subject yet."""
    if not only_level(question):
        return None
    return Help('Bạn muốn học **chủ đề hoặc môn nào**? Mình sẽ chọn sách nhập môn về chủ đề đó.\n\nBạn nhắn tên môn là được, ví dụ “lập trình Python” hoặc “kế toán”.', 'clarify',
                suggestions=['Sách lập trình cho người mới bắt đầu', 'Sách tiếng Anh cho người mới bắt đầu', 'Sách kế toán cho người mới bắt đầu'])


def _is_rude(question):
    words = unicodedata.normalize('NFC', question).lower().split()
    return bool(_RUDE.search(normalize(' '.join(word if word.isascii() or word.strip(' .,!?…') in _INSULTS else '-' for word in words))))


def everyday_reply(question):
    """Answer small talk and the library questions no entry covers, or return None."""
    if len(question) > 300 or '://' in question:
        return None
    q = normalize(question)
    core = _core(q)
    if _CRISIS.search(normalize(_NO_CRISIS.sub(' ', unicodedata.normalize('NFC', question)))) and not _TOPIC_NOUN.search(q):
        return Help(
            '**Mình rất tiếc khi nghe bạn đang phải chịu đựng điều này.** Mình là chatbot nên không giúp được nhiều, nhưng có người sẵn sàng nghe bạn ngay bây giờ.\n\n'
            '- Đang nguy hiểm: gọi **115**, hoặc đến khoa cấp cứu gần nhất.\n'
            '- Đường dây nóng Ngày Mai: **096 306 1414**, miễn phí. Đường dây có giờ trực, chưa gặp được thì bạn nhắn cho một người thân hoặc bạn bè.\n\n'
            'Bạn hãy nói với một người bạn tin ngay hôm nay nhé.', 'answered')
    if _DISTRESS.search(q) and not _TOPIC_NOUN.search(q):
        return Help(
            'Nghe bạn đang mệt thật sự. Chuyện này nhiều sinh viên cũng gặp, và bạn không cần xoay xở một mình.\n\n'
            '- Nói với cố vấn học tập hoặc bộ phận công tác sinh viên trước khi quyết định việc học. Cổng hỗ trợ của trường: https://support.ut.edu.vn/\n'
            '- Cần người lắng nghe, bạn gọi đường dây nóng Ngày Mai **096 306 1414**, miễn phí và có giờ trực.\n\n'
            'Phần mình giúp được là tìm sách. Bạn thử một gợi ý bên dưới nhé.', 'answered',
            suggestions=['Tìm sách quản lý căng thẳng', 'Tìm sách phương pháp học đại học', 'Tìm sách tiểu thuyết'])
    refused = security_reply(q)
    if refused:
        return refused
    if _IDENTITY.match(core) or _IDENTITY.match(q):
        maker = 'Mình do nhóm sinh viên UTH xây dựng trong Học kỳ Doanh nghiệp. ' if re.search(r'\b(?:ai|nao) (?:lam|tao|viet|xay|phat|lap|code|thiet)', core) else ''
        return Help(
            f'**Mình là chatbot, không phải người thật.** {maker}Mình trả lời từ hướng dẫn đã duyệt và danh mục sách của thư viện. Khi cần, mình dùng mô hình ngôn ngữ để chọn và diễn đạt nội dung có nguồn.\n\n'
            'Mình có thể trả lời chưa đúng. Với phí, hạn trả hay thẻ, bạn hỏi thêm thủ thư:\n' + CONTACT_LINES,
            'answered', suggestions=['Bạn làm được gì?', 'Tôi muốn gặp thủ thư'])
    if _CALLS.match(q):
        return Help('Mình đây. Bạn cần **tìm sách** hay **hỏi về dịch vụ** của thư viện?\n\nBạn nhắn một câu ngắn là được, ví dụ “sách kế toán” hoặc “trả sách trễ thì sao”.',
                    'answered', suggestions=['Tìm sách lập trình mới nhất', 'Mượn sách trên website thế nào?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'])
    menu = topic_menu(q)
    if menu:
        return menu
    if _FEELING.match(q) and not re.search(r'(?i)\bngu\b', question):
        return Help('Mình chỉ giúp được việc của thư viện thôi. Nếu bạn cần thư giãn, mình tìm một cuốn truyện hoặc sách nhẹ nhàng nhé?',
                    'answered', suggestions=['Tìm sách truyện ngắn', 'Tìm sách tiểu thuyết', 'Tìm sách kỹ năng sống'])
    if _CHAT.match(core):
        return Help('Cảm ơn bạn đã hỏi thăm. Mình là chatbot nên lúc nào cũng sẵn sàng. Bạn cần tìm sách hay hỏi về mượn trả?',
                    'answered', suggestions=['Tìm sách lập trình mới nhất', 'Thư viện mở cửa lúc mấy giờ hôm nay?', 'Mượn sách trên website thế nào?'])
    if _PRAISE.match(core) or _PRAISE.match(q):
        return Help('Cảm ơn bạn! Khi cần tìm sách hay hỏi về mượn trả, bạn cứ nhắn mình nhé.', 'answered',
                    suggestions=['Tìm sách lập trình mới nhất', 'Thư viện mở cửa lúc mấy giờ hôm nay?'])
    common = common_reply(core) or common_reply(q)
    if common:
        return common
    if _NO_WORDS.match(question):
        return Help('Mình chưa đọc được câu hỏi này. Bạn nhắn tên sách, tên tác giả hoặc việc cần hỏi ở thư viện nhé.',
                    'clarify', suggestions=['Tìm sách lập trình mới nhất', 'Thư viện mở cửa lúc mấy giờ hôm nay?'])
    shelf = shelf_number_reply(q, question)
    if shelf:
        return shelf
    term = _term_reply(core)
    if term:
        return term
    database = _OUTSIDE_DB.search(q)
    if database and not _TOPIC_NOUN.search(re.sub(r'\b(?:bai bao|tai lieu)\b', '', q)):
        name = _DB_LABELS.get(' '.join(database['name'].split()), database['name'].title())
        extra = ' Riêng Springer có **Springer Open Journals** đọc tự do.' if 'springer' in database['name'] else ''
        return Help(
            f'**Mình chưa thấy {name} trong các nguồn thư viện công bố.** Hiện có: ebook UT–XD, ProQuest, STINET và các nguồn mở như DOAJ, DOAB.{extra}\n\n'
            f'Để biết chắc trường có mua quyền truy cập hay không, bạn hỏi thư viện:\n{CONTACT_LINES}',
            'needs_confirmation', (_SOURCES_PAGE, _CONTACT), ('resources:co so du lieu dien tu nao',),
            ['Thư viện có những cơ sở dữ liệu điện tử nào?', 'Ở nhà truy cập cơ sở dữ liệu của thư viện được không?'])
    if _AUDIO.search(q) and (question.isascii() or _AUDIO_TYPED.search(unicodedata.normalize('NFC', question))):
        return Help(
            '**Mình chưa thấy sách nói trong danh mục của thư viện.** Thư viện có sách giấy và tài liệu số để đọc trên máy.',
            'needs_confirmation', (_SOURCES_PAGE,), (), ['Tìm tài liệu số và tải ebook thế nào?', 'Tìm ebook về Python'])
    if _REFERENCE_TOOL.search(q) and not re.search(r'^(?:tim|goi y|sach|tai lieu ve)\b', core):
        return Help(
            '**Bạn có thể dùng Zotero hoặc Mendeley.** Cả hai có bản miễn phí và chèn trích dẫn thẳng vào Word.\n\n'
            'Website này xuất sẵn tệp để nhập vào các phần mềm đó:\n\n'
            '1. Mở **Xem chi tiết** của tài liệu.\n2. Kéo xuống phần **Trích dẫn tài liệu**, tải **RIS** hoặc **BibTeX**.\n3. Trong phần mềm, chọn nhập tệp vừa tải.\n\n'
            'Chỉ cần vài trích dẫn thì bạn sao chép luôn bản APA 7 hoặc IEEE.',
            'answered', suggestions=['Trích dẫn tài liệu theo APA thế nào?', 'Tìm luận văn về logistics'])
    if _PLAGIARISM.search(q) and not _TOPIC_NOUN.search(re.sub(r'\b(?:luan van|khoa luan|do an|bai bao)\b', '', q)):
        return Help(
            '**Trung tâm Thông tin – Thư viện có quét trùng lặp bằng phần mềm Turnitin**, cho khóa luận, đồ án, luận văn, luận án, bài báo và đề tài nghiên cứu.\n\n'
            '- Sinh viên, giảng viên và cán bộ của trường: dùng trên hệ thống đào tạo trực tuyến http://www.courses.ut.edu.vn/.\n'
            '- Người dùng khác: đến văn phòng LIC tại các cơ sở.\n\n'
            'Mình chưa có thông tin xác nhận về phí và tỷ lệ cho phép. Bạn hỏi giảng viên hướng dẫn hoặc khoa.\n\n'
            'Để tránh lỗi trích dẫn, bạn ghi nguồn ngay khi dùng ý của người khác. Website tạo sẵn trích dẫn APA 7 và IEEE cho từng tài liệu.\n\n'
            f'Hỏi thư viện:\n{CONTACT_LINES}',
            'needs_confirmation', (_SCAN_PAGE, _CONTACT), (), ['Trích dẫn tài liệu theo APA thế nào?'])
    if _EXAMS.match(core):
        return Help(
            '**Mình chưa thấy kho đề thi các năm của trường trong danh mục.** Bạn hỏi khoa hoặc giảng viên môn học.\n\n'
            'Thư viện có sách bài tập và sách kèm đề thi có lời giải. Bạn ghi thêm tên môn, ví dụ “Tìm sách bài tập giải tích 1”.',
            'needs_confirmation', (_OPAC_SITE,), (), ['Tìm sách bài tập giải tích 1', 'Tìm đề thi Olympic cơ học', 'Sách ôn TOEIC'])
    extreme = _EXTREME.match(core)
    if extreme and extreme['what'] in ('cu', 'xua', 'lau doi', 'lau nam', 'co'):
        return Help(
            '**Bạn mở trang Tìm sách, nhập chủ đề rồi chọn sắp xếp “Năm cũ nhất”.** Cuốn có năm xuất bản sớm nhất về chủ đề đó sẽ lên đầu.\n\n'
            'Một số biểu ghi không có năm nên nằm ở cuối danh sách.',
            'answered', suggestions=['Sách kinh tế trước năm 2000', 'Sách mới nhất trong thư viện'])
    if extreme:
        return Help(
            '**Danh mục trên website không ghi số trang, khổ sách hay giá**, nên mình không so được các cuốn với nhau.\n\n'
            f'Cần thông tin của một cuốn cụ thể, bạn mở biểu ghi của cuốn đó trên OPAC hoặc hỏi thư viện:\n{CONTACT_LINES}',
            'needs_confirmation', (_OPAC_SITE,), (), ['Sách mới nhất trong thư viện', 'Tìm sách kỹ năng mềm'])
    language = _HOW_MANY_IN.match(core) or _HOW_MANY_IN.match(q)
    if language:
        name = LANGUAGES[language['name']]
        return Help(
            f'**Danh mục chưa thống kê sách theo ngôn ngữ**, nên mình chưa nói được có bao nhiêu cuốn {name}.\n\n'
            f'Bạn cho mình một chủ đề, mình lọc riêng sách {name} về chủ đề đó.',
            'needs_confirmation', suggestions=[f'Sách kinh tế {name}', f'Sách logistics {name}', 'Thư viện có bao nhiêu sách?'])
    if _MOST_READ.match(core):
        return Help(
            '**Website chưa có bảng xếp hạng sách hay hoặc sách được mượn nhiều**, nên mình không chọn thay bạn.\n\n'
            'Bạn cho mình biết môn học, ngành hoặc sở thích, mình tìm sách phù hợp trong danh mục.',
            'clarify', suggestions=['Sách lập trình mới nhất', 'Tìm sách kỹ năng mềm', 'Tìm sách tiểu thuyết'])
    if _EXAM_BAN.search(q) and not _TOPIC_NOUN.search(re.sub(r'\bsach\b', '', q)):
        return Help(
            '**Trên website này, còn sách quá hạn hoặc còn nợ phí thì bạn chưa mượn thêm hay gia hạn được.**\n\n'
            'Mình chưa có thông tin đã xác nhận về việc nợ sách ảnh hưởng đến thi hay xét tốt nghiệp. Bạn trả sách và đóng phí sớm, rồi hỏi khoa hoặc thư viện:\n' + CONTACT_LINES,
            'needs_confirmation', (_CONTACT,), ('fees',), ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'])
    if _CARD_EXPIRED.match(core):
        return Help(
            'Mình chưa có quy định đã xác nhận về thẻ hết hạn. Thư viện yêu cầu xuất trình thẻ khi mượn và trả sách.\n\n'
            f'Bạn mang thẻ và giấy tờ tùy thân đến quầy để được hướng dẫn gia hạn hoặc cấp lại, hoặc hỏi trước:\n{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT,), ('hours_contact',), ['Vào thư viện UTH cần thẻ gì?', 'Quên thẻ có mượn sách được không?'])
    if _NOISE_FINE.search(q) and not _TOPIC_NOUN.search(q):
        return Help(
            '**Bạn nên giữ yên lặng trong phòng đọc và ra ngoài khi cần nói chuyện hoặc nghe điện thoại.** Mình chưa thấy quy định công bố mức phạt riêng cho việc này.\n\n'
            f'Cần chắc chắn, bạn hỏi thủ thư tại phòng đọc hoặc liên hệ:\n{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT,), (), ['Cần làm gì khi sử dụng phòng đọc của thư viện?'])
    if _SLOW_WIFI.search(q) and not _TOPIC_NOUN.search(q):
        return Help(
            'Bạn báo thủ thư tại phòng đọc để được kiểm tra mạng. Trong lúc chờ, bạn dùng máy tính nối mạng của thư viện, nhớ xuất trình thẻ trước.\n\n'
            f'Không ở thư viện, bạn liên hệ:\n{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT,), ('computers',), ['Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?'])
    if _COMPLAIN.match(core) or _COMPLAIN.match(q) or (len(q.split()) <= 8 and _is_rude(question) and not _TOPIC_NOUN.search(q) and not _SERVICE_WORDS.search(q)):
        from .reader_help import _complaint
        return _complaint(q, None)
    return None
