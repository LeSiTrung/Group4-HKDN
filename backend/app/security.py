"""Bound request size before parsing; reject cross-site mutations and bursts."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import time
from collections import OrderedDict, deque
from threading import Lock
from urllib.parse import parse_qs

import anyio
import psycopg
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .database.errors import Conflict, Unavailable
from .database.postgres import read_one

MAX_TRACKED_KEYS = 10000
MAX_FAILED_LOGINS = 8
LOGIN_LOCK_SECONDS = 900
MAX_VERIFIED_SESSIONS = 4096
SESSION_CACHE_TTL_SECONDS = 5.0
MAX_INVALID_SESSIONS = 2048
INVALID_SESSION_CACHE_TTL_SECONDS = 10.0
_SURROGATE_ESCAPE_RE = re.compile(rb'\\u[dD][89a-fA-F]')
CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob: data:; "
    "connect-src 'self'; "
    "frame-src blob:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)
_STATIC_ICON_EXTS = ('.ico', '.png', '.webp', '.svg', '.jpg', '.jpeg', '.woff2')


async def validation_error(request, exc):
    # Invalid input can contain secrets or lone surrogates that cannot be encoded.
    return JSONResponse({'detail': [{key: error[key] for key in ('type', 'loc', 'msg')} for error in exc.errors()]}, 422)


def _cache_control_for(path: str) -> bytes:
    if path.startswith('/assets/'):
        return b'public, max-age=31536000, immutable'
    if not path.startswith('/api/') and (path == '/uth-icon.png' or path.endswith(_STATIC_ICON_EXTS)):
        return b'public, max-age=3600'
    # Without no-transform, Cloudflare adds its own script to the page and the content policy blocks it.
    return b'no-store' if path.startswith('/api/') else b'no-store, no-transform'


def _body_limit_for(path: str) -> tuple[int, str]:
    if path in ('/api/admin/knowledge/import/parse', '/api/admin/books/import/parse'):
        return 11_534_336, '11 MiB'
    if path in ('/api/admin/knowledge/import', '/api/admin/books/import/batch'):
        return 2_097_152, '2 MiB'
    if path in ('/api/chat', '/api/chat/stream'):
        return 1_048_576, '1 MiB'
    if path.startswith('/api/webhooks/') or path == '/api/admin/books/import':
        return 262_144, '256 KiB'
    return 65_536, '64 KiB'


def _too_many_requests() -> JSONResponse:
    return JSONResponse(
        {'detail': 'Bạn gửi quá nhanh. Vui lòng thử lại sau một phút.'},
        429,
        headers={'Retry-After': '60'},
    )


def _login_locked_reply() -> JSONResponse:
    return JSONResponse(
        {'detail': 'Bạn đã nhập sai mật khẩu nhiều lần. Hãy đợi 15 phút, hoặc chọn “Quên mật khẩu?” để đặt lại.'},
        429,
        headers={'Retry-After': str(LOGIN_LOCK_SECONDS)},
    )


def _is_refresh_requested(query_bytes: bytes) -> bool:
    if not query_bytes:
        return False
    try:
        params = parse_qs(query_bytes.decode('latin-1'), keep_blank_values=True)
    except ValueError:
        return True
    values = params.get('refresh')
    if not values:
        return False
    return any(value not in ('', '0') for value in values)


def _contains_lone_surrogate(value) -> bool:
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            try:
                item.encode('utf-8')
            except UnicodeEncodeError:
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _session_cookie_token(headers: Headers) -> str | None:
    last_value: str | None = None
    for cookie_header in headers.getlist('cookie'):
        for part in cookie_header.split(';'):
            name, sep, value = part.strip().partition('=')
            if sep and name.strip() == 'library_session':
                last_value = value.strip().strip('"')
    if last_value and len(last_value) <= 256 and last_value.isascii():
        return last_value
    return None


def _login_email_hash(raw_body: bytes) -> str | None:
    if not raw_body:
        return None
    try:
        payload = json.loads(raw_body)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if isinstance(payload, dict):
        email = payload.get('email')
        if isinstance(email, str) and email.strip():
            return hashlib.sha256(email.strip().lower().encode('utf-8', 'ignore')).hexdigest()[:24]
    return None


def _has_valid_origin_secret(headers: Headers) -> bool:
    expected = os.getenv('UTH_ORIGIN_SECRET', '').strip()
    if not expected:
        return False
    provided = headers.get('x-uth-origin-secret', '').strip()
    return bool(provided) and hmac.compare_digest(provided, expected)


def _client_peer(scope, headers: Headers, *, trusted_edge: bool) -> str:
    if trusted_edge:
        forwarded = (headers.get('x-uth-client-ip') or headers.get('cf-connecting-ip') or '').strip()
        if forwarded:
            try:
                return str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
    return (scope.get('client') or ('unknown',))[0]


def client_ip(request) -> str:
    """The caller's address as the rate limiter sees it, or loopback when it is not an IP address."""
    peer = _client_peer(request.scope, request.headers, trusted_edge=_has_valid_origin_secret(request.headers))
    try:
        return str(ipaddress.ip_address(peer))
    except ValueError:
        return '127.0.0.1'


