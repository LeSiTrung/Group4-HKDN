"""Direct PostgreSQL connections for the relational uth_library schema."""

import json
import math
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool, PoolTimeout

from ..config import clamped_int
from .shared import (
    Conflict,
    Unavailable,
    _check_connection,
    _is_supabase_pooler_host,
    validate,
)

EXPECTED_REVISION = "0007_pg_perf_tuning"

_CLOCK_EXPRESSIONS = {
    "strftime('%Y-%m-%dT%H:%M:%SZ','now')": "statement_timestamp()",
    "strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 day')": "statement_timestamp() - interval '1 day'",
    "strftime('%Y-%m-%dT%H:%M:%SZ','now','-7 days')": "statement_timestamp() - interval '7 days'",
    "CAST(strftime('%s','now') AS INTEGER)": "floor(extract(epoch FROM statement_timestamp()))",
}


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(sorted_values[lo], 2)
    return round(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (rank - lo), 2)


class QueryMetrics:
    """Bounded in-process tracker for PostgreSQL transaction/query latency."""

    def __init__(self, window_size: int = 512):
        self._lock = threading.Lock()
        self.queries_total = 0
        self.errors_total = 0
        self.total_ms = 0.0
        self._samples: deque[float] = deque(maxlen=window_size)

    def record(self, elapsed_ms: float, *, error: bool = False) -> None:
        with self._lock:
            self.queries_total += 1
            self.total_ms += elapsed_ms
            self._samples.append(elapsed_ms)
            if error:
                self.errors_total += 1

    def snapshot(self) -> dict:
        with self._lock:
            total = self.queries_total
            samples = sorted(self._samples)
            return {
                "queries_total": total,
                "errors_total": self.errors_total,
                "avg_ms": round(self.total_ms / total, 2) if total else 0.0,
                "p50_ms": _percentile(samples, 50.0),
                "p95_ms": _percentile(samples, 95.0),
                "max_ms": round(samples[-1], 2) if samples else 0.0,
                "sample_window": len(samples),
            }


def _translate_sql(query: str, params) -> str:
    if "strftime(" in query:
        for expression, replacement in _CLOCK_EXPRESSIONS.items():
            query = query.replace(expression, replacement)
    if params:
        query = query.replace("%", "%%").replace("?", "%s")
    return query


class Record(tuple):
    """Preserve named and positional access used by the existing services."""

    postgres = True

    def keys(self):
        return self._columns.keys()

    def __getitem__(self, key):
        if isinstance(key, str):
            key = self._columns[key]
        return super().__getitem__(key)


def record_factory(cursor):
    columns = {field.name: i for i, field in enumerate(cursor.description or ())}

    def make_row(values):
        row = Record(
            value.isoformat().replace("+00:00", "Z")
            if isinstance(value, datetime)
            else json.dumps(value, ensure_ascii=False)
            if isinstance(value, (list, dict))
            else value
            for value in values
        )
        row._columns = columns
        return row

    return make_row


class _PipelinedCursor:
    """Sync pipeline automatically when callers inspect rowcount on DML cursors."""

    def __init__(self, cursor, pipeline):
        self._cursor = cursor
        self._pipeline = pipeline

    @property
    def rowcount(self):
        if self._cursor.rowcount == -1 and self._pipeline is not None:
            self._pipeline.sync()
        return self._cursor.rowcount

    def __iter__(self):
        return iter(self._cursor)

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class PostgresSession:
    postgres = True
    in_transaction = True

    def __init__(self, connection, pipeline=None):
        self.connection = connection
        self._pipeline = pipeline

    def execute(self, query, params=()):
        # The pool context already opened the transaction. Writers lock the
        # affected account, book or loan explicitly instead of locking the DB.
        if query in ("BEGIN", "BEGIN IMMEDIATE"):
            return None
        translated = _translate_sql(query, params)
        cursor = self.connection.execute(translated, params or None)
        if self._pipeline is not None:
            return _PipelinedCursor(cursor, self._pipeline)
        return cursor

    def executemany(self, query, rows):
        with self.connection.cursor() as cursor:
            cursor.executemany(_translate_sql(query, True), rows)
        if self._pipeline is not None:
            self._pipeline.sync()


def _is_direct_session(dsn: str) -> bool:
    """Return True when session-scoped GUCs and prepared statements persist per connection.

    Transaction poolers (such as PgBouncer / Supabase Transaction Pooler) multiplex client
    sessions across transactions, so they must keep per-transaction SET LOCAL and disable
    protocol-level prepared statements unless explicitly overridden.
    """
    override = os.getenv("UTH_POSTGRES_TRANSACTION_POOLER", "").strip().lower()
    if override in ("1", "true", "yes"):
        return False
    if override in ("0", "false", "no"):
        return True
    try:
        info = conninfo_to_dict(dsn)
    except (psycopg.Error, ValueError, TypeError):
        return False
    raw_host = info.get("host")
    hosts = [part.strip() for part in str(raw_host).split(",")] if raw_host is not None else []
    return not any(_is_supabase_pooler_host(host) for host in hosts)


def _prepare_threshold(direct_session: bool):
    explicit = os.getenv("UTH_POSTGRES_PREPARE", "").strip().lower()
    if explicit in ("1", "true", "yes"):
        return clamped_int("UTH_POSTGRES_PREPARE_THRESHOLD", 5, 0, 1000)
    if explicit in ("0", "false", "no"):
        return None
    if direct_session:
        return clamped_int("UTH_POSTGRES_PREPARE_THRESHOLD", 5, 0, 1000)
    return None


def _configure_direct_connection(conn) -> None:
    """Apply session-scoped defaults once per physical connection in one pipeline RTT."""
    with conn.pipeline():
        conn.execute("SET search_path TO uth_library, pg_temp")
        conn.execute("SET TIME ZONE 'UTC'")
        conn.execute("SET statement_timeout TO '12s'")
        conn.execute("SET lock_timeout TO '4s'")
        conn.execute("SET jit TO off")


