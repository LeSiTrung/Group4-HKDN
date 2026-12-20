"""Conditional comparison of conflicting public UTH library fee documents."""
import re
import unicodedata
from collections.abc import Callable

from .rag_service import normalize

_QUY_DINH = ('Quy định mượn – trả tài liệu', 'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/')
_NOI_QUY = ('Nội quy thư viện, Điều 7 (ký ngày 01/11/2022)', 'https://lic.ut.edu.vn/noi-quy-thu-vien/')
_PHUC_VU = ('Phục vụ mượn – trả tài liệu', 'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/')
_CONTACT = ('Liên hệ – Thư viện UTH', 'https://lic.ut.edu.vn/lien-he/')
_PUBLIC_DOCS = (_QUY_DINH, _NOI_QUY, _PHUC_VU, _CONTACT)
_PUBLIC_RATE_VALUES = frozenset({500, 1000})

_NUM_WORDS = {
    'mot': 1, 'hai': 2, 'ba': 3, 'bon': 4,
    'nam': 5, 'sau': 6, 'bay': 7, 'tam': 8, 'chin': 9, 'muoi': 10,
}
_NUM_WORD = '|'.join(_NUM_WORDS)
_QTY = rf'(?:[1-9]\d{{0,2}}|{_NUM_WORD})'

_SENTENCE_SPLIT = re.compile(r'\.(?!\d)|[!?;？；\n]+')
_CLAUSE_SPLIT = re.compile(
    r'[?？;；\n]+|(?:,\s*|\s+)(?:đồng thời|dong thoi|ngoài ra|ngoai ra|tiện thể|tien the|'
    r'bên cạnh đó|ben canh do|thêm nữa|them nua|với lại|voi lai)[,:]?\s+',
    re.IGNORECASE,
)
_UNIT_RATE_SUFFIX = re.compile(
    r'(?:/\s*|\btr[eê]n\s+)(?:(?:1|01|m[oộ]t)\s+)?'
    r'(?:cu[oố]n(?:\s+s[aá]ch)?|quy[eể]n(?:\s+s[aá]ch)?|t[aà]i\s+li[eệ]u|ng[aà]y|b[aả]n)'
    r'(?:\s*(?:/\s*|\btr[eê]n\s+)(?:(?:1|01|m[oộ]t)\s+)?'
    r'(?:cu[oố]n(?:\s+s[aá]ch)?|quy[eể]n(?:\s+s[aá]ch)?|t[aà]i\s+li[eệ]u|ng[aà]y|b[aả]n))?',
    re.IGNORECASE,
)
_RATE_TOKEN = re.compile(
    r'(?<![\d.,])(\d{1,3}(?:[., ]\d{3})+|\d+)\s*(vn[dđ]|đồng|dong|đ|d|k)\b',
    re.IGNORECASE,
)
_LATENESS_MUON = re.compile(r'\bmuộn\b', re.IGNORECASE)
_BORROW_MUON = re.compile(r'\bmượn\b', re.IGNORECASE)
_DECIMAL_DAYS = re.compile(r'\d[.,]\d+\s*ng[aà]y\b', re.IGNORECASE)
_DECIMAL_BOOKS = re.compile(r'\d[.,]\d+\s*(?:cu[oố]n|quy[eể]n)\b', re.IGNORECASE)
_ZERO_DAYS = re.compile(r'\b0+\s*ng[aà]y\b', re.IGNORECASE)
_ZERO_BOOKS = re.compile(r'\b0+\s*(?:cu[oố]n|quy[eể]n)\b', re.IGNORECASE)

