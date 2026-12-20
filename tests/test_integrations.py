import hashlib
import hmac
import json
import socket
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.api import channels
from app.services import integrations as service


@pytest.fixture
def network(monkeypatch):
    monkeypatch.setattr(service,'wait_for_turn',lambda **kwargs:None)
    monkeypatch.setenv('CRAWL_ALLOWED_HOSTS', 'library.example')
    monkeypatch.setattr(service.socket, 'getaddrinfo', lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))])
    monkeypatch.setattr(service.time, 'sleep', lambda _: None)
    def install(handler):
        monkeypatch.setattr(service, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False))
    return install


def test_opac_pacing_failure_does_not_send_unpaced_request(network,monkeypatch):
    def busy(**kwargs):
        raise TimeoutError('busy')
    monkeypatch.setattr(service,'wait_for_turn',busy)
    network(lambda _:pytest.fail('Pacing failure must not send a request'))
    with service._client() as client,pytest.raises(service.IntegrationError) as error:
        service._fetch(client,service.OPAC,{'opacthuvien.ut.edu.vn'})
    assert error.value.status_code==503


def test_opac_queue_wait_does_not_consume_the_response_read_deadline(network,monkeypatch):
    clock=[100.0]
    monkeypatch.setattr(service.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(service,'wait_for_turn',lambda **kwargs:clock.__setitem__(0,clock[0]+45))
    network(lambda _:httpx.Response(200,text='Valid source response'))
    with service._client() as client:
        assert service._fetch(client,service.OPAC,{'opacthuvien.ut.edu.vn'},max_pacing_wait=None)[2]==b'Valid source response'


def test_public_webform_keeps_dns_pinning_and_does_not_follow_post_redirect(network):
    def handler(request):
        assert request.method == 'POST' and request.url.host == '93.184.216.34'
        assert request.headers['content-type'].startswith('application/x-www-form-urlencoded')
        assert request.content == b'hidCurrentPage=2&raiseShowRecord=raiseShowRecord'
        return httpx.Response(302, headers={'location': '/login'})
    network(handler)
    with service._client() as client, pytest.raises(service.IntegrationError) as error:
        service._fetch(client, 'https://library.example/catalog', {'library.example'}, method='POST',
                       form={'hidCurrentPage': '2', 'raiseShowRecord': 'raiseShowRecord'})
    assert error.value.status_code == 409


@pytest.mark.parametrize('url', ['http://library.example/', 'https://evil.example/', 'https://library.example:8443/', 'https://user:pass@library.example/', 'https://127.0.0.1/', 'https://library.example/\\evil'])
def test_crawl_rejects_untrusted_urls(network, url):
    network(lambda _: pytest.fail('unsafe request escaped validation'))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages(url)


def test_crawl_rejects_private_dns(network, monkeypatch):
    monkeypatch.setattr(service.socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('127.0.0.1', 443))])
    network(lambda _: pytest.fail('private request escaped validation'))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')


def test_crawl_rejects_multicast_dns(network, monkeypatch):
    monkeypatch.setattr(service.socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('224.0.0.1', 443))])
    network(lambda _: pytest.fail('multicast request escaped validation'))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')


@pytest.mark.parametrize('address', ['fec0::1', '2002:7f00:1::1'])
def test_crawl_rejects_ipv6_local_and_transition_dns(network, monkeypatch, address):
    monkeypatch.setattr(service.socket, 'getaddrinfo', lambda *a, **k: [(socket.AF_INET6, 1, 6, '', (address, 443, 0, 0))])
    network(lambda _: pytest.fail('IPv6 local/transition request escaped validation'))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')


def test_crawl_robots_and_redirects(network):
    def handler(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow: /private\n')
        if request.url.path == '/':
            return httpx.Response(302, headers={'location': '/private'})
        pytest.fail('robots-disallowed redirected request sent')
    network(handler)
    with pytest.raises(service.IntegrationError, match='robots'):
        service.crawl_pages('https://library.example/')


def test_disallowed_seed_reports_denial_before_long_delay(network):
    def handler(request):
        assert request.url.path=='/robots.txt'
        return httpx.Response(200,text='User-agent: *\nDisallow: /\nCrawl-delay: 10\n')
    network(handler)
    with pytest.raises(service.IntegrationError) as error:
        service.crawl_pages('https://library.example/')
    assert error.value.status_code==403
    assert 'không cho phép' in error.value.detail


def test_crawl_bounds_extracts_and_pins_dns(network):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        assert request.url.host == '93.184.216.34'
        assert request.headers['host'] == 'library.example'
        assert request.extensions['sni_hostname'] == 'library.example'
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, headers={'content-type': 'text/html'}, text='<title>Library</title><script>secret</script><main>Hello <a href="/next">Next</a><a href="https://evil.example">Other</a></main>')
    network(handler)
    pages = service.crawl_pages('https://library.example/', 1)
    assert len(pages) == 1 and pages[0]['url'] == 'https://library.example/'
    assert 'Hello' in pages[0]['text'] and 'secret' not in pages[0]['text']
    assert calls == ['/robots.txt', '/']


def test_crawl_external_redirect_and_oversize_rejected(network):
    network(lambda r: httpx.Response(404) if r.url.path == '/robots.txt' else httpx.Response(302, headers={'location': 'https://evil.example/'}))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')
    network(lambda r: httpx.Response(404) if r.url.path == '/robots.txt' else httpx.Response(200, headers={'content-type': 'text/html'}, content=b'x' * 1_048_577))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')


def test_catalog_parses_observed_opac_markup(network):
    network(lambda r: httpx.Response(200, headers={'content-type': 'text/html'}, text='<div><h2 onclick="parent.showPopupDetail(1967);">10 năm Olympic cơ học</h2><p>Tác giả: Nguyễn A</p><p>Năm xuất bản: 1999</p></div>'))
    result = service.search_catalog('tàu', 'books')
    assert 'rdSearchOption=1' in result['search_url']
    assert result['items'][0]['title'] == '10 năm Olympic cơ học'
    assert result['items'][0]['url'].endswith('ODetail.aspx?intItemId=1967')
    assert result['items'][0]['year'] == '1999'


def test_catalog_digital_uses_browser_verified_option(network):
    network(lambda r: httpx.Response(200, text='<h2 onclick="parent.showPopupDetail(1967)">Digital title</h2>'))
    result = service.search_catalog('tàu', 'digital')
    assert 'rdSearchOption=-4' in result['search_url']
    assert result['items'][0]['title'] == 'Digital title'


def test_catalog_parses_live_anchor_cards_without_mixing_metadata(network):
    html = '''<ul class="ClearFix">
    <li><div class="item-box box-raised"><h2 class="clr-cyan"><a onclick="parent.showPopupDetail(1967)" style="cursor:pointer;">1. <span class="hightlight-text"></span> 10 năm Olympic cơ học toàn quốc 1989 - 1998</a></h2>
    <div class="item-info ClearFix"><div class="item-intro col-right-7">
    <p><span><b>Tác giả:&nbsp;</b>GS. TS. Đào Huy Bích (Chủ biên)</span></p>
    <p><span><b>Chỉ số Phân loại thập phân Dewey:&nbsp;</b>533 M558N/01</span></p>
    <p><span><b>Thông tin xuất bản:&nbsp;</b>Hà Nội , 1998</span></p>
    <p><span><b>Dạng tài liệu:&nbsp;</b>Sách truyền thống</span></p></div></div>
    <h3><a onclick="parent.checkMyList(1967)">Lưu danh sách</a></h3></div></li>
    <li><div class="item-box box-raised"><h2><a onclick="parent.showPopupDetail(6310)">2. 10th International conference</a></h2>
    <div class="item-intro"><p><b>Thông tin xuất bản:</b>America : Woodhead Publishing , 2012</p></div></div></li>
    <li><div class="item-box box-raised"><h2><a onclick="parent.showPopupDetail(9222)">3. 2007 ABS Annual review</a></h2>
    <div class="item-intro"><p><b>Tác giả:</b>ABS &amp; Affiliated Companies</p><p><b>Thông tin xuất bản:</b>Houston : ABS</p></div></div></li>
    </ul>'''
    network(lambda r: httpx.Response(200, text=html))
    items = service.search_catalog('tàu')['items']
    assert len(items) == 3
    assert items[0]['title'] == '10 năm Olympic cơ học toàn quốc 1989 - 1998'
    assert items[0]['author'] == 'GS. TS. Đào Huy Bích (Chủ biên)'
    assert items[0]['year'] == '1998'
    assert items[1]['author'] == '' and items[1]['year'] == '2012'
    assert items[2]['author'] == 'ABS & Affiliated Companies' and items[2]['year'] == ''


@pytest.mark.parametrize('response', [httpx.Response(403), httpx.Response(200, text='<h1>Challenge</h1>'), httpx.Response(200, text='<h2 onclick="parent.showPopupDetail(1)"></h2>')])
def test_catalog_never_disguises_upstream_failure_as_empty_success(network, response):
    network(lambda r: response)
    with pytest.raises(service.IntegrationError):
        service.search_catalog('tàu')


def test_catalog_explicit_no_results_and_validation(network):
    network(lambda r: httpx.Response(200, headers={'content-type': 'text/html'}, text='<div>Không tìm thấy kết quả</div>'))
    assert service.search_catalog('unlikely')['items'] == []
    for query, kind in [('', 'all'), ('x', 'invalid'), ('x' * 201, 'all')]:
        with pytest.raises(service.IntegrationError):
            service.search_catalog(query, kind)


def test_catalog_skips_malformed_detail_urls(network):
    network(lambda r: httpx.Response(200, text='<a href="https://[invalid/">Bad URL</a><h2 onclick="parent.showPopupDetail(1967)">Safe title</h2>'))
    assert service.search_catalog('title')['items'][0]['title'] == 'Safe title'


def test_library_unconfigured_and_no_fabricated_ack(network, monkeypatch):
    monkeypatch.delenv('LIBRARY_LOANS_URL', raising=False)
    monkeypatch.delenv('LIBRARY_RENEW_URL', raising=False)
    with pytest.raises(service.IntegrationError) as error:
        service.library_loans('private-token')
    assert error.value.status_code == 503
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, json={'status': 'ok'}))
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('private-token', 'loan-1', 'key-1')
    assert error.value.uncertain


def test_library_renew_passes_key_and_reports_timeout_without_retry(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    calls = []
    def handler(request):
        calls.append(request)
        assert request.headers['idempotency-key'] == 'key-1'
        assert request.headers['authorization'] == 'Bearer private-token'
        raise httpx.ReadTimeout('private upstream details')
    network(handler)
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('private-token', 'loan-1', 'key-1')
    assert len(calls) == 1 and error.value.uncertain
    assert 'private' not in str(error.value.detail)


def test_library_valid_contract(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_LOANS_URL', 'https://bridge.example/approved-loans')
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, json={'loans': [{'id': '1'}]}) if 'loans' in r.url.path else httpx.Response(200, json={'status': 'renewed', 'loan_id': '1', 'due_date': '2026-11-01'}))
    assert service.library_loans('token')['loans'][0]['id'] == '1'
    assert service.library_renew('token', '1', 'k')['status'] == 'renewed'


