"""How students word a book request: course names, short forms, two subjects at once, a question about hours in the same message.

Everything here only reads the question. The catalogue search stays in `catalog` and `topic_request`.
"""
import re
import unicodedata

from .catalog import normalize_catalog
from .topic_request import _SERVICE, _TAIL, _cut, _folded, _typed_words

# "Bạn em" already reads as "bạn" and "em" in the list below. A second way to read it would double the work at every repetition.
_I = r'(?:toi|minh|em|e|to|tui|nhom em|nhom minh)'
_WHO = r'(?:toi|minh|em|e|to|tui|nhom em|nhom minh|ban em|ban minh)'
_LEAD = (
    rf'^(?:(?:{_I}|cho|giup|hay|vui long|xin|hoi|muon|can|dang|can phai|co the|co|o day|thu vien|tim|kiem|tra cuu|goi y|'
    r'gioi thieu|liet ke|de xuat|xem|doc|nhung|cac|vai|may|mot so|mot|them|chao|ad|oi|a|da|ban) )*'
)
_NOUN = r'(?:sach|giao trinh|tai lieu|bai giang|dau sach|truyen|tieu thuyet)'

# Short forms used at the school, and slips in the most searched words. Written out with accents for the search.
_SHORT = {
    'ktvt': 'kinh tế vận tải', 'gtvt': 'giao thông vận tải', 'qtkd': 'quản trị kinh doanh', 'cntt': 'công nghệ thông tin',
    'csdl': 'cơ sở dữ liệu', 'ctdl': 'cấu trúc dữ liệu', 'ctdlgt': 'cấu trúc dữ liệu và giải thuật', 'mmt': 'mạng máy tính',
    'xstk': 'xác suất thống kê', 'dstt': 'đại số tuyến tính', 'sbvl': 'sức bền vật liệu', 'btct': 'bê tông cốt thép',
    'tmdt': 'thương mại điện tử', 'xnk': 'xuất nhập khẩu', 'httt': 'hệ thống thông tin', 'ttnt': 'trí tuệ nhân tạo',
    'oop': 'lập trình hướng đối tượng', 'scm': 'quản lý chuỗi cung ứng', 'ktxd': 'kinh tế xây dựng', 'pldc': 'pháp luật đại cương',
    'cnxh': 'chủ nghĩa xã hội', 'xddd': 'xây dựng dân dụng', 'khmt': 'khoa học máy tính', 'ktpm': 'kỹ thuật phần mềm', 'khdl': 'khoa học dữ liệu',
    'cnkt': 'công nghệ kỹ thuật', 'attt': 'an toàn thông tin', 'tdh': 'tự động hóa', 'ktck': 'kỹ thuật cơ khí', 'cnpm': 'công nghệ phần mềm', 'hdh': 'hệ điều hành',
    'tthcm': 'tư tưởng Hồ Chí Minh', 'vlxd': 'vật liệu xây dựng', 'tcdn': 'tài chính doanh nghiệp',
    'ktlt': 'kỹ thuật lập trình', 'gtrinh': 'giáo trình', 'gtr': 'giáo trình', 'logistic': 'logistics', 'logisitc': 'logistics', 'logisitcs': 'logistics', 'logictis': 'logistics', 'logictics': 'logistics', 'logitics': 'logistics',
    'logitic': 'logistics', 'logistis': 'logistics', 'logicstic': 'logistics', 'logicstics': 'logistics', 'logstics': 'logistics', 'logistíc': 'logistics',
    'phyton': 'python', 'pyton': 'python', 'pythn': 'python', 'exel': 'excel', 'excell': 'excel', 'powerpont': 'powerpoint', 'autocard': 'autocad',
    'atuocad': 'autocad', 'javascrip': 'javascript', 'mareting': 'marketing', 'maketing': 'marketing', 'marketting': 'marketing',
}
_BOOK_CUE = re.compile(r'\b(?:sach|giao trinh|gtrinh|gtr|tai lieu|bai giang|mon|nganh|cuon|quyen|luan van|luan an|khoa luan|do an|bai bao|ebook|chu de)\b')
_COURSE = re.compile(rf'{_LEAD}{_NOUN}(?: (?:hoc|day|cho|cua|ve))* mon(?: hoc)? (?P<topic>.+)$')
_COURSE_FIRST = re.compile(
    rf'{_LEAD}(?:hoc |thi |on )?(?:mon|hoc phan)(?: hoc)? (?P<topic>.+?) (?:thi |nen |can |phai )*(?:hoc|doc|dung|xem|can|tim|tham khao|co)(?: (?:nhung|cac|them|tu|theo))* {_NOUN}(?: (?:gi|nao|tham khao))+{_TAIL}')
