"""Paying late fees through the VNPAY sandbox: only a signed server call settles money."""

import hashlib
import hmac
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qs, parse_qsl, quote_plus, urlsplit

import pytest
from test_late_fees import _borrow, desk  # noqa: F401  (fixture)

TMN, SECRET = 'UTHTEST1', 'sandbox-secret-for-tests'


def sign(params, secret=SECRET):
    """Independent copy of the signing rule in VNPAY's sample code."""
    query = '&'.join(f'{quote_plus(k)}={quote_plus(str(params[k]))}' for k in sorted(params))
    return {**params, 'vnp_SecureHash': hmac.new(secret.encode(), query.encode(), hashlib.sha512).hexdigest()}


def result(ref, amount, code='00', state='00', **extra):
    return {
        'vnp_TmnCode': TMN, 'vnp_TxnRef': ref, 'vnp_Amount': str(amount * 100), 'vnp_ResponseCode': code,
        'vnp_TransactionStatus': state, 'vnp_TransactionNo': '14226112', 'vnp_BankCode': 'NCB',
        'vnp_OrderInfo': f'Phi tre han thu vien UTH {ref}', 'vnp_PayDate': '20261222101500', **extra,
    }


@pytest.fixture
def owing(desk, monkeypatch):  # noqa: F811
    """A reader who returned two books late and owes 6.000đ + 6.000đ, with the gateway configured."""
    monkeypatch.setenv('VNPAY_TMN_CODE', TMN)
    monkeypatch.setenv('VNPAY_HASH_SECRET', SECRET)
    app, reader, staff, books, clock = desk
    loans = [_borrow(reader, staff, book)['id'] for book in books[:2]]
    clock['day'] = date(2026, 12, 21)
    for loan in loans:
        assert staff.post(f'/api/admin/circulation/loans/{loan}/return').status_code == 200
    return app, reader, staff, books, loans


def ipn(client, params):
    response = client.get('/api/payments/vnpay/ipn', params=params)
    assert response.status_code == 200
    return response.json()['RspCode']


def pay(reader):
    response = reader.post('/api/circulation/fees/pay', headers={'Origin': 'http://localhost:5173'})
    assert response.status_code == 201, response.text
    return response.json()


def test_payment_link_follows_the_gateway_contract(owing):
    _, reader, _, _, _ = owing
    payment = pay(reader)
    link = urlsplit(payment['url'])
    params = dict(parse_qsl(link.query))
    assert f'{link.scheme}://{link.netloc}{link.path}' == 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
    received = params.pop('vnp_SecureHash')
    assert sign(params)['vnp_SecureHash'] == received
    assert params['vnp_Amount'] == '1200000' and payment['amount'] == 12000
    assert params['vnp_ReturnUrl'] == 'http://localhost:5173/api/payments/vnpay/return'
    assert params['vnp_Version'] == '2.1.0' and params['vnp_CurrCode'] == 'VND' and params['vnp_IpAddr'] == '127.0.0.1'
    created, expires = (time.strptime(params[k], '%Y%m%d%H%M%S') for k in ('vnp_CreateDate', 'vnp_ExpireDate'))
    assert time.mktime(expires) - time.mktime(created) == 15 * 60
    # Nothing that identifies the reader leaves for the gateway.
    assert params['vnp_OrderInfo'].isascii() and 'reader' not in link.query and 'example.test' not in link.query
    assert SECRET not in payment['url']
    # An unlisted origin is refused by the gate, so it can never become the return address.
    assert reader.post('/api/circulation/fees/pay', headers={'Origin': 'https://evil.example'}).status_code == 403


