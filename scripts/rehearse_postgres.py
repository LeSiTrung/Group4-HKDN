"""Run a synthetic backup/rollback drill. Never accepts a DSN or reads backend/.env."""
import argparse
import hashlib
import json
import logging
import os
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "postgres:16-alpine"
COOKIE = "synthetic-session"


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args], check=check, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )


def seed(path):
    from app.database.connection import Store
    with Store(path).connect() as db:
        db.executescript("""
            INSERT INTO users(id,email,name,password_hash) VALUES(1,'reader@example.test','Đạt','fixture');
            INSERT INTO channel_tokens(channel,access_token,refresh_token,expires_at,updated_at)
            VALUES('zalo','fixture','fixture',9999999999,1);
            INSERT INTO study_mail(user_id,enabled,challenge,issued,attempts) VALUES(1,1,'fixture',100,2);
            INSERT INTO knowledge(title,question,answer,category,source_url,source_title,checked_at,status,published)
            VALUES('Lịch','Mở cửa?','Mở thứ ba','faq','https://example.test/faq','Fixture','2026-01-01','verified',1);
            INSERT INTO books(id,title,source_url,checked_at,published)
            VALUES(1,'Giáo trình Python','https://example.test/book','2026-01-01',1);
            INSERT INTO catalog_stock(book_id,total_copies) VALUES(1,3);
            INSERT INTO catalog_loans(book_id,user_id,status) VALUES(1,1,'checked_out');
        """)
        db.execute("INSERT INTO sessions VALUES (?,1,9999999999)", (hashlib.sha256(COOKIE.encode()).hexdigest(),))


def probe(directory, dsn, available, auth):
    from app.main import create_app
    expected_engine = "postgresql" if dsn else "sqlite"
    with TestClient(create_app(directory, testing=True, postgres_url=dsn)) as client:
        health = client.get("/health")
        ready = client.get("/ready")
        statuses = {"/health": health.status_code, "/ready": ready.status_code}
        require(all(status == 200 for status in statuses.values()), statuses)
        require(health.json().get("database_engine") == expected_engine, "Unexpected database engine")
        require(ready.json().get("checks", {}).get("database") is True, "Database was not ready")
        response = client.get("/api/catalog", params={"q": "python"})
        response.raise_for_status()
        items = response.json()["items"]
        require(len(items) == 1 and items[0]["title"] == "Giáo trình Python", "Unexpected catalog")
        count = items[0]["circulation"]["available"]
        require(count == available, f"Expected {available} available, got {count}")
        client.cookies.set("library_session", COOKIE)
        status = client.get("/api/auth/me").status_code
        require(status == auth, f"Auth expected {auth}, got {status}")
        return {**statuses, "database_engine": expected_engine, "/api/catalog": response.status_code,
                "available": count, "/api/auth/me": status}


