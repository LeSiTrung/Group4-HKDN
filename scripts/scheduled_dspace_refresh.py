"""Scheduled DSpace incremental refresh wrapper with safety guards, backup, and reporting.

Runs:
  1. Acquire exclusive scheduled-refresh lock (and respect collector.lock).
  2. Collect public UTH DSpace snapshots with ``--refresh lastmod`` (default).
  3. Run read-only reconciliation dry-run (zero SQLite writes).
  4. Evaluate safety guards (complete collection, inventory floor, withdrawal caps,
     rejected-record caps). Any tripped guard holds for operator review with zero writes.
  5. Short-circuit as ``noop_up_to_date`` when dry-run shows zero pending DB mutations.
  6. Create and verify a pre-apply SQLite backup via ``python -m app.cli backup``.
  7. Apply planned reconciliation atomically in one ``BEGIN IMMEDIATE`` transaction.
  8. Optionally refresh the ``books`` Qdrant vector namespace when published books changed.
  9. Write structured JSONL logs, per-run JSON report, ``latest.json``, and ``history.jsonl``.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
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

EXIT_OK = 0
EXIT_HELD_FOR_REVIEW = 3
EXIT_LOCK_HELD = 4
EXIT_COLLECTION_FAILED = 5
EXIT_BACKUP_FAILED = 6
EXIT_APPLY_OR_REINDEX_FAILED = 7

BACKUP_PREFIX = 'dspace-refresh-'
_QDRANT_LOCK_SIGNATURES = (
    'already accessed by another instance',
    'Storage folder',
    'Resource temporarily unavailable',
)

DEFAULT_CONFIG = {
    'refresh': 'lastmod',
    'publish': False,
    'skip_collect': False,
    'dry_run_only': False,
    'approve_withdrawals': False,
    'max_withdrawals': 10,
    'max_withdrawal_ratio': 0.02,
    'min_inventory_ratio': 0.85,
    'min_catalog_for_ratio': 100,
    'max_rejected': 25,
    'max_rejected_in_catalog': 10,
    'backup_always': False,
    'verify_backup': True,
    'keep_backups': 14,
    'reindex': 'auto',
    'stale_warning_hours': 36,
}


class LockHeldError(RuntimeError):
    """Raised when another refresh or collector already owns the target output directory."""


class _JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            'ts': datetime.now(UTC).isoformat(timespec='milliseconds'),
            'level': record.levelname,
            'logger': record.name,
            'msg': record.getMessage(),
        }
        extra_fields = getattr(record, 'fields', None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        return json.dumps(payload, ensure_ascii=False)


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for attempt in range(8):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.05 * 2 ** attempt)


def _append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + '\n')


@contextmanager
def refresh_lock(directory: Path):
    """Acquire an exclusive non-blocking lock for scheduled refresh runs."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / 'scheduled-refresh.lock'
    with lock_path.open('a+b') as handle:
        if not handle.tell():
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise LockHeldError('Scheduled DSpace refresh already running for this output directory') from None
        try:
            yield lock_path
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _assert_collector_unlocked(directory: Path) -> None:
    """Verify no standalone collector currently holds collector.lock."""
    try:
        with collect_dspace.collection_lock(directory):
            pass
    except RuntimeError as exc:
        raise LockHeldError(str(exc)) from None


def _validate_output_path(target: Path, records_dir: Path, database: Path, label: str) -> None:
    resolved_target = target.resolve()
    resolved_records = records_dir.resolve()
    if resolved_records == resolved_target or resolved_records in resolved_target.parents:
        raise ValueError(f'{label} must be outside the raw records directory.')
    protected = {Path(str(database) + suffix).resolve() for suffix in ('', '-wal', '-shm', '-journal')}
    if resolved_target in protected:
        raise ValueError(f'{label} must not overwrite the SQLite database or its companion files.')


def _open_run_logger(log_file: Path, run_id: str) -> tuple[logging.Logger, logging.Handler]:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f'uth.dspace.scheduled.{run_id}')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding='utf-8')
    handler.setFormatter(_JsonLineFormatter())
    logger.addHandler(handler)
    return logger, handler


def _log_event(logger: logging.Logger, level: int, run_id: str, event: str, **fields) -> None:
    logger.log(level, event, extra={'fields': {'run_id': run_id, 'event': event, **fields}})


def count_pending_mutations(plan: dict) -> dict:
    actions = plan.get('_actions', {})
    withdraw_count = len(actions.get('withdraw', ()))
    update_actions = actions.get('update', ())
    update_count = len(update_actions)
    update_published_count = sum(1 for item in update_actions if item.get('was_published'))
    sync_hash_only_count = len(actions.get('sync_hash_only', ()))
    preserve_edit_count = len(actions.get('preserve_operator_edit', ()))
    import_count = len(actions.get('import', ()))
    backfill_sync_count = len(actions.get('backfill_sync', ()))
    total_mutations = (
        withdraw_count
        + update_count
        + sync_hash_only_count
        + preserve_edit_count
        + import_count
        + backfill_sync_count
    )
    published_mutations = (
        withdraw_count
        + update_published_count
        + (import_count if plan.get('publish_new') else 0)
    )
    return {
        'withdraw': withdraw_count,
        'update': update_count,
        'update_published': update_published_count,
        'sync_hash_only': sync_hash_only_count,
        'preserve_operator_edit': preserve_edit_count,
        'import': import_count,
        'backfill_sync': backfill_sync_count,
        'total_mutations': total_mutations,
        'published_mutations': published_mutations,
    }


