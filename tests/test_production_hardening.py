"""Production hardening regressions: caching, headers, rate limits, concurrency, observability & TTS."""

import asyncio
import socket
import sqlite3
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx
import pytest
from app import main
from app.api import channels, speech
from app.config import Settings
from app.main import create_app
from app.security import RequestGate
from app.services import integrations, opac_availability, opac_pacing
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient

PASSWORD = 'Production-hardening-pw-123'


def _assert_security_headers(response, *, expect_hsts=False):
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['x-frame-options'] == 'DENY'
    assert response.headers['referrer-policy'] == 'strict-origin-when-cross-origin'
    assert 'camera=()' in response.headers['permissions-policy']
    assert response.headers['cross-origin-opener-policy'] == 'same-origin'
    csp = response.headers['content-security-policy']
    assert "default-src 'self'" in csp
    assert 'fonts.googleapis.com' in csp
    assert 'fonts.gstatic.com' in csp
    assert "frame-ancestors 'none'" in csp
    if expect_hsts:
        assert 'max-age=31536000' in response.headers['strict-transport-security']
        assert 'includeSubDomains' in response.headers['strict-transport-security']


def test_security_headers_and_caching_policies(tmp_path):
    app = FastAPI()
    app.add_middleware(RequestGate, settings=Settings(tmp_path, testing=True, secure_cookies=True, origins=('https://app.example',)))

    @app.get('/assets/index-abc123.js')
    def asset():
        return PlainTextResponse('console.log(1);')

    @app.get('/uth-icon.png')
    def icon():
        return PlainTextResponse('png')

    @app.get('/api/ping')
    def ping():
        return {'ok': True}

    @app.post('/api/chat/stream')
    def stream():
        return StreamingResponse(iter(['event: done\ndata: {}\n\n']), media_type='text/event-stream', headers={'Cache-Control': 'no-cache'})

    with TestClient(app, base_url='https://app.example', headers={'X-Requested-With': 'LibraryAssistant', 'Origin': 'https://app.example'}) as client:
        asset_res = client.get('/assets/index-abc123.js')
        assert asset_res.status_code == 200
        assert asset_res.headers['cache-control'] == 'public, max-age=31536000, immutable'
        _assert_security_headers(asset_res, expect_hsts=True)

        icon_res = client.get('/uth-icon.png')
        assert icon_res.headers['cache-control'] == 'public, max-age=3600'

        # Cloudflare must not add its own script to a page: the content policy would block it.
        assert client.get('/').headers['cache-control'] == 'no-store, no-transform'

        api_res = client.get('/api/ping')
        assert api_res.headers['cache-control'] == 'no-store'
        _assert_security_headers(api_res, expect_hsts=True)

        stream_res = client.post('/api/chat/stream', json={'message': 'hi'})
        assert stream_res.headers.get_list('cache-control') == ['no-cache']

        # Early 403 and 413 responses must still carry full security headers.
        csrf_res = client.post('/api/ping', headers={'X-Requested-With': 'Bad'})
        assert csrf_res.status_code == 403
        _assert_security_headers(csrf_res, expect_hsts=True)

        big_res = client.post('/api/ping', content=b'x' * 70000)
        assert big_res.status_code == 413
        _assert_security_headers(big_res, expect_hsts=True)


def test_body_limits_match_webhooks_import_and_chat_stream(tmp_path):
    app = FastAPI()
    app.add_middleware(RequestGate, settings=Settings(tmp_path, testing=True))

    @app.post('/api/webhooks/messenger')
    def webhook():
        return {'ok': True}

    @app.post('/api/admin/books/import')
    def bulk_import():
        return {'ok': True}

    @app.post('/api/chat/stream')
    def chat_stream():
        return {'ok': True}

    @app.post('/api/other')
    def other():
        return {'ok': True}

    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/webhooks/messenger', content=b'x' * 120_000).status_code == 200
        assert client.post('/api/webhooks/messenger', content=b'x' * 262_145).status_code == 413
        assert client.post('/api/admin/books/import', content=b'x' * 120_000).status_code == 200
        assert client.post('/api/admin/books/import', content=b'x' * 262_145).status_code == 413
        assert client.post('/api/chat/stream', content=b'x' * 300_000).status_code == 200
        assert client.post('/api/chat/stream', content=b'x' * 1_048_577).status_code == 413
        assert client.post('/api/other', content=b'x' * 65_537).status_code == 413


