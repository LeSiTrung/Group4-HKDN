"""Fixes from the outside review of the public site: what strangers can read, and how often they can ask."""

import pytest
from app.main import create_app
from app.security import MAX_FAILED_LOGINS, RequestGate
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'mat-khau-dai-12'


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The app with the limits of a real installation, reached through the edge."""
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('UTH_ORIGIN_SECRET', 'edge-only')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={**HEADERS, 'X-UTH-Origin-Secret': 'edge-only', 'CF-Connecting-IP': '203.0.113.5'}) as client:
        app.state.settings.testing = False
        yield client


def gate_of(client):
    layer = client.app.middleware_stack
    while not isinstance(layer, RequestGate):
        layer = layer.app
    return layer


def login(client, password, **headers):
    return client.post('/api/auth/login', json={'email': 'an@example.org', 'password': password}, headers=headers)


def test_visitors_see_only_what_the_page_needs(site):
    body = site.get('/health').json()
    assert body['status'] == 'ok'
    assert set(body) == {'status', 'capabilities'}
    assert set(body['capabilities']) <= {'defense_demo', 'circulation', 'password_email', 'speech_configured'}
    assert site.get('/api/admin/health').status_code == 401


def test_staff_still_see_the_service_details(site):
    assert site.post('/api/auth/register', json={'email': 'an@example.org', 'name': 'An', 'password': PASSWORD}).status_code == 201
    assert site.get('/api/admin/health').status_code == 403
    with site.app.state.db() as db:
        db.execute("UPDATE users SET role='admin' WHERE email='an@example.org'")
    body = site.get('/api/admin/health').json()
    assert body['database_engine'] == 'postgresql' and 'vectors' in body['capabilities']


def test_repeated_wrong_passwords_lock_that_address_only(site):
    assert site.post('/api/auth/register', json={'email': 'an@example.org', 'name': 'An', 'password': PASSWORD}).status_code == 201
    gate = gate_of(site)
    for _ in range(MAX_FAILED_LOGINS):
        gate.hits.clear()
        assert login(site, 'sai-mat-khau-12').status_code == 401
    gate.hits.clear()
    locked = login(site, PASSWORD)
    assert locked.status_code == 429 and '15 phút' in locked.json()['detail'] and locked.headers['retry-after'] == '900'
    assert login(site, PASSWORD, **{'CF-Connecting-IP': '203.0.113.9'}).status_code == 200


def test_a_right_password_clears_the_count(site):
    assert site.post('/api/auth/register', json={'email': 'an@example.org', 'name': 'An', 'password': PASSWORD}).status_code == 201
    gate = gate_of(site)
    for _ in range(2):
        for _ in range(MAX_FAILED_LOGINS - 1):
            gate.hits.clear()
            assert login(site, 'sai-mat-khau-12').status_code == 401
        gate.hits.clear()
        assert login(site, PASSWORD).status_code == 200


def test_chat_has_its_own_allowance_per_visitor(site):
    ask = lambda ip: site.post('/api/chat', json={'message': 'Chào bạn'}, headers={'CF-Connecting-IP': ip}).status_code
    assert [ask('203.0.113.5') for _ in range(60)] == [200] * 60
    assert ask('203.0.113.5') == 429
    assert ask('203.0.113.6') == 200
    assert site.get('/api/catalog', params={'q': 'logistics'}).status_code == 200


def test_the_server_address_does_not_answer_without_the_edge(site):
    del site.headers['X-UTH-Origin-Secret']
    assert site.get('/health').status_code == 403
    assert site.post('/api/chat', json={'message': 'Chào bạn'}).status_code == 403


def test_the_address_from_the_worker_wins_and_ipv6_neighbours_share(site):
    def ask(**headers):
        return site.post('/api/chat', json={'message': 'Chào bạn'}, headers=headers).status_code
    assert [ask(**{'X-UTH-Client-IP': f'2001:db8:1:2::{n:x}', 'CF-Connecting-IP': '2a06:98c0:3600::103'}) for n in range(1, 61)] == [200] * 60
    assert ask(**{'X-UTH-Client-IP': '2001:db8:1:2::ffff'}) == 429
    assert ask(**{'X-UTH-Client-IP': '2001:db8:1:3::1'}) == 200


@pytest.mark.parametrize('field, value', [
    ('name', '<img src=x onerror=alert(1)>'), ('name', 'An\nBcc: x@example.org'),
    ('email', '<script>alert(1)</script>@x.com'), ('email', 'a"b@example.org'), ('email', 'an,binh@example.org'),
])
def test_markup_is_refused_at_sign_up(site, field, value):
    body = {'email': 'an@example.org', 'name': 'An', 'password': PASSWORD, field: value}
    assert site.post('/api/auth/register', json=body).status_code == 422


@pytest.mark.parametrize('name, email', [('Nguyễn Thị Ánh', 'anh.nguyen+lib@ut.edu.vn'), ("D'Arcy O'Neil (GV)", 'o_neil-2@sub.ut.edu.vn')])
def test_ordinary_names_and_emails_still_sign_up(site, name, email):
    reply = site.post('/api/auth/register', json={'email': email, 'name': name, 'password': PASSWORD})
    assert reply.status_code == 201 and reply.json()['user']['name'] == name