def direct_loopback(scope, headers) -> bool:
    """A call from this machine itself, not one that a local tunnel or proxy passed on."""
    host = (scope.get('client') or ('', 0))[0]
    return host in ('127.0.0.1', '::1') and not any(headers.get(name) for name in ('x-forwarded-for', 'cf-connecting-ip'))


def _limited_as(peer: str) -> str:
    """One home or phone holds a whole IPv6 /64, so its addresses share one allowance."""
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if address.version == 6 and not address.is_loopback and not address.ipv4_mapped:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return peer


class RequestGate:
    def __init__(self, app, settings, *, session_verifier=None):
        self.app, self.settings = app, settings
        self.session_verifier = session_verifier
        self.hits = OrderedDict()
        self.failed_logins = OrderedDict()
        self._verified_sessions: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._invalid_sessions: OrderedDict[str, float] = OrderedDict()
        self.lock = Lock()

    def _check_verified_cache(self, token_hash: str, now: float) -> str | None:
        with self.lock:
            entry = self._verified_sessions.get(token_hash)
            if entry is None:
                return None
            expires, bucket = entry
            if expires <= now:
                self._verified_sessions.pop(token_hash, None)
                return None
            self._verified_sessions.move_to_end(token_hash)
            return bucket

    def _remember_verified_session(self, token_hash: str, bucket: str, now: float) -> None:
        with self.lock:
            self._invalid_sessions.pop(token_hash, None)
            while len(self._verified_sessions) >= MAX_VERIFIED_SESSIONS and token_hash not in self._verified_sessions:
                self._verified_sessions.popitem(last=False)
            self._verified_sessions[token_hash] = (now + SESSION_CACHE_TTL_SECONDS, bucket)
            self._verified_sessions.move_to_end(token_hash)

    def _is_invalid_cached(self, token_hash: str, now: float) -> bool:
        with self.lock:
            expires = self._invalid_sessions.get(token_hash)
            if expires is None:
                return False
            if expires <= now:
                self._invalid_sessions.pop(token_hash, None)
                return False
            self._invalid_sessions.move_to_end(token_hash)
            return True

    def _remember_invalid_session(self, token_hash: str, now: float) -> None:
        with self.lock:
            while len(self._invalid_sessions) >= MAX_INVALID_SESSIONS and token_hash not in self._invalid_sessions:
                self._invalid_sessions.popitem(last=False)
            self._invalid_sessions[token_hash] = now + INVALID_SESSION_CACHE_TTL_SECONDS
            self._invalid_sessions.move_to_end(token_hash)

    def _verify_session_db(self, db_factory, token_hash: str) -> int | None:
        query = (
            'SELECT u.id FROM sessions s JOIN users u ON u.id=s.user_id '
            'WHERE s.token_hash=? AND s.expires_at>? AND u.active=TRUE'
        )
        params = (token_hash, int(time.time()))
        try:
            row = read_one(db_factory, query, params)
            return int(row[0]) if row is not None else None
        except (psycopg.Error, Conflict, Unavailable, OSError):
            return None

    async def _verified_session_bucket(self, scope, headers: Headers, now: float) -> str | None:
        token = _session_cookie_token(headers)
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        if self.session_verifier is not None:
            return f's:{token_hash[:24]}' if self.session_verifier(token) else None
        cached_bucket = self._check_verified_cache(token_hash, now)
        if cached_bucket is not None:
            return cached_bucket
        if self._is_invalid_cached(token_hash, now):
            return None
        app = scope.get('app')
        state = getattr(app, 'state', None)
        db_factory = getattr(state, 'db', None)
        if not callable(db_factory):
            return None
        user_id = await anyio.to_thread.run_sync(self._verify_session_db, db_factory, token_hash)
        if user_id is None:
            self._remember_invalid_session(token_hash, time.monotonic())
            return None
        bucket = f'u:{user_id}'
        self._remember_verified_session(token_hash, bucket, time.monotonic())
        return bucket

    def _consume_buckets(self, checks: list[tuple[tuple, int]], now: float) -> bool:
        """Atomically verify all buckets before recording a hit; O(1) LRU eviction."""
        with self.lock:
            buckets = []
            for key, limit in checks:
                bucket = self.hits.get(key)
                if bucket is not None:
                    while bucket and bucket[0] <= now - 60:
                        bucket.popleft()
                    if len(bucket) >= limit:
                        self.hits.move_to_end(key)
                        return True
                buckets.append((key, bucket))
            for key, bucket in buckets:
                if bucket is None:
                    while len(self.hits) >= MAX_TRACKED_KEYS:
                        self.hits.popitem(last=False)
                    bucket = deque()
                    self.hits[key] = bucket
                else:
                    self.hits.move_to_end(key)
                bucket.append(now)
            return False

    def _login_locked(self, key, now: float) -> bool:
        with self.lock:
            failures = self.failed_logins.get(key)
            while failures and failures[0] <= now - LOGIN_LOCK_SECONDS:
                failures.popleft()
            return bool(failures) and len(failures) >= MAX_FAILED_LOGINS

    def _note_login(self, key, status: int, now: float) -> None:
        with self.lock:
            if status == 200:
                self.failed_logins.pop(key, None)
            elif status == 401:
                while len(self.failed_logins) >= MAX_TRACKED_KEYS and key not in self.failed_logins:
                    self.failed_logins.popitem(last=False)
                self.failed_logins.setdefault(key, deque()).append(now)
                self.failed_logins.move_to_end(key)

    def _security_headers(self, path: str) -> list[tuple[bytes, bytes]]:
        policy = CSP_POLICY
        if path.startswith('/assets/worker.min-') and path.endswith('.js'):
            policy = policy.replace("script-src 'self';", "script-src 'self' 'wasm-unsafe-eval';")
        headers = [
            (b'x-content-type-options', b'nosniff'),
            (b'x-frame-options', b'DENY'),
            (b'referrer-policy', b'strict-origin-when-cross-origin'),
            (b'permissions-policy', b'camera=(), geolocation=(), payment=()'),
            (b'cross-origin-opener-policy', b'same-origin'),
            (b'content-security-policy', policy.encode('ascii')),
            (b'cache-control', _cache_control_for(path)),
        ]
        if self.settings.secure_cookies:
            headers.append((b'strict-transport-security', b'max-age=31536000; includeSubDomains'))
        return headers

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        path, method = scope['path'], scope['method']
        unsafe = method not in ('GET', 'HEAD', 'OPTIONS')

        login_key = None

        async def secure_send(message):
            if message['type'] == 'http.response.start':
                if login_key:
                    self._note_login(login_key, message['status'], time.monotonic())
                raw_headers = list(message.get('headers', []))
                existing = {k.lower() for k, _ in raw_headers}
                for header_name, header_value in self._security_headers(path):
                    if header_name not in existing:
                        raw_headers.append((header_name, header_value))
                        existing.add(header_name)
                message['headers'] = raw_headers
            await send(message)

        if unsafe and path.startswith('/api/') and not path.startswith('/api/webhooks/'):
            origin = headers.get('origin', '').rstrip('/')
            if headers.get('x-requested-with') != 'LibraryAssistant' or (origin and origin not in self.settings.origins):
                return await JSONResponse({'detail': 'Nguồn yêu cầu không hợp lệ.'}, 403)(scope, receive, secure_send)

        trusted_edge = _has_valid_origin_secret(headers)
        peer = _limited_as(_client_peer(scope, headers, trusted_edge=trusted_edge))
        is_login = unsafe and path == '/api/auth/login'
        is_register = unsafe and path == '/api/auth/register'

        if not self.settings.testing and (path.startswith('/api/') or path in ('/health', '/ready')):
            now = time.monotonic()
            if path in ('/health', '/ready'):
                query_bytes = scope.get('query_string', b'') or b''
                refresh_requested = _is_refresh_requested(query_bytes)
                trusted_probe = trusted_edge and headers.get('x-uth-edge-probe') == '1'
                if (trusted_probe or direct_loopback(scope, headers)) and not refresh_requested:
                    checks = []
                elif path == '/ready' and refresh_requested:
                    checks = [((peer, 'ready_refresh'), 10), ((peer, 'probe'), 60)]
                else:
                    checks = [((peer, 'probe'), 60)]
            elif path.startswith('/api/webhooks/'):
                checks = [((peer, 'webhook'), 300)]
            elif is_login:
                # Defer account-scoped check until bounded body is read; apply campus-NAT IP cap there.
                checks = []
            elif is_register:
                # Unauthenticated signup stays strictly IP-capped regardless of any supplied cookie.
                checks = [((peer, 'auth'), 10)]
            else:
                if path == '/api/speech':
                    ip_check = ((peer, 'speech_ip'), 120)
                    scope_name, scope_limit = 'speech', 20
                elif path.startswith('/api/auth/') and unsafe:
                    ip_check = ((peer, 'auth_ip'), 60)
                    scope_name, scope_limit = 'auth', 10
                else:
                    ip_check = ((peer, 'api_ip'), 1200)
                    scope_name, scope_limit = 'api', 120
                # Enforce the IP-level cap before any DB session lookup so rotating forged cookies cannot bypass it.
                if self._consume_buckets([ip_check], now):
                    return await _too_many_requests()(scope, receive, secure_send)
                account_bucket = await self._verified_session_bucket(scope, headers, now)
                if scope_name == 'api' and not account_bucket:
                    # A lecture hall on the campus network is one address.
                    scope_limit = 400
                checks = [((account_bucket or peer, scope_name), scope_limit)]
                if unsafe and path in ('/api/chat', '/api/chat/stream'):
                    # Guests on the campus network share one address, so theirs is the wider allowance.
                    checks.append(((account_bucket or peer, 'chat'), 30 if account_bucket else 60))
            if checks and self._consume_buckets(checks, now):
                return await _too_many_requests()(scope, receive, secure_send)

        raw_body = b''
        if unsafe:
            body_limit, limit_label = _body_limit_for(path)
            content_length = headers.get('content-length')
            if content_length is not None:
                try:
                    if int(content_length) > body_limit:
                        return await JSONResponse(
                            {'detail': f'Yêu cầu vượt quá {limit_label}. Hãy chia nội dung thành các tin nhắn nhỏ hơn.'},
                            413,
                        )(scope, receive, secure_send)
                except ValueError:
                    pass
            chunks, size = [], 0
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    return None
                chunk = message.get('body', b'')
                size += len(chunk)
                if size > body_limit:
                    return await JSONResponse(
                        {'detail': f'Yêu cầu vượt quá {limit_label}. Hãy chia nội dung thành các tin nhắn nhỏ hơn.'},
                        413,
                    )(scope, receive, secure_send)
                chunks.append(chunk)
                if not message.get('more_body', False):
                    break
            raw_body = b''.join(chunks)

            if not self.settings.testing and is_login:
                now = time.monotonic()
                email_hash = _login_email_hash(raw_body)
                if email_hash:
                    login_checks = [
                        ((peer, 'auth_account', email_hash), 10),
                        (('auth_account_global', email_hash), 30),
                        ((peer, 'auth_ip'), 60),
                    ]
                else:
                    login_checks = [((peer, 'auth'), 10)]
                if self._consume_buckets(login_checks, now):
                    return await _too_many_requests()(scope, receive, secure_send)
                if email_hash:
                    # Locked per address as well, so a stranger cannot shut the owner out.
                    if self._login_locked((peer, email_hash), now):
                        return await _login_locked_reply()(scope, receive, secure_send)
                    login_key = (peer, email_hash)
            elif not self.settings.testing and path == '/api/auth/password/reset' and (email_hash := _login_email_hash(raw_body)):
                # A new password set with a valid code ends the lock.
                login_key = (peer, email_hash)

            content_type = headers.get('content-type', '').split(';', 1)[0].strip().lower()
            if raw_body and content_type == 'application/json' and _SURROGATE_ESCAPE_RE.search(raw_body):
                try:
                    parsed = json.loads(raw_body)
                except (ValueError, UnicodeError, RecursionError):
                    parsed = None
                if parsed is not None and _contains_lone_surrogate(parsed):
                    return await JSONResponse(
                        {'detail': [{'type': 'value_error', 'loc': ['body'], 'msg': 'Invalid Unicode surrogate in JSON body.'}]},
                        422,
                    )(scope, receive, secure_send)

            delivered = False

            async def bounded_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type': 'http.request', 'body': raw_body, 'more_body': False}
                return await receive()
        else:
            bounded_receive = receive

        await self.app(scope, bounded_receive, secure_send)
