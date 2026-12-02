import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from runpy import run_path

import httpx
import pytest
from app.database.connection import Store
from app.services import dspace_catalog
from app.services.catalog import BookInput, save_book

COLLECT_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/collect_dspace.py'
RECONCILE_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/reconcile_dspace.py'

ID_KEEP = '0009688f-12f3-4902-9b95-7a31e878ee77'
ID_CHANGE = '0028316f-de77-4ebc-80bb-eb1fb365d3f2'
ID_EDIT = '00300ee9-7118-44c9-a07b-89d9d765bdd4'
ID_DRAFT = '11111111-1111-4111-8111-111111111111'
ID_WITHDRAW = '22222222-2222-4222-8222-222222222222'
ID_REJECT = '33333333-3333-4333-8333-333333333333'
ID_NEW = '44444444-4444-4444-8444-444444444444'
ID_HASH_ONLY = '55555555-5555-4555-8555-555555555555'


def make_record(identifier, title='Tài liệu mẫu', *, author='Nguyễn Văn A', year='2024', subjects='Tin học', last_modified='2024-09-10T06:53:02.391+00:00', **overrides):
    record = {
        'uuid': identifier,
        'name': title,
        'type': 'item',
        'inArchive': True,
        'withdrawn': False,
        'discoverable': True,
        'lastModified': last_modified,
        'metadata': {
            'dc.contributor.author': [{'value': author}],
            'dc.date.issued': [{'value': year}],
            'dc.subject': [{'value': subjects}],
            'dc.type': [{'value': 'Khóa luận'}],
        },
    }
    record.update(overrides)
    return record


def make_snapshot(identifier, record=None, *, fetched_at=None, sitemap_lastmod=None, **record_kwargs):
    rec = record if record is not None else make_record(identifier, **record_kwargs)
    sha = hashlib.sha256(json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    payload = {
        'source_url': dspace_catalog.DSPACE_URL_PREFIX + identifier,
        'fetched_at': fetched_at or datetime.now(UTC).isoformat(),
        'sha256': sha,
        'record': rec,
    }
    if sitemap_lastmod:
        payload['sitemap_lastmod'] = sitemap_lastmod
    return payload


def write_collection(directory, snapshots=(), *, unavailable=None, inventory_urls=None, complete=True, failed=0, stopped=False):
    directory = Path(directory)
    records_dir = directory / 'records'
    unavail_dir = directory / 'unavailable'
    records_dir.mkdir(parents=True, exist_ok=True)
    unavail_dir.mkdir(parents=True, exist_ok=True)
    urls = []
    for snap in snapshots:
        uid = snap['record']['uuid']
        (records_dir / f'{uid}.json').write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding='utf-8')
        urls.append(snap['source_url'])
    unavailable = unavailable or {}
    for uid, status in unavailable.items():
        url = dspace_catalog.DSPACE_URL_PREFIX + uid
        (unavail_dir / f'{uid}.json').write_text(
            json.dumps({'source_url': url, 'status': status, 'checked_at': datetime.now(UTC).isoformat()}, ensure_ascii=False),
            encoding='utf-8',
        )
    inv_items = sorted(inventory_urls if inventory_urls is not None else urls)
    (directory / 'inventory.json').write_text(
        json.dumps({'source': 'https://thuvienso.ut.edu.vn/sitemap_index.xml', 'checked_at': datetime.now(UTC).isoformat(), 'items': inv_items}),
        encoding='utf-8',
    )
    (directory / 'manifest.json').write_text(
        json.dumps({
            'recorded_at': datetime.now(UTC).isoformat(),
            'inventory_total': len(inv_items),
            'target': len(inv_items) if complete else max(0, len(inv_items) - 1),
            'collected': len(snapshots),
            'fetched': len(snapshots),
            'reused': 0,
            'failed': failed,
            'restricted': sum(1 for v in unavailable.values() if v == 'restricted_401'),
            'remaining': 0 if complete else 1,
            'complete': complete,
            'stopped': stopped,
        }),
        encoding='utf-8',
    )
    return directory


