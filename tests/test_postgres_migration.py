import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from app.database.connection import Store
from app.database.shared import initialize
from app.services.knowledge import seed, today
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo
from sqlalchemy.exc import ProgrammingError

from scripts.migrate_to_postgres import migrate, migration_transaction


@pytest.fixture
def target():
    if not os.getenv("UTH_TEST_PG"):
        pytest.skip("Requires disposable PostgreSQL")
    master = os.environ["UTH_TEST_PG"]
    name = "migration_" + uuid4().hex
    with psycopg.connect(master, autocommit=True) as pg:
        pg.execute("CREATE DATABASE " + name)
        try:
            yield make_conninfo(master, dbname=name)
        finally:
            pg.execute("DROP DATABASE " + name + " WITH (FORCE)")


@pytest.fixture
def source(tmp_path):
    store = Store(tmp_path / "library.sqlite3")
    seed(store.connect, Path(__file__).resolve().parents[1] / "data/faq/library.json")
    with store.connect() as db:
        db.executescript("""
            INSERT INTO users(id,email,name,password_hash) VALUES(5,'test@example.org','Đạt','test');
            INSERT INTO conversations(id,user_id,title) VALUES(8,5,'Hỏi đáp');
            INSERT INTO messages(conversation_id,role,content,sources)
            VALUES(8,'assistant','Có sách','[{"url":"https://example.org"}]');
            INSERT INTO books(id,title,source_url,checked_at,published)
            VALUES(10,'Kỹ thuật ô tô','https://example.org','2026-12-01',1),
                  (19,'Deleted','https://example.org/deleted','2026-12-01',0);
            DELETE FROM books WHERE id=19;
            INSERT INTO catalog_stock(book_id,total_copies) VALUES(10,1);
            INSERT INTO catalog_loans(book_id,user_id,status) VALUES(10,5,'checked_out');
            INSERT INTO meta VALUES('vector_sync:old','stale');
        """)
    return store


@pytest.mark.parametrize("shared", [False, True])
def test_migration_preserves_data_and_refuses_overwrite(source, target, shared):
    if shared:
        initialize(target, source.path)
        options = {"shared_dsn": target}
    else:
        options = {"sqlite_path": source.path}
    counts = migrate(target, **options)
    assert counts["knowledge"] > 0
    assert counts["books"] == counts["catalog_loans"] == 1
    with pytest.raises(ProgrammingError, match="uth_library"):
        migrate(target, **options)
    with psycopg.connect(target) as pg:
        pg.execute("SET search_path TO uth_library")
        assert pg.execute("SELECT sources FROM messages").fetchone()[0] == [
            {"url": "https://example.org"}
        ]
        assert pg.execute("""
            SELECT u.name,b.title,b.published,s.total_copies FROM catalog_loans l
            JOIN users u ON u.id=l.user_id JOIN books b ON b.id=l.book_id
            JOIN catalog_stock s ON s.book_id=l.book_id
        """).fetchone() == ("Đạt", "Kỹ thuật ô tô", True, 1)
        assert not pg.execute(
            "SELECT 1 FROM meta WHERE key='vector_sync:old'"
        ).fetchone()
        assert pg.execute("""
            INSERT INTO books(title,source_url,checked_at)
            VALUES('Test','https://example.org/new','2026-12-01') RETURNING id
        """).fetchone() == (20,)


def test_bad_row_rolls_back_and_dry_run_is_repeatable(source, target):
    with source.connect() as db:
        db.execute("UPDATE messages SET sources='{}'")
    with pytest.raises(ValueError, match="JSON array"):
        migrate(target, sqlite_path=source.path)
    with source.connect() as db:
        db.execute("UPDATE messages SET sources='[]'")
    preview = migrate(target, sqlite_path=source.path, dry_run=True)
    assert migrate(target, sqlite_path=source.path) == preview


