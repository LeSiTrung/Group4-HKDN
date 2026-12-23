"""Requests that carry more than a topic: kind of document, newest, exam practice, still on the shelf."""

import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.circulation import READ_ON_SITE, reads_on_site
from app.services.knowledge import today
from app.services.topic_request import (
    drop_lookalikes,
    names_topic,
    parse_stock_request,
    parse_topic_request,
)
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
THESIS = 'Dạng tài liệu: Luận án, luận văn'
BOOK = 'Dạng tài liệu: Sách truyền thống'
RECORDS = (
    ('Kinh tế vi mô', '2011', 'books', BOOK),
    ('Kinh tế vi mô', '2019', 'books', BOOK),
    ('Kinh tế vĩ mô', '2020', 'books', BOOK),
    ('Quản trị logistics và chuỗi cung ứng', '2022', 'books', BOOK),
    ('Giáo trình hàng hóa vận tải : Dùng cho ngành logistics', '2025', 'books', BOOK),
    ('Nâng cao chất lượng dịch vụ logistics tại cảng Cát Lái : Luận văn thạc sĩ', '2021', 'books', THESIS),
    ('Giải pháp phát triển logistics xanh : Khóa luận tốt nghiệp', '2023', 'books', THESIS),
    ('Đánh giá dịch vụ logistics cảng biển : Luận văn thạc sĩ', '2024', 'digital', 'Tài liệu số'),
    ('Tạp chí Giao thông vận tải (2020)', '2020', 'books', 'Dạng tài liệu: Báo tạp chí'),
    ('TOEIC practice tests', '2018', 'books', BOOK),
    ('Ngữ pháp TOEIC', '2016', 'books', BOOK),
    ('Kỹ thuật cảm biến', '2017', 'books', BOOK),
    ('Hướng dẫn điều khiển thiết bị bay', '2099', 'books', BOOK),
)


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path_factory.mktemp('topic-request'), testing=True)
    with TestClient(app, headers=HEADERS) as built:
        with app.state.db() as db:
            for number, (title, year, kind, description) in enumerate(RECORDS):
                host = 'https://thuvienso.ut.edu.vn/items/' if kind == 'digital' else 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId='
                save_book(db, BookInput(title=title, author='Tác giả', year=year, kind=kind, description=description,
                                        source_url=f'{host}{700 + number}', checked_at=today(), published=True))
        yield built
    patch.undo()


def ask(client, question):
    response = client.post('/api/chat', json={'message': question})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(('question', 'topic', 'label', 'newest', 'exam', 'year'), [
    ('Luận văn về logistics', 'logistics', 'luận văn', False, False, 0),
    ('tìm giúp mình vài khoá luận về cảng biển', 'cảng biển', 'khóa luận', False, False, 0),
    ('Sách về logistics mới nhất', 'logistics', '', True, False, 0),
    ('Có sách ôn TOEIC không?', 'TOEIC', '', False, True, 0),
    ('Luận văn về logistics năm 2021', 'logistics', 'luận văn', False, False, 2021),
    ('Luận văn về logistics còn không', 'logistics', 'luận văn', False, False, 0),
    ('tìm luận văn thạc sĩ quản lý xây dựng năm 2022', 'quản lý xây dựng', 'luận văn', False, False, 2022),
    ('luận văn tài chính ngân hàng', 'tài chính ngân hàng', 'luận văn', False, False, 0),
    ('luan van co khi o to', 'co khi o to', 'luận văn', False, False, 0),
    ('luận văn của khoa kỹ thuật tàu thủy', 'kỹ thuật tàu thủy', 'luận văn', False, False, 0),
    ('luận văn khoa học máy tính', 'khoa học máy tính', 'luận văn', False, False, 0),
    ('giáo trình tư tưởng Hồ Chí Minh bản mới', 'tư tưởng Hồ Chí Minh', '', True, False, 0),
    ('10 cuốn sách mới nhất về trí tuệ nhân tạo', 'trí tuệ nhân tạo', '', True, False, 0),
])
def test_the_topic_is_separated_from_the_kind_and_order(question, topic, label, newest, exam, year):
    request = parse_topic_request(question)
    assert (request.topic, request.label, request.newest, request.exam, request.year) == (topic, label, newest, exam, year)


@pytest.mark.parametrize('question', [
    'luận văn của khóa trước', 'Tìm luận văn khóa luận', 'Mượn luận văn về nhà được không?', 'Luận văn nộp ở đâu', 'Tải luận văn thế nào',
    'Đồ án nào hay', 'Sách kinh tế vi mô', 'Thư viện mở cửa lúc mấy giờ?', 'Luận văn về',
    'Tìm “Luận văn về logistics”', 'Luận văn là gì', 'So sánh luận văn và khóa luận',
])
def test_questions_about_using_documents_keep_their_own_route(question):
    assert parse_topic_request(question) is None


@pytest.mark.parametrize(('question', 'topic'), [
    ('Sách kinh tế vi mô còn không', 'kinh tế vi mô'),
    ('Còn sách kinh tế vi mô không ạ?', 'kinh tế vi mô'),
    ('Cuốn Kinh tế vi mô còn mượn được không?', 'Kinh tế vi mô'),
    ('Giáo trình Python còn mấy bản', 'Python'),
    ('Có sách sức bền vật liệu không còn hàng không', 'sức bền vật liệu'),
    ('con sach co hoc ket cau khong', 'co hoc ket cau'),
    ('Cuốn này còn không', ''),
    ('Cuốn số 1 còn không', ''),
    ('Sách tôi đặt còn không', ''),
    ('Còn cuốn nào khác không', ''),
    ('Sách nuôi dạy con không', ''),
    ('Sách về trẻ con không', ''),
    ('Luận văn còn mượn được không', ''),
])
def test_only_a_named_book_is_read_as_a_stock_question(question, topic):
    assert parse_stock_request(question) == topic


