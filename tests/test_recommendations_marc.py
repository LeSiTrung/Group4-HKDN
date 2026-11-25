"""Tests for MARC-enhanced recommendations, year recency, and LLM topic-extraction gating."""
from types import SimpleNamespace

import pytest

from app.database.connection import Store
from app.services import assistant, catalog, recommendations
from app.services.knowledge import today


def _seed_book(db_factory, title, **changes):
    marc_subjects = changes.pop('marc_subjects', None)
    marc_summary = changes.pop('marc_summary', None)
    with db_factory() as db:
        count = db.execute('SELECT COUNT(*) FROM books').fetchone()[0]
        url = changes.pop('source_url', f'https://lic.ut.edu.vn/rec-marc-{count}/')
        row = catalog.save_book(
            db,
            catalog.BookInput(
                title=title,
                author=changes.pop('author', f'Tác giả {count}'),
                year=changes.pop('year', ''),
                kind=changes.pop('kind', 'books'),
                subjects=changes.pop('subjects', ''),
                description=changes.pop('description', ''),
                source_url=url,
                checked_at=today(),
                published=changes.pop('published', True),
            ),
        )
        if marc_subjects is not None or marc_summary is not None:
            db.execute(
                'INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',
                (row['id'], url, str(today()), 'd' * 64, marc_subjects or '', marc_summary or '', ''),
            )
    return row


def test_marc_summary_and_subjects_drive_level_matching_and_reasons(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    store = Store(tmp_path / 'rec-marc.sqlite3')

    beginner_via_marc = _seed_book(
        store.connect,
        'Kỹ thuật lập trình Python thực chiến',
        year='2023',
        subjects='Lập trình',
        marc_subjects='Python; Lập trình nhập môn',
        marc_summary='Tài liệu nhập môn dành cho người mới bắt đầu học Python từ đầu.',
    )
    advanced_via_marc = _seed_book(
        store.connect,
        'Kiến trúc phần mềm Python',
        year='2024',
        subjects='Lập trình',
        marc_subjects='Python; Kiến trúc hệ thống',
        marc_summary='Trình bày các kỹ thuật chuyên sâu và nâng cao cho kỹ sư Python.',
    )
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))

    res_beg = recommendations.recommend_books(state, 'Gợi ý sách Python cho người mới bắt đầu')
    assert res_beg['level'] == 'beginner'
    assert res_beg['level_unconfirmed'] is False
    assert [b['id'] for b in res_beg['books']] == [beginner_via_marc['id']]
    assert 'cơ bản' in res_beg['books'][0]['recommendation_reason']
    assert 'Tóm tắt biên mục' in res_beg['books'][0]['recommendation_reason']
    assert beginner_via_marc['title'] not in res_beg['books'][0]['recommendation_reason']

    res_adv = recommendations.recommend_books(state, 'Gợi ý sách Python nâng cao')
    assert res_adv['level'] == 'advanced'
    assert res_adv['level_unconfirmed'] is False
    assert [b['id'] for b in res_adv['books']] == [advanced_via_marc['id']]
    assert 'nâng cao' in res_adv['books'][0]['recommendation_reason']


def test_marc_subjects_appear_in_reason_when_title_lacks_query_word(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    store = Store(tmp_path / 'rec-subj.sqlite3')

    book = _seed_book(
        store.connect,
        'Nghiệp vụ kho vận hiện đại',
        year='2023',
        subjects='Kinh tế vận tải',
        marc_subjects='Kiểm kê chu kỳ; Quản trị tồn kho',
        marc_summary='Hướng dẫn quy trình kiểm kê chu kỳ trong kho hàng.',
    )
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))
    res = recommendations.recommend_books(state, 'Gợi ý sách kiểm kê chu kỳ')
    assert [b['id'] for b in res['books']] == [book['id']]
    reason = res['books'][0]['recommendation_reason']
    assert 'Kiểm kê chu kỳ' in reason
    assert 'Tóm tắt biên mục' in reason


def test_year_recency_ranks_newer_edition_ahead_when_relevance_ties(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    store = Store(tmp_path / 'rec-year.sqlite3')

    old = _seed_book(store.connect, 'Giáo trình lập trình Python', year='2012', subjects='Python')
    unknown = _seed_book(store.connect, 'Giáo trình lập trình Python', year='', subjects='Python')
    newest = _seed_book(store.connect, 'Giáo trình lập trình Python', year='2024', subjects='Python')
    mid = _seed_book(store.connect, 'Giáo trình lập trình Python', year='2019', subjects='Python')

    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))
    res = recommendations.recommend_books(state, 'Gợi ý sách Python')
    assert [b['id'] for b in res['books']] == [newest['id'], mid['id'], old['id'], unknown['id']]


def test_llm_extract_book_topic_is_skipped_when_direct_deterministic_search_hits(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    store = Store(tmp_path / 'rec-llm-gate.sqlite3')
    py = _seed_book(store.connect, 'Giáo trình lập trình Python cơ bản', year='2024', subjects='Python')
    net = _seed_book(store.connect, 'Bài giảng mạng máy tính', year='2023', subjects='Mạng máy tính')
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=False))

    calls = []
    monkeypatch.setattr(recommendations, 'extract_book_topic', lambda q: calls.append(q) or 'Python')

    # Direct query with deterministic catalog hits MUST skip unnecessary LLM call.
    direct = recommendations.recommend_books(state, 'Gợi ý sách Python cho người mới')
    assert [b['id'] for b in direct['books']] == [py['id']]
    assert calls == []
    assert direct['used_model'] is False

    # Zero-hit deterministic query MUST invoke LLM topic extractor fallback.
    monkeypatch.setattr(recommendations, 'extract_book_topic', lambda q: calls.append(q) or 'mạng máy tính')
    recovered = recommendations.recommend_books(state, 'Gợi ý sách cho sinh viên chuẩn bị thi chứng chỉ mạng máy tính thực tế')
    assert len(calls) == 1
    assert recovered['used_model'] is True
    assert [b['id'] for b in recovered['books']] == [net['id']]

    # Advisory goal phrasing continues to support catalog_ai mode cleanly.
    calls.clear()
    advisory = assistant.answer_question(state, 'Tư vấn cho mình sách để tìm hiểu mạng máy tính')
    assert len(calls) == 1
    assert advisory['mode'] == 'catalog_ai'
    assert advisory['books'][0]['id'] == net['id']
