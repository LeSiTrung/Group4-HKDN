"""One-time codes let readers back in without staff ever seeing a password."""

import time

import pytest
from app.main import create_app
from app.services import study_mail
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
OLD, NEW = 'old-reader-password-123', 'new-reader-password-456'
WRONG = 'Mã không đúng hoặc đã hết hạn. Kiểm tra lại email và mã, hoặc xin mã mới.'


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    for name in ('SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'SMTP_FROM'):
        monkeypatch.delenv(name, raising=False)
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as reader, TestClient(app, headers=HEADERS) as admin, TestClient(app, headers=HEADERS) as guest:
        for client, email in ((reader, 'reader@example.test'), (admin, 'admin@example.test')):
            assert client.post('/api/auth/register', json={'email': email, 'name': email, 'password': OLD}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='admin@example.test'")
            ids = {row['email'].split('@')[0]: row['id'] for row in db.execute('SELECT id,email FROM users')}
        yield app, reader, admin, guest, ids


def _reset(client, code, email='reader@example.test', password=NEW):
    return client.post('/api/auth/password/reset', json={'email': email, 'code': code, 'new_password': password})


def _issue(admin, user_id):
    response = admin.post(f'/api/admin/users/{user_id}/reset-code')
    assert response.status_code == 200, response.text
    return response.json()['code']


def test_desk_code_replaces_the_password_once_and_signs_out_everywhere(library):
    app, reader, admin, guest, ids = library
    code = _issue(admin, ids['reader'])
    assert len(code) == 8 and code.isdigit()
    with app.state.db() as db:
        assert code not in db.execute('SELECT code_hash FROM password_resets').fetchone()[0]
        assert not any(code in str(tuple(row)) for row in db.execute('SELECT action,target FROM audit'))

    # Readers copy the code the way the desk writes it.
    assert _reset(guest, f' {code[:4]} {code[4:]} ', email='Reader@Example.test').status_code == 200
    assert reader.get('/api/auth/me').status_code == 401
    assert guest.post('/api/auth/login', json={'email': 'reader@example.test', 'password': OLD}).status_code == 401
    assert guest.post('/api/auth/login', json={'email': 'reader@example.test', 'password': NEW}).status_code == 200
    again = _reset(guest, code, password='another-password-789')
    assert again.status_code == 400 and again.json()['detail'] == WRONG
    with app.state.db() as db:
        actions = [row[0] for row in db.execute("SELECT action FROM audit WHERE action LIKE '%reset%' ORDER BY id")]
    assert actions == ['user.reset_code', 'password.reset']


def test_wrong_expired_and_unknown_look_the_same_and_guessing_stops(library):
    app, _, admin, guest, ids = library
    code = _issue(admin, ids['reader'])
    wrong = f'{(int(code) + 1) % 10 ** 8:08d}'
    for email in ('nobody@example.test', 'admin@example.test'):
        response = _reset(guest, code, email=email)
        assert response.status_code == 400 and response.json()['detail'] == WRONG
    for _ in range(5):
        assert _reset(guest, wrong).json()['detail'] == WRONG
    assert _reset(guest, code).status_code == 400  # Five misses retire even the right code.

    code = _issue(admin, ids['reader'])
    with app.state.db() as db:
        assert db.execute('SELECT attempts FROM password_resets').fetchone()[0] == 0
        db.execute('UPDATE password_resets SET issued_at=?', (int(time.time()) - 30 * 60,))
    assert _reset(guest, code).status_code == 400
    assert guest.post('/api/auth/login', json={'email': 'reader@example.test', 'password': OLD}).status_code == 200


@pytest.mark.parametrize('body', [
    {'code': '1234567', 'new_password': NEW}, {'code': 'abcdefgh', 'new_password': NEW}, {'code': '12345678', 'new_password': 'short'},
])
def test_malformed_requests_are_rejected_before_counting(library, body):
    app, _, admin, guest, ids = library
    _issue(admin, ids['reader'])
    assert guest.post('/api/auth/password/reset', json={'email': 'reader@example.test', **body}).status_code == 422
    with app.state.db() as db:
        assert db.execute('SELECT attempts FROM password_resets').fetchone()[0] == 0


def test_only_an_administrator_issues_codes_and_never_for_themselves(library):
    app, reader, admin, guest, ids = library
    path = f"/api/admin/users/{ids['admin']}/reset-code"
    assert guest.post(path).status_code == 401 and reader.post(path).status_code == 403
    assert admin.post(path).status_code == 409
    assert admin.post('/api/admin/users/99999/reset-code').status_code == 404
    with app.state.db() as db:
        db.execute("UPDATE users SET role='librarian' WHERE email='reader@example.test'")
    assert reader.post(path).status_code == 403


def test_locking_changing_role_or_password_cancels_a_pending_code(library):
    _, reader, admin, guest, ids = library
    user = f"/api/admin/users/{ids['reader']}"
    code = _issue(admin, ids['reader'])
    admin.patch(user, json={'active': False})
    assert admin.post(f'{user}/reset-code').status_code == 409
    admin.patch(user, json={'active': True})
    assert _reset(guest, code).status_code == 400

    code = _issue(admin, ids['reader'])
    admin.patch(user, json={'role': 'librarian'})
    assert _reset(guest, code).status_code == 400
    admin.patch(user, json={'role': 'reader'})

    reader.post('/api/auth/login', json={'email': 'reader@example.test', 'password': OLD})
    code = _issue(admin, ids['reader'])
    assert reader.post('/api/auth/password', json={'current_password': OLD, 'new_password': NEW}).status_code == 200
    assert _reset(guest, code, password='another-password-789').status_code == 400


def test_email_codes_stay_silent_about_accounts_and_are_limited(library, monkeypatch):
    app, _, _, guest, _ = library
    assert guest.get('/health').json()['capabilities']['password_email'] is False
    assert guest.post('/api/auth/password/forgot', json={'email': 'reader@example.test'}).status_code == 409

    monkeypatch.setattr(study_mail, 'configured', lambda: True)
    sent = []
    monkeypatch.setattr(study_mail, 'send', lambda address, subject, text: sent.append((address, text)))
    assert guest.get('/health').json()['capabilities']['password_email'] is True
    replies = {
        (response.status_code, response.text) for response in (
            guest.post('/api/auth/password/forgot', json={'email': email})
            for email in ('reader@example.test', 'nobody@example.test', 'admin@example.test', 'reader@example.test')
        )
    }
    assert replies == {(202, '{"ok":true}')}
    # Unknown and staff addresses get nothing, and a second request within two minutes sends nothing new.
    assert [address for address, _ in sent] == ['reader@example.test']
    code = sent[0][1].split('Mã của bạn: ')[1].splitlines()[0]
    assert _reset(guest, code).status_code == 200

    for _ in range(8):
        with app.state.db() as db:
            db.execute('UPDATE password_resets SET issued_at=issued_at-121')
        guest.post('/api/auth/password/forgot', json={'email': 'reader@example.test'})
    assert len(sent) == 5


def test_a_mail_failure_does_not_reach_the_reader(library, monkeypatch):
    _, _, _, guest, _ = library
    monkeypatch.setattr(study_mail, 'configured', lambda: True)

    def broken(*_):
        raise OSError('mail server unreachable')

    monkeypatch.setattr(study_mail, 'send', broken)
    assert guest.post('/api/auth/password/forgot', json={'email': 'reader@example.test'}).status_code == 202


@pytest.mark.own_database
def test_backup_never_contains_reset_codes(library, tmp_path):
    import sqlite3

    _, _, admin, _, ids = library
    _issue(admin, ids['reader'])
    target = tmp_path / 'copy.sqlite3'
    target.write_bytes(admin.post('/api/admin/backup').content)
    with sqlite3.connect(target) as db:
        assert db.execute('SELECT count(*) FROM password_resets').fetchone()[0] == 0
