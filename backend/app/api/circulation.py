"""Reader self-service and admin circulation endpoints over the full physical catalog."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from ..services.catalog import public_book
from ..services.circulation import (
    build_book_circulation,
    is_book_locally_managed,
    list_admin_loans,
    list_user_loans,
    reserve_book,
    sync_book_opac_snapshot,
    transition_loan,
    update_book_stock,
)
from .auth import (
    AdminUser,
    CurrentUser,
    OptionalUser,
    admin_database,
    ensure_current_account,
)

router = APIRouter(tags=['circulation'])
PositiveId = Annotated[int, Path(gt=0, le=9223372036854775807)]


class StockUpdate(BaseModel):
    total_copies: Annotated[int, Field(strict=True, ge=0, le=999)]


@router.get('/circulation/loans')
def my_loans(
    request: Request,
    user: CurrentUser,
    status: Literal['all', 'active', 'reserved', 'checked_out', 'overdue', 'history', 'returned', 'cancelled'] = 'active',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
        return list_user_loans(
            db,
            user['id'],
            request.app.state.settings,
            status_filter=status,
            page=page,
            page_size=page_size,
        )


@router.get('/circulation/books/{book_id}')
def book_status(book_id: PositiveId, request: Request, user: OptionalUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        if user:
            ensure_current_account(db, user)
        book = public_book(lambda: _BorrowedContext(db), book_id)
        if not book:
            raise HTTPException(404, 'Không tìm thấy tài liệu đã công bố.')
        managed = is_book_locally_managed(db, book_id)
    opac_snapshot = (
        None
        if managed
        else sync_book_opac_snapshot(book, request.app.state.settings, live=True, max_pacing_wait=1.5)
    )
    with request.app.state.db() as db:
        db.execute('BEGIN')
        if user:
            ensure_current_account(db, user)
        return {
            'book_id': book_id,
            'title': book['title'],
            **build_book_circulation(
                db,
                book,
                request.app.state.settings,
                user['id'] if user else None,
                opac_snapshot=opac_snapshot,
            ),
        }


class _BorrowedContext:
    def __init__(self, db):
        self._db = db

    def __enter__(self):
        return self._db

    def __exit__(self, exc_type, exc, tb):
        return False


@router.post('/circulation/books/{book_id}/reserve', status_code=201)
def reserve(book_id: PositiveId, request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
        preview_book = public_book(lambda: _BorrowedContext(db), book_id)
        managed = is_book_locally_managed(db, book_id) if preview_book else True
    opac_snapshot = (
        sync_book_opac_snapshot(preview_book, request.app.state.settings, live=True, max_pacing_wait=1.5)
        if preview_book and not managed
        else None
    )
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        loan, circulation, summary = reserve_book(
            db,
            user['id'],
            book_id,
            request.app.state.settings,
            opac_snapshot=opac_snapshot,
        )
        return {'loan': loan, 'circulation': circulation, 'summary': summary}


@router.post('/circulation/loans/{loan_id}/{action}')
def circulate(
    loan_id: PositiveId,
    action: Literal['checkout', 'renew', 'return', 'cancel'],
    request: Request,
    user: CurrentUser,
):
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        loan, circulation, summary = transition_loan(
            db,
            user['id'],
            loan_id,
            action,
            request.app.state.settings,
            as_admin=False,
        )
        return {'loan': loan, 'circulation': circulation, 'summary': summary}


@router.get('/admin/circulation/loans')
def admin_loans(
    request: Request,
    user: AdminUser,
    q: Annotated[str, Query(max_length=200)] = '',
    status: Literal['all', 'active', 'reserved', 'checked_out', 'overdue', 'returned', 'cancelled'] = 'all',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with admin_database(request, user) as db:
        return list_admin_loans(
            db,
            request.app.state.settings,
            q=q,
            status_filter=status,
            page=page,
            page_size=page_size,
        )


@router.post('/admin/circulation/loans/{loan_id}/{action}')
def admin_circulate(
    loan_id: PositiveId,
    action: Literal['checkout', 'renew', 'return', 'cancel'],
    request: Request,
    user: AdminUser,
):
    with admin_database(request, user, write=True) as db:
        loan, circulation, summary = transition_loan(
            db,
            user['id'],
            loan_id,
            action,
            request.app.state.settings,
            as_admin=True,
        )
        return {'loan': loan, 'circulation': circulation, 'summary': summary}


@router.put('/admin/circulation/books/{book_id}/stock')
def admin_update_stock(
    book_id: PositiveId,
    body: StockUpdate,
    request: Request,
    user: AdminUser,
):
    with admin_database(request, user, write=True) as db:
        return update_book_stock(db, user['id'], book_id, body.total_copies, request.app.state.settings)
