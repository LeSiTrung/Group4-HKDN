import asyncio
import inspect
import json
import logging
import re
import threading
import time
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, PrivateAttr, field_validator

from ..database.shared import Conflict, Unavailable
from ..services import dialog_memory, llm_service
from ..services.assistant import result as result_of
from ..services.assistant import show_named_title, stage_callback
from ..services.circulation import attach_circulation_from_factory
from ..services.followup import keep_shown_list, offer_comparison
from ..services.meant import history_as_meant, meant_text, reply_as_meant
from ..services.nearest_question import choices, nearest
from .auth import OptionalUser, ensure_current_account, expired_session, read_database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

BookId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
MAX_HISTORY_TURNS = 20
MAX_HISTORY_CONTENT_CHARS = 65536
MAX_CHAT_MESSAGE_CHARS = 262144


def _validate_utf8_text(value: str) -> str:
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('Nội dung chứa ký tự Unicode không hợp lệ.') from exc
    return value


class HistoryTurn(BaseModel):
    summary: dialog_memory.Summary | None = None
    role: Literal['user', 'assistant']
    content: str = Field(max_length=MAX_HISTORY_CONTENT_CHARS)
    book_ids: list[BookId] = Field(default_factory=list, max_length=5)
    list_book_ids: list[BookId] = Field(default_factory=list, max_length=5)

    @field_validator('content')
    @classmethod
    def valid_utf8(cls, value: str) -> str:
        return _validate_utf8_text(value)


class ChatRequest(BaseModel):
    _summary: dialog_memory.Summary = PrivateAttr(default_factory=dialog_memory.Summary)
    message: str = Field(min_length=1, max_length=MAX_CHAT_MESSAGE_CHARS, strict=True)
    conversation_id: BookId | None = None
    book_id: BookId | None = None
    history: list[HistoryTurn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)

    @field_validator('message')
    @classmethod
    def nonblank(cls, value):
        _validate_utf8_text(value)
        if not value.strip():
            raise ValueError('Vui lòng nhập câu hỏi.')
        return value


class ChatResponse(BaseModel):
    summary: dialog_memory.Summary | None = None
    answer: str
    status: str
    sources: list[dict]
    suggestions: list[str]
    mode: str
    conversation_id: int | None = None
    message_id: int | None = None
    books: list[dict] = Field(default_factory=list)
    list_book_ids: list[BookId] = Field(default_factory=list, max_length=5)
    circulation_action: dict | None = None


_STORED_CHARS_SQL = (
    '(SELECT coalesce(sum(length(m.content)), 0) FROM messages m '
    'JOIN conversations c ON c.id=m.conversation_id WHERE c.user_id=?)'
)


def _quota_snapshot(db, user_id: int, cid: int | None, *, require_existing: bool = False):
    """Read account limits and conversation state together, never cache between transactions."""
    if cid is None:
        return db.execute(
            f'SELECT {_STORED_CHARS_SQL} AS stored_chars, '
            '(SELECT count(*) FROM conversations WHERE user_id=?) AS item_count',
            (user_id, user_id),
        ).fetchone()
    # The LEFT JOIN retains one row for a removed conversation, without reading
    # messages from an unrelated conversation. Count and max scan its messages once.
    # Preflight requires the owner's row first (missing returns 404 without a quota scan).
    # On write, keep an anchor so character quota still takes precedence if the
    # conversation disappeared while the reply was being generated.
    source = ('FROM conversations c LEFT JOIN messages m ON m.conversation_id=c.id '
              'WHERE c.id=? AND c.user_id=?' if require_existing else
              'FROM (SELECT 1 AS anchor) AS a '
              'LEFT JOIN conversations c ON c.id=? AND c.user_id=? '
              'LEFT JOIN messages m ON m.conversation_id=c.id')
    return db.execute(
        f'SELECT {_STORED_CHARS_SQL} AS stored_chars, c.id AS owned_id, '
        'count(m.id) AS item_count, max(m.id) AS last_id '
        f'{source} GROUP BY c.id',
        (user_id, cid, user_id),
    ).fetchone()


def _check_text_quota(snapshot, added_chars: int) -> None:
    if snapshot['stored_chars'] + added_chars > MAX_USER_MESSAGE_CHARS:
        raise HTTPException(422, 'Dung lượng lịch sử hội thoại của tài khoản đã đạt giới hạn. Hãy xóa bớt hội thoại cũ.')


