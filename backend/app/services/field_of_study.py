"""Subjects that share a word with a library service: "máy tính lượng tử", "gia hạn hợp đồng", "mở cửa nền kinh tế".

The rules for the reading room, renewals or opening hours see their own word in such a message. What tells them apart is the rest of it:
"hợp đồng" stands in the catalogue and in no question about the library. A subject heading of the catalogue, such as "xây dựng", is a subject too,
even when a guide to some e-book collection holds the same word.
"""
import re
import unicodedata
from functools import lru_cache
from itertools import pairwise

from .catalog import normalize_catalog
from .nearest_question import phrases
from .rag_service import normalize
from .spelling import read, speller, subject_words, without_request
from .topic_request import _word, main_topic, names_topic, search_topic

_WORD = re.compile(r'[^\W_]+(?:\+\+|#)?')
_CLAUSE = re.compile(r'[^\w\s+#]|\n')
_SERVICE = re.compile(
    r'(?<!\w)(?:máy tính|máy in|gia hạn|mở|đóng|mật khẩu|tài khoản|liên hệ|địa chỉ|điện thoại|quá hạn|trễ hạn|hạn|phạt|phí|thẻ|đăng ký|mượn|trả|đặt|giao|gửi|nhận|'
    r'wifi|internet|mạng|giờ|lịch|phòng|quy định|nội quy|bồi thường|mất|hỏng|photo|in|thư viện|vệ sinh|tuyển|sạc|quét|mã)(?!\w)', re.IGNORECASE)
# These words make it a request, a report or a claim. Books already have their own rules.
_NO_FIELD = re.compile(
    r'(?<!\w)(?:(?<!hàng )không(?! (?:gian|khí|dây|lưu))|ko|k|sao|nào|gì|đâu|ai|mấy|bao|nhiêu|khi|em|mình|tôi|tui|tớ|bạn|ad|admin|ạ|được|muốn|cần|cho|giúp|hỏi|gặp|xin|hôm|nay|mai|thứ|uth|sách|tài liệu|giáo trình|cuốn|quyển|'
    r'luận văn|khóa luận|đồ án|thư viện (?:số|uth|mình|trường)|phòng (?:đọc|tự học|học nhóm)|thủ thư|sinh viên|giảng viên|người dùng|hộ|giùm|nhé|nha|với|ơi|(?<!thiết )(?<!trang )bị|chết|rồi|xong|chưa|đã|đang|vừa|sắp|quên|lỡ|'
    r'tìm|cách(?! (?:mạng|nhiệt|âm|điện|ly))|thế(?! (?:giới|kỷ|chấp))|vậy|làm|quá(?! (?:trình|độ|tải))|yêu cầu|thành công|kiểm tra|xem)(?!\w)|lệ phí$|\d{3}', re.IGNORECASE)
# These headings name a kind of document or something the library does.
_NO_SUBJECT = re.compile(
    r'^(?:bài giảng|báo cáo|luận án|tiểu luận|(?:bài trích )?tạp chí|kỷ yếu|ngoại văn|tiếng việt|khai thác|nâng cao|cơ bản|vị trí|cơ hội|đạo văn|xe buýt)$|'
    r'(?<!\w)(?:sách|tài liệu|giáo trình|luận văn|kh[óo][aá] luận|đồ án|báo cáo thực tập|kỷ yếu hội thảo)(?!\w)', re.IGNORECASE)
# Seen less often than this, a pair of words proves nothing.
_SEEN = 3


def _clauses(text):
    return [_WORD.findall(clause) for clause in _CLAUSE.split(unicodedata.normalize('NFC', text).lower())]


def _wording(texts):
    """Every word and every two neighbours in these texts."""
    clauses = [words for text in texts for words in _clauses(text)]
    return {word for words in clauses for word in words}, {pair for words in clauses for pair in pairwise(words)}


@lru_cache(maxsize=1)
def _service_wording():
    return _wording(text for line in phrases() if line[1] for text in line)