def test_dspace_collector_lock_blocks_concurrent_run_and_releases_on_error(tmp_path):
    module = run_path(str(COLLECT_SCRIPT))
    with pytest.raises(ValueError, match='boom'), module['collection_lock'](tmp_path):
        with pytest.raises(RuntimeError, match='already running'), module['collection_lock'](tmp_path):
            pytest.fail('Second DSpace collector acquired the same lock')
        with module['collection_lock'](tmp_path / 'other'):
            pass
        raise ValueError('boom')
    with module['collection_lock'](tmp_path):
        pass


def test_dspace_collector_worker_client_works_with_unmocked_integrations_contextmanager():
    module = run_path(str(COLLECT_SCRIPT))
    client = module['_open_worker_client']()
    try:
        assert isinstance(client, httpx.Client)
        assert 'response' in client.event_hooks
        assert client.follow_redirects is False
    finally:
        client.close()


def test_collector_lastmod_refresh_reuses_old_refetches_modified_and_verifies_missing(tmp_path, monkeypatch):
    module = run_path(str(COLLECT_SCRIPT))
    service = module['network']
    monkeypatch.setattr(service, '_public_ip', lambda host: '93.184.216.34')
    clock = [0.0]
    monkeypatch.setattr(module['time'], 'monotonic', lambda: clock[0])
    monkeypatch.setattr(module['time'], 'sleep', lambda seconds: clock.__setitem__(0, clock[0] + seconds))

    # Seed old snapshots fetched 30 days ago.
    old_fetched = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    old_lastmod = (datetime.now(UTC) - timedelta(days=40)).strftime('%Y-%m-%dT%H:%M:%SZ')
    recent_lastmod = (datetime.now(UTC) - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    records_dir = tmp_path / 'records'
    records_dir.mkdir(parents=True)
    for uid, title in ((ID_KEEP, 'Unchanged'), (ID_CHANGE, 'Old Title'), (ID_WITHDRAW, 'Will 404')):
        snap = make_snapshot(uid, title=title, fetched_at=old_fetched)
        (records_dir / f'{uid}.json').write_text(json.dumps(snap, ensure_ascii=False), encoding='utf-8')

    calls = []
    starts = []

    def handler(request):
        path = request.url.path
        calls.append(path)
        starts.append(clock[0])
        if path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow:\n')
        if path == '/sitemap_index.xml':
            return httpx.Response(200, text='<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://thuvienso.ut.edu.vn/sitemap0.xml</loc></sitemap></sitemapindex>')
        if path == '/sitemap0.xml':
            return httpx.Response(
                200,
                text=(
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_KEEP}</loc><lastmod>{old_lastmod}</lastmod></url>'
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_CHANGE}</loc><lastmod>{recent_lastmod}</lastmod></url>'
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_NEW}</loc><lastmod>{recent_lastmod}</lastmod></url>'
                    '</urlset>'
                ),
            )
        if path.endswith(ID_CHANGE):
            return httpx.Response(200, json=make_record(ID_CHANGE, title='Updated Title'))
        if path.endswith(ID_NEW):
            return httpx.Response(200, json=make_record(ID_NEW, title='Brand New Title'))
        if path.endswith(ID_WITHDRAW):
            return httpx.Response(404)
        raise AssertionError(f'Unexpected fetch: {path}')

    monkeypatch.setattr(service, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))

    result = module['collect'](
        tmp_path,
        refresh='lastmod',
        verify_missing_urls=[dspace_catalog.DSPACE_URL_PREFIX + ID_WITHDRAW],
    )
    assert result['complete'] is True and result['failed'] == 0
    assert result['reused'] == 1 and result['fetched'] == 2
    assert result['missing_verified'] == {ID_WITHDRAW: 'missing_404'}
    assert '/server/api/core/items/' + ID_KEEP not in calls
    assert '/server/api/core/items/' + ID_CHANGE in calls
    assert '/server/api/core/items/' + ID_NEW in calls
    assert '/server/api/core/items/' + ID_WITHDRAW in calls
    assert all(later - earlier >= 0.25 for earlier, later in pairwise(starts))
    # Stale snapshot for 404 item was removed and recorded in unavailable/.
    assert not (records_dir / f'{ID_WITHDRAW}.json').exists()
    assert json.loads((tmp_path / 'unavailable' / f'{ID_WITHDRAW}.json').read_text(encoding='utf-8'))['status'] == 'missing_404'
    # Second run with identical lastmod reuses all 3 items without re-fetching.
    calls.clear()
    second = module['collect'](tmp_path, refresh='lastmod')
    assert second['complete'] is True and second['reused'] == 3 and second['fetched'] == 0
    assert not any(c.startswith('/server/api/core/items/') for c in calls)


