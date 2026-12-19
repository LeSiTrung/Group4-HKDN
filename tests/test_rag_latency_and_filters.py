"""Regression tests for local-Qdrant large source_ids post-filtering, LLM warm-up, and admin moderation."""
import json
import sys
from datetime import date

import httpx
import numpy as np
import pytest
from app import cli
from app.api.auth import password_hash
from app.config import Settings
from app.main import create_app
from app.services import catalog, llm_service
from app.services import rag_service as rag
from fastapi.testclient import TestClient


class _DeterministicEmbedder:
    """Minimal 2-D embedder for offline VectorIndex tests."""

    def embed(self, texts):
        for text in texts:
            if 'DIGITALMATCH' in text:
                yield np.array([0.9, 0.43589], dtype=np.float32)
            elif 'PRINTTOP' in text:
                yield np.array([1.0, 0.0], dtype=np.float32)
            else:
                yield np.array([0.0, 1.0], dtype=np.float32)

    def query_embed(self, query):
        yield np.array([1.0, 0.0], dtype=np.float32)


def _book_row(row_id, *, text):
    return {
        'id': row_id,
        'question': f'Book {row_id}',
        'aliases': ['Author', 'Topic'],
        'answer': text,
    }


def test_local_qdrant_large_source_ids_avoids_match_any_filter(tmp_path, monkeypatch):
    monkeypatch.delenv('QDRANT_URL', raising=False)
    index = rag.VectorIndex(Settings(tmp_path))
    index.model = _DeterministicEmbedder()
    # 140 digital books (>128 threshold) + 20 print books
    sources = [_book_row(i, text='PRINTTOP print book') for i in range(1, 21)] + [
        _book_row(i, text='DIGITALMATCH digital book') for i in range(21, 161)
    ]
    digital_ids = set(range(21, 161))
    recorded_filters = []
    try:
        index.rebuild(sources, 'books')
        orig_query = index.client.query_points

        def spy_query(*args, **kwargs):
            recorded_filters.append(kwargs.get('query_filter'))
            return orig_query(*args, **kwargs)

        monkeypatch.setattr(index.client, 'query_points', spy_query)

        # Large source_ids (>128) in local mode must NOT pass MatchAny filter to local Qdrant
        matches = index.search_chunks('query', sources, namespace='books', source_ids=digital_ids, ready_only=True)
        assert len(matches) == 6
        assert all(m['row']['id'] in digital_ids for m in matches)
        assert recorded_filters and all(f is None for f in recorded_filters)

        # Small source_ids (<=128) in local mode still uses Qdrant Filter before top-k limit
        recorded_filters.clear()
        small_matches = index.search_chunks('query', sources, namespace='books', source_ids={25, 26}, ready_only=True)
        assert {m['row']['id'] for m in small_matches} == {25, 26}
        assert recorded_filters and recorded_filters[0] is not None
    finally:
        index.close()


def test_local_qdrant_large_source_ids_widens_candidate_pool_when_top_192_dominated(tmp_path, monkeypatch):
    monkeypatch.delenv('QDRANT_URL', raising=False)
    index = rag.VectorIndex(Settings(tmp_path))
    index.model = _DeterministicEmbedder()
    # 210 higher-scoring print books dominate the first 192 candidates; 135 digital books follow
    sources = [_book_row(i, text='PRINTTOP print book') for i in range(1, 211)] + [
        _book_row(i, text='DIGITALMATCH digital book') for i in range(211, 346)
    ]
    digital_ids = set(range(211, 346))
    seen_limits = []
    try:
        index.rebuild(sources, 'books')
        orig_query = index.client.query_points

        def spy_query(*args, **kwargs):
            seen_limits.append(kwargs.get('limit'))
            return orig_query(*args, **kwargs)

        monkeypatch.setattr(index.client, 'query_points', spy_query)
        matches = index.search_chunks('query', sources, namespace='books', source_ids=digital_ids, ready_only=True)
        assert len(matches) == 6
        assert all(m['row']['id'] in digital_ids for m in matches)
        assert seen_limits == [192, 1024]
    finally:
        index.close()


