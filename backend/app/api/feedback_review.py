import json
import os
import re
from collections import Counter, defaultdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from ..services import editorial, retrieval
from ..services.knowledge import current_records, decode_row, today
from ..services.rag_service import normalize
from .auth import StaffUser, require_staff, staff_database

router = APIRouter(prefix='/admin', tags=['administration'], dependencies=[Depends(require_staff)])

_GAP_PREDICATE = (
    "m.role='assistant' AND "
    "(m.status IN ('not_found','needs_confirmation','clarify') OR m.mode='fallback') "
    "AND m.content NOT LIKE 'Mình đã nhận đầy đủ tin nhắn%' "
    # A copy count or a loan to confirm is work for the desk. Writing an FAQ entry would not answer it.
    "AND NOT (m.status='needs_confirmation' AND m.mode IN ('catalog','circulation'))"
)
_PRECEDING_USER_SQL = (
    "coalesce((SELECT CASE WHEN previous.role='user' THEN substr(previous.content, 1, 2000) ELSE '' END "
    "FROM messages previous WHERE previous.conversation_id=m.conversation_id AND previous.id<m.id "
    "ORDER BY previous.id DESC LIMIT 1),'')"
)
_SPACE_RE = re.compile(r'\s+')


class GapResolutionInput(BaseModel):
    resolution: Literal['resolved', 'dismissed'] = 'resolved'
    knowledge_id: Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)] | None = None
    note: str = Field(default='', max_length=500)
    revision: str | None = Field(default=None, min_length=64, max_length=64)


def _reviewable(row):
    now = today().isoformat()
    return (row['published'] and row['status'] in ('verified', 'reviewed_public')
            and (not row['valid_from'] or row['valid_from'] <= now)
            and (not row['valid_until'] or row['valid_until'] >= now)
            and (row['category'] not in ('fees', 'policy', 'hours') or row['status'] == 'verified'))


@router.post('/review/{message_id}/matches')
def review_matches(message_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: StaffUser):
    """Compare a saved turn to current FAQ sources without running chat or writing history."""
    with staff_database(request, user) as db:
        turn = db.execute(
            f"""SELECT {_PRECEDING_USER_SQL} AS question FROM messages m
                JOIN conversations c ON c.id=m.conversation_id
                WHERE m.id=? AND m.role='assistant' AND (({_GAP_PREDICATE}) OR EXISTS (
                    SELECT 1 FROM feedback f WHERE f.message_id=m.id AND f.user_id=c.user_id))""",
            (message_id,),
        ).fetchone()
        if not turn or not turn['question'].strip():
            raise HTTPException(404, 'Không tìm thấy câu hỏi cần đối chiếu.')
        if len(turn['question']) > 1000:
            raise HTTPException(422, 'Câu hỏi dài hơn 1.000 ký tự. Hãy tra cứu từng ý trong kho tri thức.')
        records = current_records(db)
    originals = {r['id']: r for r in records if _reviewable(r)}
    index_rows = [decode_row(row) for row in records]
    rows = [row for row in index_rows if row['id'] in originals]
    vectors = None
    if rows and os.getenv('ENABLE_VECTORS', 'true').lower() == 'true' and not request.app.state.settings.testing:
        vectors = request.app.state.vectors
    result = retrieval.retrieve_knowledge(turn['question'], rows, vectors, index_rows=index_rows)
    return {'degraded': result['degraded'], 'method': result['method'], 'matches': [
        {**{k: row[k] for k in ('id', 'question', 'answer', 'source_url', 'source_title', 'checked_at')},
         'revision': editorial.revision(originals[row['id']])}
        for row, score in result['ranked'][:3] if score > 0
    ]}


_TOPICS = [
    ('Phí và quá hạn', r'phi|tien phat|qua han|tre han'),
    ('Gia hạn', r'gia han'),
    ('Giờ mở cửa', r'gio mo|mo cua|dong cua|may gio|lich phuc vu'),
    ('Tài khoản và đăng nhập', r'mat khau|dang nhap|tai khoan'),
    ('Mượn và trả sách', r'muon|tra sach|dat truoc'),
    ('Tài liệu số', r'ebook|dien tu|tai lieu so|dspace|co so du lieu'),
    ('Tra cứu tài liệu', r'sach|tai lieu|tac gia|opac|nhan de|isbn'),
]


def _review_insights(db):
    """One count per turn, even if a gap also received a negative rating."""
    rows = db.execute(f"""
        SELECT {_PRECEDING_USER_SQL} AS question, m.status, m.mode,
               m.sources, f.rating, g.message_id IS NULL AND ({_GAP_PREDICATE}) AS pending
        FROM messages m JOIN conversations c ON c.id=m.conversation_id
        LEFT JOIN feedback f ON f.message_id=m.id AND f.user_id=c.user_id
        LEFT JOIN gap_resolutions g ON g.message_id=m.id
        WHERE m.role='assistant' AND (f.rating=-1 OR (g.message_id IS NULL AND ({_GAP_PREDICATE})))
        ORDER BY m.id DESC LIMIT 500
    """)
    topics = defaultdict(Counter)
    for row in rows:
        question = normalize(row['question'])
        topic = next((name for name, pattern in _TOPICS if re.search(rf'\b(?:{pattern})\b', question)), 'Khác')
        counts = topics[topic]
        counts['total'] += 1
        counts['negative'] += row['rating'] == -1
        counts['pending'] += row['pending']
        counts['no_source'] += not json.loads(row['sources'])
        counts['clarify'] += row['status'] == 'clarify'
        counts['unconfirmed'] += row['status'] == 'needs_confirmation'
        counts['fallback'] += row['mode'] == 'fallback'
    return sorted(({'topic': topic, **counts} for topic, counts in topics.items()),
                  key=lambda x: (-x['total'], -x['negative'], x['topic']))


