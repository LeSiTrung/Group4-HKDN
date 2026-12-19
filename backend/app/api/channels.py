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
from collections import OrderedDict

import anyio
import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse

from ..database.shared import Conflict
from ..services.http_client import ClientPool

router = APIRouter(tags=['channels'])
logger = logging.getLogger('app.api.channels')
MAX_BODY = 262144
MAX_REPLY_CHARS = 2000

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
_ZALO_SIGNATURE = re.compile(r'^[0-9a-fA-F]{64}$')
_ZALO_VERIFIER_NAME_RE = re.compile(r'^zalo_verifier[A-Za-z0-9_-]{4,128}\.html$')
_ZALO_VERIFIER_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{8,256}$')
_HTTPS_URL_RE = re.compile(r'https://[^\s]{1,380}')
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

_CHANNEL_SESSIONS_MAX = 512
_CHANNEL_SESSION_TTL = 1800.0
_CHANNEL_HISTORY_MAX_TURNS = 6

_pool = ClientPool()
_client = _pool.borrow
_zalo_token_lock = threading.Lock()
_session_lock = threading.Lock()
_channel_sessions: OrderedDict[tuple[int, str], tuple[float, list[dict]]] = OrderedDict()


def close_client() -> None:
    _pool.close()
    clear_sessions()


def clear_sessions() -> None:
    with _session_lock:
        _channel_sessions.clear()


def _env(name: str) -> str:
    return os.getenv(name, '').strip()


def _config(*names):
    values = [_env(name) for name in names]
    if not all(values):
        raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')
    return values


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
    except (sqlite3.Error, Conflict, OSError):
        return None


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
    except (sqlite3.Error, Conflict, OSError) as exc:
        logger.warning('channel_token_persist_failed', extra={'error_type': type(exc).__name__})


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


