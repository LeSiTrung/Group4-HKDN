"""Tests for SQLite schema v4, FTS5 indexing, bilingual synonyms, hybrid RRF, and catalog API."""
import sqlite3
from types import SimpleNamespace

import pytest
from app.database.connection import SCHEMA_VERSION, Store
from app.main import create_app
from app.services import catalog
from app.services.knowledge import today
from fastapi.testclient import TestClient

from scripts.restore import restore


def _add_book(db_factory, title, **changes):
    with db_factory() as db:
        count = db.execute('SELECT COUNT(*) FROM books').fetchone()[0]
        return catalog.save_book(
            db,
            catalog.BookInput(
                title=title,
                author=changes.pop('author', 'Nguyễn Văn An'),
                year=changes.pop('year', '2022'),
                kind=changes.pop('kind', 'books'),
                subjects=changes.pop('subjects', ''),
                description=changes.pop('description', ''),
                source_url=changes.pop('source_url', f'https://lic.ut.edu.vn/fts5-test-{count}/'),
                checked_at=today(),
                published=changes.pop('published', True),
            ),
        )


def test_schema_v4_pragmas_indexes_channel_events_and_fts5(tmp_path):
    store = Store(tmp_path / 'library.sqlite3')
    with store.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION == 4
        assert db.execute('PRAGMA journal_mode').fetchone()[0].lower() == 'wal'
        assert db.execute('PRAGMA synchronous').fetchone()[0] == 1  # NORMAL
        assert db.execute('PRAGMA cache_size').fetchone()[0] == -32768
        assert db.execute('PRAGMA temp_store').fetchone()[0] == 2  # MEMORY
        assert db.execute('PRAGMA foreign_keys').fetchone()[0] == 1

        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {'channel_events', 'books_fts', 'books_fts_vocab'} <= tables

        indexes = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        expected_indexes = {
            'ix_messages_conversation',
            'ix_conversations_user',
            'idx_books_pub_kind_id',
            'idx_sessions_user',
            'idx_sessions_expires',
            'idx_renewals_user_loan_state',
            'idx_feedback_message',
            'idx_schedules_lookup',
            'idx_jobs_status',
        }
        assert expected_indexes <= indexes


def test_v3_to_v4_migration_backfills_fts5_and_restores_cleanly(tmp_path):
    path = tmp_path / 'v3.sqlite3'
    # Build a v3-style DB without books_fts or new indexes.
    store = Store(path)
    book = _add_book(store.connect, 'Đường thủy nội địa và cơ khí ô tô', author='Đào Huy Bích', subjects='Hàng hải')
    with sqlite3.connect(path) as raw:
        raw.execute('INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)', (
            book['id'], book['url'], str(today()), 'a' * 64, 'Kỹ thuật tàu thủy', 'Tóm tắt đường thủy', ''
        ))
        raw.execute("INSERT INTO users(email,name,password_hash) VALUES ('u@example.test','U','hash')")
        raw.execute("INSERT INTO sessions VALUES ('tok',1,9999999999)")
        raw.execute('DROP TABLE books_fts_vocab')
        raw.execute('DROP TABLE books_fts')
        for trig in ('books_fts_books_insert', 'books_fts_books_update', 'books_fts_books_delete',
                     'books_fts_marc_insert', 'books_fts_marc_update', 'books_fts_marc_delete'):
            raw.execute(f'DROP TRIGGER IF EXISTS {trig}')
        raw.execute('PRAGMA user_version=3')

    migrated = Store(path)
    with migrated.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 4
        assert db.execute('SELECT COUNT(*) FROM books_fts').fetchone()[0] == 1

    # Verify Vietnamese đ/Đ + horn/circumflex diacritics search works immediately after migration.
    assert [r['id'] for r in catalog.search_local(migrated.connect, 'duong thuy')] == [book['id']]
    assert [r['id'] for r in catalog.search_local(migrated.connect, 'dao huy bich', field='author')] == [book['id']]
    assert [r['id'] for r in catalog.search_local(migrated.connect, 'ky thuat tau thuy')] == [book['id']]

    # Verify restore.py accepts v4 backup and clears sessions while keeping books_fts intact.
    restored_path = tmp_path / 'restored' / 'library.sqlite3'
    restore(path, restored_path)
    with sqlite3.connect(restored_path) as check_db:
        assert check_db.execute('PRAGMA user_version').fetchone()[0] == 4
        assert check_db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0] == 0
        hits = check_db.execute('SELECT rowid FROM books_fts WHERE books_fts MATCH ?', ('"duong" AND "thuy"',)).fetchall()
        assert [row[0] for row in hits] == [book['id']]


def test_empty_books_fts_auto_rebuilds_on_startup(tmp_path):
    path = tmp_path / 'rebuild.sqlite3'
    store = Store(path)
    book = _add_book(store.connect, 'Cơ học kết cấu nâng cao', subjects='Xây dựng')
    with sqlite3.connect(path) as raw:
        raw.execute('DELETE FROM books_fts')
        assert raw.execute('SELECT COUNT(*) FROM books_fts').fetchone()[0] == 0

    reopened = Store(path)
    assert [r['id'] for r in catalog.search_local(reopened.connect, 'co hoc ket cau')] == [book['id']]