def evaluate_safety_guards(plan: dict, config: dict, *, approve_withdrawals: bool = False) -> dict:
    """Evaluate dry-run safety guards; non-clean results hold for operator review."""
    summary = plan['summary']
    catalog_published = int(summary.get('catalog_dspace_published', 0))
    inventory_total = int(summary.get('inventory_total', 0))
    withdrawn = int(summary.get('withdrawn', 0))
    staged_rejected = int(summary.get('staged_rejected', 0))
    rejected_in_catalog = sum(1 for row in plan.get('rejected', ()) if row.get('in_catalog'))

    max_withdrawals = int(config['max_withdrawals'])
    max_withdrawal_ratio = float(config['max_withdrawal_ratio'])
    min_inventory_ratio = float(config['min_inventory_ratio'])
    min_catalog_for_ratio = int(config['min_catalog_for_ratio'])
    max_rejected = int(config['max_rejected'])
    max_rejected_in_catalog = int(config['max_rejected_in_catalog'])

    withdrawal_ratio = (withdrawn / catalog_published) if catalog_published > 0 else 0.0
    inventory_ratio = (inventory_total / catalog_published) if catalog_published > 0 else 1.0

    reasons = []
    overridden_reasons = []

    if not plan.get('collection_complete'):
        reasons.append({
            'code': 'incomplete_collection',
            'overridable': False,
            'detail': 'Collection manifest is incomplete; automatic apply is forbidden.',
        })
    if plan.get('warnings'):
        reasons.append({
            'code': 'plan_warnings_present',
            'overridable': False,
            'detail': '; '.join(str(w) for w in plan['warnings']),
        })

    overridable_checks = []
    if catalog_published >= min_catalog_for_ratio and inventory_ratio < min_inventory_ratio:
        overridable_checks.append({
            'code': 'inventory_drop_below_floor',
            'overridable': True,
            'observed': round(inventory_ratio, 4),
            'threshold': min_inventory_ratio,
            'detail': (
                f'Fresh sitemap inventory ({inventory_total}) is {inventory_ratio:.1%} of published '
                f'DSpace catalog ({catalog_published}), below {min_inventory_ratio:.0%} floor.'
            ),
        })
    if withdrawn > max_withdrawals:
        overridable_checks.append({
            'code': 'withdrawals_exceed_max',
            'overridable': True,
            'observed': withdrawn,
            'threshold': max_withdrawals,
            'detail': f'Planned withdrawals ({withdrawn}) exceed max_withdrawals ({max_withdrawals}).',
        })
    if catalog_published >= min_catalog_for_ratio and withdrawal_ratio > max_withdrawal_ratio:
        overridable_checks.append({
            'code': 'withdrawals_exceed_ratio',
            'overridable': True,
            'observed': round(withdrawal_ratio, 4),
            'threshold': max_withdrawal_ratio,
            'detail': (
                f'Planned withdrawal ratio ({withdrawal_ratio:.2%}) exceeds '
                f'max_withdrawal_ratio ({max_withdrawal_ratio:.2%}).'
            ),
        })
    if staged_rejected > max_rejected:
        overridable_checks.append({
            'code': 'rejected_exceed_max',
            'overridable': True,
            'observed': staged_rejected,
            'threshold': max_rejected,
            'detail': f'Rejected snapshots ({staged_rejected}) exceed max_rejected ({max_rejected}).',
        })
    if rejected_in_catalog > max_rejected_in_catalog:
        overridable_checks.append({
            'code': 'rejected_in_catalog_exceed_max',
            'overridable': True,
            'observed': rejected_in_catalog,
            'threshold': max_rejected_in_catalog,
            'detail': (
                f'Rejected catalog items ({rejected_in_catalog}) exceed '
                f'max_rejected_in_catalog ({max_rejected_in_catalog}).'
            ),
        })

    for item in overridable_checks:
        if approve_withdrawals:
            overridden_reasons.append(item)
        else:
            reasons.append(item)

    return {
        'passed': len(reasons) == 0,
        'approve_withdrawals': bool(approve_withdrawals),
        'reasons': reasons,
        'overridden_reasons': overridden_reasons,
        'thresholds': {
            'max_withdrawals': max_withdrawals,
            'max_withdrawal_ratio': max_withdrawal_ratio,
            'min_inventory_ratio': min_inventory_ratio,
            'min_catalog_for_ratio': min_catalog_for_ratio,
            'max_rejected': max_rejected,
            'max_rejected_in_catalog': max_rejected_in_catalog,
        },
        'observed': {
            'collection_complete': bool(plan.get('collection_complete')),
            'catalog_dspace_published': catalog_published,
            'inventory_total': inventory_total,
            'inventory_ratio': round(inventory_ratio, 4),
            'withdrawn': withdrawn,
            'withdrawal_ratio': round(withdrawal_ratio, 4),
            'staged_rejected': staged_rejected,
            'rejected_in_catalog': rejected_in_catalog,
        },
    }


def verify_sqlite_backup(backup_file: Path) -> dict:
    """Verify SQLite backup integrity strictly read-only before mutating the live DB."""
    if not backup_file.is_file():
        return {'verified': False, 'error': 'backup_file_missing'}
    size_bytes = backup_file.stat().st_size
    if size_bytes <= 0:
        return {'verified': False, 'size_bytes': size_bytes, 'error': 'backup_file_empty'}
    uri = f'{backup_file.resolve().as_uri()}?mode=ro'
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            quick_check = db.execute('PRAGMA quick_check').fetchall()
            if quick_check != [('ok',)]:
                return {
                    'verified': False,
                    'size_bytes': size_bytes,
                    'error': f'quick_check_failed:{quick_check}',
                }
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'books' not in tables:
                return {'verified': False, 'size_bytes': size_bytes, 'error': 'missing_books_table'}
            books_count = int(db.execute('SELECT count(*) FROM books').fetchone()[0])
            user_version = int(db.execute('PRAGMA user_version').fetchone()[0])
        return {
            'verified': True,
            'size_bytes': size_bytes,
            'books_count': books_count,
            'user_version': user_version,
            'error': None,
        }
    except sqlite3.Error as exc:
        return {'verified': False, 'size_bytes': size_bytes, 'error': f'sqlite_error:{exc}'}


