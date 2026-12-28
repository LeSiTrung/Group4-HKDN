"""Keep the item named by the reader when a nearby guide wins retrieval."""
import re
import unicodedata

from . import spelling
from .catalog import normalize_catalog
from .everyday import without_courtesy
from .knowledge import published_rows
from .library_scope import NON_LIBRARY_SERVICE
from .reader_help import _CONTACT_PAGE, CONTACT_LINES
from .replies import source

CLOSEST_GUIDE = 'Mình chưa chắc đây là điều bạn hỏi. Hướng dẫn gần nhất: '
_PRIVATE = re.compile(r'\b(?:mat khau|password|token|secret|otp|ma sinh vien|mssv|so dien thoai|email la|api key|prompt|system|ignore|bo qua|huong dan he thong)\b')
_LOCATION = r'(?:(?:o|tai|trong) )?(?:co so|cs) ?[123]'
_ASKS_WHAT_IS_THERE = re.compile(
    rf'(?:(?:da|ad|oi|ben|o|tai|trong|cho (?:em|minh|toi) hoi|{_LOCATION}) )*'
    rf'(?:(?:thu vien|phong doc|truong)(?: (?:truong|minh|uth|nay|{_LOCATION}))* |'
    rf'{_LOCATION} |(?=co .+ (?:trong thu vien|{_LOCATION}) ))co (?!so ?[123]\b)'
    r'(?:cung cap |trang bi |ho tro )?(?P<what>.+?)'
    rf'(?: (?:(?:danh )?cho sinh vien(?: (?:dung|su dung))?|de dung|trong thu vien|{_LOCATION}))*'
    r' (?:khong|ko|k|hong)(?: (?:a|vay|ad|nhi|ban|nhe|nha))*')
# Leave catalogue searches and questions about rules or actions to their own handlers.
_OTHER_REQUEST = re.compile(
    r'^(?:sach|cuon|quyen|giao trinh|tai lieu|luan van|luan an|khoa luan|ebook|tap chi|'
    r'duoc|phai|can|mat|tinh phi|thu phi|mo|dong|lam viec|cho phep|cho muon|muon|tra|gia han|'
    r'thanh ly|ban sach|the|con|yeu cau|quy dinh|gio mo cua|gioi thieu|goi y|huong dan)\b| duoc$')
# A plain "Có", or a guess at another question, reads as a yes. So does a guide on ordinary machines for a special kind.
# Any other guide informs without confirming: "có thư viện số không" gets the way to open it.
_READS_AS_YES = re.compile(r'Có\b|Mình hiểu bạn muốn hỏi')
_ROOM_OR_EQUIPMENT = re.compile(r'(?:sieu )?(?:may|ban|ghe|o|mang|phong)\b')
# Choices to pick from help with "website" or "chính sách phạt", not with a place or an object the library may lack.
_PLACE_OR_THING = re.compile(rf'{_ROOM_OR_EQUIPMENT.pattern}|(?:khu|goc|quay|tu|cho|do|thiet bi|dich vu|chuong trinh|lop|cau lac bo)\b')
# Equivalent wording already used by the reading-room and computer guides.
_EQUIVALENT = {
    'phong tu hoc': 'ban ghe tu hoc', 'may tinh tra cuu': 'may de tra cuu',
    'may tinh de tra cuu': 'may de tra cuu', 'may tinh de hoc tap': 'may de tra cuu va hoc tap',
    'may tinh ket noi internet': 'may tinh internet',
    'dieu hoa': 'may lanh', 'may dieu hoa': 'may lanh', 'o dien': 'o cam dien',
}


def _asked_item(message):
    if len(message) > 160:
        return None
    text = without_courtesy(unicodedata.normalize('NFC', ' '.join(message.split()))).strip(' .!?')
    if not re.fullmatch(r'[\w ,–-]+', text) or '_' in text:
        return None
    q = normalize_catalog(text)
    match = _ASKS_WHAT_IS_THERE.fullmatch(q)
    if not match or _OTHER_REQUEST.search(match['what']) or _PRIVATE.search(q):
        return None
    # Slice by word, preserving the reader's spelling and accents.
    words = list(re.finditer(r'\w+', text))
    if len(words) != len(q.split()):
        return None
    first = q[:match.start('what')].count(' ')
    last = first + len(match['what'].split()) - 1
    return text[words[first].start():words[last].end()]


def _says_yes_to_something_else(reply, what):
    """Each item needs a whole phrase in one citation, never words from separate sources."""
    evidence = [ref['excerpt'] for ref in reply.get('sources', []) if ref.get('excerpt')]
    if not evidence:
        evidence = [reply['answer'].split('\n\n')[-1]]
    texts = [f' {normalize_catalog(text)} ' for text in evidence]
    for part in re.split(r',| (?:và|va) ', what, flags=re.IGNORECASE):
        item = normalize_catalog(part)
        # Charging a personal device is an existing use of an outlet. Keep
        # the device list bounded to the charging service in reader_help.
        charging = re.fullmatch(r'(o \w+(?: dien)?) (?:(?:de|cho (?:em|minh|toi)) )?(?:cam )?sac (?:laptop|dien thoai|may|pin)(?: luon)?', item)
        if charging and any(spelling._distance(charging[1], outlet) <= 1 for outlet in ('o dien', 'o cam', 'o cam dien')):
            item = 'o cam dien'
        if not any(f' {item} ' in text or f' {_EQUIVALENT.get(item, item)} ' in text for text in texts):
            return True
    return False


def check_availability(state, message, reply):
    # The API may rephrase a question after the assistant selects a guide.
    # Check the original wording as well, keeping specific cautions intact.
    if (reply.get('mode') not in ('faq', 'rag', 'fallback') or reply.get('books')
            or reply.get('mode') == 'rag' and reply['status'] == 'clarify'
            or reply.get('circulation_action') or reply['answer'].startswith('Mình không thể')
            or reply['status'] == 'needs_confirmation' and not reply['answer'].startswith(CLOSEST_GUIDE)):
        return reply
    what = _asked_item(message)
    if not what or (reply['status'] == 'not_found' and NON_LIBRARY_SERVICE.search(normalize_catalog(what))):
        return reply
    if reply['status'] == 'clarify' and not _PLACE_OR_THING.match(normalize_catalog(what)):
        return reply
    if reply['status'] == 'answered' and not _READS_AS_YES.match(reply['answer']) and not _ROOM_OR_EQUIPMENT.match(normalize_catalog(what)):
        return reply
    if reply['status'] == 'answered' or reply['answer'].startswith(CLOSEST_GUIDE):
        if not _says_yes_to_something_else(reply, what):
            return reply
        # An alias may name the item while its answer only gives instructions.
        item = f' {normalize_catalog(what)} '
        refs = [ref for ref in reply.get('sources', []) if ref.get('excerpt')]
        if refs and any(source(row) in refs and any(item in f' {normalize_catalog(s)} ' for s in (row['question'], *row['aliases']))
                        for row in published_rows(state.db)):
            return reply
    # A model number or power rating is part of the request. Check it
    # before masking long numbers that might identify a reader.
    what = re.sub(r'\d{4,}', '…', what)
    return {**reply, 'status': 'needs_confirmation', 'mode': 'faq', 'unsure': None,
            'sources': [{'title': _CONTACT_PAGE[0], 'url': _CONTACT_PAGE[1], 'checked_at': None}],
            'suggestions': ['Tôi muốn gặp thủ thư'],
            'answer': f'Mình chưa có thông tin đã xác nhận về **{what}** ở thư viện UTH. '
                      f'Bạn hỏi nhanh trước khi đến:\n{CONTACT_LINES}'}
