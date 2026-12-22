from app.services.assistant import _public_reply, _reader_faq


def test_reader_faq_cache_rechecks_publication_edits_and_isolates_results():
    rows = [{
        'question': 'Thẻ thư viện', 'aliases': [], 'category': 'library_rules',
        'status': 'verified', 'published': True, 'answer': 'A', 'source_title': 'Rules',
        'source_url': 'https://example.org', 'checked_at': '2026-12-01',
    }]

    def ask():
        return _reader_faq('the thu vien', lambda: rows)

    _public_reply.cache_clear()
    ask()['sources'].clear()
    assert ask()['sources'] and _public_reply.cache_info().hits == 1
    rows[0]['answer'] = 'New'
    assert ask()['answer'] == 'New'
    rows[0]['status'] = 'needs_confirmation'
    assert ask()['status'] == 'needs_confirmation'
    rows.clear()
    assert ask() is None


def test_catalog_warmup_runs_without_blocking_startup(monkeypatch, tmp_path):
    import threading

    from app.main import create_app
    from app.services import catalog
    from fastapi.testclient import TestClient

    for key in ('UTH_DATABASE_URL', 'UTH_NODE', 'UTH_ORIGIN_SECRET', 'CRAWL_SEEDS'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('CATALOG_WARMUP', 'true')
    started = threading.Event()
    finish = threading.Event()
    original = catalog.search_local

    def warm(db, query):
        started.set()
        finish.wait(5)
        return original(db, query)

    monkeypatch.setattr(catalog, 'search_local', warm)
    app = create_app(tmp_path)
    with TestClient(app):
        try:
            assert started.wait(3)
            assert app.state.catalog_warmup == 'warming'
        finally:
            finish.set()
    assert app.state.catalog_warmup == 'ready'


def test_catalog_warmup_covers_every_suggested_topic():
    import re
    from pathlib import Path

    from app.api.library import CATALOG_TOPICS

    source = (Path(__file__).parents[1] / 'frontend/src/components/Catalog.jsx').read_text(encoding='utf-8')
    topics = re.search(r'const popularTopics = \[(.*?)\n\]', source, re.DOTALL)[1]
    assert set(re.findall(r"label: '([^']+)'", topics)) <= set(CATALOG_TOPICS)