def test_campus_nat_rate_limiter_separates_students_and_evicts_lru(tmp_path):
    app = FastAPI()
    valid_sessions = {'session-alpha', 'session-beta', 'session-tts'}
    app.add_middleware(
        RequestGate,
        settings=Settings(tmp_path, testing=False),
        session_verifier=valid_sessions.__contains__,
    )

    @app.post('/api/auth/login')
    def login():
        return {'ok': True}

    @app.get('/api/ping')
    def ping():
        return {'ok': True}

    @app.post('/api/speech')
    def tts():
        return {'ok': True}

    @app.post('/api/webhooks/messenger')
    def hook():
        return {'ok': True}

    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        # 15 distinct students logging in from one shared campus NAT IP all succeed.
        for i in range(15):
            r = client.post('/api/auth/login', json={'email': f'student{i}@ut.edu.vn', 'password': PASSWORD})
            assert r.status_code == 200, (i, r.text)

        # Brute-forcing a single student account still trips 429 on attempt #11 (with security headers).
        for _ in range(10):
            assert client.post('/api/auth/login', json={'email': 'target@ut.edu.vn', 'password': 'wrong'}).status_code == 200
        blocked = client.post('/api/auth/login', json={'email': 'target@ut.edu.vn', 'password': 'wrong'})
        assert blocked.status_code == 429
        assert blocked.headers['retry-after'] == '60'
        _assert_security_headers(blocked)

        # Two authenticated students behind the same NAT IP get independent /api/ buckets.
        c1 = TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}, cookies={'library_session': 'session-alpha'})
        c2 = TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}, cookies={'library_session': 'session-beta'})
        try:
            for _ in range(120):
                assert c1.get('/api/ping').status_code == 200
            assert c1.get('/api/ping').status_code == 429
            assert c2.get('/api/ping').status_code == 200
        finally:
            c1.close()
            c2.close()

        # Dedicated /api/speech bucket is 20/min.
        c_speech = TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}, cookies={'library_session': 'session-tts'})
        try:
            for _ in range(20):
                assert c_speech.post('/api/speech', json={'text': 'hi'}).status_code == 200
            assert c_speech.post('/api/speech', json={'text': 'hi'}).status_code == 429
        finally:
            c_speech.close()

        # Dedicated /api/webhooks/* bucket allows >120/min (up to 300/min).
        for _ in range(130):
            assert client.post('/api/webhooks/messenger', content=b'{}').status_code == 200

    # When table reaches 10,000 keys, LRU eviction admits a new legitimate IP immediately (no 60s lockout).
    statuses = []

    async def downstream(scope, receive, send):
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        await send({'type': 'http.response.body', 'body': b'ok'})

    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}

    async def send(message):
        if message['type'] == 'http.response.start':
            statuses.append(message['status'])

    gate = RequestGate(downstream, Settings(tmp_path, testing=False))

    async def burst():
        for i in range(10005):
            peer = f'198.18.{i // 256}.{i % 256}'
            await gate({'type': 'http', 'method': 'GET', 'path': '/api/ping', 'client': (peer, 1234), 'headers': []}, receive, send)

    asyncio.run(burst())
    assert len(gate.hits) == 10000
    assert all(code == 200 for code in statuses)