def test_upgrade_existing_schema_and_rollback(target):
    with migration_transaction(target, create=True, dry_run=False) as (config, pg):
        command.upgrade(config, "0001_library")
        pg.execute(
            "INSERT INTO users(email,name,password_hash) VALUES ('a@example.org','Reader','hash')"
        )
        pg.execute("INSERT INTO sessions VALUES ('example',1,100)")
    for dry_run in (True, False):
        with migration_transaction(target, create=False, dry_run=dry_run) as (
            config,
            pg,
        ):
            assert pg.execute("SELECT version_num FROM alembic_version").fetchone() == (
                "0001_library",
            )
            command.upgrade(config, "head")

    def fee_columns(pg):
        return pg.execute(
            "SELECT count(*) FROM information_schema.columns WHERE table_schema='uth_library' "
            "AND table_name='catalog_loans' AND column_name LIKE 'fee%'"
        ).fetchone()[0]

    # A database that already runs 0007 has loans but no fee columns; rolling back must work too.
    with migration_transaction(target, create=False, dry_run=False) as (config, pg):
        command.downgrade(config, "0007_pg_perf_tuning")
        assert fee_columns(pg) == 0
        pg.execute("INSERT INTO books(id,title,source_url,checked_at) VALUES (1,'T','https://example.org/1','2026-01-01')")
        pg.execute("INSERT INTO catalog_loans(user_id,book_id,status) VALUES (1,1,'returned')")
        command.upgrade(config, "head")
        assert fee_columns(pg) == 5
        assert pg.execute("SELECT hold_until FROM catalog_loans").fetchone() == (None,)
        assert pg.execute("SELECT count(*) FROM password_resets").fetchone() == (0,)
        assert pg.execute("SELECT count(*) FROM fee_payments").fetchone() == (0,)
        assert pg.execute("SELECT count(*) FROM fee_payment_loans").fetchone() == (0,)
        assert pg.execute("SELECT fee_status, fee_amount FROM catalog_loans").fetchone() == ("none", 0)
    from app.database.postgres import PostgresStore

    store = PostgresStore(target)
    try:
        with pytest.raises(RuntimeError, match="cancel"), store.connect() as db:
            db.execute("DELETE FROM sessions")
            raise RuntimeError("cancel")
        with store.connect() as db:
            assert db.execute(
                "SELECT token_hash,issued_order FROM sessions"
            ).fetchone() == ("example", 1)
    finally:
        store.close()


def test_pipeline_failure_never_commits_or_contaminates_next_checkout(source, target):
    from app.database.postgres import PostgresStore

    migrate(target, sqlite_path=source.path)
    store = PostgresStore(target, min_size=1, max_size=1)
    try:
        with store.connect() as db:
            db.execute("CREATE TEMP TABLE pipeline_test (id int UNIQUE DEFERRABLE INITIALLY DEFERRED)")
        for fetch in (False, True):
            with pytest.raises(RuntimeError, match="cancel"), store.connect() as db:
                cursor = db.execute("INSERT INTO pipeline_test VALUES (1) RETURNING id")
                if fetch:
                    assert cursor.fetchone()[0] == 1
                raise RuntimeError("cancel")
            assert store.query_one("SELECT count(*) FROM pipeline_test")[0] == 0
        with pytest.raises(psycopg.errors.UniqueViolation), store.connect() as db:
            db.execute("INSERT INTO pipeline_test VALUES (2), (2)")
        with pytest.raises(psycopg.errors.DivisionByZero), store.connect() as db:
            db.execute("INSERT INTO pipeline_test VALUES (3)")
            db.execute("SELECT 1 / 0")
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction), store.connect(read_only=True) as db:
            db.execute("UPDATE books SET published=FALSE WHERE id=10")
        with store.connect() as db:
            db.execute("INSERT INTO pipeline_test VALUES (4)")
        assert store.query_all("SELECT id FROM pipeline_test") == [(4,)]
        assert store.query_one("SELECT published FROM books WHERE id=10")[0]
    finally:
        store.close()


