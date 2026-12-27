"""Questions about one book whose title is typed without quotation marks, and bare titles or topics.

"Tóm tắt cuốn giáo trình lập trình python" and "Cơ học kết cấu còn mấy cuốn" name a record. The catalogue decides
where the title ends: a question is only read this way when the words between are the title of a real record.
"""
import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass

from .asked_subject import bare_subject
from .book_wording import STUDY_LANGUAGES, STUDY_LEVELS
from .catalog import (
    CONTENT_NOISE,
    _get_catalog_revision,
    _normalized_metadata,
    normalize_catalog,
    public_books_by_ids,
    search_local,
)
from .catalog_tables import Table
from .topic_request import (
    _closeness,
    _folded,
    _spelling,
    _typed_words,
    _word,
    drop_lookalikes,
    names_topic,
    search_topic,
)

_WHO = r'(?:toi|minh|em|e|to)'
_LEAD = rf'(?:(?:cho|xin|hay|giup|vui long|ban|ad|{_WHO}|hoi|biet|xem|muon|can|voi|la|thu vien|oi) )*'
_NOUN = r'(?:(?:cuon|quyen|sach|tai lieu|bo)(?: (?:sach|tai lieu))? )?'
_ENDING = r'(?: (?:a|ah|vay|the|nhi|nhe|nha|voi|giup|ban|ad|em|minh))*'
_KEPT = r'(?:(?:trong|o|tai) (?:thu vien|truong)(?: uth)? )?'
_ASKED = tuple((attribute, re.compile(rf'^{_LEAD}{pattern}{_ENDING}$')) for attribute, pattern in (
    ('citation', rf'(?:(?:cach|tao|ghi|lay|viet) )*(?:trich dan|trich nguon) (?:(?:theo|kieu|chuan|apa|ieee|7|giup|cho|ho|{_WHO}) )*{_NOUN}(?P<title>.+?)(?: (?:theo|kieu|chuan|bang|dang))*(?: (?:apa|ieee|mla|chicago|harvard)(?: 7)?)*'),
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
_VOLUME = re.compile(r'\s*[:;]\s|\s[=/.]\s|\s\(')


def _names(book):
    """The full title, and the title without its subtitle or volume note."""
    title = book['title']
    return {_normalized_metadata(title), _normalized_metadata(_VOLUME.split(title, maxsplit=1)[0])}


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


def _read_titles(db_factory, steps):
    """Record numbers by folded title, so an ordinary question costs one lookup."""
    with db_factory() as db:
        rows = db.execute('SELECT id,title FROM books WHERE published=TRUE ORDER BY id').fetchall()
    known, holders = {}, {}
    for row in steps(rows):
        for name in _names(row):
            known.setdefault(name, []).append(row['id'])
    known.pop('', None)
    names = sorted(known)
    for place, name in enumerate(steps(names)):
        for word in set(name.split()):
            holders.setdefault(word, []).append(place)
    return names, holders, known


_TITLES = Table('titles', _read_titles, large=lambda held: len(held[0]) > 3000, pause=5)


def title_words(state):
    """Every folded title, where each word stands in that list, and the record numbers of a title."""
    return _TITLES.get(state.db, _get_catalog_revision(state.db))


def _titles(state):
    names, _, known = title_words(state)
    return known, names


def warm_titles(state):
    """Read every title once at startup, so the first reader's question does not wait for it."""
    title_words(state)


def _starting_with(names, title):
    """Folded titles that go on after these words: "Nghị định số 71" for "Nghị định số 71/2012/NĐ-CP"."""
    first = bisect_left(names, title + ' ')
    return [name for name in names[first:first + 40] if name.startswith(title + ' ')]


def is_known_title(state, title):
    return normalize_catalog(title) in _titles(state)[0]


def without_known_title(state, question):
    """The question with a real quoted title cut out, so words inside the title are not read as search conditions."""
    quoted = re.search(r'["“«]([^"“”«»]{3,})["”»]', question)
    return question.replace(quoted[0], ' ') if quoted and is_known_title(state, quoted[1]) else question


def exactly_named(state, question):
    """Records for "Tìm sách Phi lý trí": the words after the noun are a title, or four or more of its first words."""
    asked = _ASKS_FOR.match(question)
    title = asked['title'].strip().strip('"“”«»') if asked else ''
    words = len(title.split())
    if words < 2 or len(title) > 300 or (words < 4 and not is_known_title(state, title)):
        return []
    return find_titles(state, re.sub('["“”«»]', ' ', title), prefix=words >= 4)


_ASKS_FOR = re.compile(
    r'^\s*(?:(?:tìm|tim|kiếm|kiem|cho|giúp|giup|mình|minh|tôi|toi|em|cần|can|muốn|muon|đọc|doc|xem|có|co|cuốn|cuon|quyển|quyen|theo nhan đề|theo nhan de|nhan đề|nhan de|tên|ten)\s+)*'
    r'(?:(?:sách|sach|tài liệu|tai lieu|luận văn|luan van|khóa luận|khoá luận|khoa luan|đồ án|do an|giáo trình|giao trinh|cuốn|cuon|quyển|quyen)\s+)?(?P<title>.+?)\s*[.?!]*\s*$',
    re.IGNORECASE | re.DOTALL)


_WORD = re.compile(r'(?:[^\W_]|[+#])+')
_CJK = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]{4,}')
# Words that may stand around a title. Anything else ("tiếng Anh", "từ 2015", "cho người mới", "ai đang mượn")
# adds a condition or another request, which the usual rules read.
_AROUND = frozenset((  # noqa: SIM905
    'cho xin hay vui long minh em toi ban e ad oi a ah nhe nha di giup ho voi duoc dc the vay cam on thanks gap roi chua nhi luon nua '
    'hoi biet thu vien truong o trong tai day co con khong ko k la gi nao may bao nhieu tim kiem can muon doc xem lay mua '
    'cuon quyen sach giao trinh tai lieu luan van an khoa do ebook book bo ten nhan de nay do trang so nam xuat ban in tac gia ai viet nguoi '
    'bien soan cua nha nxb isbn ke dau vi tri nam ma xep ky hieu trich dan theo kieu chuan apa ieee mla tom tat noi dung gioi thieu san online truc tuyen '
    'pdf giong tuong tu ngon ngu tieng hien gio thong tin chi tiet the nao ra sao').split())
_ABOUT_LIBRARY = re.compile(r'\b(?:thu vien|opac|tai khoan|mat khau)\b')
_SECOND_REQUEST = re.compile(r'\bcho (?:toi|minh|em) biet\b|\b(?:cuon|quyen) (?:dau tien|thu (?:nhat|hai|ba|\d)|so \d)\b')
_ASKS_ABOUT = re.compile(
    r'\b(?:tac gia|ai (?:viet|la|bien soan)|nguoi viet|nha xuat ban|nxb|nam (?:nao|may|xuat ban)|xuat ban|isbn|ke|o dau|vi tri|nam o|ma xep|ky hieu|'
    r'trich dan|apa|ieee|mla|tom tat|noi dung|noi ve|gioi thieu|bao nhieu|may (?:cuon|ban|trang)|so trang|muon|san|online|truc tuyen|tai (?:ve|duoc|xuong)|'
    r'giong|tuong tu|ngon ngu|tieng gi|danh cho|phu hop|gia han|tra|giu|dat|pdf)\b|\bcon\b.*\b(?:khong|k|ko|chua)\b')


@dataclass(frozen=True)
class TypedTitle:
    """A real title found inside a question: its records, and the question with "này" in place of the title."""

    title: str
    books: list
    rest: str
    quoted: str

    @property
    def asks(self):
        return bool(_ASKS_ABOUT.search(normalize_catalog(self.rest)))


def typed_title(state, question):
    """Find the longest real title typed in a question, so the words inside it are not read as part of the request.

    Long titles hold "và", "của", "phi", "từ năm 2015 đến 2018" or "thu phí". Short quoted titles are left out: other
    rules already read them, together with the conditions around them.
    """
    if len(question) > 700 or '://' in question or (len(question) < 10 and not _CJK.search(question)):
        return None
    question = unicodedata.normalize('NFC', question)
    known, names = _titles(state)
    foreign = _CJK.search(question)
    if foreign:
        with state.db() as db:
            rows = db.execute('SELECT id FROM books WHERE published=TRUE AND title LIKE ? ORDER BY id LIMIT 5', (f'%{foreign[0]}%',)).fetchall()
        books = _records(state, [row['id'] for row in rows])
        return TypedTitle(foreign[0], books, question.replace(foreign[0], ' này'), question) if books else None
    quoted = re.search(r'["“«](.{3,})["”»]', question, re.DOTALL)
    whole = quoted and normalize_catalog(quoted[1])
    if quoted and (whole in known or len(whole.split()) >= 6 and _starting_with(names, whole)):
        if len(quoted[1]) <= 180 and quoted[0] != question.strip() and not re.search('[_"“”«»]', quoted[1]):
            return None
        start, end = quoted.span()
        title = quoted[1].strip()
    else:
        words = [(match.start(), match.end(), normalize_catalog(match[0])) for match in _WORD.finditer(question)]
        span = _longest_title(words, known, names, question)
        if not span:
            return None
        start, end = words[span[0]][0], words[span[1] - 1][1]
        title = question[start:end]
    plain = normalize_catalog(title)
    numbers = known.get(plain) or [number for name in _starting_with(names, plain) for number in known[name]]
    found = _records(state, numbers)
    # "Kinh tế vi mô" is not "kinh tế vĩ mô", but a missing accent somewhere in a long title is only a slip.
    books = [book for book in found if _spelled_alike(title, book['title'])] or (found if len(title.split()) >= 8 else [])
    if not books:
        return None
    # The record with just this title goes before its volumes: "Nguyên lý máy", then "Nguyên lý máy . Tập 1".
    books.sort(key=lambda book: normalize_catalog(book['title']) != plain)
    before = question[:start].rstrip(' "“«')
    if re.search(r'(?:nxb|nhà xuất bản|nha xuat ban)\.?$', before, re.IGNORECASE):
        return None  # "Sách của NXB Giao thông vận tải" names a publisher.
    this = 'này' if re.search(r'(?:cuốn|cuon|quyển|quyen|sách|sach)$', before, re.IGNORECASE) else 'cuốn này'
    after = question[end:].lstrip('"”»')
    return TypedTitle(title, books, f'{before} {this}{after}'.strip(), f'{before} "{title}"{after}'.strip())


def _records(state, numbers):
    found = public_books_by_ids(state.db, numbers[:40])
    return [found[number] for number in numbers[:40] if number in found]


def _spelled_alike(typed, title):
    """"Kinh tế vi mô" is not "Kinh tế vĩ mô". Words typed without accents match either."""
    pairs = zip(_WORD.findall(typed), _WORD.findall(unicodedata.normalize('NFC', title)), strict=False)
    return typed.isascii() or title.isascii() or all(_spelling(a.lower()) == _spelling(b.lower()) for a, b in pairs)


def _longest_title(words, known, names, question):
    count = len(words)
    for size in range(min(count, 90), 0, -1):
        for start in range(count - size + 1):
            title = ' '.join(word for _, _, word in words[start:start + size])
            before = words[start - 1][2] if start else ''
            named = before in ('cuon', 'quyen')
            # Part of a title counts after a noun, or when a long one is all that was typed.
            part = size >= 3 if named else size >= 4 if before == 'sach' else size >= 6 and size == count
            if title not in known and not (part and _starting_with(names, title)):
                continue
            # A few words are a topic as well as a title: "sách về quản trị chuỗi cung ứng".
            if size < (3 if before == 'sach' else 4) and not named and '_' not in question[words[start][0]:words[start + size - 1][1]]:
                continue
            around = [word for _, _, word in words[:start] + words[start + size:]]
            if not _AROUND.issuperset(around) or re.search(r'\bai muon\b', ' '.join(around)):
                continue
            # Eight words that match a real title are that title, even with "thư viện" among them.
            if _SECOND_REQUEST.search(title) or _ABOUT_LIBRARY.search(title) and not named and size < min(count, 8):
                continue
            return start, start + size
    return None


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
            if attribute == 'citation':
                # Prefer the complete title over volumes or subtitles sharing its prefix.
                books = [b for b in books if normalize_catalog(b['title']) == normalize_catalog(topic)] or books
            return attribute, books
    return None, []


# --- "Có bao nhiêu cuốn về logistics" counts titles, not a house rule. ---
_COUNT = re.compile(
    rf'^{_LEAD}(?:hien )?(?:co|con)(?: (?:tat ca|tong cong|khoang|duoc))* (?:bao nhieu|may) (?:dau |nhan de |cuon |quyen )?(?P<kind>sach|tai lieu|giao trinh|luan van|cuon|quyen|dau sach)?(?: sach)?'
    rf' ?(?:(?:ve|noi ve|chu de|nganh|mon|thuoc nganh|cua nganh|lien quan den|day|viet ve) )+(?P<topic>.+?)(?: {_KEPT.strip()})?{_ENDING}$')


# "Có bao nhiêu sách python": without "về" the topic must be a subject, not "được mượn" or "trong thư viện".
_COUNT_BARE = re.compile(
    rf'^{_LEAD}(?:hien )?(?:co|con)(?: (?:tat ca|tong cong|khoang|duoc))* (?:bao nhieu|may) (?:(?:cuon|quyen|dau) )?(?:sach|tai lieu|giao trinh|luan van|nhan de) (?P<topic>.+?)(?: {_KEPT.strip()})?{_ENDING}$')


def parse_count_question(question):
    pairs = _typed_words(question)
    match = _COUNT.match(_folded(pairs)) if len(question) <= 160 else None
    if not match and len(question) <= 160 and (match := _COUNT_BARE.match(_folded(pairs))):
        first = _folded(pairs)[:match.start('topic')].count(' ')
        topic = ' '.join(word for word, _ in pairs[first:first + len(match['topic'].split())])
        return topic if bare_subject(topic) == topic and not re.match(r'(?i)(?:tiếng|tieng)\b', topic) else ''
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
    rows = search_topic(state, topic)[0]
    rank, phrase = _closeness(topic), f' {plain} '
    # "Số đỏ" is not "sơ đồ": other accents name another thing, unless one side was typed without any.
    named = [book for book in rows if rank(book) == 0 or rank(book) == 1 and (topic.isascii() or book['title'].isascii())]
    # The catalogue tags every thesis with its field, so a tag alone is the weakest sign.
    tagged = [book for book in rows if rank(book) == 2 and phrase in f" {normalize_catalog(book.get('subjects') or '')} "]
    close = sorted(named, key=rank) + tagged
    if not close and len(plain.split()) > 1:
        close = [book for book in rows[:300] if names_topic(topic, [book])]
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


def holds_topic(topic, book, share=0.75):
    """Whether the record really names the topic, spelled as typed: "khủng long" is not "khung … long"."""
    def spelled(text):
        return [(_word(word)[0], _spelling(word)) for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower())]

    # "Cơ" folds to "co", the filler word "có". Drop the fillers on both sides, or no title could match in a row.
    wanted = [pair for pair in spelled(topic) if pair[0] and pair[0] not in CONTENT_NOISE]
    if not wanted:
        return True
    title = ' '.join((book['title'], book.get('subjects') or '', (book.get('marc') or {}).get('subjects') or '', book.get('author') or ''))
    held = [pair for pair in spelled(f"{title} {book.get('description') or ''}") if pair[0] not in CONTENT_NOISE]
    plain_topic, plain_record = topic.isascii(), title.isascii()

    def same(want, found):
        return want[0] == found[0] and (plain_topic or plain_record or want[1] == found[1])

    size = len(wanted)
    if any(all(same(*pair) for pair in zip(wanted, held[start:start + size], strict=True)) for start in range(len(held) - size + 1)):
        return True
    named = spelled(title)
    missing = [want for want in wanted if not any(same(want, found) for found in named)]
    # Three words of "kinh tế vi mô" stand in "kinh tế vĩ mô", and the fourth says it is another subject.
    if any(want[0] == found[0] for want in missing for found in named):
        return False
    return size - len(missing) >= share * size if size > 2 else False


