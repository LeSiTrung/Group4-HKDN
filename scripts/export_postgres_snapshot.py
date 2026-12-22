"""Export a consistent PostgreSQL uth_library snapshot back to portable SQLite v4.

Use for offline archival or rollback after a PostgreSQL deployment. By default,
live sessions, channel OAuth tokens, password reset codes, and study_mail OTP challenges are stripped.
"""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from graphlib import TopologicalSorter
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.database.connection import Store
from app.database.shared import tables, validate


def _to_sqlite(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, memoryview):
        return bytes(value)
    return value


def export_snapshot(source_dsn: str, output_path: Path, *, include_sessions: bool = False) -> dict:
    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("xb"):
        pass
    try:
        output_path.unlink()
        store = Store(output_path)
        with store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            schema = tables(db)

        counts: dict[str, int] = {}
        with (
            psycopg.connect(validate(source_dsn), connect_timeout=8) as pg,
            closing(sqlite3.connect(str(output_path))) as out,
        ):
            pg.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            pg.execute("SET LOCAL search_path TO uth_library, pg_temp")
            pg.execute("SET LOCAL TIME ZONE 'UTC'")

            dependencies = TopologicalSorter()
            for child, parent in pg.execute(
                """
                SELECT t.relname, p.relname
                FROM pg_class t
                LEFT JOIN pg_constraint fk ON fk.conrelid = t.oid AND fk.contype = 'f'
                LEFT JOIN pg_class p ON p.oid = fk.confrelid
                WHERE t.relnamespace = 'uth_library'::regnamespace
                  AND t.relkind = 'r'
                ORDER BY t.relname
                """
            ).fetchall():
                if child in schema:
                    dependencies.add(child)
                    if parent in schema:
                        dependencies.add(child, parent)
            ordered = list(dependencies.static_order())
            if set(ordered) != set(schema):
                missing = sorted(set(schema) - set(ordered))
                raise ValueError(f"PostgreSQL schema missing expected tables: {missing}")

            out.execute("PRAGMA foreign_keys = ON")
            out.execute("BEGIN")
            # Clear triggers' seed counters / avoid double writes; snapshot writes raw rows.
            for name in ordered:
                columns = schema[name]
                if not include_sessions and name in ("sessions", "channel_tokens", "password_resets"):
                    counts[name] = 0
                    continue
                pg_table = sql.Identifier("uth_library", name)
                pg_fields = sql.SQL(",").join(map(sql.Identifier, columns))
                sq_cols = ",".join(f'"{c}"' for c in columns)
                placeholders = ",".join("?" for _ in columns)
                insert_sql = f'INSERT INTO "{name}" ({sq_cols}) VALUES ({placeholders})'
                written = 0
                batch = []
                with pg.cursor(name="export_cursor") as cursor:
                    order_clause = sql.SQL(" ORDER BY id") if "id" in columns else sql.SQL("")
                    cursor.execute(sql.SQL("SELECT {} FROM {}{}").format(pg_fields, pg_table, order_clause))
                    for row in cursor:
                        values = [_to_sqlite(v) for v in row]
                        if not include_sessions and name == "study_mail":
                            idx = {col: i for i, col in enumerate(columns)}
                            if "challenge" in idx:
                                values[idx["challenge"]] = None
                            if "issued" in idx:
                                values[idx["issued"]] = 0
                            if "attempts" in idx:
                                values[idx["attempts"]] = 0
                        batch.append(values)
                        if len(batch) >= 500:
                            out.executemany(insert_sql, batch)
                            written += len(batch)
                            batch.clear()
                    if batch:
                        out.executemany(insert_sql, batch)
                        written += len(batch)
                counts[name] = written

                if "id" in columns:
                    seq_row = pg.execute(
                        "SELECT n.nspname, c.relname FROM pg_class c "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE c.oid = pg_get_serial_sequence(%s, 'id')::regclass",
                        (f"uth_library.{name}",),
                    ).fetchone()
                    max_id = out.execute(f'SELECT coalesce(max(id), 0) FROM "{name}"').fetchone()[0]
                    pg_seq = 0
                    if seq_row:
                        seq_ident = sql.Identifier(seq_row[0], seq_row[1])
                        last_val, is_called = pg.execute(
                            sql.SQL("SELECT last_value, is_called FROM {}").format(seq_ident)
                        ).fetchone()
                        pg_seq = int(last_val) if is_called else 0
                    final_seq = max(int(max_id), pg_seq)
                    if final_seq > 0:
                        out.execute("DELETE FROM sqlite_sequence WHERE name = ?", (name,))
                        out.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (name, final_seq))

            out.execute("INSERT INTO books_fts(books_fts) VALUES('rebuild')")
            out.execute("UPDATE catalog_revision SET value = 0 WHERE id = 1")
            out.commit()

            out.execute("PRAGMA journal_mode = DELETE")
            out.execute("VACUUM")
            if out.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Exported SQLite snapshot failed quick_check")
            fk_issues = out.execute("PRAGMA foreign_key_check").fetchall()
            if fk_issues:
                raise ValueError(f"Exported SQLite snapshot failed foreign_key_check: {fk_issues[:5]}")
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(output_path) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        return {"output": str(output_path), "include_sessions": include_sessions, "counts": counts}
    except BaseException:
        for suffix in ("", "-wal", "-shm"):
            target = Path(str(output_path) + suffix)
            if target.exists():
                target.unlink()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", help="PostgreSQL DSN (defaults to UTH_POSTGRES_URL or UTH_MIGRATION_TARGET)")
    parser.add_argument("--output", type=Path, required=True, help="Destination SQLite file (must not already exist)")
    parser.add_argument("--include-sessions", action="store_true", help="Keep active sessions/tokens (sensitive)")
    args = parser.parse_args()

    dsn = args.source or os.getenv("UTH_POSTGRES_URL") or os.getenv("UTH_MIGRATION_TARGET")
    if not dsn:
        parser.error("Set --source, UTH_POSTGRES_URL, or UTH_MIGRATION_TARGET")
    result = export_snapshot(dsn, args.output, include_sessions=args.include_sessions)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
