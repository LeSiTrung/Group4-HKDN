"""Serve a dedicated UTH demonstration on loopback with no production accounts."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def prepare(folder, catalog):
    from app.database.connection import Store
    from app.services.knowledge import KnowledgeInput, insert_knowledge, seed

    store = Store(folder / "library.sqlite3")
    seed(store.connect, ROOT / "data/faq/library.json")
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM meta WHERE key='demo_faq'").fetchone():
            for path in sorted((ROOT / "data/faq").glob("public-library-*.json")):
                for item in json.loads(path.read_text(encoding="utf8")):
                    if item.get("published"):
                        insert_knowledge(db, KnowledgeInput.model_validate(item))
            db.execute("INSERT INTO meta VALUES('demo_faq','1')")
        if (
            catalog
            and not db.execute("SELECT 1 FROM meta WHERE key='demo_books'").fetchone()
        ):
            columns = "title,author,year,kind,subjects,description,source_url,checked_at,published"
            src = sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                db.executemany(
                    f"INSERT INTO books({columns}) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(source_url) DO NOTHING",
                    src.execute(
                        f"SELECT {columns} FROM books WHERE published=1 ORDER BY id"
                    ),
                )
            finally:
                src.close()
            db.execute("INSERT INTO meta VALUES('demo_books','1')")


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--tunnel", action="store_true")
    parser.add_argument(
        "--admin-email",
        help="Create a demo administrator, prompting locally for a password",
    )
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("Run npm run build in frontend first")
    folder = ROOT / "tmp" / ("defense-public" if args.tunnel else "defense-local")
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        UTH_DEFENSE_DEMO="1", UTH_DATABASE_URL="", UTH_NODE="",
        SMTP_HOST="",
        LIBRARY_LOANS_URL="",
        LIBRARY_RENEW_URL="",
        DATA_DIR=str(folder),
        LLM_PROVIDER="none",
        ENABLE_VECTORS="false",
        ENABLE_CIRCULATION_OPAC_SYNC="false",
        CRAWL_INTERVAL_HOURS="0",
        COOKIE_SECURE=str(args.tunnel).lower(),
        ALLOWED_ORIGINS="https://junndung.tech,https://uth.junndung.tech"
        if args.tunnel
        else "http://127.0.0.1:18091",
    )
    prepare(folder, args.catalog)
    if args.admin_email:
        from app.cli import main as cli

        sys.argv = ["app.cli", "create-admin", "--email", args.admin_email]
        cli()
        return
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=18092 if args.tunnel else 18091,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
