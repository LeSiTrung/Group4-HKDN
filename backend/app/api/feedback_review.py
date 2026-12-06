import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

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
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    """Privacy-preserving review queue of unanswered, uncertain, or fallback chatbot turns (zero PII)."""
    base = (
        'FROM messages m '
        'INNER JOIN conversations c ON c.id=m.conversation_id '
        f'WHERE {_GAP_PREDICATE}'
    )
    if kind == 'fallback':
        filtered = base + " AND m.mode='fallback'"
        params = ()
    elif kind != 'all':
        filtered = base + ' AND m.status=?'
        params = (kind,)
    else:
        filtered = base
        params = ()

    with admin_database(request, user) as db:
        summary_row = db.execute(
            'SELECT count(*) AS total, '
            "coalesce(sum(m.status='not_found'),0) AS not_found, "
            "coalesce(sum(m.status='needs_confirmation'),0) AS needs_confirmation, "
            "coalesce(sum(m.status='clarify'),0) AS clarify, "
            "coalesce(sum(m.mode='fallback'),0) AS fallback "
            + base
        ).fetchone()
        summary = {key: int(summary_row[key]) for key in ('total', 'not_found', 'needs_confirmation', 'clarify', 'fallback')}
        total = int(db.execute('SELECT count(*) ' + filtered, params).fetchone()[0])
        rows = (
            []
            if (page - 1) * page_size >= total
            else db.execute(
                f"""SELECT m.id AS message_id,
                    {_PRECEDING_USER_SQL} AS question,
                    m.content AS answer, m.status, m.mode, m.sources, m.created_at """
                + filtered
                + ' ORDER BY m.id DESC LIMIT ? OFFSET ?',
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        )
        recent_rows = db.execute(
            f"""SELECT {_PRECEDING_USER_SQL} AS question, m.status, m.mode, m.created_at """
            + base
            + ' ORDER BY m.id DESC LIMIT 500'
        ).fetchall()

    items = [{**dict(row), 'sources': json.loads(row['sources'])} for row in rows]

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
