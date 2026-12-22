"""Unit tests for PostgreSQL 16 performance optimizations (runnable without live PG)."""

import importlib.util
from pathlib import Path

from app.database.postgres import (
    EXPECTED_REVISION,
    _is_direct_session,
    _prepare_threshold,
)
from app.services.catalog import _postgres_candidates


def test_direct_session_detection_and_prepared_statements(monkeypatch):
    monkeypatch.delenv("UTH_POSTGRES_TRANSACTION_POOLER", raising=False)
    monkeypatch.delenv("UTH_POSTGRES_PREPARE", raising=False)
    monkeypatch.delenv("UTH_POSTGRES_PREPARE_THRESHOLD", raising=False)

    # Local or self-hosted direct PostgreSQL enables direct session & prepared statements.
    assert _is_direct_session("postgresql://uth_app:secret@postgres:5432/uth_library") is True
    assert _is_direct_session("postgresql://postgres:test@127.0.0.1:5432/postgres") is True
    assert _prepare_threshold(True) == 5

    # Supabase transaction pooler automatically stays on safe SET LOCAL & no prepared statements.
    pooler_dsn = "postgresql://user:pass@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres"
    assert _is_direct_session(pooler_dsn) is False
    assert _prepare_threshold(False) is None

    # Explicit environment overrides take precedence.
    monkeypatch.setenv("UTH_POSTGRES_TRANSACTION_POOLER", "1")
    assert _is_direct_session("postgresql://uth_app:secret@postgres:5432/uth_library") is False
    monkeypatch.setenv("UTH_POSTGRES_TRANSACTION_POOLER", "0")
    assert _is_direct_session(pooler_dsn) is True

    monkeypatch.setenv("UTH_POSTGRES_PREPARE", "0")
    assert _prepare_threshold(True) is None
    monkeypatch.setenv("UTH_POSTGRES_PREPARE", "1")
    monkeypatch.setenv("UTH_POSTGRES_PREPARE_THRESHOLD", "12")
    assert _prepare_threshold(False) == 12


def test_postgres_candidates_omits_ts_rank_sort_when_unbounded():
    captured = []

    class _FakeDB:
        postgres = True

        def execute(self, sql, params=()):
            captured.append((sql, list(params)))

            class _Res:
                @staticmethod
                def fetchall():
                    return []

            return _Res()

    # Unbounded exact search skips SQL ts_rank + ORDER BY since Python re-ranks all rows.
    _postgres_candidates(_FakeDB(), {"logistics"}, "all", limit=None, fuzzy=False)
    assert len(captured) == 1
    unbounded_sql = captured[0][0]
    assert "ORDER BY" not in unbounded_sql
    assert "ts_rank" not in unbounded_sql
    assert "LIMIT" not in unbounded_sql

    # Bounded / fuzzy search retains SQL ts_rank + ORDER BY + LIMIT to pick best top-K.
    captured.clear()
    _postgres_candidates(_FakeDB(), {"logistics"}, "all", limit=200, fuzzy=False)
    bounded_sql = captured[0][0]
    assert "ORDER BY" in bounded_sql
    assert "ts_rank" in bounded_sql
    assert "LIMIT ?" in bounded_sql


