"""What tests below the application need from PostgreSQL."""
import conftest
import psycopg
from app.database import postgres


def Store(folder):
    """A store on an empty library that belongs to `folder`. An application started in that folder shares it."""
    return postgres.PostgresStore(conftest.database(folder, with_samples=False))


def contents(store):
    """A fingerprint of the catalogue, to show that a run wrote nothing."""
    with store.connect() as db:
        return [tuple(db.execute(f"SELECT count(*),md5(string_agg(t::text,'|' ORDER BY t::text)) FROM {table} t").fetchone())
                for table in ('books', 'book_dspace_sync', 'audit')]


def finish(queue, key, timeout=15):
    """Wait for a preview. A job that is no longer held in memory has already been saved."""
    job = queue.jobs.get(key)
    if job:
        job['future'].result(timeout=timeout)


def add(dsn, statements):
    """Records with chosen ids; the next record without one continues after them. Nothing waits to be indexed."""
    with psycopg.connect(dsn) as pg:
        pg.execute('SET search_path TO uth_library')
        pg.execute(statements)
        for table in ('users', 'books', 'conversations', 'messages', 'catalog_loans'):
            pg.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'), max(id)) FROM {table} HAVING max(id) IS NOT NULL")
        pg.execute('TRUNCATE vector_outbox')


def watch(monkeypatch):
    """The statements sent to PostgreSQL from now on, with `?` still in place."""
    seen, translate = [], postgres._translate_sql

    def record(query, params):
        seen.append(query)
        return translate(query, params)

    monkeypatch.setattr(postgres, '_translate_sql', record)
    return seen
