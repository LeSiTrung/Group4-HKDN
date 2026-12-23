"""Integrated physical-book circulation service backed by the curated catalog."""

import re
from concurrent.futures import Future, wait
from datetime import date, timedelta
from threading import Lock

from fastapi import HTTPException

from . import vnpay
from .knowledge import today
from .staff_search import containing

_SLIP_CODE = re.compile(r'#?\s?([0-9]{1,9})')
ALL_STATUSES = ('reserved', 'checked_out', 'returned', 'cancelled')


def _cfg(settings, name: str, default: int) -> int:
    value = getattr(settings, name, default)
    return int(value) if isinstance(value, int) and value > 0 else default


# LIC lets readers use these in the library but not take them home. OPAC names the form in the description.
_ON_SITE_FORM = re.compile(r'Dạng tài liệu:\s*(?:Luận án, luận văn|Luận văn|Luận án|Khóa luận|Báo tạp chí|CD-ROM)', re.IGNORECASE)
READ_ON_SITE = 'Tài liệu này chỉ đọc tại thư viện. Bạn đến quầy, ghi mượn đọc tại chỗ rồi trả lại sau khi đọc.'


def reads_on_site(book) -> bool:
    """Theses, journals and CD-ROMs stay in the reading room."""
    return book.get('kind', 'books') != 'digital' and bool(_ON_SITE_FORM.search(book.get('description') or ''))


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


def _default_copies(settings) -> int:
    return _cfg(settings, 'circulation_default_copies', 3)


def _max_active_loans(settings) -> int:
    return _cfg(settings, 'circulation_max_active_loans', 5)


def _loan_days(settings) -> int:
    return _cfg(settings, 'circulation_loan_days', 14)


def _renew_days(settings) -> int:
    return _cfg(settings, 'circulation_renew_days', 7)


def late_fee_rate(settings) -> int:
    """VND charged per copy and calendar day after the due date. Zero disables late fees."""
    value = getattr(settings, 'circulation_late_fee_per_day', 0)
    return value if isinstance(value, int) and value > 0 else 0


def late_fee(days: int, settings) -> int:
    """Fee for one copy that is `days` late, held at the library's ceiling when one is set."""
    fee, ceiling = days * late_fee_rate(settings), late_fee_max(settings)
    return min(fee, ceiling) if ceiling else fee


def late_fee_max(settings) -> int:
    value = getattr(settings, 'circulation_late_fee_max', 0)
    return value if isinstance(value, int) and value > 0 else 0


def hold_days(settings) -> int:
    """Days a reserved copy waits at the desk. Zero keeps it until someone cancels the slip."""
    value = getattr(settings, 'circulation_hold_days', 0)
    return value if isinstance(value, int) and value > 0 else 0


def self_service(settings) -> bool:
    """Whether readers may confirm a physical handover themselves instead of the library desk."""
    return bool(getattr(settings, 'circulation_self_service', False))


def format_vnd(amount: int) -> str:
    return f'{amount:,}'.replace(',', '.') + 'đ'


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


def _loan_fee(data: dict, days_overdue: int, settings) -> dict | None:
    """Late fee of one loan: still growing while the book is out, frozen once it is returned."""
    if days_overdue:
        rate = late_fee_rate(settings)
        if not rate:
            return None
        return {'status': 'accruing', 'days': days_overdue, 'rate': rate, 'amount': late_fee(days_overdue, settings), 'settled_at': None}
    status = data.get('fee_status') or 'none'
    if status == 'none':
        return None
    days, amount = int(data['fee_days']), int(data['fee_amount'])
    return {
        'status': status,
        'days': days,
        'rate': amount // days if days else 0,
        'amount': amount,
        'settled_at': data.get('fee_settled_at'),
    }