def outage_drill(directory, master, recovered):
    """Use only the restored copy inside the private container owned by this drill."""
    from app.main import create_app
    from check_origin import check

    password = secrets.token_hex(24)
    with psycopg.connect(recovered) as db:
        db.execute(psycopg.sql.SQL("CREATE ROLE qa_reader LOGIN PASSWORD {}").format(
            psycopg.sql.Literal(password)))
        db.execute("GRANT USAGE ON SCHEMA uth_library TO qa_reader")
        db.execute("""GRANT SELECT ON uth_library.alembic_version, uth_library.runtime_cluster,
            uth_library.knowledge, uth_library.catalog_stock, uth_library.catalog_loans,
            uth_library.catalog_revision, uth_library.book_search, uth_library.books_discovery,
            uth_library.channel_tokens, uth_library.previews TO qa_reader""")
        db.execute("GRANT DELETE, UPDATE(worker,lease) ON uth_library.previews TO qa_reader")
        db.execute("GRANT UPDATE(total_copies) ON uth_library.catalog_stock TO qa_reader")
    restricted = make_conninfo(recovered, user="qa_reader", password=password)
    with psycopg.connect(restricted) as db:
        flags = db.execute("""
            SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls,
                has_schema_privilege('uth_library','CREATE'),
                has_table_privilege('uth_library.users','UPDATE'),
                has_table_privilege('uth_library.users','SELECT')
            FROM pg_roles WHERE rolname=current_user
        """).fetchone()
        require(flags == (False,) * 7, "Unexpected privileges for fixture role")
        require(db.execute("UPDATE uth_library.catalog_stock SET total_copies=5 WHERE book_id=1").rowcount == 1,
                "Fixture write failed")

    events = []

    class Observer(logging.Handler):
        def emit(self, record):
            if record.msg in ("readiness_database_check_failed", "health_database_check_failed"):
                events.append(record.msg)

    observer = Observer()
    logger = logging.getLogger("app.main")
    with psycopg.connect(master, autocommit=True) as control, TestClient(
        create_app(directory, testing=True, postgres_url=restricted)
    ) as client:
        require(check(client)["ok"], "Restricted app failed startup")
        # Both tasks run asynchronously. A 200 probe alone can hide a permission error.
        client.app.state.store.heartbeat()
        client.app.state.import_queue.recover()
        before = client.get("/api/catalog?q=Python").json()
        require(before["items"][0]["circulation"]["available"] == 4, "Write not visible")
        denied = client.get("/api/admin/runtime").status_code
        require(denied in (401, 403), "Anonymous monitoring access")
        logger.addHandler(observer)
        try:
            control.execute("ALTER DATABASE recovered ALLOW_CONNECTIONS false")
            control.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='recovered'")
            observed = []
            client.event_hooks["response"].append(observed.append)
            outage = check(client)
            client.event_hooks["response"].remove(observed.append)
            require(len(observed) == 2 and not outage["ok"] and outage["http"] == {"/health": 503, "/ready": 503},
                    "Missing database outage alerts")
            for response in observed:
                require(response.headers.get("x-request-id"), "Missing trace on outage response")
                body = response.json()
                require(body.get("checks", body).get("database") is False, "False positive DB health")
        finally:
            logger.removeHandler(observer)
            control.execute("ALTER DATABASE recovered ALLOW_CONNECTIONS true")
        require(set(events) == {"readiness_database_check_failed", "health_database_check_failed"},
                "Expected probe failures were not logged")
        started = time.monotonic()
        while client.get("/ready").status_code != 200:
            require(time.monotonic() - started < 45, "Pool failed to recover")
            time.sleep(0.25)
        require(check(client)["ok"], "Unhealthy after reconnect")
        require(client.get("/api/catalog?q=Python").json() == before, "Catalog changed across outage")
        return {"restricted_role": True, "heartbeat": True, "queue_recovery": True,
                "anonymous_runtime": denied, "outage": outage,
                "warning_events": events, "request_ids": True, "stock_after": 4,
                "reconnect_and_check_ms": round((time.monotonic() - started) * 1000, 2)}