class PostgresStore:
    postgres = True

    def __init__(self, dsn, *, node=None, min_size=None, max_size=None):
        self.node = node
        self.metrics = QueryMetrics()
        validated_dsn = validate(dsn)
        self._direct_session = _is_direct_session(validated_dsn)
        self._prepare_threshold = _prepare_threshold(self._direct_session)
        resolved_min = clamped_int("UTH_POSTGRES_POOL_MIN", 2, 0, 16) if min_size is None else min_size
        resolved_max = clamped_int("UTH_POSTGRES_POOL_MAX", 10, 2, 32) if max_size is None else max_size
        resolved_min = min(resolved_min, resolved_max)
        self.pool = ConnectionPool(
            validated_dsn,
            min_size=resolved_min,
            max_size=resolved_max,
            timeout=5,
            open=True,
            configure=_configure_direct_connection if self._direct_session else None,
            kwargs={
                "connect_timeout": 4,
                "prepare_threshold": self._prepare_threshold,
                "autocommit": True,
                "row_factory": record_factory,
            },
            # Reuse the 5-second ping throttle so reads avoid an extra checkout RTT.
            check=_check_connection,
        )
        try:
            with self.connect(read_only=True) as db:
                revisions = db.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchall()
                if revisions != [(EXPECTED_REVISION,)]:
                    raise RuntimeError(f"Expected uth_library revision {EXPECTED_REVISION}")
                self.cluster_id = str(
                    db.execute("SELECT cluster FROM runtime_cluster").fetchone()[0]
                )
        except BaseException:
            self.close()
            raise

    @contextmanager
    def _transaction(self, *, read_only=False, batch_read=False):
        started = time.perf_counter()
        failed = False
        try:
            # A nested psycopg transaction context synchronizes the pipeline
            # at each boundary. Queue BEGIN with the first statements instead.
            # On error the pool's connection context rolls back before reuse.
            with self.pool.connection() as pg, pg.pipeline() as pipe:
                mode = " READ ONLY" if read_only or batch_read else ""
                pg.execute("BEGIN ISOLATION LEVEL READ COMMITTED" + mode)
                if not self._direct_session:
                    pg.execute("SET LOCAL search_path TO uth_library, pg_temp")
                    pg.execute("SET LOCAL TIME ZONE 'UTC'")
                    pg.execute("SET LOCAL statement_timeout TO '12s'")
                    if not batch_read:
                        pg.execute("SET LOCAL lock_timeout TO '4s'")
                yield pg, None if batch_read else pipe
                pg.execute("COMMIT")
        except (
            psycopg.errors.SerializationFailure,
            psycopg.errors.DeadlockDetected,
            psycopg.errors.LockNotAvailable,
        ) as exc:
            failed = True
            raise Conflict from exc
        except (PoolTimeout, psycopg.OperationalError) as exc:
            failed = True
            raise Unavailable("PostgreSQL unavailable") from exc
        finally:
            self.metrics.record((time.perf_counter() - started) * 1000.0, error=failed)

    @contextmanager
    def transaction(self, *, read_only=False, batch_read=False):
        with self._transaction(read_only=read_only, batch_read=batch_read) as (pg, _):
            yield pg

    @contextmanager
    def connect(self, *, read_only=False):
        with self._transaction(read_only=read_only) as (pg, pipe):
            yield PostgresSession(pg, pipe)

    def _direct_read(self, query, params, *, fetch_all: bool):
        """Execute a single read query in one autocommit statement on direct PostgreSQL."""
        translated = _translate_sql(query, params)
        started = time.perf_counter()
        failed = False
        try:
            with self.pool.connection() as pg:
                cursor = pg.execute(translated, params or None)
                return cursor.fetchall() if fetch_all else cursor.fetchone()
        except (
            psycopg.errors.SerializationFailure,
            psycopg.errors.DeadlockDetected,
            psycopg.errors.LockNotAvailable,
        ) as exc:
            failed = True
            raise Conflict from exc
        except (PoolTimeout, psycopg.OperationalError) as exc:
            failed = True
            raise Unavailable("PostgreSQL unavailable") from exc
        finally:
            self.metrics.record((time.perf_counter() - started) * 1000.0, error=failed)

    def query_one(self, query, params=()):
        """Execute a single read-only query in a single round trip."""
        if self._direct_session:
            return self._direct_read(query, params, fetch_all=False)
        translated = _translate_sql(query, params)
        with self._transaction(batch_read=True) as (pg, _):
            cursor = pg.execute(translated, params or None)
        return cursor.fetchone()

    def query_all(self, query, params=()):
        """Execute a single read-only query returning all rows in one round trip."""
        if self._direct_session:
            return self._direct_read(query, params, fetch_all=True)
        translated = _translate_sql(query, params)
        with self._transaction(batch_read=True) as (pg, _):
            cursor = pg.execute(translated, params or None)
        return cursor.fetchall()

    def pool_stats(self) -> dict:
        stats = self.pool.get_stats()
        size = int(stats.get("pool_size", 0))
        available = int(stats.get("pool_available", 0))
        return {
            "min": self.pool.min_size,
            "max": self.pool.max_size,
            "size": size,
            "available": available,
            "in_use": max(0, size - available),
            "waiting": int(stats.get("requests_waiting", 0)),
        }

    def status(self, db=None) -> dict:
        nodes = None
        if self.node is not None:
            query = "SELECT name, extract(epoch FROM now() - seen) FROM runtime_nodes ORDER BY name"
            rows = db.execute(query).fetchall() if db is not None else self.query_all(query)
            by_name = {name: int(age) for name, age in rows}
            nodes = [
                {
                    "name": name,
                    "online": name in by_name and by_name[name] < 35,
                    "age": by_name.get(name),
                }
                for name in ("laptop", "instabox")
            ]
        return {
            "engine": "postgresql",
            "healthy": True,
            "cluster": self.cluster_id,
            "node": self.node,
            "direct_session": self._direct_session,
            "prepared_statements": self._prepare_threshold is not None,
            "pool": self.pool_stats(),
            "latency": self.metrics.snapshot(),
            **({"nodes": nodes} if nodes is not None else {}),
        }

    def heartbeat(self):
        with self.transaction() as pg:
            if self.node is not None:
                pg.execute(
                    "INSERT INTO runtime_nodes(name, cluster, seen) VALUES (%s, %s, now()) "
                    "ON CONFLICT(name) DO UPDATE SET cluster=excluded.cluster, seen=now()",
                    (self.node, self.cluster_id),
                )
            pg.execute(
                "DELETE FROM previews WHERE deadline < extract(epoch FROM now())"
            )

    def close(self):
        self.pool.close()
