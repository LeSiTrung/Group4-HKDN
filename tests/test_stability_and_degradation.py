"""Smoke and degradation tests for health/ready probes, Ollama/Qdrant outages, and chat fallbacks."""
import json

import httpx
import pytest
from app import main
from app.database.errors import Unavailable
from app.main import create_app
from app.services import llm_service, rag_service
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}


def test_health_reports_database_state_and_degrades_without_500(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        ok = client.get('/health')
        assert ok.status_code == 200
        payload = ok.json()
        assert payload['status'] == 'ok'
        assert payload['database'] is True
        assert payload['knowledge_count'] > 0
        assert payload['capabilities']['llm_degraded'] is False

        def broken(*args, **kwargs):
            raise Unavailable('private-database-failure')

        monkeypatch.setattr(client.app.state.store, '_transaction', broken)
        degraded = client.get('/health')
        assert degraded.status_code == 503
        bad = degraded.json()
        assert bad['status'] == 'degraded'
        assert bad['database'] is False
        assert bad['knowledge_count'] == 0
        assert 'private-database-failure' not in degraded.text


def test_ready_503_does_not_inflate_errors_5xx_metric(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setattr(main, 'check_model', lambda: {'ready': False, 'configured': True})
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        assert client.get('/ready').status_code == 503
        assert client.app.state.metrics.snapshot()['errors_5xx'] == 0


def test_chat_and_stream_smoke_degrade_gracefully_when_ollama_and_qdrant_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_URL', 'http://127.0.0.1:19999')
    monkeypatch.setenv('ENABLE_VECTORS', 'true')
    monkeypatch.setenv('QDRANT_URL', 'http://127.0.0.1:16333')
    llm_service.clear_cache()

    def failing_transport(request):
        raise httpx.ConnectError('ollama offline', request=request)

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(failing_transport)))

    app = create_app(tmp_path, testing=True)

    with TestClient(app, headers=HEADERS) as client:
        app.state.settings.testing = False

        # Force Qdrant client failure deterministically without waiting on network timeouts.
        def fail_init(model=True):
            raise ConnectionError('qdrant offline')

        monkeypatch.setattr(app.state.vectors, '_init', fail_init)
        assert client.get('/health').status_code == 200
        ready = client.get('/ready')
        assert ready.status_code == 503
        assert ready.json() == {'status': 'unavailable', 'checks': {'database': True, 'model': False}}

        # 1. Exact/strong FAQ lookup succeeds without Ollama or Qdrant.
        faq = client.post('/api/chat', json={'message': 'Làm thế nào để tra cứu sách tại thư viện?'})
        assert faq.status_code == 200
        faq_body = faq.json()
        assert faq_body['status'] == 'answered'
        assert faq_body['sources']

        # 2. Library hours lookup succeeds offline.
        hours = client.post('/api/chat', json={'message': 'Thư viện mở cửa lúc mấy giờ hôm nay?'})
        assert hours.status_code == 200
        assert hours.json()['status'] in ('answered', 'needs_confirmation')

        # 3. Partial-match question that attempts RAG + vector search falls back cleanly to FAQ.
        fallback = client.post('/api/chat', json={'message': 'Phòng đọc sách và quy định sử dụng thư viện có những lưu ý gì?'})
        assert fallback.status_code == 200
        fb_body = fallback.json()
        assert fb_body['status'] == 'answered'
        assert fb_body['mode'] in ('faq', 'fallback')
        assert fb_body['answer']

        # Knowledge cooldown should now be armed so subsequent searches degrade immediately.
        assert app.state.vectors.knowledge_retry_at > 0

        # 4. Out-of-scope question it should not know returns a clear redirect instead of hallucinating.
        unknown = client.post('/api/chat', json={'message': 'Cách nấu phở bò ngon nhất thế giới là gì?'})
        assert unknown.status_code == 200
        unk_body = unknown.json()
        assert unk_body['status'] == 'not_found'
        assert unk_body['sources'] == []

        # 5. SSE streaming endpoint also completes cleanly during outage.
        stream_res = client.post('/api/chat/stream', json={'message': 'Làm thế nào để tra cứu sách tại thư viện?'})
        assert stream_res.status_code == 200
        assert 'event: done' in stream_res.text
        done_lines = [line[6:] for line in stream_res.text.splitlines() if line.startswith('data: ')]
        done_payload = json.loads(done_lines[-1])
        assert done_payload['status'] == 'answered'

        # 6. Catalog search degrades cleanly to local lexical search.
        catalog = client.get('/api/catalog', params={'q': 'cơ học'})
        assert catalog.status_code == 200
        assert len(catalog.json()['items']) >= 1


def test_knowledge_vector_cooldown_skips_repeated_failures_and_clears_on_invalidate(tmp_path, monkeypatch):
    monkeypatch.setenv('QDRANT_URL', 'http://127.0.0.1:16333')
    settings = rag_service.VectorIndex(main.Settings.load(tmp_path, testing=False))
    attempts = []

    def fail_init(model=True):
        attempts.append(1)
        raise ConnectionError('qdrant unreachable')

    monkeypatch.setattr(settings, '_init', fail_init)
    rows = [{'id': 1, 'question': 'Hỏi thử', 'aliases': [], 'keywords': [], 'answer': 'Nội dung thử nghiệm.'}]
    try:
        try:
            settings.search_chunks('Hỏi thử', rows)
        except ConnectionError:
            pass
        assert len(attempts) == 1
        # Second call during cooldown raises IndexBusy immediately without touching Qdrant again.
        try:
            settings.search_chunks('Hỏi thử', rows)
            raise AssertionError('Expected IndexBusy during cooldown')
        except rag_service.IndexBusy:
            pass
        assert len(attempts) == 1
        # Explicit invalidate resets cooldown so operator recovery retries immediately.
        settings.invalidate()
        assert settings.knowledge_retry_at == 0
    finally:
        settings.close()