def format_loan(row, current_day: date | None = None, settings=None, *, staff: bool = False) -> dict:
    day = current_day or today()
    data = dict(row)
    status = data['status']
    due_date = data.get('due_date')
    overdue, days_overdue = _overdue_info(status, due_date, day)
    has_valid_due = False
    if due_date:
        try:
            date.fromisoformat(due_date)
            has_valid_due = True
        except ValueError:
            has_valid_due = False
    handover = staff or self_service(settings)
    payload = {
        'id': data['id'],
        'book_id': data['book_id'],
        'user_id': data['user_id'],
        'status': status,
        'reserved_at': data.get('reserved_at'),
        'pickup_by': data.get('hold_until') if status == 'reserved' and hold_days(settings) else None,
        # Only an automatic release keeps the deadline on a cancelled slip.
        'expired': status == 'cancelled' and bool(data.get('hold_until')),
        'checked_out_at': data.get('checked_out_at'),
        'due_date': due_date,
        'returned_at': data.get('returned_at'),
        'renewed': bool(data.get('renewed')),
        'overdue': overdue,
        'days_overdue': days_overdue,
        'fee': _loan_fee(data, days_overdue, settings),
        'can_checkout': status == 'reserved' and handover,
        'can_cancel': status == 'reserved',
        'can_renew': status == 'checked_out' and has_valid_due and not data.get('renewed') and not overdue,
        'can_return': status == 'checked_out' and handover,
    }
    if staff:
        payload['can_settle_fee'] = data.get('fee_status') == 'unpaid'
        payload['fee_note'] = data.get('fee_note')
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


def _pause_renewals(db, user_id, loans, current_day):
    """Overdue books and unpaid fees stop renewals too, so no screen offers one that would be refused."""
    renewable = [loan for loan in loans if loan['can_renew']]
    if renewable and borrowing_block(db, user_id, current_day):
        for loan in renewable:
            loan['can_renew'] = False


def _user_active_loans_map(db, book_ids: list[int], user_id: int | None, current_day: date, settings=None) -> dict[int, dict]:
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
            result[row['book_id']] = format_loan(row, current_day, settings)
    _pause_renewals(db, user_id, result.values(), current_day)
    return result


