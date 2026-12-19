"""Validate public DSpace snapshots before importing or reconciling bibliographic metadata."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from .catalog import BookInput, save_book
from .rag_service import normalize

DSPACE_URL_PREFIX = 'https://thuvienso.ut.edu.vn/items/'
DSPACE_ITEM_RE = re.compile(
    r'^https://thuvienso\.ut\.edu\.vn/items/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$'
)
_SYNCED_FIELDS = ('title', 'author', 'year', 'kind', 'subjects', 'description')
_OPERATOR_EDIT_ACTIONS = ('book.update', 'book.indexing.approve')


def is_dspace_url(url):
    return isinstance(url, str) and bool(DSPACE_ITEM_RE.fullmatch(url))


def _canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()


def book_fields_digest(row_or_book):
    if isinstance(row_or_book, BookInput):
        payload = {field: getattr(row_or_book, field) for field in _SYNCED_FIELDS}
    else:
        payload = {field: (row_or_book[field] or '') for field in _SYNCED_FIELDS}
    return _canonical_sha256(payload)


def _values(metadata, key):
    rows = metadata.get(key, [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get('value'), str) for row in rows):
        raise ValueError('invalid_metadata')
    return list(dict.fromkeys(row['value'].strip() for row in rows if row['value'].strip()))


def normalize_snapshot(snapshot, *, published=False):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('record'), dict):
        raise ValueError('invalid_snapshot')  # noqa: TRY004 - stage_snapshots expects ValueError reason codes
    record = snapshot['record']
    try:
        identifier = str(UUID(record['uuid']))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError('source_identity') from None
    if record['uuid'] != identifier or snapshot.get('source_url') != DSPACE_URL_PREFIX + identifier:
        raise ValueError('source_identity')
    digest = _canonical_sha256(record)
    if snapshot.get('sha256') != digest:
        raise ValueError('integrity')
    if record.get('type') != 'item':
        raise ValueError('not_item')
    if record.get('inArchive') is not True or record.get('withdrawn') is not False or record.get('discoverable') is not True:
        raise ValueError('not_public_archived')
    try:
        fetched = datetime.fromisoformat(snapshot['fetched_at'])
        if fetched.tzinfo is None:
            raise ValueError
        checked_at = fetched.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError('timestamp') from None
    title = record.get('name')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('missing_title')
    metadata = record.get('metadata')
    if not isinstance(metadata, dict):
        raise ValueError('invalid_metadata')  # noqa: TRY004 - stage_snapshots expects ValueError reason codes
    authors = []
    for value in _values(metadata, 'dc.contributor.author'):
        for author in value.split(';'):
            if author.strip() and not re.match(r'^(gvhd|cbhd|nguoi huong dan|huong dan khoa hoc)(?:\s|$)', normalize(author)):
                authors.append(author.strip())
    years = {value[:4] for value in _values(metadata, 'dc.date.issued') if re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?', value)}
    subject_keys = [key for key in metadata if key == 'dc.subject' or key.startswith('dc.subject.') or key == 'creativework.keywords']
    subjects = list(dict.fromkeys(value for key in subject_keys + ['dc.type'] for value in _values(metadata, key)))
    try:
        return BookInput(
            title=title,
            author='; '.join(dict.fromkeys(authors)),
            year=next(iter(years)) if len(years) == 1 else '',
            subjects='; '.join(subjects),
            description='\n'.join(_values(metadata, 'dc.description.abstract')),
            source_url=snapshot['source_url'],
            checked_at=checked_at,
            kind='digital',
            published=published,
        )
    except ValidationError as error:
        fields = ','.join(sorted({str(item['loc'][0]) for item in error.errors()}))
        raise ValueError('field_limits:' + fields) from None


def _source_url_from_stem(stem):
    candidate = DSPACE_URL_PREFIX + stem
    return candidate if is_dspace_url(candidate) else None


def stage_snapshots_with_hashes(directory, *, published=False):
    files = sorted(Path(directory).glob('*.json'))
    staged = []
    report = {'discovered': len(files), 'accepted': 0, 'rejected': []}
    for path in files:
        snapshot = None
        try:
            if path.stat().st_size > 2_097_152:
                raise ValueError('snapshot_too_large')
            try:
                snapshot = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, UnicodeError, RecursionError):
                raise ValueError('invalid_json') from None
            book = normalize_snapshot(snapshot, published=published)
            if path.stem != book.source_url.rsplit('/', 1)[-1]:
                raise ValueError('filename_identity')
            staged.append({
                'file': path.name,
                'source_url': book.source_url,
                'sha256': snapshot['sha256'],
                'fields_sha256': book_fields_digest(book),
                'book': book,
            })
        except (OSError, ValueError, TypeError, RecursionError) as error:
            reason = str(error) if type(error) is ValueError else 'invalid_snapshot'
            entry = {'file': path.name, 'reason': reason}
            source_url = _source_url_from_stem(path.stem)
            if source_url and isinstance(snapshot, dict):
                snap_url = snapshot.get('source_url')
                if snap_url == source_url or reason != 'filename_identity':
                    entry['source_url'] = source_url
            elif source_url and reason != 'filename_identity':
                entry['source_url'] = source_url
            report['rejected'].append(entry)
    report['accepted'] = len(staged)
    return staged, report


def stage_snapshots(directory, *, published=False):
    staged, report = stage_snapshots_with_hashes(directory, published=published)
    return [item['book'] for item in staged], {
        'discovered': report['discovered'],
        'accepted': report['accepted'],
        'rejected': [{'file': row['file'], 'reason': row['reason']} for row in report['rejected']],
    }


def load_unavailable(directory):
    unavailable_dir = Path(directory)
    if not unavailable_dir.is_dir():
        return {}
    statuses = {}
    for path in sorted(unavailable_dir.glob('*.json')):
        try:
            if path.stat().st_size > 65_536:
                continue
            row = json.loads(path.read_text(encoding='utf-8'))
            source_url = row.get('source_url')
            status = row.get('status')
            if is_dspace_url(source_url) and path.stem == source_url.rsplit('/', 1)[-1] and isinstance(status, str) and status:
                statuses[source_url] = status
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return statuses


def load_baseline_snapshots(directory):
    baseline_dir = Path(directory)
    if not baseline_dir.is_dir():
        return {}
    staged, _ = stage_snapshots_with_hashes(baseline_dir, published=False)
    return {
        item['source_url']: {
            'sha256': item['sha256'],
            'fields_sha256': item['fields_sha256'],
            'book': item['book'],
        }
        for item in staged
    }


def _upsert_sync(db, book_id, source_url, snapshot_sha256, synced_fields_sha256, reconciled_at, upstream_status='active'):
    db.execute(
        """
        INSERT INTO book_dspace_sync (
            book_id, source_url, snapshot_sha256, synced_fields_sha256, last_reconciled_at, upstream_status
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(book_id) DO UPDATE SET
            source_url=excluded.source_url,
            snapshot_sha256=excluded.snapshot_sha256,
            synced_fields_sha256=excluded.synced_fields_sha256,
            last_reconciled_at=excluded.last_reconciled_at,
            upstream_status=excluded.upstream_status
        """,
        (book_id, source_url, snapshot_sha256, synced_fields_sha256, reconciled_at, upstream_status),
    )


def import_books(db_factory, books, *, snapshot_hashes=None):
    imported = 0
    now = datetime.now(UTC).isoformat()
    hashes = snapshot_hashes or {}
    with db_factory() as db:
        db.execute('BEGIN IMMEDIATE')
        for book in books:
            if db.execute('SELECT 1 FROM books WHERE source_url=?', (book.source_url,)).fetchone():
                continue
            saved = save_book(db, book)
            if book.source_url in hashes:
                _upsert_sync(
                    db,
                    saved['id'],
                    book.source_url,
                    hashes[book.source_url],
                    book_fields_digest(book),
                    now,
                    'active',
                )
            imported += 1
        db.execute("INSERT INTO audit(action,target) VALUES ('book.dspace_import',?)", (str(imported),))
    return {'imported': imported, 'skipped_existing': len(books) - imported}


def read_catalog_dspace_state(db_path):
    """Read DSpace catalog rows, sync state, and operator-edit audit IDs strictly read-only."""
    if callable(db_path):
        with db_path() as db:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            return _dspace_rows(db, {'books', 'book_dspace_sync', 'audit'})
    path = Path(db_path)
    if not path.is_file():
        return {}, {}, set()
    uri = f'{path.resolve().as_uri()}?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return _dspace_rows(db, tables)


def _dspace_rows(db, tables):
    if 'books' not in tables:
        return {}, {}, set()
    catalog_by_url = {}
    for row in db.execute('SELECT * FROM books WHERE source_url LIKE ? ORDER BY id', (DSPACE_URL_PREFIX + '%',)):
        if is_dspace_url(row['source_url']):
            catalog_by_url[row['source_url']] = dict(row)
    sync_by_url = {}
    if 'book_dspace_sync' in tables:
        for row in db.execute('SELECT * FROM book_dspace_sync'):
            if is_dspace_url(row['source_url']):
                sync_by_url[row['source_url']] = dict(row)
    edited_book_ids = set()
    if 'audit' in tables:
        placeholders = ','.join('?' for _ in _OPERATOR_EDIT_ACTIONS)
        for row in db.execute(f'SELECT target FROM audit WHERE action IN ({placeholders})', _OPERATOR_EDIT_ACTIONS):
            raw_target = str(row['target'] or '').strip()
            if raw_target.isdigit():
                edited_book_ids.add(int(raw_target))
    return catalog_by_url, sync_by_url, edited_book_ids


def _read_optional_json(path):
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _is_collection_complete(manifest, inventory):
    if manifest is not None:
        return (
            bool(manifest.get('complete'))
            and manifest.get('failed', 0) == 0
            and not manifest.get('stopped')
            and manifest.get('remaining', 0) == 0
            and manifest.get('inventory_total', 0) > 0
            and manifest.get('target') == manifest.get('inventory_total')
        )
    if inventory is not None:
        items = inventory.get('items')
        return isinstance(items, list) and len(items) > 0
    return False


def plan_reconciliation(
    collection_dir,
    db_path,
    *,
    publish_new=False,
    baseline_records=None,
    allow_incomplete=False,
):
    """Compare a collected DSpace snapshot directory against SQLite without writing to SQLite."""
    directory = Path(collection_dir)
    records_dir = directory / 'records'
    if not records_dir.is_dir():
        raise ValueError('records_directory_missing')
    manifest = _read_optional_json(directory / 'manifest.json')
    inventory = _read_optional_json(directory / 'inventory.json')
    collection_complete = _is_collection_complete(manifest, inventory)
    if not collection_complete and not allow_incomplete:
        raise ValueError('incomplete_collection')

    inventory_urls = None
    if inventory is not None and isinstance(inventory.get('items'), list):
        inventory_urls = {url for url in inventory['items'] if is_dspace_url(url)}

    staged, stage_report = stage_snapshots_with_hashes(records_dir, published=publish_new)
    accepted_by_url = {item['source_url']: item for item in staged}
    unavailable_by_url = load_unavailable(directory / 'unavailable')
    rejected_by_url = {
        row['source_url']: row
        for row in stage_report['rejected']
        if row.get('source_url')
    }
    baseline_by_url = load_baseline_snapshots(baseline_records) if baseline_records else {}
    catalog_by_url, sync_by_url, edited_book_ids = read_catalog_dspace_state(db_path)

    withdrawn = []
    already_draft_unavailable = []
    changed = []
    new_records = []
    unchanged_count = 0
    actions = {
        'withdraw': [],
        'update': [],
        'sync_hash_only': [],
        'preserve_operator_edit': [],
        'import': [],
        'backfill_sync': [],
    }
    warnings = []
    if not collection_complete:
        warnings.append('Collection is incomplete; withdrawal classification is suppressed.')

    # 1. Withdrawn sources: existing catalog DSpace records missing or rejected upstream.
    if collection_complete:
        for source_url, existing in sorted(catalog_by_url.items()):
            if source_url in accepted_by_url:
                continue
            if source_url in rejected_by_url:
                reason = 'rejected:' + rejected_by_url[source_url]['reason']
            elif source_url in unavailable_by_url:
                reason = unavailable_by_url[source_url]
            elif inventory_urls is not None and source_url not in inventory_urls:
                reason = 'missing_from_inventory'
            else:
                reason = 'missing_snapshot'
            sync = sync_by_url.get(source_url)
            baseline = baseline_by_url.get(source_url)
            prev_sha = (sync['snapshot_sha256'] if sync else (baseline['sha256'] if baseline else ''))
            prev_fields_sha = (
                sync['synced_fields_sha256']
                if sync
                else (baseline['fields_sha256'] if baseline else book_fields_digest(existing))
            )
            if existing['published']:
                entry = {
                    'book_id': existing['id'],
                    'source_url': source_url,
                    'title': existing['title'],
                    'was_published': True,
                    'reason': reason,
                    'decision': 'would_withdraw_to_draft',
                }
                withdrawn.append(entry)
                actions['withdraw'].append({
                    'report_index': len(withdrawn) - 1,
                    'book_id': existing['id'],
                    'source_url': source_url,
                    'reason': reason,
                    'snapshot_sha256': prev_sha,
                    'synced_fields_sha256': prev_fields_sha,
                })
            else:
                already_draft_unavailable.append({
                    'book_id': existing['id'],
                    'source_url': source_url,
                    'title': existing['title'],
                    'was_published': False,
                    'reason': reason,
                    'decision': 'already_draft',
                })

    # 2. Changed & unchanged records (same source_url) + 3. New records.
    for source_url, item in sorted(accepted_by_url.items()):
        fresh_book = item['book']
        fresh_sha = item['sha256']
        fresh_fields_sha = item['fields_sha256']
        existing = catalog_by_url.get(source_url)
        if existing is None:
            new_records.append({
                'source_url': source_url,
                'title': fresh_book.title,
                'author': fresh_book.author,
                'year': fresh_book.year,
                'fresh_sha256': fresh_sha,
                'publish_new': bool(publish_new),
                'decision': 'would_import_published' if publish_new else 'would_import_draft',
            })
            actions['import'].append({
                'report_index': len(new_records) - 1,
                'book': fresh_book,
                'sha256': fresh_sha,
                'fields_sha256': fresh_fields_sha,
            })
            continue

        sync = sync_by_url.get(source_url)
        baseline = baseline_by_url.get(source_url)
        previous_sha = sync['snapshot_sha256'] if sync else (baseline['sha256'] if baseline else None)
        expected_fields_sha = sync['synced_fields_sha256'] if sync else (baseline['fields_sha256'] if baseline else None)
        current_fields_sha = book_fields_digest(existing)
        operator_edited = (
            existing['id'] in edited_book_ids
            or (expected_fields_sha is not None and current_fields_sha != expected_fields_sha)
        )
        changed_fields = [
            field for field in _SYNCED_FIELDS
            if (existing[field] or '') != getattr(fresh_book, field)
        ]
        if previous_sha is not None:
            is_changed = fresh_sha != previous_sha or (not operator_edited and fresh_fields_sha != current_fields_sha)
        else:
            is_changed = fresh_fields_sha != current_fields_sha

        if not is_changed:
            unchanged_count += 1
            if sync is None or sync.get('upstream_status') != 'active':
                actions['backfill_sync'].append({
                    'book_id': existing['id'],
                    'source_url': source_url,
                    'sha256': fresh_sha,
                    'synced_fields_sha256': expected_fields_sha if operator_edited and expected_fields_sha else current_fields_sha,
                })
            continue

        if operator_edited:
            decision = 'would_preserve_operator_edit'
        elif not changed_fields:
            decision = 'would_sync_hash_only'
        elif existing['published']:
            decision = 'would_update_published'
        else:
            decision = 'would_update_preserve_draft'

        entry = {
            'book_id': existing['id'],
            'source_url': source_url,
            'title': existing['title'],
            'fresh_title': fresh_book.title,
            'published': bool(existing['published']),
            'previous_sha256': previous_sha,
            'fresh_sha256': fresh_sha,
            'changed_fields': changed_fields,
            'operator_edited': operator_edited,
            'decision': decision,
        }
        changed.append(entry)
        idx = len(changed) - 1
        if operator_edited:
            actions['preserve_operator_edit'].append({
                'report_index': idx,
                'book_id': existing['id'],
                'source_url': source_url,
                'sha256': fresh_sha,
                'synced_fields_sha256': expected_fields_sha or (sync['synced_fields_sha256'] if sync else 'operator_edited'),
            })
        elif not changed_fields:
            actions['sync_hash_only'].append({
                'report_index': idx,
                'book_id': existing['id'],
                'source_url': source_url,
                'checked_at': fresh_book.checked_at.isoformat(),
                'sha256': fresh_sha,
                'synced_fields_sha256': current_fields_sha,
            })
        else:
            actions['update'].append({
                'report_index': idx,
                'book_id': existing['id'],
                'source_url': source_url,
                'book': fresh_book,
                'was_published': bool(existing['published']),
                'expected_current_fields_sha256': current_fields_sha,
                'sha256': fresh_sha,
                'fields_sha256': fresh_fields_sha,
            })

    rejected_entries = [
        {
            **row,
            'in_catalog': bool(row.get('source_url') and row['source_url'] in catalog_by_url),
            'decision': 'quarantined',
        }
        for row in stage_report['rejected']
    ]

    catalog_published = sum(1 for row in catalog_by_url.values() if row['published'])
    summary = {
        'catalog_dspace_total': len(catalog_by_url),
        'catalog_dspace_published': catalog_published,
        'catalog_dspace_draft': len(catalog_by_url) - catalog_published,
        'inventory_total': len(inventory_urls) if inventory_urls is not None else (manifest.get('inventory_total', 0) if manifest else 0),
        'staged_discovered': stage_report['discovered'],
        'staged_accepted': stage_report['accepted'],
        'staged_rejected': len(rejected_entries),
        'unavailable': len(unavailable_by_url),
        'withdrawn': len(withdrawn),
        'already_draft_unavailable': len(already_draft_unavailable),
        'changed': len(changed),
        'changed_metadata': sum(1 for row in changed if row['changed_fields']),
        'changed_hash_only': sum(1 for row in changed if not row['changed_fields'] and not row['operator_edited']),
        'changed_operator_edited': sum(1 for row in changed if row['operator_edited']),
        'new': len(new_records),
        'unchanged': unchanged_count,
        'applied_withdrawn': 0,
        'applied_updated': 0,
        'applied_sync_hash_only': 0,
        'applied_preserved_operator_edits': 0,
        'applied_imported': 0,
        'applied_sync_backfilled': 0,
    }

    return {
        'recorded_at': datetime.now(UTC).isoformat(),
        'applied': False,
        'publish_new': bool(publish_new),
        'collection_complete': collection_complete,
        'warnings': warnings,
        'collection': {
            'directory': str(directory),
            'inventory_checked_at': inventory.get('checked_at') if inventory else None,
            'manifest_recorded_at': manifest.get('recorded_at') if manifest else None,
            'manifest_complete': manifest.get('complete') if manifest else None,
            'manifest_fetched': manifest.get('fetched') if manifest else None,
            'manifest_reused': manifest.get('reused') if manifest else None,
            'manifest_failed': manifest.get('failed') if manifest else None,
            'manifest_restricted': manifest.get('restricted') if manifest else None,
        },
        'summary': summary,
        'withdrawn': withdrawn,
        'already_draft_unavailable': already_draft_unavailable,
        'changed': changed,
        'new': new_records,
        'rejected': rejected_entries,
        '_actions': actions,
    }


def apply_reconciliation(db_factory, plan):
    """Apply a planned DSpace reconciliation atomically in one BEGIN IMMEDIATE transaction."""
    if not plan.get('collection_complete'):
        raise ValueError('incomplete_collection')

    actions = plan['_actions']
    now = datetime.now(UTC).isoformat()
    applied_withdrawn = 0
    applied_updated = 0
    applied_sync_hash_only = 0
    applied_preserved = 0
    applied_imported = 0
    applied_backfilled = 0

    withdrawn_out = [dict(row) for row in plan['withdrawn']]
    changed_out = [dict(row) for row in plan['changed']]
    new_out = [dict(row) for row in plan['new']]

    with db_factory() as db:
        db.execute('BEGIN IMMEDIATE')
        if getattr(db, 'postgres', False):
            db.execute('LOCK TABLE books, book_dspace_sync IN SHARE ROW EXCLUSIVE MODE')
        placeholders = ','.join('?' for _ in _OPERATOR_EDIT_ACTIONS)
        edited_ids = {
            int(str(row['target']).strip())
            for row in db.execute(f'SELECT target FROM audit WHERE action IN ({placeholders})', _OPERATOR_EDIT_ACTIONS)
            if str(row['target'] or '').strip().isdigit()
        }

        for item in actions['withdraw']:
            cur = db.execute(
                'UPDATE books SET published=FALSE WHERE id=? AND source_url=? AND published=TRUE',
                (item['book_id'], item['source_url']),
            )
            if cur.rowcount:
                applied_withdrawn += 1
                withdrawn_out[item['report_index']]['decision'] = 'withdrawn_to_draft'
            else:
                withdrawn_out[item['report_index']]['decision'] = 'skipped_already_draft_or_missing'
                if db.execute(
                    'SELECT 1 FROM books WHERE id=? AND source_url=?',
                    (item['book_id'], item['source_url']),
                ).fetchone() is None:
                    continue
            _upsert_sync(
                db,
                item['book_id'],
                item['source_url'],
                item['snapshot_sha256'],
                item['synced_fields_sha256'],
                now,
                item['reason'],
            )

        for item in actions['update']:
            row = db.execute('SELECT * FROM books WHERE id=? AND source_url=?', (item['book_id'], item['source_url'])).fetchone()
            if row is None:
                changed_out[item['report_index']]['decision'] = 'skipped_missing'
                continue
            current_digest = book_fields_digest(row)
            if item['book_id'] in edited_ids or current_digest != item['expected_current_fields_sha256']:
                applied_preserved += 1
                changed_out[item['report_index']]['operator_edited'] = True
                changed_out[item['report_index']]['decision'] = 'preserved_operator_edit'
                _upsert_sync(
                    db,
                    item['book_id'],
                    item['source_url'],
                    item['sha256'],
                    item['expected_current_fields_sha256'],
                    now,
                    'active',
                )
                continue
            book = item['book']
            db.execute(
                'UPDATE books SET title=?, author=?, year=?, kind=?, subjects=?, description=?, checked_at=? WHERE id=?',
                (
                    book.title,
                    book.author,
                    book.year,
                    book.kind,
                    book.subjects,
                    book.description,
                    book.checked_at.isoformat(),
                    item['book_id'],
                ),
            )
            _upsert_sync(db, item['book_id'], item['source_url'], item['sha256'], item['fields_sha256'], now, 'active')
            applied_updated += 1
            changed_out[item['report_index']]['decision'] = (
                'updated_published' if row['published'] else 'updated_preserved_draft'
            )

        for item in actions['sync_hash_only']:
            row = db.execute('SELECT id FROM books WHERE id=? AND source_url=?', (item['book_id'], item['source_url'])).fetchone()
            if row is None:
                continue
            db.execute('UPDATE books SET checked_at=? WHERE id=?', (item['checked_at'], item['book_id']))
            _upsert_sync(db, item['book_id'], item['source_url'], item['sha256'], item['synced_fields_sha256'], now, 'active')
            applied_sync_hash_only += 1
            changed_out[item['report_index']]['decision'] = 'synced_hash_only'

        for item in actions.get('preserve_operator_edit', ()):
            row = db.execute('SELECT id FROM books WHERE id=? AND source_url=?', (item['book_id'], item['source_url'])).fetchone()
            if row is None:
                continue
            _upsert_sync(db, item['book_id'], item['source_url'], item['sha256'], item['synced_fields_sha256'], now, 'active')
            applied_preserved += 1
            changed_out[item['report_index']]['decision'] = 'preserved_operator_edit'

        for item in actions['import']:
            book = item['book']
            if db.execute('SELECT 1 FROM books WHERE source_url=?', (book.source_url,)).fetchone():
                new_out[item['report_index']]['decision'] = 'skipped_existing'
                continue
            saved = save_book(db, book)
            _upsert_sync(db, saved['id'], book.source_url, item['sha256'], item['fields_sha256'], now, 'active')
            applied_imported += 1
            new_out[item['report_index']]['book_id'] = saved['id']
            new_out[item['report_index']]['decision'] = 'imported_published' if book.published else 'imported_draft'

        for item in actions.get('backfill_sync', ()):
            row = db.execute('SELECT id FROM books WHERE id=? AND source_url=?', (item['book_id'], item['source_url'])).fetchone()
            if row is None:
                continue
            _upsert_sync(db, item['book_id'], item['source_url'], item['sha256'], item['synced_fields_sha256'], now, 'active')
            applied_backfilled += 1

        audit_target = (
            f'withdrawn={applied_withdrawn},updated={applied_updated},'
            f'hash_only={applied_sync_hash_only},preserved={applied_preserved},imported={applied_imported}'
        )
        db.execute("INSERT INTO audit(action,target) VALUES ('book.dspace_reconcile',?)", (audit_target,))

    summary = {
        **plan['summary'],
        'applied_withdrawn': applied_withdrawn,
        'applied_updated': applied_updated,
        'applied_sync_hash_only': applied_sync_hash_only,
        'applied_preserved_operator_edits': applied_preserved,
        'applied_imported': applied_imported,
        'applied_sync_backfilled': applied_backfilled,
    }
    return {
        **{k: v for k, v in plan.items() if k != '_actions'},
        'applied': True,
        'applied_at': now,
        'summary': summary,
        'withdrawn': withdrawn_out,
        'changed': changed_out,
        'new': new_out,
    }


def public_reconciliation_report(plan):
    return {key: value for key, value in plan.items() if key != '_actions'}
