"""Requests that name a kind of document, an order or a purpose next to the topic.

"Luận văn về logistics", "sách lập trình mới nhất" and "sách ôn TOEIC" all hold words that are not the topic.
Left in the search they match unrelated titles, or a house rule that happens to mention theses.
"""
import itertools
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .catalog import (
    CONTENT_NOISE,
    SPELLED_SYNONYMS,
    _bilingual_expansion_pairs,
    meaning_ids,
    normalize_catalog,
    repair_search_spacing,
    search_books_with_status,
    titles_with_words,
)
from .circulation import reads_on_site
from .knowledge import today

LIMIT = 5

_SELF = r'(?:toi|minh|em|e|a|ad|oi|ban|thu vien)'
_LEAD = (
    rf'(?:(?:{_SELF}|cho|giup|hay|vui long|xin|hoi|muon|can|dang|co the|co|o day|tim|kiem|tra cuu|goi y|'
    r'gioi thieu|liet ke|de xuat|xem|doc|nhung|cac|vai|may|mot so|mot|\d{1,2}) )*'
)
_UNIT = r'(?:(?:cuon|quyen|bai|de tai|ban) )*'
_TAIL = (
    r'(?: (?:co )?(?:khong|ko|k|a|nhe|nha|vay|(?<!con )voi|di|nao|hay khong|duoc khong|'
    r'(?:trong|o|tai|cua) (?:thu vien|truong)|uth))*$'
)
_NEWEST = re.compile(
    r'\b(?:(?:duoc )?(?:xuat ban|phat hanh|ra|ban) )?(?:moi nhat|gan day(?: nhat)?|gan nhat|moi day|moi xuat ban|moi phat hanh|moi ra|moi(?= (?:ve|nganh|chu de) )|(?<=ban )moi$)\b'
)
_YEAR = re.compile(r'\b(?P<since>tu )?(?:(?:xuat ban|in|ra|bao ve) )?(?:trong )?nam (?P<year>(?:19|20)\d{2})\b(?: (?:tro lai day|tro di|den nay))?')
_EXAM = r'(?:on thi|luyen thi|on tap|on luyen|luyen de|on)'

# What the reader calls it, and the words the catalogue prints for it.
_KINDS = {
    'luan van': ('luận văn', ('luận văn',)),
    'khoa luan': ('khóa luận', ('khóa luận',)),
    'do an': ('đồ án', ('đồ án',)),
    'luan an': ('luận án', ('luận án',)),
    'bai bao': ('bài báo', ('tạp chí', 'bài báo')),
    'tap chi': ('tạp chí', ('tạp chí',)),
}
_THESES = ('luận văn', 'khóa luận', 'đồ án', 'luận án')
_DIGITAL = r'(?:tai lieu so|tai lieu dien tu|tai lieu truc tuyen|ebooks?|e book|sach dien tu|sach online)'
_BOOK = r'(?:sach|giao trinh|tai lieu|bai giang)'
# "Khoa học" describes the paper, "khoa học máy tính" is a field.
_FIELD_OF_SCIENCE = r'(?:may tinh|du lieu|quan ly|hang hai|moi truong|vat lieu|tu nhien|xa hoi|ky thuat)\b'
_QUALIFIER = rf'(?: (?:nao|mon hoc|tot nghiep|thac si|tien si|cu nhan|sinh vien|khoa hoc(?! {_FIELD_OF_SCIENCE})|chuyen nganh|cao hoc))*'
_ABOUT = r'(?: (?:ve|noi ve|chu de|de tai|(?:cua |thuoc )?(?:khoa(?! (?:hoc|luan|truoc|nay|sau|cu|moi|\d+)\b)|nganh)|chuyen nganh|linh vuc|mon|lien quan den))+'
_REQUEST = re.compile(
    rf'^{_LEAD}{_UNIT}(?P<kind>{"|".join(_KINDS)}|{_DIGITAL}|{_BOOK}){_QUALIFIER}'
    rf'(?: (?P<exam>{_EXAM})(?= ))?(?P<about>{_ABOUT})? (?P<topic>.+)$'
)
# A question about using the document, not a topic.
_SERVICE = re.compile(
    r'\b(?:o dau|the nao|lam sao|ra sao|thi sao|la gi|la sao|bao lau|bao nhieu|bao gio|khi nao|may ngay|may cuon|may gio|'
    r'thu vien so|opac|dspace|proquest|nhu the|(?:co|duoc) (?:tai|doc|xem)|tai (?:duoc|ve)|truc tuyen|'
    r'nop|muon|tra sach|gia han|dang k[iy]|dang nhap|tai khoan|mat khau|toan van|quyen (?:doc|tai|truy cap)|'
    r'khong phai|khong can|ngoai tru|loai tru|dung lay|bo qua|tac gia|cua ai|ai viet|so sanh|khac nhau|'
    r'va (?:cach|gio|phi|han|thu tuc|huong dan))\b|^(?:nha|roi|xong|nay|do|kia|nao|gi)\b|^(?:ve|chu de|nganh|mon|thi|hoc|tham khao|hay|thu vien|chuyen nganh)$'
)
# Without "về", ordinary words after the kind describe the document itself.
_NOT_TOPIC = re.compile(
    r'\b(?:co(?! khi\b)|duoc|tai(?! (?:chinh|nguyen|san|xe|trong)\b)|doc|xem|cua|gi|sao|dau|(?<!co )khi(?! (?:hau|nen|thai|tuong)\b)|can|phai|bi|nay|do|kia|khac|bang|online|theo|cho|trich dan|in|photo|mat(?! duong\b)|hong|'
    r'(?<!xay )dung|vao|ra|lay|moi(?! truong\b)|cu|hay|day du|mau|mien phi|trong|tren|nhu|thu vien|luan van|luan an|khoa luan|do an|tap chi|bai bao|'
    rf'tot nghiep|thac si|tien si|khoa hoc(?! {_FIELD_OF_SCIENCE})|sinh vien)\b'
)
# The same words with their accents: "tải" is no part of "tài chính", nor "dùng" of "xây dựng".
_NOT_TOPIC_TYPED = re.compile(
    r'(?<!\w)(?:có|được|tải|đọc|xem|của|gì|sao|đâu|khi|cần|phải|bị|này|đó|kia|khác|bằng|online|theo|cho|trích dẫn|in|photo|mất|hỏng|'
    r'dùng|vào|ra|lấy|mới|cũ|hay|đầy đủ|mẫu|miễn phí|trong|trên|như|thư viện|luận văn|luận án|khóa luận|đồ án|tạp chí|bài báo|'
    r'tốt nghiệp|thạc s[iĩyỹ]|tiến s[iĩyỹ]|khoa học(?! (?:máy tính|dữ liệu|quản lý|hàng hải|môi trường|vật liệu|tự nhiên|xã hội|kỹ thuật))|sinh viên)(?!\w)', re.IGNORECASE)


