"""Books on two subjects side by side: "so sánh sách java và python", "vi mô khác vĩ mô thế nào", "nên học java hay python trước".

The catalogue holds no opinion on which subject to take, so the reply lists books for each one and offers to compare two of them.
"""
import re
import unicodedata

from .asked_subject import _ABOUT_LIBRARY, _OTHER_OFFICE, bare_subject
from .nearest_question import worded_as
from .topic_request import NOTHING_NAMED

_LEAD = r'(?:(?:dạ|da|ad|ơi|oi|cho|em|mình|minh|tôi|toi|hỏi|hoi|muốn|muon|giúp|giup|hộ|ho|với|đang|dang|phân vân|phan van|không biết|khong biet|ko biết|ko biet)\s+)*'
_NOUN = r'(?:(?:các|cac|những|nhung|mấy|may|hai|2|cuốn|cuon|quyển|quyen)\s+)*(?:sách|sach|giáo trình|giao trinh|tài liệu|tai lieu)(?:\s+(?:về|ve|môn|mon|ngành|nganh|học|hoc))?'
_FIELD = r'(?:(?:môn|mon|ngành|nganh|ngôn ngữ|ngon ngu)\s+)?'
_AND = r'(?:và|va|với|voi|vs|hay|hoặc|hoac)(?:\s+(?:là|la|cả|ca))?'
_NEW = r'(?:\s+(?:cho|dành cho|danh cho)\s+(?P<new>(?:người|nguoi|bạn|ban|sinh viên|sinh vien|sv)?\s*(?:mới(?: bắt đầu| học)?|moi(?: bat dau| hoc)?|năm nhất|nam nhat|năm 1|nam 1|nhập môn|nhap mon)))?'
# "…, có sách không" asks for the books, which the reply lists anyway.
_END = r'(?:\s*,?\s+(?:có|co)\s+(?:sách|sach|tài liệu|tai lieu|cuốn|cuon)(?:\s+(?:nào|nao|về|ve))*\s+(?:không|khong|ko|k))?(?:\s+(?:ạ|a|vậy|vay|nhỉ|nhi|thế|the|với|voi|ad|nha|nhé|nhe|đi|di|giúp|giup|em|mình|minh|hộ|ho))*\s*[?.!]*$'
_HOW = r'(?:gì|gi|nhau|nào|nao|sao|ra sao|thế nào|the nao|như thế nào|nhu the nao|chỗ nào|cho nao|ở đâu|o dau|ở chỗ nào|o cho nao|điểm nào|diem nao|ở điểm nào|o diem nao)'
_PAIR = rf'(?:{_NOUN}\s+)?{_FIELD}(?P<one>\S.*?)\s+{_AND}\s+(?:{_NOUN}\s+)?{_FIELD}(?P<two>\S.*?)'
_COMPARED = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rf'^\s*{_LEAD}(?:so sánh|so sanh|đối chiếu|doi chieu)\s+{_LEAD}{_PAIR}{_NEW}{_END}',
    rf'^\s*{_LEAD}{_PAIR}\s+(?:(?:có|co|thì|thi)\s+)?(?:khác|khac|giống|giong)(?:\s+(?:nhau|{_HOW}))+{_NEW}{_END}',
    rf'^\s*{_LEAD}{_PAIR}\s+(?:thì\s+|thi\s+)?(?:cái|cai|môn|mon|cuốn|cuon|sách|sach|bên|ben)\s+(?:nào|nao)\s+(?:\w+\s*){{1,4}}{_END}',
    rf'^\s*{_LEAD}(?:{_NOUN}\s+)?{_FIELD}(?P<one>\S.*?)\s+(?:khác|khac)\s+(?:(?:gì|gi|so)\s+)?(?:với\s+|voi\s+)?(?:{_NOUN}\s+)?{_FIELD}(?P<two>\S.*?)(?:\s+{_HOW})+{_NEW}{_END}',
    (rf'^\s*{_LEAD}(?:nên|nen)\s+(?:(?:đọc|doc|học|hoc|chọn|chon|mượn|muon|bắt đầu|bat dau|từ|tu)\s+)+(?:{_NOUN}\s+)?{_FIELD}(?P<one>\S.*?)\s+(?:hay|hoặc|hoac)(?:\s+(?:là|la|học|hoc|đọc|doc|sách|sach))*\s+(?P<two>\S.*?)'
    rf'(?:\s+(?:trước|truoc|thì|thi|hơn|hon|tốt|tot|hợp|hop|dễ|de|hay|đỡ|do|lý|ly))*{_NEW}{_END}'),
))
# "Cuốn số 1 và cuốn số 3", "cuốn này với cuốn kia" and quoted titles are compared elsewhere. The rest are no subjects.
_POINTS_AT_A_BOOK = re.compile(r'["“”«»\d]|(?<!\w)(?:cuốn|cuon|quyển|quyen|số|thứ|thu|này|nay|kia|đó|trên|tren|vừa rồi|vua roi|nó|no)(?!\w)', re.IGNORECASE)
_KIND_OF_BOOK = re.compile(r'^(?:giáo trình|giao trinh|tham khảo|tham khao|bài giảng|bai giang|giấy|giay|in|điện tử|dien tu|số|so|online|cũ|cu|mới|moi)$', re.IGNORECASE)
_SEVERAL = re.compile(rf'(?<!\w)(?:{_AND}|khác|khac|giống|giong)(?!\w)|,', re.IGNORECASE)
_EACH = 2


