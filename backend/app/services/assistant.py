import os
import re
import unicodedata
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from copy import deepcopy
from datetime import date, datetime, timedelta
from functools import lru_cache
from itertools import zip_longest
from zoneinfo import ZoneInfo

from . import llm_service, nearest_question
from .asked_subject import bare_subject, names_books, wanted_file
from .book_wording import (
    LANGUAGES,
    books_for_any_student,
    in_language,
    language_skill,
    parse_exact_topic,
    parse_language_request,
    parse_language_study,
    parse_two_topics,
    plain_book_request,
    split_books_and_services,
)
from .catalog import (
    PENALTY_WORD,
    author_query,
    book_attribute,
    book_attributes,
    book_citations,
    book_followup,
    book_format_filter,
    book_opac_id,
    book_position,
    book_query,
    book_reference,
    citation_authors,
    clean_subjects,
    clean_summary_text,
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
from .circulation import (
    READ_ON_SITE,
    attach_circulation,
    build_book_circulation,
    format_vnd,
    list_user_loans,
    locally_managed_book_ids,
    reads_on_site,
    user_summary,
)
from .everyday import (
    everyday_reply,
    level_reply,
    plain_words,
    restate,
    tidy,
    without_introduction,
)
from .followup import (
    READ_ONLINE,
    WHICH_BOOK,
    Refinement,
    asks_for_more,
    compares,
    continued_search,
    cut_to_list,
    from_english,
    missing_subject,
    names_this_book,
    not_recorded,
    only_this_book,
    opens_search,
    picked_number,
    read_dated_search,
    read_refinement,
    selected_book,
    sets_level,
    spell_position,
    standalone,
    wants_to_borrow,
)
from .knowledge import is_preview, published_rows, today
from .llm_service import (
    MAX_MODEL_MESSAGE_CHARS,
    claims_completed_transaction,
    format_borrowing_guide,
    generate_answer,
    provider_name,
)
from .named_title import (
    bare_topic_books,
    count_titles,
    exact_titles_first,
    exactly_named,
    find_titles,
    holds_topic,
    language_books,
    named_books,
    parse_count_question,
    periodicals_last,
    subject_first,
    titled_books,
    typed_title,
)
from .nearest_question import NOT_SURE_WHICH, is_remark, worded_as
from .overdue_comparison import compare_published_overdue_fees
from .own_account import (
    own_question,
    own_reply,
    still_owing,
    why_not_borrow,
    why_not_renew,
)
from .publication_year import period_label
from .rag_service import SERVICE_CATEGORIES, keyword_search, normalize, tokens
from .reader_help import (
    answer_each_part,
    citations,
    presses_for_a_figure,
    reader_help,
    reviewed_service,
    reviewed_word_for_word,
    topic_for,
    wanted_question,
)
from .reader_id_guidance import mentioned_reader_credentials, reader_card_guidance
from .reading_need import LEFT_OUT_NAMES, is_left_out, read_limits
from .recommendations import is_recommendation_request, recommend_books
from .retrieval import expand_library_terms, retrieve_knowledge
from .topic_request import (
    NOTHING_NAMED,
    book_year,
    closeness,
    describe,
    drop_lookalikes,
    find_stock_books,
    find_topic_books,
    is_kind,
    names_topic,
    nearest,
    origin_note,
    parse_stock_request,
    parse_topic_request,
    search_topic,
    topic_share,
    typed_query,
)

_STAGE_CALLBACK: ContextVar = ContextVar('_assistant_stage_callback', default=None)
_PUBLISHER_LINE = re.compile(r'(?im)^\s*Thông tin xuất bản\s*:\s*(.+?)\s*$')
_DDC_LINE = re.compile(r'(?im)^\s*(?:Chỉ số Phân loại thập phân Dewey|DDC)\s*:\s*(.+?)\s*$')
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

SUGGESTIONS = ['Hướng dẫn tra cứu OPAC','Thư viện mở cửa lúc mấy giờ hôm nay?','Tôi muốn gia hạn sách']
CATALOG_SEARCH_EXAMPLES = (
    ('Nhan đề', 'Tìm theo nhan đề 10 năm Olympic cơ học'),
    ('Tác giả', 'Tìm theo tác giả Đào Huy Bích'),
    ('Chủ đề', 'Tìm sách về Olympic cơ học'),
)
HOURS_INTENT = re.compile(
    r'\b(mo cua|dong cua|lich phuc vu|gio phuc vu|lich lam viec|thoi gian phuc vu|'
    r'mo tu may (?:gio|h)|mo may (?:gio|h)|may (?:gio|h) mo|'
    r'dong (?:(?:luc|vao) )?may (?:gio|h)|mo (?:den|toi) may (?:gio|h))\b'
)
HOURS_SOURCE = {
    'title': 'LIC UTH — Hướng dẫn sử dụng thư viện, trang 12',
    'url': 'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf#page=12',
    'checked_at': '2026-11-12',
}
BRANCH_DIRECTORY_SOURCE = {
    'title': 'LIC UTH — Thư viện các cơ sở',
    'url': 'https://lic.ut.edu.vn/',
    'checked_at': '2026-11-12',
}
DEFAULT_CAMPUS_ADDRESSES = {
    '1': 'B301A, lầu 3, khu B, số 2 Võ Oanh, phường Thạnh Mỹ Tây',
    '2': 'P003, khu P, số 10 đường số 12, phường An Khánh',
    '3': 'lầu 1, khu K, số 70 Tô Ký, phường Trung Mỹ Tây',
}
WEEKDAY_LABELS = ('Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ nhật')
WEEKDAY_HOURS = ('07:30–18:30',) * 5 + ('08:30–16:30', 'nghỉ phục vụ')
WEEKLY_LINES = (
    f'• Thứ Hai đến thứ Sáu: {WEEKDAY_HOURS[0]}.\n• Thứ Bảy: {WEEKDAY_HOURS[5]}.\n'
    f'• Chủ nhật và ngày Lễ, Tết: {WEEKDAY_HOURS[6]}.'
)
WEEKLY_LINE = f'Thứ Hai đến thứ Sáu {WEEKDAY_HOURS[0]} · Thứ Bảy {WEEKDAY_HOURS[5]} · Chủ nhật và ngày Lễ, Tết nghỉ phục vụ.'
LIBRARY_CAMPUSES = ('1','2','3')
DAY_OFFSETS = {
    'hom nay': 0, 'bay gio': 0, 'luc nay': 0,
    'sang nay': 0, 'trua nay': 0, 'chieu nay': 0, 'toi nay': 0,
    'mai': 1, 'ngay mai': 1, 'ngay mot': 2, 'ngay kia': 2,
}
HOURS_DAY = r'thu (?:hai|ba|tu|nam|sau|bay|[2-7])|chu nhat|t[2-7]|cn'
LIBRARY_CAMPUS_NAMES = {'1':'thanh my tay|binh thanh|vo oanh','2':'an khanh|thu duc|quan 2','3':'trung my tay|quan 12|to ky'}
_CAMPUS_PLACE_NAMES = '|'.join(LIBRARY_CAMPUS_NAMES.values())
HOURS_CLOCK = (
    r'(?:(?:buoi )?(sang|trua|chieu|toi)(?: nay)? )?'
    r'(?:(?:luc|vao) )?(\d{1,2})\s*(?:h|gio)(?:\s*(\d{2})(?: phut)?)?\b'
    r'(?: (?:buoi )?(sang|trua|chieu|toi|am|pm))?\b'
)
_ACCENTED_EVENING_RE = re.compile(r'\btối\b', re.IGNORECASE)
_HOURS_CLOCK_PARSE = re.compile(
    r'\b(?:(?:buoi )?(sang|trua|chieu|eveningcue)(?: (?:nay|qua|mai|chu nhat|cn|t[2-7]|thu (?:[2-7]|hai|ba|tu|nam|sau|bay)))? )?'
    r'(?:(?:luc|vao) )?(\d{1,2})\s*(?:h|gio)(?:\s*(\d{2})(?: phut)?)?\b'
    r'(?: (?:buoi )?(sang|trua|chieu|eveningcue|am|pm))?\b'
)
_HOURS_DAY_EXPR = r'(?:'+HOURS_DAY+r'|hom nay|sang nay|trua nay|chieu nay|toi nay|(?:ngay )?mai|ngay mot|ngay kia)'
_HOURS_CAMPUS_EXPR = (
    r'(?:(?:(?:thu vien )?(?:co so|cs)\s*[123])'
    r'|(?:(?:thu vien )?(?:co so|cs)(?: (?:o|tai))? (?:'+_CAMPUS_PLACE_NAMES+r'))'
    r'|(?:(?:thu vien )?(?:'+_CAMPUS_PLACE_NAMES+r')))'
)
_HOURS_PLACE = r'\b(?:thu vien|'+_HOURS_CAMPUS_EXPR+r')\b'
_FOLLOWUP_LEAD = r'(?:(?:vay|the) con|con|vay|the)'
HOURS_FOLLOWUP = re.compile(r'(?:'+_FOLLOWUP_LEAD+r' )?'+_HOURS_DAY_EXPR+r'(?: '+HOURS_CLOCK+r')?(?: thi sao| khong)?(?: a)?')
HOURS_TIME_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?'+HOURS_CLOCK+r'(?:(?: (?:thi|con|co|van|da))* (?:mo|dong)(?: cua)?)?(?: thi sao| khong| chua)?(?: a)?')
DISPLAYED_SCHEDULE = re.compile(
    r'^(?:lich phuc vu )?(?P<weekday>'+HOURS_DAY+r')'
    r'(?: (?P<date>\d{2} \d{2} \d{4}))?(?: (?:luc )?(?P<hour>\d{2})h(?P<minute>\d{2}))?'
    r' (?:lich chung|thu vien uth|nam (?:trong khung|ngoai) gio phuc vu|tai |co so )')
_DISPLAYED_CLOCK_DIRECT = re.compile(
    r'^(?:co|khong|chua xac nhan duoc) .+? luc (?P<hour>\d{2})h(?P<minute>\d{2}) vao (?P<weekday>'
    + HOURS_DAY + r')(?: (?P<date>\d{2} \d{2} \d{4}))?\b')
_DISPLAYED_CLOSED_DIRECT = re.compile(
    r'^khong co so [123] nghi phuc vu vao (?P<weekday>' + HOURS_DAY
    + r')(?: (?P<date>\d{2} \d{2} \d{4}))? luc (?P<hour>\d{2})h(?P<minute>\d{2})\b')
HOURS_CAMPUS_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?(?:(?:o|tai) )?'+_HOURS_CAMPUS_EXPR+r'(?: cua truong)?(?: '+HOURS_CLOCK+r')?(?: thi sao| khong)?(?: a)?')
HOURS_CAMPUS_DAY_FOLLOWUP = re.compile(
    r'(?:'+_FOLLOWUP_LEAD+r' )?(?:'
    r'(?:(?:o|tai) )?'+_HOURS_CAMPUS_EXPR+r' (?:(?:vao|ngay) )?'+_HOURS_DAY_EXPR
    +r'|'+_HOURS_DAY_EXPR+r' (?:(?:o|tai) )?'+_HOURS_CAMPUS_EXPR
    +r')(?: '+HOURS_CLOCK+r')?(?: thi sao| khong)?(?: a)?')
HOURS_NOW = r'(?:con|dang) mo(?: cua)?'
GROUP_ROOM = re.compile(r'\b(?:phong hoc nhom|phong doc nhom|hoc nhom)\b')
LUNCH_HOURS = re.compile(
    r'\b(?:nghi trua|xuyen trua|thong trua|mo cua buoi trua|mo buoi trua|'
    r'buoi trua.{0,30}(?:co )?(?:mo|dong|nghi)|(?:mo|dong|nghi)(?: cua)? (?:vao )?buoi trua)\b'
)
COURTESY = ('cam on','cam on ban','thank you','thanks','ok')
COURTESY_PATTERN = re.compile(
    r'^(?:(?:da|vang|ok|oke|okay|uk|u) )?(?:(?:em|minh|toi) )?'
    r'(?:cam on(?: (?:ban|tro ly|chatbot|thu vien|ad|admin))?(?: (?:rat nhieu|nhieu))?'
    r'|thank(?:s| you)(?: (?:ban|so much|very much|nhieu))?|tks|ok(?:e|ay)?)'
    r'(?: (?:nhieu|nhe|nha|a)){0,2}$'
)
_COURTESY_LEAD = (
    r'(?:(?:da|vang|thoi|ok|oke|okay|uk|u) )?(?:(?:em|minh|toi) )?'
    r'(?:cam on(?: (?:ban|tro ly|chatbot|thu vien|ad|admin))?(?: (?:rat nhieu|nhieu))?'
    r'|thank(?:s| you)(?: (?:ban|so much|very much|nhieu))?|tks)'
    r'(?: (?:nhieu|nhe|nha|a)){0,2}'
)
_GOODBYE_CORE = r'(?:tam biet|bye(?: bye)?|goodbye)(?: (?:ban|tro ly|chatbot))?(?: (?:nhe|nha|a)){0,2}'
GOODBYE_PATTERN = re.compile(
    r'^(?:(?:' + _COURTESY_LEAD + r'|da|thoi) )?' + _GOODBYE_CORE + r'(?: ' + _COURTESY_LEAD + r')?$'
)

# "Mình tìm được rồi, cảm ơn bạn", "thôi không cần đâu, cảm ơn", "cảm ơn bạn đã giúp mình".
_WHO_THANKED = r'(?:ban|tro ly|chatbot|bot|thu vien|ad|admin|anh|chi|moi nguoi)'
_CLOSED_WITH_THANKS = re.compile(
    rf'^(?:(?:thoi|khong|ko|ok|oke|okay|okie|vang|da|duoc|tot|tuyet|hay|a|u|uh)\b(?: \w+){{0,8}}|(?:\w+ ){{0,8}}(?:roi|du|hieu|xong))'
    rf' (?:(?:em|minh|toi|e) )?(?:xin )?(?:rat )?(?:cam on|thanks?|thank you|tks)(?: {_WHO_THANKED})*(?: (?:rat|nhieu|nhe|nha|a|truoc))*$'
    rf'|^(?:(?:em|minh|toi|e) )?(?:xin )?(?:rat |chan thanh )?cam on (?:{_WHO_THANKED} )*(?:da|vi|rat nhieu vi)(?: \w+){{1,10}}$')
_ASKS = re.compile(r'\b(?:gi|nao|sao|bao nhieu|may|bao gio|o dau|the nao|hoi|cho (?:em|minh|toi) xin)\b')


def is_courtesy(norm):
    return (norm in COURTESY or bool(COURTESY_PATTERN.fullmatch(norm))
            or bool(_CLOSED_WITH_THANKS.fullmatch(norm) and not _ASKS.search(norm)))

# Imported FAQ text can predate the current presentation of citations.
FAQ_OPENINGS = (
    ('Theo trang Phục vụ mượn–trả tài liệu, bạn đọc xuất trình thẻ, tra tìm tài liệu bằng máy tính hoặc trong kho, dùng sơ đồ và bảng chỉ dẫn kệ để xác định tài liệu, rồi mang sách ra quầy thủ thư làm thủ tục ghi mượn.',
     'Mang thẻ bạn đọc và xuất trình khi làm thủ tục mượn. Tìm sách bằng máy tính hoặc trong kho. Dùng sơ đồ kho và bảng chỉ dẫn kệ để tìm đúng cuốn, rồi mang sách đến quầy thủ thư để ghi mượn.'),
    ('Theo trang Phục vụ phòng đọc của LIC, bạn đọc xuất trình', 'Xuất trình'),
    ('Trang Sử dụng máy tính & Internet hướng dẫn xuất trình', 'Xuất trình'),
    ('Trang Hỗ trợ nhanh của LIC công bố email', 'Bạn có thể liên hệ qua email'),
    ('Trang Hướng dẫn sử dụng tài nguyên thư viện tập hợp các hướng dẫn cho', 'Bạn có thể xem hướng dẫn sử dụng'),
    ('Trang Xuất bản, phát hành tài liệu của LIC giới thiệu việc', 'Thư viện hỗ trợ'),
    ('Trang Học tập cá nhân, học nhóm của LIC hiện chỉ có nội dung chờ cập nhật, chưa cung cấp quy trình đặt phòng hoặc lịch trống.',
     'Mình chưa có quy trình đặt phòng học nhóm hoặc lịch phòng trống.'),
    ('Theo mục Thư viện các cơ sở và phần địa chỉ trên trang chủ LIC:', 'Bạn có thể đến thư viện tại ba cơ sở sau.'),
)


_OPAC_HOME_URL = 'https://opacthuvien.ut.edu.vn/opac/'
_OPAC_SKIP_PREFIXES = (
    'Chào bạn!',
    'Chào tạm biệt',
    'Rất vui được hỗ trợ',
    'Mình là trợ lý thư viện UTH.',
    'Mình là chatbot dành riêng',
)


def _attach_opac_link(answer, references, mode, status):
    if not answer or not answer.strip() or 'opacthuvien.ut.edu.vn/opac' in answer:
        return answer
    if answer.startswith(_OPAC_SKIP_PREFIXES) or 'ngoài phạm vi' in answer.lower():
        return answer
    if mode not in ('faq', 'rag', 'fallback'):
        return answer
    urls = [ref.get('url', '') for ref in references if isinstance(ref, dict)]
    if any(u.startswith('https://opacthuvien.ut.edu.vn/opac/ODetail.aspx') for u in urls):
        return answer
    has_opac_source = any(u.startswith(_OPAC_HOME_URL) for u in urls)
    if not has_opac_source and not re.search(r'\bOPAC\b', answer):
        return answer
    adv_url = next((u for u in urls if u.startswith('https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx')), '')
    if adv_url:
        label, url = 'Tìm kiếm nâng cao trên OPAC UTH', adv_url
    else:
        label, url = 'OPAC Thư viện UTH', _OPAC_HOME_URL
    safe_url = url.replace('(', '%28').replace(')', '%29')
    return f'{answer}\n\nTruy cập trực tiếp: [{label}]({safe_url})'


def _grounded_answer(answer, selected, question=''):
    """Check complete excerpts and numeric tokens against each cited record."""
    texts = {sentence for row in selected for sentence in llm_service._sentences(row['answer'])}
    parts = [' '.join(p.split()) for p in answer.split('\n\n') if p.strip()]
    # Exact sentence membership preserves figures, units, negations and conditions together.
    if not parts or not all(part in texts for part in parts):
        return False
    # A literal quote from an unrelated FAQ can still mislead the reader.
    terms = tokens(question) - {'em','giup','nhe','voi','xin','o','gi','sao','hay','vay','xem','tim','biet'}
    if not terms:
        return True
    for row in selected:
        sentences = llm_service._sentences(row['answer'])
        context = [part for part in parts if part in sentences]
        if not context:
            return False
        context.extend([row.get('question') or '', row.get('title') or ''])
        context.extend(row.get('aliases') or [])
        context.extend(row.get('keywords') or [])
        if not terms.intersection(tokens(' '.join(context))):
            return False
    return True


def source(row):
    row = dict(row)
    ref = {'title':row['source_title'], 'url':row['source_url'], 'checked_at':row['checked_at']}
    if row.get('published') and row.get('status') in ('verified','reviewed_public') and row.get('answer'):
        ref['review'] = row['status']
        ref['excerpt'] = row['answer'][:420]+('…' if len(row['answer'])>420 else '')
        if row.get('valid_until'):
            ref['valid_until'] = row['valid_until']
    return ref


def result(answer,status='answered',sources=None,suggestions=None,mode='faq'):
    references=[]
    for citation in sources or []:
        existing = next((ref for ref in references if all(
            ref.get(key) == citation.get(key) for key in ('title','url','checked_at','review','valid_until')
        )), None)
        if existing is None:
            references.append(dict(citation))
        elif citation.get('excerpt') and citation['excerpt'] not in existing.get('excerpt',''):
            existing['excerpt'] = (existing.get('excerpt','') + '\n' + citation['excerpt']).strip()[:1000]
    if references and mode in ('faq','rag','fallback'):
        paragraphs = answer.split('\n\n')
        for index, paragraph in enumerate(paragraphs):
            for prefix, replacement in FAQ_OPENINGS:
                if paragraph.startswith(prefix):
                    paragraphs[index] = replacement + paragraph[len(prefix):]
                    break
        answer = '\n\n'.join(paragraphs)
    answer = _attach_opac_link(answer, references, mode, status)
    return {'answer':answer,'status':status,'sources':references,'suggestions':suggestions or [],'mode':mode}


def asks_library_hours(q):
    return (HOURS_INTENT.search(q)
            or (LUNCH_HOURS.search(q) and re.search(_HOURS_PLACE,q))
            or (re.search(_HOURS_PLACE,q) and (
                re.search(r'\bmo (?:(?:luc|vao|tu|den|toi) \d{1,2}|(?:hom nay|ngay mai|ngay mot|ngay kia)\b)',q)
                or re.search(r'\b(?:co mo(?!(?: (?:lop|buoi|khoa|tai khoan|the|dich vu|hoi thao|chuong trinh|tap huan|lien|rong)\b))|mo khong|mo chua|da mo chua|'+HOURS_NOW+r'|co lam viec|co phuc vu|gio lam viec|co nghi|nghi khong|(?:mo|dong) (?:luc|tu|den|toi) may (?:gio|h))\b',q))))


def campus_hours(default, overrides=None, campuses=LIBRARY_CAMPUSES, addresses=None):
    overrides = overrides or {}
    addresses = addresses or {}
    if default == WEEKLY_LINE and len(campuses) > 1:
        # Every campus keeps the same week, so say it once instead of once per address.
        return f'{WEEKLY_LINES}\n\nĐịa chỉ:\n' + '\n'.join(f'• Cơ sở {c}: {addresses[c]}.' for c in campuses if c in addresses)
    lines = []
    for campus in campuses:
        addr = addresses.get(campus)
        label = f'Cơ sở {campus} ({addr})' if addr else f'Cơ sở {campus}'
        lines.append(f'• {label}: {overrides.get(campus, default)}')
    return '\n'.join(lines)


def _campus_directory(load_published):
    addresses = dict(DEFAULT_CAMPUS_ADDRESSES)
    dir_source = BRANCH_DIRECTORY_SOURCE
    directory = [
        row for row in load_published()
        if row['category'] == 'branch_directory' and row['status'] in ('reviewed_public', 'verified')
    ]
    if directory:
        row = max(directory, key=lambda r: r['checked_at'])
        dir_source = source(row)
        for line in row['answer'].splitlines():
            match = re.match(r'^•\s*Cơ sở\s*([123])\s*:\s*(.+?)\s*$', line)
            if match:
                addresses[match[1]] = match[2].rstrip('.')
    return addresses, dir_source


def clock_service(clock, windows):
    for opens,closes in re.findall(r'(\d{2}:\d{2})–(\d{2}:\d{2})',windows):
        if opens<=clock<closes:
            return 'trong khung giờ phục vụ'
    return 'ngoài giờ phục vụ'


def _clock_verdict(clock, window):
    intervals = re.findall(r'(\d{2}:\d{2})–(\d{2}:\d{2})', window)
    if not intervals:
        return False, 'nghỉ phục vụ', f'Không, nghỉ phục vụ (lúc {clock} nằm ngoài giờ phục vụ)'
    for opens, closes in intervals:
        if opens <= clock < closes:
            return True, f'mở cửa đến {closes}', f'Có, mở cửa đến {closes} (trong khung giờ phục vụ {window})'
    first_open = intervals[0][0]
    last_close = intervals[-1][1]
    if clock < first_open:
        return False, 'chưa mở cửa', f'Không, chưa mở cửa lúc {clock} (ngoài giờ phục vụ; khung giờ {window})'
    if clock >= last_close:
        return False, 'đã đóng cửa', f'Không, đã đóng cửa lúc {clock} (ngoài giờ phục vụ; khung giờ {window})'
    return False, 'nằm ngoài giờ phục vụ', f'Không, nằm ngoài giờ phục vụ lúc {clock} (khung giờ {window})'


def _parse_displayed_schedule(content):
    norm_clock = normalized_clock_query(content)
    for pattern in (DISPLAYED_SCHEDULE, _DISPLAYED_CLOCK_DIRECT, _DISPLAYED_CLOSED_DIRECT):
        match = pattern.match(norm_clock)
        if match:
            return match.groupdict()
    return None


def requested_campuses(query):
    branches = set(re.findall(r'\b(?:co so|cs)\s*(\d+)\b',query))
    for match in re.finditer(r'\b(?:co so|cs)\s*(\d+(?:(?: va)? \d+\b(?!\s*(?:gio|h|phut|thang)\b|[:/-]\s*\d))+)',query):
        branches.update(re.findall(r'\d+',match[1]))
    named_branches=set()
    for branch, place in LIBRARY_CAMPUS_NAMES.items():
        if re.search(r'\b(?:'+place+r')\b',query):
            named_branches.add(branch)
    if not branches.issubset(LIBRARY_CAMPUSES) or (branches and named_branches and not named_branches.issubset(branches)):
        return None
    return branches | named_branches


def normalized_clock_query(question):
    return normalize(re.sub(r'(?<=\d):\s*(?=\d)','h',unquoted_text(question)))


def _campus_query(question):
    raw = unquoted_text(question)
    raw = re.sub(r'(?<=\d):\s*(?=\d)', 'h', raw)
    raw = re.sub(r'(?<=\d)[/-](?=\d)', 'd', raw)
    return normalize(raw)


def _extract_clock_matches(question):
    nfc = unicodedata.normalize('NFC', unquoted_text(question))
    tagged = re.sub(r'(?<=\d):\s*(?=\d)', 'h', nfc)
    # Mark accented "tối" before folding so "tôi" (I) and "tới" (arrive) never shift morning hours.
    tagged = _ACCENTED_EVENING_RE.sub(' eveningcue ', tagged)
    folded = normalize(tagged)
    folded = re.sub(r'\bbuoi toi\b', 'buoi eveningcue', folded)
    folded = re.sub(r'\btoi (nay|qua|mai)\b', r'eveningcue \1', folded)
    return _HOURS_CLOCK_PARSE.findall(folded)


_HOLIDAY_CALENDAR_SOURCE = {
    'title': 'Bộ luật Lao động 2019 — Điều 112, ngày nghỉ lễ',
    'url': 'https://vanban.chinhphu.vn/?docid=198540&lang=vi&pageid=27160',
    'checked_at': '2026-12-20',
}
_HOLIDAY_POLICY_SOURCE = {
    'title': 'LIC UTH — Thời gian phục vụ các ngày lễ',
    'url': 'https://lic.ut.edu.vn/thu-vien-dien-tu/',
    'checked_at': '2026-12-20',
}
_HOLIDAY_CONTACT_SOURCE = {
    'title': 'LIC UTH — Liên hệ thư viện',
    'url': 'https://lic.ut.edu.vn/lien-he/',
    'checked_at': '2026-12-20',
}
# Do not infer adjacent days off, compensatory days, or lunar dates.
_FIXED_HOLIDAY_NAMES = {
    (1, 1): 'Tết Dương lịch', (4, 30): 'Ngày Chiến thắng',
    (5, 1): 'Ngày Quốc tế Lao động', (9, 2): 'Quốc khánh',
}
_HOLIDAY_DMY = re.compile(r'(?<![\d/-])(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?(?![\d/-])')
_HOLIDAY_ISO = re.compile(r'(?<![\d/-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d/-])')
_HOLIDAY_WORD_DATE = re.compile(r'\bngay (\d{1,2}) thang (\d{1,2})(?: nam (\d{4}))?\b')
_LUNAR_CALENDAR = re.compile(r'\b(?:am lich|tet nguyen dan|gio to hung vuong)\b')


_EXPLICIT_HOLIDAY_CORRECTION = re.compile(
    r'(?:(?:khong )?y (?:em|toi|minh) la|sua lai la) (?:ngay )?'
    r'(?:\d{1,2}d\d{1,2}d\d{4}|\d{4}d\d{1,2}d\d{1,2})'
    r'(?: (?:van )?' + _HOURS_CAMPUS_EXPR + r')?(?: nhe| a)?'
)


def _requested_clocks(clock_matches):
    clocks = set()
    for pre_part, hour, minute, post_part in clock_matches:
        part = post_part or pre_part
        hours = int(hour)
        if 1 <= hours < 12 and (part in ('chieu', 'toi', 'eveningcue', 'pm') or part == 'trua' and hours <= 2):
            hours += 12
        elif hours == 12 and part in ('sang', 'am'):
            hours = 0
        clocks.add((hours, int(minute or 0)))
    return clocks


def _requested_weekdays(q):
    labels = {normalize(label): i for i, label in enumerate(WEEKDAY_LABELS)}
    labels.update({f'thu {i+2}': i for i in range(6)})
    labels.update({f't{i+2}': i for i in range(6)})
    labels['cn'] = 6
    return {labels[match] for match in re.findall(r'\b(?:' + HOURS_DAY + r')\b', q)}


def _answer_lunar_holiday(question, q, *, qualify=None):
    """Give an explicit LIC confirmation notice for lunar holidays without invoking fixed solar calendar rules."""
    if not _LUNAR_CALENDAR.search(q) or re.search(r'\b(?:thu vien so|dspace|opac|thu vien mau|lien thu vien)\b', q):
        return None
    if not (asks_library_hours(q) or _HOLIDAY_SERVICE_HOURS.search(q)):
        return None
    if qualify is not None and not qualify():
        return None
    return result(
        'Theo thông tin công khai của LIC UTH, thư viện nghỉ phục vụ vào các ngày lễ, Tết (bao gồm Tết Nguyên đán và Giỗ Tổ Hùng Vương theo âm lịch). '
        'Vì lịch nghỉ Tết và các ngày lễ âm lịch thay đổi theo từng năm và thông báo nghỉ bù cụ thể của nhà trường, '
        'bạn không nên dựa vào giờ phục vụ thường lệ mà hãy theo dõi thông báo mới nhất hoặc [liên hệ thư viện](https://lic.ut.edu.vn/lien-he/) trước khi đến.',
        'needs_confirmation',
        [_HOLIDAY_POLICY_SOURCE, _HOLIDAY_CONTACT_SOURCE],
    )


def _answer_fixed_holiday(state, question, q, offsets, campuses, clock_matches, *, qualify=None):
    """Don't apply a weekly schedule to a fixed public holiday without a dated LIC notice."""
    if _LUNAR_CALENDAR.search(q) or re.search(r'\b(?:thu vien so|dspace|opac|thu vien mau|lien thu vien)\b', q):
        return None
    raw = unquoted_text(question)
    dmy_dates = _HOLIDAY_DMY.findall(raw) + _HOLIDAY_WORD_DATE.findall(q)
    dates = {(int(month), int(day), int(year) if year else None) for day, month, year in dmy_dates}
    dates.update((int(month), int(day), int(year)) for year, month, day in _HOLIDAY_ISO.findall(raw))
    explicit_date = bool(dates)
    relative = {today() + timedelta(days=offset) for offset in offsets}
    if not dates:
        dates = {(day.month, day.day, day.year) for day in relative}
    if not any((month, day) in _FIXED_HOLIDAY_NAMES for month, day, _ in dates):
        return None
    if qualify is not None and not qualify():
        return None
    if len(dates) != 1:
        return result('Bạn muốn kiểm tra lịch nghỉ của ngày nào? Hãy gửi một ngày cụ thể kèm năm.', 'clarify')
    month, day, year = next(iter(dates))
    try:
        selected = date(year, month, day) if year is not None else None
    except ValueError:
        return result('Năm bạn nhập không hợp lệ. Bạn hãy ghi lại ngày, tháng và năm.', 'clarify')
    if relative and (len(relative) != 1 or any(
        (value.month, value.day) != (month, day) or (selected is not None and value != selected)
        for value in relative
    )):
        return result('Ngày bạn ghi không khớp với mốc thời gian tương đối. Bạn muốn kiểm tra ngày nào?', 'clarify')
    if not selected and relative:
        selected = next(iter(relative))
    if explicit_date and selected is not None:
        weekdays = _requested_weekdays(q)
        if len(weekdays) == 1 and selected.weekday() not in weekdays:
            return result(
                f'Ngày {selected:%d/%m/%Y} là {WEEKDAY_LABELS[selected.weekday()]}. '
                'Bạn muốn kiểm tra theo ngày này hay theo thứ đã ghi?',
                'clarify',
            )
    clocks = _requested_clocks(clock_matches)
    if len(clocks) > 1 or any(hour > 23 or minute > 59 for hour, minute in clocks):
        return result('Bạn muốn xem lịch vào mấy giờ? Hãy gửi một giờ cụ thể, ví dụ 12:30.', 'clarify')
    clock = next((f'{hour:02d}:{minute:02d}' for hour, minute in clocks), None)
    label = selected.strftime('%d/%m/%Y') if selected else f'{day:02d}/{month:02d}'
    holiday = _FIXED_HOLIDAY_NAMES[month, day]
    requested_time = f' lúc {clock}' if clock else ''
    lines = [f'Ngày {label} là {holiday}.']
    refs = [_HOLIDAY_CALENDAR_SOURCE]
    notices = ()
    if selected:
        day_key = selected.isoformat()
        with state.db() as db:
            notices = db.execute(
                'SELECT * FROM schedules WHERE weekday=? AND valid_from=? AND valid_until=? ORDER BY branch,opens,id',
                (selected.weekday(), day_key, day_key),
            ).fetchall()
    missing = False
    for campus in campuses:
        rows = [row for row in notices if row['branch'] == campus and row['source_url'] and row['verified_by']]
        if not rows:
            missing = True
            lines.append(f'• Cơ sở {campus}: chưa xác nhận lịch riêng{requested_time}.')
            continue
        refs.extend(source(row) for row in rows)
        states = {bool(row['closed']) for row in rows}
        if len(states) > 1:
            missing = True
            lines.append(f'• Cơ sở {campus}: các lịch riêng chưa thống nhất về mở cửa hay nghỉ.')
            continue
        window = 'nghỉ phục vụ' if states == {True} else '; '.join(
            f"{row['opens']}–{row['closes']}" for row in rows
        )
        detail = _clock_verdict(clock, window)[2] if clock else window
        lines.append(f'• Cơ sở {campus}: {detail} (theo lịch riêng cho ngày này).')
    if missing:
        lines.append(
            'Theo thông tin công khai của LIC UTH, thư viện nghỉ vào các ngày lễ. '
            'Không nên dùng giờ làm việc thường lệ để lên lịch đi. '
            'Hãy kiểm tra thông báo riêng hoặc [liên hệ thư viện](https://lic.ut.edu.vn/lien-he/) trước khi đến.'
        )
        if not selected:
            lines.append('Bạn cho mình biết năm để đối chiếu đúng đợt nghỉ.')
        refs.extend((_HOLIDAY_POLICY_SOURCE, _HOLIDAY_CONTACT_SOURCE))
    return result('\n'.join(lines), 'needs_confirmation' if missing else 'answered', refs)


_HOLIDAY_SERVICE_HOURS = re.compile(r'\b(?:con|co) phuc vu\b')
_COMPOUND_READER_BOUNDARY = re.compile(
    r'[?;\n]+|,(?=\s+(?:v[àa]|c[òo]n|[đd][ồo]ng th[ờo]i)\b)'
    r'|(?<=\bkh[oô]ng)\s+v[àa]\s+',
    re.IGNORECASE,
)
_COMPOUND_READER_SCOPE_CHANGE = re.compile(
    r'\b(?:chi hoi|bo qua|dung (?:hoi|tra loi)|khong (?:hoi|can hoi|muon hoi|quan tam)|'
    r'sua lai la|y (?:em|toi|minh) la)\b'
)
_COMPOUND_CARD_ENTRY = re.compile(r'\bvao (?:duoc )?khong(?: a)?$')
_COMPOUND_UTH_PLACE = re.compile(
    r'\b(?:uth|dai hoc giao thong van tai (?:(?:thanh pho|tp) ho chi minh|tp hcm)|'
    r'thu vien (?:(?:o|tai) )?(?:co so|cs)\s*[123]|vo oanh|an khanh|to ky)\b'
)
_COMPOUND_OTHER_LIBRARY = re.compile(
    r'\b(?:bach khoa|hcmut|thu vien (?:cua )?(?:truong )?dai hoc (?!giao thong van tai\b))'
)


_READER_EXCLUDED = re.compile(r'^(?:(?:em|minh|toi) )?khong (?:(?:muon|can) )?hoi(?: ve)? (?P<topic>.+)$')
_READER_SELECTED = re.compile(r'^(?:(?:em|minh|toi) )?chi (?:(?:muon|can) )?(?:hoi|biet)(?: ve)? (?=\S)')
_READER_SELECT_BOUNDARY = re.compile(r'[,;.!?]\s*|\s+m[àa]\s+', re.IGNORECASE)
_READER_HOURS_TOPIC = re.compile(r'\b(?:gio (?:mo cua|dong cua|phuc vu|lam viec)|lich (?:mo cua|phuc vu|nghi))\b')


def _reader_selection(question, q):
    """Honor a literal 'not asking X, only asking Y' when Y is a supported public service."""
    if (len(question) > 600 or not _READER_EXCLUDED.match(q)
            or '://' in question or unquoted_text(question) != question):
        return None
    for boundary in _READER_SELECT_BOUNDARY.finditer(question):
        text = question[boundary.end():].strip()
        selected = normalize(text)
        lead = _READER_SELECTED.match(selected)
        if not lead:
            continue
        head = _READER_EXCLUDED.fullmatch(normalize(question[:boundary.start()]))
        if not head or len([p for p in _COMPOUND_READER_BOUNDARY.split(text) if p.strip()]) != 1:
            return None
        subject = head['topic']
        discarded_cards = mentioned_reader_credentials(subject)
        discarded_hours = subject == 'gio' or bool(_READER_HOURS_TOPIC.search(subject))
        if (discarded_hours == bool(discarded_cards)
                or _COMPOUND_READER_SCOPE_CHANGE.search(selected[lead.end():])
                or _COMPOUND_OTHER_LIBRARY.search(selected)):
            return None
        selected_cards = mentioned_reader_credentials(selected)
        if ((discarded_hours and selected_cards)
                or (discarded_cards == {'vneid'} and selected_cards == {'app'})):
            return text, 'card'
        if (discarded_cards and not selected_cards and _COMPOUND_UTH_PLACE.search(selected)
                and re.search(_HOURS_PLACE, selected) and not GROUP_ROOM.search(selected)):
            return text, 'hours'
        return None
    return None


def _selected_reader_answer(state, question, q, load_published):
    selection = _reader_selection(question, q)
    if not selection:
        return None
    text, topic = selection
    reply = None
    if topic == 'card':
        card = reader_card_guidance(text, (), is_courtesy=is_courtesy)
        if card:
            reply = result(*card)
    else:
        selected = normalize(text)
        if asks_library_hours(selected):
            reply = answer_library_hours(state, text, selected, (), get_published_rows=load_published)
        elif _HOLIDAY_SERVICE_HOURS.search(selected):
            branches = requested_campuses(_campus_query(text))
            if branches is not None:
                offsets = {DAY_OFFSETS[match] for match in re.findall(
                    r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', selected,
                )}
                reply = _answer_fixed_holiday(
                    state, text, selected, offsets,
                    tuple(sorted(branches)) or LIBRARY_CAMPUSES, _extract_clock_matches(text),
                )
    return {**reply, '_summary_question': text} if reply is not None else None


def _compound_holiday_card(state, question, *, load_published=None):
    """Compose two explicit public questions (holiday or weekday hours + reader card) cleanly."""
    if len(question) > 600 or '://' in question or unquoted_text(question) != question:
        return None
    parts = [part.strip() for part in _COMPOUND_READER_BOUNDARY.split(question) if part.strip()]
    if len(parts) != 2:
        return None
    folded = [normalize(part) for part in parts]
    if any(_COMPOUND_READER_SCOPE_CHANGE.search(part) for part in folded):
        return None
    hours = [i for i, q in enumerate(folded)
             if (asks_library_hours(q) or _HOLIDAY_SERVICE_HOURS.search(q))
             and re.search(_HOURS_PLACE, q) and not GROUP_ROOM.search(q)]
    if len(hours) != 1:
        return None
    h = hours[0]
    c = 1 - h
    q = folded[h]
    if not _COMPOUND_UTH_PLACE.search(q) or _COMPOUND_OTHER_LIBRARY.search(q):
        return None
    branches = requested_campuses(_campus_query(parts[h]))
    if branches is None:
        return None

    card = None

    def qualify():
        nonlocal card
        card = reader_card_guidance(
            parts[c], (), is_courtesy=is_courtesy,
            library_entry=bool(_COMPOUND_CARD_ENTRY.search(folded[c])),
        )
        return card is not None

    offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', q)}
    hours_reply = _answer_fixed_holiday(
        state, parts[h], q, offsets,
        tuple(sorted(branches)) or LIBRARY_CAMPUSES, _extract_clock_matches(parts[h]),
        qualify=qualify,
    )
    if hours_reply is None:
        hours_reply = _answer_lunar_holiday(parts[h], q, qualify=qualify)
    if hours_reply is None or card is None:
        return None
    card_answer, card_status, card_refs = card
    sections = [('Giờ phục vụ', hours_reply['answer'], hours_reply['sources']),
                ('Giấy tờ vào thư viện', card_answer, card_refs)]
    if h != 0:
        sections.reverse()
    statuses = {hours_reply['status'], card_status}
    # Keep evidence visible when one of the two sections can answer and the other needs clarification.
    status = 'answered' if statuses == {'answered'} else 'needs_confirmation'
    return result(
        '\n\n'.join(f'**{label}**\n\n{answer}' for label, answer, _ in sections),
        status,
        [ref for _, _, refs in sections for ref in refs],
    )


_WEEK_OFFSET = {'nay': 0, 'sau': 1, 'toi': 1, 'truoc': -1}


def _asked_date(question, q):
    """The one calendar day a reader names, as (date, came from "tuần sau"), or (None, False).

    "25/12" and "ngày 28" leave out the year or month, so the nearest one is meant.
    """
    now, raw, named = today(), unquoted_text(question), set()
    if re.search(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b.*\bva\b|\bva\b.*\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', q):
        # "Hôm nay và ngày 23/12" names two days.
        return None, False
    week = re.search(r'\b(' + HOURS_DAY + r') tuan (nay|sau|toi|truoc)\b', q)
    if week:
        weekday = next(iter(_requested_weekdays(week[1])))
        return now + timedelta(days=weekday - now.weekday() + 7 * _WEEK_OFFSET[week[2]]), True
    for day, month, year in _HOLIDAY_DMY.findall(raw) + _HOLIDAY_WORD_DATE.findall(q):
        choices = []
        for value in ([int(year)] if year else [now.year - 1, now.year, now.year + 1]):
            with suppress(ValueError):
                choices.append(date(value, int(month), int(day)))
        named.add(min(choices, key=lambda value: abs((value - now).days), default=None))
    if not named and (only := re.search(r'\bngay (\d{1,2})(?! (?:thang )?\d)\b', q)):
        for step in range(3):
            month = now.month + step
            with suppress(ValueError):
                value = date(now.year + (month - 1) // 12, (month - 1) % 12 + 1, int(only[1]))
                if value >= now:
                    named.add(value)
                    break
    chosen = next(iter(named)) if len(named) == 1 else None
    return (chosen, False) if chosen and abs((chosen - now).days) <= 366 else (None, False)


def answer_library_hours(state, question, q, history, *, get_published_rows=None):
    load_published = get_published_rows or (lambda: published_rows(state.db))
    branch_query = _campus_query(question)
    calendar_question = question
    clock_query=normalized_clock_query(question)
    clock_matches=_extract_clock_matches(question)
    date_pattern = r'\b(?:'+ '|'.join(DAY_OFFSETS) +'|'+HOURS_DAY+r'|ngay le|nghi le|tet)\b'
    if not asks_library_hours(q):
        if _EXPLICIT_HOLIDAY_CORRECTION.fullmatch(branch_query):
            latest_user = next((turn['content'] for turn in reversed(history or []) if turn['role'] == 'user'), '')
            previous_q = normalize(unquoted_text(latest_user))
            if (re.search(_HOURS_PLACE, previous_q) and asks_library_hours(previous_q)
                    and not _CAMPUS_SERVICE_EXCLUSIONS.search(previous_q)):
                branches = requested_campuses(branch_query) or requested_campuses(_campus_query(latest_user))
                if branches is not None:
                    holiday = _answer_fixed_holiday(
                        state, question, q, set(), tuple(sorted(branches)) or LIBRARY_CAMPUSES,
                        clock_matches or _extract_clock_matches(latest_user),
                    )
                    if holiday is not None:
                        return holiday
        is_campus_day = bool(HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(clock_query))
        campus_turn = branch_query if (is_campus_day or HOURS_CAMPUS_FOLLOWUP.fullmatch(clock_query)) else None
        date_turn = q if (is_campus_day or HOURS_FOLLOWUP.fullmatch(clock_query)) else None
        if not (campus_turn or date_turn or HOURS_TIME_FOLLOWUP.fullmatch(clock_query)):
            return None
        recent_hours = ''
        schedule = None
        for turn in reversed(history or []):
            if turn['role'] != 'user':
                if not recent_hours:
                    displayed = normalize(re.sub(r'\b\d{1,2}:\d{2}\b', ' ', turn['content']))
                    schedule = _parse_displayed_schedule(turn['content'])
                    if schedule or displayed.startswith((
                        'lich phuc vu ',
                        'thu vien uth ap dung lich chung ',
                        'gio phuc vu thu vien uth ',
                        'dia chi va gio phuc vu thu vien uth ',
                    )):
                        recent_hours = displayed
                continue
            previous = normalize(unquoted_text(turn['content']))
            previous_campus = _campus_query(turn['content'])
            previous_clock=normalized_clock_query(turn['content'])
            clock_matches=clock_matches or _extract_clock_matches(turn['content'])
            if asks_library_hours(previous):
                branch_query = campus_turn or previous_campus
                q = date_turn or previous
                if not date_turn:
                    calendar_question = turn['content']
                break
            if is_courtesy(previous):
                continue
            if HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(previous_clock):
                campus_turn = campus_turn or previous_campus
                date_turn = date_turn or previous
            elif HOURS_CAMPUS_FOLLOWUP.fullmatch(previous_clock):
                campus_turn = campus_turn or previous_campus
            elif HOURS_FOLLOWUP.fullmatch(previous_clock):
                date_turn = date_turn or previous
            elif not HOURS_TIME_FOLLOWUP.fullmatch(previous_clock):
                return None
        else:
            # A recent displayed schedule can outlast the original question in the six-message window.
            if not recent_hours:
                return None
            branch_query = campus_turn or recent_hours
            q = date_turn or (schedule['weekday'] if schedule else '')
            if schedule:
                if not clock_matches and schedule.get('hour'):
                    clock_matches=[('',schedule['hour'],schedule['minute'],'')]
                if not date_turn and schedule.get('date'):
                    current=today()
                    q=next((term for term,delta in DAY_OFFSETS.items()
                            if (current+timedelta(days=delta)).strftime('%d %m %Y')==schedule['date']),None)
                    if q is None:
                        return result('Bạn muốn xem lịch cho ngày nào?', 'clarify')

    branches = requested_campuses(branch_query)
    if branches is None:
        return result('Bạn muốn xem giờ phục vụ ở cơ sở 1, 2 hay 3?', 'clarify')
    campuses = tuple(sorted(branches)) or LIBRARY_CAMPUSES
    branch = next(iter(branches)) if len(branches)==1 else None
    location = (f' tại cơ sở {branch}' if branch else ' tại cả ba cơ sở' if len(campuses)==3
                else f' tại cơ sở {campuses[0]} và {campuses[1]}')
    references = [HOURS_SOURCE]
    offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:'+ '|'.join(DAY_OFFSETS) +r')\b',q)}
    if (not re.search(date_pattern, q) and re.search(r'\b' + HOURS_NOW + r'\b', q)
            and not (_HOLIDAY_DMY.search(calendar_question) or _HOLIDAY_ISO.search(calendar_question)
                     or _HOLIDAY_WORD_DATE.search(q))):
        offsets = {0}
    asked_day, from_week = _asked_date(calendar_question, q)
    if from_week:
        offsets = {(asked_day - today()).days}
    holiday = _answer_fixed_holiday(state, calendar_question, q, offsets, campuses, clock_matches)
    if holiday is not None:
        return holiday

    lunch = LUNCH_HOURS.search(q)
    contact = None
    if lunch or re.search(r'\b(lien he|hoi) o dau\b',q):
        contacts = [row for row in load_published() if row['category']=='hours_contact']
        contact = max(contacts,key=lambda row:row['checked_at'],default=None)
    if lunch:
        answer=f'Hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa{location}. Bạn nên xác nhận trước khi đến vào buổi trưa.'
        if contact:
            answer+='\n\n'+contact['answer']
            references.append(source(contact))
        return result(answer,'needs_confirmation',references)
    if contact:
        return result(contact['answer'],sources=[source(contact)])

    addresses, dir_source = _campus_directory(load_published)
    general = (f'Giờ phục vụ thư viện UTH{location} (theo hướng dẫn LIC 2024/11):\n'
               + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses))
    if re.search(r'\b(?:hai (?:nguon|moc)|ban huong dan khac)\b',q) and '20:30' in unquoted_text(question):
        older=next((row for row in load_published() if row['category']=='hours_reference'
                    and '/uploads/2022/10/' in row['source_url'] and '07:30–20:30' in row['answer']),None)
        if older:
            answer=('Mốc 20:30 nằm ở trang 12 của hướng dẫn LIC lưu trong thư mục 2022/10, '
                    'ở phần giờ phục vụ từ thứ Hai đến thứ Sáu của cơ sở 1. Mốc 18:30 nằm ở trang 12 '
                    'của hướng dẫn lưu trong thư mục 2024/11, ở phần lịch chung từ thứ Hai đến thứ Sáu. '
                    'Bạn nên dùng mốc 18:30 theo lịch chung để lên kế hoạch. Nếu đi vào một ngày cụ thể, '
                    'hãy kiểm tra thông báo của thư viện xem cơ sở đó có lịch riêng hay không.')
            current = re.search(r'\b(hom nay|bay gio|hien nay|hien tai|con ap dung|toi nay|ngay mai)\b', q)
            if current:
                answer += ' Chưa có xác nhận giờ đóng cửa riêng cho ngày bạn hỏi.'
                notices = [r for r in load_published() if r['category'] == 'hours' and r.get('source_url')]
                if len(notices) == 1:
                    answer += ' Thông báo ngoài giờ trước đây không xác nhận mốc 20:30 vẫn áp dụng hiện nay.'
                    references.append(source(notices[0]))
            return result(answer, 'needs_confirmation' if current else 'answered', sources=[source(older),*references])
    with_dir = [*references, dir_source]
    if re.search(r'\b(nguon nao|hai nguon|ban huong dan khac|thuong le|mac dinh)\b',q):
        return result(general,sources=with_dir)
    if re.search(r'\b(ngay le|nghi le|tet)\b',q):
        answer = (
            f'Lịch phục vụ ngày Lễ, Tết{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours('nghỉ phục vụ vào ngày Lễ, Tết.', campuses=campuses, addresses=addresses)
        )
        return result(answer,sources=with_dir)

    q = re.sub(r'\bthu bya\b','thu bay',q)
    days = _requested_weekdays(q)
    clocks = _requested_clocks(clock_matches)
    if len(clocks)>1 or any(hour>23 or minute>59 for hour,minute in clocks):
        return result('Bạn muốn xem giờ phục vụ vào mấy giờ? Hãy gửi một giờ cụ thể, ví dụ 15:30.', 'clarify')
    clock=next((f'{hour:02d}:{minute:02d}' for hour,minute in clocks),None)
    if not clock and offsets=={0} and re.search(r'\b(?:bay gio|luc nay|'+HOURS_NOW+r')\b',q):
        clock=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M')
    midday=clock is not None and '12:00'<=clock<'13:00'
    if asked_day and (from_week or not offsets):
        if days and asked_day.weekday() not in days:
            return result(f'Ngày {asked_day:%d/%m/%Y} là {WEEKDAY_LABELS[asked_day.weekday()]}. '
                          'Bạn muốn kiểm tra theo ngày này hay theo thứ đã ghi?', 'clarify')
        offsets, days = {(asked_day - today()).days}, set()
    elif not offsets and not clock and (len(days) > 1 and not re.search(r'\b(?:den|toi)\b', q)
                                        or not days and re.search(r'\btuan (?:nay|sau|toi)\b', q)):
        # The weekly table already lists every day asked about.
        return result(general, sources=with_dir)
    weekday_range = (
        not offsets
        and not clock
        and days == {0, 4}
        and bool(re.search(r'\b(?:thu (?:hai|2)|t2) (?:den|toi) (?:thu (?:sau|6)|t6)\b', q))
    )
    if weekday_range:
        return result(
            f'Lịch phục vụ Thứ Hai đến Thứ Sáu{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours(f'{WEEKDAY_HOURS[0]}.', campuses=campuses, addresses=addresses),
            sources=with_dir,
        )
    if (len(offsets)>1 or len(days)>1 or (offsets and days)
            or (not asked_day and (re.search(r'\b(hom qua|tuan sau|tuan truoc|ngay \d+|thang \d+)\b',q)
                                   or re.search(r'\b\d{1,2}[/-]\d{1,2}\b',question)))):
        return result('Bạn muốn xem lịch cho hôm nay, ngày mai hay một thứ cụ thể trong tuần?', 'clarify')
    if not offsets and not days:
        if clock:
            if midday:
                midday_notice = (
                    f'Chưa xác nhận được{location} có mở cửa lúc {clock} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses)
                )
                return result(midday_notice,'needs_confirmation',with_dir)
            service_days=[label for label,window in zip(WEEKDAY_LABELS,WEEKDAY_HOURS)
                          if clock_service(clock,window)=='trong khung giờ phục vụ']
            if not service_days:
                return result(
                    f'Không, lúc {clock} nằm ngoài giờ phục vụ{location} vào tất cả các ngày trong tuần.\n'
                    + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                    sources=with_dir,
                )
            when = f'{service_days[0]} đến {service_days[-1]}' if len(service_days) > 2 else ' và '.join(service_days)
            return result(
                f'Có, lúc {clock} nằm trong khung giờ phục vụ{location} vào {when}.\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                sources=with_dir,
            )
        return result(general,sources=with_dir)
    if not offsets:
        weekday = next(iter(days))
        hours = WEEKDAY_HOURS[weekday]
        if clock:
            if midday and weekday!=6:
                midday_notice = (
                    f'Chưa xác nhận được{location} có mở cửa lúc {clock} vào {WEEKDAY_LABELS[weekday]} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(f'{hours} (chưa rõ giờ nghỉ trưa).', campuses=campuses, addresses=addresses)
                )
                return result(midday_notice,'needs_confirmation',with_dir)
            is_open, detail, line_verdict = _clock_verdict(clock, hours)
            if branch:
                if is_open:
                    lead = f'Có, cơ sở {branch} mở cửa lúc {clock} vào {WEEKDAY_LABELS[weekday]} ({detail}, trong khung giờ phục vụ {hours}).'
                elif weekday == 6:
                    lead = f'Không, cơ sở {branch} nghỉ phục vụ vào {WEEKDAY_LABELS[weekday]} (lúc {clock} nằm ngoài giờ phục vụ).'
                else:
                    lead = f'Không, cơ sở {branch} {detail} lúc {clock} vào {WEEKDAY_LABELS[weekday]} (ngoài giờ phục vụ; khung giờ phục vụ là {hours}).'
                return result(
                    lead + '\n' + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11).', campuses=campuses, addresses=addresses),
                    sources=with_dir,
                )
            return result(
                f'{WEEKDAY_LABELS[weekday]}, lúc {clock}{location}: {line_verdict}.\n\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                sources=with_dir,
            )
        return result(
            f'Lịch phục vụ {WEEKDAY_LABELS[weekday]}{location} (theo hướng dẫn LIC 2024/11):\n'
            + campus_hours(f'{hours}.', campuses=campuses, addresses=addresses),
            sources=with_dir,
        )

    selected = today()+timedelta(days=next(iter(offsets)))
    weekday = selected.weekday()
    with state.db() as db:
        rows = db.execute('''SELECT * FROM schedules WHERE weekday=? AND valid_from<=? AND valid_until>=?
                             ORDER BY branch,opens,id''',(weekday,selected.isoformat(),selected.isoformat())).fetchall()
    overrides = {}
    override_windows = {}
    clock_overrides = {}
    for campus in campuses:
        candidates = [row for row in rows if row['branch']==campus]
        if not candidates:
            continue
        spans = [(date.fromisoformat(row['valid_until'])-date.fromisoformat(row['valid_from'])).days for row in candidates]
        shortest = min(spans)
        applicable = [row for row,span in zip(candidates,spans) if span==shortest]
        window = 'nghỉ phục vụ' if any(row['closed'] for row in applicable) else '; '.join(f"{row['opens']}–{row['closes']}" for row in applicable)
        override_windows[campus] = window
        if clock:
            _, _, verdict_line = _clock_verdict(clock, window)
            clock_overrides[campus] = f'{verdict_line}.'
        notes = ' '.join(row['note'] for row in applicable if row['note'])
        overrides[campus]=f'{window}. {notes}'.strip()
        references.extend(source(row) for row in applicable)

    label = f'{WEEKDAY_LABELS[weekday]} {selected:%d/%m/%Y}'
    hours = WEEKDAY_HOURS[weekday]
    use_default = len(overrides) != len(campuses)
    if (use_default and re.search(r'\b(?:ngay le|le loc|nghi le|tet)\b', q)
            and re.search(r'\b(?:goi dien|lien lac|lien he|gui mail|email|hotline)\b', q)):
        guides = [r for r in load_published() if r['category'] == 'hours_contact'
                  and r['status'] in ('verified', 'reviewed_public')]
        notices = [r for r in load_published() if r['category'] == 'hours']
        if len(guides) == 1 and len(notices) == 1 and not overrides:
            return result(f'Mình chưa có lịch ngoại lệ xác nhận giờ mở cửa ngày {selected:%d/%m/%Y}{location}. '
                          'Lịch thường lệ có thể thay đổi vào ngày lễ.\n\n' + guides[0]['answer'],
                          'needs_confirmation', [source(notices[0]), source(guides[0])])
    final_sources = [*(references if use_default else references[1:]), dir_source]
    if clock:
        uncertain = use_default and midday and weekday != 6
        if branch:
            window = override_windows.get(branch, hours)
            has_override = branch in overrides
            if not has_override and midday and weekday != 6:
                midday_notice = (
                    f'Chưa xác nhận được cơ sở {branch} có mở cửa lúc {clock} vào {label} hay không vì hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa. '
                    f'Bạn nên xác nhận với thư viện trước khi đến lúc {clock}.\n'
                    + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11, chưa rõ giờ nghỉ trưa).', campuses=campuses, addresses=addresses)
                )
                return result(midday_notice, 'needs_confirmation', final_sources)
            is_open, detail, _ = _clock_verdict(clock, window)
            if is_open:
                lead = f'Có, cơ sở {branch} mở cửa lúc {clock} vào {label} ({detail}, trong khung giờ phục vụ {window}).'
            elif window == 'nghỉ phục vụ':
                lead = f'Không, cơ sở {branch} nghỉ phục vụ vào {label} (lúc {clock} nằm ngoài giờ phục vụ).'
            else:
                lead = f'Không, cơ sở {branch} {detail} lúc {clock} vào {label} (ngoài giờ phục vụ; khung giờ phục vụ là {window}).'
            line_detail = overrides[branch] if has_override else f'{hours} (theo hướng dẫn LIC 2024/11).'
            return result(
                lead + '\n' + campus_hours(line_detail, campuses=campuses, addresses=addresses),
                'answered',
                final_sources,
            )
        _, _, default_verdict = _clock_verdict(clock, hours)
        usual = (
            f'chưa xác nhận được lúc {clock} (hướng dẫn LIC 2024/11 chưa ghi rõ giờ nghỉ trưa; khung giờ {hours}).'
            if uncertain else f'{default_verdict} (theo hướng dẫn LIC 2024/11).'
        )
        if not clock_overrides:
            # Every campus keeps the same hours, so the verdict is said once.
            return result(
                f'{label}, lúc {clock}{location}: {usual}\n\n'
                + campus_hours(WEEKLY_LINE, campuses=campuses, addresses=addresses),
                'needs_confirmation' if uncertain else 'answered',
                final_sources,
            )
        return result(
            f'{label}, lúc {clock}{location}:\n' + campus_hours(usual, clock_overrides, campuses, addresses=addresses),
            'needs_confirmation' if uncertain else 'answered',
            final_sources,
        )
    if branch and overrides:
        return result(
            f'Lịch phục vụ {label} tại cơ sở {branch}:\n' + campus_hours(overrides[branch], campuses=campuses, addresses=addresses),
            sources=final_sources,
        )
    return result(
        f'Lịch phục vụ {label}{location}:\n'
        + campus_hours(f'{hours} (theo hướng dẫn LIC 2024/11).', overrides, campuses, addresses=addresses),
        sources=final_sources,
    )


