"""Tests for Package 2: admin pagination, exports, streaming backup, NLU upgrades, and bounds."""

from __future__ import annotations

import io
import sqlite3

import openpyxl
import pytest
from app.main import create_app
from app.services import catalog as catalog_service
from app.services import catalog_sync
from app.services.catalog import BookInput, save_book
from fastapi.testclient import TestClient

PASSWORD = 'Pkg2-Secure-Password-2026!'
HEADERS = {'X-Requested-With': 'LibraryAssistant'}


@pytest.fixture
def pkg2_env(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ENABLE_CIRCULATION', 'true')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        res = client.post('/api/auth/register', json={
            'email': 'pkg2admin@ut.edu.vn',
            'name': 'Admin Pkg2',
            'password': PASSWORD,
        })
        assert res.status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin' WHERE email='pkg2admin@ut.edu.vn'")
        yield app, client, tmp_path


def test_admin_pagination_for_users_renewals_and_knowledge(pkg2_env):
    app, client, _ = pkg2_env
    # Create 3 extra users so we can test server pagination
    for i in range(3):
        r = client.post('/api/admin/users', json={
            'name': f'Bạn đọc {i}',
            'email': f'reader{i}@ut.edu.vn',
            'password': PASSWORD,
            'role': 'reader',
        })
        assert r.status_code == 201

    # Unpaginated remains a list (backward compatibility)
    all_users = client.get('/api/admin/users').json()
    assert isinstance(all_users, list) and len(all_users) == 4

    # Paginated users returns items, total, summary
    page1 = client.get('/api/admin/users', params={'page': 1, 'page_size': 2, 'role': 'reader'}).json()
    assert page1['total'] == 3
    assert len(page1['items']) == 2
    assert page1['summary']['total'] == 4
    assert page1['summary']['reader'] == 3

    # Insert 105 renewals to verify the old 100-row cap is removed via pagination
    with app.state.db() as db:
        for idx in range(105):
            db.execute(
                "INSERT INTO renewals(idempotency_key, user_id, loan_id, state, result) VALUES (?,?,?,?,?)",
                (f'rk-{idx:03d}', 1, f'LN-{idx:03d}', 'pending' if idx % 2 == 0 else 'succeeded', None),
            )
    ren_page6 = client.get('/api/admin/renewals', params={'page': 6, 'page_size': 20}).json()
    assert ren_page6['total'] == 105
    assert ren_page6['page'] == 6
    assert len(ren_page6['items']) == 5
    assert ren_page6['summary']['total'] == 105
    assert ren_page6['summary']['pending'] == 53

    # Paginated knowledge
    k_page = client.get('/api/admin/knowledge', params={'page': 1, 'page_size': 5}).json()
    assert 'items' in k_page and 'total' in k_page and len(k_page['items']) <= 5


def test_books_and_loans_exports_neutralize_formulas_and_stream_backup(pkg2_env):
    app, client, tmp_path = pkg2_env
    with app.state.db() as db:
        b1 = save_book(db, BookInput(
            title='=SUM(1,2) Sách Python',
            author='Nguyễn A',
            year='2025',
            kind='books',
            subjects='CNTT',
            description='Mô tả',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9001',
            checked_at='2026-12-20',
            published=True,
        ))
        b2 = save_book(db, BookInput(
            title='Giáo trình Logistics',
            author='Trần B',
            year='2024',
            kind='books',
            subjects='Logistics',
            description='Mô tả',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9002',
            checked_at='2026-12-20',
            published=True,
        ))

    # Books export XLSX & CSV
    xlsx_res = client.get('/api/admin/books/export')
    assert xlsx_res.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb.active
    titles = [row[1] for row in ws.iter_rows(min_row=2, values_only=True)]
    assert "'=SUM(1,2) Sách Python" in titles

    csv_res = client.get('/api/admin/books/export', params={'format': 'csv'})
    assert csv_res.status_code == 200
    assert "'=SUM(1,2) Sách Python" in csv_res.content.decode('utf-8-sig')

    # Reserve both books and verify full CSV export across filters
    assert client.post(f"/api/circulation/books/{b1['id']}/reserve").status_code == 201
    assert client.post(f"/api/circulation/books/{b2['id']}/reserve").status_code == 201
    loans_csv = client.get('/api/admin/circulation/loans/export', params={'status': 'reserved'})
    assert loans_csv.status_code == 200
    text = loans_csv.content.decode('utf-8-sig')
    assert "'=SUM(1,2) Sách Python" in text
    assert 'Giáo trình Logistics' in text

    # Streaming SQLite backup stays valid with sessions stripped
    backup = client.post('/api/admin/backup')
    if getattr(app.state.store, 'postgres', False):
        assert backup.status_code == 409  # pg_dump does it there
    else:
        assert backup.status_code == 200
        out = tmp_path / 'streamed.sqlite3'
        out.write_bytes(backup.content)
        with sqlite3.connect(str(out)) as conn:
            assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM audit WHERE action='system.backup'").fetchone()[0] >= 1

    # Status exposes ha metadata block and preserves SharedStore.status()
    status = client.get('/api/admin/status').json()
    assert 'ha' in status and 'direct_postgres' in status['ha']
    if getattr(app.state.store, 'postgres', False):
        assert status['ha']['direct_postgres'] is True
        return

    class _FakeSharedStore:
        cluster = 'cluster-123'

        @staticmethod
        def status():
            return {'node': 'instabox', 'revision': 7, 'nodes': [{'name': 'instabox', 'online': True}]}

    original_store = app.state.store
    app.state.store = _FakeSharedStore()
    try:
        ha_shared = client.get('/api/admin/status?refresh=true').json()['ha']
        assert ha_shared['node'] == 'instabox'
        assert ha_shared['revision'] == 7
        assert ha_shared['cluster_id'] == 'cluster-123'
    finally:
        app.state.store = original_store


def test_lunar_holiday_and_compound_weekday_card_nlu(pkg2_env):
    _, client, _ = pkg2_env
    lunar = client.post('/api/chat', json={
        'message': 'Thư viện UTH có mở cửa vào dịp Tết Nguyên đán không?',
    }).json()
    assert lunar['status'] == 'needs_confirmation', lunar
    assert lunar['books'] == []
    urls = {s['url'] for s in lunar['sources']}
    assert 'https://lic.ut.edu.vn/lien-he/' in urls
    assert 'https://vanban.chinhphu.vn/?docid=198540&lang=vi&pageid=27160' not in urls

    compound = client.post('/api/chat', json={
        'message': 'Dịp Tết Nguyên đán thư viện Cơ sở 1 có mở cửa không và dùng VNeID vào thư viện được không?',
    }).json()
    assert 'Giờ phục vụ' in compound['answer'], compound
    assert 'Giấy tờ vào thư viện' in compound['answer'], compound
    assert 'VNeID' in compound['answer'], compound
    assert compound['sources'], compound


def test_normalized_metadata_cache_cap_and_ha_store_guard():
    catalog_service._normalized_metadata_cached.cache_clear()
    short_val = 'Giáo trình Python cơ bản'
    long_val = 'Mô tả chi tiết ' * 40  # > 256 chars
    assert catalog_service._normalized_metadata(short_val) == 'giao trinh python co ban'
    assert catalog_service._normalized_metadata(long_val).startswith('mo ta chi tiet')
    assert catalog_service._normalized_metadata_cached.cache_info().currsize == 1

    class PgHaStore:
        node = 'instabox'

    class SingleStore:
        node = None

    assert catalog_sync._is_ha_store(PgHaStore()) is True
    assert catalog_sync._is_ha_store(SingleStore()) is False
