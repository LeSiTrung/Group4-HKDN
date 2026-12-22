"""Reader self-service and admin circulation endpoints over the full physical catalog."""

import csv
import io
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from ..services.catalog import public_book
from ..services.circulation import (
    build_book_circulation,
    export_admin_loans,
    list_admin_loans,
    list_user_loans,
    reserve_book,
    settle_fee,
    transition_loan,
    update_book_stock,
)
from ..services.knowledge import today
from .admin import _csv_safe
from .auth import (
    CurrentUser,
    OptionalUser,
    StaffUser,
    ensure_current_account,
    read_database,
    staff_database,
)

router = APIRouter(tags=['circulation'])
FEE_LABELS = {'accruing': 'Đang tính', 'unpaid': 'Chưa đóng', 'paid': 'Đã đóng', 'waived': 'Đã miễn'}
PositiveId = Annotated[int, Path(gt=0, le=9223372036854775807)]


class FeeSettlement(BaseModel):
    outcome: Literal['paid', 'waived']
    note: Annotated[str, Field(max_length=300)] = ''

    @model_validator(mode='after')
    def waiver_needs_reason(self):
        self.note = self.note.strip()
        if self.outcome == 'waived' and not self.note:
            raise ValueError('Hãy ghi lý do miễn phí trễ hạn.')
        return self


class StockUpdate(BaseModel):
    total_copies: Annotated[int, Field(strict=True, ge=0, le=999)]


@router.get('/circulation/loans')
def my_loans(
    request: Request,
    user: CurrentUser,
    status: Literal['all', 'active', 'reserved', 'checked_out', 'overdue', 'unpaid_fee', 'history', 'returned', 'cancelled'] = 'active',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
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
    with read_database(request) as db:
        db.execute('BEGIN')
        if user:
            ensure_current_account(db, user, lock=False)
        book = public_book(lambda: _BorrowedContext(db), book_id)
        if not book:
            raise HTTPException(404, 'Không tìm thấy tài liệu đã công bố.')
        return {
            'book_id': book_id,
            'title': book['title'],
            **build_book_circulation(
                db,
                book,
                request.app.state.settings,
                user['id'] if user else None,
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
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        loan, circulation, summary = reserve_book(
            db,
            user['id'],
            book_id,
            request.app.state.settings,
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
    user: StaffUser,
    q: Annotated[str, Query(max_length=200)] = '',
    status: Literal['all', 'active', 'reserved', 'checked_out', 'overdue', 'unpaid_fee', 'returned', 'cancelled'] = 'all',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with staff_database(request, user) as db:
        return list_admin_loans(
            db,
            request.app.state.settings,
            q=q,
            status_filter=status,
            page=page,
            page_size=page_size,
        )


@router.get('/admin/circulation/loans/export')
def export_loans_csv(
    request: Request,
    user: StaffUser,
    q: Annotated[str, Query(max_length=200)] = '',
    status: Literal['all', 'active', 'reserved', 'checked_out', 'overdue', 'unpaid_fee', 'returned', 'cancelled'] = 'all',
):
    with staff_database(request, user) as db:
        loans = export_admin_loans(db, request.app.state.settings, q=q, status_filter=status)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['MaPhieu', 'TrangThai', 'QuaHan', 'TenSach', 'BanDoc', 'Email', 'HanTra', 'NgayTra', 'PhiTreHan', 'TrangThaiPhi', 'GhiChuPhi'])
    for loan in loans:
        writer.writerow([
            loan['id'],
            _csv_safe(loan['status']),
            f"Quá hạn {loan['days_overdue']} ngày" if loan.get('overdue') else '',
            _csv_safe((loan.get('book') or {}).get('title') or f"Tài liệu #{loan['book_id']}"),
            _csv_safe((loan.get('reader') or {}).get('name') or f"#{loan['user_id']}"),
            _csv_safe((loan.get('reader') or {}).get('email') or ''),
            _csv_safe(loan.get('due_date') or ''),
            _csv_safe(loan.get('returned_at') or ''),
            loan['fee']['amount'] if loan['fee'] else 0,
            FEE_LABELS[loan['fee']['status']] if loan['fee'] else '',
            _csv_safe(loan.get('fee_note') or ''),
        ])
    stamp = today().isoformat()
    return Response(
        content=('\ufeff' + buf.getvalue()).encode('utf-8'),
        media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="uth-muon-tra-{stamp}.csv"'},
    )


@router.post('/admin/circulation/loans/{loan_id}/fee')
def admin_settle_fee(loan_id: PositiveId, body: FeeSettlement, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        loan, circulation, summary = settle_fee(
            db, user['id'], loan_id, body.outcome, body.note, request.app.state.settings,
        )
        return {'loan': loan, 'circulation': circulation, 'summary': summary}


@router.post('/admin/circulation/loans/{loan_id}/{action}')
def admin_circulate(
    loan_id: PositiveId,
    action: Literal['checkout', 'renew', 'return', 'cancel'],
    request: Request,
    user: StaffUser,
):
    with staff_database(request, user, write=True) as db:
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
    user: StaffUser,
):
    with staff_database(request, user, write=True) as db:
        return update_book_stock(db, user['id'], book_id, body.total_copies, request.app.state.settings)
