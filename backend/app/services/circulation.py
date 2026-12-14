"""Integrated physical-book circulation service backed by the curated catalog."""

import logging
from datetime import date, timedelta

from fastapi import HTTPException

from .integrations import IntegrationError
from .knowledge import today
from .opac_availability import (
    get_availability,
    get_cached_availability,
    is_opac_detail_url,
)

logger = logging.getLogger('app.services.circulation')

ALL_STATUSES = ('reserved', 'checked_out', 'returned', 'cancelled')


def _cfg(settings, name: str, default: int) -> int:
    value = getattr(settings, name, default)
    return int(value) if isinstance(value, int) and value > 0 else default


def _opac_sync_enabled(settings) -> bool:
    return bool(getattr(settings, 'circulation_opac_sync', False))


def _opac_ttl(settings) -> int:
    return _cfg(settings, 'circulation_opac_ttl', 180)


def _valid_opac_snapshot(snapshot) -> dict | None:
    if (
        isinstance(snapshot, dict)
        and snapshot.get('status') in ('available', 'unavailable')
        and isinstance(snapshot.get('available'), int)
        and not isinstance(snapshot.get('available'), bool)
        and isinstance(snapshot.get('total'), int)
        and not isinstance(snapshot.get('total'), bool)
        and 0 <= snapshot['available'] <= snapshot['total']
    ):
        return snapshot
    return None


def locally_managed_book_ids(db, book_ids: list[int]) -> set[int]:
    """Return book IDs whose stock is owned by this website's database (borrowed or admin-configured)."""
    ids = [book_id for book_id in dict.fromkeys(book_ids) if isinstance(book_id, int)]
    if not ids:
        return set()
    placeholders = ','.join('?' for _ in ids)
    managed = {
        row['book_id']
        for row in db.execute(
            f'SELECT book_id FROM catalog_stock WHERE book_id IN ({placeholders})',
            tuple(ids),
        )
    }
    managed.update(
        row['book_id']
        for row in db.execute(
            f'SELECT DISTINCT book_id FROM catalog_loans WHERE book_id IN ({placeholders})',
            tuple(ids),
        )
    )
    return managed


def is_book_locally_managed(db, book_id: int) -> bool:
    return book_id in locally_managed_book_ids(db, [book_id])


def sync_book_opac_snapshot(
    book: dict | None,
    settings,
    *,
    live: bool = True,
    max_pacing_wait: float = 1.5,
    skip_book_ids: set[int] | None = None,
) -> dict | None:
    """Resolve verified OPAC availability for one print book (outside any SQLite write lock)."""
    if not isinstance(book, dict) or book.get('kind', 'books') == 'digital':
        return None
    book_id = book.get('id')
    if skip_book_ids and isinstance(book_id, int) and book_id in skip_book_ids:
        return None
    embedded = _valid_opac_snapshot(book.get('availability_snapshot'))
    if embedded is not None:
        return embedded
    if not _opac_sync_enabled(settings):
        return None
    url = book.get('url') or book.get('source_url') or ''
    if not is_opac_detail_url(url):
        return None
    cached = get_cached_availability(url)
    if cached is not None:
        return _valid_opac_snapshot(cached)
    if not live:
        return None
    try:
        snapshot = get_availability(url, max_pacing_wait=max_pacing_wait, cache_ttl=_opac_ttl(settings))
    except IntegrationError as exc:
        logger.debug('circulation_opac_sync_skipped', extra={'error_type': type(exc).__name__})
        return None
    return _valid_opac_snapshot(snapshot)


