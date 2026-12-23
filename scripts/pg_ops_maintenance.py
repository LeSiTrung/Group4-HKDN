"""Operational maintenance CLI for the UTH Library database.

Subcommands:
- prune: Dry-run (default) or apply retention pruning for expired sessions,
  stale channel events, old import batches, completed vector outbox items,
  and expired import previews.
- health-check: Probe /health and /ready plus optional disk & outbox thresholds.
- backup-plan: Emit a secret-free pg_dump / pg_restore verification plan or
  verify an existing custom-format backup archive.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


def _utc_now() -> datetime:
    return datetime.now(UTC)


def prune_postgres(
    dsn: str,
    *,
    schema: str = "uth_library",
    apply: bool = False,
    session_grace_seconds: int = 3600,
    channel_event_days: int = 30,
    import_batch_days: int = 90,
    outbox_done_days: int = 14,
    prune_previews: bool = True,
    now_ts: float | None = None,
) -> dict[str, Any]:
    import psycopg

    now_epoch = int(now_ts if now_ts is not None else time.time())
    session_cutoff = now_epoch - max(0, int(session_grace_seconds))
    channel_cutoff = now_epoch - max(1, int(channel_event_days)) * 86400
    batch_cutoff_dt = datetime.fromtimestamp(now_epoch, tz=UTC) - timedelta(
        days=max(1, int(import_batch_days))
    )
    outbox_cutoff_dt = datetime.fromtimestamp(now_epoch, tz=UTC) - timedelta(
        days=max(1, int(outbox_done_days))
    )

    tables: dict[str, dict[str, int]] = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = %s",
                (schema,),
            )
            existing = {row[0] for row in cur.fetchall()}

            specs: list[tuple[str, str, tuple[Any, ...]]] = [
                ("sessions", "expires_at < %s", (session_cutoff,)),
                ("channel_events", "created_at < %s", (channel_cutoff,)),
                ("import_batches", "created_at < %s", (batch_cutoff_dt,)),
                ("vector_outbox", "status = 'done' AND updated_at < %s", (outbox_cutoff_dt,)),
            ]
            if prune_previews:
                specs.append(("previews", "deadline < %s", (float(now_epoch),)))

            for table, where_sql, params in specs:
                if table not in existing:
                    continue
                cur.execute(f"SELECT COUNT(*) FROM {schema}.{table} WHERE {where_sql}", params)
                eligible = int(cur.fetchone()[0])
                deleted = 0
                if apply and eligible > 0:
                    cur.execute(f"DELETE FROM {schema}.{table} WHERE {where_sql}", params)
                    deleted = int(cur.rowcount or 0)
                tables[table] = {"eligible": eligible, "deleted": deleted}
        if apply:
            conn.commit()
        else:
            conn.rollback()

    return {
        "engine": "postgresql",
        "schema": schema,
        "dry_run": not apply,
        "checked_at": datetime.fromtimestamp(now_epoch, tz=UTC).isoformat(),
        "cutoffs": {
            "sessions_expires_before": session_cutoff,
            "channel_events_before": channel_cutoff,
            "import_batches_before": batch_cutoff_dt.isoformat(),
            "vector_outbox_done_before": outbox_cutoff_dt.isoformat(),
        },
        "tables": tables,
    }


def _http_get_json(url: str, timeout: float = 8.0) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "uth-ops-check/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(resp.status)
            body = json.loads(resp.read().decode("utf-8") or "{}")
            return status, body if isinstance(body, dict) else {"raw": body}
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8") or "{}")
        except (ValueError, OSError):
            body = {"detail": str(exc)}
        return int(exc.code), body if isinstance(body, dict) else {"detail": str(body)}


def run_health_check(
    base_url: str | None = None,
    *,
    timeout: float = 8.0,
    disk_path: Path | None = None,
    min_disk_gb: float = 2.0,
    max_outbox_failed: int = 0,
    max_outbox_pending: int = 100,
) -> dict[str, Any]:
    alerts: list[str] = []
    report: dict[str, Any] = {
        "checked_at": _utc_now().isoformat(),
        "ok": True,
        "alerts": alerts,
    }

    if base_url:
        root = base_url.rstrip("/")
        try:
            h_status, h_data = _http_get_json(f"{root}/health", timeout=timeout)
            r_status, r_data = _http_get_json(f"{root}/ready", timeout=timeout)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            report["ok"] = False
            alerts.append(f"endpoint_unreachable: {exc}")
            return report

        report["health"] = {"http_status": h_status, "engine": h_data.get("database_engine"), "books": h_data.get("books")}
        report["ready"] = {
            "http_status": r_status,
            "status": r_data.get("status"),
            "node": r_data.get("node"),
            "outbox": r_data.get("outbox"),
        }
        if h_status != 200:
            alerts.append(f"health_http_{h_status}")
        if r_status != 200 or r_data.get("status") != "ready":
            alerts.append(f"ready_not_ready:{r_status}:{r_data.get('status')}")
        outbox = r_data.get("outbox") or {}
        if isinstance(outbox, dict):
            failed = int(outbox.get("failed") or 0)
            pending = int(outbox.get("pending") or 0)
            if failed > max_outbox_failed:
                alerts.append(f"outbox_failed:{failed}>{max_outbox_failed}")
            if pending > max_outbox_pending:
                alerts.append(f"outbox_pending:{pending}>{max_outbox_pending}")

    if disk_path is not None:
        usage = shutil.disk_usage(str(disk_path))
        free_gb = round(usage.free / (1024 ** 3), 2)
        total_gb = round(usage.total / (1024 ** 3), 2)
        report["disk"] = {
            "path": str(disk_path),
            "free_gb": free_gb,
            "total_gb": total_gb,
            "min_disk_gb": min_disk_gb,
        }
        if free_gb < min_disk_gb:
            alerts.append(f"low_disk:{free_gb}GiB<{min_disk_gb}GiB")

    report["ok"] = len(alerts) == 0
    return report


def create_backup(dsn: str, target: Path, *, schema: str = "uth_library") -> str | None:
    """Write a custom-format archive of the schema. Returns what went wrong, or None."""
    from psycopg.conninfo import conninfo_to_dict

    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        return "pg_dump_not_installed"
    # Through the environment, so the password never shows up in the list of processes.
    names = {"host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "password": "PGPASSWORD", "dbname": "PGDATABASE",
             "sslmode": "PGSSLMODE", "sslrootcert": "PGSSLROOTCERT"}
    env = {**os.environ, **{names[key]: str(value) for key, value in conninfo_to_dict(dsn).items() if key in names}}
    target.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([pg_dump, "--format=custom", f"--schema={schema}", "--no-owner", "--no-privileges", f"--file={target}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, env=env)
    return None if proc.returncode == 0 else f"pg_dump_exit_{proc.returncode}: {proc.stderr.strip()[:300]}"


def verify_backup_archive(archive_path: Path) -> dict[str, Any]:
    if not archive_path.exists():
        return {"ok": False, "path": str(archive_path), "error": "file_not_found"}

    size_bytes = archive_path.stat().st_size
    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        return {
            "ok": False,
            "kind": "pg_dump",
            "path": str(archive_path),
            "size_bytes": size_bytes,
            "error": "pg_restore_not_installed",
        }
    proc = subprocess.run([pg_restore, "--list", str(archive_path)], capture_output=True, text=True, check=False)
    toc_lines = [line for line in proc.stdout.splitlines() if line.strip() and not line.lstrip().startswith(";")]
    return {
        "ok": proc.returncode == 0 and any("TABLE DATA uth_library books " in line for line in toc_lines),
        "kind": "pg_dump",
        "path": str(archive_path),
        "size_bytes": size_bytes,
        "toc_entries": len(toc_lines),
        "stderr": proc.stderr.strip()[:300] if proc.returncode != 0 else "",
    }


def build_backup_plan(*, schema: str = "uth_library", output_dir: str = "backups") -> dict[str, Any]:
    stamp = _utc_now().strftime("%Y%m%d-%H%M")
    dump_file = f"{output_dir}/uth-library-{stamp}.dump"
    return {
        "schema": schema,
        "dump_file": dump_file,
        "commands": [
            f'pg_dump "$UTH_POSTGRES_URL" --format=custom --schema={schema} --no-owner --no-privileges --file="{dump_file}"',
            f'pg_restore --list "{dump_file}" | head -n 40',
            f'python scripts/pg_ops_maintenance.py backup-plan --verify-archive "{dump_file}"',
        ],
        "notes": [
            "Pass credentials via UTH_POSTGRES_URL or PGPASSFILE; never embed passwords in shell history or logs.",
            "Keep at least 7 daily and 4 weekly verified dumps outside the application host.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UTH Library operational maintenance CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prune = sub.add_parser("prune", help="Prune expired sessions, channel events, and old import batches")
    p_prune.add_argument("--dsn", help="PostgreSQL DSN (default: $UTH_POSTGRES_URL)")
    p_prune.add_argument("--schema", default="uth_library")
    p_prune.add_argument("--apply", action="store_true", help="Execute deletions (default is dry-run)")
    p_prune.add_argument("--session-grace-seconds", type=int, default=3600)
    p_prune.add_argument("--channel-event-days", type=int, default=30)
    p_prune.add_argument("--import-batch-days", type=int, default=90)
    p_prune.add_argument("--outbox-done-days", type=int, default=14)
    p_prune.add_argument("--keep-previews", action="store_true")

    p_health = sub.add_parser("health-check", help="Check /health, /ready, outbox backlog, and disk space")
    p_health.add_argument("--url", help="Base URL of UTH Library service")
    p_health.add_argument("--timeout", type=float, default=8.0)
    p_health.add_argument("--disk-path", type=Path, help="Optional filesystem path to verify free disk space")
    p_health.add_argument("--min-disk-gb", type=float, default=2.0)
    p_health.add_argument("--max-outbox-failed", type=int, default=0)
    p_health.add_argument("--max-outbox-pending", type=int, default=100)

    p_backup = sub.add_parser("backup-plan", help="Emit secret-free backup plan or verify an archive")
    p_backup.add_argument("--schema", default="uth_library")
    p_backup.add_argument("--output-dir", default="backups")
    p_backup.add_argument("--verify-archive", type=Path, help="Verify a pg_dump custom archive")

    args = parser.parse_args(argv)

    if args.command == "prune":
        dsn = args.dsn or os.environ.get("UTH_POSTGRES_URL", "").strip()
        if not dsn:
            print(json.dumps({"ok": False, "error": "missing_dsn"}))
            return 2
        result = prune_postgres(
            dsn,
            schema=args.schema,
            apply=args.apply,
            session_grace_seconds=args.session_grace_seconds,
            channel_event_days=args.channel_event_days,
            import_batch_days=args.import_batch_days,
            outbox_done_days=args.outbox_done_days,
            prune_previews=not args.keep_previews,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.command == "health-check":
        result = run_health_check(
            args.url,
            timeout=args.timeout,
            disk_path=args.disk_path,
            min_disk_gb=args.min_disk_gb,
            max_outbox_failed=args.max_outbox_failed,
            max_outbox_pending=args.max_outbox_pending,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 2

    if args.command == "backup-plan":
        if args.verify_archive:
            result = verify_backup_archive(args.verify_archive)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 2
        result = build_backup_plan(schema=args.schema, output_dir=args.output_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