_PAPER = re.compile(
    rf'{_LEAD}(?:(?:chuan bi|sap|phai|bat dau|nghien cuu) )*(?:lam|viet|bao ve|nghien cuu)?(?: (?:bai|cai|mot))* ?(?:khoa luan|luan van|luan an|do an|tieu luan|de tai|bai tap lon|bao cao|nckh|bai luan)'
    r'(?: (?:tot nghiep|thuc tap|mon hoc|cuoi khoa|cuoi ky|thac si|nghien cuu(?: khoa hoc)?|nhom))*(?: (?:ve|nganh|de tai|chu de|voi de tai|voi chu de|linh vuc))+ (?P<topic>.+?),? '
    r'(?:(?:thi|nen|can|co|ma|cho|goi y|giup|tim|muon|phai|xin|voi|vay|hay|{me}|ad|ban|thu vien) )*'
    r'(?:(?:doc|tham khao|xem|tim|kiem|goi y|can|dung|co)(?: (?:nhung|cac|vai|may|mot so|them|{who}))*(?: (?:sach|tai lieu|cuon|quyen|nguon|giao trinh|luan van))*(?: (?:gi|nao|tham khao|lien quan|phu hop|o dau))*|(?:sach|tai lieu|nguon) (?:gi|nao|tham khao))'
    .replace('{who}', _WHO).replace('{me}', _I) + _TAIL)
# "Tài liệu tham khảo cho đồ án cầu bê tông": the subject is the bridge, not the assignment.
_FOR_PAPER = re.compile(
    rf'{_LEAD}{_NOUN}(?: (?:nao|gi|tham khao|lien quan|phu hop|can doc))*(?: (?:cho|phuc vu|de (?:lam|viet)|lam|viet))(?: (?:viec|lam|viet|bai|cai|mot|{_WHO}))* '
    r'(?:khoa luan|luan van|luan an|do an|tieu luan|de tai|bai tap lon|bao cao|nckh|bai luan)(?: (?:tot nghiep|thuc tap|mon hoc|cuoi khoa|cuoi ky|thac si|nghien cuu(?: khoa hoc)?|nhom))*'
    rf'(?: (?:ve|de tai|chu de|voi de tai|voi chu de|linh vuc|mon|nganh))* (?P<topic>.+?){_TAIL}')
_STORY = re.compile(rf'{_LEAD}(?:(?:sach|cuon|quyen|bo) )*(?P<kind>truyen(?: tranh| ngan| dai)?|tieu thuyet|manga|comic|novel)(?: (?:cua|ve))? (?P<topic>.+?){_TAIL}')
_SKILL = re.compile(rf'{_LEAD}{_NOUN}(?: (?:nao|day|hoc|ve|noi ve))* (?P<topic>ky nang .+?){_TAIL}')
# "Sách cho sinh viên ngành logistics": the subject is logistics, not the students.
_YEAR = r'(?: nam (?:nhat|hai|ba|tu|cuoi|dau|thu (?:nhat|hai|ba|tu)|[1-5]))?'
_READER = (
    rf'(?:(?:cac|nhung|mot|ban|nguoi|tan) )*(?:(?:sinh vien|sv|hoc sinh|hoc vien|nguoi){_YEAR} (?:(?:cua|thuoc|khoi|theo|dang) )?(?:nganh|khoa|chuyen nganh|hoc|lam|mon)(?: (?:nganh|khoa|nghe|ve|mon))*'
    r'|(?:dan|ky su|cu nhan|sv|nganh|khoa|chuyen nganh)(?: (?:nganh|khoa|nghe|hoc))*)')