def sync_books_opac_snapshots(
    books: list[dict],
    settings,
    *,
    live: bool = True,
    max_live: int = 1,
    max_pacing_wait: float = 1.5,
    skip_book_ids: set[int] | None = None,
) -> dict[int, dict]:
    """Resolve OPAC availability snapshots for a batch of books with bounded live reads."""
    snapshots: dict[int, dict] = {}
    if not books:
        return snapshots
    live_used = 0
    sync_enabled = _opac_sync_enabled(settings)
    live_enabled = live and sync_enabled and max_live > 0
    ttl = _opac_ttl(settings)
    for book in books:
        if not isinstance(book, dict) or book.get('kind', 'books') == 'digital':
            continue
        book_id = book.get('id')
        if not isinstance(book_id, int):
            continue
        if skip_book_ids and book_id in skip_book_ids:
            continue
        embedded = _valid_opac_snapshot(book.get('availability_snapshot'))
        if embedded is not None:
            snapshots[book_id] = embedded
            continue
        if not sync_enabled:
            continue
        url = book.get('url') or book.get('source_url') or ''
        if not is_opac_detail_url(url):
            continue
        cached = get_cached_availability(url)
        if cached is not None:
            valid = _valid_opac_snapshot(cached)
            if valid is not None:
                snapshots[book_id] = valid
            continue
        if live_enabled and live_used < max_live:
            live_used += 1
            try:
                wait = max_pacing_wait if live_used == 1 else 0
                fetched = get_availability(url, max_pacing_wait=wait, cache_ttl=ttl)
            except IntegrationError as exc:
                logger.debug('circulation_opac_sync_skipped', extra={'error_type': type(exc).__name__})
                continue
            valid = _valid_opac_snapshot(fetched)
            if valid is not None:
                snapshots[book_id] = valid
    return snapshots


def _resolve_stock(local_total: int, active: int, opac_snapshot: dict | None) -> tuple[int, int, str, int | None, int | None, str | None]:
    valid = _valid_opac_snapshot(opac_snapshot)
    if valid is not None:
        opac_available = valid['available']
        opac_total = valid['total']
        return (
            opac_total,
            max(0, opac_available - active),
            'opac',
            opac_available,
            opac_total,
            valid.get('checked_at'),
        )
    return local_total, max(0, local_total - active), 'local', None, None, None


def _default_copies(settings) -> int:
    return _cfg(settings, 'circulation_default_copies', 3)


def _max_active_loans(settings) -> int:
    return _cfg(settings, 'circulation_max_active_loans', 5)


def _loan_days(settings) -> int:
    return _cfg(settings, 'circulation_loan_days', 14)


def _renew_days(settings) -> int:
    return _cfg(settings, 'circulation_renew_days', 7)


def _overdue_info(status: str, due_date_str: str | None, current_day: date) -> tuple[bool, int]:
    if status != 'checked_out' or not due_date_str:
        return False, 0
    try:
        due = date.fromisoformat(due_date_str)
    except ValueError:
        return False, 0
    if due < current_day:
        return True, (current_day - due).days
    return False, 0


def format_loan(row, current_day: date | None = None) -> dict:
    day = current_day or today()
    data = dict(row)
    status = data['status']
    due_date = data.get('due_date')
    overdue, days_overdue = _overdue_info(status, due_date, day)
    payload = {
        'id': data['id'],
        'book_id': data['book_id'],
        'user_id': data['user_id'],
        'status': status,
        'reserved_at': data.get('reserved_at'),
        'checked_out_at': data.get('checked_out_at'),
        'due_date': due_date,
        'returned_at': data.get('returned_at'),
        'renewed': bool(data.get('renewed')),
        'overdue': overdue,
        'days_overdue': days_overdue,
        'can_checkout': status == 'reserved',
        'can_cancel': status == 'reserved',
        'can_renew': status == 'checked_out' and not data.get('renewed') and not overdue,
        'can_return': status == 'checked_out',
    }
    if 'title' in data:
        payload['book'] = {
            'id': data['book_id'],
            'title': data['title'],
            'author': data.get('author', ''),
            'year': data.get('year', ''),
            'kind': data.get('kind', 'books'),
            'url': data.get('source_url', ''),
            'source_url': data.get('source_url', ''),
            'checked_at': data.get('checked_at', ''),
        }
    if 'reader_name' in data:
        payload['reader'] = {
            'id': data['user_id'],
            'name': data['reader_name'],
            'email': data.get('reader_email', ''),
        }
    return payload


