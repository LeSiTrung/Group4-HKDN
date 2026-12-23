"""Curated metadata snapshots, distinct from live library circulation state."""
import json
import logging
import math
import os
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from difflib import SequenceMatcher
from functools import lru_cache, partial
from itertools import combinations, pairwise
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .catalog_tables import Table
from .knowledge import KnowledgeInput, today
from .rag_service import (
    STOP,
    IndexBusy,
    VectorDocuments,
    VectorIndex,
    normalize,
    strip_marks,
)

logger = logging.getLogger(__name__)

_DOCUMENT_TYPES=r'(?:sach|tai lieu|(?:cuon|quyen)(?: (?:sach|tai lieu))?|luan van|luan an|khoa luan|do an|giao trinh|bai giang)'
_BOOK_PREFIX=r'(?:(?:tim kiem|tim|tra cuu) '+_DOCUMENT_TYPES+r'|sach)'
_FIND_DOCUMENT=r'(?:tim kiem|tim|tra cuu|kiem|goi y|de xuat|tu van|gioi thieu)(?: (?:cho|giup|toi|minh|ban|nhung|cac|vai|mot|so|em|e|0*[1-9][0-9]*))* '+_DOCUMENT_TYPES
_SEARCH_LEAD=r'(?:(?:hay|vui long|lam on) )?(?:(?:toi|minh|em|e|ban) )?'
_OPAC_METADATA_LINE = re.compile(r'(?im)^\s*(?:Thông tin xuất bản|Dạng tài liệu|Chỉ số Phân loại thập phân Dewey|DDC)\s*:.*$')
_SNAPSHOT_DISCLAIMER = re.compile(
    r'(?i)(?:^|\s+)(?:Metadata được đọc trực tiếp từ bản ghi|Đây là bản chụp thông tin thư mục)[^.\n]*(?:\.|$)'
)
_LEADING_SUMMARY_PREFIX = re.compile(
    r'^(?:tóm tắt(?:\s+nội dung)?|nội dung(?:\s+tóm tắt)?)\s*[:\-–]\s*',
    re.IGNORECASE,
)
_MISSING_SENTENCE_SPACE = re.compile(r'(?<=[a-zà-ỹ])\.(?=[A-ZÀ-ỸĐ])')
_ANCHOR_TECH_TERMS = frozenset({
    'python', 'java', 'javascript', 'typescript', 'kotlin', 'golang', 'php', 'ruby', 'swift',
    'sql', 'mysql', 'postgresql', 'mongodb', 'html', 'css', 'react', 'angular', 'vue', 'nodejs',
    'matlab', 'autocad', 'solidworks', 'revit', 'spss', 'stata', 'excel', 'arduino', 'plc', 'linux',
})
_QUOTED_TEXT=r'"[^"]*"|“[^”]*”|(?<!\w)\'[^\']+\'(?!\w)|(?<!\w)‘[^’]+’(?!\w)|«[^»]*»'
_QUOTE_PAIRS={'\"':'\"','“':'”','«':'»',"'":"'",'‘':'’'}
_MULTI_QUOTE_SPLIT=re.compile(r'["”»\'’]\s*(?:,|và|va|với|voi|cùng|cung|hay|hoặc|hoac)\s*["“«\'‘]',re.IGNORECASE)
_SPACED_SEARCH_TERM=re.compile(_QUOTED_TEXT+r'|(?P<term>(?<![\w+#])(?:p\s+y\s+t\s+h\s+o\s+n|'
    r'o\s+p\s+a\s+c|h\s+t\s+m\s+l|c\s+s\s+s|j\s+a\s+v\s+a|c\s*\+\s*\+|c\s+#)(?![\w+#]))',re.IGNORECASE)
_QUESTION_CLAUSE=re.compile(_QUOTED_TEXT+r'|(?P<end>[.!?;](?=\s|$)|\n)')
_TOPIC_REFINEMENT=r'^(?:(?:toi|minh|em) )?(?:muon )?tap trung (?:vao|ve) (.+)$'
_SEARCH_NOISE={'tim','sach','tai','lieu','theo','quyen','cuon','tac','gia','chu','de','nguoi'}
CONTENT_NOISE=frozenset(STOP|_SEARCH_NOISE)
_ENGLISH_STOP=frozenset({'a','an','the','to','of','for','in','on','with','and'})
_ENGLISH_PREPOSITIONS=frozenset({'the','of','for','with','and'})
_RESOURCE_NAMES=r'proquest|stinet|doab|doaj|co so du lieu'
# Accent folding merges "phạt" with "phát"; these library phrases are not penalties.
PENALTY_WORD = r'phat(?! (?:hanh(?! (?:vi|chinh|khach)\b)|trien|giao|hoc|phap|dien|am|minh|bieu|sinh|song|xa|quang)\b)'
_BARE_TITLE_START = re.compile(r'^(?:giao trinh|bai giang|luan van|luan an|khoa luan|do an|sach|tai lieu) \S+')
_NON_BOOK_SERVICE = re.compile(
    r'\b(?:xuat ban|phat hanh|muon|tra|gia han|(?<!chi )(?<!kinh )phi|' + PENALTY_WORD + r'|qua han|tre han|han tra|thoi han|'
    r'gio|mo cua|dong cua|opac|thu vien so|dspace|proquest|stinet|doab|doaj|co so du lieu|the (?:sinh vien|ban doc|thu vien)|'
    r'phong doc|may tinh|internet|dong phuc|lien thu vien|mltv|tap huan|huong dan|cach|lam sao|lam the nao|(?:nhu )?the nao|'
    r'ra sao|o dau|vao dau|la gi|dang lai|chia se|ban quyen|giay phep|co (?:duoc|can|phai|nen))\b'
)

# Curated bilingual UTH academic synonym/acronym expansions for topical searches only.
_BILINGUAL_SYNONYMS = (
    ('tri tue nhan tao', ('artificial intelligence',)),
    ('artificial intelligence', ('tri tue nhan tao',)),
    ('hoc may', ('machine learning',)),
    ('machine learning', ('hoc may',)),
    ('hoc sau', ('deep learning',)),
    ('deep learning', ('hoc sau',)),
    ('co so du lieu', ('database', 'databases')),
    ('database', ('co so du lieu',)),
    ('databases', ('co so du lieu',)),
    ('chuoi cung ung', ('supply chain', 'logistics')),
    ('supply chain', ('chuoi cung ung', 'logistics')),
    ('logistics', ('chuoi cung ung',)),
    ('cong nghe thong tin', ('cntt', 'information technology')),
    ('cntt', ('cong nghe thong tin', 'information technology')),
    ('information technology', ('cong nghe thong tin', 'cntt')),
    ('ky thuat phan mem', ('software engineering',)),
    ('software engineering', ('ky thuat phan mem',)),
    ('hang hai', ('maritime',)),
    ('maritime', ('hang hai',)),
    ('cau duong', ('bridge', 'highway')),
    ('highway', ('cau duong',)),
    ('o to', ('automotive', 'automobile')),
    ('automotive', ('o to',)),
    ('cau truc du lieu', ('data structures', 'data structure')),
    ('data structures', ('cau truc du lieu',)),
    ('data structure', ('cau truc du lieu',)),
    ('mang may tinh', ('computer network', 'computer networks')),
    ('computer network', ('mang may tinh',)),
    ('computer networks', ('mang may tinh',)),
    ('an toan thong tin', ('cybersecurity', 'information security', 'network security')),
    ('cybersecurity', ('an toan thong tin', 'an ninh mang')),
    ('information security', ('an toan thong tin',)),
    # Everyday words, and what the records call the same thing.
    ('ket xe', ('un tac giao thong',)),
    ('tac duong', ('un tac giao thong',)),
    ('ban hang qua mang', ('thuong mai dien tu',)),
    ('ban hang online', ('thuong mai dien tu',)),
    ('kinh doanh online', ('thuong mai dien tu',)),
    ('tinh luong', ('tien luong',)),
    ('luong nhan vien', ('tien luong',)),
    ('thuyet trinh truoc dam dong', ('ky nang thuyet trinh',)),
    ('noi truoc dam dong', ('ky nang thuyet trinh',)),
    ('noi truoc cong chung', ('ky nang thuyet trinh',)),
    ('tra luong', ('tien luong',)),
    ('tu vung tieng anh', ('tieng anh',)),
    ('tu vung chuyen nganh', ('tieng anh chuyen nganh',)),
    ('viet cv', ('tuyen dung',)),
    ('bitcoin', ('tien dien tu', 'blockchain')),
    ('crypto', ('tien dien tu', 'blockchain')),
    ('xin viec', ('tuyen dung',)),
)

# The same phrases with their accents. "Tien luong" alone could also be "tiên lượng".
SPELLED_SYNONYMS = {
    'tri tue nhan tao': 'trí tuệ nhân tạo', 'hoc may': 'học máy', 'hoc sau': 'học sâu', 'co so du lieu': 'cơ sở dữ liệu',
    'chuoi cung ung': 'chuỗi cung ứng', 'cong nghe thong tin': 'công nghệ thông tin', 'ky thuat phan mem': 'kỹ thuật phần mềm',
    'hang hai': 'hàng hải', 'cau duong': 'cầu đường', 'o to': 'ô tô', 'cau truc du lieu': 'cấu trúc dữ liệu',
    'mang may tinh': 'mạng máy tính', 'an toan thong tin': 'an toàn thông tin', 'an ninh mang': 'an ninh mạng',
    'un tac giao thong': 'ùn tắc giao thông', 'thuong mai dien tu': 'thương mại điện tử', 'tien luong': 'tiền lương',
    'ky nang thuyet trinh': 'kỹ năng thuyết trình', 'tieng anh': 'tiếng Anh', 'tieng anh chuyen nganh': 'tiếng Anh chuyên ngành',
    'tuyen dung': 'tuyển dụng', 'tien dien tu': 'tiền điện tử',
}

_FTS_BM25_WEIGHTS = '5.0, 3.0, 2.5, 1.0, 2.5, 1.5, 4.0, 1.0'
_GENERIC_SUBJECT_TAGS = {
    'tieng viet', 'tieng anh', 'khoa luan', 'khoa luan tot nghiep', 'luan van',
    'luan van thac sy', 'luan van thac si', 'luan van tot nghiep', 'luan an',
    'do an', 'do an tot nghiep', 'giao trinh', 'bai giang', 'sach truyen thong',
    'tai lieu so', 'ebook',
}


# Source records mix in letters that only look Vietnamese: Icelandic Ð for Đ, Cyrillic а, е, о.
_LOOKALIKE_LETTERS = str.maketrans('ÐðƢƣ', 'ĐđƯư')
_CYRILLIC_LETTERS = str.maketrans('АВЕІКМНОРСТУХЅЈаеіорсухһѕј', 'ABEIKMHOPCTYXSJaeiopcyxhsj')


def clean_letters(text):
    """Replace look-alike letters and the loose "C ++", so a record is found by the words a reader types."""
    if not text:
        return text
    text = re.sub(r'\bC (?=\+\+|#)', 'C', text)
    if text.isascii():
        return text
    text = text.translate(_LOOKALIKE_LETTERS)
    cyrillic = [letter for letter in text if '\u0400' <= letter <= '\u04ff']
    # A real Russian title holds letters with no Latin twin and stays as it is.
    if cyrillic and re.search('[A-Za-z]', text) and all(ord(letter) in _CYRILLIC_LETTERS for letter in cyrillic):
        text = text.translate(_CYRILLIC_LETTERS)
    return text


class BookInput(BaseModel):
    title:str=Field(min_length=1,max_length=500)
    author:str=Field(default='',max_length=300)
    year:str=Field(default='',pattern=r'^(?:\d{4})?$')
    kind:Literal['books','digital']='books'
    subjects:str=Field(default='',max_length=1000)
    description:str=Field(default='',max_length=8000)
    source_url:str=Field(max_length=1000)
    checked_at:date
    published:bool=False

    @field_validator('title','author','subjects')
    @classmethod
    def letters_value(cls,value):
        return clean_letters(value)

    @field_validator('title')
    @classmethod
    def title_value(cls,value):
        if not value.strip():
            raise ValueError('Nhan đề không được trống.')
        return value.strip()

    @field_validator('source_url')
    @classmethod
    def source_value(cls,value):
        return KnowledgeInput.safe_url(value)

    @field_validator('checked_at')
    @classmethod
    def date_value(cls,value):
        if value>today():
            raise ValueError('Ngày rà soát không được ở tương lai.')
        return value


def clean_summary_text(text):
    raw = str(text or '').strip()
    if not raw:
        return ''
    cleaned_lines = []
    for line in raw.splitlines():
        part = _SNAPSHOT_DISCLAIMER.sub('', line).strip()
        if part:
            cleaned_lines.append(part)
    cleaned = '\n'.join(cleaned_lines).strip()
    if not cleaned:
        return ''
    stripped = _LEADING_SUMMARY_PREFIX.sub('', cleaned, count=1).strip()
    if stripped:
        cleaned = stripped
    cleaned = _MISSING_SENTENCE_SPACE.sub('. ', cleaned)
    return re.sub(r'[ \t]{2,}', ' ', cleaned).strip()


def description_content(book):
    lines = [line.strip() for line in (book.get('description') or '').splitlines() if line.strip()]
    content = [line for line in lines if not _OPAC_METADATA_LINE.fullmatch(line)]
    return clean_summary_text('\n'.join(content))


def clean_subjects(book, *, limit=5):
    raw = (book.get('subjects') or '').strip() or (book.get('marc', {}).get('subjects') or '').strip()
    if not raw:
        return []
    seen = set()
    topics = []
    for part in re.split(r'[;\n]+', raw):
        label = part.strip(' ,.;')
        if not label:
            continue
        norm = normalize_catalog(label)
        if not norm or norm in seen or norm in _GENERIC_SUBJECT_TAGS or norm in ('book', 'article', 'thesis', 'other', 'sach iec'):
            continue
        if re.match(r'^(?:tv|ta)\s+', norm):
            continue
        seen.add(norm)
        topics.append(label)
        if len(topics) >= limit:
            break
    return topics


def _required_terms(words):
    return {word for word in words if word == 'c' or '+' in word or '#' in word or word in _ANCHOR_TECH_TERMS}


def item(row):
    row=dict(row)
    marc={key:row.pop('marc_'+key,None) for key in ('subjects','summary','audience','checked_at')}
    if marc['checked_at']:
        row['marc']=marc
    row['url']=row['source_url']
    row['published']=bool(row['published'])
    row['has_summary']=bool(clean_summary_text(marc.get('summary')) or description_content(row))
    return row


def _copy_book(row):
    copied = dict(row)
    if 'marc' in copied and isinstance(copied['marc'], dict):
        copied['marc'] = dict(copied['marc'])
    return copied


def save_book(db,body,row_id=None):
    values=body.model_dump(mode='json')
    if row_id is None:
        row_id=db.execute(f"INSERT INTO books({','.join(values)}) VALUES ({','.join('?' for _ in values)}) RETURNING id",tuple(values.values())).fetchone()[0]
    else:
        db.execute(f"UPDATE books SET {','.join(k+'=?' for k in values)} WHERE id=?",(*values.values(),row_id))
    row=db.execute('SELECT * FROM books WHERE id=?',(row_id,)).fetchone()
    if row is None:
        raise LookupError(f'Book {row_id} not found')
    return item(row)


def seed_books(db_factory,path):
    with db_factory() as db:
        if db.execute("SELECT 1 FROM meta WHERE key='books_seeded'").fetchone():
            return
        for value in json.loads(path.read_text(encoding='utf-8')):
            body=BookInput(**value)
            if not db.execute('SELECT 1 FROM books WHERE source_url=?',(body.source_url,)).fetchone():
                save_book(db,body)
        db.execute("INSERT INTO meta VALUES ('books_seeded','1')")


@lru_cache(maxsize=32768)
def _similar_words(word,token):
    # Published metadata repeats token pairs; cache similarity, never rows or rankings.
    if len(token)<4 or 2*min(len(word),len(token))/(len(word)+len(token))<0.83:
        return False
    matcher=SequenceMatcher(None,word,token)
    if matcher.quick_ratio()<0.83:
        return False
    if matcher.ratio()>=0.83:
        return True
    if len(word)!=len(token):
        return False
    # A single adjacent swap has a low ratio for short terms such as HTML.
    differences=[i for i,(left,right) in enumerate(zip(word,token)) if left!=right]
    return (len(differences)==2 and differences[1]==differences[0]+1
            and word[differences[0]:differences[1]+1]==token[differences[0]:differences[1]+1][::-1])


_NON_CATALOG_CHARACTER = re.compile(r'[^a-z0-9+# ]')
_LOOSE_SIGN = re.compile(r'\bc (\+ ?\+|#)(?! ?[+#])')


def normalize_catalog(text):
    # C, C++ and C# are distinct catalog terms.
    lowered = text.lower()
    if not lowered.isascii():
        lowered = strip_marks(unicodedata.normalize('NFD', lowered.replace('đ', 'd').replace('ð', 'd')))
    plain = ' '.join(_NON_CATALOG_CHARACTER.sub(' ', lowered).split())
    # Some records write "Visual C ++".
    return _LOOSE_SIGN.sub(r'c\1', plain) if ' +' in plain or ' #' in plain else plain


@lru_cache(maxsize=65536)
def _normalized_metadata_cached(text):
    # Content keys reuse Unicode work while edits and withdrawals stay visible.
    return normalize_catalog(text)


def _normalized_metadata(text):
    if not text:
        return ''
    if len(text) <= 512:
        return _normalized_metadata_cached(text)
    return normalize_catalog(text)


_normalized_metadata.cache_clear = _normalized_metadata_cached.cache_clear
_normalized_metadata.cache_info = _normalized_metadata_cached.cache_info


def catalog_tokens(text):
    return set(_normalized_metadata(text).split())-STOP


def repair_search_spacing(text):
    return _SPACED_SEARCH_TERM.sub(lambda match: re.sub(r'\s+','',match['term']) if match['term'] else match[0],text)


