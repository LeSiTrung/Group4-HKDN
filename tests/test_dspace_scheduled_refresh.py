import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from app.database.connection import Store
from app.services import dspace_catalog

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))

import collect_dspace
import scheduled_dspace_refresh as sdr

ID_A = '10000000-1111-4111-8111-111111111111'
ID_B = '20000000-2222-4222-8222-222222222222'
ID_C = '30000000-3333-4333-8333-333333333333'
ID_D = '40000000-4444-4444-8444-444444444444'
ID_E = '50000000-5555-4555-8555-555555555555'
ID_F = '60000000-6666-4666-8666-666666666666'


def make_record(identifier, title='Tài liệu số UTH', *, author='Nguyễn Văn A', year='2025', subjects='Hàng hải', **overrides):
    record = {
        'uuid': identifier,
        'name': title,
        'type': 'item',
        'inArchive': True,
        'withdrawn': False,
        'discoverable': True,
        'lastModified': '2026-11-01T00:00:00+00:00',
        'metadata': {
            'dc.contributor.author': [{'value': author}],
            'dc.date.issued': [{'value': year}],
            'dc.subject': [{'value': subjects}],
            'dc.type': [{'value': 'Khóa luận'}],
        },
    }
    record.update(overrides)
    return record


def make_snapshot(identifier, record=None, *, fetched_at=None, sitemap_lastmod=None, **kwargs):
    rec = record if record is not None else make_record(identifier, **kwargs)
    sha = hashlib.sha256(
        json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()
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


def base_config(tmp_path, *, output=None, database=None, **overrides):
    out_dir = Path(output or (tmp_path / 'runtime' / 'uth-dspace'))
    db_path = Path(database or (tmp_path / 'runtime' / 'library.sqlite3'))
    runs_dir = out_dir / 'runs'
    cfg = {
        **sdr.DEFAULT_CONFIG,
        'output': out_dir,
        'database': db_path,
        'baseline_records': None,
        'backup_root': db_path.parent / 'backups' / 'dspace-refresh',
        'runs_dir': runs_dir,
        'log_file': runs_dir / 'scheduled-refresh.log.jsonl',
        'reconcile_report': out_dir / 'dspace-reconcile-report.json',
        'report': None,
        'publish': True,
        'reindex': 'off',
    }
    cfg.update(overrides)
    return cfg


def test_scheduled_refresh_run1_applies_with_verified_backup_and_run2_is_noop(tmp_path, monkeypatch):
    runtime_dir = tmp_path / 'runtime'
    store = Store(runtime_dir / 'library.sqlite3')
    s_keep = make_snapshot(ID_A, title='Keep Book', fetched_at=(datetime.now(UTC) - timedelta(days=30)).isoformat())
    s_withdraw = make_snapshot(ID_B, title='Withdrawn Book', fetched_at=(datetime.now(UTC) - timedelta(days=30)).isoformat())
    dspace_catalog.import_books(
        store.connect,
        [
            dspace_catalog.normalize_snapshot(s_keep, published=True),
            dspace_catalog.normalize_snapshot(s_withdraw, published=True),
        ],
        snapshot_hashes={s_keep['source_url']: s_keep['sha256'], s_withdraw['source_url']: s_withdraw['sha256']},
    )

    out_dir = runtime_dir / 'uth-dspace'
    (out_dir / 'records').mkdir(parents=True)
    (out_dir / 'records' / f'{ID_A}.json').write_text(json.dumps(s_keep, ensure_ascii=False), encoding='utf-8')
    (out_dir / 'records' / f'{ID_B}.json').write_text(json.dumps(s_withdraw, ensure_ascii=False), encoding='utf-8')

    old_lastmod = (datetime.now(UTC) - timedelta(days=40)).strftime('%Y-%m-%dT%H:%M:%SZ')
    recent_lastmod = (datetime.now(UTC) - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    item_calls = []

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
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_A}</loc><lastmod>{old_lastmod}</lastmod></url>'
                    f'<url><loc>https://thuvienso.ut.edu.vn/items/{ID_C}</loc><lastmod>{recent_lastmod}</lastmod></url>'
                    '</urlset>'
                ),
            )
        item_calls.append(path)
        if path.endswith(ID_C):
            return httpx.Response(200, json=make_record(ID_C, title='Brand New Scheduled Book'))
        if path.endswith(ID_B):
            return httpx.Response(404)
        raise AssertionError(f'Unexpected request: {path}')

    monkeypatch.setattr(collect_dspace.network, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))

    cfg = base_config(tmp_path, output=out_dir, database=store.path)
    run1 = sdr.run_scheduled_refresh(cfg)

    assert run1['exit_code'] == sdr.EXIT_OK
    assert run1['decision'] == 'applied'
    assert run1['collection']['reused'] == 1
    assert run1['collection']['fetched'] == 1
    assert run1['collection']['reuse_rate'] == 0.5
    assert run1['backup']['status'] == 'verified'
    assert run1['backup']['method'] == 'app.cli backup'
    assert run1['backup']['verified'] is True
    assert Path(run1['backup']['path']).is_file()
    assert run1['apply_summary']['applied_withdrawn'] == 1
    assert run1['apply_summary']['applied_imported'] == 1
    assert (out_dir / 'runs' / 'latest.json').is_file()
    assert (out_dir / 'runs' / 'scheduled-refresh.log.jsonl').is_file()
    assert Path(run1['paths']['run_report']).is_file()

    # Check DB state after Run 1.
    with store.connect() as db:
        rows = {row['source_url']: row['published'] for row in db.execute('SELECT source_url, published FROM books')}
        assert rows[dspace_catalog.DSPACE_URL_PREFIX + ID_A] == 1
        assert rows[dspace_catalog.DSPACE_URL_PREFIX + ID_B] == 0
        assert rows[dspace_catalog.DSPACE_URL_PREFIX + ID_C] == 1

    # Run 2 immediately after: 100% lastmod reuse, zero item HTTP requests, no-op fast-path skips backup/apply.
    item_calls.clear()
    backups_before = list(cfg['backup_root'].iterdir())
    db_bytes_before = store.path.read_bytes()
    run2 = sdr.run_scheduled_refresh(cfg)

    assert run2['exit_code'] == sdr.EXIT_OK
    assert run2['decision'] == 'noop_up_to_date'
    assert item_calls == []
    assert run2['collection']['fetched'] == 0
    assert run2['collection']['reused'] == 2
    assert run2['collection']['reuse_rate'] == 1.0
    assert run2['backup']['status'] == 'skipped_noop'
    assert list(cfg['backup_root'].iterdir()) == backups_before
    assert store.path.read_bytes() == db_bytes_before

    history_lines = (out_dir / 'runs' / 'history.jsonl').read_text(encoding='utf-8').strip().splitlines()
    assert len(history_lines) == 2
    assert json.loads(history_lines[0])['decision'] == 'applied'
    assert json.loads(history_lines[1])['decision'] == 'noop_up_to_date'

    # Structured JSONL log contains valid JSON lines for both runs.
    log_lines = [json.loads(line) for line in (out_dir / 'runs' / 'scheduled-refresh.log.jsonl').read_text(encoding='utf-8').splitlines()]
    assert any(line['event'] == 'apply_finished' and line['run_id'] == run1['run_id'] for line in log_lines)
    assert any(line['event'] == 'noop_up_to_date' and line['run_id'] == run2['run_id'] for line in log_lines)