def _stock_map(db, book_ids: list[int], default_copies: int) -> dict[int, int]:
    if not book_ids:
        return {}
    placeholders = ','.join('?' for _ in book_ids)
    overrides = {
        row['book_id']: row['total_copies']
        for row in db.execute(
            f'SELECT book_id, total_copies FROM catalog_stock WHERE book_id IN ({placeholders})',
            tuple(book_ids),
        )
    }
    return {book_id: overrides.get(book_id, default_copies) for book_id in book_ids}


def _active_counts(db, book_ids: list[int]) -> dict[int, int]:
    if not book_ids:
        return {}
    placeholders = ','.join('?' for _ in book_ids)
    return {
        row['book_id']: row['total']
        for row in db.execute(
            f"SELECT book_id, COUNT(*) AS total FROM catalog_loans "
            f"WHERE book_id IN ({placeholders}) AND status IN ('reserved','checked_out') "
            "GROUP BY book_id",
            tuple(book_ids),
        )
    }


def _user_active_loans_map(db, book_ids: list[int], user_id: int | None, current_day: date) -> dict[int, dict]:
    if not book_ids or not user_id:
        return {}
    placeholders = ','.join('?' for _ in book_ids)
    rows = db.execute(
        f"SELECT * FROM catalog_loans WHERE user_id=? AND book_id IN ({placeholders}) "
        "AND status IN ('reserved','checked_out') ORDER BY id DESC",
        (user_id, *book_ids),
    ).fetchall()
    result = {}
    for row in rows:
        if row['book_id'] not in result:
            result[row['book_id']] = format_loan(row, current_day)
    return result


def build_book_circulation(
    db,
    book: dict,
    settings,
    user_id: int | None = None,
    *,
    opac_snapshot: dict | None = None,
    use_opac: bool = True,
) -> dict:
    book_id = book['id']
    kind = book.get('kind', 'books')
    url = book.get('url') or book.get('source_url') or ''
    if kind == 'digital':
        return {
            'borrowable': False,
            'kind': 'digital',
            'read_online_url': url,
            'total_copies': 0,
            'active_loans': 0,
            'available': 0,
            'user_loan': None,
            'stock_source': 'local',
            'opac_available': None,
            'opac_total': None,
            'opac_checked_at': None,
        }
    current_day = today()
    local_total = _stock_map(db, [book_id], _default_copies(settings))[book_id]
    active = _active_counts(db, [book_id]).get(book_id, 0)
    user_loan = _user_active_loans_map(db, [book_id], user_id, current_day).get(book_id)
    managed = is_book_locally_managed(db, book_id)
    if not use_opac or managed:
        snap = None
    elif opac_snapshot is not None:
        snap = opac_snapshot
    else:
        snap = sync_book_opac_snapshot(book, settings, live=False)
    total_copies, available, stock_source, opac_available, opac_total, opac_checked_at = _resolve_stock(
        local_total, active, snap
    )
    return {
        'borrowable': True,
        'kind': 'books',
        'read_online_url': None,
        'total_copies': total_copies,
        'active_loans': active,
        'available': available,
        'user_loan': user_loan,
        'stock_source': stock_source,
        'opac_available': opac_available,
        'opac_total': opac_total,
        'opac_checked_at': opac_checked_at,
    }


