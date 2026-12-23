"""Disposable library database for local benchmark and evaluation scripts."""
import os
import sys
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


@contextmanager
def postgres_fixture(*, samples=True):
    """The connection string of a new library on UTH_TEST_PG, dropped afterwards. It starts with the sample FAQ and books."""
    from app.database.postgres import PostgresStore
    from app.database.setup import upgrade
    from app.services.catalog import seed_books
    from app.services.knowledge import seed

    server = os.getenv("UTH_TEST_PG")
    if not server:
        raise SystemExit("Set UTH_TEST_PG to a disposable PostgreSQL 16 server, for example "
                         "postgresql://postgres:test@127.0.0.1:55432/postgres")
    name = "qa_" + uuid4().hex
    dsn = make_conninfo(server, dbname=name)
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute("CREATE DATABASE " + name)
        try:
            upgrade(dsn)
            if samples:
                with closing(PostgresStore(dsn, min_size=1, max_size=1)) as store:
                    seed(store.connect, ROOT / "data/faq/library.json")
                    seed_books(store.connect, ROOT / "data/faq/catalog.json")
            yield dsn
        finally:
            admin.execute("DROP DATABASE " + name + " WITH (FORCE)")