def test_sql_only_triggers_work_in_plain_sqlite3_without_python_udfs(tmp_path):
    path = tmp_path / 'plain.sqlite3'
    Store(path)
    # Connect directly with raw sqlite3 (no Python UDFs registered).
    with sqlite3.connect(path) as raw:
        raw.execute(
            'INSERT INTO books(title,author,year,kind,subjects,description,source_url,checked_at,published) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            ('Động lực học tàu thủy', 'Đỗ Văn Minh', '2023', 'books', 'Đóng tàu', '', 'https://lic.ut.edu.vn/plain-1', '2026-11-01', 1),
        )
        bid = raw.execute('SELECT last_insert_rowid()').fetchone()[0]
        assert [r[0] for r in raw.execute('SELECT rowid FROM books_fts WHERE books_fts MATCH ?', ('"dong" AND "luc"',))] == [bid]

        # Insert matching MARC row.
        raw.execute(
            'INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',
            (bid, 'https://lic.ut.edu.vn/plain-1', '2026-11-01', 'b' * 64, 'Thủy động lực học', 'Tóm tắt biên mục', ''),
        )
        assert [r[0] for r in raw.execute('SELECT rowid FROM books_fts WHERE books_fts MATCH ?', ('"thuy" AND "dong"',))] == [bid]

        # Mismatched MARC source_url must NOT appear in books_fts.
        raw.execute("UPDATE book_marc SET source_url='https://lic.ut.edu.vn/other-url', subjects='SaiNguon' WHERE book_id=?", (bid,))
        assert raw.execute('SELECT rowid FROM books_fts WHERE books_fts MATCH ?', ('"sainguon"',)).fetchall() == []

        # Delete book removes FTS row.
        raw.execute('DELETE FROM books WHERE id=?', (bid,))
        assert raw.execute('SELECT COUNT(*) FROM books_fts').fetchone()[0] == 0


@pytest.mark.parametrize(('query', 'en_title'), [
    ('trí tuệ nhân tạo', 'Artificial Intelligence: A Modern Approach'),
    ('học máy', 'Hands-On Machine Learning with Scikit-Learn'),
    ('học sâu', 'Deep Learning Fundamentals'),
    ('cơ sở dữ liệu', 'Database System Concepts'),
    ('chuỗi cung ứng', 'Global Supply Chain Management'),
    ('an toàn thông tin', 'Cybersecurity and Information Security Handbook'),
    ('cấu trúc dữ liệu', 'Data Structures and Algorithms in Python'),
    ('hàng hải', 'Maritime Transport Economics'),
    ('ô tô', 'Automotive Engineering Essentials'),
    ('kỹ thuật phần mềm', 'Software Engineering Principles'),
    ('mạng máy tính', 'Computer Networks Top-Down Approach'),
])
def test_bilingual_uth_synonyms_expand_topical_search_only(tmp_path, query, en_title):
    store = Store(tmp_path / 'bilingual.sqlite3')
    target = _add_book(store.connect, en_title)
    _add_book(store.connect, 'Lịch sử mỹ thuật cổ đại')
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))

    found = catalog.search_books(state, query)
    assert any(row['id'] == target['id'] for row in found), (query, found)

    # Explicit title or author lookups must NOT expand via bilingual synonyms.
    assert catalog.search_books(state, query, field='title') == []
    assert catalog.search_books(state, query, field='author') == []


def test_true_hybrid_rrf_boosts_joint_lexical_and_semantic_match_without_breaking_oov_guard(tmp_path, monkeypatch):
    store = Store(tmp_path / 'hybrid.sqlite3')
    only_lex = _add_book(store.connect, 'Phân tích dữ liệu lớn', subjects='Dữ liệu')
    joint = _add_book(store.connect, 'Phân tích dữ liệu ứng dụng', subjects='Dữ liệu; thực hành')
    only_vec = _add_book(store.connect, 'Machine Learning for Analytics', subjects='Data science')
    gibberish_victim = _add_book(store.connect, 'Lịch sử vận tải đường sắt')

    monkeypatch.setenv('ENABLE_VECTORS', 'true')
    calls = []

    def fake_search(query, documents, namespace='books', source_ids=None, *, ready_only=False):
        calls.append(query)
        by_id = {d['id']: d for d in documents}
        if 'quuxzz' in query:
            return [(by_id[gibberish_victim['id']], 0.95)]
        return [(by_id[joint['id']], 0.92), (by_id[only_vec['id']], 0.88)]

    state = SimpleNamespace(
        db=store.connect,
        settings=SimpleNamespace(testing=False),
        vectors=SimpleNamespace(prepare_books=lambda load: 'ready', search=fake_search),
    )

    # Multi-term topical query fuses FTS5 lexical + vector results via RRF; joint match ranks #1.
    results = catalog.search_books(state, 'phân tích dữ liệu')
    assert calls == ['phân tích dữ liệu']
    assert results[0]['id'] == joint['id']
    assert {r['id'] for r in results[:2]} == {joint['id'], only_lex['id']}

    # OOV / gibberish query still returns [] even when vectors return high cosine score.
    assert catalog.search_books(state, 'quuxzzvector zzzyyintegration') == []