def _check_item_quota(snapshot, cid: int | None) -> None:
    if cid is not None and snapshot['item_count'] >= MAX_MESSAGES_PER_CONVERSATION:
        raise HTTPException(422, 'Cuộc trò chuyện đã đạt giới hạn tin nhắn. Hãy tạo cuộc trò chuyện mới.')
    if cid is None and snapshot['item_count'] >= MAX_CONVERSATIONS_PER_USER:
        raise HTTPException(422, 'Bạn đã đạt giới hạn 200 cuộc trò chuyện. Hãy xóa bớt hội thoại cũ trước khi tạo mới.')


# PostgreSQL READ COMMITTED takes a snapshot per statement. A second tab may
# commit a turn and replace its summary between statements, so read both here.
# The NULL id is the optional summary record, returned once even with no turns.
_SAVED_CONTEXT_SQL = (
    'SELECT id,role,content,context_query,books,list_book_ids,NULL AS saved_summary '
    'FROM (SELECT id,role,content,context_query,books,list_book_ids FROM messages '
    'WHERE conversation_id=? ORDER BY id DESC LIMIT ?) AS recent_turns '
    'UNION ALL SELECT NULL,NULL,NULL,NULL,NULL,NULL,summary '
    'FROM conversation_summaries WHERE conversation_id=? ORDER BY id DESC NULLS LAST'
)


def _load_context(request: Request, payload: ChatRequest, user):
    cid = payload.conversation_id
    last_message_id = None
    if user:
        history = []
    else:
        history = [
            turn.model_dump(exclude_defaults=True, exclude={'summary'})
            for turn in payload.history
            if not llm_service._has_prompt_injection(turn.content)
        ]
        if (
            payload.history
            and payload.history[-1].role == 'assistant'
            and payload.history[-1].summary
            and not llm_service._has_prompt_injection(payload.history[-1].content)
        ):
            payload._summary = payload.history[-1].summary
    if user:
        with read_database(request) as db:
            db.execute('BEGIN')
            ensure_current_account(db, user, lock=False)
            snapshot = _quota_snapshot(db, user['id'], cid, require_existing=True)
            if snapshot is None:
                raise HTTPException(404, 'Không tìm thấy hội thoại.')
            _check_text_quota(snapshot, len(payload.message))
            _check_item_quota(snapshot, cid)
            if cid:
                turns = db.execute(_SAVED_CONTEXT_SQL, (cid, MAX_HISTORY_TURNS, cid)).fetchall()
                if turns and turns[-1]['id'] is None:
                    payload._summary = dialog_memory.Summary.model_validate_json(turns.pop()['saved_summary'])
            else:
                turns = []
        if turns:
            last_message_id = turns[0]['id']
        for row in reversed(turns):
            turn = dict(row)
            turn.pop('id')
            turn.pop('saved_summary')
            turn['book_ids'] = [book['id'] for book in json.loads(turn.pop('books'))[:5]]
            turn['list_book_ids'] = json.loads(turn['list_book_ids'])[:5]
            history.append(turn)
    elif cid:
        raise HTTPException(404, 'Không tìm thấy hội thoại.')
    return cid, last_message_id, history


class _StreamCancelled(Exception):
    """Internal sentinel used to abort and roll back persistence after client SSE disconnect."""


MAX_CONVERSATIONS_PER_USER = 200
MAX_MESSAGES_PER_CONVERSATION = 500
MAX_USER_MESSAGE_CHARS = 4_000_000