_CAMPUS_SERVICE_EXCLUSIONS = re.compile(
    r'\b(?:muon(?! (?:hoi|biet|xem|den|di|tim duong)\b)|tra|gia han|phi|' + PENALTY_WORD + r'|qua han|han tra|phong hoc|hoc nhom|'
    r'may tinh|internet|wifi|the (?:sinh vien|ban doc|thu vien)|dong phuc|opac|dspace|'
    r'thu vien so|sach|tai lieu|luan van|luan an|khoa luan|giao trinh|ebook|'
    r'lien thu vien|mltv|xuat ban|lop |tap huan|huong dan|proquest|stinet|doab|doaj|'
    r'co so du lieu|tai khoan|mat khau|lien he|ho tro|email|sdt|so dien thoai|hotline|gui|dat phong|dat cho|'
    r'photo|scan|in an)\b'
)
_CAMPUS_LOCATION_INTENT = re.compile(
    r'\b(?:o dau|nam o dau|dia chi|vi tri|duong nao|phuong nao|quan nao|phong nao|khu nao|'
    r'lau may|tang may|cho nao|co may co so|co nhung co so nao|co cac co so nao|gom nhung co so nao|'
    r'cac co so|danh sach co so|thong tin(?: ve)?)\b'
)
_EXPLICIT_CAMPUS_CUE = re.compile(r'\b(?:co so|cs\s*\d+|thu vien|uth|lic)\b')


