"""Positive HTTP contracts against only a disposable app and provider stubs."""
from datetime import timedelta

import pytest
from app.api import admin, library
from app.main import create_app
from app.services.knowledge import today
from fastapi.testclient import TestClient


def test_reader_password_loans_and_renewal_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    monkeypatch.setenv("LIBRARY_RENEW_URL", "https://example.invalid/renew")
    bridge_calls = []

    def renew(token, book, key):
        bridge_calls.append((token, book, key))
        return {"loan_id": book, "renewed_until": "2027-01-02"}

    monkeypatch.setattr(library, "library_loans", lambda _: {"items": [{"loan_id": "fixture"}]})
    monkeypatch.setattr(library, "library_renew", renew)
    with TestClient(create_app(tmp_path, testing=True), headers={"X-Requested-With": "LibraryAssistant"}) as client:
        registered = client.post("/api/auth/register", json={
            "name": "Reader Fixture", "email": "reader@example.test", "password": "Initial-password-fixture-1",
        })
        assert registered.status_code == 201
        changed = client.post("/api/auth/password", json={
            "current_password": "Initial-password-fixture-1", "new_password": "Synthetic-new-password-2",
        })
        assert changed.status_code == 200 and changed.json()["ok"]
        token = {"access_token": "dummy-book-bridge"}
        assert client.post("/api/library/loans", json=token).json() == {"items": [{"loan_id": "fixture"}]}
        data = {**token, "loan_id": "fixture", "idempotency_key": "synthetic-renew-01", "confirmation": True}
        records = [client.post("/api/library/renew", json=data) for _ in range(2)]
        assert all(row.status_code == 200 for row in records)
        assert records[0].json() == records[1].json() == {"loan_id": "fixture", "renewed_until": "2027-01-02"}
        assert len(bridge_calls) == 1


@pytest.mark.own_database
def test_polled_admin_resources_and_schedule_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        assert client.post("/api/auth/register", json={
            "name": "Admin Fixture", "email": "admin@example.test", "password": "Synthetic-admin-password-4",
        }).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
        start = today().isoformat()
        end = (today() + timedelta(days=7)).isoformat()
        response = client.post("/api/admin/schedules", json={
            "branch": "1", "weekday": 0, "opens": "07:30", "closes": "17:00", "valid_from": start,
            "valid_until": end, "note": "Fixture", "verified_by": "Fixture", "checked_at": start,
            "source_url": "https://example.org/fixture-schedule", "source_title": "Fixture",
        })
        assert response.status_code == 201, response.text
        schedule_id = response.json()["id"]
        rows = client.get("/api/admin/schedules")
        assert rows.status_code == 200 and any(row["id"] == schedule_id for row in rows.json())
        expire = client.get("/api/admin/expiring")
        assert expire.status_code == 200 and expire.json()["summary"]["schedules_expiring"] == 1
        removed = client.delete(f"/api/admin/schedules/{schedule_id}")
        assert removed.status_code == 200 and removed.json()["ok"]
        callbacks = []
        monkeypatch.setattr(admin, "validate_crawl_url", lambda url: url)
        monkeypatch.setattr(admin, "crawl_job", lambda _state, job, url, cap: callbacks.append((job, url, cap)))
        link = "https://example.invalid/library"
        queued = client.post("/api/admin/crawl", json={"url": link, "max_pages": 1})
        assert queued.status_code == 202 and callbacks == [(queued.json()["job_id"], link, 1)]
        assert client.get("/api/admin/jobs").status_code == 200
        knowledge = client.post("/api/admin/knowledge", json={
            "title": "Fixture draft", "question": "A fixture question?", "answer": "A fixture answer.",
            "category": "library", "source_url": "https://example.org/fixture-draft",
            "source_title": "Fixture", "checked_at": start, "status": "reviewed_public", "published": False,
        })
        assert knowledge.status_code == 201
        deleted = client.delete(f'/api/admin/knowledge/{knowledge.json()["id"]}')
        assert deleted.status_code == 200 and deleted.json()["ok"]
        assert client.get("/api/admin/renewals").status_code == 200
        csv = client.get("/api/admin/audit/export")
        assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"]
        assert "schedule." in csv.text
        backup = client.post("/api/admin/backup")
        assert backup.status_code == 200 and backup.content.startswith(b"SQLite format 3")


def test_staff_reconciles_fixture_renewal_and_reads_attached_pdf(tmp_path, monkeypatch):
    from io import BytesIO

    from pypdf import PdfWriter

    monkeypatch.setenv("ENABLE_VECTORS", "false")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        assert client.post("/api/auth/register", json={
            "name": "Fixture Staff", "email": "staff@example.test", "password": "Fixture-staff-password-6",
        }).status_code == 201
        with app.state.db() as db:
            user = db.execute("SELECT id FROM users WHERE email='staff@example.test'").fetchone()[0]
            db.execute("UPDATE users SET role='admin' WHERE id=?", (user,))
            db.execute("INSERT INTO renewals(idempotency_key,user_id,loan_id,state) VALUES(?,?,?,'uncertain')",
                       ("fixture-reconciliation-key", user, "fixture-loan"))
        outcome = client.post("/api/admin/renewals/fixture-reconciliation-key/reconcile", json={
            "state": "failed", "reference": "Fixture confirmation of failure", "confirmation": True,
        })
        assert outcome.status_code == 200 and outcome.json()["result"]["status"] == "failed"
        with app.state.db() as db:
            assert db.execute("SELECT state FROM renewals").fetchone()[0] == "failed"

        pdf = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        writer.write(pdf)
        raw = pdf.getvalue()
        preview = client.post("/api/admin/knowledge/import/parse", files={"files": ("fixture.pdf", raw)},
                              data={"background": "true", "enable_ocr": "false"})
        assert preview.status_code == 200, preview.text
        key = preview.json()["id"]
        app.state.import_queue.jobs[key]["future"].result(timeout=15)
        download = client.get(f"/api/admin/import-jobs/{key}/pdf/0")
        assert download.status_code == 200 and download.content == raw
        assert download.headers["cache-control"] == "no-store"
