"""An answer about related equipment does not confirm the requested item."""
import httpx
import pytest
from app.main import create_app
from app.services import assistant, llm_service
from app.services.knowledge import published_rows
from fastapi.testclient import TestClient

from scripts.evaluate_rag_quality import _seed_public_faq_packs


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('LLM_PROVIDER', 'none')
        patch.setenv('ENABLE_VECTORS', 'false')
        app = create_app(tmp_path_factory.mktemp('availability'), testing=True)
        with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
            _seed_public_faq_packs(app)
            yield client


def ask(client, question):
    return client.post('/api/chat', json={'message': question}).json()


def check_unknown(reply, thing):
    assert reply['status'] == 'needs_confirmation', reply['answer']
    assert f'**{thing}**' in reply['answer'] and '35.126.169' in reply['answer']
    assert 'chưa có thông tin đã xác nhận' in reply['answer']


@pytest.mark.parametrize(('frame', 'thing'), [
    ('Thư viện có {} không?', 'máy tính lượng tử'),
    ('thư viện có {} không', 'máy tính bảng'),
    ('thu vien co {} ko', 'may tinh choi game'),
    ('trường có {} không', 'siêu máy tính'),
    ('Thư viện có {} không ạ?', 'máy giặt'),
    ('Dạ cho em hỏi thư viện có {} hong?', 'bàn bida'),
    ('thư viện có {} không', 'ổ cắm điện xe máy'),
    ('THU VIEN CO {} KHONG?', 'MANG 5G'),
    ('trong thư viện có {} không', 'ghế massage'),
    ('thư viện có {} ở cơ sở 2 không?', 'máy lạnh mini'),
    ('thu vien co {} tai co so 2 ko a', 'may tinh do hoa'),
    ('thư viện có {} trong thư viện không?', 'bàn ghế tự học ngoài trời'),
    ('Dạ, cho em hỏi trường có {} không ạ?', 'máy tính lượng tử'),
    ('thư viện có cung cấp {} không?', 'máy tính xách tay'),
    ('thư viện có {} không?', 'ổ cắm điện thông minh'),
    ('thư viện có {} không', 'máy tính nối mạng vệ tinh'),
    ('ở cơ sở 2 có {} không?', 'máy tính lượng tử'),
    ('có {} trong thư viện không?', 'máy tính bảng'),
    ('thư viện có {} không?', 'ổ cắm sạc xe đạp điện'),
    ('Dạ thư viện có {} không bạn?', 'ổ cắm điện công nghiệp'),
    ('Thư viện có {} không ạ em cảm ơn', 'ổ cắm điện sạc ô tô'),
    ('Thư viện có {} không? Em cảm ơn!', 'ổ cắm điện công suất lớn'),
    ('Thư viện có {} không?', 'phòng xông hơi'),
    ('Thư viện có {} không?', 'phòng đọc cách âm'),
    ('Thư viện có {} không?', 'máy tính để chơi game'),
])
def test_unconfirmed_item(client, frame, thing):
    check_unknown(ask(client, frame.format(thing)), thing)


@pytest.mark.parametrize('item', ['ổ cắm điện 1000W', 'máy tính RTX 4090'])
def test_numeric_qualifiers_are_checked_without_echoing_long_numbers(client, item):
    reply = ask(client, f'Thư viện có {item} không?')
    assert reply['status'] == 'needs_confirmation' and 'lic@ut.edu.vn' in reply['answer']
    assert '1000' not in reply['answer'] and '4090' not in reply['answer']


@pytest.mark.parametrize(('thing', 'text'), [
    ('ổ cắm để sạc điện thoại', 'ổ cắm'),
    ('máy lạnh', 'máy lạnh'), ('may lanh', 'máy lạnh'), ('điều hòa', 'máy lạnh'),
    ('ổ cắm điện', 'ổ cắm điện'), ('o cam', 'ổ cắm'), ('ổ điện', 'ổ cắm'),
    ('máy tính', 'tra cứu'), ('máy tính nối mạng', 'tra cứu'),
    ('máy tính tra cứu', 'tra cứu'), ('phòng tự học', 'tự học'),
    ('phòng đọc', 'thẻ'), ('kho sách', 'kho'), ('cơ sở dữ liệu', 'OPAC'),
    ('giờ mở cửa', 'Thứ Hai'), ('máy lạnh và ổ cắm điện', 'máy lạnh'),
    ('được mang laptop vào', 'laptop'), ('mở cửa chủ nhật', 'Chủ nhật'),
    ('máy tính cho sinh viên dùng', 'chọn máy'), ('app', 'website này'), ('fanpage', 'ho-tro-nhanh'),
    ('cơ sở ở Thủ Đức', 'P003'),
    ('máy tính dành cho sinh viên', 'chọn máy'), ('máy tính để tra cứu', 'tra cứu'),
    ('máy tính để học tập', 'học tập'), ('máy tính kết nối Internet', 'tra cứu'),
])
def test_supported_question(client, thing, text):
    reply = ask(client, f'Thư viện có {thing} không?')
    assert reply['status'] == 'answered' and text in reply['answer'], reply['answer']