def build_book_circulation(
    db,
    book: dict,
    settings,
    user_id: int | None = None,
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
    user_loan = _user_active_loans_map(db, [book_id], user_id, current_day, settings).get(book_id)
    managed = is_book_locally_managed(db, book_id)
    total_copies, available = local_total, max(0, local_total - active)
    on_site = reads_on_site(book)
    return {
        'borrowable': not on_site,
        'read_on_site': on_site,
        'kind': 'books',
        'read_online_url': None,
        'total_copies': total_copies,
        'active_loans': active,
        'available': available,
        'user_loan': user_loan,
        'stock_source': 'local',
        'stock_default': not managed,
        'opac_available': None,
        'opac_total': None,
        'opac_checked_at': None,
    }


def _apply_circulation(books, settings, stocks, counts, own, managed_ids):
    enriched = []
    for book in books:
        item = dict(book)
        item.pop('availability_snapshot', None)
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
            managed = book_id in managed_ids
            total_copies, available = local_total, max(0, local_total - active)
            on_site = reads_on_site(item)
            item['circulation'] = {
                'borrowable': not on_site,
                'read_on_site': on_site,
                'kind': 'books',
                'read_online_url': None,
                'total_copies': total_copies,
                'active_loans': active,
                'available': available,
                'user_loan': own.get(book_id),
                'stock_source': 'local',
                'stock_default': not managed,
                'opac_available': None,
                'opac_total': None,
                'opac_checked_at': None,
            }
        enriched.append(item)
    return enriched


def attach_circulation(
    db,
    books: list[dict],
    settings,
    user_id: int | None = None,
) -> list[dict]:
    """Attach batch-fetched circulation availability to a list of catalog book dicts."""
    if not books:
        return books
    print_ids = list(dict.fromkeys(b['id'] for b in books if isinstance(b.get('id'), int) and b.get('kind', 'books') != 'digital'))
    current_day = today()
    default_copies = _default_copies(settings)
    stocks: dict[int, int] = {}
    counts: dict[int, int] = {}
    own: dict[int, dict] = {}
    managed_ids: set[int] = set()
    if print_ids:
        placeholders = ','.join('?' for _ in print_ids)
        id_params = tuple(print_ids)
        stock_cur = db.execute(
            f'SELECT book_id, total_copies FROM catalog_stock WHERE book_id IN ({placeholders})',
            id_params,
        )
        loan_cur = db.execute(
            f"SELECT book_id, COUNT(*) FILTER (WHERE status IN ('reserved','checked_out')) AS total "
            f"FROM catalog_loans WHERE book_id IN ({placeholders}) GROUP BY book_id",
            id_params,
        )
        own_cur = (
            db.execute(
                f"SELECT * FROM catalog_loans WHERE user_id=? AND book_id IN ({placeholders}) "
                "AND status IN ('reserved','checked_out') ORDER BY id DESC",
                (user_id, *print_ids),
            )
            if user_id
            else None
        )
        overrides = {row['book_id']: row['total_copies'] for row in stock_cur.fetchall()}
        managed_ids.update(overrides)
        stocks = {book_id: overrides.get(book_id, default_copies) for book_id in print_ids}
        for row in loan_cur.fetchall():
            managed_ids.add(row['book_id'])
            if row['total']:
                counts[row['book_id']] = row['total']
        if own_cur is not None:
            for row in own_cur.fetchall():
                if row['book_id'] not in own:
                    own[row['book_id']] = format_loan(row, current_day, settings)
            _pause_renewals(db, user_id, own.values(), current_day)
    return _apply_circulation(books, settings, stocks, counts, own, managed_ids)


def public_available_stock(db_factory, books, settings):
    """Read only managed print availability in this request (no patron data)."""
    ids = list(dict.fromkeys(book['id'] for book in books
                            if book.get('kind') == 'books' and isinstance(book.get('id'), int)
                            and not reads_on_site(book)))
    if not ids:
        return {}
    default = _default_copies(settings)
    available = {}

    def statement(predicate, bind):
        return (
            f"SELECT book_id, COALESCE(MAX(copies), {bind}) AS total_copies, SUM(active) AS active "
            "FROM (SELECT book_id, total_copies AS copies, 0 AS active FROM catalog_stock "
            f"WHERE book_id {predicate} UNION ALL SELECT book_id, NULL AS copies, "
            "COUNT(*) FILTER (WHERE status IN ('reserved','checked_out')) AS active "
            f"FROM catalog_loans WHERE book_id {predicate} GROUP BY book_id) AS managed "
            "GROUP BY book_id"
        )

    def collect(rows):
        for row in rows:
            total, active = int(row['total_copies']), int(row['active'])
            if total > active:
                available[row['book_id']] = (total, active)

    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'transaction'):
        # One statement observes both sources. Preserve BIGINT book identifiers.
        with store.transaction(batch_read=True) as pg:
            cursor = pg.execute(statement("= ANY(%s::bigint[])", "%s"), (default, ids, ids))
        collect(cursor.fetchall())
    else:
        # One checkout / projection refresh with a bounded number of SQLite binds.
        with db_factory() as db:
            for start in range(0, len(ids), 200):
                chunk = ids[start:start + 200]
                marks = ",".join("?" for _ in chunk)
                collect(db.execute(statement(f"IN ({marks})", "?"), (default, *chunk, *chunk)))
    return available


def attach_available_stock(books, settings, available):
    """Decorate a filtered page with the same observations that admitted its rows."""
    ids = {book['id'] for book in books}
    stocks = {key: available[key][0] for key in ids}
    counts = {key: available[key][1] for key in ids}
    return _apply_circulation(books, settings, stocks, counts, {}, ids)


def print_catalog_ids(books):
    return tuple(dict.fromkeys(
        b['id'] for b in books if isinstance(b.get('id'), int) and b.get('kind', 'books') != 'digital'
    ))


def _select_pg_inventory(pg, print_ids):
    ids = list(print_ids)
    stock = pg.execute('SELECT book_id, total_copies FROM catalog_stock WHERE book_id = ANY(%s)', (ids,))
    loans = pg.execute(
        "SELECT book_id, COUNT(*) FILTER (WHERE status IN ('reserved','checked_out')) AS total "
        "FROM catalog_loans WHERE book_id = ANY(%s) GROUP BY book_id",
        (ids,),
    )
    return stock, loans


