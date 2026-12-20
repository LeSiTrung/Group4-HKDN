from types import SimpleNamespace

import pytest
from app.database.connection import Store
from app.services import catalog
from app.services.knowledge import today


@pytest.fixture
def state(tmp_path,monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS','true')
    store=Store(tmp_path/'library.sqlite3')
    return SimpleNamespace(db=store.connect,settings=SimpleNamespace(testing=False),
                           vectors=SimpleNamespace(prepare_books=lambda load:'ready'))


def add(state,title='Python cơ bản',**changes):
    with state.db() as db:
        count=db.execute('SELECT count(*) FROM books').fetchone()[0]
        values={'title':title,'author':'Nguyễn Văn An','published':True,
                'source_url':f'https://lic.ut.edu.vn/synthetic-precision-{count}/','checked_at':today()}
        return catalog.save_book(db,catalog.BookInput(**{**values,**changes}))


@pytest.mark.parametrize('query',['quuxzzvector zzzyyintegration','frobnicator blarglesnort'])
def test_all_unknown_terms_cannot_become_high_scoring_semantic_results(state,query):
    add(state,subjects='Lập trình',description='Tài liệu hướng dẫn Python.')
    calls=[]
    def search(query,documents,**kwargs):
        calls.append(query)
        return [(documents[0],.99)]
    state.vectors.search=search
    assert catalog.search_books(state,query)==[]
    assert calls==[query]


@pytest.mark.parametrize('query,metadata',[
    ('Python practical exercises',{}),
    ('pythom practical exercises',{}),
    ('phân tích quan sát',{'title':'Thống kê cơ bản','subjects':'Phân tích dữ liệu'}),
    ('statistical forecasting uncertainty',{'title':'Thống kê cơ bản','description':'Statistical methods.'}),
])
def test_semantic_results_keep_partial_topic_evidence_including_typos(state,query,metadata):
    row=add(state,**metadata)
    assert catalog.search_local(state.db,query)==[]
    state.vectors.search=lambda query,documents,**kwargs:[(documents[0],.7)]
    assert [book['id'] for book in catalog.search_books(state,query)]==[row['id']]


def test_author_name_alone_does_not_ground_a_semantic_topic(state):
    add(state)
    state.vectors.search=lambda query,documents,**kwargs:[(documents[0],.99)]
    assert catalog.search_books(state,'nguyen quuxzz zzzyy')==[]


@pytest.mark.parametrize('field',['title','author'])
def test_structured_missing_terms_do_not_use_semantic_fallback(state,field):
    add(state)
    state.vectors.search=lambda *args,**kwargs:pytest.fail('Structured lookup must remain exact')
    assert catalog.search_books(state,'quuxzzvector zzzyyintegration',field=field)==[]


def test_semantic_gate_keeps_kind_filter_full_inventory_and_draft_isolation(state):
    printed=add(state,kind='books')
    digital=add(state,kind='digital')
    draft=add(state,published=False)
    calls=[]
    def search(query,documents,namespace,source_ids,*,ready_only=False):
        assert ready_only
        calls.append((documents,namespace,source_ids))
        return [(document,.8) for document in [*documents,draft]]
    state.vectors.search=search
    assert [row['id'] for row in catalog.search_books(state,'python practical exercises','digital')]==[digital['id']]
    documents,namespace,source_ids=calls[0]
    assert {document['id'] for document in documents}=={printed['id'],digital['id']}
    assert namespace=='books' and source_ids=={digital['id']}


@pytest.mark.parametrize('change',["published=0","title='Thống kê',description='',subjects=''"])
def test_semantic_candidates_revalidate_current_visibility_and_topic(state,change):
    row=add(state)
    def search(query,documents,**kwargs):
        with state.db() as db:
            db.execute('UPDATE books SET '+change+' WHERE id=?',(row['id'],))
        return [(documents[0],.99)]
    state.vectors.search=search
    assert catalog.search_books(state,'python practical exercises')==[]


def test_warm_single_token_http_lookup_skips_semantic_only_metadata_work(state, monkeypatch):
    from app.api import library
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    # Keep search rows/circulation local; there is no real catalog or model here.
    titles = [f"Python Practice Manual {i}" for i in range(251)]
    with state.db() as db:
        db.executemany(
            """INSERT INTO books(title,kind,subjects,source_url,checked_at,published)
               VALUES(?,'books','Programming',?,'2026-12-01',1)""",
            [(title, f"https://example.invalid/catalog/{i}") for i, title in enumerate(titles)],
        )

    app = FastAPI()
    app.include_router(library.router, prefix="/api")
    app.state.db = state.db
    app.state.settings = SimpleNamespace(testing=False, circulation=False)
    app.state.vectors = SimpleNamespace(
        prepare_books=lambda *_: pytest.fail("One lexical token must not start semantic retrieval")
    )
    modes = []
    app.state.retrieval_metrics = SimpleNamespace(
        record_catalog=lambda mode, degraded: modes.append((mode, degraded))
    )
    params = {"q": "Python", "source": "local", "field": "all", "page_size": 5}
    with TestClient(app) as client:
        cold = client.get("/api/catalog", params=params)
        cold.raise_for_status()
        expected = cold.json()

        original = catalog._normalized_metadata
        titles = set(titles)
        scanned = []

        def track(value):
            if value in titles or value.startswith("Python Practice Manual "):
                scanned.append(value)
            return original(value)

        monkeypatch.setattr(catalog, "_normalized_metadata", track)
        original_isbn = catalog._extract_query_isbns
        isbn_checks = []

        def track_isbn(value):
            isbn_checks.append(value)
            return original_isbn(value)

        monkeypatch.setattr(catalog, "_extract_query_isbns", track_isbn)
        warm = client.get("/api/catalog", params=params)
        warm.raise_for_status()

    assert expected["source"] == "local"
    assert expected["total"] == 251
    assert len(expected["items"]) == 5
    assert "semantic_status" not in expected
    assert warm.json() == expected
    assert modes == [("lexical", False), ("lexical", False)]
    assert (len(scanned), len(isbn_checks)) == (0, 0)


@pytest.mark.parametrize(
    ("query", "titles", "expected_calls"),
    [
        ("applied topology", ["Applied Topology", "Applied Topology Methods"], 0),
        ("978-0-306-40615-7 handbooks", ["Research Notebook", "Worked Examples"], 0),
        ("applied topology", ["Applied Topology Methods"], 0),
        ("applied topology", ["Applied Topology Methods", "Advanced Applied Topology"], 1),
    ],
    ids=("exact-title", "isbn", "unique-phrase", "eligible-hybrid"),
)
def test_semantics_still_respects_exact_match_guards(state, monkeypatch, query, titles, expected_calls):
    rows = [{"id": index, "title": title} for index, title in enumerate(titles, 1)]
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "true")
    monkeypatch.setattr(catalog, "_warehouse_topic_matches", lambda *_: None)
    monkeypatch.setattr(catalog, "_search_phrase_fast", lambda *_: rows)
    monkeypatch.setattr(catalog, "_bilingual_expansion_pairs", lambda *_: ([], set()))
    calls = []
    modes = []
    state.vectors.prepare_books = lambda _: calls.append(True) or "preparing"
    state.retrieval_metrics = SimpleNamespace(
        record_catalog=lambda mode, degraded: modes.append((mode, degraded))
    )
    assert catalog.search_books_with_status(state, query) == (rows, None)
    assert len(calls) == expected_calls
    assert modes == [("lexical", bool(expected_calls))]
