import os
from pathlib import Path
from uuid import uuid4

import pytest
from app.database.connection import Store
from app.services.knowledge import seed
from fastapi import HTTPException
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    not os.getenv("UTH_TEST_PG"), reason="Requires disposable PostgreSQL"
)


@pytest.fixture
def pair(tmp_path, monkeypatch):
    import psycopg
    from app.database.shared import initialize
    from app.main import create_app
    from psycopg.conninfo import make_conninfo

    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://junndung.tech")
    monkeypatch.delenv("UTH_DEFENSE_DEMO", raising=False)
    master = os.environ["UTH_TEST_PG"]
    name = "qa_" + uuid4().hex
    dsn = make_conninfo(master, dbname=name)
    with psycopg.connect(master, autocommit=True) as pg:
        pg.execute("CREATE DATABASE " + name)
        try:
            source = Store(tmp_path / "source.sqlite3")
            seed(
                source.connect,
                Path(__file__).resolve().parents[1] / "data/faq/library.json",
            )
            initialize(dsn, source.path)
            with pytest.raises(psycopg.errors.DuplicateSchema):
                initialize(dsn, source.path)

            def client(node):
                app = create_app(
                    tmp_path / node, testing=True, shared_url=dsn, node=node
                )
                return TestClient(
                    app,
                    base_url="https://junndung.tech",
                    headers={
                        "Origin": "https://junndung.tech",
                        "X-Requested-With": "LibraryAssistant",
                    },
                )

            with client("laptop") as a, client("instabox") as b:
                yield a, b
        finally:
            pg.execute("DROP DATABASE " + name + " WITH (FORCE)")


def test_batched_read_is_local_and_recovers_after_error(pair):
    from app.database.shared import Unavailable

    store = pair[0].app.state.store
    with store.transaction(batch_read=True) as pg:
        settings = pg.execute(
            "SELECT current_setting('transaction_read_only'), current_setting('statement_timeout')"
        )
    assert settings.fetchone() == ("on", "8s")
    with pytest.raises(Unavailable), store.transaction(batch_read=True) as pg:
        pg.execute("UPDATE uth_sync.head SET revision=revision")
    with store.transaction() as pg:
        assert pg.execute("SHOW transaction_read_only").fetchone() == ("off",)


def test_sessions_and_identity(pair):
    a, b = pair
    info = a.get("/ready").json()
    assert info["node"] == "laptop" and info["status"] == "ready"
    assert b.get("/ready").json()["cluster"] == info["cluster"]
    assert b.get("/ready", headers={"X-UTH-Cluster": "wrong"}).status_code == 503
    result = a.post(
        "/api/auth/register",
        json={
            "email": "reader@example.org",
            "password": "Test-study-123456",
            "name": "Reader",
        },
    )
    assert result.status_code == 201
    b.cookies.update(a.cookies)
    assert b.get("/api/auth/me").json() == result.json()
    b.headers["X-Library-Session"] = b.get("/api/auth/me").headers["X-Library-Session"]
    assert b.post("/api/auth/logout").is_success
    assert a.get("/api/auth/me").status_code == 401
    for client in pair:
        client.app.state.store.heartbeat()
    assert all(n["online"] for n in a.app.state.store.status()["nodes"])


def test_conflicts_rollback_and_search(pair):
    from app.database.shared import Conflict

    a, b = [c.app.state.store for c in pair]
    with pytest.raises(Conflict), a.connect() as old:
        old.execute("INSERT INTO audit(action,target) VALUES('stale','test')")
        with b.connect() as db:
            db.execute(
                "INSERT INTO books(title,source_url,checked_at,published) VALUES('Quantum','https://example.org','2026-01-01',1)"
            )
    with a.connect() as db:
        assert not db.execute("SELECT * FROM audit WHERE action='stale'").fetchone()
        assert (
            db.execute(
                "SELECT count(*) FROM books_fts WHERE books_fts MATCH 'Quantum'"
            ).fetchone()[0]
            == 1
        )
        db.execute("DELETE FROM books WHERE title='Quantum'")
    with b.connect() as db:
        assert not db.execute(
            "SELECT * FROM books_fts WHERE books_fts MATCH 'Quantum'"
        ).fetchone()