def test_llm_unreachable_cooldown_skips_repeat_connect_attempts_and_clears_on_clear_cache(monkeypatch):
    llm_service.clear_cache()
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
    monkeypatch.setenv('OLLAMA_URL', 'http://127.0.0.1:19999')
    assert llm_service.circuit_state() == {'degraded': False, 'reason': None}
    llm_service._mark_unreachable('ollama', 'http://127.0.0.1:19999', 'qwen3:1.7b', reason='model_unreachable')
    assert llm_service.circuit_state() == {'degraded': True, 'reason': 'model_unreachable'}
    # During cooldown, generate_answer returns None immediately with outcome='unavailable'.
    assert llm_service.generate_answer('Cách tra cứu OPAC?', [{'id': 1, 'answer': 'Mở OPAC để tra cứu.'}]) is None
    assert llm_service.last_generation_outcome() == 'unavailable'
    llm_service.clear_cache()
    assert llm_service.circuit_state() == {'degraded': False, 'reason': None}


@pytest.mark.parametrize('failure', ['timeout', 500, 503])
def test_ollama_inference_cooldown_survives_healthy_model_listing(monkeypatch, failure):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
    monkeypatch.setenv('OLLAMA_URL', 'http://127.0.0.1:19999')
    monkeypatch.setenv('LLM_CACHE_TTL', '0')
    now = [100.0]
    monkeypatch.setattr(llm_service, 'monotonic', lambda: now[0])
    calls = []

    def handler(request):
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'qwen3:1.7b'}]})
        calls.append(request.url.path)
        if len(calls) == 1:
            if failure == 'timeout':
                raise httpx.ReadTimeout('fixture', request=request)
            return httpx.Response(failure)
        return httpx.Response(200, json={'message': {'content': '{"answer":"1"}'}})

    monkeypatch.setattr(llm_service, '_http_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    llm_service.clear_cache()
    try:
        def generate():
            answer = llm_service.generate_answer('Cách tra cứu OPAC?', [{'id': 1, 'answer': 'Mở OPAC.'}])
            return answer, llm_service.last_generation_outcome()

        assert generate() == (None, 'unavailable')
        assert llm_service.check_model()['model_available']
        assert llm_service.circuit_state() == {'degraded': True, 'reason': 'inference_failed'}
        assert generate() == (None, 'unavailable')
        assert calls == ['/api/chat']
        now[0] += llm_service._UNREACHABLE_COOLDOWN_SECONDS + 1
        assert generate() == ({'answer': 'Mở OPAC.', 'source_ids': [1]}, 'answered')
        assert calls == ['/api/chat', '/api/chat']
        assert not llm_service.circuit_state()['degraded']
    finally:
        llm_service.clear_cache()


def test_llm_model_missing_circuit_breaker_avoids_404_spam_and_recovers(tmp_path, monkeypatch):
    import http.server
    import threading

    hits = []
    state = {'has_model': False}

    class MockOllama(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(('GET', self.path))
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            models = [{'name': 'qwen3:1.7b'}] if state['has_model'] else []
            self.wfile.write(json.dumps({'models': models}).encode('utf-8'))

        def do_POST(self):
            hits.append(('POST', self.path))
            self.rfile.read(int(self.headers.get('Content-Length', 0)))
            if not state['has_model']:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(b'{"error":"model not found"}')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'message': {'content': '{"answer":"1"}'}}).encode('utf-8'))

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(('127.0.0.1', 0), MockOllama)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        llm_service.clear_cache()
        monkeypatch.setenv('LLM_PROVIDER', 'ollama')
        monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
        monkeypatch.setenv('OLLAMA_URL', f'http://127.0.0.1:{port}')
        monkeypatch.setenv('ENABLE_VECTORS', 'false')

        # 1. check_model detects missing model and opens the circuit for model_missing.
        check = llm_service.check_model()
        assert check['reachable'] is True and check['ready'] is False and check['error'] == 'model_missing'
        assert llm_service.circuit_state() == {'degraded': True, 'reason': 'model_missing'}

        # 2. Repeated chat fallback turns skip hitting /api/chat with 404 while circuit is open.
        with TestClient(create_app(tmp_path, testing=False), headers=HEADERS) as client:
            for _ in range(3):
                res = client.post('/api/chat', json={'message': 'Phòng đọc sách và quy định sử dụng thư viện có những lưu ý gì?'})
                assert res.status_code == 200 and res.json()['mode'] == 'fallback'
            assert sum(1 for method, _ in hits if method == 'POST') == 0

            # Admin status surfaces circuit degradation cleanly.
            assert client.post('/api/auth/register', json={
                'name': 'Admin', 'email': 'circuit@ut.edu.vn', 'password': 'admin-password-123',
            }).status_code == 201
            with client.app.state.db() as db:
                db.execute("UPDATE users SET role='admin'")
            admin_llm = client.get('/api/admin/status').json()['llm']
            assert admin_llm['degraded'] is True and admin_llm['degraded_reason'] == 'model_missing'

        # 3. Once the model is pulled, check_model closes the circuit immediately and generation succeeds.
        state['has_model'] = True
        assert llm_service.check_model()['ready'] is True
        assert llm_service.circuit_state() == {'degraded': False, 'reason': None}
        out = llm_service.generate_answer('Cách tra cứu OPAC?', [{'id': 1, 'answer': 'Mở OPAC để tra cứu.'}])
        assert out == {'answer': 'Mở OPAC để tra cứu.', 'source_ids': [1]}
    finally:
        llm_service.clear_cache()
        server.shutdown()
        server.server_close()
