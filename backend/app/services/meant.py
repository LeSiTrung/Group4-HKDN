"""Answers the question the reader meant to ask.

A repaired message is answered at once, and the reply says what was understood. When there is no answer, the nearest reading that does have
one is offered as a question: "Có phải bạn muốn hỏi…?". Without one, the reply names titles or guide questions close to the message.
"""
import re
from collections import Counter
from functools import lru_cache
from math import log

from . import llm_service, nearest_question, spelling
from .asked_subject import is_no_subject
from .assistant import _STAGE_CALLBACK
from .catalog import CONTENT_NOISE, normalize_catalog, public_books_by_ids, search_local
from .compared_topics import compare_topics
from .core_subject import searches_left, writer_left
from .followup import _CLEAR_FILTER, WHICH_BOOK, names_this_book
from .knowledge import published_rows
from .named_title import exactly_named, holds_topic, title_words
from .nearest_question import NOT_SURE_WHICH, UNDERSTOOD
from .reader_help import _CONTACT_PAGE, CONTACT_LINES
from .topic_request import NOTHING_NAMED
from .written_answer import MANY_CLOSE, as_written, close_to

_CORRECTS = re.compile(
    r'^\s*(?:(?:không|khong|ko|k|hông)(?:\s+(?:phải|phai))?(?:\s+(?:vậy|vay|thế|the|cái này|cai nay|cái đó|cai do|ý đó|y do))?|nhầm(?:\s+rồi)?|nham(?:\s+roi)?|sai(?:\s+(?:rồi|roi))?|chưa đúng|chua dung)?[\s,.!:;-]*'
    r'(?:ý|y)\s+(?:của\s+|cua\s+)?(?:mình|minh|em|tôi|toi|tui|mk|e|t)\s+(?:(?:là|la|muốn|muon|đang|dang|nói|noi|hỏi|hoi|bảo|bao)\s+)+(?P<rest>\S.*)$', re.IGNORECASE)
# "Ý mình là ngày 2/9" and "ý mình là bản 2008" change a detail of the question before, which the follow-up rules read whole.
_DETAIL = re.compile(r'\d|^(?:bản|ban|cơ sở|co so|ngày|ngay|hôm|hom|thứ|thu|chủ nhật|chu nhat|lễ|le|tết|tet|năm|nam|tháng|thang|cuốn (?:đầu|sau|kia|này|đó|trên)|cuon (?:dau|sau|kia|nay|do|tren))(?!\w)', re.IGNORECASE)
_QUOTED = re.compile(r'["“”«»]')
# "Ý mình là sách đặt trước ấy": the last word only points back.
_POINTS_BACK = re.compile(r'(?<=\S)(?:\s+(?:ấy|á|đấy|cơ|mà|nha|nhé|nhe|ạ|kìa))+\s*[.!?]*$', re.IGNORECASE)
# What a question about the service may be corrected to. On its own it asks nothing, so the question before it is read again with it.
_THING = re.compile(
    r'^(?:cuon |cac |loai )?(?:(?:sach|cuon|phieu|tai lieu) )?(?:dat truoc|dat cho|giu cho|dang ky truoc|da dang ky|dang ky tren web|het ban|luan van|luan an|khoa luan|do an|tap chi|bao|giao trinh|sach giao trinh|sach tham khao|tham khao|dia cd|cd|cd rom|tai lieu so|ebook|'
    r'ngoai van|giang vien|hoc vien|cao hoc|hoc vien cao hoc|cuu sinh vien|sinh vien nam cuoi|nguoi ngoai truong)$')
_OPENS = re.compile(r'^\s*(?:(?:thế|the|vậy|vay|còn|con|à|a|rồi|roi|thì|thi)\s+)+', re.IGNORECASE)
_THE_BOOK = re.compile(r'(?<!\w)(?:cuốn sách|cuon sach|sách|sach|cuốn|cuon)(?!\w)', re.IGNORECASE)
_NOTHING_ASKED = frozenset((  # noqa: SIM905
    'sach giao trinh bai giang tai lieu cuon quyen tim kiem muon doc hoc ve cho em minh toi co khong nao gi hay cua va cac nhung mot tac gia chu de thu vien trong xem can hoi xin giup').split())