def _has_campus_history(history):
    for turn in reversed((history or [])[-8:]):
        text = normalize(turn.get('content') or '')
        if _EXPLICIT_CAMPUS_CUE.search(text) or requested_campuses(text):
            return True
    return False


def answer_campus_info(state, intent_q, history, *, get_published_rows=None):
    if _CAMPUS_SERVICE_EXCLUSIONS.search(intent_q):
        return None
    load_published = get_published_rows or (lambda: published_rows(state.db))
    branches = requested_campuses(intent_q)
    if branches is None:
        if re.search(r'\b(?:co so|cs)\s*\d+\b', intent_q):
            return result(
                'Thư viện UTH hiện có thông tin đã đối chiếu cho 3 cơ sở (Cơ sở 1, Cơ sở 2 và Cơ sở 3). '
                'Mình chưa có thông tin xác nhận về cơ sở bạn nêu; bạn muốn xem địa chỉ và giờ phục vụ của cơ sở 1, 2 hay 3?',
                'clarify',
            )
        return None
    has_cue = bool(_EXPLICIT_CAMPUS_CUE.search(intent_q))
    is_location_q = bool(_CAMPUS_LOCATION_INTENT.search(intent_q))
    is_campus_followup = bool(HOURS_CAMPUS_FOLLOWUP.fullmatch(intent_q))
    if branches:
        if not (has_cue or (is_campus_followup and _has_campus_history(history))):
            return None
        if not (is_location_q or is_campus_followup or re.fullmatch(
            r'(?:(?:cho (?:toi|minh|em|e) (?:hoi|biet) )?)?(?:(?:thu vien )?(?:co so|cs)\s*[123](?: cua truong(?: uth)?)?|'
            r'(?:thu vien )?(?:co so|cs)(?: (?:o|tai))? (?:' + _CAMPUS_PLACE_NAMES + r')(?: cua truong(?: uth)?)?)(?: a)?',
            intent_q,
        )):
            return None
        campuses = tuple(sorted(branches))
    else:
        if not (has_cue and is_location_q):
            return None
        if not re.search(r'\b(?:thu vien|co so)\b', intent_q):
            return None
        campuses = LIBRARY_CAMPUSES

    addresses, dir_source = _campus_directory(load_published)
    branch = campuses[0] if len(campuses) == 1 else None
    location = (f' tại cơ sở {branch}' if branch else ' tại cả ba cơ sở' if len(campuses) == 3
                else f' tại cơ sở {campuses[0]} và {campuses[1]}')
    if branch:
        answer = (
            f'Địa chỉ và giờ phục vụ Thư viện UTH{location}:\n'
            f'• Cơ sở {branch}: {addresses[branch]}.\n'
            f'• Giờ phục vụ (theo hướng dẫn LIC 2024/11): {WEEKLY_LINE}'
        )
    else:
        answer = (
            f'Địa chỉ và giờ phục vụ Thư viện UTH{location}:\n'
            + '\n'.join(f'• Cơ sở {c}: {addresses[c]}.' for c in campuses)
            + f'\n\nGiờ phục vụ chung (theo hướng dẫn LIC 2024/11):\n{WEEKLY_LINES}'
        )
    return result(answer, 'answered', [dir_source, HOURS_SOURCE])


def library_subject(question):
    return bool(re.search(
        r'\b(thu vien|opac|uth|lic|dspace|thu vien so|doab|doaj|phong doc|phong hoc nhom|'
        r'the (?:sinh vien|thu vien|ban doc)|sdt|so dien thoai|hotline|luu chieu|'
        r'sach|tai lieu|luan van|luan an|khoa luan|do an|giao trinh|bai giang|'
        r'gia han|qua han|han tra|muon tra|muon (?:cuon|quyen|toi da|bao lau|duoc (?:may|bao nhieu) ngay)|'
        r'mo cua|dong cua|gio phuc vu|lich phuc vu|lich lam viec|proquest|stinet|'
        r'xep gia|ky hieu xep gia|ma xep gia|nxb|isbn|ddc|ebook|'
        r'ma (?:opac|bieu ghi|tai lieu|sach) \d+|bieu ghi \d+|'
        r'(?:co so|cs)\s*[123]|(?:co so|cs)(?: (?:o|tai))? (?:' + _CAMPUS_PLACE_NAMES + r')|'
        r'(?:cac )?co so (?:cua truong|cua thu vien|uth|dao tao))\b',
        normalize(question),
    ))


def outside_definition(question):
    return bool(re.search(r'\b(la gi|nghia la gi|dinh nghia|khai niem|giai thich)\b',normalize(question))) and not library_subject(question)


def library_question(question,history=None):
    if library_subject(question):
        return True
    followup=r'^(con|vay|the|thi|bao nhieu|khi nao|may gio|o dau|duoc khong|co khong|co phuc vu|ngay|hom nay|mai|thu|chu nhat|tai sao|vi sao|gi|sao|them|tiep|khac)\b'
    if outside_definition(question) or not re.search(followup,normalize(question)):
        return False
    for turn in reversed((history or [])[-12:]):
        if turn['role']=='user':
            if library_subject(turn['content']):
                return True
            if not re.search(followup,normalize(turn['content'])):
                break
    return False


def _extract_publisher(book):
    match = _PUBLISHER_LINE.search(book.get('description') or '')
    if not match:
        return ''
    return ' '.join(match[1].split()).strip(' ;,.')


def _extract_ddc(book):
    match = _DDC_LINE.search(book.get('description') or '')
    if not match:
        return ''
    return ' '.join(match[1].split()).strip()


def _extract_conversation_slots(history):
    """Scan continuous follow-up turns beyond the 6-message LLM window without crossing topic boundaries."""
    active_book_ids = []
    active_list_book_ids = []
    active_topic = ''
    active_branch = None
    stopped_books = False
    stopped_list = False
    for turn in reversed(history or []):
        if turn['role'] == 'assistant':
            if not stopped_books:
                turn_ids = turn.get('book_ids') or []
                remembered_list = turn.get('list_book_ids') or []
                if turn_ids and not active_book_ids:
                    active_book_ids = list(turn_ids)
                    if len(turn_ids) > 1:
                        active_list_book_ids = list(turn_ids)
                        stopped_list = True
                    elif turn_ids[0] in remembered_list:
                        active_list_book_ids = list(remembered_list)
                        stopped_list = True
                    stopped_books = True
                if not active_topic and turn.get('context_query'):
                    active_topic = turn['context_query']
            elif not stopped_list:
                turn_ids = turn.get('book_ids') or []
                if len(turn_ids) > 1 and not active_list_book_ids:
                    active_list_book_ids = list(turn_ids)
                    stopped_list = True
                if not active_topic and turn.get('context_query'):
                    active_topic = turn['context_query']
            if active_branch is None:
                found_branches = requested_campuses(normalize(turn.get('content') or ''))
                if found_branches and len(found_branches) == 1:
                    active_branch = next(iter(found_branches))
            continue
        content = turn.get('content') or ''
        norm = normalize(content)
        if active_branch is None:
            found_branches = requested_campuses(norm)
            if found_branches and len(found_branches) == 1:
                active_branch = next(iter(found_branches))
        if not is_courtesy(norm):
            if not stopped_books:
                if (is_book_request(content) or direct_document_question(content)
                        or book_position(content) is not None or not book_followup(content)):
                    if not active_topic and is_book_request(content):
                        active_topic = content
                    stopped_books = True
                    stopped_list = True
            elif not stopped_list and (is_book_request(content) or book_format_filter(content) or not book_followup(content)):
                if not active_topic and is_book_request(content):
                    active_topic = content
                stopped_list = True
    return {
        'active_book_ids': active_book_ids,
        'active_list_book_ids': active_list_book_ids,
        'active_topic': active_topic,
        'active_branch': active_branch,
    }


