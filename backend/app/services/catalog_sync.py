"""Controlled OPAC & DSpace synchronization and reconciliation orchestration for Admin UI."""

from __future__ import annotations

import importlib.util
import json
import logging
import re
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..config import ROOT
from . import opac_availability
from .dspace_catalog import (
    DSPACE_URL_PREFIX,
    apply_reconciliation,
    plan_reconciliation,
    public_reconciliation_report,
    read_catalog_dspace_state,
)
from .opac_catalog import import_books as import_opac_books
from .opac_catalog import stage_pack as stage_opac_pack

logger = logging.getLogger('app.services.catalog_sync')

_PACK_NAME_RE = re.compile(r'^[A-Za-z0-9._-]{1,80}$')
_WITHDRAWAL_GUARD_THRESHOLD = 10
_PREVIEW_LIMIT = 25


class SyncOperationError(RuntimeError):
    """Structured sync error with HTTP status code and Vietnamese operator message."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _read_json_safe(path: Path, *, max_bytes: int = 2_097_152) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > max_bytes:
            return None
        parsed = json.loads(path.read_text(encoding='utf-8'))
        return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def _safe_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return 0


def discover_opac_packs(data_dir: Path) -> list[dict[str, Any]]:
    """Discover verified OPAC staging packs confined strictly inside DATA_DIR."""
    root = Path(data_dir).resolve()
    if not root.is_dir():
        return []
    packs: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        if not _PACK_NAME_RE.fullmatch(child.name):
            continue
        resolved = child.resolve()
        if resolved.parent != root:
            continue
        jsonl_path = resolved / 'catalog-listings.jsonl'
        manifest_path = resolved / 'catalog-listings-manifest.json'
        if not (jsonl_path.is_file() and manifest_path.is_file()):
            continue
        manifest = _read_json_safe(manifest_path, max_bytes=16384)
        if not manifest:
            continue
        try:
            mtime = datetime.fromtimestamp(manifest_path.stat().st_mtime, UTC).isoformat()
        except OSError:
            mtime = None
        packs.append({
            'name': child.name,
            'records': _safe_int(manifest.get('records')),
            'bytes': _safe_int(manifest.get('bytes')),
            'sha256_prefix': str(manifest.get('sha256') or '')[:12],
            'modified_at': mtime,
        })
    return packs


def _resolve_opac_pack(data_dir: Path, pack_name: str) -> tuple[Path, Path]:
    if not _PACK_NAME_RE.fullmatch(pack_name or ''):
        raise SyncOperationError(422, 'Tên gói OPAC không hợp lệ.')
    root = Path(data_dir).resolve()
    pack_dir = (root / pack_name).resolve()
    if pack_dir.parent != root or not pack_dir.is_dir() or (root / pack_name).is_symlink():
        raise SyncOperationError(404, f'Không tìm thấy thư mục gói OPAC "{pack_name}" trong thư mục dữ liệu.')
    jsonl_path = pack_dir / 'catalog-listings.jsonl'
    manifest_path = pack_dir / 'catalog-listings-manifest.json'
    if not (jsonl_path.is_file() and manifest_path.is_file()):
        raise SyncOperationError(404, f'Gói OPAC "{pack_name}" thiếu tệp catalog-listings.jsonl hoặc manifest.')
    return jsonl_path, manifest_path


def _inspect_dspace_staging(data_dir: Path) -> dict[str, Any]:
    dspace_dir = (Path(data_dir).resolve() / 'uth-dspace').resolve()
    records_dir = dspace_dir / 'records'
    exists = dspace_dir.is_dir()
    records_count = 0
    if records_dir.is_dir():
        try:
            records_count = sum(1 for entry in records_dir.iterdir() if entry.is_file() and entry.suffix == '.json')
        except OSError:
            records_count = 0
    manifest = _read_json_safe(dspace_dir / 'manifest.json', max_bytes=256_000) if exists else None
    inventory = _read_json_safe(dspace_dir / 'inventory.json', max_bytes=4_194_304) if exists else None
    last_report = _read_json_safe(dspace_dir / 'dspace-reconcile-report.json', max_bytes=4_194_304) if exists else None
    scheduled_latest = _read_json_safe(dspace_dir / 'scheduled-refresh' / 'latest.json', max_bytes=256_000) if exists else None

    return {
        'exists': exists,
        'records_count': records_count,
        'inventory_checked_at': inventory.get('checked_at') if inventory else None,
        'manifest': {
            'complete': bool(manifest.get('complete')) if manifest else False,
            'recorded_at': manifest.get('recorded_at') if manifest else None,
            'fetched': manifest.get('fetched') if manifest else None,
            'reused': manifest.get('reused') if manifest else None,
            'failed': manifest.get('failed') if manifest else None,
            'restricted': manifest.get('restricted') if manifest else None,
        } if manifest else None,
        'last_report': {
            'recorded_at': last_report.get('recorded_at'),
            'applied': bool(last_report.get('applied')),
            'collection_complete': bool(last_report.get('collection_complete')),
            'summary': last_report.get('summary') or {},
        } if last_report else None,
        'scheduled_latest': {
            'status': scheduled_latest.get('status'),
            'finished_at': scheduled_latest.get('finished_at') or scheduled_latest.get('started_at'),
            'summary': scheduled_latest.get('summary') or {},
        } if scheduled_latest else None,
    }


def _trim_reconcile_report(report: dict[str, Any]) -> dict[str, Any]:
    out = dict(report)
    if isinstance(out.get('collection'), dict):
        collection = dict(out['collection'])
        if 'directory' in collection:
            collection['directory'] = Path(str(collection['directory'])).name
        out['collection'] = collection
    for key in ('withdrawn', 'already_draft_unavailable', 'changed', 'new', 'rejected'):
        items = report.get(key)
        if isinstance(items, list):
            out[key] = items[:_PREVIEW_LIMIT]
            out[f'{key}_truncated'] = max(0, len(items) - _PREVIEW_LIMIT)
    return out


def _is_ha_store(store) -> bool:
    return bool(store is not None and (hasattr(store, 'cluster') or getattr(store, 'node', None)))


def reconcile_dspace_catalog(
    db_factory,
    settings,
    *,
    apply: bool = False,
    publish_new: bool = False,
    confirm_withdrawals: bool = False,
    actor_id: int | None = None,
) -> dict[str, Any]:
    """Run read-only dry-run or guarded atomic DSpace reconciliation from DATA_DIR/uth-dspace."""
    dspace_dir = (Path(settings.data_dir).resolve() / 'uth-dspace').resolve()
    if _is_ha_store(getattr(db_factory, '__self__', None)):
        raise SyncOperationError(409, 'Đối soát DSpace cần chạy trên bản sao bảo trì.')
    db_path = (Path(settings.data_dir).resolve() / 'library.sqlite3').resolve()
    if getattr(getattr(db_factory, '__self__', None), 'postgres', False):
        db_path = db_factory
    if not (dspace_dir / 'records').is_dir():
        raise SyncOperationError(
            404,
            'Chưa có thư mục bản chụp DSpace (uth-dspace/records). Hãy chạy thu thập DSpace trước khi đối soát.',
        )

    try:
        plan = plan_reconciliation(
            dspace_dir,
            db_path,
            publish_new=publish_new,
            allow_incomplete=not apply,
        )
    except ValueError as exc:
        raise SyncOperationError(409, f'Không thể lập kế hoạch đối soát DSpace: {exc}') from None

    if not apply:
        return _trim_reconcile_report(public_reconciliation_report(plan))

    if not plan.get('collection_complete'):
        raise SyncOperationError(
            409,
            'Bộ bản chụp DSpace chưa hoàn chỉnh; chỉ được chạy thử (dry-run), không cho phép áp dụng.',
        )
    withdrawn_count = int(plan['summary'].get('withdrawn', 0))
    if withdrawn_count > _WITHDRAWAL_GUARD_THRESHOLD and not confirm_withdrawals:
        raise SyncOperationError(
            409,
            f'Phát hiện {withdrawn_count} biểu ghi DSpace sẽ bị thu hồi về bản nháp (vượt ngưỡng an toàn {_WITHDRAWAL_GUARD_THRESHOLD}). '
            'Hãy kiểm tra kết quả chạy thử và đánh dấu xác nhận thu hồi trước khi áp dụng.',
        )

    try:
        report = apply_reconciliation(db_factory, plan)
    except ValueError as exc:
        raise SyncOperationError(409, f'Không thể áp dụng đối soát DSpace: {exc}') from None

    summary = report.get('summary') or {}
    if actor_id is not None:
        with db_factory() as db:
            db.execute(
                'INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)',
                (
                    actor_id,
                    'sync.dspace.apply',
                    f"new={summary.get('applied_imported', 0)},updated={summary.get('applied_updated', 0)},withdrawn={summary.get('applied_withdrawn', 0)}",
                ),
            )
    try:
        _atomic_write_json(dspace_dir / 'dspace-reconcile-report.json', report)
    except OSError:
        logger.warning('dspace_report_write_failed')

    return _trim_reconcile_report(report)


def import_opac_pack(
    db_factory,
    settings,
    *,
    pack_name: str,
    apply: bool = False,
    publish: bool = False,
    actor_id: int | None = None,
) -> dict[str, Any]:
    """Validate an OPAC staging pack (dry-run) and optionally import new records into SQLite."""
    if apply and _is_ha_store(getattr(db_factory, '__self__', None)):
        raise SyncOperationError(409, 'Nhập gói OPAC cần chạy trên bản sao bảo trì.')
    jsonl_path, manifest_path = _resolve_opac_pack(settings.data_dir, pack_name)
    try:
        books, stage_report = stage_opac_pack(jsonl_path, manifest_path, published=publish)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SyncOperationError(422, f'Gói OPAC "{pack_name}" không hợp lệ ({exc}).') from None

    with db_factory() as db:
        existing_urls = {
            row['source_url']
            for row in db.execute("SELECT source_url FROM books WHERE source_url LIKE 'https://opacthuvien.ut.edu.vn/%'")
        }
    new_books = [book for book in books if book.source_url not in existing_urls]
    existing_count = len(books) - len(new_books)

    if not apply:
        return {
            'applied': False,
            'pack': pack_name,
            'publish': bool(publish),
            'discovered': stage_report['discovered'],
            'accepted': stage_report['accepted'],
            'rejected_count': len(stage_report['rejected']),
            'existing_count': existing_count,
            'new_count': len(new_books),
            'pack_sha256': stage_report['pack_sha256'],
            'sample_new': [
                {'title': b.title, 'author': b.author, 'year': b.year, 'kind': b.kind, 'source_url': b.source_url}
                for b in new_books[:_PREVIEW_LIMIT]
            ],
        }

    result = import_opac_books(db_factory, books)
    if actor_id is not None:
        with db_factory() as db:
            db.execute(
                'INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)',
                (actor_id, 'sync.opac.apply', f"{pack_name}:imported={result['imported']},skipped={result['skipped_existing']}"),
            )
    return {
        'applied': True,
        'pack': pack_name,
        'publish': bool(publish),
        'discovered': stage_report['discovered'],
        'accepted': stage_report['accepted'],
        'rejected_count': len(stage_report['rejected']),
        'imported': result['imported'],
        'skipped_existing': result['skipped_existing'],
        'pack_sha256': stage_report['pack_sha256'],
    }


def _load_collect_dspace_module():
    script_path = ROOT.parent / 'scripts' / 'collect_dspace.py'
    if not script_path.is_file():
        raise SyncOperationError(503, 'Không tìm thấy bộ thu thập DSpace (scripts/collect_dspace.py) trên máy chủ.')
    scripts_dir = str(script_path.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec = importlib.util.spec_from_file_location('collect_dspace', script_path)
    if spec is None or spec.loader is None:
        raise SyncOperationError(503, 'Không thể nạp mô-đun thu thập DSpace.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SyncManager:
    """Serialize background catalog sync tasks and expose safe progress state to Admin UI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            'running': False,
            'kind': None,
            'status': 'idle',
            'started_at': None,
            'finished_at': None,
            'summary': None,
            'error': None,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def start_dspace_collect(
        self,
        app_state,
        *,
        actor_id: int,
        refresh: str = 'lastmod',
        limit: int | None = None,
    ) -> dict[str, Any]:
        if _is_ha_store(getattr(app_state, 'store', None)):
            raise SyncOperationError(409, 'Thu thập DSpace cần chạy trên bản sao bảo trì.')
        with self._lock:
            if self._state['running']:
                raise SyncOperationError(409, 'Đang có tác vụ đồng bộ DSpace/OPAC chạy nền. Vui lòng đợi hoàn tất.')
            previous = dict(self._state)
            now = datetime.now(UTC).isoformat()
            self._state = {
                'running': True,
                'kind': 'dspace_collect',
                'status': 'running',
                'started_at': now,
                'finished_at': None,
                'summary': {'refresh': refresh, 'limit': limit},
                'error': None,
            }

        def worker():
            dspace_dir = (Path(app_state.settings.data_dir).resolve() / 'uth-dspace').resolve()
            db_path = (Path(app_state.settings.data_dir).resolve() / 'library.sqlite3').resolve()
            try:
                collector = _load_collect_dspace_module()
                if getattr(getattr(app_state, 'store', None), 'postgres', False):
                    db_path = app_state.db
                catalog_by_url, _, _ = read_catalog_dspace_state(db_path)
                result = collector.collect(
                    dspace_dir,
                    limit=limit,
                    refresh=refresh,
                    verify_missing_urls=set(catalog_by_url) if limit is None else (),
                )
                done_status = 'done' if not result.get('stopped') and int(result.get('failed') or 0) == 0 else 'partial'
                with self._lock:
                    self._state.update({
                        'running': False,
                        'status': done_status,
                        'finished_at': datetime.now(UTC).isoformat(),
                        'summary': {
                            'refresh': refresh,
                            'limit': limit,
                            'fetched': result.get('fetched', 0),
                            'reused': result.get('reused', 0),
                            'failed': result.get('failed', 0),
                            'restricted': result.get('restricted', 0),
                            'complete': bool(result.get('complete')),
                        },
                        'error': None,
                    })
            except Exception as exc:  # noqa: BLE001
                logger.warning('dspace_collect_bg_failed', extra={'error_type': type(exc).__name__})
                err_msg = getattr(exc, 'detail', None) or str(exc) or 'Thu thập DSpace thất bại.'
                with self._lock:
                    self._state.update({
                        'running': False,
                        'status': 'failed',
                        'finished_at': datetime.now(UTC).isoformat(),
                        'error': str(err_msg)[:400],
                    })

        try:
            with app_state.db() as db:
                db.execute(
                    'INSERT INTO audit(actor_id,action,target) VALUES (?,?,?)',
                    (actor_id, 'sync.dspace.collect', f'refresh={refresh}' + (f',limit={limit}' if limit else '')),
                )
            thread = threading.Thread(target=worker, name='dspace-sync-worker', daemon=True)
            thread.start()
        except BaseException:
            with self._lock:
                self._state = previous
            raise
        return self.snapshot()


