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
    res = client.get('/api/admin/status?refresh=true')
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
    assert chatbot['weekly_quality']['current'] == {'total': 4, 'resolved': 2, 'rate': 50.0}
    assert chatbot['weekly_quality']['previous'] == {'total': 0, 'resolved': 0, 'rate': None}
    assert chatbot['resolution_rate_pct'] == 50.0
    assert chatbot['fallback_rate_pct'] == 25.0

    trend = chatbot['daily_trend']
    assert len(trend) == 7
    assert sum(day['total'] for day in trend) == 4
    assert sum(day['resolved'] for day in trend) == 2
    assert sum(day['unresolved'] for day in trend) == 2
    assert sum(day['caveated'] for day in trend) == 0

    # An answer that asks the reader to check with a librarian still counts as unresolved, but is told apart.
    seed_turn(client, 'Có được mang nước vào không?', 'Bạn nên hỏi lại thủ thư.', status='needs_confirmation', mode='faq')
    today = client.get('/api/admin/status?refresh=true').json()['overview']['chatbot']['daily_trend'][-1]
    assert (today['total'], today['resolved'], today['unresolved'], today['caveated']) == (5, 2, 3, 1)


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
        'open': 5,
        'resolved': 0,
        'dismissed': 0,
        'not_found': 2,
        'needs_confirmation': 1,
        'clarify': 1,
        'fallback': 1,
    }
    assert payload['total'] == 5
    assert len(payload['items']) == 5
    for item in payload['items']:
        assert set(item) == {'message_id', 'question', 'answer', 'status', 'mode', 'sources', 'created_at', 'resolution'}
        assert item['resolution'] is None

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

    # Search filter works and escapes LIKE wildcards safely.
    searched = client.get('/api/admin/gaps', params={'q': 'Phí trả trễ'}).json()
    assert searched['total'] == 1
    assert 'Phí trả trễ' in searched['items'][0]['question']
    assert client.get('/api/admin/gaps', params={'q': '100%'}).json()['total'] == 0


def test_knowledge_gap_resolve_dismiss_reopen_lifecycle_and_admin_status_fields(client):
    _, answered_mid = seed_turn(client, 'Giờ mở cửa?', '07:30-18:30', status='answered', mode='faq')
    _, gap_mid_1 = seed_turn(client, 'Đặt phòng học nhóm ở đâu?', 'Chưa có thông tin.', status='not_found', mode='faq')
    _, gap_mid_2 = seed_turn(client, 'Viết giúp code Python', 'Ngoài phạm vi thư viện.', status='not_found', mode='faq')

    # Reader cannot resolve or reopen gaps.
    assert client.post(f'/api/admin/gaps/{gap_mid_1}/resolve', json={'resolution': 'resolved'}).status_code == 403
    assert client.delete(f'/api/admin/gaps/{gap_mid_1}/resolve').status_code == 403

    promote_admin(client)
    # Resolving a non-gap (answered) turn returns 404.
    assert client.post(f'/api/admin/gaps/{answered_mid}/resolve', json={'resolution': 'resolved'}).status_code == 404
    # Linking a non-existent knowledge_id returns 404.
    assert client.post(f'/api/admin/gaps/{gap_mid_1}/resolve', json={'resolution': 'resolved', 'knowledge_id': 999999}).status_code == 404

    with client.app.state.db() as db:
        kid = db.execute('SELECT id FROM knowledge LIMIT 1').fetchone()[0]

    # Status initially shows 2 open gaps plus speech/demo/warmup fields.
    st_before = client.get('/api/admin/status?refresh=true').json()
    assert st_before['overview']['chatbot']['open_gaps'] == 2
    assert 'configured' in st_before['speech']
    assert isinstance(st_before['demo_reservations'], bool)
    assert 'warmup' in st_before['llm']

    # Resolve gap 1 linked to FAQ and dismiss gap 2.
    r1 = client.post(f'/api/admin/gaps/{gap_mid_1}/resolve', json={'resolution': 'resolved', 'knowledge_id': kid, 'note': 'Đã bổ sung FAQ'})
    assert r1.status_code == 200
    assert r1.json()['resolution']['knowledge_id'] == kid
    r2 = client.post(f'/api/admin/gaps/{gap_mid_2}/resolve', json={'resolution': 'dismissed', 'note': 'Ngoài phạm vi'})
    assert r2.status_code == 200

    # Open queue is now empty; resolved queue contains both with zero PII.
    open_view = client.get('/api/admin/gaps', params={'state': 'open'}).json()
    assert open_view['total'] == 0
    assert open_view['top_questions'] == []
    assert open_view['summary']['open'] == 0
    assert open_view['summary']['resolved'] == 1
    assert open_view['summary']['dismissed'] == 1

    resolved_view = client.get('/api/admin/gaps', params={'state': 'resolved'}).json()
    assert resolved_view['total'] == 2
    assert 'reader@example.test' not in json.dumps(resolved_view, ensure_ascii=False)
    assert 'Private Student' not in json.dumps(resolved_view, ensure_ascii=False)

    st_after = client.get('/api/admin/status?refresh=true').json()
    assert st_after['overview']['chatbot']['open_gaps'] == 0

    # Reopen gap 1 -> open_gaps returns to 1; reopening again returns 404.
    reopen = client.delete(f'/api/admin/gaps/{gap_mid_1}/resolve')
    assert reopen.status_code == 200
    assert client.delete(f'/api/admin/gaps/{gap_mid_1}/resolve').status_code == 404
    assert client.get('/api/admin/status?refresh=true').json()['overview']['chatbot']['open_gaps'] == 1

    # Audit log records resolve, dismiss, and reopen actions.
    with client.app.state.db() as db:
        actions = [row[0] for row in db.execute('SELECT action FROM audit ORDER BY id')]
    assert 'gap.resolved' in actions
    assert 'gap.dismissed' in actions
    assert 'gap.reopen' in actions


