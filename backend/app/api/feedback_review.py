import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from .auth import AdminUser, admin_database, require_admin

router = APIRouter(prefix='/admin', tags=['administration'], dependencies=[Depends(require_admin)])

_GAP_PREDICATE = (
    "m.role='assistant' AND "
    "(m.status IN ('not_found','needs_confirmation','clarify') OR m.mode='fallback')"
)
_PRECEDING_USER_SQL = (
    "coalesce((SELECT CASE WHEN previous.role='user' THEN previous.content ELSE '' END "
    "FROM messages previous WHERE previous.conversation_id=m.conversation_id AND previous.id<m.id "
    "ORDER BY previous.id DESC LIMIT 1),'')"
)
_SPACE_RE = re.compile(r'\s+')


class GapResolutionInput(BaseModel):
    resolution: Literal['resolved', 'dismissed'] = 'resolved'
    knowledge_id: Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)] | None = None
    note: str = Field(default='', max_length=500)


@router.get('/feedback')
def review_feedback(
    request: Request,
    user: AdminUser,
    rating: Literal['-1', '1'] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    # Drive from the compact feedback table and look up messages/conversations by INTEGER PRIMARY KEY.
    joined = (
        "FROM feedback f "
        "CROSS JOIN messages m ON m.id=f.message_id "
        "CROSS JOIN conversations c ON c.id=m.conversation_id "
        "WHERE m.role='assistant' AND c.user_id=f.user_id"
    )
    filtered = joined + (' AND f.rating=?' if rating else '')
    params = (int(rating),) if rating else ()
    with admin_database(request, user) as db:
        summary = dict(
            db.execute(
                'SELECT count(CASE WHEN f.rating=1 THEN 1 END) AS positive, '
                'count(CASE WHEN f.rating=-1 THEN 1 END) AS negative ' + joined
            ).fetchone()
        )
        total = db.execute('SELECT count(*) ' + filtered, params).fetchone()[0]
        rows = (
            []
            if (page - 1) * page_size >= total
            else db.execute(
                f"""SELECT m.id AS message_id,
                    {_PRECEDING_USER_SQL} AS question,
                    m.content AS answer, f.rating, f.comment, m.status, m.mode, m.sources """
                + filtered
                + ' ORDER BY f.message_id DESC LIMIT ? OFFSET ?',
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        )
    items = [{**dict(row), 'sources': json.loads(row['sources'])} for row in rows]
    return {'items': items, 'total': total, 'page': page, 'page_size': page_size, 'summary': summary}


@router.get('/gaps')
def review_knowledge_gaps(
    request: Request,
    user: AdminUser,
    kind: Literal['all', 'not_found', 'needs_confirmation', 'clarify', 'fallback'] = 'all',
    state: Literal['open', 'resolved', 'all'] = 'open',
    q: Annotated[str, Query(max_length=200)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    """Privacy-preserving review queue of unanswered, uncertain, or fallback chatbot turns (zero PII)."""
    base = (
        'FROM messages m '
        'INNER JOIN conversations c ON c.id=m.conversation_id '
        'LEFT JOIN gap_resolutions g ON g.message_id=m.id '
        f'WHERE {_GAP_PREDICATE}'
    )
    clauses: list[str] = []
    params: list = []
    if state == 'open':
        clauses.append('g.message_id IS NULL')
    elif state == 'resolved':
        clauses.append('g.message_id IS NOT NULL')
    if kind == 'fallback':
        clauses.append("m.mode='fallback'")
    elif kind != 'all':
        clauses.append('m.status=?')
        params.append(kind)
    needle = q.strip()
    if needle:
        escaped = needle.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        like_term = f'%{escaped}%'
        clauses.append(f"({_PRECEDING_USER_SQL} LIKE ? ESCAPE '\\' OR m.content LIKE ? ESCAPE '\\')")
        params.extend([like_term, like_term])
    filtered = base + ((' AND ' + ' AND '.join(clauses)) if clauses else '')

    with admin_database(request, user) as db:
        summary_row = db.execute(
            'SELECT count(*) AS total, '
            'coalesce(sum(g.message_id IS NULL),0) AS open, '
            "coalesce(sum(g.resolution='resolved'),0) AS resolved, "
            "coalesce(sum(g.resolution='dismissed'),0) AS dismissed, "
            "coalesce(sum(g.message_id IS NULL AND m.status='not_found'),0) AS not_found, "
            "coalesce(sum(g.message_id IS NULL AND m.status='needs_confirmation'),0) AS needs_confirmation, "
            "coalesce(sum(g.message_id IS NULL AND m.status='clarify'),0) AS clarify, "
            "coalesce(sum(g.message_id IS NULL AND m.mode='fallback'),0) AS fallback "
            + base
        ).fetchone()
        summary = {
            key: int(summary_row[key])
            for key in ('total', 'open', 'resolved', 'dismissed', 'not_found', 'needs_confirmation', 'clarify', 'fallback')
        }
        total = int(db.execute('SELECT count(*) ' + filtered, tuple(params)).fetchone()[0])
        rows = (
            []
            if (page - 1) * page_size >= total
            else db.execute(
                f"""SELECT m.id AS message_id,
                    {_PRECEDING_USER_SQL} AS question,
                    m.content AS answer, m.status, m.mode, m.sources, m.created_at,
                    g.resolution AS resolution_state, g.knowledge_id AS resolution_knowledge_id,
                    g.note AS resolution_note, g.resolved_at AS resolution_at """
                + filtered
                + ' ORDER BY m.id DESC LIMIT ? OFFSET ?',
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        )
        recent_rows = db.execute(
            f"""SELECT {_PRECEDING_USER_SQL} AS question, m.status, m.mode, m.created_at """
            + base
            + ' AND g.message_id IS NULL ORDER BY m.id DESC LIMIT 500'
        ).fetchall()

    items = []
    for row in rows:
        data = dict(row)
        res_state = data.pop('resolution_state')
        res_kid = data.pop('resolution_knowledge_id')
        res_note = data.pop('resolution_note')
        res_at = data.pop('resolution_at')
        data['sources'] = json.loads(data['sources'])
        data['resolution'] = (
            {
                'resolution': res_state,
                'knowledge_id': res_kid,
                'note': res_note or '',
                'resolved_at': res_at,
            }
            if res_state
            else None
        )
        items.append(data)

    grouped: dict[str, dict] = {}
    for row in recent_rows:
        raw_q = (row['question'] or '').strip()
        if not raw_q:
            continue
        key = _SPACE_RE.sub(' ', raw_q).casefold()
        entry = grouped.get(key)
        if entry is None:
            grouped[key] = {
                'question': raw_q[:300],
                'count': 1,
                'latest_status': row['status'] or ('fallback' if row['mode'] == 'fallback' else 'not_found'),
                'latest_mode': row['mode'] or '',
                'latest_at': row['created_at'],
            }
        else:
            entry['count'] += 1
    top_questions = sorted(grouped.values(), key=lambda item: (-item['count'], item['latest_at'] or ''), reverse=False)[:5]

    return {
        'items': items,
        'total': total,
        'page': page,
        'page_size': page_size,
        'summary': summary,
        'top_questions': top_questions,
    }


@router.post('/gaps/{message_id}/resolve')
def resolve_knowledge_gap(
    message_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: GapResolutionInput,
    request: Request,
    user: AdminUser,
):
    """Mark an unanswered/fallback turn as resolved (optionally linked to a FAQ ID) or dismissed."""
    with admin_database(request, user, write=True) as db:
        target = db.execute(
            f'SELECT m.id FROM messages m INNER JOIN conversations c ON c.id=m.conversation_id WHERE m.id=? AND {_GAP_PREDICATE}',
            (message_id,),
        ).fetchone()
        if not target:
            raise HTTPException(404, 'Không tìm thấy khoảng trống tri thức cần xử lý.')
        knowledge_id = body.knowledge_id
        if knowledge_id is not None:
            if not db.execute('SELECT id FROM knowledge WHERE id=?', (knowledge_id,)).fetchone():
                raise HTTPException(404, 'Không tìm thấy mục tri thức liên kết.')
        note = body.note.strip()
        db.execute(
            """INSERT INTO gap_resolutions(message_id,resolution,knowledge_id,note,resolved_by)
               VALUES (?,?,?,?,?)
               ON CONFLICT(message_id) DO UPDATE SET
                 resolution=excluded.resolution,
                 knowledge_id=excluded.knowledge_id,
                 note=excluded.note,
                 resolved_by=excluded.resolved_by,
                 resolved_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')""",
            (message_id, body.resolution, knowledge_id, note, user['id']),
        )
        audit_target = f'{message_id}:{body.resolution}' + (f':knowledge={knowledge_id}' if knowledge_id else '')
        db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (user['id'], f'gap.{body.resolution}', audit_target))
        saved = dict(
            db.execute(
                'SELECT resolution, knowledge_id, note, resolved_at FROM gap_resolutions WHERE message_id=?',
                (message_id,),
            ).fetchone()
        )
    return {'ok': True, 'message_id': message_id, 'resolution': saved}


@router.delete('/gaps/{message_id}/resolve')
def reopen_knowledge_gap(
    message_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    request: Request,
    user: AdminUser,
):
    """Reopen a previously resolved or dismissed knowledge gap."""
    with admin_database(request, user, write=True) as db:
        removed = db.execute('DELETE FROM gap_resolutions WHERE message_id=?', (message_id,)).rowcount
        if not removed:
            raise HTTPException(404, 'Khoảng trống tri thức này chưa được đánh dấu xử lý.')
        db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (user['id'], 'gap.reopen', str(message_id)))
    return {'ok': True, 'message_id': message_id}