def _programming_languages(query):
    words=catalog_tokens(query)-_SEARCH_NOISE
    languages=words&{'c','c++','c#'}
    learning={'hoc','lap','trinh','ngon','ngu','co','can','ban','nguoi','moi','bat','dau','nang','cao','programming','language'}
    explicit=re.search(r'\b(lap trinh|ngon ngu|programming|coding|code|thuat toan|data structures)\b',normalize_catalog(query))
    return languages if languages and (words-languages<=learning or explicit) else set()


def _matches_programming_topic(row,languages):
    if not languages:
        return True
    row=dict(row)
    marc=row.get('marc',{})
    # Author initials, publication codes and MARC $c labels are not subject evidence.
    text=' '.join(filter(None,(row['title'],row['subjects'],row.get('marc_subjects'),row.get('marc_summary'),
                               marc.get('subjects'),marc.get('summary'))))
    text=normalize_catalog(re.sub(r'\$[a-z0-9]',' ',text,flags=re.IGNORECASE))
    if not languages<=set(text.split()):
        return False
    programming=re.search(r'\b(lap trinh|programming|coding|cau truc du lieu|data structures|thuat toan|algorithms|ngon ngu c)\b',text)
    if 'c' in languages:
        return bool(programming)
    return bool(programming or re.search(r'\b(cong nghe thong tin|tin hoc|computer science|information technology|software|phan mem|windows forms?|asp net|visual studio)\b',text))


def _fts_quote(token):
    cleaned = token.replace('"', '').strip()
    return f'"{cleaned}"' if cleaned else ''


def _fts_group(terms):
    quoted = [_fts_quote(term) for term in sorted(terms) if term]
    quoted = [q for q in quoted if q]
    if not quoted:
        return ''
    return quoted[0] if len(quoted) == 1 else '(' + ' OR '.join(quoted) + ')'


_REQUEST_CATALOG_REVISION: ContextVar[tuple[object, int] | None] = ContextVar(
    'uth_catalog_revision', default=None
)
_FTS_COLUMN_WEIGHT = {
    'title': 'A',
    'author': 'B',
    'subjects': 'C',
    'marc_subjects': 'C',
    'marc_summary': 'D',
    'description': 'D',
    'year': 'D',
}
_FTS_COL_PREFIX = re.compile(r'^(?:\{([^}]+)\}|([a-z_]+))\s*:\s*(.*)$', re.DOTALL)
_ISBN_HYPHENATED = re.compile(r'(?:^|[^0-9])(97[89](?:[0-9]|[- ]+[0-9]){10})(?![0-9])')
_ISBN_PREFIXED_10 = re.compile(
    r'\bisbn(?:[- ]?(?:10|13))?[:\s-]*([0-9](?:[0-9]|[- ]+[0-9]){8}[- ]*[0-9x])(?![0-9a-z])'
)
_ISBN_10_OR_13 = re.compile(r'^[0-9]{9}[0-9x]$|^97[89][0-9]{10}$')


@contextmanager
def catalog_revision_snapshot(db_factory, revision):
    """Use a fresh revision already obtained by this request; never keep it between requests."""
    token = _REQUEST_CATALOG_REVISION.set((db_factory, revision))
    try:
        yield
    finally:
        _REQUEST_CATALOG_REVISION.reset(token)


def _get_catalog_revision(db_factory):
    pinned = _REQUEST_CATALOG_REVISION.get()
    if pinned is not None and pinned[0] is db_factory:
        return pinned[1]
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'query_one'):
        rev = store.query_one('SELECT value FROM catalog_revision WHERE id=1')[0]
    else:
        with db_factory() as db:
            rev = db.execute('SELECT value FROM catalog_revision WHERE id=1').fetchone()[0]
    return rev


def _extract_query_isbns(text):
    lowered = text.lower()
    found = []
    for match in _ISBN_HYPHENATED.finditer(lowered):
        digits = re.sub(r'[^0-9]', '', match.group(1))
        if len(digits) == 13 and digits not in found:
            found.append(digits)
    for match in _ISBN_PREFIXED_10.finditer(lowered):
        digits = re.sub(r'[^0-9x]', '', match.group(1))
        if len(digits) == 10 and _ISBN_10_OR_13.fullmatch(digits) and digits not in found:
            found.append(digits)
    for token in re.findall(r'[0-9][0-9-]{8,16}[0-9x]', lowered):
        digits = token.replace('-', '')
        if _ISBN_10_OR_13.fullmatch(digits) and digits not in found:
            found.append(digits)
    compact = re.sub(r'[^0-9x]+', '', lowered)
    if re.fullmatch(r'(?:97[89][0-9]{10}|[0-9]{9}[0-9x])', compact) and compact not in found:
        found.append(compact)
    return found


def _fts_expr_to_postgres(match_expr):
    """Translate catalog FTS5 expressions into selective weighted PostgreSQL tsquery."""
    body = match_expr.strip()
    weights = None
    col_match = _FTS_COL_PREFIX.match(body)
    if col_match:
        raw_cols = (col_match.group(1) or col_match.group(2) or '').split()
        letters = ''.join(sorted({_FTS_COLUMN_WEIGHT[c] for c in raw_cols if c in _FTS_COLUMN_WEIGHT}))
        if letters and len(letters) < 4:
            weights = letters
        body = col_match.group(3).strip()

    suffix = f':{weights}' if weights else ''
    terms = []
    special = []
    quoted_parts = []
    token_re = re.compile(r'"([^"]*)"|\(|\)|\+|AND|OR')
    out = []
    has_or = False
    for match in token_re.finditer(body):
        quoted = match.group(1)
        if quoted is not None:
            quoted_parts.append(quoted)
            norm = normalize_catalog(quoted)
            for part in norm.split():
                terms.append(part)
                if ('+' in part or '#' in part) and part not in special:
                    special.append(part)
            lex = re.findall(r'[a-z0-9]+', norm)
            if not lex:
                continue
            if len(lex) == 1:
                out.append(f'{lex[0]}{suffix}')
            else:
                out.append('(' + ' <-> '.join(f'{w}{suffix}' for w in lex) + ')')
        else:
            sym = match.group(0)
            if sym == '(':
                out.append('(')
            elif sym == ')':
                out.append(')')
            elif sym == '+':
                out.append('<->')
            elif sym == 'AND':
                out.append('&')
            elif sym == 'OR':
                has_or = True
                out.append('|')

    # Collapse empty parens or dangling operators if a quoted term had only punctuation.
    cleaned = []
    ops = {'&', '|', '<->'}
    for tok in out:
        if tok in ops:
            if not cleaned or cleaned[-1] in ops or cleaned[-1] == '(':
                continue
        elif tok == ')':
            while cleaned and cleaned[-1] in ops:
                cleaned.pop()
            if not cleaned:
                continue
            if cleaned[-1] == '(':
                cleaned.pop()
                continue
        elif tok == '(':
            if cleaned and (cleaned[-1] not in ops and cleaned[-1] != '('):
                cleaned.append('&')
        else:
            if cleaned and (cleaned[-1] not in ops and cleaned[-1] != '('):
                cleaned.append('&')
        cleaned.append(tok)
    while cleaned and cleaned[-1] in ops:
        cleaned.pop()
    tsquery = ' '.join(cleaned)
    # Require special programming tokens (C++, C#) in SQL only when the query is conjunctive.
    isbns = _extract_query_isbns(' '.join(quoted_parts))
    return tsquery, weights, set(terms), ([] if has_or else special), isbns


def _postgres_candidates(db, terms, kind, limit=None, *, tsquery=None, weights=None, special=(), isbns=()):
    # Only alphanumeric lexemes enter tsquery. Python still verifies C++/C#,
    # required words, phrase boundaries and the requested field.
    lexemes = sorted(set(re.findall('[a-z0-9]+', ' '.join(terms))))
    if not lexemes and not isbns and not tsquery:
        return []
    params = []
    q_expr = tsquery or (' & '.join(lexemes) if lexemes else '')

    ctes = []
    from_extra = ''
    match_predicates = []
    rank_parts = []

    if q_expr:
        ctes.append("query AS (SELECT to_tsquery('simple', ?) AS q)")
        params.append(q_expr)
        from_extra = ', query'
        match_predicates.append('bs.search_vector @@ q')
        rank_parts.append("ts_rank('{0.1, 0.4, 0.4, 1.0}', bs.search_vector, q)")

    isbn_list = list(isbns) if isbns else (_extract_query_isbns(' '.join(sorted(terms))) if len(terms) >= 1 else [])
    if isbn_list:
        match_predicates.append('(cardinality(bs.isbns) > 0 AND bs.isbns && ?::text[])')
        params.append(isbn_list)

    if not match_predicates:
        return []

    where_clauses = ['bs.published', '(' + ' OR '.join(match_predicates) + ')']

    if kind != 'all':
        where_clauses.append('bs.kind = ?')
        params.append(kind)

    text_col = 'bs.title_text' if weights == 'A' else 'bs.author_text' if weights == 'B' else 'bs.search_text'
    for tok in special:
        where_clauses.append(f"strpos(' ' || {text_col} || ' ', ?) > 0")
        params.append(f' {tok} ')

    cte_prefix = ('WITH ' + ', '.join(ctes) + ' ') if ctes else ''
    query = (
        f"{cte_prefix}"
        f"SELECT d.* FROM book_search bs "
        f"JOIN books_discovery d ON d.id = bs.book_id{from_extra} "
        f"WHERE {' AND '.join(where_clauses)}"
    )
    final_params = list(params)
    if limit is not None:
        # Only rank and sort in SQL when truncating to top-K; unbounded calls are re-ranked in Python.
        score_params = []
        if isbn_list:
            rank_parts.append('CASE WHEN bs.isbns && ?::text[] THEN 100.0 ELSE 0.0 END')
            score_params.append(isbn_list)
        rank_expr = ' + '.join(rank_parts) if rank_parts else '0.0'
        query += f" ORDER BY ({rank_expr}) DESC, bs.book_id LIMIT ?"
        final_params.extend(score_params)
        final_params.append(int(limit))
    return db.execute(query, final_params).fetchall()


def _fts_fetch(db_factory, match_expr, kind='all', *, limit=None, order_bm25=False, include_underscore=False, extra_isbns=()):
    if not match_expr and not extra_isbns:
        return []
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'query_all'):
        tsquery, weights, terms, special, isbns = _fts_expr_to_postgres(match_expr)
        merged_isbns = list(dict.fromkeys((*extra_isbns, *isbns)))
        class _SingleRead:
            postgres = True
            @staticmethod
            def execute(query, params=()):
                rows = store.query_all(query, params)
                class _Result:
                    @staticmethod
                    def fetchall():
                        return rows
                return _Result()
        return _postgres_candidates(
            _SingleRead(), terms, kind, limit,
            tsquery=tsquery, weights=weights, special=special, isbns=merged_isbns,
        )
    sqlite_match = match_expr
    if extra_isbns:
        isbn_group = _fts_group(extra_isbns)
        if isbn_group:
            isbn_clause = f'isbn : {isbn_group}'
            sqlite_match = f'({match_expr}) OR ({isbn_clause})' if match_expr else isbn_clause
    sub = (
        'SELECT books_fts.rowid AS id FROM books_fts '
        'JOIN books b ON b.id = books_fts.rowid '
        'WHERE books_fts MATCH ? AND b.published = 1'
    )
    params = [sqlite_match]
    if kind != 'all':
        sub += ' AND b.kind = ?'
        params.append(kind)
    if limit is not None:
        if order_bm25:
            sub += f' ORDER BY bm25(books_fts, {_FTS_BM25_WEIGHTS}) LIMIT ?'
        else:
            sub += ' LIMIT ?'
        params.append(limit)
    if include_underscore:
        # Match idx_books_underscore predicate without competing with idx_books_pub_kind_id;
        # the outer query already enforces published=TRUE.
        under = "SELECT id FROM books WHERE (instr(title,'_') OR instr(subjects,'_'))"
        if kind != 'all':
            under += ' AND kind = ?'
            params.append(kind)
        sql = f'SELECT * FROM books_discovery WHERE published=TRUE AND id IN (SELECT id FROM ({sub}) UNION {under})'
    else:
        sql = f'SELECT * FROM books_discovery WHERE published=TRUE AND id IN ({sub})'
    with db_factory() as db:
        if getattr(db, 'postgres', False):
            tsquery, weights, terms, special, isbns = _fts_expr_to_postgres(match_expr)
            merged_isbns = list(dict.fromkeys((*extra_isbns, *isbns)))
            return _postgres_candidates(
                db, terms, kind, limit, tsquery=tsquery, weights=weights, special=special, isbns=merged_isbns,
            )
        return db.execute(sql, tuple(params)).fetchall()


@lru_cache(maxsize=4)
def _discovery_rows(db_factory,kind,revision):
    # Revision keys invalidate this public-only projection after committed edits.
    with db_factory() as db:
        return db.execute('SELECT * FROM books_discovery WHERE published=TRUE'+(' AND kind=?' if kind!='all' else ''),(() if kind=='all' else (kind,))).fetchall()


def _char_counts(text):
    counts = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    return counts


def _read_words(db_factory, steps):
    """The words of the published records by length: what a misspelled word may stand for."""
    by_len = {}
    try:
        with db_factory() as db:
            if getattr(db, 'postgres', False):
                rows = db.execute("SELECT word FROM ts_stat('SELECT search_vector FROM book_search WHERE published') "
                                  'WHERE length(word)>=4').fetchall()
            else:
                rows = db.execute('SELECT term FROM books_fts_vocab').fetchall()
    except sqlite3.OperationalError:
        return None
    for (term,) in steps(rows):
        if len(term) >= 4:
            by_len.setdefault(len(term), []).append((term, _char_counts(term)))
    return {length: tuple(items) for length, items in by_len.items()}


_WORDS = Table('words', _read_words, large=lambda words: bool(words) and sum(map(len, words.values())) > 3000, pause=5)


def catalog_words(db_factory):
    return _WORDS.get(db_factory, _get_catalog_revision(db_factory))


def _expand_fuzzy_word(word, vocab_by_len):
    if len(word) < 4 or not vocab_by_len:
        return ()
    w_len = len(word)
    w_items = tuple(_char_counts(word).items())
    min_len = max(4, math.ceil(0.83 * w_len / (2.0 - 0.83)) - 1)
    max_len = math.floor((2.0 - 0.83) * w_len / 0.83) + 1
    found = []
    for length in range(min_len, max_len + 1):
        candidates = vocab_by_len.get(length)
        if not candidates:
            continue
        if 2 * min(w_len, length) / (w_len + length) < 0.83:
            continue
        min_common = math.ceil(0.83 * (w_len + length) / 2.0) - (1 if w_len == length else 0)
        for term, t_counts in candidates:
            if term == word:
                continue
            common = 0
            for ch, count in w_items:
                other = t_counts.get(ch)
                if other:
                    common += min(other, count)
            if common < min_common:
                continue
            if _similar_words(word, term):
                found.append(term)
    return tuple(found)