def test_request_id_gzip_error_handler_health_ready_and_admin_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)

    @app.get('/api/large-json')
    def large_json():
        return {'data': 'Thư viện UTH ' * 120}

    @app.get('/api/test-sse/stream')
    def sse_probe():
        return StreamingResponse(iter(['data: ' + ('a' * 1000) + '\n\n']), media_type='text/event-stream')

    @app.get('/api/boom')
    def boom():
        raise RuntimeError('secret internal traceback info')

    # Keep catch-all StaticFiles('frontend') last when frontend/dist exists on disk.
    app.router.routes.sort(key=lambda route: getattr(route, 'name', '') == 'frontend')

    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}, raise_server_exceptions=False) as client:
        # Request ID generation, validation, and propagation.
        r1 = client.get('/health')
        assert r1.status_code == 200
        assert len(r1.headers['x-request-id']) >= 8
        assert r1.json()['knowledge_count'] > 0

        r2 = client.get('/health', headers={'X-Request-Id': 'req-uth-123.abc'})
        assert r2.headers['x-request-id'] == 'req-uth-123.abc'

        r3 = client.get('/health', headers={'X-Request-Id': 'bad\r\nid with spaces'})
        assert r3.headers['x-request-id'] != 'bad\r\nid with spaces'

        # GZip compresses large JSON but skips SSE stream.
        gz = client.get('/api/large-json', headers={'Accept-Encoding': 'gzip'})
        assert gz.status_code == 200
        assert gz.headers.get('content-encoding') == 'gzip'

        sse = client.get('/api/test-sse/stream', headers={'Accept-Encoding': 'gzip', 'Accept': 'text/event-stream'})
        assert sse.status_code == 200
        assert sse.headers.get('content-encoding') is None

        # Global 500 JSON handler never leaks internal exception details.
        err = client.get('/api/boom', headers={'X-Request-Id': 'trace-500-test'})
        assert err.status_code == 500
        body = err.json()
        assert body['detail'] == 'Lỗi hệ thống tạm thời.'
        assert body['request_id'] == 'trace-500-test'
        assert 'secret internal' not in err.text

        # Admin status exposes runtime metrics + fts5_available while keeping all existing keys.
        assert client.post('/api/auth/register', json={'name': 'Admin', 'email': 'admin@ut.edu.vn', 'password': PASSWORD}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
        status_res = client.get('/api/admin/status')
        assert status_res.status_code == 200
        payload = status_res.json()
        for key in ('counts', 'drafts', 'vectors', 'llm', 'library', 'channels', 'audit', 'runtime'):
            assert key in payload
        runtime = payload['runtime']
        assert runtime['requests_total'] >= 4
        assert runtime['errors_5xx'] >= 1
        assert runtime['uptime_seconds'] >= 0
        assert runtime['avg_latency_ms'] >= 0
        assert isinstance(runtime['fts5_available'], bool)

        # Invalid reconcile_renewal key format rejected cleanly.
        bad_key = client.post('/api/admin/renewals/bad key$!/reconcile', json={'confirmation': True, 'state': 'failed', 'reference': 'ref-1'})
        assert bad_key.status_code == 422


def test_ready_caches_ollama_probe_and_supports_refresh(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    calls = []

    def fake_check():
        calls.append(1)
        return {'ready': True, 'configured': True}

    monkeypatch.setattr(main, 'check_model', fake_check)
    with TestClient(create_app(tmp_path, testing=False)) as client:
        assert client.get('/ready').status_code == 200
        assert client.get('/ready').status_code == 200
        assert len(calls) == 1
        assert client.get('/ready?refresh=1').status_code == 200
        assert len(calls) == 2


def test_delete_cookie_matches_secure_flags(tmp_path, monkeypatch):
    monkeypatch.setenv('COOKIE_SECURE', 'true')
    monkeypatch.setenv('ALLOWED_ORIGINS', 'https://app.example')
    with TestClient(create_app(tmp_path, testing=True), base_url='https://app.example',
                    headers={'X-Requested-With': 'LibraryAssistant', 'Origin': 'https://app.example'}) as client:
        assert client.post('/api/auth/register', json={'name': 'Reader', 'email': 'cookie@ut.edu.vn', 'password': PASSWORD}).status_code == 201
        logout_res = client.post('/api/auth/logout')
        assert logout_res.status_code == 200
        cookie = logout_res.headers['set-cookie'].lower()
        assert 'httponly' in cookie and 'secure' in cookie and 'samesite=strict' in cookie

        # Expired session 401 also clears cookie with matching Secure/HttpOnly/SameSite attributes.
        client.cookies.set('library_session', 'expired-token-value', domain='app.example', path='/')
        expired_res = client.get('/api/auth/me')
        assert expired_res.status_code == 401
        expired_cookie = expired_res.headers['set-cookie'].lower()
        assert 'httponly' in expired_cookie and 'secure' in expired_cookie and 'samesite=strict' in expired_cookie


@pytest.mark.own_database
def test_read_endpoints_do_not_block_on_sqlite_write_lock_and_export_avoids_n_plus_1(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_DEMO_RESERVATIONS', 'true')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        reg = client.post('/api/auth/register', json={'name': 'Reader', 'email': 'wal@ut.edu.vn', 'password': PASSWORD})
        assert reg.status_code == 201
        uid = reg.json()['user']['id']
        with client.app.state.db() as db:
            for i in range(6):
                cid = db.execute('INSERT INTO conversations(user_id,title) VALUES (?,?)', (uid, f'Chat {i}')).lastrowid
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, f'Q{i}'))
                mid = db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'assistant',?)", (cid, f'A{i}')).lastrowid
                db.execute('INSERT INTO feedback VALUES (?,?,1,?)', (uid, mid, f'Good {i}'))

        # Hold a write lock on another connection; read-only endpoints MUST still succeed immediately under WAL!
        writer = sqlite3.connect(str(tmp_path / 'library.sqlite3'), timeout=5)
        try:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("INSERT INTO audit(action,target) VALUES ('test.lock','1')")
            assert client.get('/api/conversations').status_code == 200
            assert client.get('/api/demo/reservations').status_code == 200
            exported = client.get('/api/export')
            assert exported.status_code == 200
            assert len(exported.json()['conversations']) == 6
            assert exported.json()['conversations'][0]['messages'][1]['feedback_rating'] == 1
        finally:
            writer.rollback()
            writer.close()

        # Verify /api/export executes constant queries (<= 5 statements on the export connection, not 1 + 6 N+1).
        executed_sql = []
        orig_connect = client.app.state.db

        @contextmanager
        def traced_db():
            with orig_connect() as db:
                db.set_trace_callback(executed_sql.append)
                try:
                    yield db
                finally:
                    db.set_trace_callback(None)

        monkeypatch.setattr(client.app.state, 'db', traced_db)
        res = client.get('/api/export')
        assert res.status_code == 200
        message_selects = [sql for sql in executed_sql if 'FROM messages' in sql]
        assert len(message_selects) == 1