# "May" can be "mấy" or "máy", "tu" can be "từ" or "tử". Recover whole
# two-syllable terms only when the records independently attest each one.
_PLAIN_SERVICES = {normalize(term): term for term in (
    'máy tính', 'máy in', 'gia hạn', 'mở cửa', 'đóng cửa', 'mật khẩu', 'tài khoản', 'điện thoại', 'thư viện',
)}


def _restore_terms(state, words):
    if not 4 <= len(words) <= 6:
        return None
    first = _PLAIN_SERVICES.get(' '.join(words[:2]))
    last = _PLAIN_SERVICES.get(' '.join(words[-2:]))
    if bool(first) == bool(last):
        return None
    known = speller(state)
    rest = words[2:] if first else words[:-2]
    restored = []
    # For three syllables ("nền kinh tế"), the two pairs must agree on the middle one.
    step = 1 if len(rest) == 3 else 2
    for start in range(0, len(rest) - 1, step):
        left, right = rest[start:start + 2]
        pairs = [(known.forms[a], known.forms[b]) for a in known.spelled.get(left, ()) for b in known.spelled.get(right, ())]
        best = max(pairs, key=lambda pair: known.count_as_typed(*pair), default=None)
        if not best or known.count_as_typed(*best) < _SEEN:
            return None
        if start == 1 and restored[-1] != best[0]:
            return None
        restored[start:] = best
    return ' '.join([first, *restored] if first else [*restored, last])


def field_named(state, question, published_rows):
    """The subject of study in the message although one of its words names a service, else None. `published_rows()` reads the guides."""
    field = without_request(question)
    words = subject_words(question)
    if not 2 <= len(words) <= 7:
        return None
    if field.isascii():
        field = _restore_terms(state, words)
        if not field or '?' in question:
            return None
        words = subject_words(field)
    known = speller(state)
    if known.is_heading(words) and not _NO_SUBJECT.search(field):
        return field
    if '?' in question or not _SERVICE.search(field) or _NO_FIELD.search(field):
        return None
    if not known.enough or read(state, field).changed:
        return None
    # A compound term may consist entirely of familiar service words.
    # Require a catalogue heading after the device and the whole phrase in a title.
    if (words[:2] in (['máy', 'tính'], ['máy', 'in']) and known.is_heading(words[2:])
            and any(field.lower() in b['title'].lower() for b in search_topic(state, field)[0])):
        return field
    said, together = _service_wording()
    pairs = {pair for pair in pairwise(words) if pair not in together and known.count_as_typed(*pair) >= _SEEN}
    alone = {word for word in words if word not in said and known.count_as_typed(word) >= _SEEN}
    if not pairs and not alone:
        return None
    guide_words, guide_pairs = _wording(row['question'] for row in published_rows())
    return field if pairs - guide_pairs or alone - guide_words else None


def _rarest_part(state, topic):
    """"Lượng tử" in "máy tính lượng tử": of its words of two syllables, the one the records hold least often."""
    known, plain, runs = speller(state), topic.isascii(), [[]]
    for word in _WORD.findall(main_topic(topic).lower()):
        if _word(word)[2]:
            runs.append([])
        else:
            runs[-1].append(word)
    # Four syllables are two words. Three may be cut on either side.
    pairs = [pair for run in runs for pair in (list(pairwise(run))[::2] if len(run) % 2 == 0 else pairwise(run))]
    seen = {pair: known.count(*pair, True) if plain else known.count_as_typed(*pair) for pair in pairs}
    held = [pair for pair in pairs if seen[pair] >= _SEEN]
    return ' '.join(min(held, key=seen.get)) if len(pairs) > 1 and held else ''


def closest_books(state, topic, books, limit):
    """No record names the topic. Books on its rarest part come before those that share its everyday words."""
    part = _rarest_part(state, topic)
    found = [book for book in search_topic(state, part)[0] if names_topic(part, [book])] if part else []
    titles = {}
    for book in found + books:
        titles.setdefault(normalize_catalog(book['title']), book)
    return list(titles.values())[:limit]
