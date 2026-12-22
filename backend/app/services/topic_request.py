"""Requests that name a kind of document, an order or a purpose next to the topic.

"Luận văn về logistics", "sách lập trình mới nhất" and "sách ôn TOEIC" all hold words that are not the topic.
Left in the search they match unrelated titles, or a house rule that happens to mention theses.
"""
import re
import unicodedata
from dataclasses import dataclass

from .catalog import CONTENT_NOISE, normalize_catalog, search_books_with_status
from .circulation import reads_on_site
from .knowledge import today

LIMIT = 5

_SELF = r'(?:toi|minh|em|e|a|ad|oi|ban|thu vien)'
_LEAD = (
    rf'(?:(?:{_SELF}|cho|giup|hay|vui long|xin|hoi|muon|can|dang|co the|co|o day|tim|kiem|tra cuu|goi y|'
    r'gioi thieu|liet ke|de xuat|xem|doc|nhung|cac|vai|may|mot so|mot|[1-9]) )*'
)
_UNIT = r'(?:(?:cuon|quyen|bai|de tai|ban) )*'
_TAIL = (
    r'(?: (?:co )?(?:khong|ko|k|a|nhe|nha|vay|voi|di|nao|hay khong|duoc khong|'
    r'(?:trong|o|tai|cua) (?:thu vien|truong)(?: uth)?|uth))*$'
)
_NEWEST = re.compile(
    r'\b(?:(?:duoc )?(?:xuat ban|phat hanh|ra) )?(?:moi nhat|gan day(?: nhat)?|gan nhat|moi day|moi xuat ban|moi phat hanh|moi ra|moi(?= (?:ve|nganh|chu de) ))\b'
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
_QUALIFIER = r'(?: (?:nao|mon hoc|tot nghiep|thac si|tien si|cu nhan|sinh vien|khoa hoc|chuyen nganh|cao hoc))*'
_ABOUT = r'(?: (?:ve|noi ve|chu de|de tai|nganh|chuyen nganh|linh vuc|mon|lien quan den))+'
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
    r'\b(?:co|duoc|tai|doc|xem|cua|gi|sao|dau|khi|can|phai|bi|nay|do|kia|khac|bang|online|theo|cho|trich dan|in|photo|mat|hong|'
    r'dung|vao|ra|lay|moi|cu|hay|day du|mau|mien phi|trong|tren|nhu|thu vien|luan van|luan an|khoa luan|do an|tap chi|bai bao|'
    r'tot nghiep|thac si|tien si|khoa hoc|sinh vien)\b'
)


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
    if _SERVICE.search(topic) or (not match['about'] and _NOT_TOPIC.search(topic)) or len(topic) < 2:
        return None
    typed = ' '.join(word for word, _ in pairs[text[:match.start('topic')].count(' '):])
    exam = bool(match['exam'])
    if exam and match['exam'] == 'on':
        word = pairs[text[:match.start('exam')].count(' ')][0].lower()
        exam = word in ('ôn', 'on')
        if not exam:
            return None
    digital = bool(re.fullmatch(_DIGITAL, raw_kind))
    if digital and re.match(r'tieng (?:anh|viet|nhat|trung|phap|han) ', topic):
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


def _spelling(word):
    # "khoá" and "khóa" are the same word: compare the letters, then the marks wherever they sit.
    letters = unicodedata.normalize('NFD', word)
    return (''.join(c for c in letters if not unicodedata.combining(c)),
            ''.join(sorted(c for c in letters if unicodedata.combining(c))))


def typed_query(question, query):
    """The search words as the reader spelled them. The cleaned query has already lost its accents."""
    asked = normalize_catalog(query).split()
    words = re.findall(r'[^\W_]+(?:\+\+|#)?', unicodedata.normalize('NFC', question))
    folded = [normalize_catalog(word) for word in words]
    # "Tài liệu về tài chính": the words side by side, not every word that also stands in the query.
    for start in range(len(words) - len(asked), -1, -1):
        if asked and folded[start:start + len(asked)] == asked:
            return ' '.join(words[start:start + len(asked)])
    return ' '.join(word for word, plain in zip(words, folded, strict=True) if plain in asked)


def drop_lookalikes(query, books, limit=50):
    """Remove books that match only once the accents are gone, such as "cảm biến" for "cắm hoa".

    Books found by meaning or by a synonym share few letters with the query, so they stay.
    """
    typed = [(normalize_catalog(word).replace(' ', ''), word) for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', query).lower())]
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
    rows, status = search_books_with_status(state, request.topic, kind=request.kind)
    rows = drop_lookalikes(request.topic, rows)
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
        practice = re.compile(r'\b(?:on tap|on thi|luyen|de thi|bai tap|test|tests|practice|trac nghiem)\b')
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