def test_scheduled_refresh_holds_mass_withdrawals_without_writes_and_supports_operator_override(tmp_path):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    snaps = [make_snapshot(uid, title=f'Book {idx}') for idx, uid in enumerate((ID_A, ID_B, ID_C, ID_D), start=1)]
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s, published=True) for s in snaps],
        snapshot_hashes={s['source_url']: s['sha256'] for s in snaps},
    )
    # 3 of 4 books vanish upstream -> exceeds max_withdrawals=2!
    col = write_collection(
        tmp_path / 'runtime' / 'uth-dspace',
        [snaps[0]],
        unavailable={ID_B: 'missing_404', ID_C: 'missing_404', ID_D: 'missing_404'},
        inventory_urls=[snaps[0]['source_url']],
    )
    before_bytes = store.path.read_bytes()
    cfg = base_config(tmp_path, output=col, database=store.path, skip_collect=True, max_withdrawals=2)
    held = sdr.run_scheduled_refresh(cfg)

    assert held['exit_code'] == sdr.EXIT_HELD_FOR_REVIEW
    assert held['decision'] == 'held_for_review'
    assert held['safety_guards']['passed'] is False
    assert any(r['code'] == 'withdrawals_exceed_max' for r in held['safety_guards']['reasons'])
    assert held['backup'] is None
    assert held['operator_next_steps']
    assert '--approve-withdrawals' in ' '.join(held['operator_next_steps'])
    # Zero writes to SQLite!
    assert store.path.read_bytes() == before_bytes
    assert not cfg['backup_root'].exists()

    # Operator explicitly approves that exact staged directory.
    approved_cfg = {**cfg, 'approve_withdrawals': True}
    applied = sdr.run_scheduled_refresh(approved_cfg)
    assert applied['exit_code'] == sdr.EXIT_OK
    assert applied['decision'] == 'applied'
    assert applied['apply_summary']['applied_withdrawn'] == 3
    assert applied['safety_guards']['overridden_reasons']
    with store.connect() as db:
        published_count = db.execute('SELECT count(*) FROM books WHERE published=1').fetchone()[0]
        assert published_count == 1


