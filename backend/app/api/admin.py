import json
import logging
import os
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from ..services import llm_service, retrieval
from ..services.integrations import IntegrationError, crawl_pages, validate_crawl_url
from ..services.knowledge import (
    KnowledgeInput,
    decode_row,
    insert_knowledge,
    published_rows,
    today,
)
from ..services.llm_service import provider_name
from .auth import AdminUser, admin_database, require_admin
from .speech import speech_configured

router = APIRouter(prefix='/admin', tags=['administration'], dependencies=[Depends(require_admin)])
logger = logging.getLogger('app.api.admin')


def audit(db, actor, action, target):
    db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (actor, action, str(target)))


@router.get('/knowledge')
def list_knowledge(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return [decode_row(x) for x in db.execute('SELECT * FROM knowledge ORDER BY id DESC')]


@router.post('/knowledge', status_code=201)
def add_knowledge(body: KnowledgeInput, request: Request, user: AdminUser):
    with admin_database(request, user, write=True) as db:
        row = insert_knowledge(db, body)
        audit(db, user['id'], 'knowledge.create', row['id'])
    request.app.state.vectors.invalidate()
    return row


@router.put('/knowledge/{row_id}')
def update_knowledge(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], body: KnowledgeInput, request: Request, user: AdminUser):
    with admin_database(request, user, write=True) as db:
        if not db.execute('SELECT id FROM knowledge WHERE id=?', (row_id,)).fetchone():
            raise HTTPException(404, 'Không tìm thấy nội dung.')
        row = insert_knowledge(db, body, row_id)
        audit(db, user['id'], 'knowledge.update', row_id)
    request.app.state.vectors.invalidate()
    return row


@router.delete('/knowledge/{row_id}')
def remove_knowledge(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: AdminUser):
    with admin_database(request, user, write=True) as db:
        if not db.execute('DELETE FROM knowledge WHERE id=?', (row_id,)).rowcount:
            raise HTTPException(404, 'Không tìm thấy nội dung.')
        audit(db, user['id'], 'knowledge.delete', row_id)
    request.app.state.vectors.invalidate()
    return {'ok': True}


@router.post('/reindex')
def reindex(request: Request, user: AdminUser):
    with admin_database(request, user):
        pass
    try:
        count = request.app.state.vectors.rebuild(published_rows(request.app.state.db))
        return {'status': 'ready', 'count': count, **request.app.state.vectors.status()}
    except Exception as exc:  # noqa: BLE001
        logger.warning('admin_reindex_failed', extra={'error_type': type(exc).__name__})
        raise HTTPException(503, 'Chưa xây được chỉ mục embedding. Xem trạng thái quản trị và kiểm tra mô hình/kết nối.')


@router.post('/ai/check')
def check_ai(request: Request, user: AdminUser):
    with admin_database(request, user):
        pass
    return llm_service.check_model()


class RetrievalInput(BaseModel):
    query: str = Field(min_length=1, max_length=1000)

    @field_validator('query')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Câu hỏi không được để trống.')
        return value.strip()


@router.post('/retrieval')
def preview_retrieval(body: RetrievalInput, request: Request, user: AdminUser):
    with admin_database(request, user):
        pass
    index_rows = published_rows(request.app.state.db)
    rows = [row for row in index_rows if row['status'] in ('reviewed_public', 'verified')]
    vectors = request.app.state.vectors if os.getenv('ENABLE_VECTORS', 'true').lower() == 'true' and not request.app.state.settings.testing else None
    result = retrieval.retrieve_knowledge(body.query, rows, vectors, index_rows=index_rows)
    excerpts = {row['id']: [] for row, _ in result['ranked']}
    for item in result['evidence']:
        if item['source_id'] in excerpts:
            excerpts[item['source_id']].append(item['text'])
    return {
        'method': result['method'],
        'degraded': result['degraded'],
        'sources': [
            {
                'id': row['id'],
                'question': row['question'],
                'source_url': row['source_url'],
                'checked_at': row['checked_at'],
                'score': score,
                'excerpts': excerpts[row['id']],
            }
            for row, score in result['ranked']
            if excerpts[row['id']]
        ],
    }


