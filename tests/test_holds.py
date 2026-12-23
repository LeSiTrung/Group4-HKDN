"""Reservations that nobody collects free the copy again; the fee ceiling is optional."""

import sqlite3
from datetime import date

import pytest
from app.config import Settings
from app.database.connection import Store
from app.services.circulation import release_expired_holds
from test_late_fees import HEADERS, _borrow, desk  # noqa: F401


def _sweep(app):
    with app.state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        return release_expired_holds(db, app.state.settings)


def test_uncollected_reservation_is_released_after_its_last_day(desk):  # noqa: F811
    app, reader, staff, books, clock = desk
    with app.state.db() as db:
        db.execute('INSERT INTO catalog_stock(book_id,total_copies) VALUES (?,1)', (books[0],))
    loan = reader.post(f'/api/circulation/books/{books[0]}/reserve').json()['loan']
    assert loan['pickup_by'] == '2026-12-04' and loan['expired'] is False

    # The deadline day itself still counts.
    clock['day'] = date(2026, 12, 4)
    assert _sweep(app) == 0
    assert reader.get(f'/api/circulation/books/{books[0]}').json()['available'] == 0

    clock['day'] = date(2026, 12, 5)
    late = staff.post(f"/api/admin/circulation/loans/{loan['id']}/checkout")
    assert late.status_code == 409 and 'quá hạn nhận sách' in late.json()['detail']
    assert _sweep(app) == 1 and _sweep(app) == 0
    assert reader.get(f'/api/circulation/books/{books[0]}').json()['available'] == 1
    mine = reader.get('/api/circulation/loans', params={'status': 'history'}).json()
    assert mine['items'][0]['status'] == 'cancelled' and mine['items'][0]['expired'] is True
    assert mine['items'][0]['fee'] is None and mine['summary']['active'] == 0
    with app.state.db() as db:
        row = db.execute("SELECT actor_id,target FROM audit WHERE action='circulation.hold.expired'").fetchone()
    assert tuple(row) == (None, f"loan:{loan['id']}:book:{books[0]}")


def test_next_reader_gets_the_copy_without_waiting_for_the_hourly_sweep(desk):  # noqa: F811
    app, reader, staff, books, clock = desk
    with app.state.db() as db:
        db.execute('INSERT INTO catalog_stock(book_id,total_copies) VALUES (?,1)', (books[0],))
    assert reader.post(f'/api/circulation/books/{books[0]}/reserve').status_code == 201
    assert staff.post(f'/api/circulation/books/{books[0]}/reserve').status_code == 409
    clock['day'] = date(2026, 12, 5)
    assert staff.post(f'/api/circulation/books/{books[0]}/reserve').status_code == 201
    # The first reader may line up again, but the only copy is now taken.
    assert reader.post(f'/api/circulation/books/{books[0]}/reserve').status_code == 409


def test_cancelled_and_collected_slips_are_never_marked_expired(desk):  # noqa: F811
    app, reader, staff, books, clock = desk
    cancelled = reader.post(f'/api/circulation/books/{books[0]}/reserve').json()['loan']
    reader.post(f"/api/circulation/loans/{cancelled['id']}/cancel")
    collected = _borrow(reader, staff, books[1])
    assert collected['pickup_by'] is None
    clock['day'] = date(2026, 12, 10)
    assert _sweep(app) == 0
    items = reader.get('/api/circulation/loans', params={'status': 'all'}).json()['items']
    assert {item['id']: (item['status'], item['expired']) for item in items} == {
        cancelled['id']: ('cancelled', False), collected['id']: ('checked_out', False),
    }


def test_older_slips_get_a_full_period_and_zero_turns_the_rule_off(desk):  # noqa: F811
    app, reader, _, books, clock = desk
    app.state.settings.circulation_hold_days = 0
    loan = reader.post(f'/api/circulation/books/{books[0]}/reserve').json()['loan']
    assert loan['pickup_by'] is None
    clock['day'] = date(2026, 12, 20)
    assert _sweep(app) == 0

    app.state.settings.circulation_hold_days = 3
    assert _sweep(app) == 0
    listed = reader.get('/api/circulation/loans').json()
    assert listed['items'][0]['pickup_by'] == '2026-12-23' and listed['summary']['hold_days'] == 3


def test_fee_ceiling_limits_growing_and_final_fees(desk):  # noqa: F811
    app, reader, staff, books, clock = desk
    app.state.settings.circulation_late_fee_max = 5000
    loan = _borrow(reader, staff, books[0])
    clock['day'] = date(2026, 12, 18)
    assert reader.get('/api/circulation/loans').json()['items'][0]['fee']['amount'] == 3000
    clock['day'] = date(2027, 1, 30)
    mine = reader.get('/api/circulation/loans').json()
    assert mine['items'][0]['fee']['amount'] == mine['summary']['accruing_fees'] == mine['summary']['late_fee_max'] == 5000
    returned = staff.post(f"/api/admin/circulation/loans/{loan['id']}/return").json()['loan']
    assert returned['fee']['amount'] == 5000 and returned['fee']['days'] == 46


@pytest.mark.parametrize(('raw', 'expected'), [('', (3, 0)), ('0', (0, 0)), ('99', (30, 99)), ('x', (3, 0))])
def test_limits_come_from_the_environment(monkeypatch, tmp_path, raw, expected):
    monkeypatch.setenv('CIRCULATION_HOLD_DAYS', raw)
    monkeypatch.setenv('CIRCULATION_LATE_FEE_MAX', raw)
    settings = Settings.load(tmp_path)
    assert (settings.circulation_hold_days, settings.circulation_late_fee_max) == expected


@pytest.mark.own_database
def test_existing_sqlite_database_gains_the_pickup_column(tmp_path):
    path = tmp_path / 'library.sqlite3'
    Store(path)
    with sqlite3.connect(path) as db:
        db.execute('ALTER TABLE catalog_loans DROP COLUMN hold_until')
        db.execute('DROP TABLE password_resets')
    with Store(path).connect() as db:
        assert 'hold_until' in {row[1] for row in db.execute('PRAGMA table_info(catalog_loans)')}
        assert db.execute('SELECT count(*) FROM password_resets').fetchone()[0] == 0
