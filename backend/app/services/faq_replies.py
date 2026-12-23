"""Replies taken word for word from the published guides."""

import re
from copy import deepcopy
from functools import lru_cache

from .catalog import is_book_request
from .library_scope import OUTSIDE_TASK, outside_definition
from .opening_hours import asks_library_hours
from .rag_service import keyword_search, normalize, tokens
from .replies import result, source
from .retrieval import expand_library_terms

_FAQ_CONNECTOR = (r'đồng thời|dong thoi|với lại|voi lai|ngoài ra|ngoai ra|'
                  r'bên cạnh đó|ben canh do|thêm nữa|them nua')
_FAQ_BOUNDARY = re.compile(
    rf'[?？;；]+\s*|\n+|(?:,\s*|\s+)(?:{_FAQ_CONNECTOR})[,:]?\s+', re.IGNORECASE)
_FAQ_JOIN = re.compile(
    r'\s+v[àa]\s+(?=(?:cách|cach|quên|quen|làm sao|lam sao|làm thế nào|lam the nao|'
    r'thư viện|thu vien|em muốn|em muon|tôi muốn|toi muon)\b)', re.IGNORECASE)
_FAQ_LIST_PREFIX = re.compile(
    r'^\s*(?:[-•*]\s+|\(?[1-3][.)]\s*|(?:ý|y|câu|cau)\s*[1-3]\s*[:.)-]\s*)', re.IGNORECASE)
_FAQ_CONTINUATION = re.compile(rf'^(?:{_FAQ_CONNECTOR}|và|va)[,:]?\s+', re.IGNORECASE)


def guide_parts(question):
    parts = []
    for raw in _FAQ_BOUNDARY.split(question):
        part = _FAQ_LIST_PREFIX.sub('', raw.strip(' ,\t\r'))
        part = _FAQ_CONTINUATION.sub('', part).strip()
        if part:
            parts.extend(_FAQ_JOIN.split(part))
    return parts


_GUIDE_CATEGORIES = frozenset({
    'opac', 'support', 'resources', 'reading_room', 'computers', 'orientation',
    'publishing', 'borrowing_guide', 'general', 'library_rules', 'digital_library',
})


def _rank_guide_part(q, rows):
    # Some exact aliases consist entirely of Vietnamese stop words.
    if not tokens(q):
        return [(r, 10) for r in rows if any(normalize(s) == q for s in (r['question'], *r['aliases']))]
    ranked = keyword_search(q, rows)
    if ranked and ranked[0][1] >= 1:
        return ranked
    # Keep the service name intact while removing conversational framing.
    compact = re.sub(r'^(?:con |(?:em |toi |minh )?muon |lam sao (?:de )?)', '', q)
    compact = re.sub(r' (?:kieu gi|thi sao|thi vao dau)$', '', compact)
    compact = re.sub(r' thi lam sao$', ' the nao', compact)
    compact = re.sub(r'^(thu vien so(?: uth)?) truy cap o dau$', r'\1 o dau', compact)
    if compact != q and len(compact.split()) >= 2:
        alternative = keyword_search(compact, rows)
        if alternative and (not ranked or alternative[0][1] > ranked[0][1]):
            ranked = alternative
    if re.fullmatch(r'lien he thu vien(?: uth)?(?: o dau)?', compact):
        ranked = [pair for pair in ranked if pair[0]['category'] == 'support']
    return ranked


def reader_guide(row):
    text = row['answer'].strip()
    if row['category'] == 'orientation':
        # The LIC training page has a misleading slug. Keep the editorial note out of replies.
        text = text.partition('Dù URL chứa chữ photo-scan')[0].strip() or text
    return text


def reviewed_reply(rows):
    pending = any(row['status'] == 'needs_confirmation' for row in rows)
    text = '\n\n'.join(row['answer'] for row in rows)
    if len(rows) > 1:
        # Say a caveat the entries share once, after the last of them.
        sentences = [re.split(r'(?<=[.!?])\s+', row['answer']) for row in rows]
        shared = [line for line in sentences[0] if all(line in other for other in sentences[1:])]
        text = '\n'.join('- ' + ' '.join(s for s in lines if s not in shared) for lines in sentences)
        text += '\n\n' + ' '.join(shared) if shared else ''
    return result(text, 'needs_confirmation' if pending else 'answered',
                  [source(row) for row in rows])


def find_direct_guide(query, ranked):
    """Use the complete reviewed guide when only conversational words are extra."""
    if len(ranked) != 1:
        return False
    row, score = ranked[0]
    if not 0.8 <= score < 0.85 or row['category'] not in _GUIDE_CATEGORIES:
        return False
    if row['status'] not in ('verified', 'reviewed_public') or len(row['answer']) > 1200:
        return False
    words = normalize(query)
    phrases = {normalize(keyword) for keyword in row['keywords']}
    if sum(' ' in phrase and f' {phrase} ' in f' {words} ' for phrase in phrases) < 2:
        return False
    content = re.sub(r'\b(?:to chuc|cho em hoi|cho minh hoi|xin hoi)\b', ' ', words)
    metadata = ' '.join([row['question'], *row['aliases'], *row['keywords']])
    return tokens(content) <= tokens(metadata)