_ENGLISH_FILLERS = frozenset('a an the to of for in on with and'.split())  # noqa: SIM905
_FILLERS = _ENGLISH_FILLERS | frozenset((  # noqa: SIM905
    'cách không như tìm sách theo quyển cuốn người và của các những cho với có là ở trong về một được này đó khi thì mà từ đến bằng để trên tại gì nào hay hoặc cần muốn mình tôi em bạn').split())
# Without accents only the words that seldom fold onto another one: "tai" may be "tài", "tải" or "tại".
_PLAIN_FILLERS = _ENGLISH_FILLERS | frozenset('va cua cac nhung cho voi trong theo ve o sach cuon tim la mot duoc nhu tren nao gi hay muon'.split())  # noqa: SIM905


@dataclass(frozen=True)
class TopicRequest:
    topic: str
    kind: str = 'all'
    label: str = ''
    words: tuple = ()
    newest: bool = False
    exam: bool = False
    year: int = 0
    since: bool = False


NOTHING_NAMED = 'Mình chưa thấy tài liệu nào có tên hoặc chủ đề đúng với '


def _typed_words(question):
    """The reader's words and their folded form, one to one, so accents can be recovered later."""
    pairs = []
    for word in unicodedata.normalize('NFC', question).split():
        folded = normalize_catalog(word).replace(' ', '')
        if folded:
            pairs.append((word.strip('.,;:!?"“”\'()[]'), folded))
    return pairs


def _folded(pairs):
    return ' '.join(folded for _, folded in pairs)


def _cut(pairs, text, span):
    """Drop the words covered by a match in the folded text."""
    first = text[:span[0]].count(' ')
    return pairs[:first] + pairs[first + len(text[span[0]:span[1]].split()):]


def parse_topic_request(question):
    """Read such a request, or return None so the ordinary routes decide."""
    if len(question) > 200 or '\n' in question.strip() or '://' in question or question.count('?') > 1:
        return None
    if re.search(r'["“”«»;]|[.?!]\s+\S', question):
        return None
    if re.search(r'\bmuon\b.*\bve\b(?: nha)?(?: (?:duoc|khong|co)|$)', normalize_catalog(question)):
        # "Mượn luận văn về được không" is about taking it home.
        return None
    pairs = _typed_words(question)
    text = _folded(pairs)
    newest = _NEWEST.search(text)
    if newest:
        pairs = _cut(pairs, text, newest.span())
        text = _folded(pairs)
    year = _YEAR.search(text)
    # "Sách xuất bản năm 2023 về logistics" keeps the topic behind the year.
    dated_first = bool(year and re.match(r' (?:ve|noi ve|chu de|nganh) ', text[year.end():]))
    if year:
        pairs = _cut(pairs, text, year.span())
        text = _folded(pairs)
    tail = re.search(_TAIL, text)
    if tail and tail[0]:
        pairs = pairs[:len(text[:tail.start()].split())]
        # "Luận văn về logistics còn không"
        if pairs and pairs[-1][0].lower() == 'còn':
            pairs.pop()
        text = _folded(pairs)
    match = _REQUEST.match(text)
    if not match:
        return None
    topic, raw_kind = match['topic'], match['kind']
    typed = ' '.join(word for word, _ in pairs[text[:match.start('topic')].count(' '):])
    not_topic = _NOT_TOPIC.search(topic) if typed.isascii() else _NOT_TOPIC_TYPED.search(unicodedata.normalize('NFC', typed))
    if _SERVICE.search(topic) or (not match['about'] and not_topic) or len(topic) < 2:
        return None
    exam = bool(match['exam'])
    if exam and match['exam'] == 'on':
        word = pairs[text[:match.start('exam')].count(' ')][0].lower()
        exam = word in ('ôn', 'on')
        if not exam:
            return None
    digital = bool(re.fullmatch(_DIGITAL, raw_kind))
    if digital and re.match(r'tieng (?:anh|viet|nhat|trung|phap|han) ', topic):
        return None
    if raw_kind == 'do an' and re.search(r'(?<!\w)ăn(?!\w)', unicodedata.normalize('NFC', question).lower()):
        # "Đồ ăn chay" is food, not a graduation project.
        return None
    label, words = _KINDS.get(raw_kind, ('', ()))
    if not label and not digital and not newest and not exam and not dated_first:
        # A plain "sách X" already has its own route.
        return None
    return TopicRequest(
        typed, 'digital' if digital else 'all', label, words, bool(newest), exam,
        int(year['year']) if year else 0, bool(year and year['since']),
    )