def _fts_search_rows(db_factory, revision, normalized, words, languages, kind, field, fuzzy, *, include_underscore=False):
    fetch = partial(_fts_fetch, include_underscore=include_underscore)
    if field != 'all':
        col = 'title' if field == 'title' else 'author'
        tokens = normalized.split()
        # A catalogue code is more selective than common title words. The full
        # normalized phrase and language checks below still decide every match.
        if field == 'title' and len(tokens) > 1:
            codes = [t for t in tokens if re.fullmatch(r'[a-z]{2,10}[0-9]{4,}', t)]
            tokens = codes or tokens
        match_expr = f'{col} : (' + ' AND '.join(_fts_quote(t) for t in tokens) + ')'
        rows = fetch(db_factory, match_expr, kind)
        pattern = re.compile(r'(?<![\w+#])' + re.escape(normalized) + r'(?![\w+#])')
        matched = []
        for row in rows:
            values = row[field].split(';') if field == 'author' else [row[field]]
            values = [_normalized_metadata(value) for value in values]
            if any(pattern.search(value) for value in values) and _matches_programming_topic(row, languages):
                matched.append((item(row), normalized in values))
        matched.sort(key=lambda pair: (not pair[1], pair[0]['id']))
        return tuple(row for row, _ in matched)

    if not words:
        tokens = normalized.split()
        match_expr = 'title : (' + ' AND '.join(_fts_quote(t) for t in tokens) + ')'
        rows = fetch(db_factory, match_expr, kind)
        return tuple(item(row) for row in rows if _normalized_metadata(row['title']) == normalized)

    leading_words = normalized.split(maxsplit=2)[:2]
    if fuzzy and len(words) >= 6 and set(leading_words) <= words:
        # Resolve a strong topic in title/subjects before comparing typos in full descriptions.
        phrase_expr = '{title subjects marc_subjects} : "' + ' '.join(leading_words) + '"'
        by_phrase = fetch(db_factory, phrase_expr, kind)
        prefix = ' ' + ' '.join(leading_words) + ' '
        by_phrase = [
            row for row in by_phrase
            if any(prefix in ' ' + _normalized_metadata(row[key] or '') + ' '
                   for key in ('title', 'subjects', 'marc_subjects'))
        ]
        if by_phrase:
            focused = _rank_keyword_rows(by_phrase, normalized, words, languages, fuzzy=True)
            if focused:
                return tuple(focused)
        first = leading_words[0]
        if len(first) >= 5:
            term = f' {first} '
            raw_by_word = fetch(db_factory, '{title subjects marc_subjects} : ' + _fts_quote(first), kind)
            by_word = []
            for row in raw_by_word:
                fields = [' ' + _normalized_metadata(row[key] or '') + ' ' for key in ('title', 'subjects', 'marc_subjects')]
                if term in fields[0]:
                    by_word.append(row)
                    continue
                topics = [_normalized_metadata(value).strip() for key in ('subjects', 'marc_subjects')
                          for value in (row[key] or '').split(';')]
                if (any(term in ' ' + value + ' ' and not value.startswith(('tv ', 'ta ', 'ebook ', 'kl ', 'lv '))
                        for value in topics)
                        or any(term in ' ' + _normalized_metadata(row[key] or '') + ' '
                               for key in ('marc_summary', 'description'))):
                    by_word.append(row)
            if by_word:
                focused = _rank_keyword_rows(by_word, normalized, words, languages, fuzzy=True)
                if focused:
                    return tuple(focused)

    query_isbns = tuple(_extract_query_isbns(normalized))

    if not fuzzy:
        match_expr = ' AND '.join(_fts_quote(w) for w in sorted(words))
        rows = fetch(db_factory, match_expr, kind, extra_isbns=query_isbns)
        return tuple(_rank_keyword_rows(rows, normalized, words, languages, fuzzy=False))

    # Fuzzy mode: replace each word by the catalogue words it may stand for, then fetch minimal candidates.
    required = _required_terms(words)
    vocab_by_len = _WORDS.get(db_factory, revision)
    if vocab_by_len is None:
        return tuple(_rank_keyword_rows(_discovery_rows(db_factory, kind, revision), normalized, words, languages, fuzzy=True))

    term_groups = {}
    for word in sorted(words):
        group = {word}
        if len(word) >= 4 and word not in required:
            group.update(_expand_fuzzy_word(word, vocab_by_len))
        term_groups[word] = group

    group_exprs = [_fts_group(term_groups[w]) for w in sorted(words)]
    min_hits = max(1, math.ceil(len(words) * 0.6 - 1e-9))
    req_prefix = ' AND '.join(_fts_quote(w) for w in sorted(required))
    # PostgreSQL sends whole records over the network, so it ranks and cuts the long lists itself.
    cut = {'limit': 1500, 'order_bm25': True} if getattr(getattr(db_factory, '__self__', None), 'postgres', False) else {}

    if len(words) == 1:
        match_expr = group_exprs[0]
        rows = fetch(db_factory, match_expr, kind, extra_isbns=query_isbns, **cut)
    elif min_hits == len(words):
        match_expr = ' AND '.join(group_exprs)
        rows = fetch(db_factory, match_expr, kind, extra_isbns=query_isbns, **cut)
    elif len(words) <= 4:
        combos = ['(' + ' AND '.join(combo) + ')' for combo in combinations(group_exprs, min_hits)]
        match_expr = ' OR '.join(combos)
        if req_prefix:
            match_expr = f'{req_prefix} AND ({match_expr})'
        rows = fetch(db_factory, match_expr, kind, limit=1500, order_bm25=True, extra_isbns=query_isbns)
    else:
        exact_expr = ' AND '.join(_fts_quote(w) for w in sorted(words))
        exact_rows = fetch(db_factory, exact_expr, kind, extra_isbns=query_isbns)
        or_expr = ' OR '.join(group_exprs)
        if req_prefix:
            or_expr = f'{req_prefix} AND ({or_expr})'
        broad_rows = fetch(db_factory, or_expr, kind, limit=800, order_bm25=True, extra_isbns=query_isbns)
        seen_ids = set()
        rows = []
        for row in (*exact_rows, *broad_rows):
            if row['id'] not in seen_ids:
                seen_ids.add(row['id'])
                rows.append(row)
    return tuple(_rank_keyword_rows(rows, normalized, words, languages, fuzzy=True))


@lru_cache(maxsize=256)
def _search_local_cached(db_factory, revision, normalized, kind, field, fuzzy, languages, include_underscore, prefer_phrase):
    words = (set(normalized.split()) - STOP) - _SEARCH_NOISE
    rows = _fts_search_rows(
        db_factory, revision, normalized, words, languages, kind, field, fuzzy,
        include_underscore=include_underscore,
    )
    if prefer_phrase and rows:
        phrase = re.compile(r'(?<![\w+#])' + re.escape(normalized) + r'(?![\w+#])')

        def matches(book):
            marc = book.get('marc') or {}
            text = ' '.join((book['title'], book['subjects'], marc.get('subjects', ''), marc.get('summary', '')))
            return phrase.search(_normalized_metadata(text))

        precise = tuple(book for book in rows if matches(book))
        if precise:
            return precise, True
    return rows, False


def search_local(db_factory,query,kind='all',field='all',*,fuzzy=True):
    rows, _ = _local_matches(db_factory, query, kind, field, fuzzy=fuzzy)
    return rows


@lru_cache(maxsize=256)
def _titles_with_words_cached(db_factory, revision, words, kind, limit):
    match_expr = 'title : (' + ' AND '.join(map(_fts_quote, words)) + ')'
    rows = _fts_fetch(db_factory, match_expr, kind, limit=limit, order_bm25=True)
    wanted = set(words)
    return tuple(item(row) for row in rows if wanted <= set(_normalized_metadata(row['title']).split()))


def titles_with_words(db_factory, query, kind='all', limit=60):
    """Books whose title holds every content word of the query, in any order."""
    query = repair_search_spacing(query)
    words = tuple(sorted((set(normalize_catalog(query).split()) - STOP) - _SEARCH_NOISE))
    if not words or _programming_languages(query):
        # A title with the letter C may be about vitamins. The main search already asks for proof that a book is on programming.
        return []
    return [_copy_book(row) for row in _titles_with_words_cached(db_factory, _get_catalog_revision(db_factory), words, kind, limit)]


def _local_matches(db_factory, query, kind, field, *, fuzzy, prefer_phrase=False, copy_rows=True):
    if field not in ('all','title','author'):
        raise ValueError('Unsupported catalog field')
    query=repair_search_spacing(query)
    include_underscore='_' in query
    normalized=normalize_catalog(query)
    if not normalized:
        return [], False
    languages = frozenset(_programming_languages(query)) if field != 'author' else frozenset()
    revision = _get_catalog_revision(db_factory)
    args = (db_factory, revision, normalized, kind, field, bool(fuzzy), languages, include_underscore, prefer_phrase)
    try:
        hash(args)
    except TypeError:
        rows, precise = _search_local_cached.__wrapped__(*args)
    else:
        rows, precise = _search_local_cached(*args)
    return ([_copy_book(row) for row in rows] if copy_rows else rows), precise


def _rank_keyword_rows(rows,normalized,words,languages,*,fuzzy):
    required=_required_terms(words)
    exact_needles=tuple(f' {word} ' for word in words) if not fuzzy else ()
    fuzzy_matchers={word:partial(_similar_words,word) for word in words if len(word)>=4} if fuzzy else {}
    postgres = bool(rows) and getattr(rows[0], 'postgres', False)
    query_isbns = set(_extract_query_isbns(normalized))
    ranked=[]
    complete=[]
    for row in rows:
        text=_normalized_metadata(' '.join(row[k] or '' for k in
                                           ('title','author','year','subjects','description','marc_subjects','marc_summary')))
        isbn_hit = bool(query_isbns and query_isbns.intersection(_extract_query_isbns(text)))
        if exact_needles and not isbn_hit:
            padded=f' {text} '
            if not all(needle in padded for needle in exact_needles):
                continue
        corpus=set(text.split()) if fuzzy else words
        if not required<=corpus and not isbn_hit:
            continue
        if not _matches_programming_topic(row,languages):
            continue
        if isbn_hit:
            ranked.append((item(row), 2.0))
            complete.append(ranked[-1])
            continue
        matched=len(words&corpus)
        typo_matches=[]
        for word,matches in fuzzy_matchers.items():
            if word not in corpus and any(map(matches,corpus)):
                matched+=1
                typo_matches.append(matches)
        coverage=matched/len(words)
        if coverage<0.6:
            continue
        title_words=catalog_tokens(row['title'])
        title_hits=len(words&title_words)+sum(any(map(matches,title_words)) for matches in typo_matches)
        author_hits=len(words&catalog_tokens(row['author']))
        ranked.append((item(row),coverage+title_hits*0.15+author_hits*0.1))
        if coverage==1:
            complete.append(ranked[-1])
    ranked=complete or ranked
    # Preserve PostgreSQL's weighted rank for ties. SQLite retains its ID ordering.
    ranked.sort(key=lambda pair:(_normalized_metadata(pair[0]['title'])!=normalized,-pair[1],
                                 0 if postgres else pair[0]['id']))
    return [r for r,_ in ranked]


def public_book(db_factory,row_id):
    with db_factory() as db:
        row=db.execute('SELECT * FROM books_discovery WHERE id=? AND published=TRUE',(row_id,)).fetchone()
    return item(row) if row else None


def public_books_by_ids(db_factory, row_ids):
    """Batch-fetch published discovery rows by IDs to avoid N+1 SQLite queries."""
    unique_ids = list(dict.fromkeys(int(row_id) for row_id in row_ids if row_id is not None))
    if not unique_ids:
        return {}
    placeholders = ','.join('?' for _ in unique_ids)
    with db_factory() as db:
        rows = db.execute(
            f'SELECT * FROM books_discovery WHERE published=TRUE AND id IN ({placeholders})',
            tuple(unique_ids),
        ).fetchall()
    return {row['id']: item(row) for row in rows}


def _bilingual_expansion_pairs(normalized):
    """Expand curated Vietnamese/English academic topic phrases with their target phrases."""
    padded = f' {normalized} '
    pairs = []
    seen = set()
    extra_tokens = set()
    for source, targets in _BILINGUAL_SYNONYMS:
        needle = f' {source} '
        if needle not in padded:
            continue
        for target in targets:
            replaced = ' '.join(padded.replace(needle, f' {target} ').split())
            if replaced and replaced != normalized and replaced not in seen:
                seen.add(replaced)
                pairs.append((replaced, target))
            extra_tokens.update(target.split())
    return pairs[:4], extra_tokens - STOP - _SEARCH_NOISE


def _english_article_relaxation(raw_query, normalized):
    """Strip pure-ASCII English articles/prepositions for long English title fallback without affecting Vietnamese."""
    if not raw_query or not raw_query.isascii():
        return ''
    raw_tokens = re.findall(r'[a-z0-9+#]+', raw_query.lower())
    if not any(token in _ENGLISH_STOP for token in raw_tokens):
        return ''
    stripped = [token for token in raw_tokens if token not in _ENGLISH_STOP]
    content = (set(stripped) - STOP) - _SEARCH_NOISE
    if len(content) < 2:
        return ''
    if not (any(token in _ENGLISH_PREPOSITIONS for token in raw_tokens)
            or any(len(token) >= 6 for token in content)):
        return ''
    relaxed = ' '.join(stripped)
    return relaxed if relaxed and relaxed != normalized else ''


def _book_contains_phrase(book, phrase_norm):
    pattern = re.compile(r'(?<![\w+#])' + re.escape(phrase_norm) + r'(?![\w+#])')
    marc = book.get('marc') or {}
    haystack = _normalized_metadata(' '.join(filter(None, (
        book.get('title', ''),
        book.get('subjects', ''),
        book.get('description', ''),
        marc.get('subjects', ''),
        marc.get('summary', ''),
    ))))
    return bool(pattern.search(haystack))


def filter_and_sort_books(rows, sort='relevance', year_from=None, year_to=None):
    """Apply optional publication-year filtering and sorting while preserving relevance order."""
    filtered = list(rows)
    if year_from is not None or year_to is not None:
        out = []
        for row in filtered:
            raw_year = (row.get('year') or '').strip()
            if not raw_year.isdigit() or len(raw_year) != 4:
                continue
            year_val = int(raw_year)
            if year_from is not None and year_val < year_from:
                continue
            if year_to is not None and year_val > year_to:
                continue
            out.append(row)
        filtered = out
    if sort == 'relevance' or not filtered:
        return filtered
    indexed = list(enumerate(filtered))
    if sort == 'year_desc':
        def key(pair):
            idx, row = pair
            raw = (row.get('year') or '').strip()
            valid = raw.isdigit() and len(raw) == 4
            return (0 if valid else 1, -int(raw) if valid else 0, idx)
        indexed.sort(key=key)
    elif sort == 'year_asc':
        def key(pair):
            idx, row = pair
            raw = (row.get('year') or '').strip()
            valid = raw.isdigit() and len(raw) == 4
            return (0 if valid else 1, int(raw) if valid else 0, idx)
        indexed.sort(key=key)
    elif sort == 'title_asc':
        indexed.sort(key=lambda pair: (_normalized_metadata(pair[1].get('title', '')), pair[1].get('id', 0)))
    return [row for _, row in indexed]


def _extract_meaningful_subjects(row):
    marc = row.get('marc') or {}
    raw = ';'.join(filter(None, (row.get('subjects', ''), marc.get('subjects', ''))))
    terms = []
    seen = set()
    for part in raw.split(';'):
        cleaned = re.sub(r'^(?:TV|TA|EBOOK|KL|LV)\s+', '', part.strip(), flags=re.IGNORECASE)
        norm = normalize_catalog(cleaned)
        if not norm or norm in _GENERIC_SUBJECT_TAGS or norm in seen:
            continue
        if len(norm) < 2:
            continue
        seen.add(norm)
        terms.append(norm)
    return terms


def _is_broad_faculty_tag(subject_norm):
    return subject_norm.startswith(('nganh ', 'chuyen nganh ', 'khoa ', 'vien '))


def find_related_books(db_factory, row, limit=3):
    """Find related published books via shared specific subjects/MARC subjects + same-author boost."""
    row_id = row['id']
    subjects = _extract_meaningful_subjects(row)
    author = next((value.strip() for value in (row.get('author') or '').split(';') if value.strip()), '')
    author_norm = normalize_catalog(author) if author else ''
    title_toks = {t for t in normalize_catalog(row.get('title', '')).split()
                  if t not in STOP and t not in _SEARCH_NOISE and len(t) >= 2}

    scores = {}
    candidates = {}

    # 1. Shared structured subjects / MARC subjects via FTS5 complete phrase queries.
    if subjects:
        specific = [s for s in subjects if not _is_broad_faculty_tag(s)]
        broad = [s for s in subjects if _is_broad_faculty_tag(s)]
        ordered_phrases = (specific + broad)[:6]
        phrase_exprs = [' + '.join(_fts_quote(t) for t in p.split()) for p in ordered_phrases if p.split()]
        fts_rows = []
        if phrase_exprs:
            match_expr = '{subjects marc_subjects} : (' + ' OR '.join(f'({e})' for e in phrase_exprs) + ')'
            fts_rows = _fts_fetch(db_factory, match_expr, 'all', limit=80, order_bm25=True)
        # Also pull direct title-keyword neighbors inside the same subject space when specific subjects exist.
        if specific and title_toks:
            spec_title_toks = [t for t in sorted(title_toks) if any(t in s.split() for s in specific)]
            if spec_title_toks:
                t_expr = '{title subjects marc_subjects} : (' + ' OR '.join(_fts_quote(t) for t in spec_title_toks[:4]) + ')'
                seen_r = {r['id'] for r in fts_rows}
                for r in _fts_fetch(db_factory, t_expr, 'all', limit=40, order_bm25=True):
                    if r['id'] not in seen_r:
                        seen_r.add(r['id'])
                        fts_rows.append(r)

        spec_set = set(specific)
        broad_set = set(broad)
        row_tok_set = {t for s in specific or subjects for t in s.split()} - STOP - _SEARCH_NOISE
        for rank, raw_cand in enumerate(fts_rows):
            if raw_cand['id'] == row_id:
                continue
            cand = item(raw_cand)
            cand_subjs = set(_extract_meaningful_subjects(cand))
            spec_shared = len(spec_set & cand_subjs)
            broad_shared = len(broad_set & cand_subjs)
            cand_toks = {t for s in cand_subjs for t in s.split()} - STOP - _SEARCH_NOISE
            tok_shared = len(row_tok_set & cand_toks)
            cand_title_toks = {t for t in normalize_catalog(cand.get('title', '')).split()
                               if t not in STOP and t not in _SEARCH_NOISE and len(t) >= 2}
            title_overlap = len(title_toks & cand_title_toks)
            if spec_shared == 0 and broad_shared == 0 and tok_shared == 0:
                continue
            scores[cand['id']] = (
                spec_shared * 5.0
                + title_overlap * 2.5
                + broad_shared * 1.0
                + tok_shared * 0.5
                + 1.0 / (20 + rank)
            )
            candidates[cand['id']] = cand

    # 2. Same-author structured lookup (with boost, and primary when subjects are empty).
    if author:
        for rank, cand in enumerate(search_local(db_factory, author, field='author')):
            if cand['id'] == row_id:
                continue
            cid = cand['id']
            candidates[cid] = cand
            cand_authors = {normalize_catalog(v) for v in cand['author'].split(';') if v.strip()}
            boost = 4.0 if author_norm in cand_authors else 2.0
            scores[cid] = scores.get(cid, 0.0) + boost + 1.0 / (20 + rank)

    # 3. Title fallback ONLY when neither subjects nor author produced any related book.
    if not candidates and title_toks:
        match_expr = 'title : (' + ' OR '.join(_fts_quote(t) for t in sorted(title_toks)[:8]) + ')'
        for rank, raw_cand in enumerate(_fts_fetch(db_factory, match_expr, 'all', limit=15, order_bm25=True)):
            if raw_cand['id'] == row_id:
                continue
            cand = item(raw_cand)
            candidates[cand['id']] = cand
            scores[cand['id']] = 1.0 / (20 + rank)

    ranked_ids = sorted(candidates, key=lambda cid: (-scores[cid], cid))
    return [candidates[cid] for cid in ranked_ids[:limit]]


def book_document(row):
    marc = row.get('marc', {})
    return {'id': row['id'], 'question': row['title'],
            'aliases': [row['author'], row['subjects']] + ([marc['subjects']] if marc.get('subjects') else []),
            'answer': '\n'.join(filter(None, (row['description'], marc.get('summary')))) or row['title']}


def book_documents(rows):
    return [book_document(row) for row in rows]


