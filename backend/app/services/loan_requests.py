"""Borrowing, renewing and cancelling a loan from the chat, always confirmed by the reader."""

import re

from .catalog import (
    book_position,
    is_borrowing_procedure,
    normalize_catalog,
    public_book,
    search_books,
)
from .circulation import (
    READ_ON_SITE,
    attach_circulation,
    build_book_circulation,
    format_vnd,
    list_user_loans,
    user_summary,
)
from .followup import spell_position
from .named_title import typed_title
from .rag_service import normalize
from .replies import format_iso_vn, result
from .topic_request import search_topic, topic_share, typed_query

_CIRC_EXCLUDED = re.compile(
    r'\b(?:sach mau|thu vien mau|lien thu vien|mltv|o dau|the nao|lam sao|can gi|'
    r'can chuan bi|thu tuc|quy trinh|bao lau|bao gio|khi nao|phai tra|vi sao|tai sao|'
    r'may ngay|toi da|phi|phat|con roi|co nhung|(?:qua|trong|tren) (?:chatbot|(?:doan |khung |o )?chat)|'
    r'tai day|truc tiep trong|co duoc khong|duoc may|bao nhieu cuon|goi y|de xuat|tu van|nen muon|'
    r'khac|phan biet|the sinh vien|the ban doc|the thu vien|the cua|bang the|muon the|nho ban|tim sao|muon ve|mang ve|dem ve)\b'
)
OWN_LOANS_QUERY = re.compile(
    r'^(?:(?:hay|cho|giup|vui long) )*(?:(?:toi|minh|em|e) )*'
    r'(?:(?:xem|kiem tra|liet ke|cho (?:toi|minh|em|e) (?:xem|biet)) )?'
    r'(?:(?:danh sach|cac|nhung) )?'
    r'(?:(?:sach|tai lieu|khoan borrowtoken) )?'
    r'(?:(?:ma )?(?:toi|minh|em|e) )?(?:dang borrowtoken|da dang ky borrowtoken|dang giu cho)'
    r'(?: (?:nhung )?(?:sach|tai lieu|cuon) (?:nao|gi)| (?:sach |cuon )?(?:gi|nao)| cua (?:toi|minh|em))?'
    r'(?: khong| a| nhe| voi)?$'
    r'|^(?:toi|minh|em) (?:(?:da|dang|con|vua) )*borrowtoken (?:(?:nhung|cac|duoc|tong cong) )*(?:(?:may|bao nhieu) (?:cuon|quyen|sach|tai lieu)|(?:sach|cuon|quyen|tai lieu)(?: sach)? (?:gi|nao)) roi(?: (?:a|vay|the|nhi))*$'
    r'|^(?:toi|minh|em) (?:(?:da|dang|con) )+borrowtoken (?:(?:nhung|cac|duoc|tong cong) )*(?:(?:may|bao nhieu) (?:cuon|quyen|sach|tai lieu)|(?:sach|cuon|quyen|tai lieu)(?: sach)? (?:gi|nao))(?: (?:a|vay|the|nhi|khong|roi))*$'
    r'|^(?:toi|minh|em) (?:co |con |dang )+(?:sach|cuon|tai lieu)(?: sach)?(?: nao)? chua (?:tra|returntoken)(?: khong| a| vay)*$'
)
_OWN_DUE_QUERY = re.compile(
    r'^(?:(?:(?:xem|kiem tra|cho (?:toi|minh|em|e) (?:xem|biet)) )?'
    r'(?:han (?:tra|returntoken)|ngay (?:tra|returntoken))(?: (?:sach|tai lieu))? cua (?:toi|minh|em)(?: (?:la )?(?:khi nao|bao gio|ngay nao))?'
    r'|(?:sach|tai lieu) (?:toi|minh|em) dang borrowtoken (?:khi nao|bao gio) (?:phai returntoken|returntoken|het han))'
    r'(?: a| nhe)?$'
)
_BORROW_ASSIST_PREFIX = re.compile(
    r'^(?:(?:vay|the|hay|nho|giup|ban|tro ly|chatbot|vui long|cho|toi|minh|em|e|wanttoken|can) )*'
    r'(?:dang k[iy] borrowtoken|dat borrowtoken|dat cho borrowtoken|borrowtoken)'
    r'(?: (?:giup|ho|cho)(?: (?:toi|minh|em|e))?)?\s*(.*)$'
)
_MANAGE_LOAN_PREFIX = re.compile(
    r'^(?:(?:vay|the|hay|nho|giup|ban|tro ly|chatbot|vui long|cho|toi|minh|em|e|wanttoken|can) )*'
    r'(?P<verb>nhan sach|gia han|returntoken sach|returntoken|huy dang k[iy](?: borrowtoken)?)'
    r'(?: (?:giup|ho|gium|dum|cho)(?: (?:toi|minh|em|e))?)?\s*(?P<rest>.*)$'
)
_DEMONSTRATIVE_BOOK = re.compile(r'^(?:(?:cuon|quyen|sach|tai lieu) )?(?:nay|do|ay|tren|vua roi)$')
_COURTESY_TAIL = re.compile(r'(?:\s+(?:giup|ho|gium|dum|cho)(?:\s+(?:toi|minh|em|e))?|\s+(?:nhe|nha|voi|di|a|duoc khong|ngay|luon))+$')