_NOUN = r'(?:sach|giao trinh|bai giang|tai lieu|(?:cuon|quyen)(?: (?:sach|giao trinh))?)'
_ASK = r'(?:khong|ko|k|hong|chua)(?: (?:a|ad|vay|nhi|em|ban))*'
_COPIES = r'(?:ban giay|ban in|ban|sach|cuon|quyen|hang)'
_STOCK = (
    # "Sách kinh tế vi mô còn không", "Cuốn Kinh tế vi mô còn mấy bản"
    re.compile(
        rf'^{_LEAD}{_NOUN}(?: (?:mon|ve))? (?P<topic>.+?) (?:hien |bay gio |hien tai )?(?:co )?con'
        rf'(?: (?:lai )?(?:may|bao nhieu) {_COPIES}(?: (?:a|vay|nhi|khong))*'
        rf'|(?: (?:lai|{_COPIES}|nao|de|cho|muon|duoc))* {_ASK})$'),
    # "Còn sách kinh tế vi mô không"
    re.compile(rf'^(?:(?:{_SELF}|cho|hoi|hien|o day|co) )*con (?:ban |cuon )?{_NOUN}(?: nao)?(?: (?:ve|mon))? (?P<topic>.+?)(?: nua)? {_ASK}$'),
)
# Words that point at an earlier list or at the reader's own loan.
_POINTER = re.compile(
    r'^(?:nay|do|kia|ay|tren|duoi|vua|dau|cuoi|so \d|thu \w+|nao|toi|minh|em|cua|da|dang|ma|muon|qua han|trong|o|khac|chua|co san|san sang)\b|'
    r'\b(?:dat|dang k[iy]|gia han|so \d+)\b|^(?:luan van|khoa luan|luan an|do an|tap chi|tham khao|giay|in|so)$'
)


def parse_stock_request(question):
    """Return the title or topic in "sách X còn không", or an empty string."""
    if len(question) > 160 or re.search(r'["“”«»;\n]|://', question) or question.count('?') > 1:
        return ''
    pairs = _typed_words(question)
    text = _folded(pairs)
    # "Con" (child) is not "còn" (left).
    if not any(word.lower() == 'còn' or (question.isascii() and word.lower() == 'con') for word, _ in pairs):
        return ''
    match = next(filter(None, (pattern.match(text) for pattern in _STOCK)), None)
    if not match or _POINTER.search(match['topic']) or len(match['topic']) < 2:
        return ''
    first = text[:match.start('topic')].count(' ')
    # "Có sách X không, còn hàng không" asks twice.
    words = re.sub(r'(?: (?:khong|ko|k))+$', '', match['topic']).split()
    return ' '.join(word for word, _ in pairs[first:first + len(words)])


def find_stock_books(state, topic):
    """Return (print books, online records, whether the titles hold the topic), the exact title first."""
    rows = drop_lookalikes(topic, search_books_with_status(state, topic)[0])
    rank, plain = _closeness(topic), normalize_catalog(topic)
    close = [book for book in rows if rank(book) == 0]
    found = close or rows[:LIMIT]
    printed = [book for book in found if book['kind'] != 'digital']
    # "Dùng cho ngành Logistics" after the colon names the readers, not the subject.
    def order(book):
        name = normalize_catalog(re.split(r'\s:|:\s', book['title'])[0])
        return normalize_catalog(book['title']) != plain, f' {plain} ' not in f' {name} ', reads_on_site(book)

    printed.sort(key=order)
    return printed[:LIMIT], [book for book in found if book['kind'] == 'digital'][:LIMIT], bool(close)


def _fold_marks(text):
    # "khoá" and "khóa" are the same word.
    text = unicodedata.normalize('NFC', text or '').lower()
    return text.replace('oá', 'óa').replace('oà', 'òa').replace('uý', 'úy')


def is_kind(book, label, words):
    # OPAC files every thesis under one form, so only the title and subjects say which kind it is.
    record = [book['title'], book.get('subjects') or '']
    if label == 'tạp chí':
        record.append(book.get('description') or '')
    text = _fold_marks(' '.join(record))
    return any(word in text for word in words)


def book_year(book):
    match = re.search(r'\b(?:19|20)\d{2}\b', book.get('year') or '')
    year = int(match[0]) if match else 0
    # A few records carry a year that has not come yet. That is a typing slip, not the newest title.
    return year if year <= today().year else 0


