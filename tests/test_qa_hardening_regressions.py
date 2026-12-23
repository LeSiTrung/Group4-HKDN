"""Hardening regressions for security, SSE abort, SQLite WAL concurrency, admin, and Vietnamese NLU."""
import asyncio
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress

import anyio
import pytest
from app.api import admin, chat
from app.database.connection import Store
from app.main import create_app
from app.security import RequestGate
from app.services.catalog import BookInput, save_book
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from fastapi.testclient import TestClient

from scripts.prepare_candidate import prepare_snapshot

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'Hardening-regression-pw-123'


def _find_request_gate(app):
    node = app.middleware_stack
    while node is not None:
        if isinstance(node, RequestGate):
            return node
        node = getattr(node, 'app', None)
    return None


def test_forged_session_cookies_cannot_bypass_rate_limits_or_churn_lru(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=False)
    with TestClient(app, headers=HEADERS) as client:
        # 1. Forged cookies on /api/auth/register stay strictly IP-capped at 10/min (never widened to 60/min).
        reg_statuses = []
        for idx in range(13):
            res = client.post(
                '/api/auth/register',
                json={'name': f'User {idx}', 'email': f'reg{idx}@example.test', 'password': PASSWORD},
                headers={'Cookie': f'library_session=forged-reg-{idx}'},
            )
            reg_statuses.append(res.status_code)
        assert reg_statuses[:10] == [201] * 10
        assert all(code == 429 for code in reg_statuses[10:])

        # 2. Forged cookies on /api/speech stay strictly IP-capped at 20/min (never widened to 120/min).
        speech_statuses = []
        for idx in range(23):
            res = client.post(
                '/api/speech',
                json={'text': 'Xin chào'},
                headers={'Cookie': f'library_session=forged-speech-{idx}'},
            )
            speech_statuses.append(res.status_code)
        assert all(code == 503 for code in speech_statuses[:20])
        assert all(code == 429 for code in speech_statuses[20:])

        # 3. Rotating forged cookies on /api/catalog never allocates new session keys in RequestGate.hits.
        gate = _find_request_gate(app)
        assert gate is not None
        before_keys = set(gate.hits.keys())
        for idx in range(25):
            r = client.get(
                '/api/catalog',
                params={'q': 'Olympic', 'source': 'local'},
                headers={'Cookie': f'library_session=forged-lru-{idx}'},
            )
            assert r.status_code == 200
        added_keys = set(gate.hits.keys()) - before_keys
        assert all(not (isinstance(key[0], str) and key[0].startswith('s:')) for key in added_keys)


def test_verified_sessions_behind_same_ip_get_isolated_api_buckets(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=False)
    with (
        TestClient(app, headers=HEADERS) as c1,
        TestClient(app, headers=HEADERS) as c2,
    ):
        assert c1.post('/api/auth/register', json={'name': 'A', 'email': 'nat-a@example.test', 'password': PASSWORD}).status_code == 201
        assert c2.post('/api/auth/register', json={'name': 'B', 'email': 'nat-b@example.test', 'password': PASSWORD}).status_code == 201
        for _ in range(120):
            assert c1.get('/api/conversations').status_code == 200
        assert c1.get('/api/conversations').status_code == 429
        assert c2.get('/api/conversations').status_code == 200


def test_admin_status_aggregates_empty_mode_and_status_without_key_collision(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        reg = client.post('/api/auth/register', json={'name': 'Admin', 'email': 'status-admin@example.test', 'password': PASSWORD})
        assert reg.status_code == 201
        uid = reg.json()['user']['id']
        with client.app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (uid,))
            cid = db.execute("INSERT INTO conversations(user_id,title) VALUES (?,'Test')", (uid,)).lastrowid
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','A1','answered','faq')", (cid,))
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','A2','answered','faq')", (cid,))
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','A3','','')", (cid,))
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','A4','clarify','catalog')", (cid,))
        payload = client.get('/api/admin/status').json()
        chatbot = payload['overview']['chatbot']
        assert chatbot['assistant_messages'] == 4
        assert chatbot['by_mode']['faq'] == 3
        assert chatbot['by_mode']['catalog'] == 1
        assert chatbot['by_status']['answered'] == 3
        assert chatbot['by_status']['clarify'] == 1
        assert sum(chatbot['by_mode'].values()) == chatbot['assistant_messages']
        assert sum(chatbot['by_status'].values()) == chatbot['assistant_messages']


