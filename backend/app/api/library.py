import json
import logging
import os
from collections import OrderedDict
from threading import Lock
from types import SimpleNamespace
from typing import Annotated, Any, Literal
from weakref import WeakKeyDictionary

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, TypeAdapter

from ..services.catalog import (
    filter_and_sort_books,
    paginate_books,
    search_books_with_status,
    search_catalog_page,
    smart_catalog_search,
)
from ..services.circulation import (
    attach_available_stock,
    attach_circulation_from_factory,
    attach_prefetched_public_inventory,
    print_catalog_ids,
    read_catalog_revision_and_inventory,
)
from ..services.integrations import (
    IntegrationError,
    library_loans,
    library_renew,
)
from ..services.topic_request import typed_first
from .auth import CurrentUser, ensure_current_account, read_database

router = APIRouter(tags=['library'])
logger = logging.getLogger('app.api.library')

# These bounded hints hold only public integer IDs, never a response, revision, or stock.
# Hash collisions are harmless: current search results must match the hint before use.
_CATALOG_PAGE_HINT_LIMIT = 128
_CATALOG_PAGE_HINTS = WeakKeyDictionary()
_CATALOG_PAGE_HINTS_LOCK = Lock()


def _lookup_page_hint(store, key):
    with _CATALOG_PAGE_HINTS_LOCK:
        hints = _CATALOG_PAGE_HINTS.get(store)
        if hints is None or key not in hints:
            return ()
        hints.move_to_end(key)
        return hints[key]


def _remember_page_hint(store, key, ids):
    with _CATALOG_PAGE_HINTS_LOCK:
        if not ids:
            hints = _CATALOG_PAGE_HINTS.get(store)
            if hints is not None:
                hints.pop(key, None)
            return
        hints = _CATALOG_PAGE_HINTS.setdefault(store, OrderedDict())
        hints[key] = ids
        hints.move_to_end(key)
        if len(hints) > _CATALOG_PAGE_HINT_LIMIT:
            hints.popitem(last=False)


# The topic buttons in Catalog.jsx, so a reader's first click does not wait for a cold ranking.
CATALOG_TOPICS = ('logistics', 'Python', 'Logistics', 'Kỹ thuật ô tô', 'Hàng hải', 'Cơ sở dữ liệu', 'Trí tuệ nhân tạo')


def warm_catalog_page(state):
    """Prime ranking and public IDs for common topics without recording user activity."""
    # No retrieval metrics or vector client during startup; these queries use
    # the same lexical and synonym paths as the public endpoint.
    context = SimpleNamespace(db=state.db, settings=state.settings)
    for query in CATALOG_TOPICS:
        rows, _ = search_books_with_status(context, query)
        if state.settings.circulation:
            key = hash((query, 'all', 1, 20))
            _remember_page_hint(state.store, key, print_catalog_ids(rows[:20]))


_CATALOG_RESPONSE = TypeAdapter(dict[str, Any])