_TIME_AND_ASKING = frozenset('hom nay ngay mai gio tuan thang nam bay khi luc lam sao the vay bao nhieu may dau ai la o phai duoc bi roi di den tu nay do'.split())  # noqa: SIM905

# "Sinh viên hệ từ xa có được mượn sách không" asks about the service. Books that share its words are no answer.
_ASKS_ABOUT_SERVICE = re.compile(
    r'^(?!.*\b(?:tim|goi y|sach ve|tai lieu ve|cuon ve|luan van ve|de tai|noi ve)\b)'
    r'(?=.*\b(?:muon|tra|gia han|thu vien|the|phi|phat|den|dang ky|phieu|tai khoan|quay|thu thu|phong doc|kho sach|ke sach)\b)'
    r'.*(?:\b(?:khong|ko|k|hong|chua|sao|lam sao|the nao|o dau|dau|bao nhieu|bao lau|khi nao|luc nao|may gio|gi|ha|a|roi|qua|day)$|^(?:sao|tai sao|vi sao|lam sao|co phai|khi nao)\b|^(?:em|minh|toi) (?:bi|lo|mat|quen|khong|chua|dang)\b)')

# "Thư viện có phòng chiếu phim không": nothing published says so. Naming it beats offering questions about something else.
_ASKS_WHAT_IS_THERE = re.compile(
    r'^(?:(?:cho (?:em|mình|minh|tôi|toi) hỏi|cho (?:em|minh|toi) hoi|ở|o|trong|tại|tai|dạ|da|ad|ơi|oi)\s+)*(?:thư viện|thu vien|phòng đọc|phong doc)(?:\s+(?:trường|truong|mình|minh|uth|này|nay))*\s+(?:có|co)\s+'
    r'(?P<what>(?:phòng|phong|khu|góc|goc|quầy|quay|máy|may|tủ|tu|ghế|ghe|bàn|ban|dịch vụ|dich vu|chỗ|cho|chương trình|chuong trinh|lớp|lop|câu lạc bộ|cau lac bo|thiết bị|thiet bi|đồ|do|cho thuê|cho thue|bán|bán|phát|phat|tặng|tang)\s+\S.{1,40}?)'
    r'(?:\s+(?:cho sinh viên|cho sinh vien|để dùng|de dung))?\s+(?:không|khong|ko|k|hông|hong)(?:\s+(?:ạ|a|vậy|vay|ad|nhỉ|nhi))*\s*[?.!]*$', re.IGNORECASE)

_SHARE_OF_TITLE = 0.7
_CLEARLY_A_SERVICE = 0.75
_MAY_BE_A_SERVICE = 0.65
_WORTH_OFFERING = 0.4


def meant_text(state, message):
    """The message with its slips repaired. "Không phải, ý mình là sách kinh tế" asks for "sách kinh tế"."""
    corrected = _CORRECTS.match(message or '')
    if corrected and re.fullmatch(r'(?:o |tai )(?:co so|cs) ?[123]', normalize_catalog(corrected['rest'])):
        return spelling.Reading(corrected['rest'])
    if corrected and not _DETAIL.search(corrected['rest']):
        message = _POINTS_BACK.sub('', corrected['rest'])
    # A recognized service request or filter command needs no Vietnamese spelling repair.
    if _CLEAR_FILTER.fullmatch(normalize_catalog(message)) or nearest_question.worded_as(message):
        return spelling.Reading(message)
    reading = spelling.read(state, message)
    # A title is right as it stands, however odd its words are.
    return spelling.Reading(message) if reading.text != message and exactly_named(state, message) else reading


def _asked_again(message, history):
    """"Ý mình là luận văn ấy" after "mượn sách được bao lâu" asks "mượn luận văn được bao lâu"."""
    corrected = _CORRECTS.match(message or '')
    thing = _POINTS_BACK.sub('', corrected['rest']).strip(' .,!?') if corrected else ''
    before = next((turn['content'] for turn in reversed(history or []) if turn.get('role') == 'user' and isinstance(turn.get('content'), str)), '')
    if not before or len(before) > 120 or not _THING.match(normalize_catalog(thing)):
        return None
    before = _OPENS.sub('', before).strip()
    return _THE_BOOK.sub(lambda _: thing, before, count=1) if _THE_BOOK.search(before) else f'{thing} {before}'