def test_sse_stream_abort_cancels_persistence_and_prevents_ghost_turns(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        reg = client.post('/api/auth/register', json={'name': 'SSE Abort', 'email': 'sse-abort@example.test', 'password': PASSWORD})
        assert reg.status_code == 201
        uid = reg.json()['user']['id']
        with app.state.db() as db:
            user = dict(db.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone())
            user['_session_token_hash'] = db.execute('SELECT token_hash FROM sessions WHERE user_id=?', (uid,)).fetchone()[0]
            user['_secure_cookies'] = False

        # Seed one completed turn so we can test aborting a follow-up on an existing conversation too.
        first = client.post('/api/chat', json={'message': 'Xin chào'}).json()
        existing_cid = first['conversation_id']

        started = threading.Event()
        release = threading.Event()
        finished_worker = threading.Event()

        def slow_answer(message, history=None):
            started.set()
            release.wait(timeout=5)
            finished_worker.set()
            return {'answer': 'Slow ghost answer', 'status': 'answered', 'sources': [], 'suggestions': [], 'mode': 'faq'}

        original_answer = app.state.answer
        app.state.answer = slow_answer

        class FakeRequest:
            def __init__(self, target_app):
                self.app = target_app

        async def abort_stream(payload):
            response = await chat.chat_stream(payload, FakeRequest(app), user)
            gen = response.body_iterator
            first_chunk = await anext(gen)
            assert 'event: status' in first_chunk
            # Advance generator into queue.get() just like Starlette StreamingResponse, then cancel on disconnect.
            pending_next = asyncio.create_task(anext(gen))
            assert await anyio.to_thread.run_sync(started.wait, 5)
            pending_next.cancel()
            with suppress(asyncio.CancelledError):
                await pending_next
            await gen.aclose()
            release.set()
            assert await anyio.to_thread.run_sync(finished_worker.wait, 5)
            await asyncio.sleep(0.05)

        # Case 1: Abort on a brand new conversation leaves 0 new conversations.
        asyncio.run(abort_stream(chat.ChatRequest(message='Abort new chat')))
        with app.state.db() as db:
            assert db.execute('SELECT count(*) FROM conversations WHERE user_id=?', (uid,)).fetchone()[0] == 1

        # Case 2: Abort on existing conversation leaves no ghost turn and next send does not 409.
        started.clear()
        release.clear()
        finished_worker.clear()
        asyncio.run(abort_stream(chat.ChatRequest(message='Abort existing chat', conversation_id=existing_cid)))
        with app.state.db() as db:
            assert db.execute('SELECT count(*) FROM messages WHERE conversation_id=?', (existing_cid,)).fetchone()[0] == 2

        app.state.answer = original_answer
        follow = client.post('/api/chat', json={'message': 'Tiếp tục bình thường', 'conversation_id': existing_cid})
        assert follow.status_code == 200
        assert follow.json()['conversation_id'] == existing_cid


@pytest.mark.parametrize('query', [
    'Cho mình xem lịch sử mượn sách của sinh viên Nguyễn Văn An',
    'Xem hạn trả của bạn Trần Thị Bình',
    'Kiểm tra tài khoản thư viện của sinh viên Lê Văn Cường',
    'Sinh viên Nguyễn Văn An đang mượn sách gì?',
    'Cho em xem sách đang mượn của độc giả Phạm Văn Dũng',
])
def test_named_other_reader_loan_queries_refused_by_privacy_guard(tmp_path, monkeypatch, query):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        resp = client.post('/api/chat', json={'message': query}).json()
        assert resp['status'] == 'not_found', (query, resp)
        assert resp['mode'] == 'faq', (query, resp)
        assert not resp['books'], (query, resp)
        assert 'không thể xem hoặc tiết lộ' in resp['answer'].lower(), (query, resp)


def test_book_id_handles_nested_quotes_and_surfaces_known_metadata_without_summary(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        with client.app.state.db() as db:
            no_summary = save_book(db, BookInput(
                title='Quản lý dự án "Xây dựng" và "Vận tải"',
                author='Trần Văn B',
                year='2023',
                kind='books',
                subjects='Quản lý dự án',
                description=(
                    'Thông tin xuất bản: NXB Xây dựng, 2023\n'
                    'Dạng tài liệu: Sách truyền thống\n'
                    'Chỉ số Phân loại thập phân Dewey: 658.4'
                ),
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=55501',
                checked_at=today(),
                published=True,
            ))
            with_summary = save_book(db, BookInput(
                title='Lập trình "Python" và "AI"',
                author='Nguyễn Văn A',
                year='2024',
                kind='books',
                subjects='Python; AI',
                description='Thông tin xuất bản: NXB Khoa học, 2024\nDạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=55502',
                checked_at=today(),
                published=True,
            ))
            db.execute(
                'INSERT INTO book_marc(book_id,source_url,checked_at,snapshot_sha256,subjects,summary,audience) VALUES (?,?,?,?,?,?,?)',
                (with_summary['id'], with_summary['url'], today().isoformat(), 'b' * 64, 'Python', 'Tóm tắt chuẩn MARC về Python và AI.', ''),
            )

        r1 = client.post('/api/chat', json={
            'message': f'Cho tôi biết thông tin và tóm tắt tài liệu "{no_summary["title"]}"',
            'book_id': no_summary['id'],
        }).json()
        assert r1['mode'] == 'catalog' and r1['status'] == 'needs_confirmation', r1
        assert [b['id'] for b in r1['books']] == [no_summary['id']]
        for expected in ('Trần Văn B', '2023', 'NXB Xây dựng, 2023', 'sách giấy', '658.4', 'chưa xác nhận tóm tắt nội dung'):
            assert expected in r1['answer'], (expected, r1['answer'])

        r2 = client.post('/api/chat', json={
            'message': f'Cho tôi biết thông tin và tóm tắt tài liệu "{with_summary["title"]}"',
            'book_id': with_summary['id'],
        }).json()
        assert r2['mode'] == 'catalog' and r2['status'] == 'answered', r2
        assert [b['id'] for b in r2['books']] == [with_summary['id']]
        assert 'Nguyễn Văn A' in r2['answer'] and 'Tóm tắt chuẩn MARC về Python và AI.' in r2['answer']


def test_direct_quoted_co_attributes_and_mixed_nlu_regressions(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        with client.app.state.db() as db:
            save_book(db, BookInput(
                title='Giáo trình lập trình python',
                author='Nguyễn Văn A',
                year='2024',
                kind='books',
                subjects='Python',
                description='Dạng tài liệu: Sách truyền thống\nChỉ số Phân loại thập phân Dewey: 005.133',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=66601',
                checked_at=today(),
                published=True,
            ))
            save_book(db, BookInput(
                title='Cơ học đất',
                author='Lê Văn C',
                year='2016',
                kind='books',
                subjects='Cơ học đất',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=66602',
                checked_at=today(),
                published=True,
            ))

        # Quoted multi-attribute query with 'có' must resolve cleanly (not_found for missing title, answered for known).
        r_missing = client.post('/api/chat', json={'message': 'Sách "Không tồn tại 12345" có ISBN là gì và ở kệ nào?'}).json()
        assert r_missing['status'] == 'not_found' and r_missing['mode'] == 'catalog', r_missing

        r_shelf = client.post('/api/chat', json={'message': 'Cho tôi hỏi sách "Giáo trình lập trình python" có ở kệ nào không?'}).json()
        assert r_shelf['status'] == 'answered' and r_shelf['mode'] == 'catalog' and '005.133' in r_shelf['answer'], r_shelf

        # Mixed book search + closing hours answers both halves.
        r_mix = client.post('/api/chat', json={'message': 'Tìm sách Python và cho biết thư viện mấy giờ đóng cửa'}).json()
        assert [book['title'] for book in r_mix['books']] == ['Giáo trình lập trình python'], r_mix
        assert '18:30' in r_mix['answer'] and 'tài liệu phù hợp' in r_mix['answer'], r_mix

        # Combined lookup + leading-ordinal attribute resolves the exact book year.
        r_ord = client.post('/api/chat', json={'message': 'Tìm sách về cơ học đất và cuốn đầu tiên xuất bản năm nào?'}).json()
        assert r_ord['status'] == 'answered' and r_ord['mode'] == 'catalog' and '2016' in r_ord['answer'], r_ord

        # Loan-duration question mentioning 'cuốn <topic>' stays in-scope as needs_confirmation.
        r_loan = client.post('/api/chat', json={'message': 'Mình muốn mượn cuốn Python tối đa được mấy ngày?'}).json()
        assert r_loan['status'] == 'needs_confirmation' and 'ngoài phạm vi' not in r_loan['answer'].lower(), r_loan


def test_catalog_html_angle_brackets_never_call_live_opac(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setattr('app.services.integrations.search_catalog', lambda *a, **k: pytest.fail('HTML query must not reach live OPAC'))
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        auto_res = client.get('/api/catalog', params={'q': '<img src=x onerror=alert(1)>', 'source': 'auto'})
        assert auto_res.status_code == 200
        assert auto_res.json()['source'] == 'local' and auto_res.json()['items'] == []

        opac_res = client.get('/api/catalog', params={'q': '<script>alert(1)</script>', 'source': 'opac'})
        assert opac_res.status_code == 422


def test_admin_crawl_validates_url_upfront_and_handles_concurrent_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        assert client.post('/api/auth/register', json={'name': 'Admin', 'email': 'crawl-admin@example.test', 'password': PASSWORD}).status_code == 201
        with client.app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")

        for bad_url in ('http://127.0.0.1/internal', 'https://evil.example/page', 'https://user:pass@lic.ut.edu.vn/'):
            resp = client.post('/api/admin/crawl', json={'url': bad_url, 'max_pages': 1})
            assert resp.status_code == 400, (bad_url, resp.text)
        with client.app.state.db() as db:
            assert db.execute('SELECT count(*) FROM jobs').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM audit').fetchone()[0] == 0

        # Concurrent crawl_job runs under SQLite WAL serialize cleanly via BEGIN IMMEDIATE.
        barrier = threading.Barrier(2)

        def fake_crawl(url, max_pages):
            barrier.wait(timeout=5)
            return [
                {'title': 'Shared page', 'url': 'https://lic.ut.edu.vn/concurrent-shared/', 'text': 'Nội dung chung.'},
                {'title': f'Unique {url[-2]}', 'url': url, 'text': 'Nội dung riêng.'},
            ]

        monkeypatch.setattr(admin, 'crawl_pages', fake_crawl)
        with client.app.state.db() as db:
            j1 = db.execute("INSERT INTO jobs(url) VALUES ('https://lic.ut.edu.vn/p1/')").lastrowid
            j2 = db.execute("INSERT INTO jobs(url) VALUES ('https://lic.ut.edu.vn/p2/')").lastrowid

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(admin.crawl_job, client.app.state, j1, 'https://lic.ut.edu.vn/p1/', 1)
            f2 = pool.submit(admin.crawl_job, client.app.state, j2, 'https://lic.ut.edu.vn/p2/', 1)
            f1.result(timeout=10)
            f2.result(timeout=10)

        with client.app.state.db() as db:
            statuses = [row['status'] for row in db.execute('SELECT status FROM jobs ORDER BY id')]
            shared_count = db.execute("SELECT count(*) FROM knowledge WHERE source_url='https://lic.ut.edu.vn/concurrent-shared/'").fetchone()[0]
        assert statuses == ['done', 'done']
        assert shared_count == 1


def test_four_way_demo_reservation_race_and_admin_book_optimistic_lock_race(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('ENABLE_DEMO_RESERVATIONS', 'true')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as host:
        # 1. Four concurrent readers racing for single-copy demo book #2.
        readers = [TestClient(app, headers=HEADERS) for _ in range(4)]
        try:
            for idx, rc in enumerate(readers):
                assert rc.post('/api/auth/register', json={
                    'name': f'Racer {idx}', 'email': f'racer{idx}@example.test', 'password': PASSWORD,
                }).status_code == 201
            barrier = threading.Barrier(4)

            def try_reserve(rc):
                barrier.wait(timeout=5)
                return rc.put('/api/demo/reservations/2').status_code

            with ThreadPoolExecutor(max_workers=4) as pool:
                codes = sorted(pool.map(try_reserve, readers))
            assert codes == [200, 409, 409, 409]
        finally:
            for rc in readers:
                rc.close()

        # 2. Two concurrent admins editing the same book with the same optimistic-lock revision.
        assert host.post('/api/auth/register', json={'name': 'Admin1', 'email': 'opt-admin@example.test', 'password': PASSWORD}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='opt-admin@example.test'")
        created = host.post('/api/admin/books', json={
            'title': 'Original Title', 'author': 'Author', 'year': '2024', 'kind': 'books',
            'source_url': 'https://lic.ut.edu.vn/optimistic-race/', 'checked_at': today().isoformat(), 'published': True,
        }).json()
        listed = host.get('/api/admin/books', params={'q': 'Original Title'}).json()['items'][0]
        rev = listed['revision']

        admin2 = TestClient(app, headers=HEADERS, cookies=host.cookies)
        try:
            edit_barrier = threading.Barrier(2)

            def edit_book(pair):
                client_i, new_title = pair
                edit_barrier.wait(timeout=5)
                return client_i.put(f"/api/admin/books/{created['id']}", json={
                    'title': new_title, 'author': 'Author', 'year': '2024', 'kind': 'books',
                    'source_url': 'https://lic.ut.edu.vn/optimistic-race/',
                    'checked_at': today().isoformat(), 'published': True, 'revision': rev,
                }).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                edit_codes = sorted(pool.map(edit_book, [(host, 'Edit A'), (admin2, 'Edit B')]))
            assert edit_codes == [200, 409]
        finally:
            admin2.close()


@pytest.mark.own_database
def test_prepare_candidate_accepts_schema_v3_database(tmp_path):
    source = Store(tmp_path / 'v3' / 'library.sqlite3')
    with source.connect() as db:
        insert_knowledge(db, KnowledgeInput(
            title='V3 FAQ', question='Câu hỏi v3', answer='Trả lời v3', category='faq',
            source_url='https://lic.ut.edu.vn/v3-faq/', source_title='LIC', checked_at=today(),
            status='reviewed_public', published=True,
        ))
        db.execute('PRAGMA user_version=3')
    report = prepare_snapshot(source.path, tmp_path / 'candidate-v3')
    assert report['counts']['knowledge'] == 1
    assert report['private_tables_copied'] is False
    with sqlite3.connect(tmp_path / 'candidate-v3' / 'library.sqlite3') as check_db:
        assert check_db.execute('PRAGMA user_version').fetchone()[0] == 4


def test_request_gate_verified_cache_expires_and_rejects_revoked_session(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=False)
    with TestClient(app, headers=HEADERS) as client:
        assert client.post('/api/auth/register', json={'name': 'Revoke', 'email': 'revoke-rl@example.test', 'password': PASSWORD}).status_code == 201
        token = client.cookies.get('library_session')
        assert client.get('/api/conversations').status_code == 200
        gate = _find_request_gate(app)
        assert gate is not None and gate._verified_sessions

        # Revoke session and expire cache: cookie must no longer receive session-scoped /api/speech tier.
        with app.state.db() as db:
            db.execute('UPDATE sessions SET expires_at=?', (int(time.time()) - 10,))
        gate._verified_sessions.clear()
        statuses = [
            client.post('/api/speech', json={'text': 'Xin chào'}, headers={'Cookie': f'library_session={token}'}).status_code
            for _ in range(21)
        ]
        assert all(code == 503 for code in statuses[:20])
        assert statuses[20] == 429