@pytest.mark.parametrize('params', [{'kind': 'invalid'}, {'state': 'bad'}, {'page': 0}, {'page_size': 0}, {'page_size': 51}])
def test_knowledge_gaps_validates_query_bounds(client, params):
    promote_admin(client)
    assert client.get('/api/admin/gaps', params=params).status_code == 422


def test_admin_status_reports_circulation_and_exact_channel_readiness(client, monkeypatch):
    monkeypatch.setenv('MESSENGER_PAGE_ACCESS_TOKEN', 'only-token-partial')
    for key in ('MESSENGER_APP_SECRET', 'MESSENGER_VERIFY_TOKEN', 'MESSENGER_PAGE_ID', 'MESSENGER_GRAPH_VERSION'):
        monkeypatch.delenv(key, raising=False)
    for key in ('ZALO_APP_ID', 'ZALO_OA_SECRET_KEY', 'ZALO_OA_ID', 'ZALO_ACCESS_TOKEN', 'ZALO_APP_SECRET_KEY', 'ZALO_REFRESH_TOKEN'):
        monkeypatch.delenv(key, raising=False)

    with client.app.state.db() as db:
        db.execute(
            "INSERT INTO channel_events(event_key, channel, status, created_at) VALUES "
            "('k1', 'messenger', 'sent', 1700000000), ('k2', 'zalo', 'failed', 1700000001)"
        )

    health = client.get('/health').json()
    assert health['capabilities']['circulation'] is True
    assert health['capabilities']['messenger_configured'] is False
    assert health['capabilities']['zalo_configured'] is False

    promote_admin(client)
    st = client.get('/api/admin/status?refresh=true').json()
    assert st['circulation']['enabled'] is True
    assert isinstance(st['circulation']['opac_sync'], bool)
    assert st['circulation']['reserved'] == 0
    assert st['circulation']['checked_out'] == 0
    assert st['circulation']['overdue'] == 0

    ch = st['channels']
    assert ch['messenger'] is False
    assert 'MESSENGER_APP_SECRET' in ch['messenger_missing']
    assert 'MESSENGER_PAGE_ACCESS_TOKEN' not in ch['messenger_missing']
    assert ch['zalo'] is False
    assert ch['events']['total'] == 2
    assert ch['events']['sent'] == 1
    assert ch['events']['failed'] == 1
    assert ch['events']['by_channel']['messenger']['sent'] == 1
    assert ch['events']['by_channel']['zalo']['failed'] == 1


