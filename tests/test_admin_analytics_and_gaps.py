"""Tests for admin analytics enhancements (p50/p95 latency, resolution rate, 7-day trend)
and the privacy-preserving Knowledge Gaps review queue (/api/admin/gaps).
"""
import json

import pytest
from app.main import RuntimeMetrics, create_app
from fastapi.testclient import TestClient

PASSWORD = 'gaps-analytics-password-123'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as c:
        c.post('/api/auth/register', json={'email': 'reader@example.test', 'name': 'Private Student', 'password': PASSWORD})
        yield c


def promote_admin(client):
    with client.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")


def seed_turn(client, question, answer, *, status='answered', mode='faq', sources=None):
    with client.app.state.db() as db:
        user_id = db.execute('SELECT id FROM users').fetchone()[0]
        cid = db.execute('INSERT INTO conversations(user_id,title) VALUES (?,?)', (user_id, 'Secret Student Title')).lastrowid
        db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, question))
        mid = db.execute(
            "INSERT INTO messages(conversation_id,role,content,sources,status,mode) VALUES (?,'assistant',?,?,?,?)",
            (cid, answer, json.dumps(sources or []), status, mode),
        ).lastrowid
    return cid, mid


def test_runtime_metrics_percentiles_bounded_window():
    metrics = RuntimeMetrics(window_size=10)
    for ms in (5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 100.0):
        metrics.record(200, ms)
    snap = metrics.snapshot()
    assert snap['requests_total'] == 10
    assert snap['sample_window'] == 10
    assert snap['p50_latency_ms'] == 27.5
    assert snap['p95_latency_ms'] == 75.25
    assert snap['max_latency_ms'] == 100.0
    assert snap['errors_5xx'] == 0

    # Pushing 10 fast samples evicts the 100ms spike from the rolling window.
    for _ in range(10):
        metrics.record(200, 10.0)
    snap2 = metrics.snapshot()
    assert snap2['requests_total'] == 20
    assert snap2['sample_window'] == 10
    assert snap2['p50_latency_ms'] == 10.0
    assert snap2['p95_latency_ms'] == 10.0
    assert snap2['max_latency_ms'] == 10.0


def test_admin_status_reports_resolution_rate_daily_trend_and_latency_percentiles(client):
    seed_turn(client, 'Giờ mở cửa?', '07:30-18:30', status='answered', mode='faq')
    seed_turn(client, 'Tìm sách Python', 'Danh sách sách', status='answered', mode='catalog')
    seed_turn(client, 'Đặt phòng họp VIP ở đâu?', 'Chưa có thông tin.', status='not_found', mode='faq')
    seed_turn(client, 'Mức phí phạt mới?', 'Cần xác nhận.', status='needs_confirmation', mode='fallback')

    promote_admin(client)
    res = client.get('/api/admin/status')
    assert res.status_code == 200
    body = res.json()

    runtime = body['runtime']
    assert runtime['p50_latency_ms'] >= 0.0
    assert runtime['p95_latency_ms'] >= runtime['p50_latency_ms']
    assert runtime['max_latency_ms'] >= runtime['p95_latency_ms']
    assert runtime['sample_window'] >= 1

    chatbot = body['overview']['chatbot']
    assert chatbot['assistant_messages'] == 4
    assert chatbot['resolved_messages'] == 2
    assert chatbot['unresolved_messages'] == 2
    assert chatbot['fallback_messages'] == 1
    assert chatbot['resolution_rate_pct'] == 50.0
    assert chatbot['fallback_rate_pct'] == 25.0

    trend = chatbot['daily_trend']
    assert len(trend) == 7
    assert sum(day['total'] for day in trend) == 4
    assert sum(day['resolved'] for day in trend) == 2
    assert sum(day['unresolved'] for day in trend) == 2


def test_knowledge_gaps_requires_admin(client):
    assert client.get('/api/admin/gaps').status_code == 403
    client.cookies.clear()
    assert client.get('/api/admin/gaps').status_code == 401


def test_knowledge_gaps_exposes_unresolved_turns_without_pii_and_ranks_top_questions(client):
    seed_turn(client, 'Câu đã trả lời tốt', 'Nội dung đầy đủ', status='answered', mode='faq')
    seed_turn(client, '  Phòng học nhóm đặt ở đâu?  ', 'Chưa có thông tin.', status='not_found', mode='faq')
    seed_turn(client, 'phòng học nhóm đặt ở đâu?', 'Chưa có thông tin.', status='not_found', mode='faq')
    seed_turn(
        client,
        'Phí trả trễ bao nhiêu?',
        'Cần xác nhận với thư viện.',
        status='needs_confirmation',
        mode='faq',
        sources=[{'title': 'LIC', 'url': 'https://lic.ut.edu.vn/'}],
    )
    seed_turn(client, 'Sách gì đó', 'Bạn vui lòng nêu rõ hơn.', status='clarify', mode='faq')
    seed_turn(client, 'Tổng hợp quy định số', 'Trích nguồn dự phòng.', status='answered', mode='fallback')

    promote_admin(client)
    res = client.get('/api/admin/gaps')
    assert res.status_code == 200
    payload = res.json()

    assert payload['summary'] == {
        'total': 5,
        'not_found': 2,
        'needs_confirmation': 1,
        'clarify': 1,
        'fallback': 1,
    }
    assert payload['total'] == 5
    assert len(payload['items']) == 5
    for item in payload['items']:
        assert set(item) == {'message_id', 'question', 'answer', 'status', 'mode', 'sources', 'created_at'}

    # Zero PII or private conversation titles leaked.
    serialized = json.dumps(payload, ensure_ascii=False)
    assert 'Private Student' not in serialized
    assert 'reader@example.test' not in serialized
    assert 'Secret Student Title' not in serialized

    # Top recurring question ranked #1 with normalized deduplication.
    assert payload['top_questions'][0]['count'] == 2
    assert 'phòng học nhóm' in payload['top_questions'][0]['question'].lower()

    # Filtering by kind works cleanly.
    fallback_only = client.get('/api/admin/gaps', params={'kind': 'fallback'}).json()
    assert fallback_only['total'] == 1
    assert fallback_only['items'][0]['mode'] == 'fallback'

    not_found_only = client.get('/api/admin/gaps', params={'kind': 'not_found', 'page_size': 1, 'page': 2}).json()
    assert not_found_only['total'] == 2
    assert len(not_found_only['items']) == 1


@pytest.mark.parametrize('params', [{'kind': 'invalid'}, {'page': 0}, {'page_size': 0}, {'page_size': 51}])
def test_knowledge_gaps_validates_query_bounds(client, params):
    promote_admin(client)
    assert client.get('/api/admin/gaps', params=params).status_code == 422
