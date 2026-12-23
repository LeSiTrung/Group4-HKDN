from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import database
from database import Store, add

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import pg_ops_maintenance as ops


def test_prune_dry_run_and_apply(tmp_path):
    now = int(time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, 0)))
    store, dsn = Store(tmp_path), database(tmp_path, with_samples=False)
    # One of each is past its time, the other is still needed.
    add(dsn, f"""
        INSERT INTO users(id,email,name,password_hash) VALUES (1,'a@uth.edu.vn','A','x');
        INSERT INTO sessions(token_hash,user_id,expires_at) VALUES ('old-sess',1,{now - 7200}),('live-sess',1,{now + 7200});
        INSERT INTO channel_events VALUES ('old-ev','zalo','done',{now - 45 * 86400}),('new-ev','zalo','done',{now - 2 * 86400});
        INSERT INTO import_batches(id,target,actor,changes,count,created_at) VALUES
            (1,'knowledge',1,'[]',2,'2025-01-01T00:00:00Z'),(2,'knowledge',1,'[]',2,'2026-12-20T00:00:00Z');
        INSERT INTO imported_knowledge VALUES (1,NULL),(2,NULL);
        INSERT INTO previews VALUES ('old','1','books',{now - 60},'{{}}','w',NULL),('new','1','books',{now + 60},'{{}}','w',NULL);
    """)
    tables = ("sessions", "channel_events", "import_batches", "previews")
    dry = ops.prune_postgres(dsn, now_ts=now)
    assert dry["dry_run"] is True
    assert [dry["tables"][name] for name in tables] == [{"eligible": 1, "deleted": 0}] * 4
    applied = ops.prune_postgres(dsn, apply=True, now_ts=now)
    assert applied["dry_run"] is False
    assert [applied["tables"][name] for name in tables] == [{"eligible": 1, "deleted": 1}] * 4
    with store.connect() as db:
        for name in (*tables, "imported_knowledge"):  # the entries of a batch go with it
            assert db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == 1


def test_health_check_flags_outbox_and_disk_alerts(monkeypatch, tmp_path):
    responses = {
        "http://example.local/health": (200, {"database_engine": "postgresql", "books": 27969}),
        "http://example.local/ready": (200, {"status": "ready", "node": "instabox", "outbox": {"failed": 2, "pending": 5}}),
    }
    monkeypatch.setattr(ops, "_http_get_json", lambda url, timeout=8.0: responses[url])

    report = ops.run_health_check(
        "http://example.local",
        disk_path=tmp_path,
        min_disk_gb=0.001,
        max_outbox_failed=0,
        max_outbox_pending=10,
    )
    assert report["ok"] is False
    assert any(alert.startswith("outbox_failed:2>0") for alert in report["alerts"])
    assert report["disk"]["free_gb"] > 0


def test_backup_plan_never_shows_the_password(capsys):
    assert ops.main(["backup-plan"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert any("pg_dump" in cmd for cmd in plan["commands"])
    assert "$UTH_POSTGRES_URL" in plan["commands"][0]


def test_archive_command_hides_the_password_and_reports_a_failure(tmp_path, monkeypatch):
    calls = []

    def run(command, **options):
        calls.append((command, options["env"]))
        return subprocess.CompletedProcess(command, 1, "", "disk full")

    monkeypatch.setattr(ops.shutil, "which", lambda name: name)
    monkeypatch.setattr(ops.subprocess, "run", run)
    assert ops.create_backup("postgresql://reader:secret-word@db.example.org/library", tmp_path / "a" / "b.dump") == "pg_dump_exit_1: disk full"
    (command, env), = calls
    assert "secret-word" not in " ".join(command) and env["PGPASSWORD"] == "secret-word" and env["PGHOST"] == "db.example.org"


@pytest.mark.skipif(not shutil.which("pg_dump"), reason="Requires the PostgreSQL 16 client programs")
def test_archive_holds_the_catalogue_and_a_damaged_one_is_refused(tmp_path):
    archive = tmp_path / "library.dump"
    assert ops.create_backup(database(tmp_path, with_samples=True), archive) is None
    assert ops.verify_backup_archive(archive)["ok"] is True
    archive.write_bytes(archive.read_bytes()[:100])
    assert ops.verify_backup_archive(archive)["ok"] is False