def test_migration_revision_chain_matches_expected():
    chain = []
    for name in ("0007_pg_perf_tuning", "0008_late_fees", "0009_holds_and_password_reset", "0010_fee_payments"):
        path = Path(__file__).resolve().parents[1] / f"backend/app/database/migrations/versions/{name}.py"
        spec = importlib.util.spec_from_file_location(f"mig_{name}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert callable(mod.upgrade) and callable(mod.downgrade)
        chain.append((mod.down_revision, mod.revision))
    assert chain == [
        ("0006_perf_indexes", "0007_pg_perf_tuning"),
        ("0007_pg_perf_tuning", "0008_late_fees"),
        ("0008_late_fees", "0009_holds_and_password_reset"),
        ("0009_holds_and_password_reset", "0010_fee_payments"),
    ]
    assert chain[-1][1] == EXPECTED_REVISION


def test_admin_books_single_cte_matches_stock_loans_and_revision(tmp_path, monkeypatch):
    import hashlib

    from app.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    app = create_app(tmp_path / "admin-cte", testing=True)
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        with app.state.db() as db:
            db.execute(
                "INSERT INTO users(id, email, name, password_hash, role) "
                "VALUES (900, 'admin-cte@example.test', 'Admin CTE', 'hash', 'admin')"
            )
            token = "cte-admin-session-token"
            db.execute(
                "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, 900, 9999999999)",
                (hashlib.sha256(token.encode()).hexdigest(),),
            )
            book_id = db.execute("SELECT id FROM books WHERE kind='books' ORDER BY id LIMIT 1").fetchone()[0]
            db.execute(
                "INSERT INTO catalog_stock(book_id, total_copies) VALUES (?, 5) "
                "ON CONFLICT(book_id) DO UPDATE SET total_copies=5",
                (book_id,),
            )
            db.execute(
                "INSERT INTO catalog_loans(book_id, user_id, status) VALUES (?, 900, 'checked_out')",
                (book_id,),
            )
        client.cookies.set("library_session", token)
        res = client.get("/api/admin/books", params={"page": 1, "page_size": 50})
        assert res.status_code == 200
        body = res.json()
        found = next(it for it in body["items"] if it["id"] == book_id)
        assert found["stock_total_copies"] == 5
        assert found["active_loans"] >= 1
        assert len(found["revision"]) == 64
        assert "_total_count" not in found
        assert "_stock_total_copies" not in found
        assert "_active_loans" not in found

        # Huge page clamps cleanly and empty search returns total=0.
        clamped = client.get("/api/admin/books", params={"page": 10**30, "page_size": 10})
        assert clamped.status_code == 200
        assert clamped.json()["total"] == body["total"]
        assert clamped.json()["page"] >= 1

        empty = client.get("/api/admin/books", params={"q": "nonexistent_xyz_99999"})
        assert empty.status_code == 200
        assert empty.json() == {"items": [], "total": 0, "page": 1, "page_size": 20}


def test_ollama_keep_alive_normalization_and_extended_cache_ttl(monkeypatch):
    from app.services import llm_service

    assert llm_service._normalize_keep_alive("-1") == -1
    assert llm_service._normalize_keep_alive(-1) == -1
    assert llm_service._normalize_keep_alive("0") == 0
    assert llm_service._normalize_keep_alive("30m") == "30m"
    assert llm_service._normalize_keep_alive("") == "30m"
    assert llm_service._normalize_keep_alive("--1") == "--1"

    monkeypatch.setenv("LLM_KEEP_ALIVE", "-1")
    keep_alive, _ = llm_service._resolve_ollama_options({})
    assert keep_alive == -1

    monkeypatch.setenv("LLM_CACHE_TTL", "7200")
    assert llm_service._cache_ttl_seconds({}) == 7200
    monkeypatch.setenv("LLM_CACHE_TTL", "999999")
    assert llm_service._cache_ttl_seconds({}) == 86400


def test_qdrant_create_collection_supports_in_ram_mode(monkeypatch, tmp_path):
    from app.services.rag_service import VectorIndex

    calls = []

    class _FakeQdrantClient:
        def create_collection(self, collection, **kwargs):
            calls.append((collection, kwargs))

    idx = VectorIndex(tmp_path / "vec")
    idx.client = _FakeQdrantClient()

    monkeypatch.setenv("QDRANT_ON_DISK", "false")
    idx._create_collection("books_chunks_v2_test", 384)
    assert len(calls) == 1
    _, kwargs = calls[0]
    assert kwargs["vectors_config"].on_disk is False
    assert kwargs["hnsw_config"].on_disk is False
    assert kwargs["optimizers_config"].memmap_threshold == 0

    calls.clear()
    monkeypatch.delenv("QDRANT_ON_DISK", raising=False)
    idx._create_collection("books_chunks_v2_default", 384)
    assert len(calls) == 1
    assert "hnsw_config" not in calls[0][1]


def test_postgres_status_omits_absent_laptop_node_in_single_server_mode():
    from app.database.postgres import PostgresStore, QueryMetrics

    store = PostgresStore.__new__(PostgresStore)
    store.node = "instabox"
    store.cluster_id = "cluster-single"
    store._direct_session = True
    store._prepare_threshold = 5
    store.metrics = QueryMetrics()
    store.pool_stats = lambda: {"size": 4, "available": 3, "min": 1, "max": 12, "in_use": 1, "waiting": 0}

    class _FakeDb:
        def execute(self, _sql):
            class _Res:
                def fetchall(self):
                    return [("instabox", 4.2)]
            return _Res()

    status = store.status(db=_FakeDb())
    assert [n["name"] for n in status["nodes"]] == ["instabox"]
    assert status["nodes"][0]["online"] is True


def test_woff2_mime_type_registered_on_app_creation(tmp_path):
    import mimetypes

    from app.main import create_app

    create_app(tmp_path / "data", testing=True)
    mime, _ = mimetypes.guess_type("be-vietnam-pro.woff2")
    assert mime == "font/woff2"