def _attach_pg_inventory(books, settings, print_ids, rows, own):
    stock, loans = rows
    overrides = {row['book_id']: row['total_copies'] for row in stock}
    managed = set(overrides)
    default_copies = _default_copies(settings)
    stocks = {book_id: overrides.get(book_id, default_copies) for book_id in print_ids}
    counts = {}
    for row in loans:
        managed.add(row['book_id'])
        if row['total']:
            counts[row['book_id']] = row['total']
    return _apply_circulation(books, settings, stocks, counts, own, managed)


_inventory_lock = Lock()
_active_reads = {}
_pending_reads = {}


def read_catalog_revision_and_inventory(store, print_ids):
    """Batch callers queued behind an identical public read, never reuse its snapshot."""
    key = (store, tuple(print_ids))
    with _inventory_lock:
        batch = _pending_reads.get(key)
        leader = batch is None
        if leader:
            previous = _active_reads.get(key)
            batch = _pending_reads[key] = Future()
    if not leader:
        return batch.result()

    try:
        if previous is not None:
            # Bound extra latency on distant databases or a stalled checkout.
            wait([previous], timeout=0.005)
        # Seal the batch before PostgreSQL takes its snapshot. A request arriving
        # after a stock change must never join an already dispatched read.
        with _inventory_lock:
            _active_reads[key] = _pending_reads.pop(key)
        result = _read_public_inventory(store, key[1])
    except BaseException as exc:
        batch.set_exception(exc)
        raise
    else:
        batch.set_result(result)
        return result
    finally:
        with _inventory_lock:
            if _active_reads.get(key) is batch:
                del _active_reads[key]
            if _pending_reads.get(key) is batch:
                del _pending_reads[key]


def _read_public_inventory(store, print_ids):
    """One statement snapshot of revision and public inventory; callers validate current IDs."""
    ids = list(print_ids)
    with store.transaction(batch_read=True) as pg:
        current = pg.execute(
            """
            WITH managed AS (
              SELECT book_id, MAX(copies) AS total_copies, SUM(active) AS active
              FROM (
                SELECT book_id, total_copies AS copies, 0::bigint AS active
                FROM catalog_stock WHERE book_id = ANY(%s::bigint[])
                UNION ALL
                SELECT book_id, NULL AS copies,
                       COUNT(*) FILTER (WHERE status IN ('reserved','checked_out')) AS active
                FROM catalog_loans WHERE book_id = ANY(%s::bigint[]) GROUP BY book_id
              ) AS facts GROUP BY book_id
            )
            SELECT r.value AS revision, m.book_id, m.total_copies, m.active
            FROM catalog_revision AS r LEFT JOIN managed AS m ON TRUE WHERE r.id=1
            """,
            (ids, ids),
        )
    rows = current.fetchall()
    stock = []
    managed = []
    for row in rows:
        book_id = row['book_id']
        if book_id is not None:
            if row['total_copies'] is not None:
                stock.append({'book_id': book_id, 'total_copies': row['total_copies']})
            managed.append({'book_id': book_id, 'total': int(row['active'])})
    return rows[0]['revision'], (stock, managed)


def attach_prefetched_public_inventory(books, settings, print_ids, rows):
    return _attach_pg_inventory(books, settings, print_ids, rows, {})


def attach_circulation_from_factory(
    db_factory,
    books: list[dict],
    settings,
    user_id: int | None = None,
) -> list[dict]:
    """Attach circulation in a single pipelined round trip on PostgreSQL."""
    if not books:
        return books
    print_ids = print_catalog_ids(books)
    if not print_ids:
        return _apply_circulation(books, settings, {}, {}, {}, set())
    store = getattr(db_factory, '__self__', None)
    if getattr(store, 'postgres', False) and hasattr(store, 'transaction'):
        current_day = today()
        with store.transaction(batch_read=True) as pg:
            stock, loans = _select_pg_inventory(pg, print_ids)
            own_cur = (
                pg.execute(
                    "SELECT * FROM catalog_loans WHERE user_id = %s AND book_id = ANY(%s) "
                    "AND status IN ('reserved','checked_out') ORDER BY id DESC",
                    (user_id, list(print_ids)),
                )
                if user_id
                else None
            )
        rows = (stock.fetchall(), loans.fetchall())
        own = {}
        if own_cur is not None:
            for row in own_cur.fetchall():
                if row['book_id'] not in own:
                    own[row['book_id']] = format_loan(row, current_day, settings)
            if own:
                with db_factory() as db:
                    _pause_renewals(db, user_id, own.values(), current_day)
        return _attach_pg_inventory(books, settings, print_ids, rows, own)
    with db_factory() as db:
        return attach_circulation(db, books, settings, user_id)