_FOR_READERS = re.compile(
    rf'{_LEAD}{_NOUN}(?: (?:nao|gi|tham khao|hay|tot))*(?: (?:phu hop|thich hop|hop|danh|dung))?(?: (?:cho|voi)) {_READER} (?P<topic>.+?){_YEAR}{_TAIL}')
_READERS_ASK = re.compile(
    rf'^(?:(?:{_WHO}|chao|ad|da|a|la|dang la|hien la|hien dang la) )*{_READER} (?P<topic>.+?){_YEAR} (?:(?:thi|nen|can|muon|phai|co the|xin|cho|{_WHO}|hoi) )+'
    rf'(?:(?:tim|doc|xem|muon|hoc|goi y|tham khao|kiem|dung|chon|co)(?: (?:nhung|cac|vai|may|mot so|them))* )+{_NOUN}(?: (?:gi|nao|tham khao|phu hop|hay|tot))*{_TAIL}')
_ANY_STUDENT = re.compile(
    rf'^(?:(?:{_WHO}|chao|ad|da|a|la|dang la|cho|tim|goi y|can|muon|co|{_NOUN}|voi|phu hop|danh|gi|nao|hay|tot|tham khao) )*(?:tan )?(?:sinh vien|sv){_YEAR}'
    rf'(?: (?:thi|nen|can|muon|phai|doc|tim|xem|hoc|tham khao|nhung|cac|gi|nao|hay|tot|truoc|{_NOUN}))*{_TAIL}')
_USE = re.compile(r'\b(?:nop|dinh dang|trinh bay|trich dan|dao van|deadline|gia han|bao nhieu trang)\b')


def _spelled(pairs, text, match, name='topic'):
    first = text[:match.start(name)].count(' ')
    return ' '.join(word for word, _ in pairs[first:first + len(match[name].split())])


def _readable(question, limit=200):
    return len(question) <= limit and '\n' not in question.strip() and '://' not in question and question.count('?') <= 1 and not re.search(r'["“”«»]', question)


def plain_book_request(question):
    """Return "Tìm sách X" for a request worded around a course, a paper or a short form, or None."""
    if not _readable(question):
        return None
    pairs = _typed_words(question)
    text = _folded(pairs)
    # Only a subject slot may turn "ai" (who) or "ml" (volume) into a field of study.
    short = re.fullmatch(
        rf'{_LEAD}{_NOUN}(?: (?:ve|mon|nganh|hoc|chu de))* (?P<topic>ai|ml)'
        rf'(?P<level> cho nguoi moi(?: bat dau)?| co ban| nhap mon)?{_TAIL}', text)
    if short and _spelled(pairs, text, short).isascii():
        subject = {'ai': 'trí tuệ nhân tạo', 'ml': 'học máy'}[short['topic']]
        return 'Tìm sách về ' + subject + (' cho người mới bắt đầu' if short['level'] else '')
    if (_BOOK_CUE.search(text) or len(pairs) <= 2) and any(folded in _SHORT for _, folded in pairs):
        spelled = ' '.join(_SHORT.get(folded, word) for word, folded in pairs)
        if normalize_catalog(spelled) != text:
            return plain_book_request(spelled) or spelled
    for pattern in (_FOR_PAPER, _FOR_READERS, _READERS_ASK, _COURSE_FIRST, _COURSE, _PAPER):
        match = pattern.match(text)
        if not match or _USE.search(text):
            continue
        topic = match['topic']
        if pattern is _COURSE:
            tail = re.search(_TAIL, topic)
            topic = topic[:tail.start()] if tail else topic
        if len(topic) < 2 or not re.search(r'[a-z]{2}', topic) or _SERVICE.search(topic) or re.match(r'(?:nay|do|kia|gi|nao|khac|tranh|cuoi|hay|chu|ngan|dai|moi|giai tri)\b', topic):
            continue
        words = _spelled(pairs, text, match).split()[:len(topic.split())]
        return f'Tìm sách {" ".join(words)}'
    return None


