"""Regression tests for Lane A backend/API/database audit fixes."""

import base64
import hashlib
import json
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from app import cli, main
from app.api import admin as admin_api
from app.api import auth as auth_api
from app.api import channels, history
from app.api import chat as chat_api
from app.config import Settings
from app.database.connection import Store
from app.database.shared import Conflict, SharedStore, Unavailable
from app.main import create_app
from app.security import (
    MAX_INVALID_SESSIONS,
    RequestGate,
    _client_peer,
    _session_cookie_token,
)
from app.services import import_queue
from app.services.shared_queue import SharedQueue
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

HEADERS = {'X-Requested-With': 'LibraryAssistant', 'Origin': 'http://app.example'}
PASSWORD = 'Audit-LaneA-Password-2026!'


def _find_gate(app):
    node = app.middleware_stack
    while node is not None:
        if isinstance(node, RequestGate):
            return node
        node = getattr(node, 'app', None)
    raise AssertionError('RequestGate not found')


def _make_app(tmp_path, monkeypatch, *, testing=True):
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ALLOWED_ORIGINS', 'http://app.example')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    return create_app(tmp_path, testing=testing)


def _register(client, email, name='Reader'):
    res = client.post('/api/auth/register', json={'name': name, 'email': email, 'password': PASSWORD})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.parametrize('query', ['refresh=1', 'refresh=01', 'refresh=%31', 'refresh=true', 'refresh=0&refresh=1'])
def test_ready_refresh_variants_use_ready_refresh_bucket(tmp_path, monkeypatch, query):
    monkeypatch.setenv('UTH_ORIGIN_SECRET', 'edge-secret')
    with TestClient(_make_app(tmp_path, monkeypatch, testing=False), headers=HEADERS) as client:
        hdrs = {'X-UTH-Origin-Secret': 'edge-secret', 'CF-Connecting-IP': '198.51.100.10', 'X-UTH-Edge-Probe': '1'}
        statuses = [client.get(f'/ready?{query}', headers=hdrs).status_code for _ in range(11)]
        assert statuses[-1] == 429
        assert all(code != 429 for code in statuses[:10])


def test_probe_exemption_requires_edge_probe_header_and_allows_refresh_zero(tmp_path, monkeypatch):
    monkeypatch.setenv('UTH_ORIGIN_SECRET', 'edge-secret')
    with TestClient(_make_app(tmp_path, monkeypatch, testing=False), headers=HEADERS) as client:
        # Trusted edge WITHOUT X-UTH-Edge-Probe: 1 is still rate-limited at 60/min.
        proxied = {'X-UTH-Origin-Secret': 'edge-secret', 'CF-Connecting-IP': '198.51.100.11'}
        statuses = [client.get('/health', headers=proxied).status_code for _ in range(61)]
        assert statuses[:60] == [200] * 60
        assert statuses[60] == 429

        # Trusted edge WITH X-UTH-Edge-Probe: 1 (and no refresh, or refresh=0 / refresh='') is exempt.
        probe = {'X-UTH-Origin-Secret': 'edge-secret', 'CF-Connecting-IP': '198.51.100.12', 'X-UTH-Edge-Probe': '1'}
        for _ in range(65):
            assert client.get('/health', headers=probe).status_code == 200
        assert client.get('/ready?refresh=0', headers=probe).status_code == 200
        assert client.get('/ready?refresh=', headers=probe).status_code == 422

        # Non-exempt probe with refresh=0 stays in 60/min probe bucket, not 10/min ready_refresh.
        zero_hdrs = {'X-UTH-Origin-Secret': 'edge-secret', 'CF-Connecting-IP': '198.51.100.13'}
        assert all(client.get('/ready?refresh=0', headers=zero_hdrs).status_code == 200 for _ in range(15))