@lru_cache(maxsize=65536)
def _spelling(word):
    # "khoá" and "khóa" are the same word: compare the letters, then the marks wherever they sit.
    letters = unicodedata.normalize('NFD', word)
    return (''.join(c for c in letters if not unicodedata.combining(c)),
            ''.join(sorted(c for c in letters if unicodedata.combining(c))))


def typed_query(question, query):
    """The search words as the reader spelled them. The cleaned query has already lost its accents."""
    asked = normalize_catalog(query).split()
    words = re.findall(r'[^\W_]+(?:\+\+|#)?', repair_search_spacing(unicodedata.normalize('NFC', question)))
    folded = [normalize_catalog(word) for word in words]
    # "Tài liệu về tài chính": the words side by side, not every word that also stands in the query.
    for start in range(len(words) - len(asked), -1, -1):
        if asked and folded[start:start + len(asked)] == asked:
            return ' '.join(words[start:start + len(asked)])
    return ' '.join(word for word, plain in zip(words, folded, strict=True) if plain in asked)


# "Truyện ngắn Việt Nam" is about "truyện ngắn". Hundreds of records say "Việt Nam", so those words prove nothing.
_SETTING = re.compile(
    r'(?<!\w)(?:(?:của|cua|ở|o|tại|tai|trên|tren)\s+)?(?:việt nam|viet nam|nước ngoài|nuoc ngoai|trong nước|trong nuoc|thế giới|the gioi|hiện nay|hien nay|sinh viên|sinh vien|'
    r'(?:(?:thành phố|thanh pho|tp\.?)\s*)?(?:hồ chí minh|ho chi minh|hcm)(?=\s*$)|(?:thành phố|thanh pho|tp\.?)\s*(?:hồ chí minh|ho chi minh|hcm)|tphcm|sài gòn|sai gon|hà nội|ha noi|đà nẵng|da nang|cần thơ|can tho|hải phòng|hai phong)(?!\w)', re.IGNORECASE)
_WORK = r'(?:truyện(?: ngắn| dài| tranh| cổ tích)?|truyen(?: ngan| dai| tranh| co tich)?|tiểu thuyết|tieu thuyet|thơ|tho|văn học|van hoc|kịch|kich)'
# The catalogue does not say which country a novel comes from.
_WORK_FROM = re.compile(rf'^(?P<work>(?:(?:tuyển tập|tuyen tap|tập|tap)\s+)?{_WORK})\s+(?:(?:của|cua)\s+)?(?:nga|mỹ|my|anh|pháp|phap|đức|duc|ý|nhật(?: bản)?|nhat(?: ban)?|trung(?: quốc| quoc)?|hàn(?: quốc)?|han(?: quoc)?|phương tây|phuong tay|châu âu|chau au|châu á|chau a)$', re.IGNORECASE)


def main_topic(topic):
    """The topic without its place or time, or the topic itself when nothing else is left."""
    work = _WORK_FROM.match(topic.strip())
    if work:
        return work['work']
    left = re.sub(r'\s+(?:cho|của|cua|ở|tại|tai|trong|và|va)\s*$', '', ' '.join(_SETTING.sub(' ', topic).split()))
    return left if set(normalize_catalog(left).split()) - CONTENT_NOISE else topic


# "Từ" on its own means "from" and "không" means "not". In these words they are half of the subject.
_JOINED = ('con voi', 'từ vựng', 'từ điển', 'từ ngữ', 'từ trường', 'từ tính', 'từ thông', 'điện từ', 'cách mạng', 'cách nhiệt', 'cách âm', 'cách điện', 'cách ly', 'không gian', 'không khí',
           'không quân', 'không lưu', 'không trung', 'hàng không', 'chính sách', 'ngân sách', 'danh sách', 'cần trục', 'cần cẩu')
_TERMS = re.compile(rf'(?<!\w)(?:{"|".join(_JOINED)})(?!\w)')
_PLAIN_TERMS = re.compile(rf'\b(?:{"|".join(normalize_catalog(term) for term in _JOINED if term != "điện từ")})\b')
# These words describe the document or the reader, not the subject.
_ABOUT_DOCUMENT = re.compile(r'(?<!\w)(?:tài liệu|thư viện|tác giả|chủ đề|hướng dẫn|chuyên ngành|tai lieu|thu vien|tac gia|chu de|huong dan|chuyen nganh)(?!\w)')
_VIETNAMESE_SYLLABLE = re.compile(r'(?:ngh?|nh|gh|gi|kh|ph|qu|th|tr|ch|[bcdghklmnpqrstvx])?[aeiouy]{1,3}(?:ng|nh|ch|[cmnpt])?')


@lru_cache(maxsize=65536)
def _word(word):
    """(folded, its marks, whether it is a filler word) for one word in lower case."""
    return normalize_catalog(word).replace(' ', ''), _spelling(word)[1] + 'đ' * word.count('đ'), word in _FILLERS