def create_sqlite_backup(
    database: Path,
    backup_root: Path,
    run_id: str,
    *,
    verify: bool = True,
    python_executable: str | None = None,
) -> dict:
    """Create a pre-run SQLite backup using ``python -m app.cli backup`` and verify it."""
    if not database.is_file():
        return {
            'status': 'skipped_no_existing_db',
            'method': None,
            'path': None,
            'verified': None,
            'error': None,
        }

    stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    backup_dir = backup_root / f'{BACKUP_PREFIX}{stamp}-{run_id}'
    backup_file = backup_dir / 'library.sqlite3'
    exe = python_executable or sys.executable

    if database.name == 'library.sqlite3':
        env = os.environ.copy()
        env['DATA_DIR'] = str(database.parent.resolve())
        proc = subprocess.run(
            [exe, '-m', 'app.cli', 'backup', str(backup_dir.resolve())],
            cwd=str(ROOT / 'backend'),
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or '').strip()[:500]
            return {
                'status': 'failed',
                'method': 'app.cli backup',
                'path': str(backup_file),
                'verified': False,
                'error': f'backup_cli_exit_{proc.returncode}:{detail}',
            }
        method = 'app.cli backup'
    else:
        # Fallback for non-standard SQLite filenames used in isolated tests.
        backup_dir.mkdir(parents=True, exist_ok=True)
        if backup_file.exists():
            return {
                'status': 'failed',
                'method': 'sqlite_backup_api',
                'path': str(backup_file),
                'verified': False,
                'error': 'backup_already_exists',
            }
        try:
            with (
                closing(sqlite3.connect(f'{database.resolve().as_uri()}?mode=ro', uri=True, timeout=10)) as src,
                closing(sqlite3.connect(backup_file)) as dst,
            ):
                src.backup(dst)
        except sqlite3.Error as exc:
            return {
                'status': 'failed',
                'method': 'sqlite_backup_api',
                'path': str(backup_file),
                'verified': False,
                'error': f'sqlite_backup_failed:{exc}',
            }
        method = 'sqlite_backup_api'

    result = {
        'status': 'created',
        'method': method,
        'path': str(backup_file),
        'directory': str(backup_dir),
        'verified': None,
        'error': None,
    }
    if verify:
        check = verify_sqlite_backup(backup_file)
        result.update(check)
        if not check['verified']:
            result['status'] = 'verification_failed'
            return result
        result['status'] = 'verified'
    return result


def prune_old_backups(backup_root: Path, keep_backups: int) -> list[str]:
    """Prune only scheduled ``dspace-refresh-*`` backup folders beyond ``keep_backups``."""
    if keep_backups <= 0 or not backup_root.is_dir():
        return []
    candidates = sorted(
        (
            entry
            for entry in backup_root.iterdir()
            if entry.is_dir()
            and entry.name.startswith(BACKUP_PREFIX)
            and (entry / 'library.sqlite3').is_file()
        ),
        key=lambda p: p.name,
        reverse=True,
    )
    pruned = []
    for stale in candidates[keep_backups:]:
        shutil.rmtree(stale, ignore_errors=True)
        if not stale.exists():
            pruned.append(stale.name)
    return pruned


def run_books_reindex(
    database: Path,
    mode: str,
    *,
    published_mutations: int,
    python_executable: str | None = None,
) -> dict:
    """Refresh the books Qdrant vector namespace via ``python -m app.cli index``."""
    if mode == 'off':
        return {'mode': mode, 'status': 'skipped_disabled', 'indexed': None, 'error': None}
    if published_mutations <= 0:
        return {'mode': mode, 'status': 'skipped_no_published_changes', 'indexed': 0, 'error': None}
    if database.name != 'library.sqlite3':
        return {'mode': mode, 'status': 'skipped_nonstandard_db_name', 'indexed': None, 'error': None}

    exe = python_executable or sys.executable
    env = os.environ.copy()
    env['DATA_DIR'] = str(database.parent.resolve())
    proc = subprocess.run(
        [exe, '-m', 'app.cli', 'index', '--namespace', 'books'],
        cwd=str(ROOT / 'backend'),
        env=env,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        check=False,
    )
    if proc.returncode == 0:
        parsed = None
        for line in reversed(proc.stdout.strip().splitlines()):
            try:
                parsed = json.loads(line)
                break
            except ValueError:
                continue
        return {
            'mode': mode,
            'status': 'completed',
            'indexed': parsed.get('indexed') if isinstance(parsed, dict) else None,
            'model': parsed.get('model') if isinstance(parsed, dict) else None,
            'error': None,
        }

    combined = ((proc.stderr or '') + '\n' + (proc.stdout or '')).strip()
    is_qdrant_lock = any(sig in combined for sig in _QDRANT_LOCK_SIGNATURES)
    if mode == 'auto' and is_qdrant_lock:
        return {
            'mode': mode,
            'status': 'deferred_qdrant_locked',
            'indexed': None,
            'error': 'local_qdrant_locked_by_running_api',
            'detail': combined[-400:],
        }
    return {
        'mode': mode,
        'status': 'failed',
        'indexed': None,
        'error': f'reindex_cli_exit_{proc.returncode}',
        'detail': combined[-500:],
    }


def _load_config_file(path: Path | None) -> tuple[dict, Path | None]:
    if path is None:
        return {}, None
    resolved = path.resolve()
    raw = json.loads(resolved.read_text(encoding='utf-8'))
    if not isinstance(raw, dict):
        raise TypeError('Config file must contain a JSON object.')
    return raw, resolved.parent