def test_signed_ipn_settles_every_covered_fee_once(owing):
    app, reader, staff, books, loans = owing
    summary = reader.get('/api/circulation/loans').json()['summary']
    assert summary['pay_online'] is True and 'VNPAY' in summary['borrow_block']
    payment = pay(reader)
    good = sign(result(payment['ref'], 12000))

    assert ipn(reader, {**good, 'vnp_Amount': '100'}) == '97'
    assert ipn(reader, sign(result(payment['ref'], 12000), 'another-secret')) == '97'
    assert ipn(reader, sign(result(payment['ref'], 10000))) == '04'
    assert ipn(reader, sign(result('UTH0000000000NOPE', 12000))) == '01'
    assert ipn(reader, {k: v for k, v in good.items() if k != 'vnp_SecureHash'}) == '97'
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 12000

    # VNPAY retries, sometimes at the same moment: the fee is settled exactly once.
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _: ipn(reader, good), range(4)))
    assert codes == ['00', '02', '02', '02']
    after = reader.get('/api/circulation/loans', params={'status': 'history'}).json()
    assert after['summary']['unpaid_fees'] == 0 and after['summary']['borrow_block'] is None
    assert [loan['fee']['status'] for loan in after['items']] == ['paid', 'paid']
    assert reader.get(f"/api/circulation/fees/payments/{payment['ref']}").json()['status'] == 'paid'
    assert reader.post(f'/api/circulation/books/{books[2]}/reserve').status_code == 201
    with app.state.db() as db:
        assert db.execute("SELECT count(*) FROM audit WHERE action='circulation.fee.online'").fetchone()[0] == 2

    desk_view = staff.get('/api/admin/circulation/payments').json()
    assert desk_view['counts'] == {'paid': {'count': 1, 'amount': 12000}} and desk_view['total'] == 1
    assert desk_view['items'][0]['loans'] == loans and desk_view['items'][0]['transaction_no'] == '14226112'
    noted = staff.get('/api/admin/circulation/loans', params={'status': 'returned'}).json()['items']
    assert all(loan['fee_note'] == 'VNPAY thử nghiệm, mã giao dịch 14226112' for loan in noted)
    assert 'mã giao dịch 14226112' in staff.get('/api/admin/circulation/loans/export').text
    assert reader.get('/api/admin/circulation/payments').status_code == 403


def test_return_page_never_settles_a_fee(owing):
    _, reader, _, _, _ = owing
    payment = pay(reader)
    good = sign(result(payment['ref'], 12000))
    back = reader.get('/api/payments/vnpay/return', params=good, follow_redirects=False)
    assert back.status_code == 303 and back.headers['location'] == f"/?vnpay={payment['ref']}#loans"
    assert reader.get(f"/api/circulation/fees/payments/{payment['ref']}").json()['status'] == 'pending'
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 12000

    forged = reader.get('/api/payments/vnpay/return', params={**good, 'vnp_TxnRef': '//evil.example'}, follow_redirects=False)
    assert forged.headers['location'] == '/#loans'


def test_failed_and_cancelled_payments_leave_the_fee_open(owing):
    _, reader, _, _, _ = owing
    first = pay(reader)
    assert ipn(reader, sign(result(first['ref'], 12000, code='24', state='02'))) == '00'
    seen = reader.get(f"/api/circulation/fees/payments/{first['ref']}").json()
    assert seen['status'] == 'failed' and seen['reason'] == 'Bạn đã hủy giao dịch.'
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 12000
    # A late "success" for a closed attempt changes nothing, and the reader can simply try again.
    assert ipn(reader, sign(result(first['ref'], 12000))) == '02'
    second = pay(reader)
    assert second['ref'] != first['ref']
    # A response code of success with an unfinished transaction is not a payment.
    assert ipn(reader, sign(result(second['ref'], 12000, code='00', state='01'))) == '00'
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 12000


