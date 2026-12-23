"""The subject of a request for books once the words around it are set aside.

"Cho em xin link tải giáo trình triết" is about "triết", "có gì cho dân xây dựng không ad" about "xây dựng". Only used when the message as it
stands finds nothing, and only kept when the catalogue really has books on that subject.
"""
import re
import unicodedata

from .asked_subject import _ABOUT_LIBRARY, _OTHER_OFFICE, bare_subject

_BOOKS = r'(?:sách giáo trình|sach giao trinh|sách|sach|giáo trình|giao trinh|tài liệu|tai lieu|bài giảng|bai giang|ebook|cuốn|cuon|quyển|quyen)'
_WANTS_BOOKS = re.compile(rf'(?<!\w)(?:{_BOOKS}|(?:bài|bai|đề tài|de tai) (?:nghiên cứu|nghien cuu|báo|bao)|nghiên cứu về|nghien cuu ve|(?:đọc|doc|học|hoc|xem) (?:gì|gi|sách nào)|(?:có|co) (?:gì|gi) (?:cho|hay|về|ve))(?!\w)', re.IGNORECASE)
# What follows one of these is the subject. The last one in the message counts.
_BEFORE = re.compile(
    rf'(?<!\w)(?:(?:nói |noi |viết |viet )?(?:về|ve)|(?:theo |thuộc |thuoc |cho )?(?:chuyên ngành|chuyen nganh|ngành|nganh|bộ môn|bo mon|môn|mon)|(?:cho )?(?:dân|dan)|(?:cho )?(?:sinh viên|sinh vien|sv)(?! (?:năm|nam)\b)|khoa(?! (?:học|hoc)\b)|{_BOOKS})(?!\w)', re.IGNORECASE)
_AROUND = (
    r'(?:nào|nao|gì|gi|đó|do|này|nay|kia|ấy|ạ|a|ad|admin|bot|nhỉ|nhi|vậy|vay|thế|nha|nhé|nhe|đi|không|khong|ko|k|hông|hong|với|có|co|cần|can|muốn|muon|nên|nen|đọc|doc|xem|tìm|tim|giúp|giup|em|mình|minh|tôi|toi|cho|xin|'
    r'(?:bản|ban|tái bản|tai ban|loại|loai) (?:mới|moi)|(?:vẽ|ve|xài|xai|sử dụng|su dung|dùng|dung)(?= (?:bằng |bang )?\w*[fjwz])|mỏng|mong|dày|day|ngắn|ngan|dễ|de|hay|tốt|tot|hiểu|hieu|(?:bìa|bia) \w+|(?:tên|ten) (?:là |la )?(?:gì|gi)|mới nhất|moi nhat|(?:năm|nam) (?:\d|hai|ba|tư|tu|mấy|may|nhất|nhat|cuối|cuoi)|là|la|thì|thi|in|dạy|(?:của|cua) (?:trường|truong|thầy|thay|cô|co|thầy cô|thay co|em|mình|minh)|trong thư viện|trong thu vien|thư viện mình|bản|ban|link|tải|tai|file|pdf|về|ve)')
_ENDS = re.compile(rf'(?:^|(?<=\s)){_AROUND}(?:\s+{_AROUND})*$|^{_AROUND}(?:\s+{_AROUND})*(?=\s|$)', re.IGNORECASE)
_NEWEST = re.compile(r'(?<!\w)(?:mới nhất|moi nhat)(?!\w)', re.IGNORECASE)
_WRITER = re.compile(rf'^.*?(?<!\w){_BOOKS}\s+(?P<topic>\S.{{0,60}}?)\s+(?:của|cua|do)\s+(?:(?:tác giả|tac gia|thầy|thay|cô|co|ông|ong|bà|ba)\s+)?(?P<name>[^\W\d_]+(?:\s+[^\W\d_]+){{1,4}}?)(?:\s+(?:viết|viet|không|khong|ko|k|ạ|a|ad|nhỉ|vậy))*\s*[?.!]*$', re.IGNORECASE)


def _ascii_like(question, text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c)).replace('đ', 'd').replace('Đ', 'D') if question.isascii() else text


def searches_left(question):
    """Plain searches for the subject the message holds, the likeliest first."""
    text = unicodedata.normalize('NFC', question or '').strip(' .,?!~…')
    if len(text) > 160 or re.search(r'["“”«»\n]|://', text) or not _WANTS_BOOKS.search(text):
        return []
    found = []
    for mark in reversed(list(_BEFORE.finditer(text))):
        topic = text[mark.end():].strip(' ,:')
        while (shorter := bare_subject(_ENDS.sub('', topic).strip(' ,:'))) != topic:
            topic = shorter
        if topic and len(topic.split()) <= 7 and not _ABOUT_LIBRARY.search(topic) and not _OTHER_OFFICE.search(topic) and topic not in found:
            found.append(topic)
    say = 'Sách mới nhất về ' if _NEWEST.search(text) else 'Tìm sách về '
    return [_ascii_like(text, say) + topic for topic in found[:3]]


def writer_left(question):
    """(subject, writer) of "sách java của Phạm Văn Ất", for the other books of that writer when this one is missing."""
    asked = _WRITER.match(unicodedata.normalize('NFC', question or '').strip()) if len(question or '') <= 160 else None
    return (asked['topic'], asked['name']) if asked else None