def test_theses_by_topic_come_before_other_kinds(client):
    reply = ask(client, 'Luận văn về logistics')
    titles = [book['title'] for book in reply['books']]
    assert all('Luận văn' in title for title in titles[:2])
    assert 'Khóa luận' in titles[2]
    assert not any('chuỗi cung ứng' in title for title in titles)
    assert 'Đọc tại thư viện' in reply['answer']


def test_newest_ignores_a_year_that_has_not_come(client):
    years = [book['year'] for book in ask(client, 'Sách về logistics mới nhất')['books']]
    assert years == sorted(years, reverse=True)
    assert years[0] == '2025'
    assert '2099' not in ask(client, 'Sách về điều khiển thiết bị bay mới nhất')['answer']


def test_exam_practice_leads_the_list(client):
    assert ask(client, 'Có sách ôn TOEIC không?')['books'][0]['title'] == 'TOEIC practice tests'


def test_a_missing_topic_is_said_plainly(client):
    reply = ask(client, 'Luận văn về nuôi tôm hùm')
    assert reply['status'] == 'not_found'
    assert reply['books'] == []


@pytest.mark.parametrize('question', ['Sách kinh tế vi mô còn không', 'Còn sách kinh tế vi mô không', 'Cuốn Kinh tế vi mô còn mượn được không'])
def test_stock_question_names_each_edition(client, question):
    reply = ask(client, question)
    assert [book['title'] for book in reply['books']] == ['Kinh tế vi mô'] * 2
    assert '(2011)' in reply['answer'] and '(2019)' in reply['answer']
    # Nobody has counted these copies, so the answer must not claim they are on the shelf.
    assert reply['status'] == 'needs_confirmation'
    assert 'hỏi thủ thư' in reply['answer']
    assert reply['suggestions'] == ['Mượn cuốn số 1']


def test_stock_question_puts_the_subject_before_the_intended_readers(client):
    titles = [book['title'] for book in ask(client, 'Còn sách nào về logistics không')['books']]
    assert titles[0] == 'Quản trị logistics và chuỗi cung ứng'


def test_stock_question_for_a_missing_book_shows_no_unrelated_record(client):
    reply = ask(client, 'Sách Nhà giả kim còn mấy cuốn')
    assert reply['status'] == 'not_found'
    assert reply['books'] == []


def test_an_acronym_is_not_a_word_that_lost_its_accents():
    books = [{'title': 'Bột khoáng cho bê tông nhựa'}, {'title': 'Dự án BOT và những bất cập'}]
    assert drop_lookalikes('BOT', books) == books[1:]
    assert drop_lookalikes('BOT', books[:1]) == books[:1]


def test_machine_learning_is_not_the_mechanics_of_machines():
    learning, mechanics, motors = ({'title': title, 'author': ''} for title in ('Mô hình học máy chủ động', 'Bài tập cơ học máy', 'Tài liệu môn học máy điện'))
    assert names_topic('học máy', [learning]) and not names_topic('học máy', [mechanics]) and not names_topic('machine learning', [motors])
    assert names_topic('cơ học máy', [mechanics])


def test_words_that_match_only_without_accents_are_dropped():
    def book(number, title):
        return {'id': number, 'title': title, 'subjects': '', 'description': '', 'kind': 'books'}

    macro, micro, sensor = book(1, 'Kinh tế vĩ mô'), book(2, 'Kinh tế vi mô'), book(3, 'Kỹ thuật cảm biến')
    assert drop_lookalikes('kinh tế vi mô', [macro, micro]) == [micro, macro]
    assert drop_lookalikes('cắm', [sensor]) == []
    # Typed without accents, every spelling is possible.
    assert drop_lookalikes('cam bien', [sensor]) == [sensor]


@pytest.mark.parametrize(('kind', 'description', 'expected'), [
    ('books', THESIS, True),
    ('books', 'Dạng tài liệu: Báo tạp chí', True),
    ('books', 'Dạng tài liệu: CD-ROM', True),
    ('books', BOOK, False),
    ('books', 'Hướng dẫn viết luận văn, khóa luận', False),
    ('digital', THESIS, False),
    ('books', None, False),
])
def test_only_the_recorded_form_decides_reading_on_site(kind, description, expected):
    assert reads_on_site({'kind': kind, 'description': description}) is expected


def test_a_thesis_cannot_leave_the_library(client):
    listed = ask(client, 'Luận văn về cảng Cát Lái')['books'][0]
    assert listed['circulation']['read_on_site'] is True
    assert listed['circulation']['borrowable'] is False
    account = client.post('/api/auth/register', json={
        'email': 'on-site@example.test', 'name': 'Bạn đọc thử', 'password': 'topic-request-password-1'})
    assert account.status_code == 201, account.text
    reserved = client.post(f'/api/circulation/books/{listed["id"]}/reserve')
    assert reserved.status_code == 422, reserved.text
    assert reserved.json()['detail'] == {'code': 'read_on_site', 'message': READ_ON_SITE}
    reply = ask(client, 'Mượn cuốn “Nâng cao chất lượng dịch vụ logistics tại cảng Cát Lái : Luận văn thạc sĩ”')
    assert 'thư viện' in reply['answer'] and reply.get('circulation_action') is None
    client.post('/api/auth/logout')