def books_for_any_student(question):
    """True for "sinh viên năm nhất nên đọc sách gì", which names no subject to search for."""
    text = _folded(_typed_words(question)) if _readable(question, 120) else ''
    return bool(re.search(rf'\b{_NOUN}\b', text) and _ANY_STUDENT.match(text))


def parse_exact_topic(question):
    """Return (words to find in a title, kind) for "truyện X" and "sách kỹ năng X", where one word less means another subject."""
    if not _readable(question, 120):
        return None
    pairs = _typed_words(question)
    text = _folded(pairs)
    for pattern, kind in ((_STORY, 'truyện'), (_SKILL, 'sách')):
        match = pattern.match(text)
        # "Truyền thông" is communication. Without its accents it begins like "truyện", a story.
        if match and kind == 'truyện' and any(word.lower() == 'truyền' for word, _ in pairs):
            continue
        if match and not _SERVICE.search(match['topic']) and not re.match(r'(?:nay|do|kia|gi|nao|khac|cuoi|hay|chu|moi|giai tri|duoc|co (?:khong|ko|k)|o|ngan|dai|viet nam|nuoc ngoai|trong nuoc|the gioi|hien dai|(?:nga|my|anh|phap|duc|nhat(?: ban)?|trung(?: quoc)?|han(?: quoc)?|chau au|chau a|phuong tay)$)\b', match['topic']):
            return _spelled(pairs, text, match), kind
    return None


# --- "Sách logistics bằng tiếng Anh" ---
# "Sách ngữ pháp tiếng Anh" teaches English. It is not a book on grammar that happens to be in English.
_TEACHES = re.compile(r'\b(?:ngu phap|luyen|nghe|noi|doc|viet|hoc|day|tu dien|tu vung|giao tiep|toeic|ielts|toefl|on|thi|bai tap|chuyen nganh|giao trinh|phat am|mon|tu hoc|van pham)\b')
LANGUAGES = {'anh': 'tiếng Anh', 'viet': 'tiếng Việt', 'nhat': 'tiếng Nhật', 'han': 'tiếng Hàn', 'trung': 'tiếng Trung', 'phap': 'tiếng Pháp', 'duc': 'tiếng Đức', 'nga': 'tiếng Nga'}
_TONGUE = '|'.join(LANGUAGES)
_LANGUAGE = re.compile(
    rf'\b(?:(?:duoc )?(?:viet |in |ban )?(?:bang|dang|ban) tieng (?P<a>{_TONGUE})(?: khong)?$|(?<!sach )(?<!lieu )(?<!trinh )tieng (?P<e>{_TONGUE})$|(?<=sach )tieng (?P<b>{_TONGUE})(?= (?:ve|noi ve|chu de) )|(?<=tai lieu )tieng (?P<c>{_TONGUE})(?= (?:ve|noi ve|chu de) )|'
    rf'(?<=giao trinh )tieng (?P<d>{_TONGUE})(?= (?:ve|noi ve|chu de) ))')
_ABOUT = re.compile(rf'{_LEAD}{_NOUN}(?: (?:nao|gi))?(?: (?:ve|noi ve|chu de|nganh|mon|lien quan den))* (?P<topic>.+?){_TAIL}')


def parse_language_request(question):
    """Return (topic, a key of LANGUAGES), or None."""
    if not _readable(question):
        return None
    pairs = _typed_words(question)
    text = _folded(pairs)
    tail = re.search(_TAIL, text)
    if tail and tail[0]:
        pairs = pairs[:len(text[:tail.start()].split())]
        text = _folded(pairs)
    asked = _LANGUAGE.search(text)
    if not asked:
        return None
    if asked['e'] and _TEACHES.search(text):
        return None
    pairs = _cut(pairs, text, asked.span())
    text = _folded(pairs)
    match = _ABOUT.match(text)
    if not match or _SERVICE.search(match['topic']):
        return None
    return _spelled(pairs, text, match), next(filter(None, asked.groups()))