def test_scheduled_refresh_holds_on_inventory_drop_ratio_and_rejection_spike(tmp_path):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    snaps = [make_snapshot(uid, title=f'Book {idx}') for idx, uid in enumerate((ID_A, ID_B, ID_C, ID_D, ID_E), start=1)]
    dspace_catalog.import_books(
        store.connect,
        [dspace_catalog.normalize_snapshot(s, published=True) for s in snaps],
        snapshot_hashes={s['source_url']: s['sha256'] for s in snaps},
    )
    # 2 items removed (40% drop -> trips min_inventory_ratio=0.85 and max_withdrawal_ratio=0.05 even with high max_withdrawals).
    bad_snap = make_snapshot(ID_F, title='')
    col = write_collection(
        tmp_path / 'runtime' / 'uth-dspace',
        [snaps[0], snaps[1], snaps[2], bad_snap],
        unavailable={ID_D: 'missing_404', ID_E: 'missing_404'},
        inventory_urls=[snaps[0]['source_url'], snaps[1]['source_url'], snaps[2]['source_url'], bad_snap['source_url']],
    )
    before_bytes = store.path.read_bytes()
    cfg = base_config(
        tmp_path,
        output=col,
        database=store.path,
        skip_collect=True,
        max_withdrawals=10,
        max_withdrawal_ratio=0.05,
        min_inventory_ratio=0.85,
        min_catalog_for_ratio=5,
        max_rejected=0,
    )
    result = sdr.run_scheduled_refresh(cfg)
    assert result['exit_code'] == sdr.EXIT_HELD_FOR_REVIEW
    codes = {r['code'] for r in result['safety_guards']['reasons']}
    assert 'inventory_drop_below_floor' in codes
    assert 'withdrawals_exceed_ratio' in codes
    assert 'rejected_exceed_max' in codes
    assert store.path.read_bytes() == before_bytes


def test_scheduled_refresh_aborts_safely_when_collector_or_refresh_lock_is_held(tmp_path):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    snap = make_snapshot(ID_A, title='Locked Book')
    dspace_catalog.import_books(store.connect, [dspace_catalog.normalize_snapshot(snap, published=True)])
    col = write_collection(tmp_path / 'runtime' / 'uth-dspace', [snap])
    before_bytes = store.path.read_bytes()
    cfg = base_config(tmp_path, output=col, database=store.path, skip_collect=False)

    # 1. Collector lock held by another process.
    with collect_dspace.collection_lock(col):
        res_collector = sdr.run_scheduled_refresh(cfg)
    assert res_collector['exit_code'] == sdr.EXIT_LOCK_HELD
    assert res_collector['decision'] == 'aborted_lock_held'
    assert store.path.read_bytes() == before_bytes

    # 2. Scheduled refresh lock held by another wrapper process.
    with sdr.refresh_lock(col):
        res_wrapper = sdr.run_scheduled_refresh({**cfg, 'skip_collect': True})
    assert res_wrapper['exit_code'] == sdr.EXIT_LOCK_HELD
    assert res_wrapper['decision'] == 'aborted_lock_held'
    assert store.path.read_bytes() == before_bytes