def circulation_intent_text(unquoted: str) -> str:
    """Normalize unquoted text while separating Vietnamese muốn (want) vs mượn (borrow) and trả (return) vs tra (search)."""
    tagged = re.sub(r'\bmuốn\b', ' wanttoken ', unquoted, flags=re.IGNORECASE)
    tagged = re.sub(r'\bmượn\b', ' borrowtoken ', tagged, flags=re.IGNORECASE)
    tagged = re.sub(r'\btrả\b', ' returntoken ', tagged, flags=re.IGNORECASE)
    norm = normalize(tagged)
    # Handle unaccented Vietnamese borrow/return verbs safely without colliding with want/search.
    norm = re.sub(r'\b(dang k[iy]|dat|dat cho|dang|khoan) muon\b', r'\1 borrowtoken', norm)
    norm = re.sub(r'\bmuon (?=(?:giup|ho|cuon|quyen|sach|tai lieu)\b)', 'borrowtoken ', norm)
    norm = re.sub(r'\bcho (?:toi|minh|em|e) muon\b', 'cho toi borrowtoken', norm)
    norm = re.sub(r'\btra (?=(?:sach|cuon|quyen|tai lieu)\b)', 'returntoken ', norm)
    return norm


_QUOTED_TITLE_RE = re.compile(r'«([^«»]+)»|“([^“”]+)”|"([^"]+)"|(?<!\w)\'([^\']+)\'(?!\w)|(?<!\w)‘([^’]+)’(?!\w)')


def extract_quoted_title(text: str) -> str:
    match = _QUOTED_TITLE_RE.search(text or '')
    if not match:
        return ''
    return next((group.strip() for group in match.groups() if group and group.strip()), '')


def _history_book_ids(history) -> tuple[list[int], list[int]]:
    last_books: list[int] = []
    last_list: list[int] = []
    for turn in reversed(history or []):
        if turn.get('role') != 'assistant':
            continue
        if not last_books and turn.get('book_ids'):
            last_books = [x for x in turn['book_ids'] if isinstance(x, int)]
        if not last_list and turn.get('list_book_ids'):
            last_list = [x for x in turn['list_book_ids'] if isinstance(x, int)]
        if last_books or last_list:
            break
    return last_books, last_list


