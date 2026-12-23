"""Comprehensive tests for Admin vs Librarian vs Reader RBAC, user management,
searchable audit log + CSV export, expiring content alerts, and online SQLite backup.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest
from app.api.auth import optional_user
from app.main import create_app
from app.services.knowledge import today
from fastapi.testclient import TestClient

PASSWORD = 'RBAC-Secure-Password-2026!'
HEADERS = {'X-Requested-With': 'LibraryAssistant'}


@pytest.fixture
def app_instance(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ENABLE_CIRCULATION', 'true')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        res = client.post('/api/auth/register', json={
            'email': 'superadmin@ut.edu.vn',
            'name': 'Quản trị Hệ thống',
            'password': PASSWORD,
        })
        assert res.status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='superadmin@ut.edu.vn'")
        yield app, client, tmp_path


def test_rbac_matrix_separates_admin_librarian_and_reader(app_instance):
    app, admin_client, _ = app_instance

    # Admin creates a Librarian and a Reader via API
    lib_res = admin_client.post('/api/admin/users', json={
        'email': 'thuthu@ut.edu.vn',
        'name': 'Thủ thư Biên mục',
        'password': PASSWORD,
        'role': 'librarian',
    })
    assert lib_res.status_code == 201, lib_res.text
    assert lib_res.json()['role'] == 'librarian'
    assert 'password_hash' not in lib_res.json()

    # Duplicate email returns 409
    assert admin_client.post('/api/admin/users', json={
        'email': 'thuthu@ut.edu.vn',
        'name': 'Trùng Email',
        'password': PASSWORD,
        'role': 'librarian',
    }).status_code == 409

    # Login as Librarian in an isolated TestClient
    with TestClient(app, headers=HEADERS) as lib_client:
        login = lib_client.post('/api/auth/login', json={'email': 'thuthu@ut.edu.vn', 'password': PASSWORD})
        assert login.status_code == 200
        assert set(login.json()['user']) == {'id', 'email', 'name', 'role'}
        assert login.json()['user']['role'] == 'librarian'

        # Librarian CAN access all operational modules
        assert lib_client.get('/api/admin/knowledge').status_code == 200
        assert lib_client.get('/api/admin/knowledge/template').status_code == 200
        assert lib_client.get('/api/admin/books').status_code == 200
        assert lib_client.get('/api/admin/books/template').status_code == 200
        assert lib_client.get('/api/admin/schedules').status_code == 200
        assert lib_client.get('/api/admin/circulation/loans').status_code == 200
        assert lib_client.get('/api/admin/renewals').status_code == 200
        assert lib_client.get('/api/admin/feedback').status_code == 200
        assert lib_client.get('/api/admin/gaps').status_code == 200
        assert lib_client.get('/api/admin/expiring').status_code == 200

        # Librarian CAN create a knowledge draft
        created_k = lib_client.post('/api/admin/knowledge', json={
            'title': 'Quy định mới từ thủ thư',
            'question': 'Thủ thư cập nhật quy định ở đâu?',
            'answer': 'Cập nhật trực tiếp tại Kho tri thức.',
            'category': 'policy',
            'source_url': 'https://lic.ut.edu.vn/quy-dinh/',
            'source_title': 'LIC UTH',
            'checked_at': today().isoformat(),
            'status': 'reviewed_public',
            'published': False,
        })
        assert created_k.status_code == 201

        # Librarian is STRICTLY DENIED (403) on all Admin-only endpoints
        admin_only_calls = [
            ('GET', '/api/admin/status', None),
            ('POST', '/api/admin/ai/check', None),
            ('POST', '/api/admin/retrieval', {'query': 'giờ mở cửa'}),
            ('POST', '/api/admin/reindex', None),
            ('GET', '/api/admin/jobs', None),
            ('POST', '/api/admin/crawl', {'url': 'https://lic.ut.edu.vn/', 'max_pages': 1}),
            ('GET', '/api/admin/users', None),
            ('POST', '/api/admin/users', {'email': 'new@ut.edu.vn', 'name': 'X', 'password': PASSWORD, 'role': 'reader'}),
            ('PATCH', '/api/admin/users/1', {'active': False}),
            ('GET', '/api/admin/audit', None),
            ('GET', '/api/admin/audit/export', None),
            ('POST', '/api/admin/backup', None),
        ]
        for method, path, body in admin_only_calls:
            resp = lib_client.request(method, path, json=body)
            assert resp.status_code == 403, (method, path, resp.status_code, resp.text)

        # Librarian cannot self-delete staff account
        self_del = lib_client.request('DELETE', '/api/auth/me', json={'password': PASSWORD})
        assert self_del.status_code == 409


def test_role_change_revokes_sessions_and_protects_self_and_last_admin(app_instance):
    app, admin_client, _ = app_instance

    # Admin creates a second user as librarian
    lib = admin_client.post('/api/admin/users', json={
        'email': 'staff@ut.edu.vn',
        'name': 'Cán bộ A',
        'password': PASSWORD,
        'role': 'librarian',
    }).json()
    lib_id = lib['id']

    with TestClient(app, headers=HEADERS) as staff_client:
        assert staff_client.post('/api/auth/login', json={'email': 'staff@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        assert staff_client.get('/api/auth/me').status_code == 200

        # Users list reports active_sessions for logged-in staff
        users_before = admin_client.get('/api/admin/users').json()
        staff_row = next(u for u in users_before if u['id'] == lib_id)
        assert staff_row['active_sessions'] >= 1

        # Admin cannot change own role or lock self
        me_id = admin_client.get('/api/auth/me').json()['user']['id']
        assert admin_client.patch(f'/api/admin/users/{me_id}', json={'role': 'librarian'}).status_code == 409
        assert admin_client.patch(f'/api/admin/users/{me_id}', json={'active': False}).status_code == 409

        # Empty patch rejected with 422
        assert admin_client.patch(f'/api/admin/users/{lib_id}', json={}).status_code == 422

        # Changing role from librarian -> reader revokes all sessions immediately
        demote = admin_client.patch(f'/api/admin/users/{lib_id}', json={'role': 'reader'})
        assert demote.status_code == 200
        assert demote.json()['user']['role'] == 'reader'
        assert staff_client.get('/api/auth/me').status_code == 401
        assert staff_client.get('/api/admin/knowledge').status_code == 401

        # Promote to admin, then demote back -> works while >= 2 admins exist
        assert admin_client.patch(f'/api/admin/users/{lib_id}', json={'role': 'admin'}).status_code == 200
        assert admin_client.patch(f'/api/admin/users/{lib_id}', json={'role': 'librarian'}).status_code == 200


def test_inflight_demotion_admin_to_librarian_blocked_on_admin_only_endpoint(app_instance):
    app, admin_client, _ = app_instance
    me = admin_client.get('/api/auth/me').json()['user']

    def demote_midflight():
        with app.state.db() as db:
            row = dict(db.execute('SELECT * FROM users WHERE id=?', (me['id'],)).fetchone())
            row['_session_token_hash'] = db.execute('SELECT token_hash FROM sessions WHERE user_id=?', (me['id'],)).fetchone()[0]
            db.execute("UPDATE users SET role='librarian' WHERE id=?", (me['id'],))
        return row

    app.dependency_overrides[optional_user] = demote_midflight
    try:
        assert admin_client.get('/api/admin/users').status_code == 403
        assert admin_client.get('/api/admin/audit').status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_audit_log_filtering_csv_export_expiring_alerts_and_backup(app_instance):
    app, admin_client, tmp_path = app_instance
    yesterday = (today() - timedelta(days=2)).isoformat()
    soon = (today() + timedelta(days=5)).isoformat()
    far = (today() + timedelta(days=60)).isoformat()

    # Seed expired & expiring knowledge and schedules
    for title, until in [('Quy định hết hạn', yesterday), ('Quy định sắp hết hạn', soon), ('Quy định dài hạn', far)]:
        res = admin_client.post('/api/admin/knowledge', json={
            'title': title,
            'question': f'{title}?',
            'answer': 'Nội dung kiểm thử.',
            'category': 'policy',
            'source_url': 'https://lic.ut.edu.vn/policy/',
            'source_title': 'LIC',
            'checked_at': today().isoformat(),
            'status': 'reviewed_public',
            'published': True,
            'valid_until': until,
        })
        assert res.status_code == 201, res.text

    for note, vfrom, vuntil in [('Lịch cũ', yesterday, yesterday), ('Lịch sắp hết', today().isoformat(), soon)]:
        res = admin_client.post('/api/admin/schedules', json={
            'branch': '1',
            'weekday': 0,
            'opens': '07:30',
            'closes': '17:00',
            'valid_from': vfrom,
            'valid_until': vuntil,
            'note': note,
            'verified_by': 'LIC',
            'source_url': 'https://lic.ut.edu.vn/lich/',
            'source_title': 'LIC',
            'checked_at': today().isoformat(),
            'closed': False,
        })
        assert res.status_code == 201, res.text

    # Check /api/admin/expiring & /api/admin/status overview.expiring
    exp = admin_client.get('/api/admin/expiring', params={'days': 14}).json()
    assert exp['summary']['knowledge_expired'] == 1
    assert exp['summary']['knowledge_expiring'] == 1
    assert exp['summary']['schedules_expired'] == 1
    assert exp['summary']['schedules_expiring'] == 1

    st = admin_client.get('/api/admin/status').json()
    assert st['overview']['expiring']['expired_total'] == 2
    assert st['overview']['expiring']['expiring_total'] == 2
    assert 'librarians_count' in st['overview']['operations']

    # Inject a formula-like audit target to test CSV injection neutralization
    with app.state.db() as db:
        db.execute("INSERT INTO audit(actor_id, action, target) VALUES (1, 'system.test', '=CMD|calc')")

    # Audit log search & category filter
    audit_all = admin_client.get('/api/admin/audit').json()
    assert audit_all['total'] >= 6
    assert len(audit_all['actors']) >= 1

    audit_sched = admin_client.get('/api/admin/audit', params={'category': 'schedule'}).json()
    assert audit_sched['total'] == 2
    assert all(row['action'].startswith('schedule.') for row in audit_sched['items'])

    audit_q = admin_client.get('/api/admin/audit', params={'q': 'CMD'}).json()
    assert audit_q['total'] == 1

    # Audit CSV export neutralizes leading '='
    csv_res = admin_client.get('/api/admin/audit/export', params={'q': 'CMD'})
    assert csv_res.status_code == 200
    assert 'text/csv' in csv_res.headers['content-type']
    csv_text = csv_res.content.decode('utf-8-sig')
    assert "'=CMD|calc" in csv_text

    # Online SQLite backup produces a valid DB with active sessions stripped!
    backup_res = admin_client.post('/api/admin/backup')
    if getattr(admin_client.app.state.store, 'postgres', False):
        assert backup_res.status_code == 409 and 'pg_dump' in backup_res.json()['detail']
        return
    assert backup_res.status_code == 200
    assert 'uth-library-backup-' in backup_res.headers['content-disposition']
    backup_file = tmp_path / 'downloaded_backup.sqlite3'
    backup_file.write_bytes(backup_res.content)
    with sqlite3.connect(str(backup_file)) as conn:
        assert conn.execute('SELECT count(*) FROM users').fetchone()[0] >= 1
        assert conn.execute('SELECT count(*) FROM knowledge').fetchone()[0] >= 3
        assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0] == 0
        actions = [r[0] for r in conn.execute('SELECT action FROM audit')]
        assert 'system.backup' in actions


def test_staff_badges_accessible_to_admin_and_librarian_only(app_instance):
    app, admin_client, _ = app_instance
    lib = admin_client.post('/api/admin/users', json={
        'name': 'Thủ thư Badge',
        'email': 'badge.lib@ut.edu.vn',
        'password': PASSWORD,
        'role': 'librarian',
    })
    assert lib.status_code == 201
    rdr = admin_client.post('/api/admin/users', json={
        'name': 'Bạn đọc Badge',
        'email': 'badge.reader@ut.edu.vn',
        'password': PASSWORD,
        'role': 'reader',
    })
    assert rdr.status_code == 201

    admin_badges = admin_client.get('/api/admin/badges')
    assert admin_badges.status_code == 200
    payload = admin_badges.json()
    assert set(payload.keys()) == {'knowledge', 'gaps', 'renewals', 'circulation', 'tasks'}
    assert all(isinstance(v, int) and v >= 0 for v in payload.values())

    with TestClient(app, headers=HEADERS) as lib_client:
        assert lib_client.post('/api/auth/login', json={'email': 'badge.lib@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        lib_badges = lib_client.get('/api/admin/badges')
        assert lib_badges.status_code == 200
        assert lib_badges.json() == payload

    with TestClient(app, headers=HEADERS) as reader_client:
        assert reader_client.post('/api/auth/login', json={'email': 'badge.reader@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        assert reader_client.get('/api/admin/badges').status_code == 403
