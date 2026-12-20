"""Tests for POST /api/chat/stream SSE contract, auth, persistence, and error handling."""
import json

import httpx
import pytest
from app.main import create_app
from app.services import assistant, llm_service
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}


def parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events = []
    for block in raw_text.strip().split('\n\n'):
        if not block.strip():
            continue
        name = None
        data_lines = []
        for line in block.splitlines():
            if line.startswith('event:'):
                name = line[len('event:'):].strip()
            elif line.startswith('data:'):
                data_lines.append(line[len('data:'):].strip())
        if name is not None and data_lines:
            events.append((name, json.loads('\n'.join(data_lines))))
    return events


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        yield client


def test_stream_guest_matches_chat_contract_and_sse_headers(client):
    regular = client.post('/api/chat', json={'message': 'Hướng dẫn tra cứu OPAC'}).json()
    response = client.post('/api/chat/stream', json={'message': 'Hướng dẫn tra cứu OPAC'})
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    assert response.headers.get('x-accel-buffering') == 'no'
    assert 'no-cache' in response.headers.get('cache-control', '')

    events = parse_sse(response.text)
    assert events[0][0] == 'status'
    assert not any(name == 'delta' for name, _ in events)
    assert events[0][1]['stage'] == 'retrieving'
    assert events[-1][0] == 'done'
    assert events[-1][1] == regular


def test_chat_routes_only_rank_identical_lexical_candidates_once(client, monkeypatch):
    from app.services import retrieval

    with client.app.state.db() as db:
        db.execute('DELETE FROM knowledge')
        row = insert_knowledge(db, KnowledgeInput(
            title='Lớp định hướng', question='Lớp hướng dẫn sử dụng cơ sở dữ liệu',
            answer='Thư viện tổ chức lớp hướng dẫn sử dụng cơ sở dữ liệu cho sinh viên đầu khóa.',
            keywords=['cơ sở dữ liệu'], category='orientation',
            source_title='LIC', source_url='https://lic.ut.edu.vn/orientation/',
            checked_at=today(), status='reviewed_public', published=True,
        ))
    actual_rank = retrieval.keyword_search
    calls = []

    def count_rank(question, rows):
        calls.append(question)
        return actual_rank(question, rows)

    monkeypatch.setattr(assistant, 'keyword_search', count_rank)
    monkeypatch.setattr(retrieval, 'keyword_search', count_rank)
    message = 'Thư viện tổ chức lớp hướng dẫn khai thác cơ sở dữ liệu thế nào?'
    counts = []
    response = client.post('/api/chat', json={'message': message})
    assert response.status_code == 200
    counts.append(len(calls))
    calls.clear()
    reply = response.json()
    stream = client.post('/api/chat/stream', json={'message': message})
    assert stream.status_code == 200
    counts.append(len(calls))
    assert parse_sse(stream.text)[-1] == ('done', reply)
    assert reply['status'] == 'answered'
    assert row['answer'] in reply['answer']
    assert {item['url'] for item in reply['sources']} == {row['source_url']}
    assert counts == [1, 1]


def test_stream_emits_generating_stage_when_llm_runs(client, monkeypatch):
    with client.app.state.db() as db:
        db.execute('DELETE FROM knowledge')
        row = insert_knowledge(db, KnowledgeInput(
            title='Lớp định hướng', question='Lớp hướng dẫn sử dụng cơ sở dữ liệu',
            answer='Thư viện tổ chức lớp hướng dẫn sử dụng cơ sở dữ liệu cho sinh viên đầu khóa.',
            keywords=['cơ sở dữ liệu'], category='orientation',
            source_title='LIC', source_url='https://lic.ut.edu.vn/orientation/',
            checked_at=today(), status='reviewed_public', published=True,
        ))
    client.app.state.settings.testing = False
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setattr(
        assistant, 'retrieve_knowledge',
        lambda *args, **kwargs: {
            'ranked': [(row, 0.72)],
            'evidence': [{'source_id': row['id'], 'text': row['answer'], 'chunk_id': 'c1'}],
            'method': 'hybrid',
            'degraded': False,
        },
    )
    monkeypatch.setattr(
        llm_service, 'client',
        lambda: httpx.Client(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={'message': {'content': '{"answer":"1"}'}}),
        )),
    )
    response = client.post('/api/chat/stream', json={'message': 'Thư viện tổ chức lớp hướng dẫn khai thác cơ sở dữ liệu thế nào?'})
    assert response.status_code == 200
    events = parse_sse(response.text)
    stages = [data['stage'] for name, data in events if name == 'status']
    assert stages == ['retrieving', 'generating']
    done_event = events[-1]
    assert done_event[0] == 'done'
    assert done_event[1]['mode'] == 'rag'
    assert 'sinh viên đầu khóa' in done_event[1]['answer']


