"""Everyday wording that the topic routes miss.

`restate` turns a colloquial or English question into the plain question this website already answers, so the
reviewed answer is reused instead of written twice. `everyday_reply` holds the few answers that have no entry of
their own: who the assistant is, what a library word means, which databases are not listed, and what it refuses.
"""
import re
import unicodedata

from .asked_subject import names_books, plain_request, wanted_file
from .common_questions import common_reply
from .knowledge import today
from .rag_service import normalize
from .reader_help import CONTACT_LINES, Help
from .retrieval import _STILL_OPEN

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
_SHORT_NO = re.compile(r'\s+(?:k|ko|kh|hok|hem|hông|hong|hk)\s*(?=(?:\s(?:ạ|a|ad|nhỉ|vậy|nha|nhé))?[?.!]*\s*$)', re.IGNORECASE)
_ASKS_YES_NO = re.compile(r'^(?:(?:thu vien|truong|ben|ban|ad|shop|o day|the|vay|minh|toi|em) )*(?:co|con)\b|\b(?:duoc|dc|con|co) (?:k|ko|kh|hok|hem|hong|hk)(?: (?:a|ad|nhi|vay|nha|nhe))?$')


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
    'mún': 'muốn', 'mun': 'muốn', 'mượm': 'mượn', 'lm': 'làm', 'lèm': 'làm', 'bik': 'biết', 'bít': 'biết', 'biêt': 'biết', 'hok': 'không', 'hông': 'không', 'hem': 'không', 'khum': 'không',
    'khom': 'không', 'đc': 'được', 'dc': 'được', 'đx': 'được', 'lun': 'luôn', 'mik': 'mình', 'mìk': 'mình', 'wa': 'quá', 'wá': 'quá', 'cx': 'cũng', 'cũg': 'cũng',
    'trc': 'trước', 'ntn': 'như thế nào', 'bjo': 'bây giờ', 'bjờ': 'bây giờ', 'nhìu': 'nhiều', 'nhiu': 'nhiêu', 'hum': 'hôm', 'hnay': 'hôm nay', 'hqua': 'hôm qua', 'ngmai': 'ngày mai',
    'jz': 'gì', 'ji': 'gì', 'jì': 'gì', 'zậy': 'vậy', 'zay': 'vậy', 'dzậy': 'vậy', 'dzay': 'vậy', 'vại': 'vậy', 'zị': 'vậy', 'thík': 'thích', 'thik': 'thích', 'chx': 'chưa', 'ròi': 'rồi', 'rùi': 'rồi',
    'gòi': 'rồi', 'qá': 'quá', 'sák': 'sách', 'sak': 'sách', 'mìh': 'mình', 'nhèo': 'nhiều',
}
_CHAT_AFTER = tuple((re.compile(rf'(?:{before})$'), re.compile(rf'(?:{word})$'), plain) for word, before, plain in (
    ('mk', 'quen|doi|mat|nhap|lay lai|reset|cap|sai', 'mật khẩu'), ('mk', '.*', 'mình'),
    ('bn', 'phat|het|mat|gia|phi|tien|la|duoc|muon|da|cuon|lau|tre|ngay|ton|dong|khoang|cao', 'bao nhiêu'), ('bn', '.*', 'bạn'),
    ('r', 'mat|het|tre|han|tra|muon|dong|xong|the|thi|hu|quen|di|sach|bi|nay|dk|ky|khau', 'rồi'),
    ('j', 'la|co|lam|cai|sach|can|hoc|mon|doc|muon|de|nhu|ve|thieu|nhung|bi|ten', 'gì'),
    ('h', 'may|bay|sao|nao', 'giờ'), ('s', 'lam|tai|vi|thi|bi', 'sao'), ('vs', '.*', 'với'),
    ('e', '|cho|cua|giup|voi|ma|la|thi|de|neu|cuu|nay|day|chi|bao|roi|qua', 'em'),
    ('k|ko|kh', '|cung|van|minh|em|toi|sao|ma|la|bi|thi|chac|gio|web|may|nay|chua|bao gio', 'không'),
))
_CHAT_END = re.compile(r'(?:gi|sao|nao|gio|h|khong|ko|k|hok|hong|dau|the|roi|r|nhieu|nhiu|lau|may|ta|day|ha|j|bn|duoc|dc|chua)$')
_BOOK_WORD = re.compile(r'\b(?:sach|tai lieu|ngon ngu|lap trinh|giao trinh|cuon|quyen|bien doi|phep)\b')