def test_ip_bucket_blocks_before_session_db_lookup_and_negative_caches(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch, testing=False)
    with TestClient(app, headers=HEADERS) as client:
        gate = _find_gate(app)
        db_calls = []

        def fake_verify(db_factory, token_hash):
            db_calls.append(token_hash)

        monkeypatch.setattr(gate, '_verify_session_db', fake_verify)

        # Repeating the same invalid cookie hits the DB once, then serves from the negative cache.
        for _ in range(5):
            client.get('/api/catalog', headers={'Cookie': 'library_session=same-invalid-token'})
        assert len(db_calls) == 1

        # Negative cache is bounded at MAX_INVALID_SESSIONS.
        now = time.monotonic()
        for idx in range(MAX_INVALID_SESSIONS + 50):
            gate._remember_invalid_session(f'tok-{idx}', now)
        assert len(gate._invalid_sessions) == MAX_INVALID_SESSIONS

        # Exhausting speech_ip (120) stops subsequent distinct invalid cookies before any DB lookup.
        gate.hits.clear()
        db_calls.clear()
        for idx in range(120):
            client.post('/api/speech', json={'text': 'hi'}, headers={'Cookie': f'library_session=distinct-{idx}'})
        calls_at_limit = len(db_calls)
        assert calls_at_limit == 120
        for idx in range(120, 130):
            res = client.post('/api/speech', json={'text': 'hi'}, headers={'Cookie': f'library_session=distinct-{idx}'})
            assert res.status_code == 429
        assert len(db_calls) == calls_at_limit


def test_session_cookie_last_value_and_client_none():
    h1 = Headers(raw=[(b'cookie', b'library_session=first; other=1; library_session=second')])
    assert _session_cookie_token(h1) == 'second'

    h2 = Headers(raw=[(b'cookie', b'library_session=first'), (b'cookie', b'library_session=third')])
    assert _session_cookie_token(h2) == 'third'

    h3 = Headers(raw=[(b'cookie', b'library_session=valid; library_session=')])
    assert _session_cookie_token(h3) is None

    assert _client_peer({'client': None}, Headers(), trusted_edge=False) == 'unknown'


def test_lone_surrogates_rejected_and_valid_emoji_replayed(tmp_path):
    app = FastAPI()
    app.add_middleware(RequestGate, settings=Settings(tmp_path, testing=True))
    received = []

    @app.post('/api/echo')
    async def echo(request: Request):
        body = await request.body()
        received.append(body)
        return {'text': json.loads(body)}

    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        for bad in (
            b'{"msg":"bad \\ud800"}',
            b'{"msg":"bad \\uDFFF"}',
            b'{"\\udc00":"bad-key"}',
            b'["ok", ["\\ud801"]]',
            b'"\\ud800"',
        ):
            res = client.post('/api/echo', content=bad, headers={'Content-Type': 'application/json; charset=utf-8'})
            assert res.status_code == 422, bad
        assert received == []

        valid = b'{"msg":"hello \\uD83D\\uDE00"}'
        ok = client.post('/api/echo', content=valid, headers={'Content-Type': 'application/json'})
        assert ok.status_code == 200
        assert ok.json() == {'text': {'msg': 'hello 😀'}}
        assert received == [valid]


