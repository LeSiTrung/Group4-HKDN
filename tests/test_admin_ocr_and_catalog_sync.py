"""Comprehensive tests for optional PDF OCR import and controlled OPAC/DSpace Admin Sync."""

from __future__ import annotations

import hashlib
import io
import json
import os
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
from PIL import Image, ImageDraw, ImageFont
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


def test_real_vietnamese_scan_preview(app_env, monkeypatch):
    monkeypatch.setenv('OCR_ENGINE', 'tesseract')
    monkeypatch.setenv('OCR_LANG', 'vie+eng')
    if not ocr_service.ocr_status()['vietnamese_ready']:
        if os.getenv('REQUIRE_VIE_OCR') == '1':
            pytest.fail('Missing Tesseract vie data')
        pytest.skip('Requires Tesseract with Vietnamese data')
    font = ImageFont.truetype('arial.ttf' if os.name == 'nt' else 'DejaVuSans.ttf', 48)
    page = Image.new('RGB', (1800, 480), 'white')
    draw = ImageDraw.Draw(page)
    draw.text((90, 80), 'Quy định mượn sách tại thư viện', font=font, fill='black')
    draw.text((90, 180), 'Sinh viên được mượn tối đa 5 cuốn sách trong 14 ngày.', font=font, fill='black')
    scan = io.BytesIO()
    page.save(scan, format='PDF', resolution=200, quality=95)
    _, client, _ = app_env
    result = client.post(
        '/api/admin/knowledge/import/parse',
        files={'files': ('scan.pdf', scan.getvalue(), 'application/pdf')},
        data={'source_url': 'https://lic.ut.edu.vn/noi-quy/', 'enable_ocr': 'true'},
    )
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload['files'][0]['ocr_pages'] == 1
    assert payload['files'][0]['needs_ocr_pages'] == 0
    assert '(OCR)' in payload['items'][0]['origin']
    answer = payload['items'][0]['data']['answer']
    assert 'mượn tối đa 5 cuốn sách' in answer and '14 ngày' in answer, answer
    books = client.post(
        '/api/admin/books/import/parse',
        files={'files': ('scan.pdf', scan.getvalue(), 'application/pdf')},
        data={'source_url': 'https://lic.ut.edu.vn/noi-quy/', 'enable_ocr': 'true'},
    )
    assert books.status_code == 200, books.text
    book = books.json()['items'][0]
    assert '(OCR)' in book['origin']
    assert '14 ngày' in book['data']['description']


def test_ocr_keeps_good_pages_and_reports_limits(monkeypatch):
    monkeypatch.setattr(ocr_service, 'ocr_status', lambda: {
        'configured': True, 'engine': 'tesseract', 'max_pages': 3, 'vietnamese_ready': False,
    })
    calls = []

    def render(raw, pages):
        calls.append(pages)
        if pages == [2]:
            raise ValueError('bad page')
        return {pages[0]: b'image'}

    monkeypatch.setattr(ocr_service, 'render_pdf_pages_png', render)
    monkeypatch.setattr(ocr_service, 'ocr_image_bytes', lambda img, status: ('text', 'tesseract'))
    result = ocr_service.ocr_pdf_pages(b'pdf', [1, 2, 3, 4], max_pages=500)
    assert calls == [[1], [2], [3]]
    assert result['texts'] == {1: 'text', 3: 'text'}
    assert result['skipped_pages'] == 1
    assert all(part in result['warning'] for part in ('trang 2', 'bỏ qua 1', 'tiếng Việt'))


def test_tesseract_reports_active_language(monkeypatch):
    monkeypatch.setenv('OCR_ENGINE', 'tesseract')
    monkeypatch.setenv('OCR_LANG', 'eng')
    monkeypatch.setattr(ocr_service, '_tesseract_binary', lambda: 'tesseract')
    monkeypatch.setattr(ocr_service, '_tesseract_langs', lambda _: ('vie', 'eng'))
    assert not ocr_service.ocr_status()['vietnamese_ready']
    for langs in ((), ('osd',)):
        monkeypatch.setattr(ocr_service, '_tesseract_langs', lambda _, langs=langs: langs)
        assert not ocr_service.ocr_status()['configured']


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
    assert any('Chưa cài Tesseract OCR' in w for w in res_unconf.json()['warnings'])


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


