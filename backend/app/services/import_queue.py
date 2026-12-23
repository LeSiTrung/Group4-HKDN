"""Preview jobs for uploaded files, kept in PostgreSQL so they outlive a restart. Only explicit batch commits modify the catalog."""
import base64
import hashlib
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import PureWindowsPath
from time import time
from uuid import uuid4

from fastapi import HTTPException

from ..config import clamped_int
from ..database.errors import Conflict, Unavailable
from .document_import import (
    MAX_FILE_BYTES,
    MAX_FILES_PER_REQUEST,
    DocumentImportError,
    parse_uploaded_files,
)

TTL = 3600
logger = logging.getLogger(__name__)


def preview_owner(user):
    return hashlib.sha256(f"{user['id']}:{user['created_at']}:{user['email']}".encode()).hexdigest()


class ImportQueue:
    """Each job belongs to its uploader. A job whose worker died is taken over once its lease runs out."""

    def __init__(self, store):
        self.store = store
        self.worker = uuid4().hex
        self.pool = ThreadPoolExecutor(max_workers=clamped_int('IMPORT_WORKERS', 2, 1, 2),
                                       thread_name_prefix='import-preview')
        self.lock = threading.Lock()
        self.jobs = {}  # being parsed by this worker; the rest is in the database

    def _save(self, job, files, defaults=None):
        record = {
            k: job[k]
            for k in (
                'id',
                'owner',
                'target',
                'state',
                'files',
                'completed',
                'deadline',
                'preview',
                'error',
            )
            if k in job
        }
        record['defaults'] = defaults
        record['data'] = {i: base64.b64encode(raw).decode() for i, raw in files.items()}
        blob = json.dumps(record, ensure_ascii=False).encode()
        with self.store.transaction() as pg:
            if job['state'] == 'queued':
                pg.execute('SELECT pg_advisory_xact_lock(417206)')
                total, own = pg.execute(
                    'SELECT count(*),count(*) FILTER(WHERE owner=%s) FROM previews WHERE deadline>extract(epoch FROM now())',
                    (job['owner'],),
                ).fetchone()
                if total >= 24 or own >= 5:
                    raise HTTPException(429, 'Hàng đợi xem trước đã đầy.')
                pg.execute(
                    "INSERT INTO previews VALUES(%s,%s,%s,%s,%s,%s,now()+interval '90 seconds')",
                    (
                        job['id'],
                        job['owner'],
                        job['target'],
                        job['deadline'],
                        blob,
                        self.worker,
                    ),
                )
            else:
                pg.execute(
                    'UPDATE previews SET record=%s,deadline=%s,lease=NULL WHERE id=%s AND worker=%s',
                    (blob, job['deadline'], job['id'], self.worker),
                )

    def _remove(self, key):
        job = self.jobs.pop(key)
        if 'future' in job:
            job['future'].cancel()

    def submit(self, owner, files, **params):
        if not 1 <= len(files) <= MAX_FILES_PER_REQUEST or sum(len(f[1]) for f in files) > MAX_FILE_BYTES:
            raise HTTPException(422, 'Mỗi lô tối đa 10 tệp và 10 MiB.')
        files = [(PureWindowsPath(name).name, raw) for name, raw in files]
        if len({name for name, _ in files}) != len(files):
            raise HTTPException(422, 'Vui lòng đặt tên riêng cho từng tệp trước khi xử lý nền.')
        key = uuid4().hex
        job = {'id': key, 'owner': owner, 'target': params['target'], 'state': 'queued',
               'files': [name for name, _ in files], 'completed': 0, 'deadline': time() + TTL}
        job['pdfs'] = {i: raw for i, (name, raw) in enumerate(files) if name.lower().endswith('.pdf')}
        try:
            self._save(job, {i: raw for i, (_, raw) in enumerate(files)}, params.get('defaults'))
        except (OSError, Unavailable):
            raise HTTPException(503, 'Không thể lưu tác vụ nền. Hãy thử phân tích trực tiếp.') from None
        with self.lock:
            self.jobs[key] = job
            job['future'] = self.pool.submit(self._run, job, files, params)
        return {'id': key, 'state': 'queued'}

    def _run(self, job, files, params):
        def progress(completed):
            with self.lock:
                if job['id'] not in self.jobs:
                    raise InterruptedError
                job.update(state='running', completed=completed)
        try:
            result = parse_uploaded_files(files, **params, progress=progress)
            for item in result['items']:
                item['filePosition'] = job['files'].index(item['source_file'])
            final = {'state': 'ready', 'preview': result, 'completed': len(files)}
        except InterruptedError:
            return
        except DocumentImportError as exc:
            final = {'state': 'failed', 'error': str(exc)}
        except Exception as exc:  # noqa: BLE001 - isolate the failed preview from other jobs
            logger.warning('Preview failed: %s', type(exc).__name__)
            final = {'state': 'failed', 'error': 'Không thể đọc tệp. Kiểm tra định dạng rồi tải lại.'}
        with self.lock:
            if job['id'] not in self.jobs:
                return
            job.update(**final, deadline=time() + TTL)
            if job['state'] == 'failed':
                job['pdfs'].clear()
            snapshot = dict(job)
            pdfs = dict(job['pdfs'])
        try:
            self._save(snapshot, pdfs)
        except (OSError, Conflict, Unavailable) as exc:
            # The queued copy stays in the database: once its lease runs out, a worker parses it again.
            logger.warning('Could not persist completed preview %s', job['id'], extra={'error_type': type(exc).__name__})
        with self.lock:
            self.jobs.pop(job['id'], None)

    def recover(self):
        with self.lock:
            pending = [
                k
                for k, j in self.jobs.items()
                if j.get('future') and not j['future'].done()
            ]
        with self.store.transaction() as pg:
            pg.execute(
                "UPDATE previews SET lease=now()+interval '90 seconds' WHERE worker=%s AND lease IS NOT NULL AND id=ANY(%s)",
                (self.worker, pending),
            )
            jobs = pg.execute(
                """UPDATE previews SET worker=%s,lease=now()+interval '90 seconds'
                WHERE lease<now() AND deadline>extract(epoch FROM now()) RETURNING record""",
                (self.worker,),
            ).fetchall()
        decoded = []
        for (blob,) in jobs:
            try:
                job = json.loads(blob)
                if not isinstance(job, dict):
                    raise TypeError('Invalid preview payload')
                raw = job.pop('data')
                defaults = job.pop('defaults')
                if not isinstance(raw, dict) or not isinstance(job.get('files'), list):
                    raise TypeError('Invalid preview data')
                files = [
                    (name, base64.b64decode(raw[str(i)], validate=True))
                    for i, name in enumerate(job['files'])
                ]
                job['pdfs'] = {
                    i: data
                    for i, (name, data) in enumerate(files)
                    if name.lower().endswith('.pdf')
                }
                job_id = job['id']
                target = job['target']
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                logger.warning(
                    'preview_decode_failed',
                    extra={'error_type': type(exc).__name__},
                )
                continue
            decoded.append((job_id, job, files, target, defaults))
        if decoded:
            with self.lock:
                for job_id, job, files, target, defaults in decoded:
                    if job_id in self.jobs:
                        continue
                    self.jobs[job_id] = job
                    job['future'] = self.pool.submit(
                        self._run,
                        job,
                        files,
                        {'target': target, 'defaults': defaults},
                    )

    def list_jobs(self, owner, target):
        with self.store.transaction() as pg:
            rows = pg.execute(
                'SELECT record FROM previews WHERE owner=%s AND target=%s AND deadline>extract(epoch FROM now()) ORDER BY deadline DESC',
                (owner, target),
            )
            records = [json.loads(blob) for (blob,) in rows]
        with self.lock:
            progress = {key: {'state': job['state'], 'completed': job['completed']} for key, job in self.jobs.items()}
        return [
            {**{k: job[k] for k in ('id', 'files', 'state', 'completed', 'error', 'deadline') if k in job}, **progress.get(job['id'], {})}
            for job in records
        ]

    def access(self, owner, key, *, remove=False, pdf=None):
        condition = ' WHERE owner=%s AND id=%s AND deadline>extract(epoch FROM now())'
        sql = f'DELETE FROM previews{condition} RETURNING id' if remove else f'SELECT record FROM previews{condition}'
        with self.store.transaction() as pg:
            row = pg.execute(sql, (owner, key)).fetchone()
        if not row:
            raise HTTPException(404, 'Tác vụ không tồn tại hoặc đã hết hạn.')
        if remove:
            with self.lock:
                if key in self.jobs:
                    self._remove(key)
            return {'ok': True}
        job = json.loads(row[0])
        if job['state'] != 'ready':
            raise HTTPException(409, 'Chưa có kết quả xem trước.')
        if pdf is not None:
            if str(pdf) not in job['data']:
                raise HTTPException(404, 'Không có tệp PDF này.')
            return base64.b64decode(job['data'][str(pdf)])
        return job['preview']

    def close(self):
        with self.lock:
            self.jobs.clear()
        self.pool.shutdown(wait=True, cancel_futures=True)
