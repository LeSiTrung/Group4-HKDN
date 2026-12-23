"""Chatbot turns that still need an answer from the library, and which entries settle them."""
from .knowledge import decode_row, today
from .rag_service import normalize

GAP_PREDICATE = (
    "m.role='assistant' AND "
    "(m.status IN ('not_found','needs_confirmation','clarify') OR m.mode='fallback') "
    "AND m.content NOT LIKE 'Mình đã nhận đầy đủ tin nhắn%' "
    # A copy count or a loan to confirm is work for the desk. Writing an FAQ entry would not answer it.
    "AND NOT (m.status='needs_confirmation' AND m.mode IN ('catalog','circulation'))"
)
PRECEDING_USER_SQL = (
    "coalesce((SELECT CASE WHEN previous.role='user' THEN substr(previous.content, 1, 2000) ELSE '' END "
    "FROM messages previous WHERE previous.conversation_id=m.conversation_id AND previous.id<m.id "
    "ORDER BY previous.id DESC LIMIT 1),'')"
)


def settles(row):
    """Whether an entry answers readers for good: published, checked and in force."""
    now = today().isoformat()
    return bool(row['published'] and row['status'] in ('verified', 'reviewed_public')
                and (not row['valid_from'] or row['valid_from'] <= now)
                and (not row['valid_until'] or row['valid_until'] >= now)
                and (row['category'] not in ('fees', 'policy', 'hours') or row['status'] == 'verified'))


def close_answered(db, actor, rows):
    """Close the open questions these entries now answer word for word. Returns how many were closed.

    Only the very question or one of its listed wordings counts. Anything looser stays for staff to compare.
    """
    answered = {}
    for row in rows:
        if settles(row):
            entry = decode_row(row) if isinstance(row['aliases'], str) else row
            for wording in (entry['question'], *entry['aliases']):
                answered.setdefault(normalize(wording), entry['id'])
    answered.pop('', None)
    if not answered:
        return 0
    waiting = db.execute(
        f'SELECT m.id, {PRECEDING_USER_SQL} AS question FROM messages m JOIN conversations c ON c.id=m.conversation_id '
        f'LEFT JOIN gap_resolutions g ON g.message_id=m.id WHERE {GAP_PREDICATE} AND g.message_id IS NULL ORDER BY m.id DESC LIMIT 5000'
    ).fetchall()
    closed = 0
    for turn in waiting:
        entry_id = answered.get(normalize(turn['question'] or ''))
        if entry_id is None:
            continue
        closed += db.execute(
            "INSERT INTO gap_resolutions(message_id,resolution,knowledge_id,note,resolved_by) VALUES (?,'resolved',?,?,?) ON CONFLICT(message_id) DO NOTHING",
            (turn['id'], entry_id, 'Tự đóng khi xuất bản mục trả lời đúng câu hỏi này.', actor),
        ).rowcount
    if closed:
        db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (actor, 'gap.auto_resolved', f'{closed} câu hỏi'))
    return closed
