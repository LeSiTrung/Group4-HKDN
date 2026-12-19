"""PostgreSQL Transactional Outbox worker and reconciliation for Qdrant vectors."""

import logging
import re
import threading
import time
from contextlib import suppress

from .catalog import (
    book_document,
    book_documents,
    book_metadata_by_id,
    item,
    published_book_rows,
    semantic_catalog,
)
from .knowledge import decode_row, published_rows, today
from .rag_service import VectorDocuments

logger = logging.getLogger(__name__)
_OUTBOX_CACHE_LOCK = threading.Lock()
_OUTBOX_CACHE: dict[int, tuple[float, dict]] = {}
_OUTBOX_CACHE_TTL_SECONDS = 5.0
_SAFE_ERROR_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_.-]{0,79}$')


def _sanitize_error_name(error_name: object) -> str:
    if isinstance(error_name, BaseException):
        candidate = type(error_name).__name__
    else:
        candidate = str(error_name or '').strip()
    if _SAFE_ERROR_NAME_RE.fullmatch(candidate):
        return candidate
    return 'OutboxError'


def invalidate_outbox_cache(store=None) -> None:
    """Drop cached outbox stats after any local outbox or catalog/FAQ mutation."""
    with _OUTBOX_CACHE_LOCK:
        if store is None:
            _OUTBOX_CACHE.clear()
        else:
            _OUTBOX_CACHE.pop(id(store), None)


