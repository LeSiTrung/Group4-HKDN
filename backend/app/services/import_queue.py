"""Bounded, single-process preview jobs. Only explicit batch commits modify the catalog."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import PureWindowsPath
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException

from .document_import import (
    MAX_FILE_BYTES,
    MAX_FILES_PER_REQUEST,
    DocumentImportError,
    parse_uploaded_files,
)

TTL = 3600


class ImportQueue:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='import-preview')
        self.lock = threading.Lock()
        self.jobs = {}
        self.timer = None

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
                del self.jobs[key]

    def submit(self, owner, files, **params):
        if not 1 <= len(files) <= MAX_FILES_PER_REQUEST or sum(len(f[1]) for f in files) > MAX_FILE_BYTES:
            raise HTTPException(422, 'Mỗi lô tối đa 10 tệp và 10 MiB.')
        files = [(PureWindowsPath(name).name, raw) for name, raw in files]
        if len({name for name, _ in files}) != len(files):
            raise HTTPException(422, 'Vui lòng đặt tên riêng cho từng tệp trước khi xử lý nền.')
        key = uuid4().hex
        with self.lock:
            self._expire()
            if len(self.jobs) >= 24 or sum(job['owner'] == owner for job in self.jobs.values()) >= 5:
                raise HTTPException(429, 'Hàng đợi đầy. Hãy xóa bản xem trước cũ hoặc thử lại sau.')
            job = {'id': key, 'owner': owner, 'target': params['target'], 'state': 'queued',
                   'files': [name for name, _ in files], 'completed': 0}
            job['pdfs'] = {i: raw for i, (name, raw) in enumerate(files) if name.lower().endswith('.pdf')}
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
            job.update(**final, expires=monotonic() + TTL)

    def list_jobs(self, owner, target):
        with self.lock:
            self._expire()
            return [{k: job[k] for k in ('id', 'files', 'state', 'completed', 'error') if k in job}
                    for job in reversed(self.jobs.values()) if job['owner'] == owner and job['target'] == target]

    def access(self, owner, key, *, remove=False, pdf=None):
        with self.lock:
            self._expire()
            job = self.jobs.get(key)
            if not job or job['owner'] != owner:
                raise HTTPException(404, 'Tác vụ không tồn tại hoặc đã hết hạn.')
            if remove:
                self.jobs.pop(key)
                job['future'].cancel()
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
