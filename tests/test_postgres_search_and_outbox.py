"""Phase 4-8 integration tests: PostgreSQL FTS/pg_trgm, Qdrant outbox, telemetry, and rollback."""

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import psycopg
import pytest
from alembic import command
from app.config import Settings
from app.database.connection import Store
from app.database.postgres import EXPECTED_REVISION, PostgresStore
from app.database.shared import Unavailable
from app.main import create_app
from app.services import vector_outbox
from app.services.catalog import _fuse_hybrid_results, search_local, semantic_catalog
from app.services.knowledge import (
    KnowledgeInput,
    insert_knowledge,
    published_rows,
    search_knowledge_postgres,
    seed,
)
from app.services.rag_service import VectorIndex
from app.services.retrieval import RetrievalMetrics, retrieve_knowledge
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from scripts.export_postgres_snapshot import export_snapshot
from scripts.migrate_to_postgres import migrate, migration_transaction
from scripts.verify_postgres_migration import verify_postgres


class _StubModel:
    """Deterministic lightweight embedding model for offline outbox/Qdrant tests."""

    def __init__(self, dim=16):
        self.dim = dim

    def _vec(self, text):
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        arr = np.array([digest[i] / 255.0 for i in range(self.dim)], dtype=np.float32)
        norm = float(np.linalg.norm(arr)) or 1.0
        return arr / norm

    def embed(self, texts):
        for text in texts:
            yield self._vec(text)

    def query_embed(self, text):
        yield self._vec(text)


@pytest.fixture
def pg_dsn():
    master = os.getenv("UTH_TEST_PG")
    if not master:
        pytest.skip("Requires disposable PostgreSQL via UTH_TEST_PG")
    name = "pg_search_" + uuid4().hex
    with psycopg.connect(master, autocommit=True) as admin:
        admin.execute("CREATE DATABASE " + name)
        try:
            yield make_conninfo(master, dbname=name)
        finally:
            admin.execute("DROP DATABASE " + name + " WITH (FORCE)")


@pytest.fixture
def sample_sqlite(tmp_path):
    store = Store(tmp_path / "source.sqlite3")
    seed(store.connect, Path(__file__).resolve().parents[1] / "data/faq/library.json")
    with store.connect() as db:
        db.executescript("""
            INSERT INTO users(id,email,name,password_hash,role) VALUES(1,'reader@example.org','Bạn đọc','hash','reader');
            INSERT INTO sessions(token_hash,user_id,expires_at) VALUES('secret-session',1,9999999999);
            INSERT INTO channel_tokens(channel,access_token,refresh_token,expires_at,updated_at)
            VALUES('zalo','secret-token','secret-refresh',9999999999,1);
            INSERT INTO study_mail(user_id,enabled,challenge,issued,attempts) VALUES(1,1,'123456',100,2);
            INSERT INTO books(id,title,author,year,kind,subjects,description,source_url,checked_at,published) VALUES
                (1,'Kỹ thuật ô tô hiện đại','Nguyễn Văn A','2024','books','Cơ khí; Ô tô','Giáo trình kỹ thuật ô tô. ISBN: 978-604-77-1234-5','https://example.org/b1','2026-12-01',1),
                (2,'Lập trình Python cơ bản','Trần Thị B','2023','books','Công nghệ thông tin; Python','Học Python từ đầu.','https://example.org/b2','2026-12-01',1),
                (3,'Quản trị Logistics và chuỗi cung ứng','Lê Văn C','2022','digital','Logistics; Vận tải biển','Tài liệu về vận tải biển và logistics. ISBN 9786047799999','https://example.org/b3','2026-12-01',1),
                (4,'Lập trình C++ nâng cao','Phạm D','2024','books','Lập trình; C++','Học lập trình C++ cho sinh viên CNTT.','https://example.org/b4','2026-12-01',1),
                (5,'Lập trình C# với Windows Forms','Phạm E','2024','books','Lập trình; C#','Phát triển ứng dụng C# và Windows Forms.','https://example.org/b5','2026-12-01',1),
                (6,'Nhập môn ngôn ngữ lập trình C','Phạm F','2021','books','Lập trình; C','Cơ bản về ngôn ngữ lập trình C.','https://example.org/b6','2026-12-01',1),
                (7,'Hướng dẫn data_science thực hành','Hoàng G','2025','digital','Khoa học dữ liệu','Phân tích dữ liệu ứng dụng.','https://example.org/b7','2026-12-01',1),
                (8,'Bản nháp bí mật Python','Ẩn danh','2025','books','Nội bộ','Không công khai.','https://example.org/b8','2026-12-01',0);
            INSERT INTO book_marc(book_id,source_url,checked_at,snapshot_sha256,subjects,summary,audience) VALUES
                (1,'https://example.org/b1','2026-12-01','abc','Động cơ đốt trong','Tóm tắt hệ thống truyền lực ô tô.','Đại học');
            INSERT INTO catalog_stock(book_id,total_copies) VALUES(1,2);
            INSERT INTO catalog_loans(book_id,user_id,status) VALUES(1,1,'checked_out');
        """)
    return store


def test_migration_upgrade_downgrade_and_search_triggers(pg_dsn, sample_sqlite):
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    with migration_transaction(pg_dsn, create=False, dry_run=False) as (config, pg):
        assert pg.execute("SELECT version_num FROM alembic_version").fetchone() == (EXPECTED_REVISION,)
        command.downgrade(config, "0002_runtime")
        assert pg.execute("SELECT version_num FROM alembic_version").fetchone() == ("0002_runtime",)
        command.upgrade(config, "0004_outbox")
        pg.execute("UPDATE books SET subjects='ISBN-10: 0-306-40615-2' WHERE id=2")
        command.upgrade(config, "head")
        assert pg.execute("SELECT isbns FROM book_search WHERE book_id=2").fetchone()[0] == ['0306406152']
        assert pg.execute("SELECT version_num FROM alembic_version").fetchone() == (EXPECTED_REVISION,)

    store = PostgresStore(pg_dsn)
    try:
        with store.connect() as db:
            assert db.execute("SELECT count(*) FROM book_search").fetchone()[0] == 8
            # Update book & verify trigger updates book_search immediately
            db.execute("UPDATE books SET title='Kỹ thuật xe điện mới' WHERE id=1")
            assert "xe dien" in db.execute("SELECT title_text FROM book_search WHERE book_id=1").fetchone()[0]
            # Update book_marc & verify trigger updates search_text
            db.execute("UPDATE book_marc SET summary='Hệ thống pin lithium cao áp' WHERE book_id=1")
            assert "lithium" in db.execute("SELECT search_text FROM book_search WHERE book_id=1").fetchone()[0]
            # Delete book cascades to book_search
            db.execute("DELETE FROM books WHERE id=7")
            assert db.execute("SELECT 1 FROM book_search WHERE book_id=7").fetchone() is None
    finally:
        store.close()


