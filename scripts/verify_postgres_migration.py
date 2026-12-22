"""Verify PostgreSQL uth_library schema integrity and optionally compare against source."""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.database.postgres import EXPECTED_REVISION
from app.database.shared import validate
from app.services.vector_outbox import outbox_stats
from migrate_to_postgres import (
    convert,
    digest,
    shared_snapshot,
    source_schema,
    sqlite_snapshot,
)

REQUIRED_INDEXES = (
    "book_search_fts",
    "book_search_isbns",
    "book_search_text_trgm",
    "book_search_admin_trgm",
    "knowledge_search_fts",
    "knowledge_search_text_trgm",
    "idx_vector_outbox_due",
    "idx_audit_created_at",
    "idx_audit_actor_id",
    "idx_audit_action_pattern",
    "idx_messages_gap_lookup",
    "idx_messages_assistant_created",
    "idx_catalog_loans_active_book",
    "idx_catalog_loans_unpaid_fee",
    "idx_catalog_loans_waiting",
    "idx_fee_payments_user",
    "idx_fee_payment_loans_loan",
)


def verify_postgres(target_dsn: str, *, sqlite_path: Path | None = None, shared_dsn: str | None = None) -> dict:
    if sqlite_path is not None and shared_dsn is not None:
        raise ValueError("Choose at most one source (--sqlite or --shared)")

    schema = source_schema()
    errors: list[str] = []
    report: dict = {
        "recorded_at": datetime.now(UTC).isoformat(),
        "expected_revision": EXPECTED_REVISION,
        "ok": False,
        "errors": errors,
        "tables": {},
    }

    with psycopg.connect(validate(target_dsn), connect_timeout=8) as pg:
        pg.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        pg.execute("SET LOCAL search_path TO uth_library, pg_temp")
        pg.execute("SET LOCAL TIME ZONE 'UTC'")

        revisions = [r[0] for r in pg.execute("SELECT version_num FROM alembic_version").fetchall()]
        report["revisions"] = revisions
        if revisions != [EXPECTED_REVISION]:
            errors.append(f"Expected revision {EXPECTED_REVISION}, got {revisions}")

        has_trgm = pg.execute("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'").fetchone() is not None
        report["pg_trgm"] = has_trgm
        if not has_trgm:
            errors.append("Missing pg_trgm extension")

        existing_indexes = {
            r[0]
            for r in pg.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'uth_library'"
            ).fetchall()
        }
        missing_indexes = sorted(set(REQUIRED_INDEXES) - existing_indexes)
        report["missing_indexes"] = missing_indexes
        if missing_indexes:
            errors.append(f"Missing indexes: {', '.join(missing_indexes)}")

        book_drift = pg.execute(
            """
            SELECT count(*) FROM books b
            FULL OUTER JOIN book_search bs ON bs.book_id = b.id
            WHERE b.id IS NULL OR bs.book_id IS NULL OR b.published <> bs.published OR b.kind <> bs.kind
            """
        ).fetchone()[0]
        knowledge_drift = pg.execute(
            """
            SELECT count(*) FROM knowledge k
            FULL OUTER JOIN knowledge_search ks ON ks.knowledge_id = k.id
            WHERE k.id IS NULL OR ks.knowledge_id IS NULL OR k.published <> ks.published
            """
        ).fetchone()[0]
        report["search_drift"] = {"books": int(book_drift), "knowledge": int(knowledge_drift)}
        if book_drift:
            errors.append(f"book_search drift: {book_drift} row(s)")
        if knowledge_drift:
            errors.append(f"knowledge_search drift: {knowledge_drift} row(s)")

        overbooked = pg.execute(
            """
            SELECT s.book_id, s.total_copies, count(l.id) AS active_loans
            FROM catalog_stock s
            JOIN catalog_loans l ON l.book_id = s.book_id AND l.status IN ('reserved', 'checked_out')
            GROUP BY s.book_id, s.total_copies
            HAVING count(l.id) > s.total_copies
            ORDER BY s.book_id
            LIMIT 20
            """
        ).fetchall()
        report["overbooked_books"] = [
            {"book_id": int(r[0]), "total_copies": int(r[1]), "active_loans": int(r[2])}
            for r in overbooked
        ]
        if overbooked:
            errors.append(f"Overbooked catalog stock on {len(overbooked)} book(s)")

        sequence_issues = []
        for name, columns in sorted(schema.items()):
            table = sql.Identifier("uth_library", name)
            count = int(pg.execute(sql.SQL("SELECT count(*) FROM {}").format(table)).fetchone()[0])
            report["tables"][name] = {"postgres_rows": count}
            if "id" in columns:
                seq_row = pg.execute(
                    "SELECT n.nspname, c.relname FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE c.oid = pg_get_serial_sequence(%s, 'id')::regclass",
                    (f"uth_library.{name}",),
                ).fetchone()
                max_id = int(pg.execute(sql.SQL("SELECT coalesce(max(id), 0) FROM {}").format(table)).fetchone()[0])
                if seq_row:
                    seq_ident = sql.Identifier(seq_row[0], seq_row[1])
                    last_val, is_called = pg.execute(
                        sql.SQL("SELECT last_value, is_called FROM {}").format(seq_ident)
                    ).fetchone()
                    effective = int(last_val) if is_called else 0
                    if effective < max_id:
                        sequence_issues.append({"table": name, "max_id": max_id, "sequence": effective})
        report["sequence_issues"] = sequence_issues
        if sequence_issues:
            errors.append(f"Sequences behind max(id): {sequence_issues}")

        report["outbox"] = outbox_stats(pg)

        if sqlite_path is not None or shared_dsn is not None:
            source_ctx = (
                sqlite_snapshot(sqlite_path, schema)
                if sqlite_path is not None
                else shared_snapshot(shared_dsn, schema)
            )
            with source_ctx as (rows_fn, _):
                for name, columns in sorted(schema.items()):
                    types = dict(
                        pg.execute(
                            "SELECT column_name, data_type FROM information_schema.columns "
                            "WHERE table_schema = 'uth_library' AND table_name = %s",
                            (name,),
                        ).fetchall()
                    )
                    kinds = [types[col] for col in columns]
                    expected = Counter()
                    for raw in rows_fn(name):
                        if name == "meta" and raw[0].startswith("vector_sync:"):
                            continue
                        converted = [convert(v, kind) for v, kind in zip(raw, kinds, strict=True)]
                        expected[digest(converted)] += 1
                    src_total = expected.total()
                    table = sql.Identifier("uth_library", name)
                    fields = sql.SQL(",").join(map(sql.Identifier, columns))
                    extra = 0
                    with pg.cursor(name="verify_cursor") as cursor:
                        cursor.itersize = 1000
                        cursor.execute(sql.SQL("SELECT {} FROM {}").format(fields, table))
                        for row in cursor:
                            key = digest(row)
                            if expected[key]:
                                expected[key] -= 1
                            else:
                                extra += 1
                    missing = expected.total()
                    report["tables"][name].update(
                        source_rows=src_total, missing=missing, extra=extra, match=(missing == 0 and extra == 0)
                    )
                    if missing or extra:
                        errors.append(f"Table {name} mismatch: missing={missing}, extra={extra}")

    report["ok"] = not errors
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", help="PostgreSQL DSN (defaults to UTH_MIGRATION_TARGET or UTH_POSTGRES_URL)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--sqlite", type=Path, help="Optional SQLite v4 source snapshot to compare row-by-row")
    source.add_argument("--shared", action="store_true", help="Optional HA uth_sync source (reads UTH_DATABASE_URL)")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    target = args.target or os.getenv("UTH_MIGRATION_TARGET") or os.getenv("UTH_POSTGRES_URL")
    if not target:
        parser.error("Set --target, UTH_MIGRATION_TARGET, or UTH_POSTGRES_URL")
    shared_dsn = os.environ["UTH_DATABASE_URL"] if args.shared else None

    report = verify_postgres(target, sqlite_path=args.sqlite, shared_dsn=shared_dsn)
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
