import json
from datetime import date, datetime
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
        cursor = db.execute(f"INSERT INTO knowledge({columns}) VALUES ({','.join('?' for _ in values)})", tuple(values.values()))
        row_id = cursor.lastrowid
    else:
        db.execute(f"UPDATE knowledge SET {','.join(k+'=?' for k in values)},updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*values.values(), row_id))
    row = db.execute('SELECT * FROM knowledge WHERE id=?', (row_id,)).fetchone()
    if row is None:
        raise LookupError(f'Knowledge {row_id} not found')
    return decode_row(row)


_PUBLISHED_NOW = 'FROM knowledge WHERE published=1 AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)'


def has_published_knowledge(db_factory):
    now = today().isoformat()
    with db_factory() as db:
        return db.execute(f'SELECT 1 {_PUBLISHED_NOW} LIMIT 1', (now,now)).fetchone() is not None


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


def published_rows(db_factory, *, ids=None):
    with db_factory() as db:
        rows = current_records(db, ids=ids)
    return [decode_row(x) for x in rows]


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
