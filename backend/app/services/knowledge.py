import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator


def today():
    return datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date()


class KnowledgeInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=500)
    aliases: list[str] = Field(default_factory=list, max_length=30)
    keywords: list[str] = Field(default_factory=list, max_length=40)
    answer: str = Field(min_length=1, max_length=12000)
    category: str = Field(min_length=1, max_length=50)
    source_url: str = Field(max_length=1000)
    source_title: str = Field(min_length=1, max_length=200)
    checked_at: date
    status: Literal['reviewed_public', 'needs_confirmation', 'verified']
    published: bool = False
    valid_from: date | None = None
    valid_until: date | None = None
    verified_by: str | None = Field(default=None, max_length=100)

    @field_validator('source_url')
    @classmethod
    def safe_url(cls, v):
        if not isinstance(v, str) or any(ord(c) < 33 or ord(c) == 127 or c in '\\<>' for c in v):
            raise ValueError('Nguồn phải là URL HTTPS không chứa khoảng trắng hoặc ký tự điều khiển.')
        p = urlparse(v)
        if p.scheme != 'https' or not p.hostname or p.username or p.password or p.port not in (None,443):
            raise ValueError('Nguồn phải là URL HTTPS không chứa thông tin đăng nhập.')
        return v

    @field_validator('title', 'question', 'answer', 'source_title', 'category')
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError('Nội dung không được để trống.')
        return v.strip()

    @field_validator('aliases', 'keywords')
    @classmethod
    def bounded_strings(cls, v):
        if any(not x.strip() or len(x)>500 for x in v):
            raise ValueError('Từ khóa/cách hỏi phải có nội dung và không quá 500 ký tự.')
        return v

    @model_validator(mode='after')
    def coherent(self):
        if self.checked_at > today():
            raise ValueError('Ngày kiểm tra không được ở tương lai.')
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError('Khoảng hiệu lực không hợp lệ.')
        if self.status == 'verified' and not (self.verified_by or '').strip():
            raise ValueError('Cần ghi người xác nhận nghiệp vụ.')
        if self.status == 'verified' and self.category in ('hours','fees','policy') and not (self.valid_from and self.valid_until):
            raise ValueError('Quy định hiện hành cần khoảng ngày hiệu lực.')
        if self.published:
            from .content_guard import ai_instruction, refusal
            passage = ai_instruction(self.model_dump())
            if passage:
                raise ValueError(refusal(passage, self.title))
        return self


def decode_row(row):
    row = dict(row)
    for k in ('aliases', 'keywords'):
        row[k] = json.loads(row[k])
    row['published'] = bool(row['published'])
    return row


def insert_knowledge(db, body, row_id=None):
    values = body.model_dump(mode='json')
    for k in ('aliases','keywords'):
        values[k] = json.dumps(values[k], ensure_ascii=False)
    if row_id is None:
        columns = ','.join(values)
        cursor = db.execute(f"INSERT INTO knowledge({columns}) VALUES ({','.join('?' for _ in values)}) RETURNING id", tuple(values.values()))
        row_id = cursor.fetchone()[0]
    else:
        db.execute(f"UPDATE knowledge SET {','.join(k+'=?' for k in values)},updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*values.values(), row_id))
    row = db.execute('SELECT * FROM knowledge WHERE id=?', (row_id,)).fetchone()
    if row is None:
        raise LookupError(f'Knowledge {row_id} not found')
    return decode_row(row)


_PUBLISHED_NOW = 'FROM knowledge WHERE published=TRUE AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)'


def _clone_knowledge_row(row):
    copied = dict(row)
    copied['aliases'] = list(copied['aliases'])
    copied['keywords'] = list(copied['keywords'])
    return copied


def has_published_knowledge(db_factory):
    now = today().isoformat()
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'query_one'):
        return store.query_one(f'SELECT 1 {_PUBLISHED_NOW} LIMIT 1', (now, now)) is not None
    with db_factory() as db:
        return db.execute(f'SELECT 1 {_PUBLISHED_NOW} LIMIT 1', (now, now)).fetchone() is not None


def current_records(db, *, ids=None):
    now = today().isoformat()
    query = f'SELECT * {_PUBLISHED_NOW}'
    params = [now, now]
    if ids is not None:
        selected = tuple(dict.fromkeys(ids))
        if not selected:
            return []
        query += ' AND id IN (' + ','.join('?' for _ in selected) + ')'
        params.extend(selected)
    return db.execute(query + ' ORDER BY id', tuple(params)).fetchall()