def test_opac_availability_singleflight_and_nonblocking_cache(monkeypatch):
    opac_availability._cache.clear()
    opac_availability._inflight.clear()
    url_a = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9001'
    url_b = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9002'
    opac_availability._cache[url_b] = (time.monotonic() + 60, {'status': 'available', 'available': 2, 'total': 2, 'checked_at': '2026-11-26T00:00:00+00:00', 'source_url': url_b})

    started = threading.Event()
    release = threading.Event()
    calls = []

    def slow_fetch(url):
        calls.append(url)
        started.set()
        assert release.wait(timeout=5)
        html = (
            '<input id="hidItemID" value="9001"><div class="TabbedPanelsContent">'
            '<li><span>Dạng tài liệu:</span>Sách truyền thống</li>'
            '<p>Số bản tài liệu rỗi:</p><span>1 / 2</span></div>'
        )
        return url, 200, html.encode(), 'text/html'

    monkeypatch.setattr(opac_availability, '_fetch', slow_fetch)
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_a1 = pool.submit(opac_availability.get_availability, url_a)
        assert started.wait(timeout=5)
        # Cached URL B returns immediately while URL A is blocked in network I/O!
        t0 = time.monotonic()
        res_b = opac_availability.get_availability(url_b)
        assert (time.monotonic() - t0) < 0.5
        assert res_b['available'] == 2
        # Second concurrent caller for URL A coalesces via singleflight.
        f_a2 = pool.submit(opac_availability.get_availability, url_a)
        time.sleep(0.05)
        release.set()
        res_a1 = f_a1.result(timeout=5)
        res_a2 = f_a2.result(timeout=5)
    assert res_a1['available'] == 1 and res_a2['available'] == 1
    assert calls == [url_a]


def test_zalo_webhook_verifies_signature_before_json_parsing(tmp_path, monkeypatch):
    for key, val in {
        'ZALO_APP_ID': 'app',
        'ZALO_OA_ID': 'oa',
        'ZALO_OA_SECRET_KEY': 'zalo-secret',
        'ZALO_ACCESS_TOKEN': 'token',
    }.items():
        monkeypatch.setenv(key, val)
    app = FastAPI()
    app.include_router(channels.router, prefix='/api')
    with TestClient(app) as client:
        # Malformed JSON with invalid/missing signature must return 403 (never reach JSON parser 400).
        r1 = client.post('/api/webhooks/zalo', content=b'{not-valid-json', headers={'x-zevent-signature': 'mac=bad'})
        assert r1.status_code == 403
        r2 = client.post('/api/webhooks/zalo', content=b'{"timestamp":"1700000000000",broken', headers={'x-zevent-signature': 'mac=' + '0' * 64})
        assert r2.status_code == 403