def can_pay_online(unpaid: int) -> bool:
    """Whether the frozen fees of a reader can go through the payment gateway in one order."""
    return vnpay.configured() and unpaid >= vnpay.MIN_AMOUNT


def _block_message(overdue: int, unpaid: int) -> str | None:
    if overdue:
        return f'Bạn có {overdue} sách quá hạn chưa trả. Hãy trả sách trước khi mượn thêm hoặc gia hạn.'
    if unpaid:
        where = 'qua VNPAY hoặc tại quầy thư viện' if can_pay_online(unpaid) else 'tại quầy thư viện'
        return f'Bạn còn {format_vnd(unpaid)} phí trễ hạn chưa đóng. Hãy đóng phí {where} trước khi mượn thêm hoặc gia hạn.'
    return None


def borrowing_block(db, user_id: int, current_day: date) -> str | None:
    """Overdue books and unpaid late fees stop new loans and renewals until they are cleared."""
    overdue = unpaid = 0
    for row in db.execute(
        'SELECT status, due_date, fee_status, fee_amount FROM catalog_loans '
        "WHERE user_id=? AND (status='checked_out' OR fee_status='unpaid')",
        (user_id,),
    ).fetchall():
        overdue += _overdue_info(row['status'], row['due_date'], current_day)[0]
        unpaid += row['fee_amount'] if row['fee_status'] == 'unpaid' else 0
    return _block_message(overdue, unpaid)


def user_summary(db, user_id: int, settings) -> dict:
    current_day = today()
    rate = late_fee_rate(settings)
    rows = db.execute(
        'SELECT l.status, l.due_date, l.fee_status, l.fee_amount, b.title FROM catalog_loans l JOIN books b ON b.id=l.book_id WHERE l.user_id=? ORDER BY l.due_date',
        (user_id,),
    ).fetchall()
    upcoming = []
    reserved = checked_out = overdue = returned = cancelled = 0
    unpaid = accruing = 0
    for row in rows:
        st = row['status']
        if row['fee_status'] == 'unpaid':
            unpaid += row['fee_amount']
        if st == 'reserved':
            reserved += 1
        elif st == 'checked_out':
            checked_out += 1
            is_overdue, days = _overdue_info(st, row['due_date'], current_day)
            if is_overdue:
                overdue += 1
                accruing += late_fee(days, settings)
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
        'hold_days': hold_days(settings),
        'late_fee_per_day': rate,
        'late_fee_max': late_fee_max(settings),
        'unpaid_fees': unpaid,
        'accruing_fees': accruing,
        'borrow_block': _block_message(overdue, unpaid),
        'pay_online': can_pay_online(unpaid),
        'pay_online_min': vnpay.MIN_AMOUNT if vnpay.configured() else 0,
        'self_service': self_service(settings),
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
        clauses.append("l.status='checked_out' AND l.due_date IS NOT NULL AND l.due_date != '' AND l.due_date < ?")
        params.append(current_day.isoformat())
    elif status_filter == 'unpaid_fee':
        clauses.append("l.fee_status='unpaid'")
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
        # The book due soonest comes first, then books waiting at the desk, then history.
        "ORDER BY CASE l.status WHEN 'checked_out' THEN 0 WHEN 'reserved' THEN 1 ELSE 2 END, "
        "CASE WHEN l.status='checked_out' THEN l.due_date END, l.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    items = [format_loan(row, current_day, settings) for row in rows]
    _pause_renewals(db, user_id, items, current_day)
    return {
        'items': items,
        'total': total,
        'page': page,
        'page_size': page_size,
        'summary': user_summary(db, user_id, settings),
    }


def _fetch_book(db, book_id: int) -> dict | None:
    lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
    row = db.execute(
        'SELECT id, title, author, year, kind, description, source_url, checked_at, published FROM books WHERE id=?' + lock,
        (book_id,),
    ).fetchone()
    return dict(row) if row else None


