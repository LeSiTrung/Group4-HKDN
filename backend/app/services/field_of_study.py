"""Subjects that share a word with a library service: "máy tính lượng tử", "gia hạn hợp đồng", "mở cửa nền kinh tế".

The rules for the reading room, renewals or opening hours see their own word in such a message. What tells them apart is the rest of it:
"hợp đồng" stands in the catalogue and in no question about the library. A subject heading of the catalogue, such as "xây dựng", is a subject too,
even when a guide to some e-book collection holds the same word.
"""
import re
import unicodedata
from functools import lru_cache
from itertools import pairwise

from .nearest_question import phrases
from .spelling import read, speller

_WORD = re.compile(r'[^\W_]+(?:\+\+|#)?')
_CLAUSE = re.compile(r'[^\w\s+#]|\n')
_SERVICE = re.compile(
    r'(?<!\w)(?:máy tính|máy in|gia hạn|mở|đóng|mật khẩu|tài khoản|liên hệ|địa chỉ|điện thoại|quá hạn|trễ hạn|hạn|phạt|phí|thẻ|đăng ký|mượn|trả|đặt|giao|gửi|nhận|'
    r'wifi|internet|mạng|giờ|lịch|phòng|quy định|nội quy|bồi thường|mất|hỏng|photo|in|thư viện|vệ sinh|tuyển|sạc|quét|mã)(?!\w)', re.IGNORECASE)
# These words make it a request, a report or a claim. Books already have their own rules.
_NO_FIELD = re.compile(
    r'(?<!\w)(?:(?<!hàng )không(?! (?:gian|khí|dây|lưu))|ko|k|sao|nào|gì|đâu|ai|mấy|bao|nhiêu|khi|em|mình|tôi|tui|tớ|bạn|ad|admin|ạ|được|muốn|cần|cho|giúp|hỏi|gặp|xin|hôm|nay|mai|thứ|uth|sách|tài liệu|giáo trình|cuốn|quyển|'
    r'luận văn|khóa luận|đồ án|thư viện (?:số|uth|mình|trường)|phòng (?:đọc|tự học|học nhóm)|thủ thư|sinh viên|giảng viên|người dùng|hộ|giùm|nhé|nha|với|ơi|(?<!thiết )(?<!trang )bị|chết|rồi|xong|chưa|đã|đang|vừa|sắp|quên|lỡ|'
    r'tìm|cách(?! (?:mạng|nhiệt|âm|điện|ly))|thế(?! (?:giới|kỷ|chấp))|vậy|làm|quá(?! (?:trình|độ|tải))|yêu cầu|thành công|kiểm tra|xem)(?!\w)|lệ phí$|\?|\d{3}', re.IGNORECASE)
# These headings name a kind of document or something the library does.
_NO_SUBJECT = re.compile(
    r'^(?:bài giảng|báo cáo|luận án|tiểu luận|(?:bài trích )?tạp chí|kỷ yếu|ngoại văn|tiếng việt|khai thác|nâng cao|cơ bản|vị trí|cơ hội|đạo văn|xe buýt)$|'
    r'(?<!\w)(?:sách|tài liệu|giáo trình|luận văn|kh[óo][aá] luận|đồ án|báo cáo thực tập|kỷ yếu hội thảo)(?!\w)', re.IGNORECASE)
_REQUEST = re.compile(r'^\s*(?:(?:tìm|tìm kiếm|cho mình|cần|có) )?(?:sách|tài liệu|giáo trình) (?:(?:viết|nói) )?về ', re.IGNORECASE)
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


def field_named(state, question, published_rows):
    """The subject of study in the message although one of its words names a service, else None. `published_rows()` reads the guides."""
    field = _REQUEST.sub('', unicodedata.normalize('NFC', question)).strip(' .!')
    words = _WORD.findall(field.lower())
    if not 2 <= len(words) <= 7 or field.isascii():
        return None
    known = speller(state)
    if known.is_heading(words) and not _NO_SUBJECT.search(field):
        return field
    if not _SERVICE.search(field) or _NO_FIELD.search(field):
        return None
    if not known.enough or read(state, field).changed:
        return None
    said, together = _service_wording()
    pairs = {pair for pair in pairwise(words) if pair not in together and known.count_as_typed(*pair) >= _SEEN}
    alone = {word for word in words if word not in said and known.count_as_typed(word) >= _SEEN}
    if not pairs and not alone:
        return None
    guide_words, guide_pairs = _wording(row['question'] for row in published_rows())
    return field if pairs - guide_pairs or alone - guide_words else None