def attach_circulation(
    db,
    books: list[dict],
    settings,
    user_id: int | None = None,
    *,
    opac_snapshots: dict[int, dict] | None = None,
) -> list[dict]:
    """Attach batch-fetched circulation availability to a list of catalog book dicts."""
    if not books:
        return books
    print_ids = [b['id'] for b in books if isinstance(b.get('id'), int) and b.get('kind', 'books') != 'digital']
    current_day = today()
    stocks = _stock_map(db, print_ids, _default_copies(settings))
    counts = _active_counts(db, print_ids)
    own = _user_active_loans_map(db, print_ids, user_id, current_day)
    managed_ids = locally_managed_book_ids(db, print_ids)
    snapshots = (
        opac_snapshots
        if opac_snapshots is not None
        else sync_books_opac_snapshots(books, settings, live=False, skip_book_ids=managed_ids)
    )
    enriched = []
    for book in books:
        item = dict(book)
        book_id = item.get('id')
        url = item.get('url') or item.get('source_url') or ''
        if item.get('kind', 'books') == 'digital':
            item['circulation'] = {
                'borrowable': False,
                'kind': 'digital',
                'read_online_url': url,
                'total_copies': 0,
                'active_loans': 0,
                'available': 0,
                'user_loan': None,
                'stock_source': 'local',
                'opac_available': None,
                'opac_total': None,
                'opac_checked_at': None,
            }
        elif isinstance(book_id, int):
            local_total = stocks.get(book_id, _default_copies(settings))
            active = counts.get(book_id, 0)
            snap = None if book_id in managed_ids else snapshots.get(book_id)
            total_copies, available, stock_source, opac_available, opac_total, opac_checked_at = _resolve_stock(
                local_total, active, snap
            )
            item['circulation'] = {
                'borrowable': True,
                'kind': 'books',
                'read_online_url': None,
                'total_copies': total_copies,
                'active_loans': active,
                'available': available,
                'user_loan': own.get(book_id),
                'stock_source': stock_source,
                'opac_available': opac_available,
                'opac_total': opac_total,
                'opac_checked_at': opac_checked_at,
            }
        enriched.append(item)
    return enriched


def user_summary(db, user_id: int, settings) -> dict:
    current_day = today()
    rows = db.execute(
        'SELECT l.status, l.due_date, b.title FROM catalog_loans l JOIN books b ON b.id=l.book_id WHERE l.user_id=? ORDER BY l.due_date',
        (user_id,),
    ).fetchall()
    upcoming = []
    reserved = checked_out = overdue = returned = cancelled = 0
    for row in rows:
        st = row['status']
        if st == 'reserved':
            reserved += 1
        elif st == 'checked_out':
            checked_out += 1
            is_overdue, _ = _overdue_info(st, row['due_date'], current_day)
            if is_overdue:
                overdue += 1
            elif row['due_date'] and current_day.isoformat() <= row['due_date'] <= (current_day + timedelta(days=3)).isoformat():
                upcoming.append({'title': row['title'], 'due_date': row['due_date'], 'today': row['due_date'] == current_day.isoformat()})
        elif st == 'returned':
            returned += 1
        elif st == 'cancelled':
            cancelled += 1
    return {
        'reserved': reserved,
        'checked_out': checked_out,
        'active': reserved + checked_out,
        'overdue': overdue,
        'due_soon': upcoming,
        'returned': returned,
        'cancelled': cancelled,
        'max_active_loans': _max_active_loans(settings),
        'loan_days': _loan_days(settings),
        'renew_days': _renew_days(settings),
    }