def test_reconcile_dry_run_never_mutates_or_creates_database(tmp_path):
    collection = write_collection(tmp_path / 'col', [make_snapshot(ID_NEW, title='New Book')])
    missing_db = tmp_path / 'nonexistent' / 'library.sqlite3'
    plan = dspace_catalog.plan_reconciliation(collection, missing_db, publish_new=False)
    assert plan['summary']['new'] == 1
    assert plan['summary']['withdrawn'] == 0
    assert not missing_db.exists()

    # Existing DB bytes stay byte-identical on dry-run.
    store = Store(tmp_path / 'existing.sqlite3')
    snap_keep = make_snapshot(ID_KEEP, title='Existing Book')
    book = dspace_catalog.normalize_snapshot(snap_keep, published=True)
    dspace_catalog.import_books(store.connect, [book], snapshot_hashes={book.source_url: snap_keep['sha256']})
    before_bytes = (tmp_path / 'existing.sqlite3').read_bytes()
    plan2 = dspace_catalog.plan_reconciliation(collection, tmp_path / 'existing.sqlite3')
    assert plan2['summary']['withdrawn'] == 1 and plan2['summary']['new'] == 1
    assert (tmp_path / 'existing.sqlite3').read_bytes() == before_bytes


def test_reconcile_apply_withdrawn_changed_operator_edits_drafts_new_and_non_dspace(tmp_path):
    store = Store(tmp_path / 'library.sqlite3')

    # Seed 1 non-DSpace OPAC book + 6 DSpace books covering every case.
    opac_book = BookInput(
        title='OPAC Print Book',
        author='Tác giả OPAC',
        year='2022',
        kind='books',
        subjects='Giao thông',
        description='',
        source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5712',
        checked_at=datetime.now(UTC).date(),
        published=True,
    )
    with store.connect() as db:
        saved_opac = save_book(db, opac_book)

    s_keep = make_snapshot(ID_KEEP, title='Unchanged Book', subjects='XML')
    s_change = make_snapshot(ID_CHANGE, title='Before Change', subjects='Old Subject')
    s_edit = make_snapshot(ID_EDIT, title='Original Before Admin Edit', subjects='Old')
    s_draft = make_snapshot(ID_DRAFT, title='Draft Before Change', subjects='Old')
    s_withdraw = make_snapshot(ID_WITHDRAW, title='Published Then 404')
    s_reject = make_snapshot(ID_REJECT, title='Published Then Withdrawn Upstream')
    s_hash_only = make_snapshot(ID_HASH_ONLY, title='Hash Only Change', last_modified='2024-01-01T00:00:00+00:00')

    initial_snaps = [s_keep, s_change, s_edit, s_draft, s_withdraw, s_reject, s_hash_only]
    initial_books = [
        dspace_catalog.normalize_snapshot(snap, published=(snap['record']['uuid'] != ID_DRAFT))
        for snap in initial_snaps
    ]
    hashes = {snap['source_url']: snap['sha256'] for snap in initial_snaps}
    dspace_catalog.import_books(store.connect, initial_books, snapshot_hashes=hashes)

    # Simulate an operator edit on ID_EDIT and a reservation history row on ID_WITHDRAW.
    with store.connect() as db:
        edit_id = db.execute('SELECT id FROM books WHERE source_url=?', (s_edit['source_url'],)).fetchone()['id']
        db.execute("UPDATE books SET title='Curated Admin Title', published=1 WHERE id=?", (edit_id,))
        db.execute("INSERT INTO audit(action,target) VALUES ('book.update',?)", (str(edit_id),))
        withdraw_id = db.execute('SELECT id FROM books WHERE source_url=?', (s_withdraw['source_url'],)).fetchone()['id']
        user_id = db.execute("INSERT INTO users(email,name,password_hash) VALUES ('r@example.test','Reader','hash')").lastrowid
        db.execute('INSERT INTO demo_reservations(book_id,user_id) VALUES (?,?)', (withdraw_id, user_id))

    # Build fresh collection:
    # - ID_KEEP: identical
    # - ID_CHANGE: subjects updated upstream
    # - ID_EDIT: title updated upstream (must preserve operator edit!)
    # - ID_DRAFT: title updated upstream (must update title AND preserve published=0!)
    # - ID_WITHDRAW: absent from sitemap, 404 in unavailable/
    # - ID_REJECT: present in records/ with withdrawn=True -> rejected:not_public_archived -> withdraw!
    # - ID_HASH_ONLY: only lastModified changed -> same mapped fields, different canonical SHA-256
    # - ID_NEW: brand new item
    f_change = make_snapshot(ID_CHANGE, title='Before Change', subjects='Updated Subject')
    f_edit = make_snapshot(ID_EDIT, title='Upstream V2 Title', subjects='Updated')
    f_draft = make_snapshot(ID_DRAFT, title='Draft Updated Upstream', subjects='Updated')
    f_reject = make_snapshot(ID_REJECT, title='Published Then Withdrawn Upstream', withdrawn=True)
    f_hash_only = make_snapshot(ID_HASH_ONLY, title='Hash Only Change', last_modified='2026-11-15T00:00:00+00:00')
    f_new = make_snapshot(ID_NEW, title='Brand New DSpace Thesis', author='Lê Văn B', year='2026')

    collection = write_collection(
        tmp_path / 'fresh',
        [s_keep, f_change, f_edit, f_draft, f_reject, f_hash_only, f_new],
        unavailable={ID_WITHDRAW: 'missing_404'},
        inventory_urls=[s_keep['source_url'], f_change['source_url'], f_edit['source_url'], f_draft['source_url'], f_reject['source_url'], f_hash_only['source_url'], f_new['source_url']],
    )

    plan = dspace_catalog.plan_reconciliation(collection, store.path, publish_new=False)
    assert plan['summary']['withdrawn'] == 2
    assert {row['source_url'] for row in plan['withdrawn']} == {s_withdraw['source_url'], s_reject['source_url']}
    assert {row['reason'] for row in plan['withdrawn']} == {'missing_404', 'rejected:not_public_archived'}
    assert plan['summary']['changed'] == 4
    assert plan['summary']['changed_operator_edited'] == 1
    assert plan['summary']['changed_hash_only'] == 1
    assert plan['summary']['new'] == 1
    assert plan['summary']['unchanged'] == 1

    result = dspace_catalog.apply_reconciliation(store.connect, plan)
    assert result['applied'] is True
    assert result['summary']['applied_withdrawn'] == 2
    assert result['summary']['applied_updated'] == 2
    assert result['summary']['applied_sync_hash_only'] == 1
    assert result['summary']['applied_preserved_operator_edits'] == 1
    assert result['summary']['applied_imported'] == 1

    with store.connect() as db:
        rows = {row['source_url']: dict(row) for row in db.execute('SELECT * FROM books')}
        # OPAC book completely untouched!
        assert rows[opac_book.source_url]['id'] == saved_opac['id']
        assert rows[opac_book.source_url]['published'] == 1
        # Withdrawn records are marked draft (published=0), NEVER deleted, and history/reservations remain!
        assert rows[s_withdraw['source_url']]['published'] == 0
        assert rows[s_reject['source_url']]['published'] == 0
        assert db.execute('SELECT count(*) FROM demo_reservations WHERE book_id=?', (withdraw_id,)).fetchone()[0] == 1
        # Changed published updated, published preserved.
        assert 'Updated Subject' in rows[s_change['source_url']]['subjects']
        assert rows[s_change['source_url']]['published'] == 1
        # Changed draft updated, draft status preserved!
        assert rows[s_draft['source_url']]['title'] == 'Draft Updated Upstream'
        assert rows[s_draft['source_url']]['published'] == 0
        # Operator-edited record preserved!
        assert rows[s_edit['source_url']]['title'] == 'Curated Admin Title'
        assert rows[s_edit['source_url']]['published'] == 1
        # New record imported as draft (publish_new=False).
        assert rows[f_new['source_url']]['title'] == 'Brand New DSpace Thesis'
        assert rows[f_new['source_url']]['published'] == 0
        # Audit recorded.
        audit_row = db.execute("SELECT target FROM audit WHERE action='book.dspace_reconcile'").fetchone()
        assert audit_row is not None and 'withdrawn=2' in audit_row['target']

    # Second upstream change on operator-edited record STILL preserves operator edit!
    f_edit_v3 = make_snapshot(ID_EDIT, title='Upstream V3 Title', subjects='Updated Again')
    collection_v3 = write_collection(
        tmp_path / 'fresh-v3',
        [s_keep, f_change, f_edit_v3, f_draft, f_reject, f_hash_only, f_new],
        unavailable={ID_WITHDRAW: 'missing_404'},
        inventory_urls=[s_keep['source_url'], f_change['source_url'], f_edit_v3['source_url'], f_draft['source_url'], f_reject['source_url'], f_hash_only['source_url'], f_new['source_url']],
    )
    plan_v3 = dspace_catalog.plan_reconciliation(collection_v3, store.path)
    assert plan_v3['summary']['withdrawn'] == 0
    assert plan_v3['summary']['already_draft_unavailable'] == 2
    assert plan_v3['summary']['changed'] == 1 and plan_v3['summary']['changed_operator_edited'] == 1
    assert plan_v3['summary']['new'] == 0
    res_v3 = dspace_catalog.apply_reconciliation(store.connect, plan_v3)
    assert res_v3['summary']['applied_preserved_operator_edits'] == 1
    with store.connect() as db:
        assert db.execute('SELECT title FROM books WHERE source_url=?', (s_edit['source_url'],)).fetchone()['title'] == 'Curated Admin Title'