def history_as_meant(state, history):
    """Earlier questions, repaired the same way, so a follow-up reads the subject that was answered."""
    return [{**turn, 'content': meant_text(state, turn['content']).text} if turn.get('role') == 'user' and isinstance(turn.get('content'), str) else turn for turn in history or []]


def _found(reply):
    return bool(reply.get('books')) or not reply.get('unsure') and reply.get('status') in ('answered', 'needs_confirmation')


def _asks_which(reply, questions):
    """Offer the questions to choose from, next to the search for a title when the message may be one."""
    search = [asked for asked in reply['suggestions'] if asked.startswith('Tìm sách ')][:1] if reply['unsure'] == 'message' else []
    return {**reply, 'status': 'clarify', 'answer': NOT_SURE_WHICH, 'suggestions': list(dict.fromkeys([*questions[:3], *search, *reply['suggestions']]))[:4]}


def _service_meant(near):
    return nearest_question.choices(near)


def _answered_or_offered(reply, asked, near, answer):
    """The answer when one question stands out, otherwise the questions to choose from."""
    same = nearest_question.same_question(near) or nearest_question.clear_question(near)
    other = answer(same) if same else None
    return nearest_question.understood(other, same, near) if other and _found(other) else _asks_which({**reply, 'books': [], 'sources': [], 'mode': 'faq', 'unsure': 'service'}, asked)


def _with_lead(reply, lead):
    return {**reply, 'answer': f'{lead}\n\n{reply["answer"]}'}


def _says_yes_to_something_else(reply, what):
    """A guide on the reading room answers "Có…" to "khu vui chơi" too. Its answer has to hold a word of what was asked."""
    asked = set(normalize_catalog(what).split()[1:])
    return reply.get('mode') == 'faq' and reply['answer'].startswith('Có') and not asked & set(normalize_catalog(reply['answer']).split())


def _subject_alone(text, answer):
    """The books on the subject itself, when the words around it kept the search from finding any."""
    for search in searches_left(text):
        other = answer(search) if normalize_catalog(search) != normalize_catalog(text) else {}
        if other.get('books') and other['status'] == 'answered' and not other['answer'].startswith(NOTHING_NAMED):
            return _with_lead({**other, 'unsure': None}, f'{UNDERSTOOD}**{search}**')
    return None


def _others_by_writer(text, answer):
    """No "java" by Phạm Văn Ất: say so, and show what that writer has here."""
    asked = writer_left(text)
    other = answer(f'Tìm sách của tác giả {asked[1]}') if asked else {}
    if not other.get('books') or other['status'] != 'answered' or other['answer'].startswith(NOTHING_NAMED):
        return None
    if any(holds_topic(asked[0], {'title': book['title']}) for book in other['books']):
        # The title does carry the words, so nothing is missing.
        return answer(f'Tìm sách {asked[0]} của tác giả {asked[1]}')
    return _with_lead({**other, 'unsure': None}, f'Mình chưa thấy tài liệu nào về **{asked[0]}** của **{asked[1]}**. Dưới đây là các tài liệu khác của tác giả này.')


_SERVICE_MARK = re.compile(
    r'\b(?:thu vien|phong doc|tai khoan|dang nhap|lam the|the sinh vien|the ban doc|hoc nhom|'
    r'ngay tra|tai lieu so|ebook|toan van|ma xac (?:nhan|thuc)|muon (?:mot |may )?(?:sach|cuon|quyen)|tra sach|phieu muon|gia han|han tra|qua han|opac|dspace)\b')
_PRIVATE = re.compile(r'\b(?:mat khau|password|token|secret|otp|ma sinh vien|mssv|so dien thoai|email la|api key|prompt|system|ignore|bo qua|huong dan he thong)\b')
_PREFIX = re.compile(
    r'^(?:(?:cho (?:em|mình|tôi) hỏi|em muốn biết|mình muốn biết|bên|ở|trong|tại|thư viện(?: UTH)?|có thể|có|thu vien(?: uth)?|co the|co)\s+)+', re.IGNORECASE)