@pytest.fixture
def direct_pair(source, target, tmp_path, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    monkeypatch.delenv("UTH_DEFENSE_DEMO", raising=False)
    migrate(target, sqlite_path=source.path)
    headers = {"X-Requested-With": "LibraryAssistant"}
    apps = [
        create_app(tmp_path / node, testing=True, postgres_url=target, node=node)
        for node in ("instabox", "laptop")
    ]
    with (
        TestClient(apps[0], headers=headers) as a,
        TestClient(apps[1], headers=headers) as b,
    ):
        assert a.get("/health").json()["database"]
        assert a.get("/ready").json()["cluster"] == b.get("/ready").json()["cluster"]
        assert b.get("/ready").json()["node"] == "laptop"
        for i, client in enumerate((a, b)):
            account = {
                "email": f"reader{i}@example.org",
                "name": "Độc giả",
                "password": "test-password-123",
            }
            response = client.post("/api/auth/register", json=account)
            assert response.status_code == 201, response.text
            assert client.post("/api/auth/register", json=account).status_code == 409
            assert (
                client.get("/api/auth/me").json()["user"]["email"] == account["email"]
            )
        yield a, b
    assert all(app.state.store.pool.closed for app in apps)


def test_health_fast_path_respects_stored_zalo_and_publication(direct_pair, monkeypatch):
    client, _ = direct_pair
    store = client.app.state.store
    for name in ("ZALO_APP_ID", "ZALO_OA_SECRET_KEY", "ZALO_OA_ID", "ZALO_ACCESS_TOKEN", "ZALO_REFRESH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with store.connect() as db:
        db.execute("UPDATE knowledge SET published=FALSE")
        db.execute("INSERT INTO channel_tokens(channel,access_token,updated_at) VALUES ('zalo','test-only',1)")
    calls = []
    original = store.query_one

    def read(query, params=()):
        calls.append(query)
        return original(query, params)

    monkeypatch.setattr(store, "query_one", read)
    response = client.get("/health").json()
    assert response["knowledge_count"] == 0
    assert response["capabilities"]["zalo_configured"] is False
    assert len(calls) == 1 and "knowledge" in calls[0]
    for name in ("ZALO_APP_ID", "ZALO_OA_SECRET_KEY", "ZALO_OA_ID"):
        monkeypatch.setenv(name, "fixture")
    assert client.get("/health").json()["capabilities"]["zalo_configured"] is True


def test_postgres_last_copy_race(direct_pair):
    a, b = direct_pair
    with a.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET status='returned' WHERE book_id=10")
    assert (
        a.get("/api/catalog", params={"q": "ky thuat o to"}).json()["items"][0]["id"]
        == 10
    )
    with ThreadPoolExecutor(2) as workers:
        results = list(
            workers.map(lambda c: c.post("/api/circulation/books/10/reserve"), (a, b))
        )
    assert sorted(r.status_code for r in results) == [201, 409]
    winner = next(i for i, r in enumerate(results) if r.status_code == 201)
    loan = results[winner].json()["loan"]["id"]
    reader, desk = (a, b)[winner], (b, a)[winner]
    # The reader cannot confirm a physical handover; the desk does.
    assert reader.post(f"/api/circulation/loans/{loan}/checkout").status_code == 403
    _promote_to_desk(desk)
    assert desk.post(f"/api/admin/circulation/loans/{loan}/checkout").status_code == 200
    assert reader.post(f"/api/circulation/loans/{loan}/renew").status_code == 200
    assert desk.post(f"/api/admin/circulation/loans/{loan}/return").status_code == 200


def _promote_to_desk(client):
    email = client.get("/api/auth/me").json()["user"]["email"]
    with client.app.state.db() as db:
        db.execute("UPDATE users SET role='librarian' WHERE email=?", (email,))


def test_postgres_late_fee_blocks_borrowing_until_one_desk_settles_it(direct_pair):
    reader, desk = direct_pair
    _promote_to_desk(desk)
    with reader.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET status='returned' WHERE book_id=10")
    loan = reader.post("/api/circulation/books/10/reserve").json()["loan"]["id"]
    assert desk.post(f"/api/admin/circulation/loans/{loan}/checkout").status_code == 200
    with reader.app.state.db() as db:
        db.execute(
            "UPDATE catalog_loans SET due_date=? WHERE id=?",
            ((today() - timedelta(days=4)).isoformat(), loan),
        )
    assert reader.get("/api/circulation/loans").json()["summary"]["accruing_fees"] == 4000
    returned = desk.post(f"/api/admin/circulation/loans/{loan}/return").json()["loan"]
    assert returned["fee"]["amount"] == 4000 and returned["can_settle_fee"] is True
    blocked = reader.post("/api/circulation/books/10/reserve")
    assert blocked.status_code == 409 and "4.000đ" in blocked.json()["detail"]
    assert reader.post("/api/chat", json={"message": "Tôi đang nợ bao nhiêu phí?"}).json()["answer"].startswith(
        "**Bạn đang có 4.000đ phí trễ hạn.**"
    )

    # Two desks pressing the button together must record a single payment.
    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(
            lambda _: desk.post(f"/api/admin/circulation/loans/{loan}/fee", json={"outcome": "paid"}), range(2)
        ))
    assert sorted(r.status_code for r in results) == [200, 409]
    listing = desk.get("/api/admin/circulation/loans", params={"status": "all"}).json()
    assert listing["fees"]["paid"] == {"count": 1, "amount": 4000}
    assert reader.post("/api/circulation/books/10/reserve").status_code == 201


def test_postgres_vnpay_confirmation_settles_a_fee_once_across_nodes(direct_pair, monkeypatch):
    from test_fee_payments import SECRET, TMN, result, sign

    monkeypatch.setenv("VNPAY_TMN_CODE", TMN)
    monkeypatch.setenv("VNPAY_HASH_SECRET", SECRET)
    reader, desk = direct_pair
    _promote_to_desk(desk)
    with reader.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET status='returned' WHERE book_id=10")
    loan = reader.post("/api/circulation/books/10/reserve").json()["loan"]["id"]
    desk.post(f"/api/admin/circulation/loans/{loan}/checkout")
    with reader.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET due_date=? WHERE id=?", ((today() - timedelta(days=12)).isoformat(), loan))
    desk.post(f"/api/admin/circulation/loans/{loan}/return")
    payment = reader.post("/api/circulation/fees/pay").json()
    assert payment["amount"] == 12000

    # Each node receives VNPAY's call, and the desk presses "collect" at the same moment.
    call = sign(result(payment["ref"], 12000))
    with ThreadPoolExecutor(5) as workers:
        calls = [workers.submit(client.get, "/api/payments/vnpay/ipn", params=call) for client in (reader, desk) * 2]
        cash = workers.submit(desk.post, f"/api/admin/circulation/loans/{loan}/fee", json={"outcome": "paid"})
        codes = sorted(c.result().json()["RspCode"] for c in calls)
        cash = cash.result().status_code
    assert codes == ["00", "02", "02", "02"] and cash in (200, 409)
    view = desk.get("/api/admin/circulation/payments").json()
    assert view["items"][0]["status"] == ("review" if cash == 200 else "paid") and view["items"][0]["loans"] == [loan]
    listing = desk.get("/api/admin/circulation/loans").json()["fees"]
    assert listing["paid"] == {"count": 1, "amount": 12000}
    assert listing["online"] == {"total": 1, "review": 1 if cash == 200 else 0}
    assert reader.get("/api/circulation/loans").json()["summary"]["borrow_block"] is None


def test_postgres_two_nodes_release_an_expired_hold_once(direct_pair):
    from app.services.circulation import release_expired_holds

    a, b = direct_pair
    with a.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET status='returned' WHERE book_id=10")
    loan = a.post("/api/circulation/books/10/reserve").json()["loan"]
    assert loan["pickup_by"] == (today() + timedelta(days=3)).isoformat()
    # The only copy is held, so the other reader waits until the deadline has passed.
    assert b.post("/api/circulation/books/10/reserve").status_code == 409
    with a.app.state.db() as db:
        db.execute("UPDATE catalog_loans SET hold_until=? WHERE id=?", ((today() - timedelta(days=1)).isoformat(), loan["id"]))

    def sweep(client):
        with client.app.state.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return release_expired_holds(db, client.app.state.settings)

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(sweep, (a, b))) == [0, 1]
    with a.app.state.db() as db:
        assert db.execute("SELECT count(*) FROM audit WHERE action='circulation.hold.expired'").fetchone()[0] == 1
    assert a.get("/api/circulation/loans", params={"status": "history"}).json()["items"][0]["expired"] is True
    assert b.post("/api/circulation/books/10/reserve").status_code == 201


