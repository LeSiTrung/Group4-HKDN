"""Questions about one book whose title is typed without quotation marks, and bare titles or topics.

"Tóm tắt cuốn giáo trình lập trình python" and "Cơ học kết cấu còn mấy cuốn" name a record. The catalogue decides
where the title ends: a question is only read this way when the words between are the title of a real record.
"""
import re
import unicodedata

from .catalog import (
    CONTENT_NOISE,
    _bilingual_expansion_pairs,
    normalize_catalog,
    search_books_with_status,
    search_local,
)
from .topic_request import (
    _closeness,
    _folded,
    _spelling,
    _typed_words,
    covers_topic,
    drop_lookalikes,
)

_WHO = r'(?:toi|minh|em|e|to)'
_LEAD = rf'(?:(?:cho|xin|hay|giup|vui long|ban|ad|{_WHO}|hoi|biet|xem|muon|can|voi|la|thu vien|oi) )*'
_NOUN = r'(?:(?:cuon|quyen|sach|tai lieu|bo)(?: (?:sach|tai lieu))? )?'
_ENDING = r'(?: (?:a|ah|vay|the|nhi|nhe|nha|voi|giup|ban|ad|em|minh))*'
_KEPT = r'(?:(?:trong|o|tai) (?:thu vien|truong)(?: uth)? )?'
_ASKED = tuple((attribute, re.compile(rf'^{_LEAD}{pattern}{_ENDING}$')) for attribute, pattern in (
    ('citation', rf'(?:(?:cach|tao|ghi|lay|viet) )*(?:trich dan|trich nguon) (?:cho )?{_NOUN}(?P<title>.+?)(?: (?:theo|kieu|chuan|bang|dang))*(?: (?:apa|ieee|mla|chicago|harvard)(?: 7)?)*'),
    ('author', rf'(?:ai (?:la tac gia(?: cua)?|viet|bien soan|la nguoi viet)|(?:ten )?(?:tac gia|nguoi viet)(?: cua)?) {_NOUN}(?P<title>.+?)(?: (?:la ai|ten gi|la gi|la nguoi nao))?'),
    ('author', rf'{_NOUN}(?P<title>.+?) (?:(?:la )?(?:do|cua) (?:ai|tac gia nao|nguoi nao)(?: (?:viet|bien soan|sang tac))?|ai (?:viet|bien soan)|tac gia (?:la )?(?:ai|nguoi nao|nao))'),
    ('publisher', rf'(?:nha xuat ban|nxb)(?: cua)? {_NOUN}(?P<title>.+?)(?: (?:la gi|nao|la nha nao))?'),
    ('publisher', rf'{_NOUN}(?P<title>.+?) (?:(?:cua|do|thuoc) )?(?:nha xuat ban|nxb) (?:nao|gi)(?: (?:in|xuat ban|phat hanh))?'),
    ('year', rf'nam xuat ban(?: cua)? {_NOUN}(?P<title>.+?)(?: (?:la nam nao|la gi|nao))?'),
    ('year', rf'{_NOUN}(?P<title>.+?) (?:duoc )?(?:xuat ban|in|ra)(?: (?:tu|vao|hoi))? (?:nam nao|khi nao|nam may|bao gio)'),
    ('isbn', rf'(?:ma )?(?:so )?isbn(?: cua)? {_NOUN}(?P<title>.+?)(?: (?:la gi|la bao nhieu))?'),
    ('isbn', rf'{_NOUN}(?P<title>.+?) (?:co )?(?:ma )?(?:so )?isbn (?:la )?(?:gi|bao nhieu|may)'),
    ('shelf', rf'(?:vi tri(?: ke)?|(?:ma|ky hieu)(?: xep gia)?|chi so (?:ddc|phan loai))(?: cua)? {_NOUN}(?P<title>.+?)(?: (?:o dau|la gi))?'),
    ('shelf', rf'{_NOUN}(?P<title>.+?) (?:(?:nam|de|xep|dat|thi|dang) )*(?:(?:o|tai) )?(?:(?:ke|khu|kho|tang|vi tri|cho|phong) nao|dau)(?: {_KEPT.strip()})?'),
    ('shelf', rf'(?:tim|lay) {_NOUN}(?P<title>.+?) (?:o|tai) (?:ke nao|khu nao|kho nao|cho nao)'),
    ('summary', rf'(?:tom tat|tom luoc|noi dung(?: chinh)?(?: cua)?|gioi thieu(?: so)?(?: ve)? noi dung(?: cua)?)(?: noi dung)?(?: cua)? {_NOUN}(?P<title>.+?)(?: (?:la gi|co gi|noi gi|ve gi))?'),
    ('summary', rf'{_NOUN}(?P<title>.+?) (?:(?:noi|viet|day|hoc)(?: ve)? (?:(?:nhung |cai )?gi|(?:nhung )?noi dung gi)|co (?:nhung )?noi dung (?:gi|nao)|noi dung (?:la )?gi)'),
    ('audience', rf'{_NOUN}(?P<title>.+?) (?:danh cho|phu hop(?: voi)?|dung cho) (?:ai|doi tuong nao|nganh nao)'),
    ('availability', rf'{_NOUN}(?P<title>.+?) (?:(?:hien|bay gio|hien tai|thi|thu vien|o thu vien) )*(?:con|co)(?: lai)?(?: tat ca)? (?:may|bao nhieu) (?:cuon|ban|quyen)(?: (?:khong|de muon|cho muon|muon duoc))?'),
    ('availability', r'(?:con|co) (?:may|bao nhieu) (?:cuon|ban|quyen)(?: sach)? (?P<title>.+?)'),
))
_POINTER = re.compile(r'^(?:nay|do|kia|ay|so \d+|thu \w+|dau(?: tien)?|cuoi(?: cung)?|tren|duoi|khac|nao|gi|ai|toi|minh|em)\b|\b(?:nay|kia|so \d+|vua roi|o tren)$')
_VOLUME = re.compile(r'\s[:;=/.]\s')