def book_metadata_by_id(rows):
    return {
        row['id']: {
            'source_url': row.get('source_url') or '',
            'kind': row.get('kind') or 'books',
            'category': row.get('kind') or 'books',
        }
        for row in rows
    }


def published_book_rows(db_factory):
    with db_factory() as db:
        return [item(row) for row in db.execute('SELECT * FROM books_discovery WHERE published=TRUE ORDER BY id')]


def _read_documents(db_factory, _steps):
    rows=published_book_rows(db_factory)
    return rows,VectorDocuments(book_documents(rows),metadata_by_id=book_metadata_by_id(rows))


# Compared with the vector index, so never an old one. Requests that need it at the same time share one build.
_DOCUMENTS = Table('documents', _read_documents, large=lambda _held: False, pause=0)


def _semantic_catalog(db_factory, revision):
    return _DOCUMENTS.get(db_factory, revision)


def semantic_catalog(db_factory):
    revision=_get_catalog_revision(db_factory)
    return _semantic_catalog(db_factory,revision)


# The books the last search in this request found by meaning, not by their words.
_MEANING_IDS: ContextVar[frozenset] = ContextVar('meaning_ids', default=frozenset())


def meaning_ids():
    return _MEANING_IDS.get()


def search_books(state,query,kind='all',field='all'):
    return search_books_with_status(state,query,kind,field)[0]


def warehouse_description(query):
    q = normalize_catalog(query)
    layout = re.search(r'\b(?:bo tri|sap xep|phan bo|quy hoach) (?:hang hoa|hang|mat bang|ke hang|vi tri hang hoa) (?:trong |o )?kho\b', q)
    picking = re.search(r'\b(?:lay|soan|nhat|gom) hang\b', q)
    if layout and picking:
        return 'logistics bo tri kho lay hang'
    return ''


def _warehouse_topic_matches(db_factory,normalized,kind):
    q=' '+normalized+' '
    if ' kho ' not in q and ' logistics ' not in q:
        return None
    operations=[]
    if any(term in q for term in (' lay hang ',' soan hang ')):
        operations.append(('order picking','vi tri lay hang','soan hang','lay hang trong kho'))
    if any(term in q for term in (' bo tri kho ',' bo tri mat bang kho ')):
        operations.append(('warehouse layout','bo tri kho','bo tri mat bang kho'))
    if not operations or _programming_languages(normalized):
        return None
    fts_expr = '"logistics" OR "warehouse" OR "warehousing" OR "kho"'
    candidate_rows = _fts_fetch(db_factory, fts_expr, kind)
    matches=[]
    for row in candidate_rows:
        fields=[' '+_normalized_metadata(row[key] or '')+' ' for key in ('title','marc_summary','description')]
        for key in ('subjects','marc_subjects'):
            for subject in (row[key] or '').split(';'):
                topic=_normalized_metadata(subject)
                if topic and not topic.startswith(('tv ','ta ','ebook ','kl ','lv ')):
                    fields.append(' '+topic+' ')
        if not all(any(' '+term+' ' in field for field in fields for term in group) for group in operations):
            continue
        if any(re.search(r'\b(?:logistics|warehous(?:e|ing)|kho hang|quan ly kho|bo tri (?:mat bang )?kho)\b',field)
               for field in fields):
            matches.append(item(row))
    return matches


def _rrf_float(name, default):
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= 0 else default


def _fuse_hybrid_results(normalized, lexical, synonym, semantic, *, fuzzy_lexical=False):
    """Weighted Reciprocal Rank Fusion preserving exact title hits at top."""
    if not synonym and not semantic:
        return lexical
    if not lexical and not synonym:
        return semantic
    k = max(1.0, _rrf_float('RRF_K', 60.0))
    w_lex = _rrf_float('RRF_WEIGHT_FUZZY', 0.60) if fuzzy_lexical else _rrf_float('RRF_WEIGHT_LEXICAL', 1.0)
    w_sem = _rrf_float('RRF_WEIGHT_SEMANTIC', 0.85)
    w_syn = _rrf_float('RRF_WEIGHT_SYNONYM', 0.75)
    by_id = {}
    scores = {}
    for channel, weight in ((lexical, w_lex), (semantic, w_sem), (synonym, w_syn)):
        if weight <= 0:
            continue
        for rank, book in enumerate(channel, 1):
            bid = book['id']
            by_id.setdefault(bid, book)
            scores[bid] = scores.get(bid, 0.0) + weight / (k + rank)
    ranked_ids = sorted(
        by_id,
        key=lambda bid: (_normalized_metadata(by_id[bid]['title']) != normalized, -scores[bid], bid),
    )
    return [by_id[bid] for bid in ranked_ids]


@lru_cache(maxsize=256)
def _search_phrase_cached(db_factory, revision, normalized, kind, languages):
    tokens = normalized.split()
    words = (set(tokens) - STOP) - _SEARCH_NOISE
    if len(tokens) < 2 or not words:
        return ()
    phrase_expr = '{title subjects marc_subjects marc_summary} : ' + ' + '.join(_fts_quote(t) for t in tokens)
    rows = _fts_fetch(db_factory, phrase_expr, kind)
    if not rows:
        return ()
    phrase = re.compile(r'(?<![\w+#])' + re.escape(normalized) + r'(?![\w+#])')
    filtered = [
        row for row in rows
        if phrase.search(_normalized_metadata(' '.join(
            (row['title'] or '', row['subjects'] or '', row['marc_subjects'] or '', row['marc_summary'] or '')
        )))
    ]
    if not filtered:
        return ()
    return tuple(_rank_keyword_rows(filtered, normalized, words, languages, fuzzy=False))


def _search_phrase_fast(db_factory, normalized, kind, languages, copy_rows=True):
    if len(normalized.split()) < 2:
        return []
    revision = _get_catalog_revision(db_factory)
    try:
        rows = _search_phrase_cached(db_factory, revision, normalized, kind, frozenset(languages))
    except TypeError:
        rows = _search_phrase_cached.__wrapped__(db_factory, revision, normalized, kind, frozenset(languages))
    return [_copy_book(row) for row in rows] if copy_rows else rows


def _recover_title_phrase(normalized, matches):
    """Recover one missing letter only when the neighbouring title words agree."""
    parts = normalized.split()
    if not 2 <= len(parts) <= 12:
        return None
    candidates = set()
    for book in matches[:20]:
        tokens = _normalized_metadata(book['title']).split()
        for i in range(len(tokens) - len(parts) + 1):
            phrase = tokens[i:i+len(parts)]
            diff = [(a, b) for a, b in zip(parts, phrase, strict=True) if a != b]
            if not diff:
                return None
            if len(diff) != 1:
                continue
            a, b = diff[0]
            if (4 <= len(a) <= 30 and a.isalpha() and b.isalpha() and len(b) == len(a)+1
                    and any(b[:j]+b[j+1:] == a for j in range(len(b)))):
                candidates.add(' '.join(phrase))
    return next(iter(candidates)) if len(candidates) == 1 else None


def _record_catalog_retrieval(state, method, *, degraded=False):
    tracker = getattr(state, 'retrieval_metrics', None)
    if tracker is not None and hasattr(tracker, 'record_catalog'):
        tracker.record_catalog(method, degraded=degraded)


def search_books_with_status(state,query,kind='all',field='all'):
    pinned = _REQUEST_CATALOG_REVISION.get()
    token = None
    if pinned is None or pinned[0] is not state.db:
        token = _REQUEST_CATALOG_REVISION.set((state.db, _get_catalog_revision(state.db)))
    try:
        return _search_books_with_status_inner(state, query, kind, field)
    finally:
        if token is not None:
            _REQUEST_CATALOG_REVISION.reset(token)


