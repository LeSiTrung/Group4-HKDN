"""The sample data for the defence resets itself and never touches another account."""

import os
from uuid import uuid4

import httpx
import psycopg
import pytest
from app.database.connection import Store
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from scripts import demo_data
from scripts.migrate_to_postgres import migrate

SECRET = 'uth-demo-654321'


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app), app.state.db() as db:
        titles = [*demo_data.STOCK, *(title for title, _, _ in demo_data.SHELF), 'Quản trị logistics']
        titles += [f'Sách tham khảo số {number}' for number in range(12)]
        for number, title in enumerate(dict.fromkeys(titles)):
            save_book(db, BookInput(
                title=title, author='Tác giả', year='2020', kind='books', description='Dạng tài liệu: Sách truyền thống',
                source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={4000 + number}',
                checked_at=today(), published=True))
        db.execute("INSERT INTO users(email,name,password_hash) VALUES ('that@example.test','Bạn đọc thật','x')")
        db.execute("INSERT INTO catalog_loans(book_id,user_id,status) VALUES (1,(SELECT id FROM users WHERE email='that@example.test'),'reserved')")
        db.execute("INSERT INTO staff_tasks(title,deadline) VALUES ('Việc thật','2030-01-01')")
    return tmp_path


def snapshot(folder):
    with Store(folder / 'library.sqlite3').connect() as db:
        return {
            'users': [tuple(row) for row in db.execute('SELECT email,role FROM users ORDER BY email')],
            'loans': sorted(tuple(row) for row in db.execute(
                'SELECT u.email,l.status,l.renewed,l.fee_days,l.fee_amount,l.fee_status FROM catalog_loans l JOIN users u ON u.id=l.user_id')),
            'messages': db.execute('SELECT count(*) FROM messages').fetchone()[0],
            'days': db.execute("SELECT count(DISTINCT substr(created_at,1,10)) FROM messages WHERE role='assistant'").fetchone()[0],
            'future': db.execute("SELECT count(*) FROM messages WHERE created_at>strftime('%Y-%m-%dT%H:%M:%SZ','now')").fetchone()[0],
            'ratings': sorted(row[0] for row in db.execute('SELECT rating FROM feedback')),
            'tasks': sorted(row[0] for row in db.execute('SELECT title FROM staff_tasks')),
            'order': db.execute(
                'SELECT count(*) FROM catalog_loans WHERE checked_out_at<reserved_at OR returned_at<checked_out_at').fetchone()[0],
        }


def test_sample_data_covers_every_state_and_resets_to_the_same_start(folder):
    created = demo_data.seed_local(folder, SECRET)
    first = snapshot(folder)
    assert {fee for *_, fee in first['loans']} == {'none', 'unpaid', 'paid', 'waived'}
    assert ('quocbinh@junndung.tech', 'returned', 0, 12, 12000, 'unpaid') in first['loans']
    assert {status for _, status, *_ in first['loans']} == {'reserved', 'checked_out', 'returned', 'cancelled'}
    assert first['days'] >= 6
    assert first['future'] == first['order'] == 0
    assert first['ratings'][0] == -1 and first['ratings'][-1] == 1
    assert created['messages'] == first['messages'] // 2

    with TestClient(create_app(folder, testing=True), headers=demo_data.HEADERS) as client:
        login = client.post('/api/auth/login', json={'email': 'thuha@junndung.tech', 'password': SECRET})
        assert login.status_code == 200, login.text
        assert client.post(f"/api/admin/circulation/loans/{created['pickup']}/checkout").status_code == 200
    assert snapshot(folder) != first
    demo_data.seed_local(folder, SECRET)
    assert snapshot(folder) == first


def test_other_accounts_keep_their_loans_and_tasks(folder):
    demo_data.seed_local(folder, SECRET)
    after = snapshot(folder)
    assert ('that@example.test', 'reader') in after['users']
    assert ('that@example.test', 'reserved', 0, 0, 0, 'none') in after['loans']
    assert 'Việc thật' in after['tasks']


