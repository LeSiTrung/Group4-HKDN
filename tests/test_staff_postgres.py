"""PostgreSQL compares text and isolates writers its own way: what staff search for, and two of them at work at once."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from app.api import admin
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def staff(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={
            'name': 'Đặng Thu Hà', 'email': 'Thu.Ha@example.test', 'password': 'Synthetic-password-123'}).status_code == 201
        with app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
            user = db.execute('SELECT id FROM users').fetchone()[0]
            book = db.execute("SELECT min(id) FROM books").fetchone()[0]
            db.execute("UPDATE books SET title='Quản lý Cảng biển' WHERE id=?", (book,))
            talk = db.execute("INSERT INTO conversations(user_id,title) VALUES (?,'x') RETURNING id", (user,)).fetchone()[0]
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user',?)", (talk, 'Thư viện có Phòng Họp nhóm không?'))
            db.execute("INSERT INTO messages(conversation_id,role,content,status,mode) VALUES (?,'assistant','Mình chưa rõ.','not_found','faq')", (talk,))
            db.execute("INSERT INTO knowledge(title,question,answer,category,source_url,source_title,checked_at,status,published) VALUES "
                       "(?,?,?,'service','https://example.test/','LIC','2026-01-01','verified',TRUE)",
                       ('Gửi Xe Đạp', 'Để xe đạp ở đâu?', 'Ở bãi xe 100%_mới.'))
            db.execute("INSERT INTO catalog_loans(user_id,book_id,status) VALUES (?,?,'reserved')", (user, book))
            db.execute("INSERT INTO audit(actor_id,action,target) VALUES (?,'schedule.create','Lịch Nghỉ Tết')", (user,))
        yield client


@pytest.mark.parametrize('path, words', [
    ('/api/admin/users', ('dang thu ha', 'ĐẶNG', 'thu hà', 'thu.ha@example', 'THU.HA')),
    ('/api/admin/knowledge', ('gui xe dap', 'gửi xe', 'XE ĐẠP', 'bãi xe', '100%_mới')),
    ('/api/admin/gaps', ('phong hop', 'Phòng họp', 'chua ro')),
    ('/api/admin/circulation/loans', ('cang bien', 'quản lý cảng', 'dang thu')),
    ('/api/admin/audit', ('lich nghi', 'SCHEDULE.CREATE', 'nghỉ tết')),
])
def test_a_list_is_found_in_small_letters_and_without_accents(staff, path, words):
    for word in words:
        reply = staff.get(path, params={'q': word, 'page': 1})
        assert reply.status_code == 200 and reply.json()['total'] == 1, (word, reply.text[:300])
    for other in ('khong co gi nhu vay', '%', '_zz_'):
        assert staff.get(path, params={'q': other, 'page': 1}).json()['total'] == (path.endswith('knowledge') and other == '%'), other


def test_two_librarians_importing_the_same_file_add_it_once(staff, monkeypatch):
    entry = {'title': 'Phòng học nhóm', 'question': 'Đặt phòng học nhóm thế nào?', 'answer': 'Đăng ký tại quầy.', 'category': 'service',
             'source_url': 'https://example.test/rooms', 'source_title': 'LIC', 'checked_at': '2026-01-01', 'status': 'needs_confirmation'}
    assert staff.post('/api/admin/users', json={
        'name': 'Thủ thư', 'email': 'other@example.test', 'password': 'Synthetic-password-123', 'role': 'librarian'}).status_code == 201
    other = TestClient(staff.app, headers={'X-Requested-With': 'LibraryAssistant'})
    assert other.post('/api/auth/login', json={'email': 'other@example.test', 'password': 'Synthetic-password-123'}).status_code == 200
    together, insert = Barrier(2), admin.insert_knowledge

    def slowly(*args):
        time.sleep(0.3)  # long enough for the other import to look for duplicates
        return insert(*args)

    monkeypatch.setattr(admin, 'insert_knowledge', slowly)

    def send(client):
        together.wait(timeout=5)
        return client.post('/api/admin/knowledge/import', json={'items': [entry] * 30, 'skip_duplicates': True}).json()['imported']

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(send, (staff, other))) == [0, 1]
