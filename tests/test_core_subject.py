"""Requests for books whose subject is wrapped in other words, and guide entries that share no words with the message."""
import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.core_subject import searches_left, writer_left
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from app.services.topic_request import closest_first
from fastapi.testclient import TestClient

BOOKS = (('Giáo trình triết học Mác - Lênin', ''), ('Kế toán quản trị', ''), ('Lập trình Web bằng PHP', ''), ('Quy hoạch cảng hàng không', ''), ('Giáo trình bài giảng sức bền vật liệu', 'Phạm Ngọc Khánh'),
         ('Giáo trình Logistics', ''), ('Bài giảng kinh tế lượng', ''), ('Quản trị kinh doanh quốc tế', ''),
         ('Xây dựng chiến lược phát triển công ty', ''), ('Giáo trình tổ chức thi công xây dựng', ''), ('Kỹ thuật lập trình C', 'Phạm Văn Ất'), ('Nhập môn công nghệ thông tin', ''))


@pytest.fixture
def ask(tmp_path):
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            for number, (title, author) in enumerate(BOOKS, 1):
                save_book(db, BookInput(title=title, author=author, published=True, checked_at=today(), source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={800 + number}'))
            insert_knowledge(db, KnowledgeInput(
                title='Vật dụng', question='Có được mang laptop vào phòng đọc không?', aliases=['Mang sách vở vào phòng đọc'], keywords=['laptop', 'sách'], category='reading_room',
                answer='Bạn có thể mang laptop, sách, vở vào phòng đọc.', source_title='LIC', source_url='https://lic.ut.edu.vn/noi-quy-thu-vien/', checked_at=today(), status='reviewed_public', published=True))

        def reply(message):
            response = client.post('/api/chat', json={'message': message})
            assert response.status_code == 200, response.text
            return response.json()
        yield reply


@pytest.mark.parametrize('message, search', [
    ('cho em xin link tải giáo trình triết', 'Tìm sách về triết'),
    ('sách in năm mấy là mới nhất về AI vậy', 'Sách mới nhất về AI'),
    ('mình muốn xem sách theo ngành quản trị kinh doanh', 'Tìm sách về quản trị kinh doanh'),
    ('có gì cho dân xây dựng không ad', 'Tìm sách về xây dựng'),
    ('co sach nao cho dan ke toan khong', 'Tim sach ve ke toan'),
    ('hỏi xíu: sách bìa đỏ về logistics tên gì nhỉ', 'Tìm sách về logistics'),
])
def test_the_subject_is_left_once_the_words_around_it_go(message, search):
    assert searches_left(message)[0] == search


@pytest.mark.parametrize('message', ['thời tiết hôm nay thế nào', 'mượn sách rồi cho bạn khác mượn lại có sao ko', 'thư viện mở cửa mấy giờ', 'https://example.org/sách về logistics', 'sách ' * 200])
def test_nothing_is_left_of_other_messages(message):
    assert searches_left(message) == []


@pytest.mark.parametrize('message, title', [
    ('cho em xin link tải giáo trình triết', 'Giáo trình triết học Mác - Lênin'),
    ('cuốn sách nào mỏng dễ đọc về kinh tế', 'Bài giảng kinh tế lượng'),
    ('mình muốn xem sách theo ngành quản trị kinh doanh', 'Quản trị kinh doanh quốc tế'),
    ('hỏi xíu: sách bìa đỏ về logistics tên gì nhỉ', 'Giáo trình Logistics'),
    ('em học khoa CNTT năm 3 cần đọc gì', 'Nhập môn công nghệ thông tin'),
    ('giáo trình kế toán quản trị bản mới', 'Kế toán quản trị'),
    ('tìm cuốn nào có chữ hàng không trong tên', 'Quy hoạch cảng hàng không'),
    ('thầy bảo tìm cuốn sức bền vật liệu của Phạm Ngọc Khánh', 'Giáo trình bài giảng sức bền vật liệu'),
])
def test_wrapped_requests_find_their_books(ask, message, title):
    reply = ask(message)
    assert reply['status'] == 'answered' and title in [book['title'] for book in reply['books']], reply['answer']


def test_a_beginner_is_shown_the_books_on_the_subject_when_none_says_it_is_easy(ask):
    reply = ask('sách lập trình web cho người chưa biết gì')
    assert [book['title'] for book in reply['books']] == ['Lập trình Web bằng PHP'] and 'chưa xác nhận mức độ' in reply['answer']


def test_a_guide_entry_that_shares_no_words_does_not_answer(ask):
    assert 'laptop' not in ask('hỏi xíu: sách bìa đỏ về tâm linh tên gì nhỉ')['answer']
    assert 'laptop' in ask('mang laptop vào phòng đọc được không')['answer']


def test_other_books_of_the_writer_are_shown_when_the_one_asked_for_is_missing(ask):
    assert writer_left('sách java của Phạm Văn Ất') == ('java', 'Phạm Văn Ất')
    reply = ask('sách java của Phạm Văn Ất')
    assert reply['answer'].startswith('Mình chưa thấy tài liệu nào về **java** của **Phạm Văn Ất**') and [book['title'] for book in reply['books']] == ['Kỹ thuật lập trình C']


def test_going_to_a_campus_is_not_the_dark_theme(ask):
    assert 'Cơ sở 1' in ask('em ở quận 7 thì nên tới cơ sở nào')['answer']
    assert 'mặt trăng' in ask('web có nền tối không')['answer']


def test_construction_books_come_before_titles_that_only_use_the_verb():
    books = [{'id': place, 'title': title, 'subjects': '', 'kind': 'books'} for place, title in enumerate(('Xây dựng chiến lược phát triển công ty', 'Xây dựng nền tảng IIoT', 'Xây dựng cầu', 'Giáo trình tổ chức thi công xây dựng'))]
    assert [book['id'] for book in closest_first('xây dựng', books)][:2] == [2, 3]


@pytest.mark.parametrize('message, words', [
    ('thủ thư làm việc tới mấy giờ thứ 7', '08:30–16:30'), ('phạt tối đa bao nhiêu tiền', 'không đặt mức trần'), ('đang mượn 5 cuốn có đặt trước thêm được không', 'tối đa 5 cuốn'),
    ('cho hỏi muốn in luận văn thì ở đâu', 'máy in'), ('làm sao để mượn sách mà không cần tới quầy', 'đăng ký trên website'),
    ('mượn sách xong làm mất bìa thì sao', 'bồi thường'), ('hôm qua em trả sách rồi mà web vẫn hiện đang mượn', 'Trả sách và đóng phí là hai bước riêng'),
    ('hệ thống báo em nợ phí dù đã đóng', 'báo thủ thư tại quầy'), ('cho e xin số đt thư viện cơ sở 2', '(028) 35.126.169'), ('ai quản lý trang web này', 'nhóm sinh viên UTH')])
def test_service_questions_in_new_wording(ask, message, words):
    assert words in ask(message)['answer']