def claim_batch(store, worker: str, *, limit: int = 32, lease_seconds: int = 60) -> list[dict]:
    """Claim due or lease-expired outbox events without contending across workers."""
    safe_limit = max(1, min(200, int(limit)))
    safe_lease = max(10, min(600, int(lease_seconds)))
    with store.connect() as db:
        # Park poison-pill rows whose worker died after exhausting max_attempts.
        db.execute(
            """
            UPDATE vector_outbox
            SET status = 'failed',
                lease_until = NULL,
                last_error = CASE WHEN last_error = '' THEN 'LeaseExpired' ELSE last_error END,
                updated_at = now()
            WHERE status = 'processing'
              AND lease_until IS NOT NULL
              AND lease_until <= now()
              AND attempts >= max_attempts
            """
        )
        rows = db.execute(
            """
            WITH due AS (
                SELECT id
                FROM vector_outbox
                WHERE (status = 'pending' AND next_attempt_at <= now())
                   OR (status = 'processing' AND lease_until IS NOT NULL AND lease_until <= now() AND attempts < max_attempts)
                ORDER BY next_attempt_at ASC, id ASC
                LIMIT ?
                FOR UPDATE SKIP LOCKED
            )
            UPDATE vector_outbox o
            SET status = 'processing',
                worker = ?,
                attempts = o.attempts + 1,
                lease_until = now() + (? * interval '1 second'),
                updated_at = now()
            FROM due
            WHERE o.id = due.id
            RETURNING o.id, o.namespace, o.source_id, o.op, o.source_revision, o.attempts, o.max_attempts
            """,
            (safe_limit, str(worker), safe_lease),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_done(store, event_id: int, source_revision: int, worker: str) -> bool:
    """Mark an event done only if no newer revision superseded it while indexing."""
    with store.connect() as db:
        cur = db.execute(
            """
            UPDATE vector_outbox
            SET status = 'done',
                lease_until = NULL,
                last_error = '',
                updated_at = now()
            WHERE id = ? AND source_revision = ? AND worker = ? AND status = 'processing'
            """,
            (int(event_id), int(source_revision), str(worker)),
        )
        return cur.rowcount == 1


def mark_failed(store, event_id: int, source_revision: int, worker: str, error_name: str, *, attempts: int, max_attempts: int) -> bool:
    """Schedule exponential backoff retry or mark failed once attempts are exhausted."""
    exhausted = int(attempts) >= int(max_attempts)
    next_status = 'failed' if exhausted else 'pending'
    backoff_seconds = 0 if exhausted else min(600, 15 * (2 ** max(0, int(attempts) - 1)))
    safe_error = _sanitize_error_name(error_name)
    with store.connect() as db:
        cur = db.execute(
            """
            UPDATE vector_outbox
            SET status = ?,
                lease_until = NULL,
                next_attempt_at = now() + (? * interval '1 second'),
                last_error = ?,
                updated_at = now()
            WHERE id = ? AND source_revision = ? AND worker = ? AND status = 'processing'
            """,
            (next_status, int(backoff_seconds), safe_error, int(event_id), int(source_revision), str(worker)),
        )
        return cur.rowcount == 1


def _load_book(store, source_id: int):
    row = store.query_one(
        'SELECT * FROM books_discovery WHERE id = ? AND published = TRUE',
        (int(source_id),),
    )
    if row is None:
        return None, None
    parsed = item(row)
    meta = {
        'source_url': parsed.get('source_url') or '',
        'kind': parsed.get('kind') or 'books',
        'category': parsed.get('kind') or 'books',
    }
    return book_document(parsed), meta


def _load_knowledge(store, source_id: int):
    now = today().isoformat()
    row = store.query_one(
        'SELECT * FROM knowledge WHERE id = ? AND published = TRUE '
        'AND (valid_from IS NULL OR valid_from <= ?) '
        'AND (valid_until IS NULL OR valid_until >= ?)',
        (int(source_id), now, now),
    )
    if row is None:
        return None, None
    parsed = decode_row(row)
    meta = {
        'source_url': parsed.get('source_url') or '',
        'kind': 'knowledge',
        'category': parsed.get('category') or '',
    }
    return parsed, meta


def _has_open_outbox(store, namespace: str) -> bool:
    row = store.query_one(
        "SELECT 1 FROM vector_outbox WHERE namespace = ? AND status IN ('pending', 'processing', 'failed') LIMIT 1",
        (namespace,),
    )
    return row is not None


def process_once(store, vectors, worker: str, *, limit: int = 32, lease_seconds: int = 60) -> dict:
    """Claim and apply up to `limit` pending outbox events against Qdrant."""
    was_synced = {
        ns: bool(hasattr(vectors, 'is_namespace_synced') and vectors.is_namespace_synced(ns))
        for ns in ('books', 'knowledge')
    }
    events = claim_batch(store, worker, limit=limit, lease_seconds=lease_seconds)
    stats = {'claimed': len(events), 'succeeded': 0, 'failed': 0, 'deferred': 0, 'superseded': 0}
    touched_namespaces = set()
    for event in events:
        ns = event['namespace']
        sid = int(event['source_id'])
        rev = int(event['source_revision'])
        try:
            if event['op'] == 'delete':
                vectors.delete_source(ns, sid)
            else:
                doc, meta = _load_book(store, sid) if ns == 'books' else _load_knowledge(store, sid)
                if doc is None:
                    vectors.delete_source(ns, sid)
                else:
                    vectors.upsert_source(ns, doc, meta=meta, source_revision=rev)
            if mark_done(store, event['id'], rev, worker):
                stats['succeeded'] += 1
                touched_namespaces.add(ns)
            else:
                stats['superseded'] += 1
        except Exception as exc:  # noqa: BLE001 - isolate individual vector indexing errors
            err = type(exc).__name__
            logger.warning(
                'vector_outbox_event_failed namespace=%s source_id=%s error=%s',
                ns, sid, err, extra={'error_type': err},
            )
            with suppress(Exception):
                mark_failed(
                    store, event['id'], rev, worker, err,
                    attempts=event['attempts'], max_attempts=event['max_attempts'],
                )
            if int(event['attempts']) >= int(event['max_attempts']):
                stats['failed'] += 1
            else:
                stats['deferred'] += 1
    clean_batch = stats['failed'] == 0 and stats['deferred'] == 0 and stats['superseded'] == 0
    for ns in touched_namespaces:
        synced = False
        if clean_batch and was_synced.get(ns) and hasattr(vectors, 'sync_incremental'):
            try:
                corpus = (
                    semantic_catalog(store.connect)[1]
                    if ns == 'books'
                    else VectorDocuments(published_rows(store.connect))
                )
                if not _has_open_outbox(store, ns):
                    synced = bool(vectors.sync_incremental(ns, corpus))
            except Exception as exc:  # noqa: BLE001 - fall back to normal invalidation on sync refresh error
                logger.warning(
                    'vector_outbox_sync_refresh_failed namespace=%s error=%s',
                    ns, type(exc).__name__, extra={'error_type': type(exc).__name__},
                )
        if not synced:
            if ns == 'books' and hasattr(vectors, 'invalidate_books'):
                vectors.invalidate_books()
            elif ns == 'knowledge' and hasattr(vectors, 'invalidate'):
                vectors.invalidate('knowledge')
    if events:
        invalidate_outbox_cache(store)
    return stats


def reconcile(store, vectors, *, namespace: str | None = None, enqueue_missing: bool = True, delete_orphans: bool = True) -> dict:
    """Compare live PostgreSQL published IDs against Qdrant and repair drift."""
    if namespace not in (None, 'all', 'books', 'knowledge'):
        raise ValueError(f'Unsupported outbox namespace: {namespace}')
    targets = ('books', 'knowledge') if namespace in (None, 'all') else (namespace,)
    report = {}
    now = today().isoformat()
    for ns in targets:
        if ns == 'books':
            rows = store.query_all('SELECT id FROM books WHERE published = TRUE ORDER BY id')
        else:
            rows = store.query_all(
                'SELECT id FROM knowledge WHERE published = TRUE '
                'AND (valid_from IS NULL OR valid_from <= ?) '
                'AND (valid_until IS NULL OR valid_until >= ?) ORDER BY id',
                (now, now),
            )
        expected = {int(r[0]) for r in rows}
        indexed = vectors.collection_source_ids(ns)
        missing = sorted(expected - indexed)
        orphans = sorted(indexed - expected)
        if enqueue_missing and missing:
            # Batch enqueue via unnest to avoid 28k+ per-row round trips hitting statement_timeout.
            for start in range(0, len(missing), 5000):
                chunk = missing[start:start + 5000]
                with store.connect() as db:
                    db.execute(
                        "SELECT uth_library.enqueue_vector_event(?, sid, 'upsert') FROM unnest(?::bigint[]) AS sid",
                        (ns, chunk),
                    )
        if delete_orphans and orphans:
            for sid in orphans:
                vectors.delete_source(ns, sid)
        report[ns] = {
            'expected': len(expected),
            'indexed': len(indexed),
            'missing': len(missing),
            'missing_enqueued': len(missing) if enqueue_missing else 0,
            'orphans': len(orphans),
            'orphans_deleted': len(orphans) if delete_orphans else 0,
        }
    invalidate_outbox_cache(store)
    return report


def rebuild_with_metadata(store, vectors, namespace: str) -> int:
    """Rebuild a Qdrant collection with enriched standardized payload metadata."""
    if namespace == 'books':
        rows = published_book_rows(store.connect)
        meta = book_metadata_by_id(rows)
        return vectors.rebuild(VectorDocuments(book_documents(rows), metadata_by_id=meta), namespace='books', metadata_by_id=meta)
    rows = published_rows(store.connect)
    meta = {
        row['id']: {
            'source_url': row.get('source_url') or '',
            'kind': 'knowledge',
            'category': row.get('category') or '',
        }
        for row in rows
    }
    return vectors.rebuild(rows, namespace='knowledge', metadata_by_id=meta)


def outbox_stats(db) -> dict:
    """Return bounded queue counters for admin monitoring."""
    row = db.execute(
        """
        SELECT
            count(*),
            count(*) FILTER (WHERE status = 'pending'),
            count(*) FILTER (WHERE status = 'processing'),
            count(*) FILTER (WHERE status = 'failed'),
            count(*) FILTER (WHERE status = 'done'),
            coalesce(max(extract(epoch FROM now() - created_at)) FILTER (WHERE status = 'pending'), 0)
        FROM vector_outbox
        """
    ).fetchone()
    return {
        'total': int(row[0]),
        'pending': int(row[1]),
        'processing': int(row[2]),
        'failed': int(row[3]),
        'done': int(row[4]),
        'oldest_pending_seconds': round(float(row[5]), 1),
    }


def cached_outbox_stats(store, db=None, *, ttl: float = _OUTBOX_CACHE_TTL_SECONDS, force: bool = False) -> dict:
    """Short-TTL thread-safe cache for outbox aggregates to keep admin polling light."""
    key = id(store)
    now = time.monotonic()
    if not force and ttl > 0:
        with _OUTBOX_CACHE_LOCK:
            cached = _OUTBOX_CACHE.get(key)
            if cached is not None and cached[0] > now:
                return dict(cached[1])
    if db is not None:
        fresh = outbox_stats(db)
    elif hasattr(store, 'query_one'):
        row = store.query_one(
            """
            SELECT
                count(*),
                count(*) FILTER (WHERE status = 'pending'),
                count(*) FILTER (WHERE status = 'processing'),
                count(*) FILTER (WHERE status = 'failed'),
                count(*) FILTER (WHERE status = 'done'),
                coalesce(max(extract(epoch FROM now() - created_at)) FILTER (WHERE status = 'pending'), 0)
            FROM vector_outbox
            """
        )
        fresh = {
            'total': int(row[0]),
            'pending': int(row[1]),
            'processing': int(row[2]),
            'failed': int(row[3]),
            'done': int(row[4]),
            'oldest_pending_seconds': round(float(row[5]), 1),
        }
    else:
        with store.connect(read_only=True) as conn:
            fresh = outbox_stats(conn)
    with _OUTBOX_CACHE_LOCK:
        if len(_OUTBOX_CACHE) >= 32 and key not in _OUTBOX_CACHE:
            _OUTBOX_CACHE.clear()
        _OUTBOX_CACHE[key] = (time.monotonic() + max(0.0, float(ttl)), dict(fresh))
    return dict(fresh)


def retry_failed(db, *, namespace: str | None = None) -> int:
    """Requeue exhausted failed outbox events for another retry cycle."""
    if namespace in ('books', 'knowledge'):
        cur = db.execute(
            "UPDATE vector_outbox SET status='pending', attempts=0, next_attempt_at=now(), "
            "lease_until=NULL, worker='', last_error='', created_at=now(), updated_at=now() "
            "WHERE status='failed' AND namespace=?",
            (namespace,),
        )
    else:
        cur = db.execute(
            "UPDATE vector_outbox SET status='pending', attempts=0, next_attempt_at=now(), "
            "lease_until=NULL, worker='', last_error='', created_at=now(), updated_at=now() "
            "WHERE status='failed'"
        )
    return int(cur.rowcount)


def purge_done(store, *, older_than_hours: int = 24) -> int:
    """Remove completed outbox entries older than the retention window."""
    with store.connect() as db:
        cur = db.execute(
            "DELETE FROM vector_outbox WHERE status='done' AND updated_at < now() - (? * interval '1 hour')",
            (max(1, int(older_than_hours)),),
        )
        deleted = int(cur.rowcount)
    if deleted:
        invalidate_outbox_cache(store)
    return deleted
