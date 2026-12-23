"""Every application and store that a test opens gets a PostgreSQL database of its own, dropped when the test ends.

UTH_TEST_PG names the disposable PostgreSQL 16 server, for example postgresql://postgres:test@127.0.0.1:5432/postgres.
"""
import os
import sys
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend'), str(ROOT / 'scripts')]

import app.main
import psycopg
from app.database import postgres
from app.database.setup import upgrade
from app.services.catalog import seed_books
from app.services.knowledge import seed
from psycopg.conninfo import conninfo_to_dict, make_conninfo

SERVER = os.getenv('UTH_TEST_PG') or pytest.exit('Set UTH_TEST_PG to a disposable PostgreSQL 16 server.', 2)
TESTS = str(ROOT / 'tests') + os.sep
os.environ.setdefault('UTH_POSTGRES_POOL_MIN', '0')

build_app, open_store = app.main.create_app, postgres.PostgresStore.__init__
server = psycopg.connect(SERVER, autocommit=True)
scope = 'session'
names, filled, templates = {}, set(), {}
stores, databases = defaultdict(list), defaultdict(list)


def fill(connect):
    seed(connect, ROOT / 'data/faq/library.json')
    seed_books(connect, ROOT / 'data/faq/catalog.json')


def template(with_samples):
    if with_samples not in templates:
        name = f'suite_{os.getpid()}_{"filled" if with_samples else "empty"}'
        server.execute(f'DROP DATABASE IF EXISTS {name}')
        server.execute(f'CREATE DATABASE {name}')
        upgrade(make_conninfo(SERVER, dbname=name))
        if with_samples:
            store = postgres.PostgresStore(make_conninfo(SERVER, dbname=name))
            fill(store.connect)
            store.close()
        templates[with_samples] = name
    return templates[with_samples]


def database(path, with_samples):
    """The database that belongs to a folder of the test, so an application restarted there finds its data."""
    path = str(Path(path).resolve())
    if path not in names:
        name = 'test_' + uuid4().hex
        server.execute(f'CREATE DATABASE {name} TEMPLATE {template(with_samples)} STRATEGY FILE_COPY')
        names[path] = name
        databases[scope].append(path)
        if with_samples:
            filled.add(name)
    return make_conninfo(SERVER, dbname=names[path])


def open_and_track(self, dsn, **options):
    open_store(self, dsn, **options)
    stores[scope].append(self)


def create_app(data_dir=None, testing=False, **options):
    if data_dir is not None and 'postgres_url' not in options and not os.getenv('UTH_POSTGRES_URL'):
        options['postgres_url'] = dsn = database(data_dir, with_samples=True)
        name = conninfo_to_dict(dsn)['dbname']
        if name not in filled:  # the test put its own records there first
            filled.add(name)
            fill(postgres.PostgresStore(dsn).connect)
    return build_app(data_dir, testing, **options)


app.main.create_app, postgres.PostgresStore.__init__ = create_app, open_and_track


def drop(which):
    for store in stores.pop(which, ()):
        store.close()
    for path in databases.pop(which, ()):
        server.execute(f'DROP DATABASE IF EXISTS {names.pop(path)} WITH (FORCE)')


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item):
    global scope
    scope = 'function'
    yield
    drop('function')


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef):
    global scope
    before, scope = scope, 'function' if fixturedef.scope == 'function' else 'session'
    yield
    scope = before


def pytest_unconfigure():
    for which in (*stores, *databases):
        drop(which)
    for name in templates.values():
        server.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
    server.close()