def test_library_loans_returns_only_safe_fields_and_normalizes_numeric_ids(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_LOANS_URL', 'https://bridge.example/approved-loans')
    network(lambda r: httpx.Response(200, json={'loans': [{'id': 42, 'loan_id': 42, 'title': {'nested': 'unsafe'}, 'book_title': 'Safe title', 'due_date': '2026-11-01', 'debug': 'private'}], 'warning': {'nested': 'unsafe'}, 'message': 'Known acknowledgement', 'private': 'must not pass'}))
    assert service.library_loans('token') == {'loans': [{'id': '42', 'loan_id': '42', 'book_title': 'Safe title', 'due_date': '2026-11-01'}], 'message': 'Known acknowledgement'}


@pytest.mark.parametrize('loan', [{'id': {'nested': 'unsafe'}}, {'id': True}, {'title': 'Missing ID'}, {'id': '42', 'due_date': 'tomorrow'}, {'id': '42', 'due_date': {'nested': 'unsafe'}}])
def test_library_loans_rejects_unusable_ids_or_dates(network, monkeypatch, loan):
    monkeypatch.setenv('LIBRARY_LOANS_URL', 'https://bridge.example/approved-loans')
    network(lambda r: httpx.Response(200, json={'loans': [loan]}))
    with pytest.raises(service.IntegrationError) as error:
        service.library_loans('token')
    assert error.value.status_code == 502


def test_library_renew_normalizes_ack_and_filters_nested_optional_data(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, json={'status': 'renewed', 'loan_id': 42, 'due_date': '2026-11-01', 'message': {'unsafe': 'nested'}, 'warning': 'w' * 2000, 'private': 'must not pass'}))
    assert service.library_renew('token', '42', 'key') == {'status': 'renewed', 'loan_id': '42', 'due_date': '2026-11-01', 'warning': 'w' * 1000}


def test_library_renew_does_not_accept_boolean_loan_id_ack(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, json={'status': 'renewed', 'loan_id': True, 'due_date': '2026-11-01'}))
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('token', 'True', 'key')
    assert error.value.uncertain


def test_library_renew_rejects_invalid_due_date(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, json={'status': 'renewed', 'loan_id': '1', 'due_date': 'tomorrow'}))
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('token', '1', 'key')
    assert error.value.uncertain


def test_library_rejects_non_ascii_header_values_before_network(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_LOANS_URL', 'https://bridge.example/approved-loans')
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: pytest.fail('invalid header reached upstream'))
    with pytest.raises(service.IntegrationError) as error:
        service.library_loans('mã-truy-cập')
    assert error.value.status_code == 400
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('token', 'loan', 'khóa')
    assert error.value.status_code == 400


def test_crawl_fails_closed_on_unavailable_robots_and_limits(network):
    network(lambda r: httpx.Response(503))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')
    for count in (0, 11, True, '3'):
        with pytest.raises(service.IntegrationError) as error:
            service.crawl_pages('https://library.example/', count)
        assert error.value.status_code == 400


def test_crawl_rejects_zero_request_rate(network):
    network(lambda r: httpx.Response(200, text='User-agent: *\nRequest-rate: 0/100\n'))
    with pytest.raises(service.IntegrationError):
        service.crawl_pages('https://library.example/')


def test_library_deep_invalid_json_keeps_renewal_uncertain(network, monkeypatch):
    monkeypatch.setenv('LIBRARY_RENEW_URL', 'https://bridge.example/approved-renew')
    network(lambda r: httpx.Response(200, content=b'[' * 3000 + b']' * 3000))
    with pytest.raises(service.IntegrationError) as error:
        service.library_renew('token', 'loan', 'key')
    assert error.value.uncertain


@pytest.fixture
def webhook(monkeypatch, tmp_path):
    monkeypatch.setenv('MESSENGER_APP_SECRET', 'test-secret')
    monkeypatch.setenv('MESSENGER_VERIFY_TOKEN', 'verify')
    monkeypatch.setenv('MESSENGER_PAGE_ACCESS_TOKEN', 'test-token')
    monkeypatch.setenv('MESSENGER_PAGE_ID', 'page')
    monkeypatch.setenv('MESSENGER_GRAPH_VERSION', 'v26.0')
    monkeypatch.setenv('ZALO_APP_ID', 'app')
    monkeypatch.setenv('ZALO_OA_ID', 'oa')
    monkeypatch.setenv('ZALO_OA_SECRET_KEY', 'zalo-secret')
    monkeypatch.setenv('ZALO_ACCESS_TOKEN', 'test-token')
    database = tmp_path / 'events.sqlite'
    @contextmanager
    def db():
        connection = sqlite3.connect(database)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()
    app = FastAPI()
    app.include_router(channels.router, prefix='/api')
    answers, sends = [], []
    app.state.db = db
    app.state.answer = lambda text: answers.append(text) or {'answer': 'Tra cứu tại OPAC'}
    def handler(request):
        sends.append(request)
        return httpx.Response(200, json={'message_id': 'out', 'recipient_id': 'reader'} if request.url.host == 'graph.facebook.com' else {'error': 0, 'data': {'message_id': 'out'}})
    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return TestClient(app), answers, sends


def messenger_body():
    return json.dumps({'object': 'page', 'entry': [{'id': 'page', 'messaging': [{'sender': {'id': 'reader'}, 'recipient': {'id': 'page'}, 'timestamp': int(time.time() * 1000), 'message': {'mid': 'incoming-1', 'text': 'Tra cứu'}}]}]}).encode()


def test_messenger_handshake_signature_and_persistent_dedup(webhook):
    client, answers, sends = webhook
    response = client.get('/api/webhooks/messenger', params={'hub.mode': 'subscribe', 'hub.verify_token': 'verify', 'hub.challenge': '123'})
    assert response.status_code == 200 and response.text == '123'
    raw = messenger_body()
    assert client.post('/api/webhooks/messenger', content=raw).status_code == 403
    signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    for _ in range(2):
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': signature}).status_code == 200
    assert answers == ['Tra cứu'] and len(sends) == 1
    assert json.loads(sends[0].content)['messaging_type'] == 'RESPONSE'


def test_messenger_unicode_handshake_and_invalid_shape(webhook):
    client, answers, sends = webhook
    response = client.get('/api/webhooks/messenger', params={'hub.mode': 'subscribe', 'hub.verify_token': 'không hợp lệ', 'hub.challenge': '123'})
    assert response.status_code == 403
    raw = b'[]'
    signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': signature}).status_code == 400
    assert not answers and not sends


def test_messenger_ignores_echo_old_and_wrong_page(webhook):
    client, answers, sends = webhook
    payload = json.loads(messenger_body())
    for mutation in ('echo', 'old', 'page', 'oversize'):
        current = json.loads(json.dumps(payload))
        candidate = current['entry'][0]['messaging'][0]
        if mutation == 'echo':
            candidate['message']['is_echo'] = True
        elif mutation == 'old':
            candidate['timestamp'] = 1
        elif mutation == 'page':
            candidate['recipient']['id'] = 'wrong-page'
        else:
            candidate['message']['text'] = 'x' * 4001
        raw = json.dumps(current).encode()
        signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': signature}).status_code == 200
    assert not answers and not sends


def test_messenger_acknowledges_before_generating_reply(webhook):
    client, answers, sends = webhook
    sent_response = False
    events = []
    original_answer = client.app.state.answer

    def answer(text):
        events.append(sent_response)
        result = original_answer(text)
        return {**result, 'answer': result['answer'] + ' x' * 2000,
                'sources': [{'url': 'https://lic.ut.edu.vn/'}]}

    async def observe(scope, receive, send):
        async def track(message):
            nonlocal sent_response
            await send(message)
            if message['type'] == 'http.response.body' and not message.get('more_body'):
                sent_response = True
        await client.app(scope, receive, track)

    client.app.state.answer = answer
    raw = messenger_body()
    signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    response = TestClient(observe).post('/api/webhooks/messenger', content=raw,
                                       headers={'x-hub-signature-256': signature})
    assert response.status_code == 200 and response.json() == {'status': 'received'}
    assert events == [True]
    assert answers == ['Tra cứu'] and len(sends) == 1
    assert sends[0].url.host == 'graph.facebook.com'
    text = json.loads(sends[0].content)['message']['text']
    assert len(text) <= 2000 and text.endswith('\nNguồn thư viện:\nhttps://lic.ut.edu.vn/')


def test_zalo_signature_and_replay(webhook):
    client, answers, sends = webhook
    stamp = str(int(time.time() * 1000))
    raw = json.dumps({'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp, 'sender': {'id': 'reader'}, 'recipient': {'id': 'oa'}, 'message': {'msg_id': 'z-1', 'text': 'Sách'}}).encode()
    signature = hashlib.sha256(b'app' + raw + stamp.encode() + b'zalo-secret').hexdigest()
    assert client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'bad'}).status_code == 403
    for _ in range(2):
        assert client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'mac=' + signature}).status_code == 200
    assert answers == ['Sách'] and len(sends) == 1


def test_zalo_acknowledges_before_generating_reply(webhook):
    client, answers, sends = webhook
    sent_response = False
    events = []
    original_answer = client.app.state.answer

    def answer(text):
        events.append(sent_response)
        result = original_answer(text)
        return {**result, 'answer': result['answer'] + ' x' * 2000,
                'sources': [{'url': 'https://lic.ut.edu.vn/'}]}

    async def observe(scope, receive, send):
        async def track(message):
            nonlocal sent_response
            await send(message)
            if message['type'] == 'http.response.body' and not message.get('more_body'):
                sent_response = True
        await client.app(scope, receive, track)

    client.app.state.answer = answer
    stamp = str(int(time.time() * 1000))
    raw = json.dumps({'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
                      'sender': {'id': 'reader'}, 'recipient': {'id': 'oa'},
                      'message': {'msg_id': 'ack-first', 'text': 'Tra cứu OPAC'}}).encode()
    signature = hashlib.sha256(b'app' + raw + stamp.encode() + b'zalo-secret').hexdigest()
    response = TestClient(observe).post('/api/webhooks/zalo', content=raw,
                                       headers={'x-zevent-signature': 'mac=' + signature})
    assert response.status_code == 200
    assert events == [True]
    assert answers == ['Tra cứu OPAC'] and len(sends) == 1
    assert sends[0].url.path == '/v3.0/oa/message/cs'
    text = json.loads(sends[0].content)['message']['text']
    assert len(text) <= 2000 and text.endswith('\nNguồn thư viện:\nhttps://lic.ut.edu.vn/')


def test_channel_timeout_is_held_and_never_retried(webhook, monkeypatch):
    client, answers, _ = webhook
    sends = []
    def timeout(request):
        sends.append(request)
        raise httpx.ReadTimeout('sensitive token details')
    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(timeout)))
    raw = messenger_body()
    signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    for _ in range(2):
        response = client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': signature})
        assert response.status_code == 200
    assert len(sends) == 1 and len(answers) == 1


def test_channel_dedup_survives_concurrent_delivery(webhook):
    from concurrent.futures import ThreadPoolExecutor
    client, answers, sends = webhook
    raw = messenger_body()
    signature = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    def post(_):
        return client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': signature}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(post, range(2))) == [200, 200]
    assert len(answers) == 1 and len(sends) == 1


def test_channel_reply_formats_book_results_with_metadata_and_links():
    books = [
        {
            'id': 10,
            'title': 'Nhập môn Python cho kỹ sư',
            'author': 'Nguyễn Văn A',
            'year': '2025',
            'kind': 'books',
            'url': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=10',
        },
        {
            'id': 11,
            'title': 'Giáo trình Logistics số',
            'author': 'Trần Thị B',
            'year': '2024',
            'kind': 'digital',
            'url': 'https://lic.ut.edu.vn/handle/123456/11',
        },
    ]
    text = channels._channel_reply(
        'Mình tìm được 2 tài liệu phù hợp.',
        [{'title': b['title'], 'url': b['url']} for b in books],
        books,
    )
    assert len(text) <= 2000
    assert '1. Nhập môn Python cho kỹ sư — Nguyễn Văn A (2025) [Sách in]' in text
    assert 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=10' in text
    assert '2. Giáo trình Logistics số — Trần Thị B (2024) [Tài liệu số]' in text
    assert 'https://lic.ut.edu.vn/handle/123456/11' in text


