import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from ..services.dialog_memory import Profile, profile_for
from ..services.knowledge import today
from ..services.rag_service import normalize
from .auth import CurrentUser, ensure_current_account, public_user, read_database
from .study import shelf_rows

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
def conversations(request: Request, user: CurrentUser, q: Annotated[str, Query(max_length=120)] = ''):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
        if q.strip():
            needle = normalize(q)
            if not needle:
                return []
            if getattr(db, 'postgres', False):
                return [dict(row) for row in db.execute(
                    """SELECT id,title,created_at,updated_at FROM conversations c
                    WHERE c.user_id=? AND (strpos(fold_catalog(c.title),?)>0 OR EXISTS (
                        SELECT 1 FROM messages m WHERE m.conversation_id=c.id
                        AND strpos(fold_catalog(substr(m.content,1,16000)),?)>0))
                    ORDER BY updated_at DESC,id DESC LIMIT 200""", (user['id'], needle, needle))]
            db.create_function('fold_text', 1, normalize, deterministic=True)
            return [dict(row) for row in db.execute(
                """SELECT id,title,created_at,updated_at FROM conversations c
                WHERE c.user_id=? AND (instr(fold_text(c.title),?) OR EXISTS (
                    SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND instr(fold_text(substr(m.content,1,16000)),?)))
                ORDER BY updated_at DESC,id DESC LIMIT 200""", (user['id'], needle, needle))]
        return [
            dict(x)
            for x in db.execute(
                'SELECT id,title,created_at,updated_at FROM conversations WHERE user_id=? ORDER BY updated_at DESC,id DESC LIMIT 200',
                (user['id'],),
            )
        ]


@router.get('/conversations/{conversation_id}')
def get_conversation(conversation_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: CurrentUser):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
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
        ensure_current_account(db, user, lock=False)
        profile = profile_for(db, user['id'])
        return {**profile.public_fields(), 'favorites': _favorites(db, profile.favorite_ids)}


def _favorites(db, ids):
    if not ids:
        return []
    marks = ','.join('?' for _ in ids)
    return [dict(row) for row in db.execute(
        f'SELECT id,title FROM books WHERE published=TRUE AND id IN ({marks})', tuple(ids)
    )]


@router.post('/memory/books/{row_id}')
def pin_book(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db,user)
        profile = profile_for(db,user['id'])
        if not profile.enabled:
            raise HTTPException(409,'Hãy bật trí nhớ cá nhân trong Tài khoản trước khi ghim sách.')
        if not db.execute('SELECT 1 FROM books WHERE id=? AND published=TRUE',(row_id,)).fetchone():
            raise HTTPException(404,'Không tìm thấy sách đang công bố.')
        if row_id not in profile.favorite_ids:
            if len(profile.favorite_ids)>=20:
                raise HTTPException(409,'Đã ghim 20 sách. Hãy bỏ ghim một cuốn trong Tài khoản.')
            profile.favorite_ids.append(row_id)
            db.execute('UPDATE reader_memory SET profile=? WHERE user_id=?',(profile.model_dump_json(),user['id']))
        return {'ok':True}


@router.put('/memory')
def save_memory(body: Profile, request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        ensure_current_account(db, user)
        if not body.enabled:
            db.execute('DELETE FROM reader_memory WHERE user_id=?', (user['id'],))
            return Profile()
        if body.expires and body.expires < today():
            raise HTTPException(422,'Ngày hết hạn phải từ hôm nay trở đi.')
        if 'favorite_ids' not in body.model_fields_set:
            body.favorite_ids = profile_for(db,user['id']).favorite_ids
        elif body.favorite_ids:
            body.favorite_ids = list(dict.fromkeys(body.favorite_ids))
            count = len(_favorites(db, body.favorite_ids))
            if count != len(body.favorite_ids):
                raise HTTPException(422, 'Có sách không còn công bố. Hãy tải lại danh sách trước khi lưu.')
        db.execute('INSERT INTO reader_memory(user_id,profile) VALUES (?,?) '
                   'ON CONFLICT(user_id) DO UPDATE SET profile=excluded.profile',
                   (user['id'], body.model_dump_json()))
        return body.public_fields()


@router.get('/export')
def export(request: Request, user: CurrentUser):
    with read_database(request) as db:
        db.execute('BEGIN')
        ensure_current_account(db, user, lock=False)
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
            'memory': profile_for(db, user['id'], prune=False).public_fields(),
            'study_shelf': shelf_rows(db, user['id']),
            'topics': [r['topic'] for r in db.execute('SELECT topic FROM followed_topics WHERE user_id=?',(user['id'],))],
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
