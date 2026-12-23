"""Messages typed the way students chat: abbreviations, no accents, and the time pressure of an exam."""
import pytest
from app.main import create_app
from app.services.core_requests import core_request
from app.services.everyday import plain_chat, tidy
from app.services.nearest_question import with_accents
from app.services.rag_service import normalize
from app.services.reading_need import plain_need
from fastapi.testclient import TestClient


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('LLM_PROVIDER', 'none')
        patch.setenv('ENABLE_VECTORS', 'false')
        with TestClient(create_app(tmp_path_factory.mktemp('chat'), testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as built:
            yield built


@pytest.mark.parametrize(('message', 'meant'), [
    ('đk mượn rồi bao lâu lấy', 'đăng ký mượn rồi bao lâu lấy'),
    ('sách đk tự động', 'sách điều khiển tự động'),
    ('sách lý thuyết đk', 'sách lý thuyết điều khiển'),
    ('xoa tk dc k', 'xoa tai khoan duoc k'),
    ('sách tk web', 'sách thiết kế web'),
    ('sach kt vi mo', 'sach kinh te vi mo'),
    ('sách kt điện tử', 'sách kỹ thuật điện tử'),
    ('kt đạo văn ở đâu', 'kiểm tra đạo văn ở đâu'),
    ('có gt giải tích 2 không', 'có giáo trình giải tích 2 không'),
    ('sách gt vận tải', 'sách giao thông vận tải'),
    ('tl về logistics', 'tài liệu về logistics'),
    ('ad tl e với', 'ad trả lời em với'),
    ('phòng họp nhóm 5 ng', 'phòng họp nhóm 5 người'),
    ('trễ 5 ng phạt bn', 'trễ 5 ngày phạt bao nhiêu'),
    ('làm lại thẻ tv bn tiền', 'làm lại thẻ thư viện bao nhiêu tiền'),
    ('mượn ở cs1 trả cs3 dc k', 'mượn ở cơ sở 1 trả cơ sở 3 được k'),
    ('gv mượn bao lâu', 'giảng viên mượn bao lâu'),
    ('sách của tg nguyễn văn a', 'sách của tác giả nguyễn văn a'),
    ('xac nhan k no sach', 'xac nhan khong no sach'),
])
def test_an_abbreviation_is_read_by_the_words_around_it(message, meant):
    assert plain_chat(message) == meant


@pytest.mark.parametrize('message', ['tìm sách “TK máy”', 'sách ck kỹ', 'lv 1 có sách nào', 'sách GT của Nguyễn TK'])
def test_names_and_quoted_titles_stay_as_typed(message):
    assert plain_chat(message) == message


@pytest.mark.parametrize(('message', 'question'), [
    ('mượn sách quá hạn 1 tuần bị gì không', 'Trả sách trễ thì sao?'),
    ('mượn sách 2 tuần được không', 'Mượn sách được bao lâu?'),
    ('phạt bao nhiêu 1 ngày', 'Phí trễ hạn là bao nhiêu?'),
    ('sinh viên năm 1 làm thẻ ở đâu', 'Làm thẻ thư viện thế nào?'),
    ('thẻ thư viện làm mất bao lâu', 'Làm thẻ thư viện thế nào?'),
    ('em không nhận được mail reset mật khẩu', 'Không nhận được email đặt lại mật khẩu'),
    ('trả sách ngoài giờ được không', 'Trả sách ngoài giờ được không?'),
    ('thư viện có chi nhánh ở Củ Chi không', 'Thư viện UTH ở đâu?'),
    ('đọc báo tuổi trẻ ở thư viện được không', 'Đọc báo và tạp chí giấy ở đâu?'),
    ('em muốn đăng ký lớp tập huấn tìm tài liệu', 'Thư viện có lớp hướng dẫn khai thác cơ sở dữ liệu cho sinh viên mới không?'),
    ('đọc báo cáo thực tập ở thư viện được không', None),
])
def test_requests_that_used_to_miss(message, question):
    assert core_request(normalize(message), message) == question


@pytest.mark.parametrize(('message', 'request_'), [
    ('sắp thi kinh tế lượng rồi cứu', 'Sách ôn thi môn kinh tế lượng'),
    ('mai em thi giải tích rồi mà chưa học gì', 'Sách ôn thi môn giải tích'),
    ('3 ngày nữa thi xác suất thống kê', 'Sách ôn thi môn xác suất thống kê'),
    ('học mãi không vô môn cơ kỹ thuật phải làm sao', 'Tìm sách cơ kỹ thuật cho người mới bắt đầu'),
    ('gợi ý sách cho sinh viên logistics năm 1', 'Tìm sách về logistics'),
    ('sắp thi bằng lái xe', 'Tìm sách về luật giao thông đường bộ'),
    ('sắp thi rồi thư viện mở khuya không', None),
    ('sách cho sinh viên năm nhất', None),
    ('không hiểu câu trả lời', None),
])
def test_an_exam_or_a_hard_course_asks_for_books(message, request_):
    assert plain_need(message) == request_


@pytest.mark.parametrize(('message', 'request_'), [('co sach toeic k ad oi', 'Tim sach toeic'), ('sach nau an co k', 'Tim sach nau an'), ('sách python ad tìm giúp em với', 'Tìm sách python')])
def test_the_closing_words_are_no_part_of_the_subject(message, request_):
    assert tidy(message) in (request_, request_.removeprefix('Tim ').removeprefix('Tìm '))


def test_saturday_closing_time_needs_no_word_for_the_library(client):
    for message in ('toi t7 may h dong', 'tối thứ 7 mấy giờ đóng cửa'):
        assert 'Thứ Bảy' in client.post('/api/chat', json={'message': message}).json()['answer']


@pytest.mark.parametrize(('typed', 'written'), [
    ('the thu vien lam mat bao lau', 'thẻ thư viện làm mất bao lâu'),
    ('em mang com vo an duoc khong', 'em mang cơm vô ăn được không'),
    ('sao dang nhap hoai khong duoc', 'sao đăng nhập hoài không được'),
    ('xyzzy kubernetes', 'xyzzy kubernetes'),
    ('', ''),
])
def test_accents_are_put_back_for_the_comparison_of_meaning(typed, written):
    assert with_accents(typed) == written
