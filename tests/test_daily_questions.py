"""Questions readers put in their own words, found by asking sets of new questions and reading every answer."""
import pytest
from app.main import create_app
from app.services.asked_subject import books_to_compare
from app.services.assistant import answer_question, names_a_fee
from app.services.availability import _says_yes_to_something_else
from app.services.catalog import BookInput, save_book
from app.services.everyday import plain_chat, tidy
from app.services.followup import offer_comparison
from app.services.knowledge import today
from app.services.rag_service import normalize
from app.services.study import study_answer
from fastapi.testclient import TestClient


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('LLM_PROVIDER', 'none')
        patch.setenv('ENABLE_VECTORS', 'false')
        with TestClient(create_app(tmp_path_factory.mktemp('daily'), testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as built:
            with built.app.state.db() as db:
                for number, title in enumerate(['Sức bền vật liệu', 'Kinh tế vi mô', 'Kinh tế vi mô 2', 'Lý thuyết điều khiển phi tuyến', 'Trạm thu phí tự động']):
                    save_book(db, BookInput(title=title, author='Tác giả', year='2020', kind='books', checked_at=today(), published=True,
                                            source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={900 + number}'))
            yield built


@pytest.mark.parametrize(('question', 'expected'), [
    ('sách trong giỏ của em đâu rồi', 'Website không có giỏ sách'),
    ('đăng ký mượn lúc nửa đêm được không', 'bất cứ lúc nào'),
    ('sách có dán nhãn đỏ có mượn về được không', 'ý nghĩa màu nhãn'),
    ('em muốn mua lại sách của thư viện', 'bán hoặc thanh lý sách'),
    ('thư viện có thanh lý sách cũ không', 'bán hoặc thanh lý sách'),
    ('gửi mail cho thư viện mấy ngày thì trả lời', 'thời gian trả lời'),
    ('xem câu trả lời của thủ thư ở đâu', 'chưa có hộp thư với thủ thư'),
    ('có được mang con nhỏ vào không', 'trẻ em đi cùng'),
    ('vào thư viện có phải cởi giày không', 'cởi giày'),
    ('sách em mượn có người vẽ bậy sẵn rồi em có bị phạt không', 'báo thủ thư ngay khi thấy'),
    ('chatbot này có lưu lại câu em hỏi không', 'Thông tin của bạn chỉ dùng'),
    ('web này của trường hay của ai', 'nhóm sinh viên UTH'),
    ('mượn sách rồi mà đọc không kịp phải làm sao', 'gia hạn'),
    ('từ ký túc xá qua thư viện xa không', 'Võ Oanh'),
    ('em gia hạn 1 lần rồi giờ muốn giữ tiếp', 'gia hạn được 1 lần'),
    ('em cần giấy xác nhận đã trả hết sách', 'giấy xác nhận không nợ sách'),
    ('ra trường có cần trả hết sách không', 'giấy xác nhận không nợ sách'),
    ('sắp tốt nghiệp cần xác nhận thư viện', 'giấy xác nhận không nợ sách'),
    ('tốt nghiệp rồi có được mượn sách không', 'cựu sinh viên'),
    ('mượn sách làm khóa luận tốt nghiệp thì được mấy cuốn', 'tối đa 5 cuốn'),
    ('mượn sách để viết tiểu luận được bao nhiêu cuốn', 'tối đa 5 cuốn'),
    ('mượn báo cáo thực tập về nhà được không', 'tại thư viện'),
    ('câu lạc bộ sách gồm những ai', 'câu lạc bộ hay sự kiện'),
    ('clb đọc sách sinh hoạt khi nào', 'câu lạc bộ hay sự kiện'),
    ('tuần lễ sách tổ chức khi nào', 'câu lạc bộ hay sự kiện'),
    ('quá hạn một ngày sách tham khảo phạt bao nhiêu', '1.000đ'),
    ('bây giờ mượn sách được không', 'nhận sách tại quầy'),
    ('sách em mượn hôm 10/12 thì bao giờ phải trả', 'Hãy đăng nhập'),
])
def test_library_questions_get_their_own_answer(client, question, expected):
    answer = answer_question(client.app.state, question, [])
    assert expected in answer['answer'] and not answer.get('books'), answer['answer'][:300]


@pytest.mark.parametrize('message', ['kiếm giùm em cuốn sức bền vật liệu', 'tìm dùm mình cuốn sức bền vật liệu', 'tim gium em cuon suc ben vat lieu'])
def test_do_it_for_me_words_are_all_the_same(client, message):
    assert [book['title'] for book in client.post('/api/chat', json={'message': message}).json()['books']] == ['Sức bền vật liệu']
    assert normalize(plain_chat(message)).split()[1] == 'giup'


@pytest.mark.parametrize(('message', 'title'), [('sách về điều khiển phi tuyến', 'Lý thuyết điều khiển phi tuyến'), ('tài liệu về trạm thu phí', 'Trạm thu phí tự động')])
def test_a_subject_that_holds_the_letters_of_a_fee_is_searched(client, message, title):
    assert title in [book['title'] for book in client.post('/api/chat', json={'message': message}).json()['books']]


def test_a_library_fee_beside_a_book_request_is_still_seen():
    assert names_a_fee(normalize('sách logistics và phí trễ hạn'), 'sách logistics và phí trễ hạn')
    assert not names_a_fee(normalize('sách về chi phí xây dựng'), 'sách về chi phí xây dựng')
    assert not names_a_fee(normalize('sách phi công'), 'sách phi công')


@pytest.mark.parametrize(('message', 'request_'), [
    ('so sánh giúp em 2 cuốn kinh tế vi mô', 'Tìm 2 cuốn sách về kinh tế vi mô'),
    ('so sánh các giáo trình nguyên lý kế toán', 'Tìm 2 cuốn giáo trình về nguyên lý kế toán'),
    ('so sánh cuốn 1 và cuốn 2', None),
    ('so sánh hai cuốn này', None),
    ('so sánh sách giấy và ebook', None),
])
def test_books_to_compare(message, request_):
    assert books_to_compare(message) == request_


def test_comparing_on_a_subject_leads_to_the_comparison(client):
    reply = client.post('/api/chat', json={'message': 'so sánh giúp em 2 cuốn kinh tế vi mô'}).json()
    assert len(reply['books']) == 2 and reply['suggestions'][0] == 'So sánh cuốn số 1 và cuốn số 2'
    history = [{'role': 'user', 'content': 'so sánh giúp em 2 cuốn kinh tế vi mô'},
               {'role': 'assistant', 'content': reply['answer'], 'summary': reply['summary'], 'book_ids': [book['id'] for book in reply['books']]}]
    assert 'Đối chiếu theo biểu ghi' in client.post('/api/chat', json={'message': reply['suggestions'][0], 'history': history}).json()['answer']
    assert offer_comparison('tìm sách kinh tế vi mô', {'answer': '', 'books': [1, 2]}) == {'answer': '', 'books': [1, 2]}


@pytest.mark.parametrize(('message', 'parts'), [
    ('lập kế hoạch ôn thi kinh tế vi mô 2 tuần', ('Ngày 1–4', 'Ngày 5–9', 'Ngày 10–14', 'lỗi sai')),
    ('lộ trình học kinh tế vi mô trong 10 ngày', ('Ngày 1–3', 'Ngày 7–10', 'dự án nhỏ')),
    ('lộ trình học kinh tế vi mô 3 tuần', ('Tuần 1:', 'Tuần 3:')),
    ('lộ trình học kinh tế vi mô 1 ngày', ('từ 3 ngày đến 52 tuần',)),
    ('lộ trình học kinh tế vi mô 60 tuần', ('từ 3 ngày đến 52 tuần',)),
])
def test_study_plans_also_fit_the_last_days_before_an_exam(client, message, parts):
    answer = study_answer(client.app.state, message)['answer']
    assert all(part in answer for part in parts), answer


def test_exercises_are_pointed_to_and_not_made_up(client):
    reply = study_answer(client.app.state, 'tạo giúp em câu hỏi ôn tập môn kinh tế vi mô')
    assert '**kinh tế vi mô**' in reply['answer'] and reply['suggestions'][0] == 'Tìm sách bài tập kinh tế vi mô'


@pytest.mark.parametrize(('message', 'meant'), [
    ('đăng ký giúp em cuốn sức bền vật liệu', 'đăng ký mượn cuốn sức bền vật liệu'),
    ('đăng ký tài khoản giúp em', 'đăng ký tài khoản giúp em'),
    ('em muốn xem đồ án tốt nghiệp mẫu ngành cầu đường', 'đồ án tốt nghiệp ngành cầu đường'),
])
def test_requests_put_in_a_plain_form(message, meant):
    assert meant.split(maxsplit=1)[1] in tidy(message)


@pytest.mark.parametrize(('question', 'expected'), [
    ('em tính mượn sách mà không biết bắt đầu từ đâu', 'Bạn đăng ký trên website'),
    ('em mượn 3 cuốn rồi mượn thêm được nữa không', 'tối đa 5 cuốn'),
    ('em mượn sách ngoại văn về nhà được không', 'mang sách giấy về nhà'),
    ('em muốn đổi số điện thoại đã đăng ký', 'chưa cho tự đổi'),
    ('sách kỹ thuật để ở kệ nào', 'ký hiệu xếp giá'),
    ('trích dẫn sách theo chuẩn IEEE thế nào', 'tạo sẵn trích dẫn'),
    ('bao giờ thì thư viện nhắc hạn trả', 'Sách đang mượn'),
    ('sao hôm nay web load chậm thế', 'tải lại trang'),
    ('isbn là gì vậy bạn', 'mã số sách tiêu chuẩn'),
    ('sách tham khảo với giáo trình khác nhau gì', 'Giáo trình là sách chính'),
    ('mấy giờ thì thư viện vắng nhất', 'chưa có số liệu về lượng người'),
    ('quét mã qr trên sách để làm gì', 'mã QR dán trên sách'),
    ('cuốn này có bản tiếng anh không', 'cuốn nào'),
])
def test_questions_that_a_new_set_got_wrong(client, question, expected):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert expected in reply['answer'] and not reply['books'], reply['answer'][:300]


@pytest.mark.parametrize(('message', 'request_'), [
    ('có bài báo nào về xe tự lái không', 'Tìm bài báo về xe tự lái'),
    ('em sắp bảo vệ đồ án cần sách về phương pháp nghiên cứu', 'Tìm sách về phương pháp nghiên cứu'),
    ('em muốn luyện thi toeic 600', 'Tìm sách toeic'),
    ('em đang stress muốn tìm sách gì đó nhẹ nhàng', 'Tìm sách về kỹ năng sống'),
    ('thư viện có sách của thầy Nguyễn Văn Thịnh không', 'sách của Nguyễn Văn Thịnh'),
    ('em muốn xem khóa luận của khóa trước ngành logistics', 'khóa luận ngành logistics'),
])
def test_the_subject_is_found_behind_the_reason(message, request_):
    assert request_.lower() in tidy(message).lower()


@pytest.mark.parametrize(('message', 'thing'), [('thư viện có phòng chiếu phim không', 'phòng chiếu phim'), ('thu vien co khu vui choi khong', 'khu vui choi')])
def test_a_service_nobody_confirmed_is_named_and_not_guessed(client, message, thing):
    reply = client.post('/api/chat', json={'message': message}).json()
    assert f'**{thing}**' in reply['answer'] and '35.126.169' in reply['answer'] and reply['status'] == 'needs_confirmation'


def test_a_yes_has_to_be_about_what_was_asked():
    room = {'mode': 'faq', 'answer': 'Có. Thư viện có máy lạnh, ổ cắm điện, bàn ghế tự học.'}
    assert _says_yes_to_something_else(room, 'khu vui chơi')
    assert not _says_yes_to_something_else(room, 'phòng tự học')


def test_a_date_told_with_a_loan_is_not_a_book_to_look_for(client):
    answer = client.post('/api/chat', json={'message': 'sách em mượn hôm bữa giờ muốn giữ thêm mấy bữa nữa'}).json()
    assert 'gia hạn' in answer['answer'] and 'giỏ sách' not in answer['answer'] and not answer['books']


@pytest.mark.parametrize(('message', 'meant'), [
    ('tìm báo cáo tốt nghiệp về logistics', 'tìm khóa luận về logistics'),
    ('bao cao thuc tap nganh ke toan', 'khoa luan nganh ke toan'),
    ('mẫu báo cáo thực tập ngành kế toán', 'mẫu báo cáo thực tập ngành kế toán'),
    ('viết báo cáo thực tập về logistics cần sách gì', 'Tìm sách về logistics'),
    ('làm báo cáo thực tập ngành kế toán nên đọc sách gì', 'Tìm sách về kế toán'),
])
def test_a_report_on_a_subject_is_looked_up_among_the_theses(message, meant):
    assert tidy(message) == meant