def _resolve_optional_path(raw_value, base_dir: Path | None) -> Path | None:
    if raw_value is None or raw_value == '':
        return None
    candidate = Path(raw_value)
    if not candidate.is_absolute() and base_dir is not None:
        candidate = (base_dir / candidate).resolve()
    return candidate


def _format_operator_steps(decision: str, output_dir: Path, database: Path, reconcile_report: Path, publish: bool) -> list[str]:
    if decision == 'held_for_review':
        pub_flag = ' --publish' if publish else ''
        return [
            f'Inspect the dry-run diff in {reconcile_report} (check withdrawn, changed, and rejected entries).',
            (
                'If the withdrawals/rejections are legitimate, approve and apply the exact staged snapshots without re-collecting: '
                f'python scripts/scheduled_dspace_refresh.py --skip-collect --output "{output_dir}" '
                f'--database "{database}"{pub_flag} --approve-withdrawals'
            ),
            'If upstream DSpace had an outage or incomplete sitemap, do nothing; the next scheduled run will re-collect cleanly.',
        ]
    if decision == 'aborted_lock_held':
        return [
            'Another DSpace collector or scheduled refresh process already holds the lock for this output directory.',
            'Wait for the active run to finish before retrying; no database writes occurred.',
        ]
    if decision in ('aborted_collection_failed', 'aborted_collection_incomplete'):
        return [
            f'Inspect {output_dir / "manifest.json"} and the JSONL log for upstream HTTP/network errors.',
            'No database writes occurred. The next scheduled run will retry automatically with --refresh lastmod.',
        ]
    if decision == 'aborted_backup_failed':
        return [
            'Pre-apply SQLite backup or PRAGMA quick_check failed; reconciliation was NOT applied.',
            'Check free disk space, backup directory permissions, and database health before retrying.',
        ]
    return []


def read_schedule_status(runs_dir: Path, *, stale_warning_hours: float = 36.0) -> dict:
    """Read latest run status and recent history ledger strictly read-only."""
    latest_path = runs_dir / 'latest.json'
    history_path = runs_dir / 'history.jsonl'
    if not latest_path.is_file():
        return {
            'status': 'never_run',
            'runs_dir': str(runs_dir),
            'latest': None,
            'history_count': 0,
            'consecutive_non_ok': 0,
            'stale': True,
        }
    latest = json.loads(latest_path.read_text(encoding='utf-8'))
    finished_raw = latest.get('finished_at') or latest.get('started_at')
    age_hours = None
    stale = True
    if isinstance(finished_raw, str):
        try:
            age_hours = round((datetime.now(UTC) - datetime.fromisoformat(finished_raw)).total_seconds() / 3600.0, 2)
            stale = age_hours > stale_warning_hours
        except ValueError:
            pass

    history_rows = []
    if history_path.is_file():
        for line in history_path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                history_rows.append(json.loads(line))
            except ValueError:
                continue

    consecutive_non_ok = 0
    for row in reversed(history_rows):
        if row.get('exit_code', 1) == EXIT_OK:
            break
        consecutive_non_ok += 1

    decision = latest.get('decision')
    health = 'ok' if (latest.get('exit_code') == EXIT_OK and not stale) else (
        'held' if decision == 'held_for_review' else ('stale' if stale else 'degraded')
    )
    return {
        'status': health,
        'runs_dir': str(runs_dir),
        'latest_run_id': latest.get('run_id'),
        'latest_decision': decision,
        'latest_exit_code': latest.get('exit_code'),
        'finished_at': finished_raw,
        'age_hours': age_hours,
        'stale': stale,
        'history_count': len(history_rows),
        'consecutive_non_ok': consecutive_non_ok,
        'summary': latest.get('apply_summary') or latest.get('dry_run_summary'),
    }


