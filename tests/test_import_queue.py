from threading import Event

import pytest
from app.services import import_queue
from fastapi import HTTPException


@pytest.fixture
def queue():
    instance = import_queue.ImportQueue()
    try:
        yield instance
    finally:
        instance.close()


def test_cancel_during_parse_does_not_restore_preview(queue, monkeypatch):
    started = Event()
    resume = Event()
    stopped = Event()

    def parse(files, progress, **kwargs):
        progress(0)
        started.set()
        resume.wait(timeout=5)
        try:
            progress(1)
        except InterruptedError:
            stopped.set()
            raise
        return {'items': []}

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    key = queue.submit(1, [('a.pdf', b'input')], target='books')['id']
    future = queue.jobs[key]['future']
    assert started.wait(timeout=5)
    assert queue.list_jobs(1, 'books')[0]['state'] == 'running'
    queue.access(1, key, remove=True)
    resume.set()
    future.result(timeout=5)
    assert stopped.is_set()
    assert not queue.list_jobs(1, 'books')


def test_failed_previews_count_toward_limit_until_expiry(queue, monkeypatch):
    def parse(*args, **kwargs):
        raise import_queue.DocumentImportError('Sai định dạng')

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    monkeypatch.setattr(import_queue, 'monotonic', lambda: 0)
    files = [(r'C:\folder\sample.pdf', b'input')]
    for _ in range(5):
        key = queue.submit(1, files, target='books')['id']
        queue.jobs[key]['future'].result(timeout=5)
    job = queue.list_jobs(1, 'books')[0]
    assert job['state'] == 'failed' and job['error'] == 'Sai định dạng'
    assert job['files'] == ['sample.pdf']
    with pytest.raises(HTTPException) as exc:
        queue.submit(1, files, target='books')
    assert exc.value.status_code == 429
    monkeypatch.setattr(import_queue, 'monotonic', lambda: import_queue.TTL)
    assert queue.list_jobs(1, 'books') == []
    assert queue.submit(1, files, target='books')['state'] == 'queued'
