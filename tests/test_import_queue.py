import json
from threading import Event
from time import time

import pytest
from app.database.errors import Unavailable
from app.services import import_queue
from database import Store
from fastapi import HTTPException


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


@pytest.fixture
def queue(store):
    instance = import_queue.ImportQueue(store)
    try:
        yield instance
    finally:
        instance.close()


def finish(queue, key):
    queue.jobs[key]['future'].result(timeout=5)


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
    key = queue.submit('1', [('a.pdf', b'input')], target='books')['id']
    future = queue.jobs[key]['future']
    assert started.wait(timeout=5)
    assert queue.list_jobs('1', 'books')[0]['state'] == 'running'
    queue.access('1', key, remove=True)
    resume.set()
    future.result(timeout=5)
    assert stopped.is_set()
    assert not queue.list_jobs('1', 'books')


def test_failed_previews_count_toward_limit_until_expiry(queue, store, monkeypatch):
    def parse(*args, **kwargs):
        raise import_queue.DocumentImportError('Sai định dạng')

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    files = [(r'C:\folder\sample.pdf', b'input')]
    for _ in range(5):
        key = queue.submit('1', files, target='books')['id']
        if key in queue.jobs:
            finish(queue, key)
    job = queue.list_jobs('1', 'books')[0]
    assert job['state'] == 'failed' and job['error'] == 'Sai định dạng'
    assert job['files'] == ['sample.pdf']
    with pytest.raises(HTTPException) as exc:
        queue.submit('1', files, target='books')
    assert exc.value.status_code == 429
    with store.connect() as db:
        db.execute('UPDATE previews SET deadline=1')
    assert queue.list_jobs('1', 'books') == []
    assert queue.submit('1', files, target='books')['state'] == 'queued'


def test_another_worker_takes_over_and_keeps_the_pdf_until_the_deadline(store, monkeypatch):
    calls = []

    def parse(files, progress, **params):
        calls.append(files)
        progress(0)
        if len(calls) == 1:
            raise InterruptedError
        assert params['defaults'] == {'kind': 'books'}
        return {'items': [{'source_file': 'sample.pdf'}]}

    monkeypatch.setattr(import_queue, 'parse_uploaded_files', parse)
    files = [('metadata.csv', b'private'), ('sample.pdf', b'pdf')]
    first = import_queue.ImportQueue(store)
    try:
        key = first.submit('1', files, target='books', defaults={'kind': 'books'})['id']
        finish(first, key)
    finally:
        first.close()
    second = import_queue.ImportQueue(store)
    try:
        second.recover()
        assert key not in second.jobs  # the lease of the first worker still runs
        with store.connect() as db:
            db.execute("UPDATE previews SET lease=now()-interval '1 second'")
        second.recover()
        if key in second.jobs:
            finish(second, key)
        assert second.access('1', key)['items'][0]['filePosition'] == 1
        with store.connect() as db:
            assert b'cHJpdmF0ZQ==' not in bytes(db.execute('SELECT record FROM previews').fetchone()[0])
        deadline = second.list_jobs('1', 'books')[0]['deadline']
    finally:
        second.close()
    third = import_queue.ImportQueue(store)
    try:
        third.recover()
        assert third.access('1', key, pdf=1) == b'pdf'
        assert third.list_jobs('1', 'books')[0]['deadline'] == deadline > time()
        assert third.list_jobs('2', 'books') == []
        assert calls == [files, files]
    finally:
        third.close()


def test_discarded_and_corrupt_previews_do_not_run_again(store, queue, monkeypatch):
    parsed = []
    monkeypatch.setattr(import_queue, 'parse_uploaded_files', lambda *a, **kw: parsed.append(1) or {'items': []})
    key = queue.submit('1', [('faq.json', b'[]')], target='knowledge')['id']
    if key in queue.jobs:
        finish(queue, key)
    queue.access('1', key, remove=True)
    good = {'id': 'b' * 32, 'owner': '1', 'target': 'knowledge', 'state': 'queued', 'files': ['ok.json'], 'completed': 0,
            'deadline': time() + 600, 'defaults': None, 'data': {'0': 'W10='}}
    with store.connect() as db:
        for name, blob in (('a' * 32, b'{corrupt'), (good['id'], json.dumps(good).encode())):
            db.execute("INSERT INTO previews VALUES(?,?,?,?,?,?,now()-interval '1 second')",
                       (name, '9' if name[0] == 'a' else '1', 'knowledge', time() + 600, blob, 'worker that died'))
    queue.recover()
    if good['id'] in queue.jobs:
        finish(queue, good['id'])
    assert len(parsed) == 2 and 'a' * 32 not in queue.jobs
    row, = queue.list_jobs('1', 'knowledge')
    assert row['id'] == good['id'] and row['state'] == 'ready'


def test_storage_failure_before_acceptance_leaves_no_job(queue, store, monkeypatch):
    transaction = store.transaction
    monkeypatch.setattr(store, 'transaction', lambda: (_ for _ in ()).throw(Unavailable('down')))
    with pytest.raises(HTTPException) as error:
        queue.submit('1', [('faq.json', b'[]')], target='knowledge')
    assert error.value.status_code == 503
    monkeypatch.setattr(store, 'transaction', transaction)
    assert queue.list_jobs('1', 'knowledge') == [] and queue.jobs == {}


def test_a_result_that_could_not_be_saved_is_parsed_again_later(store, queue, monkeypatch):
    save, results = queue._save, []

    def once_down(job, *args):
        if job['state'] == 'ready' and not results:
            results.append('lost')
            raise Unavailable('down')
        save(job, *args)

    monkeypatch.setattr(queue, '_save', once_down)
    monkeypatch.setattr(import_queue, 'parse_uploaded_files', lambda *a, **kw: {'items': []})
    key = queue.submit('1', [('faq.json', b'[]')], target='knowledge')['id']
    if key in queue.jobs:
        finish(queue, key)
    assert results == ['lost'] and queue.jobs == {}
    assert queue.list_jobs('1', 'knowledge')[0]['state'] == 'queued'
    with store.connect() as db:
        db.execute("UPDATE previews SET lease=now()-interval '1 second'")
    queue.recover()
    if key in queue.jobs:
        finish(queue, key)
    assert queue.list_jobs('1', 'knowledge')[0]['state'] == 'ready'