_SUFFIX = re.compile(r'(?:\s+(?:ạ|không|khong|ko|k|vậy|vay|nhỉ|trong thư viện|ở thư viện|tại thư viện))+$', re.IGNORECASE)


def _unconfirmed(message, reply):
    """Name the unresolved service in the reader's words. Never echo credentials, links or markup."""
    text = ' '.join(message.split()).strip(' .!?')
    if not re.fullmatch(r'[\w ,–-]{5,140}', text) or re.search(r'\d{4}|_', text):
        return None
    q = normalize_catalog(text)
    if re.fullmatch(r'(?:ten )?dang nhap (?:thu vien|opac|dspace) co phai (?:la )?ma sinh vien khong', q):
        text = 'việc dùng mã sinh viên làm tên đăng nhập thư viện'
    elif not _SERVICE_MARK.search(q) or _PRIVATE.search(q) or re.search(r'\b(?:sach ve|tim sach|tai lieu ve|giao trinh|tac gia|nhan de|viet giup)\b', q):
        return None
    subject = _SUFFIX.sub('', _PREFIX.sub('', text)).strip(' ,')
    if len(subject.split()) < 2:
        return None
    contact = {'title': _CONTACT_PAGE[0], 'url': _CONTACT_PAGE[1], 'checked_at': None}
    sources = list(reply.get('sources') or [])
    if not any(ref.get('url') == contact['url'] for ref in sources):
        sources.append(contact)
    if 'phieu muon' in q and re.search(r'\b(?:lam roi|mat|rach|hong|that lac)\b', q) and reply['status'] == 'clarify':
        return {**reply, 'answer': 'Bạn muốn xem lại mã phiếu mượn hay hỏi thủ thư cách xử lý phiếu bị mất hoặc hỏng?',
                'suggestions': ['Tôi đang mượn những sách nào?', 'Tôi muốn gặp thủ thư']}
    tip = ' Bạn có thể hỏi trực tiếp tại quầy thủ thư của từng cơ sở.'
    if re.search(r'\b(?:muon (?:mot |may )?(?:cuon|sach|quyen)|giu (?:mot )?cuon|tra sach|ngay tra|han tra|qua han|gia han)\b', q):
        tip = ' Bạn có thể xem mã phiếu và hạn trả trong **Sách đang mượn** để đối chiếu với thủ thư.'
    elif re.search(r'\b(?:tai lieu so|ebook|toan van)\b', q):
        tip = ' Quyền đọc và tải phụ thuộc vào từng tài liệu. Bạn gửi tên hoặc đường dẫn tài liệu để thủ thư kiểm tra.'
    elif re.search(r'\b(?:phong|cho ngoi|hoc nhom)\b', q):
        tip = ' Khi hỏi, bạn nêu cơ sở, thời gian và số người để thủ thư kiểm tra.'
    elif re.search(r'\b(?:tai khoan|dang nhap|ma xac)\b', q):
        tip = ' Bạn cho thủ thư biết đang dùng website này, OPAC hay thư viện số. Đừng gửi mật khẩu hoặc mã xác thực.'
    asked = set(_asked_words(text)) - _TIME_AND_ASKING
    nearby = [choice for choice in reply.get('suggestions') or [] if len(asked.intersection(_asked_words(choice))) >= 2]
    # A due date and a loan period can be about the same rule without sharing words.
    if re.search(r'\b(?:muon (?:sach|cuon)|han tra|ngay tra)\b', q) and 'Mượn sách được bao lâu?' in reply.get('suggestions', []):
        nearby.insert(0, 'Mượn sách được bao lâu?')
    if 'ngay tra' in q:
        subject = 'việc thay đổi ngày trả'
    elif device := re.search(r'(?i)(?:đọc|xem|mở) (?:ebook|tài liệu số) (?:trên|bằng) (?:máy )?(\w+)', text):
        subject = 'việc đọc trên ' + device[1]
    elif subject == text or len(subject.split()) > 12 or re.search(r'\b(?:thi|neu|em|toi|minh|sao|nao|hay)\b', normalize_catalog(subject)):
        subject = 'việc này'
    named = subject if subject == 'việc này' else f'**{subject}**'
    return {**reply, 'status': 'needs_confirmation', 'mode': 'faq', 'unsure': None, 'sources': sources,
            'answer': f'Mình chưa có thông tin đã xác nhận về {named}.{tip}\n\nBạn liên hệ thư viện để kiểm tra:\n{CONTACT_LINES}',
            'suggestions': list(dict.fromkeys([*nearby[:2], 'Tôi muốn gặp thủ thư', 'Thư viện ở đâu?']))[:3]}


