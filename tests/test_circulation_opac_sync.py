"""Tests for website stock with legacy OPAC configuration."""

import httpx
import pytest
from app.main import create_app
from app.services import opac_availability as opac_service
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'opac-sync-test-password-123'


def _register(client, email, name='Bạn đọc OPAC'):
    res = client.post('/api/auth/register', json={'email': email, 'name': name, 'password': PASSWORD})
    assert res.status_code == 201, res.text
    return res.json()['user']


@pytest.fixture
def opac_sync_env(tmp_path, monkeypatch):
    opac_service._cache.clear()
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('ENABLE_CIRCULATION', 'true')
    monkeypatch.setenv('ENABLE_CIRCULATION_OPAC_SYNC', 'true')
    monkeypatch.setattr(opac_service.network, '_public_ip', lambda _: '93.184.216.34')
    monkeypatch.setattr(opac_service.network, 'wait_for_turn', lambda **kwargs: None)

    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        with client.app.state.db() as db:
            b1 = save_book(db, BookInput(
                title='Giáo trình lập trình python',
                author='Trần Đăng Hưng',
                year='2024',
                kind='books',
                subjects='Python; Lập trình',
                description='Dạng tài liệu: Sách truyền thống\nNội dung cơ bản về Python.',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=8811',
                checked_at=today(),
                published=True,
            ))
            b_empty = save_book(db, BookInput(
                title='Giáo trình cơ học kết cấu',
                author='Lê Văn B',
                year='2023',
                kind='books',
                subjects='Cơ học kết cấu',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=8812',
                checked_at=today(),
                published=True,
            ))
            b_digital = save_book(db, BookInput(
                title='Tài liệu số trí tuệ nhân tạo',
                author='Nguyễn Thị C',
                year='2024',
                kind='digital',
                subjects='AI',
                description='Tài liệu điện tử',
                source_url='https://thuvienso.ut.edu.vn/items/9001',
                checked_at=today(),
                published=True,
            ))
        yield app, client, {'python': b1, 'empty': b_empty, 'digital': b_digital}
    opac_service._cache.clear()


def test_testing_mode_disables_opac_sync_by_default(tmp_path, monkeypatch):
    opac_service._cache.clear()
    monkeypatch.delenv('ENABLE_CIRCULATION_OPAC_SYNC', raising=False)
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setattr(opac_service.network, '_client', lambda: pytest.fail('unexpected live OPAC call in testing mode'))

    app = create_app(tmp_path, testing=True)
    assert app.state.settings.circulation_opac_sync is False
    with TestClient(app, headers=HEADERS) as client:
        with client.app.state.db() as db:
            book = save_book(db, BookInput(
                title='Sách kiểm thử ngoại tuyến',
                author='Tác giả',
                year='2024',
                kind='books',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=7001',
                checked_at=today(),
                published=True,
            ))
        detail = client.get(f"/api/catalog/{book['id']}").json()
        assert detail['circulation']['stock_source'] == 'local'
        assert detail['circulation']['available'] == 3
        assert detail['circulation']['total_copies'] == 3


def test_website_only_even_with_old_config(opac_sync_env, monkeypatch):
    app, client, books = opac_sync_env
    assert not app.state.settings.circulation_opac_sync
    monkeypatch.setattr(opac_service.network, '_client', lambda: pytest.fail('Unexpected network'))
    assert client.get('/api/catalog?q=noMatchXYZ').json()['items'] == []
    assert client.get('/api/catalog?q=python&source=opac').status_code == 422
    reply = client.post('/api/chat', json={'message': 'Tóm tắt nội dung tài liệu "Giáo trình lập trình python"'}).json()
    assert len(reply['books']) == 1
    circ = reply['books'][0]['circulation']
    assert circ['stock_source'] == 'local' and circ['stock_default']
    assert client.get(f"/api/catalog/{books['python']['id']}").json()['circulation']['stock_default']
    with app.state.db() as db:
        from app.services.circulation import attach_circulation
        book = dict(books['python'], availability_snapshot={'available': 8, 'total': 9})
        item = attach_circulation(db, [book], app.state.settings)[0]
        assert 'availability_snapshot' not in item
        assert item['circulation']['available'] == 3


def test_reservations_use_website_stock_only(opac_sync_env, monkeypatch):
    app, client, books = opac_sync_env
    monkeypatch.setattr(opac_service.network, '_client', lambda: pytest.fail('Unexpected network'))
    with app.state.db() as db:
        for key, total in [('python', 2), ('empty', 0)]:
            db.execute('INSERT INTO catalog_stock(book_id,total_copies) VALUES (?,?)', (books[key]['id'], total))
    _register(client, 'reader-opac-1@example.test', 'Bạn đọc 1')

    zero_res = client.post(f"/api/circulation/books/{books['empty']['id']}/reserve")
    assert zero_res.status_code == 409
    assert 'OPAC' not in zero_res.json()['detail']
    ok_res = client.post(f"/api/circulation/books/{books['python']['id']}/reserve")
    assert ok_res.status_code == 201, ok_res.text
    payload = ok_res.json()
    assert payload['circulation']['stock_source'] == 'local'
    assert payload['circulation']['available'] == 1
    assert payload['circulation']['total_copies'] == 2
    assert payload['circulation']['opac_checked_at'] is None

    # Chat book summary, chat availability check, book detail, circulation status, and catalog all use local DB only.
    chat_summary = client.post('/api/chat', json={'message': 'Tóm tắt nội dung tài liệu "Giáo trình lập trình python"'}).json()
    assert chat_summary['books'][0]['circulation']['stock_source'] == 'local'
    assert chat_summary['books'][0]['circulation']['available'] == 1
    assert chat_summary['books'][0]['circulation']['total_copies'] == 2

    chat_avail = client.post('/api/chat', json={'message': 'Kiểm tra tình trạng mượn của "Giáo trình lập trình python"'}).json()
    assert '1/2 bản' in chat_avail['answer']
    assert chat_avail['books'][0]['circulation']['stock_source'] == 'local'

    detail = client.get(f"/api/catalog/{books['python']['id']}").json()
    assert detail['circulation']['stock_source'] == 'local'
    assert detail['circulation']['available'] == 1
    assert detail['circulation']['total_copies'] == 2

    status = client.get(f"/api/circulation/books/{books['python']['id']}").json()
    assert status['stock_source'] == 'local'
    assert status['available'] == 1
    assert status['total_copies'] == 2

    # Cancelling restores local DB stock to 2/2 and still never scrapes OPAC again.
    loan_id = payload['loan']['id']
    cancel_res = client.post(f'/api/circulation/loans/{loan_id}/cancel')
    assert cancel_res.status_code == 200
    assert cancel_res.json()['circulation']['stock_source'] == 'local'
    assert cancel_res.json()['circulation']['available'] == 2
    assert cancel_res.json()['circulation']['total_copies'] == 2

    chat_after_cancel = client.post('/api/chat', json={'message': 'Tóm tắt nội dung tài liệu "Giáo trình lập trình python"'}).json()
    assert chat_after_cancel['books'][0]['circulation']['stock_source'] == 'local'
    assert chat_after_cancel['books'][0]['circulation']['available'] == 2
    assert chat_after_cancel['books'][0]['circulation']['total_copies'] == 2
