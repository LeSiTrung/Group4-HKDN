from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import pg_ops_maintenance as ops


def _init_sample_sqlite(db_path: Path, now_ts: int) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        PRAGMA foreign_keys=ON;
        CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT);
        CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER, expires_at INTEGER NOT NULL);
        CREATE TABLE channel_events (event_key TEXT PRIMARY KEY, channel TEXT, status TEXT, created_at INTEGER NOT NULL);
        CREATE TABLE import_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target TEXT NOT NULL,
            actor INTEGER,
            changes TEXT NOT NULL,
            count INTEGER NOT NULL,
            undone INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE imported_knowledge (
            batch_id INTEGER REFERENCES import_batches(id) ON DELETE CASCADE,
            knowledge_id INTEGER
        );
        """
    )
    conn.execute("INSERT INTO users(id, email) VALUES (1, 'a@uth.edu.vn')")
    # 1 expired well past grace, 1 active
    conn.execute("INSERT INTO sessions VALUES ('old-sess', 1, ?)", (now_ts - 7200,))
    conn.execute("INSERT INTO sessions VALUES ('live-sess', 1, ?)", (now_ts + 7200,))
    # 1 old channel event, 1 recent
    conn.execute("INSERT INTO channel_events VALUES ('old-ev', 'zalo', 'done', ?)", (now_ts - 45 * 86400,))
    conn.execute("INSERT INTO channel_events VALUES ('new-ev', 'zalo', 'done', ?)", (now_ts - 2 * 86400,))
    # 1 old import batch (> 90d), 1 recent
    conn.execute(
        "INSERT INTO import_batches(id, target, actor, changes, count, created_at) VALUES (1, 'books', 1, '[]', 2, '2025-01-01T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO import_batches(id, target, actor, changes, count, created_at) VALUES (2, 'books', 1, '[]', 2, '2026-12-20T00:00:00Z')"
    )
    conn.execute("INSERT INTO imported_knowledge(batch_id, knowledge_id) VALUES (1, 10), (2, 11)")
    conn.commit()
    conn.close()


def test_prune_sqlite_dry_run_and_apply(tmp_path):
    db_path = tmp_path / "ops.sqlite3"
    now_ts = int(time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, 0)))
    _init_sample_sqlite(db_path, now_ts)

    dry = ops.prune_sqlite(db_path, apply=False, now_ts=now_ts)
    assert dry["dry_run"] is True
    assert dry["tables"]["sessions"] == {"eligible": 1, "deleted": 0}
    assert dry["tables"]["channel_events"] == {"eligible": 1, "deleted": 0}
    assert dry["tables"]["import_batches"] == {"eligible": 1, "deleted": 0}

    applied = ops.prune_sqlite(db_path, apply=True, now_ts=now_ts)
    assert applied["dry_run"] is False
    assert applied["tables"]["sessions"] == {"eligible": 1, "deleted": 1}
    assert applied["tables"]["channel_events"] == {"eligible": 1, "deleted": 1}
    assert applied["tables"]["import_batches"] == {"eligible": 1, "deleted": 1}

    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM channel_events").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 1
    # Cascade deleted batch 1's imported_knowledge row
    assert conn.execute("SELECT COUNT(*) FROM imported_knowledge").fetchone()[0] == 1
    conn.close()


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


def test_backup_plan_and_sqlite_archive_verification(tmp_path, capsys):
    db_path = tmp_path / "backup.sqlite3"
    _init_sample_sqlite(db_path, int(time.time()))

    rc = ops.main(["backup-plan", "--verify-archive", str(db_path)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["kind"] == "sqlite"
    assert payload["integrity_check"] == "ok"

    rc_plan = ops.main(["backup-plan"])
    assert rc_plan == 0
    plan = json.loads(capsys.readouterr().out)
    assert any("pg_dump" in cmd for cmd in plan["commands"])
    assert "$UTH_POSTGRES_URL" in plan["commands"][0]