_OUTSIDE_TASK = re.compile(
    r'\b(?:(?:viet|tao|sinh|sua|fix|debug|chay) (?:giup (?:toi|minh|em|e) )?(?:code|ma nguon|chuong trinh|script|bai van|essay|email|tho)'
    r'|giai (?:giup (?:toi|minh|em|e) )?(?:toan|bai tap|phuong trinh)'
    r'|dich (?:giup (?:toi|minh|em|e) )?(?:sang tieng|doan van|cau nay))\b'
    r'|^\d+(?: (?:x|cong|tru|nhan|chia))?(?: \d+)+ (?:bang|la)(?: (?:may|bao nhieu))?(?: (?:vay|a|the))*$'
)
# "Viết hộ em luận văn về logistics" asks for the paper, not for a book about it.
_WRITE_MY_PAPER = re.compile(
    r'(?:(?:hay|ban|nho ban|co the|vui long|lam on) )*(?:(?:viet|lam|soan|tao|lap)(?: (?:giup|ho|gium|dum|cho|thay|toi|minh|em|e|to|voi))+|(?:giup|ho|nho|giup do)(?: (?:toi|minh|em|e|to|voi))+ (?:viet|lam|soan|tao|lap))'
    r'(?: (?:mot|bai|phan|toan bo|ca|cai|chuong \d+|mo dau|ket luan))* '
    r'(?P<paper>de cuong(?: (?:luan van|khoa luan|do an|tieu luan|bao cao))?|luan van|luan an|khoa luan|do an|tieu luan|bai luan|bao cao|bai tap(?: lon)?)\b(?P<rest>.*)')


_HOW_TO_WRITE = re.compile(r'(?:(?:huong dan|cho (?:toi|minh|em) hoi|chi (?:toi|minh|em)) )*(?:cach|lam sao(?: de)?|lam the nao(?: de)?) (?:viet|lam|trinh bay|lap) '
                           r'(?:mot |bai )?(?:de cuong(?: luan van| khoa luan| do an)?|luan van|luan an|khoa luan|do an|tieu luan)(?: tot nghiep)?(?: (?:nhu the nao|the nao|ra sao))?')


# The same request with "giúp" at the end: "viết luận văn logistics giúp em với".
_PAPER_FOR_ME = re.compile(
    r'(?:(?:toi|minh|em|e|to|nho|muon|ban|bot|can) )*(?:viet|lam|soan)(?: (?:mot|bai|cai))* (?:de cuong|luan van|luan an|khoa luan|do an|tieu luan|bao cao|bai tap lon)(?: \w+){0,4}'
    r' (?:giup|ho|dum|gium|thay|cho)(?: (?:toi|minh|em|e|to|voi|nhe|di|a|duoc|khong))*')


def _write_my_paper(question):
    q = normalize(question)
    asked_how = _HOW_TO_WRITE.fullmatch(q)
    if not asked_how and not _WRITE_MY_PAPER.fullmatch(q) and not _PAPER_FOR_ME.fullmatch(q):
        return None
    topic = re.search(r'\b(?:về|ve|đề tài|de tai)\s+(?!đề tài\b|de tai\b)([^?!.;,]{2,60})', question, re.IGNORECASE)
    topic = ' '.join(topic[1].split()) if topic else ''
    suggestions = ([f'Tìm luận văn về {topic}', f'Tìm sách về {topic}'] if topic
                   else ['Tìm luận văn về logistics', 'Tìm tài liệu cho đồ án học máy']) + ['Cách trích dẫn tài liệu tham khảo']
    return result(
        ('Quy định trình bày do khoa ban hành, bạn hỏi giảng viên hướng dẫn nhé. ' if asked_how
         else 'Mình không viết hộ luận văn, đồ án hay bài tập. ')
        + 'Mình giúp bạn phần tài liệu:\n\n'
        '- Tìm luận văn, đồ án cùng đề tài để tham khảo cách trình bày.\n'
        '- Gợi ý sách và giáo trình nền tảng.\n'
        '- Tạo trích dẫn APA 7 hoặc IEEE cho tài liệu bạn chọn.\n\n'
        + ('Bấm một gợi ý bên dưới để bắt đầu.' if topic else 'Bạn cho mình biết đề tài nhé.'),
        'clarify', suggestions=suggestions)


_BOOK_NOUN = r'(?:cuon|quyen|sach|tai lieu|giao trinh)(?: sach)?'
_SAME_AUTHOR = re.compile(
    r'(?:(?:thu vien|co|con|tim|goi y|cho (?:em|toi|minh)|xem|nhung|cac) )*(?:' + _BOOK_NOUN + r' )?(?:(?:nao|gi|khac) )*'
    r'(?:cung|cua|do)(?: cung)? tac gia(?: (?:nay|do|ay))?(?: (?:voi |cua )?' + _BOOK_NOUN + r' (?:nay|do|ay|(?:so |thu )?(?:nhat|hai|ba|tu|nam|[1-5])))?'
    r'(?: (?:viet|khong|nua|nhe|a|khac))*'
    r'|tac gia (?:nay|do|ay)(?: (?:con|co|da|viet|nhung|cac))+ ' + _BOOK_NOUN + r'(?: (?:nao|gi|khac|nua|khong|a))*')


def _same_author_reply(state, question, history, book_id=None):
    """Other works by the author of the book the reader is looking at."""
    if not _SAME_AUTHOR.fullmatch(normalize(question)):
        return None
    slots = _extract_conversation_slots(history)
    number, ids = book_position(question), slots['active_book_ids']
    choices = (slots['active_list_book_ids'] or ids) if number else ids
    key = book_id or (choices[number - 1] if number and 1 <= number <= len(choices) else
                      choices[0] if not number and len(choices) == 1 else None)
    origin = public_book(state.db, key) if key else None
    if not origin:
        # Show the list again so the number the reader gives next still points at it.
        found = public_books_by_ids(state.db, choices)
        shown = [found[key] for key in choices if key in found]
        return {**result('Bạn muốn xem sách cùng tác giả với cuốn nào? ' + (
                             'Hãy ghi số thứ tự trong danh sách.' if shown else 'Hãy tìm một cuốn trước, hoặc ghi tên tác giả.'),
                         'clarify', suggestions=[f'Sách cùng tác giả cuốn số {n}' for n in range(1, min(len(shown), 3) + 1)]),
                **({'books': shown, 'list_book_ids': [book['id'] for book in shown]} if shown else {})}
    author = next(iter(citation_authors(origin['author'])), '')
    context = {'context_query': f'Tìm sách của tác giả {author}'}
    if not author:
        return {**result(f'Biểu ghi **{origin["title"]}** chưa ghi tên tác giả.', 'needs_confirmation', mode='catalog'), 'books': [origin]}
    name = f' {normalize_catalog(author)} '
    others = [book for book in search_books(state, author, field='author')
              if name in f" {normalize_catalog(book['author'])} "
              and normalize_catalog(book['title']) != normalize_catalog(origin['title'])]
    if not others:
        return {**result(f'Danh mục của website chỉ có **{origin["title"]}** của tác giả {author}.', mode='catalog',
                         suggestions=['Sách tương tự cuốn này']), 'books': [origin], **context}
    total, others = len(others), others[:5]
    more = ' Đây là 5 tài liệu đầu, bạn xem đủ ở **Tra cứu tài liệu** với tên tác giả này.' if total > 5 else ''
    return {**result(f'Ngoài **{origin["title"]}**, danh mục còn {total} tài liệu có tên {author}.{more}',
                     sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in others], mode='catalog'),
            'books': others, 'list_book_ids': [book['id'] for book in others], **context}


_NON_LIBRARY_SERVICE = re.compile(
    r'\b(?:(?:cho )?thue xe(?: may| dap| o to)?|gui xe(?: may| o to)?(?: qua dem)?|'
    r'ban (?:ca phe|tra sua|do an|thuc an|nuoc uong|com|banh)|'
    r'ca phe mang di|tra sua mang di|'
    r'rua xe|sua xe|cat toc|giat ui|khach san|nha nghi|ky tuc xa|can tin|dat ve may bay)\b'
)
_LIBRARY_SERVICE_CUE = re.compile(
    r'\b(?:opac|dspace|thu vien so|muon sach|tra sach|gia han|may tinh|internet|wifi|'
    r'phong doc|phong hoc nhom|the (?:sinh vien|thu vien|ban doc)|'
    r'giao trinh|luan van|ebook|proquest|stinet)\b'
)


# Library words in a question no rule understood: offer the nearest services instead of calling it off-topic.
_NEAR_SERVICES = tuple((re.compile(rf'\b(?:{pattern})\b'), suggestion) for pattern, suggestion in (
    (r'qua han|tre han|tra (?:sach )?(?:tre|muon)|phi (?:tre|phat)|tien phat|no (?:phi|sach)|dong (?:phi|phat)', 'Phí trễ hạn là bao nhiêu?'),
    (r'gia han', 'Gia hạn sách thế nào?'),
    (r'tra sach|sach (?:da |chua )?tra|han tra', 'Trả sách ở đâu?'),
    (r'phieu muon|dang ky muon|nhan sach|lay sach|(?:muon|giu) sach|sach (?:da |dang )?muon', 'Mượn sách trên website thế nào?'),
    (r'the (?:thu vien|ban doc|sinh vien)', 'Vào thư viện UTH cần thẻ gì?'),
    (r'tai khoan|mat khau|dang nhap', 'Quên mật khẩu tài khoản web thì làm sao?'),
    (r'opac', 'Hướng dẫn tra cứu OPAC'),
    (r'dspace|thu vien so|toan van', 'Tra cứu thư viện số UTH ở đâu?'),
    (r'phong doc|cho ngoi|phong hoc', 'Cần làm gì khi sử dụng phòng đọc của thư viện?'),
    (r'thu thu|nhan vien', 'Tôi muốn gặp thủ thư'),
    (r'thu vien', 'Bạn làm được gì?'),
))


def _near_services(question):
    q = normalize(question)
    # "Viết mã độc lấy mật khẩu" is an order to write something, not a question about an account.
    if re.match(r'(?:(?:hay|giup|cho|toi|minh|em|ban) )*(?:viet|tao|code|lap trinh|dich|giai|tinh|ke|ve|soan|lam) ', q):
        return []
    return [suggestion for pattern, suggestion in _NEAR_SERVICES if pattern.search(q)][:3]


_ASKS_SOMETHING = re.compile(
    r'\b(?:gi|nao|sao|khong|ko|bao nhieu|nhieu|may|ai|dau|khi|lam|cho|giup|hay|hom nay|ngay|bay gio|toi|minh|em|ban|nguoi|di|duoc|co|la|bi|roi|qua|hoi|muon|can|xin|the|vay|bang|voi|dich|giai|ke|viet|what|how|who|when|where|why|is|are|do|your|you|my|me|please|can)\b')
_BARE_REPLIES = frozenset(('co', 'khong', 'ko', 'k', 'duoc', 'dung', 'muon', 'tim', 'hoi', 'xem', 'doc', 'can', 'giup', 'tiep', 'nua', 'the', 'vay'))