@pytest.mark.parametrize(('thing', 'text'), [
    ('wifi', 'nối mạng'), ('máy in', 'photocopy'), ('photocopy', 'máy in'),
    ('phòng học nhóm', 'đặt phòng'), ('chỗ để xe', 'gửi xe'), ('tủ gửi đồ', 'tủ gửi đồ'),
    ('mượn liên thư viện', 'Bách khoa'), ('mất phí', 'phí'), ('cần thẻ', 'chắc'),
    ('tài liệu số', 'chủ đề'),
])
def test_existing_guidance(client, thing, text):
    assert text in ask(client, f'thư viện có {thing} không')['answer']


@pytest.mark.parametrize('thing', ['sách máy tính lượng tử', 'giáo trình Python', 'sách tiếng Anh'])
def test_catalogue(client, thing):
    assert ask(client, f'thư viện có {thing} không')['mode'] == 'catalog'


@pytest.mark.parametrize('mode', ['rag', 'fallback'])
def test_hybrid_selection(client, monkeypatch, mode):
    state = client.app.state
    row = next(r for r in published_rows(state.db) if r['category'] == 'facilities' and 'máy lạnh' in r['answer'])
    monkeypatch.setattr(state.settings, 'testing', False)
    monkeypatch.setenv('ENABLE_VECTORS', 'true')
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setattr(assistant, 'retrieve_knowledge', lambda *args, **kwargs: {
        'ranked': [(row, 0.72)], 'method': 'hybrid', 'degraded': False,
        'evidence': [{'source_id': row['id'], 'text': row['answer'], 'chunk_id': 'c1'}],
    })
    requests = []

    def choose(request):
        requests.append(request)
        return httpx.Response(200, json={'message': {'content': '{"answer":"1"}'}})

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(choose)))
    answers = []
    original = assistant.result

    def record(*args, **kwargs):
        reply = original(*args, **kwargs)
        answers.append(reply['mode'])
        return reply

    monkeypatch.setattr(assistant, 'result', record)
    thing = 'máy giặt' if mode == 'rag' else 'bàn bida'
    reply = ask(client, f'thư viện có {thing} không')
    assert requests and mode in answers
    check_unknown(reply, thing)


def test_closest_guide(client):
    from app.services.meant import reply_as_meant

    guide = assistant.result(assistant.CLOSEST_GUIDE + '**Máy tính**\n\nCó máy tính nối mạng.', 'needs_confirmation')
    reply = reply_as_meant(client.app.state, 'Thư viện có máy tính bảng không?', lambda _: guide)
    check_unknown(reply, 'máy tính bảng')


@pytest.mark.parametrize('question', [
    'trường mình có thư viện điện tử không', 'thu vien dien tu o dau', 'cách vào thư viện điện tử',
    'đăng ký tài khoản thư viện điện tử thế nào',
])
def test_electronic_library_is_the_digital_library(client, question):
    reply = ask(client, question)
    assert reply['status'] == 'answered' and 'thuvienso.ut.edu.vn' in str((reply['answer'], reply['sources']))


@pytest.mark.parametrize(('question', 'text'), [
    ('facebook của thư viện là gì', 'có đường dẫn Facebook'), ('zalo của thư viện là gì', 'chưa có địa chỉ Zalo'),
])
def test_social_channels(client, question, text):
    assert text in ask(client, question)['answer']


@pytest.mark.parametrize(('question', 'text'), [
    ('trường mình có thư viện điện tử không', 'thuvienso.ut.edu.vn'),
    ('thư viện có cho mượn sách về nhà không', 'về nhà'), ('thư viện có cho mang sách về không', 'về nhà'),
    ('thư viện có cơ sở dữ liệu nào không', 'ProQuest'),
])
def test_yes_no_wording_gets_the_guide_not_a_book_search(client, question, text):
    reply = ask(client, question)
    assert text in reply['answer'] and not reply.get('books') and 'Mình hiểu bạn muốn hỏi' not in reply['answer']


def test_known_question_is_not_replaced_by_a_title_inside_it(client):
    question = 'thư viện có cơ sở dữ liệu nào không'
    with client.app.state.db() as db:
        db.execute("UPDATE books SET title='Cơ sở dữ liệu' WHERE id=(SELECT MIN(id) FROM books WHERE published=TRUE)")
    reply = ask(client, question)
    assert 'ProQuest' in reply['answer'] and not reply.get('books')


@pytest.mark.parametrize('question', ['kiểm tra đạo văn ở đâu', 'thư viện có dịch vụ kiểm tra đạo văn không'])
def test_similarity_check_names_the_service(client, question):
    reply = ask(client, question)
    assert reply['status'] == 'needs_confirmation' and 'quét trùng lặp' in reply['answer']
    assert reply['sources'][0]['url'].endswith('/trung-tam-thong-tin-thu-vien/')