@lru_cache(maxsize=2048)
def _published_terms(question, aliases):
    return frozenset(normalize(text) for text in (question, *aliases))


@lru_cache(maxsize=256)
def public_reply(answer, reference):
    # Only reviewed content, never user input, history or personalized results.
    return result(answer, sources=[dict(reference)])


def reader_faq(q, get_rows, history=None):
    """Resolve explicit service questions before words like 'mượn' trigger a catalog search."""
    if not re.search(r'\b(?:the|phong doc|doc xong|truoc khi|lam mat|rach|uot|hong|boi thuong|'
                     r'dspace|thu vien so|toan van|may tinh|laptop|tai duoc pdf)\b', q):
        return None
    last_user = next((normalize(t['content']) for t in reversed(history or []) if t['role'] == 'user'), '')
    query = re.sub(r'^(?:(?:cho )?(?:em|minh|toi) (?:xin )?hoi |xin hoi )', '', q)
    query = re.sub(r' (?:a|nhe)$', '', query)
    if re.fullmatch(r'(?:(?:em|minh|toi) )?(?:co the )?dung (?:gmail|email|mail) (?:ca nhan|rieng) '
                    r'(?:de )?dang ky (?:dspace|thu vien so(?: uth)?)(?: duoc)? khong', query):
        query = 'dung email nao de dang ky thu vien so'
    elif (
        (re.search(r'\b(?:dspace|thu vien so)\b', query)
         and re.search(r'\bkhong (?:tai|doc|xem) duoc(?: pdf| toan van)?\b', query))
        or (re.search(r'\b(?:dspace|thu vien so)\b', last_user)
            and re.fullmatch(r'(?:(?:tai sao|vi sao|sao) )?(?:em )?dang nhap roi (?:ma )?(?:van )?khong tai duoc pdf', query))
    ):
        query = 'cach xem toan van tren dspace'
    variants = {query, re.sub(r'^(?:em|minh|toi) ', '', query)}
    matches = [row for row in get_rows()
               if not variants.isdisjoint(_published_terms(row['question'], tuple(row['aliases'])))]
    if len(matches) != 1 or matches[0]['category'] not in ('library_rules', 'digital_library'):
        return None
    row = matches[0]
    status = 'needs_confirmation' if row['status'] == 'needs_confirmation' else 'answered'
    ref = source(row)
    if ref.get('review') and len(row['answer']) <= 8192:
        return deepcopy(public_reply(row['answer'], tuple(ref.items())))
    return result(row['answer'], status, sources=[ref])


def service_detail(q, get_rows):
    """Answer narrow service questions only when the published guide is unambiguous."""
    if re.search(r'\b(?:gia han|qua han|muon ve|dem ve|tra sach|mo cua|dong cua|phong doc nhom|hoc nhom|'
                 r'tim sach|tim tai lieu|goi y sach|muon sach|muon tai lieu|lop lap trinh)\b', q):
        return None
    reading = 'phong doc' in q
    booking = reading and re.search(r'\b(dat cho|giu cho|dat truoc|dang ky truoc)\b', q)
    laptop = reading and re.search(r'\b(laptop|may tinh ca nhan|may tinh xach tay)\b', q)
    training = (re.search(r'\b(tap huan|lop huong dan|lop dao tao|huong dan su dung|huong dan cach su dung)\b', q)
                and re.search(r'\b(thu vien|tra cuu|co so du lieu|csdl|opac)\b', q)
                and re.search(r'\b(tan sinh vien|sinh vien moi|nam nhat|dang ky|lich hoc|hoc phi|tap huan)\b', q))
    if not (booking or laptop or training) or (reading and training):
        return None
    rows = get_rows()
    category = 'reading_room' if reading else 'orientation'
    guides = [r for r in rows if r['category'] == category]
    if len(guides) != 1 or guides[0]['status'] not in ('reviewed_public', 'verified'):
        return None
    guide = guides[0]
    if any(r['id'] != guide['id'] and normalize(r['question']) == normalize(guide['question']) for r in rows):
        return None
    text = reader_guide(guide)
    refs = [source(guide)]
    if booking:
        if re.search(r'\b(dat cho|giu cho|dat truoc|dang ky)\b', normalize(text)):
            return None
        text = 'Hướng dẫn phòng đọc chưa nêu có cần đặt chỗ trước hay không. Bạn hãy hỏi thủ thư trước khi đến.'
    elif laptop:
        if re.search(r'\b(wifi|sac pin|o cam|mang internet|in an|may tinh cua thu vien)\b', q):
            return None
        device = r'\b(laptop|may tinh ca nhan|may tinh xach tay)\b'
        if not re.search(device, normalize(text)):
            return None
        # Drop unrelated shelf and checkout instructions, retaining card requirements and restrictions.
        if not re.search(r'\b(sach|tai lieu|vo|dung cu|tra cuu)\b', q):
            sentences = re.split(r'(?<=[.!?])\s+', text)
            text = ' '.join(s for s in sentences if re.search(device, normalize(s))
                            or not re.search(r'\b(ke sach|chi dan ke|mang tai lieu ra|doc xong|ghi muon)\b', normalize(s)))
        return result(text, sources=refs)
    elif not re.search(r'\b(dang ky|lich hoc|hoc phi|khi nao)\b', q):
        return result(text, sources=refs)
    contact = next((r for r in rows if r['category'] == 'support' and r['status'] in ('verified','reviewed_public')
                    and normalize(r['question']).startswith('lien he thu vien')), None)
    if contact:
        text += '\n\n' + re.split(r'(?<=[.!?])\s+', contact['answer'].strip(), maxsplit=1)[0]
        refs.append(source(contact))
    return result(text, 'needs_confirmation', refs)