def test_postgres_vietnamese_search_matrix_and_gin_plans(pg_dsn, sample_sqlite):
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    store = PostgresStore(pg_dsn)
    try:
        def ids(query, **kwargs):
            return [row["id"] for row in search_local(store.connect, query, **kwargs)]

        assert 1 in ids("ky thuat o to")
        assert 2 in ids("lap trinh python")
        assert 8 not in ids("python")  # unpublished excluded
        assert 3 in ids("logistic")
        assert 2 in ids("pythom")
        # A wrong letter in the middle leaves few trigrams in common; the word list of the catalogue still finds the word.
        with store.connect() as db:
            db.execute("UPDATE books SET title='Olympic cơ học máy' WHERE id=6")
        assert ids("olimpic") == [6] and ids("olimpic", kind="books") == [6]
        assert ids("ky thuta o to") == ids("ky thuat o to")
        assert 1 in ids("nguyen van a")
        assert ids("nguyen van a", field="author") == [1]
        assert ids("lap trinh c++") == [4]
        assert ids("lap trinh c#") == [5]
        # Cross-format ISBN matching (hyphenated <-> compact)
        assert ids("978-604-77-1234-5") == [1]
        assert ids("9786047712345") == [1]
        assert ids("9786047799999") == [3]
        assert ids("978-604-77-9999-9") == [3]
        # MARC summary/subject match
        assert 1 in ids("dong co dot trong")
        assert 1 in ids("truyen luc o to")
        # Underscore term
        assert 7 in ids("data_science")

        # Verify GIN indexes are eligible (catalog_similar inlines for pg_trgm).
        # With only 8 rows the planner prefers an empty partial index, so seed
        # synthetic rows inside a rolled-back block and ANALYZE.
        with store.connect() as db:
            db.execute("SET LOCAL enable_seqscan = off")
            fts_plan = "\n".join(
                r[0]
                for r in db.execute(
                    "EXPLAIN SELECT book_id FROM book_search WHERE published AND search_vector @@ to_tsquery('simple', 'python')"
                ).fetchall()
            )
            assert "book_search_fts" in fts_plan
            isbn_plan = "\n".join(
                r[0]
                for r in db.execute(
                    "EXPLAIN SELECT book_id FROM book_search WHERE published AND cardinality(isbns) > 0 AND isbns && ARRAY['9786047712345']::text[]"
                ).fetchall()
            )
            assert "book_search_isbns" in isbn_plan
        with psycopg.connect(pg_dsn, autocommit=True) as pg:
            pg.execute("SET search_path TO uth_library, pg_temp")
            pg.execute(
                """
                INSERT INTO books(title, author, year, kind, subjects, description, source_url, checked_at, published)
                SELECT 'Filler Catalog Volume ' || g, 'Author ' || g, '2020', 'books', 'General',
                       'Unrelated sample record number ' || g, 'https://example.org/fill/' || g, '2026-12-01', TRUE
                FROM generate_series(1, 600) g
                """
            )
            pg.execute("ANALYZE uth_library.book_search")
        with store.connect() as db:
            db.execute("SET LOCAL enable_seqscan = off")
            trgm_plan = "\n".join(
                r[0]
                for r in db.execute(
                    "EXPLAIN SELECT book_id FROM book_search WHERE published AND catalog_similar(search_text, 'pythom')"
                ).fetchall()
            )
            assert "book_search_text_trgm" in trgm_plan

        # Knowledge FTS + cross-node revision cache invalidation
        store_b = PostgresStore(pg_dsn)
        try:
            initial = published_rows(store_b.connect)
            with store.connect() as db:
                insert_knowledge(
                    db,
                    KnowledgeInput(
                        title="Quy định thẻ RFID mới",
                        question="Cách làm lại thẻ RFID thư viện bị mất?",
                        aliases=["mất thẻ rfid"],
                        keywords=["thẻ rfid", "làm lại thẻ"],
                        answer="Liên hệ quầy thủ thư cơ sở 1 để cấp lại thẻ RFID.",
                        category="general",
                        source_url="https://lic.ut.edu.vn/rfid",
                        source_title="Thư viện UTH",
                        checked_at="2026-12-01",
                        status="reviewed_public",
                        published=True,
                    ),
                )
                found_k = search_knowledge_postgres(db, "lam lai the rfid")
                assert any("RFID" in row["question"] for row, _ in found_k)
            updated = published_rows(store_b.connect)
            assert len(updated) == len(initial) + 1
        finally:
            store_b.close()
    finally:
        store.close()