def test_stream_signed_in_persists_conversation_and_validates_ownership(client):
    assert client.post('/api/auth/register', json={
        'name': 'Stream Reader', 'email': 'stream@example.test', 'password': 'stream-reader-password-123',
    }).status_code == 201

    first = client.post('/api/chat/stream', json={'message': 'Xin chào'})
    assert first.status_code == 200
    done = parse_sse(first.text)[-1][1]
    cid = done['conversation_id']
    assert cid and done['message_id']

    second = client.post('/api/chat/stream', json={'message': 'Hướng dẫn tra cứu OPAC', 'conversation_id': cid})
    events = parse_sse(second.text)
    assert [data['text'] for name, data in events if name == 'delta'] == [events[-1][1]['answer']]
    assert second.status_code == 200
    done2 = parse_sse(second.text)[-1][1]
    assert done2['conversation_id'] == cid and done2['message_id'] > done['message_id']

    saved = client.get(f'/api/conversations/{cid}').json()['messages']
    assert len(saved) == 4

    # Logout and register a second user: foreign conversation must return 404 before streaming.
    client.post('/api/auth/logout')
    assert client.post('/api/auth/register', json={
        'name': 'Other Reader', 'email': 'other-stream@example.test', 'password': 'other-reader-password-123',
    }).status_code == 201
    foreign = client.post('/api/chat/stream', json={'message': 'Xin chào', 'conversation_id': cid})
    assert foreign.status_code == 404


def test_stream_rejects_csrf_blank_and_handles_internal_errors_safely(client):
    no_header = TestClient(client.app).post('/api/chat/stream', json={'message': 'Xin chào'})
    assert no_header.status_code == 403
    assert client.post('/api/chat/stream', json={'message': '   '}).status_code == 422
    assert client.post('/api/chat/stream', json={'message': 'Xin chào', 'conversation_id': 9999}).status_code == 404

    client.app.state.answer = lambda text, history=None: (_ for _ in ()).throw(RuntimeError('secret-internal-trace'))
    errored = client.post('/api/chat/stream', json={'message': 'Xin chào'})
    assert errored.status_code == 200
    events = parse_sse(errored.text)
    assert events[-1][0] == 'error'
    assert 'secret-internal-trace' not in errored.text
    assert events[-1][1]['detail']


def test_stream_emits_error_on_concurrent_history_change(client):
    assert client.post('/api/auth/register', json={
        'name': 'Tab Reader', 'email': 'tab@example.test', 'password': 'tab-reader-password-123',
    }).status_code == 201
    first = client.post('/api/chat', json={'message': 'Xin chào'}).json()
    cid = first['conversation_id']

    def mutate_mid_turn(message, history=None):
        with client.app.state.db() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user','Other tab')", (cid,))
        return {'answer': 'OK', 'status': 'answered', 'sources': [], 'suggestions': [], 'mode': 'faq'}

    client.app.state.answer = mutate_mid_turn
    response = client.post('/api/chat/stream', json={'message': 'Tiếp tục', 'conversation_id': cid})
    assert response.status_code == 200
    events = parse_sse(response.text)
    assert events[-1][0] == 'error'
    assert 'tab khác' in events[-1][1]['detail']
    assert events[-1][1]['status'] == 409
    assert events[-1][1]['code'] == 'chat_history_changed'
    assert not any(name == 'delta' for name, _ in events)


def test_stream_emits_401_status_when_session_revoked_mid_stream(client):
    assert client.post('/api/auth/register', json={
        'name': 'Revoked Reader', 'email': 'revoked-stream@example.test', 'password': 'revoked-stream-password-123',
    }).status_code == 201

    def revoke_mid_turn(message, history=None):
        with client.app.state.db() as db:
            db.execute('DELETE FROM sessions')
        return {'answer': 'OK', 'status': 'answered', 'sources': [], 'suggestions': [], 'mode': 'faq'}

    client.app.state.answer = revoke_mid_turn
    response = client.post('/api/chat/stream', json={'message': 'Xin chào'})
    assert response.status_code == 200
    events = parse_sse(response.text)
    assert events[-1][0] == 'error'
    assert events[-1][1]['status'] == 401
    assert not any(name == 'delta' for name, _ in events)
