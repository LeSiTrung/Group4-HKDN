"""Recommendations from published catalog metadata, never model-created books."""
import re
import unicodedata

from .catalog import (
    book_query,
    catalog_tokens,
    meaning_ids,
    normalize_catalog,
    search_books_with_status,
)
from .llm_service import extract_book_topic
from .named_title import holds_topic, periodicals_last
from .rag_service import normalize
from .topic_request import (
    closest_first,
    full_names,
    names_topic,
    nearest,
    only_a_verb,
    typed_query,
)

BEGINNER=r'nguoi moi(?: bat dau)?|moi(?: bat dau)? hoc|tu dau|nhap mon|co ban|can ban|dai cuong|nguyen ly|beginner|introduction|introductory|fundamentals'
ADVANCED=r'nang cao|chuyen sau|advanced'
# "Nguyên lý máy" is the name of a subject. In a question it does not ask for an easy book.
_NEW_READER=BEGINNER.replace('|nguyen ly','')
TEACHING=r'giao trinh|bai giang|tu hoc|textbook'
BORROWING_CHOICE=r'(?:thi )?nen muon (?:sach|tai lieu|(?:cuon|quyen)(?: sach)?) (?:nao|gi)(?: day| a)?'
_ADVISORY_GOAL=re.compile(r'\b(?:tu van|tim hieu|cai thien|tot hon|lam do an|khoa luan|luan van|ky nang|kien thuc)\b')


def is_recommendation_request(question):
    return bool(re.search(r'\b(?:goi y|de xuat|tu van|gioi thieu|tu hoc|de hoc|muon hoc|moi hoc|dang hoc|hoc.+nen doc|sach nao hoc|giup.+hieu|tim hieu|ky nang|kien thuc|cai thien|nen doc|'+BORROWING_CHOICE+'|'+_NEW_READER+'|'+ADVANCED+r')\b',normalize(question)))


_AMBIGUOUS_FOLDED_FILLERS = frozenset({
    'hay', 'cac', 'vai', 'de', 'nganh', 'can', 'gi', 'nen', 'hon', 'tot',
    'dang', 'them', 'duoc', 'khong', 'bat', 'dau', 'the', 'nhe', 'em', 'it',
})
_ACCENTED_FILLERS = frozenset({
    'hay', 'hãy', 'các', 'vài', 'để', 'dễ', 'ngành', 'cần', 'gì', 'nên',
    'hơn', 'tốt', 'đang', 'thêm', 'được', 'không', 'bắt', 'đầu', 'thế', 'nhé', 'em', 'it',
})
_UNICODE_WORD_RE = re.compile(r'\b[^\W\d_]+\b')


def recommendation_topic(question):
    nfc = unicodedata.normalize('NFC', question or '')
    preserved = {}
    source_text = nfc
    if any(ord(c) > 127 and c.isalpha() for c in nfc):
        lowered = nfc.lower()
        counter = 0

        def _protect(match):
            nonlocal counter
            word = match[0]
            low = word.lower()
            folded = normalize_catalog(low)
            if folded in _AMBIGUOUS_FOLDED_FILLERS and low != folded and low not in _ACCENTED_FILLERS:
                while f'xrk{counter}x' in lowered:
                    counter += 1
                tag = f'xrk{counter}x'
                counter += 1
                preserved[tag] = folded
                return tag
            return word

        source_text = _UNICODE_WORD_RE.sub(_protect, nfc)
    q=normalize_catalog(source_text)
    level='beginner' if re.search(r'\b(?:'+_NEW_READER+r')\b',q) else 'advanced' if re.search(r'\b(?:'+ADVANCED+r')\b',q) else None
    q=re.sub(r'\b'+BORROWING_CHOICE+r'$','',q).strip()
    q=re.sub(r'\b(?:(?:danh )?cho |tu )?(?:hoc )?(?:'+_NEW_READER+'|'+ADVANCED+r')\b',' ',q)
    q=re.sub(r'\b(?:(?:de|muon|can|nen|dang|toi|minh|em) hoc(?: mon)?|sach nao hoc|tu hoc)\b',' ',q)
    q=re.sub(
        r'^(?:(?:toi|minh|em) la )?(?:tan )?sinh vien(?: nam (?:nhat|hai|ba|tu|1|2|3|4|cuoi))? '
        r'(?=(?:(?:muon|can) )?(?:tim|kiem|tra cuu|goi y|de xuat|tu van|doc|hoc)\b)',
        '',
        q,
    ).strip()
    q=re.sub(r'^(?:(?:toi|minh|em) )?(?:muon|can) (?=(?:tim|kiem|tra cuu|goi y|de xuat|tu van)\b)','',q).strip()
    q=book_query(q)
    q=re.sub(r'^hoc\b(?! may\b| sau\b)',' ',q)
    q=re.sub(r'\b(?:tot hon|de lam do an|cho de hieu|nen doc|nen hoc|bat dau|mot so|tim hieu|kien thuc|giup (?=cai thien|nang cao|ren luyen|phat trien)|cai thien|truoc (?:dam dong|nhieu nguoi|cong chung))\b',' ',q)
    # "Kỹ năng mềm" without its first words is only "mềm", as in "phần mềm".
    q=re.sub(r'\bky nang\b(?! +(?:mem|song|ban|day|noi|viet|doc|nghe)\b)',' ',q)
    q=re.sub(r'^(?:cuon |quyen )?(?:nao |gi )?(?:phu hop|thich hop)\b(?: (?:voi|cho))?',' ',q)
    q=re.sub(r'\b(?:hay|cac|vai|de|nganh|can|gi|nen|hon|tot|dang|them|duoc|khong|bat|dau|the|nhe|em)\b',' ',q)
    q=re.sub(r'\b(?:it|cntt)\b','công nghệ thông tin',q)
    for tag, folded in preserved.items():
        q=re.sub(r'\b'+tag+r'\b',folded,q)
    return ' '.join(q.split()),level


