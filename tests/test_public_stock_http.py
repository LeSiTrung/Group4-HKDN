"""Public inventory checks on a test-owned catalogue, with ordered payload parity."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from app.api import catalog, library
from app.services import advanced_search, circulation
from database import Store, watch
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def inventory_api(tmp_path, monkeypatch):
    ids = [*range(1, 404), 3_000_000_000]
    rows = [
        {"id": i, "kind": "books", "title": f"Fixture {i}", "url": f"https://example.invalid/{i}"}
        for i in ids
    ] + [{"id": 405, "kind": "digital", "title": "Online", "url": "https://example.invalid/digital"}]
    store = Store(tmp_path)
    with store.connect() as db:
        db.execute("INSERT INTO users(email,name,password_hash) VALUES ('reader@example.test','Reader','x')")
        db.executemany("INSERT INTO books(id,title,source_url,checked_at) VALUES (?,?,?,'2026-01-01')",
                       [(row["id"], row["title"], row["url"]) for row in rows])
        db.executemany("INSERT INTO catalog_stock VALUES (?,?)",
                       [(i, 0 if i == 1 else 2) for i in ids if i not in (2, 3, 4)])
        db.executemany("INSERT INTO catalog_loans(book_id,user_id,status) VALUES (?,1,?)",
                       [(2, "returned"), (4, "reserved"), (5, "checked_out"), (5, "reserved")])
    reads, checkouts = watch(monkeypatch), []

    @contextmanager
    def factory():
        checkouts.append(True)
        with store.connect() as db:
            yield db

    app = FastAPI()
    app.state.db = factory
    app.state.settings = SimpleNamespace(circulation=True, circulation_default_copies=3)
    app.include_router(library.router, prefix="/api")
    app.include_router(catalog.router, prefix="/api")
    monkeypatch.setattr(library, "search_books_with_status", lambda *_: (list(rows), None))
    monkeypatch.setattr(catalog, "public_book", lambda _, key: next((r for r in rows if r["id"] == key), None))
    monkeypatch.setattr(catalog, "find_related_books", lambda *_, **__: [{"id": 1, "title": "Related"}])
    with TestClient(app) as client:
        yield client, app.state, store, rows, reads, checkouts


def stock_queries(reads):
    return [q for q in reads if "catalog_stock" in q or "catalog_loans" in q]


def test_filter_reuses_fresh_inventory_for_ordered_page(inventory_api):
    client, state, store, rows, reads, checkouts = inventory_api
    with store.connect() as db:
        listed = circulation.attach_circulation(db, rows, state.settings)
    expected = [
        item for item in listed
        if item["kind"] == "books" and item["circulation"]["available"] and not item["circulation"]["stock_default"]
    ]
    reads.clear()
    args = {"q": "Fixture", "available": True, "page_size": 10, "page": 2}
    response = client.get("/api/catalog", params=args)
    assert response.status_code == 200
    data = response.json()
    assert (data["total"], data["page"], data["items"]) == (len(expected), 2, expected[10:20])
    assert (len(checkouts), len(stock_queries(reads))) == (1, 1)
    assert all("circulation" not in b for b in rows)
    changed = expected[0]["id"]
    with store.connect() as db:
        db.execute("INSERT INTO catalog_stock VALUES (?,0) ON CONFLICT(book_id) DO UPDATE SET total_copies=0", (changed,))
    fresh = client.get("/api/catalog", params={**args, "page_size": 50, "page": 1}).json()
    assert fresh["total"] == len(expected) - 1
    assert changed not in [b["id"] for b in fresh["items"]]
    assert all(b["circulation"]["user_loan"] is None for b in fresh["items"])


def test_filter_no_inventory_reads_for_digital_or_disabled(inventory_api):
    client, state, _, rows, reads, checkouts = inventory_api
    subset = [rows[1], rows[0], rows[1], rows[-2], rows[-1]]
    assert advanced_search.filter_records(state, subset, {"available": True}) == [rows[1], rows[1], rows[-2]]
    checkouts.clear()
    reads.clear()
    assert advanced_search.filter_records(state, [rows[-1]], {"available": True}) == []
    assert checkouts == reads == []
    state.settings.circulation = False
    assert client.get("/api/catalog", params={"q": "Fixture", "available": True}).json()["items"] == []
    assert checkouts == reads == []


@pytest.mark.parametrize("book_id, expected_queries", [(1, 2), (2, 2), (3, 2), (4, 2), (3_000_000_000, 2), (405, 0)])
def test_detail_compacts_inventory_and_preserves_circulation_fields(inventory_api, book_id, expected_queries):
    client, state, store, rows, reads, checkouts = inventory_api
    row = next(r for r in rows if r["id"] == book_id)
    with store.connect() as db:
        legacy = circulation.build_book_circulation(db, row, state.settings)
    reads.clear()
    response = client.get(f"/api/catalog/{book_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["related"] == [{"id": 1, "title": "Related"}]
    assert payload["circulation"] == legacy
    assert len(stock_queries(reads)) == expected_queries
    assert len(checkouts) == int(expected_queries > 0)


def test_public_inventory_batches_only_before_dispatch(monkeypatch):
    from concurrent.futures import Future, ThreadPoolExecutor
    from threading import Event

    store = object()
    dispatched, queued, joined, release = (Event() for _ in range(4))
    calls = []

    def read(current, ids):
        calls.append((current, ids))
        if len(calls) == 1:
            dispatched.set()
            assert release.wait(5)
            return 'old'
        return 'new'

    def wait_for_dispatch(previous, timeout):
        queued.set()
        assert joined.wait(5)
        release.set()

    class ObservedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout=5)

    monkeypatch.setattr(circulation, 'Future', ObservedFuture)
    monkeypatch.setattr(circulation, 'wait', wait_for_dispatch)
    monkeypatch.setattr(circulation, '_read_public_inventory', read)
    with ThreadPoolExecutor(3) as pool:
        def request():
            return pool.submit(circulation.read_catalog_revision_and_inventory, store, (1, 2))

        first = request()
        assert dispatched.wait(5)
        second = request()
        assert queued.wait(5)
        third = request()
        assert [job.result(timeout=5) for job in (first, second, third)] == ['old', 'new', 'new']
    assert calls == [(store, (1, 2))] * 2
    assert (store, (1, 2)) not in circulation._active_reads
    assert (store, (1, 2)) not in circulation._pending_reads


def test_inventory_failure_does_not_poison_next_snapshot(monkeypatch):
    store = object()
    results = iter([None, 'fresh'])

    def read(current, ids):
        result = next(results)
        if result is None:
            raise TimeoutError('unavailable')
        return result

    monkeypatch.setattr(circulation, '_read_public_inventory', read)
    with pytest.raises(TimeoutError):
        circulation.read_catalog_revision_and_inventory(store, (1,))
    assert (store, (1,)) not in circulation._active_reads
    assert (store, (1,)) not in circulation._pending_reads
    assert circulation.read_catalog_revision_and_inventory(store, (1,)) == 'fresh'
