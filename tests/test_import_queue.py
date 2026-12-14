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


def test_restart_resumes_inputs_and_keeps_completed_pdf_until_original_deadline(tmp_path, monkeypatch):
    folder = tmp_path / 'import-previews'
    calls = []

    def parse(files, progress, **params):
        calls.append(files)
        progress(0)
        if len(calls) == 1:
            raise InterruptedError
        assert params['defaults'] == {'kind': 'books'}
        return {'items': [{'source_file': 'sample.pdf'}]}

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    monkeypatch.setattr(import_queue, 'time', lambda: 100)
    files = [('metadata.csv', b'private'), ('sample.pdf', b'pdf')]
    first = import_queue.ImportQueue(folder)
    try:
        key = first.submit(1, files, target='books', defaults={'kind': 'books'})['id']
        first.jobs[key]['future'].result(timeout=5)
    finally:
        first.close()
    monkeypatch.setattr(import_queue, 'time', lambda: 200)
    second = import_queue.ImportQueue(folder)
    try:
        second.jobs[key]['future'].result(timeout=5)
        assert second.access(1, key)['items'][0]['filePosition'] == 1
        assert b'cHJpdmF0ZQ==' not in (folder / (key + '.json')).read_bytes()
    finally:
        second.close()
    monkeypatch.setattr(import_queue, 'time', lambda: 300)
    third = import_queue.ImportQueue(folder)
    try:
        assert third.access(1, key, pdf=1) == b'pdf'
        assert third.list_jobs(1, 'books')[0]['deadline'] == 200 + import_queue.TTL
        assert third.list_jobs(2, 'books') == []
        assert calls == [files, files]
    finally:
        third.close()
    monkeypatch.setattr(import_queue, 'time', lambda: 200 + import_queue.TTL)
    last = import_queue.ImportQueue(folder)
    try:
        assert not last.list_jobs(1, 'books')
        assert not list(folder.iterdir())
    finally:
        last.close()


def test_discard_and_corrupt_snapshot_do_not_reappear(tmp_path, monkeypatch):
    monkeypatch.setattr(import_queue, 'parse_uploaded_files', lambda *a, **kw: {'items': []})
    first = import_queue.ImportQueue(tmp_path)
    try:
        key = first.submit(1, [('faq.json', b'[]')], target='knowledge')['id']
        first.jobs[key]['future'].result(timeout=5)
        first.access(1, key, remove=True)
    finally:
        first.close()
    for suffix in ('.part', '.json'):
        (tmp_path / ('a' * 32 + suffix)).write_text('{', encoding='utf8')
    second = import_queue.ImportQueue(tmp_path)
    try:
        assert second.list_jobs(1, 'knowledge') == []
        assert not list(tmp_path.iterdir())
    finally:
        second.close()


def test_storage_failure_before_acceptance_leaves_no_job(tmp_path, monkeypatch):
    def fail_write(*args):
        raise OSError('disk full')

    queue = import_queue.ImportQueue(tmp_path)
    try:
        monkeypatch.setattr(import_queue.os, 'fsync', fail_write)
        with pytest.raises(HTTPException) as error:
            queue.submit(1, [('faq.json', b'[]')], target='knowledge')
        assert error.value.status_code == 503
        assert queue.list_jobs(1, 'knowledge') == []
        assert not list(tmp_path.iterdir())
    finally:
        queue.close()
