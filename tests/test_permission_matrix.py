"""Every published operation is asked by every role, so a new route cannot open by accident."""
import re
import socket

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

HEADERS={'X-Requested-With':'LibraryAssistant'}
ADMIN_ONLY={
    ('POST','/api/admin/ai/check'),('GET','/api/admin/audit'),('GET','/api/admin/audit/export'),
    ('POST','/api/admin/backup'),('POST','/api/admin/crawl'),('GET','/api/admin/jobs'),
    ('POST','/api/admin/outbox/process'),('POST','/api/admin/outbox/reconcile'),('POST','/api/admin/outbox/retry'),
    ('POST','/api/admin/reindex'),('POST','/api/admin/retrieval'),('GET','/api/admin/runtime'),
    ('GET','/api/admin/status'),('GET','/api/admin/sync'),('POST','/api/admin/sync/dspace/collect'),
    ('POST','/api/admin/sync/dspace/reconcile'),('POST','/api/admin/sync/opac/cache-clear'),
    ('POST','/api/admin/sync/opac/import'),('GET','/api/admin/users'),('POST','/api/admin/users'),
    ('PATCH','/api/admin/users/{user_id}'),('POST','/api/admin/users/{user_id}/reset-code'),
}
# Everything else asks for an account. These are open on purpose.
PUBLIC={
    ('GET','/api/auth/me'),('POST','/api/auth/login'),('POST','/api/auth/logout'),('POST','/api/auth/register'),
    ('POST','/api/auth/password/forgot'),('POST','/api/auth/password/reset'),
}


@pytest.fixture
def matrix(tmp_path,monkeypatch):
    resolve=socket.getaddrinfo

    def local_only(host,*args,**kwargs):
        if host not in ('127.0.0.1','localhost','::1',None):
            raise socket.gaierror('no outside network in this test')
        return resolve(host,*args,**kwargs)

    monkeypatch.setattr(socket,'getaddrinfo',local_only)
    monkeypatch.setenv('LLM_PROVIDER','none')
    monkeypatch.setenv('ENABLE_VECTORS','false')
    app=create_app(tmp_path,testing=True)
    with TestClient(app,headers=HEADERS) as guest:
        clients={'guest':guest}
        for role in ('reader','librarian'):
            client=TestClient(app,headers=HEADERS)
            assert client.post('/api/auth/register',json={'email':f'{role}@example.test','name':role,
                'password':'matrix-password-123'}).status_code==201
            with app.state.db() as db:
                db.execute('UPDATE users SET role=? WHERE email=?',(role,f'{role}@example.test'))
            clients[role]=client
        operations=[(method.upper(),path) for path,methods in app.openapi()['paths'].items() for method in methods]

        def ask(role,method,path):
            url=re.sub(r'\{[^}]+\}','999999',path)
            return clients[role].request(method,url,**({} if method=='GET' else {'json':{}})).status_code

        yield operations,ask


def test_admin_operations_refuse_guests_and_readers(matrix):
    operations,ask=matrix
    admin=[row for row in operations if row[1].startswith('/api/admin/')]
    assert len(admin)>=80
    assert {row:ask('guest',*row) for row in admin}==dict.fromkeys(admin,401)
    assert {row:ask('reader',*row) for row in admin}==dict.fromkeys(admin,403)


def test_librarians_are_refused_exactly_the_system_operations(matrix):
    operations,ask=matrix
    admin=[row for row in operations if row[1].startswith('/api/admin/')]
    assert {row for row in admin if ask('librarian',*row)==403}==ADMIN_ONLY


def test_personal_data_needs_an_account(matrix):
    operations,ask=matrix
    personal=('/api/auth/','/api/conversations','/api/export','/api/feedback','/api/memory','/api/shelf',
        '/api/study-','/api/topics','/api/library/loans','/api/library/renew','/api/circulation/loans','/api/circulation/fees/pay')
    rows=[row for row in operations if row[1].startswith(personal) and row not in PUBLIC]
    assert len(rows)>=18
    assert {row:ask('guest',*row) for row in rows}==dict.fromkeys(rows,401)