_BEFORE_CUE = r'(?:tra\s+tre|tra\s+muon|tre\s+han|qua\s+han|tre)'
_AFTER_CUE = r'(?:tra\s+tre|tra\s+muon|tre\s+han|qua\s+han|bi\s+tre|tre)'
_DAYS = re.compile(
    rf'\b(?:(?P<before>{_QTY})\s+ngay\s+{_BEFORE_CUE}'
    rf'|{_AFTER_CUE}\s+(?:(?:sach|tai\s+lieu)\s+)?(?P<after>{_QTY})\s+ngay)\b'
)
_BARE_DAYS = re.compile(rf'\b({_QTY})\s+ngay\b')
_AMBIGUOUS_DAYS = re.compile(
    rf'\b{_QTY}\s*(?:ngay\s*)?(?:hay|hoac|den|toi|[-–—~])\s*{_QTY}\s+ngay\b'
)
_RANGE_DAYS_RAW = re.compile(r'\d+\s*[-–—~]\s*\d+\s*ng[aà]y\b', re.IGNORECASE)
_BOOKS = re.compile(rf'\b({_QTY})\s+(?:cuon|quyen)\b')
_AMBIGUOUS_BOOKS = re.compile(
    rf'\b{_QTY}\s*(?:(?:cuon|quyen)\s*)?(?:hay|hoac|den|toi|[-–—~])\s*{_QTY}\s+(?:cuon|quyen)\b'
)
_RANGE_BOOKS_RAW = re.compile(r'\d+\s*[-–—~]\s*\d+\s*(?:cu[oố]n|quy[eể]n)\b', re.IGNORECASE)

_COMPARE = re.compile(
    r'\b(?:so sanh|doi chieu|tuong ung|tung muc|moi muc|theo tung|theo ca|'
    r'ca (?:hai|2)|(?:hai|2) (?:con so|muc|kich ban|cach tinh)|'
    r'muc nao (?:het|ra|la) bao nhieu|tinh theo (?:hai|2|ca))\b'
)
_DOC_QUY_DINH = re.compile(r'\bquy dinh(?: muon tra)?\b')
_DOC_NOI_QUY = re.compile(r'\bnoi quy\b')
_DOC_PHUC_VU = re.compile(r'\bphuc vu(?: muon tra)?\b')
_CONFLICT_CUE = re.compile(r'\b(?:hai|2) muc (?:phi|phat)\b')
_LIBRARY_CONTEXT = re.compile(
    r'\b(?:uth|thu vien|lic|quy dinh muon tra|noi quy|phuc vu muon tra|cuon|quyen|sach|tai lieu)\b'
)
_EXCLUDED_TOPIC = re.compile(
    r'\b(?:lien thu vien|mltv|bach khoa|sach mau|thu vien mau|'
    r'phat hanh|lam hu|hu hong|hanh chinh|hanh khach|mat sach)\b'
)
_UNRELATED_TOPIC = re.compile(
    r'\b(?:mo cua|dong cua|gio phuc vu|lich phuc vu|lich lam viec|nam o dau|dia chi|'
    r'opac|dspace|mat khau|thu vien so|ebook|wifi|phong hoc nhom|phong doc|'
    r'the thu vien|mat the|tu gui do|photo|in an|thoi tiet|proquest|isbn|'
    r'co so [123]|cs\s*[123])\b'
)
_ASKS_RENEWAL = re.compile(r'\b(?:gia han|keo dai|renew|renewal)\b')
_FOLLOWUP_CUE = re.compile(r'\b(?:vay|the|con|neu|thi sao|doi sang|thanh|tinh|the con)\b')
_FOLLOWUP_EXCLUDED = re.compile(
    r'\b(?:toi da|cach|muon sach|duoc bao lau|muon gia han|muon muon)\b'
)
_OVERDUE_CUE = re.compile(r'\b(?:qua han|tra tre|tra muon|tre han|muc phi|phi phat|tien phat|tre)\b')
_OVERDUE_FEE_ROW = re.compile(
    r'qua han|tra tre|tra muon|noi-quy-thu-vien|quy-dinh-muon-tra|phuc-vu-muon-tra'
)
_RENEWAL_HOWTO = re.compile(r'\b(?:o dau|cach|huong dan|thu tuc|kenh nao)\b')
_UNIT_RATE_FOLLOW = re.compile(
    r'^\s*(?:/\s*|\b(?:tr[eê]n|m[oỗ]i)\s+)(?:(?:1|01|m[oộ]t)\s+)?'
    r'(?:cu[oố]n|quy[eể]n|ng[aà]y|b[aả]n)',
    re.IGNORECASE,
)
_PREV_HEADER = re.compile(
    r'Với (\d+) cuốn, nếu cả (\d+) ngày đều tính phí cho mỗi cuốn, hai kịch bản là:'
)


def _vnd(amount: int) -> str:
    return f'{amount:,}'.replace(',', '.') + 'đ'


def _link(document: tuple[str, str]) -> str:
    return f'[{document[0]}]({document[1]})'


def _canonical_url(url: str | None) -> str:
    return (url or '').strip().rstrip('/').lower()


