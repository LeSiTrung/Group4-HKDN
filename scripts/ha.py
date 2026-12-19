"""Offline migration, consistency verification and portable snapshots."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.shared import SharedStore, initialize, tables


def verify(source, db):
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as original:
        original.execute("BEGIN")
        schema = tables(db)
        if {k: set(v) for k, v in tables(original).items()} != {
            k: set(v) for k, v in schema.items()
        }:
            raise ValueError("Schema mismatch")
        for name, fields in schema.items():
            where = "WHERE key NOT LIKE 'vector_sync:%'" if name == "meta" else ""
            columns = ",".join(f'"{col}"' for col in fields)
            sql = f'SELECT rowid,{columns} FROM "{name}" {where} ORDER BY rowid'

            for left, right in zip_longest(original.execute(sql), db.execute(sql)):
                if right is None or left != tuple(right):
                    raise ValueError(f"Different records in {name}")
        if dict(original.execute("SELECT * FROM sqlite_sequence")) != dict(
            db.execute("SELECT * FROM sqlite_sequence")
        ):
            raise ValueError("Sequence mismatch")


def snapshot(db, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(path)) as out:
            db.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
            out.execute("DROP TABLE _ha_cursor")
            out.execute("DELETE FROM sessions")
            out.execute("DELETE FROM channel_tokens")
            out.execute("UPDATE study_mail SET challenge=NULL, issued=0, attempts=0")
            out.commit()
            out.execute("VACUUM")
            if (
                out.execute("PRAGMA quick_check").fetchone() != ("ok",)
                or out.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Invalid snapshot")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ["init", "verify"]:
        commands.add_parser(name).add_argument("--source", type=Path, required=True)
    commands.add_parser("snapshot").add_argument("--output", type=Path, required=True)
    commands.add_parser("status")
    args = parser.parse_args()
    dsn = os.environ.get("UTH_DATABASE_URL", "").strip()
    if not dsn:
        if os.environ.get("UTH_POSTGRES_URL", "").strip():
            parser.error(
                "scripts/ha.py manages legacy uth_sync HA (UTH_DATABASE_URL). "
                "For direct PostgreSQL (uth_library), use scripts/verify_postgres_migration.py "
                "or scripts/export_postgres_snapshot.py."
            )
        parser.error("Missing UTH_DATABASE_URL")
    if args.command == "init":
        cluster, counts = initialize(dsn, args.source)
        print(json.dumps({"cluster": cluster, "counts": counts}))
    with TemporaryDirectory() as folder:
        store = SharedStore(folder, dsn, "instabox")
        try:
            with store.connect() as db:
                if args.command in ("init", "verify"):
                    verify(args.source, db)
                    print("Verified all replicated rows and sequences")
                if args.command == "snapshot":
                    snapshot(db, args.output)
                    print("Verified snapshot without sessions")
            print(json.dumps(dict(cluster=store.cluster, **store.status())))
        finally:
            store.close()


if __name__ == "__main__":
    main()