def _draft(title):
    return {'title': title, 'question': title, 'answer': 'Trả lời cho ' + title,
            'category': 'general', 'status': 'reviewed_public', 'source_url': 'https://lic.ut.edu.vn/quy-dinh/',
            'source_title': 'Thư viện', 'checked_at': today().isoformat(), 'published': False}


def test_editorial_approval_roles_history_and_undo(app_env):
    app, admin, _ = app_env
    root = '/api/admin/knowledge'
    with TestClient(app, headers=HEADERS) as lib:
        assert lib.post('/api/auth/login', json={'email': 'librarian.sync@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        entry = _draft('Mượn bao nhiêu cuốn?')
        published = dict(entry, published=True)
        assert lib.post(root, json=published).status_code == 403
        assert lib.post(root + '/import', json={'items': [entry, published]}).status_code == 403
        assert not lib.get('/api/admin/imports').json()
        key = lib.post(root + '/import', json={'items': [entry]}).json()['ids'][0]
        batch = lib.get('/api/admin/imports').json()[0]['id']
        url = f'{root}/{key}'
        review = url + '/review'
        assert lib.post(review, json={'action': 'submit'}).status_code == 200
        assert lib.post(review, json={'action': 'approve'}).status_code == 403
        assert admin.put(url, json=published).status_code == 409
        assert admin.delete(url).status_code == 409
        assert admin.post(root + '/bulk', json={'ids': [key], 'action': 'publish'}).status_code == 409
        assert admin.post(review, json={'action': 'return'}).status_code == 422
        assert admin.post(review, json={'action': 'return', 'note': 'Sửa nguồn'}).status_code == 200
        assert lib.get(root).json()[0]['review_note'] == 'Sửa nguồn'
        assert lib.put(url, json=dict(entry, answer='Đã cập nhật')).status_code == 200
        assert lib.post(review, json={'action': 'submit'}).status_code == 200
        assert admin.post(review, json={'action': 'approve'}).status_code == 200
        assert admin.get(root).json()[0]['published']
        assert lib.put(url, json=entry).status_code == 403
        assert lib.delete(url).status_code == 403
        assert admin.post(f'/api/admin/imports/{batch}/undo').status_code == 409
        versions = admin.get(url + '/versions').json()
        assert len(versions) == 2
        restore = url + '/versions/' + str(versions[-1]['id']) + '/restore'
        assert lib.post(restore).status_code == 403
        assert admin.post(restore).status_code == 200
        restored = admin.get(root).json()[0]
        assert not restored['published'] and restored['answer'] == entry['answer']


def test_import_undo_atomic_and_duplicates(app_env):
    app, admin, _ = app_env
    root = '/api/admin/knowledge'
    entries = [_draft('Sách mượn ở đâu?'), _draft('Sách mượn ở đâu!')]
    ids = admin.post(root + '/import', json={'items': entries}).json()['ids']
    pairs = admin.get(root + '/similar').json()['pairs']
    assert any({p['left']['id'], p['right']['id']} == set(ids) for p in pairs)
    batch = admin.get('/api/admin/imports').json()[0]['id']
    url = f'/api/admin/imports/{batch}/undo'
    assert admin.put(f'{root}/{ids[-1]}', json=_draft('Đã sửa')).status_code == 200
    assert admin.post(url).status_code == 409
    assert set(ids) <= {row['id'] for row in admin.get(root).json()}
    admin.post(root + '/import', json={'items': [_draft('Mục có thể gỡ')]})
    batch = admin.get('/api/admin/imports').json()[0]['id']
    assert admin.post(f'/api/admin/imports/{batch}/undo').status_code == 200
    assert admin.post(f'/api/admin/imports/{batch}/undo').status_code == 409
    books = '/api/admin/books/import/batch'
    book = {'title': 'Bản cũ', 'source_url': 'https://lic.ut.edu.vn/book/1', 'checked_at': today().isoformat()}
    assert admin.post(books, json={'items': [book]}).status_code == 201
    changed = dict(book, title='Bản mới')
    added = dict(book, source_url=book['source_url'] + '2')
    assert admin.post(books, json={'duplicate_mode': 'update', 'items': [changed, added]}).status_code == 201
    batch = admin.get('/api/admin/imports').json()[0]['id']
    assert admin.post(f'/api/admin/imports/{batch}/undo').status_code == 200
    with app.state.db() as db:
        assert db.execute('SELECT title FROM books WHERE source_url=?', (book['source_url'],)).fetchone()[0] == book['title']
        assert not db.execute('SELECT id FROM books WHERE source_url=?', (added['source_url'],)).fetchone()


def test_due_reminders_and_quality(app_env):
    from datetime import timedelta

    from app.services.circulation import user_summary

    app, admin, _ = app_env
    with app.state.db() as db:
        user_id = db.execute("SELECT id FROM users WHERE role='reader'").fetchone()[0]
        for delta in [-1, 0, 3, 4]:
            key = db.execute("INSERT INTO books(title,source_url,checked_at) VALUES(?,?,?) RETURNING id",
                             (str(delta), f'https://lic.ut.edu.vn/{delta}', today().isoformat())).fetchone()[0]
            db.execute("INSERT INTO catalog_loans(book_id,user_id,status,due_date) VALUES(?,?,'checked_out',?)",
                       (key, user_id, (today() + timedelta(days=delta)).isoformat()))
        summary = user_summary(db, user_id, app.state.settings)
        assert [item['title'] for item in summary['due_soon']] == ['0', '3']
        assert summary['due_soon'][0]['today'] and summary['overdue'] == 1
    stats = admin.get('/api/admin/status').json()['overview']['chatbot']['weekly_quality']
    assert stats['current']['rate'] is None and stats['previous']['total'] == 0


def test_semantic_duplicate_pairs():
    from app.services.editorial import similar_questions

    model = types.SimpleNamespace(embed=lambda texts: [[1, 0], [0.99, 0.01], [0, 1]])
    rows = [{'question': q} for q in ('Giờ mở cửa', 'Khi nào thư viện làm việc?', 'Phí phạt')]
    pairs = similar_questions(rows, model)
    assert len(pairs) == 1 and pairs[0]['left'] == rows[0] and pairs[0]['right'] == rows[1]


def test_undo_preserves_stock_and_review_requires_another_admin(app_env):
    app, admin, _ = app_env
    book = {'title': 'Tài liệu đã nhập kho', 'source_url': 'https://lic.ut.edu.vn/item/9',
            'checked_at': today().isoformat()}
    assert admin.post('/api/admin/books/import', json={'items': [book]}).status_code == 201
    batch = admin.get('/api/admin/imports').json()[0]['id']
    with app.state.db() as db:
        key = db.execute('SELECT id FROM books WHERE source_url=?', (book['source_url'],)).fetchone()[0]
        db.execute('INSERT INTO catalog_stock(book_id,total_copies) VALUES(?,5)', (key,))
    assert admin.post(f'/api/admin/imports/{batch}/undo').status_code == 409
    with app.state.db() as db:
        assert db.execute('SELECT total_copies FROM catalog_stock WHERE book_id=?', (key,)).fetchone()[0] == 5
    record = admin.post('/api/admin/knowledge', json=_draft('Duyệt độc lập')).json()
    path = f"/api/admin/knowledge/{record['id']}/review"
    assert admin.post(path, json={'action': 'submit'}).status_code == 200
    assert admin.post(path, json={'action': 'approve'}).status_code == 403


def test_same_second_edits_and_whole_repository_duplicates(app_env):
    app, client, _ = app_env
    root = '/api/admin/knowledge'
    entry = _draft('Nội dung phiên bản A')
    key = client.post(root, json=entry).json()['id']
    first = client.get(root).json()[0]
    assert first['revision']
    assert client.put(f'{root}/{key}', json=dict(first, answer='Phiên bản B')).status_code == 200
    assert client.put(f'{root}/{key}', json=dict(first, answer='Mất cập nhật')).status_code == 409
    current = client.get(root).json()[0]
    assert current['answer'] == 'Phiên bản B' and current['revision'] != first['revision']
    with app.state.db() as db:
        db.executemany("INSERT INTO knowledge(title,question,answer,category,source_url,source_title,checked_at,status) "
                       "VALUES('Mục',?,'Dữ liệu','general','https://lic.ut.edu.vn','LIC','2026-01-01','reviewed_public')",
                       [(f'xyz{i}',) for i in range(510)])
    new = client.post(root, json=entry).json()['id']
    result = client.get(root + '/similar').json()
    assert result['scanned'] > 510 and not result['truncated']
    assert any({pair['left']['id'], pair['right']['id']} == {key, new} for pair in result['pairs'])


@pytest.mark.parametrize('target', ['knowledge', 'books'])
def test_background_preview_isolated_cancel_and_no_commit(app_env, target):
    app, client, _ = app_env
    path = '/api/admin/import-jobs'
    before = client.get('/api/admin/imports').json()
    res = client.post(f'/api/admin/{target}/import/parse',
                      files={'files': ('batch.json', json.dumps([_draft('Nhập nền')]).encode(), 'application/json')},
                      data={'background': 'true'})
    assert res.status_code == 200, res.text
    key = res.json()['id']
    app.state.import_queue.jobs[key]['future'].result(timeout=10)
    row = client.get(path, params={'target': target}).json()[0]
    assert row['state'] == 'ready' and row['completed'] == 1, row
    assert client.get(f'{path}/{key}').json()['items'][0]['data']['title'] == 'Nhập nền'
    assert client.get('/api/admin/imports').json() == before
    if target == 'books':
        with app.state.db() as db:
            save_book(db, BookInput(title='Nhập riêng', checked_at=today(), source_url=_draft('Nhập nền')['source_url']))
        refreshed = client.get(f'{path}/{key}').json()
        assert refreshed['summary']['duplicates'] == 1 and refreshed['items'][0]['duplicate']
    # Share the running lifespan so both users see the same queue.
    lib = TestClient(app, headers=HEADERS)
    try:
        assert lib.post('/api/auth/login', json={'email': 'librarian.sync@ut.edu.vn', 'password': PASSWORD}).status_code == 200
        assert lib.get(path, params={'target': target}).json() == []
        assert lib.get(f'{path}/{key}').status_code == 404
        assert lib.delete(f'{path}/{key}').status_code == 404
    finally:
        lib.close()
    assert client.get(f'{path}/{key}').status_code == 200


def test_preview_survives_app_restart_until_owner_discards_it(tmp_path, monkeypatch):
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    account = {'email': 'preview.sync@ut.edu.vn', 'password': PASSWORD}
    path = '/api/admin/import-jobs'
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as first:
        assert first.post('/api/auth/register', json={**account, 'name': 'Preview'}).status_code == 201
        with first.app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email=?", (account['email'],))
        response = first.post('/api/admin/knowledge/import/parse', data={'background': 'true'},
                              files={'files': ('faq.json', json.dumps([_draft('Resume preview')]).encode())})
        key = response.json()['id']
        first.app.state.import_queue.jobs[key]['future'].result(timeout=15)
        deadline = first.get(path, params={'target': 'knowledge'}).json()[0]['deadline']
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as second:
        assert second.post('/api/auth/login', json=account).status_code == 200
        ready, = second.get(path, params={'target': 'knowledge'}).json()
        assert ready['id'] == key and ready['deadline'] == deadline
        assert second.get(f'{path}/{key}').json()['items'][0]['data']['title'] == 'Resume preview'
        assert all(row['title'] != 'Resume preview' for row in second.get('/api/admin/knowledge').json())
        assert second.post('/api/admin/knowledge', json=_draft('Resume preview')).status_code == 201
        updated = second.get(f'{path}/{key}').json()
        assert updated['items'][0]['duplicate'] and updated['summary']['duplicates'] == 1
        assert second.delete(f'{path}/{key}').status_code == 200
        assert second.get(path, params={'target': 'knowledge'}).json() == []


def test_partial_text_scan_recovers_body_in_background(app_env, monkeypatch):
    from pypdf import PdfReader
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    app, client, _ = app_env
    monkeypatch.setenv('OCR_ENGINE', 'tesseract')
    if not ocr_service.ocr_status()['vietnamese_ready']:
        if os.getenv('REQUIRE_VIE_OCR') == '1':
            pytest.fail('Missing Tesseract vie data')
        pytest.skip('Requires Tesseract vie')
    image = Image.new('RGB', (1800, 640), 'white')
    font = ImageFont.truetype('arial.ttf' if os.name == 'nt' else 'DejaVuSans.ttf', 48)
    ImageDraw.Draw(image).text((90, 200), 'Sinh viên được mượn tối đa 5 cuốn sách trong 14 ngày.', font=font, fill='black')
    buf = io.BytesIO()
    image.save(buf, format='PDF', resolution=200, quality=95)
    writer = PdfWriter()
    page = writer.add_page(PdfReader(buf).pages[0])
    page['/Resources'][NameObject('/Font')] = DictionaryObject({NameObject('/F1'): DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica')})})
    stream = DecodedStreamObject()
    stream.set_data(page.get_contents().get_data() + b'\nBT /F1 10 Tf 100 10 Td (1) Tj ET')
    page.replace_contents(stream)
    mixed = io.BytesIO()
    writer.write(mixed)
    assert PdfReader(mixed).pages[0].extract_text().strip() == '1'
    res = client.post('/api/admin/knowledge/import/parse', files={'files': ('partial.pdf', mixed.getvalue())},
                      data={'background': 'true', 'source_url': 'https://lic.ut.edu.vn/rules'})
    job_id = res.json()['id']
    app.state.import_queue.jobs[job_id]['future'].result(timeout=45)
    path = '/api/admin/import-jobs/' + job_id
    result = client.get(path).json()
    assert result['files'][0]['partial_pages'] == 1 and result['files'][0]['ocr_pages'] == 1
    assert '14 ngày' in result['items'][0]['data']['answer']
    assert client.get(path + '/pdf/0').content == mixed.getvalue()
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404


def test_chat_conflicting_sources_and_related_titles(app_env):
    app, client, _ = app_env
    faq = dict(_draft('Thư viện hỗ trợ phần mềm Zebra như thế nào?'), published=True)
    for n in (1, 2):
        assert client.post('/api/admin/knowledge', json=dict(faq, answer=f'Mỗi lượt {n} giờ',
                           source_url=f'https://lic.ut.edu.vn/zebra/{n}')).status_code == 201
    result = app.state.answer(faq['question'])
    assert result['status'] == 'needs_confirmation' and len(result['sources']) == 2
    assert 'khác nhau' in result['answer']
    with app.state.db() as db:
        books = [save_book(db, BookInput(title=f'Quản trị logistics {n}', author='Nguyễn Lam',
                           description='Ngôn ngữ: Tiếng Việt' if n == 1 else '',
                           subjects='Logistics', checked_at=today(), published=n < 3,
                           source_url=f'https://lic.ut.edu.vn/logistics/{n}')) for n in (1, 2, 3)]
    history = [{'role': 'assistant', 'content': 'Gợi ý', 'book_ids': [book['id'] for book in books[:2]]}]
    assert app.state.answer('Sách tương tự', history)['status'] == 'clarify'
    result = app.state.answer('Có cuốn nào tương tự cuốn thứ hai không?', history)
    assert [b['id'] for b in result['books']] == [books[0]['id']], result
    focused = [{'role': 'assistant', 'content': 'Chi tiết', 'book_ids': [books[1]['id']]}]
    filtered = app.state.answer('Có cuốn nào tương tự nhưng bằng tiếng Việt không?', focused)
    assert [b['id'] for b in filtered['books']] == [books[0]['id']]
    assert app.state.answer('Quên mk OPAC thì làm sao?')['sources']


@pytest.mark.parametrize(('message', 'prefix'), [
    ('tra cuu theo tac gia hoac nhan de', 'Tìm theo tác giả'),
    ('cach tai ebook va tim tai lieu so', 'Tìm tài liệu số'),
    ('tìm tài liệu trên thư viên số UTH', 'Tra cứu thư viện số'),
])
def test_search_instructions_use_faq_not_catalog(app_env, message, prefix):
    app, client, _ = app_env
    with app.state.db() as db:
        expected = db.execute('SELECT source_url FROM knowledge WHERE question LIKE ?', (prefix + '%',)).fetchone()[0]
    reply = client.post('/api/chat', json={'message': message}).json()
    assert expected in [source['url'] for source in reply['sources']], reply
