"""Comprehensive tests for optional PDF OCR import and controlled OPAC/DSpace Admin Sync."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import types
from datetime import UTC, datetime

import pytest
from app.main import create_app
from app.services import catalog_sync, dspace_catalog, ocr_service, opac_availability
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient
from pypdf import PdfWriter

PASSWORD = 'Sync-OCR-Test-Password-2026!'
HEADERS = {'X-Requested-With': 'LibraryAssistant'}


def _blank_pdf_bytes(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=400, height=600)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _dspace_snapshot(uid: str, title: str, *, author: str = 'Nguyễn Văn A', year: str = '2025') -> dict:
    record = {
        'uuid': uid,
        'name': title,
        'type': 'item',
        'inArchive': True,
        'withdrawn': False,
        'discoverable': True,
        'lastModified': '2025-11-10T06:00:00.000+00:00',
        'metadata': {
            'dc.contributor.author': [{'value': author}],
            'dc.date.issued': [{'value': year}],
            'dc.subject': [{'value': 'Kỹ thuật giao thông'}],
            'dc.type': [{'value': 'Luận văn'}],
        },
    }
    sha = hashlib.sha256(
        json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()
    return {
        'source_url': dspace_catalog.DSPACE_URL_PREFIX + uid,
        'fetched_at': datetime.now(UTC).isoformat(),
        'sha256': sha,
        'record': record,
    }


def _write_dspace_staging(
    root,
    snapshots: list[dict],
    *,
    unavailable: dict[str, str] | None = None,
    complete: bool = True,
):
    dspace_dir = root / 'uth-dspace'
    records_dir = dspace_dir / 'records'
    unavail_dir = dspace_dir / 'unavailable'
    records_dir.mkdir(parents=True, exist_ok=True)
    unavail_dir.mkdir(parents=True, exist_ok=True)
    inv_urls: list[str] = []
    for snap in snapshots:
        uid = snap['record']['uuid']
        (records_dir / f'{uid}.json').write_text(json.dumps(snap, ensure_ascii=False), encoding='utf-8')
        inv_urls.append(snap['source_url'])
    for uid, status in (unavailable or {}).items():
        (unavail_dir / f'{uid}.json').write_text(
            json.dumps({
                'source_url': dspace_catalog.DSPACE_URL_PREFIX + uid,
                'status': status,
                'checked_at': datetime.now(UTC).isoformat(),
            }),
            encoding='utf-8',
        )
    (dspace_dir / 'inventory.json').write_text(
        json.dumps({
            'source': 'https://thuvienso.ut.edu.vn/sitemap_index.xml',
            'checked_at': datetime.now(UTC).isoformat(),
            'items': sorted(inv_urls),
        }),
        encoding='utf-8',
    )
    (dspace_dir / 'manifest.json').write_text(
        json.dumps({
            'recorded_at': datetime.now(UTC).isoformat(),
            'inventory_total': len(inv_urls),
            'target': len(inv_urls) if complete else max(0, len(inv_urls) - 1),
            'collected': len(snapshots),
            'fetched': len(snapshots),
            'reused': 0,
            'failed': 0 if complete else 1,
            'restricted': sum(1 for v in (unavailable or {}).values() if v == 'restricted_401'),
            'remaining': 0 if complete else 1,
            'complete': complete,
            'stopped': False,
        }),
        encoding='utf-8',
    )
    return dspace_dir


def _write_opac_pack(root, pack_name: str, rows: list[dict]):
    pack_dir = root / pack_name
    pack_dir.mkdir(parents=True, exist_ok=True)
    raw = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows).encode('utf-8')
    jsonl = pack_dir / 'catalog-listings.jsonl'
    manifest = pack_dir / 'catalog-listings-manifest.json'
    jsonl.write_bytes(raw)
    manifest.write_text(
        json.dumps({'records': len(rows), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}),
        encoding='utf-8',
    )
    return jsonl, manifest


def _opac_row(item_id: str, title: str) -> dict:
    return {
        'id': item_id,
        'title': title,
        'fields': {
            'Tác giả': ['Trần Văn B'],
            'Thông tin xuất bản': ['TP.HCM: GTVT, 2024'],
            'Từ khóa': ['Hàng hải; Logistics'],
            'Dạng tài liệu': ['Sách truyền thống'],
        },
        'source_url': f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={item_id}',
        'fetched_at': '2026-11-01T18:00:00+00:00',
        'categories': ['1'],
    }


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ENABLE_CIRCULATION', 'true')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as admin_client:
        res = admin_client.post('/api/auth/register', json={
            'email': 'admin.sync@ut.edu.vn',
            'name': 'Quản trị Đồng bộ',
            'password': PASSWORD,
        })
        assert res.status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='admin.sync@ut.edu.vn'")
        # Create a librarian and a reader for RBAC assertions
        assert admin_client.post('/api/admin/users', json={
            'email': 'librarian.sync@ut.edu.vn',
            'name': 'Thủ thư Đồng bộ',
            'password': PASSWORD,
            'role': 'librarian',
        }).status_code == 201
        assert admin_client.post('/api/admin/users', json={
            'email': 'reader.sync@ut.edu.vn',
            'name': 'Bạn đọc Thử nghiệm',
            'password': PASSWORD,
            'role': 'reader',
        }).status_code == 201
        yield app, admin_client, tmp_path


def test_pypdfium2_renders_blank_pdf_to_png():
    pdf_bytes = _blank_pdf_bytes(pages=2)
    rendered = ocr_service.render_pdf_pages_png(pdf_bytes, [1, 2], dpi=120)
    assert set(rendered) == {1, 2}
    for png in rendered.values():
        assert png.startswith(b'\x89PNG\r\n\x1a\n')
        assert len(png) > 64


def test_pdf_ocr_fallback_and_toggle_in_knowledge_import(app_env, monkeypatch):
    _, admin_client, _ = app_env
    blank_pdf = _blank_pdf_bytes(pages=1)

    monkeypatch.setattr(ocr_service, 'ocr_status', lambda: {
        'configured': True,
        'engine': 'tesseract',
        'languages': ['vie', 'eng'],
        'active_lang': 'vie+eng',
        'vietnamese_ready': True,
        'renderer': 'pypdfium2',
        'max_pages': 20,
        'detail': 'Tesseract sẵn sàng (vie+eng)',
    })
    monkeypatch.setattr(
        ocr_service,
        'ocr_image_bytes',
        lambda png_bytes, status=None: (
            'Quy định mượn sách phòng đọc\nSinh viên UTH được mượn tối đa 5 cuốn sách giáo trình trong 14 ngày.',
            'tesseract',
        ),
    )

    # 1. With enable_ocr='true' -> OCR extracts Vietnamese content and tags origin with (OCR)
    res_on = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('scan-noi-quy.pdf', blank_pdf, 'application/pdf'))],
        data={
            'source_url': 'https://lic.ut.edu.vn/noi-quy/',
            'checked_at': today().isoformat(),
            'enable_ocr': 'true',
        },
    )
    assert res_on.status_code == 200, res_on.text
    payload_on = res_on.json()
    assert payload_on['summary']['total'] == 1
    assert payload_on['files'][0]['ocr_pages'] == 1
    assert payload_on['files'][0]['ocr_engine'] == 'tesseract'
    assert '(OCR)' in payload_on['items'][0]['origin']
    assert '5 cuốn sách giáo trình' in payload_on['items'][0]['data']['answer']

    # 2. With enable_ocr='false' -> skips OCR and warns about scanned pages
    res_off = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('scan-noi-quy.pdf', blank_pdf, 'application/pdf'))],
        data={
            'source_url': 'https://lic.ut.edu.vn/noi-quy/',
            'checked_at': today().isoformat(),
            'enable_ocr': 'false',
        },
    )
    assert res_off.status_code == 200
    payload_off = res_off.json()
    assert payload_off['summary']['total'] == 0
    assert payload_off['files'][0]['ocr_pages'] == 0
    assert payload_off['files'][0]['needs_ocr_pages'] == 1
    assert any('OCR' in w for w in payload_off['warnings'])

    # 3. With OCR unconfigured -> graceful degradation with warning
    monkeypatch.setattr(ocr_service, 'ocr_status', lambda: {
        'configured': False,
        'engine': 'none',
        'languages': [],
        'vietnamese_ready': False,
        'renderer': 'pypdfium2',
        'max_pages': 20,
        'detail': 'Chưa cài Tesseract OCR.',
    })
    res_unconf = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('scan-noi-quy.pdf', blank_pdf, 'application/pdf'))],
        data={
            'source_url': 'https://lic.ut.edu.vn/noi-quy/',
            'checked_at': today().isoformat(),
            'enable_ocr': 'true',
        },
    )
    assert res_unconf.status_code == 200
    assert res_unconf.json()['summary']['total'] == 0
    assert any('chưa cài Tesseract OCR' in w for w in res_unconf.json()['warnings'])


def test_ocr_status_endpoint_rbac_and_admin_status_tile(app_env):
    app, admin_client, _ = app_env

    status_resp = admin_client.get('/api/admin/status')
    assert status_resp.status_code == 200
    assert 'ocr' in status_resp.json()
    assert {'configured', 'engine', 'vietnamese_ready', 'renderer', 'max_pages', 'detail'} <= set(status_resp.json()['ocr'])

    ocr_admin = admin_client.get('/api/admin/ocr/status')
    assert ocr_admin.status_code == 200

    with TestClient(app, headers=HEADERS) as lib_client:
        assert lib_client.post('/api/auth/login', json={'email': 'librarian.sync@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        assert lib_client.get('/api/admin/ocr/status').status_code == 200

    with TestClient(app, headers=HEADERS) as reader_client:
        assert reader_client.post('/api/auth/login', json={'email': 'reader.sync@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        assert reader_client.get('/api/admin/ocr/status').status_code == 403


def test_dspace_sync_dry_run_apply_and_safety_guards(app_env):
    app, admin_client, tmp_path = app_env

    # No staging folder yet -> 404
    missing_res = admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': False})
    assert missing_res.status_code == 404

    uid_new = 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa'
    uid_withdraw = 'bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb'
    with app.state.db() as db:
        save_book(db, BookInput(
            title='Tài liệu số cũ sẽ bị thu hồi',
            author='Tác giả Cũ',
            year='2022',
            kind='digital',
            subjects='Hàng hải',
            description='Tài liệu số DSpace',
            source_url=dspace_catalog.DSPACE_URL_PREFIX + uid_withdraw,
            checked_at=today(),
            published=True,
        ))

    _write_dspace_staging(
        tmp_path,
        [_dspace_snapshot(uid_new, 'Luận văn Tự động hóa Cảng biển')],
        unavailable={uid_withdraw: 'not_found_404'},
        complete=True,
    )

    # Overview reflects staging counts & catalog totals
    overview = admin_client.get('/api/admin/sync')
    assert overview.status_code == 200
    ov = overview.json()
    assert ov['catalog']['dspace_total'] == 1
    assert ov['dspace']['exists'] is True
    assert ov['dspace']['records_count'] == 1
    assert ov['dspace']['manifest']['complete'] is True

    # Dry-run succeeds, does not write DB, and sanitizes collection.directory
    with app.state.db() as db:
        books_before = db.execute('SELECT count(*) FROM books').fetchone()[0]
    dry = admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': False, 'publish_new': False})
    assert dry.status_code == 200, dry.text
    dry_data = dry.json()
    assert dry_data['applied'] is False
    assert dry_data['collection']['directory'] == 'uth-dspace'
    assert dry_data['summary']['new'] == 1
    assert dry_data['summary']['withdrawn'] == 1
    with app.state.db() as db:
        assert db.execute('SELECT count(*) FROM books').fetchone()[0] == books_before

    # Apply writes new record as draft and withdraws unavailable record to draft
    applied = admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': True, 'publish_new': False})
    assert applied.status_code == 200, applied.text
    app_data = applied.json()
    assert app_data['applied'] is True
    assert app_data['summary']['applied_imported'] == 1
    assert app_data['summary']['applied_withdrawn'] == 1
    assert (tmp_path / 'uth-dspace' / 'dspace-reconcile-report.json').is_file()

    with app.state.db() as db:
        new_row = db.execute('SELECT title, published FROM books WHERE source_url=?', (dspace_catalog.DSPACE_URL_PREFIX + uid_new,)).fetchone()
        old_row = db.execute('SELECT published FROM books WHERE source_url=?', (dspace_catalog.DSPACE_URL_PREFIX + uid_withdraw,)).fetchone()
        assert new_row['title'] == 'Luận văn Tự động hóa Cảng biển' and new_row['published'] == 0
        assert old_row['published'] == 0

    # Incomplete collection -> dry-run allowed, apply rejected (409)
    _write_dspace_staging(tmp_path, [_dspace_snapshot(uid_new, 'Luận văn Tự động hóa Cảng biển')], complete=False)
    assert admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': False}).status_code == 200
    assert admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': True}).status_code == 409

    # >10 withdrawals safety guard -> 409 without confirm_withdrawals, 200 with confirm_withdrawals=True
    bulk_unavail: dict[str, str] = {}
    with app.state.db() as db:
        for i in range(11):
            uid = f'cccccccc-0000-4000-8000-{i:012d}'
            save_book(db, BookInput(
                title=f'Tài liệu số thu hồi #{i}',
                author='Tác giả',
                year='2023',
                kind='digital',
                subjects='Khoa học',
                description='Mô tả',
                source_url=dspace_catalog.DSPACE_URL_PREFIX + uid,
                checked_at=today(),
                published=True,
            ))
            bulk_unavail[uid] = 'withdrawn_410'

    _write_dspace_staging(
        tmp_path,
        [_dspace_snapshot(uid_new, 'Luận văn Tự động hóa Cảng biển')],
        unavailable=bulk_unavail,
        complete=True,
    )
    blocked = admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': True, 'confirm_withdrawals': False})
    assert blocked.status_code == 409
    confirmed = admin_client.post('/api/admin/sync/dspace/reconcile', json={'apply': True, 'confirm_withdrawals': True})
    assert confirmed.status_code == 200
    assert confirmed.json()['summary']['applied_withdrawn'] == 11


def test_opac_pack_sync_dry_run_apply_security_and_cache_clear(app_env):
    _, admin_client, tmp_path = app_env
    jsonl, _ = _write_opac_pack(tmp_path, 'opac-pack-2026', [
        _opac_row('9001', 'Kỹ thuật tàu thủy hiện đại'),
        _opac_row('9002', 'Quản trị chuỗi cung ứng cảng biển'),
    ])

    overview = admin_client.get('/api/admin/sync').json()
    assert [p['name'] for p in overview['opac']['packs']] == ['opac-pack-2026']
    assert overview['opac']['packs'][0]['records'] == 2

    # Dry-run
    dry = admin_client.post('/api/admin/sync/opac/import', json={'pack': 'opac-pack-2026', 'apply': False, 'publish': False})
    assert dry.status_code == 200, dry.text
    assert dry.json()['applied'] is False
    assert dry.json()['new_count'] == 2
    assert dry.json()['existing_count'] == 0

    # Apply
    applied = admin_client.post('/api/admin/sync/opac/import', json={'pack': 'opac-pack-2026', 'apply': True, 'publish': False})
    assert applied.status_code == 200, applied.text
    assert applied.json()['applied'] is True
    assert applied.json()['imported'] == 2
    assert applied.json()['skipped_existing'] == 0

    # Re-dry-run reports 0 new, 2 existing
    dry2 = admin_client.post('/api/admin/sync/opac/import', json={'pack': 'opac-pack-2026', 'apply': False})
    assert dry2.status_code == 200
    assert dry2.json()['new_count'] == 0
    assert dry2.json()['existing_count'] == 2

    # Path traversal blocked (422)
    assert admin_client.post('/api/admin/sync/opac/import', json={'pack': '../outside', 'apply': False}).status_code == 422
    assert admin_client.post('/api/admin/sync/opac/import', json={'pack': 'a/b', 'apply': False}).status_code == 422

    # Tampered SHA-256 rejected (422)
    jsonl.write_bytes(jsonl.read_bytes() + b' ')
    tampered = admin_client.post('/api/admin/sync/opac/import', json={'pack': 'opac-pack-2026', 'apply': False})
    assert tampered.status_code == 422

    # OPAC availability cache clear
    opac_availability.clear_cache()
    opac_availability._cache['https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9001'] = (
        time.monotonic() + 300,
        {
            'status': 'available',
            'available_copies': 2,
            'total_copies': 3,
            'checked_at': '2026-12-13T00:00:00Z',
        },
    )
    assert opac_availability.cache_stats()['entries'] == 1
    cleared = admin_client.post('/api/admin/sync/opac/cache-clear')
    assert cleared.status_code == 200
    assert cleared.json() == {'ok': True, 'cleared': 1}
    assert opac_availability.cache_stats()['entries'] == 0


def test_dspace_background_collect_and_concurrency_guard(app_env, monkeypatch):
    _, admin_client, _ = app_env
    started = threading.Event()
    release = threading.Event()

    def fake_collect(directory, *, limit=None, refresh='lastmod', verify_missing_urls=()):
        started.set()
        release.wait(timeout=5)
        return {'fetched': 3, 'reused': 12, 'failed': 0, 'restricted': 1, 'complete': True, 'stopped': False}

    fake_mod = types.SimpleNamespace(collect=fake_collect)
    monkeypatch.setattr(catalog_sync, '_load_collect_dspace_module', lambda: fake_mod)

    first = admin_client.post('/api/admin/sync/dspace/collect', json={'refresh': 'lastmod', 'limit': 25})
    assert first.status_code == 202, first.text
    assert first.json()['running'] is True
    assert started.wait(timeout=3)

    # Concurrent start rejected with 409
    second = admin_client.post('/api/admin/sync/dspace/collect', json={'refresh': 'lastmod'})
    assert second.status_code == 409

    release.set()
    deadline = time.monotonic() + 5
    final_task = None
    while time.monotonic() < deadline:
        ov = admin_client.get('/api/admin/sync').json()
        final_task = ov['active_task']
        if not final_task['running']:
            break
        time.sleep(0.05)

    assert final_task is not None
    assert final_task['running'] is False
    assert final_task['status'] == 'done'
    assert final_task['summary']['fetched'] == 3
    assert final_task['summary']['complete'] is True


def test_librarian_denied_all_sync_endpoints_and_audit_sync_filter(app_env):
    app, admin_client, _ = app_env

    # Trigger one sync audit event so category=sync has a row
    assert admin_client.post('/api/admin/sync/opac/cache-clear').status_code == 200
    audit_sync = admin_client.get('/api/admin/audit?category=sync')
    assert audit_sync.status_code == 200
    actions = [row['action'] for row in audit_sync.json()['items']]
    assert 'sync.opac.cache_clear' in actions
    assert all(a.startswith('sync.') or a in {'book.opac_import', 'book.dspace_reconcile'} for a in actions)

    # Librarian must get 403 on every /api/admin/sync* route
    with TestClient(app, headers=HEADERS) as lib_client:
        assert lib_client.post('/api/auth/login', json={'email': 'librarian.sync@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        calls = [
            ('GET', '/api/admin/sync', None),
            ('POST', '/api/admin/sync/dspace/reconcile', {'apply': False}),
            ('POST', '/api/admin/sync/dspace/collect', {'refresh': 'lastmod'}),
            ('POST', '/api/admin/sync/opac/import', {'pack': 'opac-pack-2026', 'apply': False}),
            ('POST', '/api/admin/sync/opac/cache-clear', None),
        ]
        for method, path, body in calls:
            resp = lib_client.request(method, path, json=body)
            assert resp.status_code == 403, (method, path, resp.status_code)
