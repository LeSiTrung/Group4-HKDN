"""Import a consistent snapshot into a NEW uth_library schema, atomically.

Set UTH_MIGRATION_TARGET to a staging PostgreSQL DSN. Use --sqlite FILE or
--shared (reads UTH_DATABASE_URL). Add --dry-run to roll back after verification.
No application settings or source rows are modified.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from graphlib import TopologicalSorter
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.database.connection import SCHEMA_VERSION, Store
from app.database.shared import layout, tables, validate


def source_schema():
    with (
        TemporaryDirectory() as folder,
        Store(Path(folder) / "template.db").connect() as template,
    ):
        template.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
        return tables(template)


@contextmanager
def sqlite_snapshot(path, schema):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='_ha_cursor'").fetchone():
            raise ValueError("Use --shared for HA. Local projections may be stale.")
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Unsupported SQLite schema version")
        if (
            db.execute("PRAGMA quick_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("SQLite integrity check failed")
        actual = tables(db)
        actual.setdefault("meta", schema["meta"])
        if {k: set(v) for k, v in actual.items()} != {
            k: set(v) for k, v in schema.items()
        }:
            raise ValueError("Unexpected source tables or columns")
        has_meta = db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='meta'"
        ).fetchone()

        def rows(name):
            if name == "meta" and not has_meta:
                return ()
            columns = ",".join(f'"{col}"' for col in schema[name])
            return db.execute(f'SELECT {columns} FROM "{name}"')

        yield rows, dict(db.execute("SELECT name,seq FROM sqlite_sequence"))


@contextmanager
def shared_snapshot(dsn, schema):
    with psycopg.connect(validate(dsn), connect_timeout=8) as pg:
        pg.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        head = pg.execute("SELECT layout,sequences FROM uth_sync.head").fetchone()
        if not head or head[0] != layout(schema):
            raise ValueError("Unexpected HA schema")
        entities = pg.execute(
            "SELECT DISTINCT entity FROM uth_sync.records WHERE payload IS NOT NULL"
        )
        if any(name not in schema for (name,) in entities):
            raise ValueError("Unknown HA entity")

        def rows(name):
            with pg.cursor(name="source_rows") as cursor:
                cursor.itersize = 1000
                cursor.execute(
                    "SELECT payload FROM uth_sync.records WHERE entity=%s AND payload IS NOT NULL",
                    (name,),
                )
                for (payload,) in cursor:
                    yield json.loads(payload)

        yield rows, head[1]


def convert(value, kind):
    if value is None:
        return None
    if kind == "boolean":
        if value not in (0, 1):
            raise ValueError("Expected SQLite flag 0 or 1")
        return bool(value)
    if kind == "jsonb":
        data = json.loads(value)
        if not isinstance(data, list):
            raise ValueError("Expected JSON array")
        return data
    if kind == "timestamp with time zone":
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone(UTC)
    return value


def digest(row):
    data = json.dumps(list(row), sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(data.encode()).digest()


def copy_table(pg, name, columns, rows, sequences):
    types = dict(
        pg.execute(
            "SELECT column_name,data_type FROM information_schema.columns "
            "WHERE table_schema='uth_library' AND table_name=%s",
            (name,),
        )
    )
    if set(types) != set(columns):
        raise ValueError(f"Target layout differs for {name}")
    kinds = [types[col] for col in columns]
    table = sql.Identifier("uth_library", name)
    fields = sql.SQL(",").join(map(sql.Identifier, columns))
    expected = Counter()
    with pg.cursor().copy(
        sql.SQL("COPY {} ({}) FROM STDIN").format(table, fields)
    ) as stream:
        for raw in rows:
            if name == "meta" and raw[0].startswith("vector_sync:"):
                continue
            row = [convert(v, kind) for v, kind in zip(raw, kinds, strict=True)]
            expected[digest(row)] += 1
            stream.write_row(
                [
                    Jsonb(v) if kind == "jsonb" and v is not None else v
                    for v, kind in zip(row, kinds)
                ]
            )
    count = expected.total()
    with pg.cursor(name="verified_rows") as cursor:
        cursor.itersize = 1000
        cursor.execute(sql.SQL("SELECT {} FROM {}").format(fields, table))
        for row in cursor:
            key = digest(row)
            if not expected[key]:
                raise ValueError(f"Unexpected row in {name}")
            expected[key] -= 1
    if expected.total():
        raise ValueError(f"Missing rows in {name}")
    if "id" in columns:
        maximum = pg.execute(
            sql.SQL("SELECT max(id) FROM {}").format(table)
        ).fetchone()[0]
        last = max(0, maximum or 0, sequences.get(name, 0))
        pg.execute(
            "SELECT setval(pg_get_serial_sequence(%s,'id'),%s,%s)",
            (f"uth_library.{name}", last or 1, last > 0),
        )
    return count


@contextmanager
def migration_transaction(target, *, create, dry_run):
    engine = create_engine(
        "postgresql+psycopg://",
        poolclass=NullPool,
        creator=lambda: psycopg.connect(validate(target), connect_timeout=8),
    )
    with engine.begin() as connection:
        if create:
            connection.exec_driver_sql("CREATE SCHEMA uth_library")
            connection.exec_driver_sql("REVOKE ALL ON SCHEMA uth_library FROM PUBLIC")
        else:
            connection.exec_driver_sql(
                "LOCK TABLE uth_library.alembic_version IN EXCLUSIVE MODE"
            )
        connection.exec_driver_sql("SET LOCAL search_path TO uth_library, pg_temp")
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        config = Config()
        config.set_main_option(
            "script_location", str(BACKEND / "app/database/migrations")
        )
        config.attributes["connection"] = connection
        yield config, connection.connection.driver_connection
        if dry_run:
            connection.rollback()


def migrate(target, *, sqlite_path=None, shared_dsn=None, dry_run=False):
    if (sqlite_path is None) == (shared_dsn is None):
        raise ValueError("Select exactly one snapshot source")
    schema = source_schema()
    snapshot = (
        sqlite_snapshot(sqlite_path, schema)
        if sqlite_path is not None
        else shared_snapshot(shared_dsn, schema)
    )
    with (
        snapshot as (rows, sequences),
        migration_transaction(target, create=True, dry_run=dry_run) as (config, pg),
    ):
        command.upgrade(config, "0001_library")
        dependencies = TopologicalSorter()
        for child, parent in pg.execute("""
            SELECT t.relname, p.relname
            FROM pg_class t
            LEFT JOIN pg_constraint fk ON fk.conrelid=t.oid AND fk.contype='f'
            LEFT JOIN pg_class p ON p.oid=fk.confrelid
            WHERE t.relnamespace='uth_library'::regnamespace
              AND t.relkind='r' AND t.relname <> 'alembic_version'
            ORDER BY t.relname
        """):
            dependencies.add(child)
            if parent:
                dependencies.add(child, parent)
        names = list(dependencies.static_order())
        if set(names) != set(schema):
            raise ValueError("Target table inventory differs")
        counts = {
            name: copy_table(pg, name, schema[name], rows(name), sequences)
            for name in names
        }
        command.upgrade(config, "head")
        return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sqlite", type=Path)
    source.add_argument("--shared", action="store_true")
    source.add_argument(
        "--upgrade",
        action="store_true",
        help="Upgrade an existing relational schema without importing data",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.upgrade:
        with migration_transaction(
            os.environ["UTH_MIGRATION_TARGET"], create=False, dry_run=args.dry_run
        ) as (config, _):
            command.upgrade(config, "head")
        print(json.dumps({"dry_run": args.dry_run, "upgrade": "head"}))
        return
    counts = migrate(
        os.environ["UTH_MIGRATION_TARGET"],
        sqlite_path=args.sqlite,
        shared_dsn=os.environ["UTH_DATABASE_URL"] if args.shared else None,
        dry_run=args.dry_run,
    )
    print(json.dumps({"dry_run": args.dry_run, "verified_rows": counts}))


if __name__ == "__main__":
    main()