def test_remote_qdrant_kind_filter_avoids_match_any_and_faq_reads_run_concurrently(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event
    from types import SimpleNamespace

    monkeypatch.setenv('QDRANT_URL', 'http://qdrant.local:6333')
    index = rag.VectorIndex(Settings(tmp_path))
    index.model = _DeterministicEmbedder()
    sources = [_book_row(i, text='DIGITALMATCH digital book') for i in range(1, 161)]
    meta = {i: {'kind': 'digital', 'category': 'digital', 'source_url': f'https://example.org/{i}'} for i in range(1, 161)}
    docs = rag.VectorDocuments(sources, metadata_by_id=meta)
    captured = []

    class _FakeRemoteClient:
        _client = object()

        def collection_exists(self, col):
            return True

        def query_points(self, col, **kwargs):
            captured.append(kwargs.get('query_filter'))
            row_id = 1
            return SimpleNamespace(
                points=[
                    SimpleNamespace(
                        id='p1',
                        score=0.95,
                        payload={
                            'source_id': row_id,
                            'row_hash': docs.row_hashes[row_id],
                            'text': 'DIGITALMATCH digital book',
                            'kind': 'digital',
                        },
                    )
                ]
            )

        def close(self):
            pass

    try:
        index.client = _FakeRemoteClient()
        col = index._collection('books')
        index.fingerprints[col] = docs.fingerprint
        index._kind_payload_ready[col] = True
        digital_ids = set(range(1, 161))

        # Remote Qdrant with kind payload uses MatchValue(kind='digital'), never a 160/14k MatchAny list.
        hits = index.search('query', docs, namespace='books', source_ids=digital_ids, ready_only=True, kind='digital')
        assert hits and hits[0][0]['id'] == 1
        assert len(captured) == 1 and captured[0] is not None
        cond = captured[0].must[0]
        assert cond.key == 'kind' and cond.match.value == 'digital'

        # Legacy remote collection without kind payload still avoids large MatchAny (>128 IDs).
        captured.clear()
        index._kind_payload_ready[col] = False
        hits_legacy = index.search('query', docs, namespace='books', source_ids=digital_ids, ready_only=True, kind='digital')
        assert hits_legacy and hits_legacy[0][0]['id'] == 1
        assert captured == [None]

        # Warm FAQ searches (ready_only=False) share _read_access() concurrently without IndexBusy.
        kcol = index._collection('knowledge')
        kdocs = rag.VectorDocuments(sources[:2])
        index.fingerprints[kcol] = kdocs.fingerprint
        barrier = Barrier(4)
        all_concurrent = Event()

        def concurrent_query(c, **kwargs):
            if barrier.wait(timeout=3) == 0:
                all_concurrent.set()
            return SimpleNamespace(
                points=[
                    SimpleNamespace(
                        id='k1',
                        score=0.95,
                        payload={
                            'source_id': 1,
                            'row_hash': kdocs.row_hashes[1],
                            'text': 'DIGITALMATCH digital book',
                        },
                    )
                ]
            )

        index.client.query_points = concurrent_query
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: index.search_chunks('query', kdocs, namespace='knowledge'), range(4)))
        assert all_concurrent.is_set()
        assert all(len(r) == 1 for r in results)
    finally:
        index.close()


def test_normalize_catalog_and_fuzzy_expand_equivalence():
    assert catalog.normalize_catalog('  C++ & C# Programming 2026! ') == 'c++ c# programming 2026'
    assert catalog.normalize_catalog('Đào Huy Bích — Kỹ thuật điều khiển') == 'dao huy bich ky thuat dieu khien'
    vocab = {
        6: (
            ('python', catalog._char_counts('python')),
            ('system', catalog._char_counts('system')),
        ),
        5: (('pyton', catalog._char_counts('pyton')),),
    }
    assert 'python' in catalog._expand_fuzzy_word('pyton', vocab)
    assert 'system' not in catalog._expand_fuzzy_word('pyton', vocab)


