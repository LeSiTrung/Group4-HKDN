"""Functional query-budget checks for signed-in chat; all records are synthetic."""
import json
from contextlib import contextmanager

import pytest
from app.api import chat as chat_api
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
        context_reads = []

        def observe(sql):
            norm = ' '.join(sql.lower().split())
            if norm.startswith('select') and any(term in norm for term in (
                'sum(length(m.content))', 'select id from conversations where id=',
                'select max(id) from messages where', 'select count(*) from messages where conversation_id=',
                'select count(*) from conversations where user_id=',
            )):
                quota_reads.append(1)
            if 'from conversation_summaries' in norm or (
                'from messages where conversation_id=' in norm and 'order by id desc limit' in norm
            ):
                context_reads.append(1)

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
        context_counts = []
        for message in ['Xin chào', 'Cảm ơn']:
            quota_reads.clear()
            context_reads.clear()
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
            context_counts.append(len(context_reads))
        assert len(client.get(f'/api/conversations/{cid}').json()['messages']) == 4
        assert counts == [2, 2]  # same per-turn read budget on a new or continuing conversation
        assert context_counts == [0, 1]  # saved summary and recent turns share a single SELECT


@pytest.mark.parametrize(('count', 'with_summary'), [(0, False), (0, True), (23, False), (23, True)])
def test_chat_context_keeps_turn_order_limit_and_optional_summary(tmp_path, monkeypatch, count, with_summary):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    captured = []

    def capture(_request, payload, history, _user):
        captured.append((payload._summary.campus, history))
        return {'answer': 'Fixture reply', 'status': 'answered', 'mode': 'faq', 'sources': [], 'suggestions': []}

    monkeypatch.setattr(chat_api, '_run_answer', capture)
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': 'context@example.test', 'password': 'synthetic-fixture-pass',
        }).status_code == 201
        with app.state.db() as db:
            uid = db.execute('SELECT id FROM users WHERE email=?', ('context@example.test',)).fetchone()[0]
            cid = db.execute('INSERT INTO conversations(user_id,title) VALUES (?,?) RETURNING id',
                             (uid, 'Fixture history')).fetchone()[0]
            if with_summary:
                db.execute('INSERT INTO conversation_summaries(conversation_id,summary) VALUES (?,?)',
                           (cid, json.dumps({'active': 'hours', 'campus': '2'})))
            db.executemany(
                "INSERT INTO messages(conversation_id,role,content,context_query,books,list_book_ids) "
                "VALUES (?,'assistant',?,?,?,?)",
                [(cid, f'Turn {i}', f'Context {i}', '[{"id":7}]', '[8]') for i in range(count)],
            )
        response = client.post('/api/chat', json={'message': 'Fixture follow-up', 'conversation_id': cid})
        assert response.status_code == 200
        expected = [
            {'role': 'assistant', 'content': f'Turn {i}', 'context_query': f'Context {i}',
             'book_ids': [7], 'list_book_ids': [8]}
            for i in range(max(0, count - chat_api.MAX_HISTORY_TURNS), count)
        ]
        assert captured == [('2' if with_summary else None, expected)]