def _names(book):
    """The full title, and the title without its subtitle or volume note."""
    title = book['title']
    return {normalize_catalog(title), normalize_catalog(_VOLUME.split(title)[0])}


def find_titles(state, topic, *, prefix=True):
    """Records whose title is exactly the typed words, or starts with them. Never a fuzzy match."""
    plain = normalize_catalog(topic)
    if len(plain) < 3 or not set(plain.split()) - CONTENT_NOISE:
        return []
    rows = search_local(state.db, topic, field='title', fuzzy=False)
    exact = [book for book in rows if plain in _names(book)]
    if not exact and prefix and len(plain.split()) >= 2:
        exact = [book for book in rows if normalize_catalog(book['title']).startswith(plain + ' ')]
    if not topic.isascii():
        # "Kinh tế vi mô" is not "kinh tế vĩ mô".
        rank = _closeness(topic)
        exact = [book for book in exact if rank(book) == 0 or book['title'].isascii()]
    return exact


def parse_title_question(question):
    """Yield (attribute, words typed as the title) for every reading of the question."""
    if len(question) > 260 or '\n' in question.strip() or '://' in question or question.count('?') > 1 or re.search(r'["“”«»]', question):
        return
    pairs = _typed_words(question)
    text = _folded(pairs)
    for attribute, pattern in _ASKED:
        match = pattern.match(text)
        if not match or _POINTER.search(match['title']):
            continue
        first = text[:match.start('title')].count(' ')
        size = len(match['title'].split())
        yield attribute, ' '.join(word for word, _ in pairs[first:first + size])