def test_llm_warm_model_disabled_for_non_ollama(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    res = llm_service.warm_model()
    assert res['warmed'] is False
    assert res['skipped'] is True
    assert res['error'] == 'provider_not_ollama'


def test_llm_warm_model_sends_1token_json_probe_and_handles_error(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
    monkeypatch.setenv('OLLAMA_URL', 'http://127.0.0.1:11434')
    monkeypatch.setenv('LLM_NUM_GPU', '-1')
    monkeypatch.setenv('LLM_KEEP_ALIVE', '25m')
    monkeypatch.setenv('LLM_NUM_CTX', '3072')
    captured = []

    def ok_handler(request):
        captured.append((str(request.url), json.loads(request.content.decode('utf-8'))))
        return httpx.Response(
            200,
            json={
                'message': {'content': '{'},
                'load_duration': 150_000_000,
                'prompt_eval_duration': 20_000_000,
                'eval_duration': 10_000_000,
            },
        )

    monkeypatch.setattr(
        llm_service,
        'client',
        lambda: httpx.Client(transport=httpx.MockTransport(ok_handler)),
    )
    settings = Settings(tmp_path, llm_num_ctx=3072)
    res = llm_service.warm_model(settings)
    assert res['warmed'] is True
    assert res['error'] is None
    assert res['num_gpu'] == -1
    assert res['num_ctx'] == 3072
    assert res['keep_alive'] == '25m'
    assert res['load_ms'] == 150.0
    assert len(captured) == 1
    url, payload = captured[0]
    assert url.endswith('/api/chat')
    assert payload['think'] is False
    assert payload['stream'] is False
    assert payload['options']['num_predict'] == 1
    assert payload['options']['num_gpu'] == -1
    assert payload['format']['required'] == ['answer']

    # Failure path degrades cleanly without raising
    def fail_handler(request):
        raise httpx.ConnectError('refused')

    monkeypatch.setattr(
        llm_service,
        'client',
        lambda: httpx.Client(transport=httpx.MockTransport(fail_handler)),
    )
    failed = llm_service.warm_model(settings)
    assert failed['warmed'] is False
    assert failed['error'] == 'ConnectError'


def test_cli_ai_warmup_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['app.cli', 'ai-warmup'])
    monkeypatch.setattr(llm_service, 'warm_model', lambda settings=None: {'warmed': True, 'model': 'qwen3:1.7b'})
    with pytest.raises(SystemExit) as ok_exit:
        cli.main()
    assert ok_exit.value.code == 0
    assert json.loads(capsys.readouterr().out)['warmed'] is True

    monkeypatch.setattr(llm_service, 'warm_model', lambda settings=None: {'warmed': False, 'error': 'ConnectError'})
    with pytest.raises(SystemExit) as fail_exit:
        cli.main()
    assert fail_exit.value.code == 1


def test_admin_moderation_lifecycle_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    today_iso = date.today().isoformat()
    app = create_app(data_dir=tmp_path, testing=True)
    headers = {'X-Requested-With': 'LibraryAssistant'}

    with TestClient(app) as client:
        with app.state.db() as db:
            db.execute(
                "INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,'admin')",
                ('mod.admin@uth.edu.vn', 'Mod Admin', password_hash.hash('AdminModPass!2026')),
            )

        # Register reader and verify RBAC blocks admin routes
        assert client.post(
            '/api/auth/register',
            json={'email': 'mod.reader@uth.edu.vn', 'password': 'ReaderModPass!2026', 'name': 'Reader Mod'},
            headers=headers,
        ).status_code == 201
        assert client.get('/api/admin/knowledge', headers=headers).status_code == 403
        assert client.get('/api/admin/books', headers=headers).status_code == 403
        assert client.get('/api/admin/feedback', headers=headers).status_code == 403

        # Reader asks a question and submits negative feedback
        chat_res = client.post('/api/chat', json={'message': 'Thư viện có dịch vụ in ấn không?'}, headers=headers).json()
        assert client.post(
            '/api/feedback',
            json={'message_id': chat_res['message_id'], 'rating': -1, 'comment': 'Chưa có thông tin in ấn'},
            headers=headers,
        ).status_code == 200
        assert client.post('/api/auth/logout', headers=headers).status_code == 200

        # Admin signs in
        assert client.post(
            '/api/auth/login',
            json={'email': 'mod.admin@uth.edu.vn', 'password': 'AdminModPass!2026'},
            headers=headers,
        ).status_code == 200

        # 1. Feedback review preserves reader privacy
        fb = client.get('/api/admin/feedback?rating=-1', headers=headers)
        assert fb.status_code == 200
        fb_body = fb.json()
        assert fb_body['total'] == 1
        assert fb_body['summary'] == {'positive': 0, 'negative': 1}
        assert 'mod.reader@uth.edu.vn' not in fb.text
        assert 'user_id' not in fb_body['items'][0]

        # 2. Knowledge moderation: draft hidden -> approve live -> unpublish hidden -> delete
        k_body = {
            'title': 'Dịch vụ in ấn thư viện',
            'question': 'Thư viện có dịch vụ in ấn không?',
            'aliases': [],
            'keywords': ['dịch vụ in ấn'],
            'answer': 'Liên hệ quầy tầng 1 để được hướng dẫn dịch vụ in ấn và sao chụp.',
            'category': 'services',
            'source_url': 'https://lic.ut.edu.vn/in-an/',
            'source_title': 'LIC In ấn',
            'checked_at': today_iso,
            'status': 'needs_confirmation',
            'published': False,
        }
        kid = client.post('/api/admin/knowledge', json=k_body, headers=headers).json()['id']
        assert 'quầy tầng 1' not in client.post('/api/chat', json={'message': k_body['question']}, headers=headers).json()['answer']
        assert client.put(
            f'/api/admin/knowledge/{kid}',
            json={**k_body, 'status': 'reviewed_public', 'published': True},
            headers=headers,
        ).status_code == 200
        assert 'quầy tầng 1' in client.post('/api/chat', json={'message': k_body['question']}, headers=headers).json()['answer']
        assert client.put(
            f'/api/admin/knowledge/{kid}',
            json={**k_body, 'published': False},
            headers=headers,
        ).status_code == 200
        assert 'quầy tầng 1' not in client.post('/api/chat', json={'message': k_body['question']}, headers=headers).json()['answer']
        assert client.delete(f'/api/admin/knowledge/{kid}', headers=headers).status_code == 200

        # 3. Catalog moderation: draft hidden -> MARC indexing approve -> stale 409 -> publish visible
        b_body = {
            'title': 'Cơ sở tự động hóa tàu thủy',
            'author': 'Lê Văn Minh',
            'year': '2026',
            'kind': 'books',
            'subjects': 'Tự động hóa',
            'description': 'DDC: 623.8',
            'source_url': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=998877',
            'checked_at': today_iso,
            'published': False,
        }
        bid = client.post('/api/admin/books', json=b_body, headers=headers).json()['id']
        assert client.get(f'/api/catalog/{bid}').status_code == 404
        with app.state.db() as db:
            db.execute(
                'INSERT INTO book_marc(book_id,source_url,checked_at,snapshot_sha256,subjects,summary,audience) VALUES (?,?,?,?,?,?,?)',
                (bid, b_body['source_url'], today_iso, 'b' * 64, 'Hàng hải', 'Tóm tắt MARC chuẩn.', 'Sinh viên'),
            )
        prev = client.get(f'/api/admin/books/{bid}/indexing', headers=headers).json()
        assert client.post(
            f'/api/admin/books/{bid}/indexing',
            json={'revision': prev['revision'], 'fields': ['subjects', 'summary']},
            headers=headers,
        ).status_code == 200
        assert client.post(
            f'/api/admin/books/{bid}/indexing',
            json={'revision': prev['revision'], 'fields': ['subjects']},
            headers=headers,
        ).status_code == 409
        fresh = next(b for b in client.get('/api/admin/books?q=tự động hóa tàu thủy', headers=headers).json()['items'] if b['id'] == bid)
        assert client.put(
            f'/api/admin/books/{bid}',
            json={**b_body, 'subjects': fresh['subjects'], 'description': fresh['description'], 'published': True, 'revision': fresh['revision']},
            headers=headers,
        ).status_code == 200
        assert client.get(f'/api/catalog/{bid}').status_code == 200