def test_channel_multi_turn_session_memory_and_reset(webhook):
    client, _, sends = webhook
    received_histories = []

    def stateful_answer(text, history=None):
        received_histories.append((text, list(history or [])))
        if 'Python' in text:
            return {
                'answer': 'Mình tìm được 1 tài liệu phù hợp.',
                'books': [{
                    'id': 42,
                    'title': 'Python cơ bản',
                    'author': 'Lê C',
                    'year': '2025',
                    'kind': 'books',
                    'url': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42',
                }],
                'context_query': 'Tìm sách Python',
            }
        return {'answer': 'Xuất bản năm 2025.'}

    client.app.state.answer = stateful_answer

    def send_messenger(mid, text):
        raw = json.dumps({
            'object': 'page',
            'entry': [{
                'id': 'page',
                'messaging': [{
                    'sender': {'id': 'reader-mem'},
                    'recipient': {'id': 'page'},
                    'timestamp': int(time.time() * 1000),
                    'message': {'mid': mid, 'text': text},
                }],
            }],
        }).encode()
        sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        return client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig})

    assert send_messenger('m-1', 'Tìm sách Python').status_code == 200
    assert send_messenger('m-2', 'Cuốn đó năm nào?').status_code == 200
    assert send_messenger('m-3', '/reset').status_code == 200
    assert send_messenger('m-4', 'Hỏi lại câu mới').status_code == 200

    assert len(received_histories) == 3
    assert received_histories[0] == ('Tìm sách Python', [])
    assert received_histories[1][0] == 'Cuốn đó năm nào?'
    assert len(received_histories[1][1]) == 2
    assert received_histories[1][1][1]['book_ids'] == [42]
    assert received_histories[2] == ('Hỏi lại câu mới', [])
    assert 'Python cơ bản' in json.loads(sends[0].content)['message']['text']
    assert 'làm mới' in json.loads(sends[2].content)['message']['text'].lower()


def test_messenger_postback_and_non_text_events_get_friendly_replies(webhook):
    client, answers, sends = webhook
    now_ms = int(time.time() * 1000)
    raw = json.dumps({
        'object': 'page',
        'entry': [{
            'id': 'page',
            'messaging': [
                {
                    'sender': {'id': 'reader-pb'},
                    'recipient': {'id': 'page'},
                    'timestamp': now_ms,
                    'postback': {'mid': 'pb-1', 'payload': 'GET_STARTED', 'title': 'Bắt đầu'},
                },
                {
                    'sender': {'id': 'reader-pb'},
                    'recipient': {'id': 'page'},
                    'timestamp': now_ms,
                    'message': {'mid': 'img-1', 'attachments': [{'type': 'image', 'payload': {'url': 'https://example.test/a.jpg'}}]},
                },
            ],
        }],
    }).encode()
    sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert not answers
    assert len(sends) == 2
    texts = [json.loads(req.content)['message']['text'] for req in sends]
    assert 'Trợ lý Thư viện UTH' in texts[0]
    assert 'chỉ hỗ trợ tin nhắn văn bản' in texts[1]

    stamp = str(now_ms)
    zalo_raw = json.dumps({
        'app_id': 'app',
        'event_name': 'user_send_image',
        'timestamp': stamp,
        'sender': {'id': 'z-reader'},
        'recipient': {'id': 'oa'},
        'message': {'msg_id': 'z-img-1', 'attachments': [{'type': 'image'}]},
    }).encode()
    zalo_sig = hashlib.sha256(b'app' + zalo_raw + stamp.encode() + b'zalo-secret').hexdigest()
    assert client.post('/api/webhooks/zalo', content=zalo_raw, headers={'x-zevent-signature': 'mac=' + zalo_sig}).status_code == 200
    assert len(sends) == 3
    assert 'chỉ hỗ trợ tin nhắn văn bản' in json.loads(sends[2].content)['message']['text']


def test_zalo_oauth_auto_refresh_recovers_expired_token_and_persists(webhook, monkeypatch):
    client, _, _ = webhook
    monkeypatch.setenv('ZALO_APP_SECRET_KEY', 'app-oauth-secret')
    monkeypatch.setenv('ZALO_REFRESH_TOKEN', 'refresh-v1')
    monkeypatch.setenv('ZALO_ACCESS_TOKEN', 'expired-access')

    calls = []

    def handler(request):
        calls.append((request.url.host, request.url.path, request.headers.get('access_token')))
        if request.url.host == 'oauth.zaloapp.com':
            assert request.headers['secret_key'] == 'app-oauth-secret'
            return httpx.Response(200, json={
                'access_token': 'fresh-access-v2',
                'refresh_token': 'refresh-v2',
                'expires_in': 90000,
            })
        if request.headers.get('access_token') == 'expired-access':
            return httpx.Response(200, json={'error': -216, 'message': 'Access token has expired'})
        assert request.headers.get('access_token') == 'fresh-access-v2'
        return httpx.Response(200, json={'error': 0, 'data': {'message_id': 'z-out-1'}})

    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))

    def post_zalo(msg_id, text):
        stamp = str(int(time.time() * 1000))
        raw = json.dumps({
            'app_id': 'app',
            'event_name': 'user_send_text',
            'timestamp': stamp,
            'sender': {'id': 'reader-z'},
            'recipient': {'id': 'oa'},
            'message': {'msg_id': msg_id, 'text': text},
        }).encode()
        sig = hashlib.sha256(b'app' + raw + stamp.encode() + b'zalo-secret').hexdigest()
        return client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'mac=' + sig})

    assert post_zalo('z-refresh-1', 'Giờ mở cửa').status_code == 200
    assert post_zalo('z-refresh-2', 'Tìm sách').status_code == 200
    assert [c[0] for c in calls] == ['openapi.zalo.me', 'oauth.zaloapp.com', 'openapi.zalo.me', 'openapi.zalo.me']
    assert calls[-1][2] == 'fresh-access-v2'

    with client.app.state.db() as db:
        token_row = db.execute("SELECT access_token, refresh_token FROM channel_tokens WHERE channel='zalo'").fetchone()
        assert tuple(token_row) == ('fresh-access-v2', 'refresh-v2')
        statuses = [row['status'] for row in db.execute('SELECT status FROM channel_events ORDER BY created_at')]
        assert statuses == ['sent', 'sent']


def test_provider_4xx_marks_channel_event_failed_without_retrying(webhook, monkeypatch):
    client, _, _ = webhook
    attempts = []

    def reject(request):
        attempts.append(request)
        return httpx.Response(400, json={'error': {'code': 190, 'error_subcode': 463, 'message': 'Token expired'}})

    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(reject)))
    raw = messenger_body()
    sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert len(attempts) == 1
    with client.app.state.db() as db:
        assert [row['status'] for row in db.execute('SELECT status FROM channel_events')] == ['failed']


def test_zalo_site_verifier_route_requires_exact_configured_filename(tmp_path, monkeypatch):
    from app.main import create_app

    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.delenv('ZALO_VERIFIER_FILENAME', raising=False)
    monkeypatch.delenv('ZALO_SITE_VERIFICATION', raising=False)
    monkeypatch.delenv('ZALO_VERIFIER_CONTENT', raising=False)

    with TestClient(create_app(tmp_path, testing=True)) as client:
        assert client.get('/zalo_verifierABC12345.html').status_code == 404

        monkeypatch.setenv('ZALO_VERIFIER_FILENAME', 'zalo_verifierABC12345.html')
        monkeypatch.setenv('ZALO_SITE_VERIFICATION', 'token_verify_12345678')
        ok = client.get('/zalo_verifierABC12345.html')
        assert ok.status_code == 200
        assert 'zalo-platform-site-verification' in ok.text
        assert 'token_verify_12345678' in ok.text
        assert client.get('/zalo_verifierOTHER999.html').status_code == 404


def test_messenger_signature_strict_format_case_insensitive_hex_and_challenge_validation(webhook):
    client, answers, sends = webhook
    for bad_challenge in ('<script>alert(1)</script>', 'abc\r\nX-Inject: 1', 'has space', '', 'a' * 201):
        res = client.get(
            '/api/webhooks/messenger',
            params={'hub.mode': 'subscribe', 'hub.verify_token': 'verify', 'hub.challenge': bad_challenge},
        )
        assert res.status_code == 400
    ok_verify = client.get(
        '/api/webhooks/messenger',
        params={'hub.mode': 'subscribe', 'hub.verify_token': 'verify', 'hub.challenge': 'challenge_ok-123.v1'},
    )
    assert ok_verify.status_code == 200 and ok_verify.text == 'challenge_ok-123.v1'

    raw = messenger_body()
    valid_hex = hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    for bad_sig in ('', valid_hex, 'sha1=' + valid_hex, 'sha256=' + valid_hex[:63], 'sha256=' + valid_hex + ' ', 'sha256=' + 'z' * 64):
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': bad_sig}).status_code == 403
    assert not answers and not sends

    # Uppercase hex digest with valid sha256= prefix is accepted.
    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': 'sha256=' + valid_hex.upper()}).status_code == 200
    assert answers == ['Tra cứu'] and len(sends) == 1


def test_channel_fresh_timestamp_tight_window_rejects_stale_future_and_malformed(webhook):
    client, answers, sends = webhook
    now_ms = int(time.time() * 1000)

    assert channels._fresh(now_ms)
    assert channels._fresh(now_ms - 4 * 60 * 1000)
    assert channels._fresh(str(now_ms - 60 * 1000))
    assert channels._fresh(now_ms + 10 * 1000)

    arabic_digits = str(now_ms).translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩'))
    for bad_ts in (
        now_ms - (channels.MAX_EVENT_AGE_SECONDS + 30) * 1000,
        now_ms - 47 * 3600 * 1000,
        now_ms + (channels.MAX_FUTURE_SKEW_SECONDS + 15) * 1000,
        now_ms + 47 * 3600 * 1000,
        True,
        False,
        float(now_ms),
        f' {now_ms} ',
        f'+{now_ms}',
        arabic_digits,
        int(time.time()),  # seconds instead of milliseconds
        0,
        -1,
        None,
    ):
        assert not channels._fresh(bad_ts), f'unexpectedly accepted timestamp: {bad_ts!r}'

    # Messenger silently ignores stale (>5m) and future (>30s) events.
    for ts_val, mid in ((now_ms - 400_000, 'stale-m'), (now_ms + 60_000, 'future-m')):
        raw = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'reader'}, 'recipient': {'id': 'page'},
                'timestamp': ts_val, 'message': {'mid': mid, 'text': 'Tra cứu'},
            }]}],
        }).encode()
        sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert not answers and not sends

    # Zalo returns 403 for stale (>5m), future (>30s), padded, or non-ASCII-digit timestamps.
    for ts_val in (str(now_ms - 400_000), str(now_ms + 60_000), f' {now_ms} ', arabic_digits):
        raw = json.dumps({
            'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': ts_val,
            'sender': {'id': 'reader'}, 'recipient': {'id': 'oa'},
            'message': {'msg_id': 'z-bad-ts', 'text': 'Sách'},
        }).encode()
        sig = hashlib.sha256(b'app' + raw + ts_val.encode('utf-8') + b'zalo-secret').hexdigest()
        assert client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'mac=' + sig}).status_code == 403
    assert not answers and not sends