_VIETNAMESE = re.compile(r'[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]', re.IGNORECASE)


def in_language(book, language):
    subjects = normalize_catalog(book.get('subjects') or '')
    if language not in ('anh', 'viet'):
        return f'tieng {language}' in subjects
    from .advanced_search import _language
    labelled, spelled = _language(book), len(_VIETNAMESE.findall(unicodedata.normalize('NFC', book['title']))) >= 2
    if labelled == 'en' and spelled and 'tieng anh' not in subjects:
        # "TA Công nghệ thông tin" is a shelf. A Vietnamese title on it is a Vietnamese book.
        labelled = 'vi'
    # Four records in ten carry no language label. Their title tells.
    return ('en' if language == 'anh' else 'vi') in (labelled or ('vi' if spelled else 'en'))


# --- "Sách học tiếng Anh", "sách tiếng Nhật cho người mới bắt đầu" ---
STUDY_LANGUAGES = {
    'tiếng Anh': r'english|tieng anh|anh van|anh ngu|ielts|toeic|toefl|grammar|headway|vocabulary',
    'tiếng Nhật': r'tieng nhat|nhat ngu|japanese|nihongo', 'tiếng Hàn': r'tieng han|han ngu|korean',
    'tiếng Trung': r'tieng (?:trung|hoa)|hoa ngu|trung van|chinese|han ngu', 'tiếng Pháp': r'tieng phap|phap van|french|francais',
    'tiếng Đức': r'tieng duc|german|deutsch', 'tiếng Nga': r'tieng nga|nga van|russian',
}
STUDY_LEVELS = {
    'cho người mới bắt đầu': r'starter|elementary|beginners?|basic|a1|a2|co ban|can ban|so cap|introduct\w+|so khai|key',
    'trung cấp': r'intermediate|b1|trung cap', 'nâng cao': r'advanced|upper|b2|c1|c2|nang cao|cao cap|proficiency',
}
# What the reader wants to practise, by the words in the titles.
_LANGUAGE_SKILLS = {
    'giao tiep': r'speaking|spoken|conversations?|communicati\w+|giao tiep|dam thoai|hoi thoai|interchange|noi tieng', 'noi': r'speaking|spoken|conversations?|dam thoai|hoi thoai|noi tieng|luyen noi',
    'nghe': r'listening|luyen nghe|nghe hieu', 'doc': r'reading|luyen doc|doc hieu', 'viet': r'writing|luyen viet|ky nang viet',
}
_PRACTISED = r'(?:(?:ky nang )?(?P<{0}>(?:giao tiep|nghe noi|nghe|noi|doc|viet)))'
_STUDY = re.compile(
    r'(?:(?:cho|xin|giup|tim|kiem|goi y|can|muon|co|minh|em|toi|thu vien|nhung|cac|vai|may|mot so|gioi thieu) )*'
    r'(?:(?:cuon|quyen|sach|tai lieu|giao trinh|bo) (?:nao |gi )?)*(?:(?:de|tu|hoc|day|luyen|on|ve|mon) )*(?:(?<=luyen )' + _PRACTISED.format('first') + r' |(?<=hoc )' + _PRACTISED.format('second') + r' )?'
    r'(?P<name>tieng (?:anh|nhat|han|trung(?: quoc)?|hoa|phap|duc|nga)|anh van|anh ngu|english|nhat ngu|hoa ngu)(?: tong quat| ' + _PRACTISED.format('third') + r')?'
    r'(?: (?:(?:phu hop |danh )?cho )?(?P<level>nguoi moi(?: (?:bat dau|hoc))*|nguoi mat goc|mat goc|co ban|can ban|so cap|trung cap|nang cao|cao cap|(?:trinh do |cap do )?(?:n[1-5]|[abc][12]|hsk ?[1-6]|topik ?[1-6])))?'
    # "Muốn học tiếng Trung thì nên mượn cuốn nào"
    r'(?: (?:thi )?(?:nen|can|phai)(?: (?:muon|doc|hoc|xem|mua|tim|dung|bat dau|tu))* (?:cuon|quyen|sach|tai lieu|giao trinh)(?: sach)?(?: (?:nao|gi))?(?: (?:truoc|dau tien|hay|tot|phu hop|hop))*)?'
    r'(?: (?:khong|ko|k|a|nhe|voi|nha|di|nao|gi|co|nhieu))*')


