import csv
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing, nullcontext, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path as FilePath
from typing import Annotated, Literal

import psutil
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import Response, StreamingResponse
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, field_validator, model_validator

from ..database.shared import Conflict
from ..services import editorial, llm_service, opac_availability, retrieval
from ..services.catalog import book_documents, book_metadata_by_id, published_book_rows
from ..services.catalog_sync import (
    SyncOperationError,
    get_sync_overview,
    import_opac_pack,
    reconcile_dspace_catalog,
)
from ..services.content_guard import ai_instruction, refusal
from ..services.document_import import (
    DocumentImportError,
    build_knowledge_template_xlsx,
    export_knowledge_xlsx,
    knowledge_key,
    parse_uploaded_files,
)
from ..services.gaps import GAP_PREDICATE, close_answered, settles
from ..services.import_queue import preview_owner
from ..services.integrations import IntegrationError, crawl_pages, validate_crawl_url
from ..services.knowledge import (
    KnowledgeInput,
    decode_row,
    insert_knowledge,
    published_rows,
    today,
)
from ..services.llm_service import provider_name
from ..services.ocr_service import ocr_status
from ..services.rag_service import VectorDocuments
from ..services.staff_search import containing
from .auth import (
    RESET_CODE_MINUTES,
    AdminUser,
    Registration,
    StaffUser,
    admin_database,
    issue_reset_code,
    password_hash,
    require_admin,
    require_staff,
    staff_database,
)
from .channels import channel_readiness
from .speech import speech_configured

router = APIRouter(prefix='/admin', tags=['administration'], dependencies=[Depends(require_staff)])
logger = logging.getLogger('app.api.admin')
RecordId = Annotated[int, Path(gt=0, le=9223372036854775807)]

_AUDIT_CATEGORY_SQL = {
    'knowledge': "a.action LIKE 'knowledge.%'",
    'book': "a.action LIKE 'book.%'",
    'schedule': "a.action LIKE 'schedule.%'",
    'user': "a.action LIKE 'user.%'",
    'circulation': "(a.action LIKE 'circulation.%' OR a.action LIKE 'loan.%' OR a.action LIKE 'stock.%')",
    'gap': "a.action LIKE 'gap.%'",
    'crawl': "a.action LIKE 'crawl.%'",
    'renewal': "a.action LIKE 'renewal.%'",
    'sync': "(a.action LIKE 'sync.%' OR a.action IN ('book.opac_import','book.dspace_reconcile'))",
    'system': "(a.action LIKE 'system.%' OR a.action LIKE 'outbox.%')",
}


def audit(db, actor, action, target):
    db.execute('INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)', (actor, action, str(target)))


def _require_publishable(rows):
    for row in map(decode_row, rows):
        passage = ai_instruction(row)
        if passage:
            raise HTTPException(422, refusal(passage, row['title']))


def _staff_row(row):
    entry = decode_row(row)
    return {**entry, 'revision': editorial.revision(row), 'ai_instruction': ai_instruction(entry)}


def _staff_rows(db, rows):
    return editorial.with_proposals(db, [_staff_row(row) for row in rows])


def _publish_result(db, user, row_ids):
    """Close the readers' questions that the entries just published answer word for word."""
    marks = ','.join('?' for _ in row_ids)
    return close_answered(db, user['id'], db.execute(f'SELECT * FROM knowledge WHERE id IN ({marks})', tuple(row_ids)).fetchall()) if row_ids else 0


def _csv_safe(value):
    text = '' if value is None else str(value)
    stripped = text.lstrip(' \t\r\n')
    if text and (text[0] in ('=', '+', '-', '@', '\t', '\r', '\n') or (stripped and stripped[0] in ('=', '+', '-', '@'))):
        return "'" + text
    return text


def _collect_expiring(db, *, days: int = 14) -> dict:
    today_str = today().isoformat()
    cutoff_str = (today() + timedelta(days=days)).isoformat()
    expired_faq_query = db.execute(
        'SELECT id, title, category, status, valid_until FROM knowledge '
        'WHERE published=TRUE AND valid_until IS NOT NULL AND valid_until < ? '
        'ORDER BY valid_until ASC LIMIT 50',
        (today_str,),
    )
    expiring_faq_query = db.execute(
        'SELECT id, title, category, status, valid_until FROM knowledge '
        'WHERE published=TRUE AND valid_until IS NOT NULL AND valid_until >= ? AND valid_until <= ? '
        'ORDER BY valid_until ASC LIMIT 50',
        (today_str, cutoff_str),
    )
    expired_schedule_query = db.execute(
        'SELECT id, branch, weekday, valid_from, valid_until, note, closed FROM schedules '
        'WHERE valid_until < ? ORDER BY valid_until ASC LIMIT 50',
        (today_str,),
    )
    expiring_schedule_query = db.execute(
        'SELECT id, branch, weekday, valid_from, valid_until, note, closed FROM schedules '
        'WHERE valid_until >= ? AND valid_until <= ? ORDER BY valid_until ASC LIMIT 50',
        (today_str, cutoff_str),
    )
    knowledge_expired = [dict(row) for row in expired_faq_query]
    knowledge_expiring = [dict(row) for row in expiring_faq_query]
    schedules_expired = [dict(row) for row in expired_schedule_query]
    schedules_expiring = [dict(row) for row in expiring_schedule_query]
    return {
        'window_days': days,
        'summary': {
            'knowledge_expired': len(knowledge_expired),
            'knowledge_expiring': len(knowledge_expiring),
            'schedules_expired': len(schedules_expired),
            'schedules_expiring': len(schedules_expiring),
            'expired_total': len(knowledge_expired) + len(schedules_expired),
            'expiring_total': len(knowledge_expiring) + len(schedules_expiring),
        },
        'knowledge_expired': knowledge_expired,
        'knowledge_expiring': knowledge_expiring,
        'schedules_expired': schedules_expired,
        'schedules_expiring': schedules_expiring,
    }


@router.get('/expiring')
def expiring_content(
    request: Request,
    user: StaffUser,
    days: Annotated[int, Query(ge=1, le=90)] = 14,
):
    with staff_database(request, user) as db:
        return _collect_expiring(db, days=days)