def test_postgres_reset_code_works_once_across_nodes(direct_pair):
    reader, admin = direct_pair
    _promote_to_desk(admin)
    with admin.app.state.db() as db:
        db.execute("UPDATE users SET role='admin' WHERE role='librarian'")
        user_id = db.execute("SELECT id FROM users WHERE email='reader0@example.org'").fetchone()[0]
    code = admin.post(f"/api/admin/users/{user_id}/reset-code").json()["code"]
    body = {"email": "reader0@example.org", "code": code, "new_password": "another-password-456"}
    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(lambda client: client.post("/api/auth/password/reset", json=body), direct_pair))
    assert sorted(r.status_code for r in results) == [200, 400]
    assert reader.get("/api/auth/me").status_code == 401
    login = {"email": "reader0@example.org", "password": "another-password-456"}
    assert reader.post("/api/auth/login", json=login).status_code == 200


def test_postgres_reset_email_is_limited(direct_pair, monkeypatch):
    from app.services import study_mail

    sent = []
    monkeypatch.setattr(study_mail, "configured", lambda: True)
    monkeypatch.setattr(study_mail, "send", lambda *args: sent.append(args[0]))
    for client in (*direct_pair, *direct_pair):
        assert client.post("/api/auth/password/forgot", json={"email": "reader0@example.org"}).status_code == 202
    assert sent == ["reader0@example.org"]


