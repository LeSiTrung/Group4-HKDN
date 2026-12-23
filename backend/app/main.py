import asyncio
import hmac
import json
import logging
import math
import mimetypes
import os
import re
import sqlite3
import threading
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager, nullcontext, suppress
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.middleware.gzip import GZipMiddleware

from app.api.admin import DashboardSnapshot, crawl_job
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.channels import (
    close_client as close_channel_client,
)
from app.api.channels import (
    messenger_configured,
    register_verifier_route,
    zalo_configured,
)
from app.api.channels import router as channels_router
from app.api.chat import router as chat_router
from app.api.circulation import router as circulation_router
from app.api.demo_reservations import router as demo_reservations_router
from app.api.feedback_review import router as feedback_review_router
from app.api.history import router as history_router
from app.api.knowledge_desk import router as knowledge_desk_router
from app.api.library import router as library_router
from app.api.library import warm_catalog_page
from app.api.payments import router as payments_router
from app.api.speech import router as speech_router
from app.api.speech import speech_configured
from app.api.study import router as study_router
from app.config import ROOT, Settings
from app.database.connection import Store
from app.database.shared import Conflict, Unavailable
from app.security import RequestGate, validation_error
from app.services import study_mail, vnpay
from app.services.assistant import answer_question
from app.services.catalog import seed_books, semantic_catalog
from app.services.catalog_sync import SyncManager
from app.services.import_queue import ImportQueue
from app.services.integrations import close_client as close_integration_client
from app.services.knowledge import has_published_knowledge, published_rows, seed, today
from app.services.llm_service import (
    check_model,
    circuit_state,
    provider_name,
    warm_model,
)
from app.services.llm_service import close_client as close_llm_client
from app.services.rag_service import VectorIndex
from app.services.retrieval import RetrievalMetrics
from app.services.written_answer import prepare_when_ready

REQUEST_ID_VAR: ContextVar[str] = ContextVar('uth_request_id', default='-')
_VALID_REQUEST_ID = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
_READY_CACHE_TTL_SECONDS = 5.0
_EARLY_ERROR_HEADERS = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
logger = logging.getLogger('app.main')