def _resolve_target_books(state, question: str, raw_target: str, history, book_id: int | None) -> list[dict]:
    if book_id is not None:
        book = public_book(state.db, book_id)
        return [book] if book else []
    quoted = extract_quoted_title(question)
    pos = book_position(question)
    last_books, last_list = _history_book_ids(history)
    pool = last_list or last_books
    if pos is not None and pool:
        if 1 <= pos <= len(pool):
            book = public_book(state.db, pool[pos - 1])
            return [book] if book else []
        return []
    cleaned = _COURTESY_TAIL.sub('', normalize(raw_target)).strip()
    if not quoted and _DEMONSTRATIVE_BOOK.fullmatch(cleaned) and len(last_books) == 1:
        book = public_book(state.db, last_books[0])
        return [book] if book else []
    named = typed_title(state, question) if not quoted else None
    if named:
        # The folded words have lost "C#" and the punctuation of a long title.
        return named.books
    query = quoted or re.sub(r'^(?:cuon|quyen|sach|tai lieu|ten sach)\s+', '', cleaned).strip()
    query = _COURTESY_TAIL.sub('', query).strip()
    if not query or query in ('sach', 'tai lieu', 'cuon', 'quyen', 'nay', 'do', 'ay'):
        return []
    matches = search_books(state, query, field='title') or search_books(state, query)
    if not matches:
        return []
    norm_q = normalize_catalog(query)
    exact = [book for book in matches if normalize_catalog(book['title']) == norm_q]
    if not exact and len(matches) > 5:
        # Only five are shown, so the ones about the subject come before the ones that mention it.
        place = {book['id']: number for number, book in enumerate(search_topic(state, typed_query(question, query) or query)[0])}
        matches = sorted(matches, key=lambda book: place.get(book['id'], len(place)))
    return exact or matches


def _fee_suffix(loan):
    fee = loan.get('fee')
    return f' · phí tạm tính {format_vnd(fee["amount"])}' if fee and fee['status'] == 'accruing' else ''


# "Gia hạn sách giúp mình" names no book, so the reader picks one from their own slips.
_ONLY_A_NUMBER = re.compile(r'(?:(?:cuon|quyen|sach|tai lieu|ket qua|muc) )*(?:(?:so|thu) (?:\d{1,2}|mot|nhat|hai|ba|tu|nam|sau)|\d{1,2}|dau tien|cuoi cung)(?: (?:nay|do|di|nhe))*')
_ANY_LOAN = re.compile(r'(?:(?:cac |nhung )?(?:sach|tai lieu|cuon|khoan))?(?: (?:toi |minh |em )?dang borrowtoken)?')


def renewal_request(state, question, user):
    """Offer the reader their own renewable slips. A how-to question returns None and gets the guide."""
    text = circulation_intent_text(question)
    match = _MANAGE_LOAN_PREFIX.match(text) if getattr(state.settings, 'circulation', False) else None
    if not match or match['verb'] != 'gia han' or not _ANY_LOAN.fullmatch(_COURTESY_TAIL.sub('', match['rest'].strip()).strip()):
        return None
    if not user:
        if not re.search(r'\b(?:giup|ho|gium|dum|cho (?:em|minh|toi|e|tui))\b', text):
            return None
        return {
            **result('Hãy đăng nhập để mình tìm các cuốn bạn gia hạn được. Mỗi cuốn gia hạn 1 lần, khi sách chưa quá hạn.',
                     'needs_confirmation', mode='circulation'),
            'circulation_action': {'type': 'login_required', 'intent': 'renew'},
        }
    with state.db() as db:
        data = list_user_loans(db, user['id'], state.settings, status_filter='active', page_size=50)
    ready = [loan for loan in data['items'] if loan['can_renew']]
    blocked = [loan for loan in data['items'] if not loan['can_renew'] and loan['status'] != 'reserved']
    days = state.settings.circulation_renew_days
    if ready:
        lines = [f'**Bạn gia hạn được {len(ready)} cuốn.** Nhấn **Gia hạn** bên dưới để giữ sách thêm {days} ngày.']
    elif blocked:
        lines = ['**Hiện chưa có cuốn nào gia hạn được.**']
    else:
        lines = ['**Bạn chưa mượn cuốn nào nên chưa có gì để gia hạn.**']
    if blocked:
        lines += ['', *(f'- {_loan_next_step(loan, "renew", "gia hạn")}' for loan in blocked)]
    lines += ['', 'Mỗi cuốn gia hạn 1 lần, khi sách chưa quá hạn và bạn không còn nợ phí.']
    return {
        **result('\n'.join(lines), 'answered', suggestions=['Tôi đang mượn những sách nào?'], mode='circulation'),
        'circulation_action': {'type': 'my_loans', 'loans': ready or blocked, 'summary': data['summary']},
    }