def parse_language_study(question):
    """Return (language, level) when the reader wants to learn a language, not to read a subject in it."""
    match = _STUDY.fullmatch(normalize_catalog(question)) if len(question) <= 120 else None
    if not match:
        return None
    name, level = match['name'], match['level'] or ''
    language = next(label for label, words in STUDY_LANGUAGES.items() if re.search(rf'\b(?:{words})\b', name))
    if level:
        exam = level.split()[-1]
        if exam in ('n5', 'n4', 'a1', 'a2', 'b1', 'n3', 'b2', 'n2', 'n1', 'c1', 'c2'):
            level = 'so cap' if exam in ('n5', 'n4', 'a1', 'a2') else 'trung cap' if exam in ('b1', 'n3') else 'cao cap'
        level = 'nâng cao' if level in ('nang cao', 'cao cap') else 'trung cấp' if level == 'trung cap' else 'cho người mới bắt đầu'
    return language, level


def language_skill(question):
    """The words that titles about "giao tiếp" or "nghe" hold, or an empty string when any course book will do."""
    match = _STUDY.fullmatch(normalize_catalog(question)) if len(question) <= 120 else None
    skill = match and (match['first'] or match['second'] or match['third'])
    return '|'.join(words for name, words in _LANGUAGE_SKILLS.items() if name in skill.split() or name == skill) if skill else ''


# --- "Sách Excel và PowerPoint" ---
# "Xác suất va chạm" is one subject.
_PAIR = re.compile(r'\s*,\s*|\s+(?:và|va(?!\s+(?:chạm|cham|đập|dap|quệt|quet)\b)|hoặc|hoac|với|voi|&|\+|/)\s+', re.IGNORECASE)


def parse_two_topics(question):
    """Return the subjects of "sách A và B", or an empty list."""
    if not _readable(question, 120):
        return []
    # The comma must survive, so work on the typed text.
    lead = re.match(
        r'^\s*(?:(?:cho|giúp|giup|tìm|tim|kiếm|kiem|gợi ý|goi y|mình|minh|em|tôi|toi|cần|can|muốn|muon|có|co|xin|những|nhung|các|cac|vài|vai) )*'
        r'(?:sách|sach|giáo trình|giao trinh|tài liệu|tai lieu)(?: (?:về|ve|nói về|noi ve|chủ đề|chu de|môn|mon|ngành|nganh))* ', question, re.IGNORECASE)
    if not lead:
        return []
    rest = re.sub(r'(?:\s+(?:không|khong|ko|ạ|nhé|nhe|vậy|với|cả hai))*\s*[.?!]*$', '', question[lead.end():], flags=re.IGNORECASE)
    parts = [part.strip(' .?!') for part in _PAIR.split(rest) if part and part.strip(' .?!')]
    parts = [re.sub(r'^(?:sách|tài liệu|về)\s+', '', part, flags=re.IGNORECASE) for part in parts]
    if not 2 <= len(parts) <= 3 or any(len(p.split()) > 5 or len(p) < 2 or _SERVICE.search(normalize_catalog(p)) or not normalize_catalog(p) for p in parts):
        return []
    return parts


