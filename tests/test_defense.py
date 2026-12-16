"""Safety checks for the laptop rehearsal launcher."""

import sqlite3
import sys

from scripts import defense


def test_demo_copies_only_public_books_and_keeps_accounts_separate(tmp_path):
    source = tmp_path / "original.sqlite3"
    with sqlite3.connect(source) as db:
        db.executescript("""
            CREATE TABLE books(id INTEGER, title, author, year, kind, subjects, description, source_url, checked_at, published);
            INSERT INTO books VALUES (1,'Public','','','books','','','https://example.org/1','2026-01-01',1);
            INSERT INTO books VALUES (2,'Draft','','','books','','','https://example.org/2','2026-01-01',0);
            CREATE TABLE users(email);
            INSERT INTO users VALUES ('private@example.org');
        """)
    folder = tmp_path / "demo"
    defense.prepare(folder, source)
    defense.prepare(folder, source)
    with sqlite3.connect(folder / "library.sqlite3") as db:
        assert db.execute("SELECT title FROM books").fetchall() == [("Public",)]
        assert not db.execute("SELECT * FROM users").fetchall()
        assert db.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0] > 1
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def test_demo_admin_uses_its_own_store(tmp_path, monkeypatch):
    import getpass
    import os
    import secrets

    # Run the real CLI against a temporary database with an ephemeral password.
    (tmp_path / "frontend/dist").mkdir(parents=True)
    (tmp_path / "frontend/dist/index.html").touch()
    monkeypatch.setattr(defense, "ROOT", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["defense.py", "--tunnel", "--admin-email", "admin@example.org"]
    )
    monkeypatch.setattr(
        defense, "prepare", lambda folder, catalog: folder.mkdir(parents=True)
    )
    monkeypatch.setattr(os, "environ", os.environ.copy())
    password = secrets.token_urlsafe(32)
    monkeypatch.setattr(getpass, "getpass", lambda *a: password)
    defense.main()
    assert os.environ["COOKIE_SECURE"] == "true"
    assert os.environ["ALLOWED_ORIGINS"] == "https://junndung.tech,https://uth.junndung.tech"
    with sqlite3.connect(tmp_path / "tmp/defense-public/library.sqlite3") as db:
        assert db.execute("SELECT email,role FROM users").fetchall() == [
            ("admin@example.org", "admin")
        ]
    assert not (tmp_path / "tmp/defense-local").exists()
