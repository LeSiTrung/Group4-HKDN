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
    assert reply['status'] == 'needs_confirmation' and 'Turnitin' in reply['answer'] and 'courses.ut.edu.vn' in reply['answer']
    assert reply['sources'][0]['url'].endswith('/dich-vu-quet-trung-lap/')


@pytest.mark.parametrize(('question', 'text', 'page'), [
    ('Dùng thẻ gì để mượn sách?', 'thẻ của chính mình|thẻ học viên', 'quy-dinh-muon-tra'),
    ('Thư viện có hợp tác với trường khác không?', 'Bách khoa', 'lienthuvien'),
    ('Tra cứu sách trên OPAC có những cách nào?', 'Tìm nâng cao', 'OPAC.pdf'),
    ('Ký hiệu kho sách trong OPAC có nghĩa gì?', 'KS1V', 'OPAC.pdf'), ('KS2N là gì', 'ngoại văn', 'OPAC.pdf'),
    ('Làm sao biết sách còn hay đã mượn hết?', 'Rỗi', 'OPAC.pdf'),
    ('Thư viện có hỗ trợ xuất bản giáo trình không?', 'giấy phép xuất bản', 'xuat-ban'),
    ('Trang tài nguyên có gì để tải?', 'mẫu bìa', '/tai-nguyen/'),
    ('Trung tâm Thông tin – Thư viện là gì?', '09/12/2021', 'lich-su'),
    ('Thư viện có quy mô thế nào?', '261 chỗ', 'co-so-binh-thanh'), ('Thư viện có quy mô và hoạt động thế nào?', '700 chỗ', 'co-so'),
    ('OPAC có bao nhiêu tài liệu?', '10.491', 'opacthuvien'), ('CSDL EBOOK UT-XD và GIANT EBOOK có gì?', '2.600', '2024/11'),
    ('Thư viện số UTH có gì?', 'chín bộ sưu tập', 'thuvienso'), ('Số điện thoại nào của thư viện?', '38035654', 'lien-he'),
    ('Gửi yêu cầu hỗ trợ kỹ thuật cho trường thế nào?', 'Tạo hỗ trợ mới', 'support.ut.edu.vn'),
    ('Lịch học kỳ, đăng ký học phần xem ở đâu?', 'daotao.ut.edu.vn', 'daotao'),
    ('Trang thiết bị thư viện cơ sở 2 thế nào?', '84 chỗ', 'co-so-tp-thu-duc'),
])
def test_library_facts_name_their_page(client, question, text, page):
    reply = ask(client, question)
    assert reply['status'] == 'answered' and any(part in reply['answer'] for part in text.split('|')), reply['answer']
    assert page in str(reply['sources'])


@pytest.mark.parametrize(('question', 'text'), [
    ('thư viện có wifi không', 'Có. Thư viện có wifi'), ('mật khẩu wifi thư viện là gì', 'chưa có thông tin đã xác nhận về tên mạng và mật khẩu'),
    ('thư viện có máy in không', 'không có máy in và máy photocopy dành cho sinh viên'), ('photocopy ở đâu', 'không có máy in'),
    ('thư viện có tủ gửi đồ không', 'Có. Thư viện có tủ gửi đồ'), ('gửi xe ở đâu', 'sân trường'),
    ('thư viện có phòng học nhóm không', 'ra vào tự do'),
])
def test_what_the_team_saw_is_said_with_its_basis(client, question, text):
    reply = ask(client, question)
    assert reply['status'] == 'needs_confirmation' and text in reply['answer'], reply['answer']
    assert 'hóm phát triển website ghi nhận' in reply['answer']


def test_loan_answers_quote_the_dated_rules(client):
    assert '8 cuốn: 5 cuốn tiếng Việt và 3 cuốn ngoại văn' in ask(client, 'mượn tối đa mấy cuốn')['answer']
    assert '10 tài liệu' in ask(client, 'giảng viên được mượn tối đa mấy cuốn')['answer']
    assert '01/11/2022 ghi thời gian mượn về là 45 ngày' in ask(client, 'mượn sách được bao lâu')['answer']


def test_damage_reply_quotes_the_published_amounts(client):
    reply = ask(client, 'Làm mất hoặc làm hư hỏng sách thì bồi thường thế nào?')
    assert reply['status'] == 'needs_confirmation' and 'gấp 3 lần' in reply['answer'] and '10.000đ' in reply['answer']


@pytest.mark.parametrize('question', ['tìm sách xuất bản năm 2020', 'sách về cơ sở vật chất thư viện', 'tìm sách trang thiết bị điện'])
def test_library_facts_leave_book_searches_alone(client, question):
    assert ask(client, question)['mode'] == 'catalog'


def test_card_activation_and_shared_accounts(client):
    reply = ask(client, 'Kích hoạt thẻ sinh viên tích hợp ngân hàng thế nào?')
    assert reply['status'] == 'needs_confirmation' and 'ho-tro-kich-hoat-the' in reply['answer']
    # The shared e-book account is never read out on a public site.
    for question in ('CSDL EBOOK UT-XD và GIANT EBOOK có gì? Đăng nhập thế nào?', 'mật khẩu giant ebook là gì'):
        assert '123456' not in ask(client, question)['answer']