def test_reconcile_legacy_db_with_baseline_records_preserves_unaudited_operator_edit(tmp_path):
    store = Store(tmp_path / 'legacy.sqlite3')
    s_edit = make_snapshot(ID_EDIT, title='Legacy Title')
    s_change = make_snapshot(ID_CHANGE, title='Legacy Unedited')
    # Legacy import without snapshot_hashes (no book_dspace_sync rows).
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s_edit, published=True), dspace_catalog.normalize_snapshot(s_change, published=True)],
    )
    # Unaudited direct SQL operator edit.
    with store.connect() as db:
        db.execute("UPDATE books SET title='Manual Fix' WHERE source_url=?", (s_edit['source_url'],))

    baseline_dir = tmp_path / 'baseline'
    baseline_dir.mkdir()
    (baseline_dir / f'{ID_EDIT}.json').write_text(json.dumps(s_edit, ensure_ascii=False), encoding='utf-8')
    (baseline_dir / f'{ID_CHANGE}.json').write_text(json.dumps(s_change, ensure_ascii=False), encoding='utf-8')

    fresh = write_collection(
        tmp_path / 'fresh',
        [make_snapshot(ID_EDIT, title='Upstream V2'), make_snapshot(ID_CHANGE, title='Upstream Updated')],
    )
    plan = dspace_catalog.plan_reconciliation(fresh, store.path, baseline_records=baseline_dir)
    assert plan['summary']['changed'] == 2 and plan['summary']['changed_operator_edited'] == 1
    result = dspace_catalog.apply_reconciliation(store.connect, plan)
    assert result['summary']['applied_updated'] == 1 and result['summary']['applied_preserved_operator_edits'] == 1
    with store.connect() as db:
        assert db.execute('SELECT title FROM books WHERE source_url=?', (s_edit['source_url'],)).fetchone()['title'] == 'Manual Fix'
        assert db.execute('SELECT title FROM books WHERE source_url=?', (s_change['source_url'],)).fetchone()['title'] == 'Upstream Updated'