@router.get('/catalog', response_model=dict[str, Any])
def catalog(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    kind: Literal['all', 'books', 'digital'] = 'all',
    source: Literal['auto', 'local', 'opac'] = 'auto',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    field: Literal['all', 'title', 'author', 'smart'] = 'all',
    sort: Literal['relevance', 'year_desc', 'year_asc', 'title_asc'] = 'relevance',
    year_from: Annotated[int | None, Query(ge=1000, le=9999)] = None,
    year_to: Annotated[int | None, Query(ge=1000, le=9999)] = None,
    language: Literal['vi','en',''] = '',
    campus: Literal['1','2','3',''] = '',
    material: Literal['giao trinh','luan van','khoa luan',''] = '',
    author: Annotated[str, Query(max_length=100)] = '',
    publisher: Annotated[str, Query(max_length=100)] = '',
    subject: Annotated[str, Query(max_length=100)] = '',
    available: bool = False,
    rerank: bool = False,
) -> Response:
    from ..services.advanced_search import filter_records_with_stock
    from ..services.advanced_search import rerank as rank_results
    filters = {'language': language, 'campus': campus, 'material': material, 'author': author,
                   'publisher': publisher, 'subject': subject, 'available': available}
    advanced = any(filters.values()) or rerank
    q = q.strip()
    if not q:
        raise HTTPException(422, 'Vui lòng nhập từ khóa.')
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(422, 'Khoảng năm xuất bản không hợp lệ.')
    if source == 'opac':
        raise HTTPException(422, 'Website chỉ hỗ trợ tìm trong danh mục đã công bố.')
    state = request.app.state
    pg_store = getattr(state.db, '__self__', None)
    hint_key = None
    prefetched = None
    hinted_ids = ()
    if (field == 'all' and not advanced and sort == 'relevance'
            and year_from is None and year_to is None and kind != 'digital'
            and state.settings.circulation and getattr(pg_store, 'postgres', False)
            and hasattr(pg_store, 'transaction')):
        hint_key = hash((q, kind, page, page_size))
        hinted_ids = _lookup_page_hint(pg_store, hint_key)
        if hinted_ids:
            prefetched = read_catalog_revision_and_inventory(pg_store, hinted_ids)
    stock = None
    if prefetched is not None:
        items, total, page, status = search_catalog_page(state, q, kind, prefetched[0], page, page_size, order=typed_first)
        metadata = {'semantic_status': status} if status else {}
    else:
        if field == 'smart':
            rows, metadata = smart_catalog_search(state, q, kind)
        else:
            rows, status = search_books_with_status(state, q, kind, field)
            if field == 'all' and sort == 'relevance' and not rerank:
                rows = typed_first(q, rows)
            metadata = {'semantic_status': status} if status else {}
        if rerank and field == 'all':
            from ..services.study import variants
            seen = {row['id'] for row in rows}
            for term in variants(q):
                more, _ = search_books_with_status(request.app.state, term, kind, field)
                for row in more[:40]:
                    if row['id'] not in seen:
                        rows.append(row)
                        seen.add(row['id'])
        if sort != 'relevance' or year_from is not None or year_to is not None:
            rows = filter_and_sort_books(rows, sort=sort, year_from=year_from, year_to=year_to)
        if advanced:
            if any(filters.values()):
                rows, stock = filter_records_with_stock(request.app.state, rows, filters)
            if rerank and sort == 'relevance':
                rows = rank_results(metadata.get('interpretation', {}).get('query') or q, rows)
            metadata['filters_applied'] = True
        items, total, page = paginate_books(rows, page, page_size)
    if items and stock is not None:
        items = attach_available_stock(items, state.settings, stock)
    elif hint_key is not None:
        actual_ids = print_catalog_ids(items)
        if prefetched is not None and actual_ids == hinted_ids:
            items = attach_prefetched_public_inventory(items, state.settings, actual_ids, prefetched[1])
        elif items:
            # The revision, ordering or current pagination can have changed. Never use mismatched rows.
            items = attach_circulation_from_factory(state.db, items, state.settings)
        _remember_page_hint(pg_store, hint_key, actual_ids)
    elif items and state.settings.circulation:
        items = attach_circulation_from_factory(state.db, items, state.settings)
    # Validate and encode here so the sync handler needs only one thread-pool dispatch.
    payload = _CATALOG_RESPONSE.validate_python({
        'items': items, 'total': total, 'page': page, 'page_size': page_size,
        'source': 'local',
        'warning': 'Kết quả và tình trạng mượn được lấy từ dữ liệu của website.',
        **metadata,
    })
    return Response(_CATALOG_RESPONSE.dump_json(payload), media_type='application/json')


class LibraryAccess(BaseModel):
    access_token: str = Field(min_length=1, max_length=4096)


class Renewal(LibraryAccess):
    loan_id: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=12, max_length=128, pattern=r'^[a-zA-Z0-9_-]+$')
    confirmation: Literal[True]


