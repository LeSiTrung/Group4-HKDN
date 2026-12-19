"""PostgreSQL canonical row store with a disposable, versioned SQLite FTS projection.

Only PostgreSQL acknowledges writes. A stale writer must roll back and re-read;
never replay a request that may already have committed.
"""

import hashlib
import ipaddress
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import ConnectionPool, PoolTimeout

from .connection import SCHEMA_VERSION, Store

DDL = """
CREATE SCHEMA uth_sync;
REVOKE ALL ON SCHEMA uth_sync FROM PUBLIC;
CREATE TABLE uth_sync.head(
 single boolean PRIMARY KEY DEFAULT true CHECK(single),
 cluster uuid NOT NULL, layout text NOT NULL, revision bigint NOT NULL,
 sequences jsonb NOT NULL);
CREATE TABLE uth_sync.records(
 entity text NOT NULL, rid bigint NOT NULL, payload bytea,
 revision bigint NOT NULL, PRIMARY KEY(entity,rid));
CREATE INDEX changed_records ON uth_sync.records(revision);
CREATE TABLE uth_sync.nodes(
 name text PRIMARY KEY, revision bigint NOT NULL, seen timestamptz NOT NULL);
CREATE TABLE uth_sync.previews(
 id text PRIMARY KEY, owner text NOT NULL, target text NOT NULL,
 deadline double precision NOT NULL, record bytea NOT NULL,
 worker text NOT NULL, lease timestamptz);
CREATE INDEX preview_owner ON uth_sync.previews(owner);
"""


class Conflict(Exception):
    """The application must not retry a stale transaction automatically."""


class Unavailable(sqlite3.OperationalError):
    pass