@pytest.mark.parametrize('role', ['admin', 'librarian'])
def test_review_matches_current_sources_and_rechecks_before_link(client, role):
    with client.app.state.db() as db:
        kid, question = db.execute("SELECT id, question FROM knowledge WHERE category='opac' AND published=1 AND status!='needs_confirmation' LIMIT 1").fetchone()
    _, mid = seed_turn(client, question, 'Chưa biết', status='not_found')
    url = f'/api/admin/review/{mid}/matches'
    resolve = f'/api/admin/gaps/{mid}/resolve'
    assert client.post(url).status_code == 403
    with client.app.state.db() as db:
        db.execute('UPDATE users SET role=?', (role,))
    matches = client.post(url).json()['matches']
    assert 1 <= len(matches) <= 3
    assert matches[0]['id'] == kid
    link = {'knowledge_id': kid, 'revision': matches[0]['revision']}
    assert client.post(resolve, json={'revision': link['revision']}).status_code == 422
    assert client.post(resolve, json={**link, 'resolution': 'dismissed'}).status_code == 422
    with client.app.state.db() as db:
        assert db.execute('SELECT count(*) FROM messages').fetchone()[0] == 2
        assert db.execute('SELECT count(*) FROM gap_resolutions').fetchone()[0] == 0
        db.execute("UPDATE knowledge SET answer='Nội dung mới' WHERE id=?", (kid,))
    assert client.post(resolve, json=link).status_code == 409
    updated = client.post(url).json()['matches'][0]
    assert updated['answer'] == 'Nội dung mới'
    link['revision'] = updated['revision']
    assert client.post(resolve, json=link).status_code == 200
    assert client.post(resolve, json=link).status_code == 409
    assert client.post(resolve, json={'resolution': 'dismissed'}).status_code == 409
    with client.app.state.db() as db:
        saved = db.execute('SELECT resolution, knowledge_id FROM gap_resolutions WHERE message_id=?', (mid,)).fetchone()
        assert tuple(saved) == ('resolved', kid)


def test_review_requires_gap_or_feedback_and_excludes_unusable_items(client):
    _, mid = seed_turn(client, 'Tra cứu OPAC', 'Thông tin cũ')
    _, gap = seed_turn(client, 'Tra cứu OPAC', 'Chưa biết', status='not_found')
    promote_admin(client)
    url = f'/api/admin/review/{mid}/matches'
    assert client.post(url).status_code == 404
    with client.app.state.db() as db:
        db.execute('INSERT INTO feedback(user_id,message_id,rating) SELECT id,?,-1 FROM users', (mid,))
        ids = [r[0] for r in db.execute('SELECT id FROM knowledge LIMIT 4')]
        db.execute('UPDATE knowledge SET published=0')
        db.execute("UPDATE knowledge SET published=1,valid_until='2000-01-01' WHERE id=?", (ids[1],))
        db.execute("UPDATE knowledge SET published=1,status='needs_confirmation' WHERE id=?", (ids[2],))
        db.execute("UPDATE knowledge SET published=1,status='reviewed_public',category='fees' WHERE id=?", (ids[3],))
    assert client.post(url).json()['matches'] == []
    for kid in ids:
        assert client.post(f'/api/admin/gaps/{gap}/resolve', json={'knowledge_id': kid}).status_code == 409