def crawl_job(state, job_id, url, max_pages):
    with state.db() as db:
        db.execute("UPDATE jobs SET status='running' WHERE id=?", (job_id,))
    try:
        pages = crawl_pages(url, max_pages)
        imported = 0
        with state.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for page in pages:
                if db.execute('SELECT id FROM knowledge WHERE source_url=?', (page['url'],)).fetchone():
                    continue
                body = KnowledgeInput(
                    title=page['title'][:200],
                    question=page['title'][:500],
                    answer=page['text'][:12000],
                    category='imported',
                    source_url=page['url'],
                    source_title=page['title'][:200],
                    checked_at=today(),
                    status='needs_confirmation',
                    published=False,
                )
                insert_knowledge(db, body)
                imported += 1
            db.execute("UPDATE jobs SET status='done',imported=? WHERE id=?", (imported, job_id))
    except Exception as exc:  # noqa: BLE001
        logger.warning('crawl_job_failed', extra={'error_type': type(exc).__name__})
        error = str(exc.detail) if isinstance(exc, IntegrationError) else 'Không nhập được dữ liệu nguồn. Kiểm tra quyền truy cập, cấu trúc trang và dữ liệu.'
        with state.db() as db:
            db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?", (error, job_id))


class CrawlInput(BaseModel):
    url: str = Field(min_length=10, max_length=1000)
    max_pages: Annotated[int, Field(strict=True, ge=1, le=10)] = 3


@router.post('/crawl', status_code=202)
def start_crawl(body: CrawlInput, request: Request, tasks: BackgroundTasks, user: AdminUser):
    validated_url = validate_crawl_url(body.url)
    with admin_database(request, user, write=True) as db:
        active = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
        if active >= 2:
            raise HTTPException(409, 'Đang có tác vụ thu thập. Vui lòng đợi hoàn tất.')
        job_id = db.execute('INSERT INTO jobs(url) VALUES (?)', (validated_url,)).lastrowid
        audit(db, user['id'], 'crawl.start', job_id)
    tasks.add_task(crawl_job, request.app.state, job_id, validated_url, body.max_pages)
    return {'job_id': job_id}


