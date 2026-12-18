"""Bounded, single-process preview jobs. Only explicit batch commits modify the catalog."""
import base64
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import PureWindowsPath
from time import monotonic, time
from uuid import uuid4

from fastapi import HTTPException

from ..config import clamped_int
from .document_import import (
    MAX_FILE_BYTES,
    MAX_FILES_PER_REQUEST,
    DocumentImportError,
    parse_uploaded_files,
)

TTL = 3600


def preview_owner(user):
    return hashlib.sha256(f"{user['id']}:{user['created_at']}:{user['email']}".encode()).hexdigest()


class ImportQueue:
    _enforce_local_cap = True
    _keep_completed = True

    def __init__(self, directory=None):
        self.pool = ThreadPoolExecutor(max_workers=clamped_int('IMPORT_WORKERS', 2, 1, 2),
                                       thread_name_prefix='import-preview')
        self.lock = threading.Lock()
        self.jobs = {}
        self.timer = None
        self.directory = directory
        if directory is not None:
            directory.mkdir(mode=0o700, exist_ok=True)
            with self.lock:
                self._restore()
                if self.jobs:
                    self._schedule()

    def _save(self, job, files, defaults=None):
        if self.directory is None:
            return
        # A pending snapshot contains the inputs. A completed one keeps only
        # the preview and the PDFs needed for side-by-side review.
        record = {k: job[k] for k in ('id', 'owner', 'target', 'state', 'files', 'completed',
                                      'deadline', 'preview', 'error') if k in job}
        record['defaults'] = defaults
        record['data'] = {i: base64.b64encode(raw).decode('ascii') for i, raw in files.items()}
        path = self.directory / (job['id'] + '.json')
        temp = path.with_suffix('.part')
        try:
            with temp.open('x', encoding='utf8') as stream:
                json.dump(record, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    def _restore(self):
        for path in sorted(self.directory.iterdir(), key=lambda p: p.stat().st_mtime):
            if not re.fullmatch(r'[0-9a-f]{32}\.(json|part)', path.name):
                continue
            if path.suffix == '.part':
                path.unlink()
                continue
            try:
                job = json.loads(path.read_text(encoding='utf8'))
                remaining = job['deadline'] - time()
                if remaining <= 0 or job['id'] != path.stem:
                    path.unlink()
                    continue
                if job['target'] not in ('knowledge', 'books') or not job['owner'] or not job['files']:
                    raise ValueError('Invalid preview metadata')
                data = {int(i): base64.b64decode(raw, validate=True) for i, raw in job.pop('data').items()}
                job['pdfs'] = {i: raw for i, raw in data.items() if job['files'][i].lower().endswith('.pdf')}
                defaults = job.pop('defaults')
                if job['state'] == 'queued':
                    files = [(name, data[i]) for i, name in enumerate(job['files'])]
                    params = {'target': job['target'], 'defaults': defaults}
                    job['future'] = self.pool.submit(self._run, job, files, params)
                elif job['state'] in ('ready', 'failed'):
                    if job['state'] == 'ready' and not isinstance(job['preview']['items'], list):
                        raise ValueError('Invalid preview contents')
                    job['expires'] = monotonic() + remaining
                else:
                    raise ValueError('Unknown preview state')
                self.jobs[job['id']] = job
            except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                logging.getLogger(__name__).warning('Discarding invalid import preview %s', path.stem)
                path.unlink(missing_ok=True)

    def _remove(self, key):
        if self.directory is not None:
            (self.directory / (key + '.json')).unlink(missing_ok=True)
        job = self.jobs.pop(key)
        if 'future' in job:
            job['future'].cancel()

    def _sweep(self):
        with self.lock:
            self._expire()
            self.timer = None
            if self.jobs:
                self._schedule()

    def _schedule(self):
        if self.timer is None:
            self.timer = threading.Timer(60, self._sweep)
            self.timer.daemon = True
            self.timer.start()

    def _expire(self):
        for key in list(self.jobs):
            if self.jobs[key].get('expires', float('inf')) <= monotonic():
                self._remove(key)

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
        raw_files = {i: raw for i, (_, raw) in enumerate(files)}
        if not self._enforce_local_cap:
            try:
                self._save(job, raw_files, params.get('defaults'))
            except OSError:
                raise HTTPException(503, 'Không thể lưu tác vụ nền. Hãy thử phân tích trực tiếp.') from None
            with self.lock:
                self._expire()
                self.jobs[key] = job
                self._schedule()
                job['future'] = self.pool.submit(self._run, job, files, params)
                return {'id': key, 'state': 'queued'}
        with self.lock:
            self._expire()
            if len(self.jobs) >= 24 or sum(existing['owner'] == owner for existing in self.jobs.values()) >= 5:
                raise HTTPException(429, 'Hàng đợi đầy. Hãy xóa bản xem trước cũ hoặc thử lại sau.')
            try:
                self._save(job, raw_files, params.get('defaults'))
            except OSError:
                raise HTTPException(503, 'Không thể lưu tác vụ nền. Hãy thử phân tích trực tiếp.') from None
            self.jobs[key] = job
            self._schedule()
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
            logging.getLogger(__name__).warning('Preview failed: %s', type(exc).__name__)
            final = {'state': 'failed', 'error': 'Không thể đọc tệp. Kiểm tra định dạng rồi tải lại.'}
        with self.lock:
            if job['id'] not in self.jobs:
                return
            job.update(**final, expires=monotonic() + TTL, deadline=time() + TTL)
            if job['state'] == 'failed':
                job['pdfs'].clear()
            snapshot = dict(job)
            pdfs = dict(job['pdfs'])
        saved = True
        try:
            self._save(snapshot, pdfs)
        except (OSError, sqlite3.Error) as exc:
            saved = False
            logging.getLogger(__name__).warning(
                'Could not persist completed preview %s',
                job['id'],
                extra={'error_type': type(exc).__name__},
            )
        with self.lock:
            if job['id'] not in self.jobs:
                if saved and self.directory is not None:
                    (self.directory / (job['id'] + '.json')).unlink(missing_ok=True)
                return
            if not saved:
                job['temporary'] = True
            elif not self._keep_completed:
                self.jobs.pop(job['id'], None)

    def list_jobs(self, owner, target):
        with self.lock:
            self._expire()
            return [{k: job[k] for k in ('id', 'files', 'state', 'completed', 'error', 'deadline', 'temporary') if k in job}
                    for job in reversed(self.jobs.values()) if job['owner'] == owner and job['target'] == target]

    def access(self, owner, key, *, remove=False, pdf=None):
        with self.lock:
            self._expire()
            job = self.jobs.get(key)
            if not job or job['owner'] != owner:
                raise HTTPException(404, 'Tác vụ không tồn tại hoặc đã hết hạn.')
            if remove:
                self._remove(key)
                return {'ok': True}
            if job['state'] != 'ready':
                raise HTTPException(409, 'Chưa có kết quả xem trước.')
            if pdf is not None:
                if pdf not in job['pdfs']:
                    raise HTTPException(404, 'Không có tệp PDF này.')
                return job['pdfs'][pdf]
            return job['preview']

    def close(self):
        with self.lock:
            self.jobs.clear()
            if self.timer:
                self.timer.cancel()
        self.pool.shutdown(wait=True, cancel_futures=True)
