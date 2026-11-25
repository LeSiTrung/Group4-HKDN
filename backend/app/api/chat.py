import asyncio
import json
import logging
from typing import Annotated, Literal

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .auth import ensure_current_account, optional_user
from ..services.assistant import stage_callback

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

BookId = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
MAX_HISTORY_TURNS = 20


class HistoryTurn(BaseModel):
    role: Literal['user', 'assistant']
    content: str
    book_ids: list[BookId] = Field(default_factory=list, max_length=5)
    list_book_ids: list[BookId] = Field(default_factory=list, max_length=5)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, strict=True)
    conversation_id: int | None = Field(default=None, gt=0, le=9223372036854775807)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)

    @field_validator('message')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Vui lòng nhập câu hỏi.')
        return value


class ChatResponse(BaseModel):
    answer: str
    status: str
    sources: list[dict]
    suggestions: list[str]
    mode: str
    conversation_id: int | None = None
    message_id: int | None = None
    books: list[dict] = Field(default_factory=list)
    list_book_ids: list[BookId] = Field(default_factory=list, max_length=5)


def _load_context(request: Request, payload: ChatRequest, user):
    cid = payload.conversation_id
    last_message_id = None
    history = [] if user else [turn.model_dump(exclude_defaults=True) for turn in payload.history]
    if cid:
        if not user:
            raise HTTPException(404, 'Không tìm thấy hội thoại.')
        with request.app.state.db() as db:
            db.execute('BEGIN')
            ensure_current_account(db, user)
            if not db.execute('SELECT id FROM conversations WHERE id=? AND user_id=?', (cid, user['id'])).fetchone():
                raise HTTPException(404, 'Không tìm thấy hội thoại.')
            turns = db.execute(
                'SELECT id,role,content,context_query,books,list_book_ids FROM messages '
                'WHERE conversation_id=? ORDER BY id DESC LIMIT ?',
                (cid, MAX_HISTORY_TURNS),
            ).fetchall()
        if turns:
            last_message_id = turns[0]['id']
        for row in reversed(turns):
            turn = dict(row)
            turn.pop('id')
            turn['book_ids'] = [book['id'] for book in json.loads(turn.pop('books'))[:5]]
            turn['list_book_ids'] = json.loads(turn['list_book_ids'])
            history.append(turn)
    return cid, last_message_id, history


def _persist_reply(request: Request, payload: ChatRequest, user, cid, last_message_id, result):
    mid = None
    if user:
        with request.app.state.db() as db:
            ensure_current_account(db, user)
            if cid:
                if not db.execute('SELECT id FROM conversations WHERE id=? AND user_id=?', (cid, user['id'])).fetchone():
                    raise HTTPException(409, 'Hội thoại đã được xóa. Hãy bắt đầu cuộc trò chuyện mới.')
                current_last_id = db.execute('SELECT max(id) FROM messages WHERE conversation_id=?', (cid,)).fetchone()[0]
                if current_last_id != last_message_id:
                    raise HTTPException(409, {
                        'code': 'chat_history_changed',
                        'message': 'Hội thoại vừa có tin nhắn mới ở tab khác. Kiểm tra lịch sử trước khi gửi lại.',
                    })
            else:
                cid = db.execute(
                    'INSERT INTO conversations(user_id,title) VALUES (?,?)',
                    (user['id'], payload.message.strip()[:80]),
                ).lastrowid
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (cid, payload.message))
            mid = db.execute(
                "INSERT INTO messages(conversation_id,role,content,sources,status,mode,books,context_query,list_book_ids) "
                "VALUES (?,'assistant',?,?,?,?,?,?,?)",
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
            ).lastrowid
            db.execute("UPDATE conversations SET updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (cid,))
    return cid, mid


def _sse_event(name: str, data: dict) -> str:
    return f'event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n'


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request, user=Depends(optional_user)):
    cid, last_message_id, history = _load_context(request, payload, user)
    result = request.app.state.answer(payload.message, history)
    cid, mid = _persist_reply(request, payload, user, cid, last_message_id, result)
    return {**result, 'conversation_id': cid, 'message_id': mid}


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request, user=Depends(optional_user)):
    cid, last_message_id, history = await anyio.to_thread.run_sync(_load_context, request, payload, user)

    async def event_stream():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        initial_stage = 'retrieving'
        yield _sse_event('status', {'stage': initial_stage, 'label': 'Đang tra cứu danh mục và tài liệu thư viện...'})
        last_stage = initial_stage

        def on_stage(stage: str, label: str):
            nonlocal last_stage
            if stage == last_stage:
                return
            last_stage = stage
            loop.call_soon_threadsafe(queue.put_nowait, ('status', {'stage': stage, 'label': label}))

        def run_turn():
            try:
                with stage_callback(on_stage):
                    result = request.app.state.answer(payload.message, history)
                saved_cid, mid = _persist_reply(request, payload, user, cid, last_message_id, result)
                response_body = ChatResponse(**{**result, 'conversation_id': saved_cid, 'message_id': mid}).model_dump()
                loop.call_soon_threadsafe(queue.put_nowait, ('done', response_body))
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, str) else exc.detail.get('message', 'Không thể lưu hội thoại.')
                loop.call_soon_threadsafe(queue.put_nowait, ('error', {'detail': detail}))
            except Exception as exc:
                logger.warning('Unexpected error in /api/chat/stream: %s', type(exc).__name__)
                loop.call_soon_threadsafe(queue.put_nowait, ('error', {'detail': 'Không thể xử lý câu hỏi lúc này. Vui lòng thử lại.'}))

        worker = asyncio.create_task(anyio.to_thread.run_sync(run_turn))
        try:
            while True:
                event_name, event_data = await queue.get()
                yield _sse_event(event_name, event_data)
                if event_name in ('done', 'error'):
                    break
        finally:
            if not worker.done():
                worker.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
            else:
                await worker

    return StreamingResponse(
        event_stream(),
        media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )
