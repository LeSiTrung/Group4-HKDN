"""Functional regression for paginated review totals on an isolated SQLite fixture."""
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app.api import feedback_review
from app.main import create_app


@pytest.fixture
def staff(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        created = client.post('/api/auth/register', json={
            'name': 'Synthetic Reviewer', 'email': 'review@example.test', 'password': 'test-review-queues-123'
        })
        assert created.is_success
        with client.app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
            uid = db.execute('SELECT id FROM users').fetchone()[0]
            for ix, (status, mode, rating, resolution) in enumerate([
                ('not_found', 'faq', -1, None),
                ('answered', 'fallback', 1, None),
                ('clarify', 'faq', -1, 'dismissed'),
                ('needs_confirmation', 'faq', None, 'resolved'),
                ('answered', 'faq', 1, None),
            ]):
                cid = db.execute('INSERT INTO conversations(user_id,title) VALUES (?,?)', (uid, f'fixture {ix}')).lastrowid
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, f'Question {ix}'))
                mid = db.execute(
                    "INSERT INTO messages(conversation_id,role,content,status,mode,sources) VALUES (?,'assistant',?,?,?,'[]')",
                    (cid, f'Answer {ix}', status, mode)
                ).lastrowid
                if rating is not None:
                    db.execute('INSERT INTO feedback(user_id,message_id,rating) VALUES (?,?,?)', (uid, mid, rating))
                if resolution:
                    db.execute('INSERT INTO gap_resolutions(message_id,resolution,resolved_by) VALUES (?,?,?)', (mid, resolution, uid))
        trace = []
        original = feedback_review.staff_database

        @contextmanager
        def traced(*args, **kwargs):
            with original(*args, **kwargs) as db:
                db.set_trace_callback(trace.append)
                try:
                    yield db
                finally:
                    db.set_trace_callback(None)

        monkeypatch.setattr(feedback_review, 'staff_database', traced)
        yield client, trace


def page(staff, endpoint, params):
    client, trace = staff
    trace.clear()
    result = client.get('/api/admin/' + endpoint, params=params)
    assert result.status_code == 200
    return result.json(), [' '.join(s.lower().split()) for s in trace if s.lstrip().upper().startswith('SELECT')]


def test_feedback_totals_do_not_rescan_join(staff):
    for params, total in [({}, 4), ({'rating': '-1'}, 2), ({'rating': '1', 'page': '10000'}, 2)]:
        body, reads = page(staff, 'feedback', {**params, 'page_size': 1})
        assert body['summary'] == {'positive': 2, 'negative': 2}
        assert body['total'] == total
        assert len(body['items']) == (0 if 'page' in params else 1)
        assert not any(s.startswith('select count(*) from feedback f ') for s in reads), 'redundant total scan'


def test_gap_totals_include_combined_filters_without_second_join(staff):
    cases = [
        ({}, 2), ({'state': 'all'}, 4), ({'state': 'resolved'}, 2),
        ({'state': 'open', 'kind': 'fallback'}, 1),
        ({'state': 'all', 'kind': 'clarify', 'q': 'question 2'}, 1),
        ({'state': 'resolved', 'kind': 'clarify', 'q': 'question 1'}, 0),
        ({'q': 'Answer 1', 'page': '10000'}, 1), ({'q': 'no match'}, 0),
    ]
    for params, total in cases:
        body, reads = page(staff, 'gaps', {**params, 'page_size': 1})
        assert (body['summary']['total'], body['summary']['open']) == (4, 2)
        assert body['total'] == total
        assert len(body['items']) == (0 if not total or 'page' in params else 1)
        assert not any(s.startswith('select count(*) from messages m ') for s in reads), 'redundant total scan'