def test_reconcile_rolls_back_all_changes_in_single_transaction_on_failure(tmp_path, monkeypatch):
    store = Store(tmp_path / 'rollback.sqlite3')
    s_withdraw = make_snapshot(ID_WITHDRAW, title='Published Book')
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s_withdraw, published=True)],
        snapshot_hashes={s_withdraw['source_url']: s_withdraw['sha256']},
    )
    collection = write_collection(
        tmp_path / 'fresh',
        [make_snapshot(ID_NEW, title='New Book')],
        unavailable={ID_WITHDRAW: 'missing_404'},
        inventory_urls=[dspace_catalog.DSPACE_URL_PREFIX + ID_NEW],
    )
    plan = dspace_catalog.plan_reconciliation(collection, store.path, publish_new=True)
    assert plan['summary']['withdrawn'] == 1 and plan['summary']['new'] == 1

    def boom(db, body):
        raise RuntimeError('Synthetic write failure')

    monkeypatch.setattr(dspace_catalog, 'save_book', boom)
    with pytest.raises(RuntimeError, match='Synthetic write failure'):
        dspace_catalog.apply_reconciliation(store.connect, plan)

    with store.connect() as db:
        # Withdrawal was rolled back!
        assert db.execute('SELECT published FROM books WHERE source_url=?', (s_withdraw['source_url'],)).fetchone()['published'] == 1
        assert db.execute('SELECT count(*) FROM books').fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM audit WHERE action='book.dspace_reconcile'").fetchone()[0] == 0


