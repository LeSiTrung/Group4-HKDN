"""Correct look-alike letters (Ð, Cyrillic а/е/о…) and a loose "C ++" in catalogue records saved before they were cleaned on entry.

Lists the records by default. Pass --apply to save the corrections; each one leaves an audit row.

    docker exec <app> python /app/scripts/repair_catalog_letters.py
    docker exec <app> python /app/scripts/repair_catalog_letters.py --apply
    python scripts/repair_catalog_letters.py --sqlite backend/data/library.sqlite3
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

FIELDS = ("title", "author", "subjects")


def corrections(db):
    from app.services.catalog import clean_letters

    found = []
    for row in db.execute(f"SELECT id,{','.join(FIELDS)} FROM books ORDER BY id").fetchall():
        changed = {field: clean_letters(row[field]) for field in FIELDS if clean_letters(row[field]) != row[field]}
        if changed:
            found.append((row["id"], changed))
    return found


def repair(db):
    found = corrections(db)
    for book_id, changed in found:
        db.execute(f"UPDATE books SET {','.join(f'{field}=?' for field in changed)} WHERE id=?", (*changed.values(), book_id))
        db.execute("INSERT INTO audit(actor_id,action,target) VALUES (NULL,'book.letters.repair',?)", (str(book_id),))
    return found


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Save the corrections")
    parser.add_argument("--sqlite", help="Work on this SQLite file instead of UTH_POSTGRES_URL")
    args = parser.parse_args()
    if args.sqlite:
        from app.database.connection import Store

        store = Store(Path(args.sqlite))
    else:
        from app.database.postgres import PostgresStore

        store = PostgresStore(os.environ["UTH_POSTGRES_URL"], min_size=1, max_size=1)
    try:
        with store.connect() as db:
            found = repair(db) if args.apply else corrections(db)
        for book_id, changed in found:
            print(book_id, "; ".join(f"{field}: {value}" for field, value in changed.items())[:160])
        print(f"{'Đã sửa' if args.apply else 'Cần sửa'} {len(found)} biểu ghi.")
    finally:
        if hasattr(store, "close"):
            store.close()


if __name__ == "__main__":
    main()
