"""Safety checks for the laptop rehearsal launcher."""

import gzip
import json
import os
import sys

import pytest
from conftest import SERVER, server

from scripts import defense


@pytest.fixture
def names(monkeypatch):
    """Databases with names of this test run, dropped afterwards."""
    monkeypatch.setenv("UTH_DEMO_PG", SERVER)
    made, own = [], defense.own_database

    def database(name):
        made.append(f"{name}_{os.getpid()}")
        return own(made[-1])

    monkeypatch.setattr(defense, "own_database", database)
    yield made
    for name in made:
        server.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def rows(dsn, query):
    import psycopg

    with psycopg.connect(dsn) as db:
        db.execute("SET search_path TO uth_library")
        return db.execute(query).fetchall()


def test_demo_copies_only_public_books_and_keeps_accounts_separate(tmp_path, names):
    source, empty = tmp_path / "catalog.jsonl.gz", dict.fromkeys(defense.COLUMNS.split(","), "")
    with gzip.open(source, "wt", encoding="utf8") as lines:
        for number, (title, published) in enumerate((("Sách công khai", True), ("Draft", False))):
            print(json.dumps({**empty, "title": title, "kind": "books", "source_url": f"https://example.org/{number}",
                              "checked_at": "2026-01-01", "published": published}, ensure_ascii=False), file=lines)
    dsn = defense.own_database("defense_books")
    defense.prepare(dsn, source)
    defense.prepare(dsn, source)
    assert rows(dsn, "SELECT title FROM books") == [("Sách công khai",)]
    assert rows(dsn, "SELECT * FROM users") == []
    assert rows(dsn, "SELECT count(*) FROM knowledge")[0][0] > 1


def test_demo_import_keeps_the_last_partial_batch(tmp_path, names):
    source = tmp_path / "catalog.jsonl.gz"
    empty = dict.fromkeys(defense.COLUMNS.split(","), "")
    count = defense.CATALOG_BATCH_SIZE + 1
    with gzip.open(source, "wt", encoding="utf8") as lines:
        for number in range(count):
            print(json.dumps({**empty, "title": f"Book {number}", "kind": "books", "source_url": f"https://example.org/{number}",
                              "checked_at": "2026-01-01", "published": True}), file=lines)
    dsn = defense.own_database("defense_batches")
    defense.prepare(dsn, source)
    assert rows(dsn, "SELECT count(DISTINCT title) FROM books_discovery WHERE published") == [(count,)]


def test_demo_admin_uses_its_own_store(tmp_path, monkeypatch, names):
    import getpass
    import secrets

    # Run the real CLI against a temporary database with an ephemeral password.
    (tmp_path / "frontend/dist").mkdir(parents=True)
    (tmp_path / "frontend/dist/index.html").touch()
    (tmp_path / "data/faq").mkdir(parents=True)
    (tmp_path / "data/faq/library.json").write_text("[]", encoding="utf8")
    monkeypatch.setattr(defense, "ROOT", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["defense.py", "--tunnel", "--admin-email", "admin@example.org"]
    )
    monkeypatch.setattr(os, "environ", os.environ.copy())
    password = secrets.token_urlsafe(32)
    monkeypatch.setattr(getpass, "getpass", lambda *a: password)
    defense.main()
    assert os.environ["COOKIE_SECURE"] == "true"
    assert os.environ["ALLOWED_ORIGINS"] == "https://junndung.tech,https://uth.junndung.tech"
    assert names == [f"defense_public_{os.getpid()}"] and names[0] in os.environ["UTH_POSTGRES_URL"]
    assert rows(os.environ["UTH_POSTGRES_URL"], "SELECT email,role FROM users") == [("admin@example.org", "admin")]