def test_channel_self_sender_loop_and_zalo_app_id_validation(webhook):
    client, answers, sends = webhook
    now_ms = int(time.time() * 1000)

    # Messenger sender.id == page without is_echo must never trigger a self-loop reply.
    msgr_self = json.dumps({
        'object': 'page',
        'entry': [{'id': 'page', 'messaging': [{
            'sender': {'id': 'page'}, 'recipient': {'id': 'page'},
            'timestamp': now_ms, 'message': {'mid': 'self-m', 'text': 'Echo without flag'},
        }]}],
    }).encode()
    msgr_sig = 'sha256=' + hmac.new(b'test-secret', msgr_self, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=msgr_self, headers={'x-hub-signature-256': msgr_sig}).status_code == 200

    # Zalo sender.id == oa must never trigger a self-loop reply.
    stamp = str(now_ms)
    zalo_self = json.dumps({
        'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
        'sender': {'id': 'oa'}, 'recipient': {'id': 'oa'},
        'message': {'msg_id': 'self-z', 'text': 'Self echo'},
    }).encode()
    zalo_sig = hashlib.sha256(b'app' + zalo_self + stamp.encode() + b'zalo-secret').hexdigest()
    assert client.post('/api/webhooks/zalo', content=zalo_self, headers={'x-zevent-signature': 'mac=' + zalo_sig}).status_code == 200

    # Zalo bool/wrong app_id and double mac= prefix are rejected with 403.
    zalo_bad_app = json.dumps({
        'app_id': True, 'event_name': 'user_send_text', 'timestamp': stamp,
        'sender': {'id': 'reader'}, 'recipient': {'id': 'oa'},
        'message': {'msg_id': 'bad-app', 'text': 'Hi'},
    }).encode()
    zalo_bad_sig = hashlib.sha256(b'app' + zalo_bad_app + stamp.encode() + b'zalo-secret').hexdigest()
    assert client.post('/api/webhooks/zalo', content=zalo_bad_app, headers={'x-zevent-signature': 'mac=' + zalo_bad_sig}).status_code == 403
    assert client.post('/api/webhooks/zalo', content=zalo_self, headers={'x-zevent-signature': 'mac=mac=' + zalo_sig}).status_code == 403
    assert not answers and not sends


def test_channel_replay_cache_blocks_duplicate_payloads_and_cross_envelope_mids_without_db_writes(webhook):
    client, answers, sends = webhook
    db_calls = []
    orig_db = client.app.state.db

    @contextmanager
    def counted_db():
        db_calls.append(1)
        with orig_db() as conn:
            yield conn

    client.app.state.db = counted_db
    raw = messenger_body()
    sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()

    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    calls_after_first = len(db_calls)
    assert calls_after_first == 2  # single claim ('uncertain') + final status ('sent')

    # Replaying identical signed payload 5 times must hit O(1) replay cache with 0 DB calls.
    for _ in range(5):
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert len(db_calls) == calls_after_first

    # Re-wrapping the same mid inside a different payload envelope hits memory event cache with 0 DB calls.
    rewrapped = json.dumps({
        'object': 'page',
        'entry': [{'id': 'page', 'messaging': [{
            'sender': {'id': 'reader'}, 'recipient': {'id': 'page'},
            'timestamp': int(time.time() * 1000) + 1,
            'message': {'mid': 'incoming-1', 'text': 'Tra cứu'},
        }]}],
    }).encode()
    sig2 = 'sha256=' + hmac.new(b'test-secret', rewrapped, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=rewrapped, headers={'x-hub-signature-256': sig2}).status_code == 200
    assert len(db_calls) == calls_after_first
    assert len(answers) == 1 and len(sends) == 1


def test_channel_per_sender_and_global_rate_limits_and_batch_cap(webhook, monkeypatch):
    client, answers, sends = webhook
    now_ms = int(time.time() * 1000)

    # 1. Per-request batch cap: 30 distinct events in one Messenger POST -> capped at MAX_EVENTS_PER_REQUEST.
    batch_events = [
        {
            'sender': {'id': f'batch-user-{i}'}, 'recipient': {'id': 'page'},
            'timestamp': now_ms, 'message': {'mid': f'b-mid-{i}', 'text': f'Hỏi {i}'},
        }
        for i in range(30)
    ]
    raw_batch = json.dumps({'object': 'page', 'entry': [{'id': 'page', 'messaging': batch_events}]}).encode()
    sig_batch = 'sha256=' + hmac.new(b'test-secret', raw_batch, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=raw_batch, headers={'x-hub-signature-256': sig_batch}).status_code == 200
    assert len(answers) == channels.MAX_EVENTS_PER_REQUEST
    assert len(sends) == channels.MAX_EVENTS_PER_REQUEST

    # 2. Per-sender sliding-window rate limit: 16 messages from 1 sender -> 12 answered + 1 polite notice, rest dropped.
    answers.clear()
    sends.clear()
    for i in range(16):
        raw = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'spam-sender'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': f'spam-{i}', 'text': f'Tin {i}'},
            }]}],
        }).encode()
        sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert len(answers) == channels.SENDER_RATE_LIMIT
    assert len(sends) == channels.SENDER_RATE_LIMIT + 1
    assert 'hơi nhanh' in json.loads(sends[-1].content)['message']['text']

    # 3. Global rate limit protects LLM even when attacker rotates sender IDs.
    channels.clear_sessions()
    answers.clear()
    sends.clear()
    monkeypatch.setattr(channels, 'GLOBAL_RATE_LIMIT', 5)
    for i in range(10):
        raw = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': f'rotated-sender-{i}'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': f'rot-{i}', 'text': f'Câu {i}'},
            }]}],
        }).encode()
        sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200
    assert len(answers) == 5 and len(sends) == 5


def test_channel_logs_and_errors_never_leak_tokens_secrets_or_exception_messages(webhook, monkeypatch, caplog):
    import logging

    client, _, _ = webhook
    secrets = (
        'MSGR-APP-SECRET-DO-NOT-LEAK-991',
        'MSGR-PAGE-TOKEN-DO-NOT-LEAK-992',
        'ZALO-OA-SECRET-DO-NOT-LEAK-993',
        'ZALO-ACCESS-TOKEN-DO-NOT-LEAK-994',
        'ZALO-OAUTH-SECRET-DO-NOT-LEAK-995',
        'ZALO-REFRESH-TOKEN-DO-NOT-LEAK-996',
        'INTERNAL-TRACE-SECRET-997',
    )
    monkeypatch.setenv('MESSENGER_APP_SECRET', secrets[0])
    monkeypatch.setenv('MESSENGER_PAGE_ACCESS_TOKEN', secrets[1])
    monkeypatch.setenv('ZALO_OA_SECRET_KEY', secrets[2])
    monkeypatch.setenv('ZALO_ACCESS_TOKEN', secrets[3])
    monkeypatch.setenv('ZALO_APP_SECRET_KEY', secrets[4])
    monkeypatch.setenv('ZALO_REFRESH_TOKEN', secrets[5])

    def leaky_upstream(request):
        if request.url.host == 'oauth.zaloapp.com':
            return httpx.Response(400, json={'error': f'bad secret {secrets[4]} {secrets[5]}'})
        if request.url.host == 'graph.facebook.com':
            return httpx.Response(400, json={'error': {'code': f'leak {secrets[1]}', 'error_subcode': 'sub', 'message': secrets[1]}})
        raise httpx.ReadTimeout(f'timeout carrying {secrets[3]}')

    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(leaky_upstream)))

    with caplog.at_level(logging.DEBUG, logger='app.api.channels'):
        # 1. Bad signature 403
        raw = messenger_body()
        r403 = client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': 'sha256=' + '0' * 64})
        assert r403.status_code == 403

        # 2. Messenger 400 with secret in error JSON
        sig = 'sha256=' + hmac.new(secrets[0].encode(), raw, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200

        # 3. Zalo timeout carrying token in exception message
        stamp = str(int(time.time() * 1000))
        zraw = json.dumps({
            'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
            'sender': {'id': 'r-leak'}, 'recipient': {'id': 'oa'},
            'message': {'msg_id': 'z-leak-1', 'text': 'Hỏi giờ'},
        }).encode()
        zsig = hashlib.sha256(b'app' + zraw + stamp.encode() + secrets[2].encode()).hexdigest()
        assert client.post('/api/webhooks/zalo', content=zraw, headers={'x-zevent-signature': 'mac=' + zsig}).status_code == 200

        # 4. Assistant raising exception containing secret
        client.app.state.answer = lambda text: (_ for _ in ()).throw(RuntimeError(secrets[6]))
        raw2 = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'r-leak-2'}, 'recipient': {'id': 'page'},
                'timestamp': int(time.time() * 1000), 'message': {'mid': 'm-leak-2', 'text': 'Hỏi'},
            }]}],
        }).encode()
        sig2 = 'sha256=' + hmac.new(secrets[0].encode(), raw2, hashlib.sha256).hexdigest()
        assert client.post('/api/webhooks/messenger', content=raw2, headers={'x-hub-signature-256': sig2}).status_code == 200

    combined_logs = ' '.join(
        f"{rec.getMessage()} {getattr(rec, 'error_type', '')}" for rec in caplog.records
    ) + ' ' + r403.text
    for secret in secrets:
        assert secret not in combined_logs