def test_scheduled_refresh_aborts_safely_on_upstream_outage_and_incomplete_collection(tmp_path, monkeypatch):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    snap = make_snapshot(ID_A, title='Existing Book')
    dspace_catalog.import_books(store.connect, [dspace_catalog.normalize_snapshot(snap, published=True)])
    out_dir = tmp_path / 'runtime' / 'uth-dspace'
    before_bytes = store.path.read_bytes()

    monkeypatch.setattr(collect_dspace.network, '_public_ip', lambda host: '93.184.216.34')
    monkeypatch.setattr(collect_dspace.time, 'sleep', lambda seconds: None)

    def outage_handler(request):
        return httpx.Response(503, text='Upstream Maintenance')

    monkeypatch.setattr(collect_dspace.network, '_client', lambda: httpx.Client(transport=httpx.MockTransport(outage_handler)))
    cfg = base_config(tmp_path, output=out_dir, database=store.path, skip_collect=False)
    res = sdr.run_scheduled_refresh(cfg)

    assert res['exit_code'] == sdr.EXIT_COLLECTION_FAILED
    assert res['decision'] == 'aborted_collection_failed'
    assert store.path.read_bytes() == before_bytes
    assert not cfg['backup_root'].exists()

    # Incomplete collection on --skip-collect also aborts safely without writes.
    incomplete_dir = write_collection(tmp_path / 'runtime' / 'incomplete', [make_snapshot(ID_B)], complete=False, failed=1)
    res_inc = sdr.run_scheduled_refresh(base_config(tmp_path, output=incomplete_dir, database=store.path, skip_collect=True))
    assert res_inc['exit_code'] == sdr.EXIT_COLLECTION_FAILED
    assert res_inc['decision'] == 'aborted_collection_incomplete'
    assert store.path.read_bytes() == before_bytes


def test_scheduled_refresh_aborts_before_apply_if_backup_fails_and_prunes_only_scheduled_backups(tmp_path, monkeypatch):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    col = write_collection(tmp_path / 'runtime' / 'uth-dspace', [make_snapshot(ID_A, title='Fresh Book')])
    before_bytes = store.path.read_bytes()

    monkeypatch.setattr(
        sdr,
        'create_sqlite_backup',
        lambda *args, **kwargs: {'status': 'verification_failed', 'verified': False, 'error': 'quick_check_failed'},
    )
    cfg = base_config(tmp_path, output=col, database=store.path, skip_collect=True)
    res = sdr.run_scheduled_refresh(cfg)
    assert res['exit_code'] == sdr.EXIT_BACKUP_FAILED
    assert res['decision'] == 'aborted_backup_failed'
    assert store.path.read_bytes() == before_bytes

    # Verify backup retention pruning touches only dspace-refresh-* dirs.
    broot = tmp_path / 'backups'
    for name in (
        'dspace-refresh-20261201T031500Z-aaa',
        'dspace-refresh-20261202T031500Z-bbb',
        'dspace-refresh-20261203T031500Z-ccc',
        'dspace-refresh-20261204T031500Z-ddd',
        'manual-before-upgrade',
    ):
        d = broot / name
        d.mkdir(parents=True)
        with closing(sqlite3.connect(d / 'library.sqlite3')) as db:
            db.execute('CREATE TABLE books(id INTEGER PRIMARY KEY)')
    pruned = sdr.prune_old_backups(broot, keep_backups=2)
    assert set(pruned) == {'dspace-refresh-20261201T031500Z-aaa', 'dspace-refresh-20261202T031500Z-bbb'}
    remaining = {p.name for p in broot.iterdir()}
    assert remaining == {
        'dspace-refresh-20261203T031500Z-ccc',
        'dspace-refresh-20261204T031500Z-ddd',
        'manual-before-upgrade',
    }


