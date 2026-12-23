"""Stage verified OPAC listing metadata; writes only with --apply."""
import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))
from app.database.postgres import open_store
from app.services.opac_catalog import import_books, stage_pack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pack', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--apply', action='store_true', help='Import accepted metadata into UTH_POSTGRES_URL; back it up first.')
    parser.add_argument('--publish', action='store_true', help='Publish newly inserted rows; existing rows remain unchanged.')
    args = parser.parse_args()
    manifest = args.manifest or args.pack.with_name('catalog-listings-manifest.json')
    target = args.report or args.pack.with_name('opac-import-report.json')
    if target.resolve() in {args.pack.resolve(), manifest.resolve()}:
        parser.error('Report must not overwrite the pack or manifest.')
    try:
        books, report = stage_pack(args.pack, manifest, published=args.publish)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        parser.exit(1, 'Pack rejected before database writes: ' + str(error) + '\n')
    report.update(applied=args.apply, publish_new=args.publish, imported=0, skipped_existing=0)
    if args.apply and books:
        with closing(open_store()) as store:
            report.update(import_books(store.connect, books))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({**{k: v for k, v in report.items() if k != 'rejected'}, 'rejected': len(report['rejected']), 'report': str(target)}))
    return 1 if report['rejected'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
