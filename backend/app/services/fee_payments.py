"""Online payment of late fees. Only VNPAY's signed server call settles a fee."""
import logging
import secrets
import time
from datetime import UTC, datetime

from fastapi import HTTPException

from . import vnpay
from .circulation import format_vnd

logger = logging.getLogger('app.payments')
MAX_OPEN_PAYMENTS = 5

# What the reader sees for the gateway's own result codes.
FAILURES = {
    '09': 'Thẻ hoặc tài khoản chưa đăng ký Internet Banking.',
    '10': 'Thông tin thẻ hoặc tài khoản không đúng quá 3 lần.',
    '11': 'Giao dịch đã hết thời gian thanh toán.',
    '12': 'Thẻ hoặc tài khoản đang bị khóa.',
    '13': 'Mã OTP không đúng.',
    '24': 'Bạn đã hủy giao dịch.',
    '51': 'Tài khoản không đủ số dư.',
    '65': 'Tài khoản đã vượt hạn mức giao dịch trong ngày.',
    '75': 'Ngân hàng đang bảo trì.',
    '79': 'Mật khẩu thanh toán không đúng quá số lần cho phép.',
}


def _iso(seconds):
    return datetime.fromtimestamp(seconds, UTC).strftime('%Y-%m-%dT%H:%M:%SZ') if seconds else None


def _lock(db):
    return ' FOR UPDATE' if getattr(db, 'postgres', False) else ''


def describe(row):
    """One payment as the reader and the desk see it. An abandoned attempt reads as expired."""
    status = row['status']
    if status == 'pending' and time.time() - row['created_at'] > vnpay.EXPIRE_MINUTES * 60:
        status = 'expired'
    return {
        'ref': row['txn_ref'],
        'amount': row['amount'],
        'status': status,
        'created_at': _iso(row['created_at']),
        'settled_at': _iso(row['settled_at']),
        'reason': FAILURES.get(row['response_code'], 'Giao dịch không thành công.') if status == 'failed' else None,
        'sandbox': True,
    }


def start_payment(db, user_id):
    """Record an attempt covering every frozen late fee of this reader."""
    if not vnpay.configured():
        raise HTTPException(409, 'Website chưa mở thanh toán trực tuyến. Bạn hãy đóng phí tại quầy thư viện.')
    loans = db.execute(
        "SELECT id, fee_amount FROM catalog_loans WHERE user_id=? AND fee_status='unpaid' ORDER BY id" + _lock(db),
        (user_id,),
    ).fetchall()
    amount = sum(loan['fee_amount'] for loan in loans)
    if not amount:
        raise HTTPException(409, 'Bạn không có phí trễ hạn nào cần đóng. Phí được chốt khi thủ thư nhận lại sách.')
    if amount < vnpay.MIN_AMOUNT:
        raise HTTPException(409, f'VNPAY chỉ nhận giao dịch từ {format_vnd(vnpay.MIN_AMOUNT)}. Bạn hãy đóng {format_vnd(amount)} tại quầy thư viện.')
    now = int(time.time())
    recent = db.execute(
        "SELECT count(*) FROM fee_payments WHERE user_id=? AND status='pending' AND created_at>?",
        (user_id, now - vnpay.EXPIRE_MINUTES * 60),
    ).fetchone()[0]
    if recent >= MAX_OPEN_PAYMENTS:
        raise HTTPException(429, 'Bạn vừa mở nhiều giao dịch liên tiếp. Hãy đợi 15 phút rồi thử lại.')
    txn_ref = f'UTH{now}{secrets.token_hex(4).upper()}'
    payment_id = db.execute(
        'INSERT INTO fee_payments(user_id, txn_ref, amount, created_at) VALUES (?, ?, ?, ?) RETURNING id',
        (user_id, txn_ref, amount, now),
    ).fetchone()[0]
    for loan in loans:
        db.execute(
            'INSERT INTO fee_payment_loans(payment_id, loan_id, amount) VALUES (?, ?, ?)',
            (payment_id, loan['id'], loan['fee_amount']),
        )
    return {'ref': txn_ref, 'amount': amount, 'created_at': now}