def test_postgres_mail_claim(direct_pair, monkeypatch):
    from app.services import study_mail

    sent = []
    monkeypatch.setattr(study_mail, "configured", lambda: True)
    monkeypatch.setattr(study_mail, "send", lambda *args: sent.append(args))
    a, b = direct_pair
    with a.app.state.db() as db:
        db.execute("INSERT INTO study_mail(user_id,enabled) VALUES(5,TRUE)")
        db.execute("INSERT INTO followed_topics VALUES(5,'ky thuat',0,'2026-01-01')")
    with a.app.state.db() as db:
        db.execute("SELECT * FROM study_mail WHERE user_id=5 FOR UPDATE")
        study_mail.deliver(b.app.state.db)
        assert not sent
    study_mail.deliver(a.app.state.db)
    study_mail.deliver(b.app.state.db)
    assert len(sent) == 1 and "Kỹ thuật ô tô" in sent[0][2]


def test_staff_read_rechecks_session_account_and_role(direct_pair):
    from types import SimpleNamespace

    from app.api.auth import staff_database
    from fastapi import HTTPException

    a, _ = direct_pair
    request = SimpleNamespace(app=a.app)
    with a.app.state.db() as db:
        user = dict(db.execute(
            "SELECT u.id, u.password_hash, s.token_hash AS _session_token_hash "
            "FROM users u JOIN sessions s ON u.id=s.user_id WHERE u.email=?",
            ("reader0@example.org",),
        ).fetchone())
    for changes, code in [
        ({"role": "admin"}, 403),
        ({"_session_token_hash": "expired"}, 401),
        ({"password_hash": "changed"}, 409),
    ]:
        with pytest.raises(HTTPException) as exc, staff_database(request, {**user, **changes}):
            pytest.fail("stale account granted access")
        assert exc.value.status_code == code


