import json
import logging
import os
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..services.catalog import (
    filter_and_sort_books,
    search_books_with_status,
    smart_catalog_search,
)
from ..services.circulation import attach_circulation
from ..services.integrations import (
    IntegrationError,
    library_loans,
    library_renew,
    search_catalog,
)
from .auth import CurrentUser, ensure_current_account

router = APIRouter(tags=['library'])
logger = logging.getLogger('app.api.library')


@router.get('/catalog')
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
):
    from ..services.advanced_search import filter_records
    from ..services.advanced_search import rerank as rank_results
    filters = {'language': language, 'campus': campus, 'material': material, 'author': author,
                   'publisher': publisher, 'subject': subject, 'available': available}
    advanced = any(filters.values()) or rerank
    if advanced and source == 'opac':
        raise HTTPException(422, 'Bộ lọc nâng cao chỉ áp dụng cho danh mục đã đối chiếu.')
    q = q.strip()
    if not q:
        raise HTTPException(422, 'Vui lòng nhập từ khóa.')
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(422, 'Khoảng năm xuất bản không hợp lệ.')
    if source == 'opac' and field != 'all':
        raise HTTPException(422, 'Hãy chọn danh mục đã đối chiếu cho cách tìm này, hoặc chọn tất cả nội dung để tìm trên OPAC.')
    if source != 'opac':
        if field == 'smart':
            rows, metadata = smart_catalog_search(request.app.state, q, kind)
        else:
            rows, status = search_books_with_status(request.app.state, q, kind, field)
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
                rows = filter_records(request.app.state, rows, filters)
            if rerank and sort == 'relevance':
                rows = rank_results(metadata.get('interpretation', {}).get('query') or q, rows)
            metadata['filters_applied'] = True
        if rows or source == 'local' or field != 'all' or metadata or page > 1 or year_from is not None or year_to is not None or '<' in q or '>' in q:
            page = min(page, max(1, (len(rows) + page_size - 1) // page_size))
            start = (page - 1) * page_size
            page_items = rows[start:start + page_size]
            if page_items and getattr(request.app.state.settings, 'circulation', False):
                with request.app.state.db() as db:
                    page_items = attach_circulation(db, page_items, request.app.state.settings)
            return {
                'items': page_items,
                'total': len(rows),
                'page': page,
                'page_size': page_size,
                'source': 'local',
                'search_url': 'https://opacthuvien.ut.edu.vn/opac/',
                'warning': 'Thông tin tài liệu có ngày đối chiếu. Số bản còn và tình trạng mượn có thể thay đổi; hãy kiểm tra tại nguồn thư viện.',
                **metadata,
            }
    if '<' in q or '>' in q:
        raise HTTPException(422, 'Từ khóa OPAC không được chứa ký tự HTML (< hoặc >).')
    if page != 1:
        raise HTTPException(422, 'Bộ nối OPAC hiện chỉ trả trang đầu. Hãy mở trang mục lục gốc để xem trang tiếp theo.')
    try:
        return search_catalog(q, kind)
    except IntegrationError as exc:
        search_url = 'https://opacthuvien.ut.edu.vn/opac/'
        search_url += 'Oshow.aspx?' + urlencode({'rdSearchOption': {'all': 0, 'books': 1, 'digital': -4}[kind], 'txtSearch': q})
        return JSONResponse({'detail': exc.detail, 'search_url': search_url}, exc.status_code)


class LibraryAccess(BaseModel):
    access_token: str = Field(min_length=1, max_length=4096)


class Renewal(LibraryAccess):
    loan_id: str = Field(min_length=1, max_length=200)
    idempotency_key: str = Field(min_length=12, max_length=128, pattern=r'^[a-zA-Z0-9_-]+$')
    confirmation: Literal[True]


@router.post('/library/loans')
def loans(body: LibraryAccess, request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
    result = library_loans(body.access_token)
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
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
        db.execute("INSERT INTO renewals VALUES (?,?,?,'pending',NULL)", (body.idempotency_key, user['id'], body.loan_id))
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