def test_exact_title_hit_and_stub_without_prepare_books_skip_unnecessary_vectors(tmp_path, monkeypatch):
    store = Store(tmp_path / 'exact-skip.sqlite3')
    exact = _add_book(store.connect, 'Hướng dẫn lập trình Python')
    monkeypatch.setenv('ENABLE_VECTORS', 'true')

    def unexpected(*args, **kwargs):
        pytest.fail('Exact title lookup or incomplete vector stub should not invoke dense vector search')

    # Case 1: full vector object with prepare_books — exact title skips vector search.
    state_full = SimpleNamespace(
        db=store.connect,
        settings=SimpleNamespace(testing=False),
        vectors=SimpleNamespace(prepare_books=unexpected, search=unexpected),
    )
    assert [r['id'] for r in catalog.search_books(state_full, 'Hướng dẫn lập trình Python')] == [exact['id']]

    # Case 2: test stub defining only search/search_chunks (no prepare_books) does not raise AttributeError.
    state_stub = SimpleNamespace(
        db=store.connect,
        settings=SimpleNamespace(testing=False),
        vectors=SimpleNamespace(search=unexpected, search_chunks=unexpected),
    )
    assert [r['id'] for r in catalog.search_books(state_stub, 'Hướng dẫn lập trình Python')] == [exact['id']]
    assert catalog.search_books(state_stub, 'quuxzzvector zzzyyintegration') == []


def test_filter_and_sort_books_supports_year_bounds_and_all_sort_modes():
    rows = [
        {'id': 1, 'title': 'Zebra Python', 'year': '2018'},
        {'id': 2, 'title': 'Alpha Python', 'year': '2024'},
        {'id': 3, 'title': 'Beta Python', 'year': ''},
        {'id': 4, 'title': 'Gamma Python', 'year': '2020'},
    ]
    assert [r['id'] for r in catalog.filter_and_sort_books(rows, sort='relevance')] == [1, 2, 3, 4]
    assert [r['id'] for r in catalog.filter_and_sort_books(rows, sort='year_desc')] == [2, 4, 1, 3]
    assert [r['id'] for r in catalog.filter_and_sort_books(rows, sort='year_asc')] == [1, 4, 2, 3]
    assert [r['id'] for r in catalog.filter_and_sort_books(rows, sort='title_asc')] == [2, 3, 4, 1]
    assert [r['id'] for r in catalog.filter_and_sort_books(rows, sort='year_desc', year_from=2019, year_to=2024)] == [2, 4]


def test_admin_fts_search_filters_and_related_books_via_subjects_and_marc(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        client.post('/api/auth/register', json={'name': 'Admin', 'email': 'admin-fts@example.test', 'password': 'admin-fts-password'})
        with client.app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
            db.execute('DELETE FROM books')

        b1 = _add_book(client.app.state.db, 'Cơ học kết cấu tập 1', author='Tác giả A', subjects='Cơ học kết cấu; Xây dựng', kind='books')
        b2 = _add_book(client.app.state.db, 'Cơ học kết cấu tập 2', author='Tác giả B', subjects='Cơ học kết cấu', kind='digital')
        b3 = _add_book(client.app.state.db, 'Thiết kế cầu thép', author='Tác giả C', subjects='Cầu đường', kind='books')
        b4 = _add_book(client.app.state.db, 'Cơ học kết cấu bản nháp', author='Tác giả A', subjects='Cơ học kết cấu', published=False)
        with client.app.state.db() as db:
            db.execute('INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)', (
                b3['id'], b3['url'], str(today()), 'c' * 64, 'Cơ học kết cấu; Cầu thép', 'Tính toán kết cấu cầu', ''
            ))

        # Admin unaccented FTS5 search + kind & published filters.
        res = client.get('/api/admin/books', params={'q': 'co hoc ket cau'}).json()
        assert res['total'] == 3
        res_draft = client.get('/api/admin/books', params={'q': 'co hoc ket cau', 'published': 'draft'}).json()
        assert [r['id'] for r in res_draft['items']] == [b4['id']]
        res_digital = client.get('/api/admin/books', params={'q': 'co hoc ket cau', 'kind': 'digital'}).json()
        assert [r['id'] for r in res_digital['items']] == [b2['id']]

        # Related books use shared subjects + MARC subjects across different authors, excluding drafts.
        detail = client.get(f"/api/catalog/{b1['id']}").json()
        related_ids = [r['id'] for r in detail['related']]
        assert b2['id'] in related_ids
        assert b3['id'] in related_ids
        assert b4['id'] not in related_ids
        assert b1['id'] not in related_ids
