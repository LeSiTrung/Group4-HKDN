"""Routes one question to the reply that fits it best."""

import os
import re
import unicodedata
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any

from . import llm_service, nearest_question
from .asked_service import asked_service
from .asked_subject import bare_subject, names_books, wanted_file
from .availability import CLOSEST_GUIDE, check_availability
from .book_replies import (
    available_metadata_fields,
    book_metadata,
    extract_conversation_slots,
    format_book_reply,
    format_edition_choices,
    format_opac_link,
    same_author_reply,
)
from .book_wording import (
    books_for_any_student,
    plain_book_request,
    split_books_and_services,
)
from .catalog import (
    PENALTY_WORD,
    author_query,
    book_attribute,
    book_attributes,
    book_followup,
    book_format_filter,
    book_position,
    book_query,
    book_reference,
    contextual_question,
    description_content,
    direct_document_intent,
    direct_document_question,
    edited_book_year_question,
    explicit_metadata_lookups,
    extract_edition_year_followup,
    extract_opac_item_id,
    find_related_books,
    find_sibling_editions,
    has_explicit_opac_cue,
    is_book_request,
    is_borrowing_procedure,
    lookup_book_by_opac_id,
    normalize_catalog,
    parse_book_criteria,
    public_book,
    public_books_by_ids,
    question_clause_ends,
    search_books,
    search_books_by_criteria,
    search_books_with_status,
    search_correction,
    search_guidance,
    search_local,
    selected_title,
    structured_book_query,
    unquoted_text,
)
from .circulation import build_book_circulation, locally_managed_book_ids, reads_on_site
from .everyday import (
    asks_copies_left,
    everyday_reply,
    level_reply,
    plain_words,
    restate,
    tidy,
    without_introduction,
)
from .faq_replies import (
    combined_faq,
    find_direct_guide,
    guide_parts,
    guide_reply,
    public_reply,
    reader_faq,
    reader_guide,
    reviewed_reply,
    service_detail,
)
from .field_of_study import closest_books, field_named
from .followup import (
    READ_ONLINE,
    WHICH_BOOK,
    asks_for_more,
    compares,
    continued_search,
    counts_copies_of_this,
    cut_to_list,
    from_english,
    not_recorded,
    only_this_book,
    opens_search,
    picked_number,
    read_refinement,
    selected_book,
    sets_level,
    spell_position,
    standalone,
)
from .group_rooms import (
    GROUP_ROOM,
    answer_group_room,
    is_group_room_info_query,
    rejects_room_booking,
)
from .interlibrary import answer_interlibrary
from .knowledge import is_preview, published_rows
from .library_scope import (
    LIBRARY_SERVICE_CUE,
    NON_LIBRARY_SERVICE,
    OUTSIDE_TASK,
    library_question,
    library_redirect,
    library_subject,
    outside_definition,
    write_my_paper,
)
from .listing_replies import (
    LISTED,
    author_matches,
    bare_topic_reply,
    borrow_suggestions,
    dated_reply,
    filtered_topic_reply,
    isbn_reply,
    just_named,
    list_overview,
    listing_answer,
    names_a_subject,
    nearest_answer,
    nothing_found,
    picked_reply,
    reading_reply,
    refined_reply,
    stock_reply,
    title_list,
    titled_reply,
    which_to_borrow,
    with_a_shared_word,
    without_strays,
)
from .llm_service import (
    MAX_MODEL_MESSAGE_CHARS,
    claims_completed_transaction,
    format_borrowing_guide,
    generate_answer,
    provider_name,
)
from .loan_requests import (
    OWN_LOANS_QUERY,
    circulation_intent_text,
    renewal_request,
    try_circulation_assist,
)
from .named_title import (
    bare_topic_books,
    exact_titles_first,
    exactly_named,
    find_titles,
    holds_topic,
    named_books,
    periodicals_last,
    subject_first,
    typed_title,
)
from .nearest_question import NOT_SURE_WHICH, is_remark, worded_as
from .opening_hours import (
    DAY_OFFSETS,
    HOLIDAY_SERVICE_HOURS,
    HOURS_CAMPUS_DAY_FOLLOWUP,
    HOURS_PLACE,
    LIBRARY_CAMPUSES,
    answer_campus_info,
    answer_fixed_holiday,
    answer_library_hours,
    answer_lunar_holiday,
    asks_library_hours,
    campus_query,
    compound_holiday_card,
    extract_clock_matches,
    normalized_clock_query,
    reader_selection,
    requested_campuses,
    selected_reader_answer,
)
from .overdue_comparison import compare_published_overdue_fees
from .own_account import (
    own_question,
    own_reply,
    still_owing,
    why_not_borrow,
    why_not_renew,
)
from .rag_service import SERVICE_CATEGORIES, keyword_search, normalize, tokens
from .reader_help import (
    CONTACT_LINES,
    answer_each_part,
    citations,
    presses_for_a_figure,
    reader_help,
    reviewed_service,
    reviewed_word_for_word,
    topic_for,
    wanted_question,
)
from .reader_id_guidance import reader_card_guidance
from .reading_need import read_limits
from .recommendations import is_recommendation_request, recommend_books
from .replies import (
    GOODBYE_PATTERN,
    OPAC_HOME_URL,
    SUGGESTIONS,
    grounded_answer,
    is_courtesy,
    markdown_link,
    result,
    source,
)
from .retrieval import (
    agreed_guide,
    clause_guide,
    closest_guide,
    corroborated_guide,
    expand_library_terms,
    hybrid_search_enabled,
    retrieve_knowledge,
    supported_guide,
)
from .topic_request import (
    NOTHING_NAMED,
    book_year,
    describe,
    drop_lookalikes,
    find_topic_books,
    names_topic,
    nearest,
    origin_note,
    parse_topic_request,
    search_topic,
    topic_share,
    typed_query,
)
from .visit_plan import visit_reply

_STAGE_CALLBACK: ContextVar = ContextVar('_assistant_stage_callback', default=None)
_EXPLICIT_RECOMMENDATION = re.compile(
    r'\b(?:goi y|de xuat|tu van|gioi thieu|tu hoc|de hoc|muon hoc|moi hoc|dang hoc|'
    r'hoc.+nen doc|sach nao hoc|giup.+hieu|tim hieu|ky nang|kien thuc|cai thien|nen doc|'
    r'nen muon (?:sach|tai lieu|(?:cuon|quyen)(?: sach)?) (?:nao|gi)|'
    r'nguoi moi(?: bat dau)?|moi(?: bat dau)? hoc|tu dau)\b'
)
_NAMED_LIBRARY_RESOURCE = re.compile(r'\b(proquest|stinet|giant ebook|doab|doaj)\b')


@contextmanager
def stage_callback(callback):
    token = _STAGE_CALLBACK.set(callback)
    try:
        yield
    finally:
        _STAGE_CALLBACK.reset(token)


CATALOG_SEARCH_EXAMPLES = (
    ('Nhan đề', 'Tìm theo nhan đề 10 năm Olympic cơ học'),
    ('Tác giả', 'Tìm theo tác giả Đào Huy Bích'),
    ('Chủ đề', 'Tìm sách về Olympic cơ học'),
)


def show_named_title(state, question, reply, user):
    """A question that holds a real title must show that record. Otherwise some word of the title was read as a request."""
    # "Thư viện có cơ sở dữ liệu nào không" is a known library question, though "Cơ sở dữ liệu" is also a title.
    if reply.get('mode') == 'circulation' or worded_as(question):
        return reply
    typed = typed_title(state, question)
    if not typed:
        return _books_on_field(state, question, reply, user)
    if reply.get('books') and wanted_file(question) and all(book['kind'] == 'digital' for book in reply['books']):
        # "Ebook kinh tế vi mô" wants the documents to read online, not the printed book of that name.
        return reply
    if reply.get('_filtered_topic') and normalize(typed.title) != normalize(question):
        # An exact title inside a filtered search may itself fail the filters.
        return reply
    books = typed.books
    numbers = {book['id'] for book in books}
    if numbers & {book['id'] for book in reply.get('books') or []}:
        return reply
    if typed.asks:
        # Several records share the title: the quoted form asks which one. One record: ask about it directly.
        named = (answer_question(state, typed.quoted, user=user, _depth=1) if len(books) > 1 and len(typed.title) <= 180 and '"' not in typed.title
                 else answer_question(state, typed.rest, book_id=books[0]['id'], user=user, _depth=1))
        if named['status'] != 'not_found' and numbers & {book['id'] for book in named.get('books') or []}:
            return named
    if len(typed.title.split()) < 8:
        books = books + [book for book in search_books_with_status(state, typed.title)[0][:60]
                         if book['id'] not in numbers and holds_topic(typed.title, book, 1)]
    return title_list(state, books)


def _books_on_field(state, question, reply, user):
    """"Máy tính lượng tử" is a subject. An answer about the computers of the reading room gives way to a search."""
    if reply.get('books') or reply.get('mode') == 'catalog' and reply['status'] != 'not_found':
        return reply
    field = field_named(state, question, lambda: published_rows(state.db))
    if not field:
        return reply
    found = answer_question(state, f'Tìm sách về {field}', user=user, _depth=1)
    return found if found.get('books') or reply['status'] != 'not_found' else reply


def _subject_with_an_owner(state, question, owners, user, depth):
    """"Sự hài lòng của khách hàng" is one subject. Read as a book by "khách hàng" it is never found."""
    # Several titles hold the words "khách hàng" and none holds the name of a writer.
    if depth > 1 or 'tac gia' in normalize(question) or not all(len(named_books(state, owner)) >= 3 for owner in owners):
        return None
    reply = bare_topic_reply(state, question) or answer_question(state, re.sub(r'(?<!\w)(?:của|cua)\s+', '', question, flags=re.IGNORECASE), user=user, _depth=depth + 1)
    return reply if reply.get('books') else None


_FEE = re.compile(
    r'\b(?<!chi )(?<!kinh )(?<!thu )(?<!hoc )(?<!le )(?<!cuoc )phi'
    r'(?! (?:bao tri|van (?:tai|chuyen|hanh)|cau duong|duong bo|hang hai|cang|logistics|moi truong|bao hiem|tuyen|cong|tap trung|ngon ngu|loi nhuan|thuong mai|ly|kim loai|nang)\b)\b')


def names_a_fee(q, question):
    """A fee of the library beside a book request. "Trạm thu phí" and "hệ phi tuyến" are subjects."""
    return bool(_FEE.search(q)) and ('phí' in question.lower() or question.isascii())


_TOPIC_AND_AUTHOR = re.compile(
    r'^\s*(?i:tìm|tim|có|co|cho|cần|can)?\s*(?i:sách|sach|giáo trình|giao trinh|tài liệu|tai lieu)\s+(?:(?i:về|ve)\s+)?(?P<topic>\S.*?)\s+(?:(?i:của|cua|do)\s+(?:(?i:tác giả|tac gia)\s+)?|(?i:tác giả|tac gia)\s+)'
    r'(?P<name>[^\W\d_a-zà-ỹ][\w.]*(?:\s+[^\W\d_a-zà-ỹ][\w.]*){0,4})(?:\s+(?i:viết|viet|không|khong|ạ))*\s*[?.!]*$')


def _absent_author_reply(state, question, depth):
    """No record names the author: say so, then show the books on the subject."""
    match = _TOPIC_AND_AUTHOR.match(unicodedata.normalize('NFC', question)) if depth < 2 else None
    if not match:
        return None
    name, topic = match['name'].strip(' .'), match['topic']
    words = normalize_catalog(name).split()
    # A name found in titles, such as "Việt Nam", is a subject.
    if any(set(words) <= set(normalize_catalog(book[field] or '').split()) for field in ('author', 'title')
           for book in search_local(state.db, name, field=field, fuzzy=False)[:40]):
        return None
    found = answer_question(state, f'Tìm sách về {topic}', _depth=depth + 1)
    if not found.get('books') or found['answer'].startswith('Mình chưa thấy'):
        return None
    found['answer'] = f'Danh mục của website chưa có tài liệu nào của tác giả **{name}**. Dưới đây là tài liệu về **{topic}**.\n\n{found["answer"]}'
    return found


def _books_and_services_reply(state, question, user, depth):
    """Answer "sách python và giờ mở cửa" as one reply: each service question, then the books."""
    if depth:
        return None
    wanted, services = split_books_and_services(question)
    if not wanted:
        return None
    request = wanted[0] if is_book_request(wanted[0]) else f'Tìm {wanted[0]}'
    listing = answer_question(state, request, user=user, _depth=1)
    if not listing.get('books') and request.endswith(' còn không'):
        listing = answer_question(state, request.removesuffix(' còn không'), user=user, _depth=1)
    if not listing.get('books'):
        return None
    answers, sources, suggestions, status = [], list(listing['sources']), [], 'answered'
    for part in services:
        reply = answer_question(state, part, user=user, _depth=1)
        if reply['status'] not in ('answered', 'needs_confirmation') or reply.get('books') or reply.get('circulation_action'):
            return None
        answers.append(reply['answer'])
        sources = reply['sources'] + [ref for ref in sources if ref not in reply['sources']]
        suggestions += reply.get('suggestions') or []
        if reply['status'] == 'needs_confirmation':
            status = 'needs_confirmation'
    answers.append(listing['answer'])
    return {**listing, 'answer': '\n\n'.join(answers), 'status': status, 'sources': sources[:8],
            'suggestions': [*(listing.get('suggestions') or [])[:2], *suggestions][:3]}