def combined_faq(question, get_rows):
    """Pair independent questions with reviewed passages, without invoking tools or generating claims."""
    if len(question) > 600 or '://' in question:
        return None
    parts = guide_parts(question)
    if not 2 <= len(parts) <= 3:
        return None
    rows = get_rows()
    # Do not split an existing compound FAQ or a single known alias.
    whole = keyword_search(question, rows)
    if whole and whole[0][1] >= 1:
        return None
    selected = []
    missing = []
    for position, part in enumerate(parts, 1):
        part = expand_library_terms(part)
        q = re.sub(r'^(?:em|toi|minh) (?:muon biet|muon hoi|can biet|xin hoi) ', '', normalize(part))
        if len(q.split()) < 3 or OUTSIDE_TASK.search(q) or outside_definition(part):
            return None
        ranked = _rank_guide_part(q, rows)
        if not ranked:
            if (re.fullmatch(r'thu vien(?: uth)? co .+ khong', q)
                    and not asks_library_hours(q) and not is_book_request(part)
                    and not re.search(r'\b(muon|tra|han|phi|phat|tai khoan|sach|tai lieu)\b', q)):
                missing.append(position)
                continue
            return None
        row, score = ranked[0]
        if score < 0.65 or (len(ranked) > 1 and score - ranked[1][1] < 0.10):
            return None
        pending_rule = row['category'] in ('fees', 'policy') and row['status'] == 'needs_confirmation' and score >= 1
        if not pending_rule and (
            row['category'] not in _GUIDE_CATEGORIES or row['status'] not in ('reviewed_public', 'verified')
            or re.search(r'\b(phi|phat|qua han|gia han|han tra|bao nhieu ngay|dang muon|mo cua|dong cua)\b', q)
        ):
            return None
        if any(normalize(other['question']) == normalize(row['question'])
               and other['answer'].strip() != row['answer'].strip() for other in rows):
            return None
        if row not in selected:
            selected.append(row)
    if len(selected) + len(missing) < 2 or all(row['status'] == 'needs_confirmation' for row in selected):
        return None
    return guide_reply(selected, missing)


def guide_reply(selected, missing=()):
    sections = []
    status = 'answered'
    for number, row in enumerate(selected, 1):
        url = row['source_url'].replace('(', '%28').replace(')', '%29')
        answer = reader_guide(row)
        if row['status'] == 'needs_confirmation':
            status = 'needs_confirmation'
            answer = 'Thư viện chưa xác nhận quy định hiện hành cho nội dung này. Bạn hãy hỏi thủ thư trước khi áp dụng.'
            if row['category'] == 'resources' and 'proquest' in normalize(row['question']):
                answer = row['answer']
            elif row['category'] == 'renewal':
                answer = 'Hãy xem các khoản mượn trên OPAC và hỏi thủ thư về điều kiện gia hạn. Chatbot chưa thực hiện gia hạn.'
            elif row['category'] == 'policy' and 'muon sach' in normalize(row['question']):
                answer = 'Hãy xem hạn trả trên OPAC. Thư viện cần xác nhận thời hạn mượn và cách tính ngày giữ chỗ.'
            elif row['category'] == 'support' and 'phong hoc nhom' in normalize(row['question']):
                answer = 'Chatbot chưa đặt phòng. Hãy liên hệ thư viện để xác nhận phòng trống và cách đăng ký.'
        sections.append(f"**{row['question']}**\n\n{answer}\n\n[Xem nguồn {number}]({url})")
    for position in missing:
        status = 'needs_confirmation'
        sections.insert(position - 1, f'**Ý {position}**\n\nMình chưa tìm được nguồn xác nhận dịch vụ này. '
                        'Bạn hãy liên hệ thủ thư để kiểm tra.')
    return result('\n\n'.join(sections), status, sources=[source(row) for row in selected])