def _spelled(text, loose):
    """(word as compared, whether it is foreign), or None for a filler word. "Cơ" folds to the filler "có" and stays a word."""
    text = _ABOUT_DOCUMENT.sub(' và ', unicodedata.normalize('NFC', text).lower())
    text = (_PLAIN_TERMS if loose else _TERMS).sub(lambda term: term[0].replace(' ', ''), normalize_catalog(text) if loose else text)
    return [None if filler or loose and folded in _PLAIN_FILLERS else (folded if loose else (folded, marks), not _VIETNAMESE_SYLLABLE.fullmatch(folded))
            for folded, marks, filler in map(_word, re.findall(r'[^\W_]+(?:\+\+|#)?', text)) if folded]


@lru_cache(maxsize=512)
def _asked(topic, loose):
    return tuple(_spelled(main_topic(repair_search_spacing(topic)), loose))


@lru_cache(maxsize=16384)
def _part_words(part, loose):
    # Headings, collection labels and author names recur across records.
    return tuple(word and word[0] for word in _spelled(part, loose))


@lru_cache(maxsize=4096)
def _held(record, loose):
    """The words of a record and the pairs that stand side by side in one phrase."""
    words, pairs = set(), set()
    for part in re.split(r'[^\w\s+#/-]|\n|\s[-/]\s', unicodedata.normalize('NFC', record)):
        held = _part_words(part, loose) if len(part) <= 128 else _part_words.__wrapped__(part, loose)
        words.update(held)
        pairs.update(itertools.pairwise(held))
    return frozenset(words), frozenset(pairs)


# "Cơ học máy" and "động lực học máy" are about machines, not about machine learning.
_MACHINE_LEARNING = re.compile(r'(?<!cơ )(?<!co )(?<!lực )(?<!luc )(?<!\w)(?:học máy|hoc may)(?!\w)(?! (?:tính|tinh|điện|dien|tàu|tau|móc|moc|nén|nen|cắt|cat|may|bơm|bom|công cụ|cong cu|xây dựng|xay dung)(?!\w))|machine learning', re.IGNORECASE)


def topic_share(topic, book):
    """How much of the topic the record names, from 0 to 1.

    Vietnamese words are written as two or three syllables, so a syllable counts only next to its neighbour: "không gian … quản lý" does
    not name "thời gian". A foreign word such as "blockchain" stands alone and weighs as much as a pair.

    The headings and the summary do not add up: a textbook on signals, filed under "mạng máy tính", whose summary says "lượng tử hóa" is
    not about "máy tính lượng tử".
    """
    marc = book.get('marc') or {}
    filed = '\n'.join(filter(None, (book['title'], book.get('subjects'), marc.get('subjects'), book.get('author'))))
    told = '\n'.join(filter(None, (book['title'], marc.get('summary'), book.get('description'))))
    if _MACHINE_LEARNING.search(topic) and not (_MACHINE_LEARNING.search(filed) or _MACHINE_LEARNING.search(told)):
        return 0.0
    loose = topic.isascii() or book['title'].isascii()
    asked = _asked(topic, loose)
    if not any(asked):
        return 1.0
    score = _share(asked, *_held(filed, loose))
    if score == 1.0 or filed == told:
        return score
    return max(score, _share(asked, *_held(told, loose)))


def _share(asked, words, pairs):
    total = named = 0
    for place, word in enumerate(asked):
        if not word:
            continue
        text, foreign = word
        beside = [] if foreign else [asked[near] for near in (place - 1, place + 1) if 0 <= near < len(asked) and asked[near] and not asked[near][1]]
        before = [(near[0], text) for near in beside if place and near is asked[place - 1]]
        after = [(text, near[0]) for near in beside if place + 1 < len(asked) and near is asked[place + 1]]
        found = any(pair in pairs for pair in before + after) if beside else text in words
        weight = 2 if foreign else 1
        total, named = total + weight, named + (weight if found else 0)
    return named / total


_NAMED = 0.6


# One syllable is also half of other words: "toán" stands in "kế toán" and folds to "an toàn". The records use the longer names.
_ONE_WORD = {
    'toán': ('toán cao cấp', 'toán ứng dụng', 'giải tích'), 'toan': ('toán cao cấp', 'toán ứng dụng', 'giải tích'),
    'lý': ('vật lý',), 'lí': ('vật lý',), 'hóa': ('hóa học',), 'hoá': ('hóa học',), 'sinh': ('sinh học',), 'văn': ('văn học', 'văn hóa'), 'sử': ('lịch sử',), 'địa': ('địa lý',),
    'cầu': ('thiết kế cầu', 'công trình cầu', 'cầu bê tông cốt thép'), 'đường': ('thiết kế đường', 'đường ô tô'), 'cảng': ('cảng biển', 'khai thác cảng'),
    'tàu': ('tàu thủy', 'tàu biển'), 'máy': ('chi tiết máy', 'máy tàu thủy'), 'điện': ('kỹ thuật điện', 'mạch điện'), 'nước': ('cấp thoát nước', 'thủy lực'),
    'nhúng': ('hệ thống nhúng',), 'ai': ('trí tuệ nhân tạo',), 'it': ('công nghệ thông tin',), 'oto': ('ô tô',), 'csdl': ('cơ sở dữ liệu',),
    'iot': ('Internet of Things', 'IoT'),
    'ctdl': ('cấu trúc dữ liệu',), 'xnk': ('xuất nhập khẩu',), 'qtkd': ('quản trị kinh doanh',), 'btct': ('bê tông cốt thép',),
}