def test_the_password_is_kept_between_runs(tmp_path):
    card = tmp_path / 'tai-khoan.txt'
    secret = demo_data.password(card)
    demo_data.write_accounts(card, secret, 'http://127.0.0.1:18091', {'pickup': 16, 'overdue': 19})
    assert demo_data.password(card) == secret and '#16' in card.read_text(encoding='utf-8')
    assert len(secret) >= 12


def test_the_public_run_keeps_a_secure_session_over_plain_http():
    seen = []

    def site(request):
        seen.append(request.headers.get('cookie'))
        return httpx.Response(200, headers={'Set-Cookie': 'uth_session=abc; HttpOnly; Secure; SameSite=Strict; Path=/'} if len(seen) == 1 else {})

    client = demo_data.site_client('https://junndung.tech', transport=httpx.MockTransport(site))
    client.post('/api/auth/login', json={})
    client.get('/api/auth/me')
    assert seen == [None, 'uth_session=abc']


def test_an_address_that_belongs_to_somebody_else_stops_the_run(folder):
    with Store(folder / 'library.sqlite3').connect() as db:
        db.execute("INSERT INTO users(email,name,password_hash) VALUES ('minhan@junndung.tech','Người khác','x')")
    with pytest.raises(SystemExit, match='thuộc về người khác'):
        demo_data.seed_local(folder, SECRET)
    assert ('minhan@junndung.tech', 'reader') in snapshot(folder)['users']


@pytest.mark.skipif(not os.getenv('UTH_TEST_PG'), reason='Requires disposable PostgreSQL via UTH_TEST_PG')
def test_the_public_site_keeps_only_readers_and_everything_else(folder):
    name = 'demo_data_' + uuid4().hex
    with psycopg.connect(os.environ['UTH_TEST_PG'], autocommit=True) as admin:
        admin.execute('CREATE DATABASE ' + name)
        try:
            dsn = make_conninfo(os.environ['UTH_TEST_PG'], dbname=name)
            migrate(dsn, sqlite_path=folder / 'library.sqlite3')
            app = create_app(folder / 'public', testing=True, postgres_url=dsn)
            with TestClient(app, headers=demo_data.HEADERS):
                connect = app.state.db
                with connect() as db:
                    before = demo_data._others(db)
                for _ in range(2):
                    demo_data.seed_demo(connect, lambda: TestClient(app, headers=demo_data.HEADERS), app.state.settings, SECRET, public=True)
                    # The live presentation borrows one more book, which writes the default copy count down.
                    reader, rows = TestClient(app, headers=demo_data.HEADERS), 'SELECT count(*) FROM catalog_stock'
                    with connect() as db:
                        book = db.execute("SELECT id FROM books WHERE title='Sách tham khảo số 11'").fetchone()[0]
                        stock = db.execute(rows).fetchone()[0]
                    reader.post('/api/auth/login', json={'email': 'minhan@junndung.tech', 'password': SECRET})
                    assert reader.post(f'/api/circulation/books/{book}/reserve').status_code == 201
                    with connect() as db:
                        assert db.execute(rows).fetchone()[0] == stock + 1
                        assert demo_data._others(db) == before
                with connect() as db:
                    assert demo_data._others(db) == before
                    roles = {row[0]: row[1] for row in db.execute("SELECT email,role FROM users WHERE email LIKE '%@junndung.tech'")}
                    assert set(roles.values()) == {'reader'} and len(roles) == 3
                    unpaid = db.execute("SELECT fee_amount FROM catalog_loans WHERE fee_status='unpaid'").fetchall()
                    assert [row[0] for row in unpaid] == [12000]
                    assert db.execute("SELECT count(*) FROM staff_tasks").fetchone()[0] == 1
                    demo_data.clear(db)
                with connect() as db:
                    assert db.execute('SELECT count(*) FROM catalog_stock').fetchone()[0] == before['stock']
                    assert demo_data._others(db) == before
                    assert db.execute("SELECT count(*) FROM users WHERE email LIKE '%@junndung.tech'").fetchone()[0] == 0
        finally:
            admin.execute('DROP DATABASE ' + name + ' WITH (FORCE)')
