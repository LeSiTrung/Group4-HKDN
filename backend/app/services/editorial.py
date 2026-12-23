"""Transactional revision and batch operations for the staff portal."""
import hashlib
import heapq
import json
from collections import defaultdict
from difflib import SequenceMatcher

from fastapi import HTTPException

from .knowledge import KnowledgeInput, decode_row
from .rag_service import normalize, row_fingerprint


def book_preview(db, preview):
    """Bind an import preview to current book versions, including absent URLs."""
    urls = tuple({item['data']['source_url'] for item in preview['items'] if item['data']['source_url']})
    marks = ','.join('?' for _ in urls)
    versions = {
        row['source_url']: row_fingerprint(dict(row))
        for row in db.execute(f'SELECT * FROM books WHERE source_url IN ({marks})', urls)
    } if urls else {}
    items = []
    for item in preview['items']:
        url = item['data']['source_url']
        items.append({**item, 'duplicate': url in versions, 'revision': versions.get(url)})
    summary = {**preview['summary'], 'duplicates': sum(i['duplicate'] for i in items)}
    return {**preview, 'items': items, 'summary': summary}


def revision(row):
    fields = {key: row[key] for key in dict(row) if key not in ('review_state', 'review_note', 'submitter')}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def only_writer(db):
    """Keeps two imports from adding the same page twice: on PostgreSQL neither sees what the other has not committed."""
    if getattr(db, 'postgres', False):
        db.execute('LOCK TABLE knowledge IN SHARE ROW EXCLUSIVE MODE')