class JsonLogFormatter(logging.Formatter):
    _EXTRA_KEYS = ('request_id', 'method', 'path', 'status', 'latency_ms', 'error_type',
                   'snapshot_ms', 'audit_ms', 'node')

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            'ts': datetime.now(UTC).isoformat(timespec='milliseconds'),
            'level': record.levelname,
            'logger': record.name,
            'msg': record.getMessage(),
            'request_id': getattr(record, 'request_id', REQUEST_ID_VAR.get()),
        }
        for key in self._EXTRA_KEYS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info and record.exc_info[0] is not None:
            payload['exception'] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    app_logger = logging.getLogger('app')
    if not any(getattr(handler, '_uth_json_handler', False) for handler in app_logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        handler._uth_json_handler = True
        app_logger.addHandler(handler)
    if app_logger.level == logging.NOTSET:
        app_logger.setLevel(logging.INFO)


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
    interpolated = sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (rank - lo)
    return round(interpolated, 2)


class RuntimeMetrics:
    def __init__(self, window_size: int = 512):
        self._lock = threading.Lock()
        self.started_at = time.monotonic()
        self.requests_total = 0
        self.errors_5xx = 0
        self.total_latency_ms = 0.0
        self._latencies: deque[float] = deque(maxlen=window_size)

    def record(self, status_code: int, latency_ms: float, *, count_5xx: bool | None = None) -> None:
        is_5xx = status_code >= 500 if count_5xx is None else count_5xx
        with self._lock:
            self.requests_total += 1
            self.total_latency_ms += latency_ms
            self._latencies.append(latency_ms)
            if is_5xx:
                self.errors_5xx += 1

    def snapshot(self) -> dict:
        with self._lock:
            total = self.requests_total
            avg = round(self.total_latency_ms / total, 2) if total else 0.0
            samples = sorted(self._latencies)
            return {
                'uptime_seconds': round(time.monotonic() - self.started_at, 1),
                'requests_total': total,
                'errors_5xx': self.errors_5xx,
                'avg_latency_ms': avg,
                'p50_latency_ms': _percentile(samples, 50.0),
                'p95_latency_ms': _percentile(samples, 95.0),
                'max_latency_ms': round(samples[-1], 2) if samples else 0.0,
                'sample_window': len(samples),
            }


class ConditionalGZipMiddleware:
    """Apply GZip compression while bypassing SSE streams and audio responses."""

    def __init__(self, app, minimum_size: int = 512):
        self.app = app
        self.gzip_app = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope.get('path', '')
        headers = Headers(scope=scope)
        accept = headers.get('accept', '').lower()
        if path == '/api/chat/stream' or path.endswith('/stream') or path == '/api/speech' or 'text/event-stream' in accept:
            return await self.app(scope, receive, send)
        return await self.gzip_app(scope, receive, send)


class ObservabilityMiddleware:
    """Attach X-Request-Id, track runtime metrics, and log safe structured metadata."""

    def __init__(self, app, metrics: RuntimeMetrics):
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        origin_secret = os.getenv('UTH_ORIGIN_SECRET', '').strip()
        path = scope.get('path', '')
        client_host = (scope.get('client') or ('',))[0]
        if origin_secret and not (path in ('/health', '/ready') and client_host in ('127.0.0.1', '::1')):
            provided_secret = headers.get('x-uth-origin-secret', '').strip()
            if not provided_secret or not hmac.compare_digest(provided_secret, origin_secret):
                return await JSONResponse({'detail': 'Forbidden'}, status_code=403, headers=_EARLY_ERROR_HEADERS)(scope, receive, send)
        expected = headers.get('x-uth-cluster')
        if expected:
            store = getattr(scope['app'].state, 'store', None)
            actual_cluster = getattr(store, 'cluster', None) or getattr(store, 'cluster_id', None)
            if expected != actual_cluster:
                return await JSONResponse({'detail': 'Wrong cluster'}, status_code=503, headers=_EARLY_ERROR_HEADERS)(scope, receive, send)
        incoming = headers.get('x-request-id', '').strip()
        request_id = incoming if _VALID_REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex[:16]
        scope.setdefault('state', {})['request_id'] = request_id
        token = REQUEST_ID_VAR.set(request_id)
        started = time.perf_counter()
        status_code = 500
        responded = False
        path = scope.get('path', '')
        method = scope.get('method', '')

        async def traced_send(message):
            nonlocal status_code, responded
            if message['type'] == 'http.response.start':
                responded = True
                status_code = message['status']
                raw_headers = list(message.get('headers', []))
                if not any(k.lower() == b'x-request-id' for k, _ in raw_headers):
                    raw_headers.append((b'x-request-id', request_id.encode('ascii')))
                message['headers'] = raw_headers
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
            if not responded:
                status_code = 499  # The browser left before a response started; this is not a server fault.
        finally:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            unexpected_5xx = status_code >= 500 and not (path in ('/ready', '/health') and status_code == 503)
            self.metrics.record(status_code, latency_ms, count_5xx=unexpected_5xx)
            if method == 'POST' and path in ('/api/chat', '/api/chat/stream'):
                scope['app'].state.chat_metrics.record(status_code, latency_ms)
            if path.startswith('/api/') or path in ('/health', '/ready') or status_code >= 500:
                log_level = logging.ERROR if unexpected_5xx else logging.WARNING if status_code >= 400 else logging.INFO
                event = 'http_request'
                if method == 'POST' and path in ('/api/auth/login', '/api/auth/register'):
                    event = {
                        401: 'auth_invalid_credentials', 403: 'auth_request_rejected',
                        409: 'auth_conflict', 422: 'auth_validation_failed', 429: 'auth_rate_limited',
                    }.get(status_code, event)
                logger.log(
                    log_level,
                    event,
                    extra={
                        'request_id': request_id,
                        'method': method,
                        'path': path,
                        'status': status_code,
                        'latency_ms': latency_ms,
                        'snapshot_ms': scope['state'].get('snapshot_ms'),
                        'audit_ms': scope['state'].get('audit_ms'),
                        'node': os.getenv('UTH_NODE') if path == '/api/admin/status' else None,
                    },
                )
            REQUEST_ID_VAR.reset(token)


_PUBLISHED_COUNT = (
    'SELECT COUNT(*) FROM knowledge WHERE published=TRUE '
    'AND (valid_from IS NULL OR valid_from<=?) '
    'AND (valid_until IS NULL OR valid_until>=?)'
)


def create_app(data_dir=None, testing=False, *, shared_url=None, node=None, postgres_url=None):
    postgres_url = postgres_url if testing else os.getenv('UTH_POSTGRES_URL')
    shared_url = shared_url if testing else os.getenv('UTH_DATABASE_URL')
    node = (node if testing else os.getenv('UTH_NODE')) or None
    if os.getenv('UTH_DEFENSE_DEMO') == '1':
        shared_url = node = postgres_url = None
    if postgres_url and shared_url:
        raise ValueError('Choose either UTH_POSTGRES_URL or UTH_DATABASE_URL')
    if node and not (shared_url or postgres_url):
        raise ValueError('UTH_NODE requires UTH_DATABASE_URL or UTH_POSTGRES_URL')
    if postgres_url and node and node not in ('laptop', 'instabox'):
        raise ValueError('Set UTH_NODE to laptop or instabox')
    configure_logging()
    settings = Settings.load(data_dir, testing)
    metrics = RuntimeMetrics()

    @asynccontextmanager
    async def lifespan(app):
        interval = 0.0
        if not testing:
            try:
                interval = float(os.getenv('CRAWL_INTERVAL_HOURS', '').strip() or '0')
            except ValueError as error:
                raise ValueError('CRAWL_INTERVAL_HOURS must be a finite number.') from error
            if not math.isfinite(interval * 3600):
                raise ValueError('CRAWL_INTERVAL_HOURS must be a finite number of hours.')
        store = None
        import_queue = None
        vectors = None
        warmup_task = None
        catalog_task = None
        monitor = None
        outbox_task = None
        mail_task = None
        hold_task = None
        task = None
        try:
            if postgres_url or shared_url:
                from .services.shared_queue import SharedQueue
                public_origin = os.getenv('PUBLIC_BASE_URL', 'https://junndung.tech').rstrip('/')
                if not testing and (node or shared_url) and (not settings.secure_cookies or public_origin not in settings.origins):
                    raise ValueError('Shared mode requires secure cookies and the main site origin')
                if postgres_url:
                    from .database.postgres import PostgresStore
                    store = PostgresStore(postgres_url, node=node)
                    settings.data_dir.mkdir(parents=True, exist_ok=True)
                else:
                    from .database.shared import SharedStore
                    store = SharedStore(settings.data_dir, shared_url, node)
                import_queue = SharedQueue(store)
            else:
                store = Store(settings.data_dir / 'library.sqlite3')
                seed(store.connect, ROOT.parent / 'data' / 'faq' / 'library.json')
                seed_books(store.connect, ROOT.parent / 'data' / 'faq' / 'catalog.json')
                import_queue = ImportQueue(settings.data_dir / 'import-previews')
            app.state.import_queue = import_queue
            app.state.store = store
            app.state.db = store.connect
            vectors = VectorIndex(settings)
            app.state.vectors = vectors
            if shared_url or postgres_url:
                store.vectors = app.state.vectors
                store.vectors.shared = True
                if postgres_url:
                    app.state.vectors.store = store
            app.state.answer = lambda text, history=None, book_id=None, user=None: answer_question(app.state, text, history, book_id=book_id, user=user)
            if not shared_url and not postgres_url:
                with store.connect() as db:
                    db.execute("UPDATE jobs SET status='failed',error='Tiến trình đã dừng trước khi hoàn tất; cần chạy lại tác vụ.' WHERE status IN ('queued','running')")
            if not testing and os.getenv('ENABLE_VECTORS', 'true').lower() == 'true':
                app.state.vectors.prepare_knowledge(lambda: published_rows(store.connect))
                app.state.vectors.prepare_books(lambda: semantic_catalog(store.connect)[1])
                threading.Thread(target=prepare_when_ready, args=(app.state,), name='phrasebook', daemon=True).start()
            if not testing:
                logger.info(
                    'app_startup provider=%s vectors=%s demo=%s',
                    provider_name(),
                    os.getenv('ENABLE_VECTORS', 'true').lower() == 'true',
                    settings.demo_reservations,
                )

            warmup_enabled = (
                not testing
                and provider_name() == 'ollama'
                and os.getenv('LLM_WARMUP', 'false').strip().lower() == 'true'
            )
            app.state.llm_warmup = {
                'enabled': warmup_enabled,
                'status': 'warming' if warmup_enabled else 'disabled',
                'model': os.getenv('LLM_MODEL', 'qwen3:1.7b') if provider_name() == 'ollama' else None,
                'elapsed_ms': None,
                'error': None,
            }
            if warmup_enabled:
                async def run_llm_warmup():
                    try:
                        info = await asyncio.to_thread(warm_model, settings)
                        warmed = bool(info.get('warmed'))
                        app.state.llm_warmup = {
                            'enabled': True,
                            'status': 'warmed' if warmed else 'failed',
                            'model': info.get('model'),
                            'elapsed_ms': info.get('elapsed_ms'),
                            'error': info.get('error'),
                        }
                        log_fn = logger.info if warmed else logger.warning
                        log_fn(
                            'llm_warmup_finished',
                            extra={'latency_ms': info.get('elapsed_ms'), 'error_type': info.get('error')},
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:  # noqa: BLE001 - isolate background warm-up errors
                        app.state.llm_warmup = {
                            'enabled': True,
                            'status': 'failed',
                            'model': os.getenv('LLM_MODEL', 'qwen3:1.7b'),
                            'elapsed_ms': None,
                            'error': type(exc).__name__,
                        }
                        logger.warning('llm_warmup_failed', extra={'error_type': type(exc).__name__})

                warmup_task = asyncio.create_task(run_llm_warmup())

            def _enqueue_crawl_job(url: str) -> int:
                with store.connect() as db:
                    return db.execute('INSERT INTO jobs(url) VALUES (?) RETURNING id', (url,)).fetchone()[0]

            async def scheduler():
                roots = [x.strip() for x in os.getenv('CRAWL_SEEDS', '').split(',') if x.strip()]
                if interval < 1 or not roots:
                    return
                while True:
                    await asyncio.sleep(interval * 3600)
                    for url in roots[:10]:
                        try:
                            job_id = await asyncio.to_thread(_enqueue_crawl_job, url)
                            await asyncio.to_thread(crawl_job, app.state, job_id, url, 3)
                        except (sqlite3.Error, Conflict, OSError) as exc:
                            logger.warning('scheduled_crawl_failed', extra={'error_type': type(exc).__name__})

            async def mail_scheduler():
                while True:
                    try:
                        await asyncio.to_thread(study_mail.deliver, store.connect)
                    except (sqlite3.Error, Conflict, OSError) as exc:
                        logger.warning('study_mail_check_failed', extra={'error_type': type(exc).__name__})
                    except Exception as exc:
                        logger.exception('study_mail_check_unexpected', extra={'error_type': type(exc).__name__})
                    await asyncio.sleep(900)

            async def hold_release():
                from .services.circulation import release_expired_holds

                def release():
                    with store.connect() as db:
                        db.execute('BEGIN IMMEDIATE')
                        return release_expired_holds(db, settings)

                while True:
                    try:
                        released = await asyncio.to_thread(release)
                        if released:
                            logger.info('expired_holds_released count=%s', released)
                    except Exception as exc:  # noqa: BLE001 - a failed sweep is retried within the hour
                        logger.warning('hold_release_failed', extra={'error_type': type(exc).__name__})
                    await asyncio.sleep(3600)

            async def heartbeat():
                while True:
                    try:
                        await asyncio.to_thread(store.heartbeat)
                    except Unavailable:
                        logger.warning('heartbeat_store_unavailable', extra={'error_type': 'Unavailable'})
                    except (sqlite3.Error, Conflict, OSError) as exc:
                        logger.warning('heartbeat_failed', extra={'error_type': type(exc).__name__})
                    except Exception as exc:
                        logger.exception('heartbeat_unexpected', extra={'error_type': type(exc).__name__})
                    try:
                        await asyncio.to_thread(app.state.import_queue.recover)
                    except Unavailable:
                        logger.warning('import_queue_recover_unavailable', extra={'error_type': 'Unavailable'})
                    except (sqlite3.Error, Conflict, OSError) as exc:
                        logger.warning('import_queue_recover_failed', extra={'error_type': type(exc).__name__})
                    except Exception as exc:
                        logger.exception('import_queue_recover_unexpected', extra={'error_type': type(exc).__name__})
                    await asyncio.sleep(10)

            app.state.catalog_warmup = 'disabled'
            if not testing and os.getenv('CATALOG_WARMUP', 'true').lower() == 'true':
                from app.services.catalog import catalog_words, search_local
                from app.services.named_title import warm_titles
                from app.services.reading_need import publishers
                from app.services.spelling import speller

                async def warm_catalog():
                    try:
                        if postgres_url:
                            await asyncio.to_thread(warm_catalog_page, app.state)
                        else:
                            await asyncio.to_thread(search_local, store.connect, 'logistics')
                        await asyncio.to_thread(warm_titles, app.state)
                        await asyncio.to_thread(catalog_words, store.connect)
                        await asyncio.to_thread(publishers, app.state)
                        await asyncio.to_thread(speller, app.state)
                        app.state.catalog_warmup = 'ready'
                    except Exception as exc:  # noqa: BLE001 - isolate background catalog warmup failures
                        app.state.catalog_warmup = 'failed'
                        logger.warning('catalog_warmup_failed', extra={'error_type': type(exc).__name__})

                app.state.catalog_warmup = 'warming'
                catalog_task = asyncio.create_task(warm_catalog())

            async def outbox_worker():
                from .services import vector_outbox
                worker_id = f"{node or 'standalone'}:{uuid.uuid4().hex[:8]}"
                poll_interval = 5.0
                last_purge = time.monotonic()
                while True:
                    drained = False
                    try:
                        stats = await asyncio.to_thread(vector_outbox.process_once, store, vectors, worker_id, limit=32)
                        drained = stats.get('claimed', 0) >= 32 and stats.get('succeeded', 0) > 0
                        if time.monotonic() - last_purge >= 3600:
                            await asyncio.to_thread(vector_outbox.purge_done, store, older_than_hours=24)
                            last_purge = time.monotonic()
                    except Unavailable:
                        logger.warning('outbox_worker_store_unavailable', extra={'error_type': 'Unavailable'})
                    except Exception as exc:  # noqa: BLE001
                        logger.warning('outbox_worker_failed', extra={'error_type': type(exc).__name__})
                    if not drained:
                        await asyncio.sleep(poll_interval)

            monitor = asyncio.create_task(heartbeat()) if shared_url or postgres_url else None
            # Drain PostgreSQL outbox automatically only when Qdrant is shared or on a single/primary node,
            # so multi-node embedded or laptop loopback Qdrant instances do not steal events from instabox.
            qdrant_url = os.getenv('QDRANT_URL', '').strip()
            qdrant_host = (urlsplit(qdrant_url).hostname or '').strip().lower() if qdrant_url else ''
            local_laptop_qdrant = node == 'laptop' and qdrant_host in ('localhost', '127.0.0.1', '::1')
            outbox_enabled = (
                bool(postgres_url)
                and not testing
                and os.getenv('ENABLE_VECTORS', 'true').lower() == 'true'
                and os.getenv('ENABLE_OUTBOX_WORKER', 'true').strip().lower() not in ('0', 'false', 'no')
                and (bool(qdrant_url) or not node)
                and not local_laptop_qdrant
            )
            if bool(postgres_url) and not testing and local_laptop_qdrant:
                logger.info('outbox_worker_disabled_for_local_qdrant node=%s', node)
            outbox_task = asyncio.create_task(outbox_worker()) if outbox_enabled else None
            if postgres_url:
                # Only an authorized status request should scan the catalog for aggregates.
                app.state.dashboard_snapshot = DashboardSnapshot(app.state)
            scheduled = not testing and (not node or node == 'instabox')
            mail_task = asyncio.create_task(mail_scheduler()) if scheduled and study_mail.configured() else None
            task = asyncio.create_task(scheduler()) if scheduled else None
            hold_task = (
                asyncio.create_task(hold_release())
                if scheduled and settings.circulation and settings.circulation_hold_days else None
            )
            yield
        finally:
            try:
                # A running SQLite read in a thread cannot be cancelled by asyncio.
                if catalog_task is not None:
                    await catalog_task
                for bg_task in (task, warmup_task, mail_task, hold_task, outbox_task, monitor):
                    if bg_task:
                        bg_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await bg_task
            finally:
                active_queue = getattr(app.state, 'import_queue', import_queue)
                if active_queue is not None:
                    with suppress(Exception):
                        await asyncio.to_thread(active_queue.close)
                active_vectors = getattr(app.state, 'vectors', vectors)
                if active_vectors is not None:
                    with suppress(Exception):
                        await asyncio.to_thread(active_vectors.close)
                if (shared_url or postgres_url) and store is not None:
                    with suppress(Exception):
                        store.close()
                close_integration_client()
                close_channel_client()
                close_llm_client()

    app = FastAPI(
        title='UTH Library Assistant',
        version='1.0.0',
        lifespan=lifespan,
        docs_url='/docs' if testing else None,
        redoc_url='/redoc' if testing else None,
        openapi_url='/openapi.json' if testing else None,
    )
    app.add_exception_handler(RequestValidationError, validation_error)

    async def unhandled_error(request: Request, exc: Exception):
        request_id = getattr(request.state, 'request_id', None) or REQUEST_ID_VAR.get()
        if not request_id or request_id == '-':
            request_id = uuid.uuid4().hex[:16]
        logger.exception(
            'unhandled_exception',
            extra={'request_id': request_id, 'method': request.method, 'path': request.url.path, 'error_type': type(exc).__name__},
        )
        return JSONResponse(
            {'detail': 'Lỗi hệ thống tạm thời.', 'request_id': request_id},
            status_code=500,
            headers={'X-Request-Id': request_id, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'},
        )

    if shared_url or postgres_url:
        @app.exception_handler(Conflict)
        async def conflict(request, exc):
            return JSONResponse({'detail': 'Dữ liệu đã thay đổi. Tải lại trước khi lưu.'}, status_code=409)

        @app.exception_handler(Unavailable)
        async def unavailable(request, exc):
            return JSONResponse({'detail': 'Kho dữ liệu tạm thời mất kết nối.'}, status_code=503)

        # PostgreSQL refuses NUL characters and out-of-range numbers that SQLite stores as they are.
        from psycopg import DataError

        @app.exception_handler(DataError)
        async def unusable_value(request, exc):
            logger.warning('database_rejected_value', extra={'path': request.url.path, 'error_type': type(exc).__name__})
            return JSONResponse({'detail': 'Nội dung có ký tự hoặc giá trị không hợp lệ. Hãy kiểm tra rồi gửi lại.'}, status_code=422)

    app.add_exception_handler(Exception, unhandled_error)
    app.state.settings = settings
    app.state.metrics = metrics
    app.state.chat_metrics = RuntimeMetrics()
    app.state.retrieval_metrics = RetrievalMetrics()
    app.state.sync_manager = SyncManager()
    app.state.outbox_reconcile_lock = threading.Lock()
    app.state.ready_lock = threading.Lock()
    app.state.ready_cache = {'ts': 0.0, 'provider': None, 'model_ready': None}

    app.add_middleware(ConditionalGZipMiddleware, minimum_size=512)
    app.add_middleware(RequestGate, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.origins),
        allow_credentials=True,
        allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
        allow_headers=['Content-Type', 'X-Requested-With', 'X-Library-Session', 'X-Request-Id'],
        expose_headers=['X-Library-Session', 'X-Request-Id', 'Content-Disposition'],
    )
    app.add_middleware(ObservabilityMiddleware, metrics=metrics)

    app.include_router(auth_router, prefix='/api')
    app.include_router(history_router, prefix='/api')
    app.include_router(study_router, prefix='/api')
    app.include_router(chat_router, prefix='/api')
    app.include_router(speech_router, prefix='/api')
    app.include_router(admin_router, prefix='/api')
    app.include_router(knowledge_desk_router, prefix='/api')
    app.include_router(feedback_review_router, prefix='/api')
    app.include_router(library_router, prefix='/api')
    app.include_router(channels_router, prefix='/api')
    app.include_router(catalog_router, prefix='/api')
    if settings.demo_reservations:
        app.include_router(demo_reservations_router, prefix='/api')
    if settings.circulation:
        app.include_router(circulation_router, prefix='/api')
        app.include_router(payments_router, prefix='/api')

    @app.get('/health')
    def health():
        database = True
        knowledge_count = 0
        zalo_ok = False
        try:
            now = today().isoformat()
            store = getattr(app.state.db, '__self__', None)
            postgres = getattr(store, 'postgres', False)
            # PostgreSQL can send the entire count in one round trip. Only
            # open a second connection if Zalo actually needs a stored token.
            with (nullcontext() if postgres else app.state.db()) as db:
                if postgres:
                    knowledge_count = store.query_one(_PUBLISHED_COUNT, (now, now))[0]
                else:
                    knowledge_count = db.execute(_PUBLISHED_COUNT, (now, now)).fetchone()[0]
                try:
                    zalo_ok = zalo_configured(app.state.db if postgres else lambda: nullcontext(db))
                except (OSError, sqlite3.Error, Conflict, Unavailable) as exc:
                    logger.warning('health_zalo_check_failed', extra={'error_type': type(exc).__name__})
        except (OSError, sqlite3.Error, Conflict, Unavailable) as exc:
            database = False
            zalo_ok = False
            logger.warning('health_database_check_failed', extra={'error_type': type(exc).__name__})
        payload = {
            'status': 'ok' if database else 'degraded',
            'version': '1.0.0',
            'database': database,
            'database_engine': 'postgresql' if getattr(app.state.store, 'postgres', False) else 'sqlite',
            'knowledge_count': knowledge_count,
            'capabilities': {
                **({'defense_demo': True} if os.getenv('UTH_DEFENSE_DEMO') == '1' else {}),
                'accounts': True,
                'history': True,
                'admin': True,
                'crawler': True,
                'demo_reservations': settings.demo_reservations,
                'circulation': settings.circulation,
                'catalog_warmup': getattr(app.state, 'catalog_warmup', 'disabled'),
                'password_email': study_mail.configured(),
                'fee_payment': 'vnpay_sandbox' if settings.circulation and vnpay.configured() else None,
                'speech_configured': speech_configured(settings.data_dir, settings.tts_model_dir),
                'vectors': app.state.vectors.status(),
                'llm_provider': provider_name(),
                'llm_degraded': circuit_state()['degraded'],
                'llm_warmup': dict(getattr(app.state, 'llm_warmup', {'enabled': False, 'status': 'disabled'})),
                'library_configured': bool(os.getenv('LIBRARY_RENEW_URL')),
                'library_loans_configured': bool(os.getenv('LIBRARY_LOANS_URL')),
                'messenger_configured': messenger_configured(),
                'zalo_configured': zalo_ok,
            },
        }
        return JSONResponse(payload, status_code=200 if database else 503)

    @app.get('/ready')
    def ready(refresh: Annotated[int, Query(ge=0, le=1)] = 0):
        database = False
        try:
            database = has_published_knowledge(app.state.db)
        except (OSError, sqlite3.Error, Conflict, Unavailable) as exc:
            logger.warning('readiness_database_check_failed', extra={'error_type': type(exc).__name__})
        provider = provider_name()
        if provider == 'none':
            model = True
        elif settings.testing:
            model = bool(check_model()['ready'])
        elif refresh:
            with app.state.ready_lock:
                model = bool(check_model()['ready'])
                cache = app.state.ready_cache
                cache['ts'] = time.monotonic()
                cache['provider'] = provider
                cache['model_ready'] = model
        else:
            now = time.monotonic()
            cache = app.state.ready_cache
            if cache['provider'] == provider and cache['model_ready'] is not None and (now - cache['ts']) < _READY_CACHE_TTL_SECONDS:
                model = cache['model_ready']
            else:
                with app.state.ready_lock:
                    now = time.monotonic()
                    if cache['provider'] == provider and cache['model_ready'] is not None and (now - cache['ts']) < _READY_CACHE_TTL_SECONDS:
                        model = cache['model_ready']
                    else:
                        model = bool(check_model()['ready'])
                        cache['ts'] = time.monotonic()
                        cache['provider'] = provider
                        cache['model_ready'] = model
        available = database and model
        return JSONResponse(
            {**({'cluster': app.state.store.cluster, 'node': node} if shared_url else {}),
             **({'cluster': app.state.store.cluster_id, 'node': node} if postgres_url and node else {}),
             'status': 'ready' if available else 'unavailable', 'checks': {'database': database, 'model': model}},
            status_code=200 if available else 503,
        )

    register_verifier_route(app)

    dist = ROOT.parent / 'frontend' / 'dist'
    if dist.is_dir():
        mimetypes.add_type('image/webp', '.webp')
        mimetypes.add_type('font/woff2', '.woff2')
        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')

    return app


app = create_app()