def test_money_that_needs_a_person_is_flagged(owing):
    _, reader, staff, _, loans = owing
    payment = pay(reader)
    # The desk collects one fee while the reader is still at the gateway.
    assert staff.post(f'/api/admin/circulation/loans/{loans[0]}/fee', json={'outcome': 'paid'}).status_code == 200
    assert ipn(reader, sign(result(payment['ref'], 12000))) == '00'
    view = staff.get('/api/admin/circulation/payments').json()
    assert view['items'][0]['status'] == 'review' and view['counts']['review'] == {'count': 1, 'amount': 12000}
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 0
    # The fee the desk collected keeps its own record.
    paid = {loan['id']: loan['fee_note'] for loan in staff.get('/api/admin/circulation/loans').json()['items']}
    assert paid[loans[0]] is None and paid[loans[1]].startswith('VNPAY')


def test_suspected_fraud_waits_for_a_person(owing):
    _, reader, _, _, _ = owing
    payment = pay(reader)
    assert ipn(reader, sign(result(payment['ref'], 12000, code='07', state='07'))) == '00'
    assert reader.get(f"/api/circulation/fees/payments/{payment['ref']}").json()['status'] == 'review'
    assert reader.get('/api/circulation/loans').json()['summary']['unpaid_fees'] == 12000


def test_payment_is_refused_when_it_cannot_work(owing, monkeypatch):
    _, reader, staff, _, loans = owing
    staff.post(f'/api/admin/circulation/loans/{loans[0]}/fee', json={'outcome': 'waived', 'note': 'thử'})
    small = reader.post('/api/circulation/fees/pay')
    assert small.status_code == 409 and '10.000đ' in small.json()['detail'] and '6.000đ' in small.json()['detail']
    assert reader.get('/api/circulation/loans').json()['summary']['pay_online'] is False
    staff.post(f'/api/admin/circulation/loans/{loans[1]}/fee', json={'outcome': 'paid'})
    assert reader.post('/api/circulation/fees/pay').status_code == 409
    assert staff.post('/api/circulation/fees/pay').status_code == 409

    monkeypatch.delenv('VNPAY_HASH_SECRET')
    closed = reader.post('/api/circulation/fees/pay')
    assert closed.status_code == 409 and 'quầy thư viện' in closed.json()['detail']
    # Without a secret no callback can be trusted, not even one signed with an empty key.
    assert ipn(reader, sign(result('UTH1234567890', 12000), '')) == '97'
    assert reader.get('/health').json()['capabilities']['fee_payment'] is None


def test_attempts_are_private_limited_and_expire(owing):
    app, reader, staff, _, _ = owing
    refs = [pay(reader)['ref'] for _ in range(5)]
    assert reader.post('/api/circulation/fees/pay').status_code == 429
    assert staff.get(f'/api/circulation/fees/payments/{refs[0]}').status_code == 404
    with app.state.db() as db:
        db.execute('UPDATE fee_payments SET created_at=created_at-1000')
    assert reader.get(f'/api/circulation/fees/payments/{refs[0]}').json()['status'] == 'expired'
    assert pay(reader)['ref'] not in refs
    # The bank may confirm after the 15 minutes are over. The money still counts.
    assert ipn(reader, sign(result(refs[0], 12000))) == '00'
    assert reader.get(f'/api/circulation/fees/payments/{refs[0]}').json()['status'] == 'paid'


def test_ipn_asks_for_a_retry_when_the_database_is_down(owing, monkeypatch):
    _, reader, _, _, _ = owing
    payment = pay(reader)

    def broken(*_):
        raise OSError('database is away')

    monkeypatch.setattr('app.api.payments.settle_from_gateway', broken)
    assert ipn(reader, sign(result(payment['ref'], 12000))) == '99'
    assert parse_qs(urlsplit(payment['url']).query)['vnp_TxnRef'] == [payment['ref']]


def test_chatbot_tells_a_reader_what_can_be_paid_online(owing):
    _, reader, _, _, _ = owing
    answer = reader.post('/api/chat', json={'message': 'Tôi đang nợ bao nhiêu phí?'}).json()['answer']
    assert '12.000đ' in answer and 'qua VNPAY trong mục **Sách đang mượn**' in answer
    assert 'không trừ tiền thật' in answer and 'Phần còn lại' not in answer