def titled_books(state, question):
    """Return (attribute, books) when the question names a title this catalogue holds."""
    for attribute, topic in parse_title_question(question):
        books = find_titles(state, topic)
        if not books and re.match(r'(?i)(?:sách|sach|giáo trình|giao trinh)\s', topic):
            books = find_titles(state, topic.split(maxsplit=2 if topic.lower().startswith('gi') else 1)[-1], prefix=False)
        if books:
            return attribute, books
    return None, []


# --- "Có bao nhiêu cuốn về logistics" counts titles, not a house rule. ---
_COUNT = re.compile(
    rf'^{_LEAD}(?:hien )?(?:co|con)(?: (?:tat ca|tong cong|khoang|duoc))* (?:bao nhieu|may) (?:dau |nhan de |cuon |quyen )?(?P<kind>sach|tai lieu|giao trinh|luan van|cuon|quyen|dau sach)?(?: sach)?'
    rf' ?(?:(?:ve|noi ve|chu de|nganh|mon|thuoc nganh|cua nganh|lien quan den|day|viet ve) )+(?P<topic>.+?)(?: {_KEPT.strip()})?{_ENDING}$')


def parse_count_question(question):
    pairs = _typed_words(question)
    match = _COUNT.match(_folded(pairs)) if len(question) <= 160 else None
    if not match or _POINTER.search(match['topic']):
        return ''
    text = _folded(pairs)
    first = text[:match.start('topic')].count(' ')
    return ' '.join(word for word, _ in pairs[first:first + len(match['topic'].split())])


def count_titles(state, topic):
    """Records that hold the topic as a phrase in the title or subjects, best titles first."""
    phrase, rank = f' {normalize_catalog(topic)} ', _closeness(topic)
    rows = drop_lookalikes(topic, search_local(state.db, topic, fuzzy=False), limit=5000)
    held = [book for book in rows if phrase in f" {normalize_catalog(book['title'])} " or phrase in f" {normalize_catalog(book.get('subjects') or '')} "]
    return periodicals_last(topic, sorted(held, key=rank))


# --- A bare title or topic: "harry potter", "tiểu thuyết", "co hoc ket cau tap 2". ---
_ASKING = frozenset((  # noqa: SIM905
    'gì nào ai sao đâu mấy bao không ko chưa được dc tôi mình em bạn hãy nên phải làm bị rồi đi hả nhỉ với cho giúp cảm ơn chào '
    'help hello test ok yes no what how when where who why can do does is are please').split())
_ASKING_PLAIN = re.compile(
    r'\b(?:gi|nao|sao|dau|bao nhieu|bao lau|bao gio|khi nao|khong|ko|chua|duoc|dc|toi|em|ban|roi|lam sao|giup|cam on|chao|what|how|when|where|who|why|can|do|does|is|are|please|help|hello|test)\b')


def _asks(question, plain):
    """Whether the words form a question. "Máy" in "mạng máy tính" is not "mấy"."""
    words = [word.lower() for word, _ in _typed_words(question)]
    if not question.isascii():
        return any(word in _ASKING for word in words)
    return bool(_ASKING_PLAIN.search(plain))


def bare_topic_books(state, question):
    """Search for a short noun phrase. Return the books only when the catalogue really holds the words."""
    topic = re.sub(r'(?i)^(?:(?:cuốn|quyển|cuon|quyen|sách|sach|tài liệu|tai lieu|về)\s+)+(?=\S)', '', ' '.join(word for word, _ in _typed_words(question)))
    plain = normalize_catalog(topic)
    if not 1 <= len(plain.split()) <= 12 or len(plain) < 3 or _asks(topic, plain) or not set(plain.split()) - CONTENT_NOISE:
        return topic, []
    exact = find_titles(state, topic, prefix=False)
    rows = drop_lookalikes(topic, search_books_with_status(state, topic)[0])
    rank, phrase = _closeness(topic), f' {plain} '
    named = [book for book in rows if rank(book) < 2]
    # The catalogue tags every thesis with its field, so a tag alone is the weakest sign.
    tagged = [book for book in rows if rank(book) == 2 and phrase in f" {normalize_catalog(book.get('subjects') or '')} "]
    close = sorted(named, key=rank) + tagged
    if not close and len(plain.split()) > 1:
        close = [book for book in rows if covers_topic(topic, book)]
    shown = {book['id'] for book in exact}
    return topic, exact + [book for book in close if book['id'] not in shown]


