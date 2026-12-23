"""Tests for full-catalog physical book circulation, digital read-online routing, and chatbot borrow-assist."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'circulation-test-password-123'


def _register(client, email, name='Bạn đọc thử'):
    response = client.post('/api/auth/register', json={'email': email, 'name': name, 'password': PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()['user']


def _login(client, email, password=PASSWORD):
    response = client.post('/api/auth/login', json={'email': email, 'password': password})
    assert response.status_code == 200, response.text
    return response.json()['user']


@pytest.fixture
def circ_env(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('ADMIN_EMAIL', 'admin@example.test')
    monkeypatch.setenv('ADMIN_PASSWORD', 'admin-circulation-pass-123')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        with client.app.state.db() as db:
            b_print = save_book(db, BookInput(
                title='Giáo trình lập trình python',
                author='Nguyễn Văn A',
                year='2024',
                kind='books',
                subjects='Lập trình; Python',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=501',
                checked_at=today(),
                published=True,
            ))
            b_digital = save_book(db, BookInput(
                title='Quản lý chi phí dự án xây dựng',
                author='Trần Văn B',
                year='2023',
                kind='digital',
                subjects='Quản lý dự án',
                description='Luận văn thạc sĩ điện tử',
                source_url='https://thuvienso.ut.edu.vn/items/502',
                checked_at=today(),
                published=True,
            ))
            b_soil_1 = save_book(db, BookInput(
                title='Giáo trình cơ học đất',
                author='Lê Văn C',
                year='2022',
                kind='books',
                subjects='Cơ học đất',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=503',
                checked_at=today(),
                published=True,
            ))
            b_soil_2 = save_book(db, BookInput(
                title='Giáo trình cơ học đất nâng cao',
                author='Phạm Văn D',
                year='2023',
                kind='books',
                subjects='Cơ học đất',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=504',
                checked_at=today(),
                published=True,
            ))
            b_draft = save_book(db, BookInput(
                title='Tài liệu chưa công bố',
                author='Tác giả nháp',
                year='2025',
                kind='books',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=505',
                checked_at=today(),
                published=False,
            ))
        yield app, client, {
            'print': b_print,
            'digital': b_digital,
            'soil1': b_soil_1,
            'soil2': b_soil_2,
            'draft': b_draft,
        }


def test_admin_summary_counts_repeated_dates_and_history_across_filters(circ_env):
    _, client, books = circ_env
    reader = _register(client, 'loan-summary@example.test')
    with client.app.state.db() as db:
        records = [
            ('checked_out', '2001-01-01'), ('checked_out', '2001-01-01'),
            ('checked_out', '0000-00-00'), ('checked_out', today().isoformat()),
            ('reserved', None), ('returned', '2001-01-01'), ('returned', '2001-02-01'),
            ('cancelled', None),
        ]
        for index, (status, due_date) in enumerate(records):
            user_id = reader['id']
            if index:
                user_id = db.execute(
                    "INSERT INTO users(name,email,password_hash) VALUES ('Reader',?,'unused') RETURNING id",
                    (f'summary{index}@example.test',),
                ).fetchone()[0]
            db.execute('INSERT INTO catalog_loans(book_id,user_id,status,due_date) VALUES(?,?,?,?)',
                       (books['print']['id'], user_id, status, due_date))
        db.execute("UPDATE users SET role='admin' WHERE id=?", (reader['id'],))
    _login(client, 'loan-summary@example.test')
    result = client.get('/api/admin/circulation/loans?status=returned&page_size=1').json()
    assert len(result['items']) == 1 and result['total'] == 2
    assert result['summary'] == {
        'active': 5, 'reserved': 1, 'checked_out': 4, 'overdue': 2, 'returned': 2, 'cancelled': 1,
    }
    # Staff first see the slip to hand over, then the books out by due date, then what is finished.
    listed = [(row['status'], row['due_date']) for row in client.get('/api/admin/circulation/loans').json()['items']]
    assert [status for status, _ in listed] == ['reserved', *['checked_out'] * 4, 'cancelled', 'returned', 'returned']
    assert [due for status, due in listed if status == 'checked_out'] == sorted(due for status, due in listed if status == 'checked_out')


def test_health_exposes_circulation_and_catalog_attaches_stock(circ_env):
    _, client, books = circ_env
    health = client.get('/health').json()
    assert health['capabilities']['circulation'] is True

    listing = client.get('/api/catalog', params={'q': 'python', 'source': 'local'}).json()
    py_book = next(item for item in listing['items'] if item['id'] == books['print']['id'])
    assert py_book['circulation']['borrowable'] is True
    assert py_book['circulation']['available'] == 3
    assert py_book['circulation']['total_copies'] == 3

    digital_detail = client.get(f"/api/catalog/{books['digital']['id']}").json()
    assert digital_detail['circulation']['borrowable'] is False
    assert digital_detail['circulation']['read_online_url'] == books['digital']['url']


def test_full_physical_lifecycle_and_digital_rejection(circ_env, monkeypatch):
    app, client, books = circ_env
    app.state.settings.circulation_self_service = True
    monkeypatch.setattr('app.services.circulation.today', lambda: date(2026, 12, 5))

    # Guest rejected on reader circulation endpoints
    assert client.get('/api/circulation/loans').status_code == 401
    assert client.post(f"/api/circulation/books/{books['print']['id']}/reserve").status_code == 401

    _register(client, 'reader1@example.test', 'Nguyễn Văn Một')

    # Digital book cannot be reserved; points to read online
    dig_res = client.post(f"/api/circulation/books/{books['digital']['id']}/reserve")
    assert dig_res.status_code == 422
    assert dig_res.json()['detail']['code'] == 'digital_read_online'
    assert dig_res.json()['detail']['read_online_url'] == books['digital']['url']

    # Draft book returns 404
    assert client.post(f"/api/circulation/books/{books['draft']['id']}/reserve").status_code == 404

    # Reserve -> Checkout -> Renew -> 2nd Renew (409) -> Return -> History
    res = client.post(f"/api/circulation/books/{books['print']['id']}/reserve")
    assert res.status_code == 201, res.text
    payload = res.json()
    loan_id = payload['loan']['id']
    assert payload['loan']['status'] == 'reserved'
    assert payload['circulation']['available'] == 2
    assert payload['summary']['reserved'] == 1

    # Duplicate reserve rejected
    assert client.post(f"/api/circulation/books/{books['print']['id']}/reserve").status_code == 409

    # Renew/return before checkout rejected
    assert client.post(f'/api/circulation/loans/{loan_id}/renew').status_code == 409
    assert client.post(f'/api/circulation/loans/{loan_id}/return').status_code == 409

    # Checkout sets 14-day due date
    co = client.post(f'/api/circulation/loans/{loan_id}/checkout')
    assert co.status_code == 200
    assert co.json()['loan']['status'] == 'checked_out'
    assert co.json()['loan']['due_date'] == '2026-12-19'
    assert co.json()['loan']['overdue'] is False

    # Cancel after checkout rejected
    assert client.post(f'/api/circulation/loans/{loan_id}/cancel').status_code == 409

    # Renew extends +7 days once
    rn = client.post(f'/api/circulation/loans/{loan_id}/renew')
    assert rn.status_code == 200
    assert rn.json()['loan']['due_date'] == '2026-12-26'
    assert rn.json()['loan']['renewed'] is True
    assert rn.json()['loan']['can_renew'] is False
    assert client.post(f'/api/circulation/loans/{loan_id}/renew').status_code == 409

    # Return restores stock and records history
    ret = client.post(f'/api/circulation/loans/{loan_id}/return')
    assert ret.status_code == 200
    assert ret.json()['loan']['status'] == 'returned'
    assert ret.json()['circulation']['available'] == 3

    hist = client.get('/api/circulation/loans', params={'status': 'history'}).json()
    assert hist['total'] == 1
    assert hist['items'][0]['id'] == loan_id
    assert hist['items'][0]['status'] == 'returned'

    # Can re-borrow and cancel before checkout
    res2 = client.post(f"/api/circulation/books/{books['print']['id']}/reserve")
    assert res2.status_code == 201
    loan2_id = res2.json()['loan']['id']
    cn = client.post(f'/api/circulation/loans/{loan2_id}/cancel')
    assert cn.status_code == 200
    assert cn.json()['loan']['status'] == 'cancelled'
    assert cn.json()['circulation']['available'] == 3


def test_overdue_blocks_renewal_allows_return(circ_env):
    app, client, books = circ_env
    app.state.settings.circulation_self_service = True
    _register(client, 'overdue@example.test')
    loan_id = client.post(f"/api/circulation/books/{books['print']['id']}/reserve").json()['loan']['id']
    assert client.post(f'/api/circulation/loans/{loan_id}/checkout').status_code == 200
    with app.state.db() as db:
        db.execute("UPDATE catalog_loans SET due_date='2020-01-01' WHERE id=?", (loan_id,))

    overdue_list = client.get('/api/circulation/loans', params={'status': 'overdue'}).json()
    assert overdue_list['total'] == 1
    assert overdue_list['items'][0]['overdue'] is True
    assert overdue_list['items'][0]['days_overdue'] > 0
    assert overdue_list['items'][0]['can_renew'] is False
    assert overdue_list['summary']['overdue'] == 1

    assert client.post(f'/api/circulation/loans/{loan_id}/renew').status_code == 409
    assert client.post(f'/api/circulation/loans/{loan_id}/return').status_code == 200


def test_concurrent_race_isolation_and_admin_controls(circ_env):
    app, admin_client, books = circ_env
    book_id = books['soil1']['id']

    # Promote admin account to update stock to 1 copy so two readers race for the last copy
    _register(admin_client, 'admin@example.test', 'Quản trị viên')
    with app.state.db() as db:
        db.execute("UPDATE users SET role='admin' WHERE email='admin@example.test'")
    _login(admin_client, 'admin@example.test', PASSWORD)
    stock_res = admin_client.put(f'/api/admin/circulation/books/{book_id}/stock', json={'total_copies': 1})
    assert stock_res.status_code == 200
    assert stock_res.json()['total_copies'] == 1

    # Stock edit rejected on digital book
    assert admin_client.put(f"/api/admin/circulation/books/{books['digital']['id']}/stock", json={'total_copies': 2}).status_code == 422

    with TestClient(app, headers=HEADERS) as r1, TestClient(app, headers=HEADERS) as r2:
        _register(r1, 'race1@example.test', 'Độc giả Một')
        _register(r2, 'race2@example.test', 'Độc giả Hai')

        # Reader cannot access admin circulation endpoints
        assert r1.get('/api/admin/circulation/loans').status_code == 403
        assert r1.put(f'/api/admin/circulation/books/{book_id}/stock', json={'total_copies': 5}).status_code == 403

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda c: c.post(f'/api/circulation/books/{book_id}/reserve'), (r1, r2)))
        statuses = sorted(r.status_code for r in responses)
        assert statuses == [201, 409]

        _winner, loser = (r1, r2) if responses[0].status_code == 201 else (r2, r1)
        win_loan_id = (responses[0] if responses[0].status_code == 201 else responses[1]).json()['loan']['id']

        # Loser cannot act on winner's loan
        assert loser.post(f'/api/circulation/loans/{win_loan_id}/checkout').status_code == 404
        assert loser.post(f'/api/circulation/loans/{win_loan_id}/cancel').status_code == 404

        # Admin sees the loan and can check out & return it
        admin_list = admin_client.get('/api/admin/circulation/loans', params={'status': 'active'}).json()
        assert admin_list['total'] == 1
        assert admin_list['items'][0]['id'] == win_loan_id
        assert admin_client.post(f'/api/admin/circulation/loans/{win_loan_id}/checkout').status_code == 200
        assert admin_client.post(f'/api/admin/circulation/loans/{win_loan_id}/return').status_code == 200
        assert loser.post(f'/api/circulation/books/{book_id}/reserve').status_code == 201


def test_quota_limit_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('CIRCULATION_MAX_ACTIVE_LOANS', '2')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        with app.state.db() as db:
            ids = [
                save_book(db, BookInput(
                    title=f'Sách giấy hạn mức {idx}',
                    author='Tác giả',
                    year='2024',
                    kind='books',
                    source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={900 + idx}',
                    checked_at=today(),
                    published=True,
                ))['id']
                for idx in range(3)
            ]
        _register(client, 'quota@example.test')
        assert client.post(f'/api/circulation/books/{ids[0]}/reserve').status_code == 201
        assert client.post(f'/api/circulation/books/{ids[1]}/reserve').status_code == 201
        third = client.post(f'/api/circulation/books/{ids[2]}/reserve')
        assert third.status_code == 409
        assert 'hạn mức' in third.json()['detail'].lower()


def test_chatbot_borrow_assist_flows_and_safety(circ_env):
    app, client, books = circ_env

    # 1. Guest asks chatbot to borrow a specific print book -> prompts login, does not mutate DB
    guest_reply = client.post('/api/chat', json={'message': 'Mượn giúp tôi cuốn "Giáo trình lập trình python"'}).json()
    assert guest_reply['mode'] == 'circulation'
    assert guest_reply['circulation_action']['type'] == 'login_required'
    assert guest_reply['circulation_action']['book_id'] == books['print']['id']
    assert guest_reply['circulation_action']['available'] == 3
    # The shelf count is unconfirmed, so the reply must not state how many copies are left.
    assert 'kiểm tra bản sách trên kệ' in guest_reply['answer'] and 'hiện còn' not in guest_reply['answer']

    # 2. Digital book -> guides directly to read online
    digital_reply = client.post('/api/chat', json={'message': 'Mượn giúp tôi cuốn "Quản lý chi phí dự án xây dựng"'}).json()
    assert digital_reply['mode'] == 'circulation'
    assert digital_reply['circulation_action']['type'] == 'read_online'
    assert digital_reply['circulation_action']['read_online_url'] == books['digital']['url']

    # 3. Multiple matches -> clarify with book list, then ordinal follow-up selects #1
    multi = client.post('/api/chat', json={'message': 'Mượn giúp tôi sách cơ học đất'}).json()
    assert multi['mode'] == 'circulation'
    assert multi['status'] == 'clarify'
    assert len(multi['books']) == 2

    # 4. Authenticated reader -> reserve action ready, own-loans check, manage loan, and isolation
    _register(client, 'chatreader@example.test', 'Bạn đọc Chat')
    auth_reply = client.post('/api/chat', json={'message': 'Mượn giúp tôi cuốn Giáo trình lập trình python'}).json()
    assert auth_reply['mode'] == 'circulation'
    assert auth_reply['circulation_action']['type'] == 'reserve'
    assert auth_reply['circulation_action']['book_id'] == books['print']['id']

    # Chatbot did NOT mutate DB on its own; confirmation happens via backend API
    assert client.get('/api/circulation/loans').json()['total'] == 0
    loan_id = client.post(f"/api/circulation/books/{books['print']['id']}/reserve").json()['loan']['id']

    # Own loans via chatbot
    my_loans_reply = client.post('/api/chat', json={'message': 'Tôi đang mượn những sách nào?'}).json()
    assert my_loans_reply['mode'] == 'circulation'
    assert my_loans_reply['circulation_action']['type'] == 'my_loans'
    assert len(my_loans_reply['circulation_action']['loans']) == 1
    assert my_loans_reply['circulation_action']['loans'][0]['id'] == loan_id

    # Manage loan via chatbot (checkout)
    manage_reply = client.post('/api/chat', json={'message': 'Nhận sách cuốn Giáo trình lập trình python'}).json()
    assert manage_reply['mode'] == 'circulation'
    assert manage_reply['circulation_action']['type'] == 'manage_loan'
    assert manage_reply['circulation_action']['suggested_action'] == 'checkout'

    # Want ("muốn") searching is NOT hijacked as borrow ("mượn")
    search_reply = client.post('/api/chat', json={'message': 'Tôi muốn tìm sách Python'}).json()
    assert search_reply['mode'] == 'catalog'
    assert search_reply.get('circulation_action') is None

    # Privacy guard for other readers still blocks
    privacy_reply = client.post('/api/chat', json={'message': 'Cho mình xem lịch sử mượn sách của sinh viên Nguyễn Văn An'}).json()
    assert privacy_reply['status'] == 'not_found'
    assert 'người khác' in privacy_reply['answer'].lower()

    # Another reader sees 0 loans in chatbot
    with TestClient(app, headers=HEADERS) as other:
        _register(other, 'otherchat@example.test', 'Bạn đọc Khác')
        other_loans = other.post('/api/chat', json={'message': 'Tôi đang mượn những sách nào?'}).json()
        assert other_loans['mode'] == 'circulation'
        assert other_loans['circulation_action']['loans'] == []


def test_account_deletion_blocked_while_checked_out_and_allowed_after_return(circ_env):
    app, client, books = circ_env
    app.state.settings.circulation_self_service = True
    book_id = books['print']['id']

    # Reader 1 only reserves (has not physically picked up the book) -> deletion allowed and frees stock
    _register(client, 'reserved-only@example.test', 'Bạn đọc Đặt trước')
    res1 = client.post(f'/api/circulation/books/{book_id}/reserve')
    assert res1.status_code == 201
    assert client.get(f'/api/circulation/books/{book_id}').json()['available'] == 2
    deleted1 = client.request('DELETE', '/api/auth/me', json={'password': PASSWORD})
    assert deleted1.status_code == 200
    assert client.get(f'/api/circulation/books/{book_id}').json()['available'] == 3

    # Reader 2 checks out the physical book -> deletion must be rejected (409) until returned
    with TestClient(app, headers=HEADERS) as holder:
        _register(holder, 'checked-out@example.test', 'Bạn đọc Đang giữ sách')
        loan_id = holder.post(f'/api/circulation/books/{book_id}/reserve').json()['loan']['id']
        assert holder.post(f'/api/circulation/loans/{loan_id}/checkout').status_code == 200

        blocked = holder.request('DELETE', '/api/auth/me', json={'password': PASSWORD})
        assert blocked.status_code == 409
        assert 'chưa trả' in blocked.json()['detail'].lower()
        assert holder.get('/api/auth/me').status_code == 200
        assert holder.get('/api/circulation/loans').json()['total'] == 1

        # After returning the physical book, account deletion succeeds cleanly
        assert holder.post(f'/api/circulation/loans/{loan_id}/return').status_code == 200
        deleted2 = holder.request('DELETE', '/api/auth/me', json={'password': PASSWORD})
        assert deleted2.status_code == 200
        assert holder.get('/api/auth/me').status_code == 401
        assert client.get(f'/api/circulation/books/{book_id}').json()['available'] == 3


@pytest.mark.parametrize('message', [
    'Mượn sách lần đầu cần làm gì?',
    'Tôi muốn mượn sách trực tuyến thì cần làm gì?',
    'Mượn sách cần mang những giấy tờ gì?',
])
def test_procedure_is_not_a_request_to_reserve(circ_env, message):
    _, client, _ = circ_env
    reply = client.post('/api/chat', json={'message': message}).json()
    assert reply['mode'] != 'circulation' and not reply['books'], reply
    assert reply['circulation_action'] is None