def _is_loopback_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def _is_loopback_host(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized == "localhost":
        return True
    return _is_loopback_ip(normalized)


def _is_supabase_pooler_host(value: str) -> bool:
    normalized = value.strip().lower()
    return (
        normalized.endswith(".pooler.supabase.com")
        and len(normalized) > len(".pooler.supabase.com")
    )


def validate(dsn):
    if not isinstance(dsn, str) or not dsn.strip():
        raise ValueError("Invalid PostgreSQL connection string")
    info = None
    try:
        info = conninfo_to_dict(dsn)
    except (psycopg.Error, ValueError, TypeError):
        info = None
    if info is None:
        raise ValueError("Invalid PostgreSQL connection string")

    raw_host = info.get("host")
    raw_hostaddr = info.get("hostaddr")
    hosts = [part.strip() for part in str(raw_host).split(",")] if raw_host is not None else []
    hostaddrs = [part.strip() for part in str(raw_hostaddr).split(",")] if raw_hostaddr is not None else []

    if any(_is_supabase_pooler_host(host) for host in hosts):
        if not hosts or not all(_is_supabase_pooler_host(host) for host in hosts):
            raise ValueError("Mixed Supabase and non-Supabase PostgreSQL hosts are not allowed")
        if any(addr for addr in hostaddrs):
            raise ValueError("Supabase pooler DSN must not override hostaddr")
        ca = Path(__file__).resolve().with_name("prod-ca-2021.crt")
        if not ca.is_file():
            raise ValueError("Missing Supabase CA certificate")
        rewritten = None
        try:
            rewritten = make_conninfo(dsn, sslmode="verify-full", sslrootcert=str(ca))
        except (psycopg.Error, ValueError, TypeError):
            rewritten = None
        if rewritten is None:
            raise ValueError("Invalid PostgreSQL connection string")
        return rewritten

    has_target = bool(hosts or hostaddrs)
    hosts_all_loopback = (not hosts) or all(bool(h) and _is_loopback_host(h) for h in hosts)
    addrs_all_loopback = all(
        _is_loopback_ip(addr) for addr in hostaddrs if addr
    ) and (bool(hosts) or all(bool(addr) for addr in hostaddrs))
    is_local = has_target and not info.get("service") and hosts_all_loopback and addrs_all_loopback

    if not is_local and info.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise ValueError("Remote PostgreSQL requires TLS")
    return dsn


def tables(db):
    return {
        name: [r[1] for r in db.execute(f'PRAGMA table_info("{name}")')]
        for (name,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        if not name.startswith(("sqlite_", "books_fts", "_ha_"))
        and name != "catalog_revision"
    }


def layout(schema):
    return hashlib.sha256(
        json.dumps([SCHEMA_VERSION, schema], sort_keys=True).encode()
    ).hexdigest()


def encode(row):
    return json.dumps(list(row), ensure_ascii=False, separators=(",", ":")).encode()


def sequences(db):
    return json.dumps(dict(db.execute("SELECT name,seq FROM sqlite_sequence")))


def initialize(dsn, source):
    """One-shot import into an unused namespace. Never mutate the source."""
    from contextlib import closing

    with closing(
        sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute("BEGIN")
        if (
            db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
            or db.execute("PRAGMA quick_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Invalid or unsupported source database")
        with (
            TemporaryDirectory() as temp,
            Store(Path(temp) / "layout.db").connect() as template,
        ):
            template.execute(
                "CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            schema = tables(template)
        if {k: set(v) for k, v in schema.items()} != {
            k: set(v) for k, v in tables(db).items()
        }:
            raise ValueError("Unexpected source layout")
        cluster = uuid4()
        counts = {}
        with psycopg.connect(validate(dsn), connect_timeout=8) as pg:
            pg.execute(DDL)
            pg.execute(
                "INSERT INTO uth_sync.head(cluster,layout,revision,sequences) VALUES (%s,%s,1,%s)",
                (cluster, layout(schema), sequences(db)),
            )
            with pg.cursor().copy(
                "COPY uth_sync.records(entity,rid,payload,revision) FROM STDIN"
            ) as stream:
                for name in schema:
                    if not name.isidentifier():
                        raise ValueError("Invalid table identifier")
                    counts[name] = 0
                    columns = ",".join(f'"{col}"' for col in schema[name])
                    for row in db.execute(f'SELECT rowid,{columns} FROM "{name}"'):
                        if name == "meta" and row[1].startswith("vector_sync:"):
                            continue
                        stream.write_row((name, row[0], encode(row[1:]), 1))
                        counts[name] += 1
            actual = dict(
                pg.execute(
                    "SELECT entity,count(*) FROM uth_sync.records GROUP BY entity"
                )
            )
            if any(actual.get(k, 0) != v for k, v in counts.items()):
                raise ValueError("Incomplete migration")
        return str(cluster), counts


def _check_connection(pg):
    # A checkout ping is a separate network round trip. Each use still queries
    # PostgreSQL for the current revision, and no failed write is ever retried.
    if monotonic() >= getattr(pg, '_uth_next_ping', 0):
        ConnectionPool.check_connection(pg)
        pg._uth_next_ping = monotonic() + 5


class SharedStore:
    def __init__(self, directory, dsn, node):
        if node not in ("laptop", "instabox"):
            raise ValueError("Set UTH_NODE to laptop or instabox")
        self.node = node
        if (Path(directory) / "library.sqlite3").exists():
            raise ValueError("Choose a dedicated DATA_DIR for shared mode")
        self.local = Store(Path(directory) / "projection.sqlite3")
        self.path = self.local.path
        self.lock = threading.RLock()
        self.vectors = None
        with self.local.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS _ha_cursor(cluster TEXT PRIMARY KEY, revision INTEGER NOT NULL)"
            )
            self.schema = tables(db)
        self.layout = layout(self.schema)
        self.pool = ConnectionPool(
            validate(dsn),
            open=True,
            min_size=0,
            max_size=6,
            timeout=5,
            kwargs={
                "connect_timeout": 4,
                "autocommit": True,
                "prepare_threshold": None,
            },
            check=_check_connection,
        )
        try:
            with self.connect() as db:
                self.cluster = db.execute("SELECT cluster FROM _ha_cursor").fetchone()[
                    0
                ]
        except BaseException:
            self.close()
            raise

    def close(self):
        self.pool.close()

    @contextmanager
    def transaction(self, *, batch_read=False):
        try:
            with self.pool.connection() as pg, pg.pipeline():
                if batch_read:
                    # Queue the entire read in one network round trip. Fetch only
                    # after pipeline exit. The pool rolls back on exceptions.
                    pg.execute("BEGIN READ ONLY")
                    pg.execute("SET LOCAL statement_timeout = '8s'")
                    yield pg
                    pg.execute("COMMIT")
                else:
                    with pg.transaction():
                        pg.execute("SET LOCAL statement_timeout = '8s'")
                        yield pg
        except (psycopg.Error, PoolTimeout) as exc:
            raise Unavailable("PostgreSQL unavailable") from exc

    def refresh(self, db):
        for _ in range(4):
            cursor = db.execute("SELECT cluster,revision FROM _ha_cursor").fetchone()
            last = cursor[1] if cursor else 0
            # Reuse transaction() so the fast-path read enforces statement_timeout
            # safely under transaction pooling without loading sequences or rows.
            if cursor:
                with self.transaction(batch_read=True) as pg:
                    current = pg.execute(
                        "SELECT 1 FROM uth_sync.head WHERE cluster=%s AND layout=%s AND revision=%s",
                        (cursor[0], self.layout, last),
                    )
                if current.fetchone():
                    return last, set()
            with self.transaction() as pg:
                pg.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                cluster, version, head, seq = pg.execute(
                    "SELECT cluster,layout,revision,sequences FROM uth_sync.head"
                ).fetchone()
                if version != self.layout or (
                    cursor and (str(cluster) != cursor[0] or last > head)
                ):
                    raise Unavailable("Projection identity mismatch")
                if head == last:
                    return head, set()
                changes = pg.execute(
                    "SELECT entity,rid,payload FROM uth_sync.records WHERE revision>%s ORDER BY entity,rid",
                    (last,),
                ).fetchall()
            retry = False
            db.execute("PRAGMA foreign_keys=OFF")
            try:
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("SELECT cluster,revision FROM _ha_cursor").fetchone()
                if current != cursor:
                    if current and str(cluster) == current[0] and current[1] >= head:
                        db.rollback()
                        return current[1], set()
                    if current and str(cluster) == current[0] and current[1] < head:
                        db.rollback()
                        retry = True
                    else:
                        raise Conflict
                if not retry:
                    inserts = {}
                    for name, rid, payload in changes:
                        if name not in self.schema:
                            raise Unavailable("Unknown replicated entity")
                        db.execute(f'DELETE FROM "{name}" WHERE rowid=?', (rid,))
                        if payload is not None:
                            inserts.setdefault(name, []).append((rid, *json.loads(payload)))
                    for name, rows in inserts.items():
                        cols = ",".join(f'"{col}"' for col in self.schema[name])
                        params = ",".join("?" for _ in rows[0])
                        db.executemany(
                            f'INSERT INTO "{name}"(rowid,{cols}) VALUES({params})', rows
                        )
                    db.execute("DELETE FROM sqlite_sequence")
                    db.executemany(
                        "INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", seq.items()
                    )
                    if db.execute("PRAGMA foreign_key_check").fetchone():
                        raise Unavailable("Inconsistent projection")
                    db.execute(
                        "INSERT OR REPLACE INTO _ha_cursor VALUES(?,?)",
                        (str(cluster), head),
                    )
                    db.commit()
                    return head, {row[0] for row in changes}
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
            finally:
                db.execute("PRAGMA foreign_keys=ON")
        raise Conflict

    def invalidate(self, changed):
        if self.vectors:
            if "knowledge" in changed:
                self.vectors.invalidate("knowledge")
            if changed.intersection(("books", "book_marc")):
                self.vectors.invalidate_books()

    def track(self, db):
        db.execute("PRAGMA recursive_triggers=ON")
        db.execute("CREATE TEMP TABLE dirty(entity TEXT,rid INTEGER)")
        for name in self.schema:
            for event, refs in [
                ("INSERT", ["NEW"]),
                ("UPDATE", ["OLD", "NEW"]),
                ("DELETE", ["OLD"]),
            ]:
                body = "".join(
                    f"INSERT INTO dirty VALUES('{name}',{ref}.rowid);" for ref in refs
                )
                db.execute(
                    f'CREATE TEMP TRIGGER ha_{name}_{event} AFTER {event} ON main."{name}" BEGIN {body} END'
                )

    @contextmanager
    def connect(self):
        with self.local.connect() as db:
            with self.lock:
                rev, changed = self.refresh(db)
            # A vector rebuild may itself call connect() while holding its writer lock.
            self.invalidate(changed)
            self.track(db)
            yield db
            if not db.in_transaction:
                return
            changes = []
            for name, rid in db.execute("SELECT DISTINCT entity,rid FROM dirty"):
                row = db.execute(
                    f'SELECT * FROM "{name}" WHERE rowid=?', (rid,)
                ).fetchone()
                changes.append(
                    (name, rid, encode(row) if row is not None else None, rev + 1)
                )
            if not changes:
                return
            with self.transaction() as pg:
                updated = pg.execute(
                    "UPDATE uth_sync.head SET revision=revision+1,sequences=%s WHERE revision=%s AND cluster=%s RETURNING revision",
                    (sequences(db), rev, self.cluster),
                ).fetchone()
                if not updated:
                    raise Conflict
                pg.cursor().executemany(
                    """INSERT INTO uth_sync.records VALUES (%s,%s,%s,%s)
                    ON CONFLICT(entity,rid) DO UPDATE SET payload=excluded.payload,revision=excluded.revision""",
                    changes,
                )
            db.execute("UPDATE _ha_cursor SET revision=?", (rev + 1,))

    def heartbeat(self):
        with self.connect() as db:
            rev = db.execute("SELECT revision FROM _ha_cursor").fetchone()[0]
        with self.transaction() as pg:
            pg.execute(
                """INSERT INTO uth_sync.nodes VALUES(%s,%s,now()) ON CONFLICT(name)
                DO UPDATE SET revision=excluded.revision,seen=now()""",
                (self.node, rev),
            )
            pg.execute(
                "DELETE FROM uth_sync.previews WHERE deadline<extract(epoch FROM now())"
            )

    def status(self):
        with self.transaction(batch_read=True) as pg:
            revision = pg.execute("SELECT revision FROM uth_sync.head")
            records = pg.execute(
                "SELECT name,revision,extract(epoch FROM now()-seen) FROM uth_sync.nodes"
            )
        head = revision.fetchone()[0]
        nodes = {n: (r, int(age)) for n, r, age in records}
        return {
            "node": self.node,
            "revision": head,
            "nodes": [
                {
                    "name": name,
                    "online": name in nodes and nodes[name][1] < 35,
                    "revision": nodes[name][0] if name in nodes else None,
                    "age": nodes[name][1] if name in nodes else None,
                }
                for name in ("laptop", "instabox")
            ],
        }