def test_previews(pair, monkeypatch):
    a, b = [c.app.state.import_queue for c in pair]
    monkeypatch.setattr(
        "app.services.import_queue.parse_uploaded_files",
        lambda *args, **kwargs: {"items": []},
    )
    key = a.submit("owner", [("test.pdf", b"bytes")], target="knowledge")["id"]
    a.jobs[key]["future"].result(timeout=10)
    assert b.list_jobs("owner", "knowledge")[0]["state"] == "ready"
    with pytest.raises(HTTPException) as error:
        b.access("other", key)
    assert error.value.status_code == 404
    assert b.access("owner", key, pdf=0) == b"bytes"
    b.access("owner", key, remove=True)
    assert a.list_jobs("owner", "knowledge") == []


def test_expired_lease_reclaimed_once(pair, monkeypatch):
    from time import time

    a, b = [c.app.state.import_queue for c in pair]
    monkeypatch.setattr(
        "app.services.import_queue.parse_uploaded_files",
        lambda *args, **kwargs: {"items": []},
    )
    job = {
        "owner": "admin",
        "target": "books",
        "id": uuid4().hex,
        "deadline": time() + 600,
        "state": "queued",
        "files": ["lost.pdf"],
        "completed": 0,
    }
    a._save(job, {0: b"original"}, {})
    with a.store.transaction() as pg:
        pg.execute("UPDATE uth_sync.previews SET lease=now()-interval '1 second'")
    b.recover()
    b.jobs[job["id"]]["future"].result(timeout=10)
    a.recover()
    assert job["id"] not in a.jobs
    assert a.access("admin", job["id"], pdf=0) == b"original"


def test_offline_cannot_write_and_fresh_node_can_rebuild(pair, tmp_path):
    from app.database.shared import SharedStore, Unavailable

    a, b = [c.app.state.store for c in pair]
    with a.connect() as db:
        db.execute("INSERT INTO audit(action,target) VALUES('saved','test')")
    with b.transaction() as pg:
        pg.execute("ALTER TABLE uth_sync.head RENAME TO offline")
    try:
        assert pair[0].get("/ready").status_code == 503
        with pytest.raises(Unavailable), a.connect() as db:
            db.execute("DELETE FROM audit")
    finally:
        with b.transaction() as pg:
            pg.execute("ALTER TABLE uth_sync.offline RENAME TO head")
    new = SharedStore(tmp_path / "fresh", b.pool.conninfo, "laptop")
    try:
        with new.connect() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM audit WHERE action='saved'"
                ).fetchone()[0]
                == 1
            )
    finally:
        new.close()


def test_portable_backup_and_admin_monitoring(pair, tmp_path):
    import importlib.util
    import sqlite3
    from contextlib import closing

    spec = importlib.util.spec_from_file_location(
        "ha", Path(__file__).resolve().parents[1] / "scripts/ha.py"
    )
    ha = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ha)
    a, b = pair
    with a.app.state.db() as db:
        ha.verify(tmp_path / "source.sqlite3", db)
    result = a.post(
        "/api/auth/register",
        json={
            "email": "staff@example.org",
            "password": "Test-study-123456",
            "name": "Librarian",
        },
    )
    assert result.status_code == 201
    with a.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")
    b.cookies.update(a.cookies)
    result = b.get("/api/admin/status")
    assert result.status_code == 200
    assert result.json()["ha"]["node"] == "instabox"
    path = tmp_path / "backup.sqlite3"
    with b.app.state.db() as db:
        ha.snapshot(db, path)
        with pytest.raises(FileExistsError):
            ha.snapshot(db, path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name='_ha_cursor'"
        ).fetchone()