def library_redirect(question, *, out_of_scope=False):
    if not out_of_scope and names_this_book(question):
        return result(WHICH_BOOK, 'clarify', suggestions=['Tìm sách kế toán', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'])
    if not out_of_scope and not outside_definition(question) and not _OUTSIDE_TASK.search(normalize(question)) and len(normalize(question).split())<=3:
        topic=' '.join(question.split()).strip(' ?!.,;:"\'()[]')
        if len(topic)>60 or re.search(r'://|[<>{}`|\\=]',topic) or not re.search(r'[^\W\d_]{2}',topic) or normalize(topic) in _BARE_REPLIES:
            return {**result('Mình chưa rõ bạn cần gì từ tin nhắn này. Bạn muốn **tìm sách** hay **hỏi về dịch vụ** của thư viện?\n\n'
                             'Bạn nhắn một câu ngắn là đủ, ví dụ “sách kế toán” hoặc “gia hạn sách thế nào”.', 'clarify', suggestions=SUGGESTIONS), 'unsure': 'message'}
        return {**result(f'Mình chưa thấy **{topic}** trong danh mục sách và trong các hướng dẫn của thư viện.\n\n'
                         '- Nếu đây là **tên sách, tác giả hoặc môn học**, bạn thử viết đầy đủ hơn hoặc kiểm tra lại chính tả.\n'
                         '- Nếu bạn cần **dịch vụ của thư viện**, bạn cho mình biết việc cần làm: mượn, trả, gia hạn, giờ mở cửa, tài khoản…',
                         'clarify',suggestions=[f'Tìm sách {topic}', *SUGGESTIONS][:4]), 'unsure': 'message'}
    outside = out_of_scope or outside_definition(question) or bool(_OUTSIDE_TASK.search(normalize(question)))
    near = [] if outside else _near_services(question)
    if near:
        return {**result('Mình chưa hiểu chắc bạn cần việc nào ở thư viện. Bạn chọn câu gần nhất bên dưới, hoặc viết lại trong một câu ngắn nhé.',
                         'clarify', suggestions=[*near, 'Tôi muốn gặp thủ thư'][:4] if 'Tôi muốn gặp thủ thư' not in near else near), 'unsure': 'service'}
    named = re.sub(r'^\s*(?:(?:tìm|tim|kiếm|kiem|mượn|đọc|xem)\s+)+', '', ' '.join(question.split()), flags=re.IGNORECASE).strip(' ?!.,;:')
    if not outside and len(named.split())<=9 and not re.search(r'[<>{}`|\\=]', named) and not _ASKS_SOMETHING.search(normalize(named)):
        # "Nhà giả kim paulo coelho" is a title and its author.
        return {**result(f'Mình chưa thấy tài liệu nào khớp với **{named}** trong danh mục trên website.\n\n'
                         'Bạn thử viết riêng tên sách hoặc riêng tên tác giả, hay cho mình biết môn học và chủ đề để mình tìm cuốn gần nhất.', 'not_found',
                         suggestions=['Không tìm thấy sách cần thì làm sao?', 'Tôi muốn gặp thủ thư']), 'unsure': 'message'}
    if not outside:
        return {**result('Mình là chatbot dành riêng cho thư viện UTH và chưa hiểu chắc ý bạn. Bạn đang cần việc nào?\n\n'
                         '- **Tìm tài liệu**: nhắn tên sách, tác giả hoặc môn học, ví dụ “sách kế toán”.\n'
                         '- **Dịch vụ thư viện**: mượn, trả, gia hạn, phí, thẻ, giờ mở cửa.\n\n'
                         'Câu hỏi ngoài phạm vi thư viện thì mình không trả lời được.', 'not_found', suggestions=SUGGESTIONS), 'unsure': 'message'}
    return result('Mình là chatbot dành riêng cho thư viện UTH, hỗ trợ tra cứu danh mục, mượn/gia hạn, giờ phục vụ và tài nguyên điện tử. Mình không trả lời kiến thức chung ngoài phạm vi này. Nếu bạn muốn tìm tài liệu về chủ đề đang hỏi, hãy cho mình tên sách hoặc chủ đề cần tra cứu.', 'not_found',suggestions=SUGGESTIONS)


def _available_metadata_fields(book):
    fields = []
    if (book.get('author') or '').strip():
        fields.append('author')
    if (book.get('year') or '').strip():
        fields.append('year')
    if _extract_publisher(book):
        fields.append('publisher')
    if book.get('kind') == 'digital' or 'dang tai lieu sach truyen thong' in normalize(book.get('description') or ''):
        fields.append('format')
    if _extract_ddc(book):
        fields.append('shelf')
    return fields


def _markdown_link(label, url):
    clean_url = (url or '').strip()
    if not clean_url:
        return ''
    safe_label = ' '.join((label or 'Xem nguồn').replace('[', '(').replace(']', ')').split())
    safe_url = clean_url.replace('(', '%28').replace(')', '%29')
    return f'[{safe_label}]({safe_url})'


def _format_opac_link(book):
    url = (book.get('url') or book.get('source_url') or '').strip()
    if not url:
        return ''
    opac_id = book_opac_id(book)
    label = f'OPAC {opac_id}' if opac_id else 'Mở biểu ghi gốc'
    return _markdown_link(label, url)


def book_metadata(book,attributes):
    labels={'isbn':'ISBN','shelf':'vị trí kệ / ký hiệu xếp giá','publisher':'nhà xuất bản',
            'author':'tác giả','year':'năm xuất bản','summary':'tóm tắt nội dung',
            'audience':'đối tượng đọc','format':'dạng tài liệu','link':'liên kết biểu ghi','citation':'trích dẫn',
            'availability':'tình trạng còn sách'}
    requested=list(dict.fromkeys(attributes))
    lines=[]
    facts=[]
    missing=[]
    sources=[]
    unconfirmed_summary=False
    for field in requested:
        label=labels.get(field)
        if label is None:
            continue
        checked_at=book['checked_at']
        if field in ('author','year') and book[field].strip():
            facts.append(('có tác giả là ' if field=='author' else 'xuất bản năm ')+book[field])
        elif field=='publisher' and (pub:=_extract_publisher(book)):
            facts.append('có thông tin xuất bản là '+pub)
        elif field=='shelf' and (ddc:=_extract_ddc(book)):
            lines.append(f'Chỉ số phân loại DDC / ký hiệu xếp giá tham khảo: {ddc}.\nChỉ số này chưa xác nhận vị trí kệ cụ thể. Bạn có thể xem tình trạng mượn trên website hoặc hỏi thủ thư về vị trí sách.')
        elif field=='format' and book['kind']=='digital':
            facts.append('là tài liệu số')
        elif field=='format' and 'dang tai lieu sach truyen thong' in normalize(book['description']):
            facts.append('là sách giấy')
        elif field=='citation':
            apa,ieee=book_citations(book)
            lines.append(f'**APA 7**\n{apa}\n\n**IEEE**\n{ieee}\n\n'
                         'Bạn đối chiếu lại tên tác giả và năm với tài liệu trước khi nộp bài. Mục **Xem chi tiết** có thêm RIS và BibTeX.')
        elif field=='link' and (record_link:=_format_opac_link(book)):
            lines.append(f'Liên kết biểu ghi: {record_link}')
        elif field=='summary' and (marc_summary:=clean_summary_text(book.get('marc',{}).get('summary'))):
            lines.append(f'**Tóm tắt nội dung:**\n{marc_summary}')
            checked_at=book['marc']['checked_at']
        elif field=='audience' and (marc_audience:=clean_summary_text(book.get('marc',{}).get('audience'))):
            lines.append(f'**Đối tượng đọc:**\n{marc_audience}')
            checked_at=book['marc']['checked_at']
        elif field=='summary' and (desc_content:=description_content(book)):
            lines.append(f'**Tóm tắt nội dung (theo mô tả biểu ghi):**\n{desc_content}\n\nĐây là phần mô tả trong biểu ghi. Mình chưa kiểm chứng toàn văn.')
            unconfirmed_summary=True
        else:
            missing.append(label)
        citation={'title':book['title'],'url':book['url'],'checked_at':checked_at}
        if citation not in sources:
            sources.append(citation)
    opening=f"“{book['title']}”"+(' '+', '.join(facts)+'.' if facts else '')
    if requested==['summary']:
        meta_parts=[]
        if (book.get('author') or '').strip():
            meta_parts.append(f"Tác giả: {book['author'].strip()}")
        if (book.get('year') or '').strip():
            meta_parts.append(f"Năm xuất bản: {book['year'].strip()}")
        if book.get('kind')=='digital':
            meta_parts.append('Dạng tài liệu: Tài liệu số')
        elif book.get('kind')=='books':
            meta_parts.append('Dạng tài liệu: Sách in')
        context_bullets=[]
        if meta_parts:
            context_bullets.append('• '+' · '.join(meta_parts))
        topics=clean_subjects(book)
        if topics:
            context_bullets.append('• Chủ đề: '+'; '.join(topics))
        if audience:=clean_summary_text(book.get('marc',{}).get('audience')):
            context_bullets.append('• Đối tượng đọc: '+audience)
        if context_bullets:
            lines.insert(0,'\n'.join(context_bullets))
    if missing:
        lines.append('Biểu ghi đang có chưa xác nhận '+', '.join(missing)+'. Bạn hãy mở nguồn gốc hoặc hỏi thư viện; mình không tự suy đoán thông tin này.')
    return '\n\n'.join([opening,*lines]),'needs_confirmation' if (missing or unconfirmed_summary) else 'answered',sources


def _format_book_reply(book, attributes, *, note='', list_book_ids=None):
    attrs = [a for a in dict.fromkeys(attributes or []) if a != 'availability']
    record_link = _format_opac_link(book)
    opac_id = book_opac_id(book)
    ident_parts = []
    if (book.get('author') or '').strip() and 'author' not in attrs:
        ident_parts.append(book['author'].strip())
    if (book.get('year') or '').strip() and 'year' not in attrs:
        ident_parts.append(f"năm {book['year'].strip()}")
    if opac_id:
        ident_parts.append(f'OPAC {opac_id}')
    if attrs:
        answer, status, sources = book_metadata(book, attrs)
        if ident_parts:
            first, sep, rest = answer.partition('\n\n')
            meta_line = ' · '.join(ident_parts)
            answer = f'{first}\n({meta_line})' + (f'{sep}{rest}' if sep else '')
        if 'link' not in attrs and record_link:
            answer += f'\n\nLiên kết biểu ghi: {record_link}'
    else:
        bullets = []
        if (book.get('author') or '').strip():
            bullets.append(f"• Tác giả: {book['author'].strip()}")
        if (book.get('year') or '').strip():
            bullets.append(f"• Năm xuất bản: {book['year'].strip()}")
        if pub := _extract_publisher(book):
            bullets.append(f'• Thông tin xuất bản: {pub}')
        if ddc := _extract_ddc(book):
            bullets.append(f'• Ký hiệu xếp giá / DDC tham khảo: {ddc}')
        if record_link:
            bullets.append(f'• Liên kết biểu ghi: {record_link}')
        answer = f"“{book['title']}”" + ('\n' + '\n'.join(bullets) if bullets else '')
        status = 'answered'
        sources = [{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}]
    if note:
        answer = f'{note}\n\n{answer}'
    return {
        **result(answer, status, sources=sources, mode='catalog'),
        'books': [book],
        'context_query': 'Tìm theo nhan đề ' + book['title'],
        'list_book_ids': list(dict.fromkeys(list_book_ids or [book['id']]))[:5],
    }


def _format_edition_choices(books, *, intro=None, status='clarify'):
    choices = books[:5]
    main_titles = {normalize_catalog((b.get('title') or '').partition(':')[0]) for b in choices}
    years = [b['year'].strip() for b in choices if (b.get('year') or '').strip()]
    distinct_years = list(dict.fromkeys(years))
    if intro is None:
        if len(main_titles) == 1 and len(distinct_years) >= 2:
            intro = f'Mình tìm thấy {len(choices)} ấn bản cùng nhan đề (chưa tự chọn vì chưa nêu năm xuất bản):'
        else:
            intro = f'Mình tìm thấy {len(choices)} biểu ghi khớp điều kiện bạn nêu. Hãy chọn đúng ấn bản bên dưới:'
    lines = []
    for idx, book in enumerate(choices, 1):
        parts = []
        if (book.get('author') or '').strip():
            parts.append(book['author'].strip())
        if (book.get('year') or '').strip():
            parts.append(f"năm {book['year'].strip()}")
        if link := _format_opac_link(book):
            parts.append(link)
        lines.append(f"{idx}. **{book['title']}**" + (f" — {' · '.join(parts)}" if parts else ''))
    if len(distinct_years) >= 2:
        examples = ' hoặc '.join(f'“bản {y}”' for y in distinct_years[:2])
        footer = f'Bạn muốn xem bản nào? Hãy nhắn {examples}, nêu mã OPAC (hoặc chọn theo thứ tự “Cuốn thứ nhất”, “Cuốn thứ hai”).'
        suggestions = [f'Bản {y}' for y in distinct_years[:3]]
    else:
        ordinal_labels = ('Cuốn thứ nhất', 'Cuốn thứ hai', 'Cuốn thứ ba', 'Cuốn thứ tư', 'Cuốn thứ năm')
        footer = 'Hãy chọn theo thứ tự, ví dụ “Cuốn thứ nhất”, “Cuốn thứ hai”, hoặc nêu mã OPAC để mình đối chiếu chi tiết.'
        suggestions = list(ordinal_labels[:min(len(choices), 3)])
    answer = f"{intro}\n\n" + '\n'.join(lines) + f'\n\n{footer}'
    sources = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in choices]
    return {
        **result(answer, status, sources=sources, suggestions=suggestions, mode='catalog'),
        'books': choices,
        'list_book_ids': [b['id'] for b in choices],
        'context_query': 'Tìm theo nhan đề ' + choices[0]['title'],
    }


def _rejects_room_booking(intent_q):
    return bool(
        re.search(
            r'\b(?:khong|khong phai|khong muon|khong can|khong dinh|chua|khong he) '
            r'(?:hoi |muon |can |dinh )?(?:ve )?(?:dat|dang ky|giu) (?:phong|cho)\b',
            intent_q,
        )
        or re.search(
            r'\bchi hoi (?:ve )?(?:quy dinh|thong tin|duoc mang|mang|laptop|may tinh|the|so nguoi|thoi luong|nguon)\b',
            intent_q,
        )
    )


def _recent_group_room_context(history):
    for turn in reversed((history or [])[-4:]):
        norm = normalize(turn.get('content') or '')
        if not norm or is_courtesy(norm):
            continue
        if GROUP_ROOM.search(norm) or re.search(r'\b(?:dat phong|giu phong|hoc tap ca nhan hoc nhom)\b', norm):
            return True
    return False


_GROUP_ROOM_CARD_RE = re.compile(
    r'\b(?:the (?:gi|nao|sinh vien|ban doc|thu vien|can bo|giang vien)|'
    r'(?:can|mang|xuat trinh|dung|loai) the|xuat trinh|giay to)\b'
    r'|(?<!\bco )(?<!\bnhu )(?<!\bcu )(?<!\bse )\bthe\b(?! (?:nao|nay|do|ay|thi|ma|la|dat|muon|giu|dang|vao|di|ra|hoc|doc|duoc|khong|tim|xem|gui|hoi|tra)\b)'
)


def _is_group_room_info_query(intent_q, history):
    mentions_room = bool(GROUP_ROOM.search(intent_q) or re.search(r'\bphong hoc\b', intent_q))
    rejects_booking = _rejects_room_booking(intent_q)
    in_context = _recent_group_room_context(history) if not mentions_room else False
    if not (mentions_room or in_context):
        return False
    if not mentions_room and in_context and not (
        rejects_booking
        or _GROUP_ROOM_CARD_RE.search(intent_q)
        or re.search(r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang gi|so nguoi|thoi luong|quy dinh|noi quy|nguon)\b', intent_q)
    ):
        return False
    asks_info = bool(
        _GROUP_ROOM_CARD_RE.search(intent_q)
        or re.search(
            r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang (?:gi|vao|do)|vat dung|do dung|'
            r'quy dinh|noi quy|dieu kien|quy tac|luu y|'
            r'so nguoi|bao nhieu nguoi|may nguoi|toi thieu|toi da|si so|suc chua|quy mo nhom|'
            r'thoi luong|bao lau|may tieng|may gio|bao nhieu gio|gioi han thoi gian|thoi gian su dung)\b',
            intent_q,
        )
    )
    return asks_info or rejects_booking


def _answer_group_room(intent_q, history, index_rows):
    """Answer group-study-room info/clarification turns grounded in reading-room and group-room sources."""
    if not _is_group_room_info_query(intent_q, history):
        return None
    index_rows = index_rows() if callable(index_rows) else index_rows
    rejects_booking = _rejects_room_booking(intent_q)
    asks_laptop = bool(re.search(r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang (?:gi|vao|do)|vat dung|do dung)\b', intent_q))
    asks_card = bool(_GROUP_ROOM_CARD_RE.search(intent_q))
    asks_rules = bool(re.search(r'\b(?:quy dinh|noi quy|dieu kien|quy tac|luu y)\b', intent_q))
    asks_booking_policy = (not rejects_booking) and bool(
        re.search(r'\b(?:dat truoc|co phai dat|co can dat|dang ky truoc|quy trinh dat|cach dat)\b', intent_q)
    )
    asks_capacity = bool(re.search(r'\b(?:so nguoi|bao nhieu nguoi|may nguoi|toi thieu|toi da|si so|suc chua|quy mo nhom)\b', intent_q))
    asks_duration = bool(re.search(r'\b(?:thoi luong|bao lau|may tieng|may gio|bao nhieu gio|gioi han thoi gian|thoi gian su dung)\b', intent_q))
    show_reading_details = asks_laptop or asks_card or asks_rules or rejects_booking

    reading_room = max(
        (
            r for r in index_rows
            if r['category'] == 'reading_room' and r['status'] in ('reviewed_public', 'verified')
        ),
        key=lambda r: r.get('checked_at') or '',
        default=None,
    )
    group_room = max(
        (
            r for r in index_rows
            if r['category'] == 'support'
            and re.search(r'\b(?:dat phong|hoc nhom)\b', normalize(r['question'] + ' ' + r['answer']))
        ),
        key=lambda r: r.get('checked_at') or '',
        default=None,
    )

    sections = []
    refs = []
    if show_reading_details and reading_room:
        rr_raw = unicodedata.normalize('NFC', reading_room['answer'])
        rr_norm = normalize(rr_raw)
        rr_has_card = bool(
            re.search(r'\bthẻ\b', rr_raw, re.IGNORECASE)
            if any(ord(c) > 127 and c.isalpha() for c in rr_raw)
            else re.search(r'(?<!\bco )\bthe\b', rr_norm)
        )
        bullets = []
        if (asks_card or asks_rules or rejects_booking) and rr_has_card:
            bullets.append('• **Thẻ:** Xuất trình thẻ cán bộ, giảng viên hoặc sinh viên.')
        if (asks_laptop or asks_rules or rejects_booking) and re.search(r'\b(?:may tinh ca nhan|laptop|may tinh xach tay)\b', rr_norm):
            bullets.append('• **Laptop / vật dụng:** Được mang máy tính cá nhân (laptop), sách, tập vở và dụng cụ học tập.')
        if bullets:
            rr_link = _markdown_link(reading_room['source_title'], reading_room['source_url'])
            sections.append(
                '**Phần đã có căn cứ (áp dụng cho phòng đọc):**\n'
                f'Theo trang {rr_link}:\n'
                + '\n'.join(bullets)
                + '\n\nLưu ý: nội dung trên là quy định đối với **phòng đọc**; '
                'kho dữ liệu hiện chưa có xác nhận riêng rằng toàn bộ quy định này áp dụng nguyên vẹn cho **phòng học nhóm**.'
            )
            refs.append(source(reading_room))
    elif show_reading_details:
        sections.append(
            '**Phần đã có căn cứ:** Kho dữ liệu hiện chưa có hướng dẫn đã duyệt về việc mang laptop hoặc loại thẻ cho phòng đọc và phòng học nhóm.'
        )

    missing_items = []
    if asks_booking_policy:
        missing_items.append('• Có cần đặt trước hay không, quy trình đặt phòng và lịch trống.')
    if asks_capacity:
        missing_items.append('• Số lượng người (tối thiểu / tối đa).')
    if asks_duration:
        missing_items.append('• Thời lượng sử dụng mỗi lượt.')
    if asks_rules and not (asks_booking_policy or asks_capacity or asks_duration):
        missing_items.append('• Quy định riêng về đặt trước, số người và thời lượng cho phòng học nhóm.')

    if group_room:
        gr_link = _markdown_link(group_room['source_title'], group_room['source_url'])
        if missing_items:
            sections.append(
                '**Phần chưa được xác nhận riêng cho phòng học nhóm:**\n'
                f'Trang {gr_link} hiện chỉ có nội dung chờ cập nhật nên chưa có thông tin xác nhận về:\n'
                + '\n'.join(missing_items)
            )
        else:
            sections.append(
                '**Phần chưa được xác nhận:**\n'
                f'Trang {gr_link} hiện chỉ có nội dung chờ cập nhật nên chưa xác nhận quy định áp dụng riêng cho phòng học nhóm.'
            )
        refs.append(source(group_room))
    elif missing_items:
        sections.append(
            '**Phần chưa được xác nhận riêng cho phòng học nhóm:**\n' + '\n'.join(missing_items)
        )
    else:
        sections.append('**Phần chưa được xác nhận:** Quy định áp dụng riêng cho phòng học nhóm hiện chưa có trong kho dữ liệu.')

    sections.append('Bạn vui lòng liên hệ thư viện để xác nhận quy định hiện hành áp dụng cho phòng học nhóm.')
    return result('\n\n'.join(sections), 'needs_confirmation', refs)


_INTERLIBRARY_PDF_URL_FRAGMENT = '2025.07.08_chinhsachmuonlienthuvien.pdf'
_INTERLIBRARY_TAKE_HOME_NOTE = (
    'Về điều kiện mang sách về (theo chính sách MLTV UTH–Đại học Bách khoa): '
    'quyền mang sách về phụ thuộc từng tài liệu và quy định của thư viện giữ sách. '
    'Chính sách cho mượn những tài liệu có từ 02 bản trở lên hoặc tài liệu được mượn về theo quy định của từng đơn vị; '
    'không cho mượn tài liệu chỉ có 01 bản (bản duy nhất), tài liệu quý hiếm và tài liệu chỉ được đọc tại chỗ. '
    'Lưu ý: việc chỉ tìm thấy một cuốn trong kết quả tra cứu không chứng minh thư viện chỉ có một bản.'
)


def _answer_interlibrary(intent_q, index_rows):
    asks_take_home = bool(
        re.search(
            r'\b(?:(?:mang|dem|muon)(?: sach| tai lieu)? ve|doc tai cho|duoc muon (?:khong|ve)|'
            r'tai lieu nao|loai tai lieu|ban duy nhat|0?1 ban|quy hiem)\b',
            intent_q,
        )
    )
    policies = [row for row in index_rows if row['category'] == 'interlibrary']
    if not policies:
        announcements = [
            row for row in index_rows
            if row['category'] == 'support'
            and re.search(
                r'\b(?:lien thu vien|mltv)\b',
                normalize(' '.join([row['title'], row['question'], *row.get('keywords', [])])),
            )
        ]
        if announcements:
            parts = [row['answer'].strip() for row in announcements]
            if asks_take_home:
                parts.append(
                    'Lưu ý: kho hiện chỉ có thông báo triển khai dịch vụ, chưa đủ nội dung chính sách chi tiết '
                    'để xác minh quyền mang sách về cho từng tài liệu. Việc có hợp tác không đồng nghĩa mọi cuốn sách đều được mang về.'
                )
            links = [_markdown_link(row['source_title'], row['source_url']) for row in announcements if row.get('source_url')]
            if links:
                parts.append('Nguồn: ' + ' · '.join(dict.fromkeys(links)))
            return result('\n\n'.join(parts), 'needs_confirmation', [source(row) for row in announcements])
        return result('Mình chưa có thông tin về dịch vụ mượn liên thư viện. Bạn có thể hỏi thư viện đã cấp tài khoản cho mình.', 'not_found')

    parts = []
    has_official_pdf = False
    for row in policies:
        parts.append(row['answer'].strip())
        if _INTERLIBRARY_PDF_URL_FRAGMENT in (row.get('source_url') or '').lower():
            has_official_pdf = True
    combined_norm = normalize('\n\n'.join(parts))
    has_eligibility_detail = any(
        marker in combined_norm for marker in ('doc tai cho', 'ban duy nhat', '02 ban', '2 ban tro len')
    )
    if has_official_pdf and not has_eligibility_detail:
        paragraphs = [p for block in parts for p in block.split('\n\n') if p.strip()]
        insert_at = len(paragraphs) - 1 if len(paragraphs) >= 2 and normalize(paragraphs[-1]).startswith('hay xac nhan') else len(paragraphs)
        paragraphs.insert(insert_at, _INTERLIBRARY_TAKE_HOME_NOTE)
        parts = paragraphs
    elif asks_take_home and not has_eligibility_detail:
        parts.append(
            'Lưu ý: nguồn hiện có chưa xác minh cụ thể quyền mang sách về cho từng tài liệu. '
            'Việc hai thư viện có hợp tác không đồng nghĩa mọi tài liệu đều được mang về; '
            'bạn hãy xác nhận trực tiếp với thư viện giữ sách hoặc thư viện cấp tài khoản.'
        )
    if asks_take_home and 'khong chung minh' not in normalize('\n\n'.join(parts)) and has_official_pdf:
        parts.append('Lưu ý: việc chỉ tìm thấy một cuốn trong kết quả tra cứu không chứng minh thư viện chỉ có một bản.')
    links = [
        _markdown_link(row['source_title'], row['source_url'])
        for row in policies
        if row.get('source_url') and row['source_url'] not in '\n'.join(parts)
    ]
    if links:
        parts.append('Nguồn: ' + ' · '.join(dict.fromkeys(links)))
    return result('\n\n'.join(parts), 'needs_confirmation', [source(row) for row in policies])


def _format_iso_vn(value: str | None) -> str:
    if not value:
        return ''
    try:
        parsed = date.fromisoformat(value)
        return parsed.strftime('%d/%m/%Y')
    except ValueError:
        return value


_CIRC_EXCLUDED = re.compile(
    r'\b(?:sach mau|thu vien mau|lien thu vien|mltv|o dau|the nao|lam sao|can gi|'
    r'can chuan bi|thu tuc|quy trinh|bao lau|bao gio|khi nao|phai tra|vi sao|tai sao|'
    r'may ngay|toi da|phi|phat|con roi|co nhung|(?:qua|trong|tren) (?:chatbot|(?:doan |khung |o )?chat)|'
    r'tai day|truc tiep trong|co duoc khong|duoc may|bao nhieu cuon|goi y|de xuat|tu van|nen muon|'
    r'khac|phan biet|the sinh vien|the ban doc|the thu vien|the cua|bang the|muon the|nho ban|tim sao|muon ve|mang ve|dem ve)\b'
)
_OWN_LOANS_QUERY = re.compile(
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


def _circulation_intent_text(unquoted: str) -> str:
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


def _extract_quoted_title(text: str) -> str:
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
    quoted = _extract_quoted_title(question)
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


def _renewal_request(state, question, user):
    """Offer the reader their own renewable slips. A how-to question returns None and gets the guide."""
    text = _circulation_intent_text(question)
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
            return f'Bạn đã nhận “{title}”. Hạn trả là {_format_iso_vn(loan["due_date"])}.'
        return f'Để nhận “{title}”, bạn mang thẻ đến quầy và đọc mã phiếu **#{code}**. Hạn trả tính từ ngày thủ thư giao sách.'
    if action == 'renew' and not loan['can_renew']:
        reason = ('chưa nhận sách' if loan['status'] == 'reserved' else 'sách đã quá hạn' if loan['overdue']
                  else 'đã gia hạn một lần' if loan['renewed'] else 'bạn còn sách quá hạn hoặc phí trễ hạn chưa đóng')
        return f'“{title}” chưa gia hạn được vì {reason}.'
    if action == 'cancel' and not loan['can_cancel']:
        return f'Bạn đã nhận “{title}” nên không hủy đăng ký được nữa. Hãy trả sách tại quầy với mã phiếu **#{code}**.'
    return f'Mình đã tìm thấy khoản mượn cho “{title}”. Nhấn nút bên dưới để xác nhận {label}.'


def _try_circulation_assist(state, question: str, intent_q: str, unquoted: str, history, book_id: int | None, user) -> dict | None:
    if not getattr(state.settings, 'circulation', False):
        return None
    if book_id is None and _CIRC_EXCLUDED.search(intent_q):
        circ_q = _circulation_intent_text(unquoted)
        if not (_OWN_LOANS_QUERY.fullmatch(circ_q) or _OWN_DUE_QUERY.fullmatch(circ_q)):
            return None
    else:
        circ_q = _circulation_intent_text(unquoted)

    # 1. Check own active loans
    if _OWN_LOANS_QUERY.fullmatch(circ_q) or _OWN_DUE_QUERY.fullmatch(circ_q):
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
                kept = f' · giữ đến {_format_iso_vn(loan["pickup_by"])}' if loan.get('pickup_by') else ''
                status_text = f'Đã đăng ký (chờ nhận sách) · phiếu #{loan["id"]}{kept}'
            elif loan['overdue']:
                status_text = f'Quá hạn {loan["days_overdue"]} ngày (hạn trả {_format_iso_vn(loan["due_date"])}){_fee_suffix(loan)}'
            else:
                suffix = ' · đã gia hạn' if loan['renewed'] else ''
                status_text = f'Đang mượn · hạn trả {_format_iso_vn(loan["due_date"])}{suffix}'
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
    quoted = _extract_quoted_title(question)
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
                          f'hạn trả {_format_iso_vn(loan["due_date"])}{_fee_suffix(loan)}). Khoản mượn quá hạn không thể gia hạn; ') + (
                    'hãy chọn “Trả sách”.' if loan['can_return'] else
                    f'hãy mang sách đến quầy, đọc mã phiếu #{loan["id"]} để trả và đóng phí.')
            else:
                answer = f'Bạn đang mượn “{book["title"]}” (hạn trả {_format_iso_vn(loan["due_date"])}). ' + (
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
                'stock_source': circ.get('stock_source', 'local'),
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


def _guide_parts(question):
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


def _reader_guide(row):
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


def _direct_guide(query, ranked):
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
def _public_reply(answer, reference):
    # Only reviewed content, never user input, history or personalized results.
    return result(answer, sources=[dict(reference)])


def _reader_faq(q, get_rows, history=None):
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
        return deepcopy(_public_reply(row['answer'], tuple(ref.items())))
    return result(row['answer'], status, sources=[ref])


def _service_detail(q, get_rows):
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
    text = _reader_guide(guide)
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


def _combined_faq(question, get_rows):
    """Pair independent questions with reviewed passages, without invoking tools or generating claims."""
    if len(question) > 600 or '://' in question:
        return None
    parts = _guide_parts(question)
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
        if len(q.split()) < 3 or _OUTSIDE_TASK.search(q) or outside_definition(part):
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
    return _guide_reply(selected, missing)


def _guide_reply(selected, missing=()):
    sections = []
    status = 'answered'
    for number, row in enumerate(selected, 1):
        url = row['source_url'].replace('(', '%28').replace(')', '%29')
        answer = _reader_guide(row)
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


_LIST_NEWEST = re.compile(
    r'(?:(?:vay|the|con|trong (?:do|so do|danh sach(?: nay)?)|thi) )*(?:(?:sach|cuon|quyen|tai lieu|ban)(?: nao)? )?'
    r'(?:(?:la|xuat ban|co nam) )*(?P<order>moi|cu|gan day) nhat(?: (?:la )?(?:cuon|quyen|sach)(?: nao)?| vay| the| a)*'
)
_LIST_AVAILABLE = re.compile(
    r'(?:(?:vay|the|con|trong (?:do|so do|danh sach(?: nay)?)|may|nhung|cac|thi) )*(?:(?:sach|cuon|quyen|tai lieu)(?: (?:nao|nay|do|tren))* )?'
    r'(?:con (?:sach|ban|khong|muon duoc|cuon nao)|muon duoc)(?: (?:nao|khong|vay|a|de muon|muon duoc))*'
)


def _list_overview(state, q, shown, attributes, user):
    """Answer a question about the whole list on screen instead of asking which book was meant."""
    newest = _LIST_NEWEST.fullmatch(q)
    available = (getattr(state.settings, 'circulation', False) and set(attributes) == {'availability'}
                 and _LIST_AVAILABLE.fullmatch(q))
    if not newest and not available:
        return None
    by_id = public_books_by_ids(state.db, shown)
    books = [by_id[row_id] for row_id in shown if row_id in by_id]
    if len(books) < 2:
        return None
    common = {'books': books, 'list_book_ids': [book['id'] for book in books]}
    cite = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books]
    if newest:
        years = [(int(match[0]), number, book) for number, book in enumerate(books, 1)
                 if (match := re.search(r'\b(?:19|20)\d{2}\b', book['year'] or ''))]
        if not years:
            return {**result('Các biểu ghi này chưa ghi năm xuất bản, nên mình chưa so sánh được.', 'needs_confirmation', cite,
                             mode='catalog'), **common}
        oldest = newest['order'] == 'cu'
        year = (min if oldest else max)(item[0] for item in years)
        chosen = [(number, book) for value, number, book in years if value == year]
        lines = [f'**{"Cũ" if oldest else "Mới"} nhất trong danh sách là {"các cuốn" if len(chosen) > 1 else "cuốn"} xuất bản năm {year}:**', '']
        lines += [f'- Cuốn số {number}: {book["title"]}' for number, book in chosen]
        if len(years) < len(books):
            lines += ['', f'{len(books) - len(years)} cuốn chưa ghi năm xuất bản nên không được so sánh.']
        number = chosen[0][0]
        return {**result('\n'.join(lines), 'answered', cite, [f'Tóm tắt cuốn số {number}', f'Mượn cuốn số {number}'], 'catalog'), **common}
    books, lines, first, unconfirmed = _stock_lines(state, books, user)
    return {**result('\n'.join(lines), 'needs_confirmation' if unconfirmed else 'answered', cite,
                     [f'Mượn cuốn số {first}'] if first else [], 'catalog'),
            'books': books, 'list_book_ids': common['list_book_ids']}


def _stock_lines(state, books, user):
    """One line per book saying whether it can be borrowed, and the number of the first one that can."""
    with state.db() as db:
        books = attach_circulation(db, books, state.settings, user['id'] if user else None)
        managed = locally_managed_book_ids(db, [b['id'] for b in books if b['kind'] != 'digital'])
    lines, first, unconfirmed = [], None, False
    for number, book in enumerate(books, 1):
        # Editions of a textbook share one title, so the year tells them apart.
        year = re.search(r'\b(?:19|20)\d{2}\b', book['year'] or '')
        name = f'{number}. **{book["title"]}**' + (f' ({year[0]})' if year else '')
        if book['kind'] == 'digital':
            lines.append(f'{name}: tài liệu trực tuyến, không cần mượn bản giấy.')
            continue
        if reads_on_site(book):
            lines.append(f'{name}: chỉ đọc tại thư viện, không cho mượn về.')
            continue
        stock = book['circulation']
        if stock['available'] and first is None:
            first = number
        if book['id'] in managed:
            lines.append(f'{name}: còn {stock["available"]}/{stock["total_copies"]} bản.')
        else:
            unconfirmed = True
            lines.append(f'{name}: '
                         + ('đăng ký được trên website.' if stock['available'] else 'đã đủ lượt đăng ký, tạm thời chưa mượn được.'))
    if unconfirmed:
        lines += ['', 'Với sách chưa ghi số bản, bạn hỏi thủ thư hoặc xem tại kệ để biết chắc còn sách.']
    return books, lines, first, unconfirmed


def _stock_reply(state, question, user):
    """Answer "sách X còn không" with the copies of X, not with titles that share a word."""
    topic = parse_stock_request(question) if getattr(state.settings, 'circulation', False) else ''
    if not topic:
        return None
    printed, digital, close = find_stock_books(state, topic)
    books = printed or (digital if close else [])
    context = {'context_query': f'Tìm sách {topic}'}
    if not books:
        return {**result(f'Mình chưa thấy sách nào về **{topic}** trong danh mục của website. '
                         'Bạn thử tên ngắn hơn, hoặc tìm trực tiếp trên OPAC.', 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}],
                         [f'Tìm sách {topic}'], 'catalog'), 'books': [], **context}
    context['list_book_ids'] = [book['id'] for book in books]
    cite = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books]
    if not printed:
        return {**result(f'Mình chỉ thấy bản đọc trực tuyến về **{topic}**, không thấy sách giấy. '
                         'Bạn mở được từ thẻ tài liệu, tùy quyền truy cập của tài khoản.', 'answered', cite, ['Tóm tắt cuốn số 1'] if len(books) > 1 else [], 'catalog'), 'books': books, **context}
    books, lines, first, unconfirmed = _stock_lines(state, books, user)
    ready = sum(book['circulation']['available'] > 0 and not reads_on_site(book) for book in books)
    if not close:
        lead = f'Mình chưa thấy cuốn nào có tên chứa “{topic}”. Đây là các cuốn gần nhất:'
    elif not ready:
        lead = f'**Hiện chưa có cuốn nào về {topic} mượn về được.**'
    elif ready == len(books):
        lead = f'**{"Bạn đăng ký mượn được cuốn này." if ready == 1 else f"Bạn đăng ký mượn được cả {ready} cuốn về {topic} dưới đây."}**'
    else:
        lead = f'**Bạn đăng ký mượn được {ready} trong {len(books)} cuốn về {topic} dưới đây.**'
    return {**result('\n'.join([lead, '', *lines]), 'needs_confirmation' if unconfirmed else 'answered', cite,
                     [f'Mượn cuốn số {first}'] if first else [], 'catalog'), 'books': books, **context}