def test_public_traffic_does_not_start_admin_reports(source, target, tmp_path, monkeypatch):
    from app.main import DashboardSnapshot, create_app

    migrate(target, sqlite_path=source.path)
    for name in ("UTH_DATABASE_URL", "UTH_DEFENSE_DEMO", "UTH_NODE", "SMTP_HOST"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UTH_POSTGRES_URL", target)
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("CRAWL_INTERVAL_HOURS", "0")
    started = Event()
    original = DashboardSnapshot.read

    def record_read(self, **kwargs):
        started.set()
        return original(self, **kwargs)

    monkeypatch.setattr(DashboardSnapshot, "read", record_read)
    with TestClient(create_app(tmp_path / "idle")) as client:
        assert client.get("/ready").status_code == 200
        assert client.get("/api/catalog", params={"q": "ky thuat"}).status_code == 200
        assert client.get("/api/admin/status").status_code == 401
        assert not started.is_set()


def test_dashboard_snapshot_is_shared_but_audit_and_access_are_live(direct_pair):
    a, b = direct_pair
    state = a.app.state
    with state.db() as db:
        db.execute("UPDATE users SET role='admin' WHERE email=?", ("reader0@example.org",))
    cache = state.dashboard_snapshot
    with ThreadPoolExecutor(max_workers=3) as pool:
        snapshots = list(pool.map(lambda _: cache.read(), range(3)))
    assert all(item is snapshots[0] for item in snapshots)
    assert not snapshots[0][1]["audit"]
    assert b.get("/api/admin/status").status_code == 403
    with state.db() as db:
        db.execute("INSERT INTO audit(actor_id,action,target) SELECT id,'fresh','demo' FROM users WHERE role='admin'")
    response = a.get("/api/admin/status").json()
    assert response["audit"][0]["action"] == "fresh"
    assert cache.latest is snapshots[0]
    assert a.get("/api/admin/status?refresh=true").status_code == 200
    assert cache.latest is not snapshots[0]
    with state.db() as db:
        db.execute("UPDATE users SET role='reader' WHERE email=?", ("reader0@example.org",))
    assert a.get("/api/admin/status").status_code == 403


def test_postgres_api(direct_pair):
    a, b = direct_pair
    assert a.get("/api/admin/users").status_code == 403
    answer = a.post("/api/chat", json={"message": "Thư viện mở cửa lúc mấy giờ?"})
    assert answer.status_code == 200, answer.text
    cid = answer.json()["conversation_id"]
    history = a.get(f"/api/conversations/{cid}").json()
    assert history["messages"][-1]["sources"] == answer.json()["sources"]
    assert b.get(f"/api/conversations/{cid}").status_code == 404
    assert a.get("/api/conversations", params={"q": "thu vien"}).json()[0]["id"] == cid
    assert a.get("/api/export").status_code == 200
    with a.app.state.db() as db:
        db.execute(
            "UPDATE users SET role='admin' WHERE email=?", ("reader0@example.org",)
        )
    for route in (
        "users",
        "status",
        "knowledge",
        "books?q=ky",
        "circulation/loans?q=test",
        "feedback",
        "gaps",
        "audit?date_from=2025-01-01",
        "sync",
        "tasks",
        "renewals",
    ):
        assert a.get("/api/admin/" + route).status_code == 200, route
    for route in ("memory", "shelf", "study-updates"):
        assert a.get("/api/" + route).status_code == 200, route
    assert a.post("/api/admin/backup").status_code == 409
    assert a.post("/api/auth/logout").status_code == 200
    assert a.get("/api/auth/me").status_code == 401


def test_postgres_preview_and_catalog_invalidation(direct_pair, monkeypatch):
    from app.services.dspace_catalog import read_catalog_dspace_state

    a, b = direct_pair
    assert read_catalog_dspace_state(a.app.state.db) == ({}, {}, set())
    resume = Event()

    def parse(*args, **kwargs):
        assert resume.wait(10)
        return {"items": []}

    monkeypatch.setattr(
        "app.services.import_queue.parse_uploaded_files",
        parse,
    )
    first, second = a.app.state.import_queue, b.app.state.import_queue
    key = first.submit("owner", [("test.pdf", b"data")], target="knowledge")["id"]
    future = first.jobs[key]["future"]
    resume.set()
    future.result(timeout=10)
    second.recover()
    assert second.access("owner", key, pdf=0) == b"data"
    assert b.get("/api/catalog?q=postgresql").json()["total"] == 0
    with a.app.state.db() as db:
        db.execute("UPDATE users SET role='admin' WHERE email='reader0@example.org'")
    book = {
        "title": "PostgreSQL",
        "source_url": "https://example.org/pg",
        "checked_at": "2026-01-01",
        "published": True,
    }
    created = a.post("/api/admin/books", json=book)
    assert created.status_code == 201, created.text
    assert b.get("/api/catalog?q=postgresql").json()["total"] == 1
    assert a.delete(f"/api/admin/books/{created.json()['id']}").status_code == 200
    assert b.get("/api/catalog?q=postgresql").json()["total"] == 0


def test_undo_import_from_sqlite(source, target):
    from app.database.postgres import PostgresStore
    from app.services.editorial import remember_batch, undo_batch

    with source.connect() as db:
        db.execute(
            "INSERT INTO books(title,source_url,checked_at) VALUES('Old','https://example.org/new','2026-01-01')"
        )
        old = dict(db.execute("SELECT * FROM books WHERE title='Old'").fetchone())
        db.execute("UPDATE books SET title='New',published=1 WHERE id=?", (old["id"],))
        remember_batch(db, "books", 5, {old["id"]: old})
    migrate(target, sqlite_path=source.path)
    store = PostgresStore(target)
    try:
        with store.connect() as db:
            assert undo_batch(db, 1, {"role": "admin", "id": 5}) == "books"
            assert db.execute(
                "SELECT title,published FROM books WHERE id=?", (old["id"],)
            ).fetchone() == ("Old", False)
    finally:
        store.close()