def test_integrations_prefers_ipv4_and_falls_back_on_connect_error(monkeypatch):
    monkeypatch.setattr(
        integrations.socket,
        'getaddrinfo',
        lambda *a, **k: [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('2606:2800:220:1:248:1893:25c8:1946', 443, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443)),
        ],
    )
    ips = integrations._public_ips('example.com')
    assert ips[0] == '93.184.216.34'
    assert ips[1] == '2606:2800:220:1:248:1893:25c8:1946'

    attempted = []

    def handler(request):
        attempted.append(request.url.host)
        if request.url.host == '93.184.216.34':
            raise httpx.ConnectError('first IP unreachable', request=request)
        return httpx.Response(200, text='ok', headers={'content-type': 'text/plain'})

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
        _, status, raw, _ = integrations._fetch(client, 'https://example.com/test', {'example.com'})
    assert status == 200 and raw == b'ok'
    assert len(attempted) == 2


def test_speech_uses_in_process_cached_voice_when_available(tmp_path, monkeypatch):
    model = tmp_path / 'tts' / 'vi_VN-vais1000-medium.onnx'
    model.parent.mkdir()
    model.write_bytes(b'non-empty-fake-model')
    model.with_suffix('.onnx.json').write_text('{}', encoding='utf-8')
    speech._voice_cache.clear()
    load_calls = []

    class FakeVoice:
        def synthesize_wav(self, text, wav_file):
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b'\x00\x01' * 100)

    class FakePiperVoice:
        @staticmethod
        def load(model_path, config_path=None):
            load_calls.append(model_path)
            return FakeVoice()

    fake_piper = types.ModuleType('piper')
    fake_voice_mod = types.ModuleType('piper.voice')
    fake_voice_mod.PiperVoice = FakePiperVoice
    monkeypatch.setitem(sys.modules, 'piper', fake_piper)
    monkeypatch.setitem(sys.modules, 'piper.voice', fake_voice_mod)

    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        r1 = client.post('/api/speech', json={'text': 'Xin chào thư viện'})
        r2 = client.post('/api/speech', json={'text': 'Lần đọc thứ hai'})
        assert r1.status_code == 200 and r1.content.startswith(b'RIFF')
        assert r2.status_code == 200 and r2.content.startswith(b'RIFF')
        assert len(load_calls) == 1  # Voice loaded once and reused in-process!


def test_catalog_sort_and_year_filters(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            for idx, (title, year) in enumerate([('Beta Python', '2020'), ('Alpha Python', '2024'), ('Gamma Python', '2018'), ('Delta Python', '')], start=1):
                db.execute(
                    "INSERT INTO books(title,author,year,kind,subjects,description,source_url,checked_at,published) VALUES (?,?,?,?,?,?,?,?,1)",
                    (title, 'Author', year, 'books', 'Python', 'Desc', f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={9900 + idx}', '2026-10-31'),
                )
        desc = client.get('/api/catalog', params={'q': 'Python', 'source': 'local', 'sort': 'year_desc'}).json()['items']
        assert [b['year'] for b in desc[:3]] == ['2024', '2020', '2018']
        asc = client.get('/api/catalog', params={'q': 'Python', 'source': 'local', 'sort': 'year_asc'}).json()['items']
        assert [b['year'] for b in asc[:3]] == ['2018', '2020', '2024']
        alpha = client.get('/api/catalog', params={'q': 'Python', 'source': 'local', 'sort': 'title_asc'}).json()['items']
        assert [b['title'] for b in alpha] == ['Alpha Python', 'Beta Python', 'Delta Python', 'Gamma Python']
        ranged = client.get('/api/catalog', params={'q': 'Python', 'source': 'local', 'year_from': 2019, 'year_to': 2023}).json()
        assert [b['title'] for b in ranged['items']] == ['Beta Python']
        assert client.get('/api/catalog', params={'q': 'Python', 'source': 'local', 'year_from': 2025, 'year_to': 2020}).status_code == 422


def test_opac_pacing_enables_wal_mode(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    opac_pacing._initialized_paths.clear()
    opac_pacing.wait_for_turn(max_wait=0)
    with sqlite3.connect(tmp_path / 'opac-pacing.sqlite3') as db:
        mode = db.execute('PRAGMA journal_mode').fetchone()[0]
    assert mode.lower() == 'wal'