def list_user_loans(
    db,
    user_id: int,
    settings,
    *,
    status_filter: str = 'active',
    page: int = 1,
    page_size: int = 20,
) -> dict:
    current_day = today()
    clauses = ['l.user_id=?']
    params: list = [user_id]
    if status_filter == 'active':
        clauses.append("l.status IN ('reserved','checked_out')")
    elif status_filter == 'history':
        clauses.append("l.status IN ('returned','cancelled')")
    elif status_filter == 'overdue':
        clauses.append("l.status='checked_out' AND l.due_date IS NOT NULL AND l.due_date < ?")
        params.append(current_day.isoformat())
    elif status_filter in ALL_STATUSES:
        clauses.append('l.status=?')
        params.append(status_filter)

    where = ' WHERE ' + ' AND '.join(clauses)
    total = db.execute(
        f'SELECT COUNT(*) FROM catalog_loans l JOIN books b ON b.id=l.book_id{where}',
        tuple(params),
    ).fetchone()[0]
    page = min(page, max(1, (total + page_size - 1) // page_size))
    rows = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at '
        f'FROM catalog_loans l JOIN books b ON b.id=l.book_id{where} '
        'ORDER BY l.id DESC LIMIT ? OFFSET ?',
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    return {
        'items': [format_loan(row, current_day) for row in rows],
        'total': total,
        'page': page,
        'page_size': page_size,
        'summary': user_summary(db, user_id, settings),
    }


def _fetch_book(db, book_id: int) -> dict | None:
    row = db.execute(
        'SELECT id, title, author, year, kind, source_url, checked_at, published FROM books WHERE id=?',
        (book_id,),
    ).fetchone()
    return dict(row) if row else None


def reserve_book(
    db,
    user_id: int,
    book_id: int,
    settings,
    *,
    opac_snapshot: dict | None = None,
) -> tuple[dict, dict, dict]:
    """Reserve a published physical book inside an active BEGIN IMMEDIATE transaction."""
    book = _fetch_book(db, book_id)
    if not book or not book['published']:
        raise HTTPException(404, 'Không tìm thấy tài liệu đã công bố.')
    if book['kind'] == 'digital':
        raise HTTPException(
            422,
            {
                'code': 'digital_read_online',
                'message': 'Đây là tài liệu trực tuyến. Bạn có thể đọc trực tiếp online mà không cần đăng ký mượn bản giấy.',
                'read_online_url': book['source_url'],
            },
        )
    existing = db.execute(
        "SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at "
        "FROM catalog_loans l JOIN books b ON b.id=l.book_id "
        "WHERE l.user_id=? AND l.book_id=? AND l.status IN ('reserved','checked_out') "
        'ORDER BY l.id DESC LIMIT 1',
        (user_id, book_id),
    ).fetchone()
    if existing:
        raise HTTPException(
            409,
            'Bạn đang giữ chỗ hoặc đang mượn tài liệu này rồi.'
            if existing['status'] == 'checked_out'
            else 'Bạn đã đăng ký mượn tài liệu này rồi.',
        )
    max_loans = _max_active_loans(settings)
    user_active = db.execute(
        "SELECT COUNT(*) FROM catalog_loans WHERE user_id=? AND status IN ('reserved','checked_out')",
        (user_id,),
    ).fetchone()[0]
    if user_active >= max_loans:
        raise HTTPException(
            409,
            f'Bạn đã đạt hạn mức tối đa {max_loans} tài liệu đang đăng ký/mượn cùng lúc. Hãy trả bớt sách trước khi đăng ký thêm.',
        )
    managed = is_book_locally_managed(db, book_id)
    local_total = _stock_map(db, [book_id], _default_copies(settings))[book_id]
    active_copies = _active_counts(db, [book_id]).get(book_id, 0)
    if managed:
        snap = None
    elif opac_snapshot is not None:
        snap = _valid_opac_snapshot(opac_snapshot)
    else:
        snap = sync_book_opac_snapshot(book, settings, live=False)
    _, available, stock_source, *_ = _resolve_stock(local_total, active_copies, snap)
    if available <= 0:
        raise HTTPException(
            409,
            'Tài liệu này hiện đã hết bản giấy rỗi trên OPAC để đăng ký mượn.'
            if stock_source == 'opac'
            else 'Tài liệu này hiện đã hết bản giấy rỗi để đăng ký mượn.',
        )

    # First borrow hands off copy management from OPAC to this website's own catalog_stock table.
    if not managed:
        seeded_total = snap['available'] if snap is not None else local_total
        db.execute(
            'INSERT OR IGNORE INTO catalog_stock(book_id, total_copies) VALUES (?, ?)',
            (book_id, seeded_total),
        )

    loan_id = db.execute(
        "INSERT INTO catalog_loans(book_id, user_id, status) VALUES (?, ?, 'reserved')",
        (book_id, user_id),
    ).lastrowid
    db.execute(
        'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
        (user_id, 'circulation.reserve', f'loan:{loan_id}:book:{book_id}'),
    )
    row = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at '
        'FROM catalog_loans l JOIN books b ON b.id=l.book_id WHERE l.id=?',
        (loan_id,),
    ).fetchone()
    return (
        format_loan(row),
        build_book_circulation(db, book, settings, user_id, use_opac=False),
        user_summary(db, user_id, settings),
    )


def transition_loan(
    db,
    actor_id: int,
    loan_id: int,
    action: str,
    settings,
    *,
    as_admin: bool = False,
) -> tuple[dict, dict, dict]:
    """Execute checkout, renew, return, or cancel inside an active BEGIN IMMEDIATE transaction."""
    row = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at, '
        'u.name AS reader_name, u.email AS reader_email '
        'FROM catalog_loans l '
        'JOIN books b ON b.id=l.book_id '
        'JOIN users u ON u.id=l.user_id '
        'WHERE l.id=?',
        (loan_id,),
    ).fetchone()
    if row is None or (not as_admin and row['user_id'] != actor_id):
        raise HTTPException(404, 'Không tìm thấy khoản mượn hoặc đăng ký này.')

    status = row['status']
    current_day = today()
    if action == 'checkout':
        if status != 'reserved':
            raise HTTPException(409, 'Chỉ có thể nhận sách cho tài liệu đang ở trạng thái đã đăng ký.')
        due = (current_day + timedelta(days=_loan_days(settings))).isoformat()
        db.execute(
            "UPDATE catalog_loans SET status='checked_out', checked_out_at=strftime('%Y-%m-%dT%H:%M:%SZ','now'), due_date=? WHERE id=?",
            (due, loan_id),
        )
    elif action == 'cancel':
        if status == 'checked_out':
            raise HTTPException(409, 'Sách đã được nhận. Vui lòng chọn trả sách thay vì hủy đăng ký.')
        if status != 'reserved':
            raise HTTPException(409, 'Chỉ có thể hủy đăng ký đang chờ nhận sách.')
        db.execute(
            "UPDATE catalog_loans SET status='cancelled', returned_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
            (loan_id,),
        )
    elif action == 'renew':
        if status != 'checked_out':
            raise HTTPException(409, 'Hãy nhận sách trước khi thực hiện gia hạn.')
        is_overdue, _ = _overdue_info(status, row['due_date'], current_day)
        if row['renewed'] or is_overdue:
            raise HTTPException(409, 'Khoản mượn đã gia hạn trước đó hoặc đã quá hạn nên không thể gia hạn thêm.')
        new_due = (date.fromisoformat(row['due_date']) + timedelta(days=_renew_days(settings))).isoformat()
        db.execute(
            'UPDATE catalog_loans SET due_date=?, renewed=1 WHERE id=?',
            (new_due, loan_id),
        )
    elif action == 'return':
        if status != 'checked_out':
            raise HTTPException(409, 'Chỉ có thể trả sách đang ở trạng thái đang mượn.')
        db.execute(
            "UPDATE catalog_loans SET status='returned', returned_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
            (loan_id,),
        )
    else:
        raise HTTPException(422, 'Thao tác lưu thông không hợp lệ.')

    audit_action = f'circulation.admin.{action}' if as_admin else f'circulation.{action}'
    db.execute(
        'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
        (actor_id, audit_action, f'loan:{loan_id}:book:{row["book_id"]}'),
    )
    updated = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at, '
        'u.name AS reader_name, u.email AS reader_email '
        'FROM catalog_loans l '
        'JOIN books b ON b.id=l.book_id '
        'JOIN users u ON u.id=l.user_id '
        'WHERE l.id=?',
        (loan_id,),
    ).fetchone()
    book = {
        'id': updated['book_id'],
        'kind': updated['kind'],
        'url': updated['source_url'],
        'source_url': updated['source_url'],
    }
    return (
        format_loan(updated, current_day),
        build_book_circulation(db, book, settings, updated['user_id']),
        user_summary(db, updated['user_id'], settings),
    )


