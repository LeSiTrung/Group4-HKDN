"""VNPAY PAY 2.1.0 signing and URLs, for the sandbox environment only.

Sandbox payments move no real money. Going live needs a merchant contract, so the live address is
deliberately not configurable here.
"""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

PAY_URL = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
# Measured on the sandbox's NCB test bank on 2026-12-22: 9.999đ is refused at the card step (code 10),
# 10.000đ goes through. The gateway itself opens for less, so a reader would only find out there.
MIN_AMOUNT = 10000
EXPIRE_MINUTES = 15
_VIETNAM = timezone(timedelta(hours=7))


def configured():
    return bool(os.getenv('VNPAY_TMN_CODE', '').strip() and os.getenv('VNPAY_HASH_SECRET', '').strip())


def _query(params):
    return '&'.join(f'{quote_plus(key)}={quote_plus(str(value))}' for key, value in sorted(params.items()))


def _sign(query):
    secret = os.environ['VNPAY_HASH_SECRET'].strip()
    return hmac.new(secret.encode(), query.encode(), hashlib.sha512).hexdigest()


def payment_url(txn_ref, amount, created_at, client_ip, return_url):
    """Address the reader's browser opens. `amount` is in VND, `created_at` in epoch seconds."""
    created = datetime.fromtimestamp(created_at, _VIETNAM)
    query = _query({
        'vnp_Version': '2.1.0',
        'vnp_Command': 'pay',
        'vnp_TmnCode': os.environ['VNPAY_TMN_CODE'].strip(),
        'vnp_Amount': amount * 100,
        'vnp_CurrCode': 'VND',
        'vnp_TxnRef': txn_ref,
        # ASCII only and no personal data: this text is stored by the gateway and the bank.
        'vnp_OrderInfo': f'Phi tre han thu vien UTH {txn_ref}',
        'vnp_OrderType': 'other',
        'vnp_Locale': 'vn',
        'vnp_IpAddr': client_ip,
        'vnp_ReturnUrl': return_url,
        'vnp_CreateDate': created.strftime('%Y%m%d%H%M%S'),
        'vnp_ExpireDate': (created + timedelta(minutes=EXPIRE_MINUTES)).strftime('%Y%m%d%H%M%S'),
    })
    return f'{PAY_URL}?{query}&vnp_SecureHash={_sign(query)}'


def verified(params):
    """Whether these callback parameters were signed with this merchant's secret."""
    if not configured():
        return False
    signed = {k: v for k, v in params.items() if k.startswith('vnp_') and k not in ('vnp_SecureHash', 'vnp_SecureHashType')}
    received = params.get('vnp_SecureHash', '').lower()
    return (
        hmac.compare_digest(_sign(_query(signed)).encode(), received.encode())
        and signed.get('vnp_TmnCode') == os.environ['VNPAY_TMN_CODE'].strip()
    )