def paginate_books(rows, page, page_size):
    total = len(rows)
    page = min(page, max(1, (total + page_size - 1) // page_size))
    start = (page - 1) * page_size
    return rows[start:start + page_size], total, page


def search_catalog_page(state, query, kind, revision, page, page_size, order=None):
    """Read only during ranking. Keep cached rows private, copying just the requested page."""
    with catalog_revision_snapshot(state.db, revision):
        rows, status = _search_books_with_status_inner(state, query, kind, copy_rows=False)
        if order:
            rows = order(query, rows)
        items, total, page = paginate_books(rows, page, page_size)
        return [_copy_book(book) for book in items], total, page, status


def _search_books_with_status_inner(state, query, kind='all', field='all', *, copy_rows=True):
    _MEANING_IDS.set(frozenset())
    query=repair_search_spacing(query)
    normalized=normalize_catalog(query)
    if field=='all':
        warehouse_matches=_warehouse_topic_matches(state.db,normalized,kind)
        if warehouse_matches is not None:
            _record_catalog_retrieval(state, 'lexical' if warehouse_matches else 'none')
            return warehouse_matches,None
    words=catalog_tokens(query)-_SEARCH_NOISE
    languages=_programming_languages(query) if field!='author' else set()
    phrase_matched = False
    used_fuzzy = False
    if field=='all':
        # Fast contiguous FTS5 phrase match avoids scanning thousands of bag-of-words rows on common Vietnamese words.
        matched = _search_phrase_fast(state.db, normalized, kind, languages, copy_rows) if normalized and words else []
        phrase_matched = bool(matched)
        if not matched:
            exact, phrase_matched = _local_matches(
                state.db, query, kind, field, fuzzy=False, prefer_phrase=True, copy_rows=copy_rows,
            )
            matched = exact
            if not exact:
                matched = search_local(state.db,query,kind,field)
                used_fuzzy = bool(matched)
            if not exact and matched:
                recovered = _recover_title_phrase(normalized, matched)
                if recovered:
                    phrase_hits = _search_phrase_fast(state.db, recovered, kind, languages)
                    if phrase_hits:
                        _record_catalog_retrieval(state, 'lexical')
                        return phrase_hits, None
            if not matched and not languages:
                relaxed = _english_article_relaxation(query, normalized)
                if relaxed:
                    matched = search_local(state.db, relaxed, kind, field, fuzzy=False)
    else:
        rows = search_local(state.db,query,kind,field,fuzzy=False)
        _record_catalog_retrieval(state, 'lexical' if rows else 'none')
        return rows,None

    synonym_matched = []
    synonym_tokens = set()
    if not languages:
        expansion_pairs, synonym_tokens = _bilingual_expansion_pairs(normalized)
        seen_syn = set()
        for alt_query, target_phrase in expansion_pairs:
            alt_books = _search_phrase_fast(state.db, alt_query, kind, set())
            if not alt_books:
                alt_books = [
                    book for book in search_local(state.db, alt_query, kind, 'all', fuzzy=False)
                    if _book_contains_phrase(book, target_phrase)
                ]
            for book in alt_books:
                if book['id'] not in seen_syn:
                    seen_syn.add(book['id'])
                    synonym_matched.append(book)

    hybrid_enabled = os.getenv('ENABLE_HYBRID_SEARCH', 'true').strip().lower() not in ('0', 'false', 'no')
    vectors = getattr(state, 'vectors', None)
    prepare_books = getattr(vectors, 'prepare_books', None) if vectors is not None else None
    vectors_enabled = (
        hybrid_enabled
        and callable(prepare_books)
        and len(words) >= 2
        and not state.settings.testing
        and os.getenv('ENABLE_VECTORS', 'true').lower() == 'true'
        # Strong lexical hits veto semantic retrieval, not lexical results.
        # Only inspect their titles/ISBN when the semantic branch is eligible.
        and not (phrase_matched and len(matched) == 1 and not synonym_matched)
        and not any(_normalized_metadata(book['title']) == normalized for book in matched)
        and not (matched and _extract_query_isbns(normalized))
    )
    if not vectors_enabled:
        _record_catalog_retrieval(state, 'synonym' if (synonym_matched and not matched) else 'lexical' if (matched or synonym_matched) else 'none')
        return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
    try:
        if len(query.encode('utf-8'))>384:
            _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none', degraded=True)
            return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
    except UnicodeEncodeError:
        _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none', degraded=True)
        return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None

    def load_documents():
        return semantic_catalog(state.db)[1]
    status=prepare_books(load_documents)
    if status!='ready':
        _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none', degraded=True)
        if matched or synonym_matched:
            return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
        return [],status
    rows,documents=semantic_catalog(state.db)
    if not documents:
        _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none')
        return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
    try:
        # Pass kind when calling VectorIndex.search so remote Qdrant filters on its indexed KEYWORD
        # field instead of a 14k-ID MatchAny, while keeping older monkeypatched search stubs compatible.
        source_ids = None if kind == 'all' else {row['id'] for row in rows if row['kind'] == kind}
        search_kwargs = {'namespace': 'books', 'source_ids': source_ids, 'ready_only': True}
        if kind != 'all' and getattr(vectors.search, '__func__', None) is VectorIndex.search:
            search_kwargs['kind'] = kind
        hits = vectors.search(query, documents, **search_kwargs)
    except IndexBusy:
        status=prepare_books(load_documents)
        _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none', degraded=True)
        if matched or synonym_matched:
            return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
        return [],'busy' if status=='ready' else status
    except Exception as exc:  # noqa: BLE001 - degrade gracefully to lexical/synonym catalog matches when vector search fails
        logger.warning(
            'Semantic catalog search degraded (%s); using lexical/synonym matches',
            type(exc).__name__,
            extra={'error_type': type(exc).__name__},
        )
        _record_catalog_retrieval(state, 'lexical' if (matched or synonym_matched) else 'none', degraded=True)
        if matched or synonym_matched:
            return _fuse_hybrid_results(normalized, matched, synonym_matched, [], fuzzy_lexical=used_fuzzy), None
        return [],'unavailable'

    current_by_id = public_books_by_ids(state.db, [document['id'] for document, _ in hits])
    required = _required_terms(words)
    evidence_words = words | synonym_tokens
    vector_results=[]
    for document,_ in hits:
        current=current_by_id.get(document['id'])
        if current and (kind=='all' or current['kind']==kind) and book_document(current)==document:
            marc=current.get('marc',{})
            corpus=set(_normalized_metadata(' '.join((current['title'],current['subjects'],current['description'],
                                                      marc.get('subjects',''),marc.get('summary','')))).split())
            if not required<=corpus:
                continue
            if not _matches_programming_topic(current,languages):
                continue
            # Require grounded lexical, synonym, or typo evidence to block OOV/gibberish hits.
            if evidence_words&corpus or any(len(word)>=4 and any(len(token)>=4 and _similar_words(word,token) for token in corpus) for word in words):
                vector_results.append(current)
    method = (
        'hybrid' if vector_results and (matched or synonym_matched)
        else 'semantic' if vector_results
        else 'synonym' if synonym_matched and not matched
        else 'lexical' if matched
        else 'none'
    )
    _record_catalog_retrieval(state, method)
    _MEANING_IDS.set(frozenset(book['id'] for book in vector_results))
    return _fuse_hybrid_results(normalized, matched, synonym_matched, vector_results, fuzzy_lexical=used_fuzzy), None


def is_borrowing_procedure(question):
    q=normalize(unquoted_text(question))
    if re.fullmatch(_DOCUMENT_TYPES+r' (?:co the )?muon o dau(?: a)?',q):
        return True
    borrowing=re.search(r'\bmuon '+_DOCUMENT_TYPES+r'\b',q)
    if not borrowing:
        return False
    if re.fullmatch(r'(?:(?:vay|the|toi|minh|em) )*(?:(?:co(?: the)?|muon) )?muon '+_DOCUMENT_TYPES+
                    r'(?: (?:tai|o) thu vien(?: uth)?| (?:nay |do |ay )?o dau)?(?: (?:duoc )?khong)?(?: a)?',q):
        return True
    lookup=re.search(r'\b'+_FIND_DOCUMENT+r'\b',q)
    if lookup:
        # A completed lookup can be context for a new question about the desk.
        previous_lookup = re.search(r'\b(?:da|sau khi) $', q[:lookup.start()])
        desk = re.search(r'\b(?:tai|o|ra|den) quay\b', q[borrowing.end():])
        if not (lookup.start() < borrowing.start() and previous_lookup and desk):
            return False
    return bool(re.search(r'\b(chuan bi|thu tuc|quy trinh|dieu kien|can (?:lam|mang|the|(?:nhung |co )?gi)|lam gi|giay to|the sinh vien|cach|lam the nao|lam sao|(?:nhu )?the nao|ra sao|huong dan|online|truc tuyen|opac)\b',q))


def unquoted_text(question):
    # Quoted titles are data, even when they contain instructional phrases.
    return re.sub(_QUOTED_TEXT,'chủ đề',question)


def question_clause_ends(question):
    return (match.end() for match in _QUESTION_CLAUSE.finditer(question) if match.lastgroup=='end')


def search_guidance(question, *, allow_bare=False):
    """Resolve how-to lookup questions to reviewed FAQ topics, not book titles."""
    if is_borrowing_procedure(question):
        return None
    q=normalize(unquoted_text(question))
    quoted=re.split(r'["“\'‘«]',question,maxsplit=1)
    if len(quoted)>1 and re.fullmatch(_SEARCH_LEAD+_FIND_DOCUMENT,normalize(quoted[0])):
        return None
    # A field name without a search value asks how to use the catalog.
    if re.fullmatch(_SEARCH_LEAD + r'(?:tim|tim kiem|tra cuu)(?: sach| tai lieu)? theo (?:tac gia|nhan de|nguoi viet)'
                    r'(?: (?:hoac|va) (?:tac gia|nhan de|nguoi viet))?(?: tren opac)?', q):
        return 'Tìm theo tác giả hoặc nhan đề như thế nào?'
    if re.fullmatch(_SEARCH_LEAD + r'(?:(?:cach|huong dan) )?(?:tim|tra cuu|tim kiem)(?: sach| tai lieu)? '
                    r'(?:tren|tai|trong) (?:thu vien so|dspace)(?: uth)?', q):
        return 'Tra cứu thư viện số UTH ở đâu?'
    if allow_bare and re.fullmatch(_SEARCH_LEAD+r'(?:tim kiem|tim|tra cuu|kiem) '+_DOCUMENT_TYPES,q):
        return 'Hướng dẫn tra cứu OPAC'
    if re.fullmatch(_SEARCH_LEAD+r'(?:muon )?(?:tim kiem|tim|tra cuu|kiem) '+_DOCUMENT_TYPES+
                    r' theo (?:ten )?(?:tac gia|nguoi viet)(?: (?:a|voi))?',q):
        return 'Tìm theo tác giả hoặc nhan đề như thế nào?'
    if 'opac' not in q.split() and re.search(r'\b(?:'+_RESOURCE_NAMES+r'|thu vien so|dspace)\b',q):
        return None
    if re.search(r'\b(?:lop (?:tap huan|huong dan|dinh huong)|(?:buoi )?tap huan|to chuc (?:cac )?(?:lop|buoi))\b',q):
        return None
    if 'opac' in q.split() and re.search(r'\bra (?:so )?0\b',q):
        return 'OPAC không có kết quả thì làm sao?'
    chatbot=bool(re.search(r'\b(?:chatbot|tro ly thu vien)\b',q))
    lookup=re.search(r'\b(tim|kiem|tra cuu|truy cap|tai (?:ebook|sach|tai lieu)|(?:su dung|dung) opac|opac (?:su dung|dung))\b',q)
    if not lookup or not (chatbot or re.search(r'\b('+_DOCUMENT_TYPES+r'|opac|ebook|thu vien|tac gia|nhan de)\b',q)):
        return None
    how=re.search(r'\b(huong dan|hdsd|cach|lam the nao|lam sao|quy trinh|cac buoc|chi (?:cho )?(?:toi|minh|em)|khong biet|ho tro(?= tra cuu opac\b))\b',q)
    ending=re.search(r'\b((?:nhu )?the nao|lam sao|ra sao|bang cach nao|o dau|(?:can|phai) lam gi)(?: (?:a|vay|nhi|khong))?$',q)
    missing=re.search(r'\b(khong (?:co|ra) ket qua|khong tim thay)\b',q)
    asks_chat_field=chatbot and re.search(r'\btheo (?:ten tac gia|tac gia|nhan de|ten|chu de)'
        r'(?: (?:ngay )?(?:trong|tren|qua) (?:chatbot|tro ly thu vien)(?: nay)?)? (?:duoc )?khong$',q)
    # A leading search command may contain a title such as "Hướng dẫn lập trình".
    if not (how and how.start()<lookup.start()) and not ending and not missing and not asks_chat_field:
        return None
    if chatbot and 'opac' not in q.split():
        return 'Hướng dẫn tra cứu OPAC'
    if missing:
        return 'OPAC không có kết quả thì làm sao?'
    if re.search(r'\b(ebook|(?:tai lieu|sach) (?:so|dien tu))\b',q):
        return 'Tìm tài liệu số và tải ebook thế nào?'
    if re.search(r'\b(nang cao|and|or|not)\b',q):
        return 'Dùng tìm kiếm nâng cao AND OR NOT thế nào?'
    if re.search(r'\b(tac gia|nguoi viet|nhan de|theo ten|nha xuat ban|nam xuat ban)\b',q):
        return 'Tìm theo tác giả hoặc nhan đề như thế nào?'
    if re.search(r'\bsach (?:truyen thong|giay|in)\b',q):
        return 'Tìm sách truyền thống trên OPAC thế nào?'
    return 'Hướng dẫn tra cứu OPAC'


_BARE_DOC_LOOKUP_WORDS = frozenset({
    'sach', 'tai', 'lieu', 'cuon', 'quyen', 'luan', 'van', 'an', 'khoa', 'do',
    'giao', 'trinh', 'bai', 'giang', 'va', 'hoac',
})


def _is_bare_document_lookup(q):
    m = re.match(r'^(?:tim kiem|tim|tra cuu) (.+)$', q)
    if not m:
        return False
    rest = m[1].strip()
    if not rest or not set(rest.split()) <= _BARE_DOC_LOOKUP_WORDS:
        return False
    # Linear single-pass scan prevents exponential backtracking on repeated "cuon sach".
    pos = 0
    tokens_list = rest.split()
    n = len(tokens_list)
    count = 0
    while pos < n:
        if count > 0 and tokens_list[pos] in ('va', 'hoac'):
            pos += 1
            if pos >= n:
                return False
        two = ' '.join(tokens_list[pos:pos + 2])
        three = ' '.join(tokens_list[pos:pos + 3])
        if three in ('cuon tai lieu', 'quyen tai lieu'):
            pos += 3
        elif two in ('cuon sach', 'quyen sach', 'tai lieu', 'luan van', 'luan an', 'khoa luan', 'do an', 'giao trinh', 'bai giang'):
            pos += 2
        elif tokens_list[pos] in ('sach', 'cuon', 'quyen'):
            pos += 1
        else:
            return False
        count += 1
    return count > 0


def is_book_request(question):
    q=normalize(unquoted_text(question))
    if search_guidance(question) or is_borrowing_procedure(question) or (re.search(r'\bmuon '+_DOCUMENT_TYPES+r'\b',q) and re.search(r'\b(bao lau|bao nhieu ngay|may ngay|han tra|thoi han|toi da)\b',q)) or re.search(r'\bmuon (?:(?:sach|tai lieu) )?toi da (?:duoc )?(?:may|bao nhieu)\b',q):
        return False
    if re.search(r'\b(?:han tra|ngay tra|het han)\b',q) and re.search(r'\b(?:cua (?:toi|minh|em)|dang muon)\b',q):
        return False
    if re.search(r'\bdat cho\b',q) and re.search(r'\b(?:khac|gia han)\b',q):
        return False
    if re.search(r'\b(?:nho ban|muon (?:sach|tai lieu) ho|muon ho|bang the cua)\b',q):
        return False
    if _is_bare_document_lookup(q):
        return False
    if re.search(r'\bco (sach|cuon|quyen)\b',q) and re.search(r'\b(qua han|phi|'+PENALTY_WORD+r'|han tra|gia han)\b',q):
        return False
    if structured_book_query(question):
        return True
    if re.search(r'\bla (?:cuon|quyen|sach|tai lieu) nao(?: a)?$',q) and book_position(question) is not None:
        return False
    explicit=re.match(r'^'+_SEARCH_LEAD+_FIND_DOCUMENT+r'\b',q)
    if not explicit and re.search(r'\b(?:dem|mang) sach ve\b',q):
        return False
    if re.search(r'\b(?:'+_RESOURCE_NAMES+r')\b',q) and re.search(r'\b(nguon|truy cap|huong dan|khac nhau|dang lai|ban quyen)\b',q):
        return False
    if (
        _BARE_TITLE_START.match(q)
        and not _NON_BOOK_SERVICE.search(q)
        and not book_reference(question)
        and book_position(question) is None
        and not re.match(r'^(?:sach|tai lieu) (?:nay|do|ay|so|dien tu|truyen thong|giay|in)\b',q)
    ):
        return True
    if (
        re.search(r'\bcho (?:toi|minh|em|e) (?:xem|xin|biet|hoi|thong tin(?: chi tiet)?(?: ve| cua)?)(?: (?:vai|mot so|may|nhung|cac|0*[1-9][0-9]*))* '+_DOCUMENT_TYPES+r' .+',q)
        and not _NON_BOOK_SERVICE.search(q)
        and not re.search(r'\b(?:dang muon|da muon|giay phep)\b',q)
    ):
        return True
    if (
        re.search(r'\b(?:hoi|xem) (?:thong tin(?: chi tiet)?(?: ve| cua)? )?(?:mot )?(?:cuon|quyen)(?: sach)? .+',q)
        and not _NON_BOOK_SERVICE.search(q)
        and not re.search(r'\b(?:dang muon|da muon|giay phep)\b',q)
    ):
        return True
    if (
        re.match(r'^(?:cho|kiem|lay) (?:toi|minh|em|e) (?:xin )?(?:(?:vai|may|mot so|mot|[1-9]) )?(?:cuon |quyen )?(?:sach|giao trinh|tai lieu) (?:hoc|ve|day|on|tu hoc|luyen|nhap mon) .+',q)
        and not _NON_BOOK_SERVICE.search(q)
    ):
        return True
    if (
        re.search(r'\bco (?:giao trinh|tai lieu|luan van|khoa luan|bai giang|ebook)(?: nao)? .+',q)
        and not _NON_BOOK_SERVICE.search(q)
        and not re.search(r'\b(?:so|dien tu|truyen thong|giay|in)(?: khong)?(?: a)?$',q)
    ):
        return True
    return bool(re.search(r'\b('+_FIND_DOCUMENT+r'|co (?:sach|cuon|quyen) .+|sach ve|sach cua (?!toi\b|minh\b|em\b)|sach tuong tu|sach danh cho|(?:nen|muon|can) (?:doc )?'+_DOCUMENT_TYPES+r'|'+_DOCUMENT_TYPES+r' (?:nao|gi))\b',q)) and (bool(explicit) or not any(x in q for x in ('huong dan','cach tim','lam sao','nhu the nao','o dau','vao dau')))


_BOOK_ATTRIBUTES=(
        ('availability',r'con ban|con sach|co san|con khong|tinh trang|con muon|muon duoc|bao nhieu ban|so ban'),
        ('isbn',r'isbn'),
        ('shelf',r'o ke|ke nao|xep gia|ky hieu(?: xep gia| phan loai)?|ma xep gia|vi tri(?: ke)?'),
        ('publisher',r'nha xuat ban|nxb'),
        ('author',r'tac gia|ai viet|nguoi viet|cua ai'),
        ('year',r'(?<!nha )xuat ban|in nam (?:nao|may)|nam nao|(?<=tac gia va )nam'),
        ('format',r'(?:co phai|la|co) (?:(?:sach (?:in|giay)|ban in) hay (?:tai lieu so|ban so|ebook)|(?:tai lieu so|ban so|ebook) hay (?:sach (?:in|giay)|ban in)|sach (?:in|giay)|ban in|tai lieu so|ban so|ebook)(?: khong)?'),
        ('summary',r'noi ve gi|tom tat(?: ngan gon)?(?: noi dung)?|noi dung (?:la )?gi'),
        ('audience',r'danh cho ai|doi tuong doc'),
        ('citation',r'(?:tao |ghi |lay )?(?:trich dan|trich nguon)(?: (?:theo )?(?:kieu |chuan )?(?:apa|ieee))?'),
        ('link',r'link(?: sau| opac| bieu ghi| tai lieu| sach| goc)?|duong dan(?: goc| sau| bieu ghi| tai lieu| sach)?|url'),
)


_DEGREES = re.compile(
    r'^(?:(?:GS|PGS|TSKH|TS|PTS|Th\.?\s?S|KS|KTS|CN|GVCC|GVC|GV|NCS|NGƯT|NGND|VS|MTr|TTr|ĐT|Điện trưởng|Thuyền trưởng|Máy trưởng|MBA|PhD|Dr|Prof|Capt|Đ/C)(?=[\s.])\.?\s*)+', re.IGNORECASE)
_HELPER = re.compile(
    r'\((?:d|bd|hđ|h\.\s?đính|(?![^)]*(?:soạn|chủ biên))[^)]*(?:dịch|hiệu đính|vẽ tranh|giới thiệu|thẩm định)[^)]*)\)', re.IGNORECASE)


_SUPERVISOR = re.compile(r'GV(?:HD|PB)', re.IGNORECASE)


def citation_authors(raw):
    """The writers of a record, without degrees, roles, translators or thesis supervisors."""
    groups = [part.strip() for part in re.split(r'[;|]', unicodedata.normalize('NFC', raw or ''))]
    groups = [group for group in groups if group and not _SUPERVISOR.match(group)]

    def names(chosen):
        found = []
        for group in chosen:
            plain = re.sub(r'\s*\([^)]*\)', '', group).strip()
            parts = [part.strip() for part in plain.split(',') if re.search(r'\w', part)]
            found += parts if all(re.search(r'\s', part) for part in parts) else [plain]
        found = [_DEGREES.sub('', part) for part in found if not _SUPERVISOR.match(part)]
        found = [' '.join(re.sub(r'[\s,:]+$', '', part).split()).replace(' ,', ',') for part in found]
        return [name for name in found if name]

    return names([group for group in groups if not _HELPER.search(group)]) or names(groups)


def book_citations(book):
    """The same APA and IEEE text as frontend/src/utils/citations.js."""
    authors = citation_authors(book.get('author'))
    year = re.search(r'(?<!\d)(?:1[89]\d{2}|20\d{2})(?!\d)', str(book.get('year') or ''))
    title = re.sub(r' ([:;,.])(?= |$)', r'\1', ' '.join(unicodedata.normalize('NFC', book['title']).split()))
    url, library = book.get('url') or '', 'Thư viện Trường Đại học Giao thông Vận tải TP.HCM (UTH)'
    date = f'({year[0]})' if year else '(n.d.)'
    names = f"{', '.join(authors[:-1])} & {authors[-1]}" if len(authors) > 1 else ''.join(authors)
    apa = f'{names}. {date}. {title}. {library}. {url}' if names else f'{title}. {date}. {library}. {url}'
    ieee = [f"{', '.join(authors)}," if authors else '', f'"{title},"', f'{library} {year[0]}.' if year else f'{library}.', f'[Trực tuyến]. Địa chỉ: {url}' if url else '']
    return apa.strip(), ' '.join(part for part in ieee if part)


def book_attributes(question):
    q=normalize(question)
    return [attribute for attribute,pattern in _BOOK_ATTRIBUTES if re.search(r'\b(?:'+pattern+r')\b',q)]


def book_attribute(question):
    return next(iter(book_attributes(question)),None)


def _attribute_phrase(question, *, direct=False):
    q=normalize(question)
    attributes=book_attributes(q)
    if not attributes:
        return False
    if direct:
        if 'availability' in attributes:
            q=re.sub(r'\b(?:de muon(?: duoc)?|muon|co)\b',' ',q)
        if 'summary' in attributes:
            q=re.sub(r'\bthong tin(?: chi tiet)?\b',' ',q)
        q=re.sub(r'^(?:(?:hay|vui long|lam on) )?(?:ban )?(?:co the )?(?:cho (?:toi|minh|em|e) (?:biet|hoi)|(?:kiem tra|tra cuu|xem)(?: (?:giup|ho) (?:toi|minh|em|e))?(?: xem)?)\b','',q).strip()
    else:
        if 'availability' in attributes:
            q=re.sub(r'\bde muon(?: duoc)?\b',' ',q)
        q=re.sub(r'^(?:(?:hay|vui long|lam on) )?(?:ban )?(?:co the )?cho (?:toi|minh|em|e) (?:biet|hoi)\b','',q).strip()
    q=re.sub(r'\s+(?:duoc )?khong(?: a)?$','',q)
    q=re.sub(r'\s+thi sao$','',q)
    for _,pattern in _BOOK_ATTRIBUTES:
        q=re.sub(r'\b(?:'+pattern+r')\b',' ',q)
    if direct:
        q=re.sub(r'\b(?:cho (?:toi|minh|em|e) (?:biet|hoi)|(?:kiem tra|xem)(?: (?:giup|ho) (?:toi|minh|em|e))?|o dau|va|cung|voi|cua|co|bieu ghi|tai lieu|cuon sach|cuon|quyen|sach|mot|xin|chi|no|nay|do|ay|nam|la|ai|gi|nao|vay|the|con|nhi|a)\b',' ',q)
    else:
        q=re.sub(r'\b(?:cho (?:toi|minh|em|e) (?:biet|hoi)|o dau|va|cung|voi|cua|tai lieu|cuon sach|cuon|quyen|sach|no|nay|do|ay|nam|la|ai|gi|nao|vay|the|con|nhi|a)\b',' ',q)
    return not q.split()


_BOOK_POSITION = re.compile(
    r'\b(?:cuon|quyen|sach|tai lieu)(?: sach)? '
    r'(?:(?:thu|so) (nhat|mot|hai|ba|tu|bon|nam|\d{1,3})'
    r'|(dau tien|dau(?= (?:thi sao|do ai viet|tac gia|xuat ban|in nam|nam nao|noi ve|tom tat|noi dung|co |con |isbn|o ke|ke nao|xep gia|vi tri|nha xuat ban|danh cho|doi tuong|tinh trang|ddc|dewey)\b|$)))\b'
)


def book_reference(question, *, ordinal=False):
    if search_guidance(question) or is_borrowing_procedure(question):
        return False
    q=normalize(unquoted_text(question))
    if re.fullmatch(r'(?:cho (?:toi|minh|em|e) (?:xin )?)?(?:link|duong dan|url) (?:opac|thu vien(?: so)?|dspace|lic)(?: a)?', q):
        return False
    if ordinal:
        return _attribute_phrase(_BOOK_POSITION.sub('', q, count=1))
    return bool(book_attribute(q) and (
        re.search(r'\b(?:(?:cuon|quyen|sach|tai lieu)(?: sach)? (?:nay|do|ay)|no)\b',q) or
        _attribute_phrase(q)))


def book_position(question):
    match=_BOOK_POSITION.search(normalize(unquoted_text(question)))
    if not match:
        return None
    value=match[1] or match[2]
    return int(value) if value.isdigit() else {'dau':1,'dau tien':1,'nhat':1,'mot':1,'hai':2,'ba':3,'tu':4,'bon':4,'nam':5}[value]


def book_format_filter(question):
    q=normalize(question)
    match=re.fullmatch(r'(?:(?:con|vay) )?(ebook|tai lieu so|sach dien tu|loai giay|ban in|sach giay)'
                       r' (?:thi sao|(?:co |con |duoc )?khong)(?: a)?',q)
    if not match:
        match=re.fullmatch(r'(?:(?:con|vay) )?co (?:ban )?(ebook|tai lieu so|sach dien tu|ban in|sach giay)(?: khong)?(?: a)?',q)
    if match:
        return 'digital' if match[1] in ('ebook','tai lieu so','sach dien tu') else 'books'
    return None


def learning_level_followup(question):
    q=normalize(question)
    if re.fullmatch(r'(?:(?:vay|the) )?(?:(?:toi|minh|em) )?moi (?:bat dau )?hoc(?: (?:co (?:cuon|quyen|sach)(?: nao)? )?(?:co ban|nhap mon|tu dau)(?: khong)?)?(?: a)?',q):
        return 'cho người mới'
    if re.fullmatch(r'(?:(?:toi|minh|em) )?(?:muon )?hoc (?:co ban|tu dau|nang cao)(?: a)?',q):
        return 'nâng cao' if 'nang cao' in q else 'cho người mới'
    return ''


def book_followup(question):
    if unquoted_text(question)!=question or author_query(question):
        return False
    q=normalize(question)
    edition_followup = bool(
        extract_edition_year_followup(question)
        and not re.search(r'\b(?:cua|tac gia|tim sach|tim tai lieu|goi y)\b', q)
    )
    return bool(book_format_filter(question) or learning_level_followup(question) or edition_followup or book_position(question) is not None or book_reference(question) or re.search(r'^(co (?:cuon|quyen|sach)|cuon nao|sach nay|sach do|cuon nay|cuon do|tai lieu (?:nay|do)|noi ve gi|tom tat|noi dung|doi tuong doc|con khong|con ban|con sach|con muon|co san|danh cho|cho nguoi moi|nguoi moi|nang cao|tuong tu|tac gia|ai viet|nam xuat ban|xuat ban|isbn|o ke|co bao nhieu ban)',q) or re.fullmatch(_TOPIC_REFINEMENT,q)) and not any(x in q for x in ('huong dan','cach tim','nhu the nao'))


# "Có sách của Trần Đăng Hưng không?", "Trần Đăng Hưng viết sách gì?"
_WRITTEN=r'(?:nhung |cac |may |cuon |quyen )*'+_DOCUMENT_TYPES
_AUTHOR_ASKED=re.compile(
    r'(?:(?:o |trong )?thu vien (?:minh |uth )?)?(?:co|con)(?: ban)? '+_WRITTEN+r'(?: (?:nao|gi))?(?: khac)? cua (?P<owner>.+?)(?: (?:con )?(?:khong|ko|k|chua))?(?: (?:a|vay|ban|ad))?'
    r'|(?P<writer>.+?) (?:da |co )?viet '+_WRITTEN+r' (?:nao|gi)(?: (?:vay|the|a))?'
    r'|(?P<named>tac gia .+?) (?:co|viet|da viet) '+_WRITTEN+r'(?: (?:nao|gi))?(?: (?:khong|vay|a))?')
_NOT_AN_AUTHOR=re.compile(
    r'(?:(?:chuyen )?nganh|khoa|mon|hoc phan|linh vuc|thu vien|truong (?:minh|ta|nay|uth)|uth|nam \d+|co so \d|bo mon|lop|chuong trinh|'
    r'sinh vien|giang vien|giao vien|thay co|nguoi|chu de|de tai)\b'
    r'|(?:ai|toi|minh|em|ban|ho|no)$|.*\b(?:nay|kia|nao|tren|khac|vua roi)$')


def _asked_author(q):
    match=_AUTHOR_ASKED.fullmatch(q)
    if not match:
        return None
    name=match['owner'] or match['writer'] or match['named']
    called=name.startswith('tac gia ')
    name=name.removeprefix('tac gia ')
    # Without the word "tác giả", only something as long as a full name is one.
    if _NOT_AN_AUTHOR.match(name) or not called and not 2<=len(name.split())<=5:
        return None
    return name


def author_query(question):
    q=normalize_catalog(re.sub(r'\s+(?:nhé|nhe)[.!?]?\s*$','',question,flags=re.IGNORECASE))
    if asked:=_asked_author(q):
        return asked
    match=re.fullmatch(_SEARCH_LEAD+_BOOK_PREFIX+r' do (?:tac gia )?(.+) viet',q)
    if not match:
        match=re.fullmatch(_SEARCH_LEAD+_BOOK_PREFIX+r' (?:cua(?: tac gia)?|theo (?:ten )?(?:tac gia|nguoi viet)|tac gia) (.+?)(?: con (?:khong|ko|k))?',q)
        if match and _NOT_AN_AUTHOR.match(match[1]):
            return None
    return match[1] if match else None


def _single_quoted_span(question):
    match=re.search(_QUOTED_TEXT,question)
    if not match:
        return None
    if not re.search(_QUOTED_TEXT,question[match.end():]):
        return match.start(),match.end()
    if _MULTI_QUOTE_SPLIT.search(question):
        return None
    close_ch=_QUOTE_PAIRS.get(question[match.start()])
    if close_ch:
        last_close=question.rfind(close_ch)
        if last_close>match.start():
            return match.start(),last_close+1
    return match.start(),match.end()


def structured_book_query(question):
    span=_single_quoted_span(question)
    if span and not question[span[1]:].strip(' ?.!\t\r\n'):
        lead=normalize(question[:span[0]])
        if (re.fullmatch(_SEARCH_LEAD+_FIND_DOCUMENT,lead)
                or re.fullmatch(_SEARCH_LEAD+r'(?:(?:muon )?(?:xem|biet|hoi)|cho (?:toi|minh|em|e) (?:xem|biet|hoi)) thong tin(?: chi tiet)?(?: (?:ve|cua))? '+_DOCUMENT_TYPES,lead)):
            title=normalize_catalog(question[span[0]+1:span[1]-1])
            if title:
                return 'title',title
    author=author_query(question)
    if author and not re.match(_SEARCH_LEAD+_BOOK_PREFIX+r' cua (?!tac gia\b)',normalize_catalog(question)):
        return 'author',author
    match=re.fullmatch(_SEARCH_LEAD+r'(?:tim kiem|tim|tra cuu|kiem)(?: '+_DOCUMENT_TYPES+r')? theo '
                       r'(nhan de|(?:ten )?(?:tac gia|nguoi viet)|ten) (.+)',normalize_catalog(question))
    if match and not re.search(r'\b(?:nhu the nao|the nao|lam sao|ra sao|o dau)$',match[2]):
        return ('title' if match[1] in ('nhan de','ten') else 'author'),match[2]
    viewed=re.fullmatch(r'(?:(?:em|toi|minh) )?dang (?:xem|doc) (?:cuon(?: sach)?|quyen(?: sach)?|sach|tai lieu) (.+?) (?:trong|tren) danh muc(?: thu vien)?',normalize_catalog(question))
    if viewed:
        return 'title',viewed[1]
    return None


def direct_document_question(question):
    span=_single_quoted_span(question)
    if not span:
        return None
    prefix=normalize(question[:span[0]])
    suffix=normalize(question[span[1]:])
    title=normalize_catalog(question[span[0]+1:span[1]-1])
    if not title:
        return None
    attributes=book_attributes(prefix+' '+suffix)
    if attributes and _attribute_phrase(prefix+' '+suffix, direct=True):
        return attributes[0],title
    if re.fullmatch(r'tac gia(?: cua)?(?: tai lieu| sach| cuon sach)?',prefix) and suffix in ('','la ai'):
        return 'author',title
    if re.fullmatch(r'nam xuat ban(?: cua)?(?: tai lieu| sach| cuon sach)?',prefix) and suffix in ('','la gi'):
        return 'year',title
    if not suffix:
        if re.fullmatch(r'(?:tom tat|noi dung(?: cua)?)(?: tai lieu| sach| cuon sach)?',prefix):
            return 'summary',title
        if re.fullmatch(r'doi tuong doc(?: cua)?(?: tai lieu| sach| cuon sach)?',prefix):
            return 'audience',title
    if prefix in ('','tai lieu','sach','cuon sach'):
        if suffix in ('do ai viet','cua tac gia nao','tac gia la ai'):
            return 'author',title
        if suffix in ('xuat ban nam nao','nam xuat ban la gi'):
            return 'year',title
        if suffix in ('noi ve gi','co noi dung gi','noi dung la gi'):
            return 'summary',title
        if suffix=='danh cho ai':
            return 'audience',title
    return None


def direct_document_intent(question):
    """Return normalized text outside the single quoted title for direct attribute extraction."""
    span=_single_quoted_span(question)
    if not span:
        return normalize(unquoted_text(question))
    return normalize(question[:span[0]]+' '+question[span[1]:])


def edited_book_year_question(question):
    if unquoted_text(question)!=question:
        return None
    match=re.fullmatch(r'(?:(?:cuon(?: sach)?|sach|tai lieu) )?(.+?) do (.+?) chu bien '
                       r'(?:duoc )?(?:xuat ban|in) nam (?:nao|may)(?: (?:a|nhi))?',normalize_catalog(question))
    return match.groups() if match else None


def explicit_metadata_lookups(question):
    # shortcut: recover separate author/year clauses only; broaden after evaluating mixed intents.
    boundaries=[0,*question_clause_ends(question),len(question)]
    lookups={}
    for start,end in pairwise(boundaries):
        clause=re.sub(r'^\s*(?:sau đó|sau do)\s+','',question[start:end],flags=re.IGNORECASE).strip()
        direct=direct_document_question(clause)
        attributes=book_attributes(unquoted_text(clause))
        if direct and attributes and set(attributes)<={'author','year'}:
            key=('title',direct[1])
        else:
            editor=re.fullmatch(r'(?:hay )?cho (?:toi|minh|em) (?:biet )?tac gia va nam(?: xuat ban)? cua (?:cuon(?: sach)?|sach|tai lieu) do (.+?) chu bien',normalize_catalog(clause))
            if not editor:
                continue
            key=('author',editor[1]+' chu bien')
            attributes=['author','year']
        if len(key[1])<=200:
            lookups.setdefault(key,set()).update(attributes)
    return lookups


def search_correction(question):
    question=repair_search_spacing(question)
    prefix=re.match(
        r'^\s*(?:(?:mình|minh|tôi|toi|em|e)\s+)?'
        r'(?:ý tôi là|y toi la|ý mình là|y minh la|hỏi nhầm|hoi nham|'
        r'đính chính(?:\s+(?:lại|lai|ngay sau đó|ngay sau do))?|dinh chinh(?:\s+(?:lai|ngay sau do))?|'
        r'sửa lại|sua lai|không phải (?:cuốn|quyển|sách|bản) (?:đó|này|ấy)|khong phai (?:cuon|quyen|sach|ban) (?:do|nay|ay)|'
        r'không,|khong,)\s*[,;:]?\s*',
        question,
        re.IGNORECASE,
    )
    corrected=question[prefix.end():] if prefix else question
    return corrected if prefix and is_book_request(corrected) else question


# "Cho em xin cuốn X với ạ" asks for X. Typed accents keep "vitamin A" and "điện ạ" apart.
_POLITE_END=re.compile(r'(?:\s+(?:với|nhé|nha|giúp|hộ|đi|ạ|nhá|nghen))+(?:\s+(?:ad|mình|em|bạn|thư viện))?\s*[.!?]*\s*$',re.IGNORECASE)


def book_query(question):
    question=search_correction(question)
    polite=_POLITE_END.search(question,max(0,len(question)-80))
    question=question[:polite.start()] or question if polite else question
    structured=structured_book_query(question)
    if structured:
        return structured[1]
    author=author_query(question)
    if author:
        return author
    if re.match(_SEARCH_LEAD+_FIND_DOCUMENT,normalize(question)):
        question=re.split(r'[,;]\s*(?:và |va )?(?=(?:tóm tắt|tom tat)\b)',question,maxsplit=1,flags=re.IGNORECASE)[0]
    q=normalize_catalog(question)
    if re.match(_SEARCH_LEAD+_FIND_DOCUMENT,normalize(question)):
        q=re.split(r'\b(?:giup (?:toi|minh|em|e) (?:xac dinh|cho biet)|ban ghi (?:thu vien )?ghi)\b',q,maxsplit=1)[0]
        q=re.sub(r'\b(?:hinh nhu ten co chu|bang|voi|chu bien)\b',' ',q)
    q=re.sub(r'^(?:(?:xin )?chao|hello|hi|hey)(?: (?:ban|tro ly|chatbot|ad|thu vien))?\s+','',q)
    q=re.sub(r'^(?:hay|vui long|lam on|giup (?:toi|minh|em|e)|cho (?:toi|minh|em|e) (?:xin )?hoi)\s+','',q)
    q=re.sub(r'^cho (?:toi|minh|em|e) (?:xem|xin)(?: (?:vai|mot so|may|nhung|cac|0*[1-9][0-9]*))* '+_DOCUMENT_TYPES+r'\b','',q).strip()
    q=re.sub(r'\b(?:muon|can|nen) muon\b','muon',q)
    q=re.sub(r'^(?:(?:thu vien|truong|uth|ben|kho|website|web|ban|minh|ad|oi|nay|hien|dang) )+(?=(?:co|con) (?:ebook|'+_DOCUMENT_TYPES+r')\b)','',q)
    interrogative=bool(re.match(r'^co (?:ebook|'+_DOCUMENT_TYPES+r')\b',q))
    wrapper=r'(?:(?:toi|minh|em|e|ban) )?(?:'+_FIND_DOCUMENT+r'|(?:(?:co|(?:nen|muon|can)(?: doc)?) )?(?:ebook|'+_DOCUMENT_TYPES+r')(?: (?:nao|gi))?)'
    q=re.sub(r'^'+wrapper+r'\b','',q,count=1).strip()
    # "Vệ sinh lao động" folds to the same letters as "về sinh lao động".
    about='ve|' if question.isascii() or re.search(r'\b(?:về|ve)\b',unicodedata.normalize('NFC',question),re.IGNORECASE) else ''
    q=re.sub(r'^(?:'+about+r'(?:noi|viet|ban) ve|lien quan (?:den|toi)|tuong tu|theo chu de|theo ten)\b','',q)
    q=re.sub(r'\bco '+_DOCUMENT_TYPES+r' (?:nao|gi)\b',' ',q)
    q=re.sub(r'\b(?:nen|can) doc '+_DOCUMENT_TYPES+r'(?: (?:gi|nao))?$','',q)
    q=re.split(r'\b(?:con muon|muon duoc|con ban|con sach|co san|bao nhieu ban|tinh trang)\b',q,maxsplit=1)[0]
    if interrogative:
        q=re.sub(r'^giup (?:toi|minh|em|e|ban) (?:hieu )?','',q)
        q=re.sub(r'\b(?:khong)(?: (?:a|nhi|ban|ad))?$','',q)
    else:
        q=re.sub(r'\bco khong(?: (?:a|nhi|ban|ad))?$','',q)
    q=re.sub(r'\s+(?:thi )?(?:tim|tra cuu) (?:sao|the nao|nhu the nao|o dau)$','',q).strip() or q
    q=re.sub(r'\s+(?:(?<!con )voi|nhe|nha)$','',q).strip() or q
    if re.match(_SEARCH_LEAD+_FIND_DOCUMENT,normalize(question)):
        trimmed=re.sub(r'\b(?:giup (?:toi|minh|em|e)(?: voi| nhe)?|tren opac|tai thu vien)$','',q).strip()
        q=trimmed or q
    return ' '.join(q.split())


def smart_catalog_search(state, question, kind):
    from .recommendations import TEACHING, recommendation_topic

    question=search_correction(question)
    guidance=bool(search_guidance(question) or is_borrowing_procedure(question))
    field,query='all',''
    learning_goal=False
    if not guidance:
        structured=structured_book_query(question)
        author=author_query(question) if not structured else None
        field,query=structured or (('author',author) if author else ('all',book_query(question)))
        learning=re.match(r'^(?:(?:toi|minh|em) )?((?:muon hoc|can hoc|moi hoc|tu hoc|dang hoc)\b.*)$',normalize_catalog(question))
        if field=='all' and learning:
            query=recommendation_topic(learning[1])[0]
            learning_goal=bool(query)
        elif field=='all' and query==normalize_catalog(question):
            query=question
    if not guidance and field == 'all':
        query = warehouse_description(question) or query
    rows,semantic_status=search_books_with_status(state,query,kind,field) if query else ([],None)
    if learning_goal:
        teaching=re.compile(r'\b(?:'+TEACHING+r'|cam nang|so tay|handbook)\b')
        rows.sort(key=lambda row:not teaching.search(normalize(row['title'])))
    if field=='all' and rows:
        phrase=re.compile(r'(?<![\w+#])'+re.escape(normalize_catalog(query))+r'(?![\w+#])')
        for row in rows:
            marc=row.get('marc',{})
            match=next((key for key in ('subjects','summary') if marc.get(key) and
                        phrase.search(_normalized_metadata(marc[key]))),None)
            if match:
                row['marc_match']=match
    titles=[]
    for row in rows:
        title=row['title']
        if len(title)<=200 and title not in titles:
            titles.append(title)
            if len(titles)==3:
                break
    keywords={}
    normalized_query=normalize_catalog(query)
    for row in rows[:3]:
        for term in (row.get('marc',{}).get('subjects','')+';'+row['subjects']).split(';'):
            term=re.sub(r'^(?:TV|TA)\s+','',term.strip())
            key=normalize_catalog(term)
            if len(key.split())>=2 and len(term)<=80 and key not in (normalized_query,'tieng viet','tieng anh'):
                keywords.setdefault(key,term)
    return rows, {'interpretation':{'field':field,'query':query},'guidance':guidance,
                  'learning_goal':learning_goal,'suggested_titles':titles,'suggested_keywords':list(keywords.values())[:3],
                  **({'semantic_status':semantic_status} if semantic_status else {})}


def contextual_question(question,history):
    q=normalize(question)
    if search_guidance(question):
        return question
    level=learning_level_followup(question)
    new_topic=re.search(r'^co (?:cuon|quyen|sach) nao (?:.*\bve |hoc (?!co ban\b|nhap mon\b|nang cao\b|tu dau\b|khong\b))\S+',q)
    if not level and is_book_request(question) and (not re.search(r'^co (?:cuon|quyen|sach) (?:nao|do|nay)\b',q) or new_topic):
        return question
    if not book_followup(question):
        return question
    attribute=book_attribute(question)
    refinement=re.fullmatch(_TOPIC_REFINEMENT,q)
    suffix='' if attribute or book_format_filter(question) else ' '+(level or question)
    for turn in reversed(history or []):
        if turn.get('context_query'):
            if refinement:
                return 'Gợi ý sách '+refinement[1]
            context=turn['context_query']
            return (context if is_book_request(context) else 'Tìm sách về '+context)+suffix
        if turn['role']=='user':
            if level and learning_level_followup(turn['content']):
                continue
            direct=direct_document_question(turn['content'])
            if direct:
                if refinement:
                    return 'Gợi ý sách '+refinement[1]
                return ('Tìm theo nhan đề ' if attribute else 'Tìm sách ')+direct[1]+suffix
            if is_book_request(turn['content']):
                if refinement:
                    return 'Gợi ý sách '+refinement[1]
                if level:
                    from .recommendations import recommendation_topic
                    topic,_=recommendation_topic(turn['content'])
                    if not topic and book_followup(turn['content']):
                        continue
                    return 'Gợi ý sách '+topic+suffix
                return turn['content']+suffix
            if not book_followup(turn['content']):
                break
    return question


def selected_title(history):
    for turn in reversed(history or []):
        if turn['role']!='user':
            continue
        direct=direct_document_question(turn['content'])
        if direct:
            return direct[1]
        if is_book_request(turn['content']):
            structured=structured_book_query(turn['content'])
            if structured:
                return structured[1] if structured[0]=='title' else ''
            match=re.fullmatch(_BOOK_PREFIX+r' (.+)',normalize_catalog(turn['content']))
            return match[1] if match else ''
        if not book_followup(turn['content']):
            break
    return ''


_OPAC_URL_ITEM_ID = re.compile(r'[?&]intItemId=(\d{1,8})(?=$|[^0-9])', re.IGNORECASE)
_OPAC_STUDENT_ID_GUARD = re.compile(
    r'\b(?:mssv|ma so sinh vien|ma sinh vien|ma the|ma ban doc|sinh vien ma(?: so)?)\b'
)
_OPAC_TEXT_ITEM_ID = re.compile(
    r'(?:\b(?:ma|id)(?: so)?(?: opac| bieu ghi| tai lieu| sach| cuon)?(?: la)? (\d{1,7})\b'
    r'|\b(?:opac|bieu ghi|intitemid)(?: ma| so| id)? (\d{1,7})\b)'
)
_OPAC_EXPLICIT_TEXT_ID = re.compile(
    r'(?:\b(?:ma|id)(?: so)? (?:opac|bieu ghi|tai lieu|sach|cuon)(?: la)? (\d{1,7})\b'
    r'|\b(?:opac|bieu ghi|intitemid)(?: ma| so| id)? (\d{1,7})\b)'
)
_OPAC_NON_ITEM_BEFORE = re.compile(
    r'\b(?:xep gia|ddc|dewey|isbn|phong|tang|lau|co so|cs|ngay|thang|tuan|gio|phut|'
    r'so dien thoai|sdt|hotline|otp|pin|xac nhan|de tai|lop|mon|hoc phan|truong|nganh|'
    r'khoa|buu chinh|zip|the|khoan|phieu|don|mat khau|pass|vach)$'
)


_OPAC_BARE_MA_RE = re.compile(r'^ma \d{1,7}$')
_OPAC_MA_AFTER_STOP = re.compile(
    r'^(?:ngay|thang|nam|trang|nguoi|tac gia|cuon|quyen|chuong|xuat ban)\b'
)


def _opac_id_norm(question):
    nfc = unicodedata.normalize('NFC', question)
    # Keep accented "mã" distinct from "mà" (conjunction) and require tilde when input uses diacritics.
    tagged = re.sub(r'\b(?!mã\b)m[àáảạ]\b', ' noncodetoken ', nfc, flags=re.IGNORECASE)
    if any(ord(c) > 127 and c.isalpha() for c in nfc):
        tagged = re.sub(r'\bma\b', ' noncodetoken ', tagged, flags=re.IGNORECASE)
    return normalize(tagged)


def book_opac_id(book):
    url = (book.get('url') or book.get('source_url') or '').strip()
    match = _OPAC_URL_ITEM_ID.search(url)
    return match[1] if match else ''


def extract_opac_item_id(question):
    """Extract an explicit OPAC intItemId from URL or phrasing like 'mã OPAC 8542', 'mã 8542', 'OPAC 27044'."""
    if not question or len(question) > 600:
        return None
    url_match = _OPAC_URL_ITEM_ID.search(question)
    if url_match:
        return url_match[1]
    q = _opac_id_norm(question)
    if _OPAC_STUDENT_ID_GUARD.search(q):
        return None
    for match in _OPAC_TEXT_ITEM_ID.finditer(q):
        prefix = q[:match.start()].strip()
        if _OPAC_NON_ITEM_BEFORE.search(prefix):
            continue
        suffix = q[match.end():].strip()
        if _OPAC_BARE_MA_RE.fullmatch(match[0]) and _OPAC_MA_AFTER_STOP.match(suffix):
            continue
        code = match[1] or match[2]
        if code and not (len(code) == 1 and int(code) <= 5 and re.search(r'\b(?:cuon|quyen|sach|tai lieu) (?:so )?' + code + r'\b', q)):
            return code
    return None


def has_explicit_opac_cue(question):
    """Return True when the OPAC ID wording unambiguously targets a catalog record."""
    if not question:
        return False
    if _OPAC_URL_ITEM_ID.search(question):
        return True
    q = _opac_id_norm(question)
    return bool(
        _OPAC_EXPLICIT_TEXT_ID.search(q)
        or (
            extract_opac_item_id(question)
            and re.search(r'\b(?:opac|bieu ghi|cuon|quyen|sach|giao trinh|tai lieu|an ban|ban \d{4}|nxb|nha xuat ban|ky hieu|xep gia|ddc|tac gia|dinh chinh)\b', q)
        )
    )


def lookup_book_by_opac_id(db_factory, item_id):
    code = str(item_id or '').strip()
    if not code.isdigit():
        return None
    exact_re = re.compile(rf'(?:[?&])intItemId={re.escape(code)}(?:[&#]|$)', re.IGNORECASE)
    with db_factory() as db:
        rows = db.execute(
            "SELECT id, source_url FROM books WHERE published=TRUE "
            "AND source_url LIKE 'https://opacthuvien.ut.edu.vn/opac/%' "
            "AND (source_url LIKE ? OR source_url LIKE ? OR source_url LIKE ?) "
            "ORDER BY id LIMIT 15",
            (f'%intItemId={code}', f'%intItemId={code}&%', f'%intItemId={code}#%'),
        ).fetchall()
    for row in rows:
        if exact_re.search(row['source_url'] or ''):
            return public_book(db_factory, row['id'])
    return None


def find_sibling_editions(db_factory, book, *, year=None):
    """Find published editions sharing the same normalized main title (and author when available)."""
    if not book:
        return []
    main_title = normalize_catalog((book.get('title') or '').partition(':')[0])
    if not main_title:
        return []
    candidates = search_local(db_factory, main_title, field='title', fuzzy=False)
    author_norm = normalize((book.get('author') or '').split(';')[0])
    siblings = []
    for cand in candidates:
        cand_main = normalize_catalog((cand.get('title') or '').partition(':')[0])
        if cand_main != main_title:
            continue
        if author_norm and author_norm not in normalize(cand.get('author') or ''):
            continue
        if year and (cand.get('year') or '').strip() != str(year):
            continue
        siblings.append(cand)
    siblings.sort(key=lambda b: (-(int(b['year']) if (b.get('year') or '').isdigit() else 0), b['id']))
    return siblings


_EDITION_YEAR_FOLLOWUP = re.compile(
    r'\b(?:(?:dung |chinh xac |chi |rieng |lay |xem |chon |doi sang |chuyen sang |sang |qua |can |hoi tiep |hoi )?'
    r'(?:an ban|ban)(?: nam)?|nam)\s+((?:19[5-9]\d|20[0-3]\d))\b'
)
_YEAR_RANGE_GUARD = re.compile(r'\b(?:tu|sau|truoc|den) (?:nam )?(?:19|20)\d\d\b')
_YEAR_IN_NORM = re.compile(
    r'\b(?:nam|ban(?: nam)?|an ban(?: nam)?|xuat ban(?: nam)?|in nam)\s+((?:19[5-9]\d|20[0-3]\d))\b'
)
_YEAR_AFTER_PUNCT = re.compile(
    r'(?:[,;(]\s*(?:nam\s+)?)((?:19[5-9]\d|20[0-3]\d))(?=$|[^0-9])',
    re.IGNORECASE,
)


def extract_edition_year_followup(question):
    """Extract a target edition year when user selects or switches editions (e.g. 'bản 2008', 'đổi sang bản 2001')."""
    if not question or len(question) > 600:
        return None
    q = normalize(unquoted_text(question))
    if _YEAR_RANGE_GUARD.search(q):
        return None
    matches = list(_EDITION_YEAR_FOLLOWUP.finditer(q))
    if not matches:
        return None
    return matches[-1][1]


# Preserve the affirmative side of spoken edition corrections without treating
# contrast words as a title or changing the general title/author exclusion parser.
_RAW_EDITION_LABEL = r'(?:(?:ấn\s+bản|an\s+ban|bản|ban)(?:\s+(?:năm|nam))?|năm|nam)'
_RAW_EDITION_YEAR = r'(?:19[5-9]\d|20[0-3]\d)'
_RAW_EDITION_REJECTION = r'(?:không\s+phải|khong\s+phai|không\s+lấy|khong\s+lay|đừng\s+lấy|dung\s+lay)'
_CONTRASTED_EDITION_REJECTION = re.compile(
    rf'(?:{_QUOTED_TEXT})|(?<!\w)(?:'
    rf'(?:chứ|chu)\s+{_RAW_EDITION_REJECTION}\s+{_RAW_EDITION_LABEL}\s+'
    rf'(?P<after_chu>{_RAW_EDITION_YEAR})\b(?:\s+(?:đâu|dau|nhé|nhe|ạ|a)\b)?(?=\s*(?:[,;.?!]|$))'
    rf'|{_RAW_EDITION_REJECTION}\s+{_RAW_EDITION_LABEL}\s+(?P<before_ma>{_RAW_EDITION_YEAR})\b'
    rf'\s+(?:mà\s+là|ma\s+la)(?=\s+{_RAW_EDITION_LABEL}\s+{_RAW_EDITION_YEAR}\b))',
    re.IGNORECASE,
)

_EXCLUSION_CLAUSE = re.compile(
    r'(?:^|[,;.\s])\s*(?:nhưng\s+|nhung\s+)?'
    r'(?:không\s+phải|khong\s+phai|không\s+lấy|khong\s+lay|đừng\s+lấy|dung\s+lay|'
    r'ngoại\s+trừ|ngoai\s+tru|loại\s+trừ|loai\s+tru|không\s+tính|khong\s+tinh)\s+'
    r'(?:cuốn\s+|quyển\s+|quyen\s+|sách\s+|sach\s+|bản\s+|ban\s+|tài\s+liệu\s+|tai\s+lieu\s+)?'
    r'([^\n,;.?]{1,60}?)'
    r'(?=\s*(?:[,;.?]|$|\bmình\b|\bminh\b|\btôi\b|\btoi\b|\bem\b|\bcần\b|\bcan\b|\bchỉ\b|\bchi\b|\bxin\b|\bcho\b))',
    re.IGNORECASE,
)
_IGNORED_EXCLUSIONS = frozenset({
    'nay', 'do', 'ay', 'the', 'vay', 'dau', 'nhe', 'nha', 'nua', 'a', 'nay dau', 'do dau',
    'dat phong', 'dat cho', 'dang ky phong',
})
_GENERIC_LEVEL_OR_TYPE_EXCLUSIONS = frozenset({
    'nang cao', 'co ban', 'nhap mon', 'chuyen sau', 'dai cuong',
    'giao trinh', 'luan van', 'luan an', 'khoa luan', 'do an', 'bai giang',
    'ebook', 'tai lieu so', 'sach dien tu', 'sach in', 'sach giay', 'ban in',
})
_CORRECTION_CUE = re.compile(
    r'\b(?:dinh chinh|doi sang|chuyen sang|sua lai|y minh la|y toi la|hoi nham|xin loi)\b'
    r'|^\s*khong phai\b'
    r'|\bkhong phai (?:cuon|quyen|sach|ban|cai|nay|do|ay|the|vay)\b'
)
_BROAD_RECOM_OR_EBOOK = re.compile(
    r'^(?:(?:toi|minh|em|e) )?(?:(?:hay|vui long|lam on) )?'
    r'(?:goi y|de xuat|tu van|tim(?: kiem)? (?:cho (?:toi|minh|em|e) )?(?:ebook|sach dien tu|tai lieu so))\b'
)
_AUTHOR_STOP_WORDS = frozenset({
    'toi', 'minh', 'em', 'ban', 'thu vien', 'uth', 'truong', 'nha xuat ban', 'nxb',
    'sach', 'cuon', 'cuon nay', 'cuon do', 'tai lieu', 'khoa', 'nganh', 'sinh vien',
    'nguoi moi', 'cac ban', 'ai', 'tac gia nao', 'opac', 'dspace', 'lic', 'he thong',
    'ban doc', 'nha truong', 'phong doc', 'phong hoc nhom', 'viet nam', 'toan cau',
    'ky hieu', 'xep gia', 'ma xep gia', 'ky hieu xep gia', 'duong dan', 'thong tin',
    'chi tiet', 'link sau', 'link opac', 'bieu ghi', 'dinh chinh', 'xin loi', 'chi xin',
    'chua neu nam', 'ngay sau do', 'neu ro', 'chi xin link', 'xin link', 'ma opac',
    'lap trinh', 'ngon ngu', 'giao trinh', 'o to', 'nhien lieu', 'nang luong',
    'so nguoi', 'thoi luong', 'dat truoc', 'phong hoc', 'hoc nhom', 'lien thu vien',
    'kieu gi', 'in nam may', 'in nam nao', 'nam nao', 'truong nam', 'truong uth',
    'truong dai hoc', 'truong hoc', 'truong minh', 'may tinh', 'ban ghi',
})
_AUTHOR_FIRST_WORD_STOP = frozenset({
    'authorcue', 'la', 'co', 'de', 've', 'o', 'tai', 'trong', 'cho', 'nam', 'ban', 'cuon', 'quyen',
    'sach', 'xin', 'chi', 'khong', 'nhung', 'dung', 'lay', 'xem', 'hoi', 'tim', 'can',
    'muon', 'ma', 'nxb', 'nha', 'ky', 'xep', 'link', 'duong', 'url', 'thong', 'giao',
    'ngon', 'lap', 'so', 'thoi', 'dat', 'quy', 'dinh', 'sua', 'doi', 'chuyen', 'sang',
    'neu', 'chua', 'duoc', 'mang', 'laptop', 'the', 'va', 'hoac', 'nguon', 'opac',
    'bieu', 'an', 'mot', 'hai', 'ba', 'vai', 'cac', 'vua', 'moi', 'ngay', 'tiep',
    'chinh', 'xac', 'rieng', 'toi', 'minh', 'em', 'hay', 'vui', 'lam', 'them', 'biet',
    'con', 'noi', 'tom', 'tat', 'muc', 'du', 'tuong', 'thu', 'dau', 'cuoi', 'sau', 'truoc',
    'ai', 'gi', 'nao', 'may', 'sao', 'in', 'kieu', 'theo', 'hinh', 'nhu', 'kem', 'bang', 'dien',
})
_ACADEMIC_TITLE_RE = re.compile(r'\b(?:pgs|gs|ts|ths|ks|cn|chu bien|bien soan|dong chu bien)\b')
_RAW_AUTHOR_DO_RE = re.compile(
    r'\bdo(?=\s+[A-ZÀ-Ỹa-zà-ỹ. ]{3,80}\s+(?:viết|viet|chủ\s+biên|chu\s+bien|biên\s+soạn|bien\s+soan|sáng\s+tác|sang\s+tac)\b)',
    re.IGNORECASE,
)
_RAW_AUTHOR_BOUNDARY_RE = re.compile(
    r'\b(?:viết|chủ\s+biên|biên\s+soạn|đồng\s+chủ\s+biên|sáng\s+tác|dịch\s+giả|hiệu\s+đính)\b',
    re.IGNORECASE,
)
_TRAILING_AUTHOR_SPLIT = re.compile(r'\s*(?:,|;|\bva\b)\s*')
_BOOK_QUERY_STOP_PHRASES = (
    'cho toi xin', 'cho minh xin', 'cho em xin', 'cho e xin',
    'cho toi xem', 'cho minh xem', 'cho em xem', 'cho e xem',
    'cho toi biet', 'cho minh biet', 'cho em biet', 'cho e biet',
    'cho toi hoi', 'cho minh hoi', 'cho em hoi', 'cho e hoi',
    'cho toi', 'cho minh', 'cho em', 'cho e',
    'xin thong tin chi tiet', 'thong tin chi tiet', 'thong tin', 'chi tiet',
    'nha xuat ban', 'ky hieu xep gia', 'ky hieu phan loai', 'ky hieu',
    'ma xep gia', 'xep gia', 'chi so phan loai', 'vi tri ke',
    'link sau cua bieu ghi', 'link sau bieu ghi', 'link sau', 'link opac',
    'link bieu ghi', 'link tai lieu', 'link sach', 'link goc',
    'duong dan goc', 'duong dan sau', 'duong dan bieu ghi', 'duong dan',
    'dinh chinh ngay sau do', 'dinh chinh lai', 'dinh chinh',
    'ngay sau do', 'sau do', 'chua neu nam', 'noi ro', 'neu ro', 'neu ten',
    'chinh xac', 'chi xin', 'chi lay', 'chi xem', 'chi hoi',
    'xin loi', 'sua lai', 'vui long', 'lam on', 'tra cuu', 'tim kiem',
    'doi sang', 'chuyen sang', 'hoi tiep', 'hoi lai', 'xem tiep', 'xem lai',
    'cuon sach', 'quyen sach', 'tai lieu', 'bieu ghi', 'tac gia',
    'chu bien', 'bien soan', 'xuat ban', 'an ban', 'mot cuon', 'mot quyen',
    'toi can', 'minh can', 'em can', 'e can',
    'toi muon', 'minh muon', 'em muon', 'e muon',
    'toi tim', 'minh tim', 'em tim', 'e tim',
    'toi hoi', 'minh hoi', 'em hoi', 'e hoi',
    'la gi', 'la ai', 'o dau', 'thi sao', 'duoc khong', 'co khong',
)
_BOOK_QUERY_STOP_PHRASE_RE = re.compile(
    r'\b(?:' + '|'.join(re.escape(p) for p in _BOOK_QUERY_STOP_PHRASES) + r')\b'
)
_TITLE_EDGE_WORDS = frozenset({
    'hay', 'tim', 'kiem', 'hoi', 'xem', 'can', 'lay', 'muon', 'cho', 'xin', 'va',
    'mot', 'vai', 'cac', 'nhung', 'cua', 've', 'tiep', 'lai', 'ngay', 'cuon',
    'quyen', 'sach', 'dung', 'chi', 'rieng', 'sang', 'doi', 'chuyen', 'con',
    'vay', 'da', 'a', 'nhe', 'nha', 'voi', 'giup', 'ho', 'di', 'thoi', 'nxb',
    'link', 'url', 'opac', 'ban', 'thi', 'toi', 'minh', 'em', 'e', 'ma',
    'khong', 'phai', 'nay', 'ay', 'ddc', 'dewey', 'isbn', 'co', 'la',
    'theo', 'nao', 'may', 'in', 'edgeviettoken', 'edgenamtoken',
})
_TITLE_STOP_ONLY = frozenset({
    'cuon', 'quyen', 'sach', 'giao trinh', 'ban', 'nam', 'link', 'nxb', 'ma', 'opac',
})
_TRAILING_UNACCENTED_ROLE_RE = re.compile(r'\s+(?:viet|sang tac|dich gia|hieu dinh)$')


def _clean_author_parts(raw_segment, *, strip_unaccented_role=True):
    cleaned = _ACADEMIC_TITLE_RE.sub(' ', raw_segment)
    parts = []
    for part in _TRAILING_AUTHOR_SPLIT.split(cleaned):
        name = ' '.join(part.split()).strip()
        if strip_unaccented_role:
            name = _TRAILING_UNACCENTED_ROLE_RE.sub('', name).strip()
        words = name.split()
        if not (2 <= len(words) <= 5):
            continue
        if name in _AUTHOR_STOP_WORDS or any(w.isdigit() or not w.isalpha() for w in words):
            continue
        if words[0] in _AUTHOR_FIRST_WORD_STOP:
            continue
        if any(w in ('authorcue', 'nxb', 'link', 'url', 'opac', 'isbn', 'ddc', 'dewey', 'laptop', 'phong', 'sach', 'cuon', 'quyen', 'khong', 'duoc', 'muon', 'gi', 'nao', 'may', 'ai', 'sao') for w in words):
            continue
        if any(phrase in name for phrase in ('tai lieu', 'noi dung', 'tom tat', 'doi tuong', 'bieu ghi', 'dau tien', 'thu hai', 'thu nhat', 'thu ba', 'thu vien', 'may tinh', 'ban ghi', 'hinh nhu', 'la ai', 'la gi', 'o dau', 'in nam', 'kieu gi')):
            continue
        parts.append(name)
    return parts


def _strip_title_edges(words):
    start = 0
    end = len(words)
    while start < end and words[start] in _TITLE_EDGE_WORDS:
        start += 1
    while end > start and words[end - 1] in _TITLE_EDGE_WORDS:
        end -= 1
    return ' '.join(words[start:end])


def _extract_year(cleaned_raw, q_norm):
    if _YEAR_RANGE_GUARD.search(q_norm):
        return None
    norm_matches = list(_YEAR_IN_NORM.finditer(q_norm))
    if norm_matches:
        return norm_matches[-1][1]
    for match in reversed(list(_YEAR_AFTER_PUNCT.finditer(cleaned_raw))):
        before = normalize(cleaned_raw[:match.start()])
        if re.search(r'\b(?:ma|opac|id|bieu ghi|so|mssv|tu|sau|truoc|den)$', before):
            continue
        return match[1]
    return None


def parse_book_criteria(question):
    """Extract structured book criteria: title_hint, authors, maybe_authors, year, exclude_terms, is_correction."""
    empty = {
        'title_hint': '',
        'quoted_title': '',
        'authors': [],
        'maybe_authors': [],
        'year': None,
        'exclude_terms': [],
        'is_correction': False,
        'has_book_cue': False,
        'has_concrete': False,
        'cleaned_question': question or '',
    }
    if not question or len(question) > 600:
        return empty
    raw = unicodedata.normalize('NFC', repair_search_spacing(question))
    has_diacritics = any(ord(c) > 127 and c.isalpha() for c in raw)
    exclude_terms = []

    def _collect_exclusion(match):
        val = normalize_catalog(match[1])
        val = re.sub(r'\b(?:do|nay|ay|nha|nhe|a|dau)$', '', val).strip()
        if val and val not in _IGNORED_EXCLUSIONS and val not in exclude_terms:
            exclude_terms.append(val)
        return ' '

    def _collect_edition_rejection(match):
        year = match['after_chu'] or match['before_ma']
        if not year:
            return match[0]  # Preserve a quoted title.
        if year not in exclude_terms:
            exclude_terms.append(year)
        return ' '

    cleaned_raw = _CONTRASTED_EDITION_REJECTION.sub(_collect_edition_rejection, raw)
    cleaned_raw = _EXCLUSION_CLAUSE.sub(_collect_exclusion, cleaned_raw)
    q_norm = normalize(cleaned_raw)
    raw_norm = normalize(raw)
    is_correction = bool(_CORRECTION_CUE.search(raw_norm))

    year = _extract_year(cleaned_raw, q_norm)

    span = _single_quoted_span(cleaned_raw)
    quoted_title = normalize_catalog(cleaned_raw[span[0] + 1:span[1] - 1]) if span else ''
    outside_raw = (cleaned_raw[:span[0]] + ' , ' + cleaned_raw[span[1]:]) if span else cleaned_raw

    authors = []
    # Preserve Vietnamese diacritics before accent-folding so "Trần Việt Dũng" != "viết" and "sau đó" != "do".
    author_scan = re.sub(r'(?<!https)(?<!http):+', ' ; ', outside_raw)
    # "Sách của ngành logistics" names a field of study, not a writer.
    author_scan = re.sub(r'\b(?:của|cua)\s+(?=(?:chuyên\s+|chuyen\s+)?(?:ngành|nganh|môn|mon|khoa|lĩnh\s+vực|linh\s+vuc)\b)', ' ', author_scan, flags=re.IGNORECASE)
    author_scan = re.sub(r'\b(?:nằm\s+ở|ở\s+đâu|kiểu\s+gì|in\s+năm|trường\s+(?:uth|đại\s+học|học|mình|nằm)|thư\s+viện|thu\s+vien)\b', ' ; ', author_scan, flags=re.IGNORECASE)
    author_scan = _RAW_AUTHOR_DO_RE.sub(' AUTHORCUE ', author_scan)
    author_scan = _RAW_AUTHOR_BOUNDARY_RE.sub(' ; ', author_scan)
    author_scan = re.sub(
        r'\b(?:của(?:\s+tác\s+giả)?|tác\s+giả|nêu\s+(?:tên|rõ)|cua(?:\s+tac\s+gia)?|tac\s+gia|neu\s+(?:ten|ro))\b',
        ' AUTHORCUE ',
        author_scan,
        flags=re.IGNORECASE,
    )
    author_scan = re.sub(r'(?:\bAUTHORCUE\b\s*){2,}', 'AUTHORCUE ', author_scan)
    author_scan = re.sub(r';+', ' SEMISEP ', author_scan)
    author_scan = re.sub(r',+', ' COMMASEP ', author_scan)
    author_norm_scan = re.sub(r'\bsemisep\b', ';', normalize(author_scan))
    author_norm_scan = re.sub(r'\bcommasep\b', ',', author_norm_scan)
    author_norm_scan = re.sub(
        r'\s*,\s*(?=(?:(?:19[5-9]\d|20[0-3]\d)\b|nam|ban|xin|chi|cho|nha xuat ban|nxb|ma|ky hieu|xep gia|link|duong dan|url|khong|nhung|va\s+(?:xin|cho|link|nxb|ma|ky hieu))\b)',
        ' ; ',
        author_norm_scan,
    )
    for match in re.finditer(
        r'\bauthorcue\s+([a-z][a-z ,]{2,95}?)'
        r'(?=\s*(?:\b(?:(?:19[5-9]\d|20[0-3]\d)\b|nam (?:19|20)\d\d|ban (?:nam )?(?:19|20)\d\d|'
        r'xin|chi xin|cho (?:toi|minh|em)|nha xuat ban|nxb|ma xep gia|ky hieu|xep gia|link|duong dan|url|'
        r'chua neu|co tac gia|xuat ban|la gi|la ai|o dau|authorcue)\b|;|$))',
        author_norm_scan,
    ):
        for name in _clean_author_parts(match[1], strip_unaccented_role=not has_diacritics):
            if name not in authors:
                authors.append(name)

    maybe_authors = []
    segments = [seg.strip() for seg in re.split(r'[,;]+', outside_raw) if seg.strip()]
    start_idx = 0 if quoted_title else 1
    for seg in segments[start_idx:]:
        seg_clean = normalize(_RAW_AUTHOR_BOUNDARY_RE.sub(' ', seg))
        seg_clean = re.sub(r'^(?:va|cua(?: tac gia)?|tac gia|neu (?:ten|ro))\s+', '', seg_clean)
        for name in _clean_author_parts(seg_clean, strip_unaccented_role=not has_diacritics):
            if name not in authors and name not in maybe_authors:
                maybe_authors.append(name)

    title_hint = quoted_title
    if not title_hint:
        working_raw = re.sub(r'\b(?:chưa\s+nêu\s+năm|in\s+năm)\b', ' ', cleaned_raw, flags=re.IGNORECASE)
        working_raw = re.sub(r'\bviết\b', ' edgeviettoken ', working_raw, flags=re.IGNORECASE)
        working_raw = re.sub(r'\bnăm\b', ' edgenamtoken ', working_raw, flags=re.IGNORECASE)
        working = normalize_catalog(working_raw)
        for name in authors:
            working = re.sub(r'\b(?:cua(?: tac gia)?|tac gia|neu (?:ten|ro)|do)?\s*' + re.escape(name) + r'\b', ' ', working)
        if year:
            working = re.sub(r'\b(?:an ban|ban|nam|edgenamtoken|xuat ban|in nam)?\s*' + re.escape(year) + r'\b', ' ', working)
        working = _BOOK_QUERY_STOP_PHRASE_RE.sub(' ', working)
        working = _strip_title_edges(working.split())
        working = re.sub(r'\bedgeviettoken\b', 'viet', working)
        working = re.sub(r'\bedgenamtoken\b', 'nam', working)
        if working in _TITLE_STOP_ONLY:
            working = ''
        title_hint = working

    has_book_cue = bool(
        quoted_title
        or re.search(r'\b(?:cuon|quyen|sach|giao trinh|tai lieu|bai giang|luan van|khoa luan|an ban|ban \d{4}|nxb|nha xuat ban|xep gia|ky hieu|ddc|isbn|tac gia|bieu ghi|opac)\b', raw_norm)
        or is_book_request(cleaned_raw)
    )
    has_non_generic_exclusion = any(ex not in _GENERIC_LEVEL_OR_TYPE_EXCLUSIONS for ex in exclude_terms)
    has_lang_exclusion = any(ex in ('c', 'c++', 'c#', 'r') for ex in exclude_terms)
    is_broad_query = bool(_BROAD_RECOM_OR_EBOOK.match(raw_norm)) and not authors and not year and not quoted_title
    has_title_content = bool(title_hint and (len(title_hint.split()) >= 2 or title_hint in ('c', 'c++', 'c#', 'r')))
    has_concrete = bool(
        not is_broad_query
        and (
            (authors and (has_book_cue or year or title_hint or exclude_terms))
            or (maybe_authors and (year or quoted_title or (has_book_cue and (has_title_content or exclude_terms))))
            or (year and has_title_content and has_book_cue)
            or (has_non_generic_exclusion and has_book_cue and quoted_title)
            or (has_lang_exclusion and has_book_cue and len(title_hint.split()) >= 3)
        )
    )
    return {
        'title_hint': title_hint,
        'quoted_title': quoted_title,
        'authors': authors,
        'maybe_authors': maybe_authors,
        'year': year,
        'exclude_terms': exclude_terms,
        'is_correction': is_correction,
        'has_book_cue': has_book_cue,
        'has_concrete': has_concrete,
        'cleaned_question': cleaned_raw,
    }


def _book_excluded(book, exclude_terms):
    if not exclude_terms:
        return False
    title_norm = normalize_catalog(book.get('title') or '')
    title_tokens = title_norm.split()
    author_norm = normalize(book.get('author') or '')
    book_year = (book.get('year') or '').strip()
    for ex in exclude_terms:
        if not ex:
            continue
        if ex.isdigit() and len(ex) == 4 and book_year == ex:
            return True
        if ex.endswith(('+', '#')):
            if ex in title_tokens:
                return True
        else:
            pat = rf'(?<![a-z0-9+#]){re.escape(ex)}(?![a-z0-9+#])'
            if re.search(pat, title_norm) or (author_norm and re.search(pat, author_norm)):
                return True
    return False


def _author_matches_all(book, authors):
    if not authors:
        return True
    book_author = normalize(book.get('author') or '')
    if not book_author:
        return False
    author_words = set(book_author.split())
    for hint in authors:
        if hint in book_author:
            continue
        hint_words = set(hint.split())
        if not (hint_words and hint_words <= author_words):
            return False
    return True


def search_books_by_criteria(db_factory, criteria):
    """Search published books using author, year, title_hint, and exclusion filters with high recall."""
    authors = list(criteria.get('authors') or [])
    maybe_authors = list(criteria.get('maybe_authors') or [])
    title_hint = (criteria.get('title_hint') or '').strip()
    year = criteria.get('year')
    exclude_terms = criteria.get('exclude_terms') or []

    pool = {}
    for author in authors:
        for book in search_local(db_factory, author, field='author', fuzzy=False):
            pool[book['id']] = book

    if maybe_authors:
        for candidate_author in maybe_authors:
            found = search_local(db_factory, candidate_author, field='author', fuzzy=False)
            if found:
                authors.append(candidate_author)
                for book in found:
                    pool[book['id']] = book
                if title_hint and not criteria.get('quoted_title'):
                    stripped = re.sub(r'\b' + re.escape(candidate_author) + r'\b', ' ', title_hint)
                    cleaned = _strip_title_edges(stripped.split())
                    title_hint = '' if cleaned in _TITLE_STOP_ONLY else cleaned

    if not authors and not title_hint:
        return []

    if title_hint and len(title_hint) >= 2:
        for book in search_local(db_factory, title_hint, field='title', fuzzy=False):
            pool[book['id']] = book
        if not pool:
            for book in search_local(db_factory, title_hint, field='all', fuzzy=False):
                pool[book['id']] = book
    if not pool and year and authors:
        with db_factory() as db:
            rows = db.execute(
                'SELECT * FROM books_discovery WHERE published=TRUE AND year=?',
                (str(year),),
            ).fetchall()
        for row in rows:
            book = item(row)
            pool[book['id']] = book

    candidates = []
    for book in pool.values():
        if _book_excluded(book, exclude_terms):
            continue
        if not _author_matches_all(book, authors):
            continue
        if year and (book.get('year') or '').strip() != str(year):
            continue
        candidates.append(book)

    if not candidates or not title_hint:
        candidates.sort(key=lambda b: (-(int(b['year']) if (b.get('year') or '').isdigit() else 0), b['id']))
        return candidates

    hint_tokens = [t for t in title_hint.split() if t not in STOP or t in ('c', 'c++', 'c#', 'r')]
    if not hint_tokens:
        candidates.sort(key=lambda b: (-(int(b['year']) if (b.get('year') or '').isdigit() else 0), b['id']))
        return candidates

    tier1, tier2, tier3, tier4 = [], [], [], []
    for book in candidates:
        full_norm = normalize_catalog(book['title'])
        main_norm = normalize_catalog(book['title'].partition(':')[0])
        title_tokens = set(full_norm.split())
        if full_norm == title_hint or main_norm == title_hint:
            tier1.append(book)
        elif all(tok in title_tokens for tok in hint_tokens):
            tier2.append(book)
        elif len(hint_tokens) >= 2:
            overlap = sum(1 for tok in hint_tokens if tok in title_tokens) / len(hint_tokens)
            if overlap >= 0.7:
                tier3.append((overlap, book))
            elif not authors and len(hint_tokens) >= 3:
                combined_tokens = title_tokens | set(normalize(book.get('author') or '').split())
                if all(tok in combined_tokens for tok in hint_tokens):
                    tier4.append(book)

    if tier1:
        matched = tier1
    elif tier2:
        matched = tier2
    elif tier3:
        tier3.sort(key=lambda pair: (-pair[0], -(int(pair[1]['year']) if (pair[1].get('year') or '').isdigit() else 0), pair[1]['id']))
        return [book for _, book in tier3]
    elif tier4:
        matched = tier4
    else:
        return []
    matched.sort(key=lambda b: (-(int(b['year']) if (b.get('year') or '').isdigit() else 0), b['id']))
    return matched