def _loan_next_step(loan, action, label):
    """Tell the reader what they can do now, and send physical handovers to the desk."""
    title, code = loan['book']['title'], loan['id']
    if action == 'return' and not loan['can_return']:
        if loan['status'] == 'reserved':
            return f'Bạn chưa nhận “{title}” nên chưa cần trả. Nếu không cần nữa, hãy hủy đăng ký bên dưới.'
        fee = loan.get('fee')
        due = (f'Sách đã quá hạn {loan["days_overdue"]} ngày, phí tạm tính {format_vnd(fee["amount"])}. ' if fee else '')
        return f'{due}Để trả “{title}”, bạn mang sách và thẻ đến quầy rồi đọc mã phiếu **#{code}**. Thủ thư ghi trả sau khi nhận sách.'
    if action == 'checkout' and not loan['can_checkout']:
        if loan['status'] != 'reserved':
            return f'Bạn đã nhận “{title}”. Hạn trả là {format_iso_vn(loan["due_date"])}.'
        return f'Để nhận “{title}”, bạn mang thẻ đến quầy và đọc mã phiếu **#{code}**. Hạn trả tính từ ngày thủ thư giao sách.'
    if action == 'renew' and not loan['can_renew']:
        reason = ('chưa nhận sách' if loan['status'] == 'reserved' else 'sách đã quá hạn' if loan['overdue']
                  else 'đã gia hạn một lần' if loan['renewed'] else 'bạn còn sách quá hạn hoặc phí trễ hạn chưa đóng')
        return f'“{title}” chưa gia hạn được vì {reason}.'
    if action == 'cancel' and not loan['can_cancel']:
        return f'Bạn đã nhận “{title}” nên không hủy đăng ký được nữa. Hãy trả sách tại quầy với mã phiếu **#{code}**.'
    return f'Mình đã tìm thấy khoản mượn cho “{title}”. Nhấn nút bên dưới để xác nhận {label}.'