@router.get('/jobs')
def jobs(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return [dict(x) for x in db.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT 100')]


@router.get('/status')
def status(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        audit_rows = [dict(x) for x in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 30')]
        fts5_available = any('FTS5' in row[0].upper() for row in db.execute('PRAGMA compile_options'))
        books_fts_rows = 0
        if fts5_available:
            try:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books_fts'").fetchone():
                    books_fts_rows = int(db.execute('SELECT count(*) FROM books_fts').fetchone()[0])
            except sqlite3.Error:
                books_fts_rows = 0
        try:
            schema_version = int(db.execute('PRAGMA user_version').fetchone()[0])
        except (sqlite3.Error, TypeError, ValueError):
            schema_version = 0

        # Project monitoring aggregates (counts only; no reader PII or private chat content)
        book_stats = db.execute(
            "SELECT count(*), coalesce(sum(published=1),0), coalesce(sum(kind='books'),0), "
            "coalesce(sum(kind='digital'),0), max(CASE WHEN published=1 THEN checked_at END) FROM books"
        ).fetchone()
        books_total, books_published, books_print, books_digital, books_latest_checked = (
            int(book_stats[0]), int(book_stats[1]), int(book_stats[2]), int(book_stats[3]), book_stats[4],
        )
        books_marc = int(db.execute(
            'SELECT count(*) FROM book_marc m JOIN books b ON m.book_id=b.id AND m.source_url=b.source_url'
        ).fetchone()[0])

        knowledge_stats = db.execute(
            'SELECT count(*), coalesce(sum(published=1),0), coalesce(sum(published=0),0) FROM knowledge'
        ).fetchone()
        knowledge_total, knowledge_published, pending = (
            int(knowledge_stats[0]), int(knowledge_stats[1]), int(knowledge_stats[2]),
        )
        knowledge_statuses = {
            row[0]: int(row[1])
            for row in db.execute(
                "SELECT coalesce(nullif(status,''),'unknown') AS status_key, count(*) FROM knowledge GROUP BY status_key"
            )
        }

        conversations_total = int(db.execute('SELECT count(*) FROM conversations').fetchone()[0])
        msg_stats = db.execute(
            "SELECT count(*), coalesce(sum(role='assistant'),0), "
            "coalesce(sum(role='assistant' AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 day')),0), "
            "coalesce(sum(role='assistant' AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-7 days')),0), "
            "coalesce(sum(role='assistant' AND coalesce(nullif(status,''),'answered')='answered' AND coalesce(nullif(mode,''),'faq')!='fallback'),0), "
            "coalesce(sum(role='assistant' AND (status IN ('not_found','needs_confirmation','clarify') OR mode='fallback')),0), "
            "coalesce(sum(role='assistant' AND mode='fallback'),0) "
            'FROM messages'
        ).fetchone()
        (
            messages_total,
            assistant_messages,
            messages_24h,
            messages_7d,
            resolved_messages,
            unresolved_messages,
            fallback_messages,
        ) = (int(msg_stats[i]) for i in range(7))
        resolution_rate_pct = round((resolved_messages / assistant_messages) * 100.0, 1) if assistant_messages else None
        fallback_rate_pct = round((fallback_messages / assistant_messages) * 100.0, 1) if assistant_messages else None
        today_utc = datetime.now(UTC).date()
        trend_days = [(today_utc - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
        trend_by_day = {
            row[0]: {'total': int(row[1]), 'resolved': int(row[2]), 'unresolved': int(row[3])}
            for row in db.execute(
                "SELECT substr(created_at, 1, 10) AS day, "
                'count(*) AS total, '
                "coalesce(sum(coalesce(nullif(status,''),'answered')='answered' AND coalesce(nullif(mode,''),'faq')!='fallback'),0) AS resolved, "
                "coalesce(sum(status IN ('not_found','needs_confirmation','clarify') OR mode='fallback'),0) AS unresolved "
                "FROM messages WHERE role='assistant' AND substr(created_at, 1, 10) >= ? "
                'GROUP BY day ORDER BY day ASC',
                (trend_days[0],),
            )
        }
        daily_trend = [
            {
                'date': day,
                'total': trend_by_day.get(day, {}).get('total', 0),
                'resolved': trend_by_day.get(day, {}).get('resolved', 0),
                'unresolved': trend_by_day.get(day, {}).get('unresolved', 0),
            }
            for day in trend_days
        ]
        by_mode = {
            row[0]: int(row[1])
            for row in db.execute(
                "SELECT coalesce(nullif(mode,''),'faq') AS mode_key, count(*) "
                "FROM messages WHERE role='assistant' GROUP BY mode_key ORDER BY count(*) DESC"
            )
        }
        by_status = {
            row[0]: int(row[1])
            for row in db.execute(
                "SELECT coalesce(nullif(status,''),'answered') AS status_key, count(*) "
                "FROM messages WHERE role='assistant' GROUP BY status_key ORDER BY count(*) DESC"
            )
        }
        open_gaps = int(db.execute(
            "SELECT count(*) FROM messages m "
            'INNER JOIN conversations c ON c.id=m.conversation_id '
            'LEFT JOIN gap_resolutions g ON g.message_id=m.id '
            "WHERE m.role='assistant' AND (m.status IN ('not_found','needs_confirmation','clarify') OR m.mode='fallback') "
            'AND g.message_id IS NULL'
        ).fetchone()[0])
        fb_stats = db.execute(
            'SELECT count(*), coalesce(sum(rating=1),0), coalesce(sum(rating=-1),0) FROM feedback'
        ).fetchone()
        feedback_total, feedback_positive, feedback_negative = (
            int(fb_stats[0]), int(fb_stats[1]), int(fb_stats[2]),
        )

        user_stats = db.execute(
            "SELECT count(*), coalesce(sum(active=1),0), coalesce(sum(role='admin'),0) FROM users"
        ).fetchone()
        users_total, users_active, admins_count = (
            int(user_stats[0]), int(user_stats[1]), int(user_stats[2]),
        )
        active_sessions = int(db.execute(
            "SELECT count(*) FROM sessions WHERE expires_at > CAST(strftime('%s','now') AS INTEGER)"
        ).fetchone()[0])
        job_stats = db.execute(
            "SELECT count(*), coalesce(sum(status IN ('queued','running')),0), coalesce(sum(status='failed'),0) FROM jobs"
        ).fetchone()
        jobs_total, jobs_running, jobs_failed = int(job_stats[0]), int(job_stats[1]), int(job_stats[2])
        schedules_count = int(db.execute('SELECT count(*) FROM schedules').fetchone()[0])
        renewal_stats = db.execute(
            "SELECT count(*), coalesce(sum(state IN ('pending','uncertain')),0) FROM renewals"
        ).fetchone()
        renewals_total, renewals_pending = int(renewal_stats[0]), int(renewal_stats[1])
        counts = {
            'users': users_total,
            'conversations': conversations_total,
            'messages': messages_total,
            'knowledge': knowledge_total,
            'feedback': feedback_total,
            'books': books_total,
        }

    metrics = getattr(request.app.state, 'metrics', None)
    runtime_stats = metrics.snapshot() if metrics is not None else {
        'uptime_seconds': 0.0,
        'requests_total': 0,
        'errors_5xx': 0,
        'avg_latency_ms': 0.0,
        'p50_latency_ms': 0.0,
        'p95_latency_ms': 0.0,
        'max_latency_ms': 0.0,
        'sample_window': 0,
    }
    circuit = llm_service.circuit_state()
    settings = request.app.state.settings
    warmup_state = dict(getattr(request.app.state, 'llm_warmup', {'enabled': False, 'status': 'disabled'}))
    return {
        'counts': counts,
        'drafts': pending,
        'vectors': request.app.state.vectors.status(),
        'llm': {
            'provider': provider_name(),
            'model': os.getenv('LLM_MODEL', 'qwen3:1.7b'),
            'configured': provider_name() != 'none',
            'degraded': circuit['degraded'],
            'degraded_reason': circuit['reason'],
            'warmup': warmup_state,
        },
        'speech': {'configured': speech_configured(settings.data_dir, settings.tts_model_dir)},
        'demo_reservations': bool(settings.demo_reservations),
        'library': {'configured': bool(os.getenv('LIBRARY_LOANS_URL') and os.getenv('LIBRARY_RENEW_URL'))},
        'channels': {'messenger': bool(os.getenv('MESSENGER_PAGE_ACCESS_TOKEN')), 'zalo': bool(os.getenv('ZALO_ACCESS_TOKEN'))},
        'audit': audit_rows,
        'runtime': {
            **runtime_stats,
            'fts5_available': fts5_available,
            'books_fts_rows': books_fts_rows,
            'schema_version': schema_version,
        },
        'overview': {
            'catalog': {
                'total': counts['books'],
                'published': books_published,
                'drafts': max(0, counts['books'] - books_published),
                'print_books': books_print,
                'digital_books': books_digital,
                'marc_enriched': books_marc,
                'latest_checked_at': books_latest_checked,
            },
            'knowledge': {
                'total': counts['knowledge'],
                'published': knowledge_published,
                'drafts': pending,
                'verified': knowledge_statuses.get('verified', 0),
                'reviewed_public': knowledge_statuses.get('reviewed_public', 0),
                'needs_confirmation': knowledge_statuses.get('needs_confirmation', 0),
            },
            'chatbot': {
                'assistant_messages': assistant_messages,
                'messages_24h': messages_24h,
                'messages_7d': messages_7d,
                'resolved_messages': resolved_messages,
                'unresolved_messages': unresolved_messages,
                'open_gaps': open_gaps,
                'fallback_messages': fallback_messages,
                'resolution_rate_pct': resolution_rate_pct,
                'fallback_rate_pct': fallback_rate_pct,
                'daily_trend': daily_trend,
                'by_mode': by_mode,
                'by_status': by_status,
                'feedback_positive': feedback_positive,
                'feedback_negative': feedback_negative,
            },
            'operations': {
                'users_total': counts['users'],
                'users_active': users_active,
                'admins_count': admins_count,
                'active_sessions': active_sessions,
                'jobs_total': jobs_total,
                'jobs_running': jobs_running,
                'jobs_failed': jobs_failed,
                'schedules_count': schedules_count,
                'renewals_total': renewals_total,
                'renewals_pending': renewals_pending,
            },
        },
    }


@router.get('/users')
def users(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return [dict(x) for x in db.execute('SELECT id,email,name,role,active,created_at FROM users ORDER BY id')]


class UserState(BaseModel):
    active: bool


@router.patch('/users/{user_id}')
def user_state(user_id: Annotated[int, Path(gt=0, le=9223372036854775807)], body: UserState, request: Request, user: AdminUser):
    if user_id == user['id']:
        raise HTTPException(409, 'Không thể tự khóa tài khoản quản trị.')
    with admin_database(request, user, write=True) as db:
        if not db.execute('UPDATE users SET active=? WHERE id=?', (body.active, user_id)).rowcount:
            raise HTTPException(404, 'Không tìm thấy người dùng.')
        if not body.active:
            db.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
        audit(db, user['id'], 'user.active', user_id)
    return {'ok': True}


class ScheduleInput(BaseModel):
    branch: str = Field(pattern='^[123]$')
    weekday: Annotated[int, Field(strict=True, ge=0, le=6)]
    opens: str = ''
    closes: str = ''
    valid_from: date
    valid_until: date
    note: str = Field(default='', max_length=1000)
    verified_by: str = Field(min_length=1, max_length=100)
    source_url: str
    source_title: str = Field(default='Lịch phục vụ thư viện', min_length=1, max_length=200)
    checked_at: date
    closed: bool = False

    @model_validator(mode='after')
    def validate_schedule(self):
        KnowledgeInput.safe_url(self.source_url)
        if self.valid_from > self.valid_until or self.checked_at > today() or not self.verified_by.strip():
            raise ValueError('Khoảng ngày hoặc người xác nhận không hợp lệ.')
        if not self.closed and (not re_time(self.opens) or not re_time(self.closes) or self.opens >= self.closes):
            raise ValueError('Giờ mở/đóng không hợp lệ. Chọn nghỉ phục vụ nếu đóng cả ngày.')
        return self


def re_time(value):
    return bool(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value))


@router.get('/schedules')
def schedules(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return [dict(x) for x in db.execute('SELECT * FROM schedules ORDER BY branch,weekday,valid_from')]


@router.post('/schedules', status_code=201)
def add_schedule(body: ScheduleInput, request: Request, user: AdminUser):
    values = body.model_dump(mode='json')
    with admin_database(request, user, write=True) as db:
        row_id = db.execute(f"INSERT INTO schedules({','.join(values)}) VALUES ({','.join('?' for _ in values)})", tuple(values.values())).lastrowid
        audit(db, user['id'], 'schedule.create', row_id)
        return dict(db.execute('SELECT * FROM schedules WHERE id=?', (row_id,)).fetchone())


@router.delete('/schedules/{row_id}')
def delete_schedule(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: AdminUser):
    with admin_database(request, user, write=True) as db:
        if not db.execute('DELETE FROM schedules WHERE id=?', (row_id,)).rowcount:
            raise HTTPException(404, 'Không tìm thấy lịch.')
        audit(db, user['id'], 'schedule.delete', row_id)
    return {'ok': True}


@router.get('/renewals')
def renewal_states(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM renewals ORDER BY rowid DESC LIMIT 100')]
    for row in rows:
        row['result'] = json.loads(row['result']) if row['result'] else None
    return rows


class Reconciliation(BaseModel):
    confirmation: Literal[True]
    state: Literal['succeeded', 'failed']
    reference: str = Field(min_length=3, max_length=500)
    due_date: date | None = None

    @model_validator(mode='after')
    def evidence_required(self):
        if not self.reference.strip() or (self.state == 'succeeded' and self.due_date is None):
            raise ValueError('Cần tham chiếu đối soát và hạn trả chính thức khi thành công.')
        return self


@router.post('/renewals/{key}/reconcile')
def reconcile_renewal(
    key: Annotated[str, Path(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_.:-]+$')],
    body: Reconciliation,
    request: Request,
    user: AdminUser,
):
    with admin_database(request, user, write=True) as db:
        row = db.execute('SELECT * FROM renewals WHERE idempotency_key=?', (key,)).fetchone()
        if not row:
            raise HTTPException(404, 'Không tìm thấy yêu cầu gia hạn.')
        if row['state'] not in ('pending', 'uncertain'):
            raise HTTPException(409, 'Yêu cầu đã có kết quả; không được ghi đè bằng đối soát.')
        result = {
            'status': 'renewed' if body.state == 'succeeded' else 'failed',
            'loan_id': row['loan_id'],
            'origin': 'manual_reconciliation',
            'reference': body.reference.strip(),
        }
        if body.due_date:
            result['due_date'] = body.due_date.isoformat()
        db.execute('UPDATE renewals SET state=?,result=? WHERE idempotency_key=?', (body.state, json.dumps(result, ensure_ascii=False), key))
        audit(db, user['id'], 'renewal.reconcile', key + ':' + body.state + ':' + body.reference.strip())
    return {'ok': True, 'result': result}