def get_sync_overview(db, settings, sync_manager: SyncManager | None = None) -> dict[str, Any]:
    """Build complete OPAC & DSpace synchronization dashboard payload (zero PII)."""
    opac_row = db.execute(
        "SELECT count(*), count(*) FILTER (WHERE published=TRUE), max(checked_at) "
        "FROM books WHERE source_url LIKE 'https://opacthuvien.ut.edu.vn/%'"
    ).fetchone()
    dspace_row = db.execute(
        'SELECT count(*), count(*) FILTER (WHERE published=TRUE), max(checked_at) '
        'FROM books WHERE source_url LIKE ?',
        (DSPACE_URL_PREFIX + '%',),
    ).fetchone()
    total_books = int(db.execute('SELECT count(*) FROM books').fetchone()[0])
    marc_row = db.execute(
        'SELECT count(*), max(m.checked_at) FROM book_marc m '
        'JOIN books b ON m.book_id=b.id AND m.source_url=b.source_url'
    ).fetchone()
    dspace_sync_row = db.execute(
        "SELECT count(*), count(*) FILTER (WHERE upstream_status='active'), "
        "count(*) FILTER (WHERE upstream_status!='active'), max(last_reconciled_at) "
        'FROM book_dspace_sync'
    ).fetchone()
    local_stock_managed = int(db.execute('SELECT count(*) FROM catalog_stock').fetchone()[0])
    recent_audit = [
        dict(row)
        for row in db.execute(
            'SELECT a.id, a.actor_id, u.name AS actor_name, a.action, a.target, a.created_at '
            'FROM audit a LEFT JOIN users u ON u.id=a.actor_id '
            "WHERE a.action LIKE 'sync.%' OR a.action IN ('book.opac_import','book.dspace_reconcile') "
            'ORDER BY a.id DESC LIMIT 15'
        )
    ]

    opac_total = int(opac_row[0])
    dspace_total = int(dspace_row[0])
    other_total = max(0, total_books - opac_total - dspace_total)

    return {
        'catalog': {
            'total': total_books,
            'opac_total': opac_total,
            'opac_published': int(opac_row[1]),
            'opac_latest_checked_at': opac_row[2],
            'opac_marc_enriched': int(marc_row[0]),
            'opac_marc_latest_at': marc_row[1],
            'dspace_total': dspace_total,
            'dspace_published': int(dspace_row[1]),
            'dspace_latest_checked_at': dspace_row[2],
            'dspace_synced': int(dspace_sync_row[0]),
            'dspace_active': int(dspace_sync_row[1]),
            'dspace_unavailable': int(dspace_sync_row[2]),
            'dspace_last_reconciled_at': dspace_sync_row[3],
            'other_total': other_total,
            'local_stock_managed': local_stock_managed,
        },
        'opac': {
            'live_sync_enabled': bool(settings.circulation_opac_sync),
            'live_sync_ttl_seconds': int(settings.circulation_opac_ttl),
            'cache': opac_availability.cache_stats(),
            'packs': discover_opac_packs(settings.data_dir),
        },
        'dspace': _inspect_dspace_staging(settings.data_dir),
        'active_task': sync_manager.snapshot() if sync_manager else {
            'running': False, 'kind': None, 'status': 'idle', 'started_at': None, 'finished_at': None, 'summary': None, 'error': None,
        },
        'history': recent_audit,
    }