def test_reindex_modes_auto_defers_qdrant_lock_while_cli_fails(tmp_path, monkeypatch):
    db_path = tmp_path / 'runtime' / 'library.sqlite3'
    Store(db_path)

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args[0],
            1,
            stdout='',
            stderr='RuntimeError: Storage folder runtime/vectors is already accessed by another instance of Qdrant client',
        )

    monkeypatch.setattr(sdr.subprocess, 'run', fake_run)
    auto_res = sdr.run_books_reindex(db_path, 'auto', published_mutations=1)
    assert auto_res['status'] == 'deferred_qdrant_locked'

    cli_res = sdr.run_books_reindex(db_path, 'cli', published_mutations=1)
    assert cli_res['status'] == 'failed'

    skipped = sdr.run_books_reindex(db_path, 'cli', published_mutations=0)
    assert skipped['status'] == 'skipped_no_published_changes'


def test_cli_config_status_and_path_guards(tmp_path, capsys):
    store = Store(tmp_path / 'runtime' / 'library.sqlite3')
    col = write_collection(tmp_path / 'runtime' / 'uth-dspace', [make_snapshot(ID_A, title='CLI Book')])
    runs_dir = col / 'runs'

    # --status before any run returns exit 1 with never_run.
    rc = sdr.main(['--status', '--output', str(col), '--database', str(store.path)])
    assert rc == 1
    st0 = json.loads(capsys.readouterr().out)
    assert st0['status'] == 'never_run'

    # Run via CLI using example config file + CLI overrides (--skip-collect --reindex off).
    example_cfg = ROOT / 'scripts' / 'schedule' / 'dspace-refresh.config.example.json'
    rc1 = sdr.main([
        '--config', str(example_cfg),
        '--skip-collect',
        '--output', str(col),
        '--database', str(store.path),
        '--reindex', 'off',
    ])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1['decision'] == 'applied'
    assert out1['summary']['applied_imported'] == 1

    # --status after successful run returns 0 with status == ok.
    rc_st = sdr.main(['--status', '--runs-dir', str(runs_dir), '--output', str(col), '--database', str(store.path)])
    assert rc_st == 0
    st1 = json.loads(capsys.readouterr().out)
    assert st1['status'] == 'ok'
    assert st1['latest_decision'] == 'applied'
    assert st1['consecutive_non_ok'] == 0

    # Reject unsafe report targets inside records/ or overwriting SQLite/WAL/SHM/journal.
    for bad in (
        col / 'records' / 'bad.json',
        store.path,
        Path(str(store.path) + '-wal'),
        Path(str(store.path) + '-shm'),
        Path(str(store.path) + '-journal'),
    ):
        with pytest.raises(SystemExit) as exc:
            sdr.main(['--skip-collect', '--output', str(col), '--database', str(store.path), '--report', str(bad)])
        assert exc.value.code == 2


def test_os_scheduler_definitions_are_valid_and_reference_wrapper():
    win_dir = ROOT / 'scripts' / 'schedule' / 'windows'
    linux_dir = ROOT / 'scripts' / 'schedule' / 'linux'
    xml_path = win_dir / 'dspace-refresh-task.xml'
    tree = ET.fromstring(xml_path.read_text(encoding='utf-8'))
    ns = {'t': 'http://schemas.microsoft.com/windows/2004/02/mit/task'}
    assert tree.find('.//t:ScheduleByDay/t:DaysInterval', ns).text == '1'
    assert tree.find('.//t:Settings/t:MultipleInstancesPolicy', ns).text == 'IgnoreNew'
    assert 'run-dspace-refresh.ps1' in tree.find('.//t:Actions/t:Exec/t:Arguments', ns).text

    assert (win_dir / 'run-dspace-refresh.ps1').is_file()
    assert (win_dir / 'register-task.ps1').is_file()
    assert 'scheduled_dspace_refresh.py' in (win_dir / 'run-dspace-refresh.ps1').read_text(encoding='utf-8')

    service_text = (linux_dir / 'uth-dspace-refresh.service').read_text(encoding='utf-8')
    timer_text = (linux_dir / 'uth-dspace-refresh.timer').read_text(encoding='utf-8')
    cron_text = (linux_dir / 'dspace-refresh.cron').read_text(encoding='utf-8')
    assert 'scheduled_dspace_refresh.py' in service_text
    assert 'OnCalendar=' in timer_text
    assert 'scheduled_dspace_refresh.py' in cron_text
    assert 'flock -n' in cron_text
