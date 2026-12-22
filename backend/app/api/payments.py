"""Late-fee payment through the VNPAY sandbox."""

import logging
import re
import sqlite3
from typing import Annotated

import psycopg
from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import RedirectResponse

from ..database.shared import Conflict, Unavailable
from ..security import client_ip
from ..services import vnpay
from ..services.fee_payments import (
    find_payment,
    list_payments,
    settle_from_gateway,
    start_payment,
)
from .auth import (
    CurrentUser,
    StaffUser,
    ensure_current_account,
    read_database,
    staff_database,
)

router = APIRouter(tags=['payments'])
logger = logging.getLogger('app.payments')


@router.post('/circulation/fees/pay', status_code=201)
def pay_fees(request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        payment = start_payment(db, user['id'])
    # Return to the address the reader is using, so the session cookie is still theirs.
    origins = request.app.state.settings.origins
    origin = request.headers.get('origin', '').rstrip('/')
    base = origin if origin in origins else origins[0]
    return {
        'ref': payment['ref'],
        'amount': payment['amount'],
        'url': vnpay.payment_url(
            payment['ref'], payment['amount'], payment['created_at'], client_ip(request),
            f'{base}/api/payments/vnpay/return',
        ),
    }


@router.get('/circulation/fees/payments/{ref}')
def payment_status(ref: Annotated[str, Path(pattern=r'^[A-Z0-9]{10,40}$')], request: Request, user: CurrentUser):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
        return find_payment(db, user['id'], ref)


@router.get('/payments/vnpay/ipn')
def vnpay_ipn(request: Request):
    """Called by VNPAY's servers. The reply tells VNPAY whether to call again."""
    params = dict(request.query_params)
    if not vnpay.verified(params):
        return {'RspCode': '97', 'Message': 'Invalid signature'}
    try:
        with request.app.state.db() as db:
            db.execute('BEGIN IMMEDIATE')
            code, message = settle_from_gateway(db, params)
    except (sqlite3.Error, psycopg.Error, Conflict, Unavailable, OSError) as exc:
        logger.warning('vnpay_ipn_failed', extra={'error_type': type(exc).__name__})
        return {'RspCode': '99', 'Message': 'Unknown error'}
    return {'RspCode': code, 'Message': message}


@router.get('/payments/vnpay/return')
def vnpay_return(request: Request):
    """Bring the browser back to the loans page. It never settles anything: only the IPN does."""
    params = dict(request.query_params)
    ref = params.get('vnp_TxnRef', '')
    known = vnpay.verified(params) and re.fullmatch(r'[A-Z0-9]{10,40}', ref)
    return RedirectResponse(f'/?vnpay={ref}#loans' if known else '/#loans', status_code=303)


@router.get('/admin/circulation/payments')
def admin_payments(
    request: Request,
    user: StaffUser,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with staff_database(request, user) as db:
        return list_payments(db, page, page_size)