@pytest.mark.own_database
def test_shared_store_refresh_retries_and_uses_transaction_on_fast_path(tmp_path):
    store = SharedStore.__new__(SharedStore)
    store.layout = 'layout-1'
    store.schema = {'audit': ['id', 'actor_id', 'action', 'target', 'created_at']}
    store.local = Store(tmp_path / 'proj.sqlite3')
    with store.local.connect() as db:
        db.execute('CREATE TABLE _ha_cursor(cluster TEXT PRIMARY KEY, revision INTEGER NOT NULL)')
        db.execute("INSERT INTO _ha_cursor VALUES('c1', 1)")

    tx_modes = []
    tx_queries = []
    attempt = {'n': 0}

    class FakeResult:
        def __init__(self, one=None, many=None):
            self._one = one
            self._many = many if many is not None else []

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._many

    class FakePg:
        def execute(self, sql, params=None):
            tx_queries.append(sql)
            if sql.startswith('SELECT 1 FROM uth_sync.head'):
                return FakeResult(one=(1,) if params == ('c1', 'layout-1', 5) else None)
            if sql.startswith('SELECT cluster,layout,revision,sequences'):
                return FakeResult(one=('c1', 'layout-1', 5, {}))
            if sql.startswith('SELECT entity,rid,payload'):
                # On the first attempt, simulate a concurrent writer advancing cursor from 1 -> 2 (< 5).
                attempt['n'] += 1
                if attempt['n'] == 1:
                    with store.local.connect() as other:
                        other.execute("UPDATE _ha_cursor SET revision=2 WHERE cluster='c1'")
                return FakeResult(many=[])
            return FakeResult()

    @contextmanager
    def fake_tx(*, batch_read=False):
        tx_modes.append(batch_read)
        yield FakePg()

    store.transaction = fake_tx
    with store.local.connect() as db:
        rev, changed = store.refresh(db)
        assert rev == 5 and changed == set()
        assert attempt['n'] == 2
        # Fast-path hit MUST go through store.transaction() (which sets statement_timeout).
        tx_modes.clear()
        tx_queries.clear()
        rev2, _ = store.refresh(db)
        assert rev2 == 5
        assert tx_modes == [True]
        assert any(q.startswith('SELECT 1 FROM uth_sync.head') for q in tx_queries)

    # Exhausting all 4 attempts raises Conflict when cursor keeps advancing behind head.
    rev_counter = {'r': 5}

    class AlwaysBehindPg:
        def execute(self, sql, params=None):
            if sql.startswith('SELECT 1 FROM uth_sync.head'):
                return FakeResult(one=None)
            if sql.startswith('SELECT cluster,layout,revision,sequences'):
                return FakeResult(one=('c1', 'layout-1', 100, {}))
            if sql.startswith('SELECT entity,rid,payload'):
                rev_counter['r'] += 1
                with store.local.connect() as other:
                    other.execute("UPDATE _ha_cursor SET revision=? WHERE cluster='c1'", (rev_counter['r'],))
                return FakeResult(many=[])
            return FakeResult()

    @contextmanager
    def behind_tx(*, batch_read=False):
        yield AlwaysBehindPg()

    store.transaction = behind_tx
    with store.local.connect() as db, pytest.raises(Conflict):
        store.refresh(db)


@pytest.mark.own_database
def test_store_busy_timeout_and_closes_on_pragma_failure(tmp_path, monkeypatch):
    store = Store(tmp_path / 'busy.sqlite3')
    with store.connect() as db:
        assert db.execute('PRAGMA busy_timeout').fetchone()[0] == 15000

    closed = []

    class BrokenConn:
        row_factory = None

        def execute(self, sql):
            if 'busy_timeout' in sql:
                raise sqlite3.OperationalError('boom')

        def close(self):
            closed.append(True)

    monkeypatch.setattr(sqlite3, 'connect', lambda *a, **kw: BrokenConn())
    with pytest.raises(sqlite3.OperationalError), store.connect():
        pass
    assert closed == [True]