def named_books(state, topic, author=False):
    """Records that hold the words side by side, spelled as typed, in the title or, if asked, as an author's name."""
    rank, plain = _closeness(topic), normalize_catalog(topic)
    found = [book for book in search_local(state.db, topic, field='title', fuzzy=False)
             if rank(book) == 0 or (rank(book) == 1 and book['title'].isascii())]
    if author and len(plain.split()) >= 2:
        spelled = [_typed_words(topic), topic.isascii()]
        for book in search_local(state.db, topic, field='author', fuzzy=False):
            names = [name.strip() for name in re.split(r'[;,]|\(.*?\)', book['author'] or '')]
            if any(normalize_catalog(name) == plain and (spelled[1] or _typed_words(name.lower()) == _typed_words(topic.lower())) for name in names):
                found.append(book)
    return list({book['id']: book for book in found}.values())


def holds_topic(topic, book):
    """Whether the record really names the topic, spelled as typed: "khủng long" is not "khung … long"."""
    def spelled(text):
        return [(normalize_catalog(word).replace(' ', ''), _spelling(word))
                for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower())]

    wanted = [pair for pair in spelled(topic) if pair[0] and pair[0] not in CONTENT_NOISE]
    if not wanted:
        return True
    title = ' '.join((book['title'], book.get('subjects') or '', (book.get('marc') or {}).get('subjects') or '', book.get('author') or ''))
    held = spelled(f"{title} {book.get('description') or ''}")
    plain_topic, plain_record = topic.isascii(), title.isascii()

    def same(want, found):
        return want[0] == found[0] and (plain_topic or plain_record or want[1] == found[1])

    size = len(wanted)
    if any(all(same(*pair) for pair in zip(wanted, held[start:start + size], strict=True)) for start in range(len(held) - size + 1)):
        return True
    named = spelled(title)
    hits = sum(any(same(want, found) for found in named) for want in wanted)
    return hits >= 0.75 * size if size > 2 else False


def names_topic(topic, books):
    """Whether any book shown is about the topic. Same subject in the other language counts."""
    wordings = [topic, *(text for text, _ in _bilingual_expansion_pairs(normalize_catalog(topic))[0])]
    return any(holds_topic(text, book) for text in wordings for book in books)


_READERS = re.compile(r'\b(?:danh|dung|su dung|viet|bien soan) cho\b.*|\bcho (?:sinh vien|hoc vien|he|nganh|khoi)\b.*')


def is_periodical(book):
    return bool(re.search(r'Dạng tài liệu:\s*Báo tạp chí', book.get('description') or '') or normalize_catalog(book.get('subjects') or '').startswith('tap chi'))


def periodicals_last(question, books):
    """A yearly run of one journal would fill the list for "sách kế toán". Books come first unless a journal was asked for."""
    if re.search(r'\b(?:tap chi|bao|journal|magazine|ban tin)\b', normalize_catalog(question)):
        return books
    others = [book for book in books if not is_periodical(book)]
    return others + [book for book in books if is_periodical(book)] if len(others) >= 3 else books


def subject_first(topic, books):
    """A title that names the topic only as its readers ("Dành cho khối Quản trị kinh doanh") follows the books about it."""
    phrase = f' {normalize_catalog(topic)} '

    def for_readers(book):
        title = f" {normalize_catalog(book['title'])} "
        return phrase in title and phrase not in f" {_READERS.sub('', title.strip())} "
    return sorted(books, key=for_readers)