@router.post('/library/loans')
def loans(body: LibraryAccess, request: Request, user: CurrentUser):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
    result = library_loans(body.access_token)
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
    return result


@router.post('/library/renew')
def renew(body: Renewal, request: Request, user: CurrentUser):
    if not os.getenv('LIBRARY_RENEW_URL'):
        raise HTTPException(503, 'Chưa có kết nối gia hạn do thư viện cấp phép. Chưa gửi giao dịch.')
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        row = db.execute('SELECT * FROM renewals WHERE idempotency_key=?', (body.idempotency_key,)).fetchone()
        if row:
            if row['user_id'] != user['id'] or row['loan_id'] != body.loan_id:
                raise HTTPException(409, 'Mã yêu cầu đã được dùng cho giao dịch khác.')
            if row['state'] == 'succeeded':
                return json.loads(row['result'])
            raise HTTPException(409, 'Yêu cầu đã được ghi nhận. Cần đối soát trạng thái trước khi gửi lại.')
        if db.execute("SELECT 1 FROM renewals WHERE user_id=? AND loan_id=? AND state IN ('pending','uncertain')", (user['id'], body.loan_id)).fetchone():
            raise HTTPException(409, 'Có yêu cầu chưa xác định kết quả cho tài liệu này. Vui lòng liên hệ đối soát.')
        claimed = db.execute(
            "INSERT INTO renewals(idempotency_key,user_id,loan_id,state,result) VALUES (?,?,?,'pending',NULL) "
            "ON CONFLICT(idempotency_key) DO NOTHING", (body.idempotency_key, user['id'], body.loan_id))
        if not claimed.rowcount:
            raise HTTPException(409, 'Mã yêu cầu đã được dùng cho giao dịch khác.')
    try:
        result = library_renew(body.access_token, body.loan_id, body.idempotency_key)
    except Exception as exc:
        if not isinstance(exc, IntegrationError):
            logger.warning('library_renew_failed', extra={'error_type': type(exc).__name__})
        uncertain = getattr(exc, 'uncertain', True)
        with request.app.state.db() as db:
            # Record the already authorized attempt even if its caller logged out.
            ensure_current_account(db, {'id': user['id'], 'password_hash': user['password_hash']})
            changed = db.execute("UPDATE renewals SET state=? WHERE idempotency_key=? AND user_id=? AND state='pending'", ('uncertain' if uncertain else 'failed', body.idempotency_key, user['id'])).rowcount
            row = db.execute('SELECT * FROM renewals WHERE idempotency_key=? AND user_id=?', (body.idempotency_key, user['id'])).fetchone()
        with request.app.state.db() as db:
            ensure_current_account(db, user)
        if not changed:
            if row and row['state'] == 'succeeded':
                return json.loads(row['result'])
            raise HTTPException(409, 'Yêu cầu đã được đối soát. Hãy kiểm tra kết quả trước khi gửi lại.')
        if isinstance(exc, IntegrationError):
            raise
        raise HTTPException(409, 'Chưa xác định kết quả. Không gửi lại trước khi đối soát với thư viện.')
    with request.app.state.db() as db:
        ensure_current_account(db, {'id': user['id'], 'password_hash': user['password_hash']})
        db.execute("UPDATE renewals SET state='succeeded',result=? WHERE idempotency_key=? AND user_id=? AND state='pending'", (json.dumps(result, ensure_ascii=False), body.idempotency_key, user['id']))
        row = db.execute('SELECT * FROM renewals WHERE idempotency_key=? AND user_id=?', (body.idempotency_key, user['id'])).fetchone()
    with request.app.state.db() as db:
        ensure_current_account(db, user)
    if row and row['state'] == 'succeeded':
        return json.loads(row['result'])
    raise HTTPException(409, 'Yêu cầu đã được đối soát. Hãy kiểm tra kết quả trước khi gửi lại.')
