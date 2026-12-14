"""Transactional revision and batch operations for the staff portal."""
import json
from difflib import SequenceMatcher

from fastapi import HTTPException

from .knowledge import decode_row
from .rag_service import normalize


def require_editable(db, user, row_id):
    row = db.execute('SELECT * FROM knowledge WHERE id=?', (row_id,)).fetchone()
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


def remember_batch(db, target, actor, before):
    changes = []
    for key, old in before.items():
        current = db.execute(f'SELECT * FROM {target} WHERE id=?', (key,)).fetchone()
        changes.append([old, dict(current)])
    if not changes:
        return
    batch = db.execute('INSERT INTO import_batches(target,actor,changes,count) VALUES(?,?,?,?)',
                       (target, actor, json.dumps(changes, ensure_ascii=False), len(changes))).lastrowid
    if target == 'knowledge':
        db.executemany('INSERT INTO imported_knowledge VALUES(?,?)', [(batch, key) for key in before])


def undo_batch(db, batch_id, user):
    batch = db.execute('SELECT * FROM import_batches WHERE id=?', (batch_id,)).fetchone()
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
        row = db.execute(f'SELECT * FROM {target} WHERE id=?', (key,)).fetchone()
        if not row or dict(row) != current:
            raise HTTPException(409, f'Mục #{key} đã thay đổi. Không hoàn tác lô này.')
        if target == 'knowledge':
            require_editable(db, user, key)
            if any(db.execute(f'SELECT 1 FROM {table} WHERE knowledge_id=?', (key,)).fetchone()
                   for table in ('gap_resolutions', 'knowledge_review', 'knowledge_versions')):
                raise HTTPException(409, f'Tri thức #{key} đã được sử dụng hoặc kiểm duyệt.')
        elif any(db.execute(f'SELECT 1 FROM {table} WHERE book_id=?', (key,)).fetchone()
                 for table in ('catalog_loans', 'demo_reservations', 'catalog_stock', 'book_marc', 'book_dspace_sync')):
            raise HTTPException(409, f'Sách #{key} có dữ liệu liên quan. Không hoàn tác lô này.')
        if old is None:
            db.execute(f'DELETE FROM {target} WHERE id=?', (key,))
        else:
            fields = [k for k in current if k != 'id']
            db.execute('UPDATE books SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?',
                       (*[old[k] for k in fields], key))
    db.execute('UPDATE import_batches SET undone=1 WHERE id=?', (batch_id,))
    return target


def similar_questions(rows, model):
    """Compare questions in small blocks to bound memory. Never merge automatically."""
    texts = [normalize(row['question']) for row in rows]
    matches = []
    if model is not None and texts:
        import numpy as np
        embeddings = np.asarray(list(model.embed([row['question'] for row in rows])))
        embeddings = embeddings / np.maximum(np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-9)
        for i in range(len(rows) - 1):
            scores = embeddings[i+1:] @ embeddings[i]
            for j in np.flatnonzero(scores >= 0.86):
                matches.append((float(scores[j]), i, i + 1 + int(j)))
    else:
        terms = [set(text.split()) for text in texts]
        for i, left in enumerate(terms):
            for j in range(i + 1, len(rows)):
                if len(left & terms[j]) / max(1, len(left | terms[j])) >= 0.55:
                    score = SequenceMatcher(None, texts[i], texts[j]).ratio()
                    if score >= 0.8:
                        matches.append((score, i, j))
    return [{'score': round(min(1, score) * 100), 'left': rows[i], 'right': rows[j]}
            for score, i, j in sorted(matches, reverse=True)[:50]]