def rehearse(cid, directory, master):
    from export_postgres_snapshot import export_snapshot
    from migrate_to_postgres import migrate
    from verify_postgres_migration import verify_postgres

    with psycopg.connect(master, autocommit=True) as db:
        version = db.execute("SHOW server_version").fetchone()[0]
        require(version.startswith("16."), "Expected PostgreSQL 16")
        db.execute("CREATE DATABASE original")
        db.execute("CREATE DATABASE recovered")
    original = make_conninfo(master, dbname="original")
    recovered = make_conninfo(master, dbname="recovered")
    seed_path = directory / "seed.sqlite3"
    seed(seed_path)
    migrate(original, sqlite_path=seed_path)
    report = {"utc": datetime.now(UTC).isoformat(), "postgres": version,
              "image": docker("inspect", "-f", "{{.Image}}", cid).stdout.strip()}
    report["before"] = probe(directory / "before", original, 2, 200)
    archive = "/tmp/uth.dump"
    docker("exec", cid, "pg_dump", "-U", "postgres", "-Fc", "-n", "uth_library", "-f", archive, "original")
    report["dump_sha256"] = docker("exec", cid, "sha256sum", archive).stdout.split()[0]
    with psycopg.connect(original) as db:
        db.execute("UPDATE uth_library.catalog_stock SET total_copies=4 WHERE book_id=1")
    report["after_dump_write"] = probe(directory / "changed", original, 3, 200)

    restore = ("exec", cid, "pg_restore", "-U", "postgres", "--single-transaction",
               "--exit-on-error", "-d", "recovered", archive)
    failed = docker(*restore, check=False)
    require(failed.returncode and "trgm" in failed.stderr, f"Expected missing pg_trgm: {failed.stderr}")
    with psycopg.connect(recovered) as db:
        require(db.execute("SELECT to_regnamespace('uth_library')").fetchone() == (None,), "Partial restore")
        db.execute("CREATE EXTENSION pg_trgm WITH SCHEMA public")
    report["missing_trgm_rollback"] = {"exit": failed.returncode, "partial_schema": False}
    docker(*restore)
    verified = verify_postgres(recovered, sqlite_path=seed_path)
    require(verified["ok"], verified["errors"])
    report["exact_restore"] = verified
    with psycopg.connect(recovered) as db:
        db.execute("SET LOCAL search_path TO uth_library, pg_temp")
        revoked = {
            "sessions": db.execute("DELETE FROM sessions").rowcount,
            "channel_tokens": db.execute("DELETE FROM channel_tokens").rowcount,
            "study_mail": db.execute("UPDATE study_mail SET challenge=NULL, issued=0, attempts=0").rowcount,
        }
        require(all(v == 1 for v in revoked.values()), revoked)
    report["revoked"] = revoked
    # Verify the committed result against an independently sanitized source.
    from app.database.connection import Store
    with Store(seed_path).connect() as db:
        db.executescript("""
            DELETE FROM sessions;
            DELETE FROM channel_tokens;
            UPDATE study_mail SET challenge=NULL, issued=0, attempts=0;
        """)
    sanitized = verify_postgres(recovered, sqlite_path=seed_path)
    require(sanitized["ok"], sanitized["errors"])
    report["sanitized_tables_matched"] = len(sanitized["tables"])
    report["recovered"] = probe(directory / "recovered", recovered, 2, 401)
    # Fallback exported from the write-frozen *latest* database preserves the later change.
    rollback = directory / "rollback"
    snapshot = rollback / "library.sqlite3"
    export_snapshot(original, snapshot)
    with Store(snapshot).connect() as db:
        require(db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0, "Leaked sessions")
        require(db.execute("SELECT count(*) FROM channel_tokens").fetchone()[0] == 0, "Leaked tokens")
        row = db.execute("SELECT enabled,challenge,issued,attempts FROM study_mail").fetchone()
        require(tuple(row) == (1, None, 0, 0), "OTP state")
    report["sqlite_rollback"] = probe(rollback, None, 3, 401)
    report["outage_drill"] = outage_drill(directory / "outage", master, recovered)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tests", action="store_true", help="Also run the PostgreSQL and shared test suites")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new output file; an existing report is never replaced.")
    if not args.output.parent.is_dir():
        parser.error("The output parent directory must already exist.")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").stdout.strip()
    require(not os.getenv("DOCKER_HOST") and endpoint.startswith(("unix://", "npipe://")), "Use local Docker")
    password = secrets.token_hex(24)
    cid = docker("run", "--pull=never", "--rm", "-d", "-e", "POSTGRES_PASSWORD=" + password,
                 "-p", "127.0.0.1::5432", IMAGE).stdout.strip()
    try:
        address = docker("port", cid, "5432/tcp").stdout.strip()
        require(address.startswith("127.0.0.1:"), "Expected loopback")
        master = make_conninfo(host="127.0.0.1", port=int(address.split(":")[1]), user="postgres",
                               password=password, dbname="postgres", connect_timeout=3)
        with tempfile.TemporaryDirectory(prefix="uth-drill-") as folder:
            for key in list(os.environ):
                if key.startswith(("PG", "UTH_", "QDRANT", "LLM_", "SMTP_", "RAG_", "MAIL_")):
                    del os.environ[key]
            os.environ.update(DATA_DIR=folder, PYTHON_DOTENV_DISABLED="1", UTH_TEST_PG=master,
                              LLM_PROVIDER="none", ENABLE_VECTORS="false", ENABLE_CIRCULATION="true")
            sys.path.insert(0, str(ROOT / "backend"))
            for _ in range(60):
                if not docker("exec", cid, "pg_isready", "-U", "postgres", "-h", "127.0.0.1", check=False).returncode:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("PostgreSQL did not start")
            report = rehearse(cid, Path(folder), master)
            if args.tests:
                subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_postgres_migration.py",
                                "tests/test_postgres_search_and_outbox.py", "tests/test_shared.py"],
                               cwd=ROOT, check=True)
                report["postgres_tests"] = "passed"
    finally:
        docker("rm", "-fv", cid)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print("Verified backup, atomic failure, recovery, session revocation and rollback:", args.output)


if __name__ == "__main__":
    main()