def _year_recency_key(year_str):
    raw=(year_str or '').strip()
    if raw.isdigit() and len(raw)==4:
        return (0, -int(raw))
    return (1, 0)


def _book_level_text(book):
    marc=book.get('marc') or {}
    return normalize(' '.join(filter(None,(
        book.get('title',''),
        book.get('description',''),
        marc.get('subjects',''),
        marc.get('summary',''),
    ))))


def recommend_books(state,question):
    query,level=recommendation_topic(question)
    if not query:
        return {'books':[], 'query':'', 'level':level, 'level_unconfirmed':False, 'used_model':False, 'semantic_status':None}
    # The meaning search was trained on accented text, so it gets the words as typed.
    asked=typed_query(question,query) or query
    books,semantic_status=search_books_with_status(state,next(iter(full_names(asked)),asked))
    planned=None
    # Invoke LLM topic extraction only when deterministic search finds no hits or advisory phrasing needs refinement.
    if not state.settings.testing and (not books or _ADVISORY_GOAL.search(normalize(question))):
        expanded=re.sub(r'\b(?:it|cntt)\b','công nghệ thông tin',question,flags=re.IGNORECASE)
        extracted=extract_book_topic(expanded)
        extracted=recommendation_topic(extracted)[0] if extracted else None
        if extracted:
            if extracted==query and books:
                planned=extracted
            else:
                alt_books,alt_status=search_books_with_status(state,extracted)
                if alt_books:
                    planned=extracted
                    books,semantic_status=alt_books,alt_status
    query=planned or query
    # "Cơ bản" in an unrelated title must not outrank the books on the subject.
    # The query has lost its accents, and "kế toán" is not "thống kê toán".
    asked=(typed_query(question,query) if not planned else '') or query
    books,named=closest_first(asked,books)[:300],True
    if not names_topic(asked,books[:5]):
        books,named=nearest(asked,books,meaning_ids()),False
    introductory = [book for book in books if re.search(r'\b(?:'+BEGINNER+r')\b', normalize(book['title']))
                    and names_topic(asked, [{'title': book['title']}])] if level == 'beginner' else []
    books=[book for book in books if holds_topic(asked,{'title':book['title'],'subjects':book.get('subjects') or (book.get('marc') or {}).get('subjects')})] or [book for book in books if holds_topic(asked,book)] or books
    if introductory:
        books = introductory
    elif level:
        # Some records carry a dozen tags. "Fundamentals of Wireless Communication" is tagged "Lập trình Web" and is no first book on it.
        books=[book for book in books if holds_topic(asked,{'title':book['title']})] or books
    preferred=[]
    for book in books:
        text=_book_level_text(book)
        positive=bool(re.search(r'\b(?:'+(BEGINNER if level=='beginner' else ADVANCED)+r')\b',text)) if level else False
        opposite=bool(re.search(r'\b(?:'+(ADVANCED if level=='beginner' else BEGINNER)+r')\b',text)) if level else False
        if positive and not opposite:
            preferred.append(book['id'])
    if preferred:
        books=[b for b in books if b['id'] in preferred]
    elif level:
        # Unlabelled books remain related suggestions, not verified level matches.
        opposite=ADVANCED if level=='beginner' else BEGINNER
        books=[b for b in books if not re.search(r'\b(?:'+opposite+r')\b',_book_level_text(b))]
    words=catalog_tokens(query)
    original_rank={book['id']:idx for idx,book in enumerate(books)}

    def rank_key(book):
        marc=book.get('marc') or {}
        title_hits=len(words&catalog_tokens(book['title']))
        marc_text=' '.join(filter(None,(book.get('subjects',''),marc.get('subjects',''),marc.get('summary',''))))
        marc_hits=min(3,len(words&catalog_tokens(marc_text)))
        has_summary=bool((marc.get('summary') or '').strip())
        # "Dùng cho ngành Logistics" after the colon names the readers, not the subject.
        main_title=re.split(r'\s:|:\s',book['title'])[0]
        named=0 if only_a_verb(asked,book['title']) else 2 if holds_topic(asked,{'title':main_title}) else 1 if holds_topic(asked,{'title':book['title']}) else 0
        # "Giáo trình Logistics" is on logistics, "Giáo trình tài chính … dịch vụ logistics" only touches it.
        opens=re.sub(r'^(?:(?:'+TEACHING+r'|nhap mon|co so|ly thuyet)\s+)+','',normalize(main_title)).startswith(normalize(asked))
        levelled=bool(level and re.search(r'\b(?:'+(BEGINNER if level=='beginner' else ADVANCED)+r')\b',normalize(book['title'])))
        return (
            -named,
            -levelled,
            -opens,
            -bool(re.search(r'\b(?:'+TEACHING+r')\b',normalize(book['title']))),
            -title_hits,
            -marc_hits,
            -int(has_summary),
            _year_recency_key(book.get('year','')),
            original_rank.get(book['id'],0),
            book['id'],
        )

    books=periodicals_last(question,sorted(books,key=rank_key))
    selected=[]
    seen=set()
    requested=re.search(r'\b0*([1-9][0-9]*) (?:cuon|quyen|sach|tai lieu)\b',normalize(question))
    # Two significant digits suffice for the five-book cap, even for huge inputs.
    limit=min(int(requested[1][:2]),5) if requested else 5
    for book in books:
        key=(normalize_catalog(book['title']),normalize(book['author']))
        if key in seen:
            continue
        seen.add(key)
        title=book['title']
        marc=book.get('marc') or {}
        reasons=[]
        all_subjects=';'.join(filter(None,(book.get('subjects',''),marc.get('subjects',''))))
        if not words&catalog_tokens(title) and all_subjects:
            matched_subjects=[]
            seen_subj=set()
            for subject in all_subjects.split(';'):
                cleaned=subject.strip()
                norm_subj=normalize_catalog(cleaned)
                if cleaned and norm_subj not in seen_subj and words&catalog_tokens(cleaned):
                    seen_subj.add(norm_subj)
                    matched_subjects.append(cleaned)
            if matched_subjects:
                reasons.append('Biểu ghi có từ khóa: '+', '.join(matched_subjects[:2])+'.')
        if marc.get('summary') and words&catalog_tokens(marc['summary']):
            reasons.append('Tóm tắt biên mục đề cập nội dung liên quan đến chủ đề.')
        if re.search(r'\b(?:'+TEACHING+r')\b',normalize(title)):
            reasons.append('Nhan đề cho biết đây là tài liệu học tập.')
        if level and book['id'] in preferred:
            reasons.append('Nhan đề hoặc mô tả có dấu hiệu '+('nhập môn, cơ bản.' if level=='beginner' else 'nâng cao, chuyên sâu.'))
        selected.append({**book,'recommendation_reason':' '.join(reasons) or 'Có từ khóa liên quan đến chủ đề trong biểu ghi.'})
        if len(selected)==limit:
            break
    return {'books':selected, 'query':query, 'level':level, 'level_unconfirmed':bool(level and not preferred),
            'used_model':bool(planned),'semantic_status':semantic_status,'named':named,'asked':asked}
