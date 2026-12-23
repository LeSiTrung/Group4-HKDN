"""Regression tests for calibrated _rerank accuracy and SQLite books_fts.isbn indexing/search."""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.database.connection import (
    SCHEMA_VERSION,
    Store,
    _books_fts_missing_isbn,
    rebuild_books_fts,
)
from app.services import catalog, retrieval

ROOT = Path(__file__).resolve().parents[1]


def _load_public_faqs() -> list[dict]:
    rows = []
    for path in [ROOT / 'data/faq/library.json', *sorted((ROOT / 'data/faq').glob('public-library-*.json'))]:
        for item in json.loads(path.read_text(encoding='utf-8')):
            rows.append({**item, 'id': len(rows) + 1})
    return rows


def _add_book(db_factory, title: str, **overrides) -> dict:
    with db_factory() as db:
        idx = db.execute('SELECT COUNT(*) FROM books').fetchone()[0] + 1
        return catalog.save_book(
            db,
            catalog.BookInput(
                title=title,
                author=overrides.pop('author', 'Nguyễn Văn A'),
                year=overrides.pop('year', '2024'),
                kind=overrides.pop('kind', 'books'),
                subjects=overrides.pop('subjects', ''),
                description=overrides.pop('description', ''),
                source_url=overrides.pop('source_url', f'https://opacthuvien.ut.edu.vn/opac/details?intItemId={90000 + idx}'),
                checked_at=overrides.pop('checked_at', date(2026, 1, 1)),
                published=overrides.pop('published', True),
            ),
        )


def test_rerank_ignores_common_vietnamese_function_words_in_body_only():
    target = {
        'id': 1,
        'question': 'Đặt chỗ mượn sách khác gia hạn thế nào?',
        'aliases': ['đăng ký mượn sách'],
        'keywords': ['đặt chỗ', 'gia hạn'],
        'answer': 'Đặt chỗ khác với gia hạn thời hạn mượn sách.',
        'category': 'circulation',
    }
    distractor = {
        'id': 2,
        'question': 'Mượn liên thư viện giữa hai trường thực hiện thế nào?',
        'aliases': ['liên thư viện'],
        'keywords': ['liên thư viện'],
        'answer': 'Nếu bạn đọc chưa biết quy định thì nên xem kỹ; trường hợp đổi tài liệu cũng cần lưu ý.',
        'category': 'circulation',
    }
    # Add background FAQs so common Vietnamese words appear across multiple answers.
    fillers = [
        {
            'id': 3 + i,
            'question': f'Quy định thư viện mục {i}',
            'aliases': [],
            'keywords': [],
            'answer': 'Nếu chưa rõ thì nên liên hệ quầy; cũng có thể đổi lịch hẹn.',
            'category': 'general',
        }
        for i in range(10)
    ]
    rows = [target, distractor, *fillers]
    question = 'Em chưa rõ nếu muốn gia hạn sách thì nên đổi cách đăng ký mượn thế nào?'
    reranked = retrieval._rerank(question, [(target, 0.52), (distractor, 0.49)], rows)
    assert reranked[0][0]['id'] == target['id']


def test_rerank_preserves_rare_named_resource_in_answer_body():
    generic = {
        'id': 1,
        'question': 'Tra cứu thư viện',
        'aliases': [],
        'keywords': ['tra cứu'],
        'answer': 'Mở mục lục để tra cứu tài liệu.',
        'category': 'opac',
    }
    specific = {
        'id': 2,
        'question': 'Tài nguyên thông tin',
        'aliases': [],
        'keywords': [],
        'answer': 'AlphaIndex và BetaIndex là danh mục nghiên cứu chuyên ngành.',
        'category': 'resources',
    }
    found = retrieval.retrieve_knowledge('Tra cứu AlphaIndex và BetaIndex', [generic, specific])
    assert found['ranked'][0][0]['id'] == specific['id']
    assert found['ranked'][0][1] - found['ranked'][1][1] > 0.08


