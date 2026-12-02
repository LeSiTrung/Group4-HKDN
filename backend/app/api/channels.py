"""Authenticated incoming text webhooks; no library transaction tools exposed."""

import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
from contextlib import contextmanager

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse

router = APIRouter(tags=['channels'])
logger = logging.getLogger('app.api.channels')
MAX_BODY = 262144
_ZALO_SIGNATURE = re.compile(r'^[0-9a-fA-F]{64}$')
_ZALO_TIMESTAMP_RE = re.compile(rb'"timestamp"\s*:\s*(?:"([^"\\]{1,32})"|(\d{1,20}))')

_client_lock = threading.Lock()
_shared_client: httpx.Client | None = None


def _get_shared_client() -> httpx.Client:
    global _shared_client
    with _client_lock:
        if _shared_client is None or _shared_client.is_closed:
            _shared_client = httpx.Client(
                timeout=httpx.Timeout(10, connect=5),
                follow_redirects=False,
                trust_env=False,
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return _shared_client


def close_client() -> None:
    global _shared_client
    with _client_lock:
        if _shared_client is not None and not _shared_client.is_closed:
            _shared_client.close()
        _shared_client = None


@contextmanager
def _client():
    yield _get_shared_client()


def _config(*names):
    values = [os.getenv(name, '') for name in names]
    if not all(values):
        raise HTTPException(503, 'Kênh nhắn tin chưa được cấu hình đầy đủ.')
    return values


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
        connection.execute('CREATE TABLE IF NOT EXISTS channel_events (event_key TEXT PRIMARY KEY, channel TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL)')
        connection.execute('BEGIN IMMEDIATE')
        cursor = connection.execute('INSERT OR IGNORE INTO channel_events(event_key,channel,status,created_at) VALUES (?,?,?,?)', (event_key, channel, 'processing', int(time.time())))
        claimed = cursor.rowcount == 1
    return event_key if claimed else None


def _status(state_or_request, event_key, state_value):
    state = _resolve_state(state_or_request)
    with state.db() as connection:
        connection.execute('UPDATE channel_events SET status=? WHERE event_key=?', (state_value, event_key))


def _send(channel, recipient, answer):
    with _client() as client:
        if channel == 'messenger':
            token, page, version = _config('MESSENGER_PAGE_ACCESS_TOKEN', 'MESSENGER_PAGE_ID', 'MESSENGER_GRAPH_VERSION')
            if not re.fullmatch(r'v\d+\.\d+', version) or not re.fullmatch(r'[A-Za-z0-9_-]+', page):
                raise ValueError('Invalid channel configuration')
            response = client.post(
                f'https://graph.facebook.com/{version}/{page}/messages',
                headers={'Authorization': 'Bearer ' + token},
                json={'recipient': {'id': recipient}, 'messaging_type': 'RESPONSE', 'message': {'text': answer[:2000]}},
            )
            data = response.json()
            return response.status_code == 200 and isinstance(data, dict) and isinstance(data.get('message_id'), str) and bool(data['message_id'])
        token, = _config('ZALO_ACCESS_TOKEN')
        response = client.post(
            'https://openapi.zalo.me/v3.0/oa/message/cs',
            headers={'access_token': token},
            json={'recipient': {'user_id': recipient}, 'message': {'text': answer[:2000]}},
        )
        data = response.json()
        return response.status_code == 200 and isinstance(data, dict) and data.get('error') == 0 and isinstance(data.get('data'), dict) and bool(data['data'].get('message_id'))


def _channel_reply(answer, sources):
    links = []
    for source in sources:
        url = source.get('url', '') if isinstance(source, dict) else ''
        if isinstance(url, str) and re.fullmatch(r'https://[^\s]{1,380}', url) and url not in links:
            links.append(url)
        if len(links) == 3:
            break
    if not links:
        return answer
    references = '\n\nNguồn thư viện:\n' + '\n'.join(links)
    return answer[:2000 - len(references)].rstrip() + references


def _process(state_or_request, channel, events):
    state = _resolve_state(state_or_request)
    processed = 0
    for recipient, message_id, text in events:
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
        try:
            result = state.answer(text.strip())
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
            answer = _channel_reply(answer, result.get('sources') or [])
            acknowledged = _send(channel, recipient, answer)
            _status(state, event_key, 'sent' if acknowledged else 'uncertain')
            processed += int(acknowledged)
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
            message, sender, target = event.get('message'), event.get('sender'), event.get('recipient')
            if not isinstance(message, dict) or not isinstance(sender, dict) or not isinstance(target, dict) or message.get('is_echo') or str(target.get('id')) != page or not _fresh(event.get('timestamp')):
                continue
            events.append((sender.get('id'), message.get('mid'), message.get('text')))
    if events:
        # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
        background_tasks.add_task(_process, request.app.state, 'messenger', events[:100])
    return {'status': 'received'}


@router.post('/webhooks/zalo')
async def zalo_webhook(request: Request, background_tasks: BackgroundTasks):
    app_id, secret, oa_id, _ = _config('ZALO_APP_ID', 'ZALO_OA_SECRET_KEY', 'ZALO_OA_ID', 'ZALO_ACCESS_TOKEN')
    raw = await _body(request)
    # Verify signature before parsing untrusted JSON or leaking app_id/timestamp validity.
    signature = request.headers.get('x-zevent-signature', '').removeprefix('mac=')
    if not _ZALO_SIGNATURE.fullmatch(signature):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp_match = _ZALO_TIMESTAMP_RE.search(raw)
    if not stamp_match:
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    stamp_raw = (stamp_match.group(1) or stamp_match.group(2)).decode('ascii', errors='ignore')
    expected = hashlib.sha256(app_id.encode() + raw + stamp_raw.encode() + secret.encode()).hexdigest()
    if not hmac.compare_digest(signature.lower().encode(), expected.encode()):
        raise HTTPException(403, 'Chữ ký webhook không hợp lệ.')
    payload = _json(raw)
    stamp = payload.get('timestamp')
    if str(stamp) != stamp_raw or str(payload.get('app_id')) != app_id or not _fresh(stamp):
        raise HTTPException(403, 'Sự kiện Zalo không hợp lệ hoặc đã hết hạn.')
    message, sender, target = payload.get('message'), payload.get('sender'), payload.get('recipient')
    if payload.get('event_name') == 'user_send_text' and isinstance(message, dict) and isinstance(sender, dict) and isinstance(target, dict) and str(target.get('id')) == oa_id:
        event = (sender.get('id'), message.get('msg_id'), message.get('text'))
        # shortcut: in-process delivery is for pilot use, use a durable queue before unattended deployment.
        background_tasks.add_task(_process, request.app.state, 'zalo', [event])
    return {'status': 'received'}