def _parse_qty(token: str) -> int:
    return _NUM_WORDS[token] if token in _NUM_WORDS else int(token)


def _normalize_clause(raw: str) -> str:
    # Preserve accented "muộn" (late) vs "mượn" (borrow) and comma boundaries before folding.
    nfc = unicodedata.normalize('NFC', raw)
    cleaned = _UNIT_RATE_SUFFIX.sub(' ', nfc)
    cleaned = _LATENESS_MUON.sub(' tre ', cleaned)
    cleaned = _BORROW_MUON.sub(' borrowtoken ', cleaned)
    cleaned = cleaned.replace(',', ' commasep ')
    return normalize(cleaned)


def _extract_rates(question: str) -> tuple[set[int], set[int]]:
    rates: set[int] = set()
    unit_rates: set[int] = set()
    for match in _RATE_TOKEN.finditer(question):
        value = int(re.sub(r'[., ]', '', match.group(1)))
        if match.group(2).lower() == 'k':
            value *= 1000
        rates.add(value)
        if _UNIT_RATE_FOLLOW.match(question[match.end():]):
            unit_rates.add(value)
    return rates, unit_rates


def _has_unrelated_clause(question: str) -> bool:
    clauses = [part.strip() for part in _CLAUSE_SPLIT.split(question) if part.strip()]
    if len(clauses) <= 1:
        return bool(_UNRELATED_TOPIC.search(normalize(question)))
    return any(_UNRELATED_TOPIC.search(normalize(clause)) for clause in clauses)


def _extract_counts(question: str, *, allow_bare_days: bool = False) -> tuple[int | None, int | None, bool]:
    """Return (days, explicit_books, ambiguous) without crossing sentence boundaries."""
    days: set[int] = set()
    books: set[int] = set()
    for raw in _SENTENCE_SPLIT.split(question):
        if not raw.strip():
            continue
        if (_DECIMAL_DAYS.search(raw) or _DECIMAL_BOOKS.search(raw)
                or _ZERO_DAYS.search(raw) or _ZERO_BOOKS.search(raw)
                or _RANGE_DAYS_RAW.search(raw) or _RANGE_BOOKS_RAW.search(raw)):
            return None, None, True
        norm = _normalize_clause(raw)
        if _AMBIGUOUS_DAYS.search(norm) or _AMBIGUOUS_BOOKS.search(norm):
            return None, None, True
        day_matches = [_parse_qty(m.group('before') or m.group('after')) for m in _DAYS.finditer(norm)]
        if day_matches:
            days.update(day_matches)
        elif allow_bare_days:
            bare = [_parse_qty(m.group(1)) for m in _BARE_DAYS.finditer(norm)]
            days.update(bare)
        books.update(_parse_qty(m.group(1)) for m in _BOOKS.finditer(norm))
    if len(days) > 1 or len(books) > 1:
        return None, None, True
    return next(iter(days), None), next(iter(books), None), False


def _previous_comparison(history: list[dict] | None) -> tuple[int, int] | None:
    if not history:
        return None
    last = next((turn.get('content', '') for turn in reversed(history) if turn.get('role') == 'assistant'), '')
    if '500đ/cuốn/ngày' not in last or '1.000đ/cuốn/ngày' not in last:
        return None
    match = _PREV_HEADER.search(last)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _is_overdue_fee_row(row: dict) -> bool:
    text = normalize(' '.join([
        str(row.get('question') or ''),
        *(str(keyword) for keyword in (row.get('keywords') or ())),
    ]))
    url = str(row.get('source_url') or '').lower()
    return bool(_OVERDUE_FEE_ROW.search(text) or _OVERDUE_FEE_ROW.search(url))


def _fee_conflict_active(rows: list[dict]) -> bool:
    fee_rows = [
        row for row in rows
        if row.get('category') == 'fees' and _is_overdue_fee_row(row)
    ]
    if not fee_rows:
        return False
    if any(row.get('status') == 'verified' for row in fee_rows):
        return False
    return any(row.get('status') == 'needs_confirmation' for row in fee_rows)


def _checked_dates(rows: list[dict]) -> dict[str, str]:
    dates: dict[str, str] = {}
    for row in rows:
        key = _canonical_url(row.get('source_url'))
        checked = row.get('checked_at')
        if key and checked and (key not in dates or checked > dates[key]):
            dates[key] = checked
    return dates