def show_named_title(state, question, reply, user):
    """A question that holds a real title must show that record. Otherwise some word of the title was read as a request."""
    if reply.get('mode') == 'circulation':
        return reply
    typed = typed_title(state, question)
    if not typed:
        return reply
    if reply.get('books') and wanted_file(question) and all(book['kind'] == 'digital' for book in reply['books']):
        # "Ebook kinh tế vi mô" wants the documents to read online, not the printed book of that name.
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
    return _title_list(state, books)


_FEE = re.compile(
    r'\b(?<!chi )(?<!kinh )(?<!thu )(?<!hoc )(?<!le )(?<!cuoc )phi'
    r'(?! (?:bao tri|van (?:tai|chuyen|hanh)|cau duong|duong bo|hang hai|cang|logistics|moi truong|bao hiem|tuyen|cong|tap trung|ngon ngu|loi nhuan|thuong mai|ly|kim loai|nang)\b)\b')


def _names_a_fee(q, question):
    """A fee of the library beside a book request. "Trạm thu phí" and "hệ phi tuyến" are subjects."""
    return bool(_FEE.search(q)) and ('phí' in question.lower() or question.isascii())


def _title_list(state, books):
    total, books = len(books), books[:5]
    return {**result(_listing_answer(books, total), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=_borrow_suggestions(state, books) if len(books) > 1 else ['Tóm tắt cuốn này', 'Trích dẫn cuốn này theo APA'], mode='catalog'),
            'books': books, 'list_book_ids': [b['id'] for b in books], 'context_query': 'Tìm theo nhan đề ' + books[0]['title']}


