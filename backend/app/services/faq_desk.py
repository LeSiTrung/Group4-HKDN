"""What staff need while they write an entry: sources already in use, near duplicates, and how the chatbot would answer."""
import json
from collections import Counter

from .gaps import GAP_PREDICATE, PRECEDING_USER_SQL
from .knowledge import decode_row, previewing, published_rows
from .rag_service import normalize
from .retrieval import keyword_search

# Words found in most questions here. Sharing them does not make two questions alike.
_COMMON = frozenset(normalize(
    'a ad anh ai ban bao bi cac cach can cho chua co con cua da dang dau de den di dc do du duoc em gi giup hay hoi khi khong ko k la lam luc '
    'may minh mot muon nao nay nha nhe nhieu nhu nhung noi o phai ra roi sao se tai thi thu the toi tren tu uth va vao ve vien voi xin').split())


def used_sources(db, limit=60):
    """The sources staff cite, most used first, so nobody has to type an address again."""
    return [dict(row) for row in db.execute(
        'SELECT source_title AS title, source_url AS url, count(*) AS uses FROM knowledge '
        'GROUP BY source_title, source_url ORDER BY uses DESC, title LIMIT ?', (limit,))]


def _telling(text):
    words = normalize(text).split()
    return frozenset(word for word in words if word not in _COMMON) or frozenset(words)


def _alike(left, right):
    return len(left & right) / len(left | right) if left and right else 0


def near_entries(question, rows, *, skip=None, limit=3):
    """Entries that already answer this question, or come close to it."""
    rows = [row for row in rows if row['id'] != skip]
    typed, words = normalize(question), _telling(question)
    ranked = {row['id']: score for row, score in keyword_search(question, rows)}
    found = []
    for row in rows:
        wordings = (row['question'], *row['aliases'])
        exact = any(normalize(wording) == typed for wording in wordings)
        share = max(_alike(words, _telling(wording)) for wording in wordings)
        if exact or share >= 0.6 or (share >= 0.4 and ranked.get(row['id'], 0) >= 0.7):
            found.append((exact, share, row))
    found.sort(key=lambda item: (-item[0], -item[1], item[2]['id']))
    return [
        {'id': row['id'], 'title': row['title'], 'question': row['question'], 'answer': row['answer'][:240],
         'published': row['published'], 'same': exact}
        for exact, _, row in found[:limit]
    ]


def asked_alike(db, question, *, known=(), limit=5):
    """What readers typed about the same thing and the chatbot could not settle. No account or conversation is shown."""
    words, known = _telling(question), {normalize(text) for text in (question, *known)}
    counts, first = Counter(), {}
    for row in db.execute(
            f'SELECT {PRECEDING_USER_SQL} AS question FROM messages m JOIN conversations c ON c.id=m.conversation_id '
            f'LEFT JOIN gap_resolutions g ON g.message_id=m.id WHERE {GAP_PREDICATE} AND g.message_id IS NULL ORDER BY m.id DESC LIMIT 1000'):
        text = ' '.join((row['question'] or '').split())
        key = normalize(text)
        if key and len(text) <= 200 and key not in known and _alike(words, _telling(text)) >= 0.5:
            counts[key] += 1
            first.setdefault(key, text)
    return [{'question': first[key], 'count': count} for key, count in counts.most_common(limit)]


def _start(text):
    return normalize(text)[:60]


def try_answer(state, draft, ask, answer):
    """The chatbot's reply to `ask` as if `draft` were already published. Nothing is saved."""
    others = [row for row in published_rows(state.db) if row['id'] != draft['id']]
    with previewing(draft):
        reply = answer(ask)
    said = normalize(reply['answer'])
    cited = {(ref.get('title'), ref.get('url')) for ref in reply.get('sources') or ()}
    shares_source = any((row['source_title'], row['source_url']) == (draft['source_title'], draft['source_url']) for row in others)
    uses_draft = _start(draft['answer']) in said or (
        not shares_source and (draft['source_title'], draft['source_url']) in cited)
    instead = None if uses_draft else next((row for row in others if _start(row['answer']) in said), None)
    return {
        'answer': reply['answer'], 'status': reply['status'], 'uses_draft': uses_draft,
        'instead': {'id': instead['id'], 'question': instead['question']} if instead else None,
        'suggestions': list(reply.get('suggestions') or ())[:4],
    }


def draft_row(values, row_id=None):
    """A stored-looking row for an entry that is not saved yet."""
    encoded = {**values, **{key: json.dumps(values[key], ensure_ascii=False) for key in ('aliases', 'keywords')}}
    return decode_row({'id': row_id if row_id is not None else -1, 'updated_at': '', **encoded, 'published': True})