def _mentions_doc_pair(normalized: str) -> bool:
    found = sum(bool(pattern.search(normalized)) for pattern in (_DOC_QUY_DINH, _DOC_NOI_QUY, _DOC_PHUC_VU))
    return found >= 2


def compare_published_overdue_fees(
    question: str,
    rows: list[dict] | Callable[[], list[dict]],
    *,
    unquoted: str | None = None,
    history: list[dict] | None = None,
) -> tuple[str, list[dict]] | None:
    """Compare stated rates; this does not quote today's applicable fee or a real loan."""
    if not question:
        return None
    probe_text = question if unquoted is None else unquoted
    norm_all = normalize(question)
    norm_unquoted = normalize(probe_text)
    if _EXCLUDED_TOPIC.search(norm_all) or _has_unrelated_clause(question):
        return None

    asks_renewal = bool(_ASKS_RENEWAL.search(norm_unquoted))
    mentioned_rates, unit_rates = _extract_rates(probe_text)
    if any(rate not in _PUBLIC_RATE_VALUES for rate in unit_rates):
        return None
    previous = _previous_comparison(history)
    is_short_followup = bool(
        previous and len(norm_unquoted.split()) <= 14 and _FOLLOWUP_CUE.search(norm_unquoted)
    )
    days, explicit_books, ambiguous = _extract_counts(probe_text, allow_bare_days=is_short_followup)
    if ambiguous:
        return None

    renewal_followup = asks_renewal and not _RENEWAL_HOWTO.search(norm_unquoted)
    has_followup_cue = is_short_followup or bool(
        _OVERDUE_CUE.search(_normalize_clause(probe_text)) or _COMPARE.search(norm_unquoted)
    )
    if (previous and len(norm_unquoted.split()) <= 16
            and has_followup_cue
            and not _FOLLOWUP_EXCLUDED.search(norm_unquoted)
            and (days is not None or explicit_books is not None or renewal_followup)):
        prev_books, prev_days = previous
        books = prev_books if explicit_books is None else explicit_books
        days = prev_days if days is None else days
    else:
        if days is None:
            return None
        has_both_public = _PUBLIC_RATE_VALUES <= mentioned_rates
        refers_to_conflict = has_both_public or _mentions_doc_pair(norm_all) or bool(_CONFLICT_CUE.search(norm_unquoted))
        if not (_COMPARE.search(norm_unquoted) and refers_to_conflict and _LIBRARY_CONTEXT.search(norm_all)):
            return None
        books = 1 if explicit_books is None else explicit_books

    allowed_totals = {500 * days * books, 1000 * days * books}
    if any(rate not in _PUBLIC_RATE_VALUES and rate not in allowed_totals for rate in mentioned_rates):
        return None

    # Resolve the current published rows only after recognizing a plausible fee request.
    rows = rows() if callable(rows) else rows
    if not _fee_conflict_active(rows):
        return None

    low = _vnd(500 * days * books)
    high = _vnd(1000 * days * books)
    answer = (
        f'Với {books} cuốn, nếu cả {days} ngày đều tính phí cho mỗi cuốn, hai kịch bản là:\n\n'
        f'- Mức **500đ/cuốn/ngày** theo {_link(_QUY_DINH)}: **{low}**.\n'
        f'- Mức **1.000đ/cuốn/ngày** theo {_link(_NOI_QUY)} và {_link(_PHUC_VU)}: **{high}**.\n\n'
        'Ba trang công khai chưa thống nhất mức phí. Mình chưa đủ căn cứ để kết luận mức nào '
        f'đang áp dụng; hãy đối chiếu với [đầu mối thư viện]({_CONTACT[1]}) trước khi tính tiền phải trả.'
    )
    if asks_renewal:
        answer += (
            f'\n\nVề gia hạn: riêng trang {_link(_PHUC_VU)} nêu gia hạn một lần, thời hạn 45 ngày '
            '(thời hạn mượn giữa các trang công khai chưa được xác nhận thống nhất), '
            'nhưng không xác nhận có thể gia hạn sau khi đã quá hạn. Mình chưa đủ căn cứ xác nhận trường hợp đó.'
        )
    dates = _checked_dates(rows)
    sources = [{'title': name, 'url': url, 'checked_at': dates.get(_canonical_url(url))} for name, url in _PUBLIC_DOCS]
    return answer, sources