def list_admin_loans(
    db,
    settings,
    *,
    q: str = '',
    status_filter: str = 'all',
    page: int = 1,
    page_size: int = 20,
) -> dict:
    current_day = today()
    clauses = []
    params: list = []
    if status_filter == 'active':
        clauses.append("l.status IN ('reserved','checked_out')")
    elif status_filter == 'overdue':
        clauses.append("l.status='checked_out' AND l.due_date IS NOT NULL AND l.due_date < ?")
        params.append(current_day.isoformat())
    elif status_filter in ALL_STATUSES:
        clauses.append('l.status=?')
        params.append(status_filter)

    needle = q.strip()
    if needle:
        db.create_function('casefold', 1, str.casefold, deterministic=True)
        clauses.append("instr(casefold(b.title || ' ' || b.author || ' ' || u.name || ' ' || u.email), ?) > 0")
        params.append(needle.casefold())

    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    total = db.execute(
        'SELECT COUNT(*) FROM catalog_loans l '
        'JOIN books b ON b.id=l.book_id '
        f'JOIN users u ON u.id=l.user_id{where}',
        tuple(params),
    ).fetchone()[0]
    page = min(page, max(1, (total + page_size - 1) // page_size))
    rows = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at, '
        'u.name AS reader_name, u.email AS reader_email '
        'FROM catalog_loans l '
        'JOIN books b ON b.id=l.book_id '
        f'JOIN users u ON u.id=l.user_id{where} '
        'ORDER BY l.id DESC LIMIT ? OFFSET ?',
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    summary_rows = db.execute('SELECT status, due_date FROM catalog_loans').fetchall()
    counts = {'reserved': 0, 'checked_out': 0, 'overdue': 0, 'returned': 0, 'cancelled': 0}
    for row in summary_rows:
        st = row['status']
        if st in counts:
            counts[st] += 1
        if st == 'checked_out' and _overdue_info(st, row['due_date'], current_day)[0]:
            counts['overdue'] += 1
    counts['active'] = counts['reserved'] + counts['checked_out']
    book_ids = list({row['book_id'] for row in rows})
    stocks = _stock_map(db, book_ids, _default_copies(settings))
    active_map = _active_counts(db, book_ids)
    items = []
    for row in rows:
        item = format_loan(row, current_day)
        total_copies = stocks.get(row['book_id'], _default_copies(settings))
        active_copies = active_map.get(row['book_id'], 0)
        item['stock'] = {
            'total_copies': total_copies,
            'active_loans': active_copies,
            'available': max(0, total_copies - active_copies),
        }
        items.append(item)
    return {
        'items': items,
        'total': total,
        'page': page,
        'page_size': page_size,
        'summary': counts,
    }


def update_book_stock(db, admin_id: int, book_id: int, total_copies: int, settings) -> dict:
    book = _fetch_book(db, book_id)
    if not book:
        raise HTTPException(404, 'Không tìm thấy tài liệu.')
    if book['kind'] == 'digital':
        raise HTTPException(422, 'Tài liệu số đọc trực tuyến nên không quản lý tồn kho bản giấy.')
    db.execute(
        'INSERT INTO catalog_stock(book_id, total_copies) VALUES (?, ?) '
        "ON CONFLICT(book_id) DO UPDATE SET total_copies=excluded.total_copies, "
        "updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')",
        (book_id, total_copies),
    )
    db.execute(
        'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
        (admin_id, 'circulation.stock.update', f'book:{book_id}:copies:{total_copies}'),
    )
    return {
        'book_id': book_id,
        'title': book['title'],
        **build_book_circulation(db, book, settings, use_opac=False),
    }
