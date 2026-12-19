"""Disposable relational database for local benchmark and evaluation scripts."""
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo


@contextmanager
def postgres_fixture(directory):
    from app.database.connection import Store
    from app.services.catalog import seed_books
    from app.services.knowledge import seed
    from migrate_to_postgres import migrate

    master = os.getenv("UTH_TEST_PG")
    if not master:
        raise ValueError("--postgres requires UTH_TEST_PG for disposable databases")
    name = "qa_" + uuid4().hex
    dsn = make_conninfo(master, dbname=name)
    data = Path(__file__).resolve().parents[1] / "data/faq"
    source = Store(Path(directory) / "seed.sqlite3")
    seed(source.connect, data / "library.json")
    seed_books(source.connect, data / "catalog.json")
    with psycopg.connect(master, autocommit=True) as admin:
        admin.execute("CREATE DATABASE " + name)
        try:
            migrate(dsn, sqlite_path=source.path)
            yield dsn
        finally:
            admin.execute("DROP DATABASE " + name + " WITH (FORCE)")