def full_names(topic):
    return _ONE_WORD.get(unicodedata.normalize('NFC', topic).strip().lower(), ())


@lru_cache(maxsize=512)
def _wordings(topic):
    """The topic as typed, then the words the catalogue uses for it: "ùn tắc giao thông" for "kẹt xe"."""
    topic = repair_search_spacing(topic)
    names = full_names(topic)
    if names:
        return names
    typed = {folded: word for word, folded in _typed_words(topic)}
    wordings = [topic]
    for text, target in _bilingual_expansion_pairs(normalize_catalog(topic))[0]:
        if target in SPELLED_SYNONYMS and (text == target or not topic.isascii()):
            marks = dict(zip(target.split(), SPELLED_SYNONYMS[target].split(), strict=True))
            text = ' '.join(marks.get(word) or typed.get(word, word) for word in text.split())
        wordings.append(text)
    return tuple(wordings)


def closeness(topic, book):
    """How much of the topic the record names, in the reader's words or in the catalogue's."""
    return max(topic_share(text, book) for text in _wordings(topic))


def names_topic(topic, books):
    """Whether any book shown is about the topic. Same subject in the other language counts."""
    # "Quản trị nhân sự" holds two of the three words of "quản trị mạng", and not the one that matters. A long request rarely stands in a
    # title word for word: half of it is enough.
    size = sum(map(bool, _asked(topic, False)))
    share = 0.7 if size <= 3 else _NAMED if size <= 5 else 0.5
    return any(topic_share(text, book) >= share for text in _wordings(topic) for book in books)


_OPENING = re.compile(r'^(?:(?:giao trinh|bai giang|bai tap|nhap mon|co so|tu hoc|hoc|gioi thieu|can ban ve|dai cuong ve|(?:ky thuat )?lap trinh(?: voi| bang)?|ngon ngu|sach|mon|ve) )+')


_THESIS_TITLE = re.compile(r'(?:khóa luận|khoá luận|luận văn|luận án|đồ án)(?: tốt nghiệp| thạc sĩ| thạc sỹ| tiến sĩ)')


def is_thesis(book):
    """Whether the record is a student's thesis. A handbook on "đồ án nội thất" is not one."""
    marc = book.get('marc') or {}
    filed = _fold_marks('; '.join(filter(None, (book.get('subjects'), marc.get('subjects')))))
    form = re.search(r'dạng tài liệu:\s*(\S+ \S+)', _fold_marks(book.get('description')))
    return bool(re.search(r'\b(?:luận văn|khóa luận|luận án|đồ án tốt nghiệp|thesis)\b', filed) or (form and form[1].startswith('luận án'))
                or _THESIS_TITLE.search(_fold_marks(book['title'])) or 'gvhd' in (book.get('author') or '').lower())


# "Xây dựng" is a field of study here. "Xây dựng chiến lược kinh doanh" only uses the word as a verb.
_BUILT = r'(?:cau|duong|cong trinh|dan dung|nen(?! tang)|mong|mat duong|nha|ham|cang|ben|san bay|thuy|giao thong|cong nghiep|co ban|can ban|do thi|co so ha tang|ket cau)'
_BUILDS = re.compile(rf'^xay dung (?!{_BUILT}\b)\w')


def only_a_verb(topic, title):
    """Whether the title says what was built up, not that it is about construction."""
    return normalize_catalog(topic) == 'xay dung' and bool(_BUILDS.match(normalize_catalog(title)))


def closest_first(topic, books, limit=300):
    """Titles that open with the topic, other titles that name it, records that name it elsewhere, then the rest.

    Books come before theses, and a third edition of one title after the other titles. Otherwise the order stays.
    """
    if len(books) < 2:
        return books
    asked = [(normalize_catalog(text), '' if text.isascii() else _fold_marks(text)) for text in _wordings(topic)]

    def tier(book):
        if only_a_verb(topic, book['title']):
            return 3
        title = normalize_catalog(book['title'])
        starts = (title, _OPENING.sub('', title))
        opened = [place for place, (plain, accented) in enumerate(asked)
                  if any(f'{start} '.startswith(f'{plain} ') for start in starts) and (not accented or book['title'].isascii() or accented in _fold_marks(book['title']))]
        if opened:
            # The words of the reader come before a synonym.
            return 0 if full_names(topic) or opened[0] == 0 else 1
        return 1 if names_topic(topic, [{'title': book['title']}]) else 2 if names_topic(topic, [book]) else 3
    ranked, editions = [], Counter()
    for place, thesis, book in sorted(((tier(book), is_thesis(book), book) for book in books[:limit]), key=lambda found: found[:2]):
        title = normalize_catalog(book['title'])
        editions[title, thesis] += 1
        ranked.append(((place > 1, thesis, place < 2 and editions[title, thesis] > 2, place), book))
    return [book for _, book in sorted(ranked, key=lambda pair: pair[0])] + books[limit:]


def typed_first(query, books, limit=300):
    """For the search page: titles that hold the words as typed first, titles that only share their letters last."""
    if query.isascii() or len(books) < 2:
        return books
    rank = _closeness(query)

    def order(book):
        close = rank(book)
        return 0 if close == 0 else 3 if close == 1 and not book['title'].isascii() else 1 if topic_share(query, {'title': book['title']}) >= _NAMED else 2
    return sorted(books[:limit], key=order) + books[limit:]