def _has_zalo_token_source(db_factory=None) -> bool:
    if _env('ZALO_ACCESS_TOKEN'):
        return True
    has_oauth_app = bool(_env('ZALO_APP_ID') and _env('ZALO_APP_SECRET_KEY'))
    if has_oauth_app and _env('ZALO_REFRESH_TOKEN'):
        return True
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
    return not zalo_missing_env(db_factory)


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
    except (sqlite3.Error, Conflict, OSError):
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
    return {
        'messenger': messenger_configured(),
        'zalo': zalo_configured(db_factory),
        'messenger_missing': messenger_missing_env(),
        'zalo_missing': zalo_missing_env(db_factory),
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


async def _body(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY:
            raise HTTPException(413, 'Webhook vượt giới hạn dung lượng.')
    return bytes(body)


def _json(raw):
    try:
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise TypeError
        return value
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise HTTPException(400, 'Webhook JSON không hợp lệ.') from None


def _fresh(timestamp):
    try:
        return abs(time.time() - int(timestamp) / 1000) <= 48 * 3600
    except (TypeError, ValueError, OverflowError):
        return False


def _resolve_state(state_or_request):
    app = getattr(state_or_request, 'app', None)
    return app.state if app is not None else state_or_request


def _claim(state_or_request, channel, recipient, message_id):
    state = _resolve_state(state_or_request)
    event_key = hashlib.sha256(f'{channel}:{recipient}:{message_id}'.encode()).hexdigest()
    with state.db() as connection:
        if not getattr(connection, 'postgres', False):
            connection.execute('CREATE TABLE IF NOT EXISTS channel_events (event_key TEXT PRIMARY KEY, channel TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL)')
        connection.execute('BEGIN IMMEDIATE')
        cursor = connection.execute('INSERT INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?) ON CONFLICT(event_key) DO NOTHING', (event_key, channel, 'processing', int(time.time())))
        claimed = cursor.rowcount == 1
    return event_key if claimed else None


def _status(state_or_request, event_key, state_value):
    state = _resolve_state(state_or_request)
    with state.db() as connection:
        connection.execute('UPDATE channel_events SET status=? WHERE event_key=?', (state_value, event_key))


def _session_key(state, channel: str, recipient: str) -> tuple[int, str]:
    digest = hashlib.sha256(f'session:{channel}:{recipient}'.encode()).hexdigest()
    return (id(state), digest)


def _get_session_history(state, channel: str, recipient: str) -> list[dict]:
    key = _session_key(state, channel, recipient)
    now = time.monotonic()
    with _session_lock:
        entry = _channel_sessions.get(key)
        if entry is None:
            return []
        expires_at, turns = entry
        if expires_at <= now:
            _channel_sessions.pop(key, None)
            return []
        _channel_sessions.move_to_end(key)
        return [dict(turn) for turn in turns]


def _clear_session(state, channel: str, recipient: str) -> None:
    key = _session_key(state, channel, recipient)
    with _session_lock:
        _channel_sessions.pop(key, None)


def _append_session_turn(state, channel: str, recipient: str, user_text: str, result: dict) -> None:
    key = _session_key(state, channel, recipient)
    now = time.monotonic()
    books = result.get('books') if isinstance(result.get('books'), list) else []
    book_ids = [
        book['id']
        for book in books[:5]
        if isinstance(book, dict) and isinstance(book.get('id'), int)
    ]
    list_book_ids = [
        item for item in (result.get('list_book_ids') or [])[:5]
        if isinstance(item, int)
    ]
    assistant_turn: dict = {'role': 'assistant', 'content': str(result.get('answer') or '')[:1500]}
    if book_ids:
        assistant_turn['book_ids'] = book_ids
    if list_book_ids:
        assistant_turn['list_book_ids'] = list_book_ids
    context_query = result.get('context_query')
    if isinstance(context_query, str) and context_query.strip():
        assistant_turn['context_query'] = context_query.strip()[:300]
    with _session_lock:
        entry = _channel_sessions.get(key)
        turns = list(entry[1]) if (entry is not None and entry[0] > now) else []
        turns.append({'role': 'user', 'content': user_text[:1000]})
        turns.append(assistant_turn)
        turns = turns[-_CHANNEL_HISTORY_MAX_TURNS:]
        while len(_channel_sessions) >= _CHANNEL_SESSIONS_MAX and key not in _channel_sessions:
            _channel_sessions.popitem(last=False)
        _channel_sessions[key] = (now + _CHANNEL_SESSION_TTL, turns)
        _channel_sessions.move_to_end(key)


def _resolve_zalo_token(state) -> tuple[str, bool]:
    db_factory = getattr(state, 'db', None) if state is not None else None
    stored = _read_stored_token(db_factory, 'zalo')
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
            response = client.post(
                ZALO_OAUTH_URL,
                headers={
                    'secret_key': app_secret,
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                data={
                    'refresh_token': refresh_token,
                    'app_id': app_id,
                    'grant_type': 'refresh_token',
                },
            )
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning('zalo_token_refresh_failed', extra={'error_type': type(exc).__name__})
            return None
        if response.status_code != 200 or not isinstance(data, dict) or not isinstance(data.get('access_token'), str) or not data['access_token'].strip():
            err_code = data.get('error') if isinstance(data, dict) else None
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
        logger.info('zalo_token_refreshed')
        return new_access


def _safe_json_body(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _deliver(channel: str, recipient: str, answer: str, *, state=None) -> str:
    with _client() as client:
        if channel == 'messenger':
            token, page, version = _config('MESSENGER_PAGE_ACCESS_TOKEN', 'MESSENGER_PAGE_ID', 'MESSENGER_GRAPH_VERSION')
            if not re.fullmatch(r'v\d+\.\d+', version) or not re.fullmatch(r'[A-Za-z0-9_-]+', page):
                raise ValueError('Invalid channel configuration')
            response = client.post(
                f'https://graph.facebook.com/{version}/{page}/messages',
                headers={'Authorization': 'Bearer ' + token},
                json={'recipient': {'id': recipient}, 'messaging_type': 'RESPONSE', 'message': {'text': answer[:MAX_REPLY_CHARS]}},
            )
            data = _safe_json_body(response)
            if response.status_code == 200 and isinstance(data, dict) and isinstance(data.get('message_id'), str) and bool(data['message_id']):
                return 'sent'
            err_obj = data.get('error') if isinstance(data, dict) and isinstance(data.get('error'), dict) else {}
            err_code = err_obj.get('code')
            err_subcode = err_obj.get('error_subcode')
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
            resp = client.post(
                'https://openapi.zalo.me/v3.0/oa/message/cs',
                headers={'access_token': active_token},
                json={'recipient': {'user_id': recipient}, 'message': {'text': answer[:MAX_REPLY_CHARS]}},
            )
            return resp, _safe_json_body(resp)

        response, data = _post_zalo(token)
        if response.status_code == 200 and isinstance(data, dict) and data.get('error') == 0 and isinstance(data.get('data'), dict) and bool(data['data'].get('message_id')):
            return 'sent'

        err_code = data.get('error') if isinstance(data, dict) else None
        if response.status_code == 401 or err_code in _ZALO_EXPIRED_ERRORS:
            refreshed = _refresh_zalo_token(state, client, failed_token=token)
            if refreshed:
                response, data = _post_zalo(refreshed)
                if response.status_code == 200 and isinstance(data, dict) and data.get('error') == 0 and isinstance(data.get('data'), dict) and bool(data['data'].get('message_id')):
                    return 'sent'
                err_code = data.get('error') if isinstance(data, dict) else None

        logger.warning(
            'channel_send_rejected',
            extra={'error_type': f'zalo_http_{response.status_code}_err_{err_code}'},
        )
        if 400 <= response.status_code < 500 or (isinstance(data, dict) and isinstance(err_code, int) and err_code != 0):
            return 'failed'
        return 'uncertain'


def _valid_https_url(url) -> str:
    if isinstance(url, str):
        candidate = url.strip()
        if _HTTPS_URL_RE.fullmatch(candidate):
            return candidate
    return ''


def _format_book_entry(index: int, book: dict) -> tuple[str, str]:
    title = str(book.get('title') or '').strip()[:140]
    author = str(book.get('author') or '').strip()[:80]
    year = str(book.get('year') or '').strip()[:16]
    kind_label = 'Tài liệu số' if book.get('kind') == 'digital' else 'Sách in'
    url = _valid_https_url(book.get('url') or book.get('source_url') or '')
    header = f'{index}. {title}'
    if author:
        header += f' — {author}'
    if year:
        header += f' ({year})'
    header += f' [{kind_label}]'
    if url:
        return f'{header}\n   {url}', url
    return header, ''


def _channel_reply(answer, sources, books=None):
    answer_text = str(answer or '').strip()
    valid_books = [
        book for book in (books or [])
        if isinstance(book, dict) and isinstance(book.get('title'), str) and book['title'].strip()
    ][:5]
    should_list_books = bool(valid_books) and (
        len(valid_books) > 1
        or valid_books[0]['title'].strip().lower() not in answer_text.lower()
    )

    if should_list_books:
        included_urls: set[str] = set()
        book_blocks: list[str] = []
        base = answer_text[:900].rstrip()
        used_len = len(base)
        for index, book in enumerate(valid_books, start=1):
            entry, url = _format_book_entry(index, book)
            separator = '\n\n' if not book_blocks else '\n'
            if used_len + len(separator) + len(entry) > MAX_REPLY_CHARS:
                break
            book_blocks.append(entry)
            used_len += len(separator) + len(entry)
            if url:
                included_urls.add(url)
        body = f'{base}\n\n' + '\n'.join(book_blocks) if book_blocks else answer_text[:MAX_REPLY_CHARS]
        extra_links = []
        for source in sources or []:
            url = _valid_https_url(source.get('url', '') if isinstance(source, dict) else '')
            if url and url not in included_urls and url not in extra_links and url not in body:
                extra_links.append(url)
            if len(extra_links) == 3:
                break
        if extra_links:
            references = '\n\nNguồn thư viện:\n' + '\n'.join(extra_links)
            if len(body) + len(references) <= MAX_REPLY_CHARS:
                return body + references
        return body[:MAX_REPLY_CHARS]

    links = []
    for source in sources or []:
        url = _valid_https_url(source.get('url', '') if isinstance(source, dict) else '')
        if url and url not in links:
            links.append(url)
        if len(links) == 3:
            break
    if not links:
        return answer_text[:MAX_REPLY_CHARS]
    references = '\n\nNguồn thư viện:\n' + '\n'.join(links)
    return answer_text[:MAX_REPLY_CHARS - len(references)].rstrip() + references


def _call_answer(state, text: str, history: list[dict]):
    answer_fn = state.answer
    try:
        params = inspect.signature(answer_fn).parameters
    except (TypeError, ValueError):
        params = {}
    if 'history' in params:
        return answer_fn(text, history=history)
    return answer_fn(text)


def _process(state_or_request, channel, events):
    state = _resolve_state(state_or_request)
    processed = 0
    for item in events:
        if len(item) == 4:
            recipient, message_id, text, direct_reply = item
        else:
            recipient, message_id, text = item
            direct_reply = None

        if direct_reply is not None:
            if not all(isinstance(value, str) and value.strip() for value in (recipient, message_id, direct_reply)) or len(recipient) > 200 or len(message_id) > 300:
                continue
            try:
                for value in (recipient, message_id, direct_reply):
                    value.encode('utf-8')
            except UnicodeEncodeError:
                continue
            event_key = _claim(state, channel, recipient, message_id)
            if event_key is None:
                continue
            _status(state, event_key, 'uncertain')
            try:
                delivery = _deliver(channel, recipient, direct_reply[:MAX_REPLY_CHARS], state=state)
                _status(state, event_key, delivery)
                processed += int(delivery == 'sent')
            except (httpx.HTTPError, ValueError, HTTPException) as exc:
                logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
            continue

        if not all(isinstance(value, str) and value.strip() for value in (recipient, message_id, text)) or len(recipient) > 200 or len(message_id) > 300 or len(text) > 4000:
            continue
        try:
            for value in (recipient, message_id, text):
                value.encode('utf-8')
        except UnicodeEncodeError:
            continue
        event_key = _claim(state, channel, recipient, message_id)
        if event_key is None:
            continue
        clean_text = text.strip()
        if clean_text.lower() in _RESET_COMMANDS:
            _clear_session(state, channel, recipient)
            _status(state, event_key, 'uncertain')
            try:
                delivery = _deliver(channel, recipient, _RESET_REPLY, state=state)
                _status(state, event_key, delivery)
                processed += int(delivery == 'sent')
            except (httpx.HTTPError, ValueError, HTTPException) as exc:
                logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
            continue

        session_history = _get_session_history(state, channel, recipient)
        try:
            result = _call_answer(state, clean_text, session_history)
            answer = result.get('answer') if isinstance(result, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                _status(state, event_key, 'failed')
                continue
        except Exception as exc:  # noqa: BLE001 - isolate per-message assistant failure in webhook loop
            logger.warning('channel_answer_failed', extra={'error_type': type(exc).__name__})
            _status(state, event_key, 'failed')
            continue
        # Mark before the network call: a crash/timeout must never trigger an automatic duplicate send.
        _status(state, event_key, 'uncertain')
        try:
            formatted = _channel_reply(answer, result.get('sources') or [], result.get('books') or [])
            delivery = _deliver(channel, recipient, formatted, state=state)
            _status(state, event_key, delivery)
            if delivery == 'sent':
                processed += 1
                _append_session_turn(state, channel, recipient, clean_text, result)
        except (httpx.HTTPError, ValueError, HTTPException) as exc:
            logger.warning('channel_send_failed', extra={'error_type': type(exc).__name__})
            continue
    return {'status': 'received', 'processed': processed}


@router.get('/webhooks/messenger', response_class=PlainTextResponse)
def messenger_verify(request: Request):
    expected, = _config('MESSENGER_VERIFY_TOKEN')
    query = request.query_params
    if query.get('hub.mode') != 'subscribe' or not hmac.compare_digest(query.get('hub.verify_token', '').encode(), expected.encode()):
        raise HTTPException(403, 'Xác minh webhook thất bại.')
    challenge = query.get('hub.challenge', '')
    if not challenge or len(challenge) > 200:
        raise HTTPException(400, 'Challenge không hợp lệ.')
    return challenge


@router.post('/webhooks/messenger')
async def messenger_webhook(request: Request, background_tasks: BackgroundTasks):
    secret, page, _, _ = _config('MESSENGER_APP_SECRET', 'MESSENGER_PAGE_ID', 'MESSENGER_PAGE_ACCESS_TOKEN', 'MESSENGER_GRAPH_VERSION')
    raw = await _body(request)
    expected = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get('x-hub-signature-256', '').encode(), expected.encode()):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    payload = _json(raw)
    if payload.get('object') != 'page' or not isinstance(payload.get('entry'), list):
        raise HTTPException(400, 'Sự kiện Messenger không hợp lệ.')
    events = []
    for entry in payload['entry'][:100]:
        if not isinstance(entry, dict) or str(entry.get('id')) != page or not isinstance(entry.get('messaging'), list):
            continue
        for event in entry['messaging'][:100]:
            if not isinstance(event, dict):
                continue
            sender, target = event.get('sender'), event.get('recipient')
            if not isinstance(sender, dict) or not isinstance(target, dict) or str(target.get('id')) != page or not _fresh(event.get('timestamp')):
                continue
            message = event.get('message')
            if isinstance(message, dict):
                if message.get('is_echo'):
                    continue
                if 'text' in message:
                    events.append((sender.get('id'), message.get('mid'), message.get('text')))
                elif isinstance(message.get('attachments'), list) and message['attachments']:
                    events.append((sender.get('id'), message.get('mid'), None, _NON_TEXT_REPLY))
                continue
            postback = event.get('postback')
            if isinstance(postback, dict):
                postback_payload = str(postback.get('payload') or '').strip()
                postback_mid = postback.get('mid') or f"postback:{event.get('timestamp')}:{postback_payload[:64]}"
                if postback_payload.upper() in ('GET_STARTED', 'START', 'WELCOME') or not postback.get('title'):
                    events.append((sender.get('id'), postback_mid, None, _WELCOME_REPLY))
                else:
                    events.append((sender.get('id'), postback_mid, str(postback.get('title'))))
    if events:
        # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
        background_tasks.add_task(_process, request.app.state, 'messenger', events[:100])
    return {'status': 'received'}


@router.post('/webhooks/zalo')
async def zalo_webhook(request: Request, background_tasks: BackgroundTasks):
    app_id, secret, oa_id = _config('ZALO_APP_ID', 'ZALO_OA_SECRET_KEY', 'ZALO_OA_ID')
    raw = await _body(request)
    # Verify signature before touching the database or distinguishing malformed JSON from bad MACs.
    signature = request.headers.get('x-zevent-signature', '').removeprefix('mac=')
    if not _ZALO_SIGNATURE.fullmatch(signature):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.') from None
    if not isinstance(payload, dict):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp = payload.get('timestamp')
    if isinstance(stamp, bool) or not isinstance(stamp, (str, int)):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp_raw = stamp if isinstance(stamp, str) else str(stamp)
    if not stamp_raw or len(stamp_raw) > 32 or not stamp_raw.isascii():
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    expected = hashlib.sha256(app_id.encode() + raw + stamp_raw.encode('ascii') + secret.encode()).hexdigest()
    if not hmac.compare_digest(signature.lower().encode(), expected.encode()):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    if str(payload.get('app_id')) != app_id or not _fresh(stamp):
        raise HTTPException(403, 'Sự kiện Zalo không hợp lệ hoặc đã hết hạn.')
    db_factory = getattr(request.app.state, 'db', None)
    if not await anyio.to_thread.run_sync(_has_zalo_token_source, db_factory):
        raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')
    event_name = payload.get('event_name')
    message, sender, target = payload.get('message'), payload.get('sender'), payload.get('recipient')
    if isinstance(message, dict) and isinstance(sender, dict) and isinstance(target, dict) and str(target.get('id')) == oa_id:
        if event_name == 'user_send_text':
            event = (sender.get('id'), message.get('msg_id'), message.get('text'))
            # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
            background_tasks.add_task(_process, request.app.state, 'zalo', [event])
        elif event_name in _ZALO_NON_TEXT_EVENTS:
            event = (sender.get('id'), message.get('msg_id'), None, _NON_TEXT_REPLY)
            background_tasks.add_task(_process, request.app.state, 'zalo', [event])
    return {'status': 'received'}


def register_verifier_route(app) -> None:
    """Expose optional Zalo domain verification HTML without conflicting with SPA static assets."""

    @app.get('/zalo_verifier{suffix}.html', response_class=HTMLResponse, include_in_schema=False)
    def zalo_site_verifier(suffix: str):
        content = render_zalo_verifier(f'zalo_verifier{suffix}.html')
        if content is None:
            raise HTTPException(404, 'Not Found')
        return HTMLResponse(content)
