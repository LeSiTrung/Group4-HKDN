"""Regression tests for Docker Compose wiring, GPU CUDA cache, and startup LLM warm-up."""
import json
import logging
import time
from pathlib import Path

import httpx
from app.config import Settings
from app.main import create_app
from app.services import llm_service
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_warmup_timeout_defaults_to_180_and_respects_env_and_llm_timeout(monkeypatch):
    monkeypatch.delenv('LLM_WARMUP_TIMEOUT', raising=False)
    monkeypatch.setenv('LLM_TIMEOUT', '60')
    assert llm_service._warmup_timeout_seconds() == 180.0

    monkeypatch.setenv('LLM_WARMUP_TIMEOUT', '240')
    assert llm_service._warmup_timeout_seconds() == 240.0

    # Clamped within [30, 600] and never lower than LLM_TIMEOUT
    monkeypatch.setenv('LLM_WARMUP_TIMEOUT', '10')
    assert llm_service._warmup_timeout_seconds() == 60.0

    monkeypatch.setenv('LLM_TIMEOUT', '200')
    monkeypatch.setenv('LLM_WARMUP_TIMEOUT', '120')
    assert llm_service._warmup_timeout_seconds() == 200.0

    monkeypatch.setenv('LLM_WARMUP_TIMEOUT', '9999')
    assert llm_service._warmup_timeout_seconds() == 600.0


def test_warm_model_includes_rag_system_prompt_and_uses_warmup_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
    monkeypatch.setenv('OLLAMA_URL', 'http://127.0.0.1:11434')
    monkeypatch.setenv('LLM_WARMUP_TIMEOUT', '210')
    seen = []

    def handler(request):
        seen.append((json.loads(request.content.decode('utf-8')), request.extensions.get('timeout')))
        return httpx.Response(200, json={'message': {'content': '{'}, 'load_duration': 10_000_000})

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    res = llm_service.warm_model(Settings(tmp_path))
    assert res['warmed'] is True
    assert len(seen) == 1
    payload, timeout_ext = seen[0]
    assert payload['messages'][0]['role'] == 'system'
    assert payload['messages'][0]['content'] == llm_service._ANSWER_SYSTEM_PROMPT
    assert payload['messages'][1] == {'role': 'user', 'content': 'ok'}
    assert payload['options']['num_predict'] == 1
    assert timeout_ext['read'] == 210.0


def test_lifespan_llm_warmup_updates_health_and_logs_warning_on_failure(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_MODEL', 'qwen3:1.7b')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_WARMUP', 'true')

    # Success case
    monkeypatch.setattr(
        'app.main.warm_model',
        lambda settings=None: {'warmed': True, 'model': 'qwen3:1.7b', 'elapsed_ms': 123.4, 'error': None},
    )
    app = create_app(data_dir=tmp_path / 'ok', testing=False)
    with TestClient(app, client=('127.0.0.1', 50000)) as client:  # details are for the host itself
        for _ in range(50):
            warmup = client.get('/health').json()['capabilities']['llm_warmup']
            if warmup['status'] != 'warming':
                break
            time.sleep(0.02)
        assert warmup == {
            'enabled': True,
            'status': 'warmed',
            'model': 'qwen3:1.7b',
            'elapsed_ms': 123.4,
            'error': None,
        }

    # Failure case logs WARNING and surfaces failed status in /health
    monkeypatch.setattr(
        'app.main.warm_model',
        lambda settings=None: {'warmed': False, 'model': 'qwen3:1.7b', 'elapsed_ms': 90000.0, 'error': 'ReadTimeout'},
    )
    caplog.clear()
    app_fail = create_app(data_dir=tmp_path / 'fail', testing=False)
    with caplog.at_level(logging.WARNING, logger='app.main'), TestClient(app_fail, client=('127.0.0.1', 50000)) as client:
        for _ in range(50):
            warmup = client.get('/health').json()['capabilities']['llm_warmup']
            if warmup['status'] != 'warming':
                break
            time.sleep(0.02)
        assert warmup == {
            'enabled': True,
            'status': 'failed',
            'model': 'qwen3:1.7b',
            'elapsed_ms': 90000.0,
            'error': 'ReadTimeout',
        }
    assert any(rec.message == 'llm_warmup_finished' and rec.levelno == logging.WARNING for rec in caplog.records)


def test_compose_and_env_example_gpu_warmup_and_qdrant_contracts():
    compose_base = (REPO_ROOT / 'compose.yaml').read_text(encoding='utf-8')
    compose_gpu = (REPO_ROOT / 'compose.gpu.yaml').read_text(encoding='utf-8')
    env_example = (REPO_ROOT / 'backend' / '.env.example').read_text(encoding='utf-8')

    assert 'required: false' in compose_base
    assert 'qdrant:' in compose_base
    assert 'LLM_NUM_GPU: "-1"' in compose_gpu
    assert 'LLM_WARMUP: "true"' in compose_gpu
    assert 'CUDA_CACHE_PATH: /root/.ollama/.nv/ComputeCache' in compose_gpu
    assert 'LLM_WARMUP=false' in env_example
    assert 'LLM_WARMUP_TIMEOUT=180' in env_example