def test_blank_node_uses_standalone_postgres_heartbeat(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    monkeypatch.setenv("UTH_NODE", "")
    monkeypatch.setenv("UTH_POSTGRES_URL", pg_dsn)
    monkeypatch.setenv("UTH_DATABASE_URL", "")
    monkeypatch.setenv("UTH_DEFENSE_DEMO", "0")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    monkeypatch.setenv("CRAWL_INTERVAL_HOURS", "0")
    monkeypatch.setenv("ENABLE_OUTBOX_WORKER", "false")
    app = create_app(tmp_path / "standalone")
    with TestClient(app):
        app.state.store.heartbeat()
        with app.state.db() as db:
            assert db.execute("SELECT count(*) FROM runtime_nodes").fetchone()[0] == 0


def test_cluster_header_telemetry_and_unavailable_health(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    app = create_app(tmp_path / "app", testing=True, postgres_url=pg_dsn, node="laptop")
    headers = {"X-Requested-With": "LibraryAssistant"}
    with TestClient(app, headers=headers) as client:
        ready = client.get("/ready").json()
        assert ready["status"] == "ready"
        cluster = ready["cluster"]
        assert client.get("/ready", headers={"X-UTH-Cluster": cluster}).status_code == 200
        assert client.get("/ready", headers={"X-UTH-Cluster": "wrong-cluster"}).status_code == 503
        assert client.get("/api/catalog", params={"q": "python"}, headers={"X-UTH-Cluster": cluster}).status_code == 200

        health = client.get("/health").json()
        assert health["database"] is True
        assert health["database_engine"] == "postgresql"

        app.state.store.heartbeat()
        reg = client.post(
            "/api/auth/register",
            json={"email": "admin@example.org", "name": "Admin", "password": "test-password-123"},
        )
        assert reg.status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='admin@example.org'")

        # Trigger one chat turn to populate citation_rate_pct & retrieval metrics
        chat = client.post("/api/chat", json={"message": "Thư viện mở cửa lúc mấy giờ?"})
        assert chat.status_code == 200

        st = client.get("/api/admin/status")
        assert st.status_code == 200, st.text
        payload = st.json()
        assert payload["database"]["engine"] == "postgresql"
        assert payload["database"]["schema_version"] == EXPECTED_REVISION
        assert payload["database"]["pool"]["max"] >= 2
        assert payload["database"]["latency"]["queries_total"] >= 1
        assert payload["database"]["outbox"]["total"] >= 0
        assert payload["database"]["indexed_books"] == 7
        assert any(n["name"] == "laptop" and n["online"] for n in payload["database"]["nodes"])
        assert payload["overview"]["chatbot"]["citation_rate_pct"] is not None
        assert payload["retrieval"]["knowledge"]["total"] >= 0

        rt = client.get("/api/admin/runtime")
        assert rt.status_code == 200
        assert rt.json()["database"]["engine"] == "postgresql"
        assert "retrieval" in rt.json()

        # RequestGate session verification must use boolean active=TRUE on PostgreSQL
        import anyio
        from app.security import RequestGate
        from starlette.datastructures import Headers

        cookie_token = client.cookies.get("library_session")
        assert cookie_token
        token_hash = hashlib.sha256(cookie_token.encode("utf-8")).hexdigest()
        gate = RequestGate(app, app.state.settings)
        verified_uid = gate._verify_session_db(app.state.db, token_hash)
        assert isinstance(verified_uid, int) and verified_uid > 0
        bucket = anyio.run(
            gate._verified_session_bucket,
            {"app": app},
            Headers({"cookie": f"library_session={cookie_token}"}),
            0.0,
        )
        assert bucket == f"u:{verified_uid}"

        # Read-only admin and reader endpoints must not block on FOR NO KEY UPDATE locks on users
        with app.state.store.connect() as locker:
            locker.execute("SELECT id FROM users WHERE email='admin@example.org' FOR NO KEY UPDATE").fetchone()
            assert client.get("/api/admin/status").status_code == 200
            assert client.get("/api/admin/runtime").status_code == 200
            assert client.get("/api/conversations").status_code == 200
            assert client.get("/api/shelf").status_code == 200
            assert client.get("/api/export").status_code == 200

        # Admin catalog search via book_search.admin_text trigram path
        admin_books = client.get("/api/admin/books", params={"q": "ban nhap bi mat"})
        assert admin_books.status_code == 200
        assert admin_books.json()["total"] == 1

        # Admin outbox endpoints guard against ENABLE_VECTORS=false
        assert client.post("/api/admin/outbox/retry").status_code == 200
        assert client.post("/api/admin/outbox/process").status_code == 409
        assert client.post("/api/admin/outbox/reconcile").status_code == 409

        # With vectors enabled, outbox.process succeeds and is visible under category=system audit filter
        monkeypatch.setenv("ENABLE_VECTORS", "true")
        app.state.vectors.model = _StubModel()
        proc = client.post("/api/admin/outbox/process")
        assert proc.status_code == 200, proc.text
        audit_sys = client.get("/api/admin/audit", params={"category": "system"})
        assert audit_sys.status_code == 200
        assert any(row["action"] == "outbox.process" for row in audit_sys.json()["items"])
        monkeypatch.setenv("ENABLE_VECTORS", "false")

        # Simulate PostgreSQL outage -> structured 503 JSON on /health and /ready
        def broken(*args, **kwargs):
            raise Unavailable("down")

        monkeypatch.setattr(app.state.store, "_transaction", broken)
        h_down = client.get("/health")
        assert h_down.status_code == 503
        assert h_down.json()["database"] is False
        r_down = client.get("/ready")
        assert r_down.status_code == 503
        assert r_down.json()["checks"]["database"] is False


def test_transactional_outbox_coalescing_skip_locked_revision_retry_and_reconcile(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_VECTORS", "true")
    monkeypatch.setenv("COMPACT_BOOK_CHUNKS", "true")
    qdrant_url = os.getenv("UTH_TEST_QDRANT", "").strip()
    if qdrant_url:
        monkeypatch.setenv("QDRANT_URL", qdrant_url)
    else:
        monkeypatch.delenv("QDRANT_URL", raising=False)

    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    store = PostgresStore(pg_dsn)
    settings = Settings.load(tmp_path / "vec", testing=True)
    vectors = VectorIndex(settings)
    vectors.store = store
    vectors.model = _StubModel()
    try:
        # Rollback must NOT leave an outbox row
        with pytest.raises(RuntimeError), store.connect() as db:
            db.execute(
                "INSERT INTO books(title,source_url,checked_at,published) VALUES('Rollback','https://example.org/rb','2026-12-01',TRUE)"
            )
            raise RuntimeError("abort")
        with store.connect() as db:
            assert vector_outbox.outbox_stats(db)["total"] == 0

        # Multiple edits to same book coalesce into 1 pending row with latest revision
        with store.connect() as db:
            db.execute("UPDATE books SET title='Python v1' WHERE id=2")
            db.execute("UPDATE books SET title='Python v2' WHERE id=2")
            db.execute("UPDATE books SET published=FALSE WHERE id=3")
            stats = vector_outbox.outbox_stats(db)
            assert stats["pending"] == 2

        # SKIP LOCKED across two workers claims disjoint events
        b1 = vector_outbox.claim_batch(store, "worker-a", limit=1)
        b2 = vector_outbox.claim_batch(store, "worker-b", limit=1)
        assert len(b1) == 1 and len(b2) == 1
        assert b1[0]["id"] != b2[0]["id"]

        # Stale revision protection: update while worker-a holds older revision
        book2_event = next(e for e in (*b1, *b2) if e["source_id"] == 2)
        worker_for_2 = "worker-a" if book2_event in b1 else "worker-b"
        with store.connect() as db:
            db.execute("UPDATE books SET title='Python v3' WHERE id=2")
        assert vector_outbox.mark_done(store, book2_event["id"], book2_event["source_revision"], worker_for_2) is False

        # Release the other event's lease so process_once drains cleanly
        with store.connect() as db:
            db.execute("UPDATE vector_outbox SET lease_until = now() - interval '1 second' WHERE status='processing'")

        res = vector_outbox.process_once(store, vectors, "worker-main", limit=10)
        assert res["succeeded"] == 2
        assert res["failed"] == 0

        # Verify standardized payload on Qdrant
        col = vectors._collection("books")
        pts, _ = vectors.client.scroll(col, limit=50, with_payload=True, with_vectors=False)
        assert any(p.payload["source_id"] == 2 for p in pts)
        assert all(p.payload["source_id"] != 3 for p in pts)
        sample_payload = next(p.payload for p in pts if p.payload["source_id"] == 2)
        for key in ("source_type", "chunk_no", "content_hash", "source_url", "kind", "published", "source_revision"):
            assert key in sample_payload
        assert sample_payload["source_type"] == "book"
        assert sample_payload["source_revision"] > 0

        # Failure + retry_failed + poison-pill lease expiry + outbox stats cache
        with store.connect() as db:
            db.execute("UPDATE books SET title='Python fail' WHERE id=2")
            db.execute("UPDATE vector_outbox SET max_attempts=1 WHERE source_id=2")
        monkeypatch.setattr(vectors, "upsert_source", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("qdrant down")))
        fail_res = vector_outbox.process_once(store, vectors, "worker-main", limit=10)
        assert fail_res["failed"] == 1
        with store.connect() as db:
            assert vector_outbox.outbox_stats(db)["failed"] == 1
            assert vector_outbox.retry_failed(db) == 1
            assert vector_outbox.outbox_stats(db)["pending"] == 1
        # Poison-pill lease expiry: processing row with attempts >= max_attempts must transition to failed
        with store.connect() as db:
            db.execute(
                "UPDATE vector_outbox SET status='processing', attempts=max_attempts, "
                "lease_until=now() - interval '5 seconds', last_error='' WHERE namespace='books' AND source_id=2"
            )
        assert vector_outbox.claim_batch(store, "worker-main", limit=10) == []
        with store.connect() as db:
            poison = db.execute(
                "SELECT status, last_error FROM vector_outbox WHERE namespace='books' AND source_id=2"
            ).fetchone()
            assert poison[:] == ("failed", "LeaseExpired")
            assert vector_outbox.retry_failed(db) == 1
        # Cached outbox stats avoids repeat PG queries and invalidates cleanly
        vector_outbox.invalidate_outbox_cache(store)
        q_before = store.metrics.snapshot()["queries_total"]
        s1 = vector_outbox.cached_outbox_stats(store, ttl=30.0)
        s2 = vector_outbox.cached_outbox_stats(store, ttl=30.0)
        assert s1 == s2 and store.metrics.snapshot()["queries_total"] == q_before + 1
        vector_outbox.invalidate_outbox_cache(store)
        monkeypatch.undo()
        if qdrant_url:
            monkeypatch.setenv("QDRANT_URL", qdrant_url)
        monkeypatch.setenv("ENABLE_VECTORS", "true")
        monkeypatch.setenv("COMPACT_BOOK_CHUNKS", "true")

        # Reconcile: insert orphan vector and check missing published books get enqueued
        with store.connect() as db:
            db.execute("DELETE FROM vector_outbox")
        rec = vector_outbox.reconcile(store, vectors, namespace="books")
        assert rec["books"]["expected"] == 6  # 7 published - book 3 unpublished
        assert rec["books"]["indexed"] == 1   # only book 2
        assert rec["books"]["missing_enqueued"] == 5

        # Full rebuild with metadata + persisted PostgreSQL vector_sync_state + remote alias/indexes
        count = vector_outbox.rebuild_with_metadata(store, vectors, "books")
        assert count == 6
        with store.connect() as db:
            sync_row = db.execute("SELECT collection, alias, item_count FROM vector_sync_state WHERE namespace='books'").fetchone()
            assert sync_row is not None and sync_row["item_count"] == 6 and sync_row["alias"] == "books_v2"

        # Re-enqueuing an older done row must reset created_at so oldest_pending_seconds stays accurate
        with store.connect() as db:
            db.execute("DELETE FROM vector_outbox")
            db.execute("UPDATE books SET title='Python age baseline' WHERE id=2")
        assert vector_outbox.process_once(store, vectors, "worker-main", limit=10)["succeeded"] == 1
        with store.connect() as db:
            db.execute("UPDATE vector_outbox SET created_at = now() - interval '2 days' WHERE namespace='books' AND source_id=2")
            db.execute("UPDATE books SET title='Python age refreshed' WHERE id=2")
            lag = vector_outbox.outbox_stats(db)["oldest_pending_seconds"]
            assert lag < 30.0

        # Incremental outbox drain keeps books ready and synced without triggering a full rebuild/re-embed
        assert vector_outbox.process_once(store, vectors, "worker-main", limit=10)["succeeded"] == 1
        assert vectors.namespaces["books"]["ready"] is True
        assert vectors.prepare_books(lambda: semantic_catalog(store.connect)[1]) == "ready"
        # semantic_catalog carries matching book metadata so even a full scroll skips re-embedding
        vectors.fingerprints.pop(col, None)
        with store.connect() as db:
            db.execute("DELETE FROM vector_sync_state WHERE namespace='books'")
        orig_embed = vectors.model.embed
        vectors.model.embed = lambda *a, **k: (_ for _ in ()).throw(AssertionError("unexpected re-embed"))
        try:
            assert vectors.rebuild(semantic_catalog(store.connect)[1], namespace="books") == 6
        finally:
            vectors.model.embed = orig_embed

        # Scoped knowledge invalidation must preserve books readiness and vector_sync_state
        vectors.invalidate("knowledge")
        assert vectors.namespaces["books"]["ready"] is True
        with store.connect() as db:
            assert db.execute("SELECT 1 FROM vector_sync_state WHERE namespace='books'").fetchone() is not None

        if qdrant_url:
            aliases = {a.alias_name: a.collection_name for a in vectors.client.get_aliases().aliases}
            assert aliases.get("books_v2") == col
            info = vectors.client.get_collection(col)
            assert {"source_id", "source_type", "category", "kind", "published"} <= set(info.payload_schema.keys())
    finally:
        if qdrant_url and vectors.client is not None:
            from contextlib import suppress
            for ns in ("books", "knowledge"):
                with suppress(Exception):
                    vectors.client.delete_collection(vectors._collection(ns))
        vectors.close()
        store.close()


def test_weighted_rrf_feature_flag_and_retrieval_metrics(monkeypatch):
    a = {"id": 1, "title": "Book A"}
    b = {"id": 2, "title": "Book B"}
    monkeypatch.setenv("RRF_WEIGHT_LEXICAL", "1.0")
    monkeypatch.setenv("RRF_WEIGHT_SEMANTIC", "0.5")
    fused = _fuse_hybrid_results("query", [a], [], [b])
    assert [x["id"] for x in fused] == [1, 2]
    monkeypatch.setenv("RRF_WEIGHT_FUZZY", "0.2")
    monkeypatch.setenv("RRF_WEIGHT_SEMANTIC", "1.0")
    fused_fuzzy = _fuse_hybrid_results("query", [a], [], [b], fuzzy_lexical=True)
    assert [x["id"] for x in fused_fuzzy] == [2, 1]

    called = {"count": 0}

    def fake_search(*args, **kwargs):
        called["count"] += 1
        return []

    rows = [{
        "id": 1, "title": "T", "question": "Giờ mở cửa?", "aliases": [], "keywords": ["mở cửa"],
        "answer": "7h30 đến 17h.", "category": "hours", "source_url": "https://example.org",
        "source_title": "UTH", "checked_at": "2026-12-01", "status": "verified", "published": True,
    }]
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "false")
    res = retrieve_knowledge("câu hỏi ngữ nghĩa khác hoàn toàn", rows, SimpleNamespace(search_chunks=fake_search))
    assert called["count"] == 0
    assert res["method"] == "none"

    metrics = RetrievalMetrics()
    metrics.record_knowledge("hybrid")
    metrics.record_knowledge("keyword", degraded=True)
    metrics.record_catalog("lexical")
    snap = metrics.snapshot()
    assert snap["hybrid_enabled"] is False
    assert snap["knowledge"]["hybrid_rate_pct"] == 50.0
    assert snap["knowledge"]["degraded_rate_pct"] == 50.0
    assert snap["catalog"]["total"] == 1


def test_verify_and_export_roundtrip(pg_dsn, sample_sqlite, tmp_path):
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    report = verify_postgres(pg_dsn, sqlite_path=sample_sqlite.path)
    assert report["ok"] is True, report["errors"]
    assert report["search_drift"] == {"books": 0, "knowledge": 0}
    assert report["overbooked_books"] == []
    assert report["sequence_issues"] == []

    exported = tmp_path / "rollback.sqlite3"
    summary = export_snapshot(pg_dsn, exported)
    assert summary["counts"]["books"] == 8
    assert summary["counts"]["sessions"] == 0
    assert summary["counts"]["channel_tokens"] == 0
    with pytest.raises(FileExistsError):
        export_snapshot(pg_dsn, exported)

    restored = Store(exported)
    with restored.connect() as db:
        assert db.execute("SELECT count(*) FROM books_fts").fetchone()[0] == 8
        assert db.execute("SELECT count(*) FROM books_fts WHERE books_fts MATCH 'Python'").fetchone()[0] >= 1
        assert db.execute("SELECT challenge, issued, attempts FROM study_mail WHERE user_id=1").fetchone()[:] == (None, 0, 0)
        assert db.execute("SELECT seq FROM sqlite_sequence WHERE name='books'").fetchone()[0] >= 8


@pytest.mark.parametrize('endpoint', ['/api/chat', '/api/chat/stream'])
def test_postgres_chat_reads_one_context_during_a_normal_concurrent_turn(
    pg_dsn, sample_sqlite, tmp_path, monkeypatch, endpoint,
):
    from app.api import chat as chat_api
    from app.database.postgres import PostgresSession

    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    app = create_app(tmp_path / 'chat-context', testing=True, postgres_url=pg_dsn)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': 'chat-context@example.test', 'password': 'synthetic-fixture-pass',
        }).status_code == 201
        with app.state.db() as db:
            uid = db.execute('SELECT id FROM users WHERE email=?', ('chat-context@example.test',)).fetchone()[0]
            cid = db.execute('INSERT INTO conversations(user_id,title) VALUES (?,?) RETURNING id',
                             (uid, 'Fixture history')).fetchone()[0]
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, 'Earlier turn'))
            db.execute('INSERT INTO conversation_summaries(conversation_id,summary) VALUES (?,?)',
                       (cid, json.dumps({'active': 'hours', 'campus': '1'})))

        interleaved = False
        original_execute = PostgresSession.execute

        def execute_and_commit_other_turn(db, query, params=()):
            cursor = original_execute(db, query, params)
            nonlocal interleaved
            # Commit the second tab's normal message+summary transaction right after
            # PostgreSQL has taken the read statement's snapshot. No sleeps or cross-user data.
            if not interleaved and 'from conversation_summaries' in ' '.join(query.lower().split()):
                assert cursor.rowcount > 0  # synchronize the pipelined SELECT before committing
                interleaved = True
                with app.state.db() as writer:
                    writer.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)",
                                   (cid, 'Other tab question'))
                    writer.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'assistant',?)",
                                   (cid, 'Other tab answer'))
                    writer.execute('UPDATE conversation_summaries SET summary=? WHERE conversation_id=?',
                                   (json.dumps({'active': 'hours', 'campus': '2'}), cid))
            return cursor

        seen = []

        def capture(_request, payload, history, _user):
            seen.append((payload._summary.campus, [message['content'] for message in history]))
            return {'answer': 'Fixture reply', 'status': 'answered', 'mode': 'faq', 'sources': [], 'suggestions': []}

        monkeypatch.setattr(PostgresSession, 'execute', execute_and_commit_other_turn)
        monkeypatch.setattr(chat_api, '_run_answer', capture)
        request = {'message': 'Fixture follow-up', 'conversation_id': cid}
        result = client.post(endpoint, json=request)
        assert interleaved
        assert seen == [('1', ['Earlier turn'])]
        if endpoint.endswith('/stream'):
            assert result.status_code == 200
            assert 'event: done' not in result.text
            failed = next(frame for frame in result.text.split('\n\n') if frame.startswith('event: error'))
            assert json.loads(failed.split('data: ', 1)[1])['code'] == 'chat_history_changed'
        else:
            assert result.status_code == 409
            assert result.json()['detail']['code'] == 'chat_history_changed'

        retry = client.post(endpoint, json=request)
        assert retry.status_code == 200
        if endpoint.endswith('/stream'):
            assert 'event: done' in retry.text
        assert seen[-1] == ('2', ['Earlier turn', 'Other tab question', 'Other tab answer'])
        history = client.get(f'/api/conversations/{cid}').json()['messages']
        assert [turn['content'] for turn in history] == [
            'Earlier turn', 'Other tab question', 'Other tab answer', 'Fixture follow-up', 'Fixture reply',
        ]