def run_scheduled_refresh(config: dict, *, python_executable: str | None = None) -> dict:
    """Execute one scheduled DSpace incremental refresh cycle and return the full run report."""
    run_id = uuid.uuid4().hex[:12]
    started_at = datetime.now(UTC)
    t_total_start = time.perf_counter()

    output_dir = Path(config['output']).resolve()
    database = Path(config['database']).resolve()
    records_dir = output_dir / 'records'
    baseline_records = Path(config['baseline_records']).resolve() if config.get('baseline_records') else None
    backup_root = Path(config['backup_root']).resolve()
    runs_dir = Path(config['runs_dir']).resolve()
    log_file = Path(config['log_file']).resolve()
    reconcile_report = Path(config['reconcile_report']).resolve()
    explicit_report = Path(config['report']).resolve() if config.get('report') else None

    for label, target in (
        ('reconcile_report', reconcile_report),
        ('runs_dir', runs_dir),
        ('log_file', log_file),
        ('backup_root', backup_root),
    ):
        _validate_output_path(target, records_dir, database, label)
    if explicit_report is not None:
        _validate_output_path(explicit_report, records_dir, database, 'report')
    ensure_local_sqlite_safe(database)

    logger, handler = _open_run_logger(log_file, run_id)
    timings = {
        'collect': 0.0,
        'dry_run': 0.0,
        'backup': 0.0,
        'apply': 0.0,
        'reindex': 0.0,
        'total': 0.0,
    }
    report = {
        'run_id': run_id,
        'started_at': started_at.isoformat(),
        'finished_at': None,
        'decision': None,
        'exit_code': EXIT_OK,
        'paths': {
            'output': str(output_dir),
            'database': str(database),
            'reconcile_report': str(reconcile_report),
            'runs_dir': str(runs_dir),
            'log_file': str(log_file),
            'backup_root': str(backup_root),
        },
        'options': {
            'refresh': config['refresh'],
            'publish': bool(config['publish']),
            'skip_collect': bool(config['skip_collect']),
            'dry_run_only': bool(config['dry_run_only']),
            'approve_withdrawals': bool(config['approve_withdrawals']),
            'reindex': config['reindex'],
            'keep_backups': int(config['keep_backups']),
        },
        'timings_seconds': timings,
        'collection': None,
        'dry_run_summary': None,
        'pending_mutations': None,
        'safety_guards': None,
        'backup': None,
        'apply_summary': None,
        'reindex': None,
        'operator_next_steps': [],
        'error': None,
    }

    def finalize(decision: str, exit_code: int, error: str | None = None, *, update_latest: bool = True) -> dict:
        timings['total'] = round(time.perf_counter() - t_total_start, 3)
        report['finished_at'] = datetime.now(UTC).isoformat()
        report['decision'] = decision
        report['exit_code'] = exit_code
        report['error'] = error
        report['operator_next_steps'] = _format_operator_steps(
            decision, output_dir, database, reconcile_report, bool(config['publish']),
        )
        stamp = started_at.strftime('%Y%m%dT%H%M%SZ')
        run_report_path = runs_dir / f'{stamp}-{run_id}.json'
        report['paths']['run_report'] = str(run_report_path)
        _atomic_write_json(run_report_path, report)
        if update_latest:
            _atomic_write_json(runs_dir / 'latest.json', report)
        if explicit_report is not None:
            _atomic_write_json(explicit_report, report)
        summary_ref = report['apply_summary'] or report['dry_run_summary'] or {}
        _append_jsonl(
            runs_dir / 'history.jsonl',
            {
                'run_id': run_id,
                'started_at': report['started_at'],
                'finished_at': report['finished_at'],
                'decision': decision,
                'exit_code': exit_code,
                'total_seconds': timings['total'],
                'fetched': (report['collection'] or {}).get('fetched'),
                'reused': (report['collection'] or {}).get('reused'),
                'reuse_rate': (report['collection'] or {}).get('reuse_rate'),
                'withdrawn': summary_ref.get('withdrawn'),
                'changed': summary_ref.get('changed'),
                'new': summary_ref.get('new'),
                'applied_imported': summary_ref.get('applied_imported'),
                'applied_updated': summary_ref.get('applied_updated'),
                'applied_withdrawn': summary_ref.get('applied_withdrawn'),
                'error': error,
            },
        )
        log_level = logging.INFO if exit_code == EXIT_OK else (
            logging.WARNING if exit_code in (EXIT_HELD_FOR_REVIEW, EXIT_LOCK_HELD) else logging.ERROR
        )
        _log_event(
            logger,
            log_level,
            run_id,
            'scheduled_refresh_finished',
            decision=decision,
            exit_code=exit_code,
            total_seconds=timings['total'],
            error=error,
        )
        return report

    try:
        _log_event(
            logger,
            logging.INFO,
            run_id,
            'scheduled_refresh_started',
            output=str(output_dir),
            database=str(database),
            refresh=config['refresh'],
            publish=bool(config['publish']),
            skip_collect=bool(config['skip_collect']),
            dry_run_only=bool(config['dry_run_only']),
        )

        try:
            lock_ctx = refresh_lock(output_dir)
            lock_ctx.__enter__()
        except LockHeldError as exc:
            _log_event(logger, logging.WARNING, run_id, 'lock_held', detail=str(exc))
            return finalize('aborted_lock_held', EXIT_LOCK_HELD, str(exc), update_latest=False)

        try:
            # 1. Collection stage (or lock check when --skip-collect)
            if not config['skip_collect']:
                t0 = time.perf_counter()
                catalog_by_url, _, _ = read_catalog_dspace_state(database)
                verify_missing = {
                    url
                    for url, row in catalog_by_url.items()
                    if row['published'] or (records_dir / f"{url.rsplit('/', 1)[-1]}.json").is_file()
                }
                try:
                    collect_result = collect_dspace.collect(
                        output_dir,
                        limit=None,
                        refresh=config['refresh'],
                        verify_missing_urls=verify_missing,
                    )
                except RuntimeError as exc:
                    timings['collect'] = round(time.perf_counter() - t0, 3)
                    if 'already running' in str(exc).lower():
                        _log_event(logger, logging.WARNING, run_id, 'collector_lock_held', detail=str(exc))
                        return finalize('aborted_lock_held', EXIT_LOCK_HELD, str(exc), update_latest=False)
                    _log_event(logger, logging.ERROR, run_id, 'collection_runtime_error', detail=str(exc))
                    return finalize('aborted_collection_failed', EXIT_COLLECTION_FAILED, str(exc))
                except (ValueError, ET.ParseError, network.IntegrationError, OSError) as exc:
                    timings['collect'] = round(time.perf_counter() - t0, 3)
                    detail = exc.detail if isinstance(exc, network.IntegrationError) else str(exc)
                    _log_event(logger, logging.ERROR, run_id, 'collection_failed', detail=detail)
                    return finalize('aborted_collection_failed', EXIT_COLLECTION_FAILED, detail)

                timings['collect'] = round(time.perf_counter() - t0, 3)
                collected_total = int(collect_result.get('collected', 0))
                reused_count = int(collect_result.get('reused', 0))
                fetched_count = int(collect_result.get('fetched', 0))
                reuse_rate = round(reused_count / collected_total, 4) if collected_total > 0 else 0.0
                report['collection'] = {
                    'refresh_mode': collect_result.get('refresh_mode'),
                    'inventory_total': collect_result.get('inventory_total'),
                    'processed': collect_result.get('processed'),
                    'collected': collected_total,
                    'fetched': fetched_count,
                    'reused': reused_count,
                    'reuse_rate': reuse_rate,
                    'restricted': collect_result.get('restricted'),
                    'missing_verified': collect_result.get('missing_verified'),
                    'failed': collect_result.get('failed'),
                    'remaining': collect_result.get('remaining'),
                    'complete': collect_result.get('complete'),
                    'stopped': collect_result.get('stopped'),
                }
                _log_event(
                    logger,
                    logging.INFO,
                    run_id,
                    'collection_finished',
                    elapsed_seconds=timings['collect'],
                    inventory_total=collect_result.get('inventory_total'),
                    fetched=fetched_count,
                    reused=reused_count,
                    reuse_rate=reuse_rate,
                    failed=collect_result.get('failed'),
                    complete=collect_result.get('complete'),
                    stopped=collect_result.get('stopped'),
                )
                if (
                    collect_result.get('failed', 0) > 0
                    or collect_result.get('stopped')
                    or not collect_result.get('complete')
                ):
                    detail = (
                        f"Collection incomplete (failed={collect_result.get('failed')}, "
                        f"stopped={collect_result.get('stopped')}, complete={collect_result.get('complete')})."
                    )
                    return finalize('aborted_collection_incomplete', EXIT_COLLECTION_FAILED, detail)
            else:
                try:
                    _assert_collector_unlocked(output_dir)
                except LockHeldError as exc:
                    _log_event(logger, logging.WARNING, run_id, 'collector_lock_held', detail=str(exc))
                    return finalize('aborted_lock_held', EXIT_LOCK_HELD, str(exc), update_latest=False)

            # 2. Dry-run reconciliation plan (strictly read-only against SQLite)
            t0 = time.perf_counter()
            try:
                plan = plan_reconciliation(
                    output_dir,
                    database,
                    publish_new=bool(config['publish']),
                    baseline_records=baseline_records,
                    allow_incomplete=False,
                )
            except ValueError as exc:
                timings['dry_run'] = round(time.perf_counter() - t0, 3)
                _log_event(logger, logging.ERROR, run_id, 'dry_run_aborted', detail=str(exc))
                return finalize('aborted_collection_incomplete', EXIT_COLLECTION_FAILED, str(exc))
            timings['dry_run'] = round(time.perf_counter() - t0, 3)

            dry_public = public_reconciliation_report(plan)
            _atomic_write_json(reconcile_report, dry_public)
            report['dry_run_summary'] = dict(plan['summary'])
            pending = count_pending_mutations(plan)
            report['pending_mutations'] = pending
            _log_event(
                logger,
                logging.INFO,
                run_id,
                'dry_run_finished',
                elapsed_seconds=timings['dry_run'],
                withdrawn=plan['summary']['withdrawn'],
                changed=plan['summary']['changed'],
                new=plan['summary']['new'],
                unchanged=plan['summary']['unchanged'],
                staged_rejected=plan['summary']['staged_rejected'],
                total_mutations=pending['total_mutations'],
            )

            # 3. Safety guards
            guards = evaluate_safety_guards(
                plan,
                config,
                approve_withdrawals=bool(config['approve_withdrawals']),
            )
            report['safety_guards'] = guards
            if not guards['passed']:
                codes = [item['code'] for item in guards['reasons']]
                _log_event(logger, logging.WARNING, run_id, 'safety_guards_held', reasons=codes)
                return finalize(
                    'held_for_review',
                    EXIT_HELD_FOR_REVIEW,
                    'Held for operator review: ' + ', '.join(codes),
                )

            if config['dry_run_only']:
                _log_event(logger, logging.INFO, run_id, 'dry_run_only_complete')
                return finalize('dry_run_clean', EXIT_OK)

            # 4. No-op fast-path when zero DB mutations are pending
            if pending['total_mutations'] == 0 and not config['backup_always']:
                report['backup'] = {'status': 'skipped_noop', 'method': None, 'path': None, 'verified': None, 'error': None}
                report['reindex'] = {'mode': config['reindex'], 'status': 'skipped_noop', 'indexed': 0, 'error': None}
                _log_event(logger, logging.INFO, run_id, 'noop_up_to_date')
                return finalize('noop_up_to_date', EXIT_OK)

            # 5. Pre-apply SQLite backup via existing backup CLI + integrity verification
            t0 = time.perf_counter()
            backup_result = create_sqlite_backup(
                database,
                backup_root,
                run_id,
                verify=bool(config['verify_backup']),
                python_executable=python_executable,
            )
            timings['backup'] = round(time.perf_counter() - t0, 3)
            report['backup'] = backup_result
            if backup_result['status'] not in ('created', 'verified', 'skipped_no_existing_db'):
                _log_event(logger, logging.ERROR, run_id, 'backup_failed', detail=backup_result.get('error'))
                return finalize('aborted_backup_failed', EXIT_BACKUP_FAILED, backup_result.get('error'))
            _log_event(
                logger,
                logging.INFO,
                run_id,
                'backup_finished',
                elapsed_seconds=timings['backup'],
                status=backup_result['status'],
                path=backup_result.get('path'),
                size_bytes=backup_result.get('size_bytes'),
            )

            if pending['total_mutations'] == 0:
                report['backup']['pruned'] = prune_old_backups(backup_root, int(config['keep_backups']))
                report['reindex'] = {'mode': config['reindex'], 'status': 'skipped_noop', 'indexed': 0, 'error': None}
                return finalize('noop_up_to_date', EXIT_OK)

            # 6. Apply atomically in one BEGIN IMMEDIATE transaction
            t0 = time.perf_counter()
            try:
                store = Store(database)
                applied_report = apply_reconciliation(store.connect, plan)
            except Exception as exc:  # noqa: BLE001 - capture apply failure in structured run report
                timings['apply'] = round(time.perf_counter() - t0, 3)
                _log_event(logger, logging.ERROR, run_id, 'apply_failed', detail=str(exc))
                return finalize('failed_apply', EXIT_APPLY_OR_REINDEX_FAILED, f'{type(exc).__name__}: {exc}')
            timings['apply'] = round(time.perf_counter() - t0, 3)

            _atomic_write_json(reconcile_report, applied_report)
            report['apply_summary'] = dict(applied_report['summary'])
            _log_event(
                logger,
                logging.INFO,
                run_id,
                'apply_finished',
                elapsed_seconds=timings['apply'],
                applied_withdrawn=applied_report['summary']['applied_withdrawn'],
                applied_updated=applied_report['summary']['applied_updated'],
                applied_sync_hash_only=applied_report['summary']['applied_sync_hash_only'],
                applied_preserved_operator_edits=applied_report['summary']['applied_preserved_operator_edits'],
                applied_imported=applied_report['summary']['applied_imported'],
                applied_sync_backfilled=applied_report['summary']['applied_sync_backfilled'],
            )

            # Prune old scheduled backups only after apply succeeded.
            pruned = prune_old_backups(backup_root, int(config['keep_backups']))
            report['backup']['pruned'] = pruned

            # 7. Optional books vector reindex when published books changed
            published_updated = sum(
                1 for row in applied_report.get('changed', ()) if row.get('decision') == 'updated_published'
            )
            published_changed = (
                int(applied_report['summary']['applied_withdrawn'])
                + published_updated
                + (int(applied_report['summary']['applied_imported']) if applied_report['publish_new'] else 0)
            )
            t0 = time.perf_counter()
            reindex_result = run_books_reindex(
                database,
                config['reindex'],
                published_mutations=published_changed,
                python_executable=python_executable,
            )
            timings['reindex'] = round(time.perf_counter() - t0, 3)
            report['reindex'] = reindex_result
            _log_event(
                logger,
                logging.INFO if reindex_result['status'] != 'failed' else logging.ERROR,
                run_id,
                'reindex_finished',
                elapsed_seconds=timings['reindex'],
                status=reindex_result['status'],
                indexed=reindex_result.get('indexed'),
                error=reindex_result.get('error'),
            )
            if reindex_result['status'] == 'failed':
                return finalize('failed_reindex', EXIT_APPLY_OR_REINDEX_FAILED, reindex_result.get('error'))

            return finalize('applied', EXIT_OK)
        finally:
            lock_ctx.__exit__(None, None, None)
    finally:
        logger.removeHandler(handler)
        handler.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='Optional JSON config file (CLI flags override config values)')
    parser.add_argument('--output', type=Path, help='DSpace collection directory (default: DATA_DIR/uth-dspace)')
    parser.add_argument('--database', type=Path, help='SQLite catalog database path (default: DATA_DIR/library.sqlite3)')
    parser.add_argument('--baseline-records', type=Path, help='Optional baseline DSpace records directory')
    parser.add_argument('--refresh', choices=('lastmod', 'all', 'resume'), help='Collection refresh mode (default: lastmod)')
    parser.add_argument('--skip-collect', action='store_true', default=None, help='Skip network collection and reconcile existing snapshots')
    parser.add_argument('--publish', action=argparse.BooleanOptionalAction, default=None, help='Publish newly imported records (existing draft/published preserved)')
    parser.add_argument('--dry-run-only', action='store_true', default=None, help='Run collection, dry-run, and guard checks without backup or apply')
    parser.add_argument('--approve-withdrawals', action='store_true', default=None, help='Operator override for withdrawal/rejection hold guards (never use in unattended schedules)')
    parser.add_argument('--max-withdrawals', type=int, help='Max auto-applied withdrawals before holding for operator review (default: 10)')
    parser.add_argument('--max-withdrawal-ratio', type=float, help='Max withdrawal share of published DSpace books when catalog >= min-catalog-for-ratio (default: 0.02)')
    parser.add_argument('--min-inventory-ratio', type=float, help='Minimum sitemap inventory ratio relative to published DSpace books (default: 0.85)')
    parser.add_argument('--min-catalog-for-ratio', type=int, help='Minimum published DSpace books before ratio guards engage (default: 100)')
    parser.add_argument('--max-rejected', type=int, help='Max rejected snapshots before holding for review (default: 25)')
    parser.add_argument('--max-rejected-in-catalog', type=int, help='Max rejected snapshots already in catalog before holding (default: 10)')
    parser.add_argument('--backup-root', type=Path, help='Directory for timestamped pre-apply SQLite backups (default: <db_dir>/backups/dspace-refresh)')
    parser.add_argument('--backup-always', action='store_true', default=None, help='Create SQLite backup even on no-op runs')
    parser.add_argument('--verify-backup', action=argparse.BooleanOptionalAction, default=None, help='Verify SQLite backup with PRAGMA quick_check before apply (default: true)')
    parser.add_argument('--keep-backups', type=int, help='Number of scheduled backups to retain after successful apply (0 disables pruning; default: 14)')
    parser.add_argument('--reindex', choices=('off', 'auto', 'cli'), help='Books vector reindex mode after published changes (default: auto)')
    parser.add_argument('--runs-dir', type=Path, help='Directory for per-run reports, latest.json, and history.jsonl (default: <output>/runs)')
    parser.add_argument('--log-file', type=Path, help='Structured JSONL log path (default: <runs-dir>/scheduled-refresh.log.jsonl)')
    parser.add_argument('--reconcile-report', type=Path, help='Path for reconcile dry-run/apply JSON report (default: <output>/dspace-reconcile-report.json)')
    parser.add_argument('--report', type=Path, help='Optional additional path to copy this run report JSON')
    parser.add_argument('--status', action='store_true', help='Inspect latest scheduled run status and exit without running a refresh')
    return parser


