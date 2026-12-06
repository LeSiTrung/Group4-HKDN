"""Exercise the audience boundary for each registered administration operation."""

import re

from fastapi.testclient import TestClient

from app.main import create_app


def test_admin_operations_require_an_admin(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_CIRCULATION', 'true')
    monkeypatch.setenv('ENABLE_DEMO_RESERVATIONS', 'true')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    headers = {'X-Requested-With': 'LibraryAssistant'}
    with TestClient(create_app(tmp_path, testing=True), headers=headers) as client:
        paths = client.get('/openapi.json').json()['paths']
        assert '/api/admin/status' in paths
        for expected in (401, 403):
            if expected == 403:
                registered = client.post('/api/auth/register', json={
                    'email': 'reader@example.test', 'name': 'Reader', 'password': 'Synthetic-reader-123',
                })
                assert registered.status_code == 201
            for path, operations in paths.items():
                if not path.startswith('/api/admin/'):
                    continue
                target = re.sub(r'\{[^}]+\}', '1', path)
                for method in operations.keys() & {'get', 'post', 'put', 'patch', 'delete', 'head'}:
                    response = client.request(method, target, json={} if 'requestBody' in operations[method] else None)
                    assert response.status_code == expected, (method, path, response.status_code)
