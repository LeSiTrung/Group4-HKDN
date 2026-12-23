"""Authenticated incoming text webhooks; no library transaction tools exposed."""

import hashlib
import hmac
import html
import inspect
import json
import logging
import os
import re
import sqlite3
import threading
import time
import weakref
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit

import anyio
import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse

from ..database.shared import Conflict, Unavailable
from ..services import dialog_memory
from ..services.http_client import ClientPool
from ..services.meant import history_as_meant, reply_as_meant

try:
    import psycopg as _psycopg
    from psycopg_pool import PoolTimeout as _PgPoolTimeout
    _DB_ERRORS: tuple[type[BaseException], ...] = (
        sqlite3.Error, Conflict, OSError, _psycopg.Error, _PgPoolTimeout,
    )
except ImportError:
    _DB_ERRORS = (sqlite3.Error, Conflict, OSError)

router = APIRouter(tags=['channels'])
logger = logging.getLogger('app.api.channels')

MAX_BODY = 262144
MAX_REPLY_CHARS = 2000
MAX_EVENTS_PER_REQUEST = 20
MAX_EVENT_AGE_SECONDS = 300
MAX_FUTURE_SKEW_SECONDS = 30
REPLAY_CACHE_TTL_SECONDS = float(MAX_EVENT_AGE_SECONDS + MAX_FUTURE_SKEW_SECONDS)
MAX_REPLAY_ENTRIES = 8192
MAX_TRACKED_SENDERS = 4096
MAX_ACTIVE_SENDER_LOCKS = 512
SENDER_RATE_LIMIT = 12
GLOBAL_RATE_LIMIT = 120
RATE_LIMIT_WINDOW_SECONDS = 60.0
MAX_CONCURRENT_ANSWERS = 16
MAX_CONCURRENT_DELIVERIES = 20

MESSENGER_REQUIRED_ENV = (
    'MESSENGER_APP_SECRET',
    'MESSENGER_VERIFY_TOKEN',
    'MESSENGER_PAGE_ID',
    'MESSENGER_PAGE_ACCESS_TOKEN',
    'MESSENGER_GRAPH_VERSION',
)
ZALO_WEBHOOK_REQUIRED_ENV = (
    'ZALO_APP_ID',
    'ZALO_OA_SECRET_KEY',
    'ZALO_OA_ID',
)
ZALO_OAUTH_URL = 'https://oauth.zaloapp.com/v4/oa/access_token'
_ZALO_EXPIRED_ERRORS = frozenset({-216, -124})
_ZALO_TOKEN_CACHE_TTL_SECONDS = 30.0
_ZALO_TOKEN_NEG_CACHE_TTL_SECONDS = 15.0

_MESSENGER_SIGNATURE_RE = re.compile(r'^sha256=([0-9a-fA-F]{64})$')
_ZALO_SIGNATURE_RE = re.compile(r'^(?:mac=)?([0-9a-fA-F]{64})$')
_CHALLENGE_RE = re.compile(r'^[A-Za-z0-9._-]{1,200}$')
_ASCII_DIGITS_RE = re.compile(r'^[0-9]{1,20}$')
_TIMESTAMP_STR_RE = re.compile(r'^[0-9]{10,16}$')
_ZALO_VERIFIER_NAME_RE = re.compile(r'^zalo_verifier[A-Za-z0-9_-]{4,128}\.html$')
_ZALO_VERIFIER_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{8,256}$')
_MARKDOWN_LINK_RE = re.compile(r'\[([^\]\n]{1,200})\]\(([^\s)]{1,512})\)')
_UNCLOSED_MARKDOWN_LINK_RE = re.compile(r'\[([^\]\n]{1,200})\]\([^\s)]{1,512}')
_URL_SPAN_RE = re.compile(
    r'\[[^\]\n]{1,200}\]\((?:https?://|www\.)[^\s)]+\)'
    r'|(?:https?://|(?<![A-Za-z0-9_])www\.)[^\s<>\]"\'\u201d\u00bb]+',
    re.IGNORECASE,
)
_MARKDOWN_BOLD_RE = re.compile(r'\*\*([^*\n]+?)\*\*')
_SENTENCE_END_RE = re.compile(r'[.!?](?=\s|$)')
_CONTROL_AND_ZW_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200d\ufeff]')

_ZALO_NON_TEXT_EVENTS = frozenset({
    'user_send_image',
    'user_send_file',
    'user_send_audio',
    'user_send_video',
    'user_send_sticker',
    'user_send_gif',
})
_RESET_COMMANDS = frozenset({
    '/reset',
    '/new',
    'reset',
    'bắt đầu lại',
    'bat dau lai',
    'cuộc trò chuyện mới',
    'cuoc tro chuyen moi',
    'làm mới hội thoại',
    'lam moi hoi thoai',
})
_WELCOME_REPLY = (
    'Chào bạn! Mình là Trợ lý Thư viện UTH. Mình có thể hỗ trợ:\n'
    '• Tra cứu sách, giáo trình, tài liệu số (ví dụ: "Tìm sách Python", "Tìm tài liệu số về logistics").\n'
    '• Hỏi giờ mở cửa các cơ sở, quy định mượn–trả, gia hạn và hướng dẫn OPAC.\n'
    'Gửi "/reset" bất cứ lúc nào để bắt đầu cuộc trò chuyện mới.'
)
_NON_TEXT_REPLY = (
    'Mình hiện chỉ hỗ trợ tin nhắn văn bản. '
    'Bạn hãy nhập câu hỏi về dịch vụ Thư viện UTH hoặc tên sách/chủ đề cần tra cứu nhé!'
)
_RESET_REPLY = (
    'Mình đã làm mới cuộc trò chuyện. '
    'Bạn cần tra cứu tài liệu hay hỏi thông tin gì về Thư viện UTH?'
)
_RATE_LIMIT_REPLY = (
    'Bạn gửi tin nhắn hơi nhanh. Vui lòng chờ một lát rồi thử lại nhé!'
)

_CHANNEL_SESSIONS_MAX = 512
_CHANNEL_SESSION_TTL = 1800.0
_CHANNEL_HISTORY_MAX_TURNS = 12
_CHANNEL_SESSION_MAX_CHARS = 8000
_EMPTY_PROFILE = dialog_memory.Profile()

_pool = ClientPool()
_client = _pool.borrow
_zalo_token_lock = threading.Lock()
_runtime_lock = threading.Lock()


@dataclass
class _SessionEntry:
    expires_at: float
    turns: list[dict]
    summary: dialog_memory.Summary


@dataclass
class _ValidatedEvent:
    recipient: str
    message_id: str
    event_key: str
    sender_key: str
    kind: str  # 'direct' | 'reset' | 'text'
    clean_text: str = ''
    direct_reply: str | None = None
    clear_session: bool = False
    initial_status: str = 'uncertain'