def settle_from_gateway(db, params):
    """Apply one verified IPN call and return VNPAY's (RspCode, Message)."""
    payment = db.execute(
        'SELECT * FROM fee_payments WHERE txn_ref=?' + _lock(db), (params.get('vnp_TxnRef', ''),),
    ).fetchone()
    if payment is None:
        return '01', 'Order not found'
    if params.get('vnp_Amount') != str(payment['amount'] * 100):
        return '04', 'Invalid amount'
    if payment['status'] != 'pending':
        return '02', 'Order already confirmed'

    code, state = params.get('vnp_ResponseCode', ''), params.get('vnp_TransactionStatus', '')
    number = params.get('vnp_TransactionNo', '')[:20]
    status = 'failed'
    if code == '07' or state == '07':
        # The bank took the money but VNPAY suspects fraud: a person has to decide.
        status = 'review'
    elif code == '00' and state == '00':
        status = 'paid'
        for item in db.execute(
            'SELECT i.amount, l.id, l.fee_status FROM fee_payment_loans i JOIN catalog_loans l ON l.id=i.loan_id '
            'WHERE i.payment_id=? ORDER BY l.id' + (' FOR UPDATE OF l' if getattr(db, 'postgres', False) else ''),
            (payment['id'],),
        ).fetchall():
            if item['fee_status'] != 'unpaid':
                # The desk collected or waived this fee meanwhile, so part of the money must go back.
                status = 'review'
                continue
            db.execute(
                "UPDATE catalog_loans SET fee_status='paid', fee_settled_at=strftime('%Y-%m-%dT%H:%M:%SZ','now'), fee_note=? WHERE id=?",
                (f'VNPAY thử nghiệm, mã giao dịch {number}', item['id']),
            )
            db.execute(
                'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
                (payment['user_id'], 'circulation.fee.online', f'loan:{item["id"]}:amount:{item["amount"]}'),
            )
    db.execute(
        'UPDATE fee_payments SET status=?, settled_at=?, response_code=?, transaction_no=?, bank_code=? WHERE id=?',
        (status, int(time.time()), code[:10], number, params.get('vnp_BankCode', '')[:20], payment['id']),
    )
    if status == 'review':
        logger.warning('fee_payment_needs_review')
    return '00', 'Confirm Success'


def find_payment(db, user_id, txn_ref):
    row = db.execute('SELECT * FROM fee_payments WHERE txn_ref=? AND user_id=?', (txn_ref, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'Không tìm thấy giao dịch này trong tài khoản của bạn.')
    return describe(row)


def list_payments(db, page, page_size):
    """Newest first, with the attempts that need a person on top."""
    counts = {
        row['status']: {'count': row['payments'], 'amount': int(row['amount'])}
        for row in db.execute('SELECT status, count(*) AS payments, sum(amount) AS amount FROM fee_payments GROUP BY status').fetchall()
    }
    rows = db.execute(
        'SELECT p.*, u.name AS reader_name, u.email AS reader_email FROM fee_payments p JOIN users u ON u.id=p.user_id '
        "ORDER BY CASE WHEN p.status='review' THEN 0 ELSE 1 END, p.id DESC LIMIT ? OFFSET ?",
        (page_size, (page - 1) * page_size),
    ).fetchall()
    loans = {}
    if rows:
        marks = ','.join('?' for _ in rows)
        for item in db.execute(
            f'SELECT payment_id, loan_id FROM fee_payment_loans WHERE payment_id IN ({marks}) ORDER BY loan_id',
            tuple(row['id'] for row in rows),
        ).fetchall():
            loans.setdefault(item['payment_id'], []).append(item['loan_id'])
    return {
        'items': [{
            **describe(row),
            'reader': {'name': row['reader_name'], 'email': row['reader_email']},
            'transaction_no': row['transaction_no'],
            'bank_code': row['bank_code'],
            'loans': loans.get(row['id'], []),
        } for row in rows],
        'total': sum(group['count'] for group in counts.values()),
        'page': page,
        'page_size': page_size,
        'counts': counts,
    }