@router.get('/feedback')
def review_feedback(
    request: Request,
    user: StaffUser,
    rating: Literal['-1', '1'] | None = None,
    insights: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    # Drive from the compact feedback table and look up messages/conversations by INTEGER PRIMARY KEY.
    joined = (
        "FROM feedback f "
        "JOIN messages m ON m.id=f.message_id "
        "JOIN conversations c ON c.id=m.conversation_id "
        "WHERE m.role='assistant' AND c.user_id=f.user_id"
    )
    filtered = joined + (' AND f.rating=?' if rating else '')
    params = (int(rating),) if rating else ()
    with staff_database(request, user) as db:
        extra = {'insights': _review_insights(db)} if insights else {}
        summary = dict(
            db.execute(
                'SELECT count(CASE WHEN f.rating=1 THEN 1 END) AS positive, '
                'count(CASE WHEN f.rating=-1 THEN 1 END) AS negative ' + joined
            ).fetchone()
        )
        # Both backends restrict ratings to -1 or 1. Reuse the summary for this same snapshot.
        if rating is None:
            total = summary['positive'] + summary['negative']
        else:
            total = summary['positive' if rating == '1' else 'negative']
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
    return {'items': items, 'total': total, 'page': page, 'page_size': page_size, 'summary': summary, **extra}


@router.get('/gaps')
def review_knowledge_gaps(
    request: Request,
    user: StaffUser,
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
    condition = ' AND '.join(clauses)
    filtered = base + (' AND ' + condition if condition else '')
    # Use the same bound predicates for the paginated count and the item query.
    page_count = f'count(*) FILTER (WHERE {condition})' if condition else 'count(*)'

    with staff_database(request, user) as db:
        summary_row = db.execute(
            'SELECT count(*) AS total, '
            'count(*) FILTER (WHERE g.message_id IS NULL) AS open, '
            "count(*) FILTER (WHERE g.resolution='resolved') AS resolved, "
            "count(*) FILTER (WHERE g.resolution='dismissed') AS dismissed, "
            "count(*) FILTER (WHERE g.message_id IS NULL AND m.status='not_found') AS not_found, "
            "count(*) FILTER (WHERE g.message_id IS NULL AND m.status='needs_confirmation') AS needs_confirmation, "
            "count(*) FILTER (WHERE g.message_id IS NULL AND m.status='clarify') AS clarify, "
            "count(*) FILTER (WHERE g.message_id IS NULL AND m.mode='fallback') AS fallback, "
            + page_count + ' AS filtered_total ' + base,
            tuple(params),
        ).fetchone()
        summary = {
            key: int(summary_row[key])
            for key in ('total', 'open', 'resolved', 'dismissed', 'not_found', 'needs_confirmation', 'clarify', 'fallback')
        }
        total = int(summary_row['filtered_total'])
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
    user: StaffUser,
):
    """Mark an unanswered/fallback turn as resolved (optionally linked to a FAQ ID) or dismissed."""
    with staff_database(request, user, write=True) as db:
        target = db.execute(
            f'SELECT m.id FROM messages m INNER JOIN conversations c ON c.id=m.conversation_id WHERE m.id=? AND {_GAP_PREDICATE}',
            (message_id,),
        ).fetchone()
        if not target:
            raise HTTPException(404, 'Không tìm thấy khoảng trống tri thức cần xử lý.')
        knowledge_id = body.knowledge_id
        if body.revision and knowledge_id is None:
            raise HTTPException(422, 'Thiếu mã tri thức cần đối chiếu.')
        if knowledge_id is not None:
            if body.resolution == 'dismissed':
                raise HTTPException(422, 'Không thể liên kết FAQ khi bỏ qua câu hỏi.')
            row = db.execute('SELECT * FROM knowledge WHERE id=?', (knowledge_id,)).fetchone()
            if not row:
                raise HTTPException(404, 'Không tìm thấy mục tri thức liên kết.')
            if not _reviewable(row) or (body.revision and editorial.revision(row) != body.revision):
                raise HTTPException(409, 'Tri thức đã thay đổi hoặc chưa đủ điều kiện. Hãy đối chiếu lại trước khi xử lý.')
        note = body.note.strip()
        inserted = db.execute(
            """INSERT INTO gap_resolutions(message_id,resolution,knowledge_id,note,resolved_by)
               VALUES (?,?,?,?,?)
               ON CONFLICT(message_id) DO NOTHING""",
            (message_id, body.resolution, knowledge_id, note, user['id']),
        )
        if not inserted.rowcount:
            raise HTTPException(409, 'Câu hỏi đã được xử lý. Hãy tải lại danh sách.')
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
    user: StaffUser,
):
    """Reopen a previously resolved or dismissed knowledge gap."""
    with staff_database(request, user, write=True) as db:
        removed = db.execute('DELETE FROM gap_resolutions WHERE message_id=?', (message_id,)).rowcount
        if not removed:
            raise HTTPException(404, 'Khoảng trống tri thức này chưa được đánh dấu xử lý.')
        db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (user['id'], 'gap.reopen', str(message_id)))
    return {'ok': True, 'message_id': message_id}