def test_rerank_bounds_scores_and_handles_edge_queries():
    rows = [
        {'id': 1, 'question': 'A B', 'aliases': [], 'keywords': [], 'answer': 'Nội dung một', 'category': 'a'},
        {'id': 2, 'question': 'C D', 'aliases': [], 'keywords': [], 'answer': 'Nội dung hai', 'category': 'b'},
    ]
    # Exact/strong match (>= 1) must pass through untouched.
    strong_in = [(rows[0], 10), (rows[1], 0.5)]
    assert retrieval._rerank('A B', strong_in, rows) == strong_in

    # Single token query passes through untouched.
    single_in = [(rows[0], 0.6), (rows[1], 0.5)]
    assert retrieval._rerank('opac', single_in, rows) == single_in

    # Weak matches never exceed their upstream ceiling.
    reranked = retrieval._rerank('nếu thì nên chưa', [(rows[0], 0.62), (rows[1], 0.58)], rows)
    assert max(score for _, score in reranked) <= 0.62 + 1e-9
    assert all(score >= 0 for _, score in reranked)


def test_rerank_frozen_paraphrase_regression_on_44_faqs():
    rows = _load_public_faqs()
    dataset = json.loads((ROOT / 'tests/evaluation/independent-library-2026-11-07.json').read_text(encoding='utf-8'))
    id_by_question = {r['question']: r['id'] for r in rows}
    cases = []
    expected_map = {}
    for case in dataset['cases']:
        refs = case.get('source_refs', [])
        if (
            case.get('expected_status') not in ('answerable', 'needs_confirmation')
            or not refs
            or any(not ref.startswith('knowledge:') for ref in refs)
        ):
            continue
        cases.append(case)
        expected_map[case['id']] = [id_by_question[dataset['source_evidence'][ref]['question']] for ref in refs]
    assert len(cases) == 13

    hits = 0
    top1_by_id = {}
    for case in cases:
        ranked = retrieval.retrieve_knowledge(case['question'], rows, vectors=None)['ranked']
        top1 = ranked[0][0]['id'] if ranked else None
        top1_by_id[case['id']] = top1
        if top1 in expected_map[case['id']]:
            hits += 1

    # Previously 9/13 (69.23%) due to _rerank pushing down ind-lib-04, ind-lib-05, ind-lib-10.
    assert hits >= 12, f'Expected >=12/13 Hit@1 on frozen-13, got {hits}/13: {top1_by_id}'
    for cid in ('ind-lib-04', 'ind-lib-05', 'ind-lib-08', 'ind-lib-10'):
        assert top1_by_id[cid] in expected_map[cid], f'{cid}: got {top1_by_id[cid]}, expected {expected_map[cid]}'