def release_expired_holds(db, settings) -> int:
    """Cancel reservations nobody collected in time, so the copies can be borrowed again."""
    days = hold_days(settings)
    if not days:
        return 0
    current_day = today()
    # Slips made before this rule existed get a full period from the first time they are seen.
    db.execute(
        "UPDATE catalog_loans SET hold_until=? WHERE status='reserved' AND hold_until IS NULL",
        ((current_day + timedelta(days=days)).isoformat(),),
    )
    rows = db.execute(
        "SELECT id, book_id FROM catalog_loans WHERE status='reserved' AND hold_until<? ORDER BY id"
        + (' FOR UPDATE SKIP LOCKED' if getattr(db, 'postgres', False) else ''),
        (current_day.isoformat(),),
    ).fetchall()
    for row in rows:
        db.execute(
            "UPDATE catalog_loans SET status='cancelled', returned_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
            (row['id'],),
        )
        db.execute(
            'INSERT INTO audit(actor_id, action, target) VALUES (NULL, ?, ?)',
            ('circulation.hold.expired', f'loan:{row["id"]}:book:{row["book_id"]}'),
        )
    return len(rows)


def reserve_book(
    db,
    user_id: int,
    book_id: int,
    settings,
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
    if reads_on_site(book):
        raise HTTPException(422, {'code': 'read_on_site', 'message': READ_ON_SITE})
    release_expired_holds(db, settings)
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
    blocked = borrowing_block(db, user_id, today())
    if blocked:
        raise HTTPException(409, blocked)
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
    if active_copies >= local_total:
        raise HTTPException(409, 'Tài liệu này hiện đã hết bản giấy rỗi để đăng ký mượn.')

    # Persist the website allocation at first reservation.
    if not managed:
        db.execute(
            'INSERT INTO catalog_stock(book_id, total_copies) VALUES (?, ?) ON CONFLICT(book_id) DO NOTHING',
            (book_id, local_total),
        )

    days = hold_days(settings)
    loan_id = db.execute(
        "INSERT INTO catalog_loans(book_id, user_id, status, hold_until) VALUES (?, ?, 'reserved', ?) RETURNING id",
        (book_id, user_id, (today() + timedelta(days=days)).isoformat() if days else None),
    ).fetchone()[0]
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
        format_loan(row, settings=settings),
        build_book_circulation(db, book, settings, user_id),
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
        'WHERE l.id=?' + (' FOR UPDATE OF l' if getattr(db, 'postgres', False) else ''),
        (loan_id,),
    ).fetchone()
    if row is None or (not as_admin and row['user_id'] != actor_id):
        raise HTTPException(404, 'Không tìm thấy khoản mượn hoặc đăng ký này.')

    status = row['status']
    current_day = today()
    if action in ('checkout', 'return') and not as_admin and not self_service(settings):
        raise HTTPException(
            403,
            'Thủ thư xác nhận giao và nhận sách tại quầy. '
            f'Hãy mang {"sách" if action == "return" else "thẻ bạn đọc"} đến quầy và đọc mã phiếu #{loan_id}.',
        )
    if action == 'checkout':
        if status != 'reserved':
            raise HTTPException(409, 'Chỉ có thể nhận sách cho tài liệu đang ở trạng thái đã đăng ký.')
        blocked = borrowing_block(db, row['user_id'], current_day)
        if blocked:
            raise HTTPException(409, blocked)
        if hold_days(settings) and row['hold_until'] and row['hold_until'] < current_day.isoformat():
            raise HTTPException(409, 'Phiếu này đã quá hạn nhận sách. Bạn đọc cần đăng ký mượn lại.')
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
            "UPDATE catalog_loans SET status='cancelled', hold_until=NULL, returned_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
            (loan_id,),
        )
    elif action == 'renew':
        if status != 'checked_out':
            raise HTTPException(409, 'Hãy nhận sách trước khi thực hiện gia hạn.')
        if not row['due_date']:
            raise HTTPException(409, 'Khoản mượn chưa có ngày hẹn trả hợp lệ nên không thể gia hạn.')
        try:
            current_due = date.fromisoformat(row['due_date'])
        except ValueError:
            raise HTTPException(409, 'Khoản mượn chưa có ngày hẹn trả hợp lệ nên không thể gia hạn.') from None
        is_overdue, _ = _overdue_info(status, row['due_date'], current_day)
        if row['renewed'] or is_overdue:
            raise HTTPException(409, 'Khoản mượn đã gia hạn trước đó hoặc đã quá hạn nên không thể gia hạn thêm.')
        blocked = borrowing_block(db, row['user_id'], current_day)
        if blocked:
            raise HTTPException(409, blocked)
        new_due = (current_due + timedelta(days=_renew_days(settings))).isoformat()
        db.execute(
            'UPDATE catalog_loans SET due_date=?, renewed=TRUE WHERE id=?',
            (new_due, loan_id),
        )
    elif action == 'return':
        if status != 'checked_out':
            raise HTTPException(409, 'Chỉ có thể trả sách đang ở trạng thái đang mượn.')
        days = _overdue_info(status, row['due_date'], current_day)[1]
        fee = late_fee(days, settings)
        # Freeze the fee on the day the book comes back, so a later rate change cannot alter it.
        db.execute(
            "UPDATE catalog_loans SET status='returned', returned_at=strftime('%Y-%m-%dT%H:%M:%SZ','now'), "
            'fee_days=?, fee_amount=?, fee_status=? WHERE id=?',
            (days if fee else 0, fee, 'unpaid' if fee else 'none', loan_id),
        )
    else:
        raise HTTPException(422, 'Thao tác lưu thông không hợp lệ.')

    audit_action = f'circulation.admin.{action}' if as_admin else f'circulation.{action}'
    db.execute(
        'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
        (actor_id, audit_action, f'loan:{loan_id}:book:{row["book_id"]}'),
    )
    return _loan_result(db, loan_id, settings, current_day, staff=as_admin)