class _ChannelRuntime:
    """Isolated per-app runtime state for replay protection, rate limiting, sessions, and caches."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.payload_replays: OrderedDict[tuple[str, str], float] = OrderedDict()
        self.claimed_events: OrderedDict[str, float] = OrderedDict()
        self.sender_hits: OrderedDict[str, tuple[deque[float], float]] = OrderedDict()
        self.global_hits: deque[float] = deque()
        self.sessions: OrderedDict[str, _SessionEntry] = OrderedDict()
        self._sender_locks_guard = threading.Lock()
        self._sender_locks_cond = threading.Condition(self._sender_locks_guard)
        self._active_sender_locks: dict[str, list] = {}
        self.answer_semaphore = threading.BoundedSemaphore(MAX_CONCURRENT_ANSWERS)
        self.events_table_ready = False
        self.zalo_token_cache: tuple[float, dict | None] | None = None
        self.zalo_token_load_lock = threading.Lock()
        self.answer_sig_cache: tuple[object, bool] | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._executor_finalizer: weakref.finalize | None = None

    def clear(self) -> None:
        with self.lock:
            self.payload_replays.clear()
            self.claimed_events.clear()
            self.sender_hits.clear()
            self.global_hits.clear()
            self.sessions.clear()
            self.events_table_ready = False
            self.zalo_token_cache = None
            self.answer_sig_cache = None
            executor = self._executor
            finalizer = self._executor_finalizer
            self._executor = None
            self._executor_finalizer = None
        if finalizer is not None:
            finalizer.detach()
        if executor is not None:
            executor.shutdown(wait=True)

    def get_executor(self) -> ThreadPoolExecutor:
        with self.lock:
            if self._executor is None:
                executor = ThreadPoolExecutor(
                    max_workers=MAX_CONCURRENT_DELIVERIES,
                    thread_name_prefix='channel-worker',
                )
                self._executor = executor
                self._executor_finalizer = weakref.finalize(self, executor.shutdown, wait=False)
            return self._executor

    @staticmethod
    def _prune_expired_ttl(cache: OrderedDict, now: float) -> None:
        while cache:
            _, oldest_expires = next(iter(cache.items()))
            if oldest_expires > now:
                break
            cache.popitem(last=False)

    def _prune_expired_sender_hits(self, now: float, cutoff: float) -> None:
        while self.sender_hits:
            _, (timestamps, notified_until) = next(iter(self.sender_hits.items()))
            if (timestamps and timestamps[-1] > cutoff) or notified_until > now:
                break
            self.sender_hits.popitem(last=False)

    def prune_expired_sessions(self, now: float) -> None:
        while self.sessions:
            _, oldest_entry = next(iter(self.sessions.items()))
            if oldest_entry.expires_at > now:
                break
            self.sessions.popitem(last=False)

    @contextmanager
    def sender_lock(self, sender_key: str):
        with self._sender_locks_cond:
            entry = self._active_sender_locks.get(sender_key)
            while entry is None and len(self._active_sender_locks) >= MAX_ACTIVE_SENDER_LOCKS:
                self._sender_locks_cond.wait()
                entry = self._active_sender_locks.get(sender_key)
            if entry is None:
                lock = threading.Lock()
                entry = [lock, 1]
                self._active_sender_locks[sender_key] = entry
            else:
                lock = entry[0]
                entry[1] += 1
        acquired = False
        try:
            lock.acquire()
            acquired = True
            yield lock
        finally:
            if acquired:
                lock.release()
            with self._sender_locks_cond:
                current = self._active_sender_locks.get(sender_key)
                if current is entry:
                    entry[1] -= 1
                    if entry[1] <= 0:
                        self._active_sender_locks.pop(sender_key, None)
                        self._sender_locks_cond.notify()

    def is_payload_replayed(self, channel: str, body_hash: str) -> bool:
        key = (channel, body_hash)
        now = time.monotonic()
        with self.lock:
            self._prune_expired_ttl(self.payload_replays, now)
            expires = self.payload_replays.get(key)
            if expires is None:
                return False
            if expires <= now:
                self.payload_replays.pop(key, None)
                return False
            return True

    def mark_payload_seen(self, channel: str, body_hash: str) -> bool:
        """Atomically record a verified payload hash; return False if already seen within TTL."""
        key = (channel, body_hash)
        now = time.monotonic()
        with self.lock:
            self._prune_expired_ttl(self.payload_replays, now)
            expires = self.payload_replays.get(key)
            if expires is not None and expires > now:
                return False
            while len(self.payload_replays) >= MAX_REPLAY_ENTRIES and key not in self.payload_replays:
                self.payload_replays.popitem(last=False)
            self.payload_replays[key] = now + REPLAY_CACHE_TTL_SECONDS
            self.payload_replays.move_to_end(key)
            return True

    def is_event_claimed(self, event_key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            self._prune_expired_ttl(self.claimed_events, now)
            expires = self.claimed_events.get(event_key)
            if expires is None:
                return False
            if expires <= now:
                self.claimed_events.pop(event_key, None)
                return False
            return True

    def mark_events_claimed(self, event_keys: list[str]) -> None:
        if not event_keys:
            return
        now = time.monotonic()
        expires = now + REPLAY_CACHE_TTL_SECONDS
        with self.lock:
            self._prune_expired_ttl(self.claimed_events, now)
            for key in event_keys:
                while len(self.claimed_events) >= MAX_REPLAY_ENTRIES and key not in self.claimed_events:
                    self.claimed_events.popitem(last=False)
                self.claimed_events[key] = expires
                self.claimed_events.move_to_end(key)

    def check_rate_limit(self, sender_key: str) -> str:
        """Check per-sender and global sliding-window caps; returns 'allow', 'sender_notify', or 'drop'."""
        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW_SECONDS
        with self.lock:
            while self.global_hits and self.global_hits[0] <= cutoff:
                self.global_hits.popleft()
            self._prune_expired_sender_hits(now, cutoff)
            if len(self.global_hits) >= GLOBAL_RATE_LIMIT:
                return 'drop'

            entry = self.sender_hits.get(sender_key)
            if entry is None:
                timestamps: deque[float] = deque()
                notified_until = 0.0
            else:
                timestamps, notified_until = entry
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()

            if len(timestamps) >= SENDER_RATE_LIMIT:
                should_notify = now >= notified_until
                if should_notify:
                    self.sender_hits[sender_key] = (timestamps, now + RATE_LIMIT_WINDOW_SECONDS)
                    self.sender_hits.move_to_end(sender_key)
                    return 'sender_notify'
                self.sender_hits[sender_key] = (timestamps, notified_until)
                return 'drop'

            if entry is None:
                while len(self.sender_hits) >= MAX_TRACKED_SENDERS:
                    self.sender_hits.popitem(last=False)
            timestamps.append(now)
            self.sender_hits[sender_key] = (timestamps, notified_until)
            self.sender_hits.move_to_end(sender_key)
            self.global_hits.append(now)
            return 'allow'


_fallback_runtime = _ChannelRuntime()
_runtimes: weakref.WeakSet[_ChannelRuntime] = weakref.WeakSet()


def _get_runtime(state) -> _ChannelRuntime:
    if state is None:
        return _fallback_runtime
    runtime = getattr(state, '_channel_runtime', None)
    if runtime is not None:
        return runtime
    with _runtime_lock:
        runtime = getattr(state, '_channel_runtime', None)
        if runtime is None:
            runtime = _ChannelRuntime()
            try:
                state._channel_runtime = runtime
            except AttributeError:
                return _fallback_runtime
            _runtimes.add(runtime)
        return runtime


def close_client() -> None:
    _pool.close()
    clear_sessions()


def clear_sessions() -> None:
    _fallback_runtime.clear()
    with _runtime_lock:
        active = list(_runtimes)
    for runtime in active:
        runtime.clear()


def _env(name: str) -> str:
    return os.getenv(name, '').strip()


def _config(*names):
    values = [_env(name) for name in names]
    if not all(values):
        raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')
    return values


def _safe_header_token(value: str) -> str:
    if not value or not value.isascii() or '\r' in value or '\n' in value:
        raise ValueError('Invalid channel token')
    return value


def _safe_error_code(value) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _ensure_token_table(connection) -> None:
    connection.execute(
        'CREATE TABLE IF NOT EXISTS channel_tokens ('
        'channel TEXT PRIMARY KEY, access_token TEXT NOT NULL, '
        "refresh_token TEXT NOT NULL DEFAULT '', "
        'expires_at INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL)'
    )


def _read_stored_token(db_factory, channel: str) -> dict | None:
    if not callable(db_factory):
        return None
    try:
        with db_factory() as connection:
            exists = getattr(connection, 'postgres', False) or connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='channel_tokens'"
            ).fetchone()
            if not exists:
                return None
            row = connection.execute(
                'SELECT access_token, refresh_token, expires_at, updated_at '
                'FROM channel_tokens WHERE channel=?',
                (channel,),
            ).fetchone()
            return dict(row) if row is not None else None
    except _DB_ERRORS:
        return None


def _invalidate_zalo_token_caches() -> None:
    with _fallback_runtime.lock:
        _fallback_runtime.zalo_token_cache = None
    with _runtime_lock:
        active = list(_runtimes)
    for runtime in active:
        with runtime.lock:
            runtime.zalo_token_cache = None


def _save_stored_token(
    db_factory,
    channel: str,
    access_token: str,
    refresh_token: str,
    expires_at: int,
) -> None:
    if not callable(db_factory):
        return
    try:
        with db_factory() as connection:
            if not getattr(connection, 'postgres', False):
                _ensure_token_table(connection)
            connection.execute('BEGIN IMMEDIATE')
            connection.execute(
                'INSERT INTO channel_tokens(channel, access_token, refresh_token, expires_at, updated_at) '
                'VALUES (?, ?, ?, ?, ?) '
                'ON CONFLICT(channel) DO UPDATE SET '
                'access_token=excluded.access_token, '
                "refresh_token=CASE WHEN excluded.refresh_token != '' THEN excluded.refresh_token ELSE channel_tokens.refresh_token END, "
                'expires_at=excluded.expires_at, '
                'updated_at=excluded.updated_at',
                (channel, access_token, refresh_token, int(expires_at), int(time.time())),
            )
    except _DB_ERRORS as exc:
        logger.warning('channel_token_persist_failed', extra={'error_type': type(exc).__name__})
    finally:
        if channel == 'zalo':
            _invalidate_zalo_token_caches()


def messenger_missing_env() -> list[str]:
    return [name for name in MESSENGER_REQUIRED_ENV if not _env(name)]


def messenger_configured() -> bool:
    return not messenger_missing_env()


def zalo_auto_refresh_configured(db_factory=None) -> bool:
    if not (_env('ZALO_APP_ID') and _env('ZALO_APP_SECRET_KEY')):
        return False
    if _env('ZALO_REFRESH_TOKEN'):
        return True
    stored = _read_stored_token(db_factory, 'zalo')
    return bool(stored and stored.get('refresh_token'))


def _has_zalo_env_token_source() -> bool:
    if _env('ZALO_ACCESS_TOKEN'):
        return True
    return bool(_env('ZALO_APP_ID') and _env('ZALO_APP_SECRET_KEY') and _env('ZALO_REFRESH_TOKEN'))


def _has_zalo_token_source(db_factory=None) -> bool:
    if _has_zalo_env_token_source():
        return True
    has_oauth_app = bool(_env('ZALO_APP_ID') and _env('ZALO_APP_SECRET_KEY'))
    stored = _read_stored_token(db_factory, 'zalo')
    if not stored:
        return False
    return bool(stored.get('access_token') or (has_oauth_app and stored.get('refresh_token')))


def zalo_missing_env(db_factory=None) -> list[str]:
    missing = [name for name in ZALO_WEBHOOK_REQUIRED_ENV if not _env(name)]
    if not _has_zalo_token_source(db_factory):
        missing.append('ZALO_ACCESS_TOKEN')
    return missing


def zalo_configured(db_factory=None) -> bool:
    # A stored token cannot make an incomplete webhook configuration usable.
    return all(_env(name) for name in ZALO_WEBHOOK_REQUIRED_ENV) and _has_zalo_token_source(db_factory)


def channel_event_stats(db_factory) -> dict:
    empty_bucket = {'total': 0, 'sent': 0, 'failed': 0, 'uncertain': 0, 'processing': 0}
    stats = {
        **empty_bucket,
        'by_channel': {
            'messenger': dict(empty_bucket),
            'zalo': dict(empty_bucket),
        },
    }
    if not callable(db_factory):
        return stats
    try:
        with db_factory() as connection:
            exists = getattr(connection, 'postgres', False) or connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='channel_events'"
            ).fetchone()
            if not exists:
                return stats
            rows = connection.execute(
                'SELECT channel, status, COUNT(*) FROM channel_events GROUP BY channel, status'
            ).fetchall()
    except _DB_ERRORS:
        return stats
    for row in rows:
        channel_name, status_name, count = str(row[0]), str(row[1]), int(row[2])
        stats['total'] += count
        if status_name in stats:
            stats[status_name] += count
        bucket = stats['by_channel'].setdefault(channel_name, dict(empty_bucket))
        bucket['total'] += count
        if status_name in bucket:
            bucket[status_name] += count
    return stats


def channel_readiness(db_factory=None) -> dict:
    missing = zalo_missing_env(db_factory)
    return {
        'messenger': messenger_configured(),
        'zalo': not missing,
        'messenger_missing': messenger_missing_env(),
        'zalo_missing': missing,
        'zalo_auto_refresh': zalo_auto_refresh_configured(db_factory),
        'events': channel_event_stats(db_factory),
    }


def render_zalo_verifier(filename: str) -> str | None:
    """Return configured Zalo site verification HTML when filename matches exact env setting."""
    expected_name = _env('ZALO_VERIFIER_FILENAME')
    if not expected_name or not _ZALO_VERIFIER_NAME_RE.fullmatch(expected_name):
        return None
    if not hmac.compare_digest(filename.encode('utf-8'), expected_name.encode('utf-8')):
        return None
    raw_html = os.getenv('ZALO_VERIFIER_CONTENT', '')
    if raw_html.strip():
        return raw_html[:8192]
    meta_token = _env('ZALO_SITE_VERIFICATION')
    if meta_token and _ZALO_VERIFIER_TOKEN_RE.fullmatch(meta_token):
        safe_token = html.escape(meta_token, quote=True)
        return (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            f'  <meta property="zalo-platform-site-verification" content="{safe_token}" />\n'
            '</head>\n<body>There Is No Limit To The Power Of Loving!</body>\n</html>\n'
        )
    return None


def _reject_json_constant(_value: str):
    raise ValueError('Invalid JSON constant')


def _check_content_length(request: Request) -> None:
    headers = request.headers.getlist('content-length')
    if not headers:
        return
    if len(headers) > 1 and len(set(headers)) > 1:
        raise HTTPException(400, 'Content-Length không hợp lệ.')
    raw_value = headers[0].strip()
    if not _ASCII_DIGITS_RE.fullmatch(raw_value):
        raise HTTPException(400, 'Content-Length không hợp lệ.')
    if int(raw_value) > MAX_BODY:
        raise HTTPException(413, 'Webhook vượt giới hạn dung lượng.')


async def _body(request: Request) -> bytes:
    _check_content_length(request)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY:
            raise HTTPException(413, 'Webhook vượt giới hạn dung lượng.')
    return bytes(body)


def _json(raw: bytes) -> dict:
    try:
        value = json.loads(raw, parse_constant=_reject_json_constant)
        if not isinstance(value, dict):
            raise TypeError
        return value
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise HTTPException(400, 'Webhook JSON không hợp lệ.') from None


def _fresh(timestamp) -> bool:
    """Validate millisecond webhook timestamps strictly against past age and future clock skew."""
    if isinstance(timestamp, bool):
        return False
    if isinstance(timestamp, int):
        ts_ms = timestamp
    elif isinstance(timestamp, str):
        if not _TIMESTAMP_STR_RE.fullmatch(timestamp):
            return False
        ts_ms = int(timestamp)
    else:
        return False
    if ts_ms <= 0:
        return False
    age = time.time() - (ts_ms / 1000.0)
    return -MAX_FUTURE_SKEW_SECONDS <= age <= MAX_EVENT_AGE_SECONDS


def _extract_id(value) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        return None
    if not text.strip() or len(text) > 200:
        return None
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:
        return None
    return text


def _resolve_state(state_or_request):
    app = getattr(state_or_request, 'app', None)
    return app.state if app is not None else state_or_request


def _event_key(channel: str, recipient: str, message_id: str) -> str:
    canonical = json.dumps([channel, recipient, message_id], separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def _sender_key(channel: str, recipient: str) -> str:
    canonical = json.dumps(['sender', channel, recipient], separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def _ensure_events_table(connection, runtime: _ChannelRuntime | None) -> None:
    if runtime is not None and runtime.events_table_ready:
        return
    if not getattr(connection, 'postgres', False):
        connection.execute(
            'CREATE TABLE IF NOT EXISTS channel_events ('
            'event_key TEXT PRIMARY KEY, channel TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL)'
        )
    if runtime is not None:
        runtime.events_table_ready = True


def _claim(state_or_request, channel, recipient, message_id, *, initial_status: str = 'uncertain'):
    state = _resolve_state(state_or_request)
    runtime = _get_runtime(state)
    event_key = _event_key(channel, recipient, message_id)
    now_ts = int(time.time())
    try:
        with state.db() as connection:
            is_pg = bool(getattr(connection, 'postgres', False))
            try:
                if not runtime.events_table_ready:
                    _ensure_events_table(connection, runtime)
                connection.execute('BEGIN IMMEDIATE')
                cursor = connection.execute(
                    'INSERT INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?) ON CONFLICT(event_key) DO NOTHING',
                    (event_key, channel, initial_status, now_ts),
                )
            except sqlite3.OperationalError as op_exc:
                if is_pg or isinstance(op_exc, Unavailable):
                    raise
                runtime.events_table_ready = False
                _ensure_events_table(connection, runtime)
                connection.execute('BEGIN IMMEDIATE')
                cursor = connection.execute(
                    'INSERT INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?) ON CONFLICT(event_key) DO NOTHING',
                    (event_key, channel, initial_status, now_ts),
                )
            claimed = cursor.rowcount == 1
    except _DB_ERRORS as exc:
        logger.warning('channel_claim_failed', extra={'error_type': type(exc).__name__})
        return None
    runtime.mark_events_claimed([event_key])
    return event_key if claimed else None


def _claim_batch(state, channel: str, items: list[tuple[str, str]]) -> set[str]:
    """Claim multiple (event_key, initial_status) rows in a single DB transaction."""
    if not items:
        return set()
    runtime = _get_runtime(state)
    now_ts = int(time.time())
    claimed: set[str] = set()
    try:
        with state.db() as connection:
            is_pg = bool(getattr(connection, 'postgres', False))
            try:
                if not runtime.events_table_ready:
                    _ensure_events_table(connection, runtime)
                connection.execute('BEGIN IMMEDIATE')
                for event_key, initial_status in items:
                    cursor = connection.execute(
                        'INSERT INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?) ON CONFLICT(event_key) DO NOTHING',
                        (event_key, channel, initial_status, now_ts),
                    )
                    if cursor.rowcount == 1:
                        claimed.add(event_key)
            except sqlite3.OperationalError as op_exc:
                if is_pg or isinstance(op_exc, Unavailable):
                    raise
                runtime.events_table_ready = False
                _ensure_events_table(connection, runtime)
                connection.execute('BEGIN IMMEDIATE')
                claimed.clear()
                for event_key, initial_status in items:
                    cursor = connection.execute(
                        'INSERT INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?) ON CONFLICT(event_key) DO NOTHING',
                        (event_key, channel, initial_status, now_ts),
                    )
                    if cursor.rowcount == 1:
                        claimed.add(event_key)
    except _DB_ERRORS as exc:
        logger.warning('channel_claim_failed', extra={'error_type': type(exc).__name__})
        return set()
    runtime.mark_events_claimed([event_key for event_key, _ in items])
    return claimed


def _status(state_or_request, event_key, state_value):
    state = _resolve_state(state_or_request)
    try:
        with state.db() as connection:
            connection.execute('UPDATE channel_events SET status=? WHERE event_key=?', (state_value, event_key))
    except _DB_ERRORS as exc:
        logger.warning('channel_status_update_failed', extra={'error_type': type(exc).__name__})


def _turn_char_len(turn: dict) -> int:
    return len(str(turn.get('content', ''))) + len(str(turn.get('context_query', '')))


def _compact_session_summary(summary: dialog_memory.Summary) -> dialog_memory.Summary:
    compactor = getattr(dialog_memory, 'compact_summary', None)
    if callable(compactor):
        return compactor(summary)
    return summary.model_copy(deep=True)


def _get_session(state, channel: str, recipient: str) -> tuple[list[dict], dialog_memory.Summary]:
    runtime = _get_runtime(state)
    key = _sender_key(channel, recipient)
    now = time.monotonic()
    with runtime.lock:
        runtime.prune_expired_sessions(now)
        entry = runtime.sessions.get(key)
        if entry is None:
            return [], dialog_memory.Summary()
        if entry.expires_at <= now:
            runtime.sessions.pop(key, None)
            return [], dialog_memory.Summary()
        return [dict(turn) for turn in entry.turns], entry.summary.model_copy(deep=True)


def _get_session_history(state, channel: str, recipient: str) -> list[dict]:
    history, _ = _get_session(state, channel, recipient)
    return history


def _clear_session(state, channel: str, recipient: str) -> None:
    runtime = _get_runtime(state)
    key = _sender_key(channel, recipient)
    with runtime.lock:
        runtime.sessions.pop(key, None)


def _append_session_turn(
    state,
    channel: str,
    recipient: str,
    user_text: str,
    result: dict,
    *,
    summary: dialog_memory.Summary | None = None,
) -> None:
    runtime = _get_runtime(state)
    key = _sender_key(channel, recipient)
    now = time.monotonic()
    books = result.get('books') if isinstance(result.get('books'), list) else []
    book_ids = [
        book['id']
        for book in books[:5]
        if isinstance(book, dict)
        and isinstance(book.get('id'), int)
        and not isinstance(book.get('id'), bool)
        and book['id'] > 0
    ]
    list_book_ids = [
        item for item in (result.get('list_book_ids') or [])[:5]
        if isinstance(item, int) and not isinstance(item, bool) and item > 0
    ]
    assistant_turn: dict = {'role': 'assistant', 'content': str(result.get('answer') or '')[:1500]}
    if book_ids:
        assistant_turn['book_ids'] = book_ids
    if list_book_ids:
        assistant_turn['list_book_ids'] = list_book_ids
    context_query = result.get('context_query')
    if isinstance(context_query, str) and context_query.strip():
        assistant_turn['context_query'] = context_query.strip()[:300]
    with runtime.lock:
        runtime.prune_expired_sessions(now)
        entry = runtime.sessions.get(key)
        if entry is not None and entry.expires_at > now:
            turns = list(entry.turns)
            active_summary = summary if summary is not None else entry.summary
        else:
            turns = []
            active_summary = summary if summary is not None else dialog_memory.Summary()
        active_summary = _compact_session_summary(active_summary)
        turns.append({'role': 'user', 'content': user_text[:1000]})
        turns.append(assistant_turn)
        turns = turns[-_CHANNEL_HISTORY_MAX_TURNS:]
        max_chars = _CHANNEL_SESSION_MAX_CHARS
        total_chars = sum(_turn_char_len(turn) for turn in turns)
        while len(turns) > 2 and total_chars > max_chars:
            drop = 2 if len(turns) >= 4 else 1
            for _ in range(drop):
                total_chars -= _turn_char_len(turns.pop(0))
        if total_chars > max_chars:
            while len(turns) > 1 and total_chars > max_chars:
                total_chars -= _turn_char_len(turns.pop(0))
            if turns and total_chars > max_chars:
                excess = total_chars - max_chars
                if 'context_query' in turns[0]:
                    cq = str(turns[0]['context_query'])
                    cut = min(len(cq), excess)
                    turns[0]['context_query'] = cq[:len(cq) - cut]
                    excess -= cut
                if excess > 0:
                    content = str(turns[0].get('content', ''))
                    turns[0]['content'] = content[:max(0, len(content) - excess)]
        while len(runtime.sessions) >= _CHANNEL_SESSIONS_MAX and key not in runtime.sessions:
            runtime.sessions.popitem(last=False)
        runtime.sessions[key] = _SessionEntry(
            expires_at=now + _CHANNEL_SESSION_TTL,
            turns=turns,
            summary=active_summary,
        )
        runtime.sessions.move_to_end(key)


def _read_cached_zalo_token(state, db_factory) -> dict | None:
    if not callable(db_factory):
        return None
    runtime = _get_runtime(state)
    now = time.monotonic()
    with runtime.lock:
        cached = runtime.zalo_token_cache
        if cached is not None and now < cached[0]:
            return dict(cached[1]) if cached[1] is not None else None
    with runtime.zalo_token_load_lock:
        now = time.monotonic()
        with runtime.lock:
            cached = runtime.zalo_token_cache
            if cached is not None and now < cached[0]:
                return dict(cached[1]) if cached[1] is not None else None
        stored = _read_stored_token(db_factory, 'zalo')
        if stored and stored.get('access_token'):
            expires_at = int(stored.get('expires_at') or 0)
            ttl = _ZALO_TOKEN_CACHE_TTL_SECONDS
            if expires_at > 0:
                remaining = (expires_at - 300) - time.time()
                ttl = max(0.0, min(ttl, remaining))
            if ttl > 0:
                with runtime.lock:
                    runtime.zalo_token_cache = (time.monotonic() + ttl, dict(stored))
            return stored
        # Only cache negative lookup briefly when env fallback exists so DB writes aren't missed on cold setup.
        if _env('ZALO_ACCESS_TOKEN'):
            with runtime.lock:
                runtime.zalo_token_cache = (time.monotonic() + _ZALO_TOKEN_NEG_CACHE_TTL_SECONDS, None)
        return stored


def _resolve_zalo_token(state) -> tuple[str, bool]:
    db_factory = getattr(state, 'db', None) if state is not None else None
    stored = _read_cached_zalo_token(state, db_factory)
    if stored and stored.get('access_token'):
        expires_at = int(stored.get('expires_at') or 0)
        needs_refresh = expires_at > 0 and time.time() >= (expires_at - 300)
        return str(stored['access_token']), needs_refresh
    env_token = _env('ZALO_ACCESS_TOKEN')
    if env_token:
        return env_token, False
    return '', True


def _refresh_zalo_token(state, client: httpx.Client, *, failed_token: str | None = None) -> str | None:
    db_factory = getattr(state, 'db', None) if state is not None else None
    with _zalo_token_lock:
        stored = _read_stored_token(db_factory, 'zalo')
        if stored and stored.get('access_token'):
            expires_at = int(stored.get('expires_at') or 0)
            still_valid = expires_at == 0 or time.time() < (expires_at - 300)
            if still_valid and stored['access_token'] != failed_token:
                if state is not None:
                    runtime = _get_runtime(state)
                    with runtime.lock:
                        runtime.zalo_token_cache = (time.monotonic() + _ZALO_TOKEN_CACHE_TTL_SECONDS, dict(stored))
                return str(stored['access_token'])
        app_id = _env('ZALO_APP_ID')
        app_secret = _env('ZALO_APP_SECRET_KEY')
        refresh_token = (
            str(stored['refresh_token'])
            if (stored and stored.get('refresh_token'))
            else _env('ZALO_REFRESH_TOKEN')
        )
        if not (app_id and app_secret and refresh_token):
            return None
        try:
            safe_secret = _safe_header_token(app_secret)
            response = client.post(
                ZALO_OAUTH_URL,
                headers={
                    'secret_key': safe_secret,
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                data={
                    'refresh_token': refresh_token,
                    'app_id': app_id,
                    'grant_type': 'refresh_token',
                },
            )
            data = response.json()
        except (httpx.HTTPError, ValueError, TypeError, RecursionError) as exc:
            logger.warning('zalo_token_refresh_failed', extra={'error_type': type(exc).__name__})
            return None
        if response.status_code != 200 or not isinstance(data, dict) or not isinstance(data.get('access_token'), str) or not data['access_token'].strip():
            err_code = _safe_error_code(data.get('error')) if isinstance(data, dict) else None
            logger.warning(
                'zalo_token_refresh_rejected',
                extra={'error_type': f'http_{response.status_code}_err_{err_code}'},
            )
            return None
        new_access = data['access_token'].strip()
        new_refresh = data['refresh_token'].strip() if isinstance(data.get('refresh_token'), str) and data['refresh_token'].strip() else refresh_token
        try:
            expires_in = int(data.get('expires_in', 90000))
        except (TypeError, ValueError):
            expires_in = 90000
        expires_at = int(time.time()) + max(60, expires_in)
        _save_stored_token(db_factory, 'zalo', new_access, new_refresh, expires_at)
        if state is not None:
            runtime = _get_runtime(state)
            with runtime.lock:
                runtime.zalo_token_cache = (
                    time.monotonic() + _ZALO_TOKEN_CACHE_TTL_SECONDS,
                    {
                        'access_token': new_access,
                        'refresh_token': new_refresh,
                        'expires_at': expires_at,
                        'updated_at': int(time.time()),
                    },
                )
        logger.info('zalo_token_refreshed')
        return new_access


def _safe_json_body(response: httpx.Response):
    try:
        return response.json()
    except (ValueError, TypeError, RecursionError):
        return None


def _deliver(channel: str, recipient: str, answer: str, *, state=None) -> str:
    safe_answer = answer if len(answer) <= MAX_REPLY_CHARS else _truncate_clean(answer, MAX_REPLY_CHARS)
    with _client() as client:
        if channel == 'messenger':
            token, page, version = _config('MESSENGER_PAGE_ACCESS_TOKEN', 'MESSENGER_PAGE_ID', 'MESSENGER_GRAPH_VERSION')
            if not re.fullmatch(r'v\d+\.\d+', version) or not re.fullmatch(r'[A-Za-z0-9_-]+', page):
                raise ValueError('Invalid channel configuration')
            safe_token = _safe_header_token(token)
            response = client.post(
                f'https://graph.facebook.com/{version}/{page}/messages',
                headers={'Authorization': 'Bearer ' + safe_token},
                json={'recipient': {'id': recipient}, 'messaging_type': 'RESPONSE', 'message': {'text': safe_answer}},
            )
            data = _safe_json_body(response)
            if response.status_code == 200 and isinstance(data, dict) and isinstance(data.get('message_id'), str) and bool(data['message_id']):
                return 'sent'
            err_obj = data.get('error') if isinstance(data, dict) and isinstance(data.get('error'), dict) else {}
            err_code = _safe_error_code(err_obj.get('code'))
            err_subcode = _safe_error_code(err_obj.get('error_subcode'))
            logger.warning(
                'channel_send_rejected',
                extra={'error_type': f'messenger_http_{response.status_code}_code_{err_code}_sub_{err_subcode}'},
            )
            return 'failed' if 400 <= response.status_code < 500 else 'uncertain'

        token, needs_refresh = _resolve_zalo_token(state)
        if not token or needs_refresh:
            refreshed = _refresh_zalo_token(state, client, failed_token=token if not token else None)
            if refreshed:
                token = refreshed
        if not token:
            raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')

        def _post_zalo(active_token: str) -> tuple[httpx.Response, object]:
            safe_token = _safe_header_token(active_token)
            resp = client.post(
                'https://openapi.zalo.me/v3.0/oa/message/cs',
                headers={'access_token': safe_token},
                json={'recipient': {'user_id': recipient}, 'message': {'text': safe_answer}},
            )
            return resp, _safe_json_body(resp)

        response, data = _post_zalo(token)
        if response.status_code == 200 and isinstance(data, dict) and data.get('error') == 0 and isinstance(data.get('data'), dict) and bool(data['data'].get('message_id')):
            return 'sent'

        err_code = _safe_error_code(data.get('error')) if isinstance(data, dict) else None
        if response.status_code == 401 or err_code in _ZALO_EXPIRED_ERRORS:
            _invalidate_zalo_token_caches()
            refreshed = _refresh_zalo_token(state, client, failed_token=token)
            if refreshed:
                response, data = _post_zalo(refreshed)
                if response.status_code == 200 and isinstance(data, dict) and data.get('error') == 0 and isinstance(data.get('data'), dict) and bool(data['data'].get('message_id')):
                    return 'sent'
                err_code = _safe_error_code(data.get('error')) if isinstance(data, dict) else None

        logger.warning(
            'channel_send_rejected',
            extra={'error_type': f'zalo_http_{response.status_code}_err_{err_code}'},
        )
        if 400 <= response.status_code < 500 or (isinstance(data, dict) and err_code is not None and err_code != 0):
            return 'failed'
        return 'uncertain'


def _valid_https_url(url) -> str:
    if not isinstance(url, str):
        return ''
    candidate = url.strip()
    if not candidate or len(candidate) > 512 or any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        return ''
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return ''
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        return ''
    if '.' not in parsed.hostname:
        return ''
    return candidate


def _sanitize_user_text(text: str) -> str:
    cleaned = _CONTROL_AND_ZW_RE.sub('', text)
    return cleaned.strip()


def _clean_channel_text(answer) -> str:
    text = str(answer or '').strip()
    if not text:
        return ''

    def _replace_md_link(match: re.Match) -> str:
        label = match.group(1).strip()
        url = _valid_https_url(match.group(2))
        if not url:
            return label
        return f'{label}: {url}' if label else url

    text = _MARKDOWN_LINK_RE.sub(_replace_md_link, text)
    text = _UNCLOSED_MARKDOWN_LINK_RE.sub(lambda match: match.group(1).strip(), text)
    text = _MARKDOWN_BOLD_RE.sub(r'\1', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _find_url_spans(text: str) -> list[tuple[int, int]]:
    """Locate indivisible URL/link spans (https, http, www, markdown) without trailing punctuation."""
    spans: list[tuple[int, int]] = []
    for match in _URL_SPAN_RE.finditer(text):
        start, end = match.span()
        token = text[start:end]
        if not token.startswith('['):
            while end > start:
                ch = text[end - 1]
                segment = text[start:end]
                if (
                    ch in '.,;:!?…\'"\u201d\u00bb'
                    or (ch == ')' and segment.count(')') > segment.count('('))
                    or (ch == ']' and segment.count(']') > segment.count('['))
                    or (ch == '}' and segment.count('}') > segment.count('{'))
                ):
                    end -= 1
                else:
                    break
        if end > start:
            spans.append((start, end))
    return spans


def _truncate_clean(text: str, max_len: int) -> str:
    """Truncate text within max_len without slicing mid-word or mid-URL."""
    text = text.strip()
    if max_len <= 0 or not text:
        return ''
    if len(text) <= max_len:
        return text

    spans = _find_url_spans(text)

    if max_len <= 3:
        for start, end in spans:
            if start < max_len < end:
                return text[:start].rstrip()
        return text[:max_len].rstrip()

    hard_limit = max_len - 1  # reserve 1 char for trailing ellipsis
    for start, end in spans:
        if start < max_len < end:
            hard_limit = start
            break
        if end == max_len:
            return text[:end]

    if hard_limit <= 0:
        return ''

    candidate = text[:hard_limit]
    min_keep = max(1, int(hard_limit * 0.6))

    def _inside_any_span(pos: int) -> bool:
        return any(s < pos < e for s, e in spans)

    cut = -1
    for sep in ('\n\n', '\n'):
        search_end = len(candidate)
        while search_end >= min_keep:
            pos = candidate.rfind(sep, 0, search_end)
            if pos < min_keep:
                break
            if not _inside_any_span(pos):
                cut = pos
                break
            search_end = pos
        if cut != -1:
            break

    if cut == -1:
        for match in _SENTENCE_END_RE.finditer(candidate):
            if match.end() >= min_keep and not _inside_any_span(match.end()):
                cut = match.end()

    if cut == -1:
        search_end = len(candidate)
        while search_end >= min_keep:
            pos = candidate.rfind(' ', 0, search_end)
            if pos < min_keep:
                break
            if not _inside_any_span(pos):
                cut = pos
                break
            search_end = pos

    raw_clipped = candidate[:cut] if cut != -1 else candidate
    protected_floor = max((e for _, e in spans if e <= len(raw_clipped)), default=0)
    tail = raw_clipped[protected_floor:].rstrip(' \t\r\n,;:-—([{')
    clipped = raw_clipped[:protected_floor] + tail
    if not clipped:
        return ''

    ends_with_url = any(e == len(clipped) for _, e in spans)
    if ends_with_url:
        if len(clipped) + 2 <= max_len:
            return clipped + ' …'
        return clipped
    if clipped.endswith(('.', '!', '?', '…')):
        return clipped
    if len(clipped) + 1 <= max_len:
        return clipped + '…'
    return clipped


def _format_book_entry(index: int, book: dict) -> tuple[str, str]:
    title = _truncate_clean(str(book.get('title') or ''), 140)
    author = _truncate_clean(str(book.get('author') or ''), 80)
    year = str(book.get('year') or '').strip()[:16]
    kind_label = 'Tài liệu số' if book.get('kind') == 'digital' else 'Sách in'
    url = _valid_https_url(book.get('url')) or _valid_https_url(book.get('source_url'))
    header = f'{index}. {title}'
    if author:
        header += f' — {author}'
    if year:
        header += f' ({year})'
    header += f' [{kind_label}]'
    if url:
        return f'{header}\n   {url}', url
    return header, ''


def _collect_source_links(sources, *, exclude: set[str] | None = None, limit: int = 3) -> list[str]:
    seen = set(exclude or ())
    links: list[str] = []
    for source in sources or []:
        url = _valid_https_url(source.get('url', '') if isinstance(source, dict) else '')
        if url and url not in seen:
            seen.add(url)
            links.append(url)
        if len(links) >= limit:
            break
    return links


def _build_references(links: list[str], budget: int, *, with_gap: bool) -> tuple[str, list[str]]:
    """Build a citation block strictly within budget without ever slicing a URL."""
    if not links or budget <= 0:
        return '', []
    header = '\n\nNguồn thư viện:\n' if with_gap else 'Nguồn thư viện:\n'
    chosen: list[str] = []
    used = len(header)
    for url in links:
        sep = 1 if chosen else 0
        if used + sep + len(url) <= budget:
            chosen.append(url)
            used += sep + len(url)
    if chosen:
        return header + '\n'.join(chosen), chosen
    if not with_gap:
        for url in links:
            if len(url) <= budget:
                return url, [url]
    return '', []


def _channel_reply(answer, sources, books=None):
    budget = MAX_REPLY_CHARS
    if budget <= 0:
        return ''
    answer_text = _clean_channel_text(answer)
    valid_books = [
        book for book in (books or [])
        if isinstance(book, dict) and isinstance(book.get('title'), str) and book['title'].strip()
    ][:5]
    should_list_books = bool(valid_books) and (
        len(valid_books) > 1
        or valid_books[0]['title'].strip().lower() not in answer_text.lower()
    )

    if should_list_books:
        formatted_entries = [_format_book_entry(index, book) for index, book in enumerate(valid_books, start=1)]
        all_book_urls = {url for _, url in formatted_entries if url}
        extra_links = _collect_source_links(sources, exclude=all_book_urls, limit=3)
        references, chosen_extra = _build_references(extra_links, budget // 2, with_gap=True)

        min_intro = min(len(answer_text), 240)
        selected_blocks: list[str] = []
        used_books_len = 0
        max_books_budget = max(0, budget - len(references) - (min_intro + 2 if min_intro else 0))
        for entry, _ in formatted_entries:
            sep_len = 1 if selected_blocks else 0
            if used_books_len + sep_len + len(entry) <= max_books_budget:
                selected_blocks.append(entry)
                used_books_len += sep_len + len(entry)
            else:
                break

        if not selected_blocks:
            # Always preserve citations cleanly even if a single book card cannot fit alongside the intro.
            if not answer_text:
                refs_only, _ = _build_references(extra_links, budget, with_gap=False)
                return refs_only
            references, chosen_extra = _build_references(extra_links, budget, with_gap=True)
            answer_budget = max(0, budget - len(references))
            if answer_budget <= 0:
                refs_only, _ = _build_references(extra_links, budget, with_gap=False)
                return refs_only
            intro = _truncate_clean(answer_text, answer_budget).rstrip()
            if not intro:
                refs_only, _ = _build_references(extra_links, budget, with_gap=False)
                return refs_only
            remaining_links = [url for url in chosen_extra if url not in intro]
            final_refs = ('\n\nNguồn thư viện:\n' + '\n'.join(remaining_links)) if remaining_links else ''
            return intro + final_refs

        books_section = '\n'.join(selected_blocks)
        intro_budget = budget - len(references) - len(books_section) - 2
        if intro_budget <= 0 or not answer_text:
            return books_section + references
        intro = _truncate_clean(answer_text, intro_budget)
        remaining_links = [url for url in chosen_extra if url not in intro]
        final_refs = ('\n\nNguồn thư viện:\n' + '\n'.join(remaining_links)) if remaining_links else ''
        return f'{intro}\n\n{books_section}{final_refs}' if intro else f'{books_section}{final_refs}'

    links = _collect_source_links(sources, limit=3)
    if valid_books and len(links) < 3:
        single_url = _valid_https_url(valid_books[0].get('url')) or _valid_https_url(valid_books[0].get('source_url'))
        if single_url and single_url not in links:
            links.append(single_url)
    if not links:
        return _truncate_clean(answer_text, budget)
    if not answer_text:
        refs_only, _ = _build_references(links, budget, with_gap=False)
        return refs_only

    deduped_all = [url for url in links if url not in answer_text]
    if not deduped_all and len(answer_text) <= budget:
        return answer_text

    active_links = deduped_all if len(answer_text) <= budget else links
    references, chosen_links = _build_references(active_links, budget, with_gap=True)
    answer_budget = max(0, budget - len(references))
    if answer_budget <= 0:
        refs_only, _ = _build_references(links, budget, with_gap=False)
        return refs_only
    intro = _truncate_clean(answer_text, answer_budget).rstrip()
    if not intro:
        refs_only, _ = _build_references(links, budget, with_gap=False)
        return refs_only
    if len(answer_text) <= answer_budget:
        deduped = [url for url in chosen_links if url not in intro]
        if not deduped:
            return intro
        if len(deduped) < len(chosen_links):
            references = '\n\nNguồn thư viện:\n' + '\n'.join(deduped)
    return intro + references


def _answer_accepts_history(state) -> bool:
    answer_fn = getattr(state, 'answer', None)
    if not callable(answer_fn):
        return False
    runtime = _get_runtime(state)
    cached = runtime.answer_sig_cache
    if cached is not None and cached[0] is answer_fn:
        return cached[1]
    try:
        params = inspect.signature(answer_fn).parameters
        accepts = 'history' in params or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        accepts = False
    runtime.answer_sig_cache = (answer_fn, accepts)
    return accepts


def _supports_dialog_memory(state) -> bool:
    return (
        hasattr(state, 'settings')
        and hasattr(state, 'vectors')
        and callable(getattr(state, 'db', None))
        and _answer_accepts_history(state)
    )


def _call_answer(state, text: str, history: list[dict]):
    answer_fn = state.answer
    if _answer_accepts_history(state):
        return answer_fn(text, history=history)
    return answer_fn(text)


def _handle_claimed_event(state, runtime: _ChannelRuntime, channel: str, ev: _ValidatedEvent) -> int:
    with runtime.sender_lock(ev.sender_key):
        if ev.kind == 'direct':
            if ev.clear_session:
                _clear_session(state, channel, ev.recipient)
            try:
                direct_text = ev.direct_reply or ''
                safe_direct = direct_text if len(direct_text) <= MAX_REPLY_CHARS else _truncate_clean(direct_text, MAX_REPLY_CHARS)
                delivery = _deliver(channel, ev.recipient, safe_direct, state=state)
                if delivery != 'uncertain':
                    _status(state, ev.event_key, delivery)
                return int(delivery == 'sent')
            except Exception as exc:  # noqa: BLE001 - isolate delivery failure & prevent traceback secret leaks
                logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
                return 0

        if ev.kind == 'reset':
            _clear_session(state, channel, ev.recipient)
            try:
                delivery = _deliver(channel, ev.recipient, _RESET_REPLY, state=state)
                if delivery != 'uncertain':
                    _status(state, ev.event_key, delivery)
                return int(delivery == 'sent')
            except Exception as exc:  # noqa: BLE001 - isolate delivery failure & prevent traceback secret leaks
                logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
                return 0

        session_history, session_summary = _get_session(state, channel, ev.recipient)
        use_dialog_memory = _supports_dialog_memory(state)
        effective_question = ev.clean_text
        try:
            with runtime.answer_semaphore:
                if use_dialog_memory:
                    known_history = history_as_meant(state, session_history)

                    def reply_to(text):
                        resolved, question = dialog_memory.resolve(state, text, known_history, session_summary, _EMPTY_PROFILE)
                        return {**(_call_answer(state, question, known_history) if resolved is None else resolved), '_asked': question}

                    result = reply_as_meant(state, ev.clean_text, reply_to)
                    effective_question = result.pop('_asked')
                else:
                    result = _call_answer(state, effective_question, session_history)
            answer = result.get('answer') if isinstance(result, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                _status(state, ev.event_key, 'failed')
                return 0
        except Exception as exc:  # noqa: BLE001 - isolate per-message assistant failure in webhook loop
            logger.warning('channel_answer_failed', extra={'error_type': type(exc).__name__})
            _status(state, ev.event_key, 'failed')
            return 0

        # Row is already persisted as 'uncertain' at claim time so a crash/timeout
        # before or during delivery can never trigger an automatic duplicate send.
        try:
            formatted = _channel_reply(answer, result.get('sources') or [], result.get('books') or [])
            delivery = _deliver(channel, ev.recipient, formatted, state=state)
            if delivery != 'uncertain':
                _status(state, ev.event_key, delivery)
            if delivery == 'sent':
                if use_dialog_memory:
                    try:
                        dialog_memory.update(session_summary, effective_question, result)
                    except Exception as exc:  # noqa: BLE001 - never drop turn or report send failure on memory update error
                        logger.warning('channel_memory_update_failed', extra={'error_type': type(exc).__name__})
                _append_session_turn(
                    state, channel, ev.recipient, ev.clean_text, result, summary=session_summary,
                )
                return 1
            return 0
        except Exception as exc:  # noqa: BLE001 - isolate delivery failure & prevent traceback secret leaks
            logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
            return 0


def _process(state_or_request, channel, events):
    state = _resolve_state(state_or_request)
    runtime = _get_runtime(state)
    allowed: list[_ValidatedEvent] = []
    notify_recipients: list[str] = []
    seen_in_batch: set[str] = set()
    rate_limited_count = 0

    for item in events:
        if len(item) == 4:
            recipient, message_id, text, direct_reply = item
        else:
            recipient, message_id, text = item
            direct_reply = None

        if direct_reply is not None:
            if (
                not all(isinstance(value, str) and value.strip() for value in (recipient, message_id, direct_reply))
                or len(recipient) > 200
                or len(message_id) > 300
            ):
                continue
            try:
                for value in (recipient, message_id, direct_reply):
                    value.encode('utf-8')
            except UnicodeEncodeError:
                continue
            ev_key = _event_key(channel, recipient, message_id)
            if ev_key in seen_in_batch or runtime.is_event_claimed(ev_key):
                continue
            seen_in_batch.add(ev_key)
            s_key = _sender_key(channel, recipient)
            decision = runtime.check_rate_limit(s_key)
            if decision != 'allow':
                rate_limited_count += 1
                if decision == 'sender_notify':
                    notify_recipients.append(recipient)
                continue
            allowed.append(_ValidatedEvent(
                recipient=recipient,
                message_id=message_id,
                event_key=ev_key,
                sender_key=s_key,
                kind='direct',
                direct_reply=direct_reply,
                clear_session=(direct_reply == _WELCOME_REPLY),
                initial_status='uncertain',
            ))
            continue

        if (
            not all(isinstance(value, str) and value.strip() for value in (recipient, message_id, text))
            or len(recipient) > 200
            or len(message_id) > 300
            or len(text) > 4000
        ):
            continue
        try:
            for value in (recipient, message_id, text):
                value.encode('utf-8')
        except UnicodeEncodeError:
            continue
        clean_text = _sanitize_user_text(text)
        if not clean_text:
            continue
        ev_key = _event_key(channel, recipient, message_id)
        if ev_key in seen_in_batch or runtime.is_event_claimed(ev_key):
            continue
        seen_in_batch.add(ev_key)
        s_key = _sender_key(channel, recipient)
        decision = runtime.check_rate_limit(s_key)
        if decision != 'allow':
            rate_limited_count += 1
            if decision == 'sender_notify':
                notify_recipients.append(recipient)
            continue
        is_reset = clean_text.lower() in _RESET_COMMANDS
        allowed.append(_ValidatedEvent(
            recipient=recipient,
            message_id=message_id,
            event_key=ev_key,
            sender_key=s_key,
            kind='reset' if is_reset else 'text',
            clean_text=clean_text,
            initial_status='uncertain',
        ))

    if rate_limited_count:
        logger.warning('channel_rate_limited', extra={'error_type': f'{channel}_rate_limited'})

    for recipient in notify_recipients:
        try:
            _deliver(channel, recipient, _RATE_LIMIT_REPLY, state=state)
        except Exception as exc:  # noqa: BLE001 - best-effort notice must never leak or abort batch
            logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})

    if not allowed:
        return {'status': 'received', 'processed': 0}

    if len(allowed) == 1:
        ev = allowed[0]
        claimed_key = _claim(state, channel, ev.recipient, ev.message_id, initial_status=ev.initial_status)
        if claimed_key is None:
            return {'status': 'received', 'processed': 0}
        ev.event_key = claimed_key
        processed = _handle_claimed_event(state, runtime, channel, ev)
        return {'status': 'received', 'processed': processed}

    claimed_keys = _claim_batch(state, channel, [(ev.event_key, ev.initial_status) for ev in allowed])
    claimed_events = [ev for ev in allowed if ev.event_key in claimed_keys]
    if not claimed_events:
        return {'status': 'received', 'processed': 0}

    # Group by sender to preserve per-sender turn order while executing distinct senders concurrently.
    sender_groups: OrderedDict[str, list[_ValidatedEvent]] = OrderedDict()
    for ev in claimed_events:
        sender_groups.setdefault(ev.sender_key, []).append(ev)

    if len(sender_groups) == 1:
        processed = sum(_handle_claimed_event(state, runtime, channel, ev) for ev in claimed_events)
        return {'status': 'received', 'processed': processed}

    def _run_sender_group(group: list[_ValidatedEvent]) -> int:
        return sum(_handle_claimed_event(state, runtime, channel, ev) for ev in group)

    executor = runtime.get_executor()
    futures = [executor.submit(_run_sender_group, group) for group in sender_groups.values()]
    processed = 0
    for fut in futures:
        try:
            processed += fut.result()
        except Exception as exc:  # noqa: BLE001 - isolate worker failure & prevent traceback leaks
            logger.warning('channel_worker_failed', extra={'error_type': type(exc).__name__})
    return {'status': 'received', 'processed': processed}


@router.get('/webhooks/messenger', response_class=PlainTextResponse)
def messenger_verify(request: Request):
    expected, = _config('MESSENGER_VERIFY_TOKEN')
    query = request.query_params
    modes = query.getlist('hub.mode')
    tokens = query.getlist('hub.verify_token')
    challenges = query.getlist('hub.challenge')
    if len(modes) != 1 or len(tokens) != 1 or modes[0] != 'subscribe':
        raise HTTPException(403, 'Xác minh webhook thất bại.')
    try:
        token_ok = hmac.compare_digest(tokens[0].encode('utf-8'), expected.encode('utf-8'))
    except UnicodeEncodeError:
        token_ok = False
    if not token_ok:
        raise HTTPException(403, 'Xác minh webhook thất bại.')
    if len(challenges) != 1 or not _CHALLENGE_RE.fullmatch(challenges[0]):
        raise HTTPException(400, 'Challenge không hợp lệ.')
    return PlainTextResponse(
        challenges[0],
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@router.post('/webhooks/messenger')
async def messenger_webhook(request: Request, background_tasks: BackgroundTasks):
    secret, page, _, _ = _config('MESSENGER_APP_SECRET', 'MESSENGER_PAGE_ID', 'MESSENGER_PAGE_ACCESS_TOKEN', 'MESSENGER_GRAPH_VERSION')
    _check_content_length(request)
    sig_headers = request.headers.getlist('x-hub-signature-256')
    if len(sig_headers) != 1:
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    sig_match = _MESSENGER_SIGNATURE_RE.fullmatch(sig_headers[0])
    if not sig_match:
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    raw = await _body(request)
    expected = hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig_match.group(1).lower().encode('ascii'), expected.encode('ascii')):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    runtime = _get_runtime(request.app.state)
    body_hash = hashlib.sha256(raw).hexdigest()
    if runtime.is_payload_replayed('messenger', body_hash):
        return {'status': 'received'}
    payload = _json(raw)
    if payload.get('object') != 'page' or not isinstance(payload.get('entry'), list):
        raise HTTPException(400, 'Sự kiện Messenger không hợp lệ.')
    if not runtime.mark_payload_seen('messenger', body_hash):
        return {'status': 'received'}
    events = []
    for entry in payload['entry'][:MAX_EVENTS_PER_REQUEST]:
        if len(events) >= MAX_EVENTS_PER_REQUEST:
            break
        if not isinstance(entry, dict) or _extract_id(entry.get('id')) != page or not isinstance(entry.get('messaging'), list):
            continue
        for event in entry['messaging'][:MAX_EVENTS_PER_REQUEST]:
            if len(events) >= MAX_EVENTS_PER_REQUEST:
                break
            if not isinstance(event, dict):
                continue
            sender, target = event.get('sender'), event.get('recipient')
            if not isinstance(sender, dict) or not isinstance(target, dict):
                continue
            sender_id = _extract_id(sender.get('id'))
            target_id = _extract_id(target.get('id'))
            if sender_id is None or target_id != page or sender_id == page or not _fresh(event.get('timestamp')):
                continue
            message = event.get('message')
            if isinstance(message, dict):
                if message.get('is_echo'):
                    continue
                if 'text' in message:
                    events.append((sender_id, message.get('mid'), message.get('text')))
                elif isinstance(message.get('attachments'), list) and message['attachments']:
                    events.append((sender_id, message.get('mid'), None, _NON_TEXT_REPLY))
                continue
            postback = event.get('postback')
            if isinstance(postback, dict):
                postback_payload = str(postback.get('payload') or '').strip()
                payload_hash = hashlib.sha256(postback_payload.encode('utf-8', 'ignore')).hexdigest()[:24]
                postback_mid = postback.get('mid') or f"postback:{event.get('timestamp')}:{payload_hash}"
                if postback_payload.upper() in ('GET_STARTED', 'START', 'WELCOME') or not postback.get('title'):
                    events.append((sender_id, postback_mid, None, _WELCOME_REPLY))
                else:
                    events.append((sender_id, postback_mid, str(postback.get('title'))))
    if events:
        # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
        background_tasks.add_task(_process, request.app.state, 'messenger', events)
    return {'status': 'received'}


@router.post('/webhooks/zalo')
async def zalo_webhook(request: Request, background_tasks: BackgroundTasks):
    app_id, secret, oa_id = _config('ZALO_APP_ID', 'ZALO_OA_SECRET_KEY', 'ZALO_OA_ID')
    _check_content_length(request)
    # Verify signature before touching the database or distinguishing malformed JSON from bad MACs.
    sig_headers = request.headers.getlist('x-zevent-signature')
    if len(sig_headers) != 1:
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    sig_match = _ZALO_SIGNATURE_RE.fullmatch(sig_headers[0])
    if not sig_match:
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    raw = await _body(request)
    try:
        payload = json.loads(raw, parse_constant=_reject_json_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.') from None
    if not isinstance(payload, dict):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp = payload.get('timestamp')
    if isinstance(stamp, bool) or not isinstance(stamp, (str, int)):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp_raw = stamp if isinstance(stamp, str) else str(stamp)
    if not _ASCII_DIGITS_RE.fullmatch(stamp_raw):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    expected = hashlib.sha256(app_id.encode('utf-8') + raw + stamp_raw.encode('ascii') + secret.encode('utf-8')).hexdigest()
    if not hmac.compare_digest(sig_match.group(1).lower().encode('ascii'), expected.encode('ascii')):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    payload_app_id = _extract_id(payload.get('app_id'))
    if payload_app_id is None or not hmac.compare_digest(payload_app_id.encode('utf-8'), app_id.encode('utf-8')) or not _fresh(stamp):
        raise HTTPException(403, 'Sự kiện Zalo không hợp lệ hoặc đã hết hạn.')
    runtime = _get_runtime(request.app.state)
    body_hash = hashlib.sha256(raw).hexdigest()
    if runtime.is_payload_replayed('zalo', body_hash):
        return {'status': 'received'}
    if not _has_zalo_env_token_source():
        has_cached_token = False
        now_mono = time.monotonic()
        with runtime.lock:
            cached = runtime.zalo_token_cache
            if cached is not None and now_mono < cached[0] and isinstance(cached[1], dict):
                has_oauth_app = bool(_env('ZALO_APP_ID') and _env('ZALO_APP_SECRET_KEY'))
                has_cached_token = bool(
                    cached[1].get('access_token') or (has_oauth_app and cached[1].get('refresh_token'))
                )
        if not has_cached_token:
            db_factory = getattr(request.app.state, 'db', None)
            if not await anyio.to_thread.run_sync(_has_zalo_token_source, db_factory):
                raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')
    if not runtime.mark_payload_seen('zalo', body_hash):
        return {'status': 'received'}
    event_name = payload.get('event_name')
    message, sender, target = payload.get('message'), payload.get('sender'), payload.get('recipient')
    if isinstance(message, dict) and isinstance(sender, dict) and isinstance(target, dict):
        sender_id = _extract_id(sender.get('id'))
        target_id = _extract_id(target.get('id'))
        if sender_id is not None and target_id == oa_id and sender_id != oa_id:
            if event_name == 'user_send_text':
                event = (sender_id, message.get('msg_id'), message.get('text'))
                # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
                background_tasks.add_task(_process, request.app.state, 'zalo', [event])
            elif event_name in _ZALO_NON_TEXT_EVENTS:
                event = (sender_id, message.get('msg_id'), None, _NON_TEXT_REPLY)
                background_tasks.add_task(_process, request.app.state, 'zalo', [event])
    return {'status': 'received'}


def register_verifier_route(app) -> None:
    """Expose optional Zalo domain verification HTML without conflicting with SPA static assets."""

    @app.get('/zalo_verifier{suffix}.html', response_class=HTMLResponse, include_in_schema=False)
    def zalo_site_verifier(suffix: str):
        content = render_zalo_verifier(f'zalo_verifier{suffix}.html')
        if content is None:
            raise HTTPException(404, 'Not Found')
        return HTMLResponse(
            content,
            headers={
                'Cache-Control': 'no-store',
                'X-Content-Type-Options': 'nosniff',
                'Content-Security-Policy': "default-src 'none'",
                'X-Frame-Options': 'DENY',
            },
        )