def test_reconcile_refuses_incomplete_collection_and_suppresses_withdrawals_when_allowed(tmp_path):
    store = Store(tmp_path / 'incomplete.sqlite3')
    s_keep = make_snapshot(ID_KEEP, title='Existing Book')
    dspace_catalog.import_books(store.connect, [dspace_catalog.normalize_snapshot(s_keep, published=True)])

    incomplete = write_collection(tmp_path / 'partial', [make_snapshot(ID_NEW, title='Partial Item')], complete=False, failed=1)
    with pytest.raises(ValueError, match='incomplete_collection'):
        dspace_catalog.plan_reconciliation(incomplete, store.path)

    plan = dspace_catalog.plan_reconciliation(incomplete, store.path, allow_incomplete=True)
    assert plan['summary']['withdrawn'] == 0 and plan['warnings']
    with pytest.raises(ValueError, match='incomplete_collection'):
        dspace_catalog.apply_reconciliation(store.connect, plan)


def test_reconcile_cli_dry_run_then_apply_and_report_path_guards(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    s_withdraw = make_snapshot(ID_WITHDRAW, title='To Withdraw')
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s_withdraw, published=True)],
        snapshot_hashes={s_withdraw['source_url']: s_withdraw['sha256']},
    )
    collection = write_collection(
        tmp_path / 'col',
        [make_snapshot(ID_NEW, title='Fresh New Book')],
        unavailable={ID_WITHDRAW: 'missing_404'},
        inventory_urls=[dspace_catalog.DSPACE_URL_PREFIX + ID_NEW],
    )
    report_file = tmp_path / 'reconcile-report.json'
    script = run_path(str(RECONCILE_SCRIPT))

    # Dry-run CLI.
    monkeypatch.setattr(
        sys,
        'argv',
        ['reconcile_dspace.py', '--skip-collect', '--output', str(collection), '--database', str(store.path), '--report', str(report_file)],
    )
    assert script['main']() == 0
    dry_stdout = json.loads(capsys.readouterr().out)
    assert dry_stdout['applied'] is False and dry_stdout['withdrawn'] == 1 and dry_stdout['new'] == 1
    written = json.loads(report_file.read_text(encoding='utf-8'))
    assert written['withdrawn'][0]['decision'] == 'would_withdraw_to_draft'
    with store.connect() as db:
        assert db.execute('SELECT published FROM books WHERE source_url=?', (s_withdraw['source_url'],)).fetchone()['published'] == 1

    # Apply CLI with --publish.
    monkeypatch.setattr(
        sys,
        'argv',
        ['reconcile_dspace.py', '--skip-collect', '--output', str(collection), '--database', str(store.path), '--report', str(report_file), '--apply', '--publish'],
    )
    assert script['main']() == 0
    apply_stdout = json.loads(capsys.readouterr().out)
    assert apply_stdout['applied'] is True and apply_stdout['applied_withdrawn'] == 1 and apply_stdout['applied_imported'] == 1
    written_apply = json.loads(report_file.read_text(encoding='utf-8'))
    assert written_apply['withdrawn'][0]['decision'] == 'withdrawn_to_draft'
    assert written_apply['new'][0]['decision'] == 'imported_published'

    # Reject report inside records/ or overwriting SQLite/WAL/SHM/journal.
    for bad_target in (
        collection / 'records' / 'report.json',
        store.path,
        Path(str(store.path) + '-wal'),
        Path(str(store.path) + '-shm'),
        Path(str(store.path) + '-journal'),
    ):
        monkeypatch.setattr(
            sys,
            'argv',
            ['reconcile_dspace.py', '--skip-collect', '--output', str(collection), '--database', str(store.path), '--report', str(bad_target)],
        )
        with pytest.raises(SystemExit) as exc:
            script['main']()
        assert exc.value.code == 2

    # Reject --limit combined with --apply.
    monkeypatch.setattr(
        sys,
        'argv',
        ['reconcile_dspace.py', '--output', str(collection), '--database', str(store.path), '--limit', '5', '--apply'],
    )
    with pytest.raises(SystemExit) as exc:
        script['main']()
    assert exc.value.code == 2