_SPECIALISED = re.compile(r'\b(?:chuyen nganh|business|marine|maritime|nautical|sea\w*|ship\w*|engineer\w*|thuong mai|kien truc|xay dung|thiet ke|thi cong|law|hoi thao|teaching|day hoc|'
    r'syntax|cu phap hoc|hinh thai hoc|ngu nghia hoc|phonetics|phonology|morphology|semantics)\b')
_COURSE_BOOK = re.compile(r'\b(?:student\w*|course\w*|textbook|giao trinh|giao tiep|headway|empower|in use|cho moi nguoi|can ban|tu hoc)\b')


def language_books(state, language, level='', shown=(), skill=''):
    """Books for learning a language: general courses first, one per series, discs and trade vocabulary last."""
    words, wanted = re.compile(rf'\b(?:{STUDY_LANGUAGES[language]})\b'), level and re.compile(rf'\b(?:{STUDY_LEVELS[level]})\b')
    practised = skill and re.compile(rf'\b(?:{skill})\b')
    with state.db() as db:
        rows = db.execute("SELECT id,title,year,kind,subjects FROM books WHERE published=TRUE AND (subjects LIKE '%goại ngữ%' OR title LIKE '%iếng %' OR title LIKE '%Ngôn ngữ%') ORDER BY id").fetchall()
    ranked = []
    for row in rows:
        title, subjects = normalize_catalog(row['title']), normalize_catalog(row['subjects'] or '')
        # "Hán ngữ" is Chinese; without its accent it reads like "Hàn ngữ".
        if language == 'tiếng Hàn' and re.search(r'\bhán ngữ\b', row['title'], re.IGNORECASE):
            continue
        # "Skillful 1: Listening and Speaking" is English by its subject, not by its title.
        taught = words.search(title) or practised and language == 'tiếng Anh' and re.search(r'\b(?:tieng anh|ngon ngu anh|ngoai ngu)\b', subjects) and not any(
            re.search(rf'\b(?:{names})\b', f'{title} {subjects}') for other, names in STUDY_LANGUAGES.items() if other != language)
        if row['id'] in shown or not taught or practised and not practised.search(title) or 'tap chi' in subjects or 'luan van' in subjects or 'khoa luan' in subjects:
            continue
        fits = bool(wanted and wanted.search(title))
        special = bool(_SPECIALISED.search(title))
        if wanted and not fits or special and language != 'tiếng Anh':
            continue
        ranked.append(('dia cd' in subjects or 'cd rom' in title, special, 'ngoai ngu' not in subjects, not _COURSE_BOOK.search(title), -int(row['year'] or 0), row['id'], title))
    ranked.sort()
    first, later, series = [], [], set()
    for *_, number, title in ranked:
        name = ' '.join(title.split()[:3])
        (later if name in series else first).append(number)
        series.add(name)
    return _records(state, (first + later)[:40])


def exact_titles_first(state, topic, books, question=''):
    """A record called "Cơ sở dữ liệu" comes before books about databases when those are the words asked for."""
    if len(topic.split()) < 2 or not is_known_title(state, topic):
        return books
    named = find_titles(state, topic, prefix=False)
    if re.search(r'\b(?:sach|giao trinh|cuon|quyen)\b', normalize_catalog(question)):
        named = [book for book in named if not is_periodical(book)]
    shown = {book['id'] for book in named}
    return [*named, *(book for book in books if book['id'] not in shown)]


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