def search_topic(state, topic, kind='all'):
    """Books on a topic spelled as typed: records that name it first, those that only share its letters left out."""
    topic = repair_search_spacing(topic)
    names = full_names(topic)
    rows, status = search_books_with_status(state, names[0] if names else topic, kind)
    near = meaning_ids()
    shown = {book['id'] for book in rows}
    # A long title with every word of the topic ranks low, behind short records that carry it as a tag.
    for wording in dict.fromkeys(map(main_topic, _wordings(topic)[:3])):
        titled = [book for book in titles_with_words(state.db, wording, kind) if book['id'] not in shown]
        rows, shown = rows + titled, shown | {book['id'] for book in titled}
    # A synonym has look-alikes of its own: "tiên lượng" is not "tiền lương".
    for wording in _wordings(topic)[:1] if names else _wordings(topic):
        rows = drop_lookalikes(wording, rows)
    plain = main_topic(topic)
    # Every record with "Việt Nam" and one more word comes before the short stories. Search the subject itself as well.
    again = [plain] if normalize_catalog(plain) != normalize_catalog(topic) else []
    if names or not names_topic(topic, [{'title': book['title']} for book in rows[:20]]):
        # The catalogue may only know the subject by another name.
        again += _wordings(plain)[1:3]
    for other in again:
        more, _ = search_books_with_status(state, other, kind)
        shown = {book['id'] for book in rows}
        rows, near = rows + [book for book in drop_lookalikes(other, more) if book['id'] not in shown], near | meaning_ids()
    distinct = {}
    for book in rows:
        # One edition is often recorded once per volume or delivery.
        distinct.setdefault((normalize_catalog(book['title']), book['author'], book['year'], book['kind']), book)
    return closest_first(topic, list(distinct.values())), status, near


def nearest(topic, books, near, limit=300):
    """What may still help when no record names the topic: a part of it, or the same meaning in other words."""
    books = books[:limit]
    if names_topic(topic, books):
        # Some records do name it, so the ones that hold only a part of it are left out.
        named = [book for book in books if names_topic(topic, [book])]
        # A book close in meaning fills a short list. Next to several that name the topic it only distracts.
        return named if len({normalize_catalog(book['title']) for book in named}) >= 3 else [book for book in books if book['id'] in near or book in named]
    wordings = _wordings(topic)
    return [book for book in books if book['id'] in near or any(topic_share(text, book) >= 0.4 for text in wordings)]


_FOREIGN_WORK = re.compile(r'\b(?:truyen|tieu thuyet|tho|van hoc|kich|tac pham)\b.*\b(?:nuoc ngoai|the gioi|phuong tay|chau au|trung quoc|nhat ban|nhat|han quoc|nga|phap|my|anh)$')


def origin_note(topic):
    """The catalogue files every novel under "Văn học", whichever country it comes from."""
    return (' Danh mục không ghi tác phẩm là của Việt Nam hay nước ngoài, nên bạn xem tên tác giả trên thẻ.'
            if _FOREIGN_WORK.search(normalize_catalog(topic)) else '')


def drop_lookalikes(query, books, limit=50):
    """Remove books that match only once the accents are gone, such as "cảm biến" for "cắm hoa".

    Books found by meaning or by a synonym share few letters with the query, so they stay.
    """
    acronym = query.strip()
    if re.fullmatch(r'[A-Z]{2,5}', acronym):
        # "BOT" is a kind of contract and "bột" is powder.
        named = [book for book in books if re.search(rf'(?<!\w){acronym}(?!\w)', f"{book['title']} {book.get('subjects') or ''} {book.get('description') or ''}")]
        return named or books
    typed = [(normalize_catalog(word).replace(' ', ''), word) for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', main_topic(query)).lower())]
    wanted = {folded: word for folded, word in typed if folded and folded not in CONTENT_NOISE}
    if not wanted or all(word.isascii() for word in wanted.values()):
        return books

    def lookalike(book):
        marc = book.get('marc') or {}
        text = ' '.join(filter(None, (book['title'], book.get('subjects'), book.get('description'),
                                      marc.get('subjects'), marc.get('summary'))))
        spelled = {}
        for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower()):
            spelled.setdefault(normalize_catalog(word).replace(' ', ''), set()).add(word)
        plain_record = book['title'].isascii()
        hits = [folded for folded in wanted if folded in spelled]
        if len(hits) < 0.75 * len(wanted):
            return False
        # A word typed without accents may stand for any spelling, so it proves less.
        true = sum(
            1 if any(_spelling(wanted[f]) == _spelling(found) or (plain_record and found.isascii()) for found in spelled[f])
            else 0.3 if wanted[f].isascii() else 0
            for f in hits
        )
        return true < 0.5 * len(hits)

    # "Kinh tế vi mô" is a different subject from "kinh tế vĩ mô", so it follows the rest.
    rank = _closeness(query)
    kept = [book for book in books[:limit] if not lookalike(book)]
    return sorted(kept, key=lambda book: rank(book) == 1 and not book['title'].isascii()) + books[limit:]