# --- One message that asks for books and about a service. ---
_SENTENCE = re.compile(
    r'(?<!\bTS)(?<!\bThS)[.!?;\n]+\s*|\s*,\s+(?=(?:và |va |còn |con |cho |thư viện|thu vien|mượn|muon|giờ|gio|phí|phi|có|co|với|rồi|em |mình )\b)|'
    r'\s+(?:và|va|với lại|voi lai|đồng thời|dong thoi|sẵn|tiện|tien the|tiện thể|còn|rồi)\s+(?=(?:cho |thư viện|thu vien|tv |mượn|muon|giờ|gio |phí|phi |mấy giờ|may gio|cách|cach |địa chỉ|dia chi|hỏi|thủ tục|thời hạn|mở cửa|mo cua|quy định))', re.IGNORECASE)
_ASIDE = re.compile(
    rf'^(?:(?:xin )?chao\b.*|(?:hello|hi|alo|da|a)\b(?: \w+){{0,3}}|(?:{_WHO}|ben {_WHO}) (?:la|ten|dang la|hoc|dang hoc)\b(?!.*\b(?:khong|gi|nao|sao|dau)\b).*|(?:em |minh |toi )?(?:xin )?(?:cam on|thanks?|thank you)\b.*|(?:mong|nho) .*)$')
_BOOKS = re.compile(rf'{_LEAD}(?:{_NOUN}|(?:cuon|quyen)(?: sach)?|luan van|khoa luan|do an)(?: (?:nao|gi|tham khao))?(?P<about>(?: (?:ve|noi ve|chu de|de tai|nganh|mon|lien quan den))+)? (?P<topic>.+?){_TAIL}')
# Compared as typed: "máy" is a machine, "mấy" asks how many.
_ABOUT_LOANS = frozenset((  # noqa: SIM905
    'quá trễ trả mượn gia mất hỏng rách được nhiêu mấy này đó kia của đang đã bị khi hết online giấy điện in mới').split())
_ABOUT_LOANS_PLAIN = frozenset(map(normalize_catalog, _ABOUT_LOANS)) - {'may', 'gia', 'do', 'da', 'moi', 'qua', 'in'}


def _about_loans(part, topic_words):
    words = [word.lower() for word, _ in _typed_words(part)][-topic_words:]
    return bool(set(words) & (_ABOUT_LOANS_PLAIN if part.isascii() else _ABOUT_LOANS))


# "Đây là sách giấy hay tài liệu số" asks about the book just named.
_ABOUT_RECORD = re.compile(r'\b(?:ban ghi|bieu ghi|(?:cuon|quyen|sach|tai lieu|ban) (?:do|nay|ay|dau|thu|so \d)|day la|tac gia|nam nao|nam may|xuat ban|sach giay|tom tat|noi dung|trich dan|ke nao|isbn)\b')


# "Em tìm sách Python. Còn bản in không?": the second sentence asks about the books of the first.
_STILL_HELD = re.compile(r'(?:co )?con (?:(?:ban(?: (?:in|giay))?|sach(?: giay)?|cuon nao) )?(?:(?:(?:de|cho) )?muon )?(?:khong|ko|k)(?: (?:a|vay|nhi))*')


def split_books_and_services(question):
    """Return (book requests, service questions). Both are empty unless the message holds both kinds."""
    if len(question) > 700 or '://' in question or re.search(r'["“”«»]', question):
        return [], []
    books, services = [], []
    for part in (part.strip(' ,.?!') for part in _SENTENCE.split(question) if part):
        q = _folded(_typed_words(part))
        if not q or _ASIDE.match(q):
            continue
        match = _BOOKS.match(q)
        if match and not _SERVICE.search(match['topic']) and (match['about'] or not _about_loans(part, len(q[match.start('topic'):].split()))):
            books.append(part)
        elif len(books) == 1 and not services and _STILL_HELD.fullmatch(q):
            books[0] += ' còn không'
        else:
            services.append(part)
    if any(_ABOUT_RECORD.search(_folded(_typed_words(part))) for part in services):
        return [], []
    return (books, services) if len(books) == 1 and 1 <= len(services) <= 3 else ([], [])