@lru_cache(maxsize=8)
def _published_rows_cached(db_factory, day_iso, revision):
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'query_all'):
        rows = store.query_all(f'SELECT * {_PUBLISHED_NOW} ORDER BY id', (day_iso, day_iso))
    else:
        with db_factory() as db:
            rows = current_records(db)
    return tuple(decode_row(x) for x in rows)


_DRAFT = ContextVar('knowledge_draft', default=None)


@contextmanager
def previewing(row):
    """Let this thread answer as if `row` were published. Stored entries and the vector index stay as they are."""
    token = _DRAFT.set(row)
    try:
        yield
    finally:
        _DRAFT.reset(token)


def is_preview():
    return _DRAFT.get() is not None


def published_rows(db_factory, *, ids=None):
    rows, draft = _stored_rows(db_factory, ids=ids), _DRAFT.get()
    if draft is None or (ids is not None and draft['id'] not in ids):
        return rows
    return [*(row for row in rows if row['id'] != draft['id']), _clone_knowledge_row(draft)]


def _stored_rows(db_factory, *, ids=None):
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'query_one'):
        day_iso = today().isoformat()
        if ids is None:
            rev_row = store.query_one('SELECT value FROM knowledge_revision WHERE id=1')
            revision = rev_row[0] if rev_row is not None else 0
            try:
                cached = _published_rows_cached(db_factory, day_iso, revision)
                return [_clone_knowledge_row(row) for row in cached]
            except TypeError:
                pass
        else:
            selected = tuple(dict.fromkeys(ids))
            if not selected:
                return []
            placeholders = ','.join('?' for _ in selected)
            rows = store.query_all(
                f'SELECT * {_PUBLISHED_NOW} AND id IN ({placeholders}) ORDER BY id',
                (day_iso, day_iso, *selected),
            )
            return [decode_row(x) for x in rows]
    with db_factory() as db:
        rows = current_records(db, ids=ids)
    return [decode_row(x) for x in rows]


def search_knowledge_postgres(db, query, *, limit=50):
    """Ranked PostgreSQL FTS + pg_trgm candidate search over active published knowledge."""
    from .rag_service import normalize

    cleaned = normalize(query)
    lexemes = sorted(set(re.findall(r'[a-z0-9]+', cleaned)))
    if not lexemes:
        return []
    now = today().isoformat()
    tsq = ' | '.join(lexemes)
    typo_terms = sorted(w for w in lexemes if len(w) >= 4)[:6]
    if typo_terms:
        db.execute("SET LOCAL pg_trgm.word_similarity_threshold = 0.35")
    predicates = ['ks.search_vector @@ q']
    params = [tsq]
    for word in typo_terms:
        predicates.append('catalog_similar(ks.search_text, ?)')
        params.append(word)
    sim_expr = (
        'GREATEST(' + ', '.join('catalog_word_similarity(ks.search_text, ?)' for _ in typo_terms) + ')'
        if typo_terms
        else '0.0'
    )
    params.extend(typo_terms)
    params.extend((now, now, int(limit)))
    rows = db.execute(
        f"""
        WITH query AS (SELECT to_tsquery('simple', ?) AS q)
        SELECT k.*,
               (ts_rank('{{0.1, 0.35, 0.5, 1.0}}', ks.search_vector, q) + {sim_expr} * 0.25) AS pg_rank
        FROM knowledge_search ks
        JOIN knowledge k ON k.id = ks.knowledge_id, query
        WHERE ks.published
          AND ({' OR '.join(predicates)})
          AND (k.valid_from IS NULL OR k.valid_from <= ?)
          AND (k.valid_until IS NULL OR k.valid_until >= ?)
        ORDER BY pg_rank DESC, k.id
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    results = []
    for row in rows:
        data = dict(row)
        rank = float(data.pop('pg_rank'))
        results.append((decode_row(data), rank))
    return results


def seed(db_factory, seed_path):
    with db_factory() as db:
        # Deleting/withdrawing all content must not resurrect it on restart.
        db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        if db.execute("SELECT 1 FROM meta WHERE key='seeded'").fetchone():
            return
        for item in json.loads(seed_path.read_text(encoding='utf-8')):
            body = KnowledgeInput(title=item['question'], source_title='Thư viện UTH', checked_at='2026-10-28', published=True, **item)
            insert_knowledge(db, body)
        db.execute("INSERT INTO meta VALUES ('seeded','1')")
