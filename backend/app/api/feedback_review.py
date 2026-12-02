import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from .auth import AdminUser, admin_database, require_admin

router = APIRouter(prefix='/admin', tags=['administration'], dependencies=[Depends(require_admin)])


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
                """SELECT m.id AS message_id,
                    coalesce((SELECT CASE WHEN previous.role='user' THEN previous.content ELSE '' END
                        FROM messages previous WHERE previous.conversation_id=m.conversation_id AND previous.id<m.id
                        ORDER BY previous.id DESC LIMIT 1),'') AS question,
                    m.content AS answer, f.rating, f.comment, m.status, m.mode, m.sources """
                + filtered
                + ' ORDER BY f.message_id DESC LIMIT ? OFFSET ?',
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
        )
    items = [{**dict(row), 'sources': json.loads(row['sources'])} for row in rows]
    return {'items': items, 'total': total, 'page': page, 'page_size': page_size, 'summary': summary}