def try_circulation_assist(state, question: str, intent_q: str, unquoted: str, history, book_id: int | None, user) -> dict | None:
    if not getattr(state.settings, 'circulation', False):
        return None
    if book_id is None and _CIRC_EXCLUDED.search(intent_q):
        circ_q = circulation_intent_text(unquoted)
        if not (OWN_LOANS_QUERY.fullmatch(circ_q) or _OWN_DUE_QUERY.fullmatch(circ_q)):
            return None
    else:
        circ_q = circulation_intent_text(unquoted)

    # 1. Check own active loans
    if OWN_LOANS_QUERY.fullmatch(circ_q) or _OWN_DUE_QUERY.fullmatch(circ_q):
        if not user:
            return {
                **result(
                    'Hãy đăng nhập tài khoản bạn đọc để xem danh sách tài liệu bạn đang đăng ký, đang mượn và hạn trả.',
                    'needs_confirmation',
                    mode='circulation',
                ),
                'circulation_action': {'type': 'login_required', 'intent': 'my_loans'},
            }
        with state.db() as db:
            data = list_user_loans(db, user['id'], state.settings, status_filter='active', page_size=10)
        loans = data['items']
        if not loans:
            return {
                **result(
                    'Hiện bạn chưa có tài liệu giấy nào đang đăng ký hoặc đang mượn. Bạn có thể tìm sách và nhắn “Mượn giúp tôi cuốn …” để đăng ký ngay.',
                    'answered',
                    mode='circulation',
                    suggestions=['Tìm sách Python', 'Tìm giáo trình logistics'],
                ),
                'circulation_action': {'type': 'my_loans', 'loans': [], 'summary': data['summary']},
            }
        lines = [f'**Bạn có {len(loans)} cuốn đang đăng ký hoặc đang mượn.**', '']
        for idx, loan in enumerate(loans, 1):
            book_title = loan['book']['title']
            if loan['status'] == 'reserved':
                kept = f' · giữ đến {format_iso_vn(loan["pickup_by"])}' if loan.get('pickup_by') else ''
                status_text = f'Đã đăng ký (chờ nhận sách) · phiếu #{loan["id"]}{kept}'
            elif loan['overdue']:
                status_text = f'Quá hạn {loan["days_overdue"]} ngày (hạn trả {format_iso_vn(loan["due_date"])}){_fee_suffix(loan)}'
            else:
                suffix = ' · đã gia hạn' if loan['renewed'] else ''
                status_text = f'Đang mượn · hạn trả {format_iso_vn(loan["due_date"])}{suffix}'
            lines.append(f'{idx}. **{book_title}** — {status_text}')
        follow_ups = []
        if any(loan['overdue'] for loan in loans):
            lines += ['', 'Bạn hãy mang sách quá hạn đến quầy để trả và đóng phí. Phí tăng thêm mỗi ngày chưa trả.']
            follow_ups = ['Tôi đang nợ bao nhiêu phí?', 'Trả sách ở đâu?']
        elif any(loan['status'] == 'reserved' for loan in loans):
            follow_ups = ['Đăng ký mượn xong thì làm gì?']
        return {
            **result('\n'.join(lines), 'answered', suggestions=follow_ups, mode='circulation'),
            'circulation_action': {'type': 'my_loans', 'loans': loans, 'summary': data['summary']},
        }

    # 2. Manage an existing loan (checkout / renew / return / cancel) for a specific book
    manage_match = _MANAGE_LOAN_PREFIX.match(circ_q)
    quoted = extract_quoted_title(question)
    if manage_match:
        verb = manage_match.group('verb')
        rest = manage_match.group('rest').strip()
        rest_clean = _COURTESY_TAIL.sub('', rest).strip()
        last_books, last_list = _history_book_ids(history)
        has_context_loan_target = (
            book_id is not None
            or (book_position(question) is not None and bool(last_list or last_books))
            or (_DEMONSTRATIVE_BOOK.fullmatch(rest_clean) and len(last_books) == 1)
        )
        has_assist_phrase = bool(re.search(r'\b(?:giup|ho|cho (?:toi|minh|em|e))\b', circ_q))
        is_duration_question = bool(re.search(r'\b(?:them|mot tuan|\d+ ngay|\d+ tuan|duoc khong)\b', rest))
        has_explicit_target = bool(
            has_context_loan_target
            or quoted
            or (
                not is_duration_question
                and (user is not None or has_assist_phrase)
                and rest_clean
                and rest_clean not in ('sach', 'tai lieu', 'cuon', 'quyen', 'borrowtoken', 'dang borrowtoken')
                and not _DEMONSTRATIVE_BOOK.fullmatch(rest_clean)
            )
        )
        if has_explicit_target:
            action_map = {'nhan sach': 'checkout', 'gia han': 'renew', 'returntoken sach': 'return', 'returntoken': 'return'}
            action = action_map.get(verb, 'cancel')
            action_labels = {
                'checkout': 'nhận sách',
                'renew': 'gia hạn',
                'return': 'trả sách',
                'cancel': 'hủy đăng ký',
            }
            if not user:
                return {
                    **result(
                        f'Hãy đăng nhập tài khoản bạn đọc để thực hiện {action_labels[action]} cho tài liệu này.',
                        'needs_confirmation',
                        mode='circulation',
                    ),
                    'circulation_action': {'type': 'login_required', 'intent': action},
                }
            with state.db() as db:
                active_data = list_user_loans(db, user['id'], state.settings, status_filter='active', page_size=50)
            active_loans = active_data['items']
            target_books = _resolve_target_books(state, question, rest, history, book_id)
            target_ids = {b['id'] for b in target_books}
            matched_loans = [loan for loan in active_loans if loan['book_id'] in target_ids]
            if not matched_loans and (quoted or rest_clean):
                position = book_position(spell_position(question, len(active_loans)))
                listed = next((bool(re.match(r'\*\*Bạn có \d+ cuốn đang', turn.get('content') or '')) for turn in reversed((history or [])[-8:])
                               if turn['role'] == 'assistant' and (turn.get('book_ids') or re.match(r'\*\*Bạn có \d+ cuốn đang', turn.get('content') or ''))), True)
                if position and position <= len(active_loans) and listed:
                    # The numbers are those of the loans just listed, not of a book search.
                    matched_loans = [active_loans[position - 1]]
                needle = '' if matched_loans else normalize_catalog(quoted or re.sub(r'^(?:cuon|quyen|sach|tai lieu)\s+', '', rest_clean))
                if needle:
                    matched_loans = [loan for loan in active_loans if needle in normalize_catalog(loan['book']['title'])]
            if len(matched_loans) == 1:
                loan = matched_loans[0]
                book_title = loan['book']['title']
                return {
                    **result(
                        _loan_next_step(loan, action, action_labels[action]),
                        'answered',
                        mode='circulation',
                    ),
                    'circulation_action': {
                        'type': 'manage_loan',
                        'suggested_action': action,
                        'loan': loan,
                        'book_id': loan['book_id'],
                        'title': book_title,
                    },
                }
            if len(matched_loans) > 1:
                return {
                    **result(
                        f'Bạn có {len(matched_loans)} khoản mượn khớp yêu cầu. Hãy chọn tài liệu cần {action_labels[action]} bên dưới.',
                        'clarify',
                        mode='circulation',
                    ),
                    'circulation_action': {'type': 'my_loans', 'loans': matched_loans, 'summary': active_data['summary']},
                }
            return {
                **result(
                    'Bạn hiện chưa có khoản đăng ký hoặc đang mượn nào khớp với tài liệu này.',
                    'not_found',
                    mode='circulation',
                ),
                'circulation_action': {'type': 'my_loans', 'loans': active_loans, 'summary': active_data['summary']},
            }

    # 3. Borrow / Reserve a specific book ("Mượn giúp tôi cuốn X", "Đăng ký mượn cuốn này", ...)
    if not book_id and not quoted and is_borrowing_procedure(question) and re.search(
        r'\b(?:can (?:lam|mang|chuan bi)|thu tuc|lan dau|giay to|huong dan|quy trinh|lam gi|lam sao|the nao)\b',
        intent_q,
    ):
        return None
    borrow_match = _BORROW_ASSIST_PREFIX.match(circ_q)
    if not borrow_match:
        return None
    rest = borrow_match.group(1).strip()
    rest_clean = _COURTESY_TAIL.sub('', rest).strip()
    last_books, last_list = _history_book_ids(history)
    has_context_target = (
        book_id is not None
        or (book_position(question) is not None and bool(last_list or last_books))
        or (_DEMONSTRATIVE_BOOK.fullmatch(rest_clean) and len(last_books) == 1)
    )
    has_named_target = bool(
        quoted
        or (
            rest_clean
            and rest_clean not in ('sach', 'tai lieu', 'cuon', 'quyen', 'sach giay', 'sach in')
            and not _DEMONSTRATIVE_BOOK.fullmatch(rest_clean)
        )
    )
    if not has_context_target and not quoted and _ONLY_A_NUMBER.fullmatch(rest_clean):
        return result('Mình chưa biết bạn chọn từ danh sách nào. Bạn tìm sách trước, rồi nhắn “Mượn cuốn số 1”, hoặc nhắn thẳng tên sách.',
                      'clarify', suggestions=['Tìm sách kế toán', 'Tìm sách lập trình mới nhất'], mode='circulation')
    if not (has_context_target or has_named_target):
        return None

    matches = _resolve_target_books(state, question, rest, history, book_id)
    if len(matches) > 1 and not has_context_target and not quoted and (
            re.match(r'(?:\d+|mot|hai|ba|bon|nam|vai|may) (?:luc|lan|ngay|tuan|thang|gio|hom)\b', rest_clean) or max(topic_share(rest_clean, book) for book in matches) < 0.5):
        # "Mượn hai tuần rồi có được giữ thêm không" names no book, whatever words the titles share with it.
        return None
    if not matches:
        return {**result(
            'Mình chưa tìm thấy tài liệu phù hợp trong danh mục để đăng ký mượn. Bạn hãy ghi rõ tên sách hoặc tìm trong mục Tra cứu tài liệu.',
            'not_found',
            mode='circulation',
        ), 'unsure': 'books'}

    if len(matches) == 1:
        book = matches[0]
        with state.db() as db:
            circ = build_book_circulation(
                db,
                book,
                state.settings,
                user['id'] if user else None,
            )
            blocked, blocking_loans = None, []
            if user and not circ['user_loan'] and book['kind'] != 'digital':
                summary = user_summary(db, user['id'], state.settings)
                if summary['borrow_block']:
                    blocked = summary
                    blocking_loans = [
                        loan for status in ('overdue', 'unpaid_fee')
                        for loan in list_user_loans(db, user['id'], state.settings, status_filter=status, page_size=5)['items']
                    ]
        enriched = {**book, 'circulation': circ}
        cite = [{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}]
        if book['kind'] == 'digital':
            return {
                **result(
                    f'“{book["title"]}” là tài liệu trực tuyến. Bạn mở đọc được ngay, không cần đăng ký mượn bản giấy.',
                    'answered',
                    cite,
                    mode='circulation',
                ),
                'books': [enriched],
                'list_book_ids': [book['id']],
                'context_query': 'Tìm theo nhan đề ' + book['title'],
                'circulation_action': {
                    'type': 'read_online',
                    'book_id': book['id'],
                    'title': book['title'],
                    'author': book['author'],
                    'year': book['year'],
                    'kind': 'digital',
                    'read_online_url': book['url'],
                },
            }
        if circ['read_on_site'] and not circ['user_loan']:
            return {
                **result(f'**“{book["title"]}” không cho mượn về nhà.** {READ_ON_SITE}', 'answered', cite,
                         ['Tài liệu nào của thư viện chỉ được đọc tại chỗ?', 'Thư viện mở cửa lúc mấy giờ hôm nay?'],
                         'circulation'),
                'books': [enriched],
                'list_book_ids': [book['id']],
                'context_query': 'Tìm theo nhan đề ' + book['title'],
            }
        if not user:
            if circ['available'] <= 0:
                answer = f'Tài liệu giấy “{book["title"]}” hiện đã hết bản rỗi (0/{circ["total_copies"]} bản). Bạn có thể lưu lại để theo dõi sau.'
                action_type = 'unavailable'
            else:
                answer = f'Tài liệu giấy “{book["title"]}” hiện còn {circ["available"]}/{circ["total_copies"]} bản. Hãy đăng nhập tài khoản bạn đọc và nhấn xác nhận bên dưới để đăng ký mượn.'
                action_type = 'login_required'
        elif circ['user_loan']:
            loan = circ['user_loan']
            if loan['status'] == 'reserved':
                answer = f'Bạn đã đăng ký mượn “{book["title"]}” (phiếu #{loan["id"]}). ' + (
                    'Bạn có thể nhấn “Nhận sách” hoặc “Hủy đăng ký” ngay bên dưới.' if loan['can_checkout'] else
                    'Bạn mang thẻ đến quầy và đọc mã phiếu để nhận sách, hoặc hủy đăng ký ngay bên dưới.')
            elif loan['overdue']:
                answer = (f'Bạn đang mượn “{book["title"]}” (quá hạn {loan["days_overdue"]} ngày, '
                          f'hạn trả {format_iso_vn(loan["due_date"])}{_fee_suffix(loan)}). Khoản mượn quá hạn không thể gia hạn; ') + (
                    'hãy chọn “Trả sách”.' if loan['can_return'] else
                    f'hãy mang sách đến quầy, đọc mã phiếu #{loan["id"]} để trả và đóng phí.')
            else:
                answer = f'Bạn đang mượn “{book["title"]}” (hạn trả {format_iso_vn(loan["due_date"])}). ' + (
                    'Bạn có thể gia hạn hoặc trả sách ngay bên dưới.' if loan['can_return'] else
                    f'Bạn trả sách tại quầy với mã phiếu #{loan["id"]}'
                    + (', hoặc gia hạn ngay bên dưới.' if loan['can_renew'] else '.'))
            action_type = 'manage_loan'
        elif blocked:
            return {
                **result(blocked['borrow_block'], 'needs_confirmation', cite,
                         ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'], 'circulation'),
                'books': [enriched],
                'list_book_ids': [book['id']],
                'context_query': 'Tìm theo nhan đề ' + book['title'],
                'circulation_action': {'type': 'my_loans', 'loans': blocking_loans, 'summary': blocked},
            }
        elif circ['available'] <= 0:
            answer = f'Tài liệu giấy “{book["title"]}” hiện đã hết bản rỗi (0/{circ["total_copies"]} bản). Bạn có thể lưu lại để theo dõi khi có bản trống.'
            action_type = 'unavailable'
        else:
            answer = f'Tài liệu giấy “{book["title"]}” hiện còn {circ["available"]}/{circ["total_copies"]} bản. Nhấn “Xác nhận đăng ký mượn” bên dưới để hoàn tất đăng ký cho tài khoản của bạn.'
            action_type = 'reserve'
        if circ.get('stock_default') and not circ['user_loan']:
            step = ('Hãy đăng nhập để tiếp tục.' if not user else
                    'Nhấn “Xác nhận đăng ký mượn” để gửi yêu cầu trên website.')
            answer = (f'Bạn đăng ký mượn “{book["title"]}” được trên website. {step} '
                      'Thủ thư kiểm tra bản sách trên kệ khi giao.')
        return {
            **result(answer, 'answered', cite, mode='circulation'),
            'books': [enriched],
            'list_book_ids': [book['id']],
            'context_query': 'Tìm theo nhan đề ' + book['title'],
            'circulation_action': {
                'type': action_type,
                'book_id': book['id'],
                'title': book['title'],
                'author': book['author'],
                'year': book['year'],
                'kind': 'books',
                'available': circ['available'],
                'total_copies': circ['total_copies'],
                'stock_default': circ.get('stock_default', False),
                'loan': circ['user_loan'],
            },
        }

    # Multiple matching books -> present cards with direct borrow / read-online buttons
    ordered = sorted(matches, key=lambda b: (0 if b.get('kind') != 'digital' else 1))
    top_books = ordered[:5]
    with state.db() as db:
        enriched_list = attach_circulation(
            db,
            top_books,
            state.settings,
            user['id'] if user else None,
        )
    sources = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in enriched_list]
    return {
        **result(
            f'Mình tìm thấy {len(matches)} tài liệu phù hợp. Với tài liệu giấy, bạn hãy nhấn “Đăng ký mượn” ngay trên thẻ sách hoặc nhắn “Mượn cuốn số 1”; với tài liệu trực tuyến, hãy nhấn “Đọc trực tuyến”.',
            'clarify',
            sources,
            mode='circulation',
            suggestions=['Mượn cuốn số 1', 'Mượn cuốn số 2'][:len(enriched_list)],
        ),
        'books': enriched_list,
        'list_book_ids': [b['id'] for b in enriched_list],
        'context_query': 'Tìm sách ' + (quoted or rest_clean),
    }