def test_postgres_api_review_chat_and_study_snapshot(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    from datetime import timedelta

    from app.main import create_app
    from app.services.knowledge import today
    from fastapi.testclient import TestClient

    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    app = create_app(tmp_path / "api", testing=True, postgres_url=pg_dsn)
    terms = [f"fixture topic {i}" for i in range(10)]
    day = today().isoformat()
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        result = client.post("/api/auth/register", json={
            "name": "Fixture Admin", "email": "staff@example.test", "password": "Test-account-3819",
        })
        assert result.status_code == 201
        for topic in terms:
            assert client.put("/api/topics", json={"topic": topic, "follow": True}).is_success
        with app.state.db() as db:
            uid = db.execute("SELECT id FROM users WHERE email=?", ("staff@example.test",)).fetchone()[0]
            db.execute("UPDATE users SET role='admin' WHERE id=?", (uid,))
            for index, topic in enumerate(terms):
                for j in range(5):
                    url = f"https://example.test/{index}/{j}"
                    db.execute("INSERT INTO books(title,source_url,checked_at,published) VALUES(?,?,?,?)",
                               (f"{topic} book {j}", url, day, j < 4))
                    db.execute("""INSERT INTO knowledge(title,question,answer,category,source_url,source_title,
                           checked_at,status,published,valid_until) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                               (f"{topic} guide {j}", "q", "a", "library", url, "Fixture guide", day, "verified",
                                True, (today() - timedelta(days=1)).isoformat() if j == 4 else None))
            cid = db.execute("INSERT INTO conversations(user_id,title) VALUES (?,?) RETURNING id",
                             (uid, "Fixture feedback")).fetchone()[0]
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)",
                       (cid, "Fixture question"))
            mid = db.execute("""INSERT INTO messages(conversation_id,role,content,status,mode,sources)
                        VALUES (?,'assistant',?,'not_found','faq','[]') RETURNING id""",
                             (cid, "Fixture response")).fetchone()[0]
            db.execute("INSERT INTO feedback(user_id,message_id,rating) VALUES (?,?,-1)", (uid, mid))
        updates = client.get("/api/study-updates")
        assert updates.status_code == 200
        actual = updates.json()
        assert len(actual["topics"]) == 10
        with app.state.db() as db:
            # Independent oracle: original per-topic PostgreSQL statements in original order.
            expected = []
            for row in db.execute("SELECT * FROM followed_topics WHERE user_id=?", (uid,)).fetchall():
                term = row["topic"]
                for item in db.execute("""SELECT title FROM books WHERE id>? AND published=TRUE
                         AND strpos(fold_catalog(title),?)>0 ORDER BY id DESC LIMIT 3""",
                                       (row["last_book"], term)):
                    expected.append({"topic": term, "title": item["title"]})
                for item in db.execute("""SELECT title FROM knowledge WHERE published=TRUE AND checked_at>=?
                         AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
                         AND strpos(fold_catalog(title),?)>0 ORDER BY checked_at DESC LIMIT 3""",
                                       (row["followed_on"], day, day, term)):
                    expected.append({"topic": term, "title": item["title"], "knowledge": True})
            assert len(expected) == 60
            assert actual["news"] == expected
            db.execute("UPDATE books SET published=FALSE WHERE title=?", ("fixture topic 0 book 3",))
        fresh = client.get("/api/study-updates").json()["news"]
        assert not any(row["title"] == "fixture topic 0 book 3" for row in fresh)
        for path in ("/api/admin/feedback?rating=-1", "/api/admin/gaps?state=all&q=Fixture+question"):
            page = client.get(path)
            assert page.status_code == 200
            assert page.json()["total"] == 1
        body = client.post("/api/chat", json={"message": "Thư viện mở cửa lúc nào?"})
        assert body.status_code == 200
        chat_id = body.json()["conversation_id"]
        stream = client.post("/api/chat/stream", json={"message": "Cơ sở 1 thì sao?", "conversation_id": chat_id})
        assert stream.status_code == 200
        assert "event: done" in stream.text
        history = client.get(f"/api/conversations/{chat_id}").json()
        assert len(history["messages"]) == 4

        monkeypatch.setenv("ENABLE_VECTORS", "true")
        app.state.vectors.model = _StubModel()
        reconciliation = client.post("/api/admin/outbox/reconcile?namespace=books")
        assert reconciliation.status_code == 200, reconciliation.text
        assert reconciliation.json()["ok"]


def test_postgres_public_inventory_budget_and_parity(pg_dsn, sample_sqlite, monkeypatch):
    from contextlib import contextmanager

    from app.api import library
    from app.services import circulation
    from fastapi import FastAPI

    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    store = PostgresStore(pg_dsn)
    try:
        with store.connect() as db:
            db.execute("""INSERT INTO books(id,title,kind,source_url,checked_at,published)
                SELECT id,'Fixture ' || id,'books','https://example.test/load/' || id,'2026-01-01',TRUE
                FROM generate_series(1000,1402) AS id
                UNION ALL
                SELECT 3000000000,'Large ID','books','https://example.test/large','2026-01-01',TRUE""")
            db.execute("""INSERT INTO catalog_stock(book_id,total_copies)
                SELECT id,CASE WHEN id=1000 THEN 0 ELSE 2 END FROM books
                WHERE id>=1000 AND id NOT IN (1001,1002,1003)""")
            db.execute("""INSERT INTO catalog_loans(book_id,user_id,status)
                VALUES (1001,1,'returned'),(1003,1,'reserved'),(1004,1,'checked_out')""")
        ids = [*range(1000, 1403), 3_000_000_000]
        rows = [{"id": n, "title": f"Fixture {n}", "kind": "books"} for n in ids]
        rows.append({"id": 3, "title": "Online", "kind": "digital", "url": "https://example.test/online"})
        app = FastAPI()
        app.state.db = store.connect
        app.state.settings = SimpleNamespace(circulation=True, circulation_default_copies=3)
        app.include_router(library.router, prefix="/api")
        monkeypatch.setattr(library, "search_books_with_status", lambda *_: (list(rows), None))
        legacy = circulation.attach_circulation_from_factory(store.connect, rows, app.state.settings)
        expected = [b for b in legacy if b["kind"] == "books"
                    and b["circulation"]["available"] and not b["circulation"]["stock_default"]]
        def count():
            return store.metrics.snapshot()["queries_total"]

        @contextmanager
        def traced_stock_statements(owner):
            original = owner._transaction
            statements = []

            class Capture:
                def __init__(self, cursor):
                    self.cursor = cursor

                def execute(self, sql, *args, **kwargs):
                    if "catalog_stock" in sql or "catalog_loans" in sql:
                        statements.append(sql)
                    return self.cursor.execute(sql, *args, **kwargs)

                def __getattr__(self, name):
                    return getattr(self.cursor, name)

            @contextmanager
            def wrapped(**kwargs):
                with original(**kwargs) as (pg, pipe):
                    yield Capture(pg), pipe

            with monkeypatch.context() as changes:
                changes.setattr(owner, "_transaction", wrapped)
                yield statements

        with TestClient(app) as client, traced_stock_statements(store) as statements:
            before = count()
            request = {"q": "Fixture", "available": True, "page_size": 10, "page": 2}
            response = client.get("/api/catalog", params=request)
            assert response.status_code == 200
            data = response.json()
            assert (data["total"], data["items"]) == (len(expected), expected[10:20])
            assert (count() - before, len(statements)) == (1, 1)  # inventory-only transaction and SQL
            last = client.get("/api/catalog", params={**request, "page": 99999}).json()
            assert last["items"][-1]["id"] == 3_000_000_000
            with store.connect() as db:
                db.execute("UPDATE catalog_stock SET total_copies=0 WHERE book_id=3000000000")
            after = client.get("/api/catalog", params=request).json()
            assert after["total"] == data["total"] - 1
    finally:
        store.close()


def test_postgres_warm_catalog_compacts_checkout_without_stale_stock_or_page(
    pg_dsn, sample_sqlite, monkeypatch,
):
    from contextlib import contextmanager

    from app.api import library
    from app.services import circulation
    from fastapi import FastAPI

    monkeypatch.setenv("ENABLE_VECTORS", "false")
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    store = PostgresStore(pg_dsn)
    try:
        with store.connect() as db:
            db.execute("""INSERT INTO books(id,title,kind,source_url,checked_at,published)
                        VALUES(3000000000,'Python phụ trợ','books','https://example.test/py-more','2026-12-01',TRUE)""")
        app = FastAPI()
        app.state.db = store.connect
        app.state.settings = SimpleNamespace(testing=True, circulation=True, circulation_default_copies=3)
        app.include_router(library.router, prefix="/api")
        args = {"q": "Python", "source": "local", "page_size": 1}
        with TestClient(app) as client:
            cold = client.get("/api/catalog", params=args)
            assert cold.status_code == 200
            expected = cold.json()
            original = expected["items"][0]
            before = store.metrics.snapshot()["queries_total"]
            original_tx = store._transaction
            statements = []

            @contextmanager
            def traced(**kwargs):
                with original_tx(**kwargs) as (pg, pipe):
                    class Counted:
                        def execute(self, sql, *args, **kw):
                            if any(table in sql for table in ("catalog_revision", "catalog_stock", "catalog_loans")):
                                statements.append(sql)
                            return pg.execute(sql, *args, **kw)

                    yield Counted(), pipe

            with monkeypatch.context() as changes:
                changes.setattr(store, "_transaction", traced)
                warm = client.get("/api/catalog", params=args)
            assert len(statements) == 1
            assert warm.json() == expected
            assert store.metrics.snapshot()["queries_total"] - before == 1
            # Circulation-only writes do not increment catalog revision.
            with store.connect() as db:
                revision = db.execute("SELECT value FROM catalog_revision WHERE id=1").fetchone()[0]
                db.execute("INSERT INTO catalog_stock(book_id,total_copies) VALUES(?,0) "
                           "ON CONFLICT (book_id) DO UPDATE SET total_copies=0", (original["id"],))
                assert db.execute("SELECT value FROM catalog_revision WHERE id=1").fetchone()[0] == revision
            fresh = client.get("/api/catalog", params=args).json()
            assert fresh["items"][0]["circulation"]["available"] == 0
            # Publication changes revision and can replace the page with an entirely different ID.
            with store.connect() as db:
                db.execute("UPDATE books SET published=FALSE WHERE id=?", (original["id"],))
            switched = client.get("/api/catalog", params=args).json()
            replacement = switched["items"][0]
            assert replacement["id"] != original["id"]
            assert switched["total"] == expected["total"] - 1
            with store.connect() as db:
                oracle = circulation.build_book_circulation(db, replacement, app.state.settings)
            assert replacement["circulation"] == oracle and oracle["available"] > 0
            before = store.metrics.snapshot()["queries_total"]
            assert client.get("/api/catalog", params=args).json() == switched
            assert store.metrics.snapshot()["queries_total"] - before == 1
    finally:
        store.close()


def test_startup_warms_first_page_without_freezing_stock(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    import time

    from app.api import library
    from app.services import catalog

    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    with psycopg.connect(pg_dsn) as db:
        db.execute("UPDATE uth_library.books SET title='Logistics' WHERE id=1")
    for key in ('UTH_DATABASE_URL', 'UTH_NODE', 'UTH_ORIGIN_SECRET', 'UTH_DEFENSE_DEMO', 'CRAWL_SEEDS'):
        monkeypatch.delenv(key, raising=False)
    for key, value in {
        'UTH_POSTGRES_URL': pg_dsn,
        'CATALOG_WARMUP': 'true',
        'ENABLE_VECTORS': 'false',
        'LLM_PROVIDER': 'none',
        'ENABLE_CIRCULATION': 'true',
        'CRAWL_INTERVAL_HOURS': '0',
    }.items():
        monkeypatch.setenv(key, value)
    app = create_app(tmp_path / 'startup')
    with TestClient(app) as client:
        deadline = time.monotonic() + 10
        while app.state.catalog_warmup == 'warming' and time.monotonic() < deadline:
            time.sleep(.01)
        assert app.state.catalog_warmup == 'ready'
        store = app.state.store
        key = hash(('logistics', 'all', 1, 20))
        assert library._lookup_page_hint(store, key) == (1,)
        with store.connect() as db:
            db.execute('UPDATE catalog_stock SET total_copies=5 WHERE book_id=1')
        with monkeypatch.context() as patch:
            patch.setattr(catalog, '_fts_fetch', lambda *a, **kw: pytest.fail('Repeated cold search'))
            result = client.get('/api/catalog?q=logistics').json()
            book = next(item for item in result['items'] if item['id'] == 1)
            assert book['circulation']['available'] == 4
        with store.connect() as db:
            db.execute('UPDATE books SET published=FALSE WHERE id=1')
        assert 1 not in [item['id'] for item in client.get('/api/catalog?q=logistics').json()['items']]


def test_catalog_page_hints_are_bounded_and_store_local():
    from app.api.library import (
        _CATALOG_PAGE_HINT_LIMIT,
        _lookup_page_hint,
        _remember_page_hint,
    )

    class StoreIdentity:
        pass

    first, second = StoreIdentity(), StoreIdentity()
    for key in range(_CATALOG_PAGE_HINT_LIMIT + 1):
        _remember_page_hint(first, key, (key + 1,))
    assert _lookup_page_hint(first, 0) == ()
    assert _lookup_page_hint(first, 1) == (2,)
    assert _lookup_page_hint(second, 1) == ()
    _remember_page_hint(first, 1, ())
    assert _lookup_page_hint(first, 1) == ()


def test_chat_profile_reads_live_session_and_prunes_expired_memory(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    from app.api.chat import _reader_profile
    from fastapi import HTTPException

    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    app = create_app(tmp_path / 'chat-profile', testing=True, postgres_url=pg_dsn)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        email = 'profile@example.test'
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': email, 'password': 'synthetic-fixture-pass',
        }).status_code == 201
        store = app.state.store
        user = dict(store.query_one(
            'SELECT u.id, u.password_hash, s.token_hash AS _session_token_hash '
            'FROM users u JOIN sessions s ON s.user_id=u.id WHERE u.email=?', (email,),
        ))
        uid = user['id']
        with app.state.db() as db:
            db.execute('INSERT INTO reader_memory(user_id,profile) VALUES (?,?)',
                       (uid, json.dumps({'favorite_ids': [123]})))
        before = store.metrics.snapshot()['queries_total']
        assert _reader_profile(app.state, user).favorite_ids == [123]
        assert store.metrics.snapshot()['queries_total'] == before + 1
        with pytest.raises(HTTPException) as changed:
            _reader_profile(app.state, {**user, 'password_hash': 'changed'})
        assert changed.value.status_code == 409
        with app.state.db() as db:
            db.execute('UPDATE reader_memory SET profile=? WHERE user_id=?',
                       (json.dumps({'expires': '2000-01-01', 'favorite_ids': [123]}), uid))
        assert not _reader_profile(app.state, user).favorite_ids
        assert store.query_one('SELECT 1 FROM reader_memory WHERE user_id=?', (uid,)) is None
        with app.state.db() as db:
            db.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
        with pytest.raises(HTTPException) as revoked:
            _reader_profile(app.state, user)
        assert revoked.value.status_code == 401


def test_study_recommendations_uses_book_search_fts(pg_dsn, sample_sqlite, tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    with psycopg.connect(pg_dsn) as conn:
        conn.execute(
            "UPDATE uth_library.books SET title='Giáo trình Lập trình Python cơ bản', subjects='Công nghệ thông tin', published=TRUE WHERE id=1"
        )
        plan_rows = conn.execute(
            "EXPLAIN SELECT b.id FROM uth_library.books b "
            "JOIN uth_library.book_search bs ON bs.book_id=b.id "
            "WHERE bs.published=TRUE AND bs.search_vector @@ to_tsquery('simple', '''lap'':AC <-> ''trinh'':AC | ''python'':AC')"
        ).fetchall()
        assert any('book_search' in row[0] for row in plan_rows)
    app = create_app(tmp_path / 'study-rec-pg', testing=True, postgres_url=pg_dsn)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={
            'name': 'PG Study Reader', 'email': 'pgstudy@example.test', 'password': 'synthetic-fixture-pass',
        }).status_code == 201
        res = client.get('/api/study-recommendations', params={'field': 'Công nghệ thông tin'})
        assert res.status_code == 200, res.text
        items = res.json()
        assert any(item['id'] == 1 for item in items)


def test_0007_pg_perf_tuning_indexes_fillfactor_statement_triggers_and_direct_session(
    pg_dsn, sample_sqlite, tmp_path, monkeypatch
):
    """Verify 0007_pg_perf_tuning migration, statement triggers, direct session, and admin books CTE."""
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)

    store = PostgresStore(pg_dsn)
    try:
        status = store.status()
        assert status['direct_session'] is True
        assert status['prepared_statements'] is True

        # Verify direct session configured jit=off & search_path once per connection.
        assert store.query_one('SHOW jit')[0] == 'off'
        assert 'uth_library' in store.query_one('SHOW search_path')[0]

        # Verify unused trigram indexes were dropped and new perf indexes exist.
        indexes = {
            row[0]
            for row in store.query_all(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'uth_library'"
            )
        }
        assert 'book_search_title_trgm' not in indexes
        assert 'book_search_author_trgm' not in indexes
        assert 'idx_audit_action_pattern' in indexes
        assert 'idx_catalog_loans_active_book' in indexes

        # Verify HOT fillfactor tuning on high-churn tables.
        reloptions = dict(
            store.query_all(
                """
                SELECT c.relname, coalesce(array_to_string(c.reloptions, ','), '')
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'uth_library'
                  AND c.relname IN ('runtime_nodes', 'vector_outbox', 'catalog_revision', 'knowledge_revision', 'catalog_stock')
                """
            )
        )
        assert 'fillfactor=70' in reloptions['runtime_nodes']
        assert 'fillfactor=70' in reloptions['vector_outbox']
        assert 'fillfactor=50' in reloptions['catalog_revision']
        assert 'fillfactor=50' in reloptions['knowledge_revision']
        assert 'fillfactor=80' in reloptions['catalog_stock']

        # Verify set-based FOR EACH STATEMENT triggers handle bulk insert + bulk update cleanly.
        with store.connect() as db:
            db.execute(
                """
                INSERT INTO books(title, author, year, kind, subjects, description, source_url, checked_at, published)
                SELECT 'Sách bulk PG ' || g, 'Tác giả ' || g, '2026', 'books',
                       'Chủ đề ISBN 9786047700' || lpad(g::text, 3, '0'),
                       'Mô tả tự động ' || g,
                       'https://example.org/bulk-pg/' || g, '2026-12-22', TRUE
                FROM generate_series(1, 50) g
                """
            )
            assert db.execute("SELECT count(*) FROM book_search WHERE title_text LIKE 'sach bulk pg%'").fetchone()[0] == 50
            db.execute(
                "UPDATE books SET title = title || ' đã cập nhật' WHERE source_url LIKE 'https://example.org/bulk-pg/%'"
            )
            assert (
                db.execute("SELECT count(*) FROM book_search WHERE title_text LIKE '%da cap nhat%'").fetchone()[0]
                == 50
            )
            # Verify idx_audit_action_pattern and idx_catalog_loans_active_book plans.
            db.execute("SET LOCAL enable_seqscan = off")
            audit_plan = "\n".join(
                r[0]
                for r in db.execute(
                    "EXPLAIN SELECT id FROM audit WHERE action LIKE 'book.%' ORDER BY id DESC LIMIT 20"
                ).fetchall()
            )
            assert 'idx_audit_action_pattern' in audit_plan
            loan_plan = "\n".join(
                r[0]
                for r in db.execute(
                    "EXPLAIN SELECT count(*) FROM catalog_loans WHERE book_id = 1 AND status IN ('reserved', 'checked_out')"
                ).fetchall()
            )
            assert 'idx_catalog_loans_active_book' in loan_plan

        # Verify verify_postgres reports clean integrity at 0007_pg_perf_tuning.
        report = verify_postgres(pg_dsn)
        assert report['ok'] is True, report['errors']
    finally:
        store.close()

    # Verify single-CTE GET /api/admin/books works end-to-end on PostgreSQL.
    app = create_app(tmp_path / 'pg-admin-books', testing=True, postgres_url=pg_dsn)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=1")
        token = 'pg-admin-session-token'
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with app.state.db() as db:
            db.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, 1, 9999999999)", (token_hash,))
        client.cookies.set('library_session', token)
        res = client.get('/api/admin/books', params={'page': 1, 'page_size': 10})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body['total'] >= 58
        assert len(body['items']) == 10
        book1_res = client.get('/api/admin/books', params={'q': 'Kỹ thuật ô tô'})
        assert book1_res.status_code == 200
        book1 = next(it for it in book1_res.json()['items'] if it['id'] == 1)
        assert book1['stock_total_copies'] == 2
        assert book1['active_loans'] == 1
        assert len(book1['revision']) == 64
        # Huge page clamping still works without BIGINT overflow.
        clamped = client.get('/api/admin/books', params={'page': 10**30, 'page_size': 10})
        assert clamped.status_code == 200
        assert clamped.json()['page'] >= 1
        assert len(clamped.json()['items']) >= 1


def test_postgres_values_it_cannot_store_are_a_clear_error(pg_dsn, sample_sqlite, tmp_path):
    """PostgreSQL refuses NUL characters that SQLite keeps. The reader must see what is wrong, not a server error."""
    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    app = create_app(tmp_path / 'nul', testing=True, postgres_url=pg_dsn)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}, raise_server_exceptions=False) as client:
        account = {'name': 'Bạn\x00đọc', 'email': 'nul@example.test', 'password': 'Test-account-3819'}
        refused = client.post('/api/auth/register', json=account)
        assert refused.status_code == 422 and 'không hợp lệ' in str(refused.json()['detail'])
        assert client.post('/api/auth/register', json=account | {'name': 'Bạn đọc'}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='nul@example.test'")
        for path in ('/api/admin/knowledge?q=%00', '/api/books?q=%00', '/api/admin/audit?q=%00', '/api/admin/users?q=%00'):
            assert client.get(path).status_code < 500, path
        assert client.post('/api/chat', json={'message': 'Tìm sách \x00 Python'}).status_code < 500


def test_postgres_look_alike_letters_are_repaired_once(pg_dsn, sample_sqlite):
    from scripts.repair_catalog_letters import corrections, repair

    migrate(pg_dsn, sqlite_path=sample_sqlite.path)
    store = PostgresStore(pg_dsn)
    try:
        with store.connect() as db:
            db.execute("UPDATE books SET title='\u00d0ề án Visual C ++', author='Nguуễn Сương' WHERE id=1")
        with store.connect() as db:
            assert corrections(db) == [(1, {'title': 'Đề án Visual C++', 'author': 'Nguyễn Cương'})]
            repair(db)
        with store.connect() as db:
            assert corrections(db) == []
            assert db.execute("SELECT COUNT(*) FROM audit WHERE action='book.letters.repair' AND target='1'").fetchone()[0] == 1
        assert [book['id'] for book in search_local(store.connect, 'Đề án Visual C++', field='title', fuzzy=False)] == [1]
    finally:
        store.close()