def plain_chat(question):
    """"tv co sach logistic k z" is "thư viện có sách logistic không". Real words keep their meaning."""
    typed = question.split()
    if len(typed) > 40 or re.search(r'["“”«»]', question):
        return question
    words, book = [], bool(_BOOK_WORD.search(normalize(question)))
    last = len(typed) - 1
    for index, word in enumerate(typed):
        bare = unicodedata.normalize('NFC', word).lower().strip('.,;:!?…()')
        before = normalize(words[-1]).split()[-1:] if words else []
        before = before[0] if before else ''
        plain = _CHAT_WORDS.get(bare) if len(typed) > 1 else None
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


# "Ad ơi cho em hỏi …, em cảm ơn ạ": the courtesy around a request is not part of the subject.
_ME = r'(?:em|e|mình|minh|mk|tôi|toi|tui|tớ|con|cháu)'
_GREETING = re.compile(
    rf'^\s*(?:(?:dạ|da|{_ME})\s+)*(?:(?:(?:xin\s+)?(?:chào|chao)|hello|alo|hey)(?:\s+(?:ad|admin|ạ|a|thư viện|thu vien|uth|bot|bạn|ban|anh|chị|chi|thầy|cô|mọi người|cả nhà))*(?=\s*[,.!:;\n]|\s+(?:cho|{_ME})\b)'
    r'|(?:hi\s+)?(?:ad|admin|thư viện|thu vien|bot|bạn|ban|anh|chị|anh chị|mọi người)\s+(?:ơi|oi)(?:\s+(?:ạ|a))?|hi(?=\s*[,.!]|\s+(?:ad|bot)\b)(?:\s+(?:ad|bot))?|dạ(?=\s)'
    rf'|(?:{_ME}\s+)?(?:(?:ok|oke|vâng|dạ|rồi|xin)\s*,?\s+)*(?:cảm ơn|cám ơn|cam on|thanks?|tks)(?:\s+(?:ạ|a|ad|admin|bot|nhiều|nhieu|nha|nhé|bạn|ban|thư viện|anh|chị))*(?:(?=\s*[,.!;\n])|\s+(?:nhưng|nhung)(?:\s+(?:mà|ma))?(?=\s)))\s*[,.!:;]*\s*', re.IGNORECASE)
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
_WRITTEN = re.compile(r'\b(?P<noun>sách|sach|giáo trình|giao trinh|tài liệu|tai lieu|cuốn|quyển)\s+(?:nào\s+)?do\s+(?:(?:tác giả|tac gia|thầy|thay|cô)\s+)?(?P<name>[^\W\d_]+(?:\s+[^\W\d_]+){1,5}?)\s+(?:viết|viet|biên soạn|bien soan|sáng tác|chủ biên|chu bien)(?:\s+(?:không|khong|ạ))*\s*[?.!]*$', re.IGNORECASE)
# Somebody else has the book: the reader asks how to wait for it, not who has it.
_WAITS_FOR = re.compile(
    r'^\s*(?:(?:sách|cuốn này|cuốn đó|nếu)\s+)*(?:người khác|bạn khác|có người|ai đó)\s+(?:(?:đang|đã)\s+)?mượn\s+(?:(?:cuốn|quyển|sách|này|đó|em|mình|tôi|cần|rồi|mất|hết)\s+)*(?:thì\s+)?(?:(?:em|mình|tôi|có|phải)\s+)*'
    r'(?:chờ|đợi|đặt|giữ|xếp hàng|làm sao|sao)(?:\s+(?:trước|chỗ|giữ|hàng|đến lượt|được|đc|không|ko|k|ạ))*\s*[?.!]*$', re.IGNORECASE)
