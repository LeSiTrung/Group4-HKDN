"""Serve a dedicated UTH demonstration on loopback with no production accounts.

UTH_DEMO_PG names the PostgreSQL 16 server that holds it; scripts/defense.ps1 starts one in Docker.
--demo puts the labelled sample accounts, loans and conversations back to their first state before the server starts.
"""

import argparse
import gzip
import json
import os
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


COLUMNS = "title,author,year,kind,subjects,description,source_url,checked_at,published"


def own_database(name):
    """The connection string of a database on the demonstration server, created on the first run."""
    import psycopg
    from psycopg.conninfo import make_conninfo

    server = os.getenv("UTH_DEMO_PG", "postgresql://postgres:demo@127.0.0.1:18093/postgres")
    with psycopg.connect(server, autocommit=True) as pg:
        if not pg.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            pg.execute(f"CREATE DATABASE {name}")
    return make_conninfo(server, dbname=name)


def prepare(dsn, catalog):
    from app.database.postgres import PostgresStore
    from app.database.setup import upgrade
    from app.services.knowledge import KnowledgeInput, insert_knowledge, seed

    upgrade(dsn)
    with closing(PostgresStore(dsn, min_size=1, max_size=1)) as store:
        seed(store.connect, ROOT / "data/faq/library.json")
        with store.connect() as db:
            if not db.execute("SELECT 1 FROM meta WHERE key='demo_faq'").fetchone():
                for path in sorted((ROOT / "data/faq").glob("public-library-*.json")):
                    for item in json.loads(path.read_text(encoding="utf8")):
                        if item.get("published"):
                            insert_knowledge(db, KnowledgeInput.model_validate(item))
                db.execute("INSERT INTO meta VALUES('demo_faq','1')")
            if catalog and not db.execute("SELECT 1 FROM meta WHERE key='demo_books'").fetchone():
                with gzip.open(catalog, "rt", encoding="utf8") as lines:
                    books = [json.loads(line) for line in lines]
                # A few large statements: the search index is brought up to date once for each.
                for start in range(0, len(books), 5000):
                    db.execute(
                        f"INSERT INTO books({COLUMNS}) SELECT {COLUMNS} FROM jsonb_populate_recordset(NULL::books, ?::jsonb) "
                        "WHERE published ON CONFLICT(source_url) DO NOTHING",
                        (json.dumps(books[start:start + 5000], ensure_ascii=False),),
                    )
                db.execute("INSERT INTO meta VALUES('demo_books','1')")


def show_accounts(dsn):
    sys.path.insert(0, str(ROOT))
    from scripts import demo_data

    card = ROOT / "output/bao-ve/tai-khoan-demo.txt"
    secret = demo_data.password(card)
    created = demo_data.seed_local(dsn, secret)
    demo_data.write_accounts(card, secret, "http://127.0.0.1:18091", created)
    print(f"\nDa dat lai du lieu mau. Phieu cho nhan: #{created['pickup']}, phieu qua han: #{created['overdue']}.")
    print(f"Tai khoan va mat khau: {card}\n", flush=True)


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--tunnel", action="store_true")
    parser.add_argument(
        "--admin-email",
        help="Create a demo administrator, prompting locally for a password",
    )
    parser.add_argument("--demo", action="store_true", help="Reset the sample accounts, then start the server")
    parser.add_argument("--reset", action="store_true", help="Reset the sample accounts and exit")
    args = parser.parse_args()
    if args.tunnel and (args.demo or args.reset):
        parser.error("Sample accounts share one password, so they stay on this computer: drop --tunnel")
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("Run npm run build in frontend first")
    name = "defense_public" if args.tunnel else "defense_local"
    dsn = own_database(name)
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        UTH_POSTGRES_URL=dsn,
        UTH_DEFENSE_DEMO="1", UTH_NODE="",
        SMTP_HOST="",
        LIBRARY_LOANS_URL="",
        LIBRARY_RENEW_URL="",
        DATA_DIR=str(ROOT / "tmp" / name),
        LLM_PROVIDER="none",
        ENABLE_VECTORS="false",
        ENABLE_CIRCULATION_OPAC_SYNC="false",
        CRAWL_INTERVAL_HOURS="0",
        COOKIE_SECURE=str(args.tunnel).lower(),
        ALLOWED_ORIGINS="https://junndung.tech,https://uth.junndung.tech"
        if args.tunnel
        else "http://127.0.0.1:18091",
    )
    prepare(dsn, args.catalog)
    if args.admin_email:
        from app.cli import main as cli

        sys.argv = ["app.cli", "create-admin", "--email", args.admin_email]
        cli()
        return
    if args.demo or args.reset:
        show_accounts(dsn)
        if args.reset:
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