def resolve_config(args: argparse.Namespace, parser: argparse.ArgumentParser) -> dict:
    try:
        file_cfg, cfg_base = _load_config_file(args.config)
    except (OSError, ValueError, TypeError) as exc:
        parser.error(f'Invalid --config file: {exc}')

    cfg = {**DEFAULT_CONFIG, **file_cfg}

    def pick(cli_val, key):
        return cli_val if cli_val is not None else cfg.get(key)

    settings = Settings.load()
    output = args.output or _resolve_optional_path(cfg.get('output'), cfg_base) or (settings.data_dir / 'uth-dspace')
    database = args.database or _resolve_optional_path(cfg.get('database'), cfg_base) or (settings.data_dir / 'library.sqlite3')
    baseline = args.baseline_records or _resolve_optional_path(cfg.get('baseline_records'), cfg_base)
    if baseline is not None and not baseline.is_dir():
        parser.error('--baseline-records directory does not exist.')

    backup_root = (
        args.backup_root
        or _resolve_optional_path(cfg.get('backup_root'), cfg_base)
        or (database.resolve().parent / 'backups' / 'dspace-refresh')
    )
    runs_dir = (
        args.runs_dir
        or _resolve_optional_path(cfg.get('runs_dir'), cfg_base)
        or (output.resolve() / 'runs')
    )
    log_file = (
        args.log_file
        or _resolve_optional_path(cfg.get('log_file'), cfg_base)
        or (runs_dir.resolve() / 'scheduled-refresh.log.jsonl')
    )
    reconcile_report = (
        args.reconcile_report
        or _resolve_optional_path(cfg.get('reconcile_report'), cfg_base)
        or (output.resolve() / 'dspace-reconcile-report.json')
    )
    report_path = args.report or _resolve_optional_path(cfg.get('report'), cfg_base)

    resolved = {
        'output': output,
        'database': database,
        'baseline_records': baseline,
        'backup_root': backup_root,
        'runs_dir': runs_dir,
        'log_file': log_file,
        'reconcile_report': reconcile_report,
        'report': report_path,
        'refresh': pick(args.refresh, 'refresh'),
        'publish': bool(pick(args.publish, 'publish')),
        'skip_collect': bool(pick(args.skip_collect, 'skip_collect')),
        'dry_run_only': bool(pick(args.dry_run_only, 'dry_run_only')),
        'approve_withdrawals': bool(pick(args.approve_withdrawals, 'approve_withdrawals')),
        'max_withdrawals': int(pick(args.max_withdrawals, 'max_withdrawals')),
        'max_withdrawal_ratio': float(pick(args.max_withdrawal_ratio, 'max_withdrawal_ratio')),
        'min_inventory_ratio': float(pick(args.min_inventory_ratio, 'min_inventory_ratio')),
        'min_catalog_for_ratio': int(pick(args.min_catalog_for_ratio, 'min_catalog_for_ratio')),
        'max_rejected': int(pick(args.max_rejected, 'max_rejected')),
        'max_rejected_in_catalog': int(pick(args.max_rejected_in_catalog, 'max_rejected_in_catalog')),
        'backup_always': bool(pick(args.backup_always, 'backup_always')),
        'verify_backup': bool(pick(args.verify_backup, 'verify_backup')),
        'keep_backups': int(pick(args.keep_backups, 'keep_backups')),
        'reindex': pick(args.reindex, 'reindex'),
        'stale_warning_hours': float(cfg.get('stale_warning_hours', 36)),
    }

    if resolved['refresh'] not in ('lastmod', 'all', 'resume'):
        parser.error('refresh must be one of: lastmod, all, resume')
    if resolved['reindex'] not in ('off', 'auto', 'cli'):
        parser.error('reindex must be one of: off, auto, cli')
    if resolved['max_withdrawals'] < 0 or resolved['max_rejected'] < 0 or resolved['max_rejected_in_catalog'] < 0:
        parser.error('threshold counts must be non-negative')
    if not (0.0 <= resolved['max_withdrawal_ratio'] <= 1.0):
        parser.error('max_withdrawal_ratio must be between 0.0 and 1.0')
    if not (0.0 <= resolved['min_inventory_ratio'] <= 1.0):
        parser.error('min_inventory_ratio must be between 0.0 and 1.0')
    if resolved['keep_backups'] < 0:
        parser.error('keep_backups must be non-negative')

    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = resolve_config(args, parser)

    if args.status:
        status = read_schedule_status(Path(config['runs_dir']), stale_warning_hours=config['stale_warning_hours'])
        print(json.dumps(status, ensure_ascii=False))
        return EXIT_OK if status['status'] == 'ok' else 1

    try:
        result = run_scheduled_refresh(config)
    except ValueError as exc:
        parser.error(str(exc))

    summary_out = {
        'run_id': result['run_id'],
        'decision': result['decision'],
        'exit_code': result['exit_code'],
        'timings_seconds': result['timings_seconds'],
        'collection': (
            {
                'inventory_total': result['collection'].get('inventory_total'),
                'fetched': result['collection'].get('fetched'),
                'reused': result['collection'].get('reused'),
                'reuse_rate': result['collection'].get('reuse_rate'),
                'failed': result['collection'].get('failed'),
            }
            if result['collection']
            else None
        ),
        'summary': result['apply_summary'] or result['dry_run_summary'],
        'backup_status': (result['backup'] or {}).get('status'),
        'reindex_status': (result['reindex'] or {}).get('status'),
        'run_report': result['paths'].get('run_report'),
        'error': result['error'],
    }
    print(json.dumps(summary_out, ensure_ascii=False))
    return int(result['exit_code'])


if __name__ == '__main__':
    raise SystemExit(main())