def topics_compared(question):
    """((first, second), whether for a beginner) when the message sets two subjects side by side, or None."""
    text = unicodedata.normalize('NFC', question or '').strip()
    if len(text) > 160 or '\n' in text or worded_as(text):
        return None
    # The purpose of choosing a subject is not part of the second subject.
    if re.search(r'(?i)\b(?:nên học|nen hoc|nên chọn|nen chon)\b', text):
        text = re.sub(r'(?i)\s+(?:trước|truoc)\s+(?:nếu muốn|neu muon|để|de)\s+[\w -]{2,55}[?.!]*$', '', text)
    for pattern in _COMPARED:
        asked = pattern.match(text)
        if not asked:
            continue
        asked = asked.groupdict()
        topics = tuple('lập trình C' if asked[side] == 'C' else bare_subject(asked[side]) for side in ('one', 'two'))
        if all(topic and len(topic.split()) <= 7 and not any(rule.search(topic) for rule in (_POINTS_AT_A_BOOK, _KIND_OF_BOOK, _SEVERAL, _ABOUT_LIBRARY, _OTHER_OFFICE)) for topic in topics):
            return topics, bool(asked.get('new'))
    return None


def compare_topics(question, answer):
    """The books for each subject in one numbered list. `answer(text)` gives the reply to one search."""
    asked = topics_compared(question)
    if not asked:
        return None
    topics, new = asked
    found = []
    for topic in topics:
        reply = answer(f'Gợi ý {_EACH} cuốn sách về {topic} cho người mới bắt đầu' if new else f'Tìm {_EACH} cuốn sách về {topic}')
        found.append((topic, reply, [] if reply['answer'].startswith(NOTHING_NAMED) else list(reply.get('books') or [])[:_EACH]))
    if not any(books for _, _, books in found):
        return None
    shown, lines, places = [], [], []
    for topic, _, books in found:
        fresh = [book for book in books if all(book['id'] != other['id'] for other in shown)]
        places.append(len(shown) + 1 if fresh else 0)
        numbers = [str(len(shown) + place) for place in range(1, len(fresh) + 1)]
        shown += fresh
        lines.append(f'- **{topic}**: cuốn số {" và ".join(numbers)}' if fresh else f'- **{topic}**: mình chưa thấy cuốn nào riêng về chủ đề này trong danh mục.')
    base = next(reply for _, reply, books in found if books)
    sources = list({source['url']: source for _, reply, books in found if books for source in reply.get('sources') or []}.values())
    pair = f'So sánh cuốn số {places[0]} và cuốn số {places[1]}' if all(places) else ''
    then = f'Bấm **{pair}** để đối chiếu từng mục.' if pair else 'Bạn thử nhắn chủ đề còn lại bằng tên khác.'
    return {**base, 'books': shown, 'sources': sources, 'unsure': None, 'status': 'answered', 'mode': 'catalog',
            'answer': 'Mình chọn sách cho từng chủ đề để bạn đối chiếu:\n\n' + '\n'.join(lines)
            + f'\n\n{then} Mình chỉ so sánh được thông tin sách, còn nên học môn nào trước thì bạn hỏi giảng viên hoặc thủ thư nhé.',
            'suggestions': [*([pair] if pair else []), *(f'Tìm sách về {topic}' for topic in topics)][:4]}
