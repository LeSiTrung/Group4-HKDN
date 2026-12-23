"""Late fees, desk-confirmed handover, and the block on borrowing while something is owed."""

import csv
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from app.database.connection import Store
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'late-fee-test-password-123'


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A reader, a librarian and three printed books on a day the test controls."""
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    clock = {'day': date(2026, 12, 1)}
    monkeypatch.setattr('app.services.circulation.today', lambda: clock['day'])
    with TestClient(app, headers=HEADERS) as reader, TestClient(app, headers=HEADERS) as staff:
        with app.state.db() as db:
            books = [save_book(db, BookInput(
                title=f'Sách phí trễ hạn {index}', author='Tác giả', year='2024', kind='books',
                source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={700 + index}',
                checked_at=today(), published=True,
            ))['id'] for index in range(3)]
        for client, email, name in ((reader, 'reader@example.test', 'Bạn đọc'), (staff, 'desk@example.test', 'Thủ thư')):
            assert client.post('/api/auth/register', json={'email': email, 'name': name, 'password': PASSWORD}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='librarian' WHERE email='desk@example.test'")
        staff.post('/api/auth/login', json={'email': 'desk@example.test', 'password': PASSWORD})
        yield app, reader, staff, books, clock


def _borrow(reader, staff, book_id):
    loan = reader.post(f'/api/circulation/books/{book_id}/reserve').json()['loan']
    response = staff.post(f"/api/admin/circulation/loans/{loan['id']}/checkout")
    assert response.status_code == 200, response.text
    return response.json()['loan']


def test_only_the_desk_confirms_a_handover(desk):
    _, reader, staff, books, _ = desk
    reserved = reader.post(f'/api/circulation/books/{books[0]}/reserve').json()['loan']
    assert reserved['can_checkout'] is False and reserved['can_cancel'] is True
    refused = reader.post(f"/api/circulation/loans/{reserved['id']}/checkout")
    assert refused.status_code == 403 and f"#{reserved['id']}" in refused.json()['detail']

    assert staff.post(f"/api/admin/circulation/loans/{reserved['id']}/checkout").json()['loan']['can_return'] is True
    mine = reader.get('/api/circulation/loans').json()
    assert mine['items'][0]['can_return'] is False and mine['items'][0]['can_renew'] is True
    assert mine['summary']['self_service'] is False
    assert reader.post(f"/api/circulation/loans/{reserved['id']}/return").status_code == 403
    # Renewal does not move a physical book, so the reader still does it online.
    assert reader.post(f"/api/circulation/loans/{reserved['id']}/renew").status_code == 200


def test_fee_grows_daily_then_freezes_when_the_book_comes_back(desk):
    app, reader, staff, books, clock = desk
    loan = _borrow(reader, staff, books[0])
    assert loan['due_date'] == '2026-12-15'

    clock['day'] = date(2026, 12, 15)
    on_time = reader.get('/api/circulation/loans').json()
    assert on_time['items'][0]['fee'] is None and on_time['summary']['accruing_fees'] == 0

    clock['day'] = date(2026, 12, 18)
    late = reader.get('/api/circulation/loans').json()
    assert late['items'][0]['fee'] == {
        'status': 'accruing', 'days': 3, 'rate': 1000, 'amount': 3000, 'settled_at': None,
    }
    assert late['summary']['accruing_fees'] == 3000 and late['summary']['unpaid_fees'] == 0
    assert staff.post(f"/api/admin/circulation/loans/{loan['id']}/fee", json={'outcome': 'paid'}).status_code == 409

    returned = staff.post(f"/api/admin/circulation/loans/{loan['id']}/return").json()
    assert returned['loan']['fee']['status'] == 'unpaid' and returned['loan']['fee']['amount'] == 3000
    assert returned['loan']['can_settle_fee'] is True

    # Neither time nor a new rate changes what the reader already owes.
    clock['day'] = date(2027, 1, 20)
    app.state.settings.circulation_late_fee_per_day = 9000
    owed = reader.get('/api/circulation/loans', params={'status': 'unpaid_fee'}).json()
    assert owed['total'] == 1 and owed['items'][0]['fee']['amount'] == 3000 and owed['items'][0]['fee']['rate'] == 1000
    assert owed['summary']['unpaid_fees'] == 3000


def test_returning_on_time_or_with_fees_disabled_costs_nothing(desk):
    app, reader, staff, books, clock = desk
    first, second = _borrow(reader, staff, books[0]), _borrow(reader, staff, books[1])
    clock['day'] = date(2026, 12, 15)
    assert staff.post(f"/api/admin/circulation/loans/{first['id']}/return").json()['loan']['fee'] is None
    clock['day'] = date(2026, 12, 25)
    app.state.settings.circulation_late_fee_per_day = 0
    assert staff.post(f"/api/admin/circulation/loans/{second['id']}/return").json()['loan']['fee'] is None
    assert reader.post(f'/api/circulation/books/{books[2]}/reserve').status_code == 201


def test_overdue_or_unpaid_blocks_borrowing_and_renewal_until_cleared(desk):
    _, reader, staff, books, clock = desk
    late = _borrow(reader, staff, books[0])
    clock['day'] = date(2026, 12, 10)
    other = _borrow(reader, staff, books[1])
    waiting = reader.post(f'/api/circulation/books/{books[2]}/reserve').json()['loan']

    clock['day'] = date(2026, 12, 16)
    for response in (
        reader.post(f"/api/circulation/loans/{other['id']}/renew"),
        staff.post(f"/api/admin/circulation/loans/{waiting['id']}/checkout"),
    ):
        assert response.status_code == 409 and 'quá hạn chưa trả' in response.json()['detail']
    # No screen offers a renewal the server would refuse: the loan list, the book page or the chatbot.
    listed = reader.get('/api/circulation/loans').json()['items']
    assert not any(loan['can_renew'] for loan in listed if loan['status'] == 'checked_out')
    assert reader.get(f'/api/circulation/books/{books[1]}').json()['user_loan']['can_renew'] is False
    renewal = reader.post('/api/chat', json={'message': 'Gia hạn giúp tôi cuốn "Sách phí trễ hạn 1"'}).json()
    assert 'chưa gia hạn được vì bạn còn sách quá hạn' in renewal['answer'], renewal['answer']
    assert reader.post(f"/api/circulation/loans/{waiting['id']}/cancel").status_code == 200
    assert 'quá hạn chưa trả' in reader.post(f'/api/circulation/books/{books[2]}/reserve').json()['detail']

    staff.post(f"/api/admin/circulation/loans/{late['id']}/return")
    blocked = reader.post(f'/api/circulation/books/{books[2]}/reserve')
    assert blocked.status_code == 409 and '1.000đ phí trễ hạn' in blocked.json()['detail']
    assert reader.get('/api/circulation/loans').json()['summary']['borrow_block'] == blocked.json()['detail']

    assert staff.post(f"/api/admin/circulation/loans/{late['id']}/fee", json={'outcome': 'paid'}).status_code == 200
    assert reader.get('/api/circulation/loans').json()['summary']['borrow_block'] is None
    assert reader.post(f'/api/circulation/books/{books[2]}/reserve').status_code == 201
    assert reader.post(f"/api/circulation/loans/{other['id']}/renew").status_code == 200


def test_desk_settles_a_fee_once_and_leaves_an_audit_trail(desk):
    app, reader, staff, books, clock = desk
    paid, waived = _borrow(reader, staff, books[0]), _borrow(reader, staff, books[1])
    clock['day'] = date(2026, 12, 17)
    for loan in (paid, waived):
        staff.post(f"/api/admin/circulation/loans/{loan['id']}/return")
    fee_url = '/api/admin/circulation/loans/{}/fee'
    assert reader.post(fee_url.format(paid['id']), json={'outcome': 'paid'}).status_code == 403
    assert staff.post(fee_url.format(waived['id']), json={'outcome': 'waived', 'note': '  '}).status_code == 422
    assert staff.post(fee_url.format(99999), json={'outcome': 'paid'}).status_code == 404

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _: staff.post(fee_url.format(paid['id']), json={'outcome': 'paid'}).status_code, range(4)))
    assert codes == [200, 409, 409, 409]
    done = staff.post(fee_url.format(waived['id']), json={'outcome': 'waived', 'note': 'Thư viện đóng cửa'}).json()
    assert done['loan']['fee']['status'] == 'waived' and done['loan']['fee_note'] == 'Thư viện đóng cửa'
    assert 'fee_note' not in reader.get('/api/circulation/loans', params={'status': 'history'}).json()['items'][0]

    listing = staff.get('/api/admin/circulation/loans').json()
    assert listing['fees'] == {
        'unpaid': {'count': 0, 'amount': 0}, 'paid': {'count': 1, 'amount': 2000},
        'waived': {'count': 1, 'amount': 2000}, 'late_fee_per_day': 1000,
        'online': None,
    }
    with app.state.db() as db:
        entries = [tuple(row) for row in db.execute(
            "SELECT action,target FROM audit WHERE action LIKE 'circulation.fee.%' ORDER BY id")]
    assert entries == [
        ('circulation.fee.paid', f"loan:{paid['id']}:amount:2000"),
        ('circulation.fee.waived', f"loan:{waived['id']}:amount:2000"),
    ]
    rows = list(csv.DictReader(io.StringIO(
        staff.get('/api/admin/circulation/loans/export').content.decode('utf-8-sig'))))
    assert {(row['PhiTreHan'], row['TrangThaiPhi']) for row in rows} == {('2000', 'Đã đóng'), ('2000', 'Đã miễn')}


def test_desk_finds_a_loan_by_the_slip_code_the_reader_reads_out(desk):
    _, reader, staff, books, _ = desk
    first, second = _borrow(reader, staff, books[0]), _borrow(reader, staff, books[1])

    def found(q):
        return [loan['id'] for loan in staff.get('/api/admin/circulation/loans', params={'q': q}).json()['items']]

    assert found(f"#{first['id']}") == [first['id']]
    assert found(f"# {second['id']}") == [second['id']]
    assert found('#999999999') == []
    # Without the hash a number may be a slip code or part of a title such as "Sách phí trễ hạn 1".
    assert set(found('1')) == {first['id'], second['id']}
    assert found('trễ hạn 1') == [second['id']]


def test_reader_sees_the_book_due_soonest_first(desk):
    _, reader, staff, books, clock = desk
    late = _borrow(reader, staff, books[0])
    clock['day'] = date(2026, 12, 10)
    later = _borrow(reader, staff, books[1])
    reserved = reader.post(f'/api/circulation/books/{books[2]}/reserve').json()['loan']
    order = [loan['id'] for loan in reader.get('/api/circulation/loans').json()['items']]
    assert order == [late['id'], later['id'], reserved['id']]


def test_account_with_an_unpaid_fee_cannot_be_deleted(desk):
    _, reader, staff, books, clock = desk
    loan = _borrow(reader, staff, books[0])
    clock['day'] = date(2026, 12, 20)
    staff.post(f"/api/admin/circulation/loans/{loan['id']}/return")
    blocked = reader.request('DELETE', '/api/auth/me', json={'password': PASSWORD})
    assert blocked.status_code == 409 and 'phí trễ hạn' in blocked.json()['detail']
    staff.post(f"/api/admin/circulation/loans/{loan['id']}/fee", json={'outcome': 'paid'})
    assert reader.request('DELETE', '/api/auth/me', json={'password': PASSWORD}).status_code == 200


@pytest.mark.own_database
def test_existing_database_gains_fee_columns_without_losing_loans(tmp_path):
    path = tmp_path / 'library.sqlite3'
    Store(path)
    raw = sqlite3.connect(path)
    raw.executescript('''
        PRAGMA foreign_keys=OFF;
        DROP TABLE catalog_loans;
        CREATE TABLE catalog_loans (id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL,
          user_id INTEGER NOT NULL, status TEXT NOT NULL, reserved_at TEXT NOT NULL DEFAULT '', checked_out_at TEXT,
          due_date TEXT, returned_at TEXT, renewed INTEGER NOT NULL DEFAULT 0);
        INSERT INTO catalog_loans(book_id,user_id,status,due_date) VALUES (1,1,'returned','2026-01-01');
    ''')
    raw.close()
    for _ in range(2):  # Opening twice must not add the columns again.
        with Store(path).connect() as db:
            row = db.execute('SELECT status,fee_status,fee_amount,fee_note FROM catalog_loans').fetchone()
    assert tuple(row) == ('returned', 'none', 0, None)
