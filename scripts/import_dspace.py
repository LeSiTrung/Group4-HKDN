"""Stage public UTH DSpace metadata; write catalog rows only with --apply."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))

from _db_guard import ensure_local_sqlite_safe
from app.config import Settings
from app.database.connection import Store
from app.services.dspace_catalog import import_books, stage_snapshots_with_hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', type=Path)
    parser.add_argument('--apply', action='store_true', help='Import validated records; back up SQLite first.')
    parser.add_argument('--publish', action='store_true', help='Publish new validated metadata; existing rows are always preserved.')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if not args.records.is_dir():
        parser.error('Records directory does not exist.')
    target = args.report or args.records.parent / 'dspace-import-report.json'
    report_path = target.resolve()
    if args.records.resolve() in report_path.parents:
        parser.error('Report must be outside the raw records directory.')
    database = Settings.load().data_dir / 'library.sqlite3'
    if report_path in {Path(str(database) + suffix).resolve() for suffix in ('', '-wal', '-shm', '-journal')}:
        parser.error('Report must not overwrite the SQLite database or its companion files.')
    if args.apply:
        ensure_local_sqlite_safe(database)
    staged, raw_report = stage_snapshots_with_hashes(args.records, published=args.publish)
    books = [item['book'] for item in staged]
    snapshot_hashes = {item['source_url']: item['sha256'] for item in staged}
    report = {
        'discovered': raw_report['discovered'],
        'accepted': raw_report['accepted'],
        'rejected': [{'file': row['file'], 'reason': row['reason']} for row in raw_report['rejected']],
        'applied': args.apply,
        'publish_new': args.publish,
        'imported': 0,
        'skipped_existing': 0,
    }
    if args.apply and books:
        store = Store(database)
        report.update(import_books(store.connect, books, snapshot_hashes=snapshot_hashes))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({**{key: value for key, value in report.items() if key != 'rejected'}, 'rejected': len(report['rejected']), 'report': str(target)}, ensure_ascii=False))
    return 1 if report['rejected'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
