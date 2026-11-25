import json
import os
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Literal
from urllib.parse import urlencode
from .auth import require_user, ensure_current_account
from ..services import catalog as catalog_service
from ..services.integrations import IntegrationError, search_catalog, library_loans, library_renew
from ..services.catalog import search_books_with_status, smart_catalog_search

router = APIRouter(tags=['library'])


def _book_year(row):
    raw = str(row.get('year') or '').strip()
    return int(raw) if len(raw) == 4 and raw.isdigit() else None


def _filter_and_sort_books(rows, *, sort='relevance', year_from=None, year_to=None):
    helper = getattr(catalog_service, 'filter_and_sort_books', None)
    if callable(helper):
        return helper(rows, sort=sort, year_from=year_from, year_to=year_to)
    result = list(rows)
    if year_from is not None or year_to is not None:
        filtered = []
        for row in result:
            year = _book_year(row)
            if year is None:
                continue
            if year_from is not None and year < year_from:
                continue
            if year_to is not None and year > year_to:
                continue
            filtered.append(row)
        result = filtered
    if sort == 'year_desc':
        result.sort(key=lambda r: (_book_year(r) is None, -(_book_year(r) or 0), r.get('id', 0)))
    elif sort == 'year_asc':
        result.sort(key=lambda r: (_book_year(r) is None, _book_year(r) or 9999, r.get('id', 0)))
    elif sort == 'title_asc':
        result.sort(key=lambda r: ((r.get('title') or '').casefold(), r.get('id', 0)))
    return result


@router.get('/catalog')
def catalog(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    kind: Literal['all', 'books', 'digital'] = 'all',
    source: Literal['auto', 'local', 'opac'] = 'auto',
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    field: Literal['all', 'title', 'author', 'smart'] = 'all',
    sort: Literal['relevance', 'year_desc', 'year_asc', 'title_asc'] = 'relevance',
    year_from: int | None = Query(default=None, ge=1000, le=9999),
    year_to: int | None = Query(default=None, ge=1000, le=9999),
):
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
        if sort != 'relevance' or year_from is not None or year_to is not None:
            rows = _filter_and_sort_books(rows, sort=sort, year_from=year_from, year_to=year_to)
        if rows or source == 'local' or field != 'all' or metadata or page > 1 or year_from is not None or year_to is not None:
            page = min(page, max(1, (len(rows) + page_size - 1) // page_size))
            start = (page - 1) * page_size
            return {
                'items': rows[start:start + page_size],
                'total': len(rows),
                'page': page,
                'page_size': page_size,
                'source': 'local',
                'search_url': 'https://opacthuvien.ut.edu.vn/opac/',
                'warning': 'Thông tin tài liệu có ngày đối chiếu. Số bản còn và tình trạng mượn có thể thay đổi; hãy kiểm tra tại nguồn thư viện.',
                **metadata,
            }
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
def loans(body: LibraryAccess, request: Request, user=Depends(require_user)):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
    result = library_loans(body.access_token)
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
    return result


@router.post('/library/renew')
def renew(body: Renewal, request: Request, user=Depends(require_user)):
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