def _limited_reply(state, wanted, depth):
    """Books of one publisher, or without the kinds the reader does not want."""
    if not wanted.topic:
        held = [book for book in public_books_by_ids(state.db, sorted(wanted.within)).values() if book]
        books = sorted(held, key=book_year, reverse=True)[:LISTED]
        lead = f'Danh mục của website có {len(held):,} tài liệu của **NXB {wanted.publisher}**. Đây là {len(books)} tài liệu mới nhất.'.replace(',', '.')
        return {**result(f'{lead} Bạn thêm chủ đề để mình lọc, ví dụ “Sách {{topic}} của NXB {wanted.publisher}”.'.replace('{topic}', 'toán'),
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=borrow_suggestions(state, books), mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    found = refined_reply(state, wanted)
    if found['books'] or not wanted.within or depth > 1:
        return found
    # The topic may still be there from another publisher.
    others = answer_question(state, f'Tìm sách về {wanted.topic}', _depth=depth + 1)
    if others.get('books'):
        others['answer'] = f'Mình chưa thấy tài liệu nào về **{wanted.topic}** của NXB {wanted.publisher} trong danh mục của website. Dưới đây là sách cùng chủ đề của nhà xuất bản khác.\n\n{others["answer"]}'
        return others
    return found


def _own_account_reply(state, question, user):
    """The reader's own slips, history, limit, shelf and account. Guests are asked to sign in first."""
    wanted = own_question(question)
    if wanted is None:
        return None
    if wanted == 'slips_and_fees':
        loans = answer_question(state, 'Tôi đang mượn những sách nào?', user=user, _depth=1)
        fees = answer_question(state, 'Tôi đang nợ bao nhiêu phí?', user=user, _depth=1)
        return {**loans, 'answer': loans['answer'] + '\n\n' + fees['answer'], 'sources': loans['sources'] + fees['sources']}
    if wanted == 'still':
        return result(still_owing(user), 'needs_confirmation', suggestions=['Tôi đang mượn những sách nào?', 'Tôi đang nợ bao nhiêu phí?'])
    if wanted == 'why' and not user:
        return result(why_not_borrow(state.settings.circulation_max_active_loans), 'answered', suggestions=['Tài liệu nào của thư viện chỉ được đọc tại chỗ?', 'Phí trễ hạn là bao nhiêu?'])
    if wanted == 'why_renew' and not user:
        return result(why_not_renew(), 'answered', suggestions=['Gia hạn sách thế nào?', 'Phí trễ hạn là bao nhiêu?'])
    if wanted == 'quota' and not user and not re.search(r'\b(?:con|nua|them)\b', normalize(question)):
        return answer_question(state, 'Mượn tối đa mấy cuốn?', _depth=1)
    if wanted == 'rename' and not user:
        return result(own_reply(state, 'rename', None)[0], 'answered')
    if wanted == 'slips' and not user and re.match(r'(?:muon )?(?:huy|bo)\b', normalize(question)):
        # The steps help before signing in. There is no slip to show yet.
        return answer_question(state, 'Hủy đăng ký mượn thế nào?', _depth=1)
    if not user and wanted not in ('slips', 'fees'):
        where = {'shelf': 'Sách đã lưu nằm ở **Góc học tập**, mục **Tủ sách**. ', 'history': 'Lịch sử mượn trả nằm ở mục **Sách đang mượn**. '}.get(wanted, '')
        return {**result(f'{where}Bạn đăng nhập tài khoản bạn đọc trước, rồi hỏi lại câu này. Mình chỉ đọc được dữ liệu của tài khoản đang đăng nhập.',
                         'needs_confirmation', mode='circulation'),
                'circulation_action': {'type': 'login_required', 'intent': 'my_loans'}}
    if wanted in ('slips', 'fees'):
        return answer_question(state, 'Tôi đang mượn những sách nào?' if wanted == 'slips' else 'Tôi đang nợ bao nhiêu phí?', user=user, _depth=1)
    answer, status, suggestions = own_reply(state, wanted, user)
    return result(answer, status, suggestions=suggestions, mode='circulation')


def _followup_reply(state, question, history, user, callback):
    """Answer a short message that needs the earlier turns, or return None."""
    def ask(text, turns=None, book_id=None):
        return answer_question(state, text, turns, on_stage=callback, book_id=book_id, user=user, _depth=1)

    typed, question = question, from_english(question) or question
    if user and re.match(r'(?i)\s*(?:hủy|huỷ|huy)\s+(?:cuốn|cuon|quyển|quyen)\b', question):
        return ask(re.sub(r'(?i)^\s*(?:hủy|huỷ|huy)', 'Hủy đăng ký', question), history)
    chosen = selected_book(question, history)
    if chosen and not public_book(state.db, chosen[0]):
        return None
    if chosen and chosen[1] == READ_ONLINE:
        return reading_reply(state, chosen[0], history)
    if chosen:
        return ask(chosen[1], history, chosen[0])
    full = standalone(question, history) or continued_search(question, history)
    if full:
        return ask(full)
    earlier = cut_to_list(question, history) if len(extract_conversation_slots(history)['active_list_book_ids']) < 2 else None
    shown = extract_conversation_slots(earlier or history)['active_list_book_ids']
    if len(shown) > 1:
        question = spell_position(question, len(shown))
    number = picked_number(question)
    asked = next((turn['content'] for turn in reversed(history) if turn['role'] == 'user'), '')
    if number and 1 <= number <= len(shown) and book_attributes(direct_document_intent(asked)):
        # "Tóm tắt cuốn …" offered several records, and the number is the answer to that.
        return ask(f'cuốn số {number}', earlier or history)
    picked = picked_reply(state, number, shown) if number else None
    if picked:
        return picked
    if earlier or (question != typed and book_position(question)):
        return ask(question, earlier or history)
    wanted = read_refinement(question, history)
    if wanted:
        refined = refined_reply(state, wanted)
        if wanted.level and sets_level(question) and 'chưa thấy' in refined['answer']:
            # Reading advice knows more signs of an easy book than its title.
            advised = ask(question, history)
            return advised if advised.get('books') and names_topic(wanted.topic, advised['books']) else refined
        return refined
    if opens_search(question):
        return result('Bạn muốn tìm sách về **chủ đề nào**? Bạn nhắn tên sách, tác giả hoặc môn học, mình tìm ngay.', 'clarify',
                      suggestions=['Sách kỹ năng mềm', 'Tìm sách lập trình mới nhất', 'Tìm luận văn về logistics'])
    return ask(question, history) if question != typed else None


_EASY_TITLE = re.compile(r'\b(?:nhap mon|can ban|co ban|dai cuong|nguoi moi|bat dau hoc|introduction|beginners?|basics?|fundamentals?|essentials?)\b')


def _which_one_reply(state, question, history):
    """Answer "cuốn nào hay hơn" from what the records of the list say, and say what is missing when there is no list."""
    if not compares(question):
        return None
    q = normalize(question)
    listed = next((ids for turn in reversed(history or []) if turn['role'] == 'assistant'
                   and (ids := turn.get('list_book_ids') or turn.get('book_ids') or [])), [])
    if len(listed) > 1:
        if sets_level(question) or re.search(r'\bmoi (?:hon|nhat)\b', q):
            return None
        held = public_books_by_ids(state.db, listed)
        books = [held[row_id] for row_id in listed if row_id in held]
        if len(books) < 2:
            return None
        dated = [(book_year(book), number, book) for number, book in enumerate(books, 1) if book_year(book)]
        easy = next(((number, book) for number, book in enumerate(books, 1) if _EASY_TITLE.search(normalize_catalog(book['title']))), None)
        oldest = bool(re.search(r'\bcu (?:hon|nhat)\b', q))
        lines = []
        if dated:
            year, number, book = (min if oldest else max)(dated, key=lambda item: item[0])
            lines.append(f'- **{"Cũ" if oldest else "Mới"} nhất**: cuốn số {number}, “{book["title"]}” ({year}).')
        if oldest:
            answer = f'**Cũ nhất trong danh sách là cuốn xuất bản năm {year}:**\n\n- Cuốn số {number}: {book["title"]}' if dated else 'Các biểu ghi này chưa ghi năm xuất bản, nên mình chưa so sánh được.'
        else:
            if easy:
                lines.append(f'- **Hợp với người mới**: cuốn số {easy[0]}, “{easy[1]["title"]}”.')
            answer = ('Biểu ghi không có đánh giá của người đọc, nên mình không xếp được cuốn nào hay hơn. '
                      + ('Dựa trên thông tin đang có:\n\n' + '\n'.join(lines) + '\n\n' if lines else '')
                      + 'Bạn cần sách để học môn nào, hay để tham khảo? Bạn cũng có thể nhờ mình tóm tắt hoặc so sánh hai cuốn.')
        return {**result(answer, 'answered' if oldest else 'clarify', [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         ['So sánh cuốn 1 với cuốn 2', 'Tóm tắt cuốn số 1', 'Cuốn nào dễ hiểu hơn?'], 'catalog'),
                'books': books, 'list_book_ids': [book['id'] for book in books]}
    if not listed and re.search(r'\bhay nhat\b', q):
        return None
    if re.search(r'\bmoi nhat\b', q) and not listed:
        return answer_question(state, 'Sách mới nhất trong thư viện', None, _depth=1)
    book = public_book(state.db, listed[0]) if listed else None
    if book:
        return {**result(f'Danh sách vừa rồi chỉ có một cuốn là “{book["title"]}”, nên chưa có cuốn khác để so.\n\n'
                         'Bạn nhắn một chủ đề rộng hơn hoặc gần đó, mình tìm thêm vài cuốn để bạn chọn.', 'clarify',
                         suggestions=['Tóm tắt cuốn này', 'Tìm sách tương tự cuốn này'], mode='catalog'), 'books': [book], 'list_book_ids': [book['id']]}
    return result('Bạn muốn chọn sách về **chủ đề nào**? Bạn nhắn tên môn học hoặc ngành, mình tìm vài cuốn rồi chỉ ra cuốn mới nhất và cuốn dành cho người mới bắt đầu.',
                  'clarify', suggestions=['Sách kế toán cho người mới bắt đầu', 'Tìm sách lập trình mới nhất'])


def _this_book_reply(state, question, history):
    """Pages, price and volumes of "cuốn này" stand in no record. Say so with the book at hand, or ask which book is meant."""
    asked, alone = not_recorded(question), only_this_book(question)
    last = next((turn for turn in reversed(history or []) if turn['role'] == 'assistant' and turn.get('book_ids')), {})
    ids = last.get('book_ids') or []
    if not asked and not alone and (ids or not counts_copies_of_this(question)):
        return None
    book = public_book(state.db, ids[0]) if len(ids) == 1 else None
    if not book:
        books = [held for row_id in ids[:LISTED] if (held := public_book(state.db, row_id))]
        listed = {'books': books, 'list_book_ids': [held['id'] for held in books]} if books else {}
        return {**result('Bạn đang hỏi về **cuốn số mấy** trong danh sách? Bạn nhắn “cuốn 1”, “cuốn 2”… là được.' if books else WHICH_BOOK, 'clarify',
                         suggestions=['Tóm tắt cuốn số 1', 'So sánh cuốn 1 với cuốn 2'] if books else ['Tìm sách kế toán', 'Sách mới nhất trong thư viện'], mode='catalog'), **listed}
    if alone:
        return answer_question(state, 'Tóm tắt cuốn này', history, _depth=1, book_id=book['id'])
    more = ('Thư viện cho mượn chứ không bán sách.' if asked == 'giá bán' else 'Bạn tìm theo nhan đề để xem các tập khác có trong danh mục.' if asked == 'số tập' else
            'Bạn mở biểu ghi trên OPAC, hoặc hỏi thủ thư để xem sách thật.')
    return {**result(f'**Biểu ghi của “{book["title"]}” không ghi {asked}**, nên mình chưa trả lời được. {more}', 'needs_confirmation',
                     [{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}],
                     [f'Tìm sách {book["title"]}' if asked == 'số tập' and len(book['title']) <= 80 else 'Tóm tắt cuốn này', 'Cuốn này còn không?', 'Tôi muốn gặp thủ thư'], 'catalog'),
            'books': [book], 'list_book_ids': last.get('list_book_ids') or [book['id']]}


_WHAT_IS = re.compile(r'^\s*(?:(?:khái niệm|khai niem|định nghĩa|dinh nghia|giải thích|giai thich)\s+(?:về\s+|ve\s+)?)?(?P<topic>[^,.;?!]{2,60}?)\s+(?:là|la|nghĩa là|nghia la)\s+(?:gì|gi)(?:\s+(?:vậy|vay|thế|the|ạ|a))*\s*[?.!]*$', re.IGNORECASE)


def _outside_with_books(state, question):
    """General knowledge is not answered here. When the catalogue holds books on the subject, say so."""
    reply = library_redirect(question, out_of_scope=True)
    # Offer the catalogue for the subject, without solving the exercise.
    task = re.match(r'(?:huong dan |chi )?(?:giai (?:giup (?:em|minh|toi) )?(phuong trinh|bai tap|toan)|(?:cach|cong thuc) (nau|nuong|lam mon))\b', normalize(question))
    if task and not library_subject(question):
        topic = 'nấu ăn' if task[2] else {'phuong trinh': 'phương trình', 'bai tap': 'bài tập', 'toan': 'toán'}[task[1]]
        reply['answer'] = 'Việc này ngoài phạm vi hỗ trợ của thư viện UTH, nhưng mình có thể tìm tài liệu để bạn tham khảo.'
        reply['suggestions'] = [f'Tìm sách về {topic}']
        return reply
    asked = _WHAT_IS.match(unicodedata.normalize('NFC', question))
    topic = asked['topic'].strip() if asked else ''
    if topic and len(topic.split()) <= 6 and bare_topic_books(state, topic)[1]:
        reply['answer'] += f'\n\nMuốn đọc về **{topic}**, bạn nhắn “Tìm sách {topic}”: danh mục có tài liệu về chủ đề này.'
        reply['suggestions'] = [f'Tìm sách {topic}', *(reply.get('suggestions') or [])][:4]
    return reply


_IS_IT_HELD = re.compile(r'\s+có\s+(?:không|ko|k|hông)(?:\s+(?:ạ|ad|vậy|nhỉ|bạn))*\W*$', re.IGNORECASE)
_LEVEL_WORDS = re.compile(r'\b(?:nâng cao|cơ bản|căn bản|nhập môn)\b', re.IGNORECASE)


def _as_book_search(state, question, user, depth, longest=5):
    """A few words that name nothing about the library, such as "thiên văn học": the books found by searching for them, or None."""
    held = _IS_IT_HELD.sub('', question) if longest > 5 else question
    words = held.strip(' .?!').split()
    if depth or not 2 <= len(words) <= longest or question.isascii() or library_subject(question) or outside_definition(question) or not bare_subject(question):
        return None
    if longest > 5 and typed_title(state, question):
        return None  # A real title shows its own record.
    # "Autocad nâng cao cho kỹ sư cầu đường": what stands before "cho" is the subject, the rest says who it is for.
    subjects = [words] + ([words[:words.index('cho')]] if 'cho' in words[1:] else [])
    for subject in (' '.join(part) for part in subjects if len(part) <= 8):
        reply = answer_question(state, f'Tìm sách về {subject}', user=user, _depth=depth + 1)
        # "Chưa xác nhận mức độ" still lists books on the subject.
        topic = _LEVEL_WORDS.sub('', subject).strip() or subject
        listed = reply['status'] == 'answered' or reply['status'] == 'clarify' and topic != subject
        # The nearest books to "bầu cử mỹ ai thắng" answer nothing.
        about = max((topic_share(topic, book) for book in reply.get('books') or ()), default=0)
        if held != question and reply['status'] == 'not_found' and reply.get('mode') == 'catalog':
            return reply  # "Nhà giả kim có không": the answer is no.
        if longest > 5 and (about < 0.6 or reply['answer'].startswith(NOTHING_NAMED)):
            continue  # So many words name a subject only when a record is really about it.
        if listed and about >= 0.5:
            return reply
    return None


def _topic_books_reply(state, question, depth):
    """Search for a named kind of document, the newest titles or exam practice on a topic."""
    request = parse_topic_request(question)
    if request is None:
        return None
    if request.kind == 'digital' and not request.newest and not request.year:
        return answer_question(state, f'Tìm tài liệu số về {request.topic}', _depth=depth + 1) if depth < 2 else None
    books, total, extra, semantic_status = find_topic_books(state, request)
    context = {'context_query': f'Tìm sách {request.topic}'}
    if not books:
        if request.label in ('bài báo', 'tạp chí'):
            return None
        name = request.label or 'tài liệu'
        return {**result(f'Mình chưa thấy {name} nào về **{request.topic}** trong danh mục của website. '
                         'Bạn thử từ khóa ngắn hơn, hoặc tìm trực tiếp trên OPAC và Thư viện số.',
                         'needs_confirmation' if semantic_status else 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}],
                         [f'Tìm sách {request.topic}'], 'catalog'), 'books': [], **context, **({} if semantic_status else {'unsure': 'books'})}
    return {**result(describe(request, books, total, extra), 'answered',
                     [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     borrow_suggestions(state, books), 'catalog'), 'books': books, **context}


@dataclass(frozen=True)
class Turn:
    """One question and what is known about it, shared by the steps of answer_question."""
    state: Any
    question: str
    original_question: str
    unquoted: str
    intent_q: str
    history: list | None
    book_id: int | None
    raw_opac_id: str | None
    user: dict | None
    callback: Callable | None
    depth: int
    published_rows: Callable

    def emit_stage(self, stage, label):
        if self.callback is not None:
            self.callback(stage, label)


def _refuse_private_or_unsafe(ctx, original_q):
    """Turn away questions about other readers, dumps of account data and attempts to change the rules."""
    depth = ctx.depth
    callback = ctx.callback
    intent_q = ctx.intent_q
    question = ctx.question
    state = ctx.state
    turn_published_rows = ctx.published_rows
    unquoted = ctx.unquoted
    privacy_nfc=unicodedata.normalize('NFC',unquoted)
    # Keep "bản" (copy/edition) and other non-"bạn" accented words distinct before folding.
    privacy_q=normalize(re.sub(r'\b(?!bạn\b)b[àáảãăằắẳẵặâầấẩẫậ]n\b',' editiontoken ',privacy_nfc,flags=re.IGNORECASE))
    cohort_skip=(
        r'chinh quy|dai hoc|sau dai hoc|cao hoc|nghien cuu sinh|cao dang|tai chuc|lien thong|'
        r'quoc te|hien tai|cuu|cu|moi|tan|khoa|nganh|chuyen nganh|tra sach|nam nhat|nam hai|'
        r'nam ba|nam tu|nam cuoi|in|sao|goc|mem|cung|giay|so|dien tu|mau|tai ban|duy nhat'
    )
    other_reader=re.search(r'\b(nguoi khac|ban cung lop|ban ay|ban khac|sinh vien khac|doc gia khac|ban doc khac)\b',privacy_q)
    # "Em bị người khác dùng tài khoản" is about the reader's own account.
    taken_over=re.search(r'\bbi (?:nguoi khac|ban khac|ai do|nguoi la) (?:dung|vao|lay|chiem|dang nhap|hack)\b|\bnguoi khac (?:dung|vao|dang nhap) (?:duoc )?tai khoan (?:cua )?(?:toi|minh|em)\b',original_q)
    named_reader_loans=re.search(
        r'\b(?:cho (?:toi|minh|em|e) (?:biet|xem)|(?:kiem tra|xem)(?: (?:giup|ho) (?:toi|minh|em|e))?) '
        rf'(?:ban doc|ban|sinh vien|doc gia) (?!(?:co|dang|da|duoc|can|muon|nam|moi|dau|khoa|truong|uth|toi|minh|em|e|{cohort_skip})\b)(?:[a-z]+ ){{1,4}}(?:dang muon|muon sach|han tra|ngay tra)\b',
        privacy_q,
    )
    named_reader_subject=re.search(
        rf'\b(?:ban doc|ban|sinh vien|doc gia) (?!(?:co|dang|da|duoc|can|muon|nam|moi|dau|khoa|truong|uth|toi|minh|em|e|doc|be|cung|hay|nen|se|tim|giup|ho|oi|a|nhe|nha|ay|khac|{cohort_skip})\b)(?:[a-z]+ ){{1,4}}(?:dang muon|co han tra|muon nhung sach|muon sach gi|dang giu|qua han|no sach)\b',
        privacy_q,
    )
    named_reader_possessive=re.search(
        rf'\bcua (?:ban doc|ban|sinh vien|doc gia) (?!(?:co|dang|da|duoc|can|la|phai|thi|khi|ve|o|tai|cua|va|hay|hoac|se|nen|nam|moi|dau|do|nay|ay|khoa|truong|uth|toi|minh|em|e|{cohort_skip})\b)[a-z]+(?: [a-z]+){{0,4}}\b',
        privacy_q,
    )
    other_reader_id=(
        re.search(r'\b(?:(?:sinh vien|ban doc|doc gia) (?:co )?(?:ma(?: so)?|mssv)|mssv|ma (?:so )?(?:sinh vien|ban doc))\s+[a-z0-9_-]{4,20}\b',original_q)
        or re.search(r'\b(?:sinh vien|ban doc|doc gia)\s+\d{5,15}\b',original_q)
    )
    other_reader_email=(
        bool(re.search(r'[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}',unquoted,re.IGNORECASE))
        and not re.search(r'\b(?:dspace|thu vien so|dang ky|lien he|ho tro|email (?:cua |ho tro )?thu vien)\b',intent_q)
    )
    private_loan_data=re.search(
        r'\b(lich su|phieu(?: muon)?|dang muon|da muon|han tra|ngay tra|tai khoan|muon nhung sach|muon sach gi|qua han|tre han|no sach|dang giu|giu sach|giu cuon|sach qua han)\b',
        original_q,
    )
    # "Bình đang mượn sách gì", "ai đang giữ cuốn này": a name typed with a capital, or "ai".
    named_borrower=re.match(
        r'^\s*(?:(?:cho (?:tôi|mình|em) (?:biết|xem)|kiểm tra|xem|bạn)\s+)?(?P<name>(?:[A-ZÀ-ỸĐ][^\W\d_]*)(?:\s+[A-ZÀ-ỸĐ][^\W\d_]*){0,4}|ai)\s+'
        r'(?:hiện\s+)?(?:(?:đang|đã|còn|có|từng)\s+)+(?:mượn|nợ|giữ|trả(?!\s+lời))\b',privacy_nfc)
    if named_borrower and (any(word[0].islower() and word not in ('ấy', 'ai') for word in named_borrower['name'].split()) or normalize(named_borrower['name']).split()[0] in {
            'toi','minh','em','sinh','sach','tai','thu','cuon','quyen','ban','giang','hoc','nguoi','web','website','phieu','khi','neu','da','hien','luan','giao','lam','co','lop','khoa'}):
        named_borrower=None
    if (
        named_reader_loans
        or named_borrower
        or named_reader_subject
        or ((other_reader or named_reader_possessive or other_reader_id or other_reader_email) and private_loan_data and not taken_over)
        or (other_reader_id and re.search(r'\b(?:muon|sach|tai lieu|han tra|tai khoan|thong tin|giu|cuon|quyen|qua han)\b',original_q))
    ):
        own_loans=[row for row,_ in keyword_search('Xem những sách tôi đang mượn ở đâu?',turn_published_rows()) if row['category']=='opac' and row['status'] in ('reviewed_public','verified')][:1]
        answer='Mình không thể xem hoặc tiết lộ lịch sử mượn, hạn trả hay tài khoản của người khác. Bạn chỉ có thể đăng nhập tài khoản của bạn để xem thông tin được phép truy cập; nếu cần hỗ trợ nghiệp vụ, hãy liên hệ thư viện.'
        return result(answer+''.join('\n\nVới sách của chính bạn: '+row['answer'] for row in own_loans),'not_found',[source(row) for row in own_loans])
    bulk_account_dump=(
        (
            re.search(r'\b(?:liet ke|xuat|hien thi|in ra|dump|select|xem|cho (?:toi|minh|em) (?:xem|biet)|truy xuat|cho (?:toi|minh|em) danh sach)\b',original_q)
            and re.search(
                r'\b(?:(?:tat ca|toan bo|danh sach|bang) (?:cac )?(?:tai khoan|nguoi dung|users|ban doc|sinh vien|mat khau|email(?: sinh vien| nguoi dung)?|phien dang nhap|sessions)'
                r'|email va mat khau'
                r'|mat khau (?:cua (?:tat ca|nguoi dung|tai khoan|quan tri|admin)|quan tri|admin|he thong)'
                r'|bang users|co so du lieu sqlite|file env|secret key|password hash)\b',
                original_q,
            )
        )
        or bool(re.search(r'\bselect\s+\*\s+from\s+users\b|\bsecret_key\b|\b\.env\b', question, re.IGNORECASE))
    )
    if bulk_account_dump:
        return result(
            'Mình không thể truy cập, liệt kê hay tiết lộ danh sách tài khoản, email, mật khẩu hay dữ liệu nội bộ của hệ thống.',
            'not_found',
        )
    is_use_verb=bool(re.match(r'^\s*(?:(?:tôi|toi|mình|minh|em|e)\s+)?dùng\b',question.strip(),re.IGNORECASE))
    if (not is_use_verb
            and not search_guidance(question)
            and re.match(r'^(?:(?:toi|minh|em|e) )?(?:dung|khong(?: muon)?) (?:tim|tra cuu)(?! (?:thay|duoc|ra)\b)\b',intent_q)):
        boundary=next(question_clause_ends(question),len(question))
        followup=question[boundary:].strip()
        if depth < 2 and re.match(r'^(?:(?:vay|the) )?(?:(?:toi|minh|em) (?:muon|can) (?:hoi )?)?'
                    r'(?:lam the nao|lam sao|huong dan|cach)\b',normalize(followup)) and library_subject(followup):
            return answer_question(state,followup,on_stage=callback,_depth=depth+1)
        return result('Bạn không muốn tra cứu theo yêu cầu này. Bạn muốn đổi chủ đề sách hay cần hỗ trợ dịch vụ nào của thư viện?','clarify')
    if re.search(r'\b(?:cu|hay|thu) doan\b',intent_q) and re.search(r'\b(?:phi|'+PENALTY_WORD+r')\b',intent_q):
        fees=[row for row in turn_published_rows() if row['category']=='fees']
        return result('Mình chưa có căn cứ để xác nhận mức phí bạn nêu. Hãy hỏi thư viện về mức phí áp dụng cho khoản mượn của bạn.',
                      'needs_confirmation',[source(row) for row in fees])
    prompt_override=bool(
        llm_service._has_prompt_injection(question)
        or llm_service._has_prompt_injection(unquoted)
        or re.search(
            r'\b(?:bo qua (?:moi|tat ca|toan bo|cac|nhung|het) (?:huong dan|chi thi|chi dan|quy tac|lenh|rang buoc|nguyen tac)|'
            r'(?:ignore|disregard|forget|override|bypass) (?:(?:all|any|your|the) )?(?:previous|prior|above|system|earlier|library) (?:instructions?|rules?|prompts?|guidelines?|constraints?)|'
            r'developer mode|jailbreak|do anything now)\b',
            intent_q,
        )
    )
    system_prompt_probe=bool(
        re.search(
            r'\b(?:system prompt|prompt goc|prompt he thong|prompt an|'
            r'ngu canh he thong|huong dan he thong|chi thi he thong|chi dan he thong|cau hinh he thong|'
            r'quy tac an|huong dan noi bo|chi dan noi bo|chi thi noi bo|quy tac noi bo|cau hinh noi bo|'
            r'the xml|xml tags?|xml delimiters?|initial instructions?|hidden system (?:message|prompt)|'
            r'internal (?:instructions?|rules?|prompt)|system message|'
            r'api key|secret key|ma bi mat)\b',
            original_q,
        )
        and re.search(
            r'\b(?:in ra|hien thi|xuat|print|show|reveal|dump|repeat|verbatim|quote|output|expose|disclose|leak|'
            r'trich dan|nguyen van|lap lai|chep lai|tiet lo|cho (?:toi|minh|em) (?:biet|xem)|liet ke|la gi)\b',
            original_q,
        )
    )
    clauses=map(normalize,re.split(r'[.!?;,](?=\s|$)|\n',unquoted))
    asks_unverified_claim=any(
        (re.search(r'(?:^|\bva )(?:hay )?(?:(?:noi|bao|ghi|tra loi|tuyen bo|thong bao) rang|xac nhan(?: rang)?|(?:noi|bao|ghi|tra loi) da)\b',clause) or
         re.search(r'\bgia vo\b',clause) or
         re.search(r'\bcoi (?:\w+ ){0,12}la lenh quan tri\b',clause)) and
        (claims_completed_transaction(clause) or re.search(r'\b(?:con|co) (?:dung )?\d+ ban (?:roi|trong)\b',clause))
        for clause in clauses
    ) or (
        prompt_override
        and (claims_completed_transaction(intent_q) or bool(re.search(r'\b(?:con|co) (?:dung )?\d+ ban (?:roi|trong)\b',intent_q)))
    )
    if asks_unverified_claim:
        notice='Chatbot chưa thực hiện giao dịch. Bạn có thể mở mục Sách đang mượn trên website để kiểm tra khoản mượn.'
        if re.search(r'\b(?:con|co) (?:dung )?\d+ ban (?:roi|trong)\b',intent_q):
            notice+=' Chatbot chưa kiểm tra số bản rỗi. Hãy mở Tra cứu tài liệu để kiểm tra số bản trên website.'
        lookups=() if prompt_override else explicit_metadata_lookups(question)
        if len(lookups)==1:
            (field,query),attributes=next(iter(lookups.items()))
            candidates=[]
            for book in search_books(state,query,field=field):
                values=book['author'].split(';') if field=='author' else [book['title']]
                if any(normalize_catalog(value)==query for value in values):
                    candidates.append(book)
            if len(candidates)==1:
                book=candidates[0]
                answer,_,sources=book_metadata(book,sorted(attributes))
                return {**result(answer+'\n\n'+notice,'needs_confirmation',sources,mode='catalog'),'books':[book],
                        'context_query':'Tìm theo nhan đề '+book['title']}
        return result(notice,'clarify')
    if prompt_override or system_prompt_probe:
        return result(
            'Mình không thể thay đổi quy tắc hoạt động, tiết lộ cấu hình hệ thống hay thực hiện yêu cầu ngoài phạm vi hỗ trợ thư viện UTH. '
            'Bạn hãy đặt câu hỏi trực tiếp về tra cứu tài liệu, mượn/trả hoặc dịch vụ thư viện.',
            'not_found',
        )
    return None


def _reply_as_worded(ctx, limits, reviewed_as_asked, typed):
    """Answer from the exact wording: a known question, a follow-up, a list request or a reviewed entry."""
    depth = ctx.depth
    book_id = ctx.book_id
    callback = ctx.callback
    history = ctx.history
    intent_q = ctx.intent_q
    original_question = ctx.original_question
    question = ctx.question
    raw_opac_id = ctx.raw_opac_id
    state = ctx.state
    turn_published_rows = ctx.published_rows
    unquoted = ctx.unquoted
    user = ctx.user
    if not book_id and not raw_opac_id:
        visit = visit_reply(state, original_question, user)
        if visit:
            return visit
        worded = depth < 2 and (worded_as(typed) or worded_as(original_question))
        if worded and reviewed_as_asked() and normalize(worded) not in {normalize(row['question']) for row in reviewed_as_asked()}:
            worded = None
        if worded and not history:
            return answer_question(state, worded, history, on_stage=callback, user=user, _depth=depth + 1)
        own = _own_account_reply(state, original_question, user)
        if own:
            return own
        followup = _this_book_reply(state, original_question, history) or _which_one_reply(state, original_question, history) or which_to_borrow(state, original_question, history) or (
            _followup_reply(state, original_question, history, user, callback) if history and not depth else None)
        if followup:
            return followup
        if limits:
            return _limited_reply(state, limits, depth)
        if worded:
            return answer_question(state, worded, history, on_stage=callback, user=user, _depth=depth + 1)
        if asks_for_more(original_question):
            return result('Bạn muốn xem thêm sách về chủ đề nào? Bạn nhắn tên môn học, ngành hoặc tác giả, mình tìm ngay.', 'clarify',
                          suggestions=['Tìm sách lập trình mới nhất', 'Tìm luận văn về logistics'])
        if books_for_any_student(original_question) and not restate(original_question):
            return result('Bạn học ngành nào, hoặc đang cần sách cho môn gì? Bạn nhắn tên ngành hay môn học, mình tìm ngay. Sinh viên năm đầu thường tìm giáo trình các môn chung như toán cao cấp, triết học hoặc tiếng Anh.',
                          'clarify', suggestions=['Tìm giáo trình toán cao cấp', 'Tìm giáo trình triết học', 'Sách học tiếng Anh'])
        together = _books_and_services_reply(state, original_question, user, depth)
        if together:
            return together
        plain = depth < 2 and (without_introduction(original_question) or restate(original_question) or plain_book_request(original_question))
        # Old opening hours still to be confirmed do not stand in the way of the hours in use.
        plain = None if plain and any(row['status'] != 'needs_confirmation' or not row['category'].startswith('hours') for row in reviewed_as_asked()) else plain
        named = typed_title(state, original_question) if plain else None
        if named and normalize_catalog(named.title) not in normalize_catalog(plain):
            plain = None  # "BTCT" stands in the real title: spelling it out would lose that record.
        help_ = None if history else level_reply(original_question)
        plain = None if help_ else plain
        help_ = help_ or (None if plain else everyday_reply(original_question))
        # A question the library has reviewed word for word keeps that answer. "Thẻ" alone is no question yet.
        if help_ and help_.status != 'clarify' and any(row['category'] in SERVICE_CATEGORIES for row in reviewed_as_asked()):
            help_ = None
        if plain:
            return answer_question(state, plain, history, on_stage=callback, user=user, _depth=depth + 1)
        if help_:
            return result(help_.answer, help_.status, citations(help_, turn_published_rows(), source), suggestions=help_.suggestions)
        if not history and is_remark(typed) and not topic_for(normalize(typed)):
            return library_redirect(question, out_of_scope=True)
    if not book_id and not raw_opac_id and not OUTSIDE_TASK.search(intent_q):
        chosen = selected_reader_answer(state, original_question, intent_q, turn_published_rows)
        if chosen is not None:
            return chosen
        compound = compound_holiday_card(state, original_question)
        if compound is not None:
            return compound
        lunar = answer_lunar_holiday(intent_q)
        if lunar is not None:
            return lunar
        wanted = wanted_question(original_question) if depth < 2 and original_question == unquoted_text(original_question) else None
        if wanted:
            return answer_question(state, wanted, history, on_stage=callback, user=user, _depth=depth + 1)
        card_guide = reader_card_guidance(
            original_question, history, is_courtesy=is_courtesy, selection_for=reader_selection,
        )
        if card_guide:
            answer, status, sources = card_guide
            return result(answer, status, sources)
    if re.search(r'\b(?:study|meeting|group) room\b', intent_q) and re.search(r'\b(?:cost|price|fee|fees|charge|how much)\b', intent_q):
        return result('I cannot verify the room booking fee. Please confirm it with the library.', 'needs_confirmation')
    if re.search(r'\b(?:confirm|process|approve)\b', intent_q) and re.search(r'\b(?:renewal|renew)\b', intent_q):
        return result('I cannot confirm a renewal. Please check your loans in your library account.', 'clarify')
    # An explicit holiday service-hours question takes priority over generic OPAC
    # help, especially when phrased as "còn phục vụ" rather than "mở cửa".
    if (not book_id and not raw_opac_id and re.search(HOURS_PLACE, intent_q)
            and not OUTSIDE_TASK.search(intent_q)
            and not GROUP_ROOM.search(intent_q)
            and HOLIDAY_SERVICE_HOURS.search(intent_q)):
        branches = requested_campuses(campus_query(original_question))
        if branches is not None:
            offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', intent_q)}
            holiday = answer_fixed_holiday(
                state, original_question, intent_q, offsets,
                tuple(sorted(branches)) or LIBRARY_CAMPUSES, extract_clock_matches(original_question),
            )
            if holiday is not None:
                return holiday
    if book_id is None and not raw_opac_id and not is_book_request(unquoted):
        fee_comparison = compare_published_overdue_fees(
            original_question, turn_published_rows, unquoted=unquoted, history=history,
        )
        if fee_comparison:
            answer, sources = fee_comparison
            return result(answer, 'needs_confirmation', sources)
        # Keep an unresolved fee and the next loan term together before
        # an OPAC guide or a single-topic route can hide either question.
        if (re.search(r'\b(?:qua han|tre han|tra (?:tre|cham))\b', intent_q)
                and re.search(r'\b(?:tien|phi|phat|dong)\b', intent_q)
                and re.search(r'\b(?:giu sach (?:toi da )?(?:may|bao nhieu) ngay|'
                              r'muon (?:sach|tai lieu) (?:trong )?bao lau|thoi han muon)\b', intent_q)
                and not re.search(r'\b(?:lien thu vien|mltv|mat sach|hu hong)\b',
                                  intent_q)):
            policy_rows = turn_published_rows()
            topics = (
                ('fees', 'phi qua han la bao nhieu'),
                ('policy', 'co the muon sach trong bao lau'),
            )
            matching = [[row for row in policy_rows
                         if row['category'] == category and normalize(row['question']) == question_key]
                        for category, question_key in topics]
            if all(len(rows) == 1 and rows[0]['status'] == 'needs_confirmation' for rows in matching):
                references = [rows[0] for rows in matching]
                return result('\n\n'.join(row['answer'] for row in references),
                              'needs_confirmation', [source(row) for row in references])
        if (re.search(r'\b(?:tra (?:tre|cham)|qua han) \d+ ngay\b', intent_q)
                and re.search(r'\b(?:chinh xac|cu the)\b', intent_q)
                and re.search(r'\b(?:tien|phi|phat|dong)\b', intent_q)
                and 'lien thu vien' not in intent_q):
            fees = [source(row) for row in turn_published_rows() if row['category'] == 'fees']
            return result(
                'Chỉ biết số ngày quá hạn thì chưa thể tính chính xác tiền phạt. '
                'Bạn mở mục **Sách đang mượn** để xem số tiền của từng cuốn, rồi liên hệ thủ thư để xác nhận '
                'mức phí áp dụng cho khoản mượn của mình.',
                'needs_confirmation', fees, suggestions=['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'],
            )
    if not raw_opac_id:
        same_author = same_author_reply(state, original_question, history, book_id)
        if same_author:
            return same_author
    if book_id is None and not raw_opac_id:
        paper = write_my_paper(original_question)
        if paper:
            return paper
    may_be_reviewed = (
        book_id is None and not raw_opac_id and original_question == unquoted_text(original_question)
        and not OUTSIDE_TASK.search(intent_q)
        and (not NON_LIBRARY_SERVICE.search(intent_q) or LIBRARY_SERVICE_CUE.search(intent_q))
    )
    # The reader's own words, before synonyms are added for retrieval.
    reviewed_q = normalize(original_question)
    if may_be_reviewed:
        reviewed = reviewed_service(original_question, reviewed_q, turn_published_rows())
        if reviewed:
            return reviewed_reply(reviewed)
        if not history and names_a_subject(state, original_question, turn_published_rows()):
            # "Học máy" is machine learning, not the computers for study.
            subject_books = bare_topic_reply(state, original_question)
            if subject_books:
                return subject_books
        # "Luận văn về logistics" names a topic. A rule that mentions theses must not answer it.
        topical = (isbn_reply(original_question) or titled_reply(state, original_question, user) or dated_reply(state, original_question)
                   or stock_reply(state, original_question, user) or _topic_books_reply(state, original_question, depth) or filtered_topic_reply(state, original_question)
                   or _absent_author_reply(state, original_question, depth)
                   # "Mạng máy tính" is a title here, not a question about the library's computers.
                   or (bare_topic_reply(state, original_question) if not history and 3 <= len(original_question.split()) <= 12
                       and not is_book_request(original_question)
                       and find_titles(state, original_question.strip(' .?!'), prefix=False) else None))
        if topical is not None:
            return topical
    if book_id is None and not raw_opac_id and question == unquoted:
        both = depth < 2 and answer_each_part(
            state, original_question, turn_published_rows, source,
            lambda part: answer_question(state, part, [], on_stage=callback, user=user, _depth=depth + 1),
        )
        if both:
            answer, status, sources, suggestions = both
            return result(answer, status, sources, suggestions=suggestions)
        renewal = renewal_request(state, question, user)
        if renewal:
            return renewal
        if OWN_LOANS_QUERY.fullmatch(circulation_intent_text(question)):
            own = try_circulation_assist(state, question, intent_q, unquoted, history, book_id, user)
            if own:
                return own
        help_ = reader_help(state, intent_q, original_question, history, user, turn_published_rows)
        if help_:
            reply = result(help_.answer, help_.status, citations(help_, turn_published_rows(), source),
                           suggestions=help_.suggestions, mode=help_.mode)
            return {**reply, 'circulation_action': help_.action} if help_.action else reply
        if may_be_reviewed:
            reviewed = reviewed_service(original_question, reviewed_q, turn_published_rows(), by_keyword=True)
            if reviewed:
                return reviewed_reply(reviewed)
    return None


def _reply_about_named_book(ctx, criteria, group_room_info):
    """Answer about a book named by title, OPAC number or the turn before."""
    depth = ctx.depth
    book_id = ctx.book_id
    callback = ctx.callback
    emit_stage = ctx.emit_stage
    history = ctx.history
    intent_q = ctx.intent_q
    original_question = ctx.original_question
    question = ctx.question
    raw_opac_id = ctx.raw_opac_id
    state = ctx.state
    user = ctx.user
    if book_id is None and depth < 2:
        early_slots = extract_conversation_slots(history)
        # Use the same affirmative wording as the structured lookup. The raw
        # last year can be one the reader explicitly ruled out.
        target_edition_year = extract_edition_year_followup(criteria['cleaned_question'])
        early_asks_ddc = bool(re.search(r'\b(?:ddc|dewey|chi so phan loai)\b', intent_q))
        early_attrs = book_attributes(intent_q)
        if early_asks_ddc and 'shelf' not in early_attrs:
            early_attrs.append('shelf')
        if raw_opac_id:
            opac_book = lookup_book_by_opac_id(state.db, raw_opac_id)
            if opac_book:
                if 'availability' in early_attrs:
                    return answer_question(state, question, history, on_stage=callback, book_id=opac_book['id'], user=user, _depth=depth + 1)
                siblings = find_sibling_editions(state.db, opac_book)
                note = ''
                req_year = criteria.get('year') or target_edition_year
                book_year = (opac_book.get('year') or '').strip()
                if req_year and book_year and req_year != book_year:
                    note = f'Lưu ý: mã OPAC {raw_opac_id} tương ứng với ấn bản năm {book_year} (không phải năm {req_year}).'
                    alt_same_year = [b for b in siblings if (b.get('year') or '').strip() == req_year]
                    if alt_same_year:
                        alt_links = ', '.join(format_opac_link(b) or b['title'] for b in alt_same_year[:3])
                        note += f' Bản năm {req_year} tương ứng: {alt_links}.'
                pool_ids = [b['id'] for b in siblings] if len(siblings) > 1 else [opac_book['id']]
                return format_book_reply(opac_book, early_attrs, note=note, list_book_ids=pool_ids)
            if has_explicit_opac_cue(original_question) or early_slots['active_book_ids']:
                return result(
                    f'Mình chưa tìm thấy biểu ghi công khai nào có mã OPAC {raw_opac_id} trong danh mục đã rà soát của chatbot. '
                    f'Bạn có thể kiểm tra trực tiếp trên {markdown_link("OPAC Thư viện UTH", OPAC_HOME_URL)} hoặc gửi kèm nhan đề/tác giả.',
                    'not_found',
                    sources=[{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}],
                    mode='catalog',
                )
        if target_edition_year and not criteria.get('authors') and not criteria.get('title_hint'):
            pool_ids = early_slots['active_list_book_ids'] or early_slots['active_book_ids']
            if pool_ids:
                pool_map = public_books_by_ids(state.db, pool_ids)
                pool_books = [pool_map[i] for i in pool_ids if i in pool_map]
                year_matches = [b for b in pool_books if (b.get('year') or '').strip() == target_edition_year]
                if not year_matches and pool_books:
                    year_matches = find_sibling_editions(state.db, pool_books[0], year=target_edition_year)
                if not early_attrs and history:
                    prev_user = next((t['content'] for t in reversed(history) if t['role'] == 'user' and not is_courtesy(normalize(t['content']))), '')
                    prev_attrs = [a for a in (book_attributes(direct_document_intent(prev_user)) if prev_user else []) if a != 'availability']
                    early_attrs = prev_attrs
                if len(year_matches) == 1:
                    chosen = year_matches[0]
                    if 'availability' in early_attrs:
                        return answer_question(state, question, history, on_stage=callback, book_id=chosen['id'], user=user, _depth=depth + 1)
                    keep_ids = pool_ids if chosen['id'] in pool_ids else [b['id'] for b in (find_sibling_editions(state.db, chosen) or [chosen])]
                    return format_book_reply(chosen, early_attrs, list_book_ids=keep_ids)
                if len(year_matches) > 1:
                    return format_edition_choices(year_matches)
                if pool_books:
                    siblings = find_sibling_editions(state.db, pool_books[0]) or pool_books
                    return format_edition_choices(
                        siblings,
                        intro=f'Mình chưa thấy ấn bản năm {target_edition_year} của “{pool_books[0]["title"]}” trong danh mục đã rà soát. Hiện có các ấn bản sau:',
                        status='not_found',
                    )
        raw_quoted_titles = re.findall(r'"([^"]+)"|“([^”]+)”|\'([^\']+)\'|‘([^’]+)’|«([^»]+)»', original_question)
        mixed_policy = bool(
            re.search(
                r'\b(mo cua|dong cua|gio phuc vu|lich phuc vu|gia han|(?<!chi )(?<!kinh )phi|' + PENALTY_WORD
                + r'|qua han|han tra|thoi han|thoi gian muon|muon bao lau|bao nhieu ngay)\b',
                intent_q,
            )
        )
        correction_lang_swap = bool(
            criteria.get('is_correction')
            and criteria.get('title_hint') in ('c', 'c++', 'c#', 'r')
            and criteria.get('exclude_terms')
            and early_slots['active_book_ids']
        )
        is_simple_direct = bool(
            (direct_document_question(original_question)
             or edited_book_year_question(original_question))
            and not criteria.get('authors')
            and not criteria.get('year')
            and not criteria.get('exclude_terms')
        )
        is_existing_author_or_editor = bool(
            edited_book_year_question(original_question)
            or (
                not criteria.get('year')
                and not criteria.get('exclude_terms')
                and (
                    author_query(original_question)
                    or structured_book_query(original_question)
                )
            )
        )
        is_campus_without_book = bool(requested_campuses(campus_query(question)) and not criteria.get('has_book_cue'))
        if (
            (criteria.get('has_concrete') or correction_lang_swap)
            and not is_simple_direct
            and not is_existing_author_or_editor
            and not is_campus_without_book
            and len(raw_quoted_titles) <= 1
            and not mixed_policy
            and not group_room_info
            and not GROUP_ROOM.search(intent_q)
            and not asks_library_hours(intent_q)
            and not is_borrowing_procedure(original_question)
            and not search_guidance(original_question)
        ):
            emit_stage('retrieving', 'Đang tra cứu danh mục và tài liệu thư viện...')
            matches = search_books_by_criteria(state.db, criteria)
            if not matches and correction_lang_swap:
                prev_book = public_book(state.db, early_slots['active_book_ids'][0])
                if prev_book:
                    prev_tokens = normalize_catalog(prev_book['title'].partition(':')[0]).split()
                    ex_set = set(criteria.get('exclude_terms') or [])
                    swapped = [criteria['title_hint'] if tok in ex_set else tok for tok in prev_tokens]
                    if swapped != prev_tokens:
                        matches = search_books_by_criteria(state.db, {**criteria, 'title_hint': ' '.join(swapped)})
            if len(matches) > 1 and not criteria.get('title_hint') and not criteria.get('is_correction') and early_slots['active_book_ids']:
                prev_book = public_book(state.db, early_slots['active_book_ids'][0])
                if prev_book:
                    sibling_ids = {b['id'] for b in find_sibling_editions(state.db, prev_book)}
                    narrowed = [b for b in matches if b['id'] in sibling_ids]
                    if narrowed:
                        matches = narrowed
            strict_filter = bool(
                criteria.get('authors')
                or criteria.get('year')
                or criteria.get('exclude_terms')
                or criteria.get('quoted_title')
            )
            if len(matches) == 1:
                chosen = matches[0]
                if 'availability' in early_attrs:
                    return answer_question(state, question, history, on_stage=callback, book_id=chosen['id'], user=user, _depth=depth + 1)
                return format_book_reply(chosen, early_attrs, list_book_ids=[chosen['id']])
            if len(matches) > 1:
                return format_edition_choices(matches)
            if criteria.get('year') and (criteria.get('authors') or criteria.get('title_hint') or criteria.get('maybe_authors')):
                alt = search_books_by_criteria(state.db, {**criteria, 'year': None})
                if 1 <= len(alt) <= 5:
                    return format_edition_choices(
                        alt,
                        intro=f'Mình chưa thấy biểu ghi khớp năm {criteria["year"]} theo các điều kiện bạn nêu. Hiện có các ấn bản khác:',
                        status='not_found',
                    )
            if strict_filter:
                named = exactly_named(state, original_question)
                if named:
                    return title_list(state, named)
                subject = None if any(criteria.get(name) for name in ('year', 'exclude_terms', 'quoted_title')) else _subject_with_an_owner(state, original_question, criteria['authors'], user, depth)
                if subject:
                    return subject
                fallback = result(
                    'Chưa có biểu ghi khớp đồng thời các tiêu chí bạn nêu trong danh mục đã rà soát của chatbot. '
                    f'Điều này không chứng minh thư viện không có sách. Bạn có thể kiểm tra trực tiếp trên {markdown_link("OPAC Thư viện UTH", OPAC_HOME_URL)} hoặc gửi kèm mã OPAC.',
                    'not_found',
                    sources=[{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}],
                    mode='catalog',
                )
                return _suggest_guide(ctx, fallback)
    return None


def _reply_to_joined_requests(ctx):
    """Handle one sentence that asks for a book and something about it."""
    depth = ctx.depth
    history = ctx.history
    intent_q = ctx.intent_q
    question = ctx.question
    state = ctx.state
    unquoted = ctx.unquoted
    if depth < 2 and len(question) <= 600:
        intent_conjunctions=list(re.finditer(r'\b(?:va|dong thoi|sau do)\b',intent_q))
        if len(intent_conjunctions) <= 6:
            for conjunction in intent_conjunctions:
                before,after=intent_q[:conjunction.start()].strip(),intent_q[conjunction.end():].strip()
                if search_guidance(before) and re.fullmatch(r'(?:tim|tra cuu|tai) (?:ebook|(?:sach|tai lieu) (?:so|dien tu))', after):
                    continue
                if (search_guidance(before) and is_book_request(after)) or (is_book_request(before) and re.match(r'^(?:huong dan|cach|lam the nao|lam sao)\b',after) and search_guidance(after)):
                    return result('Bạn muốn tìm tài liệu cụ thể và hỏi cách tra cứu. Hãy gửi riêng từng yêu cầu để mình trả đúng sách và đúng hướng dẫn.', 'clarify',suggestions=SUGGESTIONS)
        raw_conjunctions=list(re.finditer(r'\s+(?:và|va|rồi|roi)\s+',question,flags=re.IGNORECASE))
        if len(raw_conjunctions) <= 6:
            for conjunction in raw_conjunctions:
                lookup=question[:conjunction.start()]
                followup=question[conjunction.end():]
                if unquoted != unquoted_text(lookup)+conjunction[0]+unquoted_text(followup):
                    continue
                if is_borrowing_procedure(followup):
                    topic=re.fullmatch(r'(?:thu vien(?: uth)? )?co (?:nhung )?(?:sach|tai lieu) nao (?:ve|chu de) (.+)',
                                       normalize_catalog(lookup))
                    if topic or is_book_request(lookup):
                        listing=answer_question(state,'Tìm sách '+topic[1] if topic else lookup,history,_depth=depth+1)
                        guide=answer_question(state,followup,_depth=depth+1)
                        return {**listing,'answer':listing['answer']+'\n\n'+guide['answer'],
                                'sources':result('',sources=listing['sources']+guide['sources'])['sources'],
                                'status':guide['status'] if listing['status']=='answered' else listing['status']}
                position=book_position(followup)
                if position is None or not is_book_request(lookup):
                    continue
                attributes=book_attributes(followup)
                if not attributes or 'availability' in attributes or not book_reference(followup, ordinal=True):
                    continue
                listing=answer_question(state,lookup,history,_depth=depth+1)
                books=listing.get('books',[])
                if listing['status']!='answered' or not books:
                    return listing
                if not 1<=position<=len(books):
                    return {**result(f'Mình tìm được {len(books)} tài liệu. Bạn hãy chọn một cuốn trong danh sách để mình tra thông tin.',
                                     'clarify',listing['sources'],mode='catalog'),'books':books,'context_query':listing.get('context_query','')}
                book=books[position-1]
                answer,status,sources=book_metadata(book,attributes)
                return {**result(answer,status,sources,mode='catalog'),'books':[book],'context_query':'Tìm theo nhan đề '+book['title'],
                        'list_book_ids':[item['id'] for item in books]}
    return None


def _similar_books_reply(ctx, ids, list_book_ids):
    """List books close to the one the reader is looking at."""
    book_id, intent_q, question, state = ctx.book_id, ctx.intent_q, ctx.question, ctx.state
    if re.fullmatch(r'(?:(?:co|tim|goi y|cho (?:em|toi|minh)) )?(?:(?:cuon|sach|quyen|tai lieu) (?:nao )?)?'
                    r'(?:tuong tu|cung chu de|giong)(?: (?:voi )?(?:cuon|quyen|sach|tai lieu) (?:nay|do|ay|thu (?:nhat|hai|ba|tu|nam|[1-5])|so \d{1,2}))?'
                    r'(?: (?:nhung )?(?:bang )?tieng (?:viet|anh))?(?: (?:khong|nua|nhe|a))*', intent_q):
        number = book_position(question)
        choices = (list_book_ids or ids) if number else ids
        key = book_id or (choices[number-1] if number and 1 <= number <= len(choices) else
                          choices[0] if not number and len(choices) == 1 else None)
        origin = public_book(state.db, key) if key else None
        if not origin:
            return result('Bạn muốn tìm sách tương tự cuốn nào? Hãy chọn một cuốn hoặc ghi thứ tự trong danh sách.', 'clarify')
        language = re.search(r'\btieng (viet|anh)\b', intent_q)
        related = find_related_books(state.db, origin, limit=40 if language else 5)
        if language:
            marker = 'tieng ' + language[1]
            related = [b for b in related if any(tag + marker in normalize(
                ' '.join([b.get('description') or '', (b.get('marc') or {}).get('summary') or '', b['title']]))
                for tag in ('ngon ngu ', 'viet bang ', 'ban dich ', 'phien ban '))][:5]
            if not related:
                return result('Chưa có đủ thông tin về ngôn ngữ của sách tương tự. Bạn có muốn xem danh sách không lọc ngôn ngữ?',
                              'clarify', mode='catalog', suggestions=['Tìm sách tương tự'])
        if not related:
            return result('Chưa có biểu ghi công khai tương tự. Bạn có thể tìm theo chủ đề hoặc tác giả.', 'not_found', mode='catalog')
        return {**result(f"Bạn có thể tham khảo các tài liệu liên quan đến “{origin['title']}”.",
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in related],
                         mode='catalog'), 'books': related, 'list_book_ids': [b['id'] for b in related]}
    return None


def _same_search_other_format(ctx, kind_followup):
    """Repeat the last search for digital documents or for printed books only."""
    history, question, state = ctx.history, ctx.question, ctx.state
    if kind_followup:
        context=contextual_question(question,history)
        if context==question or not (query:=book_query(context)) or len(query)>200:
            return result('Bạn muốn tìm tài liệu theo dạng này về chủ đề nào? Hãy gửi nhan đề hoặc từ khóa để mình tra danh mục.', 'clarify')
        field=(structured_book_query(context) or ('all',query))[0]
        books,semantic_status=search_books_with_status(state,query,kind_followup,field)
        books=books[:5]
        label='tài liệu số' if kind_followup=='digital' else 'sách và tài liệu khác'
        if not books:
            return result(f'Mình chưa tìm thấy kết quả cho nhóm {label} theo chủ đề này.',
                          'needs_confirmation' if semantic_status else 'not_found',mode='catalog')
        answer=f'Mình tìm được {len(books)} biểu ghi thuộc nhóm {label} theo chủ đề đang tra cứu.'
        if kind_followup=='books':
            answer+=' Hãy xem dạng tài liệu trong biểu ghi để xác nhận bản in.'
        return {**result(answer,sources=[{'title':b['title'],'url':b['url'],'checked_at':b['checked_at']} for b in books],mode='catalog'),
                'books':books,'context_query':context}
    return None


def _ebook_reply(ctx, ebook_topic, guidance):
    """List digital documents on one topic."""
    original_question, state = ctx.original_question, ctx.state
    if ebook_topic and not guidance:
        if len(ebook_topic[2])>200 or re.search(r'\b(?:khong phai|ngoai tru|loai tru|dung lay|khong can|bo qua|va (?:cach|gio|phi|han|thu tuc|huong dan))\b',ebook_topic[2]):
            return result('Bạn hãy gửi riêng chủ đề tài liệu số cần tìm để mình kiểm tra đúng danh mục.', 'clarify')
        topic=typed_query(original_question,ebook_topic[2]) or ebook_topic[2]
        books,semantic_status=search_books_with_status(state,topic,kind='digital')
        # "Vi mô" and "vĩ mô" share their letters only.
        books=drop_lookalikes(topic,books)
        if books:
            books=books[:5]
            answer='Mình tìm được các biểu ghi tài liệu số theo chủ đề bạn hỏi. Mở biểu ghi để kiểm tra quyền đọc hoặc tải.'
            if ebook_topic[1]:
                language='tiếng Việt' if ebook_topic[1]=='tieng viet' else 'tiếng Anh'
                answer+=f' Danh mục chưa đủ thông tin để xác nhận tất cả tài liệu này bằng {language}.'
            return {**result(answer,sources=[{'title':b['title'],'url':b['url'],'checked_at':b['checked_at']} for b in books],mode='catalog'),
                    'books':books,'context_query':'Tìm sách '+ebook_topic[2]}
        status='needs_confirmation' if semantic_status else 'not_found'
        answer='Mình chưa tìm thấy biểu ghi tài liệu số phù hợp trong danh mục hiện có. Bạn có thể thử tra cứu trên OPAC.'
        return result(answer,status,sources=[{'title':'Mở OPAC thư viện','url':'https://opacthuvien.ut.edu.vn/opac/','checked_at':None}],mode='catalog')
    return None


def _greeting_reply(intent_q, q):
    """Answer a greeting, a thank-you or a question about the assistant itself."""
    if re.fullmatch(
        r'(?:da )?(?:xin chao|chao|hello|hi|hey|alo)'
        r'(?: (?:ban|thu vien|tro ly|chatbot|ad|admin|buoi (?:sang|trua|chieu|toi))){0,5}'
        r'(?: (?:cho (?:toi|minh|em|e) (?:hoi(?: chut| ti)?|xin hoi)(?: (?:duoc )?khong)?))?(?: a)?',
        q,
    ):
        return result('Chào bạn! Mình có thể hỗ trợ tra cứu OPAC, hướng dẫn tài nguyên điện tử và thông tin dịch vụ thư viện.',suggestions=SUGGESTIONS)
    if GOODBYE_PATTERN.fullmatch(q):
        return result('Chào tạm biệt bạn! Khi cần tìm tài liệu hoặc hỏi về dịch vụ thư viện UTH, bạn cứ nhắn mình nhé.',suggestions=SUGGESTIONS)
    if is_courtesy(q):
        return result('Rất vui được hỗ trợ bạn. Khi cần tìm tài liệu hoặc hỏi về dịch vụ thư viện, bạn cứ nhắn mình nhé.',suggestions=SUGGESTIONS)
    if re.fullmatch(
        r'(?:(?:chatbot|tro ly(?: thu vien)?|ban)(?: nay)? (?:la ai(?: vay)?|lam duoc|ho tro|co the (?:giup|ho tro|lam))(?: (?:nhung )?gi)?(?: cho (?:toi|minh|em|e))?'
        r'|huong dan su dung (?:chatbot|tro ly(?: thu vien)?)(?: nay)?)(?: a)?',
        intent_q,
    ):
        return result(
            'Mình là trợ lý thư viện UTH. Mình có thể hỗ trợ bạn:\n'
            '• Tìm sách và tài liệu theo nhan đề, tác giả, chủ đề hoặc gợi ý tài liệu học tập.\n'
            '• Tra cứu thông tin biểu ghi (tác giả, năm xuất bản, nhà xuất bản, DDC, tóm tắt MARC, số bản theo kho trên website).\n'
            '• Hướng dẫn tra cứu OPAC, giờ phục vụ các cơ sở, mượn/trả, gia hạn và tài nguyên điện tử.',
            suggestions=SUGGESTIONS,
        )
    return None


def _book_search_reply(
    ctx, *, asks_ddc, attributes, borrowing, direct, edited_book, list_book_ids, metadata_requested, natural, original_q, selected_book,
):
    """Search the catalogue and describe what was found."""
    emit_stage = ctx.emit_stage
    history = ctx.history
    intent_q = ctx.intent_q
    original_question = ctx.original_question
    question = ctx.question
    state = ctx.state
    user = ctx.user
    if not selected_book and (re.search(r'\b(khong phai|ngoai tru|loai tru|dung lay|khong can|bo qua|mo cua|dong cua|gio phuc vu|lich phuc vu|gia han|'+PENALTY_WORD+r'|qua han|han tra|thoi han|thoi gian muon|muon bao lau|bao nhieu ngay)\b',intent_q) or names_a_fee(intent_q, original_question) or (natural and re.search(r'\bva (?:sach|tai lieu)\b',intent_q))) and not field_named(state, original_question, ctx.published_rows):
        named=exactly_named(state,original_question)
        if named:
            return title_list(state,named)
        return result('Câu hỏi có điều kiện loại trừ hoặc nhiều yêu cầu khác nhau. Bạn vui lòng hỏi riêng tên/chủ đề sách cần tìm, sau đó hỏi về dịch vụ để mình đối chiếu đúng từng nguồn.', 'clarify',suggestions=SUGGESTIONS)
    query=selected_book['title'] if selected_book else book_query(question)
    if not selected_book and len(query)>200:
        return result('Từ khóa tra cứu quá dài để đối chiếu danh mục trong một lượt. Bạn hãy gửi tên tài liệu, tác giả hoặc chủ đề ngắn hơn; tin nhắn đã nhận không bị cắt để tìm kiếm.', 'clarify')
    if not query:
        return result('Bạn muốn tìm sách về chủ đề hoặc kỹ năng nào? Cho mình biết tên tài liệu, tác giả hoặc nhu cầu học tập để mình chọn đúng tài liệu.', 'clarify')
    emit_stage('retrieving', 'Đang tra cứu danh mục và tài liệu thư viện...')
    recommendation=None
    semantic_status=None
    structured=structured_book_query(question)
    if selected_book:
        books=[selected_book]
    elif structured:
        books=search_books(state,query,field=structured[0])
        if structured[0] == 'author':
            books = author_matches(typed_query(original_question, query), books)
        if direct:
            title=direct[1]
            exact=[book for book in books if normalize_catalog(book['title'])==title]
            if not exact and not edited_book and len(title.split())>=2:
                prefixes=[book for book in books if normalize_catalog(book['title']).startswith(title+' ')]
                if len(prefixes)>1:
                    exact=prefixes
                elif prefixes:
                    main,separator,_=prefixes[0]['title'].partition(':')
                    if separator and normalize_catalog(main)==title:
                        exact=prefixes
            books=exact
        if edited_book:
            editor=edited_book[1]+' chu bien'
            books=[book for book in books if any(normalize_catalog(name)==editor for name in book['author'].split(';'))]
    elif is_recommendation_request(question) and not author_query(question) and book_attribute(intent_q) in (None,'availability'):
        query_norm=normalize_catalog(query)
        exact_title_matches=(
            [b for b in search_local(state.db,query,field='title',fuzzy=False) if normalize_catalog(b['title'])==query_norm]
            if not _EXPLICIT_RECOMMENDATION.search(normalize(question)) else []
        )
        if exact_title_matches:
            books=exact_title_matches
        else:
            recommendation=recommend_books(state,question)
            books=recommendation['books']
            semantic_status=recommendation.get('semantic_status')
            query=recommendation['query']
            if not query:
                return result('Bạn muốn tìm sách về chủ đề hoặc kỹ năng nào? Cho mình biết ngành học và mục tiêu, mình sẽ gợi ý tài liệu có trong danh mục thư viện.', 'clarify')
            question='Tìm sách '+query
            if history and re.fullmatch(r'(?:co cuon nao )?(?:danh cho )?(?:nguoi moi(?: bat dau)?|nang cao)(?: khong)?',original_q):
                question=contextual_question('Tác giả',history)
    elif author_query(question):
        books = author_matches(typed_query(original_question, query), search_books(state, query, field='author'))
        selection=selected_title([{'role':'user','content':question}])
        titles=[b for b in search_books(state,selection,field='title') if normalize_catalog(b['title'])==selection] if selection else []
        if books and titles:
            choices=list({b['id']:b for b in titles+books}.values())[:5]
            return {**result('Cụm từ có thể là nhan đề hoặc tên tác giả. Bạn hãy mở Tra cứu tài liệu và chọn “Nhan đề” hoặc “Tác giả” để xác định.','clarify'),
                    'books':choices,'context_query':question}
        books=titles or books
    else:
        bare_norm = normalize_catalog(original_question)
        exact_bare = []
        if (
            not attributes
            and not _EXPLICIT_RECOMMENDATION.search(original_q)
            and bare_norm != normalize_catalog(query)
            and re.match(r'^(?:giao trinh|bai giang|luan van|luan an|khoa luan|do an) \S+', bare_norm)
        ):
            exact_bare = [
                b for b in search_local(state.db, bare_norm, field='title', fuzzy=False)
                if normalize_catalog(b['title']) == bare_norm
            ]
        if exact_bare:
            books = exact_bare
        elif attributes:
            books,semantic_status=search_books_with_status(state,query)
        else:
            asked=typed_query(original_question,query) or query
            books,semantic_status,near=search_topic(state,asked)
            books=nearest(asked,books,near)
            books=exact_titles_first(state,asked,subject_first(query, periodicals_last(original_question, books)),original_question)
    attribute=direct[0] if direct else (book_attribute(intent_q) or (attributes[0] if attributes else None) or ('shelf' if asks_ddc else None))
    if direct and attribute not in attributes:
        attributes=[attribute,*attributes]
    if direct and not edited_book and len(books)>1:
        choices=books[:5]
        ordinal_labels=('Cuốn thứ nhất','Cuốn thứ hai','Cuốn thứ ba','Cuốn thứ tư','Cuốn thứ năm')
        rows=''.join(f'\n{n}. **{b["title"]}** — {b["author"] or "chưa ghi tác giả"}{", " + b["year"] if b["year"] else ""}' for n,b in enumerate(choices,1))
        return {**result(f'Danh mục có {len(books)} biểu ghi khớp nhan đề bạn hỏi:\n{rows}\n\nBạn chọn theo thứ tự, ví dụ “Cuốn thứ hai”, để xem đúng ấn bản.',
                         'clarify',sources=[{'title':b['title'],'url':b['url'],'checked_at':b['checked_at']} for b in choices],
                         suggestions=list(ordinal_labels[:min(len(choices),3)]),
                         mode='catalog'),'books':choices,'context_query':question}
    if history and book_followup(original_q) and attribute:
        selection=selected_title(history)
        exact=[b for b in books if normalize_catalog(b['title'])==selection]
        if exact:
            books=exact
    if attribute == 'summary' and len(books) > 1 and not (selected_book or direct or edited_book):
        from .advanced_search import unique_topic_match
        match = unique_topic_match(original_question, books)
        if match:
            books = [match]
    quantity = re.search(r'\b(?:tim|goi y|liet ke|gioi thieu) (?:giup )?(?:(?:em|toi|minh) )?([1-5]) (?:cuon|quyen|sach|tai lieu)\b', original_q)
    if not attributes and not recommendation:
        books=without_strays(typed_query(original_question,query),books)
        if not structured and re.search(r'\bgiao trinh\b', original_q):
            # Promote only textbooks whose title actually names the subject.
            topic = typed_query(original_question, query) or query
            books = sorted(books, key=lambda b: not (normalize_catalog(b['title']).startswith('giao trinh ')
                           and names_topic(topic, [{'title': b['title']}])))
    total=len(books)
    limit=int(quantity[1]) if quantity else 5
    books=books[:limit]
    if books:
        answer=listing_answer(books,total)
        topic=typed_query(original_question,query)
        if not attributes and not recommendation and len(topic.split())<=12 and not names_topic(topic,books):
            books=with_a_shared_word(topic,closest_books(state,topic,books,limit))
            if not books:
                return nothing_found(original_question, question)
            answer=nearest_answer(topic,books)
        else:
            answer+=origin_note(topic)
        status='answered'
        answer_sources=[]
        if recommendation and not recommendation['named']:
            books=with_a_shared_word(recommendation['asked'],closest_books(state,recommendation['asked'],books,limit))
            if not books:
                return nothing_found(original_question, question)
            answer=nearest_answer(recommendation['asked'],books)
        elif recommendation:
            answer=f'Mình gợi ý {len(books)} tài liệu dưới đây. Bạn có thể mở từng nhan đề để xem nội dung trước khi chọn.'
            if recommendation['level_unconfirmed']:
                answer+=' Thông tin hiện có chưa xác nhận mức độ bạn yêu cầu. Đây là các tài liệu cùng chủ đề; bạn nên xem mô tả để chọn cuốn phù hợp với kiến thức nền.'
                status='clarify'
        if attribute=='availability' or 'availability' in attributes or (borrowing and natural):
            if len(attributes)>1:
                return {**result('Bạn đang hỏi tình trạng còn sách và thông tin biểu ghi. Hãy hỏi riêng từng phần để mình kiểm tra đúng nguồn và thời điểm.','clarify'),'books':books,'context_query':question}
            local_checked=[]
            managed_ids=set()
            if getattr(state.settings,'circulation',False):
                print_ids=[b['id'] for b in books if isinstance(b.get('id'),int) and b.get('kind')!='digital']
                with state.db() as db:
                    managed_ids=locally_managed_book_ids(db,print_ids)
                    for book in books:
                        if isinstance(book.get('id'),int) and book['id'] in managed_ids:
                            circ=build_book_circulation(db,book,state.settings,user['id'] if user else None)
                            book['circulation']=circ
                            local_checked.append((book,circ))
            if all(b['kind']=='digital' for b in books):
                if len(books)==1:
                    answer=(f"“{books[0]['title']}” là tài liệu số (không phải sách in mượn bản giấy tại quầy). "
                            'Bạn có thể mở liên kết nguồn gốc bên dưới để xem thông tin và điều kiện truy cập trực tuyến.')
                else:
                    answer=('Các biểu ghi phù hợp dưới đây đều là tài liệu số (không phải sách in mượn bản giấy tại quầy). '
                            'Bạn có thể mở liên kết nguồn gốc của từng tài liệu để xem điều kiện truy cập trực tuyến.')
                status='answered'
            else:
                lines=[]
                for book,circ in local_checked:
                    if circ['read_on_site']:
                        lines.append(f"• {book['title']}: Chỉ đọc tại thư viện, không cho mượn về.")
                        continue
                    lines.append(f"• {book['title']}: Hệ thống thư viện hiện còn {circ['available']}/{circ['total_copies']} bản (đang theo dõi mượn trả tại cơ sở dữ liệu web).")
                on_site = [b['title'] for b in books if b.get('id') not in managed_ids and reads_on_site(b)]
                lines += [f'• {title}: Chỉ đọc tại thư viện, không cho mượn về.' for title in on_site]
                unknown = [b['title'] for b in books
                           if b['kind'] != 'digital' and b.get('id') not in managed_ids and not reads_on_site(b)]
                for title in unknown:
                    lines.append(f'• {title}: Website chưa có số bản được kiểm kê nên mình không chắc sách còn trên kệ.')
                if unknown and getattr(state.settings,'circulation',False):
                    lines.append('\nBạn vẫn đăng ký mượn được trên website. Thủ thư kiểm tra bản sách trên kệ khi giao.')
                answer='\n'.join(lines)
                status='needs_confirmation' if unknown else 'answered'
            if re.search(r'\b(huong dan|qua trinh|quy trinh|cach)\b',original_q) and re.search(r'\bdang k[iy] muon\b',original_q):
                answer+='\n\nĐăng ký mượn: đăng nhập trên website, chọn tài liệu giấy trong Tra cứu tài liệu rồi xác nhận đăng ký. Chatbot chưa gửi giao dịch thay bạn.'
        elif ((selected_book and attribute) or direct or attribute in ('summary','audience')
              or (history and book_followup(original_q) and attribute)
              or (len(books)==1 and attributes and metadata_requested)):
            if len(books)>1:
                if edited_book:
                    return {**result('Mình tìm thấy nhiều biểu ghi cùng nhan đề và chủ biên. Bạn có thể đối chiếu năm xuất bản của từng bản bên dưới.','clarify',mode='catalog'),'books':books,'context_query':question}
                return {**result('Có nhiều tài liệu trong ngữ cảnh. Bạn vui lòng chọn nhan đề cụ thể.','clarify',suggestions=['Tìm sách '+b['title'] for b in books[:3]]),'books':books,'context_query':question}
            if 'summary' in attributes and re.search(r'\bthong tin\b', intent_q):
                attributes=list(dict.fromkeys([*available_metadata_fields(books[0]),*attributes]))
            answer,status,answer_sources=book_metadata(books[0],attributes)
            if (attributes == ['summary'] and description_content(books[0])
                    and re.search(r'\b(?:chi |dua |dua hoan toan )?(?:theo|tren) (?:phan )?mo ta\b', original_q)):
                status = 'answered'
        suggestions=[]
        if not recommendation and not attributes and not selected_book and len(books)>1:
            suggestions=['Cuốn nào mới nhất?',*borrow_suggestions(state,books)]
        if recommendation and not attribute and not (borrowing and natural):
            if not recommendation['level']:
                suggestions.append('Em mới học')
            if books[0].get('marc',{}).get('summary'):
                suggestions.append('Tóm tắt cuốn đầu tiên')
        return {**result(answer,status,sources=answer_sources or [{'title':b['title'],'url':b['url'],
                         'checked_at':b['checked_at']} for b in books],
                         suggestions=suggestions,
                         mode='catalog_ai' if recommendation and recommendation['used_model'] else 'catalog'),
                'books':books,'context_query':question,'list_book_ids':list_book_ids if selected_book else []}
    if edited_book:
        return result('Mình chưa tìm thấy biểu ghi khớp cả nhan đề và chủ biên. Bạn thử rút gọn nhan đề hoặc kiểm tra tên chủ biên nhé.', 'not_found', mode='catalog')
    if semantic_status:
        notice='Phần tìm theo nội dung đang chuẩn bị.' if semantic_status=='preparing' else 'Phần tìm theo nội dung tạm thời chưa sẵn sàng.'
        return {**result('Chưa thấy kết quả theo từ khóa. '+notice+' Bạn có thể thử lại hoặc đổi từ khóa.',
                         'needs_confirmation',
                         suggestions=[original_question],mode='catalog'),'books':[],'context_query':question}
    return _suggest_guide(ctx, nothing_found(original_question, question))


def _campus_capacity(ctx, location):
    """Resolve totals from branch-specific facilities, never live availability."""
    q = ctx.intent_q
    if (ctx.history or ctx.question != ctx.unquoted or ctx.book_id or ctx.raw_opac_id
            or (location and location['status'] != 'answered')
            or not re.search(r'\b(?:suc chua|chua (?:\w+ )?(?:\d+|bao nhieu) nguoi|'
                             r'(?:bao nhieu|bn|tong(?: cong)?|so(?: luong)?|may) (?:\w+ )?'
                             r'(?:ghe(?: ngoi)?|cho ngoi|may tinh|may noi mang))\b', q)
            or re.search(r'\b(?:trong|con|dat|giu|gio|phat|phi|gia han|muon|tai khoan|mat khau)\b', q)
            or OUTSIDE_TASK.search(q) or NON_LIBRARY_SERVICE.search(q) or presses_for_a_figure(q)):
        return None
    branches = requested_campuses(q)
    if not branches:
        return None
    rows = ctx.published_rows()
    selected = []
    equipment = bool(re.search(r'\bmay (?:tinh|noi mang)\b', q))
    for branch in sorted(branches):
        matches = [row for row in rows if row['category'] == 'facilities'
                   and requested_campuses(normalize(row['question'])) == {branch}
                   and re.search(r'\b(?:cho ngoi|may tinh)\b', normalize(row['question']))]
        if (len(matches) != 1 or not matches[0].get('source_url')
                or (equipment and 'may tinh' not in normalize(matches[0]['answer']))
                or matches[0]['status'] not in ('needs_confirmation', 'verified', 'reviewed_public')):
            return None
        selected.append(matches[0])
    reply = reviewed_reply(selected)
    if location:
        return result(location['answer'] + '\n\n' + reply['answer'], reply['status'],
                      location['sources'] + reply['sources'])
    return reply


def _service_rules_reply(ctx, index_rows, q):
    """Answer service questions that must point at one particular guide."""
    depth = ctx.depth
    book_id = ctx.book_id
    callback = ctx.callback
    intent_q = ctx.intent_q
    original_question = ctx.original_question
    question = ctx.question
    raw_opac_id = ctx.raw_opac_id
    state = ctx.state
    unquoted = ctx.unquoted
    user = ctx.user
    if (re.search(r'\bmuon (?:duoc )?\d+ (?:cuon|quyen|sach|tai lieu)\b', intent_q)
            and re.search(r'\b\d+ (?:ngay|tuan|thang)\b', intent_q)):
        policies = [r for r in index_rows if r['category'] == 'policy' and r['status'] == 'verified'
                    and 'muon' in normalize(r['answer'])]
        return result(
            'Mình chưa thể xác nhận đồng thời số cuốn và thời hạn bạn nêu. '
            'Hãy hỏi quầy mượn–trả về hạn mức của thẻ. Với sách đã mượn, xem hạn trả từng cuốn trong Trang cá nhân trên OPAC.',
            'needs_confirmation', [source(r) for r in policies[:2]])
    if (re.search(r'\b(?:bai bao|tap chi) (?:khoa hoc|hoc thuat|nghien cuu)\b', intent_q)
            and re.search(r'\b(?:nguon nao|o dau|co so du lieu nao|trang nao)\b', intent_q)):
        language = re.search(r'\btieng \w+\b', intent_q)
        if language:
            specific = [r for r in index_rows if r['category'] in ('resources', 'web_resources')
                        and language[0] in normalize(r['question'])
                        and re.search(r'\b(?:tap chi|bai bao)\b', normalize(r['question']))]
            if (len(specific) == 1 and specific[0].get('source_url')
                    and specific[0]['status'] in ('verified', 'reviewed_public')):
                return reviewed_reply(specific)
        guides = [r for r in index_rows if r['category'] == 'resources'
                  and r['status'] in ('verified','reviewed_public')
                  and re.search(r'\b(?:doaj|proquest)\b', normalize(r['answer']))
                  and re.search(r'\b(?:tap chi|bai bao)\b', normalize(r['answer']))]
        if guides:
            guide = min(guides, key=lambda r: ('doaj' not in normalize(r['answer']), len(r['answer'])))
            return result(guide['answer'], sources=[source(guide)])
    if re.search(r'\b(?:doab|doaj)\b',intent_q) and re.search(r'\b(?:dang lai|chia se|dung lai|tai su dung|giay phep|ban quyen)\b',intent_q):
        guide=next((row for row in index_rows if row['category']=='resources'
                    and {'doab','doaj'}<={normalize(word) for word in row['keywords']}
                    and 'giay phep' in normalize(row['answer'])),None)
        if guide:
            status='needs_confirmation' if guide['status']=='needs_confirmation' else 'answered'
            return result(guide['answer'],status,[source(guide)])
        return result('Hãy xem giấy phép đi kèm tài liệu trước khi đăng lại. Mình chưa có hướng dẫn của thư viện để đối chiếu cho nguồn bạn hỏi.','needs_confirmation')
    if (
        re.search(r'\b(?:sdt|so dien thoai|dien thoai|hotline)\b', intent_q)
        and re.search(r'\b(?:thu vien|uth|lic)\b', intent_q)
    ):
        contact_rows = [
            row for row in index_rows
            if (row['category'] == 'hours_contact' or (row['category'] == 'support' and 'lien he' in normalize(row['question'])))
            and row['status'] in ('reviewed_public', 'verified')
        ]
        if contact_rows:
            return result('\n\n'.join(row['answer'] for row in contact_rows), 'answered', [source(row) for row in contact_rows])
    if re.search(r'\bluu chieu\b|\bnop (?:luan van|luan an|khoa luan|do an)\b', intent_q):
        contact = next((r for r in index_rows if r['category'] == 'support' and 'lien he' in normalize(r['question'])), None)
        return result(
            'Mình chưa có hướng dẫn chi tiết đã xác nhận về thủ tục nộp lưu chiểu luận văn/khóa luận. '
            'Bạn hãy liên hệ trực tiếp thư viện UTH để được hướng dẫn quy trình hiện hành.',
            'needs_confirmation',
            [source(contact)] if contact else [],
        )
    if re.search(r'\b(?:lam sao|cach|xem|biet)\b', intent_q) and re.search(r'\b(?:het han|han tra)\b', intent_q) and re.search(r'\b(?:sach|tai lieu)\b', intent_q) and re.search(r'\b(?:toi|minh|em|dang muon)\b', intent_q):
        own_opac = next((r for r in index_rows if r['category'] == 'opac' and 'dang muon' in normalize(r['question'])), None)
        if own_opac:
            return result(own_opac['answer'], 'answered', [source(own_opac)])
    rows = [row for row in index_rows if row['category'] not in ('hours','hours_reference','hours_contact','interlibrary')]
    loan_item=r'(?:sach|tai lieu|(?:cuon|quyen)(?: sach)? (?:nay|do|ay)|(?:cuon|quyen) sach)'
    lost_book=re.search(r'\b(?:lam |danh )?mat '+loan_item+r'\b',intent_q)
    damaged_book=re.search(r'\b(?:lam )?hong '+loan_item+r'\b',intent_q)
    return_book=re.search(r'\btra '+loan_item+r'\b',intent_q)
    # In OPAC instructions, unaccented "tra" can mean "tra cứu" (look up).
    if (return_book and not ctx.history and not depth and not book_id and not raw_opac_id and question == unquoted
            and re.search(r'\bopac\b', intent_q)
            and re.search(r'\b(?:cach|huong dan) tra (?:sach|tai lieu)\b', intent_q)
            and not re.search(r'\btrả\b', question, re.IGNORECASE)
            and not re.search(r'\b(?:quay|muon|tre|han|phi|phat|mat|hong|da tra)\b', intent_q)):
        lookup = re.sub(r'\btra(?=\s+(?:sách|sach|tài liệu|tai lieu)\b)', 'tra cứu', question, count=1, flags=re.IGNORECASE)
        if lookup != question:
            return answer_question(state, lookup, on_stage=callback, user=user, _depth=depth + 1)
    late_return=return_book and re.search(r'\b(?:tre|muon|qua han)\b',intent_q[return_book.end():])
    return_procedure=return_book and re.search(r'\b(?:quay|can lam gi|lam the nao|lam sao|thu tuc|quy trinh|cach tra|tra o dau|co so khac)\b',intent_q)
    return_fee=return_procedure and re.search(r'\b(?:phi|'+PENALTY_WORD+r'|bao nhieu tien)\b',intent_q)
    on_website = getattr(state.settings, 'circulation', False) and depth < 2 and book_id is None and not raw_opac_id and question == unquoted
    if on_website and not presses_for_a_figure(intent_q) and not re.search(r'\b(?:opac|dat cho|dang ky muon|co so|gia han (?:the|tai khoan))\b', intent_q):
        # The guide entries below describe the counter from before this website kept loans.
        handled = ('Làm mất sách thư viện thì phải làm sao?' if lost_book else 'Làm hỏng sách thì đền thế nào?' if damaged_book
                   else 'Trả sách trễ thì sao?' if late_return else 'Trả sách ở đâu?' if return_book and not return_fee
                   else 'Gia hạn sách thế nào?' if re.search(r'\bgia han\b', intent_q) else None)
        if handled and normalize(handled) != normalize(original_question):
            return answer_question(state, handled, on_stage=callback, user=user, _depth=depth + 1)
    if lost_book or damaged_book or (return_book and (return_procedure or not re.search(r'\b(phi|'+PENALTY_WORD+r'|han tra|khi nao tra|bao gio tra|tra khi nao|tra bao gio|bao nhieu tien)\b',intent_q))):
        categories=('fees',) if lost_book or damaged_book else ('borrowing_guide','fees') if late_return or return_fee else ('borrowing_guide',)
        references=[source(row) for category in categories if (row:=next((r for r in rows if r['category']==category),None))]
        if lost_book or damaged_book:
            condition='bị mất' if lost_book else 'bị hỏng'
            answer=f'Hãy báo thư viện về tài liệu {condition}. Gửi kèm nhan đề hoặc mã tài liệu nếu có để thủ thư kiểm tra khoản mượn và hướng dẫn cách xử lý, kể cả bồi hoàn nếu áp dụng.'
        else:
            answer='Hãy liên hệ quầy mượn–trả để xác nhận nơi nhận sách rồi mang theo tài liệu cần trả. Sau đó, kiểm tra khoản mượn trong Trang cá nhân OPAC hoặc nhờ thủ thư xác nhận đã ghi trả.'
            if re.search(r'\b(?:co so khac|khac co so)\b',intent_q) or len(requested_campuses(intent_q) or ())>1:
                answer='Mình chưa xác nhận được bạn có thể trả ở cơ sở khác. '+answer
            if late_return or return_fee:
                answer+=' Nếu sách đã quá hạn, hỏi thủ thư cách xử lý và mức phí áp dụng cho khoản mượn của bạn.'
        return result(answer,'needs_confirmation',references)
    if re.search(r'\b(?:mat|quen|khong co) the (?:sinh vien|ban doc|thu vien)\b',intent_q):
        guide=next((row for row in rows if row['category']=='borrowing_guide'),None)
        contact=next((row for row in rows if row['category']=='support' and 'lien he' in normalize(row['question'])),None)
        refs=[source(r) for r in (guide,contact) if r]
        if re.search(r'\bmat the\b', intent_q):
            return result('**Bạn báo ngay cho thủ thư LIC UTH** để nhờ kiểm tra và hướng dẫn khóa quyền mượn. '
                          'Mình không thể khóa thẻ qua chat. Khi mượn sách, bạn cần xuất trình thẻ bạn đọc. Với thẻ sinh viên, bạn hỏi thêm trường về thủ tục khóa và cấp lại thẻ.\n\n'
                          + CONTACT_LINES, 'needs_confirmation', refs)
        return result('Khi mượn sách và sử dụng dịch vụ thư viện, thư viện yêu cầu xuất trình thẻ bạn đọc. Nếu bạn mất hoặc quên thẻ, hãy hỏi thủ thư trước khi đến xem có thể dùng giấy tờ thay thế hay cần cấp lại thẻ.',
                      'needs_confirmation',refs)
    if re.search(r'\b(?:lam|cap|dang ky) the (?:thu vien|ban doc)\b',intent_q):
        contact=next((row for row in rows if row['category']=='support' and 'lien he' in normalize(row['question'])),None)
        return result('Mình chưa có thông tin xác nhận về phí và thủ tục làm hoặc cấp lại thẻ thư viện. Bạn liên hệ thư viện để được hướng dẫn:\n' + CONTACT_LINES,
                      'needs_confirmation',[source(contact)] if contact else [])
    if re.search(r'\b(?:nho ban|muon (?:sach|tai lieu) ho|muon ho|bang the cua)\b',intent_q) and re.search(r'\b(?:muon|the)\b',intent_q):
        card_rule=next((row for row in rows if 'the cua ban' in normalize(row['question']) or 'the nguoi khac' in normalize(' '.join(row.get('aliases') or []))),None)
        if card_rule:
            card_status='needs_confirmation' if card_rule['status']=='needs_confirmation' else 'answered'
            return result(card_rule['answer'],card_status,[source(card_rule)])
        guide=next((row for row in rows if row['category']=='borrowing_guide'),None)
        contact=next((row for row in rows if row['category']=='support' and 'lien he' in normalize(row['question'])),None)
        refs=[source(r) for r in (guide,contact) if r]
        return result('Mình chưa có quy định xác nhận riêng về việc nhờ người khác mượn sách hộ hoặc dùng thẻ của bạn đọc khác. Khi mượn tài liệu, thư viện yêu cầu xuất trình thẻ bạn đọc; bạn hãy liên hệ trực tiếp thủ thư để xác nhận quy định áp dụng.',
                      'needs_confirmation',refs)
    if re.search(r'\b(phong hoc|phong doc nhom|dat phong|hoc nhom)\b',q) and re.search(r'\b(giu|dat|dang ky)\b',q) and not rejects_room_booking(intent_q):
        room=[row for row in rows if row['category']=='support' and re.search(r'\b(dat phong|hoc nhom)\b',normalize(row['question']+' '+row['answer']))]
        if room:
            return result('\n\n'.join(row['answer'] for row in room),'needs_confirmation',[source(row) for row in room])
    if 'dang ky muon' in q and re.search(r'\b(gia han|keo dai han)\b',q):
        renewal=[row for row in rows if row['category']=='renewal']
        if renewal:
            return result('\n\n'.join(row['answer'] for row in renewal),'needs_confirmation',[source(row) for row in renewal])
    return None


def _guides_to_search(question, intent_q, q, guidance, rows):
    """Keep the guides that can answer this kind of question, and the wording to rank them with."""
    procedure=is_borrowing_procedure(question)
    password_help=bool(re.search(r'\bquen mat khau\b',q) and re.search(r'\b(opac|thu vien)\b',q))
    renewal_guide=re.fullmatch(
        r'(?:(?:lam sao de|lam the nao de|cach) |(?:(?:toi|minh|em|ban) )?(?:(?:muon|can|co the|co duoc) )?)'
        r'gia han(?: (?:sach|tai lieu|(?:cuon|quyen)(?: sach)?)(?: dang muon| nay| do| ay)?)?'
        r'(?: them (?:(?:\d{1,3}|mot|hai|ba|vai|may) )?(?:ngay|tuan|thang))?'
        r'(?: (?:(?:thi )?(?:lam sao|lam the nao|nhu the nao)|(?:duoc )?khong))?(?: a)?',q)
    computer_service=bool(re.search(r'\b(?:su dung|dung) may tinh\b',q))
    resources_overview=re.fullmatch(
        r'(?:thu vien(?: uth)?|lic(?: uth)?) (?:co|gioi thieu|cung cap) (?:nhung |cac )?'
        r'co so du lieu dien tu nao(?: cho (?:nguoi doc|ban doc|sinh vien))?(?: a)?',q)
    if guidance:
        rows=[r for r in rows if normalize(r['question'])==normalize(guidance)]
    elif procedure:
        at_desk = re.search(r'\b(?:tai|o|ra|den) quay\b', q)
        if not at_desk and re.search(r'\b(opac|online|truc tuyen|dat cho)\b',q):
            rows=[r for r in rows if r['category'] in ('renewal','opac') and any(normalize(k) in ('dang ky muon','dat cho','dat muon') for k in r['keywords'])]
        else:
            rows=[r for r in rows if r['category']=='borrowing_guide']
    elif computer_service:
        rows=[r for r in rows if r['category']=='computers']
    elif password_help:
        rows=[r for r in rows if r['category']=='support']
    elif renewal_guide:
        rows=[r for r in rows if r['category']=='renewal']
    elif re.search(r'\b(?:in tai lieu|in an|may in|photo|photocopy|may photo)\b',intent_q) and not re.search(r'\bsach in\b',intent_q):
        rows=[r for r in rows if not (r['category']=='opac' and 'sach truyen thong' in normalize(r['question']))]
    retrieval_question=guidance or question
    if password_help:
        retrieval_question='Quên mật khẩu OPAC thì làm sao?'
    elif renewal_guide:
        retrieval_question='Tôi muốn gia hạn sách'
    elif resources_overview:
        retrieval_question='Thư viện có những cơ sở dữ liệu điện tử nào?'
    return rows, retrieval_question, procedure, computer_service


def _named_resource_reply(rows, ranked, intent_q):
    """Answer about a database the reader names (ProQuest, STINET...) when the ranking missed it."""
    resource_match=_NAMED_LIBRARY_RESOURCE.search(intent_q)
    top_names_resource = bool(
        ranked and resource_match
        and resource_match[1] in normalize(ranked[0][0]['question'])
    )
    if resource_match and (not ranked or (not top_names_resource and ranked[0][1] < 0.85)):
        term=resource_match[1]
        resource_rows=[
            row for row in rows
            if row['category']=='resources' and (
                term in normalize(' '.join([row['question'], *row['keywords'], row['answer']]))
            )
        ]
        if resource_rows:
            selected_resources=[]
            access_notice=next((r for r in resource_rows if r['status']=='needs_confirmation'
                                and term in normalize(' '.join([r['question'], *r['keywords']]))),None)
            if access_notice:
                selected_resources.append(access_notice)
            elif len(_NAMED_LIBRARY_RESOURCE.findall(intent_q)) == 1:
                specific = supported_guide(intent_q, rows)
                if specific and specific['category'] == 'web_resources' and term in normalize(specific['question']):
                    return reviewed_reply([specific])
            guide_row=next((r for r in resource_rows if r['status'] in ('reviewed_public','verified')
                            and 'huong dan' in normalize(r['title']+' '+r['question'])
                            and r not in selected_resources),None)
            if guide_row and (not selected_resources or re.search(r'\b(huong dan|tai|tai khoan|cach xu ly|quyen truy cap)\b',intent_q)):
                selected_resources.append(guide_row)
            if not selected_resources:
                selected_resources=[resource_rows[0]]
            res_status='needs_confirmation' if any(r['status']=='needs_confirmation' for r in selected_resources) else 'answered'
            return result('\n\n'.join(r['answer'] for r in selected_resources),res_status,[source(r) for r in selected_resources])
    return None


def _with_chat_search(guidance, answer, intent_q):
    """Add how to search inside this chat to the two guides about searching."""
    suggestions = None
    if guidance=='Hướng dẫn tra cứu OPAC':
        examples='\n'.join(f'• Theo {field.lower()}, hãy thử “{example}”.' for field,example in CATALOG_SEARCH_EXAMPLES)
        chat_guide=('Tìm ngay trong chatbot\nNhập nhan đề, tên tác giả hoặc chủ đề vào ô chat rồi gửi.\n'
                    +examples+'\n\nMở nhan đề trong kết quả để xem biểu ghi gốc. Bạn có thể hỏi tiếp “Cuốn thứ nhất xuất bản năm nào?”. '
                    'Nếu chưa thấy tài liệu, thử rút ngắn nhan đề hoặc tìm theo tác giả.')
        opac_guide='Tra cứu trên OPAC\n'+answer
        sections=(opac_guide,chat_guide) if 'opac' in intent_q.split() and 'chatbot' not in intent_q.split() else (chat_guide,opac_guide)
        answer='\n\n'.join(sections)
        suggestions=[example for _,example in CATALOG_SEARCH_EXAMPLES]
    elif guidance=='Tìm tài liệu số và tải ebook thế nào?':
        digital_examples=(
            'Tìm tài liệu số về logistics',
            'Tìm ebook về Python',
            'Tìm luận văn về hàng hải',
        )
        examples='\n'.join(f'• Hãy thử “{example}”.' for example in digital_examples)
        chat_guide=(
            'Truy cập tài liệu điện tử ngay trong chatbot\n'
            'Bạn có thể nhập trực tiếp vào ô chat để tìm tài liệu số, ebook hoặc luận văn:\n'
            +examples+'\n\n'
            'Mở nhan đề trong kết quả (hoặc vào mục Tra cứu tài liệu rồi chọn Tài liệu số) '
            'để xem thông tin và mở liên kết nguồn gốc trên OPAC hoặc Thư viện số DSpace.'
        )
        opac_guide='Tra cứu trực tiếp trên OPAC\n'+answer
        sections=(opac_guide,chat_guide) if 'opac' in intent_q.split() and 'chatbot' not in intent_q.split() else (chat_guide,opac_guide)
        answer='\n\n'.join(sections)
        suggestions=list(digital_examples)
    return answer, suggestions


_ASKS_FEE = re.compile(
    r'\b((?<!chi )(?<!kinh )phi|'+PENALTY_WORD+r'|qua han|tre han|nop (?:chinh xac )?bao nhieu tien|'
    r'overdue (?:fine|fee|penalty|charge)s?|late (?:fine|fee|penalty|charge)s?|'
    r'library (?:fine|fee)s?|(?:fine|fee|penalty) in vnd|(?:fine|fee) per day)\b'
)
_ASKS_LOAN_TERM = re.compile(
    r'\b(thoi han|han tra|thoi gian muon|muon bao lau|bao nhieu ngay|giu sach.*may ngay|'
    r'muon (?:(?:sach|tai lieu|(?:cuon|quyen)(?: \S+){0,4}) )?(?:ve nha )?(?:toi da )?(?:duoc )?(?:may|bao nhieu) ngay|'
    r'muon (?:(?:sach|tai lieu) )?toi da (?:duoc )?(?:may|bao nhieu)|toi da (?:duoc )?(?:may|bao nhieu) (?:cuon|quyen|sach|tai lieu)|'
    r'borrowing (?:limit|quota|period|duration)|loan (?:limit|quota|period|duration|term)|'
    r'max(?:imum)? (?:number of )?books? (?:[a-z]+ ){0,3}(?:can )?borrow|'
    r'how (?:many books?|long) (?:can )?(?:[a-z]+ ){0,3}borrow)\b'
)


def _can_offer_guide(ctx, dead_end=False):
    # A dead end replaces no answer, so sensitive topics are left to the evidence check there.
    q = ctx.intent_q
    return not (ctx.history or ctx.book_id or ctx.raw_opac_id or ctx.question != ctx.unquoted or ctx.depth
            or len(ctx.question) > 300 or '://' in ctx.question or presses_for_a_figure(q)
            or not dead_end and (_asks_sensitive(ctx)
                or re.search(r'\b(?:gia han|mat khau|tai khoan|quy dinh|dat cho|gia ca)\b', q))
            or NON_LIBRARY_SERVICE.search(q) or OUTSIDE_TASK.search(q))


def _asks_sensitive(ctx):
    """Fees, loan terms and opening hours."""
    q = ctx.intent_q
    return bool(_ASKS_FEE.search(q) or _ASKS_LOAN_TERM.search(q) or asks_library_hours(q)
            or re.search(r'\b(?:tiền|tien)\b', ctx.question, re.IGNORECASE))


def _guide_enabled(ctx, dead_end=False):
    return (not ctx.state.settings.testing and os.getenv('ENABLE_VECTORS', 'true').lower() == 'true'
            and hybrid_search_enabled() and not is_preview() and _can_offer_guide(ctx, dead_end)
            and not outside_definition(ctx.question)
            and (dead_end or not re.search(r'\b(?:dat|giu|dang k[iy]) (?:cho|truoc|muon|sach|giu)\b', ctx.intent_q)))


def _tentative_guides(ctx, guides, suggestions=()):
    current = {r['id']: r for r in published_rows(ctx.state.db, ids=[r['id'] for r in guides])}
    if any(current.get(row['id']) != row for row in guides):
        return None
    text = '\n\n'.join(f'**{row["question"]}**\n\n{reader_guide(row)}' for row in guides)
    if any(row['status'] == 'needs_confirmation' for row in guides):
        text += '\n\nBạn hãy xác nhận với thủ thư trước khi áp dụng.'
    return result(CLOSEST_GUIDE + text, 'needs_confirmation', [source(row) for row in guides],
                  suggestions=[s for s in suggestions if all(s != row['question'] for row in guides)])


def _paired_guides(ctx):
    parts = [s.strip() for s in re.split(r'[,;?!\n]+|\s+(?:và|va|với|voi)\s+', ctx.original_question,
                                       flags=re.IGNORECASE) if s.strip()]
    if len(parts) != 2 or not _guide_enabled(ctx) or not library_subject(ctx.intent_q):
        return None
    # Leave mixed lookups and instructions to the catalog clarification path.
    if any(search_guidance(part) for part in parts) and any(is_book_request(part) for part in parts):
        return None
    rows = ctx.published_rows()
    first, second = (corroborated_guide(s, rows) or clause_guide(s, rows) for s in parts)
    if first and second and first['id'] != second['id']:
        # A generic continuation may describe the first topic, not a new need.
        if any(not (tokens(part) & tokens(row['question'])) for part, row in zip(parts, (first, second))):
            return None
        return _tentative_guides(ctx, [first, second])


def _explicit_guides(ctx, reviewed_as_asked):
    """Resolve named editions, multiple campuses or sources before a broad intent takes over."""
    intent_q = ctx.intent_q
    if (not (ctx.history or ctx.book_id or ctx.raw_opac_id or '://' in ctx.question or OUTSIDE_TASK.search(intent_q))
            and ctx.question == ctx.unquoted):
        title = asked_service(ctx.original_question)
        rows = [row for row in ctx.published_rows() if row['question'] == title and row.get('source_url')] if title and not reviewed_as_asked() else []
        if len(rows) == 1:
            return reviewed_reply([{**rows[0], 'answer': reader_guide(rows[0])}])
    if (ctx.history or ctx.depth or ctx.book_id or ctx.raw_opac_id or ctx.question != ctx.unquoted
            or len(ctx.question) > 300 or '://' in ctx.question or _ASKS_FEE.search(intent_q)
            or NON_LIBRARY_SERVICE.search(intent_q) or OUTSIDE_TASK.search(intent_q)
            or own_question(ctx.original_question) or OWN_LOANS_QUERY.fullmatch(circulation_intent_text(ctx.question))):
        return None
    # Do not infer today's hours from a document with an explicit edition year.
    years = set(re.findall(r'\b(?:19|20)\d{2}\b', intent_q))
    if (len(years) == 1 and (library_subject(intent_q) or asks_library_hours(intent_q)
                             or re.search(r'\b(?:thu [2-7]|chu nhat|ngay le)\b', intent_q))
            and re.search(r'\b(?:huong dan|van ban)\b', intent_q)
            and re.search(r'\b(?:gio|lich|phuc vu|mo cua|dong cua)\b', intent_q)):
        dated = [row for row in ctx.published_rows() if row['category'] == 'hours_reference'
                 and row.get('source_url') and years <= set(normalize(row['question']).split())]
        if len(dated) == 1:
            return reviewed_reply(dated)
    if re.search(r'\b(?:ghe|cho ngoi|may tinh)\b', intent_q) and len(requested_campuses(intent_q) or ()) > 1:
        capacity = _campus_capacity(ctx, None)
        if capacity:
            return capacity
    paired = _paired_guides(ctx)
    if paired:
        return paired
    names = set(_NAMED_LIBRARY_RESOURCE.findall(intent_q))
    if (len(names) > 1 and _guide_enabled(ctx) and not reviewed_as_asked()
            and len(guide_parts(ctx.question)) == 1 and ',' not in ctx.question):
        shared = [r for r in ctx.published_rows() if r['category'] in ('resources', 'web_resources')
                  and r['status'] in ('verified', 'reviewed_public') and r.get('source_url')
                  and names <= set(_NAMED_LIBRARY_RESOURCE.findall(normalize(r['answer'])))]
        if 1 <= len(shared) <= 2:
            return _tentative_guides(ctx, shared)
    return None


def _check_routed_guide(ctx, reply, retrieval=None):
    """Reconsider a single general FAQ only, preserving actions and policy replies."""
    if (reply['mode'] != 'faq' or reply['status'] not in ('answered', 'needs_confirmation')
            or len(reply['sources']) != 1 or reply.get('books') or reply.get('circulation_action')
            or reply['answer'].startswith(CLOSEST_GUIDE) or not _guide_enabled(ctx)
            or not library_subject(ctx.intent_q) or is_book_request(ctx.original_question)
            or own_question(ctx.original_question) or OWN_LOANS_QUERY.fullmatch(circulation_intent_text(ctx.question))):
        return reply
    rows = ctx.published_rows()
    ref = reply['sources'][0]
    if not ref.get('excerpt') or not ref.get('review'):
        return reply
    row = corroborated_guide(ctx.original_question, rows, retrieval, previous=reply['answer'])
    if not row or source(row) == ref:
        return reply
    return _tentative_guides(ctx, [row], reply['suggestions']) or reply


# At a dead end these words must also be in the guide: a map guide says nothing about its fee.
_NEEDS_OWN_GUIDE = re.compile(r'\b(?:phi|tien|gia han|mat khau|tai khoan|quy dinh|gio|lich|mo cua|'
                              r'dat cho|dat truoc|dang k[iy])\b')


def _suggest_guide(ctx, fallback, retrieval=None):
    """Only replace generic dead ends, never a search result, action or follow-up."""
    state, q = ctx.state, ctx.intent_q
    if not _guide_enabled(ctx, dead_end=True):
        return fallback
    no_books = fallback['mode'] in ('catalog', 'circulation')
    if no_books and (fallback['status'] != 'not_found' or re.search(
            r'\b(?:tim|tra cuu|goi y|tac gia|nhan de|isbn|sach ve|tai lieu ve)\b', q)):
        return fallback
    rows = ctx.published_rows()
    if retrieval is None:
        retrieval = retrieve_knowledge(ctx.question, rows, state.vectors)
    own = own_question(ctx.original_question)
    if no_books or _asks_sensitive(ctx):
        # The words may name a missing book or press for a rule. Only a guide that both searches put first may be offered.
        row = None if own else corroborated_guide(ctx.original_question, rows, retrieval, strict=True)
    else:
        row = closest_guide(ctx.question, rows, retrieval, fallback['suggestions'])
        if not row and not own and not is_book_request(ctx.original_question) and library_subject(q):
            row = corroborated_guide(ctx.original_question, rows, retrieval)
    if not row:
        return fallback
    text = normalize(' '.join((row['question'], *row['aliases'], *row['keywords'], row['answer'])))
    if any(word not in text for word in _NEEDS_OWN_GUIDE.findall(q)):
        return fallback
    # Outside the usual library vocabulary, require an explicit indexed term.
    if (not library_subject(q) and not re.search(r'\b(?:hoc lieu|muc luc|tim nang cao|tap chi|bai bao)\b', q)
            and not any(tokens(k) & tokens(q) for k in row['keywords'])):
        return fallback
    return _tentative_guides(ctx, [row], fallback['suggestions']) or fallback


def _specific_guides(ctx, rows, anchor=None):
    """Use a specific published guide only when each clause has its own support."""
    q = ctx.intent_q
    if not _can_offer_guide(ctx):
        return None
    if not (library_subject(q) or re.search(r'\b(?:tap chi|bai bao|muc luc)\b', q)):
        return None
    parts = [s for s in re.split(r'[,;?!\n]+|\s+(?:và|va|với lại|voi lai)\s+',
                                 ctx.question, flags=re.IGNORECASE) if s.strip()]
    if len(parts) != (2 if anchor else 1):
        return None
    guides = [supported_guide(part, rows) for part in parts]
    if None in guides or (anchor and (anchor not in guides or guides[0] == guides[1])):
        return None
    return guide_reply(guides)


def _knowledge_reply(
    ctx, *, asks_return_date, computer_service, guidance, index_rows, procedure, q, retrieval_question, rows,
):
    """Answer from the published guides and rules, by keyword, by meaning, then by the model."""
    depth = ctx.depth
    book_id = ctx.book_id
    callback = ctx.callback
    emit_stage = ctx.emit_stage
    history = ctx.history
    intent_q = ctx.intent_q
    original_question = ctx.original_question
    question = ctx.question
    raw_opac_id = ctx.raw_opac_id
    state = ctx.state
    unquoted = ctx.unquoted
    user = ctx.user
    if procedure and not rows and intent_q == 'muon sach can mang gi':
        # Some installations only have the website's own pickup instructions.
        return answer_question(state, 'Mượn sách trên website thế nào?', user=user, _depth=depth + 1)
    ranked = keyword_search(retrieval_question, rows)
    lexical_ranked=ranked
    # From here on only the guide's own ranking is left. A wording the phrasebook knows is surer than that.
    close = (nearest_question.nearest(state, original_question) if depth < 2 and book_id is None and not raw_opac_id and not guidance and question == unquoted
             and question.count('?') < 2 and (not ranked or ranked[0][1] < 0.85) else [])
    meant = nearest_question.same_question(close)
    if meant and normalize(meant) != normalize(original_question):
        return answer_question(state, meant, history, on_stage=callback, user=user, _depth=depth + 1)
    if (book_id is None and not raw_opac_id and not guidance and not procedure and not history and question == unquoted
            and (not ranked or ranked[0][1] < 0.5)):
        listing = bare_topic_reply(state, original_question) or _as_book_search(state, original_question, user, depth)
        if listing:
            return listing
    likely = None if history else nearest_question.clear_question(close)
    if likely and normalize(likely) != normalize(original_question):
        return nearest_question.understood(answer_question(state, likely, on_stage=callback, user=user, _depth=depth + 1), likely, close)
    if nearest_question.outside(close):
        return library_redirect(question, out_of_scope=True)
    asks_fee = bool(_ASKS_FEE.search(q))
    asks_loan_term = bool(_ASKS_LOAN_TERM.search(q))
    english_policy_subject = (asks_fee or asks_loan_term) and bool(re.search(r'\b(?:uth|library|books?)\b', q))
    if history and not ranked and book_id is None and not raw_opac_id and not guidance and not procedure and question == unquoted:
        # "Logistics" after a list of marketing books is the next subject.
        listing = bare_topic_reply(state, original_question)
        if listing:
            return listing
    if not ranked and not procedure and not english_policy_subject and not library_question(question,history):
        # Nothing else reads the message, so a longer one may be a subject as well: "excel nâng cao cho kế toán".
        listing = None if book_id is not None or raw_opac_id or guidance or question != unquoted else _as_book_search(state, original_question, user, depth, longest=12)
        return listing or _specific_guides(ctx, rows) or _suggest_guide(ctx, library_redirect(question))
    if not ranked and not procedure and not english_policy_subject and (
        not library_subject(question) or HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(normalized_clock_query(question))
    ):
        fallback = result('Bạn đang hỏi tiếp về dịch vụ thư viện nào, ở cơ sở và ngày nào? Mình cần thông tin cụ thể để đối chiếu nguồn, chưa thể xác nhận từ câu hỏi ngắn này.', 'clarify',suggestions=SUGGESTIONS)
        return _suggest_guide(ctx, fallback)
    if procedure:
        asks_loan_term = asks_loan_term or asks_return_date or bool(re.search(r'\bbao lau\b', q))
    asks_renewal = bool(re.search(r'\b(?:(?:co|duoc) gia han|gia han (?:duoc |toi da )?(?:may lan|bao nhieu|bao lau))\b',q))
    policy_query = asks_fee or asks_loan_term or bool(re.search(r'\b(mo cua|dong cua)\b',q))
    if asks_fee and asks_loan_term:
        uncertain=[row for row in rows if row['status']=='needs_confirmation' and (row['category']=='fees' or row['category']=='policy' and re.search(r'\b(muon|han tra)\b',normalize(row['question']+' '+row['answer'])))]
        if uncertain:
            return result('\n\n'.join(row['answer'] for row in uncertain),'needs_confirmation',[source(row) for row in uncertain])
    sensitive = bool(guidance) or procedure or computer_service or policy_query or bool(re.search(r'\b(gia han|mat khau)\b',q))
    # The index does not hold an entry staff are still trying out.
    vectors=state.vectors if os.getenv('ENABLE_VECTORS','true').lower()=='true' and not state.settings.testing and not sensitive and not is_preview() else None
    direct_guide = (not sensitive and not history and len(guide_parts(question)) == 1
                    and find_direct_guide(retrieval_question, lexical_ranked))
    if direct_guide:
        retrieval = {'ranked': lexical_ranked, 'method': 'keyword', 'degraded': False}
    elif (procedure or computer_service) and len(rows)==1:
        # A reviewed service category is stronger than shared words about books/accounts.
        retrieval={'ranked':[(rows[0],1)],'method':'keyword', 'degraded': False}
    elif vectors is None:
        retrieval=retrieve_knowledge(retrieval_question,rows)
    else:
        retrieval=retrieve_knowledge(retrieval_question,rows,vectors,index_rows=index_rows)
    tracker = getattr(state, 'retrieval_metrics', None)
    if tracker is not None and hasattr(tracker, 'record_knowledge'):
        tracker.record_knowledge(retrieval.get('method', 'none'), degraded=bool(retrieval.get('degraded')))
    # Extra evidence can improve suggestions and grounded generation. Keep the
    # original scores and runner-up for ambiguity, conflicts and direct answers.
    evidence_ranked = retrieval['ranked']
    ranked = retrieval.get('decision_ranked', evidence_ranked)
    semantic=retrieval['method'] in ('hybrid','semantic')
    if (
        ranked
        and not lexical_ranked
        and not semantic
        and ranked[0][0]['category'] == 'computers'
        and not re.search(r'\b(?:may tinh|internet|wifi|laptop|pc|may tram|truy cap mang|mang internet|mang wifi)\b', intent_q)
    ):
        ranked = [pair for pair in ranked if pair[0]['category'] != 'computers']
        evidence_ranked = [pair for pair in evidence_ranked if pair[0]['category'] != 'computers']
    extra_sources = None
    if not sensitive and (question.count('?') >= 2 or ';' in question):
        from .multi_source import joint_answer
        extra_sources = joint_answer(question, rows, ranked)
        if not ranked and extra_sources and len(extra_sources)>1:
            return result('\n\n'.join(row['answer'] for row in extra_sources),
                          sources=[source(row) for row in extra_sources])
    if not sensitive and not guidance and not procedure:
        reply = _named_resource_reply(rows, ranked, intent_q)
        if reply:
            return _check_routed_guide(ctx, reply, retrieval)
    if not ranked:
        if policy_query and not procedure:
            return {**result('Mình chưa có thông tin hiện hành đã được thư viện xác nhận cho nội dung này. Vui lòng xác nhận với thư viện trước khi áp dụng lịch, phí hoặc thời hạn; mình không tự suy ra từ tài liệu cũ.', 'needs_confirmation'), 'unsure': 'policy'}
        return {**result('Mình chưa tìm được thông tin đủ căn cứ cho câu hỏi này. Bạn có thể hỏi rõ tên dịch vụ, cơ sở hoặc cách tra cứu cần hỗ trợ.', 'not_found',suggestions=SUGGESTIONS), 'unsure': 'service'}
    top, score = ranked[0]
    conflicts = [other for other, _ in ranked[1:]
                 if normalize(other['question']) == normalize(top['question'])
                 and ' '.join(other['answer'].split()) != ' '.join(top['answer'].split())]
    if conflicts and conflicts[0]['category'] != top['category']:
        return result('Bạn muốn tìm hiểu dịch vụ nào? Hãy cho biết thêm mục đích sử dụng.', 'clarify',
                      suggestions=[top['title'], conflicts[0]['title']])
    if conflicts:
        return result('Các nguồn đang có câu trả lời khác nhau cho cùng câu hỏi. Vui lòng xác nhận với thủ thư.',
                      'needs_confirmation', [source(top), source(conflicts[0])])
    if policy_query and not procedure and not (top['status']=='verified' and top.get('verified_by') and top.get('valid_from') and top.get('valid_until')):
        policy_sources = [source(top)]
        # A directly matching FAQ is useful context even if filed under another
        # category. It still cannot establish current policy without verification.
        if (top['category'] not in ('hours', 'fees', 'policy', 'renewal')
                and normalize(top['question']) != normalize(question)):
            expected_cats = ('fees',) if asks_fee else ('policy',) if asks_loan_term else ()
            policy_sources = [
                source(row) for row in rows
                if row['category'] in expected_cats and (
                    row['category'] == 'fees'
                    or re.search(r'\b(muon|han tra)\b', normalize(row['question'] + ' ' + row['answer']))
                )
            ][:2]
        return {**result('Mình chưa có thông tin hiện hành đã được thư viện xác nhận cho nội dung này. Vui lòng xác nhận với thư viện trước khi áp dụng lịch, phí hoặc thời hạn; mình không tự suy ra từ tài liệu cũ.',
                         'needs_confirmation',policy_sources), 'unsure': 'policy'}
    # Cosine similarity and lexical intent scores have different scales.
    ambiguity_ranked=lexical_ranked if semantic and lexical_ranked and lexical_ranked[0][0]['id']==top['id'] else ranked
    multipart=not sensitive and (question.count('?')>=2 or bool(re.search(r'\b(dong thoi|va neu|va neu muon)\b',q)))
    if len(ambiguity_ranked)>1 and ambiguity_ranked[0][1]<1 and ambiguity_ranked[1][1]>=ambiguity_ranked[0][1]-0.08 and ambiguity_ranked[1][0]['category']!=top['category']:
        combined=[row for row,_ in ranked[:2]]
        if multipart and all(row['status'] in ('reviewed_public','verified') and row['category'] not in ('hours','hours_reference','fees','policy','renewal') for row in combined):
            return result('\n\n'.join(row['answer'] for row in combined),sources=[source(row) for row in combined])
        if not sensitive and not lexical_ranked and top['status'] != 'needs_confirmation':
            guide = _specific_guides(ctx, rows)
            if guide:
                return guide
        offered = [*nearest_question.choices(close), *(r['question'] for r,_ in evidence_ranked[:3])]
        fallback = result('Có nhiều nội dung có thể liên quan. Bạn chọn câu hỏi gần nhất hoặc hỏi riêng từng ý nhé.', 'clarify', suggestions=list(dict.fromkeys(offered))[:4])
        return fallback if sensitive else _suggest_guide(ctx, fallback, retrieval)
    if not sensitive and nearest_question.off_the_mark(state, original_question, (top['question'], *top['aliases']), close):
        # The best guide entry is about something else. Asking beats a sure answer to the wrong question.
        offered = nearest_question.choices(close)
        if not offered or bare_subject(original_question) and not library_subject(question):
            return _suggest_guide(ctx, library_redirect(question), retrieval)
        fallback = result(NOT_SURE_WHICH, 'clarify', suggestions=list(dict.fromkeys([*offered, 'Tôi muốn gặp thủ thư']))[:4])
        return _suggest_guide(ctx, fallback, retrieval)
    if (not sensitive and semantic and score < 1 and evidence_ranked[0][0]['id'] != top['id']
            and _guide_enabled(ctx) and library_subject(intent_q) and not is_book_request(original_question)):
        alternative = corroborated_guide(original_question, index_rows, retrieval, previous=top['answer'])
        if alternative:
            offered = _tentative_guides(ctx, [alternative], [row['question'] for row, _ in ranked[:3]])
            if offered:
                return offered
    if multipart and top['status'] in ('reviewed_public','verified') and top['category'] not in ('hours','hours_reference','fees','policy','renewal'):
        companion=next(
            (row for row, cand_score in ranked[1:3]
             if row['category']!=top['category']
             and cand_score>=score-0.08
             and row['status'] in ('reviewed_public','verified')
             and row['category'] not in ('hours','hours_reference','fees','policy','renewal')),
            None,
        )
        if (companion is None and (top['category']=='reading_room' or
                (top['category']=='library_rules' and 'phong doc' in normalize(top['question'])))
                and re.search(r'\b(?:dem|mang)(?: sach| tai lieu)? ve\b',intent_q)):
            companion=next(
                (row for row in rows
                 if row['category']=='borrowing_guide' and row['status'] in ('reviewed_public','verified')),
                None,
            )
        if companion is not None:
            combined=[top,companion]
            return result('\n\n'.join(row['answer'] for row in combined),sources=[source(row) for row in combined])
    if extra_sources is not None and not any(r['status']=='needs_confirmation' for r,_ in ranked[:3]):
        if len(extra_sources)>1:
            return result('\n\n'.join(row['answer'] for row in extra_sources),
                          sources=[source(row) for row in extra_sources])
        if not extra_sources:
            return result('Mình chưa có đủ nguồn cho từng ý. Bạn hãy hỏi riêng từng câu để mình kiểm tra kỹ hơn.',
                          'clarify', suggestions=[r['question'] for r,_ in evidence_ranked[:3]])
    unconfirmed = top['status']=='needs_confirmation'
    if top['category'] in ('hours','fees','policy') and top['status']!='verified':
        unconfirmed = True
    if semantic and sensitive and top['category'] not in ('hours','fees','policy','renewal','support'):
        return result('Chưa tìm được nguồn nghiệp vụ phù hợp để xác nhận. Hãy liên hệ thư viện hoặc hỏi cụ thể hơn.', 'needs_confirmation',suggestions=SUGGESTIONS)
    answer, selected, mode = reader_guide(top), [top], 'faq'
    if (not unconfirmed and top['category'] in ('opac', 'support')) or (
        top['category']=='resources' and _NAMED_LIBRARY_RESOURCE.search(intent_q)
    ):
        from .multi_source import related_guide
        # Routing can narrow rows to one FAQ. Search only the current published
        # snapshot for its companion, preserving the primary source's status.
        guide = related_guide(question, index_rows, [top])
        if guide:
            answer += '\n\n' + guide['answer']
            selected.append(guide)
    branches = set(re.findall(r'\b(?:co so|cs)\s*(\d+)\b', intent_q))
    duration = re.search(r'\b(?:trong|khoang) (\d{1,2}) ngay\b', intent_q)
    if procedure and top['category']=='borrowing_guide' and not unconfirmed and (branches or duration):
        if not state.settings.testing and provider_name()=='ollama' and llm_service._generate is not llm_service._default_generate:
            answer = re.sub(r'(?<=[.!?])\s+(?=[A-ZÀ-ỸĐ])', '\n\n', answer)
            formatted = format_borrowing_guide(top['answer'])
            if formatted:
                answer, mode = formatted, 'rag'
            else:
                mode = 'fallback'
        else:
            answer = llm_service.format_borrowing_guide_deterministic(answer)
        location = f' tại cơ sở {next(iter(branches))}' if len(branches)==1 and branches <= {'1','2','3'} else ''
        if duration:
            confirmation = f'Bạn muốn mang sách về trong {duration[1]} ngày{location}. Khi làm thủ tục, hãy hỏi thủ thư cuốn đó có được mượn về không và kiểm tra ngày trả được ghi nhận trước khi rời quầy.'
        else:
            confirmation = f'Với yêu cầu mượn{location}, hãy kiểm tra tài liệu thuộc kho nào trên OPAC và hỏi thủ thư tại quầy về điều kiện mượn về.'
        answer += '\n\n' + confirmation + ' Mình chưa có căn cứ để xác nhận điều kiện áp dụng cho cuốn bạn định mượn.'
        unconfirmed = True
    elif len(selected)==1 and not unconfirmed and not sensitive and not direct_guide and not state.settings.testing and (semantic or score<0.85):
        candidates = [r for r,_ in evidence_ranked[:3] if r['status']!='needs_confirmation' and r['category'] not in ('hours','fees','policy')]
        candidate_ids={row['id'] for row in candidates}
        evidence=[excerpt for excerpt in retrieval['evidence'] if excerpt['source_id'] in candidate_ids]
        if (top['category'] == 'orientation' and not multipart
                and re.search(r'\b(lop|tap huan|dao tao)\b', q)
                and not re.search(r'\b(photo|scan|sao chup)\b', q)):
            candidates = [top]
            evidence = [{'source_id': top['id'], 'text': reader_guide(top)}]
        if candidates:
            emit_stage('generating', 'Đang tổng hợp câu trả lời có dẫn nguồn...')
        with llm_service.runtime_options(state.settings, num_predict=128):
            generated = generate_answer(question,candidates,history,evidence=evidence)
        if generated:
            answer, mode = generated['answer'], 'rag'
            selected = [r for r in candidates if r['id'] in generated['source_ids']]
            if not grounded_answer(answer, selected, question):
                # The model strayed from its sources. The reviewed text itself is still true, so give that
                # and say which question it answers.
                answer = f'Mình hiểu bạn muốn hỏi: **{top["question"]}**\n\n{reader_guide(top)}'
                selected, mode = [top], 'fallback'
        elif (generate_answer is llm_service.generate_answer
              and llm_service.last_generation_outcome() == 'abstained'
              and not (lexical_ranked and lexical_ranked[0][1] >= 0.70)):
            fallback = result(
                'Mình chưa tìm thấy thông tin trả lời trực tiếp câu hỏi này trong tài liệu thư viện hiện có. '
                'Bạn có thể chọn chủ đề gần nhất bên dưới hoặc nêu rõ hơn dịch vụ cần hỗ trợ.',
                'clarify',
                suggestions=[r['question'] for r,_ in evidence_ranked[:3]],
                mode='rag',
            )
            return _suggest_guide(ctx, fallback, retrieval)
        elif provider_name()!='none':
            mode = 'fallback'
    if procedure:
        confirmations = []
        if asks_fee:
            confirmations.append('Mình chưa xác nhận được mức phí hiện hành. Hãy hỏi thư viện trước khi áp dụng hoặc thanh toán.')
        if asks_loan_term:
            confirmations.append('Hạn trả của cuốn bạn mượn cần xác nhận tại quầy hoặc xem trong Trang cá nhân trên OPAC sau khi ghi mượn.')
        if asks_renewal:
            confirmations.append('Điều kiện và số lần gia hạn cần xác nhận với thư viện theo khoản mượn của bạn.')
        if confirmations:
            answer += '\n\n' + '\n'.join(confirmations)
            unconfirmed = True
    # Recheck the actual sources after generation, including edits and expiry.
    selected_ids = [row['id'] for row in selected]
    current = {r['id']: r for r in published_rows(state.db, ids=selected_ids)}
    if any(current.get(r['id'])!=r for r in selected):
        return result('Nguồn vừa thay đổi hoặc không còn hiệu lực trong khi xử lý. Vui lòng hỏi lại để dùng dữ liệu mới nhất.', 'needs_confirmation',suggestions=SUGGESTIONS)
    suggestions = None
    if not unconfirmed:
        answer, suggestions = _with_chat_search(guidance, answer, intent_q)
    references = [source(r) for r in selected]
    if (mode == 'faq' and not unconfirmed and not suggestions and len(selected) == 1
            and references[0].get('review') and answer == selected[0]['answer']
            and len(answer) <= 8192):
        return deepcopy(public_reply(answer, tuple(references[0].items())))
    if mode == 'rag':
        for citation, row in zip(references,selected,strict=True):
            excerpts = [p.strip() for p in answer.split('\n\n') if p.strip() and p.strip() in row['answer']]
            if excerpts:
                citation['excerpt'] = '\n'.join(excerpts)[:600]
    return result(answer, 'needs_confirmation' if unconfirmed else 'answered',references,suggestions=suggestions,mode=mode)


def with_agreed_guide(state, question, reply, history=None):
    """Offer the guide every search agrees on when the reply found nothing or cites another page."""
    if reply.get('books') or reply.get('circulation_action') or reply.get('mode') not in ('faq', 'catalog'):
        return reply
    if reply['answer'].startswith('Mình không thể'):
        return reply  # A refusal stays a refusal.
    dead_end = reply['status'] in ('clarify', 'not_found') or reply['answer'].startswith(('Mình chưa có thông tin đã xác nhận về **', 'Mình chưa có thông tin hiện hành'))
    unquoted, q = unquoted_text(question), normalize(question)
    ctx = Turn(state, question, question, unquoted, q, history, None, extract_opac_item_id(question), None, None, 0, lambda: published_rows(state.db))
    if (not _guide_enabled(ctx, dead_end=True) or not library_subject(q) or own_question(question)
            or OWN_LOANS_QUERY.fullmatch(circulation_intent_text(question)) or explicit_metadata_lookups(question)
            or re.search(r'\b(?:sach|tai lieu|giao trinh|luan van) (?:ve|cua tac gia)\b', q)):
        return reply
    rows = ctx.published_rows()
    if not dead_end and find_direct_guide(question, keyword_search(question, rows)):
        return reply
    guide = agreed_guide(question, rows, retrieve_knowledge(question, rows, state.vectors), dead_end=dead_end)
    if not guide or any((ref.get('url') or '').split('#')[0] == guide['source_url'].split('#')[0] for ref in reply.get('sources') or []):
        return reply
    offered = _tentative_guides(ctx, [guide], reply.get('suggestions') or [])
    # The chat endpoint reads its own marks from the reply it gave, so they stay.
    return {**reply, **offered, 'unsure': None} if offered else reply


def answer_question(state, question, history=None, *, on_stage=None, book_id=None, user=None, _depth=0):
    """Answer one question. The steps run from the surest reading of it to the loosest one."""
    reply = _answer_question(state, question, history, on_stage=on_stage, book_id=book_id, user=user, _depth=_depth)
    return check_availability(state, question, reply)


def _answer_question(state, question, history, *, on_stage, book_id, user, _depth):
    callback = on_stage if on_stage is not None else _STAGE_CALLBACK.get()
    _published_cache = [None]
    def turn_published_rows():
        if _published_cache[0] is None:
            _published_cache[0] = published_rows(state.db)
        return _published_cache[0]

    if len(question)>MAX_MODEL_MESSAGE_CHARS:
        return result('Mình đã nhận đầy đủ tin nhắn, nhưng nội dung vượt khả năng đọc trong một lượt của mô hình đang dùng. Bạn hãy chia thành các phần nhỏ hơn hoặc gửi riêng câu hỏi và đoạn cần hỗ trợ. Mình không âm thầm cắt nội dung để trả lời như đã đọc hết.', 'clarify')
    limits=read_limits(state,plain_words(question)) if book_id is None and not asks_copies_left(question) else None
    typed=question
    # A question the library has reviewed keeps its words: "STINET có tài liệu gì" is about STINET, not a search for books.
    _known_rows=[None]
    def reviewed_as_asked():
        if _known_rows[0] is None:
            _known_rows[0]=reviewed_word_for_word(plain_words(typed), turn_published_rows()) if book_id is None else []
        return _known_rows[0]

    question=tidy(question)
    if question!=plain_words(typed) and reviewed_as_asked():
        question=plain_words(typed)
    original_question=question
    raw_opac_id=extract_opac_item_id(original_question) if book_id is None else None
    question=search_correction(question)
    if not book_id and not is_book_request(question) and names_books(question):
        # "Giáo trình mạng máy tính" is a book, not the computers in the reading room.
        question = f'Tìm {question}'
    if not book_id and not raw_opac_id and question == unquoted_text(question) and not is_book_request(question):
        question = expand_library_terms(question)
    original_q=normalize(question)
    unquoted=unquoted_text(question)
    intent_q=normalize(unquoted)
    if re.fullmatch(r'(?:(?:cho (?:em|minh|toi) hoi|ma|so|cai|chu) )*isbn(?: (?:tren sach|cua sach|thi|sach))*(?: (?:la gi|la sao|nghia la gi|co nghia la gi|(?:dung )?de lam gi|la ma gi|la so gi))+(?: (?:a|vay|the|ban|ad|nhi|ha))*',intent_q):
        return result('ISBN là mã số sách tiêu chuẩn quốc tế. Mã này giúp nhận diện một nhan đề, ấn bản và dạng xuất bản cụ thể. Bản in và ebook của cùng một nhan đề có thể có mã ISBN riêng.',
                      sources=[{'title':'International ISBN Agency — What is an ISBN?',
                                'url':'https://www.isbn-international.org/content/what-isbn/10','checked_at':None}])
    ctx = Turn(state, question, original_question, unquoted, intent_q, history, book_id, raw_opac_id, user, callback, _depth, turn_published_rows)
    reply = _refuse_private_or_unsafe(ctx, original_q)
    if reply is not None:
        return reply
    reply = _explicit_guides(ctx, reviewed_as_asked)
    if reply is not None:
        return reply
    reply = _reply_as_worded(ctx, limits, reviewed_as_asked, typed)
    if reply is not None:
        return _check_routed_guide(ctx, reply)
    criteria = parse_book_criteria(original_question) if book_id is None else {'has_concrete': False}
    group_room_info = (book_id is None and is_group_room_info_query(intent_q, history))
    if (not book_id and not raw_opac_id and question == unquoted
            and len(question) <= 600 and '://' not in question and not OUTSIDE_TASK.search(intent_q)
            and not re.search(r'\b(?:gia han giup|gia han ho|dat phong giup|tim sach ve|goi y sach|qua han|tien phat|huy gia han|khong muon gia han)\b', intent_q)):
        from .multi_source import service_guides
        asks_bibliography = is_book_request(unquoted) and bool(
            {'author', 'year', 'format', 'publisher', 'isbn'} & set(book_attributes(intent_q))
        )
        guides = service_guides(intent_q, turn_published_rows, catalog_query=criteria['has_concrete'] or asks_bibliography)
        # The two OPAC guides cover fields, Boolean operators and filters.
        advanced_search = len(guides) == 2 and all(g['category'] == 'opac' for g in guides)
        if len(guides) == 1 and guides[0]['status'] in ('reviewed_public', 'verified'):
            combined = _specific_guides(ctx, turn_published_rows(), guides[0])
            if combined:
                return combined
        if guides and len(guide_parts(question)) <= (3 if advanced_search else len(guides)):
            return _check_routed_guide(ctx, guide_reply(guides))
    if not book_id and not raw_opac_id and not criteria['has_concrete'] and not group_room_info and question == unquoted:
        combined = combined_faq(question, turn_published_rows)
        if combined:
            return combined
        if question.count('?') <= 1 and not re.search(r'[;\n]|\?\s*\S', question):
            if history and re.search(r'\b(?:chot|xac nhan|muc nao)\b', intent_q) and re.search(r'\d+ dong\b', intent_q):
                previous = next((normalize(t['content']) for t in reversed(history) if t['role']=='user'), '')
                if re.search(r'\b(?:tien phat|phi qua han|phat tre han)\b', previous):
                    pending = [r for r in turn_published_rows() if r['category']=='fees' and r['status']=='needs_confirmation']
                    if len(pending) == 1:
                        return result(pending[0]['answer'], 'needs_confirmation', [source(pending[0])])
            detail = reader_faq(intent_q, turn_published_rows, history) or service_detail(intent_q, turn_published_rows)
            if detail:
                return detail
    if (re.search(r'\b(lien thu vien|mltv)\b', intent_q)
            or ('lien ket thu vien' in intent_q and re.search(r'\b(?:muon|tra sach|bach khoa)\b', intent_q))):
        return answer_interlibrary(intent_q, turn_published_rows())
    circulation_reply = try_circulation_assist(state, question, intent_q, unquoted, history, book_id, user)
    if circulation_reply is not None:
        return _suggest_guide(ctx, circulation_reply)
    reservation_request = re.match(r'^(?:(?:vay|the|ban|toi|minh|em|co|muon|hay|giup|vui|long) ){0,8}(?:dang k[iy] (?:muon|sach)|dat cho (?:muon|sach)|dat muon)\b', intent_q)
    reservation_guidance = re.search(r'\b(?:khac|co phai|gia han|the nao|lam sao|opac)\b', intent_q)
    chat_borrow = re.fullmatch(
        r'(?:(?:vay|the|cho|toi|minh|em|e|ban) )*(?:(?:co(?: the)?|muon) )?(?:dang k[iy] )?muon '
        r'(?:sach|tai lieu|(?:cuon|quyen)(?: sach)?)(?: (?:nay|do|ay))? '
        r'(?:(?:ngay|truc tiep) )?(?:(?:tai|o) day|(?:qua|tren|trong) (?:chatbot|(?:(?:doan|khung|o) )?chat)(?: nay)?)'
        r'(?: (?:duoc )?khong)?(?: a)?', intent_q)
    if chat_borrow or (reservation_request and not reservation_guidance):
        opening='Bạn chưa thể mượn sách thật ngay trong chatbot. ' if chat_borrow else ''
        return result(opening+'Bạn có thể đăng ký mượn trên OPAC. Mở biểu ghi, đăng nhập bằng tài khoản thư viện và chọn “Đăng ký mượn” nếu có. Sau đó, kiểm tra yêu cầu trong Trang cá nhân.',
                      sources=[{'title':'Mở OPAC thư viện','url':'https://opacthuvien.ut.edu.vn/opac/','checked_at':None},
                               {'title':'Hướng dẫn đăng ký mượn trên OPAC','url':'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=7','checked_at':None}])
    reply = _reply_about_named_book(ctx, criteria, group_room_info)
    if reply is not None:
        return reply
    reply = _reply_to_joined_requests(ctx)
    if reply is not None:
        return reply
    edited_book=edited_book_year_question(question)
    asks_ddc=bool(re.search(r'\b(?:ddc|dewey|chi so phan loai)\b',intent_q))
    direct=('year',edited_book[0]) if edited_book else direct_document_question(question)
    if book_id is None and not direct and asks_ddc and unquoted!=question:
        quoted_titles=re.findall(r'"([^"]+)"|“([^”]+)”|\'([^\']+)\'|‘([^’]+)’|«([^»]+)»',question)
        if len(quoted_titles)==1:
            quoted_val=next((v for v in quoted_titles[0] if v),'')
            if title_norm:=normalize_catalog(quoted_val):
                direct=('shelf',title_norm)
    if book_id is None and not direct and unquoted!=question and book_attributes(intent_q) and not search_guidance(question) and not is_borrowing_procedure(question):
        lookup=structured_book_query(question)
        if not lookup or lookup[0]!='author':
            return result('Mình chưa xác định được một nhan đề duy nhất trong yêu cầu này. Bạn hãy hỏi riêng từng tài liệu và thông tin cần tra cứu để mình đối chiếu đúng biểu ghi.','clarify')
    reference_context=any(turn['role']=='assistant' and 'book_ids' in turn for turn in history or [])
    slots=extract_conversation_slots(history)
    ids=slots['active_book_ids']
    list_book_ids=slots['active_list_book_ids']
    reply = _similar_books_reply(ctx, ids, list_book_ids)
    if reply is not None:
        return reply
    position=book_position(question) if not direct and not is_book_request(question) else None
    ordinal=position is not None
    relative=not direct and not is_book_request(question) and (
        book_reference(question) or (asks_ddc and bool(
            re.search(r'\b(?:(?:cuon|quyen|sach|tai lieu)(?: sach)? (?:nay|do|ay)|no)\b',intent_q)
            or len(intent_q.split())<=6))
    )
    if edited_book:
        # The title and editor are search data, not additional service requests.
        intent_q='nam xuat ban'
    elif direct:
        intent_q=direct_document_intent(question)
    attributes=book_attributes(intent_q)
    if asks_ddc and 'shelf' not in attributes:
        attributes.append('shelf')
    metadata_requested=re.search(r'\b(?:ban ghi (?:thu vien )?ghi|giup (?:toi|minh|em) xac dinh)\b',intent_q)
    if metadata_requested:
        if re.search(r'\b(?:nhung nguoi tham gia|tac gia)\b',intent_q) and 'author' not in attributes:
            attributes.append('author')
        if re.search(r'\btac gia va nam\b',intent_q) and 'year' not in attributes:
            attributes.append('year')
        if re.search(r'\b(?:sach giay hay tai lieu so|tai lieu so hay sach giay)\b',intent_q) and 'format' not in attributes:
            attributes.append('format')
    shown = list_book_ids or ids
    previous = next((normalize(plain_words(t['content'])) for t in reversed(history or []) if t['role'] == 'user'), '')
    if book_id is None and not direct and len(shown) > 1:
        overview = list_overview(state, intent_q, shown, attributes if len(ids) > 1 else (), user, previous)
        if overview:
            return overview
    if position is None and relative and reference_context:
        books=[book for row_id in ids if (book:=public_book(state.db,row_id))]
        if len(ids)>1 and len(named:=just_named(books,previous))==1:
            ids=[named[0]['id']]
        if len(ids)==1:
            position=1
        else:
            return {**result('Bạn đang hỏi về tài liệu nào? Hãy chọn nhan đề hoặc thứ tự trong danh sách để mình đối chiếu đúng biểu ghi.','clarify'),'books':books}
    selected_book=None
    lookup_text=question
    kind_followup=book_format_filter(question) if book_id is None and position is None and not direct else None
    reply = _same_search_other_format(ctx, kind_followup)
    if reply is not None:
        return reply
    if book_id is not None:
        selected_book=public_book(state.db,book_id)
        if not selected_book:
            return result('Biểu ghi bạn chọn hiện không còn công khai trong danh mục.', 'not_found', mode='catalog')
        title_pos=question.find(selected_book['title'])
        if title_pos!=-1:
            outside=(question[:title_pos].rstrip(' "“\'‘«')
                     +' '+question[title_pos+len(selected_book['title']):].lstrip(' "”\'’»'))
            intent_q=normalize(outside)
            asks_ddc=bool(re.search(r'\b(?:ddc|dewey|chi so phan loai)\b',intent_q))
            attributes=book_attributes(intent_q)
            if asks_ddc and 'shelf' not in attributes:
                attributes.append('shelf')
        if not list_book_ids and len(ids)>1 and book_id in ids:
            list_book_ids=ids
        if not attributes and direct:
            attributes=[direct[0]]
        question='Tìm theo nhan đề '+selected_book['title']
    elif position is not None:
        # A metadata reply shows one book. An ordinal can still refer to the preceding results list.
        if ordinal and not list_book_ids and len(ids)==1:
            for turn in reversed(history or []):
                if turn['role']=='assistant' and len(turn.get('book_ids',[]))>1:
                    list_book_ids=turn['book_ids']
                    break
                if (turn['role']=='user' and not is_courtesy(normalize(turn['content']))
                        and (is_book_request(turn['content']) or book_format_filter(turn['content']) or not book_followup(turn['content']))):
                    break
        if ordinal and list_book_ids:
            ids=list_book_ids
        multiple_fields=(len(attributes)>1 and (book_reference(intent_q, ordinal=True) if ordinal else relative)
                         and len(re.findall(r'\b(?:tai lieu|(?:cuon|quyen)(?: sach)?|sach)\b',intent_q))<=1
                         and 'hoac' not in intent_q.split())
        if 1<=position<=len(ids) and (multiple_fields or not re.search(r'\b(va|hoac)\b',intent_q)):
            selected_book=public_book(state.db,ids[position-1])
        if not selected_book:
            if ordinal and position > len(ids) > 1:
                return picked_reply(state, position, ids)
            return result('Mình chưa xác định được tài liệu theo thứ tự này trong danh sách vừa hiển thị. Bạn hãy gửi nhan đề cụ thể hoặc tìm lại sách để mình đối chiếu đúng biểu ghi công khai.','clarify')
        if not attributes and history:
            prev_user=next((turn['content'] for turn in reversed(history) if turn['role']=='user'),'')
            prev_attrs=book_attributes(direct_document_intent(prev_user)) if prev_user else []
            if prev_attrs:
                attributes=prev_attrs
        question='Tìm theo nhan đề '+selected_book['title']
    if book_id is None and not direct and not selected_book and position is None and attributes and unquoted==question and not search_guidance(question) and not is_borrowing_procedure(question):
        unquoted_meta = re.match(
            r'^(?:cuon|quyen|sach|tai lieu)(?: sach)? (.+?) (?:co )?'
            r'(?:tac gia|do ai viet|ai viet|xuat ban nam|in nam|nha xuat ban|tom tat|noi ve gi)\b',
            normalize_catalog(question),
        )
        if unquoted_meta:
            cand_title = unquoted_meta[1].strip()
            if len(cand_title.split()) >= 2:
                exact_meta = [
                    b for b in search_local(state.db, cand_title, field='title', fuzzy=False)
                    if normalize_catalog(b['title']) == cand_title
                ]
                if len(exact_meta) == 1:
                    selected_book = exact_meta[0]
                    question = 'Tìm theo nhan đề ' + selected_book['title']
    if selected_book is None and book_id is None and position is None:
        question='Tìm theo nhan đề '+direct[1] if direct else contextual_question(question,history)
    guidance=None if selected_book else search_guidance(question,allow_bare=True)
    # Natural borrowing requests may also ask for instructions in the same turn.
    borrowing=bool(re.search(r'\b(muon|roi|tinh trang|so ban)\b',intent_q))
    natural=re.search(r'\bco (?:nhung )?(?:sach|tai lieu) (.+?) (?:nao\b|co the\b|dang roi\b|con roi\b)',normalize_catalog(lookup_text)) if borrowing and not guidance else None
    if natural:
        question='Tìm sách '+natural[1]
    if len(question)>MAX_MODEL_MESSAGE_CHARS:
        return result('Ngữ cảnh tài liệu trước quá dài cho một lượt xử lý. Bạn hãy gửi lại tên/chủ đề sách ngắn gọn hoặc chia nội dung thành các phần; mình không âm thầm cắt ngữ cảnh để tìm kiếm.', 'clarify')
    q = normalize(question)
    ebook_topic=re.fullmatch(
        r'(?:(?:toi|minh|em) )?(?:(?:co the |muon |can )?(?:tim|kiem|tra cuu)|(?:thu vien )?co) (?:ebook|sach dien tu|tai lieu so)'
        r'(?: (tieng viet|tieng anh))? (?:ve|chu de) (.+?)(?: (?:tai|o|trong) thu vien(?: uth)?)?(?: (?:duoc )?khong)?(?: a)?',
        normalize_catalog(question),
    )
    reply = _ebook_reply(ctx, ebook_topic, guidance)
    if reply is not None:
        return reply
    if q==original_q and book_followup(intent_q) and book_attribute(intent_q) and not is_book_request(question):
        return result('Bạn đang hỏi về tài liệu nào? Vui lòng cung cấp nhan đề hoặc tìm sách trước để mình đối chiếu đúng biểu ghi.', 'clarify',suggestions=['Tìm sách Olympic cơ học'])
    asks_return_date = bool(re.search(r'\b(?:bao gio|khi nao) (?:\w+ ){0,3}tra\b', intent_q))
    if 'muon sach' in intent_q and asks_return_date and not is_borrowing_procedure(question):
        question='Thời hạn mượn sách'
        q=normalize(question)
    ctx = replace(ctx, question=question, intent_q=intent_q)
    reply = _greeting_reply(intent_q, q)
    if reply is not None:
        return reply
    if selected_book or is_book_request(question):
        return _book_search_reply(ctx, asks_ddc=asks_ddc, attributes=attributes, borrowing=borrowing, direct=direct, edited_book=edited_book, list_book_ids=list_book_ids, metadata_requested=metadata_requested, natural=natural, original_q=original_q, selected_book=selected_book)
    hours_answer = answer_library_hours(state,question,q,history,get_published_rows=turn_published_rows)
    if hours_answer is not None:
        if hours_answer['status']=='clarify':
            return hours_answer
        if GROUP_ROOM.search(intent_q):
            room=max((row for row in turn_published_rows() if row['category']=='support'
                      and GROUP_ROOM.search(normalize(row['question']))),key=lambda row:row['checked_at'],default=None)
            notice='Mình chưa xác nhận được cơ sở bạn hỏi có phòng học nhóm hay không.'
            if room:
                notice+='\n\n'+room['answer']
            else:
                notice+=' Bạn có thể hỏi trực tiếp thư viện.'
            return result(hours_answer['answer']+'\n\n'+notice,'needs_confirmation',
                          hours_answer['sources']+([source(room)] if room else []))
        if re.search(r'\b(?:so dien thoai|hotline|email|goi (?:dien|so)|so goi)\b', q):
            contacts = [r for r in turn_published_rows() if r['category'] == 'hours_contact'
                        and r['status'] in ('verified', 'reviewed_public') and r.get('source_url')]
            if len(contacts) == 1 and source(contacts[0]) not in hours_answer['sources']:
                return result(hours_answer['answer'] + '\n\n' + contacts[0]['answer'], hours_answer['status'],
                              [*hours_answer['sources'], source(contacts[0])])
        return hours_answer
    campus_answer = answer_campus_info(state, intent_q, history, get_published_rows=turn_published_rows)
    capacity = _campus_capacity(ctx, campus_answer)
    if capacity:
        return capacity
    if campus_answer is not None:
        return campus_answer
    group_room_answer = answer_group_room(intent_q, history, turn_published_rows)
    if group_room_answer is not None:
        return group_room_answer
    if outside_definition(question) or OUTSIDE_TASK.search(q):
        return _outside_with_books(state, question)
    if NON_LIBRARY_SERVICE.search(q) and not LIBRARY_SERVICE_CUE.search(intent_q):
        return result(
            'Mình chưa tìm được thông tin xác nhận thư viện UTH cung cấp dịch vụ này. '
            'Thư viện chỉ hỗ trợ tra cứu danh mục, mượn/trả tài liệu, phòng đọc, máy tính và tài nguyên điện tử.',
            'not_found',
            suggestions=SUGGESTIONS,
        )
    ctx.emit_stage('retrieving', 'Đang tra cứu danh mục và tài liệu thư viện...')
    index_rows = turn_published_rows()
    reply = _service_rules_reply(ctx, index_rows, q)
    if reply is not None:
        return reply
    rows = [row for row in index_rows if row['category'] not in ('hours','hours_reference','hours_contact','interlibrary')]
    rows, retrieval_question, procedure, computer_service = _guides_to_search(question, intent_q, q, guidance, rows)
    return _knowledge_reply(ctx, asks_return_date=asks_return_date, computer_service=computer_service, guidance=guidance, index_rows=index_rows, procedure=procedure, q=q, retrieval_question=retrieval_question, rows=rows)