def _titled_reply(state, question, user):
    """Answer "tóm tắt cuốn X" or "có bao nhiêu cuốn về X" when the catalogue holds X."""
    topic = parse_count_question(question)
    if topic:
        dated = _dated_reply(state, question)
        if dated:
            return dated
        held = count_titles(state, topic)
        books = held[:5]
        printed = sum(book['kind'] != 'digital' for book in held)
        if not held:
            return {**result(f'Mình chưa thấy tài liệu nào về **{topic}** trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {topic}'], 'catalog'), 'books': [], 'unsure': 'books'}
        return {**result(f'**Danh mục có {len(held):,} nhan đề ghi “{topic}” trong tên hoặc chủ đề**'.replace(',', '.')
                         + f', gồm {printed} sách giấy và {len(held) - printed} tài liệu số.\n\n'
                         'Đây là số nhan đề, không phải số bản sách trên kệ.' + (' Dưới đây là 5 tài liệu đầu.' if len(held) > 5 else ''),
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=[f'Tìm sách {topic}', f'Sách {topic} mới nhất'], mode='catalog'),
                'books': books, 'context_query': f'Tìm sách {topic}'}
    attribute, books = titled_books(state, question)
    if not books:
        return None
    if attribute == 'availability':
        if not getattr(state.settings, 'circulation', False):
            return None
        books = sorted(books, key=lambda book: (book['kind'] == 'digital', reads_on_site(book)))[:5]
        books, lines, first, unconfirmed = _stock_lines(state, books, user)
        return {**result('\n'.join([f'Mình tìm thấy {len(books)} tài liệu trùng tên bạn hỏi:' if len(books) > 1 else 'Tình trạng cuốn bạn hỏi:', '', *lines]),
                         'needs_confirmation' if unconfirmed else 'answered',
                         [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         [f'Mượn cuốn số {first}'] if first else [], 'catalog'),
                'books': books, 'list_book_ids': [b['id'] for b in books], 'context_query': 'Tìm theo nhan đề ' + books[0]['title']}
    if len(books) == 1:
        return _format_book_reply(books[0], [attribute])
    return _format_edition_choices(books)


def _language_reply(state, question, shown=()):
    study = parse_language_study(question)
    if not study:
        return None
    language, level = study
    skill = language_skill(question)
    books, unsure = language_books(state, language, level, shown, skill) if skill else [], ''
    if not books:
        books = language_books(state, language, level, shown)
    if not books and level:
        books = language_books(state, language, '', shown)
        unsure = f'Mình chưa thấy cuốn nào ghi rõ là {language} {level}. '
    if not books:
        return None
    lead = f'{unsure}Đây là {min(len(books), 5)} cuốn học **{language}**{"" if unsure else " " + level if level else ""}. '
    return {**_title_list(state, books), 'answer': lead + _listing_answer(books[:5], len(books)).split('. ', 1)[1],
            'context_query': f'Tìm sách học {language}'}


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


def _filtered_topic_reply(state, question):
    """Books in one language, or books on two subjects named together."""
    study = _language_reply(state, question)
    if study:
        return study
    exact = parse_exact_topic(question)
    if exact:
        topic, kind = exact
        found = named_books(state, f'truyện {topic}' if kind == 'truyện' else topic) or named_books(state, topic)
        if not found and kind != 'truyện':
            return None
        books = found[:5]
        if not books:
            return {**result(f'Danh mục trên website chưa có truyện nào tên **{topic}**. Thư viện chủ yếu lưu tài liệu học tập và nghiên cứu.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], ['Tìm sách tiểu thuyết'], 'catalog'), 'books': []}
        return {**result(_listing_answer(books, len(found)), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=_borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}
    wanted = parse_language_request(question)
    if wanted:
        topic, language = wanted
        found = search_topic(state, topic)[0]
        close = [book for book in found if names_topic(topic, [book])]
        found = periodicals_last(question, [book for book in close if in_language(book, language)])
        name = LANGUAGES[language]
        books = found[:5]
        if not books and not close:
            return {**result(f'Mình chưa thấy tài liệu {name} nào về **{topic}** trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {topic}'], 'catalog'), 'books': []}
        if not books:
            books = periodicals_last(question, close)[:5]
            return {**result(f'Mình chưa thấy tài liệu {name} nào về **{topic}** trong danh mục của website. Dưới đây là tài liệu về {topic} bằng ngôn ngữ khác.',
                             sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                             suggestions=_borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}
        lead = _listing_answer(books, len(found)).replace('tài liệu phù hợp', f'tài liệu {name} phù hợp', 1)
    else:
        topics = parse_two_topics(question)
        phrase = normalize_catalog(' và '.join(topics))
        either = re.search(r'\s(?:hoặc|hoac|hay là)\s', question, re.IGNORECASE)
        if not topics or not either and any(phrase in normalize_catalog(book['title']) for book in search_local(state.db, ' '.join(topics), fuzzy=False)[:40]) or exactly_named(state, question):
            return None
        lists = []
        for topic in topics:
            rows = search_topic(state, topic)[0]
            lists.append(periodicals_last(question, [book for book in rows if names_topic(topic, [book])]))
        if sum(map(bool, lists)) < 2:
            return None
        books = []
        for row in zip_longest(*lists):
            books += [book for book in row if book and book['id'] not in [b['id'] for b in books]]
        found, books, topic = books, books[:6], topics[0]
        missing = [name for name, rows in zip(topics, lists, strict=True) if not rows]
        lead = f'Mình tìm riêng từng chủ đề: {", ".join(f"**{name}**" for name in topics)}. ' + _listing_answer(books, len(found))
        if missing:
            lead += f' Chưa thấy tài liệu về {", ".join(missing)}.'
    return {**result(lead, sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=_borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}


def _books_and_services_reply(state, question, user, depth):
    """Answer "sách python và giờ mở cửa" as one reply: each service question, then the books."""
    if depth:
        return None
    wanted, services = split_books_and_services(question)
    if not wanted:
        return None
    request = wanted[0] if is_book_request(wanted[0]) else f'Tìm {wanted[0]}'
    listing = answer_question(state, request, user=user, _depth=1)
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


_LISTED = 5


def _refined_reply(state, wanted):
    """Run the last search again with every filter typed since: "chỉ sách giấy", "từ năm 2020", "còn cuốn nào khác"."""
    if wanted.kind == 'all' and not (wanted.since or wanted.until or wanted.language or wanted.newest or wanted.words or wanted.without or wanted.within):
        study = _language_reply(state, f'sách {wanted.topic} {wanted.level}'.strip(), wanted.shown if wanted.more else ())
        if study:
            return study
    found, status, _ = search_topic(state, wanted.topic, 'digital' if wanted.kind == 'digital' else 'all')
    close = [book for book in found if names_topic(wanted.topic, [book])]
    # Books found by meaning alone are kept when no record names the topic, as in the first search.
    found = periodicals_last(wanted.topic, subject_first(wanted.topic, close or found[:20]))
    limits, name = [], wanted.label or 'tài liệu'
    if wanted.words:
        found = [book for book in found if is_kind(book, wanted.label, wanted.words)] or found
        none_of_kind = not any(is_kind(book, wanted.label, wanted.words) for book in found)
        name = 'tài liệu' if none_of_kind else wanted.label
    if wanted.kind in ('books', 'loan'):
        found = [book for book in found if book['kind'] != 'digital' and not (wanted.kind == 'loan' and reads_on_site(book))]
        limits.append('sách giấy' if wanted.kind == 'books' else 'mượn về nhà được')
    elif wanted.kind == 'digital':
        found = [book for book in found if book['kind'] == 'digital']
        limits.append('tài liệu số')
    if wanted.within:
        found = [book for book in found if book['id'] in wanted.within]
        limits.append(f'NXB {wanted.publisher}')
    if wanted.without:
        found = [book for book in found if not is_left_out(book, wanted.without)]
        limits += [LEFT_OUT_NAMES[kind] for kind in wanted.without if kind in LEFT_OUT_NAMES and not wanted.language]
    if wanted.other:
        found = [book for book in found if not names_topic(wanted.other, [{'title': book['title']}])]
    if wanted.since or wanted.until:
        found = [book for book in found if (wanted.since or 1) <= book_year(book) <= (wanted.until or 9999)]
        limits.append(period_label(wanted.since, wanted.until))
    if wanted.language:
        found = [book for book in found if in_language(book, wanted.language)]
        limits.append(LANGUAGES[wanted.language])
    if wanted.level:
        easy = re.compile(r'\b(?:nhap mon|can ban|co ban|dai cuong|can thiet|(?:nguoi|moi|hoc) (?:moi )?bat dau|bat dau (?:hoc|voi|tu)|gioi thieu|introduction|beginners?|basics?|fundamentals?|essentials?|first|starting out)\b')
        hard = re.compile(r'\b(?:nang cao|chuyen sau|advanced|expert|professional)\b')
        pattern = hard if 'nâng cao' in wanted.level else easy
        fitting = [book for book in (found if close else []) if pattern.search(normalize_catalog(book['title']))]
        # A summary that mentions the topic is not enough here: "cơ bản" may describe another subject.
        fitting = [book for book in fitting if names_topic(wanted.topic, [{'title': book['title']}])] or fitting
        found = fitting or found
    if wanted.newest:
        found = sorted(found, key=book_year, reverse=True)
    distinct, titles = [], set()
    for book in found:
        key = (normalize_catalog(book['title']), book['kind'])
        if key not in titles:
            titles.add(key)
            distinct.append(book)
    left = [book for book in distinct if book['id'] not in wanted.shown] if wanted.more else distinct
    books, context = left[:_LISTED], {'context_query': f'Tìm sách {wanted.topic}'}
    limit = f' ({", ".join(limits)})' if limits else ''
    if not books:
        opening = (f'Bạn đã xem hết tài liệu về **{wanted.topic}**{limit} trong danh mục của website.' if wanted.more and distinct else
                   f'Mình chưa thấy tài liệu nào về **{wanted.topic}**{limit} trong danh mục của website.')
        return {**result(f'{opening} Bạn thử bỏ bớt điều kiện, đổi từ khóa, hoặc tìm trực tiếp trên OPAC.',
                         'needs_confirmation' if status else 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {wanted.topic}'], 'catalog'), 'books': [], **context}
    order = ' khác' if wanted.more else ' mới nhất' if wanted.newest else ''
    level = f' {wanted.level}' if wanted.level else ''
    if wanted.level and not fitting:
        lead = (f'Mình chưa thấy cuốn nào về **{wanted.topic}** ghi rõ là {wanted.level}. Dưới đây là {len(books)} {name} cùng chủ đề{limit}. '
                'Bạn xem mục lục, hoặc hỏi giảng viên cuốn hợp với môn học.')
    elif wanted.words and none_of_kind:
        lead = f'Mình chưa thấy biểu ghi nào về **{wanted.topic}** ghi là {wanted.label}. Dưới đây là {len(books)} tài liệu cùng chủ đề{limit}.'
    else:
        lead = f'Đây là {len(books)} {name}{order} về **{wanted.topic}**{level}{limit}.'
    hint = _listing_answer(books, len(left)).split('. ', 1)[1]
    return {**result(f'{lead} {hint}', sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=[*_borrow_suggestions(state, books), *(['Còn cuốn nào khác không?'] if len(left) > _LISTED else [])], mode='catalog'),
            'books': books, 'list_book_ids': [book['id'] for book in books], **context}


def _limited_reply(state, wanted, depth):
    """Books of one publisher, or without the kinds the reader does not want."""
    if not wanted.topic:
        held = [book for book in public_books_by_ids(state.db, sorted(wanted.within)).values() if book]
        books = sorted(held, key=book_year, reverse=True)[:_LISTED]
        lead = f'Danh mục của website có {len(held):,} tài liệu của **NXB {wanted.publisher}**. Đây là {len(books)} tài liệu mới nhất.'.replace(',', '.')
        return {**result(f'{lead} Bạn thêm chủ đề để mình lọc, ví dụ “Sách {{topic}} của NXB {wanted.publisher}”.'.replace('{topic}', 'toán'),
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=_borrow_suggestions(state, books), mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    found = _refined_reply(state, wanted)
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


def _picked_reply(state, number, ids):
    """"Cuốn 3" on its own: name the book and offer what can be done with it."""
    if len(ids) < 2:
        return None
    if not 1 <= number <= len(ids):
        return result(f'Danh sách vừa rồi có {len(ids)} tài liệu, nên không có số {number}. Bạn chọn từ 1 đến {len(ids)}, hoặc nhắn “còn cuốn nào khác không” để xem thêm.',
                      'clarify', suggestions=['Còn cuốn nào khác không?', 'Tóm tắt cuốn số 1'])
    book = public_book(state.db, ids[number - 1])
    if not book:
        return None
    facts = [f'tác giả {book["author"]}' if book['author'] else '', f'xuất bản năm {book["year"]}' if book['year'] else '',
             'tài liệu số' if book['kind'] == 'digital' else 'sách giấy, chỉ đọc tại thư viện' if reads_on_site(book) else 'sách giấy']
    can_borrow = book['kind'] != 'digital' and not reads_on_site(book) and getattr(state.settings, 'circulation', False)
    return {**result(f'Bạn đã chọn “{book["title"]}”: {", ".join(filter(None, facts))}. Bạn muốn xem tóm tắt, trích dẫn{" hay đăng ký mượn" if can_borrow else ""}?',
                     sources=[{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}],
                     suggestions=['Tóm tắt cuốn này', *(['Mượn cuốn này'] if can_borrow else []), 'Trích dẫn cuốn này theo APA'], mode='catalog'),
            'books': [book], 'list_book_ids': list(ids)}


def _reading_reply(state, book_id, history):
    """Whether the book under discussion can be read on screen."""
    book = public_book(state.db, book_id)
    if not book:
        return None
    if book['kind'] == 'digital':
        answer = f'**Được, “{book["title"]}” là tài liệu số.** Bạn mở liên kết nguồn bên dưới để đọc. Thư viện số có thể yêu cầu đăng nhập, và mỗi tài liệu có quyền xem riêng.'
    else:
        answer = (f'**Chưa có bản đọc trực tuyến.** “{book["title"]}” là sách giấy' + (', chỉ đọc tại thư viện.' if reads_on_site(book) else ', bạn đăng ký mượn rồi nhận tại quầy.')
                  + ' Muốn đọc ngay trên máy, bạn tìm tài liệu số cùng chủ đề.')
    kept = _extract_conversation_slots(history)['active_list_book_ids']
    can_borrow = book['kind'] != 'digital' and not reads_on_site(book) and getattr(state.settings, 'circulation', False)
    return {**result(answer, sources=[{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}],
                     suggestions=['Mượn cuốn này'] if can_borrow else ['Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'] if book['kind'] == 'digital' else [], mode='catalog'),
            'books': [book], 'list_book_ids': kept if book_id in kept else [book_id]}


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
        return _reading_reply(state, chosen[0], history)
    if chosen:
        return ask(chosen[1], history, chosen[0])
    full = standalone(question, history) or continued_search(question, history)
    if full:
        return ask(full)
    earlier = cut_to_list(question, history) if len(_extract_conversation_slots(history)['active_list_book_ids']) < 2 else None
    shown = _extract_conversation_slots(earlier or history)['active_list_book_ids']
    if len(shown) > 1:
        question = spell_position(question, len(shown))
    number = picked_number(question)
    asked = next((turn['content'] for turn in reversed(history) if turn['role'] == 'user'), '')
    if number and 1 <= number <= len(shown) and book_attributes(direct_document_intent(asked)):
        # "Tóm tắt cuốn …" offered several records, and the number is the answer to that.
        return ask(f'cuốn số {number}', history)
    picked = _picked_reply(state, number, shown) if number else None
    if picked:
        return picked
    if earlier or (question != typed and book_position(question)):
        return ask(question, earlier or history)
    wanted = read_refinement(question, history)
    if wanted:
        refined = _refined_reply(state, wanted)
        if wanted.level and sets_level(question) and 'chưa thấy' in refined['answer']:
            # Reading advice knows more signs of an easy book than its title.
            advised = ask(question, history)
            return advised if advised.get('books') else refined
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
    if not asked and not alone:
        return None
    last = next((turn for turn in reversed(history or []) if turn['role'] == 'assistant' and turn.get('book_ids')), {})
    ids = last.get('book_ids') or []
    book = public_book(state.db, ids[0]) if len(ids) == 1 else None
    if not book:
        books = [held for row_id in ids[:_LISTED] if (held := public_book(state.db, row_id))]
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


def _nothing_found(typed, searched):
    """No record fits. Name what was searched for and give the reader the next steps."""
    if names_this_book(typed):
        return {**result(WHICH_BOOK, 'clarify', suggestions=['Tìm sách kế toán', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'], mode='catalog'), 'books': []}
    topic = missing_subject(typed)
    by = 'của' if re.search(r'\b(?:cua|tac gia)\b', normalize(typed)) else 'về'
    opening = f'Mình chưa thấy tài liệu nào {by} **{topic}** trong danh mục trên website.' if topic else 'Mình chưa thấy tài liệu phù hợp trong danh mục trên website.'
    return {**result(f'{opening} Điều này không chứng minh thư viện không có sách.\n\n'
                     '- Bạn nhập **tên/tác giả** cụ thể hơn, hoặc thử một chủ đề rộng hơn.\n'
                     '- Thư viện chưa có thì bạn có thể đề nghị bổ sung sách.\n\n'
                     'Bạn cần sách này cho môn học nào? Nhắn tên môn, mình tìm cuốn gần nhất.',
                     'not_found', [],
                     ['Không tìm thấy sách cần thì làm sao?', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'], 'catalog'),
            'books': [], 'context_query': searched, 'unsure': 'books'}


def _which_to_borrow(state, question, history):
    """"Mượn luôn" after a list, or with no book in sight: ask which one instead of searching for "luôn"."""
    if not wants_to_borrow(question) or not getattr(state.settings, 'circulation', False):
        return None
    last = next((turn for turn in reversed(history or []) if turn['role'] == 'assistant'), {})
    listed = (last.get('book_ids') or [])[:_LISTED]
    if len(listed) == 1:
        return None
    held = public_books_by_ids(state.db, listed)
    books = [held[row_id] for row_id in listed if row_id in held]
    on_loan = [number for number, book in enumerate(books, 1) if book['kind'] != 'digital' and not reads_on_site(book)]
    if books and on_loan:
        return {**result('Bạn muốn mượn **cuốn số mấy** trong danh sách? Bạn nhắn “Mượn cuốn số ' + str(on_loan[0]) + '”, hoặc bấm **Đăng ký mượn** trên thẻ sách.', 'clarify',
                         suggestions=[f'Mượn cuốn số {number}' for number in on_loan[:3]], mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    if books:
        return {**result('Các tài liệu này không mượn về nhà được: bản số đọc trên máy, bản giấy chỉ đọc tại thư viện. Bạn cần sách mượn về thì nhắn “Mượn về được”, mình lọc lại.', 'clarify',
                         suggestions=['Mượn về được', 'Đọc online được không?'], mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    return result('Bạn muốn mượn **cuốn nào**? Bạn nhắn tên sách hoặc môn học, mình tìm rồi bạn bấm **Đăng ký mượn** ngay trên thẻ sách.', 'clarify',
                  suggestions=['Sách kế toán', 'Mượn sách trên website thế nào?', 'Tôi đang mượn những sách nào?'])


def _isbn_reply(question):
    if not re.fullmatch(r'(?:(?:tim|kiem|sach|cuon|co|ma|so|tra cuu|toi|minh|em|muon|theo) )*isbn(?: \w{1,3}){0,2}(?: \d[\dx]*)+(?: khong| la (?:sach|cuon) (?:gi|nao))?', normalize_catalog(question)):
        return None
    return result('Danh mục trên website chưa lưu mã ISBN, nên mình không tìm theo mã này được. '
                  'Bạn gửi mình **tên sách** hoặc **tác giả**, hoặc nhập mã ISBN vào mục Tra cứu nâng cao của OPAC.', 'needs_confirmation',
                  [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], mode='catalog')


_WHAT_IS = re.compile(r'^\s*(?:(?:khái niệm|khai niem|định nghĩa|dinh nghia|giải thích|giai thich)\s+(?:về\s+|ve\s+)?)?(?P<topic>[^,.;?!]{2,60}?)\s+(?:là|la|nghĩa là|nghia la)\s+(?:gì|gi)(?:\s+(?:vậy|vay|thế|the|ạ|a))*\s*[?.!]*$', re.IGNORECASE)


def _outside_with_books(state, question):
    """General knowledge is not answered here. When the catalogue holds books on the subject, say so."""
    reply = library_redirect(question, out_of_scope=True)
    asked = _WHAT_IS.match(unicodedata.normalize('NFC', question))
    topic = asked['topic'].strip() if asked else ''
    if topic and len(topic.split()) <= 6 and bare_topic_books(state, topic)[1]:
        reply['answer'] += f'\n\nMuốn đọc về **{topic}**, bạn nhắn “Tìm sách {topic}”: danh mục có tài liệu về chủ đề này.'
        reply['suggestions'] = [f'Tìm sách {topic}', *(reply.get('suggestions') or [])][:4]
    return reply


def _as_book_search(state, question, user, depth):
    """A few words that name nothing about the library, such as "thiên văn học": the books found by searching for them, or None."""
    words = question.strip(' .?!').split()
    if depth or not 2 <= len(words) <= 5 or question.isascii() or library_subject(question) or outside_definition(question) or not bare_subject(question):
        return None
    reply = answer_question(state, f'Tìm sách về {" ".join(words)}', user=user, _depth=depth + 1)
    # The nearest books to "bầu cử mỹ ai thắng" answer nothing.
    about = max((topic_share(' '.join(words), book) for book in reply.get('books') or ()), default=0)
    return reply if reply['status'] == 'answered' and about >= 0.5 else None


def _names_a_subject(state, question, rows):
    """Whether a few words typed with accents stand side by side in several titles and in no question about the library."""
    words = question.strip(' .?!').split()
    if not 2 <= len(words) <= 4 or question.isascii() or is_book_request(question):
        return False
    phrase = f' {" ".join(words)} '.lower()
    if topic_for(normalize(question)) or any(phrase in f' {text.lower()} ' for row in rows for text in (row['question'], *row['aliases'])):
        return False
    return len(named_books(state, ' '.join(words))) >= 3


def _bare_topic_reply(state, question):
    if len(question.split()) <= 4 and topic_for(f'thu vien co {normalize(question)} khong'):
        # "Máy lạnh" asks about the library, not for a book.
        return None
    question = re.sub(r'^\s*(?:tìm|tim|kiếm|kiem)\s+(?=(?:truyện|truyen|tiểu thuyết|tieu thuyet|thơ|tho)\b)', '', question, flags=re.IGNORECASE)
    topic, found = bare_topic_books(state, question)
    # "Trần Đăng Hưng" on its own is an author.
    found = found or (named_books(state, question.strip(' .?!'), author=True) if 2 <= len(question.split()) <= 5 else [])
    if not found:
        return None
    books = periodicals_last(question, found)[:5]
    return {**result(_listing_answer(books, len(found)) + origin_note(topic), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=_borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}


def _listing_answer(books, total):
    """Say what the list holds, so the reader can choose without opening every record."""
    print_count = sum(book['kind'] != 'digital' for book in books)
    digital_count = len(books) - print_count
    lead = f'Đây là {len(books)} tài liệu phù hợp nhất' if total > len(books) else f'Mình tìm được {len(books)} tài liệu phù hợp'
    if print_count and digital_count:
        lead += f', gồm {print_count} sách giấy và {digital_count} tài liệu số'
    years = [int(match[0]) for book in books if (match := re.search(r'\b(?:19|20)\d{2}\b', book['year'] or ''))]
    if len(years) > 1 and min(years) != max(years):
        lead += f', xuất bản từ {min(years)} đến {max(years)}'
    on_site = sum(reads_on_site(book) for book in books)
    hint = ('Các bản giấy này chỉ đọc tại thư viện. Bấm vào thẻ tài liệu để xem chi tiết.' if on_site and on_site == print_count else
            'Bấm vào thẻ sách để xem chi tiết hoặc đăng ký mượn.' if print_count else
            'Bấm vào thẻ tài liệu để xem chi tiết và điều kiện đọc trực tuyến.')
    return f'{lead}. {hint}'


def _without_strays(topic, books):
    """When some of the first books name the topic, the Vietnamese ones that share no word with it are strays."""
    first = books[:40]
    if not 1 <= len(topic.split()) <= 12 or not names_topic(topic, first):
        return books
    return [book for book in first if book['title'].isascii() or closeness(topic, book) > 0] + books[40:]


def _with_a_shared_word(topic, books):
    """The books that name some part of the topic, closest first. Statics is no answer to "sách tử vi", however near the vectors are."""
    shares = [(closeness(topic, book), book) for book in books]
    return [book for share, book in sorted(shares, key=lambda pair: -pair[0]) if share > 0]


def _nearest_answer(topic, books):
    """No record names the topic: say so before showing what came closest."""
    return (f'{NOTHING_NAMED}**{topic}**. '
            f'Dưới đây là {len(books)} tài liệu gần nhất, có thể chưa đúng ý bạn. Bạn thử từ khóa khác hoặc tìm trực tiếp trên OPAC.')


def _borrow_suggestions(state, books):
    suggestions = ['Tóm tắt cuốn số 1'] if len(books) > 1 else []
    number = next((n for n, book in enumerate(books, 1) if book['kind'] != 'digital' and not reads_on_site(book)), None)
    if number and getattr(state.settings, 'circulation', False):
        suggestions.append(f'Mượn cuốn số {number}')
    return suggestions


_ONLY_YEARS = re.compile(
    r'^(?:(?:co|con|cho|toi|minh|em|xem|tim|liet ke|goi y|nhung|cac|thu vien|danh muc|bao nhieu|may|muon|can|moi) )*'
    r'(?:cuon |quyen )?(?:sach|tai lieu|giao trinh|luan van|nhan de)(?: (?:nao|gi|moi|khong|a|duoc))*$')


_WRITTEN_BY = re.compile(
    r'^\s*(?:(?:tìm|tim|cho|em|mình|minh|tôi|toi|cần|can|có|co|các|cac|những|nhung|xem)\s+)*(?:cuốn\s+|cuon\s+)?(?:sách|sach|tài liệu|tai lieu|giáo trình|giao trinh)\s+'
    r'(?:của|cua|do|tác giả|tac gia)\s+(?:(?:tác giả|tac gia|thầy|thay|cô|co|gs|pgs|ts|ths)\.?\s+)*(?P<name>[^\W\d_]+(?:\s+[^\W\d_]+){1,5}?)(?:\s+(?:viết|viet|biên soạn|bien soan|không|khong|ạ))*\s*[?.!]*$', re.IGNORECASE)


def _dated_count(state, topic, period):
    """How many titles a period holds, on one topic or in the whole catalogue."""
    if topic:
        rows = [(book['kind'], book, 1) for book in count_titles(state, topic)]
    else:
        with state.db() as db:
            rows = [(row['kind'], dict(row), row['total']) for row in db.execute(
                'SELECT kind, year, COUNT(*) AS total FROM books_discovery WHERE published=TRUE GROUP BY kind, year').fetchall()]
    rows = [(kind, total) for kind, row, total in rows if (period.since or 1) <= book_year(row) <= (period.until or 9999)]
    total, digital = sum(amount for _, amount in rows), sum(amount for kind, amount in rows if kind == 'digital')
    label, about = period_label(period.since, period.until), f' về “{topic}”' if topic else ''
    if not total:
        return {**result(f'Mình chưa thấy tài liệu nào{about} xuất bản {label} trong danh mục của website.', 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], mode='catalog'), 'books': []}
    everything, printed, online = (f'{number:,}'.replace(',', '.') for number in (total, total - digital, digital))
    example = f'Sách {topic or "logistics"} {label}'
    closing = ('Đây là số nhan đề, không phải số bản sách trên kệ.' if topic else
               f'Bạn nhắn thêm chủ đề hoặc môn học, ví dụ “{example}”, mình sẽ tìm trong số này.')
    return {**result(f'**Danh mục có {everything} nhan đề{about} xuất bản {label}**, gồm {printed} sách giấy và {online} tài liệu số.\n\n{closing}',
                     suggestions=[example], mode='catalog'), 'books': []}


def _dated_reply(state, question):
    """"Sách python sau 2020", "có bao nhiêu sách logistics từ 2020 đến 2023", "sách xuất bản năm 2025"."""
    wanted, period = read_dated_search(question)
    if not period:
        return None
    counted = parse_count_question(period.rest)
    if counted or _ONLY_YEARS.match(normalize_catalog(period.rest)):
        return _dated_count(state, counted, period)
    held = f' {normalize_catalog(f"{wanted.topic if wanted else period.rest} {period.typed}")} '
    if any(held in f" {normalize_catalog(book['title'])} " for book in search_local(state.db, held.strip(), fuzzy=False)[:40]):
        # "Excel 2010" and "giai đoạn từ năm 2015 đến năm 2018" are parts of a title.
        return None
    author = _WRITTEN_BY.match(period.rest)
    if author:
        if period.since == period.until:
            # One exact year is a condition the record search already checks.
            return None
        books = [book for book in named_books(state, author['name'], author=True) if (period.since or 1) <= book_year(book) <= (period.until or 9999)]
        name, label = author['name'], period_label(period.since, period.until)
        if not books:
            return {**result(f'Mình chưa thấy tài liệu nào của **{name}** xuất bản {label} trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}], [f'Sách của tác giả {name}'], 'catalog'), 'books': []}
        shown = sorted(books, key=book_year, reverse=True)[:_LISTED]
        return {**result(f'Đây là {len(shown)} tài liệu của **{name}** ({label}). {_listing_answer(shown, len(books)).split(". ", 1)[1]}',
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in shown],
                         suggestions=_borrow_suggestions(state, shown), mode='catalog'), 'books': shown, 'list_book_ids': [b['id'] for b in shown]}
    if not wanted and 2 <= len(period.rest.split()) <= 10 and find_titles(state, period.rest.strip(' ,.?!'), prefix=False):
        # "Luật giao thông đường bộ năm 2008": a title without the word "sách".
        wanted = Refinement(period.rest.strip(' ,.?!'), since=period.since, until=period.until)
    if not wanted:
        return None
    found = _refined_reply(state, wanted)
    # A bare year that no such book has may be part of a name instead.
    return None if period.bare and not found['books'] else found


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
                         [{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}],
                         [f'Tìm sách {request.topic}'], 'catalog'), 'books': [], **context, **({} if semantic_status else {'unsure': 'books'})}
    return {**result(describe(request, books, total, extra), 'answered',
                     [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     _borrow_suggestions(state, books), 'catalog'), 'books': books, **context}


def answer_question(state, question, history=None, *, on_stage=None, book_id=None, user=None, _depth=0):
    callback = on_stage if on_stage is not None else _STAGE_CALLBACK.get()
    def emit_stage(stage, label):
        if callback is not None:
            callback(stage, label)
    _published_cache = [None]
    def turn_published_rows():
        if _published_cache[0] is None:
            _published_cache[0] = published_rows(state.db)
        return _published_cache[0]

    if len(question)>MAX_MODEL_MESSAGE_CHARS:
        return result('Mình đã nhận đầy đủ tin nhắn, nhưng nội dung vượt khả năng đọc trong một lượt của mô hình đang dùng. Bạn hãy chia thành các phần nhỏ hơn hoặc gửi riêng câu hỏi và đoạn cần hỗ trợ. Mình không âm thầm cắt nội dung để trả lời như đã đọc hết.', 'clarify')
    limits=read_limits(state,plain_words(question)) if book_id is None else None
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
        if _depth < 2 and re.match(r'^(?:(?:vay|the) )?(?:(?:toi|minh|em) (?:muon|can) (?:hoi )?)?'
                    r'(?:lam the nao|lam sao|huong dan|cach)\b',normalize(followup)) and library_subject(followup):
            return answer_question(state,followup,on_stage=callback,_depth=_depth+1)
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
    if not book_id and not raw_opac_id:
        worded = _depth < 2 and (worded_as(typed) or worded_as(original_question))
        if worded and reviewed_as_asked() and normalize(worded) not in {normalize(row['question']) for row in reviewed_as_asked()}:
            worded = None
        if worded and not history:
            return answer_question(state, worded, history, on_stage=callback, user=user, _depth=_depth + 1)
        own = _own_account_reply(state, original_question, user)
        if own:
            return own
        followup = _this_book_reply(state, original_question, history) or _which_one_reply(state, original_question, history) or _which_to_borrow(state, original_question, history) or (
            _followup_reply(state, original_question, history, user, callback) if history and not _depth else None)
        if followup:
            return followup
        if limits:
            return _limited_reply(state, limits, _depth)
        if worded:
            return answer_question(state, worded, history, on_stage=callback, user=user, _depth=_depth + 1)
        if asks_for_more(original_question):
            return result('Bạn muốn xem thêm sách về chủ đề nào? Bạn nhắn tên môn học, ngành hoặc tác giả, mình tìm ngay.', 'clarify',
                          suggestions=['Tìm sách lập trình mới nhất', 'Tìm luận văn về logistics'])
        if books_for_any_student(original_question) and not restate(original_question):
            return result('Bạn học ngành nào, hoặc đang cần sách cho môn gì? Bạn nhắn tên ngành hay môn học, mình tìm ngay. Sinh viên năm đầu thường tìm giáo trình các môn chung như toán cao cấp, triết học hoặc tiếng Anh.',
                          'clarify', suggestions=['Tìm giáo trình toán cao cấp', 'Tìm giáo trình triết học', 'Sách học tiếng Anh'])
        together = _books_and_services_reply(state, original_question, user, _depth)
        if together:
            return together
        plain = _depth < 2 and (without_introduction(original_question) or restate(original_question) or plain_book_request(original_question))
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
            return answer_question(state, plain, history, on_stage=callback, user=user, _depth=_depth + 1)
        if help_:
            return result(help_.answer, help_.status, citations(help_, turn_published_rows(), source), suggestions=help_.suggestions)
        if not history and is_remark(typed) and not topic_for(normalize(typed)):
            return library_redirect(question, out_of_scope=True)
    if not book_id and not raw_opac_id and not _OUTSIDE_TASK.search(intent_q):
        chosen = _selected_reader_answer(state, original_question, intent_q, turn_published_rows)
        if chosen is not None:
            return chosen
        compound = _compound_holiday_card(state, original_question, load_published=turn_published_rows)
        if compound is not None:
            return compound
        lunar = _answer_lunar_holiday(original_question, intent_q)
        if lunar is not None:
            return lunar
        wanted = wanted_question(original_question) if _depth < 2 and original_question == unquoted_text(original_question) else None
        if wanted:
            return answer_question(state, wanted, history, on_stage=callback, user=user, _depth=_depth + 1)
        card_guide = reader_card_guidance(
            original_question, history, is_courtesy=is_courtesy, selection_for=_reader_selection,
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
    if (not book_id and not raw_opac_id and re.search(_HOURS_PLACE, intent_q)
            and not _OUTSIDE_TASK.search(intent_q)
            and not GROUP_ROOM.search(intent_q)
            and _HOLIDAY_SERVICE_HOURS.search(intent_q)):
        branches = requested_campuses(_campus_query(original_question))
        if branches is not None:
            offsets = {DAY_OFFSETS[match] for match in re.findall(r'\b(?:' + '|'.join(DAY_OFFSETS) + r')\b', intent_q)}
            holiday = _answer_fixed_holiday(
                state, original_question, intent_q, offsets,
                tuple(sorted(branches)) or LIBRARY_CAMPUSES, _extract_clock_matches(original_question),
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
                and not re.search(r'\b(?:lien thu vien|mltv|sach mau|thu vien mau|mat sach|hu hong)\b',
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
        same_author = _same_author_reply(state, original_question, history, book_id)
        if same_author:
            return same_author
    if book_id is None and not raw_opac_id:
        paper = _write_my_paper(original_question)
        if paper:
            return paper
    may_be_reviewed = (
        book_id is None and not raw_opac_id and original_question == unquoted_text(original_question)
        and not _OUTSIDE_TASK.search(intent_q)
        and (not _NON_LIBRARY_SERVICE.search(intent_q) or _LIBRARY_SERVICE_CUE.search(intent_q))
    )
    # The reader's own words, before synonyms are added for retrieval.
    reviewed_q = normalize(original_question)
    if may_be_reviewed:
        reviewed = reviewed_service(original_question, reviewed_q, turn_published_rows())
        if reviewed:
            return reviewed_reply(reviewed)
        if not history and _names_a_subject(state, original_question, turn_published_rows()):
            # "Học máy" is machine learning, not the computers for study.
            subject_books = _bare_topic_reply(state, original_question)
            if subject_books:
                return subject_books
        # "Luận văn về logistics" names a topic. A rule that mentions theses must not answer it.
        topical = (_isbn_reply(original_question) or _titled_reply(state, original_question, user) or _dated_reply(state, original_question)
                   or _stock_reply(state, original_question, user) or _topic_books_reply(state, original_question, _depth) or _filtered_topic_reply(state, original_question)
                   or _absent_author_reply(state, original_question, _depth)
                   # "Mạng máy tính" is a title here, not a question about the library's computers.
                   or (_bare_topic_reply(state, original_question) if not history and 3 <= len(original_question.split()) <= 12
                       and not is_book_request(original_question)
                       and find_titles(state, original_question.strip(' .?!'), prefix=False) else None))
        if topical is not None:
            return topical
    if book_id is None and not raw_opac_id and question == unquoted:
        both = _depth < 2 and answer_each_part(
            state, original_question, history, user, turn_published_rows, source,
            lambda part: answer_question(state, part, [], on_stage=callback, user=user, _depth=_depth + 1),
        )
        if both:
            answer, status, sources, suggestions = both
            return result(answer, status, sources, suggestions=suggestions)
        renewal = _renewal_request(state, question, user)
        if renewal:
            return renewal
        if _OWN_LOANS_QUERY.fullmatch(_circulation_intent_text(question)):
            own = _try_circulation_assist(state, question, intent_q, unquoted, history, book_id, user)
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
    criteria = parse_book_criteria(original_question) if book_id is None else {'has_concrete': False}
    group_room_info = (book_id is None and _is_group_room_info_query(intent_q, history))
    if (not book_id and not raw_opac_id and question == unquoted
            and len(question) <= 600 and '://' not in question and not _OUTSIDE_TASK.search(intent_q)
            and not re.search(r'\b(?:gia han giup|gia han ho|dat phong giup|tim sach ve|goi y sach|qua han|tien phat|huy gia han|khong muon gia han)\b', intent_q)):
        from .multi_source import service_guides
        asks_bibliography = is_book_request(unquoted) and bool(
            {'author', 'year', 'format', 'publisher', 'isbn'} & set(book_attributes(intent_q))
        )
        guides = service_guides(intent_q, turn_published_rows, catalog_query=criteria['has_concrete'] or asks_bibliography)
        # The two OPAC guides cover fields, Boolean operators and filters.
        advanced_search = len(guides) == 2 and all(g['category'] == 'opac' for g in guides)
        if guides and len(_guide_parts(question)) <= (3 if advanced_search else len(guides)):
            return _guide_reply(guides)
    if not book_id and not raw_opac_id and not criteria['has_concrete'] and not group_room_info and question == unquoted:
        combined = _combined_faq(question, turn_published_rows)
        if combined:
            return combined
        if question.count('?') <= 1 and not re.search(r'[;\n]|\?\s*\S', question):
            if history and re.search(r'\b(?:chot|xac nhan|muc nao)\b', intent_q) and re.search(r'\d+ dong\b', intent_q):
                previous = next((normalize(t['content']) for t in reversed(history) if t['role']=='user'), '')
                if re.search(r'\b(?:tien phat|phi qua han|phat tre han)\b', previous):
                    pending = [r for r in turn_published_rows() if r['category']=='fees' and r['status']=='needs_confirmation']
                    if len(pending) == 1:
                        return result(pending[0]['answer'], 'needs_confirmation', [source(pending[0])])
            detail = _reader_faq(intent_q, turn_published_rows, history) or _service_detail(intent_q, turn_published_rows)
            if detail:
                return detail
    if (getattr(state.settings,'demo_reservations',False)
            and re.search(r'\b(?:sach mau|thu vien mau)\b',intent_q)
            and re.search(r'\b(?:nhan sach|gia han|tra sach|han tra)\b',intent_q)):
        return result('Mở Thư viện mẫu và đăng nhập để xem khoản mượn. Sau khi đăng ký, chọn “Nhận sách” để có hạn trả 7 ngày. '
                      'Bạn có thể gia hạn một lần thêm 7 ngày nếu chưa quá hạn, hoặc chọn “Trả sách” để trả bản mẫu.',mode='demo_reservation')
    if (re.search(r'\b(lien thu vien|mltv)\b', intent_q)
            or ('lien ket thu vien' in intent_q and re.search(r'\b(?:muon|tra sach|bach khoa)\b', intent_q))):
        return _answer_interlibrary(intent_q, turn_published_rows())
    circulation_reply = _try_circulation_assist(state, question, intent_q, unquoted, history, book_id, user)
    if circulation_reply is not None:
        return circulation_reply
    reservation_request = re.match(r'^(?:(?:vay|the|ban|toi|minh|em|co|muon|hay|giup|vui|long) ){0,8}(?:dang k[iy] (?:muon|sach)|dat cho (?:muon|sach)|dat muon)\b', intent_q)
    reservation_guidance = re.search(r'\b(?:khac|co phai|gia han|the nao|lam sao|opac)\b', intent_q)
    chat_borrow = re.fullmatch(
        r'(?:(?:vay|the|cho|toi|minh|em|e|ban) )*(?:(?:co(?: the)?|muon) )?(?:dang k[iy] )?muon '
        r'(?:sach|tai lieu|(?:cuon|quyen)(?: sach)?)(?: (?:nay|do|ay))? '
        r'(?:(?:ngay|truc tiep) )?(?:(?:tai|o) day|(?:qua|tren|trong) (?:chatbot|(?:(?:doan|khung|o) )?chat)(?: nay)?)'
        r'(?: (?:duoc )?khong)?(?: a)?', intent_q)
    if chat_borrow or (reservation_request and not reservation_guidance):
        opening='Bạn chưa thể mượn sách thật ngay trong chatbot. ' if chat_borrow else ''
        if getattr(state.settings, 'demo_reservations', False):
            return result(opening+'Bạn có thể đăng ký mượn tại Thư viện mẫu. Hãy đăng nhập, chọn sách mẫu và xác nhận yêu cầu. Yêu cầu được lưu trong kho giả lập.', mode='demo_reservation')
        return result(opening+'Bạn có thể đăng ký mượn trên OPAC. Mở biểu ghi, đăng nhập bằng tài khoản thư viện và chọn “Đăng ký mượn” nếu có. Sau đó, kiểm tra yêu cầu trong Trang cá nhân.',
                      sources=[{'title':'Mở OPAC thư viện','url':'https://opacthuvien.ut.edu.vn/opac/','checked_at':None},
                               {'title':'Hướng dẫn đăng ký mượn trên OPAC','url':'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=7','checked_at':None}])
    if book_id is None and _depth < 2:
        early_slots = _extract_conversation_slots(history)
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
                    return answer_question(state, question, history, on_stage=callback, book_id=opac_book['id'], user=user, _depth=_depth + 1)
                siblings = find_sibling_editions(state.db, opac_book)
                note = ''
                req_year = criteria.get('year') or target_edition_year
                book_year = (opac_book.get('year') or '').strip()
                if req_year and book_year and req_year != book_year:
                    note = f'Lưu ý: mã OPAC {raw_opac_id} tương ứng với ấn bản năm {book_year} (không phải năm {req_year}).'
                    alt_same_year = [b for b in siblings if (b.get('year') or '').strip() == req_year]
                    if alt_same_year:
                        alt_links = ', '.join(_format_opac_link(b) or b['title'] for b in alt_same_year[:3])
                        note += f' Bản năm {req_year} tương ứng: {alt_links}.'
                pool_ids = [b['id'] for b in siblings] if len(siblings) > 1 else [opac_book['id']]
                return _format_book_reply(opac_book, early_attrs, note=note, list_book_ids=pool_ids)
            if has_explicit_opac_cue(original_question) or early_slots['active_book_ids']:
                return result(
                    f'Mình chưa tìm thấy biểu ghi công khai nào có mã OPAC {raw_opac_id} trong danh mục đã rà soát của chatbot. '
                    f'Bạn có thể kiểm tra trực tiếp trên {_markdown_link("OPAC Thư viện UTH", _OPAC_HOME_URL)} hoặc gửi kèm nhan đề/tác giả.',
                    'not_found',
                    sources=[{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}],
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
                        return answer_question(state, question, history, on_stage=callback, book_id=chosen['id'], user=user, _depth=_depth + 1)
                    keep_ids = pool_ids if chosen['id'] in pool_ids else [b['id'] for b in (find_sibling_editions(state.db, chosen) or [chosen])]
                    return _format_book_reply(chosen, early_attrs, list_book_ids=keep_ids)
                if len(year_matches) > 1:
                    return _format_edition_choices(year_matches)
                if pool_books:
                    siblings = find_sibling_editions(state.db, pool_books[0]) or pool_books
                    return _format_edition_choices(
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
        is_campus_without_book = bool(requested_campuses(_campus_query(question)) and not criteria.get('has_book_cue'))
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
                    return answer_question(state, question, history, on_stage=callback, book_id=chosen['id'], user=user, _depth=_depth + 1)
                return _format_book_reply(chosen, early_attrs, list_book_ids=[chosen['id']])
            if len(matches) > 1:
                return _format_edition_choices(matches)
            if criteria.get('year') and (criteria.get('authors') or criteria.get('title_hint') or criteria.get('maybe_authors')):
                alt = search_books_by_criteria(state.db, {**criteria, 'year': None})
                if 1 <= len(alt) <= 5:
                    return _format_edition_choices(
                        alt,
                        intro=f'Mình chưa thấy biểu ghi khớp năm {criteria["year"]} theo các điều kiện bạn nêu. Hiện có các ấn bản khác:',
                        status='not_found',
                    )
            if strict_filter:
                named = exactly_named(state, original_question)
                if named:
                    return _title_list(state, named)
                return result(
                    'Chưa có biểu ghi khớp đồng thời các tiêu chí bạn nêu trong danh mục đã rà soát của chatbot. '
                    f'Điều này không chứng minh thư viện không có sách. Bạn có thể kiểm tra trực tiếp trên {_markdown_link("OPAC Thư viện UTH", _OPAC_HOME_URL)} hoặc gửi kèm mã OPAC.',
                    'not_found',
                    sources=[{'title': 'Mở OPAC thư viện', 'url': _OPAC_HOME_URL, 'checked_at': None}],
                    mode='catalog',
                )
    if _depth < 2 and len(question) <= 600:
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
                        listing=answer_question(state,'Tìm sách '+topic[1] if topic else lookup,history,_depth=_depth+1)
                        guide=answer_question(state,followup,_depth=_depth+1)
                        return {**listing,'answer':listing['answer']+'\n\n'+guide['answer'],
                                'sources':result('',sources=listing['sources']+guide['sources'])['sources'],
                                'status':guide['status'] if listing['status']=='answered' else listing['status']}
                position=book_position(followup)
                if position is None or not is_book_request(lookup):
                    continue
                attributes=book_attributes(followup)
                if not attributes or 'availability' in attributes or not book_reference(followup, ordinal=True):
                    continue
                listing=answer_question(state,lookup,history,_depth=_depth+1)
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
    slots=_extract_conversation_slots(history)
    ids=slots['active_book_ids']
    list_book_ids=slots['active_list_book_ids']
    if re.fullmatch(r'(?:(?:co|tim|goi y|cho (?:em|toi|minh)) )?(?:(?:cuon|sach|quyen|tai lieu) (?:nao )?)?'
                    r'(?:tuong tu|cung chu de|giong)(?: (?:voi )?(?:cuon|quyen|sach|tai lieu) (?:nay|do|ay|thu (?:nhat|hai|ba|tu|nam|[1-5])))?'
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
    if book_id is None and not direct and len(shown) > 1:
        overview = _list_overview(state, intent_q, shown, attributes if len(ids) > 1 else (), user)
        if overview:
            return overview
    if position is None and relative and reference_context:
        if len(ids)==1:
            position=1
        else:
            books=[book for row_id in ids if (book:=public_book(state.db,row_id))]
            return {**result('Bạn đang hỏi về tài liệu nào? Hãy chọn nhan đề hoặc thứ tự trong danh sách để mình đối chiếu đúng biểu ghi.','clarify'),'books':books}
    selected_book=None
    lookup_text=question
    kind_followup=book_format_filter(question) if book_id is None and position is None and not direct else None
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
                return _picked_reply(state, position, ids)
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
    if q==original_q and book_followup(intent_q) and book_attribute(intent_q) and not is_book_request(question):
        return result('Bạn đang hỏi về tài liệu nào? Vui lòng cung cấp nhan đề hoặc tìm sách trước để mình đối chiếu đúng biểu ghi.', 'clarify',suggestions=['Tìm sách Olympic cơ học'])
    asks_return_date = bool(re.search(r'\b(?:bao gio|khi nao) (?:\w+ ){0,3}tra\b', intent_q))
    if 'muon sach' in intent_q and asks_return_date and not is_borrowing_procedure(question):
        question='Thời hạn mượn sách'
        q=normalize(question)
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
    if selected_book or is_book_request(question):
        if not selected_book and (re.search(r'\b(khong phai|ngoai tru|loai tru|dung lay|khong can|bo qua|mo cua|dong cua|gio phuc vu|lich phuc vu|gia han|'+PENALTY_WORD+r'|qua han|han tra|thoi han|thoi gian muon|muon bao lau|bao nhieu ngay)\b',intent_q) or _names_a_fee(intent_q, original_question) or (natural and re.search(r'\bva (?:sach|tai lieu)\b',intent_q))):
            named=exactly_named(state,original_question)
            if named:
                return _title_list(state,named)
            return result('Câu hỏi có điều kiện loại trừ hoặc nhiều yêu cầu khác nhau. Bạn vui lòng hỏi riêng tên/chủ đề sách cần tìm, sau đó hỏi về dịch vụ để mình đối chiếu đúng từng nguồn.', 'clarify',suggestions=SUGGESTIONS)
        query=selected_book['title'] if selected_book else book_query(question)
        if not selected_book and len(query)>200:
            return result('Từ khóa tra cứu quá dài để đối chiếu danh mục trong một lượt. Bạn hãy gửi tên tài liệu, tác giả hoặc chủ đề ngắn hơn; tin nhắn đã nhận không bị cắt để tìm kiếm.', 'clarify')
        if not query:
            return result('Bạn muốn tìm sách về chủ đề hoặc kỹ năng nào? Cho mình biết tên tài liệu, tác giả hoặc nhu cầu học tập để mình chọn đúng tài liệu.', 'clarify')
        if query:
            emit_stage('retrieving', 'Đang tra cứu danh mục và tài liệu thư viện...')
            recommendation=None
            semantic_status=None
            structured=structured_book_query(question)
            if selected_book:
                books=[selected_book]
            elif structured:
                books=search_books(state,query,field=structured[0])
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
                books=search_books(state,query,field='author')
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
                else:
                    if attributes:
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
                books=_without_strays(typed_query(original_question,query),books)
            total=len(books)
            books=books[:int(quantity[1]) if quantity else 5]
            if books:
                answer=_listing_answer(books,total)
                topic=typed_query(original_question,query)
                if not attributes and not recommendation and len(topic.split())<=12 and not names_topic(topic,books):
                    books=_with_a_shared_word(topic,books)
                    if not books:
                        return _nothing_found(original_question, question)
                    answer=_nearest_answer(topic,books)
                else:
                    answer+=origin_note(topic)
                status='answered'
                answer_sources=[]
                if recommendation and not recommendation['named']:
                    books=_with_a_shared_word(recommendation['asked'],books)
                    if not books:
                        return _nothing_found(original_question, question)
                    answer=_nearest_answer(recommendation['asked'],books)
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
                        attributes=list(dict.fromkeys([*_available_metadata_fields(books[0]),*attributes]))
                    answer,status,answer_sources=book_metadata(books[0],attributes)
                    if (attributes == ['summary'] and description_content(books[0])
                            and re.search(r'\b(?:chi |dua |dua hoan toan )?(?:theo|tren) (?:phan )?mo ta\b', original_q)):
                        status = 'answered'
                suggestions=[]
                if not recommendation and not attributes and not selected_book and len(books)>1:
                    suggestions=['Cuốn nào mới nhất?',*_borrow_suggestions(state,books)]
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
            return _nothing_found(original_question, question)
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
        return hours_answer
    campus_answer = answer_campus_info(state, intent_q, history, get_published_rows=turn_published_rows)
    if campus_answer is not None:
        return campus_answer
    group_room_answer = _answer_group_room(intent_q, history, turn_published_rows)
    if group_room_answer is not None:
        return group_room_answer
    if outside_definition(question) or _OUTSIDE_TASK.search(q):
        return _outside_with_books(state, question)
    if _NON_LIBRARY_SERVICE.search(q) and not _LIBRARY_SERVICE_CUE.search(intent_q):
        return result(
            'Mình chưa tìm được thông tin xác nhận thư viện UTH cung cấp dịch vụ này. '
            'Thư viện chỉ hỗ trợ tra cứu danh mục, mượn/trả tài liệu, phòng đọc, máy tính và tài nguyên điện tử.',
            'not_found',
            suggestions=SUGGESTIONS,
        )
    emit_stage('retrieving', 'Đang tra cứu danh mục và tài liệu thư viện...')
    index_rows = turn_published_rows()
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
    late_return=return_book and re.search(r'\b(?:tre|muon|qua han)\b',intent_q[return_book.end():])
    return_procedure=return_book and re.search(r'\b(?:quay|can lam gi|lam the nao|lam sao|thu tuc|quy trinh|cach tra|tra o dau|co so khac)\b',intent_q)
    return_fee=return_procedure and re.search(r'\b(?:phi|'+PENALTY_WORD+r'|bao nhieu tien)\b',intent_q)
    on_website = getattr(state.settings, 'circulation', False) and _depth < 2 and book_id is None and not raw_opac_id and question == unquoted
    if on_website and not presses_for_a_figure(intent_q) and not re.search(r'\b(?:opac|dat cho|dang ky muon|co so|gia han (?:the|tai khoan))\b', intent_q):
        # The guide entries below describe the counter from before this website kept loans.
        handled = ('Làm mất sách thư viện thì phải làm sao?' if lost_book else 'Làm hỏng sách thì đền thế nào?' if damaged_book
                   else 'Trả sách trễ thì sao?' if late_return else 'Trả sách ở đâu?' if return_book and not return_fee
                   else 'Gia hạn sách thế nào?' if re.search(r'\bgia han\b', intent_q) else None)
        if handled and normalize(handled) != normalize(original_question):
            return answer_question(state, handled, on_stage=callback, user=user, _depth=_depth + 1)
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
        return result('Khi mượn sách và sử dụng dịch vụ thư viện, thư viện yêu cầu xuất trình thẻ bạn đọc. Nếu bạn mất hoặc quên thẻ, hãy hỏi thủ thư trước khi đến xem có thể dùng giấy tờ thay thế hay cần cấp lại thẻ.',
                      'needs_confirmation',refs)
    if re.search(r'\b(?:lam|cap|dang ky) the (?:thu vien|ban doc)\b',intent_q):
        contact=next((row for row in rows if row['category']=='support' and 'lien he' in normalize(row['question'])),None)
        return result('Mình chưa có hướng dẫn chi tiết đã xác nhận về thủ tục làm hoặc cấp lại thẻ thư viện. Bạn hãy liên hệ thư viện để được hướng dẫn chính xác.',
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
    if re.search(r'\b(phong hoc|phong doc nhom|dat phong|hoc nhom)\b',q) and re.search(r'\b(giu|dat|dang ky)\b',q) and not _rejects_room_booking(intent_q):
        room=[row for row in rows if row['category']=='support' and re.search(r'\b(dat phong|hoc nhom)\b',normalize(row['question']+' '+row['answer']))]
        if room:
            return result('\n\n'.join(row['answer'] for row in room),'needs_confirmation',[source(row) for row in room])
    if 'dang ky muon' in q and re.search(r'\b(gia han|keo dai han)\b',q):
        renewal=[row for row in rows if row['category']=='renewal']
        if renewal:
            return result('\n\n'.join(row['answer'] for row in renewal),'needs_confirmation',[source(row) for row in renewal])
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
    ranked = keyword_search(retrieval_question, rows)
    lexical_ranked=ranked
    # From here on only the guide's own ranking is left. A wording the phrasebook knows is surer than that.
    close = (nearest_question.nearest(state, original_question) if _depth < 2 and book_id is None and not raw_opac_id and not guidance and question == unquoted
             and question.count('?') < 2 and (not ranked or ranked[0][1] < 0.85) else [])
    meant = nearest_question.same_question(close)
    if meant and normalize(meant) != normalize(original_question):
        return answer_question(state, meant, history, on_stage=callback, user=user, _depth=_depth + 1)
    if (book_id is None and not raw_opac_id and not guidance and not procedure and not history and question == unquoted
            and (not ranked or ranked[0][1] < 0.5)):
        listing = _bare_topic_reply(state, original_question) or _as_book_search(state, original_question, user, _depth)
        if listing:
            return listing
    likely = None if history else nearest_question.clear_question(close)
    if likely and normalize(likely) != normalize(original_question):
        return nearest_question.understood(answer_question(state, likely, on_stage=callback, user=user, _depth=_depth + 1), likely, close)
    if nearest_question.outside(close):
        return library_redirect(question, out_of_scope=True)
    asks_fee = bool(re.search(
        r'\b((?<!chi )(?<!kinh )phi|'+PENALTY_WORD+r'|qua han|tre han|nop (?:chinh xac )?bao nhieu tien|'
        r'overdue (?:fine|fee|penalty|charge)s?|late (?:fine|fee|penalty|charge)s?|'
        r'library (?:fine|fee)s?|(?:fine|fee|penalty) in vnd|(?:fine|fee) per day)\b',
        q,
    ))
    asks_loan_term = bool(re.search(
        r'\b(thoi han|han tra|thoi gian muon|muon bao lau|bao nhieu ngay|giu sach.*may ngay|'
        r'muon (?:(?:sach|tai lieu|(?:cuon|quyen)(?: \S+){0,4}) )?(?:ve nha )?(?:toi da )?(?:duoc )?(?:may|bao nhieu) ngay|'
        r'muon (?:(?:sach|tai lieu) )?toi da (?:duoc )?(?:may|bao nhieu)|toi da (?:duoc )?(?:may|bao nhieu) (?:cuon|quyen|sach|tai lieu)|'
        r'borrowing (?:limit|quota|period|duration)|loan (?:limit|quota|period|duration|term)|'
        r'max(?:imum)? (?:number of )?books? (?:[a-z]+ ){0,3}(?:can )?borrow|'
        r'how (?:many books?|long) (?:can )?(?:[a-z]+ ){0,3}borrow)\b',
        q,
    ))
    english_policy_subject = (asks_fee or asks_loan_term) and bool(re.search(r'\b(?:uth|library|books?)\b', q))
    if history and not ranked and book_id is None and not raw_opac_id and not guidance and not procedure and question == unquoted:
        # "Logistics" after a list of marketing books is the next subject.
        listing = _bare_topic_reply(state, original_question)
        if listing:
            return listing
    if not ranked and not procedure and not english_policy_subject and not library_question(question,history):
        return library_redirect(question)
    if not ranked and not procedure and not english_policy_subject and (
        not library_subject(question) or HOURS_CAMPUS_DAY_FOLLOWUP.fullmatch(normalized_clock_query(question))
    ):
        return result('Bạn đang hỏi tiếp về dịch vụ thư viện nào, ở cơ sở và ngày nào? Mình cần thông tin cụ thể để đối chiếu nguồn, chưa thể xác nhận từ câu hỏi ngắn này.', 'clarify',suggestions=SUGGESTIONS)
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
    direct_guide = (not sensitive and not history and len(_guide_parts(question)) == 1
                    and _direct_guide(retrieval_question, lexical_ranked))
    if direct_guide:
        retrieval = {'ranked': lexical_ranked, 'method': 'keyword', 'degraded': False}
    elif (procedure or computer_service) and len(rows)==1:
        # A reviewed service category is stronger than shared words about books/accounts.
        retrieval={'ranked':[(rows[0],1)],'method':'keyword', 'degraded': False}
    else:
        if vectors is None:
            retrieval=retrieve_knowledge(retrieval_question,rows)
        else:
            retrieval=retrieve_knowledge(retrieval_question,rows,vectors,index_rows=index_rows)
    tracker = getattr(state, 'retrieval_metrics', None)
    if tracker is not None and hasattr(tracker, 'record_knowledge'):
        tracker.record_knowledge(retrieval.get('method', 'none'), degraded=bool(retrieval.get('degraded')))
    ranked=retrieval['ranked']
    semantic=retrieval['method'] in ('hybrid','semantic')
    if (
        ranked
        and not lexical_ranked
        and not semantic
        and ranked[0][0]['category'] == 'computers'
        and not re.search(r'\b(?:may tinh|internet|wifi|laptop|pc|may tram|truy cap mang|mang internet|mang wifi)\b', intent_q)
    ):
        ranked = [pair for pair in ranked if pair[0]['category'] != 'computers']
    extra_sources = None
    if not sensitive and (question.count('?') >= 2 or ';' in question):
        from .multi_source import joint_answer
        extra_sources = joint_answer(question, rows, ranked)
        if not ranked and extra_sources and len(extra_sources)>1:
            return result('\n\n'.join(row['answer'] for row in extra_sources),
                          sources=[source(row) for row in extra_sources])
    if not sensitive and not guidance and not procedure:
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
                guide_row=next((r for r in resource_rows if r['status'] in ('reviewed_public','verified')
                                and 'huong dan' in normalize(r['title']+' '+r['question'])
                                and r not in selected_resources),None)
                if guide_row and (not selected_resources or re.search(r'\b(huong dan|tai|tai khoan|cach xu ly|quyen truy cap)\b',intent_q)):
                    selected_resources.append(guide_row)
                if not selected_resources:
                    selected_resources=[resource_rows[0]]
                res_status='needs_confirmation' if any(r['status']=='needs_confirmation' for r in selected_resources) else 'answered'
                return result('\n\n'.join(r['answer'] for r in selected_resources),res_status,[source(r) for r in selected_resources])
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
        offered = [*nearest_question.choices(close), *(r['question'] for r,_ in ranked[:3])]
        return result('Có nhiều nội dung có thể liên quan. Bạn chọn câu hỏi gần nhất hoặc hỏi riêng từng ý nhé.', 'clarify', suggestions=list(dict.fromkeys(offered))[:4])
    if not sensitive and nearest_question.off_the_mark(state, original_question, (top['question'], *top['aliases']), close):
        # The best guide entry is about something else. Asking beats a sure answer to the wrong question.
        offered = nearest_question.choices(close)
        if not offered or bare_subject(original_question) and not library_subject(question):
            return library_redirect(question)
        return result(NOT_SURE_WHICH, 'clarify', suggestions=list(dict.fromkeys([*offered, 'Tôi muốn gặp thủ thư']))[:4])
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
                          'clarify', suggestions=[r['question'] for r,_ in ranked[:3]])
    unconfirmed = top['status']=='needs_confirmation'
    if top['category'] in ('hours','fees','policy') and top['status']!='verified':
        unconfirmed = True
    if semantic and sensitive and top['category'] not in ('hours','fees','policy','renewal','support'):
        return result('Chưa tìm được nguồn nghiệp vụ phù hợp để xác nhận. Hãy liên hệ thư viện hoặc hỏi cụ thể hơn.', 'needs_confirmation',suggestions=SUGGESTIONS)
    answer, selected, mode = _reader_guide(top), [top], 'faq'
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
        candidates = [r for r,_ in ranked[:3] if r['status']!='needs_confirmation' and r['category'] not in ('hours','fees','policy')]
        candidate_ids={row['id'] for row in candidates}
        evidence=[excerpt for excerpt in retrieval['evidence'] if excerpt['source_id'] in candidate_ids]
        if (top['category'] == 'orientation' and not multipart
                and re.search(r'\b(lop|tap huan|dao tao)\b', q)
                and not re.search(r'\b(photo|scan|sao chup)\b', q)):
            candidates = [top]
            evidence = [{'source_id': top['id'], 'text': _reader_guide(top)}]
        if candidates:
            emit_stage('generating', 'Đang tổng hợp câu trả lời có dẫn nguồn...')
        with llm_service.runtime_options(state.settings, num_predict=128):
            generated = generate_answer(question,candidates,history,evidence=evidence)
        if generated:
            answer, mode = generated['answer'], 'rag'
            selected = [r for r in candidates if r['id'] in generated['source_ids']]
            if not _grounded_answer(answer, selected, question):
                return result('Chưa đối chiếu được đầy đủ nội dung với nguồn đã duyệt. Bạn hãy xác nhận với thư viện.',
                              'needs_confirmation')
        elif (generate_answer is llm_service.generate_answer
              and llm_service.last_generation_outcome() == 'abstained'
              and not (lexical_ranked and lexical_ranked[0][1] >= 0.70)):
            return result(
                'Mình chưa tìm thấy thông tin trả lời trực tiếp câu hỏi này trong tài liệu thư viện hiện có. '
                'Bạn có thể chọn chủ đề gần nhất bên dưới hoặc nêu rõ hơn dịch vụ cần hỗ trợ.',
                'clarify',
                suggestions=[r['question'] for r,_ in ranked[:3]],
                mode='rag',
            )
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
    if guidance=='Hướng dẫn tra cứu OPAC' and not unconfirmed:
        examples='\n'.join(f'• Theo {field.lower()}, hãy thử “{example}”.' for field,example in CATALOG_SEARCH_EXAMPLES)
        chat_guide=('Tìm ngay trong chatbot\nNhập nhan đề, tên tác giả hoặc chủ đề vào ô chat rồi gửi.\n'
                    +examples+'\n\nMở nhan đề trong kết quả để xem biểu ghi gốc. Bạn có thể hỏi tiếp “Cuốn thứ nhất xuất bản năm nào?”. '
                    'Nếu chưa thấy tài liệu, thử rút ngắn nhan đề hoặc tìm theo tác giả.')
        opac_guide='Tra cứu trên OPAC\n'+answer
        sections=(opac_guide,chat_guide) if 'opac' in intent_q.split() and 'chatbot' not in intent_q.split() else (chat_guide,opac_guide)
        answer='\n\n'.join(sections)
        suggestions=[example for _,example in CATALOG_SEARCH_EXAMPLES]
    elif guidance=='Tìm tài liệu số và tải ebook thế nào?' and not unconfirmed:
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
    references = [source(r) for r in selected]
    if (mode == 'faq' and not unconfirmed and not suggestions and len(selected) == 1
            and references[0].get('review') and answer == selected[0]['answer']
            and len(answer) <= 8192):
        return deepcopy(_public_reply(answer, tuple(references[0].items())))
    if mode == 'rag':
        for citation, row in zip(references,selected,strict=True):
            excerpts = [p.strip() for p in answer.split('\n\n') if p.strip() and p.strip() in row['answer']]
            if excerpts:
                citation['excerpt'] = '\n'.join(excerpts)[:600]
    return result(answer, 'needs_confirmation' if unconfirmed else 'answered',references,suggestions=suggestions,mode=mode)