def test_reconcile_reappearing_withdrawn_record_stays_draft(tmp_path):
    store = Store(tmp_path / 'reappear.sqlite3')
    snap_v1 = make_snapshot(ID_WITHDRAW, title='Initially Published')
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(snap_v1, published=True)],
        snapshot_hashes={snap_v1['source_url']: snap_v1['sha256']},
    )
    # Round 1: upstream 404 withdraws it to draft.
    col_gone = write_collection(
        tmp_path / 'gone',
        [make_snapshot(ID_KEEP, title='Other')],
        unavailable={ID_WITHDRAW: 'missing_404'},
        inventory_urls=[dspace_catalog.DSPACE_URL_PREFIX + ID_KEEP],
    )
    res1 = dspace_catalog.apply_reconciliation(store.connect, dspace_catalog.plan_reconciliation(col_gone, store.path))
    assert res1['summary']['applied_withdrawn'] == 1
    with store.connect() as db:
        assert db.execute('SELECT published FROM books WHERE source_url=?', (snap_v1['source_url'],)).fetchone()['published'] == 0

    # Round 2: record reappears upstream with updated title -> updates metadata while staying draft (never auto-republished!).
    snap_v2 = make_snapshot(ID_WITHDRAW, title='Restored Upstream Title')
    col_back = write_collection(tmp_path / 'back', [make_snapshot(ID_KEEP, title='Other'), snap_v2])
    res2 = dspace_catalog.apply_reconciliation(store.connect, dspace_catalog.plan_reconciliation(col_back, store.path, publish_new=True))
    assert res2['summary']['applied_updated'] == 1
    with store.connect() as db:
        row = db.execute('SELECT title, published FROM books WHERE source_url=?', (snap_v1['source_url'],)).fetchone()
        assert row['title'] == 'Restored Upstream Title' and row['published'] == 0