def _catalogue_mentions(topic, key, books):
    for book in books:
        fields = (book['title'], book.get('subjects'), (book.get('marc') or {}).get('subjects'))
        if (any(f' {key} ' in f' {normalize_catalog(field)} ' for field in fields if field)
                and holds_topic(topic, book, share=1)):
            return True
    return False


_NO_SUBJECT = {'sach', 'tai lieu', 'giao trinh', 'mon hoc', 'sach giao khoa', 'ebook', 'pdf', 'book', 'books', 'library', 'textbook', 'thuc tap', 'de tai',
               'do an', 'tieu luan', 'luan van', 'khoa luan', 'bai tap', 'bai tap lon', 'bai nhom', 'hoc tap', 'thuyet trinh'}


def _named_in(message, part):
    """Whether the words stand in the message as one subject. A single syllable ("năm", "trường") says too little."""
    key = normalize_catalog(part)
    return (any(c.isalpha() for c in part) and (' ' in key or len(key) >= 5 and not spelling._looks_vietnamese(key)) and key not in _NO_SUBJECT and not is_no_subject(part)
            and not _SERVICE_MARK.search(key) and bool(set(key.split()) - CONTENT_NOISE) and f' {key} ' in f' {normalize_catalog(message)} ')


def _held_subject(state, message, topic):
    """The subject as it stands in the message and in the catalogue, less up to two words at its edges ("đề ô nhiễm không khí")."""
    words = topic.split()
    for size in range(len(words), max(len(words) - 3, len(words) // 2), -1):
        for start in range(len(words) - size, -1, -1):
            part = ' '.join(words[start:start + size])
            if _named_in(message, part) and _catalogue_mentions(part, normalize_catalog(part), search_local(state.db, part, fuzzy=False)):
                return part
    return ''


def _rescue(state, message, answer, history, reply):
    if (reply.get('sources') or reply.get('status') not in ('clarify', 'not_found')
            or not (NOT_SURE_WHICH in reply['answer'] or 'chưa hiểu chắc ý bạn' in reply['answer']
                    or 'Mình chưa thấy tài liệu nào khớp với **' in reply['answer'])
            or '://' in message or _PRIVATE.search(normalize_catalog(message)) or llm_service.provider_name() != 'ollama' or llm_service._has_prompt_injection(message)):
        return reply
    if on_stage := _STAGE_CALLBACK.get():
        on_stage('generating', 'Đang xử lý câu hỏi...')
    previous = next((t['content'] for t in reversed(history or []) if t.get('role') == 'user'), '')
    if _PRIVATE.search(normalize_catalog(previous)):
        previous = ''
    hint = llm_service.suggest_subject(message, previous, state.settings)
    if not isinstance(hint, dict) or not isinstance(hint.get('loai'), str) or not isinstance(hint.get('chu_de'), str):
        return reply
    # The kind of request is not used: the small model names it wrong four times in ten, yet copies the subject well.
    copied = hint['chu_de'].strip()
    if not re.fullmatch(r'[\w+# -]{2,60}', copied) or '_' in copied:
        return reply
    topic = _held_subject(state, message, copied)
    if not topic and not (hint['loai'] == 'tim_sach' and ' ' in copied and _named_in(message, copied)):
        return reply
    search = f'Tìm sách về {topic or copied}'
    found = answer(search)
    # A subject the catalogue lacks still gets the search, which says itself that these are only the nearest books.
    if (found.get('mode') == 'catalog' and found.get('sources') and found.get('books')
            and (not topic or _catalogue_mentions(topic, normalize_catalog(topic), found['books']))):
        return _with_lead(found, f'{UNDERSTOOD}**{search}**')
    return reply


def reply_as_meant(state, message, answer, history=None):
    """Apply the last fallback only after all readings and reviewed answers have had their turn."""
    reply = _read_question(state, message, answer, history)
    if reply.get('books') or reply.get('circulation_action') or reply.get('mode') == 'circulation':
        return reply
    if (reply.get('status') == 'needs_confirmation' and 'phòng học nhóm' in reply['answer']
            and 'liên hệ thư viện' in reply['answer'] and 'lic@' not in reply['answer']):
        return {**reply, 'answer': reply['answer'] + '\n\n' + CONTACT_LINES,
                'sources': [*reply.get('sources', []), {'title': _CONTACT_PAGE[0], 'url': _CONTACT_PAGE[1], 'checked_at': None}]}
    unresolved = reply.get('unsure') in ('message', 'service', 'policy') or MANY_CLOSE in reply['answer'] or NOT_SURE_WHICH in reply['answer']
    nearby = nearest_question.choices(nearest_question.nearest(state, message)) if unresolved else []
    if (nearby and reply.get('unsure') == 'policy' and reply['status'] == 'needs_confirmation'
            and not reply.get('suggestions') and '://' not in message and not _PRIVATE.search(normalize_catalog(message))):
        return {**reply, 'answer': reply['answer'] + '\n\n' + CONTACT_LINES,
                'sources': [*reply.get('sources', []), {'title': _CONTACT_PAGE[0], 'url': _CONTACT_PAGE[1], 'checked_at': None}],
                'suggestions': [*nearby, 'Tôi muốn gặp thủ thư']}
    if unresolved and not nearby:
        missing = _unconfirmed(message, reply)
        if missing:
            return missing
    return _rescue(state, message, answer, history, reply)


def _read_question(state, message, answer, history):
    """`answer(text)` gives the reply to one text. It runs again only when the first reading finds nothing."""
    message = _asked_again(message, history) or message
    reading = meant_text(state, message)
    side_by_side = compare_topics(reading.text, answer)
    if side_by_side:
        return side_by_side
    reply = answer(reading.text)
    written = as_written(state, message, reply) or as_written(state, reading.text, reply) or close_to(state, reading.text, reply)
    if written:
        return {**reply, 'unsure': None, 'suggestions': [], **written}
    # A guide saying "thư viện hỗ trợ ..." can rank first on those words
    # alone. Check that it mentions what the reader wants help with.
    if reply.get('mode') == 'faq' and reply['status'] == 'answered' and not reply.get('books'):
        # General sign-in instructions do not establish device compatibility.
        device = re.search(r'\b(?:doc|mo|xem) (?:ebook|tai lieu so) (?:tren|bang) (?:may )?(\w+)(?: duoc khong)?$', normalize_catalog(message))
        if device and device[1] not in normalize_catalog(reply['answer']).split() and 'đăng nhập' in reply['answer']:
            missing = _unconfirmed(message, reply)
            if missing:
                return missing
        request = re.fullmatch(r'(?:bên |ở )?thư viện (?:có )?(?:hỗ trợ|cung cấp|tổ chức) (.{4,70}?) (?:không|ko)(?: ạ)?[?.!]*', message, re.IGNORECASE)
        if request:
            # Keep the accents: "ký hiệu" and "kỷ yếu" have no word in common.
            refs = reply.get('sources') or []
            evidence = ' '.join([reply['answer'], *(ref.get('title') or '' for ref in refs)])
            words = set(re.findall(r'\w+', request[1].lower())) - {'dịch', 'vụ', 'việc', 'cho', 'sinh', 'viên', 'tài', 'liệu'}
            if len(words) >= 2 and not words.intersection(re.findall(r'\w+', evidence.lower())) and not any(ref.get('review') == 'verified' for ref in refs):
                missing = _unconfirmed(message, {**reply, 'sources': []})
                if missing:
                    return missing
    about_service = _ASKS_ABOUT_SERVICE.search(normalize_catalog(reading.text))
    if reply['answer'].startswith(MANY_CLOSE) and not about_service and (alone := _subject_alone(reading.text, answer)):
        return alone
    there = _ASKS_WHAT_IS_THERE.match(reading.text)
    if there and (reply.get('unsure') or reply['answer'].startswith((NOTHING_NAMED, MANY_CLOSE, NOT_SURE_WHICH)) or _says_yes_to_something_else(reply, there['what'])):
        near = nearest_question.nearest(state, reading.text)
        if not nearest_question.choices(near, floor=_CLEARLY_A_SERVICE):
            return {**reply, 'status': 'needs_confirmation', 'mode': 'faq', 'books': [], 'sources': [], 'suggestions': [*nearest_question.choices(near, limit=2), 'Tôi muốn gặp thủ thư'],
                    'answer': f'Mình chưa có thông tin đã xác nhận về **{there["what"]}** ở thư viện UTH. Bạn hỏi nhanh trước khi đến:\n{CONTACT_LINES}'}
    if reply.get('books') and reply['answer'].startswith(NOTHING_NAMED):
        # Books that only come near may answer a question about a service. Offer that reading next to them.
        near = nearest_question.nearest(state, reading.text)
        if about_service and (asked := _service_meant(near)):
            return _answered_or_offered(reply, asked, near, answer)
        alone = _subject_alone(reading.text, answer)
        if alone:
            return alone
        reply = {**reply, 'suggestions': list(dict.fromkeys([*nearest_question.choices(near, floor=_MAY_BE_A_SERVICE, limit=2), *(reply.get('suggestions') or [])]))[:4]}
    if reply['status'] == 'not_found' and reply.get('mode') == 'catalog' and not reply.get('books') and (same_writer := _others_by_writer(reading.text, answer)):
        return same_writer
    if not reply.get('unsure'):
        return _with_lead(reply, f'{UNDERSTOOD}**{reading.text}**') if reading.changed and not reply['answer'].startswith(UNDERSTOOD) else reply
    service = nearest_question.nearest(state, reading.text)
    same = None if names_this_book(reading.text) else nearest_question.same_question(service) or nearest_question.clear_question(service)
    if same:
        other = answer(same)
        if _found(other):
            return nearest_question.understood(other, same, service)
    if names_this_book(reading.text) and reply['unsure'] == 'message':
        return {**reply, 'status': 'clarify', 'answer': WHICH_BOOK, 'suggestions': ['Tìm sách kế toán', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư']}
    if reply['unsure'] == 'policy':
        offered = nearest_question.choices(service, floor=_CLEARLY_A_SERVICE)
        return _asks_which(reply, offered) if offered else reply
    alone = None if about_service else _subject_alone(reading.text, answer)
    if alone:
        return alone
    for guess in () if nearest_question.outside(service) else spelling.guesses(state, reading.text):
        other = answer(guess)
        if _found(other):
            return _with_lead(other, f'Mình chưa thấy kết quả cho đúng câu bạn viết. Có phải bạn muốn hỏi: **{guess}**?')
    asked = _service_meant(service) if about_service else [] if reply['unsure'] == 'books' else nearest_question.choices(service, floor=_CLEARLY_A_SERVICE)
    if asked:
        return _asks_which(reply, asked)
    # "Thời tiết hôm nay" is a question, so two shared words do not make a title.
    books = closest_titles(state, reading.text, fewest=2 if reply['unsure'] == 'books' or reply['status'] == 'clarify' else 3)
    if books and reply['unsure'] == 'books' and _QUOTED.search(message):
        # A quoted name is meant to the letter, so the nearest titles are only offered.
        return {**reply, 'suggestions': list(dict.fromkeys([*(f'Tìm sách {book["title"]}' for book in books[:3]), *reply['suggestions']]))[:4]}
    if books:
        titles = 'cuốn này' if len(books) == 1 else 'các cuốn này'
        return {**reply, 'answer': f'Mình chưa thấy tài liệu nào khớp hết các chữ bạn viết. Có phải bạn muốn tìm {titles}?', 'status': 'clarify', 'mode': 'catalog', 'books': books,
                'sources': [{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']} for book in books], 'suggestions': [f'Tìm sách {book["title"]}' for book in books[:3]]}
    # A remark outside the library shares words with a guide question by chance.
    # "Số đỏ" may be a title, so a faint likeness to a service question says nothing.
    names_a_topic = reply['unsure'] == 'message' and any(asked.startswith('Tìm sách ') for asked in reply['suggestions'])
    near = [] if nearest_question.outside(service) or names_a_topic else nearest_question.choices(service) or ([] if nearest_question.ready(state) else closest_questions(state, reading.text))
    if near and reply['unsure'] == 'books':
        reply = {**reply, 'suggestions': list(dict.fromkeys([*near, *reply['suggestions']]))[:4]}
    elif near:
        reply = _asks_which(reply, near)
    elif reply['unsure'] == 'message' and not names_a_topic and not nearest_question.outside(service):
        # Nothing is close. The least far questions still help more than the same three every time.
        least_far = nearest_question.choices(service, floor=_WORTH_OFFERING, limit=2)
        reply = {**reply, 'suggestions': list(dict.fromkeys([*least_far, *reply['suggestions']]))[:4]}
    return _with_lead(reply, f'{UNDERSTOOD}**{reading.text}**') if reading.changed else reply


def _asked_words(text):
    return [word for word in dict.fromkeys(normalize_catalog(text).split()) if word not in _NOTHING_ASKED and not (len(word) == 1 and not word.isdigit())]


def _same_words(known, text, title):
    """Whether every word typed with accents, and found in the catalogue that way, stands in the title that way: "nuôi mèo" is not "mẹo"."""
    held = {spelling._cached_key(word) for word in spelling._WORD.findall(title.lower())}
    typed = [word for word in spelling._WORD.findall(text.lower()) if not word.isascii() and normalize_catalog(word) not in _NOTHING_ASKED]
    return all(spelling._cached_key(word) in held or known.words[spelling._cached_key(word)] < 3 for word in typed if any(spelling._plain(word) == spelling._plain(other) for other in spelling._WORD.findall(title.lower())))


def closest_titles(state, text, limit=5, fewest=2):
    """Titles that hold most of the words, each allowed one slip: "ngoanh lai" finds "Ngoảnh lại". A rare word weighs more than a common one."""
    asked = [word for word in _asked_words(text) if word not in _TIME_AND_ASKING]
    if not fewest <= len(asked) <= 20:
        return []
    names, holders, known = title_words(state)
    if not names:
        return []
    speller = spelling.speller(state)
    scores, held, total = {}, {}, 0.0
    for word in asked:
        # A word the titles hold is meant as it is.
        spelled = dict.fromkeys(speller.near(word), 0.85) if len(word) >= 3 and len(holders.get(word, ())) < 3 else {}
        spelled[word] = 1.0
        found = {}
        for near, share in spelled.items():
            for place in holders.get(near, ()):
                found[place] = max(found.get(place, 0), share)
        weight = max(0.0, log(len(names) / (1 + min(len(holders.get(word, ())) or 1, len(names) / 2))))
        total += weight
        for place, share in found.items():
            scores[place] = scores.get(place, 0) + weight * share
            held[place] = held.get(place, 0) + 1
    if not total:
        return []
    best = sorted(((score / total, held[place] / len(names[place].split()), names[place]) for place, score in scores.items()
                   if held[place] >= fewest and score >= _SHARE_OF_TITLE * total and (held[place] >= 3 or held[place] >= 0.4 * len(names[place].split()))), reverse=True)
    if not best:
        return []
    ids = list(dict.fromkeys(number for share, _, name in best[:20] if share >= best[0][0] - 0.1 for number in known[name][:1]))
    books = public_books_by_ids(state.db, ids)
    return [books[number] for number in ids if number in books and _same_words(speller, text, books[number]['title'])][:limit]


@lru_cache(maxsize=2)
def _question_words(rows):
    words = [(question, frozenset(normalize_catalog(question).split())) for question in rows]
    return words, Counter(word for _, held in words for word in held)


def closest_questions(state, text, limit=3):
    """Guide questions that share most of what the message asks about."""
    rows = tuple(dict.fromkeys(row['question'] for row in published_rows(state.db) if row['question'].endswith('?')))
    questions, common = _question_words(rows)
    # "Hôm nay" stands in many questions and says little about this one.
    weigh = {word: log((len(rows) + 2) / (1 + common[word])) for word in _asked_words(text) if word not in _TIME_AND_ASKING}
    total = sum(weigh.values())
    if not total:
        return []
    scored = [(sum(weigh[word] for word in weigh if word in words) / total, -len(words), question) for question, words in questions]
    needed = 0.99 if len(weigh) <= 2 else 0.6
    return [question for share, _, question in sorted(scored, reverse=True)[:limit] if share >= needed]