def test_channel_reply_preserves_citations_avoids_mid_word_and_mid_url_cuts_and_cleans_markdown():
    # 1. Book list + long intro + extra source links: preserves all citations & avoids mid-word truncation.
    long_ans = ('Quy định mượn trả tài liệu tại Thư viện UTH yêu cầu sinh viên xuất trình thẻ sinh viên hợp lệ. ' * 25).strip()
    books = [
        {
            'id': i,
            'title': f'Giáo trình Kỹ thuật và Quản trị Logistics hiện đại chuyên sâu tập {i}',
            'author': 'TS. Nguyễn Văn Mẫu',
            'year': str(2020 + i),
            'kind': 'books' if i % 2 else 'digital',
            'url': f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={1000 + i}',
        }
        for i in range(1, 6)
    ]
    extra_sources = [
        {'url': 'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/'},
        {'url': 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=3'},
    ]
    reply = channels._channel_reply(long_ans, extra_sources, books)
    assert len(reply) <= 2000
    for src in extra_sources:
        assert src['url'] in reply
    first_para = reply.split('\n\n', 1)[0]
    assert first_para.endswith(('.', '!', '?', '…'))

    # 2. Single book mentioned in answer with empty sources still preserves OPAC detail URL.
    single_book = [{
        'id': 1967,
        'title': '10 năm Olympic cơ học',
        'author': 'Đào Huy Bích',
        'year': '1998',
        'kind': 'books',
        'url': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967',
    }]
    single_reply = channels._channel_reply('Cuốn 10 năm Olympic cơ học do Đào Huy Bích biên soạn năm 1998.', [], single_book)
    assert 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967' in single_reply

    # 3. Inline HTTPS URL near truncation boundary is never sliced in half.
    inline_url = 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=12'
    near_limit = ('A' * 1920) + ' xem ' + inline_url + ' để biết thêm.'
    sliced_reply = channels._channel_reply(near_limit, [{'url': 'https://lic.ut.edu.vn/'}])
    assert len(sliced_reply) <= 2000
    assert ('https://opacthuvien.ut.edu.vn/' not in sliced_reply) or (inline_url in sliced_reply)
    assert sliced_reply.endswith('\nNguồn thư viện:\nhttps://lic.ut.edu.vn/')

    # 4. Markdown bold & links converted cleanly for plain-text chat; unsafe URLs rejected.
    md_reply = channels._channel_reply(
        '**Hướng dẫn tra cứu**\n\nXem [Nguồn 1](https://lic.ut.edu.vn/huong-dan/) ngay.',
        [
            {'url': 'http://insecure.example/'},
            {'url': 'https://user:pass@evil.example/'},
            {'url': 'https://localhost/internal'},
            {'url': 'https://lic.ut.edu.vn/huong-dan/'},
        ],
    )
    assert '**' not in md_reply and '](' not in md_reply
    assert 'https://lic.ut.edu.vn/huong-dan/' in md_reply
    assert 'insecure.example' not in md_reply and 'evil.example' not in md_reply and 'localhost' not in md_reply


def test_channel_real_rag_faq_and_dialog_memory_multi_turn_accuracy(tmp_path, monkeypatch):
    from unittest.mock import patch

    from app.main import create_app

    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    for key, val in {
        'MESSENGER_APP_SECRET': 'rag-msgr-secret',
        'MESSENGER_VERIFY_TOKEN': 'rag-verify',
        'MESSENGER_PAGE_ID': 'rag-page',
        'MESSENGER_PAGE_ACCESS_TOKEN': 'rag-page-token',
        'MESSENGER_GRAPH_VERSION': 'v27.0',
        'ZALO_APP_ID': 'rag-app',
        'ZALO_OA_ID': 'rag-oa',
        'ZALO_OA_SECRET_KEY': 'rag-zalo-secret',
        'ZALO_ACCESS_TOKEN': 'rag-zalo-token',
    }.items():
        monkeypatch.setenv(key, val)

    sent_texts = []

    def handler(request):
        sent_texts.append(json.loads(request.content)['message']['text'])
        if request.url.host == 'graph.facebook.com':
            return httpx.Response(200, json={'message_id': f'm-{len(sent_texts)}', 'recipient_id': 'u'})
        return httpx.Response(200, json={'error': 0, 'data': {'message_id': f'z-{len(sent_texts)}'}})

    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))

    with (
        patch('app.services.opac_availability._fetch', side_effect=service.IntegrationError('Offline')),
        TestClient(create_app(tmp_path, testing=True)) as client,
    ):
        now_ms = int(time.time() * 1000)

        def ask_zalo(sender, mid, text):
            stamp = str(now_ms)
            raw = json.dumps({
                'app_id': 'rag-app', 'event_name': 'user_send_text', 'timestamp': stamp,
                'sender': {'id': sender}, 'recipient': {'id': 'rag-oa'},
                'message': {'msg_id': mid, 'text': text},
            }).encode()
            sig = hashlib.sha256(b'rag-app' + raw + stamp.encode() + b'rag-zalo-secret').hexdigest()
            res = client.post('/api/webhooks/zalo', content=raw, headers={'x-zevent-signature': 'mac=' + sig})
            assert res.status_code == 200
            return sent_texts[-1]

        # 1. Campus hours + "ở đó" follow-up via dialog_memory (including zero-width char sanitization)
        r1 = ask_zalo('reader-hours', 'h-1', '\u200bGiờ mở cửa hôm nay cơ sở 1')
        assert 'https://' in r1 and 'cơ sở 1' in r1.lower()
        r2 = ask_zalo('reader-hours', 'h-2', 'Ở đó thứ bảy có mở không?')
        assert '08:30' in r2 and '16:30' in r2 and 'https://' in r2

        # 2. Book search -> unrelated turn -> shelf return + recap via dialog_memory
        r3 = ask_zalo('reader-books', 'b-1', 'Tìm sách Olympic cơ học')
        assert '10 năm Olympic cơ học' in r3 and 'https://' in r3
        ask_zalo('reader-books', 'b-2', 'Thư viện mở cửa lúc mấy giờ?')
        r4 = ask_zalo('reader-books', 'b-3', 'Quay lại cuốn lúc đầu, tác giả là ai?')
        assert 'Đào Huy Bích' in r4 and 'https://' in r4
        r5 = ask_zalo('reader-books', 'b-4', 'Tóm tắt cuộc trò chuyện')
        assert 'Olympic' in r5

        # 3. Advanced year-filtered search via dialog_memory
        r6 = ask_zalo('reader-adv', 'a-1', 'Tìm sách Olympic cơ học xuất bản từ năm 1995 đến 2000')
        assert '10 năm Olympic cơ học' in r6 and 'https://' in r6

        # 4. Messenger GET_STARTED postback clears stale session context
        def ask_messenger(sender, mid, *, text=None, postback=None):
            ev = {'sender': {'id': sender}, 'recipient': {'id': 'rag-page'}, 'timestamp': now_ms}
            if postback is not None:
                ev['postback'] = postback
            else:
                ev['message'] = {'mid': mid, 'text': text}
            raw = json.dumps({'object': 'page', 'entry': [{'id': 'rag-page', 'messaging': [ev]}]}).encode()
            sig = 'sha256=' + hmac.new(b'rag-msgr-secret', raw, hashlib.sha256).hexdigest()
            res = client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig})
            assert res.status_code == 200
            return sent_texts[-1]

        ask_messenger('reader-gs', 'gs-1', text='Tìm sách Olympic cơ học')
        welcome = ask_messenger('reader-gs', 'gs-2', postback={'mid': 'pb-gs', 'payload': 'GET_STARTED', 'title': 'Bắt đầu'})
        assert 'Trợ lý Thư viện UTH' in welcome
        after_gs = ask_messenger('reader-gs', 'gs-3', text='Tóm tắt cuộc trò chuyện')
        assert 'Chưa có sách' in after_gs


def test_channel_batch_runs_distinct_senders_concurrently_while_preserving_per_sender_order(webhook):
    import threading

    client, _, sends = webhook
    now_ms = int(time.time() * 1000)

    db_calls = []
    orig_db = client.app.state.db

    @contextmanager
    def counted_db():
        db_calls.append(1)
        with orig_db() as conn:
            yield conn

    client.app.state.db = counted_db

    lock = threading.Lock()
    active = {'now': 0, 'max': 0}
    sender_a_order = []
    two_active = threading.Event()

    def concurrent_answer(text, history=None):
        with lock:
            active['now'] += 1
            active['max'] = max(active['max'], active['now'])
            if active['now'] >= 2:
                two_active.set()
            if text.startswith('A-'):
                sender_a_order.append((text, len(history or [])))
        try:
            if not text.startswith('A-'):
                two_active.wait(timeout=1.0)
            else:
                time.sleep(0.02)
            return {'answer': f'OK {text}', 'sources': [{'url': 'https://lic.ut.edu.vn/'}]}
        finally:
            with lock:
                active['now'] -= 1

    client.app.state.answer = concurrent_answer
    batch = [
        {'sender': {'id': 'sender-A'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'c-a1', 'text': 'A-1'}},
        {'sender': {'id': 'sender-B'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'c-b1', 'text': 'B-1'}},
        {'sender': {'id': 'sender-C'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'c-c1', 'text': 'C-1'}},
        {'sender': {'id': 'sender-A'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'c-a2', 'text': 'A-2'}},
    ]
    raw = json.dumps({'object': 'page', 'entry': [{'id': 'page', 'messaging': batch}]}).encode()
    sig = 'sha256=' + hmac.new(b'test-secret', raw, hashlib.sha256).hexdigest()
    assert client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': sig}).status_code == 200

    assert len(sends) == 4
    # Distinct senders actually overlapped concurrently.
    assert active['max'] >= 2
    # Same sender's messages ran strictly in order, and turn 2 saw turn 1 in history.
    assert sender_a_order == [('A-1', 0), ('A-2', 2)]
    # 1 batch claim + 4 final status updates = 5 DB calls (down from 12 in the old 3-calls/msg serial design).
    assert len(db_calls) == 5


def _sign_messenger(raw: bytes, secret: str = 'test-secret') -> str:
    return 'sha256=' + hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()


def _sign_zalo(raw: bytes, stamp: str, app_id: str = 'app', secret: str = 'zalo-secret') -> str:
    return 'mac=' + hashlib.sha256(app_id.encode('utf-8') + raw + stamp.encode('ascii') + secret.encode('utf-8')).hexdigest()


def _assert_no_broken_urls(output: str, allowed_urls: set[str], max_len: int) -> None:
    import re

    assert len(output) <= max_len, f'output exceeded max_len={max_len}: len={len(output)}'
    # Must never leave a clipped scheme fragment like "https:", "https:/", or "https://"
    assert not re.search(r'https?:/{0,2}(?:\s|$|…)', output), f'clipped URL scheme fragment in: {output!r}'
    # Must never glue an ellipsis directly onto a URL without whitespace/delimiter separation.
    assert not re.search(r'(?:https?://|www\.)[^\s)>\]]+…', output), f'glued ellipsis on URL in: {output!r}'
    found = re.findall(r'(?:https?://|(?<![A-Za-z0-9_])www\.)[^\s)>\]]+', output)
    for raw_url in found:
        cleaned = raw_url.rstrip('.,;:!?')
        assert cleaned in allowed_urls or raw_url in allowed_urls, (
            f'broken or truncated URL {raw_url!r} in output={output!r} (max_len={max_len})'
        )


def test_channel_replay_cache_cap_and_ttl_eviction(webhook, monkeypatch):
    client, answers, sends = webhook
    runtime = channels._get_runtime(client.app.state)
    clock = [1000.0]
    monkeypatch.setattr(channels.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(channels, 'MAX_REPLAY_ENTRIES', 8)

    # Flood 30 unique payload hashes -> strictly capped at MAX_REPLAY_ENTRIES at every step.
    for i in range(30):
        clock[0] += 0.1
        assert runtime.mark_payload_seen('messenger', f'payload-hash-{i}') is True
        assert len(runtime.payload_replays) <= 8

    assert len(runtime.payload_replays) == 8
    # Oldest entries evicted; newest 8 remain blocked as replays.
    for i in range(22):
        assert runtime.is_payload_replayed('messenger', f'payload-hash-{i}') is False
    for i in range(22, 30):
        assert runtime.is_payload_replayed('messenger', f'payload-hash-{i}') is True
        assert runtime.mark_payload_seen('messenger', f'payload-hash-{i}') is False

    # Advance past TTL -> expired entries swept and hash can be accepted again.
    clock[0] += channels.REPLAY_CACHE_TTL_SECONDS + 1.0
    assert runtime.is_payload_replayed('messenger', 'payload-hash-29') is False
    assert len(runtime.payload_replays) == 0
    assert runtime.mark_payload_seen('messenger', 'payload-hash-29') is True

    # End-to-end signed Messenger webhook flood stays strictly bounded.
    channels.clear_sessions()
    monkeypatch.setattr(channels, 'GLOBAL_RATE_LIMIT', 100)
    now_ms = int(time.time() * 1000)
    for i in range(14):
        clock[0] += 0.1
        raw = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': f'flood-u-{i}'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': f'flood-mid-{i}', 'text': f'Hỏi {i}'},
            }]}],
        }).encode()
        res = client.post('/api/webhooks/messenger', content=raw, headers={'x-hub-signature-256': _sign_messenger(raw)})
        assert res.status_code == 200
        assert len(runtime.payload_replays) <= 8
    assert len(answers) == 14 and len(sends) == 14