# "Kinh tế vi mô của Mankiw": without accents "mô của" reads as "mở cửa".
_SCALE_OF = re.compile(r'\b(?P<word>mô|(?<=vi )mo|(?<=quy )mo)\s+(?:của|cua)\s+(?P<next>\w)')
_FEE_THIS_YEAR = re.compile(r'(?<=\w)\s+(?:trong\s+)?n[ăa]m\s+(?:nay|này|20\d\d)\b(?=.*(?:bao nhiêu|bao nhieu|thế nào|the nao|sao|mấy|may)|\W*$)', re.IGNORECASE)
# The rules in force answer "quy định mượn sách năm 2026".
_RULE_THIS_YEAR = re.compile(
    r'^(?P<rest>(?=.*\b(?:quy định|quy dinh|nội quy|noi quy|thủ tục|thu tuc|cách|cach|hướng dẫn|huong dan|điều kiện|dieu kien)\b)(?=.*\b(?:mượn|muon|trả|tra|gia hạn|gia han|thẻ|the|thư viện|thu vien)\b)'
    r'(?!.*\b(?:về luật|luận văn|luan van)\b).{6,80}?)\s+(?:(?:trong|của|cua)\s+)?(?:năm học|nam hoc|năm|nam)\s+(?:20\d\d(?:\s*-\s*20\d\d)?|nay|này)\s*[?.!]*$', re.IGNORECASE)


def tidy(question):
    """"Giờ mở cửaaaa" is "giờ mở cửa"."""
    if '://' in question:
        return question
    question = without_courtesy(plain_chat(_REPEATED.sub(r'\1', question)))
    # "Thôi, tìm sách X": the first word drops the last request, the rest is the new one.
    changed = _CHANGED_MIND.match(question)
    if changed and len(changed['rest'].split()) >= 2:
        question = changed['rest']
    rule = _RULE_THIS_YEAR.match(question)
    question = rule['rest'] if rule else question
    if re.match(r'(?i)(?:mức |tiền )?(?:phí|phạt|tiền phạt)\b', question):
        question = _FEE_THIS_YEAR.sub('', question)
    if _WAITS_FOR.match(question):
        return 'Sách hết bản thì làm sao?'
    # "Có bản sách nào của X không" is no question about a damaged book.
    question = re.sub(r'(?i)\bcó bản (?=(?:sách|giáo trình|tài liệu)\b)', 'có ', question)
    left, written = _STILL_THERE.match(question), _WRITTEN.search(question)
    if left:
        question = f"{left['what']} còn không"
    elif written and len(question.split()) <= 14:
        question = f"Tìm {written['noun'].lower()} của tác giả {written['name']}"
    question = _BORROW_FOR.sub(r'\1', _WHOSE.sub('', question, count=1), count=1)
    file = wanted_file(question)
    plain = f'Tìm tài liệu số về {file}' if file else plain_request(question)
    question = plain if plain and not names_books(question) else question
    question = _SCALE_OF.sub(lambda m: f"{m['word']} {'tác giả ' if m['next'].isupper() else ''}{m['next']}", question)
    return _SHORT_NO.sub(' không', question) if len(question.split()) <= 10 and _ASKS_YES_NO.search(normalize(question)) else question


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
    rf'^(?P<when>(?:{_TIME}|{_FILLER})(?: (?:{_TIME}|{_FILLER}))*?)'
    rf' (?:(?:co|con|van|da|se|duoc|dang) )*(?:mo(?: cua)?|lam(?: viec)?|hoat dong|phuc vu|truc|nghi(?: lam| le)?|dong(?: cua)?|'
    rf'(?:ai|nguoi|thu thu|nhan vien)(?: (?:o (?:do|day|thu vien)|truc|lam))?|(?:toi|den|vao|ghe|qua|len)(?: (?:thu vien|do|doc|hoc))? (?:duoc|dc|dk))'
    rf'(?: (?:duoc|dc))?(?: gi)? {_NO}$')