def require_editable(db, user, row_id):
    lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
    row = db.execute('SELECT * FROM knowledge WHERE id=?' + lock, (row_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Không tìm thấy nội dung.')
    if db.execute("SELECT 1 FROM knowledge_review WHERE knowledge_id=? AND state='pending'", (row_id,)).fetchone():
        raise HTTPException(409, 'Mục đang chờ duyệt. Hãy trả lại trước khi chỉnh sửa.')
    if row['published'] and user['role'] != 'admin':
        raise HTTPException(403, 'Chỉ quản trị viên được thay đổi nội dung đã xuất bản.')
    return row


def snapshot(db, actor, row):
    db.execute('INSERT INTO knowledge_versions(knowledge_id,actor,snapshot) VALUES(?,?,?)',
               (row['id'], actor, json.dumps(decode_row(row), ensure_ascii=False)))


_PROPOSAL = 'proposal:'


def store_proposal(db, user, row, body):
    """Keep suggested changes to a published entry. Readers go on seeing the published text until an administrator approves."""
    version = db.execute('INSERT INTO knowledge_versions(knowledge_id,actor,snapshot) VALUES(?,?,?) RETURNING id',
                         (row['id'], user['id'], json.dumps({**body.model_dump(mode='json'), 'proposal': True}, ensure_ascii=False))).fetchone()[0]
    db.execute("INSERT INTO knowledge_review(knowledge_id,state,submitter,note) VALUES(?,'pending',?,?) "
               "ON CONFLICT(knowledge_id) DO UPDATE SET state='pending',submitter=excluded.submitter,note=excluded.note",
               (row['id'], user['id'], f'{_PROPOSAL}{version}'))


def split_note(note):
    """The version a review is about, or None for a plain draft, and what the reviewer wrote."""
    if not (note or '').startswith(_PROPOSAL):
        return None, note or ''
    version, _, reason = note[len(_PROPOSAL):].partition('\n')
    return int(version), reason


def returned_note(note, reason):
    version, _ = split_note(note)
    return reason if version is None else f'{_PROPOSAL}{version}\n{reason}'


def with_proposals(db, entries):
    """Show the suggested text next to the published one."""
    held = {}
    for entry in entries:
        version, entry['review_note'] = split_note(entry.get('review_note'))
        entry['proposal'] = None
        if version is not None:
            held[version] = entry
    if held:
        marks = ','.join('?' for _ in held)
        for row in db.execute(f'SELECT id,snapshot FROM knowledge_versions WHERE id IN ({marks})', tuple(held)):
            held[row['id']]['proposal'] = json.loads(row['snapshot'])
    return entries


def proposed_entry(db, note):
    """The suggested text ready to publish, or None when the review is about a draft."""
    version, _ = split_note(note)
    if version is None:
        return None
    row = db.execute('SELECT snapshot FROM knowledge_versions WHERE id=?', (version,)).fetchone()
    if not row:
        raise HTTPException(409, 'Không còn nội dung đề xuất. Hãy trả lại để cán bộ gửi lại.')
    return KnowledgeInput.model_validate({**json.loads(row['snapshot']), 'published': True})


def remember_batch(db, target, actor, before):
    changes = []
    for key, old in before.items():
        current = db.execute(f'SELECT * FROM {target} WHERE id=?', (key,)).fetchone()
        changes.append([old, dict(current)])
    if not changes:
        return
    batch = db.execute('INSERT INTO import_batches(target,actor,changes,count) VALUES(?,?,?,?) RETURNING id',
                       (target, actor, json.dumps(changes, ensure_ascii=False), len(changes))).fetchone()[0]
    if target == 'knowledge':
        db.executemany('INSERT INTO imported_knowledge VALUES(?,?)', [(batch, key) for key in before])


def undo_batch(db, batch_id, user):
    lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
    batch = db.execute('SELECT * FROM import_batches WHERE id=?' + lock, (batch_id,)).fetchone()
    if not batch:
        raise HTTPException(404, 'Không tìm thấy lô nhập.')
    if user['role'] != 'admin' and batch['actor'] != user['id']:
        raise HTTPException(403, 'Chỉ được hoàn tác lô do bạn nhập.')
    target = batch['target']
    if batch['undone'] or target not in ('books', 'knowledge'):
        raise HTTPException(409, 'Lô nhập không còn khả dụng.')
    if db.execute('SELECT 1 FROM imported_knowledge WHERE batch_id=? AND knowledge_id IS NULL', (batch_id,)).fetchone():
        raise HTTPException(409, 'Một mục trong lô đã bị xóa.')
    for old, current in json.loads(batch['changes']):
        key = current['id']
        row = db.execute(f'SELECT * FROM {target} WHERE id=?' + lock, (key,)).fetchone()
        if not row or dict(row) != current:
            raise HTTPException(409, f'Mục #{key} đã thay đổi. Không hoàn tác lô này.')
        if target == 'knowledge':
            require_editable(db, user, key)
            if any(db.execute(f'SELECT 1 FROM {table} WHERE knowledge_id=?', (key,)).fetchone()
                   for table in ('gap_resolutions', 'knowledge_review', 'knowledge_versions')):
                raise HTTPException(409, f'Tri thức #{key} đã được sử dụng hoặc kiểm duyệt.')
        elif any(db.execute(f'SELECT 1 FROM {table} WHERE book_id=?', (key,)).fetchone()
                 for table in ('catalog_loans', 'demo_reservations', 'catalog_stock', 'book_marc', 'book_dspace_sync', 'study_shelf')):
            raise HTTPException(409, f'Sách #{key} có dữ liệu liên quan. Không hoàn tác lô này.')
        if old is None:
            db.execute(f'DELETE FROM {target} WHERE id=?', (key,))
        else:
            if getattr(db, 'postgres', False):
                # Batches created before migration stored a SQLite integer flag.
                old['published'] = bool(old['published'])
            fields = [k for k in current if k != 'id']
            db.execute(f'UPDATE {target} SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?',
                       (*[old[k] for k in fields], key))
    db.execute('UPDATE import_batches SET undone=TRUE WHERE id=?', (batch_id,))
    return target


def similar_questions(rows, model, *, embed_fn=None):
    """Compare questions in small blocks to bound memory. Never merge automatically."""
    texts = [normalize(row['question']) for row in rows]
    matches = []

    def offer(score, i, j):
        if len(matches) < 50:
            heapq.heappush(matches, (score, i, j))
        else:
            heapq.heappushpop(matches, (score, i, j))
    if (embed_fn is not None or model is not None) and texts:
        import numpy as np
        raw_embeddings = embed_fn([row['question'] for row in rows]) if embed_fn is not None else list(model.embed([row['question'] for row in rows]))
        if raw_embeddings is not None:
            embeddings = np.asarray(raw_embeddings)
            embeddings = embeddings / np.maximum(np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-9)
            for start in range(0, len(rows), 64):
                block = embeddings[start:start + 64] @ embeddings.T
                for i, scores in enumerate(block, start):
                    scores[:i+1] = -1
                    candidates = np.flatnonzero(scores >= 0.86)
                    if len(candidates) > 50:
                        candidates = candidates[np.argpartition(scores[candidates], -50)[-50:]]
                    for j in candidates:
                        offer(float(scores[j]), i, int(j))
            return [{'score': round(min(1, score) * 100), 'left': rows[i], 'right': rows[j]}
                    for score, i, j in sorted(matches, reverse=True)[:50]]
    terms = [set(text.split()) for text in texts]
    postings = defaultdict(list)
    for i, left in enumerate(terms):
        candidates = {j for term in left for j in postings[term]}
        for term in left:
            postings[term].append(i)
        for j in candidates:
            if len(left & terms[j]) / max(1, len(left | terms[j])) >= 0.55:
                score = SequenceMatcher(None, texts[i], texts[j]).ratio()
                if score >= 0.8:
                    offer(score, j, i)
    return [{'score': round(min(1, score) * 100), 'left': rows[i], 'right': rows[j]}
            for score, i, j in sorted(matches, reverse=True)[:50]]