def test_channel_claimed_events_cache_cap_and_ttl_eviction(webhook, monkeypatch):
    client, _, _ = webhook
    runtime = channels._get_runtime(client.app.state)
    clock = [2000.0]
    monkeypatch.setattr(channels.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(channels, 'MAX_REPLAY_ENTRIES', 8)

    for i in range(25):
        clock[0] += 0.1
        runtime.mark_events_claimed([f'event-key-{i}'])
        assert len(runtime.claimed_events) <= 8

    assert len(runtime.claimed_events) == 8
    for i in range(17):
        assert runtime.is_event_claimed(f'event-key-{i}') is False
    for i in range(17, 25):
        assert runtime.is_event_claimed(f'event-key-{i}') is True

    # Advance past TTL -> all claimed entries expire and sweep cleanly.
    clock[0] += channels.REPLAY_CACHE_TTL_SECONDS + 1.0
    assert runtime.is_event_claimed('event-key-24') is False
    assert len(runtime.claimed_events) == 0
    runtime.mark_events_claimed(['event-key-24'])
    assert runtime.is_event_claimed('event-key-24') is True


def test_channel_rate_limit_table_cap_ttl_and_burst_sustained_enforcement(webhook, monkeypatch):
    client, _, _ = webhook
    runtime = channels._get_runtime(client.app.state)
    clock = [3000.0]
    monkeypatch.setattr(channels.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(channels, 'MAX_TRACKED_SENDERS', 10)
    monkeypatch.setattr(channels, 'GLOBAL_RATE_LIMIT', 500)

    # 1. High-cardinality fake sender flood must never grow sender_hits unboundedly.
    for i in range(60):
        clock[0] += 0.05
        assert runtime.check_rate_limit(f'fake-sender-{i}') == 'allow'
        assert len(runtime.sender_hits) <= 10
    assert len(runtime.sender_hits) == 10

    # 2. TTL eviction removes expired tracked senders once window passes.
    clock[0] += channels.RATE_LIMIT_WINDOW_SECONDS + 1.0
    assert runtime.check_rate_limit('fresh-sender-after-ttl') == 'allow'
    assert len(runtime.sender_hits) == 1

    # 3. Burst and sustained per-sender limiting remain strictly enforced.
    runtime.clear()
    sender = 'burst-sender'
    results = [runtime.check_rate_limit(sender) for _ in range(channels.SENDER_RATE_LIMIT + 4)]
    assert results[:channels.SENDER_RATE_LIMIT] == ['allow'] * channels.SENDER_RATE_LIMIT
    assert results[channels.SENDER_RATE_LIMIT] == 'sender_notify'
    assert results[channels.SENDER_RATE_LIMIT + 1:] == ['drop', 'drop', 'drop']

    # Mid-window sustained traffic stays dropped (no duplicate notify).
    clock[0] += channels.RATE_LIMIT_WINDOW_SECONDS / 2.0
    assert runtime.check_rate_limit(sender) == 'drop'

    # After full sliding window passes, sender is allowed again.
    clock[0] += (channels.RATE_LIMIT_WINDOW_SECONDS / 2.0) + 1.0
    assert runtime.check_rate_limit(sender) == 'allow'

    # 4. Global rate limit bounds global_hits and rejects rotating fake senders.
    runtime.clear()
    monkeypatch.setattr(channels, 'GLOBAL_RATE_LIMIT', 6)
    monkeypatch.setattr(channels, 'MAX_TRACKED_SENDERS', 4)
    decisions = [runtime.check_rate_limit(f'rot-{i}') for i in range(15)]
    assert decisions[:6] == ['allow'] * 6
    assert decisions[6:] == ['drop'] * 9
    assert len(runtime.global_hits) <= 6
    assert len(runtime.sender_hits) <= 4
    clock[0] += channels.RATE_LIMIT_WINDOW_SECONDS + 1.0
    assert runtime.check_rate_limit('rot-after-window') == 'allow'


def test_channel_session_memory_caps_ttl_and_sender_lock_cleanup(webhook, monkeypatch):
    client, _, _ = webhook
    state = client.app.state
    runtime = channels._get_runtime(state)
    clock = [4000.0]
    monkeypatch.setattr(channels.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(channels, '_CHANNEL_SESSIONS_MAX', 6)

    # 1. Max sessions cap under unique-sender flood.
    for i in range(15):
        clock[0] += 0.1
        channels._append_session_turn(state, 'messenger', f'sess-user-{i}', f'Câu hỏi {i}', {'answer': f'Trả lời {i}'})
        assert len(runtime.sessions) <= 6
    assert len(runtime.sessions) == 6
    assert channels._get_session_history(state, 'messenger', 'sess-user-0') == []
    assert len(channels._get_session_history(state, 'messenger', 'sess-user-14')) == 2

    # 2. Max turns cap + per-turn field length caps.
    runtime.clear()
    for i in range(10):
        clock[0] += 0.1
        channels._append_session_turn(
            state,
            'messenger',
            'long-conv-user',
            f'u{i}-' + ('x' * 1400),
            {'answer': f'a{i}-' + ('y' * 2000), 'context_query': f'q{i}-' + ('z' * 500)},
        )
    history = channels._get_session_history(state, 'messenger', 'long-conv-user')
    assert len(history) <= channels._CHANNEL_HISTORY_MAX_TURNS
    assert len(history) >= 2
    for turn in history:
        if turn['role'] == 'user':
            assert len(turn['content']) <= 1000
        else:
            assert len(turn['content']) <= 1500
            assert len(turn.get('context_query', '')) <= 300

    # 3. Max chars cap per session (when configured by Round-2 hardening).
    max_chars_cap = getattr(channels, '_CHANNEL_SESSION_MAX_CHARS', None)
    assert max_chars_cap is not None and max_chars_cap > 0
    total_chars = sum(len(str(t.get('content', ''))) + len(str(t.get('context_query', ''))) for t in history)
    assert total_chars <= max_chars_cap

    # 4. Session TTL eviction.
    clock[0] += channels._CHANNEL_SESSION_TTL + 1.0
    expired_history, expired_summary = channels._get_session(state, 'messenger', 'long-conv-user')
    assert expired_history == []
    assert expired_summary.shelves == []
    assert expired_summary.first_ids == []
    assert len(runtime.sessions) == 0

    # 5. Per-sender lock map cleanup / no leak after many unique senders (including exceptions).
    lock_map = getattr(runtime, '_active_sender_locks', None)
    if lock_map is None:
        lock_map = getattr(runtime, 'sender_locks', None)
    assert lock_map is not None
    for i in range(60):
        with runtime.sender_lock(f'unique-lock-sender-{i}'):
            assert f'unique-lock-sender-{i}' in lock_map
    assert len(lock_map) == 0

    with pytest.raises(RuntimeError, match='boom'), runtime.sender_lock('failing-sender'):
        raise RuntimeError('boom')
    assert len(lock_map) == 0
    # Re-acquiring after exception must not deadlock.
    with runtime.sender_lock('failing-sender'):
        pass
    assert len(lock_map) == 0


def test_channel_error_sanitization_malformed_inputs_and_db_failures(webhook, monkeypatch, caplog):
    import logging

    from app.database.shared import Conflict

    client, _, sends = webhook
    secret_sentries = (
        'SECRET-DB-DSN-991',
        'SECRET-CONFLICT-PG-992',
        'SECRET-UPSTREAM-500-993',
        'SECRET-BAD-TOKEN-994',
        'SECRET-ASSISTANT-ERR-995',
        'SECRET-OS-PATH-996',
    )
    now_ms = int(time.time() * 1000)
    http_responses = []

    with caplog.at_level(logging.DEBUG, logger='app.api.channels'):
        # 1. Malformed JSON payloads (valid signatures) never leak parser/traceback internals.
        malformed_payloads = (
            b'{"object": "page", ',
            b'{"object": "page", "entry": [], "x": NaN}',
            b'{"object": "page", "entry": [], "x": Infinity}',
            b'{' * 1500 + b'}' * 1500,
            b'\xff\xfe\xfd',
        )
        for bad_raw in malformed_payloads:
            r_msgr = client.post(
                '/api/webhooks/messenger',
                content=bad_raw,
                headers={'x-hub-signature-256': _sign_messenger(bad_raw)},
            )
            assert r_msgr.status_code == 400
            http_responses.append(r_msgr.text)

            r_zalo = client.post(
                '/api/webhooks/zalo',
                content=bad_raw,
                headers={'x-zevent-signature': _sign_zalo(bad_raw, str(now_ms))},
            )
            assert r_zalo.status_code == 403
            http_responses.append(r_zalo.text)

        # 2. Malformed headers & oversized payloads rejected cleanly.
        valid_raw = messenger_body()
        valid_sig = _sign_messenger(valid_raw)
        r_dup_sig = client.post(
            '/api/webhooks/messenger',
            content=valid_raw,
            headers=[('x-hub-signature-256', valid_sig), ('x-hub-signature-256', valid_sig)],
        )
        assert r_dup_sig.status_code == 403
        http_responses.append(r_dup_sig.text)

        r_bad_cl = client.post(
            '/api/webhooks/messenger',
            content=valid_raw,
            headers={'x-hub-signature-256': valid_sig, 'content-length': 'not-a-number'},
        )
        assert r_bad_cl.status_code == 400
        http_responses.append(r_bad_cl.text)

        oversized = b'{"object":"page","entry":[]}' + (b' ' * (channels.MAX_BODY + 16))
        r_big = client.post(
            '/api/webhooks/messenger',
            content=oversized,
            headers={'x-hub-signature-256': _sign_messenger(oversized)},
        )
        assert r_big.status_code == 413
        http_responses.append(r_big.text)

        # 3. Invalid header token (CRLF / non-ASCII) never leaks token in logs.
        monkeypatch.setenv('MESSENGER_PAGE_ACCESS_TOKEN', f'bad\r\n{secret_sentries[3]}')
        raw_tok = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'tok-user'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': 'tok-1', 'text': 'Hỏi giờ'},
            }]}],
        }).encode()
        r_tok = client.post('/api/webhooks/messenger', content=raw_tok, headers={'x-hub-signature-256': _sign_messenger(raw_tok)})
        assert r_tok.status_code == 200
        http_responses.append(r_tok.text)
        monkeypatch.setenv('MESSENGER_PAGE_ACCESS_TOKEN', 'test-token')

        # 4. Upstream 500 with traceback + secret in response body never leaks.
        def failing_upstream(request):
            return httpx.Response(500, text=f'Traceback (most recent call last): {secret_sentries[2]}')

        monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(failing_upstream)))
        raw_500 = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'err-500-user'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': 'err-500-1', 'text': 'Tra cứu'},
            }]}],
        }).encode()
        r_500 = client.post('/api/webhooks/messenger', content=raw_500, headers={'x-hub-signature-256': _sign_messenger(raw_500)})
        assert r_500.status_code == 200
        http_responses.append(r_500.text)

        # 5. Assistant exception with secret never leaks to response or logs.
        client.app.state.answer = lambda text: (_ for _ in ()).throw(ValueError(f'Traceback: {secret_sentries[4]}'))
        raw_ans = json.dumps({
            'object': 'page',
            'entry': [{'id': 'page', 'messaging': [{
                'sender': {'id': 'err-ans-user'}, 'recipient': {'id': 'page'},
                'timestamp': now_ms, 'message': {'mid': 'err-ans-1', 'text': 'Tra cứu'},
            }]}],
        }).encode()
        r_ans = client.post('/api/webhooks/messenger', content=raw_ans, headers={'x-hub-signature-256': _sign_messenger(raw_ans)})
        assert r_ans.status_code == 200
        http_responses.append(r_ans.text)

        # 6. DB errors (sqlite3.OperationalError, Conflict, OSError) never leak DSN/messages.
        for exc_obj in (
            sqlite3.OperationalError(f'db error {secret_sentries[0]}'),
            Conflict(f'pg conflict {secret_sentries[1]}'),
            OSError(f'disk failure {secret_sentries[5]}'),
        ):
            @contextmanager
            def broken_db(err=exc_obj):
                raise err
                yield

            client.app.state.db = broken_db
            assert channels._claim(client.app.state, 'messenger', 'u-db', f'mid-{type(exc_obj).__name__}') is None
            assert channels._claim_batch(client.app.state, 'messenger', [('ek-1', 'uncertain'), ('ek-2', 'uncertain')]) == set()
            channels._status(client.app.state, 'ek-1', 'sent')
            assert channels._read_stored_token(broken_db, 'zalo') is None
            channels._save_stored_token(broken_db, 'zalo', 'at', 'rt', now_ms)

    log_blob = ' '.join(
        f"{rec.getMessage()} {getattr(rec, 'error_type', '')} {rec.exc_text or ''}" for rec in caplog.records
    )
    delivered_blob = ' '.join(req.content.decode('utf-8', 'ignore') for req in sends)
    combined = ' '.join(http_responses) + ' ' + log_blob + ' ' + delivered_blob
    assert 'Traceback' not in combined
    for sentry in secret_sentries:
        assert sentry not in combined


