"""Functional query-budget checks for signed-in chat; all records are synthetic."""
import json
from contextlib import contextmanager

import pytest
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.mark.parametrize('endpoint', ['/api/chat', '/api/chat/stream'])
def test_signed_turn_reads_quotas_once_before_and_once_inside_write(tmp_path, monkeypatch, endpoint):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={
            'name': 'Synthetic Reader', 'email': 'reader@example.test', 'password': 'synthetic-fixture-pass',
        }).status_code == 201
        original = app.state.db
        quota_reads = []

        def observe(sql):
            norm = ' '.join(sql.lower().split())
            if norm.startswith('select') and any(term in norm for term in (
                'sum(length(m.content))', 'select id from conversations where id=',
                'select max(id) from messages where', 'select count(*) from messages where conversation_id=',
                'select count(*) from conversations where user_id=',
            )):
                quota_reads.append(1)

        @contextmanager
        def counted():
            with original() as db:
                db.set_trace_callback(observe)
                try:
                    yield db
                finally:
                    db.set_trace_callback(None)

        monkeypatch.setattr(app.state, 'db', counted)
        cid = None
        counts = []
        for message in ['Xin chào', 'Cảm ơn']:
            quota_reads.clear()
            payload = {'message': message}
            if cid is not None:
                payload['conversation_id'] = cid
            response = client.post(endpoint, json=payload)
            assert response.status_code == 200
            if endpoint.endswith('/stream'):
                done = next(block for block in response.text.split('\n\n') if block.startswith('event: done\n'))
                result = json.loads(done.split('data: ', 1)[1])
            else:
                result = response.json()
            assert result['answer'] and result['message_id']
            assert cid in (None, result['conversation_id'])
            cid = result['conversation_id']
            counts.append(len(quota_reads))
        assert len(client.get(f'/api/conversations/{cid}').json()['messages']) == 4
        assert counts == [2, 2]  # same per-turn read budget on a new or continuing conversation