class StaffTask(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    owner: int = Field(gt=0, le=9223372036854775807)
    deadline: date


class TaskDecision(BaseModel):
    resolution: str = Field(min_length=1, max_length=500)


@router.get('/tasks')
def staff_tasks(request: Request, user: StaffUser):
    from ..services.rag_service import normalize
    from ..services.review_pairs import candidates
    with staff_database(request, user) as db:
        tasks = [dict(r) for r in db.execute(
            'SELECT t.*,u.name FROM staff_tasks t LEFT JOIN users u ON u.id=t.owner ORDER BY done,deadline,id DESC LIMIT 200')]
        staff = [dict(r) for r in db.execute("SELECT id,name FROM users WHERE active=TRUE AND role IN ('admin','librarian')")]
        day = today().isoformat()
        groups = {}
        conflicts = []
        for row in db.execute("""SELECT id,question,answer,source_url FROM knowledge WHERE published=TRUE
                    AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
                    ORDER BY id""", (day, day)):
            key = normalize(row['question'])
            first = groups.setdefault(key, row)
            if first['answer'].strip() != row['answer'].strip():
                conflicts.append([dict(first), dict(row)])
                if len(conflicts) >= 50:
                    break
        waiting = _desk_counts(db)
        similar = candidates(db.execute("""SELECT id,question,answer,source_url FROM knowledge
            WHERE published=TRUE AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
            ORDER BY id DESC LIMIT 500""", (day, day)))
        return {'items': tasks, 'staff': staff, 'conflicts': conflicts, 'similar': similar, 'pending': waiting['pending'],
                'today': waiting, 'expiry': _collect_expiring(db)}


@router.post('/tasks/compare/{left}/{right}')
def compare_rules(left: int, right: int, request: Request, user: StaffUser):
    from ..services.review_pairs import assess
    if not (0 < left < 2**63 and 0 < right < 2**63 and left != right):
        raise HTTPException(422, 'Chọn hai mục khác nhau.')
    with staff_database(request, user) as db:
        day = today().isoformat()
        rows = [dict(row) for row in db.execute("""SELECT question,answer,valid_from,valid_until FROM knowledge
            WHERE id IN (?,?) AND published=TRUE AND (valid_from IS NULL OR valid_from<=?)
            AND (valid_until IS NULL OR valid_until>=?) ORDER BY id""", (left, right, day, day))]
    if len(rows) != 2:
        raise HTTPException(404, 'Một trong hai mục không còn hiệu lực.')
    label = assess(rows)
    if not label:
        raise HTTPException(503, 'AI chưa thể đối chiếu. Hãy rà soát thủ công.')
    return {'label': label}


@router.post('/tasks/renew-review')
def queue_review(request: Request, user: StaffUser):
    day = today()
    with staff_database(request, user, write=True) as db:
        # Read open assignments once under the same write lock as the inserts.
        assigned = {
            title.partition(' · ')[0]
            for (title,) in db.execute(
                "SELECT title FROM staff_tasks WHERE done=FALSE AND title LIKE 'Xác minh FAQ #% · %'"
            )
        }
        ids = []
        for row in db.execute("""SELECT id,title,valid_until FROM knowledge
            WHERE published=TRUE AND (valid_until<=? OR status='needs_confirmation')
            ORDER BY valid_until IS NULL,valid_until,id""", ((day+timedelta(days=14)).isoformat(),)):
            prefix = f"Xác minh FAQ #{row['id']}"
            if prefix in assigned:
                continue
            deadline = max(day.isoformat(), min(row['valid_until'] or '9999-12-31', (day+timedelta(days=7)).isoformat()))
            tid = db.execute("INSERT INTO staff_tasks(title,owner,deadline) VALUES (?,?,?) RETURNING id",
                             ((prefix+' · '+row['title'])[:180],user['id'],deadline)).fetchone()[0]
            audit(db,user['id'],'task.create',tid)
            ids.append(tid)
            if len(ids)==25:
                break
        return {'created':len(ids)}


@router.post('/tasks')
def create_task(body: StaffTask, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        if not body.title.strip() or not db.execute(
                "SELECT 1 FROM users WHERE id=? AND active=TRUE AND role IN ('admin','librarian')", (body.owner,)).fetchone():
            raise HTTPException(422, 'Kiểm tra tên và người phụ trách.')
        task_id = db.execute('INSERT INTO staff_tasks(title,owner,deadline) VALUES (?,?,?) RETURNING id',
                             (body.title.strip(), body.owner, body.deadline.isoformat())).fetchone()[0]
        audit(db, user['id'], 'task.create', task_id)
        return {'id': task_id}


@router.post('/tasks/{task_id}/close')
def close_task(task_id: Annotated[int, Path(gt=0, le=9223372036854775807)], body: TaskDecision, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        if not body.resolution.strip():
            raise HTTPException(422, 'Cần ghi kết luận.')
        changed = db.execute("""UPDATE staff_tasks SET done=TRUE,resolution=? WHERE id=? AND done=FALSE
                              AND (owner=? OR ?='admin')""", (body.resolution.strip(), task_id, user['id'], user['role']))
        if not changed.rowcount:
            raise HTTPException(409, 'Công việc đã đóng hoặc thuộc người khác.')
        audit(db, user['id'], 'task.close', task_id)
        return {'ok': True}


class DraftSource(BaseModel):
    answer: str = Field(min_length=20, max_length=4000)


@router.post('/draft-question')
def draft_question(body: DraftSource, request: Request, user: StaffUser):
    from ..services.llm_service import suggest_question
    with staff_database(request, user):
        pass
    question = suggest_question(body.answer)
    if not question:
        raise HTTPException(503, 'Mô hình chưa tạo được câu hỏi. Hãy giữ nguyên nội dung và sửa thủ công.')
    return {'question': question, 'published': False}


@router.get('/ocr/status')
def admin_ocr_status(request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    return ocr_status()


@router.get('/knowledge')
def list_knowledge(
    request: Request,
    user: StaffUser,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str, Query(max_length=200)] = '',
    category: Annotated[str, Query(max_length=80)] = 'all',
    status: Literal['all', 'draft', 'pending', 'returned', 'needs_confirmation', 'reviewed_public', 'verified'] = 'all',
):
    with staff_database(request, user) as db:
        base_sql = (
            'FROM knowledge k LEFT JOIN knowledge_review r ON k.id=r.knowledge_id'
        )
        if page is None and not q.strip() and category == 'all' and status == 'all':
            return _staff_rows(db, db.execute(
                f'SELECT k.*, r.state AS review_state, r.note AS review_note, r.submitter {base_sql} ORDER BY k.id DESC').fetchall())
        clauses: list[str] = []
        params: list = []
        if category and category != 'all':
            clauses.append('k.category=?')
            params.append(category)
        if status == 'draft':
            clauses.append('k.published=FALSE')
        elif status in ('pending', 'returned'):
            clauses.append('r.state=?')
            params.append(status)
        elif status in ('needs_confirmation', 'reviewed_public', 'verified'):
            clauses.append('k.status=?')
            params.append(status)
        needle = q.strip()
        if needle:
            clause, values = containing(needle, ('k.title', 'k.question', 'k.answer', 'k.category'), postgres=getattr(db, 'postgres', False))
            clauses.append(clause)
            params.extend(values)
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        if page is None:
            return _staff_rows(db, db.execute(
                f'SELECT k.*, r.state AS review_state, r.note AS review_note, r.submitter {base_sql}{where} ORDER BY k.id DESC',
                tuple(params),
            ).fetchall())
        total = int(db.execute(f'SELECT count(*) {base_sql}{where}', tuple(params)).fetchone()[0])
        clamped_page = min(page, max(1, (total + page_size - 1) // page_size))
        rows = _staff_rows(db, db.execute(
            f'SELECT k.*, r.state AS review_state, r.note AS review_note, r.submitter {base_sql}{where} ORDER BY k.id DESC LIMIT ? OFFSET ?',
            (*params, page_size, (clamped_page - 1) * page_size),
        ).fetchall())
        categories = [r[0] for r in db.execute('SELECT DISTINCT category FROM knowledge WHERE category IS NOT NULL ORDER BY category ASC')]
        return {'items': rows, 'total': total, 'page': clamped_page, 'page_size': page_size, 'categories': categories}


class KnowledgeCreate(KnowledgeInput):
    # The reader's question this entry was written for, and whether to ask for approval in the same step.
    gap_id: int | None = Field(default=None, gt=0, le=9223372036854775807)
    submit: bool = False


@router.post('/knowledge', status_code=201)
def add_knowledge(body: KnowledgeCreate, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        if body.published and user['role'] != 'admin':
            raise HTTPException(403, 'Hãy lưu bản nháp và gửi duyệt.')
        row = insert_knowledge(db, KnowledgeInput.model_validate(body.model_dump(exclude={'gap_id', 'submit'})))
        audit(db, user['id'], 'knowledge.create', row['id'])
        closed = _publish_result(db, user, [row['id']])
        if body.gap_id and settles(row):
            closed += _close_gap(db, user, body.gap_id, row['id'])
        if body.submit and not row['published']:
            _submit(db, user, row)
            audit(db, user['id'], 'knowledge.submit', row['id'])
    request.app.state.vectors.invalidate('knowledge')
    return {**row, 'closed_gaps': closed}


def _close_gap(db, user, message_id, row_id):
    # Staff may have reworded the question, so the wording alone would not find this turn.
    if not db.execute(f'SELECT 1 FROM messages m WHERE m.id=? AND {GAP_PREDICATE}', (message_id,)).fetchone():
        return 0
    closed = db.execute(
        "INSERT INTO gap_resolutions(message_id,resolution,knowledge_id,resolved_by) VALUES (?,'resolved',?,?) ON CONFLICT(message_id) DO NOTHING",
        (message_id, row_id, user['id'])).rowcount
    if closed:
        audit(db, user['id'], 'gap.resolved', f'{message_id}:resolved:knowledge={row_id}')
    return closed


class KnowledgeEdit(KnowledgeInput):
    revision: str | None = Field(default=None, max_length=64)
    submit: bool = False


@router.put('/knowledge/{row_id}')
def update_knowledge(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], body: KnowledgeEdit, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        old = editorial.require_editable(db, user, row_id)
        if body.revision is not None and body.revision != editorial.revision(old):
            raise HTTPException(409, 'Một cán bộ khác đã sửa mục này. Hãy sao chép phần đang soạn, tải lại kho và đối chiếu trước khi lưu.')
        if body.published and user['role'] != 'admin':
            raise HTTPException(403, 'Hãy lưu bản nháp và gửi duyệt.')
        editorial.snapshot(db, user['id'], old)
        db.execute('DELETE FROM knowledge_review WHERE knowledge_id=?', (row_id,))
        row = insert_knowledge(db, KnowledgeInput.model_validate(body.model_dump(exclude={'revision', 'submit'})), row_id)
        audit(db, user['id'], 'knowledge.update', row_id)
        closed = _publish_result(db, user, [row_id])
        if body.submit and not row['published']:
            _submit(db, user, row)
            audit(db, user['id'], 'knowledge.submit', row_id)
    request.app.state.vectors.invalidate('knowledge')
    return {**row, 'closed_gaps': closed}


@router.post('/knowledge/{row_id}/propose')
def propose_change(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], body: KnowledgeEdit, request: Request, user: StaffUser):
    """Suggest new text for a published entry. An administrator approves or returns it."""
    with staff_database(request, user, write=True) as db:
        lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
        row = db.execute('SELECT * FROM knowledge WHERE id=?' + lock, (row_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Không tìm thấy nội dung.')
        if not row['published']:
            raise HTTPException(409, 'Mục này là bản nháp. Bạn sửa trực tiếp rồi gửi duyệt.')
        if db.execute("SELECT 1 FROM knowledge_review WHERE knowledge_id=? AND state='pending'", (row_id,)).fetchone():
            raise HTTPException(409, 'Mục này đang có đề xuất chờ duyệt.')
        if body.revision is not None and body.revision != editorial.revision(row):
            raise HTTPException(409, 'Mục này vừa được sửa. Hãy sao chép phần đang soạn, tải lại kho và đối chiếu trước khi gửi.')
        proposed = KnowledgeInput.model_validate({**body.model_dump(exclude={'revision', 'submit'}), 'published': False})
        passage = ai_instruction(proposed.model_dump())
        if passage:
            raise HTTPException(422, refusal(passage, proposed.title))
        editorial.store_proposal(db, user, row, proposed)
        audit(db, user['id'], 'knowledge.propose', row_id)
    return {'ok': True}


@router.delete('/knowledge/{row_id}')
def remove_knowledge(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        editorial.require_editable(db, user, row_id)
        if not db.execute('DELETE FROM knowledge WHERE id=?', (row_id,)).rowcount:
            raise HTTPException(404, 'Không tìm thấy nội dung.')
        audit(db, user['id'], 'knowledge.delete', row_id)
    request.app.state.vectors.invalidate('knowledge')
    return {'ok': True}


@router.get('/knowledge/template')
def download_knowledge_template(request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    content = build_knowledge_template_xlsx()
    return Response(
        content=content,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename="mau-kho-tri-thuc.xlsx"'},
    )


@router.get('/knowledge/export')
def export_knowledge(
    request: Request,
    user: StaffUser,
    format: Literal['xlsx', 'json'] = 'xlsx',
):
    with staff_database(request, user) as db:
        rows = [decode_row(x) for x in db.execute('SELECT * FROM knowledge ORDER BY id DESC')]
    stamp = today().isoformat()
    if format == 'json':
        payload = json.dumps(rows, ensure_ascii=False, indent=2).encode('utf-8')
        return Response(
            content=payload,
            media_type='application/json; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="uth-kho-tri-thuc-{stamp}.json"'},
        )
    content = export_knowledge_xlsx(rows)
    return Response(
        content=content,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="uth-kho-tri-thuc-{stamp}.xlsx"'},
    )


@router.post('/knowledge/import/parse')
def parse_knowledge_files(
    request: Request,
    user: StaffUser,
    files: Annotated[list[UploadFile], File()],
    source_url: Annotated[str, Form()] = '',
    source_title: Annotated[str, Form()] = '',
    category: Annotated[str, Form()] = 'general',
    checked_at: Annotated[str, Form()] = '',
    status: Annotated[str, Form()] = 'needs_confirmation',
    published: Annotated[str, Form()] = 'false',
    verified_by: Annotated[str, Form()] = '',
    column_map: Annotated[str, Form(max_length=1500)] = '',
    enable_ocr: Annotated[str, Form()] = 'true',
    background: Annotated[bool, Form()] = False,
):
    with staff_database(request, user) as db:
        existing_keys = None if background else {
            (row['question'], row['source_url'])
            for row in db.execute('SELECT question, source_url FROM knowledge')
        }
    uploads: list[tuple[str, bytes]] = []
    for upload in files:
        uploads.append((upload.filename or 'upload', upload.file.read()))
    try:
        def parse(files, **kwargs):
            if background:
                return request.app.state.import_queue.submit(preview_owner(user), files, **kwargs)
            return parse_uploaded_files(files, **kwargs)

        return parse(
            uploads,
            target='knowledge',
            defaults={
                'source_url': source_url,
                'source_title': source_title,
                'category': category,
                'checked_at': checked_at,
                'status': status,
                'published': published,
                'verified_by': verified_by,
                'enable_ocr': enable_ocr,
                'column_map': column_map,
            },
            existing_knowledge_keys=existing_keys,
        )
    except DocumentImportError as exc:
        raise HTTPException(422, str(exc)) from None


class ImportKnowledgeBatch(BaseModel):
    items: list[KnowledgeInput] = Field(min_length=1, max_length=200)
    skip_duplicates: bool = True


@router.post('/knowledge/import', status_code=201)
def import_knowledge_batch(body: ImportKnowledgeBatch, request: Request, user: StaffUser):
    imported_ids: list[int] = []
    skipped = 0
    with staff_database(request, user, write=True) as db:
        if user['role'] != 'admin' and any(entry.published for entry in body.items):
            raise HTTPException(403, 'Thủ thư chỉ được nhập bản nháp.')
        if body.skip_duplicates:
            editorial.only_writer(db)
        urls = tuple({entry.source_url for entry in body.items})
        placeholders = ','.join('?' for _ in urls)
        known = {knowledge_key(*row) for row in db.execute(
            f'SELECT question,source_url FROM knowledge WHERE source_url IN ({placeholders})', urls
        )} if body.skip_duplicates else set()
        for entry in body.items:
            key = knowledge_key(entry.question, entry.source_url)
            if body.skip_duplicates and key in known:
                skipped += 1
                continue
            known.add(key)
            row = insert_knowledge(db, entry)
            imported_ids.append(row['id'])
        if imported_ids:
            editorial.remember_batch(db, 'knowledge', user['id'], dict.fromkeys(imported_ids))
            audit(db, user['id'], 'knowledge.import', f'{len(imported_ids)} mục (bỏ qua {skipped})')
            _publish_result(db, user, imported_ids)
    if imported_ids:
        request.app.state.vectors.invalidate('knowledge')
    return {'imported': len(imported_ids), 'skipped': skipped, 'ids': imported_ids}


class BulkActionInput(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]] = Field(min_length=1, max_length=200)
    action: Literal['publish', 'unpublish', 'delete', 'submit', 'approve']


@router.post('/knowledge/bulk')
def bulk_knowledge_action(body: BulkActionInput, request: Request, user: StaffUser):
    unique_ids = list(dict.fromkeys(body.ids))
    skipped, closed = [], 0
    with staff_database(request, user, write=True) as db:
        if body.action in ('publish', 'approve') and user['role'] != 'admin':
            raise HTTPException(403, 'Chỉ quản trị viên được xuất bản.')
        if body.action in ('submit', 'approve'):
            done, skipped = _bulk_review(db, user, unique_ids, body.action)
            affected = len(done)
        else:
            done, affected = unique_ids, _bulk_change(db, user, unique_ids, body.action)
        if body.action in ('publish', 'approve'):
            closed = _publish_result(db, user, done)
        if affected:
            audit(db, user['id'], f'knowledge.bulk.{body.action}', f'{affected} mục')
    if affected and body.action != 'submit':
        request.app.state.vectors.invalidate('knowledge')
    return {'ok': True, 'affected': int(affected), 'skipped': skipped, 'closed_gaps': closed}


def _bulk_change(db, user, ids, action):
    """Publish, take down or delete. One entry that cannot change stops the whole batch."""
    placeholders = ','.join('?' for _ in ids)
    if action == 'publish':
        _require_publishable(db.execute(f'SELECT * FROM knowledge WHERE id IN ({placeholders})', ids).fetchall())
    for item in db.execute(f'SELECT id FROM knowledge WHERE id IN ({placeholders})', ids).fetchall():
        old = editorial.require_editable(db, user, item['id'])
        if action != 'delete':
            editorial.snapshot(db, user['id'], old)
            db.execute('DELETE FROM knowledge_review WHERE knowledge_id=?', (item['id'],))
    if action == 'delete':
        return db.execute(f'DELETE FROM knowledge WHERE id IN ({placeholders})', tuple(ids)).rowcount
    return db.execute(
        f"UPDATE knowledge SET published={'TRUE' if action == 'publish' else 'FALSE'}, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') "
        f'WHERE id IN ({placeholders})', tuple(ids)).rowcount


def _bulk_review(db, user, ids, action):
    """Send drafts for approval, or approve what others sent. An entry that cannot take the step stays as it is and is named."""
    done, skipped = [], []
    for row_id in ids:
        row, review = _reviewed_row(db, row_id)
        try:
            if action == 'submit':
                _submit(db, user, row, review)
            else:
                _approve(db, user, row, review)
        except HTTPException as exc:
            skipped.append({'id': row_id, 'title': row['title'], 'reason': str(exc.detail)})
        else:
            done.append(row_id)
    return done, skipped


@router.post('/reindex', dependencies=[Depends(require_admin)])
def reindex(
    request: Request,
    user: AdminUser,
    namespace: Literal['knowledge', 'books', 'all'] = Query(default='knowledge'),
):
    with admin_database(request, user):
        pass
    try:
        store = getattr(request.app.state, 'store', None)
        if getattr(store, 'postgres', False):
            from ..services.vector_outbox import rebuild_with_metadata
            if namespace == 'books':
                count = rebuild_with_metadata(store, request.app.state.vectors, 'books')
                return {'status': 'ready', 'namespace': 'books', 'count': count, **request.app.state.vectors.status()}
            if namespace == 'all':
                k_count = rebuild_with_metadata(store, request.app.state.vectors, 'knowledge')
                b_count = rebuild_with_metadata(store, request.app.state.vectors, 'books')
                return {
                    'status': 'ready',
                    'namespace': 'all',
                    'count': k_count + b_count,
                    'counts': {'knowledge': k_count, 'books': b_count},
                    **request.app.state.vectors.status(),
                }
            count = rebuild_with_metadata(store, request.app.state.vectors, 'knowledge')
            return {'status': 'ready', 'count': count, **request.app.state.vectors.status()}
        if namespace == 'books':
            book_rows = published_book_rows(request.app.state.db)
            count = request.app.state.vectors.rebuild(
                VectorDocuments(book_documents(book_rows), metadata_by_id=book_metadata_by_id(book_rows)),
                namespace='books',
            )
            return {'status': 'ready', 'namespace': 'books', 'count': count, **request.app.state.vectors.status()}
        if namespace == 'all':
            k_count = request.app.state.vectors.rebuild(published_rows(request.app.state.db), namespace='knowledge')
            book_rows = published_book_rows(request.app.state.db)
            b_count = request.app.state.vectors.rebuild(
                VectorDocuments(book_documents(book_rows), metadata_by_id=book_metadata_by_id(book_rows)),
                namespace='books',
            )
            return {
                'status': 'ready',
                'namespace': 'all',
                'count': k_count + b_count,
                'counts': {'knowledge': k_count, 'books': b_count},
                **request.app.state.vectors.status(),
            }
        count = request.app.state.vectors.rebuild(published_rows(request.app.state.db))
        return {'status': 'ready', 'count': count, **request.app.state.vectors.status()}
    except Exception as exc:  # noqa: BLE001
        logger.warning('admin_reindex_failed', extra={'error_type': type(exc).__name__})
        raise HTTPException(503, 'Chưa xây được chỉ mục embedding. Xem trạng thái quản trị và kiểm tra mô hình/kết nối.')


@router.post('/outbox/process', dependencies=[Depends(require_admin)])
def process_outbox(
    request: Request,
    user: AdminUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 64,
):
    with admin_database(request, user, write=True):
        pass
    store = getattr(request.app.state, 'store', None)
    if not getattr(store, 'postgres', False):
        raise HTTPException(409, 'Hàng đợi đồng bộ Outbox chỉ áp dụng cho chế độ PostgreSQL.')
    if os.getenv('ENABLE_VECTORS', 'true').lower() != 'true':
        raise HTTPException(409, 'Chỉ mục vector đang tắt (ENABLE_VECTORS=false).')
    from ..services import vector_outbox
    stats = vector_outbox.process_once(store, request.app.state.vectors, f"admin:{user['id']}", limit=limit)
    with store.connect() as db:
        audit(
            db,
            user['id'],
            'outbox.process',
            f"claimed={stats['claimed']},ok={stats['succeeded']},deferred={stats['deferred']},failed={stats['failed']}",
        )
        summary = vector_outbox.cached_outbox_stats(store, db=db, force=True)
    return {'ok': True, 'stats': stats, 'outbox': summary}


@router.post('/outbox/retry', dependencies=[Depends(require_admin)])
def retry_outbox(
    request: Request,
    user: AdminUser,
    namespace: Literal['all', 'knowledge', 'books'] = Query(default='all'),
):
    store = getattr(request.app.state, 'store', None)
    with admin_database(request, user, write=True) as db:
        if not getattr(store, 'postgres', False):
            raise HTTPException(409, 'Hàng đợi đồng bộ Outbox chỉ áp dụng cho chế độ PostgreSQL.')
        from ..services import vector_outbox
        requeued = vector_outbox.retry_failed(db, namespace=None if namespace == 'all' else namespace)
        if requeued:
            audit(db, user['id'], 'outbox.retry', f'{namespace}:{requeued}')
        summary = vector_outbox.cached_outbox_stats(store, db=db, force=True)
    return {'ok': True, 'requeued': requeued, 'outbox': summary}


@router.post('/outbox/reconcile', dependencies=[Depends(require_admin)])
def reconcile_outbox(
    request: Request,
    user: AdminUser,
    namespace: Literal['all', 'knowledge', 'books'] = Query(default='all'),
):
    with admin_database(request, user, write=True):
        pass
    store = getattr(request.app.state, 'store', None)
    if not getattr(store, 'postgres', False):
        raise HTTPException(409, 'Đối soát Outbox chỉ áp dụng cho chế độ PostgreSQL.')
    if os.getenv('ENABLE_VECTORS', 'true').lower() != 'true':
        raise HTTPException(409, 'Chỉ mục vector đang tắt (ENABLE_VECTORS=false).')
    from ..services import vector_outbox
    reconcile_lock = getattr(request.app.state, 'outbox_reconcile_lock', None)
    if reconcile_lock is not None and not reconcile_lock.acquire(blocking=False):
        raise HTTPException(409, 'Đang có tác vụ đối soát Qdrant chạy. Vui lòng đợi hoàn tất.')
    try:
        try:
            report = vector_outbox.reconcile(store, request.app.state.vectors, namespace=namespace)
        except Exception as exc:  # noqa: BLE001
            logger.warning('admin_outbox_reconcile_failed', extra={'error_type': type(exc).__name__})
            raise HTTPException(503, 'Chưa thể đối soát Qdrant lúc này. Kiểm tra kết nối vector database.')
        with store.connect() as db:
            audit(db, user['id'], 'outbox.reconcile', namespace)
            summary = vector_outbox.cached_outbox_stats(store, db=db, force=True)
        return {'ok': True, 'report': report, 'outbox': summary}
    finally:
        if reconcile_lock is not None:
            reconcile_lock.release()


@router.post('/ai/check', dependencies=[Depends(require_admin)])
def check_ai(request: Request, user: AdminUser):
    with admin_database(request, user):
        pass
    return llm_service.check_model()


class RetrievalInput(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    compare: bool = False

    @field_validator('query')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Câu hỏi không được để trống.')
        return value.strip()


@router.post('/retrieval', dependencies=[Depends(require_admin)])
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
    comparison = {}
    if body.compare:
        from ..services.faq_bm25 import bm25
        from ..services.multi_source import combine
        by_id = {r['id']: r for r in rows}
        search = bm25(rows)
        comparison['combined'] = combine(body.query, rows, result['ranked'], search=search)
        for part in comparison['combined']['coverage']:
            if part['id'] is not None:
                part['question'] = by_id[part['id']]['question']
        comparison['baseline'] = [
            {key: by_id[i][key] for key in ('id', 'question', 'source_url')}
            for i in search(body.query)[:3]
        ]
    return {
        **comparison,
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
            editorial.only_writer(db)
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
        try:
            with state.db() as db:
                db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?", (error, job_id))
        except (sqlite3.Error, Conflict, OSError) as db_exc:
            logger.warning('crawl_job_status_update_failed', extra={'error_type': type(db_exc).__name__})


class CrawlInput(BaseModel):
    url: str = Field(min_length=10, max_length=1000)
    max_pages: Annotated[int, Field(strict=True, ge=1, le=10)] = 3


@router.post('/crawl', status_code=202, dependencies=[Depends(require_admin)])
def start_crawl(body: CrawlInput, request: Request, tasks: BackgroundTasks, user: AdminUser):
    validated_url = validate_crawl_url(body.url)
    with admin_database(request, user, write=True) as db:
        active = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
        if active >= 2:
            raise HTTPException(409, 'Đang có tác vụ thu thập. Vui lòng đợi hoàn tất.')
        job_id = db.execute('INSERT INTO jobs(url) VALUES (?) RETURNING id', (validated_url,)).fetchone()[0]
        audit(db, user['id'], 'crawl.start', job_id)
    tasks.add_task(crawl_job, request.app.state, job_id, validated_url, body.max_pages)
    return {'job_id': job_id}


@router.get('/jobs', dependencies=[Depends(require_admin)])
def jobs(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return [dict(x) for x in db.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT 100')]


def _faq_rows(db):
    return db.execute(
        'SELECT id,question,source_url,checked_at,valid_until FROM knowledge WHERE published=TRUE ORDER BY id'
    )


def faq_review(db):
    return _review_rows(_faq_rows(db))


def _review_rows(rows):
    """Flag published questions for human review without changing publication."""
    seen = {}
    flags = {'duplicate': 0, 'missing_source': 0, 'stale': 0, 'expired': 0}
    examples = []
    day = today()
    cutoff = (day - timedelta(days=365)).isoformat()
    for row in rows:
        key, _ = knowledge_key(row['question'], '')
        reasons = []
        if key in seen:
            reasons.append('duplicate')
        if not (row['source_url'] or '').strip():
            reasons.append('missing_source')
        if row['valid_until'] and str(row['valid_until']) < day.isoformat():
            reasons.append('expired')
        elif not row['checked_at'] or str(row['checked_at']) < cutoff:
            reasons.append('stale')
        for reason in reasons:
            flags[reason] += 1
        if reasons and len(examples) < 10:
            examples.append({'id': row['id'], 'question': row['question'][:160],
                             'duplicate_of': seen.get(key), 'reasons': reasons})
        seen.setdefault(key, row['id'])
    return {**flags, 'examples': examples}



def resource_snapshot(directory):
    """Sample OS counters on demand without exposing filesystem paths."""
    resources = {'cpus': os.cpu_count() or 1}
    with suppress(OSError, AttributeError):
        resources['load_1m'] = round(os.getloadavg()[0], 2)
    with suppress(OSError):
        usage = shutil.disk_usage(directory)
        resources.update(disk_free=usage.free, disk_total=usage.total)
    with suppress(OSError, psutil.Error):
        memory = psutil.virtual_memory()
        resources.update(ram_available=memory.available, ram_total=memory.total)
        resources['cpu_percent'] = psutil.cpu_percent(interval=0.05)
    return resources


def _retrieval_snapshot(state) -> dict:
    tracker = getattr(state, 'retrieval_metrics', None)
    if tracker is not None and hasattr(tracker, 'snapshot'):
        return tracker.snapshot()
    return {
        'hybrid_enabled': retrieval.hybrid_search_enabled(),
        'knowledge': {'total': 0, 'hybrid': 0, 'semantic': 0, 'keyword': 0, 'none': 0, 'degraded': 0, 'hybrid_rate_pct': None, 'degraded_rate_pct': None},
        'catalog': {'total': 0, 'hybrid': 0, 'semantic': 0, 'synonym': 0, 'lexical': 0, 'none': 0, 'degraded': 0, 'hybrid_rate_pct': None, 'degraded_rate_pct': None},
    }


@router.get('/runtime', dependencies=[Depends(require_admin)])
def runtime_sample(request: Request, user: AdminUser):
    state = request.app.state
    store = getattr(state, 'store', None)
    database = {'engine': 'sqlite', 'healthy': True}
    with admin_database(request, user) as db:
        if getattr(store, 'postgres', False):
            from ..services.vector_outbox import cached_outbox_stats
            database = {**store.status(db=db), 'outbox': cached_outbox_stats(store, db=db)}
    return {
        **state.metrics.snapshot(),
        'chat': state.chat_metrics.snapshot(),
        'resources': resource_snapshot(state.settings.data_dir),
        'catalog_warmup': state.catalog_warmup,
        'database': database,
        'retrieval': _retrieval_snapshot(state),
    }


_RECENT_AUDIT = (
    'SELECT a.*, u.name AS actor_name FROM audit a LEFT JOIN users u ON u.id=a.actor_id '
    'ORDER BY a.id DESC LIMIT 30'
)


class DashboardSnapshot:
    """One immutable-by-convention report per PostgreSQL app. Never cache audit or credentials."""

    def __init__(self, state):
        self.state = state
        self.lock = threading.Lock()
        self.latest = None

    def read(self, *, refresh=False):
        started = time.monotonic()
        snapshot = self.latest
        if snapshot and not refresh and started - snapshot[0] < 30:
            return snapshot
        with self.lock:
            # Concurrent requests share a single refresh, including on cold start.
            if self.latest and self.latest[0] >= started:
                return self.latest
            data = _build_status(self.state, self.state.store.connect(read_only=True), include_audit=False)
            self.latest = (time.monotonic(), data)
            return self.latest


def _open_proposals(db):
    """Changes to published entries that wait for an administrator."""
    return int(db.execute("SELECT count(*) FROM knowledge_review r JOIN knowledge k ON k.id=r.knowledge_id "
                          "WHERE r.state='pending' AND k.published=TRUE").fetchone()[0])


def _desk_counts(db):
    """What waits for staff, counted once for the menu badges and for the "Việc hôm nay" cards."""
    def count(sql, *args):
        return int(db.execute(sql, args).fetchone()[0])

    return {
        'gaps': count(
            'SELECT count(*) FROM messages m '
            'INNER JOIN conversations c ON c.id=m.conversation_id '
            'LEFT JOIN gap_resolutions g ON g.message_id=m.id '
            f'WHERE ({GAP_PREDICATE}) AND g.message_id IS NULL'),
        'drafts': count("SELECT count(*) FROM knowledge k LEFT JOIN knowledge_review r ON r.knowledge_id=k.id AND r.state='pending' "
                        'WHERE k.published=FALSE AND r.knowledge_id IS NULL'),
        'pending': count("SELECT count(*) FROM knowledge_review WHERE state='pending'"),
        'returned': count("SELECT count(*) FROM knowledge_review WHERE state='returned'"),
        'renewals': count("SELECT count(*) FROM renewals WHERE state IN ('pending','uncertain')"),
        'reserved': count("SELECT count(*) FROM catalog_loans WHERE status='reserved'"),
        'overdue': count("SELECT count(*) FROM catalog_loans WHERE status='checked_out' AND due_date IS NOT NULL AND due_date < ?",
                         today().isoformat()),
        'tasks': count('SELECT count(*) FROM staff_tasks WHERE done=FALSE'),
    }


@router.get('/badges')
def staff_badges(request: Request, user: StaffUser):
    with staff_database(request, user) as db:
        waiting = _desk_counts(db)
    return {
        'knowledge': waiting['drafts'] + waiting['pending'],
        'gaps': waiting['gaps'],
        'renewals': waiting['renewals'],
        'circulation': waiting['reserved'] + waiting['overdue'],
        'tasks': waiting['tasks'],
    }


@router.get('/status', dependencies=[Depends(require_admin)])
def status(request: Request, user: AdminUser, refresh: bool = False):
    state = request.app.state
    cache = getattr(state, 'dashboard_snapshot', None)
    if cache is None or '_session_token_hash' not in user:
        return _build_status(state, admin_database(request, user))

    # require_admin checked the live session. Revalidate it after any wait for
    # the report, in the same statement that reads the private audit log.
    started = time.monotonic()
    updated, data = cache.read(refresh=refresh)
    audit_started = time.monotonic()
    request.state.snapshot_ms = round((audit_started - started) * 1000, 2)
    rows = state.store.query_all(
        f"SELECT recent.* FROM users u JOIN sessions s ON s.user_id=u.id "
        f"LEFT JOIN ({_RECENT_AUDIT}) recent ON TRUE "
        "WHERE u.id=? AND u.active=TRUE AND u.role='admin' AND u.password_hash=? "
        "AND s.token_hash=? AND s.expires_at>? ORDER BY recent.id DESC",
        (user['id'], user['password_hash'], user['_session_token_hash'], int(time.time())),
    )
    request.state.audit_ms = round((time.monotonic() - audit_started) * 1000, 2)
    if not rows:
        raise HTTPException(403, 'Phiên quản trị không còn hợp lệ.')
    return {
        **data,
        'audit': [dict(row) for row in rows if row['id'] is not None],
        'snapshot_age_seconds': round(time.monotonic() - updated, 1),
        'vectors': state.vectors.status(),
        'retrieval': _retrieval_snapshot(state),
        'runtime': {**data['runtime'], **state.metrics.snapshot(), 'chat': state.chat_metrics.snapshot()},
    }


def _build_status(state, connection, *, include_audit=True):
    with connection as db:
        postgres = getattr(db, 'postgres', False)
        sources_len_expr = 'jsonb_array_length(sources)' if postgres else "json_array_length(coalesce(nullif(sources,''),'[]'))"
        today_utc = datetime.now(UTC).date()
        today_iso = today().isoformat()

        audit_query = db.execute(_RECENT_AUDIT) if include_audit else None
        books_query = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE published=TRUE), count(*) FILTER (WHERE kind='books'), "
            "count(*) FILTER (WHERE kind='digital'), max(CASE WHEN published=TRUE THEN checked_at END) FROM books"
        )
        marc_query = db.execute(
            'SELECT count(*) FROM book_marc m JOIN books b ON m.book_id=b.id AND m.source_url=b.source_url'
        )
        knowledge_query = db.execute(
            'SELECT count(*), count(*) FILTER (WHERE published=TRUE), count(*) FILTER (WHERE published=FALSE) FROM knowledge'
        )
        statuses_query = db.execute(
            "SELECT coalesce(nullif(status,''),'unknown') AS status_key, count(*) FROM knowledge GROUP BY status_key"
        )
        conversations_query = db.execute('SELECT count(*) FROM conversations')
        messages_query = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE role='assistant'), "
            "count(*) FILTER (WHERE role='assistant' AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 day')), "
            "count(*) FILTER (WHERE role='assistant' AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-7 days')), "
            "count(*) FILTER (WHERE role='assistant' AND coalesce(nullif(status,''),'answered')='answered' AND coalesce(nullif(mode,''),'faq')!='fallback'), "
            "count(*) FILTER (WHERE role='assistant' AND (status IN ('not_found','needs_confirmation','clarify') OR mode='fallback')), "
            "count(*) FILTER (WHERE role='assistant' AND mode='fallback'), "
            "count(*) FILTER (WHERE role='assistant' AND coalesce(nullif(status,''),'answered')='answered'), "
            f"count(*) FILTER (WHERE role='assistant' AND coalesce(nullif(status,''),'answered')='answered' AND {sources_len_expr} > 0) "
            'FROM messages'
        )
        trend_start_day = (today_utc - timedelta(days=13)).isoformat()
        trend_start_param = f'{trend_start_day}T00:00:00Z' if postgres else trend_start_day
        trend_query = db.execute(
            "SELECT substr(CAST(created_at AS TEXT), 1, 10) AS day, "
            'count(*) AS total, '
            "count(*) FILTER (WHERE coalesce(nullif(status,''),'answered')='answered' AND coalesce(nullif(mode,''),'faq')!='fallback') AS resolved, "
            "count(*) FILTER (WHERE status IN ('not_found','needs_confirmation','clarify') OR mode='fallback') AS unresolved, "
            "count(*) FILTER (WHERE status='needs_confirmation' AND coalesce(mode,'')<>'fallback') AS caveated "
            "FROM messages WHERE role='assistant' AND created_at >= ? "
            'GROUP BY day ORDER BY day ASC',
            (trend_start_param,),
        )
        modes_query = db.execute(
            "SELECT coalesce(nullif(mode,''),'faq') AS mode_key, count(*) "
            "FROM messages WHERE role='assistant' GROUP BY mode_key ORDER BY count(*) DESC"
        )
        outcomes_query = db.execute(
            "SELECT coalesce(nullif(status,''),'answered') AS status_key, count(*) "
            "FROM messages WHERE role='assistant' GROUP BY status_key ORDER BY count(*) DESC"
        )
        gaps_query = db.execute(
            'SELECT count(*) FROM messages m '
            'INNER JOIN conversations c ON c.id=m.conversation_id '
            'LEFT JOIN gap_resolutions g ON g.message_id=m.id '
            f'WHERE ({GAP_PREDICATE}) AND g.message_id IS NULL'
        )
        feedback_query = db.execute(
            'SELECT count(*), count(*) FILTER (WHERE rating=1), count(*) FILTER (WHERE rating=-1) FROM feedback'
        )
        users_query = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE active=TRUE), count(*) FILTER (WHERE role='admin'), count(*) FILTER (WHERE role='librarian') FROM users"
        )
        sessions_query = db.execute(
            "SELECT count(*) FROM sessions WHERE expires_at > CAST(strftime('%s','now') AS INTEGER)"
        )
        jobs_query = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE status IN ('queued','running')), count(*) FILTER (WHERE status='failed') FROM jobs"
        )
        schedules_query = db.execute('SELECT count(*) FROM schedules')
        renewals_query = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE state IN ('pending','uncertain')) FROM renewals"
        )
        circulation_query = db.execute(
            "SELECT count(*) FILTER (WHERE status='reserved'), "
            "count(*) FILTER (WHERE status='checked_out'), "
            "count(*) FILTER (WHERE status='checked_out' AND due_date IS NOT NULL AND due_date < ?) "
            'FROM catalog_loans',
            (today_iso,),
        )
        demand_query = db.execute("""
            SELECT b.title, count(DISTINCT s.user_id) AS readers FROM study_shelf s
            JOIN books b ON b.id=s.book_id WHERE b.published=TRUE
            GROUP BY b.id HAVING count(DISTINCT s.user_id)>=3
            ORDER BY readers DESC,b.id LIMIT 8""")
        if postgres:
            indexed_query = db.execute('SELECT count(*) FROM book_search WHERE published=TRUE')
            version_query = db.execute('SELECT version_num FROM alembic_version')
        review_query = _faq_rows(db)
        expiring_report = _collect_expiring(db, days=14)

        audit_rows = [dict(x) for x in audit_query] if include_audit else []
        fts5_available = not postgres and any('FTS5' in row[0].upper() for row in db.execute('PRAGMA compile_options'))
        books_fts_rows = 0
        books_indexed = 0
        pg_outbox = None
        if postgres:
            from ..services.vector_outbox import cached_outbox_stats
            books_indexed = int(indexed_query.fetchone()[0])
            books_fts_rows = books_indexed
            pg_outbox = cached_outbox_stats(state.store, db=db)
        elif fts5_available:
            try:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='books_fts'").fetchone():
                    books_fts_rows = int(db.execute('SELECT count(*) FROM books_fts').fetchone()[0])
                    books_indexed = books_fts_rows
            except sqlite3.Error:
                books_fts_rows = 0
        try:
            schema_version = version_query.fetchone()[0] if postgres else int(db.execute('PRAGMA user_version').fetchone()[0])
        except (sqlite3.Error, TypeError, ValueError):
            schema_version = 0

        # Project monitoring aggregates (counts only; no reader PII or private chat content)
        book_stats = books_query.fetchone()
        books_total, books_published, books_print, books_digital, books_latest_checked = (
            int(book_stats[0]), int(book_stats[1]), int(book_stats[2]), int(book_stats[3]), book_stats[4],
        )
        books_marc = int(marc_query.fetchone()[0])

        knowledge_stats = knowledge_query.fetchone()
        knowledge_total, knowledge_published, pending = (
            int(knowledge_stats[0]), int(knowledge_stats[1]), int(knowledge_stats[2]),
        )
        waiting_entries = pending + _open_proposals(db)
        review = _review_rows(review_query)
        knowledge_statuses = {row[0]: int(row[1]) for row in statuses_query}

        conversations_total = int(conversations_query.fetchone()[0])
        msg_stats = messages_query.fetchone()
        (
            messages_total,
            assistant_messages,
            messages_24h,
            messages_7d,
            resolved_messages,
            unresolved_messages,
            fallback_messages,
            answered_messages,
            cited_messages,
        ) = (int(msg_stats[i]) for i in range(9))
        resolution_rate_pct = round((resolved_messages / assistant_messages) * 100.0, 1) if assistant_messages else None
        fallback_rate_pct = round((fallback_messages / assistant_messages) * 100.0, 1) if assistant_messages else None
        citation_rate_pct = round((cited_messages / answered_messages) * 100.0, 1) if answered_messages else None
        trend_days = [(today_utc - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
        trend_by_day = {
            row[0]: {'total': int(row[1]), 'resolved': int(row[2]), 'unresolved': int(row[3]), 'caveated': int(row[4])}
            for row in trend_query
        }
        daily_trend = [
            {
                'date': day,
                'total': trend_by_day.get(day, {}).get('total', 0),
                'resolved': trend_by_day.get(day, {}).get('resolved', 0),
                'unresolved': trend_by_day.get(day, {}).get('unresolved', 0),
                # Answered, with a note to check at the desk. Part of 'unresolved'.
                'caveated': trend_by_day.get(day, {}).get('caveated', 0),
            }
            for day in trend_days
        ]
        previous = [stats for day, stats in trend_by_day.items() if day < trend_days[0]]
        def period_stats(days):
            total = sum(day['total'] for day in days)
            resolved = sum(day['resolved'] for day in days)
            return {'total': total, 'resolved': resolved, 'rate': round(100 * resolved / total, 1) if total else None}

        weekly_quality = {'current': period_stats(daily_trend), 'previous': period_stats(previous)}
        by_mode = {row[0]: int(row[1]) for row in modes_query}
        by_status = {row[0]: int(row[1]) for row in outcomes_query}
        open_gaps = int(gaps_query.fetchone()[0])
        fb_stats = feedback_query.fetchone()
        feedback_total, feedback_positive, feedback_negative = (
            int(fb_stats[0]), int(fb_stats[1]), int(fb_stats[2]),
        )

        user_stats = users_query.fetchone()
        users_total, users_active, admins_count, librarians_count = (
            int(user_stats[0]), int(user_stats[1]), int(user_stats[2]), int(user_stats[3]),
        )
        active_sessions = int(sessions_query.fetchone()[0])
        job_stats = jobs_query.fetchone()
        jobs_total, jobs_running, jobs_failed = int(job_stats[0]), int(job_stats[1]), int(job_stats[2])
        schedules_count = int(schedules_query.fetchone()[0])
        renewal_stats = renewals_query.fetchone()
        renewals_total, renewals_pending = int(renewal_stats[0]), int(renewal_stats[1])
        circ_stats = circulation_query.fetchone()
        circulation_reserved, circulation_checked_out, circulation_overdue = (
            int(circ_stats[0]), int(circ_stats[1]), int(circ_stats[2]),
        )
        demand = [dict(row) for row in demand_query]
        # Channel probes are read-only. Reuse the authorized dashboard connection.
        channels = channel_readiness(lambda: nullcontext(db))
        store = state.store
        if postgres:
            database_info = {
                **store.status(db=db),
                'schema_version': schema_version,
                'fts_available': True,
                'search_engine': 'PostgreSQL FTS + GIN + pg_trgm',
                'indexed_books': books_indexed,
                'outbox': pg_outbox,
            }
        else:
            database_info = {
                'engine': 'sqlite',
                'healthy': True,
                'schema_version': schema_version,
                'fts_available': fts5_available,
                'search_engine': 'SQLite FTS5',
                'indexed_books': books_indexed,
            }
        counts = {
            'users': users_total,
            'conversations': conversations_total,
            'messages': messages_total,
            'knowledge': knowledge_total,
            'feedback': feedback_total,
            'books': books_total,
        }

    metrics = getattr(state, 'metrics', None)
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
    settings = state.settings
    warmup_state = dict(getattr(state, 'llm_warmup', {'enabled': False, 'status': 'disabled'}))
    return {
        'counts': counts,
        'drafts': waiting_entries,
        'database': database_info,
        'retrieval': _retrieval_snapshot(state),
        'vectors': state.vectors.status(),
        'llm': {
            'provider': provider_name(),
            'model': os.getenv('LLM_MODEL', 'qwen3:1.7b'),
            'configured': provider_name() != 'none',
            'degraded': circuit['degraded'],
            'degraded_reason': circuit['reason'],
            'warmup': warmup_state,
        },
        'speech': {'configured': speech_configured(settings.data_dir, settings.tts_model_dir)},
        'ocr': ocr_status(),
        'circulation': {
            'enabled': bool(settings.circulation),
            'opac_sync': bool(settings.circulation_opac_sync),
            'reserved': circulation_reserved,
            'checked_out': circulation_checked_out,
            'overdue': circulation_overdue,
        },
        'demo_reservations': bool(settings.demo_reservations),
        'library': {'configured': bool(os.getenv('LIBRARY_LOANS_URL') and os.getenv('LIBRARY_RENEW_URL'))},
        'channels': channels,
        'audit': audit_rows,
        'ha': (
            {
                **state.store.status(),
                'cluster_id': str(getattr(state.store, 'cluster', '') or ''),
                'direct_postgres': False,
            }
            if hasattr(state.store, 'cluster')
            else {
                'node': getattr(state.store, 'node', None) or getattr(state, 'node', None),
                'cluster_id': str(getattr(state.store, 'cluster_id', '') or ''),
                'direct_postgres': postgres,
            }
        ),
        'runtime': {
            **runtime_stats,
            'chat': state.chat_metrics.snapshot(),
            'catalog_warmup': getattr(state, 'catalog_warmup', 'disabled'),
            'resources': resource_snapshot(settings.data_dir),
            'fts5_available': fts5_available,
            'books_fts_rows': books_fts_rows,
            'schema_version': schema_version,
        },
        'overview': {
            'reader_demand': demand,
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
                'review': review,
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
                'cited_messages': cited_messages,
                'citation_rate_pct': citation_rate_pct,
                'daily_trend': daily_trend,
                'weekly_quality': weekly_quality,
                'by_mode': by_mode,
                'by_status': by_status,
                'feedback_positive': feedback_positive,
                'feedback_negative': feedback_negative,
            },
            'operations': {
                'users_total': counts['users'],
                'users_active': users_active,
                'admins_count': admins_count,
                'librarians_count': librarians_count,
                'active_sessions': active_sessions,
                'jobs_total': jobs_total,
                'jobs_running': jobs_running,
                'jobs_failed': jobs_failed,
                'schedules_count': schedules_count,
                'renewals_total': renewals_total,
                'renewals_pending': renewals_pending,
                'circulation_reserved': circulation_reserved,
                'circulation_checked_out': circulation_checked_out,
                'circulation_overdue': circulation_overdue,
            },
            'expiring': expiring_report['summary'],
        },
    }


def _build_audit_query(
    *,
    q: str = '',
    category: str = 'all',
    actor_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    postgres: bool = False,
) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    if category in _AUDIT_CATEGORY_SQL:
        clauses.append(_AUDIT_CATEGORY_SQL[category])
    if actor_id is not None:
        clauses.append('a.actor_id=?')
        params.append(actor_id)
    if date_from is not None:
        clauses.append('a.created_at >= ?')
        params.append(f'{date_from.isoformat()}T00:00:00Z' if postgres else date_from.isoformat())
    if date_to is not None:
        next_day = (date_to + timedelta(days=1)).isoformat()
        clauses.append('a.created_at < ?')
        params.append(f'{next_day}T00:00:00Z' if postgres else next_day)
    needle = q.strip()
    if needle:
        clause, values = containing(needle, ('a.action', 'a.target', "coalesce(u.name,'')", "coalesce(u.email,'')"), postgres=postgres)
        clauses.append(clause)
        params.extend(values)
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return where, params


@router.get('/audit', dependencies=[Depends(require_admin)])
def list_audit_logs(
    request: Request,
    user: AdminUser,
    q: Annotated[str, Query(max_length=200)] = '',
    category: Literal['all', 'knowledge', 'book', 'schedule', 'user', 'circulation', 'gap', 'crawl', 'renewal', 'sync', 'system'] = 'all',
    actor_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    base = 'FROM audit a LEFT JOIN users u ON u.id=a.actor_id'
    with admin_database(request, user) as db:
        where, params = _build_audit_query(
            q=q, category=category, actor_id=actor_id, date_from=date_from, date_to=date_to,
            postgres=getattr(db, 'postgres', False),
        )
        total = int(db.execute(f'SELECT count(*) {base}{where}', tuple(params)).fetchone()[0])
        clamped_page = min(page, max(1, (total + page_size - 1) // page_size))
        rows = [
            dict(r)
            for r in db.execute(
                f'SELECT a.id, a.actor_id, u.name AS actor_name, u.role AS actor_role, a.action, a.target, a.created_at '
                f'{base}{where} ORDER BY a.id DESC LIMIT ? OFFSET ?',
                (*params, page_size, (clamped_page - 1) * page_size),
            )
        ]
        actors = [
            dict(r)
            for r in db.execute(
                'SELECT DISTINCT u.id, u.name, u.role FROM audit a '
                'INNER JOIN users u ON u.id=a.actor_id ORDER BY u.name ASC'
            )
        ]
    return {'items': rows, 'total': total, 'page': clamped_page, 'page_size': page_size, 'actors': actors}


@router.get('/audit/export', dependencies=[Depends(require_admin)])
def export_audit_csv(
    request: Request,
    user: AdminUser,
    q: Annotated[str, Query(max_length=200)] = '',
    category: Literal['all', 'knowledge', 'book', 'schedule', 'user', 'circulation', 'gap', 'crawl', 'renewal', 'sync', 'system'] = 'all',
    actor_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    base = 'FROM audit a LEFT JOIN users u ON u.id=a.actor_id'
    with admin_database(request, user) as db:
        where, params = _build_audit_query(
            q=q, category=category, actor_id=actor_id, date_from=date_from, date_to=date_to,
            postgres=getattr(db, 'postgres', False),
        )
        rows = db.execute(
            f'SELECT a.id, a.created_at, a.actor_id, u.name AS actor_name, u.role AS actor_role, a.action, a.target '
            f'{base}{where} ORDER BY a.id DESC LIMIT 5000',
            tuple(params),
        ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['ID', 'ThoiGian', 'MaCanBo', 'TenCanBo', 'VaiTro', 'ThaoTac', 'DoiTuong'])
    for r in rows:
        writer.writerow([
            r['id'],
            _csv_safe(r['created_at']),
            r['actor_id'] or '',
            _csv_safe(r['actor_name'] or ''),
            _csv_safe(r['actor_role'] or ''),
            _csv_safe(r['action']),
            _csv_safe(r['target']),
        ])
    stamp = today().isoformat()
    return Response(
        content=('\ufeff' + buf.getvalue()).encode('utf-8'),
        media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="uth-nhat-ky-kiem-duyet-{stamp}.csv"'},
    )


@router.post('/backup', dependencies=[Depends(require_admin)])
def download_database_backup(request: Request, user: AdminUser):
    """Produce a consistent online SQLite backup with active sessions stripped."""
    stamp = today().isoformat()
    with tempfile.NamedTemporaryFile(prefix='uth-backup-', suffix='.sqlite3', delete=False) as tmp_handle:
        tmp_path = FilePath(tmp_handle.name)
    try:
        with closing(sqlite3.connect(str(tmp_path))) as destination:
            with admin_database(request, user) as source:
                if getattr(source, 'postgres', False):
                    raise HTTPException(409, 'Dùng pg_dump để sao lưu PostgreSQL.')
                source.backup(destination)
            destination.execute("DROP TABLE IF EXISTS _ha_cursor")
            # Switch off WAL, delete live session token hashes, channel OAuth secrets, and OTP challenges before VACUUM.
            destination.execute('PRAGMA journal_mode=DELETE')
            destination.execute('DELETE FROM sessions')
            destination.execute('DELETE FROM channel_tokens')
            destination.execute('UPDATE study_mail SET challenge=NULL, issued=0, attempts=0')
            destination.execute('DELETE FROM password_resets')
            # Include the event in the exported snapshot. The live database
            # records it once the snapshot file is verified ready to stream.
            audit(destination, user['id'], 'system.backup', stamp)
            destination.commit()
            destination.execute('VACUUM')
        size_bytes = tmp_path.stat().st_size
    except BaseException:
        for suffix in ('', '-wal', '-shm'):
            with suppress(OSError):
                FilePath(str(tmp_path) + suffix).unlink()
        raise
    with admin_database(request, user, write=True) as db:
        audit(db, user['id'], 'system.backup', stamp)

    def _stream_backup():
        try:
            with tmp_path.open('rb') as handle:
                while chunk := handle.read(65536):
                    yield chunk
        finally:
            for suffix in ('', '-wal', '-shm'):
                with suppress(OSError):
                    FilePath(str(tmp_path) + suffix).unlink()

    return StreamingResponse(
        _stream_backup(),
        media_type='application/x-sqlite3',
        headers={
            'Content-Disposition': f'attachment; filename="uth-library-backup-{stamp}.sqlite3"',
            'Content-Length': str(size_bytes),
        },
    )


@router.get('/sync', dependencies=[Depends(require_admin)])
def sync_overview(request: Request, user: AdminUser):
    with admin_database(request, user) as db:
        return get_sync_overview(db, request.app.state.settings, getattr(request.app.state, 'sync_manager', None))


class DSpaceReconcileInput(BaseModel):
    apply: bool = False
    publish_new: bool = False
    confirm_withdrawals: bool = False


@router.post('/sync/dspace/reconcile', dependencies=[Depends(require_admin)])
def sync_dspace_reconcile(body: DSpaceReconcileInput, request: Request, user: AdminUser):
    with admin_database(request, user, write=body.apply):
        pass
    try:
        report = reconcile_dspace_catalog(
            request.app.state.db,
            request.app.state.settings,
            apply=body.apply,
            publish_new=body.publish_new,
            confirm_withdrawals=body.confirm_withdrawals,
            actor_id=user['id'],
        )
    except SyncOperationError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    if body.apply:
        request.app.state.vectors.invalidate_books()
    return report


class DSpaceCollectInput(BaseModel):
    refresh: Literal['lastmod', 'resume'] = 'lastmod'
    limit: Annotated[int | None, Field(strict=True, ge=1, le=500)] = None


@router.post('/sync/dspace/collect', status_code=202, dependencies=[Depends(require_admin)])
def sync_dspace_collect(body: DSpaceCollectInput, request: Request, user: AdminUser):
    with admin_database(request, user, write=True):
        pass
    manager = getattr(request.app.state, 'sync_manager', None)
    if manager is None:
        raise HTTPException(503, 'Dịch vụ đồng bộ nền chưa sẵn sàng.')
    try:
        return manager.start_dspace_collect(
            request.app.state,
            actor_id=user['id'],
            refresh=body.refresh,
            limit=body.limit,
        )
    except SyncOperationError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None


class OpacPackImportInput(BaseModel):
    pack: str = Field(min_length=1, max_length=80)
    apply: bool = False
    publish: bool = False


@router.post('/sync/opac/import', dependencies=[Depends(require_admin)])
def sync_opac_import(body: OpacPackImportInput, request: Request, user: AdminUser):
    with admin_database(request, user, write=body.apply):
        pass
    try:
        report = import_opac_pack(
            request.app.state.db,
            request.app.state.settings,
            pack_name=body.pack,
            apply=body.apply,
            publish=body.publish,
            actor_id=user['id'],
        )
    except SyncOperationError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    if body.apply and report.get('imported'):
        request.app.state.vectors.invalidate_books()
    return report


@router.post('/sync/opac/cache-clear', dependencies=[Depends(require_admin)])
def sync_opac_cache_clear(request: Request, user: AdminUser):
    with admin_database(request, user, write=True) as db:
        cleared = opac_availability.clear_cache()
        audit(db, user['id'], 'sync.opac.cache_clear', f'cleared={cleared}')
    return {'ok': True, 'cleared': cleared}


@router.get('/users', dependencies=[Depends(require_admin)])
def users(
    request: Request,
    user: AdminUser,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    q: Annotated[str, Query(max_length=200)] = '',
    role: Literal['all', 'admin', 'librarian', 'reader'] = 'all',
    active: Literal['all', 'active', 'inactive'] = 'all',
):
    select_cols = (
        'SELECT u.id, u.email, u.name, u.role, u.active, u.created_at, '
        'coalesce(s.cnt, 0) AS active_sessions, coalesce(l.cnt, 0) AS active_loans '
    )
    from_joins = (
        'FROM users u '
        "LEFT JOIN (SELECT user_id, count(*) AS cnt FROM sessions WHERE expires_at > CAST(strftime('%s','now') AS INTEGER) GROUP BY user_id) s ON s.user_id=u.id "
        "LEFT JOIN (SELECT user_id, count(*) AS cnt FROM catalog_loans WHERE status IN ('reserved','checked_out') GROUP BY user_id) l ON l.user_id=u.id"
    )
    clauses: list[str] = []
    params: list = []
    if role != 'all':
        clauses.append('u.role=?')
        params.append(role)
    if active != 'all':
        clauses.append('u.active=?')
        params.append(active == 'active')
    needle = q.strip()
    if needle:
        if needle.startswith('#') and needle[1:].isdigit():
            clauses.append('u.id=?')
            params.append(int(needle[1:]))
        else:
            clause, values = containing(needle, ('u.name', 'u.email'), postgres=getattr(request.app.state.store, 'postgres', False))
            clauses.append(clause)
            params.extend(values)
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    with admin_database(request, user) as db:
        if page is None:
            return [
                dict(x)
                for x in db.execute(f'{select_cols}{from_joins}{where} ORDER BY u.id', tuple(params))
            ]
        total = int(db.execute(f'SELECT count(*) FROM users u{where}', tuple(params)).fetchone()[0])
        clamped_page = min(page, max(1, (total + page_size - 1) // page_size))
        rows = [
            dict(x)
            for x in db.execute(
                f'{select_cols}{from_joins}{where} ORDER BY u.id LIMIT ? OFFSET ?',
                (*params, page_size, (clamped_page - 1) * page_size),
            )
        ]
        summary_row = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE role='admin'), count(*) FILTER (WHERE role='librarian'), "
            "count(*) FILTER (WHERE role='reader'), count(*) FILTER (WHERE active=TRUE), "
            "count(*) FILTER (WHERE active=FALSE), count(*) FILTER (WHERE role='reader' AND active=FALSE) FROM users"
        ).fetchone()
        summary = {
            'total': int(summary_row[0]),
            'admin': int(summary_row[1]),
            'librarian': int(summary_row[2]),
            'reader': int(summary_row[3]),
            'active': int(summary_row[4]),
            'inactive': int(summary_row[5]),
            'locked_readers': int(summary_row[6]),
        }
        return {'items': rows, 'total': total, 'page': clamped_page, 'page_size': page_size, 'summary': summary}


class AdminCreateUser(Registration):
    role: Literal['reader', 'librarian', 'admin'] = 'librarian'


@router.post('/users', status_code=201, dependencies=[Depends(require_admin)])
def create_user(body: AdminCreateUser, request: Request, user: AdminUser):
    hashed = password_hash.hash(body.password)
    try:
        with admin_database(request, user, write=True) as db:
            row_id = db.execute(
                'INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,?) RETURNING id',
                (body.email, body.name, hashed, body.role),
            ).fetchone()[0]
            audit(db, user['id'], 'user.create', f'{row_id}:{body.role}')
            created = dict(
                db.execute(
                    'SELECT id, email, name, role, active, created_at FROM users WHERE id=?',
                    (row_id,),
                ).fetchone()
            )
    except (sqlite3.IntegrityError, UniqueViolation):
        raise HTTPException(409, 'Email này đã được đăng ký trong hệ thống.') from None
    return {**created, 'active_sessions': 0, 'active_loans': 0}


class UserUpdate(BaseModel):
    active: bool | None = None
    role: Literal['reader', 'librarian', 'admin'] | None = None

    @model_validator(mode='after')
    def require_any_change(self):
        if self.active is None and self.role is None:
            raise ValueError('Cần cung cấp trạng thái hoạt động hoặc vai trò cần cập nhật.')
        return self


@router.patch('/users/{user_id}', dependencies=[Depends(require_admin)])
def user_state(
    user_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: UserUpdate,
    request: Request,
    user: AdminUser,
):
    with admin_database(request, user, write=True) as db:
        if user_id == user['id']:
            raise HTTPException(409, 'Không thể tự khóa hoặc đổi vai trò tài khoản quản trị của chính mình.')
        lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
        target = db.execute('SELECT id, email, name, role, active, created_at FROM users WHERE id=?' + lock, (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, 'Không tìm thấy người dùng.')
        next_active = bool(target['active']) if body.active is None else bool(body.active)
        next_role = target['role'] if body.role is None else body.role
        losing_admin = (
            target['role'] == 'admin'
            and bool(target['active'])
            and (next_role != 'admin' or not next_active)
        )
        if losing_admin:
            active_admins = int(
                db.execute("SELECT count(*) FROM users WHERE role='admin' AND active=TRUE").fetchone()[0]
            )
            if active_admins <= 1:
                raise HTTPException(409, 'Hệ thống phải giữ ít nhất một quản trị viên đang hoạt động.')
        db.execute('UPDATE users SET active=?, role=? WHERE id=?', (next_active, next_role, user_id))
        role_changed = next_role != target['role']
        if not next_active or role_changed:
            db.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
            db.execute('DELETE FROM password_resets WHERE user_id=?', (user_id,))
        if body.active is not None and bool(body.active) != bool(target['active']):
            audit(db, user['id'], 'user.active', f'{user_id}:{"active" if next_active else "locked"}')
        if role_changed:
            audit(db, user['id'], 'user.role', f'{user_id}:{target["role"]}->{next_role}')
        updated = dict(
            db.execute('SELECT id, email, name, role, active, created_at FROM users WHERE id=?', (user_id,)).fetchone()
        )
    return {'ok': True, 'user': updated}


@router.post('/users/{user_id}/reset-code', dependencies=[Depends(require_admin)])
def user_reset_code(
    user_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    request: Request,
    user: AdminUser,
):
    """One-time code for someone who proved at the desk that the account is theirs. Staff never see a password."""
    with admin_database(request, user, write=True) as db:
        if user_id == user['id']:
            raise HTTPException(409, 'Hãy đổi mật khẩu của chính bạn trong mục Tài khoản.')
        lock = ' FOR NO KEY UPDATE' if getattr(db, 'postgres', False) else ''
        target = db.execute('SELECT active FROM users WHERE id=?' + lock, (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, 'Không tìm thấy người dùng.')
        if not target['active']:
            raise HTTPException(409, 'Tài khoản đang bị khóa. Hãy mở khóa trước khi cấp mã.')
        code = issue_reset_code(db, user_id)
        audit(db, user['id'], 'user.reset_code', str(user_id))
    return {'code': code, 'expires_in_minutes': RESET_CODE_MINUTES}


Weekday = Annotated[int, Field(strict=True, ge=0, le=6)]


class ScheduleFields(BaseModel):
    branch: str = Field(pattern='^[123]$')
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


class ScheduleInput(ScheduleFields):
    weekday: Weekday


class ScheduleBulkInput(ScheduleFields):
    weekdays: list[Weekday] = Field(min_length=1, max_length=7)


def re_time(value):
    return bool(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value))


@router.get('/schedules')
def schedules(request: Request, user: StaffUser):
    with staff_database(request, user) as db:
        return [dict(x) for x in db.execute('SELECT * FROM schedules ORDER BY branch,weekday,valid_from')]


def _insert_schedule(db, values):
    columns = ','.join(values)
    placeholders = ','.join('?' for _ in values)
    row_id = db.execute(
        f'INSERT INTO schedules({columns}) VALUES ({placeholders}) RETURNING id',
        tuple(values.values()),
    ).fetchone()[0]
    return dict(db.execute('SELECT * FROM schedules WHERE id=?', (row_id,)).fetchone())


@router.post('/schedules', status_code=201)
def add_schedule(body: ScheduleInput, request: Request, user: StaffUser):
    values = body.model_dump(mode='json')
    with staff_database(request, user, write=True) as db:
        created = _insert_schedule(db, values)
        audit(db, user['id'], 'schedule.create', created['id'])
        return created


@router.post('/schedules/bulk', status_code=201)
def add_schedules_bulk(body: ScheduleBulkInput, request: Request, user: StaffUser):
    unique_days = sorted(set(body.weekdays))
    base = body.model_dump(mode='json', exclude={'weekdays'})
    with staff_database(request, user, write=True) as db:
        created = [_insert_schedule(db, {**base, 'weekday': day}) for day in unique_days]
        audit(db, user['id'], 'schedule.bulk.create', f'branch={body.branch}:days={len(created)}')
    return {'created': len(created), 'items': created}


@router.put('/schedules/{row_id}')
def update_schedule(
    row_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: ScheduleInput,
    request: Request,
    user: StaffUser,
):
    values = body.model_dump(mode='json')
    with staff_database(request, user, write=True) as db:
        if not db.execute('SELECT id FROM schedules WHERE id=?', (row_id,)).fetchone():
            raise HTTPException(404, 'Không tìm thấy lịch.')
        db.execute(
            f"UPDATE schedules SET {','.join(k + '=?' for k in values)} WHERE id=?",
            (*values.values(), row_id),
        )
        audit(db, user['id'], 'schedule.update', row_id)
        return dict(db.execute('SELECT * FROM schedules WHERE id=?', (row_id,)).fetchone())


@router.delete('/schedules/{row_id}')
def delete_schedule(row_id: Annotated[int, Path(gt=0, le=9223372036854775807)], request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        if not db.execute('DELETE FROM schedules WHERE id=?', (row_id,)).rowcount:
            raise HTTPException(404, 'Không tìm thấy lịch.')
        audit(db, user['id'], 'schedule.delete', row_id)
    return {'ok': True}


@router.get('/renewals')
def renewal_states(
    request: Request,
    user: StaffUser,
    page: Annotated[int | None, Query(ge=1)] = None,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    state: Literal['all', 'pending', 'completed'] = 'all',
    q: Annotated[str, Query(max_length=200)] = '',
):
    clauses: list[str] = []
    params: list = []
    if state == 'pending':
        clauses.append("state IN ('pending','uncertain')")
    elif state == 'completed':
        clauses.append("state NOT IN ('pending','uncertain')")
    needle = q.strip()
    if needle:
        if needle.startswith('#') and needle[1:].isdigit():
            clauses.append('user_id=?')
            params.append(int(needle[1:]))
        else:
            clause, values = containing(needle, ('idempotency_key', 'CAST(loan_id AS TEXT)'), postgres=getattr(request.app.state.store, 'postgres', False))
            clauses.append(clause)
            params.extend(values)
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    with staff_database(request, user) as db:
        order = 'issued_order' if getattr(db, 'postgres', False) else 'rowid'
        if page is None:
            rows = [
                dict(r)
                for r in db.execute(
                    f'SELECT idempotency_key,user_id,loan_id,state,result FROM renewals{where} ORDER BY {order} DESC LIMIT 500',
                    tuple(params),
                )
            ]
            for row in rows:
                row['result'] = json.loads(row['result']) if row['result'] else None
            return rows
        total = int(db.execute(f'SELECT count(*) FROM renewals{where}', tuple(params)).fetchone()[0])
        clamped_page = min(page, max(1, (total + page_size - 1) // page_size))
        rows = [
            dict(r)
            for r in db.execute(
                f'SELECT idempotency_key,user_id,loan_id,state,result FROM renewals{where} ORDER BY {order} DESC LIMIT ? OFFSET ?',
                (*params, page_size, (clamped_page - 1) * page_size),
            )
        ]
        summary_row = db.execute(
            "SELECT count(*), count(*) FILTER (WHERE state IN ('pending','uncertain')) FROM renewals"
        ).fetchone()
    for row in rows:
        row['result'] = json.loads(row['result']) if row['result'] else None
    all_total = int(summary_row[0])
    pending_total = int(summary_row[1])
    return {
        'items': rows,
        'total': total,
        'page': clamped_page,
        'page_size': page_size,
        'summary': {'total': all_total, 'pending': pending_total, 'completed': all_total - pending_total},
    }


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
    user: StaffUser,
):
    with staff_database(request, user, write=True) as db:
        lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
        row = db.execute('SELECT * FROM renewals WHERE idempotency_key=?' + lock, (key,)).fetchone()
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


JobId = Annotated[str, Path(pattern=r'^[0-9a-f]{32}$')]
PdfPosition = Annotated[int, Path(ge=0, le=9)]


@router.get('/import-jobs')
def preview_jobs(request: Request, user: StaffUser, target: Literal['knowledge', 'books']):
    with staff_database(request, user):
        pass
    return request.app.state.import_queue.list_jobs(preview_owner(user), target)


@router.get('/import-jobs/{job_id}')
def preview_result(job_id: JobId, request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    preview = request.app.state.import_queue.access(preview_owner(user), job_id)
    if preview['target'] == 'books':
        with staff_database(request, user) as db:
            return editorial.book_preview(db, preview)
    # Another import may have completed while this preview was waiting for review.
    urls = {item['data']['source_url'] for item in preview['items'] if item['data']['source_url']}
    if not urls:
        return preview
    placeholders = ','.join('?' for _ in urls)
    query = 'SELECT question, source_url FROM knowledge'
    with staff_database(request, user) as db:
        existing = {knowledge_key(*row) for row in db.execute(f'{query} WHERE source_url IN ({placeholders})', tuple(urls))}
    items = []
    seen = set()
    for item in preview['items']:
        data = item['data']
        key = knowledge_key(data['question'], data['source_url'])
        items.append({**item, 'duplicate': (key in existing or key in seen) and item['valid'],
                      'already_saved': key in existing and item['valid']})
        if item['valid']:
            seen.add(key)
    summary = {**preview['summary'], 'duplicates': sum(item['duplicate'] for item in items)}
    return {**preview, 'items': items, 'summary': summary}


@router.get('/import-jobs/{job_id}/pdf/{position}')
def original_pdf(job_id: JobId, position: PdfPosition, request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    raw = request.app.state.import_queue.access(preview_owner(user), job_id, pdf=position)
    return Response(raw, media_type='application/pdf', headers={'Cache-Control': 'no-store'})


@router.delete('/import-jobs/{job_id}')
def discard_preview(job_id: JobId, request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    return request.app.state.import_queue.access(preview_owner(user), job_id, remove=True)


@router.get('/imports')
def list_imports(request: Request, user: StaffUser, offset: int = Query(0, ge=0, le=1000000)):
    with staff_database(request, user) as db:
        return [dict(row) for row in db.execute(
            'SELECT b.id,b.target,b.count,b.created_at,b.undone,u.name AS actor FROM import_batches b '
            'LEFT JOIN users u ON u.id=b.actor WHERE ? OR b.actor=? ORDER BY b.id DESC LIMIT 20 OFFSET ?',
            (user['role'] == 'admin', user['id'], offset))]


@router.post('/imports/{batch_id}/undo')
def undo_import(batch_id: RecordId, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        target = editorial.undo_batch(db, batch_id, user)
        audit(db, user['id'], 'book.undo' if target == 'books' else 'knowledge.undo', batch_id)
    vectors = request.app.state.vectors
    if target == 'books':
        vectors.invalidate_books()
    else:
        vectors.invalidate('knowledge')
    return {'ok': True}


class ReviewAction(BaseModel):
    action: Literal['submit', 'approve', 'return', 'withdraw']
    note: str = Field(default='', max_length=500)


def _reviewed_row(db, row_id):
    lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
    row = db.execute('SELECT * FROM knowledge WHERE id=?' + lock, (row_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Không tìm thấy tri thức.')
    return row, db.execute('SELECT * FROM knowledge_review WHERE knowledge_id=?', (row_id,)).fetchone()


def _is_pending(review):
    return bool(review and review['state'] == 'pending')


def _submit(db, user, row, review=None):
    if row['published'] or _is_pending(review):
        raise HTTPException(409, 'Chỉ gửi duyệt bản nháp chưa chờ duyệt.')
    db.execute("INSERT INTO knowledge_review(knowledge_id,state,submitter) VALUES(?,'pending',?) ON CONFLICT(knowledge_id) DO UPDATE SET state='pending',submitter=excluded.submitter,note=''",
               (row['id'], user['id']))


def _approve(db, user, row, review):
    if not _is_pending(review):
        raise HTTPException(409, 'Mục này không còn chờ duyệt.')
    if review['submitter'] == user['id']:
        raise HTTPException(403, 'Cần quản trị viên khác duyệt mục bạn đã gửi.')
    proposed = editorial.proposed_entry(db, review['note'])
    valid_until = row['valid_until'] if proposed is None else proposed.valid_until and proposed.valid_until.isoformat()
    if valid_until and valid_until < today().isoformat():
        raise HTTPException(409, 'Nội dung đã hết hiệu lực. Hãy trả lại để cập nhật.')
    if proposed is None:
        _require_publishable([row])
    editorial.snapshot(db, user['id'], row)
    if proposed is None:
        db.execute("UPDATE knowledge SET published=TRUE,updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (row['id'],))
    else:
        insert_knowledge(db, proposed, row['id'])
    db.execute('DELETE FROM knowledge_review WHERE knowledge_id=?', (row['id'],))


@router.post('/knowledge/{row_id}/review')
def review_knowledge(row_id: RecordId, body: ReviewAction, request: Request, user: StaffUser):
    closed = 0
    with staff_database(request, user, write=True) as db:
        row, review = _reviewed_row(db, row_id)
        if body.action == 'submit':
            _submit(db, user, row, review)
        elif body.action == 'withdraw':
            if not _is_pending(review):
                raise HTTPException(409, 'Mục này không còn chờ duyệt.')
            if review['submitter'] != user['id']:
                raise HTTPException(403, 'Chỉ người đã gửi mới rút lại được.')
            db.execute('DELETE FROM knowledge_review WHERE knowledge_id=?', (row_id,))
        else:
            if user['role'] != 'admin':
                raise HTTPException(403, 'Chỉ quản trị viên được kiểm duyệt.')
            if not _is_pending(review):
                raise HTTPException(409, 'Mục này không còn chờ duyệt.')
            if body.action == 'return':
                if not body.note.strip():
                    raise HTTPException(422, 'Vui lòng ghi lý do trả lại.')
                db.execute("UPDATE knowledge_review SET state='returned',note=? WHERE knowledge_id=?",
                           (editorial.returned_note(review['note'], body.note.strip()), row_id))
            else:
                _approve(db, user, row, review)
                closed = _publish_result(db, user, [row_id])
        audit(db, user['id'], 'knowledge.' + body.action, row_id)
    if body.action == 'approve':
        request.app.state.vectors.invalidate('knowledge')
    return {'ok': True, 'closed_gaps': closed}


@router.get('/knowledge/{row_id}/versions')
def list_versions(row_id: RecordId, request: Request, user: StaffUser, offset: int = Query(0, ge=0, le=1000000)):
    with staff_database(request, user) as db:
        return [{**dict(row), 'snapshot': json.loads(row['snapshot'])} for row in db.execute(
            'SELECT v.id,v.created_at,v.snapshot,u.name AS actor FROM knowledge_versions v '
            'LEFT JOIN users u ON u.id=v.actor WHERE knowledge_id=? ORDER BY v.id DESC LIMIT 20 OFFSET ?',
            (row_id, offset))]


@router.post('/knowledge/{row_id}/versions/{version_id}/restore')
def restore_version(row_id: RecordId, version_id: RecordId, request: Request, user: StaffUser):
    with staff_database(request, user, write=True) as db:
        current = editorial.require_editable(db, user, row_id)
        version = db.execute('SELECT snapshot FROM knowledge_versions WHERE knowledge_id=? AND id=?',
                             (row_id, version_id)).fetchone()
        if not version:
            raise HTTPException(404, 'Không tìm thấy phiên bản.')
        editorial.snapshot(db, user['id'], current)
        body = KnowledgeInput.model_validate({**json.loads(version['snapshot']), 'published': False})
        insert_knowledge(db, body, row_id)
        db.execute('DELETE FROM knowledge_review WHERE knowledge_id=?', (row_id,))
        audit(db, user['id'], 'knowledge.restore', f'{row_id} / #{version_id}')
    request.app.state.vectors.invalidate('knowledge')
    return {'ok': True}


@router.get('/knowledge/similar')
def find_similar(request: Request, user: StaffUser):
    with staff_database(request, user) as db:
        rows = [dict(row) for row in db.execute('SELECT id,question,title FROM knowledge ORDER BY id DESC')]
    vectors = request.app.state.vectors
    semantic = vectors.model is not None
    try:
        embed_fn = vectors.embed_texts if semantic else None
        pairs = editorial.similar_questions(rows, None, embed_fn=embed_fn)
    except (RuntimeError, ValueError, OSError):
        semantic = False
        pairs = editorial.similar_questions(rows, None)
    return {'pairs': pairs, 'semantic': semantic, 'truncated': False, 'scanned': len(rows)}