def _closeness(topic):
    """Rank a title holding the topic as typed above one that only shares its letters."""
    accented = _fold_marks(topic)
    plain = normalize_catalog(topic)
    typed_accents = not accented.isascii()

    def rank(book):
        title = book['title']
        if typed_accents and re.search(rf'(?<!\w){re.escape(accented)}(?!\w)', _fold_marks(title)):
            return 0
        if f' {plain} ' in f' {normalize_catalog(title)} ':
            return 1 if typed_accents else 0
        return 2
    return rank


def covers_topic(topic, book):
    """Whether the title or subjects hold nearly every word of the topic."""
    wanted = set(normalize_catalog(topic).split()) - CONTENT_NOISE
    held = set(normalize_catalog(f"{book['title']} {book.get('subjects') or ''}").split())
    return bool(wanted) and len(wanted & held) >= 0.75 * len(wanted)


def find_topic_books(state, request):
    """Return (books shown, how many are close matches, extra kinds shown, semantic status)."""
    rows, status, near = search_topic(state, request.topic, request.kind)
    if not names_topic(request.topic, rows[:300]):
        rows = nearest(request.topic, rows, near)
    rank = _closeness(request.topic)
    if request.year:
        rows = [b for b in rows if (book_year(b) >= request.year if request.since else book_year(b) == request.year)]
    ranked = sorted(rows, key=rank)
    close = [book for book in ranked if rank(book) < 2]
    pool = close or ranked
    chosen, related = pool, []
    if request.words:
        chosen = [book for book in ranked if is_kind(book, request.label, request.words)]
        near = [book for book in chosen if rank(book) < 2]
        chosen = near or chosen
        if len(chosen) < LIMIT and request.label in _THESES:
            others = tuple(word for word in _THESES if word not in request.words)
            shown = {book['id'] for book in chosen}
            related = [book for book in pool if book['id'] not in shown and is_kind(book, '', others)]
        if not chosen and not related and request.label in _THESES:
            # Many records of the digital library do not say what kind of thesis they are.
            related = [book for book in pool if book['kind'] == 'digital' and covers_topic(request.topic, book)]
    if request.exam:
        practice = re.compile(r'\b(?:on tap|on thi|de cuong|luyen|de thi|bai tap|test|tests|practice|trac nghiem)\b')
        chosen = sorted(chosen, key=lambda book: (
            not practice.search(normalize_catalog(book['title'])), reads_on_site(book)))
    if request.newest:
        # Without a close title the tail of the list is weak, so only its best rows may move up.
        chosen = sorted(chosen if close else chosen[:20], key=book_year, reverse=True)
        related = sorted(related, key=book_year, reverse=True)
    distinct, titles = [], set()
    for book in chosen + related:
        # The same thesis is often recorded once per volume or once on paper and once online.
        key = (normalize_catalog(book['title']), book['kind'])
        if key not in titles:
            titles.add(key)
            distinct.append(book)
    shown = distinct[:LIMIT]
    own = {book['id'] for book in chosen}
    return shown, len(chosen), [book for book in shown if book['id'] not in own], status


def describe(request, books, total, extra):
    """One or two sentences saying what the list holds and what the reader may do with it."""
    name = request.label or ('tài liệu số' if request.kind == 'digital' else 'tài liệu')
    own = len(books) - len(extra)
    period = f' {"từ" if request.since else ""} năm {request.year}'.replace('  ', ' ') if request.year else ''
    if own and request.newest:
        lead = f'Đây là {own} {name} mới nhất về **{request.topic}**{period}'
    elif own and not names_topic(request.topic, books):
        lead = f'Mình chưa thấy {name} nào có tên hoặc chủ đề đúng với **{request.topic}**{period}. Đây là {own} {name} gần nhất, có thể chưa đúng ý bạn'
    elif own:
        more = total > own
        lead = (f'Đây là {own} {name} phù hợp nhất về **{request.topic}**{period}' if more else
                f'Mình tìm được {own} {name} về **{request.topic}**{period}')
    else:
        lead = f'Chưa có biểu ghi nào ghi rõ là {name} về **{request.topic}**{period}. Đây là {len(books)} tài liệu gần nhất'
    if own and extra:
        lead += f', kèm {len(extra)} đề tài tốt nghiệp cùng chủ đề'
    years = [year for book in books if (year := book_year(book))]
    if len(years) > 1 and min(years) != max(years):
        lead += f', xuất bản từ {min(years)} đến {max(years)}'
    notes = []
    if any(reads_on_site(book) for book in books):
        notes.append('Bản có nhãn **Đọc tại thư viện** không cho mượn về nhà.')
    if any(book['kind'] == 'digital' for book in books):
        notes.append('Bản số mở được từ thẻ tài liệu, tùy quyền truy cập của bạn.')
    if any(book['kind'] != 'digital' and not reads_on_site(book) for book in books):
        notes.append('Bấm vào thẻ sách để xem chi tiết hoặc đăng ký mượn.')
    if request.label in ('bài báo', 'tạp chí'):
        notes.append('Cần thêm bài báo, bạn tìm trên VJOL hoặc tạp chí JTST của trường.')
    return f'{lead}.' + (f'\n\n{" ".join(notes)}' if notes else '')