def test_conflict_and_unavailable_handling_across_callers(tmp_path, monkeypatch):
    def raise_conflict():
        raise Conflict

    gate = RequestGate(lambda s, r, se: None, Settings(tmp_path, testing=True))
    assert gate._verify_session_db(raise_conflict, 'abc') is None
    assert channels._read_stored_token(raise_conflict, 'zalo') is None
    channels._save_stored_token(raise_conflict, 'zalo', 'a', 'r', 0)
    assert channels.channel_event_stats(raise_conflict)['total'] == 0

    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), headers=HEADERS) as client:
        zalo_called = []
        monkeypatch.setattr(main, 'zalo_configured', lambda db: zalo_called.append(1) or True)
        monkeypatch.setattr(client.app.state, 'db', raise_conflict)
        health = client.get('/health')
        assert health.status_code == 503
        assert health.json()['database'] is False
        assert health.json()['capabilities']['zalo_configured'] is False
        assert zalo_called == []
        ready = client.get('/ready')
        assert ready.status_code == 503
        assert ready.json()['checks']['database'] is False

    # SSE chat stream maps Conflict -> 409 and Unavailable -> 503.
    for exc, expected_status in ((Conflict(), 409), (Unavailable('down'), 503)):
        with TestClient(_make_app(tmp_path / str(expected_status), monkeypatch, testing=True), headers=HEADERS) as client:
            client.app.state.answer = lambda *a, _exc=exc, **kw: (_ for _ in ()).throw(_exc)
            res = client.post('/api/chat/stream', json={'message': 'Xin chào'})
            assert res.status_code == 200
            lines = [line for line in res.text.splitlines() if line.startswith('data: ')]
            payload = json.loads(lines[-1][len('data: '):])
            assert payload['status'] == expected_status


def test_same_second_max_sessions_keeps_newest_session(tmp_path, monkeypatch):
    fixed_now = 1_800_000_000
    monkeypatch.setattr(auth_api.time, 'time', lambda: fixed_now)
    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), headers=HEADERS) as client:
        _register(client, 'tie@ut.edu.vn', 'Tie User')
        with client.app.state.db() as db:
            uid = db.execute("SELECT id FROM users WHERE email='tie@ut.edu.vn'").fetchone()['id']
            # Fill up to MAX_SESSIONS_PER_USER with lexicographically larger hashes sharing the exact same expires_at.
            db.execute('DELETE FROM sessions')
            for i in range(auth_api.MAX_SESSIONS_PER_USER):
                db.execute('INSERT INTO sessions VALUES (?,?,?)', (f'f{i:063x}', uid, fixed_now + 86400 * 7))
        # Deterministic token whose SHA-256 is lexicographically smaller than 'f0...'.
        monkeypatch.setattr(auth_api.secrets, 'token_urlsafe', lambda n: 'audit-tie-token-1')
        res = client.post('/api/auth/login', json={'email': 'tie@ut.edu.vn', 'password': PASSWORD})
        assert res.status_code == 200
        new_token = res.cookies['library_session']
        new_hash = hashlib.sha256(new_token.encode()).hexdigest()
        assert new_hash < 'f'
        with client.app.state.db() as db:
            hashes = [r[0] for r in db.execute('SELECT token_hash FROM sessions WHERE user_id=?', (uid,))]
        assert len(hashes) == auth_api.MAX_SESSIONS_PER_USER
        assert new_hash in hashes


def test_zalo_webhook_signature_before_db_single_read_and_top_level_timestamp(tmp_path, monkeypatch):
    for key, val in {'ZALO_APP_ID': 'app', 'ZALO_OA_ID': 'oa', 'ZALO_OA_SECRET_KEY': 'zsec'}.items():
        monkeypatch.setenv(key, val)
    monkeypatch.delenv('ZALO_ACCESS_TOKEN', raising=False)
    monkeypatch.setenv('ZALO_APP_SECRET_KEY', 'oauth-sec')
    monkeypatch.delenv('ZALO_REFRESH_TOKEN', raising=False)

    app = FastAPI()
    app.include_router(channels.router, prefix='/api')
    store = Store(tmp_path / 'zalo.sqlite3')
    reads = []

    @contextmanager
    def counting_db():
        reads.append(1)
        with store.connect() as db:
            yield db

    app.state.db = counting_db
    with TestClient(app) as client:
        # Invalid signature returns 403 without touching DB.
        r_bad = client.post('/api/webhooks/zalo', content=b'{"timestamp":"1"}', headers={'x-zevent-signature': 'mac=' + '0' * 64})
        assert r_bad.status_code == 403
        assert reads == []

        # Validly signed payload where an earlier nested string contains "timestamp":"999".
        stamp = str(int(time.time() * 1000))
        raw = (
            '{"message":{"text":"{\\"timestamp\\":\\"999\\"}","msg_id":"m1"},'
            '"app_id":"app","event_name":"user_send_text","sender":{"id":"u1"},'
            f'"recipient":{{"id":"oa"}},"timestamp":"{stamp}"}}'
        ).encode()
        sig = hashlib.sha256(b'app' + raw + stamp.encode() + b'zsec').hexdigest()
        r_ok_sig = client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'mac=' + sig})
        assert r_ok_sig.status_code == 503
        # channel_tokens is read only ONCE (not twice for access_token + refresh_token).
        assert len(reads) == 1

    # _save_stored_token keeps existing refresh_token when new refresh_token is empty string (single-quoted SQL).
    channels._save_stored_token(store.connect, 'zalo', 'tok1', 'ref1', 9999999999)
    channels._save_stored_token(store.connect, 'zalo', 'tok2', '', 9999999999)
    assert channels._read_stored_token(store.connect, 'zalo')['refresh_token'] == 'ref1'


