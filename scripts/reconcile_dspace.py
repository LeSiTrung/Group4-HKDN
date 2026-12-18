"""Collect and reconcile public UTH DSpace metadata against the catalog; writes only with --apply."""
import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))

import collect_dspace
from _db_guard import ensure_local_sqlite_safe
from app.config import Settings
from app.database.connection import Store
from app.services import integrations as network
from app.services.dspace_catalog import (
    apply_reconciliation,
    plan_reconciliation,
    public_reconciliation_report,
    read_catalog_dspace_state,
)


def _validate_report_path(report_path, records_dir, database, parser):
    resolved_report = report_path.resolve()
    resolved_records = records_dir.resolve()
    if resolved_records == resolved_report or resolved_records in resolved_report.parents:
        parser.error('Report must be outside the raw records directory.')
    protected = {Path(str(database) + suffix).resolve() for suffix in ('', '-wal', '-shm', '-journal')}
    if resolved_report in protected:
        parser.error('Report must not overwrite the SQLite database or its companion files.')


def _write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='DSpace collection directory (default: DATA_DIR/uth-dspace)')
    parser.add_argument('--database', type=Path, help='SQLite catalog database path (default: DATA_DIR/library.sqlite3)')
    parser.add_argument('--baseline-records', type=Path, help='Optional prior DSpace records directory for canonical SHA-256 and operator-edit diffing')
    parser.add_argument('--refresh', choices=('lastmod', 'all', 'resume'), default='lastmod',
                        help='Collection refresh mode when collecting (default: lastmod incremental refresh)')
    parser.add_argument('--skip-collect', action='store_true', help='Skip network collection and reconcile an existing collection directory')
    parser.add_argument('--limit', type=int, help='Partial smoke collection only; withdrawals are suppressed and --apply is refused')
    parser.add_argument('--apply', action='store_true', help='Apply planned withdrawals, updates, and imports in one BEGIN IMMEDIATE transaction')
    parser.add_argument('--publish', action='store_true', help='Publish newly imported records on --apply; existing records preserve draft/published status')
    parser.add_argument('--report', type=Path, help='Output JSON report path (default: <output>/dspace-reconcile-report.json)')
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error('limit must be positive')
    if args.limit is not None and args.apply:
        parser.error('--apply cannot be used with a partial --limit collection.')
    if args.baseline_records is not None and not args.baseline_records.is_dir():
        parser.error('--baseline-records directory does not exist.')

    settings = Settings.load()
    output_dir = args.output or (settings.data_dir / 'uth-dspace')
    database = args.database or (settings.data_dir / 'library.sqlite3')
    records_dir = output_dir / 'records'
    report_target = args.report or (output_dir / 'dspace-reconcile-report.json')
    _validate_report_path(report_target, records_dir, database, parser)
    ensure_local_sqlite_safe(database)

    if not args.skip_collect:
        catalog_by_url, _, _ = read_catalog_dspace_state(database)
        try:
            collect_result = collect_dspace.collect(
                output_dir,
                limit=args.limit,
                refresh=args.refresh,
                verify_missing_urls=set(catalog_by_url) if args.limit is None else (),
            )
        except (ValueError, RuntimeError, ET.ParseError, network.IntegrationError) as error:
            parser.exit(1, 'Collection stopped: ' + (error.detail if isinstance(error, network.IntegrationError) else str(error)) + '\n')
        if collect_result['failed'] > 0 or collect_result['stopped']:
            parser.exit(1, f"Collection incomplete (failed={collect_result['failed']}, stopped={collect_result['stopped']}); reconciliation aborted.\n")
    elif not records_dir.is_dir():
        parser.error('Records directory does not exist.')

    try:
        plan = plan_reconciliation(
            output_dir,
            database,
            publish_new=args.publish,
            baseline_records=args.baseline_records,
            allow_incomplete=args.limit is not None,
        )
    except ValueError as error:
        parser.exit(1, 'Reconciliation aborted: ' + str(error) + '\n')

    if args.apply:
        store = Store(database)
        report = apply_reconciliation(store.connect, plan)
    else:
        report = public_reconciliation_report(plan)

    _write_report(report_target, report)
    print(json.dumps({
        'applied': report['applied'],
        'publish_new': report['publish_new'],
        'collection_complete': report['collection_complete'],
        **report['summary'],
        'report': str(report_target),
    }, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