def test_reconcile_apply_catches_concurrent_operator_edit_after_plan(tmp_path):
    store = Store(tmp_path / 'concurrent.sqlite3')
    snap_v1 = make_snapshot(ID_CHANGE, title='Original Title')
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(snap_v1, published=True)],
        snapshot_hashes={snap_v1['source_url']: snap_v1['sha256']},
    )
    col = write_collection(tmp_path / 'fresh', [make_snapshot(ID_CHANGE, title='Upstream V2')])
    plan = dspace_catalog.plan_reconciliation(col, store.path)
    assert plan['changed'][0]['operator_edited'] is False

    # Operator edits the row AFTER plan_reconciliation() but BEFORE apply_reconciliation().
    with store.connect() as db:
        db.execute("UPDATE books SET title='Concurrent Admin Fix' WHERE source_url=?", (snap_v1['source_url'],))

    res = dspace_catalog.apply_reconciliation(store.connect, plan)
    assert res['summary']['applied_updated'] == 0
    assert res['summary']['applied_preserved_operator_edits'] == 1
    assert res['changed'][0]['decision'] == 'preserved_operator_edit'
    with store.connect() as db:
        assert db.execute('SELECT title FROM books WHERE source_url=?', (snap_v1['source_url'],)).fetchone()['title'] == 'Concurrent Admin Fix'


def test_reconcile_cli_end_to_end_collect_and_reconcile(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    s_withdraw = make_snapshot(ID_WITHDRAW, title='Vanished Upstream')
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s_withdraw, published=True)],
        snapshot_hashes={s_withdraw['source_url']: s_withdraw['sha256']},
    )
    out_dir = tmp_path / 'dspace'
    report_file = tmp_path / 'live-report.json'

    import collect_dspace
    monkeypatch.setattr(collect_dspace.network, '_public_ip', lambda host: '93.184.216.34')
    monkeypatch.setattr(collect_dspace.time, 'sleep', lambda seconds: None)

    def handler(request):
        path = request.url.path
        if path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow:\n')
        if path == '/sitemap_index.xml':
            return httpx.Response(200, text='<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://thuvienso.ut.edu.vn/sitemap0.xml</loc></sitemap></sitemapindex>')
        if path == '/sitemap0.xml':
            return httpx.Response(
                200,
                text=(
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_NEW}</loc><lastmod>2026-12-01T10:00:00Z</lastmod></url>'
                    '</urlset>'
                ),
            )
        if path.endswith(ID_NEW):
            return httpx.Response(200, json=make_record(ID_NEW, title='Live Collected Book'))
        if path.endswith(ID_WITHDRAW):
            return httpx.Response(410)
        raise AssertionError(f'Unexpected request: {path}')

    monkeypatch.setattr(collect_dspace.network, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))

    script = run_path(str(RECONCILE_SCRIPT))
    monkeypatch.setattr(
        sys,
        'argv',
        ['reconcile_dspace.py', '--output', str(out_dir), '--database', str(store.path), '--report', str(report_file)],
    )
    assert script['main']() == 0
    dry = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert dry['applied'] is False and dry['withdrawn'] == 1 and dry['new'] == 1
    rep = json.loads(report_file.read_text(encoding='utf-8'))
    assert rep['withdrawn'][0]['reason'] == 'missing_410'

    # Apply the exact reviewed collection without re-fetching.
    monkeypatch.setattr(
        sys,
        'argv',
        ['reconcile_dspace.py', '--skip-collect', '--output', str(out_dir), '--database', str(store.path), '--report', str(report_file), '--apply', '--publish'],
    )
    assert script['main']() == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied['applied'] is True and applied['applied_withdrawn'] == 1 and applied['applied_imported'] == 1
    with store.connect() as db:
        assert db.execute('SELECT published FROM books WHERE source_url=?', (s_withdraw['source_url'],)).fetchone()['published'] == 0
        assert db.execute('SELECT published FROM books WHERE source_url=?', (dspace_catalog.DSPACE_URL_PREFIX + ID_NEW,)).fetchone()['published'] == 1