def _persist_reply(request: Request, payload: ChatRequest, user, cid, last_message_id, result, *,
                   cancelled=None, preview=None):
    mid = None
    if user:
        with request.app.state.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if cancelled is not None and cancelled.is_set():
                raise _StreamCancelled
            ensure_current_account(db, user)
            snapshot = _quota_snapshot(db, user['id'], cid)
            _check_text_quota(snapshot, len(payload.message) + len(result['answer']))
            if cid:
                if snapshot['owned_id'] is None:
                    raise HTTPException(409, 'Hội thoại đã được xóa. Hãy bắt đầu cuộc trò chuyện mới.')
                current_last_id = snapshot['last_id']
                if current_last_id != last_message_id:
                    raise HTTPException(409, {
                        'code': 'chat_history_changed',
                        'message': 'Hội thoại vừa có tin nhắn mới ở tab khác. Kiểm tra lịch sử trước khi gửi lại.',
                    })
            _check_item_quota(snapshot, cid)
            if not cid:
                cid = db.execute(
                    'INSERT INTO conversations(user_id,title) VALUES (?,?) RETURNING id',
                    (user['id'], payload.message.strip()[:80]),
                ).fetchone()[0]
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, payload.message))
            mid = db.execute(
                "INSERT INTO messages(conversation_id,role,content,sources,status,mode,books,context_query,list_book_ids) "
                "VALUES (?,'assistant',?,?,?,?,?,?,?) RETURNING id",
                (
                    cid,
                    result['answer'],
                    json.dumps(result['sources'], ensure_ascii=False),
                    result['status'],
                    result['mode'],
                    json.dumps(result.get('books', []), ensure_ascii=False),
                    result.get('context_query', ''),
                    json.dumps(result.get('list_book_ids', [])),
                ),
            ).fetchone()[0]
            db.execute("UPDATE conversations SET updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (cid,))
            db.execute('INSERT INTO conversation_summaries(conversation_id,summary) VALUES (?,?) '
                       'ON CONFLICT(conversation_id) DO UPDATE SET summary=excluded.summary',
                       (cid, payload._summary.model_dump_json()))
            # The model selects sentence IDs, not displayable tokens. Preview only
            # checked public guidance after authorization and before remote commit.
            if (preview and result['mode'] in ('faq', 'rag') and result['status'] == 'answered'
                    and result['sources'] and not result.get('books') and not result.get('circulation_action')
                    and all(ref.get('review') in ('verified', 'reviewed_public') for ref in result['sources'])):
                preview(result['answer'])
            if cancelled is not None and cancelled.is_set():
                raise _StreamCancelled
    return cid, mid


def _sse_event(name: str, data: dict) -> str:
    return f'event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n'


def _reader_profile(state, user):
    store = getattr(state, 'store', None)
    if (getattr(store, 'postgres', False) and getattr(state.db, '__self__', None) is store
            and '_session_token_hash' in user):
        # Keep the post-context authorization check and the private profile in
        # one snapshot. A revoked session cannot join to reader_memory.
        row = store.query_one(
            'SELECT s.user_id AS session_user, m.profile FROM users u '
            'LEFT JOIN sessions s ON s.user_id=u.id AND s.token_hash=? AND s.expires_at>? '
            'LEFT JOIN reader_memory m ON m.user_id=s.user_id '
            'WHERE u.id=? AND u.password_hash=? AND u.active=TRUE',
            (user['_session_token_hash'], int(time.time()), user['id'], user['password_hash']),
        )
        if not row:
            raise HTTPException(409, 'Tài khoản đã thay đổi trong khi xử lý. Vui lòng đăng nhập lại.')
        if row['session_user'] is None:
            raise expired_session(secure=bool(user.get('_secure_cookies', False)))
        profile = dialog_memory.decode_profile(row['profile'])
        if not profile.expires or profile.expires >= dialog_memory.today():
            return profile
        # Expiration needs a write. Recheck access and prune only the current value.
    with state.db() as db:
        ensure_current_account(db, user, lock=False)
        return dialog_memory.profile_for(db, user['id'])


_BROKEN_RULE = (LookupError, TypeError, ValueError, AttributeError, StopIteration, RecursionError, re.error)
_COULD_NOT_READ = 'Mình chưa đọc được câu này do lỗi phía mình, và lỗi đã được ghi lại. Bạn thử viết lại bằng câu khác, hoặc chọn một câu bên dưới nhé.'


def _run_answer(request: Request, payload: ChatRequest, history, user=None):
    answer_fn = request.app.state.answer
    params = inspect.signature(answer_fn).parameters
    kwargs = {}
    if payload.book_id is not None and 'book_id' in params:
        kwargs['book_id'] = payload.book_id
    if 'user' in params:
        kwargs['user'] = user
    profile = dialog_memory.Profile()
    if user and not payload.book_id:
        profile = _reader_profile(request.app.state, user)
    state = request.app.state
    is_injected = (llm_service._has_prompt_injection(payload.message)
                   or llm_service._has_prompt_injection(meant_text(state, payload.message).text))

    def reply_to(message):
        try:
            return answer_to(message)
        except _BROKEN_RULE as exc:
            # One wording that trips a rule must not leave the reader without an answer. The log keeps the trace.
            logger.exception('answer_failed', extra={'error_type': type(exc).__name__})
            near = choices(nearest(state, message))
            return {**result_of(_COULD_NOT_READ, 'clarify', suggestions=[*near, 'Tôi muốn gặp thủ thư'][:4]), '_summary_question': message}

    def answer_to(message):
        if payload.book_id or is_injected:
            return {**keep_shown_list(answer_fn(message, history, **kwargs), message, history), '_summary_question': message}
        result, question = dialog_memory.resolve(state, message, history, payload._summary, profile)
        if result is None:
            result = keep_shown_list(answer_fn(question, history, **kwargs), question, history)
        return {'_summary_question': question, **offer_comparison(message, show_named_title(state, message, result, user))}

    if is_injected:
        result = reply_to(payload.message)
    else:
        history = history_as_meant(state, history)
        result = reply_as_meant(state, payload.message, reply_to)
    result.pop('unsure', None)
    summary_question = result.pop('_summary_question')
    if not is_injected:
        dialog_memory.update(payload._summary, summary_question, result)
    if not user:
        result = {**result, 'summary': payload._summary}
    if (
        isinstance(result, dict)
        and result.get('books')
        and getattr(request.app.state.settings, 'circulation', False)
        and any('circulation' not in book for book in result['books'] if isinstance(book, dict))
    ):
        books_list = result['books']
        result = {
            **result,
            'books': attach_circulation_from_factory(
                request.app.state.db,
                books_list,
                request.app.state.settings,
                user['id'] if user else None,
            ),
        }
    return result


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request, user: OptionalUser):
    cid, last_message_id, history = _load_context(request, payload, user)
    result = _run_answer(request, payload, history, user)
    cid, mid = _persist_reply(request, payload, user, cid, last_message_id, result)
    return {**result, 'conversation_id': cid, 'message_id': mid}


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request, user: OptionalUser):
    cid, last_message_id, history = await anyio.to_thread.run_sync(_load_context, request, payload, user)

    async def event_stream():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        cancelled = threading.Event()
        finished = False
        initial_stage = 'retrieving'
        yield _sse_event('status', {'stage': initial_stage, 'label': 'Đang tra cứu danh mục và tài liệu thư viện...'})
        last_stage = initial_stage

        def emit(event_name: str, data: dict) -> None:
            if cancelled.is_set() or loop.is_closed():
                return
            try:
                loop.call_soon_threadsafe(queue.put_nowait, (event_name, data))
            except RuntimeError:
                return

        def on_stage(stage: str, label: str):
            nonlocal last_stage
            if cancelled.is_set() or stage == last_stage:
                return
            last_stage = stage
            emit('status', {'stage': stage, 'label': label})

        def run_turn():
            try:
                with stage_callback(on_stage):
                    result = _run_answer(request, payload, history, user)
                if cancelled.is_set():
                    return
                saved_cid, mid = _persist_reply(
                    request, payload, user, cid, last_message_id, result, cancelled=cancelled,
                    preview=lambda text: emit('delta', {'text': text}),
                )
                if cancelled.is_set():
                    return
                response_body = ChatResponse(**{**result, 'conversation_id': saved_cid, 'message_id': mid}).model_dump()
                emit('done', response_body)
            except _StreamCancelled:
                return
            except HTTPException as exc:
                if cancelled.is_set():
                    return
                if isinstance(exc.detail, dict):
                    error_payload = {
                        'detail': exc.detail.get('message', 'Không thể lưu hội thoại.'),
                        'status': exc.status_code,
                    }
                    if exc.detail.get('code'):
                        error_payload['code'] = exc.detail['code']
                else:
                    error_payload = {'detail': exc.detail, 'status': exc.status_code}
                emit('error', error_payload)
            except Conflict:
                if cancelled.is_set():
                    return
                emit('error', {
                    'detail': 'Dữ liệu đã thay đổi. Tải lại trước khi lưu.',
                    'status': 409,
                })
            except Unavailable:
                if cancelled.is_set():
                    return
                emit('error', {
                    'detail': 'Kho dữ liệu tạm thời mất kết nối.',
                    'status': 503,
                })
            except Exception as exc:  # noqa: BLE001
                if cancelled.is_set():
                    return
                logger.warning('Unexpected error in /api/chat/stream: %s', type(exc).__name__, extra={'error_type': type(exc).__name__})
                emit('error', {
                    'detail': 'Không thể xử lý câu hỏi lúc này. Vui lòng thử lại.',
                    'status': 500,
                })

        worker = asyncio.create_task(anyio.to_thread.run_sync(run_turn))
        try:
            while True:
                try:
                    event_name, event_data = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ': ping\n\n'
                    continue
                yield _sse_event(event_name, event_data)
                if event_name in ('done', 'error'):
                    finished = True
                    break
        finally:
            if not finished:
                cancelled.set()
            if not worker.done():
                worker.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
            else:
                await worker

    return StreamingResponse(
        event_stream(),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )
