"""Targeted backend security hardening regression tests (Auth/RBAC, PG DSN/TLS, Outbox/Error leaks, SQL safety)."""

import ast
import hashlib
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from app.api import auth as auth_api
from app.database.postgres import PostgresStore, QueryMetrics
from app.database.shared import Unavailable, validate
from app.main import create_app
from app.services import vector_outbox
from fastapi import Request
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant', 'Origin': 'http://app.example'}
PASSWORD = 'Security-Hardening-Pass-2026!'
REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def admin_client(tmp_path, monkeypatch):
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ALLOWED_ORIGINS', 'http://app.example')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        res = client.post(
            '/api/auth/register',
            json={'name': 'Admin User', 'email': 'admin@example.test', 'password': PASSWORD},
        )
        assert res.status_code == 201, res.text
        uid = res.json()['user']['id']
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (uid,))
        yield client, uid


def _mutate_admin_after_auth(client, uid, state):
    """Simulate an in-flight revocation, deactivation, password change, or demotion after optional_user."""
    token = client.cookies.get('library_session')
    token_hash = hashlib.sha256(token.encode()).hexdigest()

    def override_optional_user(request: Request):
        user = auth_api.optional_user(request)
        assert user is not None
        with client.app.state.db() as db:
            if state == 'revoked':
                db.execute('DELETE FROM sessions WHERE token_hash=?', (token_hash,))
            elif state == 'expired':
                db.execute('UPDATE sessions SET expires_at=? WHERE token_hash=?', (int(time.time()) - 1, token_hash))
            elif state == 'disabled':
                db.execute('UPDATE users SET active=0 WHERE id=?', (uid,))
            elif state == 'password_changed':
                db.execute("UPDATE users SET password_hash='rotated-hash' WHERE id=?", (uid,))
            elif state == 'demoted':
                db.execute("UPDATE users SET role='reader' WHERE id=?", (uid,))
        return user

    client.app.dependency_overrides[auth_api.optional_user] = override_optional_user


# ---------------------------------------------------------------------------
# 1. Admin runtime / outbox / user endpoints under SQLite must enforce admin_database
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('state', 'expected_status'),
    [
        ('revoked', 401),
        ('expired', 401),
        ('disabled', 409),
        ('password_changed', 409),
        ('demoted', 403),
    ],
)
def test_admin_runtime_enforces_account_and_role_checks_in_sqlite_mode(admin_client, state, expected_status):
    client, uid = admin_client
    _mutate_admin_after_auth(client, uid, state)
    res = client.get('/api/admin/runtime')
    assert res.status_code == expected_status, (state, res.status_code, res.text)
    assert 'resources' not in res.text
    assert 'sqlite' not in res.text.lower()


@pytest.mark.parametrize(
    ('state', 'expected_status'),
    [
        ('revoked', 401),
        ('expired', 401),
        ('disabled', 409),
        ('password_changed', 409),
        ('demoted', 403),
    ],
)
def test_admin_outbox_retry_enforces_auth_before_engine_check_in_sqlite_mode(admin_client, state, expected_status):
    client, uid = admin_client
    _mutate_admin_after_auth(client, uid, state)
    res = client.post('/api/admin/outbox/retry')
    assert res.status_code == expected_status, (state, res.status_code, res.text)
    # Must never reveal DB engine mode ("chỉ áp dụng cho chế độ PostgreSQL") to revoked/demoted sessions.
    assert 'PostgreSQL' not in res.text


@pytest.mark.parametrize(
    ('state', 'expected_status'),
    [
        ('revoked', 401),
        ('demoted', 403),
    ],
)
def test_admin_self_patch_enforces_auth_before_self_lock_conflict(admin_client, state, expected_status):
    client, uid = admin_client
    _mutate_admin_after_auth(client, uid, state)
    res = client.patch(f'/api/admin/users/{uid}', json={'active': False})
    assert res.status_code == expected_status, (state, res.status_code, res.text)


@pytest.mark.own_database
def test_admin_runtime_and_outbox_retry_preserve_valid_sqlite_contract(admin_client):
    client, _ = admin_client
    rt = client.get('/api/admin/runtime')
    assert rt.status_code == 200
    assert rt.json()['database'] == {'engine': 'sqlite', 'healthy': True}
    retry = client.post('/api/admin/outbox/retry')
    assert retry.status_code == 409
    assert 'PostgreSQL' in retry.json()['detail']


# ---------------------------------------------------------------------------
# 2. PostgreSQL DSN / TLS enforcement & credential leak prevention
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    'dsn',
    [
        'postgresql://user:pass@localhost/db?hostaddr=203.0.113.1&sslmode=disable',
        'postgresql://user:pass@localhost/db?hostaddr=203.0.113.1',
        'host=localhost hostaddr=203.0.113.1 sslmode=disable',
        'host=localhost,localhost hostaddr=127.0.0.1,203.0.113.1 sslmode=disable',
        'hostaddr=203.0.113.1 dbname=library sslmode=disable',
        'postgresql://user:pass@evil.com,localhost/db?sslmode=disable',
        'postgresql://user:pass@localhost,evil.com/db',
        'host=localhost, dbname=library sslmode=disable',
        'postgresql://user:pass@aws-1-ap-southeast-1.pooler.supabase.com,evil.com/postgres?sslmode=require',
        'postgresql://user:pass@evil.com,aws-1-ap-southeast-1.pooler.supabase.com/postgres?sslmode=disable',
        'postgresql://user:pass@aws-1-ap-southeast-1.pooler.supabase.com/postgres?hostaddr=203.0.113.1',
        'host=localhost service=remote_db sslmode=disable',
    ],
)
def test_validate_dsn_blocks_hostaddr_multihost_and_mixed_supabase_bypasses(dsn):
    with pytest.raises(ValueError):
        validate(dsn)


@pytest.mark.parametrize(
    'dsn',
    [
        'postgresql://LOCALHOST/qa',
        'postgresql://LocalHost:5432/qa',
        'host=LOCALHOST dbname=qa',
        'postgresql://[::1]/qa',
        'host=localhost hostaddr=127.0.0.1 dbname=qa sslmode=disable',
        'host=localhost,127.0.0.1 dbname=qa',
        'postgresql://user:pass@db.example.com/prod?sslmode=require',
    ],
)
def test_validate_dsn_allows_legitimate_loopback_and_tls_remote(dsn):
    assert validate(dsn) == dsn


@pytest.mark.parametrize(
    ('dsn', 'secret'),
    [
        ('postgresql://admin:SuperSecretPass123%ZZ@db.example.com/prod', 'SuperSecretPass123'),
        ('host=localhost SuperSecretPass123=1', 'SuperSecretPass123'),
        ('SuperSecretPass123', 'SuperSecretPass123'),
        ("host=localhost password=SuperSecretPass123 unclosed='quote", 'SuperSecretPass123'),
    ],
)
def test_validate_dsn_malformed_errors_never_leak_raw_credentials(dsn, secret):
    with pytest.raises(ValueError) as exc_info:
        validate(dsn)
    assert secret not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None


# ---------------------------------------------------------------------------
# 3. Outbox last_error sanitization & QueryCanceled error-handling safety
# ---------------------------------------------------------------------------


class _RecordingDB:
    def __init__(self):
        self.calls = []

    def execute(self, query, params=()):
        self.calls.append((query, params))
        return SimpleNamespace(rowcount=1)


class _RecordingStore:
    def __init__(self):
        self.db = _RecordingDB()

    @contextmanager
    def connect(self, *, read_only=False):
        yield self.db


def test_outbox_mark_failed_sanitizes_raw_error_messages_and_secrets():
    store = _RecordingStore()
    secret_dsn = 'postgresql://admin:TopSecret987@db.internal:5432/prod\nTraceback (most recent call last): ...'
    assert vector_outbox.mark_failed(
        store,
        event_id=1,
        source_revision=2,
        worker='worker-1',
        error_name=secret_dsn,
        attempts=1,
        max_attempts=5,
    )
    _, params = store.db.calls[-1]
    stored_error = params[2]
    assert 'TopSecret987' not in stored_error
    assert 'postgresql://' not in stored_error
    assert 'Traceback' not in stored_error
    assert '\n' not in stored_error
    assert stored_error == 'OutboxError'

    # Valid error type names and exception instances stay informative and clean.
    vector_outbox.mark_failed(
        store,
        event_id=2,
        source_revision=3,
        worker='worker-1',
        error_name='ConnectionError',
        attempts=5,
        max_attempts=5,
    )
    assert store.db.calls[-1][1][2] == 'ConnectionError'

    vector_outbox.mark_failed(
        store,
        event_id=3,
        source_revision=4,
        worker='worker-1',
        error_name=RuntimeError('secret-token-xyz'),
        attempts=5,
        max_attempts=5,
    )
    assert store.db.calls[-1][1][2] == 'RuntimeError'


def test_postgres_query_canceled_maps_to_generic_unavailable_without_leaking_sql():
    store = PostgresStore.__new__(PostgresStore)
    store.metrics = QueryMetrics()

    class _CanceledPool:
        @contextmanager
        def connection(self):
            raise psycopg.errors.QueryCanceled('canceling statement due to statement timeout: SELECT secret FROM users')
            yield  # pragma: no cover

    store.pool = _CanceledPool()
    with pytest.raises(Unavailable) as exc_info, store.connect(read_only=True):
        pass
    assert str(exc_info.value) == 'PostgreSQL unavailable'
    assert 'SELECT secret' not in str(exc_info.value)
    assert store.metrics.snapshot()['errors_total'] == 1


# ---------------------------------------------------------------------------
# 4. SQL parameterization discipline in PostgreSQL maintenance scripts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    'rel_path',
    [
        'scripts/verify_postgres_migration.py',
        'scripts/export_postgres_snapshot.py',
        'scripts/migrate_to_postgres.py',
    ],
)
def test_postgres_scripts_never_concatenate_raw_sequence_names_into_sql(rel_path):
    source = (REPO_ROOT / rel_path).read_text(encoding='utf-8')
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = node.left
            if isinstance(left, ast.Constant) and isinstance(left.value, str) and 'FROM ' in left.value.upper():
                pytest.fail(f'Raw SQL string concatenation found in {rel_path}:{node.lineno}: {left.value!r}')
