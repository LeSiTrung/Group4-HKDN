"""Runs the suite on PostgreSQL 16, the database the library uses.

With UTH_TEST_PG set to a disposable server, every application or Store that a test builds gets a database of its own there,
dropped when the test ends. Tests marked `own_database` prepare one themselves or check the tools that read a SQLite file.
Statements written by the tests may keep SQLite's 0/1 for a flag; statements of the application reach PostgreSQL unchanged.
"""
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = str(ROOT / 'tests') + os.sep
SERVER = os.getenv('UTH_TEST_PG')
OWN_DATABASE = {f'test_{name}.py' for name in (
    'candidate_snapshot', 'catalog_quality_audit', 'defense', 'demo_data', 'dspace_catalog', 'dspace_reconcile',
    'dspace_scheduled_refresh', 'everyday_questions', 'faq_desk', 'fts5_catalog', 'opac_catalog', 'opac_marc_enrichment',
    'postgres_migration', 'postgres_search_and_outbox', 'shared', 'storage', 'vector_evaluation')}


def from_a_test(depth=2):
    return sys._getframe(depth).f_code.co_filename.startswith(TESTS)


if SERVER:
    os.environ.setdefault('UTH_POSTGRES_POOL_MIN', '0')
    sys.path[:0] = [str(ROOT), str(ROOT / 'backend')]
    import psycopg
    from app import main
    from app.database import connection, postgres
    from app.services.catalog import seed_books
    from app.services.knowledge import seed
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from scripts.migrate_to_postgres import migrate

    SqliteStore, build_app, open_store = connection.Store, main.create_app, postgres.PostgresStore.__init__
    current = {'own': False, 'scope': 'session'}
    names, seeded, templates, flags = {}, set(), {}, set()
    stores, databases = defaultdict(list), defaultdict(list)
    server = psycopg.connect(SERVER, autocommit=True)

    def fill(connect):
        seed(connect, ROOT / 'data/faq/library.json')
        seed_books(connect, ROOT / 'data/faq/catalog.json')

    def template(filled):
        if filled not in templates:
            name = f'suite_{os.getpid()}_{"filled" if filled else "empty"}'
            with TemporaryDirectory() as folder:
                source = SqliteStore(Path(folder) / 'source.sqlite3')
                if filled:
                    fill(source.connect)
                server.execute(f'DROP DATABASE IF EXISTS {name}')
                server.execute(f'CREATE DATABASE {name}')
                migrate(make_conninfo(SERVER, dbname=name), sqlite_path=source.path)
            templates[filled] = name
        return templates[filled]

    def database(path, filled):
        """The database standing in for the SQLite file at `path`, so an application restarted there finds its data."""
        path = str(Path(path).resolve())
        if path not in names:
            name = 'test_' + uuid4().hex
            server.execute(f'CREATE DATABASE {name} TEMPLATE {template(filled)} STRATEGY FILE_COPY')
            names[path] = name
            databases[current['scope']].append(path)
            if filled:
                seeded.add(name)
        return make_conninfo(SERVER, dbname=names[path])

    def open_and_track(self, dsn, **options):
        open_store(self, dsn, **options)
        stores[current['scope']].append(self)

    class Store(SqliteStore):
        def __new__(cls, path):
            if current['own'] or not from_a_test():
                return SqliteStore(path)
            return postgres.PostgresStore(database(path, filled=False))

    def create_app(data_dir=None, testing=False, **options):
        mine = testing and data_dir is not None and from_a_test() and not current['own']
        if mine and not options.get('shared_url') and not options.get('postgres_url') and os.getenv('UTH_DEFENSE_DEMO') != '1':
            options['postgres_url'] = dsn = database(Path(data_dir) / 'library.sqlite3', filled=True)
            name = conninfo_to_dict(dsn)['dbname']
            if name not in seeded:  # the test put its own records there first
                seeded.add(name)
                fill(postgres.PostgresStore(dsn).connect)
        return build_app(data_dir, testing, **options)

    connection.Store, main.create_app, postgres.PostgresStore.__init__ = Store, create_app, open_and_track

    def drop(scope):
        for store in stores.pop(scope, ()):
            store.close()
        for path in databases.pop(scope, ()):
            server.execute(f'DROP DATABASE IF EXISTS {names.pop(path)} WITH (FORCE)')

    def parts(text):
        """Splits a list of SQL values at its own commas, not at those inside brackets or quotes."""
        found, depth, quoted = [''], 0, False
        for char in text:
            quoted ^= char == "'"
            depth += (not quoted) * ((char == '(') - (char == ')'))
            if char == ',' and not depth and not quoted:
                found.append('')
            else:
                found[-1] += char
        return found

    def with_flags(query, params):
        """0/1 for a flag, as the tests write it, becomes FALSE/TRUE."""
        if not flags:
            with psycopg.connect(make_conninfo(SERVER, dbname=template(True))) as db:
                flags.update(row[0] for row in db.execute("SELECT column_name FROM information_schema.columns "
                                                          "WHERE table_schema='uth_library' AND data_type='boolean'"))
        params, word = list(params), {'0': 'FALSE', '1': 'TRUE'}

        def bind(index):
            if index < len(params) and params[index] in (0, 1):
                params[index] = bool(params[index])

        for match in re.finditer(r'\b(\w+)\s*(?:=|<>|!=)\s*\?', query):
            if match[1] in flags:
                bind(query.count('?', 0, match.end()) - 1)
        head = re.match(r'(\s*INSERT(?: OR \w+)? INTO \w+\s*\(([^)]*)\)\s*VALUES\s*)(\(.*)', query, re.DOTALL | re.IGNORECASE)
        if head:
            columns, seen, rows = [name.strip() for name in head[2].split(',')], 0, []
            for row in parts(head[3]):
                body = re.match(r'(\s*\()(.*)(\).*)$', row, re.DOTALL)
                values = parts(body[2]) if body else []
                if len(values) == len(columns):
                    for place, name in enumerate(columns):
                        value = values[place].strip()
                        if name in flags and value == '?':
                            bind(seen + sum(other.count('?') for other in values[:place]))
                        elif name in flags:
                            values[place] = word.get(value, values[place])
                    row = body[1] + ','.join(values) + body[3]
                seen += row.count('?')
                rows.append(row)
            query = head[1] + ','.join(rows)
        query = re.sub(r'\b(\w+)(\s*(?:=|<>|!=)\s*)([01])\b',
                       lambda match: match[1] + match[2] + word[match[3]] if match[1] in flags else match[0], query)
        return query, tuple(params)

    class Session(postgres.PostgresSession):
        """What the application gets, plus the three habits of sqlite3 that the tests rely on."""
        watch = None

        def execute(self, query, params=()):
            if from_a_test() and not isinstance(params, dict):
                query, params = with_flags(query, params)
            if self.watch:
                self.watch(query)
            cursor = super().execute(query, params)
            into = re.match(r'\s*INSERT INTO (\w+)', query, re.IGNORECASE)
            if into and cursor is not None:
                cursor.table = into[1]
            return cursor

        def executemany(self, query, rows):
            if from_a_test():
                rows = [with_flags(query, row) for row in rows]
                query, rows = rows[0][0] if rows else query, [params for _, params in rows]
            return super().executemany(query, rows)

        def commit(self):
            assert from_a_test(), 'The application commits by leaving the connection'
            self.connection.execute('COMMIT')
            self.connection.execute('BEGIN')

        def set_trace_callback(self, watch):
            self.watch = watch

    def last_row(self):
        assert from_a_test(), 'PostgreSQL has no lastrowid'
        return self._cursor.connection.execute('SELECT currval(pg_get_serial_sequence(%s, %s))', (self.table, 'id')).fetchone()[0]

    postgres.PostgresSession, postgres._PipelinedCursor.lastrowid = Session, property(last_row)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(item):
        current.update(own=item.get_closest_marker('own_database') is not None, scope='function')
        yield
        drop('function')

    @pytest.hookimpl(hookwrapper=True)
    def pytest_fixture_setup(fixturedef):
        before, current['scope'] = current['scope'], 'function' if fixturedef.scope == 'function' else 'session'
        yield
        current['scope'] = before

    def pytest_collection_modifyitems(config, items):
        """Tests written for both engines run on the one in use."""
        other = [item for item in items if 'sqlite' in getattr(getattr(item, 'callspec', None), 'params', {}).values()]
        config.hook.pytest_deselected(items=other)
        items[:] = [item for item in items if item not in set(other)]
        for item in items:
            if item.path.name in OWN_DATABASE:
                item.add_marker('own_database')

    def pytest_unconfigure():
        for scope in (*stores, *databases):
            drop(scope)
        for name in templates.values():
            server.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
        server.close()