def test_history_punctuation_search_and_export_prune_false(tmp_path, monkeypatch):
    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), headers=HEADERS) as client:
        _register(client, 'hist@ut.edu.vn', 'Hist User')
        with client.app.state.db() as db:
            uid = db.execute("SELECT id FROM users WHERE email='hist@ut.edu.vn'").fetchone()['id']
            db.execute("INSERT INTO conversations(user_id,title) VALUES (?,'Python')", (uid,))
        assert client.get('/api/conversations', params={'q': '???!!!'}).json() == []
        assert len(client.get('/api/conversations', params={'q': 'Python'}).json()) == 1

        seen_kwargs = []
        orig_profile_for = history.profile_for

        def spy_profile_for(db, user_id, **kwargs):
            seen_kwargs.append(kwargs)
            return orig_profile_for(db, user_id)

        monkeypatch.setattr(history, 'profile_for', spy_profile_for)
        assert client.get('/api/export').status_code == 200
        assert seen_kwargs == [{'prune': False}]


@pytest.mark.own_database
def test_admin_open_gaps_crawl_guard_and_backup_audit(tmp_path, monkeypatch):
    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), headers=HEADERS) as client:
        _register(client, 'adm@ut.edu.vn', 'Admin')
        with client.app.state.db() as db:
            uid = db.execute("SELECT id FROM users WHERE email='adm@ut.edu.vn'").fetchone()['id']
            db.execute("UPDATE users SET role='admin' WHERE id=?", (uid,))
            cid = db.execute("INSERT INTO conversations(user_id,title) VALUES (?,'G')", (uid,)).lastrowid
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','Mình đã nhận đầy đủ tin nhắn nhưng dài quá','clarify','faq')", (cid,))
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','Chưa có thông tin.','not_found','faq')", (cid,))
        st = client.get('/api/admin/status').json()
        assert st['overview']['chatbot']['open_gaps'] == 1

        # crawl_job guards UPDATE jobs SET status='failed' against Conflict.
        call_n = {'n': 0}
        real_db = client.app.state.db

        @contextmanager
        def flaky_db():
            call_n['n'] += 1
            if call_n['n'] == 2:
                raise Conflict
            with real_db() as db:
                yield db

        monkeypatch.setattr(admin_api, 'crawl_pages', lambda *a: (_ for _ in ()).throw(RuntimeError('net')))
        admin_api.crawl_job(SimpleNamespace(db=flaky_db), 999, 'https://lic.ut.edu.vn/', 1)

        # Backup failure must not insert system.backup audit row; success writes it to live DB.
        orig_admin_db = admin_api.admin_database

        class FailingBackupSource:
            def __init__(self, inner):
                self._inner = inner

            def __getattr__(self, name):
                return getattr(self._inner, name)

            def backup(self, destination):
                raise sqlite3.OperationalError('disk')

        @contextmanager
        def failing_backup_admin_db(request, user, *, write=False):
            with orig_admin_db(request, user, write=write) as db:
                yield FailingBackupSource(db) if not write else db

        monkeypatch.setattr(admin_api, 'admin_database', failing_backup_admin_db)
        with pytest.raises(sqlite3.OperationalError):
            client.post('/api/admin/backup')
        with client.app.state.db() as db:
            assert db.execute("SELECT count(*) FROM audit WHERE action='system.backup'").fetchone()[0] == 0
        monkeypatch.setattr(admin_api, 'admin_database', orig_admin_db)
        assert client.post('/api/admin/backup').status_code == 200
        with client.app.state.db() as db:
            assert db.execute("SELECT count(*) FROM audit WHERE action='system.backup'").fetchone()[0] == 1


def test_chat_quota_precheck_and_answer_length(tmp_path, monkeypatch):
    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), headers=HEADERS) as client:
        _register(client, 'quota@ut.edu.vn', 'Quota User')
        answer_calls = []
        client.app.state.answer = lambda *a, **kw: answer_calls.append(1) or {
            'answer': 'X' * 50, 'status': 'answered', 'sources': [], 'suggestions': [], 'mode': 'faq',
        }
        monkeypatch.setattr(chat_api, 'MAX_USER_MESSAGE_CHARS', 10)
        assert client.post('/api/chat', json={'message': '01234567890'}).status_code == 422
        assert answer_calls == []

        # User message fits (5 <= 30), but message + answer (5 + 50 > 30) fails in _persist_reply.
        monkeypatch.setattr(chat_api, 'MAX_USER_MESSAGE_CHARS', 30)
        assert client.post('/api/chat', json={'message': 'hello'}).status_code == 422
        assert len(answer_calls) == 1


@pytest.mark.own_database
def test_observability_early_headers_and_lifespan_startup_cleanup(tmp_path, monkeypatch):
    monkeypatch.setenv('UTH_ORIGIN_SECRET', 'sec')
    with TestClient(_make_app(tmp_path, monkeypatch, testing=True), client=('203.0.113.1', 1234)) as client:
        r403 = client.get('/api/catalog')
        assert r403.status_code == 403
        assert r403.headers['cache-control'] == 'no-store'
        assert r403.headers['x-content-type-options'] == 'nosniff'
        r503 = client.get('/api/catalog', headers={'X-UTH-Origin-Secret': 'sec', 'X-UTH-Cluster': 'wrong'})
        assert r503.status_code == 503
        assert r503.headers['cache-control'] == 'no-store'
        assert r503.headers['x-content-type-options'] == 'nosniff'

    monkeypatch.delenv('UTH_ORIGIN_SECRET', raising=False)
    closed = []

    class FakeQueue:
        def __init__(self, directory):
            pass

        def close(self):
            closed.append('queue')

    monkeypatch.setattr(main, 'ImportQueue', FakeQueue)
    monkeypatch.setattr(main, 'VectorIndex', lambda settings: (_ for _ in ()).throw(RuntimeError('boom')))
    with pytest.raises(RuntimeError, match='boom'), TestClient(_make_app(tmp_path / 'fail', monkeypatch, testing=True)):
        pass
    assert closed == ['queue']


@pytest.mark.own_database
def test_cli_shared_guard_no_password_leak_and_backup_chmod(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.delenv('UTH_DEFENSE_DEMO', raising=False)

    # Shared-mode guard via UTH_DATABASE_URL.
    monkeypatch.setenv('UTH_DATABASE_URL', 'postgresql://127.0.0.1/test')
    monkeypatch.setattr(sys, 'argv', ['app.cli', 'create-admin', '--email', 'a@ut.edu.vn'])
    with pytest.raises(SystemExit):
        cli.main()
    assert 'scripts/ha.py' in capsys.readouterr().err
    monkeypatch.delenv('UTH_DATABASE_URL', raising=False)

    # Shared-mode guard via projection.sqlite3 file.
    proj = tmp_path / 'projection.sqlite3'
    proj.write_bytes(b'')
    with pytest.raises(SystemExit):
        cli.main()
    assert 'scripts/ha.py' in capsys.readouterr().err
    proj.unlink()

    # create-admin ValidationError must never leak password.
    secret_pw = 'short-pw!'
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt: secret_pw)
    with pytest.raises(SystemExit):
        cli.main()
    captured = capsys.readouterr()
    assert secret_pw not in captured.err and secret_pw not in captured.out

    # backup runs chmod 0o600 on POSIX (patch cli.os proxy so pathlib keeps host os.name).
    chmod_calls = []
    real_os = cli.os
    monkeypatch.setattr(
        cli,
        'os',
        SimpleNamespace(name='posix', getenv=real_os.getenv, chmod=lambda path, mode: chmod_calls.append((path, mode))),
    )
    out_dir = tmp_path / 'bak'
    monkeypatch.setattr(sys, 'argv', ['app.cli', 'backup', str(out_dir)])
    cli.main()
    assert chmod_calls == [(out_dir / 'library.sqlite3', 0o600)]


def test_shared_queue_recover_isolation_lock_order_and_eviction(monkeypatch):
    lock_held_in_tx = []
    good_record = json.dumps({
        'id': 'a' * 32, 'owner': 'u1', 'target': 'knowledge', 'state': 'queued',
        'files': ['ok.txt'], 'completed': 0, 'deadline': time.time() + 600,
        'defaults': {}, 'data': {'0': base64.b64encode(b'hello').decode()},
    }).encode()
    rows = [(b'{corrupt',), (good_record,)]

    class FakePg:
        def execute(self, sql, params=None):
            if 'RETURNING record' in sql:
                return SimpleNamespace(fetchall=lambda: rows)
            if 'SELECT count(*)' in sql:
                return SimpleNamespace(fetchone=lambda: (0, 0))
            return SimpleNamespace(fetchall=list, fetchone=lambda: None)

    queue_holder = {}

    class FakeStore:
        @contextmanager
        def transaction(self):
            q = queue_holder['q']
            acquired = q.lock.acquire(blocking=False)
            lock_held_in_tx.append(not acquired)
            if acquired:
                q.lock.release()
            yield FakePg()

    started = threading.Event()
    release = threading.Event()

    def parse(files, **kwargs):
        started.set()
        release.wait(timeout=5)
        return {'items': []}

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    q = SharedQueue(FakeStore())
    queue_holder['q'] = q
    try:
        # Stale local entries do not trigger a local 429 cap on SharedQueue.
        for i in range(6):
            q.jobs[f'stale-{i}'] = {'owner': 'u1'}
        q.recover()
        assert ('a' * 32) in q.jobs
        fut = q.jobs['a' * 32]['future']
        assert started.wait(timeout=5)
        release.set()
        fut.result(timeout=5)
        assert ('a' * 32) not in q.jobs

        # submit() also bypasses stale local cap and delegates quota to PG.
        started.clear()
        release.clear()
        submitted = q.submit('u1', [('b.txt', b'hi')], target='knowledge')
        sub_fut = q.jobs[submitted['id']]['future']
        assert started.wait(timeout=5)
        release.set()
        sub_fut.result(timeout=5)
        assert submitted['id'] not in q.jobs
        assert all(not held for held in lock_held_in_tx)
    finally:
        q.close()

    # ImportQueue._run catches sqlite3.Error (Unavailable) without raising.
    iq = import_queue.ImportQueue()
    try:
        monkeypatch.setattr(import_queue, 'parse_uploaded_files', lambda *a, **kw: {'items': []})
        monkeypatch.setattr(iq, '_save', lambda *a, **kw: (_ for _ in ()).throw(Unavailable('pg down')) if a[0]['state'] != 'queued' else None)
        key = iq.submit('u1', [('a.txt', b'hi')], target='knowledge')['id']
        iq.jobs[key]['future'].result(timeout=5)
        assert iq.jobs[key].get('temporary') is True
    finally:
        iq.close()
