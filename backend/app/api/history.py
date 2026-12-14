import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field

from ..services.dialog_memory import Profile, profile_for
from .auth import CurrentUser, ensure_current_account, public_user

router = APIRouter(tags=['history'])


def _decode_message(row):
    message = dict(row)
    message['sources'] = json.loads(message['sources'])
    message['books'] = json.loads(message['books'])
    message['list_book_ids'] = json.loads(message['list_book_ids'])
    return message


def conversation(db, user_id, row):
    messages = [
        _decode_message(x)
        for x in db.execute(
            '''SELECT m.*, f.rating AS feedback_rating, f.comment AS feedback_comment
               FROM messages m LEFT JOIN feedback f ON f.message_id=m.id AND f.user_id=?
               WHERE m.conversation_id=? ORDER BY m.id''',
            (user_id, row['id']),
        )
    ]
    return {**dict(row), 'messages': messages}


@router.get('/conversations')
def conversations(request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
        return [
            dict(x)
            for x in db.execute(
                'SELECT id,title,created_at,updated_at FROM conversations WHERE user_id=? ORDER BY updated_at DESC,id DESC',
                (user['id'],),
            )
        ]


@router.get('/conversations/{conversation_id}')
def get_conversation(conversation_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
        row = db.execute('SELECT * FROM conversations WHERE id=? AND user_id=?', (conversation_id, user['id'])).fetchone()
        if not row:
            raise HTTPException(404, 'Không tìm thấy hội thoại.')
        return conversation(db, user['id'], row)


@router.delete('/conversations/{conversation_id}')
def remove_conversation(conversation_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        count = db.execute('DELETE FROM conversations WHERE id=? AND user_id=?', (conversation_id, user['id'])).rowcount
    if not count:
        raise HTTPException(404, 'Không tìm thấy hội thoại.')
    return {'ok': True}


@router.get('/memory')
def get_memory(request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        return profile_for(db, user['id'])


@router.put('/memory')
def save_memory(body: Profile, request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        if not body.enabled:
            db.execute('DELETE FROM reader_memory WHERE user_id=?', (user['id'],))
            return Profile()
        db.execute('INSERT INTO reader_memory(user_id,profile) VALUES (?,?) '
                   'ON CONFLICT(user_id) DO UPDATE SET profile=excluded.profile',
                   (user['id'], body.model_dump_json()))
        return body


@router.get('/export')
def export(request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN')
        ensure_current_account(db, user)
        rows = db.execute('SELECT * FROM conversations WHERE user_id=? ORDER BY id', (user['id'],)).fetchall()
        by_conversation = {row['id']: [] for row in rows}
        if by_conversation:
            for row in db.execute(
                '''SELECT m.*, f.rating AS feedback_rating, f.comment AS feedback_comment
                   FROM messages m
                   JOIN conversations c ON c.id=m.conversation_id
                   LEFT JOIN feedback f ON f.message_id=m.id AND f.user_id=?
                   WHERE c.user_id=?
                   ORDER BY m.conversation_id, m.id''',
                (user['id'], user['id']),
            ):
                decoded = _decode_message(row)
                bucket = by_conversation.get(decoded['conversation_id'])
                if bucket is not None:
                    bucket.append(decoded)
        return {
            'user': public_user(user),
            'memory': profile_for(db, user['id']),
            'conversations': [{**dict(row), 'messages': by_conversation[row['id']]} for row in rows],
        }


class Feedback(BaseModel):
    message_id: Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
    rating: Annotated[int, Field(strict=True)]
    comment: str = Field(default='', max_length=1000)


@router.post('/feedback')
def feedback(body: Feedback, request: Request, user: CurrentUser):
    if body.rating not in (-1, 1):
        raise HTTPException(422, 'Đánh giá phải là -1 hoặc 1.')
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        row = db.execute("SELECT m.id FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE m.id=? AND c.user_id=? AND m.role='assistant'", (body.message_id, user['id'])).fetchone()
        if not row:
            raise HTTPException(404, 'Không tìm thấy câu trả lời.')
        db.execute('INSERT INTO feedback VALUES (?,?,?,?) ON CONFLICT(user_id,message_id) DO UPDATE SET rating=excluded.rating,comment=excluded.comment', (user['id'], body.message_id, body.rating, body.comment))
    return {'ok': True}