def test_channel_truncate_clean_url_boundaries_punctuation_and_unicode():
    # 1. Exact character-by-character boundary sweep across a URL (before, straddling, exact end).
    url_1 = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967'
    prefix = 'Tra cứu tài liệu tại '
    text_1 = f'{prefix}{url_1} để xem chi tiết mượn trả.'
    url_start = len(prefix)
    url_end = url_start + len(url_1)
    for max_len in range(max(0, url_start - 4), url_end + 8):
        out = channels._truncate_clean(text_1, max_len)
        _assert_no_broken_urls(out, {url_1}, max_len)

    # 2. Multiple URLs in Vietnamese multi-byte prose: sweep every cut point from 0 to full length.
    url_a = 'https://lic.ut.edu.vn/gio-mo-cua/'
    url_b = 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=3'
    url_c = 'https://lic.ut.edu.vn/quy-dinh-muon-tra/'
    multi_text = (
        f'Thư viện Trường Đại học Giao thông vận tải TP.HCM cập nhật lịch tại {url_a}. '
        f'Hướng dẫn chi tiết ở ({url_b}), và quy định mượn trả tại {url_c}; mời bạn tham khảo!'
    )
    allowed_multi = {url_a, url_b, url_c}
    for max_len in range(len(multi_text) + 3):
        out = channels._truncate_clean(multi_text, max_len)
        _assert_no_broken_urls(out, allowed_multi, max_len)
        out.encode('utf-8')  # must remain valid UTF-8

    # 3. Trailing punctuation variations: '.', ')', ',', ';' right after URL.
    base_url = 'https://lic.ut.edu.vn/huong-dan/tra-cuu'
    for punct in ('.', ')', ',', ';'):
        sample = f'Xem chi tiết ({base_url}{punct} sau đó đối chiếu thẻ sinh viên hợp lệ.'
        cut_start = sample.index('https://') - 2
        cut_end = sample.index('https://') + len(base_url) + 4
        for max_len in range(cut_start, cut_end):
            out = channels._truncate_clean(sample, max_len)
            _assert_no_broken_urls(out, {base_url}, max_len)

    # 4. Tight budget / single URL starting at index 0.
    solo_url = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=987654321'
    for max_len in (0, 1, 3, 5, 8, 12, 25, len(solo_url) - 1, len(solo_url), len(solo_url) + 5):
        out = channels._truncate_clean(solo_url, max_len)
        _assert_no_broken_urls(out, {solo_url}, max_len)
    assert channels._truncate_clean(solo_url, len(solo_url)) == solo_url

    # 5. http://, bare www., >512-char URLs, and boundary right after a URL (no glued ellipsis).
    http_url = 'http://opac.ut.edu.vn/catalog/record?id=445566&format=full'
    http_text = f'Thông tin tra cứu tại {http_url} vẫn còn hiệu lực.'
    for max_len in range(15, len(http_text) + 2):
        _assert_no_broken_urls(channels._truncate_clean(http_text, max_len), {http_url}, max_len)

    www_url = 'www.ut.edu.vn/thu-vien/huong-dan-tra-cuu-opac'
    www_text = f'Xem thêm tại {www_url} để biết lịch phục vụ.'
    for max_len in range(8, len(www_text) + 2):
        _assert_no_broken_urls(channels._truncate_clean(www_text, max_len), {www_url}, max_len)

    long_url = 'https://opacthuvien.ut.edu.vn/opac/search?' + '&'.join(f'p{i}=v{i:04d}' for i in range(60))
    assert len(long_url) > 550
    long_text = f'Kết quả: {long_url} kết thúc.'
    _assert_no_broken_urls(channels._truncate_clean(long_text, 560), {long_url}, 560)

    short_url = 'https://lic.ut.edu.vn/a'
    edge_text = f'Xem {short_url} và đọc tiếp quy định mượn trả.'
    for delta in (0, 1, 2, 3):
        budget = len(f'Xem {short_url}') + delta
        _assert_no_broken_urls(channels._truncate_clean(edge_text, budget), {short_url}, budget)


def test_channel_reply_markdown_links_book_and_source_citations_under_tight_budgets(monkeypatch):
    # 1. Markdown links, bold text, unclosed links, and unsafe schemes.
    url_guide = 'https://lic.ut.edu.vn/huong-dan/'
    url_faq = 'https://lic.ut.edu.vn/faq/muon-tra/'
    md_answer = (
        '**Hướng dẫn Thư viện UTH**\n\n'
        f'Xem [Cổng hướng dẫn]({url_guide}) và [Câu hỏi thường gặp]({url_faq}). '
        'Liên kết hỏng [không đóng](https://broken.example/unclosed và '
        '[không an toàn](http://plain.example/x).'
    )
    reply_md = channels._channel_reply(
        md_answer,
        [
            {'url': url_guide},  # already inline -> must not be duplicated unnecessarily
            {'url': 'javascript:alert(1)'},
            {'url': 'https://user:pass@evil.example/'},
            {'url': 'https://localhost/internal'},
        ],
    )
    assert '**' not in reply_md and '](' not in reply_md
    assert 'plain.example' not in reply_md and 'evil.example' not in reply_md and 'localhost' not in reply_md
    assert 'broken.example' not in reply_md
    _assert_no_broken_urls(reply_md, {url_guide, url_faq}, channels.MAX_REPLY_CHARS)
    assert url_guide in reply_md and url_faq in reply_md

    # 2. Book + source citation links under tight budgets never slice URLs or exceed MAX_REPLY_CHARS.
    books = [
        {
            'id': i,
            'title': f'Giáo trình Kỹ thuật Hàng hải và Logistics chuyên sâu tập {i}',
            'author': 'PGS. TS. Nguyễn Văn Mẫu',
            'year': str(2020 + i),
            'kind': 'books' if i % 2 else 'digital',
            'url': f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={5000 + i}',
        }
        for i in range(1, 6)
    ]
    sources = [
        {'url': 'https://lic.ut.edu.vn/quy-dinh-muon-tra/'},
        {'url': 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=5'},
    ]
    allowed_all = {b['url'] for b in books} | {s['url'] for s in sources}
    long_intro = ('Thư viện UTH cung cấp nhiều giáo trình chuyên ngành với bản in và bản điện tử. ' * 20).strip()

    for budget in (2000, 500, 260, 140, 80):
        monkeypatch.setattr(channels, 'MAX_REPLY_CHARS', budget)
        reply = channels._channel_reply(long_intro, sources, books)
        _assert_no_broken_urls(reply, allowed_all, budget)

        # Answer without books + sources under tight budgets.
        reply_src_only = channels._channel_reply(long_intro, sources, None)
        _assert_no_broken_urls(reply_src_only, {s['url'] for s in sources}, budget)

        # Empty answer with sources under tight budgets.
        reply_empty_ans = channels._channel_reply('', sources, None)
        _assert_no_broken_urls(reply_empty_ans, {s['url'] for s in sources}, budget)


def test_channel_concurrent_multi_sender_bursts_parallel_and_race_free(webhook):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    client, _, sends = webhook
    now_ms = int(time.time() * 1000)

    state_lock = threading.Lock()
    active_global = {'now': 0, 'max': 0}
    active_by_sender: dict[str, int] = {}
    max_active_by_sender: dict[str, int] = {}
    seen_history_by_sender: dict[str, list[tuple[str, int]]] = {}
    parallel_barrier = threading.Barrier(3)
    barrier_hit = threading.Event()

    def parallel_answer(text, history=None):
        sender_tag, seq_str = text.split(':', 1)
        with state_lock:
            active_global['now'] += 1
            active_global['max'] = max(active_global['max'], active_global['now'])
            cur_s = active_by_sender.get(sender_tag, 0) + 1
            active_by_sender[sender_tag] = cur_s
            max_active_by_sender[sender_tag] = max(max_active_by_sender.get(sender_tag, 0), cur_s)
            seen_history_by_sender.setdefault(sender_tag, []).append((seq_str, len(history or [])))
        try:
            # First turn from first 3 distinct senders must overlap simultaneously at the barrier.
            if seq_str == '1' and sender_tag in ('msgr-0', 'msgr-1', 'zalo-0') and not barrier_hit.is_set():
                try:
                    parallel_barrier.wait(timeout=2.0)
                    barrier_hit.set()
                except threading.BrokenBarrierError:
                    pass
            return {
                'answer': f'Reply for {sender_tag}:{seq_str}',
                'sources': [{'url': 'https://lic.ut.edu.vn/'}],
            }
        finally:
            with state_lock:
                active_global['now'] -= 1
                active_by_sender[sender_tag] -= 1

    client.app.state.answer = parallel_answer

    jobs = []
    # 4 Messenger senders x 2 turns + duplicate replay of turn 1 for each sender
    for s in range(4):
        sid = f'msgr-{s}'
        for turn in (1, 2):
            raw = json.dumps({
                'object': 'page',
                'entry': [{'id': 'page', 'messaging': [{
                    'sender': {'id': sid}, 'recipient': {'id': 'page'},
                    'timestamp': now_ms + turn, 'message': {'mid': f'{sid}-m{turn}', 'text': f'{sid}:{turn}'},
                }]}],
            }).encode()
            sig = _sign_messenger(raw)
            jobs.append(('messenger', raw, {'x-hub-signature-256': sig}))
            if turn == 1:
                jobs.append(('messenger', raw, {'x-hub-signature-256': sig}))  # concurrent exact replay

    # 2 Zalo senders x 2 turns + duplicate replay of turn 1
    for s in range(2):
        sid = f'zalo-{s}'
        for turn in (1, 2):
            stamp = str(now_ms + turn)
            raw = json.dumps({
                'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
                'sender': {'id': sid}, 'recipient': {'id': 'oa'},
                'message': {'msg_id': f'{sid}-z{turn}', 'text': f'{sid}:{turn}'},
            }).encode()
            sig = _sign_zalo(raw, stamp)
            jobs.append(('zalo', raw, {'x-zevent-signature': sig}))
            if turn == 1:
                jobs.append(('zalo', raw, {'x-zevent-signature': sig}))  # concurrent exact replay

    # The first Zalo request is job 13. With only eight slots, Messenger
    # replies and same-sender lock waiters can starve the three-way barrier.
    # Release the entire burst together, including all six duplicate requests.
    launch = threading.Barrier(len(jobs))

    def fire(job):
        ch, payload_bytes, headers = job
        url = '/api/webhooks/messenger' if ch == 'messenger' else '/api/webhooks/zalo'
        launch.wait(timeout=10)
        return client.post(url, content=payload_bytes, headers=headers).status_code

    with client, ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        statuses = list(pool.map(fire, jobs))

    assert all(code == 200 for code in statuses)
    # Proves genuine cross-sender parallelism (at least 3 senders ran simultaneously).
    assert barrier_hit.is_set() and active_global['max'] >= 3
    # Same-sender lock prevents overlapping execution for any individual sender.
    assert all(m == 1 for m in max_active_by_sender.values())
    # Exact dedup: 6 senders x 2 unique turns = 12 deliveries despite 6 concurrent duplicate replays.
    assert len(sends) == 12
    # Each sender saw 0 history on its first executed turn and 2 entries on its second turn (no cross-sender leak).
    assert len(seen_history_by_sender) == 6
    for sid, calls in seen_history_by_sender.items():
        assert len(calls) == 2
        assert sorted(seq for seq, _ in calls) == ['1', '2'], f'unexpected turns for {sid}: {calls}'
        assert [hist_len for _, hist_len in calls] == [0, 2], f'unexpected history progression for {sid}: {calls}'
    with client.app.state.db() as conn:
        rows = conn.execute('SELECT status FROM channel_events').fetchall()
        assert len(rows) == 12 and all(r['status'] == 'sent' for r in rows)


def test_channel_postgres_compatible_storage_paths(webhook, monkeypatch, tmp_path):
    client, _, sends = webhook
    monkeypatch.setenv('ZALO_APP_SECRET_KEY', 'pg-oauth-secret')
    monkeypatch.setenv('ZALO_REFRESH_TOKEN', 'pg-refresh-v1')
    monkeypatch.setenv('ZALO_ACCESS_TOKEN', 'pg-expired-access')

    pg_db_path = tmp_path / 'pg_compat.sqlite'
    # Pre-create tables matching Alembic 0001_library.sql (Postgres runtime must never run DDL or query sqlite_master).
    init_conn = sqlite3.connect(pg_db_path)
    with init_conn:
        init_conn.execute(
            'CREATE TABLE channel_events ('
            'event_key TEXT PRIMARY KEY, channel TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL)'
        )
        init_conn.execute(
            'CREATE TABLE channel_tokens ('
            'channel TEXT PRIMARY KEY, access_token TEXT NOT NULL, '
            "refresh_token TEXT NOT NULL DEFAULT '', expires_at INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL)"
        )
    init_conn.close()

    executed_sql: list[str] = []

    class StrictPostgresProxy:
        postgres = True

        def __init__(self, conn: sqlite3.Connection):
            self._conn = conn

        def _validate_sql(self, query: str) -> None:
            upper = ' '.join(query.upper().split())
            executed_sql.append(upper)
            assert 'SQLITE_MASTER' not in upper, f'Postgres path must not query sqlite_master: {query}'
            assert 'CREATE TABLE' not in upper, f'Postgres path must not execute runtime DDL: {query}'
            assert 'INSERT OR IGNORE' not in upper, f'Postgres path must use ON CONFLICT DO NOTHING, not INSERT OR IGNORE: {query}'

        def execute(self, query: str, params=()):
            if query in ('BEGIN', 'BEGIN IMMEDIATE'):
                return None
            self._validate_sql(query)
            return self._conn.execute(query, params)

        def executemany(self, query: str, rows):
            self._validate_sql(query)
            return self._conn.executemany(query, rows)

    @contextmanager
    def pg_db():
        conn = sqlite3.connect(pg_db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield StrictPostgresProxy(conn)
        finally:
            conn.close()

    channels.clear_sessions()
    client.app.state.db = pg_db
    now_ms = int(time.time() * 1000)

    def pg_handler(request):
        sends.append(request)
        if request.url.host == 'oauth.zaloapp.com':
            return httpx.Response(200, json={
                'access_token': 'pg-fresh-token',
                'refresh_token': 'pg-refresh-v2',
                'expires_in': 90000,
            })
        if request.url.host == 'openapi.zalo.me':
            if request.headers.get('access_token') == 'pg-expired-access':
                return httpx.Response(200, json={'error': -216, 'message': 'Expired'})
            return httpx.Response(200, json={'error': 0, 'data': {'message_id': 'pg-z-1'}})
        return httpx.Response(200, json={'message_id': 'pg-m-1', 'recipient_id': 'r'})

    monkeypatch.setattr(channels, '_client', lambda: httpx.Client(transport=httpx.MockTransport(pg_handler)))

    # 1. Single Messenger event claim + status update on Postgres path.
    raw_single = json.dumps({
        'object': 'page',
        'entry': [{'id': 'page', 'messaging': [{
            'sender': {'id': 'pg-u1'}, 'recipient': {'id': 'page'},
            'timestamp': now_ms, 'message': {'mid': 'pg-m1', 'text': 'Tra cứu đơn'},
        }]}],
    }).encode()
    assert client.post('/api/webhooks/messenger', content=raw_single, headers={'x-hub-signature-256': _sign_messenger(raw_single)}).status_code == 200

    # 2. Multi-event Messenger batch claim + status update on Postgres path.
    raw_batch = json.dumps({
        'object': 'page',
        'entry': [{'id': 'page', 'messaging': [
            {'sender': {'id': 'pg-u2'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'pg-m2', 'text': 'Lô 1'}},
            {'sender': {'id': 'pg-u3'}, 'recipient': {'id': 'page'}, 'timestamp': now_ms, 'message': {'mid': 'pg-m3', 'text': 'Lô 2'}},
        ]}],
    }).encode()
    assert client.post('/api/webhooks/messenger', content=raw_batch, headers={'x-hub-signature-256': _sign_messenger(raw_batch)}).status_code == 200

    # 3. Duplicate event key after clearing in-memory cache still deduplicates via Postgres ON CONFLICT DO NOTHING.
    channels.clear_sessions()
    assert channels._claim(client.app.state, 'messenger', 'pg-u1', 'pg-m1') is None

    # 4. Zalo OAuth token read/refresh/persist on Postgres path.
    stamp = str(now_ms)
    raw_zalo = json.dumps({
        'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
        'sender': {'id': 'pg-zu1'}, 'recipient': {'id': 'oa'},
        'message': {'msg_id': 'pg-z1', 'text': 'Giờ mở cửa'},
    }).encode()
    assert client.post('/api/webhooks/zalo', content=raw_zalo, headers={'x-zevent-signature': _sign_zalo(raw_zalo, stamp)}).status_code == 200

    # 5. Stats & readiness queries work cleanly on Postgres without sqlite_master.
    stats = channels.channel_event_stats(pg_db)
    assert stats['total'] == 4 and stats['sent'] == 4
    assert stats['by_channel']['messenger']['sent'] == 3
    assert stats['by_channel']['zalo']['sent'] == 1
    readiness = channels.channel_readiness(pg_db)
    assert readiness['zalo'] is True and readiness['zalo_auto_refresh'] is True
    stored = channels._read_stored_token(pg_db, 'zalo')
    assert stored is not None and stored['access_token'] == 'pg-fresh-token'
    assert any('ON CONFLICT' in sql for sql in executed_sql)


def test_channel_security_headers_duplicate_zalo_sig_and_verify_params(webhook, monkeypatch):
    client, _, _ = webhook
    now_ms = int(time.time() * 1000)

    # 1. messenger_verify rejects duplicate query parameters and emits safe headers on valid verify.
    ok_verify = client.get('/api/webhooks/messenger?hub.mode=subscribe&hub.verify_token=verify&hub.challenge=chal_123')
    assert ok_verify.status_code == 200 and ok_verify.text == 'chal_123'
    assert ok_verify.headers.get('cache-control') == 'no-store'
    assert ok_verify.headers.get('x-content-type-options') == 'nosniff'

    dup_mode = client.get('/api/webhooks/messenger?hub.mode=subscribe&hub.mode=subscribe&hub.verify_token=verify&hub.challenge=chal_123')
    assert dup_mode.status_code == 403
    dup_tok = client.get('/api/webhooks/messenger?hub.mode=subscribe&hub.verify_token=verify&hub.verify_token=other&hub.challenge=chal_123')
    assert dup_tok.status_code == 403
    dup_chal = client.get('/api/webhooks/messenger?hub.mode=subscribe&hub.verify_token=verify&hub.challenge=a&hub.challenge=b')
    assert dup_chal.status_code == 400

    # 2. zalo_webhook rejects duplicate x-zevent-signature headers.
    stamp = str(now_ms)
    raw_zalo = json.dumps({
        'app_id': 'app', 'event_name': 'user_send_text', 'timestamp': stamp,
        'sender': {'id': 'dup-z-u1'}, 'recipient': {'id': 'oa'},
        'message': {'msg_id': 'dup-z-1', 'text': 'Xin chào'},
    }).encode()
    sig = _sign_zalo(raw_zalo, stamp)
    dup_zalo = client.post(
        '/api/webhooks/zalo',
        content=raw_zalo,
        headers=[('x-zevent-signature', sig), ('x-zevent-signature', sig)],
    )
    assert dup_zalo.status_code == 403

    # 3. register_verifier_route sets strict response security headers.
    monkeypatch.setenv('ZALO_VERIFIER_FILENAME', 'zalo_verifierTest1234.html')
    monkeypatch.setenv('ZALO_SITE_VERIFICATION', 'token_12345678')
    verifier_app = FastAPI()
    channels.register_verifier_route(verifier_app)
    with TestClient(verifier_app) as vclient:
        res = vclient.get('/zalo_verifierTest1234.html')
        assert res.status_code == 200
        assert res.headers.get('x-frame-options') == 'DENY'
        assert res.headers.get('x-content-type-options') == 'nosniff'
        assert res.headers.get('cache-control') == 'no-store'
        assert "default-src 'none'" in (res.headers.get('content-security-policy') or '')


def test_channel_dialog_memory_hardening_and_redos_bounds(tmp_path):
    from app.services import dialog_memory

    # 1. ReDoS immunity & output length bound on _safe_echo.
    t0 = time.perf_counter()
    safe = dialog_memory._safe_echo('[' * 5000 + '](https://evil.example/x)')
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 100.0
    assert len(safe) <= dialog_memory.MAX_SAFE_ECHO_CHARS
    assert 'https://' not in safe

    # 2. CR/LF sanitization in _personal thesis preserves valid JSON roundtrip.
    summary = dialog_memory.Summary()
    dialog_memory._personal(
        'Hãy nhớ tôi đang làm khóa luận về hệ thống\r\ngiả mạo',
        dialog_memory.normalize('Hãy nhớ tôi đang làm khóa luận về hệ thống\r\ngiả mạo'),
        summary,
        dialog_memory.Profile(),
    )
    reloaded = dialog_memory.Summary.model_validate_json(summary.model_dump_json())
    assert '\r' not in reloaded.thesis and '\n' not in reloaded.thesis

    # 3. Adversarial reply structures never crash update() and never alias first_ids.
    for bad_reply in (
        'not-a-dict',
        {'mode': 'catalog', 'books': ['bad-item'], 'list_book_ids': [1]},
        {'mode': 'catalog', 'books': [{'id': 10**25}], 'list_book_ids': [10**25]},
        {'mode': 'catalog', 'books': [{'id': 1}, {'id': 2}], 'list_book_ids': [1] + list(range(1, 50_000))},
    ):
        dialog_memory.update(summary, 'Tìm sách kiểm thử', bad_reply)

    assert len(summary.shelves) <= dialog_memory.MAX_SHELVES
    assert summary.shelves and summary.first_ids is not summary.shelves[0].ids
    compacted = dialog_memory.compact_summary(summary)
    assert isinstance(compacted, dialog_memory.Summary)
    assert len(compacted.shelves) <= dialog_memory.MAX_SHELVES

    # 4. profile_for tolerates corrupt / oversized DB JSON cleanly.
    db_path = tmp_path / 'mem_corrupt.sqlite3'
    conn = sqlite3.connect(db_path)
    with conn:
        conn.execute('CREATE TABLE reader_memory (user_id INTEGER PRIMARY KEY, profile TEXT NOT NULL)')
        conn.execute('INSERT INTO reader_memory(user_id, profile) VALUES (1, ?)', ('{not-json',))
        conn.execute('INSERT INTO reader_memory(user_id, profile) VALUES (2, ?)', ('{"major":"' + ('a' * 20_000) + '"}',))
    try:
        assert dialog_memory.profile_for(conn, 1) == dialog_memory.Profile()
        assert dialog_memory.profile_for(conn, 2) == dialog_memory.Profile()
    finally:
        conn.close()