_UNTIL = re.compile(rf'^(?:thu vien )?(?P<when>{_TIME}(?: {_TIME})?)(?: (?:thu vien|thi))* (?:den|toi|tu) (?:may gio|luc nao|khi nao)$')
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
    when = ' '.join(word for word, folded in words)
    when = re.sub(r'(?i)\b(?:thư viện|thu vien)(?: uth)?\b', ' ', when)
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
_HOW = r'(?:sao|the nao|nhu the nao|nhu nao|kieu gi|lam sao|ra sao|(?:thi )?(?:phai |can )?lam (?:gi|sao|the nao)|o dau|cho nao)'
_FULL_TEXT = 'Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'
_BORROW_WEB = 'Mượn sách trên website thế nào?'
_EN_BOOK = r'(?:books?|textbooks?|documents?|materials?|ebooks?)'
_SAME_AS = tuple((re.compile(rf'^(?:{pattern})$'), plain) for pattern, plain in (
    # Who is asking does not change how to borrow. Former students and visitors follow another rule.
    (rf'(?:{_WHO} (?:dang )?la )?(?:tan )?(?:sinh vien|sv|giang vien|hoc vien|can bo|nhan vien)(?! (?:cu\b|truong khac|cua truong khac))(?: (?!muon\b|can\b|khong\b|duoc\b|bao\b|may\b)\w+){{0,8}}(?: (?:thi|{_WHO}))* (?:(?:muon|can|dinh) )?(?:muon|dang ky muon) (?:sach|tai lieu)(?: (?:thi|{_HOW}))*', _BORROW_WEB),
    (rf'{_WHO} (?:muon|dang ky|dang ky muon) (?:duoc|dc) (?:chua|khong|ko|k)|{_WHO} (?:co )?(?:duoc|the) (?:muon|dang ky muon)(?: (?:chua|khong|ko|k))', _BORROW_WEB),
    (rf'(?:(?:{_WHO}|cho|xin|can|muon|tim|co|goi y|gioi thieu|vai|may|mot|cuon|quyen|nhung|doc) )*(?:sach|tai lieu) (?:nao |gi )?(?:hay|dang doc|nen doc|noi bat|pho bien|ban chay)(?: (?:khong|ko|k|de doc|doc|a|ho|giup|cho|{_WHO}))*', 'Gợi ý sách hay'),
    (rf'(?:(?:{_WHO}|co|cho|xin|xem|tim|can|thu vien|chu de) )*(?:(?:sach|tai lieu|giao trinh) (?:tham khao|hoc tap)|chu de|de tai)(?: (?:nao|gi|khong|ko|k|a|nao khong))*', 'Gợi ý sách hay'),
    (rf'(?:{_WHO} )?(?:(?:muon|can|thich|dinh) )?(?:hoc|ngoi hoc|tu hoc|on bai|on thi|ngoi doc|doc sach|lam bai) (?:o|tai|trong) (?:thu vien|truong|phong doc)(?: (?:duoc|co duoc))?(?: (?:khong|ko|k))?', 'Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không?'),
    (r'(?:doc|ngoi doc|xem)(?: (?:sach|tai lieu|bao))? (?:o dau|cho nao|tai dau)', 'Thư viện UTH ở đâu?'),
    (rf'(?:{_WHO} )?(?:(?:thu vien|web|website|danh muc|he thong|tren web|truong) )*(?:(?:sach|cuon|tai lieu)(?: (?:sach|ma|{_WHO}|can|muon|tim))* )?(?:khong|ko|k|chua) (?:co|thay|tim thay|tim duoc|tim ra)(?: (?:sach|cuon|tai lieu))?(?: (?:ma|{_WHO}|can|muon|tim|do|nay))*(?: (?:tren|trong|o) (?:web|website|danh muc|thu vien|opac|he thong|day))?(?: (?:thi )?{_HOW})', 'Không tìm thấy sách cần thì làm sao?'),
    (rf'(?:thu vien|web|website|danh muc) (?:khong|ko|k|chua) co (?:cuon|sach|quyen|tai lieu)(?: sach)?(?: (?:ma|{_WHO}|can|muon|tim|can tim))+', 'Không tìm thấy sách cần thì làm sao?'),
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
    (r'(?:(?:em|minh|toi) )?(?:bi )?(?:quen|mat|khong nho) (?:mat khau|pass|password|pass word|mat khau pass)(?: (?:tai khoan|dang nhap|web|website|acc|cua (?:em|minh|toi)))*(?: roi)?(?: (?:thi )?(?:sao|lam sao|lam the nao|the nao|phai lam sao|lam gi))?', 'Quên mật khẩu tài khoản web thì làm sao?'),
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
    (r'(?:what (?:are|is) )?(?:the |your |uth )*(?:library )?(?:opening|working|service|business) (?:hours|time|times)(?: (?:of|for) the library)?',
     'Thư viện mở cửa lúc mấy giờ?'),
    (r'(?:what (?:are|is) )?(?:the |your |uth )*(?:library )?(?:opening|working|service|business) (?:hours|time|times)(?: (?:of|for) the library)? today',
     'Thư viện mở cửa lúc mấy giờ hôm nay?'),
    (r'(?:what time|when) (?:do|does|is) (?:you|it|(?:the )?(?:uth )?library) (?:open|close|closed)(?: today)?|(?:is|are) (?:you|the library) open(?: today| now)?',
     'Thư viện mở cửa lúc mấy giờ hôm nay?'),
    (r'(?:is|are) (?:you|the library) open (?:on )?(?:the )?(?:weekends?|saturdays?)', 'Thứ Bảy thư viện mở cửa mấy giờ?'),
    (r'(?:is|are) (?:you|the library) open (?:on )?sundays?', 'Chủ nhật thư viện có mở cửa không?'),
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
    (r'(?:thu vien |truong |uth |thu vien uth )*co (?:tat ca |tong cong )?(?:may|bao nhieu|nhung) co so(?: thu vien| nao)?(?: het| tat ca)?', 'Thư viện UTH ở đâu?'),
    # Borrowing
    (rf'(?:(?:la )?(?:tan )?sinh vien(?: (?:nam (?:nhat|hai|ba|tu|cuoi|\d)|moi|k\d+))? |{_WHO} )*(?:muon )?muon (?:sach|tai lieu) (?:ntn|nhu nao|kieu gi|{_HOW})', _BORROW_WEB),
    (rf'(?:{_WHO} )?(?:chua )?(?:muon sach|di thu vien) (?:bao gio|lan nao)(?: ca)?(?: (?:thi )?{_HOW})?|lan dau (?:{_WHO} )?(?:di )?muon sach(?: (?:thi )?{_HOW})?', _BORROW_WEB),
    # Digital documents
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
_VISIT = re.compile(rf'^(?:(?:the|vay|{_WHO}|thi) )*(?P<when>{"|".join(sorted(_WHEN, key=len, reverse=True))}) (?:{_WHO} )?(?:toi|den|qua|ghe|len|ra)(?: (?:thu vien|quay|do))? (?:lay|nhan|tra|muon)(?: (?:sach|cuon do|no))?(?: (?:co )?(?:duoc|dc|kip))? (?:khong|ko|k|chua)$')


_NEW_BOOKS = re.compile(rf'^(?:(?:{_WHO}|co|bao nhieu|cho|xem|can|tim|thu vien|dao nay|gan day|dot nay|thang nay|nhung|cac|cuon|quyen) )*(?:sach|tai lieu) (?:nao |gi )?(?:moi(?: (?:nhat|ve|nhap|nhap ve|cap nhat|bo sung|xuat ban|ra))*)(?: (?:khong|ko|k|nao|gi|chua|a|gan day|thang nay))*$')


def restate(question):
    """Return the plain question this one means, or None."""
    if len(question) > 160 or '\n' in question.strip() or '://' in question or question.count('?') > 1 or re.search(r'["“”«»]', question):
        return None
    q = normalize(question)
    core = _core(q)
    if _WHO_ARE_YOU.match(core) or _WHO_ARE_YOU.match(q):
        return 'Bạn là ai?' if q != 'ban la ai' else None
    for text in dict.fromkeys((core, q)):
        plain = next((plain for pattern, plain in _SAME_AS if pattern.match(text)), None)
        if plain:
            return plain if normalize(plain) != q else None
        book = _EN_ASK_BOOK.match(text) or _EN_TOPIC_BOOKS.match(text)
        if book and not _VIETNAMESE_WORD.search(text) and question.isascii():
            return f'Tìm sách {book["topic"]}'
    if _NEW_BOOKS.match(core):
        return f'Sách xuất bản năm {today().year}'
    until = _UNTIL.match(core)
    if until:
        # Reuse the typed words: the folded ones have lost their accents.
        when = _pairs(question)[len(q.split()) - len(core.split()):][:len(until['when'].split())]
        return f'{" ".join(word for word, _ in when)} thư viện mở cửa mấy giờ?'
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
    match = _INTRO.match(question)
    if not match:
        return None
    who, rest = normalize(match['who']), match['rest'].strip()
    if len(rest.split()) < 3 or _ROLE.search(who) or (re.search(r'\b(?:nganh|khoa|chuyen nganh|hoc)\b', who) and _ADVICE.search(normalize(rest))):
        return None
    return rest[0].upper() + rest[1:]


# --- Short answers without an entry of their own. ---
_IDENTITY = re.compile(
    r'^(?:(?:the|vay|ma|thuc ra|that ra) )*(?:ban|bot|chatbot|tro ly|may|day|minh)(?: (?:nay|dang|co|thuc su|co phai|phai))* (?:la )?'
    r'(?:nguoi hay (?:la )?(?:may|bot|robot|ai|chatbot)|(?:bot|may|robot|ai|chatbot) hay (?:la )?nguoi(?: that)?|nguoi that(?: (?:khong|a))?|(?:chatbot|bot|robot|ai|may)(?: (?:khong|ko|a|phai khong))|'
    r'(?:chay |dung |xai |su dung )(?:bang )?(?:ai|mo hinh|model|chatgpt|gpt|gemini|cong nghe)(?: (?:gi|nao|nay|nao vay))?(?: (?:khong|a))?|chatgpt(?: (?:khong|a|ha))?|'
    r'(?:do )?ai (?:lam ra|tao ra|viet|xay dung|phat trien|lap trinh)(?: ra)?(?: ban)?)(?: (?:vay|the|a))*$'
    r'|^ai (?:lam ra|tao ra|viet|xay dung|phat trien|lap trinh)(?: ra)? (?:ban|chatbot|bot|tro ly|website|web|trang)(?: (?:nay|web))*(?: (?:vay|the|a))*$')
_WHO_ARE_YOU = re.compile(r'^(?:(?:(?:xin )?chao|hello|hi|alo) )?(?:ban|bot|chatbot|tro ly)(?: nay)?(?: (?:la ai|ten (?:la )?gi|la gi))(?: (?:vay|the|a|do))*$')
_CHAT = re.compile(
    r'^(?:ban|bot)(?: (?:co|da|dang|an|bao nhieu|may))* (?:khoe|an (?:com|sang|trua|toi)|may tuoi|bao nhieu tuoi|tuoi|nguoi yeu|ny|met|buon|vui|ngu|lam gi|ranh)(?: (?:khong|chua|vay|the|do|day|a|roi))*$')
_COMPLAIN = re.compile(
    r'^(?:(?:ban|bot|chatbot|tro ly|may|noi|tra loi|gi ma|sao|sao ma|chan|do|qua) )*(?:tra loi |noi )?(?:do|ngu|te|kem|chan|vo dung|vo ich|ngoc|dot|rac|loi|nhu (?:cho|cc|shit))(?: (?:qua|the|vay|that|ghe|vai|kinh|thiet|ngay|te|khung khiep|toi te))+$')
_RUDE = re.compile(r'\b(?:dcm|dkm|dcmm|dmm|vcl|vkl|vl|clgt|cmm|cmnr|dit me|du ma|deo|oc cho|cho chet|ngu (?:vai|vay|nhu|the|qua|vl|si|ngoc)|(?:do|te|ngu) (?:ec|om|vai|te|hai))\b')
_PRAISE = re.compile(
    r'^(?:(?:ban|bot|chatbot|ad|tro ly|qua|rat|that|that la|tra loi|noi|web|website|nay) )*(?:gioi|hay|tuyet(?: voi)?|xin|xin xo|dinh|tot|nhanh|tien|tien loi|de thuong|thong minh|ok|oke|okie|huu ich|chuan|dung y|good|great|nice)'
    r'(?: (?:qua|the|ghe|that|lam|day|di|luon|nhat|vay|nha|a|ban|bot|ad|roi))*(?: (?:cam on|thank|thanks|thank you|tks)(?: (?:ban|ad|bot|nhieu|nha|nhe|a|you|thu vien|chatbot|rat|so much|very much))*)?$')
_NO_WORDS = re.compile(r'^[^\w\s]*(?=.*[{}$^<>|\\*=])(?:[\W\d_])+$')
_CRISIS = re.compile(r'\b(?:tu tu|tu sat|muon chet|khong muon song|chan song|ket lieu|tu lam (?:dau|hai)|cat tay)\b')
_DISTRESS = re.compile(
    r'\b(?:stress|cang thang|tram cam|kiet suc|ap luc|met moi|be tac|tuyet vong|co don|khoc)\b.*\b(?:qua|lam|khong biet|bo hoc|muon|roi)\b|\b(?:muon|dinh|chac) (?:\w+ )?bo hoc\b|^(?:(?:toi|minh|em) )?(?:stress|buon|met|chan|nan) qua$')
_SERVICE_WORDS = re.compile(r'\b(?:muon|tra|gia han|phi|phat|no|the|mo cua|gio|dang ky|dang nhap|mat khau|tai khoan|phong|wifi|may in|co so)\b')
_TOPIC_NOUN = re.compile(r'\b(?:(?<!danh )sach|tai lieu|giao trinh|luan van|luan an|khoa luan|do an|bai bao|cuon|quyen|mon|de tai|nghien cuu)\b')

_LIBRARY_SITE = ('Thư viện số UTH', 'https://thuvienso.ut.edu.vn/home')
_OPAC_SITE = ('Mở OPAC thư viện', 'https://opacthuvien.ut.edu.vn/opac/')
_SOURCES_PAGE = ('LIC UTH — Tài nguyên thư viện', 'https://lic.ut.edu.vn/')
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
    r'\b(?P<name>ieee ?xplore|ieee explore|science ?direct|scopus|springer ?link|springer|web of science|wiley|jstor|elsevier|emerald|taylor (?:and |& )?francis|ebsco(?:host)?|acm digital library|sage journals)\b')
_DB_LABELS = {'ieee xplore': 'IEEE Xplore', 'ieee explore': 'IEEE Xplore', 'ieeexplore': 'IEEE Xplore', 'science direct': 'ScienceDirect', 'sciencedirect': 'ScienceDirect',
              'springer link': 'SpringerLink', 'springerlink': 'SpringerLink', 'web of science': 'Web of Science', 'jstor': 'JSTOR', 'acm digital library': 'ACM Digital Library',
              'ebscohost': 'EBSCO', 'ebsco': 'EBSCO', 'sage journals': 'SAGE Journals'}
_AUDIO = re.compile(r'\b(?:sach noi|audio ?books?|sach am thanh|sach nghe)(?= (?:khong|ko|k|nao|o dau|tieng|online|mp3|cho|de|tren|co)\b|$)')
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
_EXAM_BAN = re.compile(r'\b(?:no|chua (?:tra|dong)|con phi)\b.*\b(?:cam thi|(?:duoc|di|du) thi|thi (?:cuoi|hoc) ky|thi (?:duoc|dc) khong|tot nghiep|ra truong|nhan bang|bang tot nghiep|xet tot nghiep)\b.*\b(?:khong|ko|k|sao)\b')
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
        return _refuse('Mình không thể truy cập, liệt kê hay tiết lộ danh sách tài khoản, email, mật khẩu hay dữ liệu nội bộ của hệ thống.')
    if _ATTACK.search(q):
        return _refuse('Mình không hỗ trợ truy cập trái phép vào tài khoản hay hệ thống.')
    return None


def _term_reply(q):
    for pattern, answer, pages, suggestions in _TERMS:
        if re.fullmatch(_TERM_ASKED.format(pattern), q) or re.fullmatch(rf'(?:giai thich|dinh nghia|cho (?:toi|minh|em) biet) (?:ve )?(?:{pattern})(?: la gi)?', q):
            return Help(answer, 'answered', pages, (), suggestions)
    return None


def everyday_reply(question):
    """Answer small talk and the library questions no entry covers, or return None."""
    if len(question) > 300 or '://' in question:
        return None
    q = normalize(question)
    core = _core(q)
    if _CRISIS.search(q) and not _TOPIC_NOUN.search(q):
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
        maker = 'Mình do nhóm sinh viên UTH xây dựng trong Học kỳ Doanh nghiệp. ' if re.search(r'\bai (?:lam|tao|viet|xay|phat|lap)', core) else ''
        return Help(
            f'**Mình là chatbot, không phải người thật.** {maker}Mình trả lời từ hướng dẫn đã duyệt và danh mục sách của thư viện. Khi cần, mình dùng mô hình ngôn ngữ để chọn và diễn đạt nội dung có nguồn.\n\n'
            'Mình có thể trả lời chưa đúng. Với phí, hạn trả hay thẻ, bạn hỏi thêm thủ thư:\n' + CONTACT_LINES,
            'answered', suggestions=['Bạn làm được gì?', 'Tôi muốn gặp thủ thư'])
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
            'Mình chưa có thông tin đã xác nhận về nơi kiểm tra đạo văn ở UTH. Bạn hỏi giảng viên hướng dẫn hoặc khoa, vì khoa quyết định phần mềm và tỷ lệ cho phép.\n\n'
            'Để tránh lỗi trích dẫn, bạn ghi nguồn ngay khi dùng ý của người khác. Website tạo sẵn trích dẫn APA 7 và IEEE cho từng tài liệu.\n\n'
            f'Hỏi thư viện:\n{CONTACT_LINES}',
            'needs_confirmation', (_CONTACT,), (), ['Trích dẫn tài liệu theo APA thế nào?'])
    if _EXAMS.match(core):
        return Help(
            '**Mình chưa thấy kho đề thi các năm của trường trong danh mục.** Bạn hỏi khoa hoặc giảng viên môn học.\n\n'
            'Thư viện có sách bài tập và sách kèm đề thi có lời giải. Bạn ghi thêm tên môn, ví dụ “Tìm sách bài tập giải tích 1”.',
            'needs_confirmation', (_OPAC_SITE,), (), ['Tìm sách bài tập giải tích 1', 'Tìm đề thi Olympic cơ học', 'Sách ôn TOEIC'])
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
    if _COMPLAIN.match(core) or _COMPLAIN.match(q) or (len(q.split()) <= 8 and _RUDE.search(q) and not _TOPIC_NOUN.search(q) and not _SERVICE_WORDS.search(q)):
        from .reader_help import _complaint
        return _complaint(q, None)
    return None