def test_review_semantic_results_are_filtered_and_can_degrade(client, monkeypatch):
    _, mid = seed_turn(client, 'Tra cứu tài nguyên bằng cách nào vậy?', 'Chưa biết', status='not_found')
    promote_admin(client)
    url = f'/api/admin/review/{mid}/matches'
    monkeypatch.setenv('ENABLE_VECTORS', 'true')
    monkeypatch.setattr(client.app.state.settings, 'testing', False)
    with client.app.state.db() as db:
        excluded = db.execute("SELECT id FROM knowledge WHERE published=1 LIMIT 1").fetchone()[0]
        db.execute("UPDATE knowledge SET status='needs_confirmation' WHERE id=?", (excluded,))
    calls = []

    def search(question, rows, *, source_ids):
        calls.append(source_ids)
        blocked = next(row for row in rows if row['id'] == excluded)
        allowed = next(row for row in rows if row['id'] in source_ids)
        return [{'row': row, 'score': 0.9, 'text': row['answer']} for row in (blocked, allowed)]

    monkeypatch.setattr(client.app.state.vectors, 'search_chunks', search)
    result = client.post(url).json()
    assert calls and excluded not in calls[0]
    assert result['method'] in ('semantic', 'hybrid')
    assert result['matches'] and all(item['id'] in calls[0] for item in result['matches'])

    def unavailable(*args, **kwargs):
        raise RuntimeError('offline')

    monkeypatch.setattr(client.app.state.vectors, 'search_chunks', unavailable)
    assert client.post(url).json()['degraded'] is True


def test_feedback_insights_count_turns_once_without_exposing_content(client):
    _, mid = seed_turn(client, 'Quen mat khau OPAC secret@example.test', 'A', status='clarify', mode='fallback')
    seed_turn(client, 'Gia hạn sách', 'B', status='needs_confirmation', sources=[{'url': 'https://lic.ut.edu.vn'}])
    seed_turn(client, 'Tài khoản', 'C')
    endpoint = '/api/admin/feedback?insights=true'
    assert client.get(endpoint).status_code == 403
    with client.app.state.db() as db:
        db.execute('INSERT INTO feedback(user_id,message_id,rating) SELECT id,?,-1 FROM users', (mid,))
        db.execute("UPDATE users SET role='librarian'")
    data = client.get(endpoint + '&rating=1').json()
    assert data['items'] == []
    assert data['insights'] == [
        {'topic': 'Tài khoản và đăng nhập', 'total': 1, 'negative': 1, 'pending': 1, 'no_source': 1,
         'clarify': 1, 'unconfirmed': 0, 'fallback': 1},
        {'topic': 'Gia hạn', 'total': 1, 'negative': 0, 'pending': 1, 'no_source': 0,
         'clarify': 0, 'unconfirmed': 1, 'fallback': 0},
    ]
    assert client.post(f'/api/admin/gaps/{mid}/resolve', json={}).status_code == 200
    assert client.get(endpoint).json()['insights'][0]['pending'] == 0


def test_title_code_prefilter_still_checks_whole_title(monkeypatch):
    from app.services import catalog
    calls = []

    def fetch(factory, expression, kind, *, include_underscore):
        assert include_underscore is False
        calls.append(expression)
        return [{'id': 1, 'title': 'Other JAV0081'}, {'id': 2, 'title': 'Guide to Java JAV0081'}]

    monkeypatch.setattr(catalog, '_fts_fetch', fetch)
    monkeypatch.setattr(catalog, 'item', dict)
    rows = catalog._fts_search_rows(None, 1, 'guide to java jav0081', set(), set(), 'all', 'title', False)
    assert calls == ['title : ("jav0081")']
    assert [r['id'] for r in rows] == [2]


def test_runtime_sample_is_admin_only(client):
    assert client.get('/api/admin/runtime').status_code == 403
    assert client.post('/api/chat', json={'message': 'Hello'}).status_code == 200
    promote_admin(client)
    response = client.get('/api/admin/runtime')
    assert response.status_code == 200
    sample = response.json()
    assert sample['chat']['sample_window'] == 1
    assert sample['resources']['cpus'] >= 1
    assert sample['p95_latency_ms'] >= sample['p50_latency_ms']
    assert sample['catalog_warmup'] == 'disabled'
    assert 'audit' not in sample