def _loan_result(db, loan_id: int, settings, current_day: date, *, staff: bool) -> tuple[dict, dict, dict]:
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
    loan = format_loan(updated, current_day, settings, staff=staff)
    if not staff:
        _pause_renewals(db, updated['user_id'], [loan], current_day)
    return (
        loan,
        build_book_circulation(db, book, settings, updated['user_id']),
        user_summary(db, updated['user_id'], settings),
    )


def settle_fee(db, actor_id: int, loan_id: int, outcome: str, note: str, settings) -> tuple[dict, dict, dict]:
    """Record that the desk collected or waived the late fee of a returned loan."""
    row = db.execute(
        'SELECT fee_status, fee_amount FROM catalog_loans WHERE id=?'
        + (' FOR UPDATE' if getattr(db, 'postgres', False) else ''),
        (loan_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, 'Không tìm thấy khoản mượn hoặc đăng ký này.')
    if row['fee_status'] != 'unpaid':
        raise HTTPException(
            409,
            'Khoản phí này đã được xử lý trước đó.' if row['fee_status'] in ('paid', 'waived')
            else 'Khoản mượn này không có phí trễ hạn cần thu. Phí được chốt khi thủ thư nhận lại sách.',
        )
    db.execute(
        "UPDATE catalog_loans SET fee_status=?, fee_settled_at=strftime('%Y-%m-%dT%H:%M:%SZ','now'), fee_note=? WHERE id=?",
        (outcome, note or None, loan_id),
    )
    db.execute(
        'INSERT INTO audit(actor_id, action, target) VALUES (?, ?, ?)',
        (actor_id, f'circulation.fee.{outcome}', f'loan:{loan_id}:amount:{row["fee_amount"]}'),
    )
    return _loan_result(db, loan_id, settings, today(), staff=True)


def _admin_loans_filter_sql(db, *, q: str = '', status_filter: str = 'all', current_day=None):
    current_day = current_day or today()
    clauses = []
    params: list = []
    if status_filter == 'active':
        clauses.append("l.status IN ('reserved','checked_out')")
    elif status_filter == 'overdue':
        clauses.append("l.status='checked_out' AND l.due_date IS NOT NULL AND l.due_date != '' AND l.due_date < ?")
        params.append(current_day.isoformat())
    elif status_filter == 'unpaid_fee':
        clauses.append("l.fee_status='unpaid'")
    elif status_filter in ALL_STATUSES:
        clauses.append('l.status=?')
        params.append(status_filter)

    needle = q.strip()
    # The desk types the slip code the reader reads out; a bare number may also be part of a title.
    slip = _SLIP_CODE.fullmatch(needle)
    if slip and needle.startswith('#'):
        clauses.append('l.id=?')
        params.append(int(slip[1]))
    elif needle:
        if getattr(db, 'postgres', False):
            match, values = containing(needle, ("b.title || ' ' || b.author || ' ' || u.name || ' ' || u.email",), postgres=True)
            params.extend(values)
        else:
            db.create_function('casefold', 1, str.casefold, deterministic=True)
            match = "instr(casefold(b.title || ' ' || b.author || ' ' || u.name || ' ' || u.email), ?) > 0"
            params.append(needle.casefold())
        if slip:
            match = f'({match} OR l.id=?)'
            params.append(int(slip[1]))
        clauses.append(match)

    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return where, params


def export_admin_loans(
    db,
    settings,
    *,
    q: str = '',
    status_filter: str = 'all',
    limit: int = 10000,
) -> list[dict]:
    current_day = today()
    where, params = _admin_loans_filter_sql(db, q=q, status_filter=status_filter, current_day=current_day)
    rows = db.execute(
        'SELECT l.*, b.title, b.author, b.year, b.kind, b.source_url, b.checked_at, '
        'u.name AS reader_name, u.email AS reader_email '
        'FROM catalog_loans l '
        'JOIN books b ON b.id=l.book_id '
        f'JOIN users u ON u.id=l.user_id{where} '
        'ORDER BY l.id DESC LIMIT ?',
        (*params, limit),
    ).fetchall()
    return [format_loan(row, current_day, settings, staff=True) for row in rows]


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
    where, params = _admin_loans_filter_sql(db, q=q, status_filter=status_filter, current_day=current_day)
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
        # Slips to hand over come first, then books out by due date, then finished loans.
        "ORDER BY CASE l.status WHEN 'reserved' THEN 0 WHEN 'checked_out' THEN 1 ELSE 2 END, "
        "CASE WHEN l.status='checked_out' THEN l.due_date END, l.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    # Only open loans need date validation. Keep the same parsing as format_loan
    # for legacy dates, without transferring one row per completed transaction.
    summary_rows = db.execute(
        "SELECT status, CASE WHEN status='checked_out' THEN due_date END AS due_date, "
        "COUNT(*) AS amount FROM catalog_loans GROUP BY 1, 2"
    ).fetchall()
    counts = {'reserved': 0, 'checked_out': 0, 'overdue': 0, 'returned': 0, 'cancelled': 0}
    for row in summary_rows:
        st = row['status']
        if st in counts:
            counts[st] += row['amount']
        if st == 'checked_out' and _overdue_info(st, row['due_date'], current_day)[0]:
            counts['overdue'] += row['amount']
    counts['active'] = counts['reserved'] + counts['checked_out']
    fees = {status: {'count': 0, 'amount': 0} for status in ('unpaid', 'paid', 'waived')}
    for row in db.execute(
        "SELECT fee_status, COUNT(*) AS loans, SUM(fee_amount) AS amount FROM catalog_loans WHERE fee_status<>'none' GROUP BY fee_status"
    ).fetchall():
        fees[row['fee_status']] = {'count': row['loans'], 'amount': int(row['amount'])}
    online = db.execute(
        "SELECT count(*) AS total, count(CASE WHEN status='review' THEN 1 END) AS review FROM fee_payments"
    ).fetchone()
    book_ids = list({row['book_id'] for row in rows})
    stocks = _stock_map(db, book_ids, _default_copies(settings))
    active_map = _active_counts(db, book_ids)
    items = []
    for row in rows:
        item = format_loan(row, current_day, settings, staff=True)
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
        'fees': {
            **fees,
            'late_fee_per_day': late_fee_rate(settings),
            # Shown once the gateway is set up, and kept visible while old attempts exist.
            'online': {'total': online['total'], 'review': online['review']} if vnpay.configured() or online['total'] else None,
        },
        'hold_days': hold_days(settings),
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
        **build_book_circulation(db, book, settings),
    }