@pytest.mark.own_database
def test_books_fts_populates_isbns_via_sql_only_triggers_and_marc(tmp_path):
    path = tmp_path / 'isbn-triggers.sqlite3'
    Store(path)

    # Insert directly via plain sqlite3 (zero Python UDFs registered).
    with sqlite3.connect(path) as raw:
        samples = [
            ('Sách CSDL', 'Cơ sở dữ liệu', 'NXB GTVT. ISBN: 978-604-76-1234-5.', 'https://opacthuvien.ut.edu.vn/1'),
            ('Lập trình Python', 'Python', 'Tài liệu học tập. ISBN 0-13-110362-8 2024', 'https://opacthuvien.ut.edu.vn/2'),
            ('Design Patterns', 'SE', 'ISBN-10: 0-201-63361-X. ISBN-13: 978 0 201 63361 0', 'https://opacthuvien.ut.edu.vn/3'),
            ('Sách bare 979', 'Kỹ thuật', 'Mã 979-10-12345-67-8 và 9786047699999', 'https://opacthuvien.ut.edu.vn/4'),
            ('Không có ISBN thật', 'CNTT', 'Số sai: 19786047612345, 97860476123456, ISBN: 01311036289, ISBN: 0-13-110362-Xtrailing. Chưa có ISBN.', 'https://opacthuvien.ut.edu.vn/5'),
            ('Sách MARC ISBN', 'Hàng hải', 'Mô tả ngắn không có mã', 'https://opacthuvien.ut.edu.vn/6'),
        ]
        ids = []
        for title, subj, desc, url in samples:
            raw.execute(
                'INSERT INTO books(title,author,year,kind,subjects,description,source_url,checked_at,published) '
                'VALUES (?,?,?,?,?,?,?,?,?)',
                (title, 'Tác giả', '2024', 'books', subj, desc, url, '2026-01-01', 1),
            )
            ids.append(raw.execute('SELECT last_insert_rowid()').fetchone()[0])

        by_id = dict(raw.execute('SELECT rowid, isbn FROM books_fts').fetchall())
        assert by_id[ids[0]] == '9786047612345'
        assert by_id[ids[1]] == '0131103628'
        assert set(by_id[ids[2]].split()) == {'020163361x', '9780201633610'}
        assert set(by_id[ids[3]].split()) == {'9791012345678', '9786047699999'}
        assert by_id[ids[4]] == ''
        assert by_id[ids[5]] == ''

        # MARC insert populates books_fts.isbn when source_url matches.
        raw.execute(
            'INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',
            (ids[5], 'https://opacthuvien.ut.edu.vn/6', '2026-01-01', 'a' * 64, 'ISBN: 978-604-99-0001-2', 'Tóm tắt ISBN 0-201-63361-X', ''),
        )
        marc_isbn = raw.execute('SELECT isbn FROM books_fts WHERE rowid=?', (ids[5],)).fetchone()[0]
        assert set(marc_isbn.split()) == {'9786049900012', '020163361x'}

        # Mismatched MARC source_url clears MARC ISBN from books_fts.
        raw.execute("UPDATE book_marc SET source_url='https://opacthuvien.ut.edu.vn/other' WHERE book_id=?", (ids[5],))
        assert raw.execute('SELECT isbn FROM books_fts WHERE rowid=?', (ids[5],)).fetchone()[0] == ''

        # Book UPDATE refreshes books_fts.isbn.
        raw.execute("UPDATE books SET description='ISBN: 978-604-11-2222-3' WHERE id=?", (ids[5],))
        assert raw.execute('SELECT isbn FROM books_fts WHERE rowid=?', (ids[5],)).fetchone()[0] == '9786041122223'


def test_isbn_search_local_and_search_books_across_all_formats(tmp_path):
    store = Store(tmp_path / 'isbn-search.sqlite3')
    b_hyph13 = _add_book(store.connect, 'Giáo trình Cơ sở dữ liệu', description='NXB GTVT. ISBN: 978-604-76-1234-5.')
    b_raw13 = _add_book(store.connect, 'Hệ quản trị cơ sở dữ liệu', description='Mã xuất bản 9786047688888.')
    b_hyph10 = _add_book(store.connect, 'Lập trình Python thực hành', description='Tài liệu học tập. ISBN 0-13-110362-8')
    b_x10 = _add_book(store.connect, 'Design Patterns', description='Classic book. ISBN-10: 0-201-63361-X.')
    _add_book(store.connect, 'Bản nháp có ISBN', description='ISBN: 978-604-76-7777-7', published=False)

    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))

    # Exact & fuzzy lookups for hyphenated-stored ISBN-13
    for q in ('9786047612345', '978-604-76-1234-5', 'ISBN 9786047612345', 'ISBN-13: 978-604-76-1234-5'):
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=False)] == [b_hyph13['id']], q
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=True)] == [b_hyph13['id']], q
        assert [r['id'] for r in catalog.search_books(state, q)] == [b_hyph13['id']], q

    # Reverse direction: compact-stored ISBN-13 queried with hyphens
    for q in ('978-604-76-8888-8', '9786047688888', 'ISBN 978-604-76-8888-8'):
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=False)] == [b_raw13['id']], q
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=True)] == [b_raw13['id']], q

    # ISBN-10 (numeric & trailing X) across raw, hyphenated, and prefixed queries
    for q in ('0131103628', '0-13-110362-8', 'ISBN 0131103628', 'ISBN-10: 0-13-110362-8'):
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=False)] == [b_hyph10['id']], q
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=True)] == [b_hyph10['id']], q

    for q in ('020163361X', '0-201-63361-x', 'ISBN 020163361X'):
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=False)] == [b_x10['id']], q
        assert [r['id'] for r in catalog.search_local(store.connect, q, fuzzy=True)] == [b_x10['id']], q

    # Draft book must stay hidden from public ISBN lookup
    assert catalog.search_local(store.connect, '9786047677777', fuzzy=False) == []
    assert catalog.search_local(store.connect, '9786047677777', fuzzy=True) == []


