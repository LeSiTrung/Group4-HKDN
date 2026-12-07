"""Tests for on-demand OPAC live availability synchronization with circulation stock."""

import httpx
import pytest
from app.main import create_app
from app.services import opac_availability as opac_service
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PASSWORD = 'opac-sync-test-password-123'


def _opac_html(count: str, identifier: str) -> str:
    return (
        f'<input id="hidItemID" value="{identifier}">'
        '<div class="TabbedPanelsContent">'
        '<li><span>Dạng tài liệu:</span>Sách truyền thống</li>'
        f'<p>Số bản tài liệu rỗi:</p><span>{count}</span>'
        '</div>'
    )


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


def test_chat_detail_and_catalog_sync_live_opac_with_cache(opac_sync_env, monkeypatch):
    _app, client, books = opac_sync_env
    calls = []

    def handler(request):
        item_id = request.url.params['intItemId']
        calls.append(item_id)
        return httpx.Response(200, text=_opac_html('2 / 5', item_id), headers={'content-type': 'text/html'})

    monkeypatch.setattr(
        opac_service.network,
        '_client',
        lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False),
    )

    reply = client.post('/api/chat', json={'message': 'Tóm tắt nội dung tài liệu "Giáo trình lập trình python"'}).json()
    assert len(reply['books']) == 1
    circ = reply['books'][0]['circulation']
    assert circ['stock_source'] == 'opac'
    assert circ['available'] == 2
    assert circ['total_copies'] == 5
    assert circ['opac_available'] == 2
    assert circ['opac_total'] == 5
    assert circ['opac_checked_at']
    assert calls == ['8811']

    # Book detail and catalog search reuse the warm cache without hitting OPAC again.
    detail = client.get(f"/api/catalog/{books['python']['id']}").json()
    assert detail['circulation']['stock_source'] == 'opac'
    assert detail['circulation']['available'] == 2
    assert detail['circulation']['total_copies'] == 5

    listing = client.get('/api/catalog', params={'q': 'python', 'source': 'local'}).json()
    py_item = next(item for item in listing['items'] if item['id'] == books['python']['id'])
    assert py_item['circulation']['stock_source'] == 'opac'
    assert py_item['circulation']['available'] == 2
    assert py_item['circulation']['total_copies'] == 5
    assert calls == ['8811']

    # Digital items never call OPAC.
    dig_detail = client.get(f"/api/catalog/{books['digital']['id']}").json()
    assert dig_detail['circulation']['borrowable'] is False
    assert dig_detail['circulation']['stock_source'] == 'local'
    assert calls == ['8811']


def test_reservation_hands_off_book_to_local_db_and_stops_scraping_opac(opac_sync_env, monkeypatch):
    app, client, books = opac_sync_env
    opac_calls = []

    def handler(request):
        item_id = request.url.params['intItemId']
        opac_calls.append(item_id)
        count = '2 / 5' if item_id == '8811' else '0 / 3'
        return httpx.Response(200, text=_opac_html(count, item_id), headers={'content-type': 'text/html'})

    monkeypatch.setattr(
        opac_service.network,
        '_client',
        lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False),
    )

    _register(client, 'reader-opac-1@example.test', 'Bạn đọc 1')

    # Book with 0/3 on OPAC cannot be reserved and stays unmanaged (no local stock row created).
    zero_res = client.post(f"/api/circulation/books/{books['empty']['id']}/reserve")
    assert zero_res.status_code == 409
    assert 'OPAC' in zero_res.json()['detail']
    with app.state.db() as db:
        assert db.execute('SELECT 1 FROM catalog_stock WHERE book_id=?', (books['empty']['id'],)).fetchone() is None

    # First borrow of book with 2/5 on OPAC seeds local DB with total_copies=2 and reserves 1 -> 1/2 local.
    ok_res = client.post(f"/api/circulation/books/{books['python']['id']}/reserve")
    assert ok_res.status_code == 201, ok_res.text
    payload = ok_res.json()
    assert payload['circulation']['stock_source'] == 'local'
    assert payload['circulation']['available'] == 1
    assert payload['circulation']['total_copies'] == 2
    assert payload['circulation']['opac_checked_at'] is None

    # Clear OPAC cache and forbid ANY further OPAC network calls for the borrowed book.
    opac_service._cache.clear()
    monkeypatch.setattr(
        opac_service.network,
        '_client',
        lambda: pytest.fail('must not scrape OPAC again after the book is borrowed in local DB'),
    )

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


def test_opac_403_and_pacing_busy_fallback_gracefully(opac_sync_env, monkeypatch):
    _app, client, books = opac_sync_env

    # 1) When OPAC pacing queue is busy (503 on non-blocking sync), fall back without poisoning cache.
    def busy_turn(**kwargs):
        raise TimeoutError('OPAC request queue is busy')

    monkeypatch.setattr(opac_service.network, 'wait_for_turn', busy_turn)
    detail_busy = client.get(f"/api/catalog/{books['python']['id']}").json()
    assert detail_busy['circulation']['stock_source'] == 'local'
    assert detail_busy['circulation']['available'] == 3
    assert detail_busy['circulation']['total_copies'] == 3
    assert opac_service.get_cached_availability(books['python']['url']) is None

    # 2) Once pacing opens and OPAC responds, live count is synced immediately.
    monkeypatch.setattr(opac_service.network, 'wait_for_turn', lambda **kwargs: None)
    monkeypatch.setattr(
        opac_service.network,
        '_client',
        lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, text=_opac_html('4 / 6', req.url.params['intItemId']), headers={'content-type': 'text/html'})
            ),
            follow_redirects=False,
        ),
    )
    detail_live = client.get(f"/api/catalog/{books['python']['id']}").json()
    assert detail_live['circulation']['stock_source'] == 'opac'
    assert detail_live['circulation']['available'] == 4
    assert detail_live['circulation']['total_copies'] == 6

    # 3) On HTTP 403 (e.g. night-time portal block), fallback cleanly to local stock.
    monkeypatch.setattr(
        opac_service.network,
        '_client',
        lambda: httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(403, text='Forbidden', headers={'content-type': 'text/html'})),
            follow_redirects=False,
        ),
    )
    detail_403 = client.get(f"/api/catalog/{books['empty']['id']}").json()
    assert detail_403['circulation']['stock_source'] == 'local'
    assert detail_403['circulation']['available'] == 3
    assert detail_403['circulation']['total_copies'] == 3