@pytest.mark.own_database
def test_legacy_v4_db_auto_upgrades_triggers_and_backfills_isbn_safely(tmp_path):
    path = tmp_path / 'legacy-v4.sqlite3'
    store = Store(path)
    book = _add_book(store.connect, 'Kỹ thuật tàu thủy', description='ISBN: 978-604-76-5555-5')
    _add_book(store.connect, 'Tài liệu nội bộ', description='Sách hiện chưa có mã ISBN chính thức.')

    # Simulate pre-fix v4 DB: stale trigger inserting '' for isbn and empty books_fts.isbn.
    with sqlite3.connect(path) as raw:
        raw.execute('DROP TRIGGER books_fts_books_insert')
        raw.execute(
            "CREATE TRIGGER books_fts_books_insert AFTER INSERT ON books BEGIN "
            "DELETE FROM books_fts WHERE rowid=NEW.id; "
            "INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year) "
            "SELECT b.id,b.title,b.author,b.subjects,b.description,'','','',b.year FROM books b WHERE b.id=NEW.id; END"
        )
        raw.execute('DELETE FROM books_fts')
        raw.execute(
            "INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year) "
            "SELECT id,title,author,subjects,description,'','','',year FROM books"
        )
        raw.execute('PRAGMA user_version=4')
        assert raw.execute("SELECT count(*) FROM books_fts WHERE isbn != ''").fetchone()[0] == 0

    # Read-only open must NEVER mutate the file.
    ro = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    assert ro.execute("SELECT count(*) FROM books_fts WHERE isbn != ''").fetchone()[0] == 0
    ro.close()

    # Writable Store startup automatically upgrades triggers & backfills books_fts.isbn while keeping user_version=4.
    upgraded = Store(path)
    with upgraded.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION == 4
        assert db.execute('SELECT isbn FROM books_fts WHERE rowid=?', (book['id'],)).fetchone()[0] == '9786047655555'
        # Prose mentioning "ISBN" without digits must not falsely report missing ISBN backfill.
        assert not _books_fts_missing_isbn(db)

    assert [r['id'] for r in catalog.search_local(upgraded.connect, '9786047655555', fuzzy=False)] == [book['id']]

    # Direct rebuild_books_fts also populates books_fts.isbn cleanly.
    with upgraded.connect() as db:
        rebuild_books_fts(db)
        assert db.execute('SELECT isbn FROM books_fts WHERE rowid=?', (book['id'],)).fetchone()[0] == '9786047655555'


def test_extract_query_isbns_and_postgres_expr_compatibility():
    assert catalog._extract_query_isbns('9786047612345') == ['9786047612345']
    assert catalog._extract_query_isbns('ISBN-13: 978-604-76-1234-5') == ['9786047612345']
    assert catalog._extract_query_isbns('lập trình 2024 isbn 0 13 110362 8') == ['0131103628']
    assert catalog._extract_query_isbns('ISBN-10: 0-201-63361-X 2023') == ['020163361x']

    _, _, _, _, isbns = catalog._fts_expr_to_postgres('"978" AND "604" AND "76" AND "1234" AND "5"')
    assert isbns == ['9786047612345']
