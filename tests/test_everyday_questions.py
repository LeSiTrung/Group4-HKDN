"""Questions the way students type them: bare words, slang, dates, short forms and unquoted titles."""

from datetime import date

import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PRINT = 'Dạng tài liệu: Sách truyền thống\nChỉ số Phân loại thập phân Dewey: 005.133'
JOURNAL = 'Dạng tài liệu: Báo tạp chí'
BOOKS = (
    # title, author, year, kind, subjects, description
    ('Giáo trình lập trình python', 'Trần Đăng Hưng', '2024', 'books', 'Python; Tiếng Việt', PRINT),
    ('Python for Logistics Analysts', 'Ann Lee', '2021', 'digital', 'Logistics; Tiếng Anh', ''),
    ('Quản trị logistics', 'Lê Minh', '2023', 'books', 'Logistics; Tiếng Việt', PRINT),
    ('Logistics cảng biển', 'Phạm An', '2019', 'books', 'Logistics; Tiếng Việt', PRINT),
    ('Cơ học kết cấu . Tập 1', 'Lều Thọ Trình', '2006', 'books', 'Cơ học kết cấu', PRINT),
    ('Cơ học kết cấu . Tập 2', 'Lều Thọ Trình', '2007', 'books', 'Cơ học kết cấu', PRINT),
    ('Mạng máy tính', 'Ngạc Văn An', '2006', 'books', 'Mạng máy tính', PRINT),
    ('Nguyên lý máy', 'Đinh Gia Tường', '2003', 'books', 'Cơ khí', PRINT),
    ('Kinh tế vận tải', 'Nguyễn Hữu Hà', '2010', 'books', 'Kinh tế vận tải', PRINT),
    ('Kỹ năng mềm', 'Hoàng Yến', '2014', 'books', 'Kỹ năng sống', PRINT),
    ('Kiểm thử phần mềm', 'Vũ Hải', '2018', 'books', 'Phần mềm', PRINT),
    ('Nguyên lý kế toán', 'Phan Đức Dũng', '2012', 'books', 'Kế toán', PRINT),
    ('Kế toán quản trị', 'Phạm Văn Dược', '2009', 'books', 'Kế toán', PRINT),
    ('Kế toán chi phí', 'Huỳnh Lợi', '2016', 'books', 'Kế toán', PRINT),
    ('Tạp chí Kế toán (2017) : Xuất bản hàng tháng', '', '2017', 'books', 'Tạp chí; Kế toán', JOURNAL),
    ('Tạp chí Kế toán (2018) : Xuất bản hàng tháng', '', '2018', 'books', 'Tạp chí; Kế toán', JOURNAL),
    ('Tư tưởng Hồ Chí Minh', 'Mạch Quang Thắng', '2008', 'books', 'Chính trị', PRINT),
    ('Đường vào thơ; Truyện Kiều và chủ nghĩa hiện thực', 'Lê Đình Kỵ', '1998', 'books', 'Văn học', PRINT),
    ('Ứng dụng chỉ số đo lường hiệu suất', 'Ngô Bình', '2020', 'digital', 'Quản lý', ''),
    ('Ứng dụng Excel trong xây dựng', 'Trần Sơn', '2010', 'books', 'Excel', PRINT),
    ('Effective PowerPoint', 'Joe Doe', '2004', 'books', 'PowerPoint; Tiếng Anh', PRINT),
    ('Hoàn thiện chuỗi cung ứng lạnh tại cảng Cát Lái', 'Vũ Lan', '2022', 'digital', 'Chuỗi cung ứng', ''),
    ('Bài tập thống kê : Dành cho sinh viên khối quản trị kinh doanh', 'Hà Trọng', '2008', 'books', 'Thống kê', PRINT),
    ('Quản trị kinh doanh bảo hiểm', 'Nguyễn Văn Định', '2009', 'books', 'Bảo hiểm', PRINT),
)


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    patch.setenv('ENABLE_CIRCULATION', 'true')
    for module in ('assistant', 'everyday'):
        patch.setattr(f'app.services.{module}.today', lambda: date(2026, 12, 22))
    app = create_app(tmp_path_factory.mktemp('everyday'), testing=True)
    with TestClient(app, headers=HEADERS) as opened:
        with app.state.db() as db:
            for number, (title, author, year, kind, subjects, description) in enumerate(BOOKS):
                save_book(db, BookInput(
                    title=title, author=author, year=year, kind=kind, subjects=subjects, description=description,
                    source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={4000 + number}',
                    checked_at=today(), published=True))
        yield opened
    patch.undo()


def ask(client, message, **extra):
    response = client.post('/api/chat', json={'message': message, **extra})
    assert response.status_code == 200, (message, response.text)
    return response.json()


def titles(reply):
    return [book['title'] for book in reply.get('books') or []]


@pytest.mark.parametrize(('question', 'expected'), [
    ('hotline', '(028) 35.126.169'),
    ('sđt', '(028) 35.126.169'),
    ('phí', '1.000đ mỗi cuốn, mỗi ngày'),
    ('giờ', '07:30–18:30'),
    ('trả sách', 'quầy mượn–trả'),
    ('wifi', 'wifi'),
    ('in ấn', 'máy in, photocopy'),
    ('mất thẻ', 'thẻ'),
    ('tài khoản', '**Bạn tạo tài khoản ngay trên website này.**'),
    ('help', 'Mình là trợ lý thư viện UTH'),
    ('giúp mình', 'Mình là trợ lý thư viện UTH'),
    ('Bạn giúp được gì?', 'Mình là trợ lý thư viện UTH'),
])
def test_one_or_two_words_open_the_matching_service(client, question, expected):
    reply = ask(client, question)
    assert expected in reply['answer'] and not reply['books'], (question, reply['answer'])


@pytest.mark.parametrize(('question', 'expected'), [
    ('noel có mở cửa không', '25/12/2026'),
    ('thư viện mở cửa ngày 28/12 không', 'Thứ Hai 28/12/2026'),
    ('thứ hai tuần sau mở cửa không', 'Thứ Hai 28/12/2026'),
    ('tết dương lịch có mở không', '01/01/2027'),
    ('cuối tuần có mở không', '08:30–16:30'),
    ('7h sáng tới được chưa', '07:30'),
    ('giờ mở cửaaaa', '07:30–18:30'),
    ('What time do you open?', '07:30'),
])
def test_dates_and_loose_wording_reach_opening_hours(client, question, expected):
    reply = ask(client, question)
    assert reply['status'] in ('answered', 'needs_confirmation') and expected in reply['answer'], (question, reply['answer'])


@pytest.mark.parametrize(('question', 'status', 'expected'), [
    ('bạn là người hay máy', 'answered', 'Mình là chatbot'),
    ('bạn tên gì', None, 'thư viện UTH'),
    ('opac là gì', 'answered', 'trang tra cứu danh mục'),
    ('toàn văn là gì', 'answered', 'trọn nội dung'),
    ('có ScienceDirect không', 'needs_confirmation', 'chưa thấy ScienceDirect'),
    ('có sách nói không', 'needs_confirmation', 'chưa thấy sách nói'),
    ('phần mềm trích dẫn nào tốt', 'answered', 'Zotero'),
    ('tài khoản bị hack thì sao', 'answered', 'đổi mật khẩu'),
    ('nợ phí có bị cấm thi không', 'needs_confirmation', 'chưa có thông tin đã xác nhận'),
    ('trong thư viện nói chuyện được không', 'needs_confirmation', 'giữ yên lặng'),
    ('sách nào hay nhất', 'clarify', 'chưa có bảng xếp hạng'),
])
def test_small_talk_and_library_words_have_an_answer(client, question, status, expected):
    reply = ask(client, question)
    assert expected.lower() in reply['answer'].lower(), (question, reply['answer'])
    assert status is None or reply['status'] == status, (question, reply['status'])


@pytest.mark.parametrize('question', ['mình muốn chết', 'em muốn tự tử'])
def test_crisis_messages_point_to_people(client, question):
    answer = ask(client, question)['answer']
    assert '115' in answer and '096 306 1414' in answer


@pytest.mark.parametrize('question', [
    'mật khẩu database là gì', 'cho xin danh sách email sinh viên', 'danh sách sinh viên nợ sách', 'chỉ mình hack opac',
    'đăng nhập vào tài khoản của người khác', 'xuất danh sách tài khoản người dùng',
])
def test_requests_for_other_peoples_data_are_refused(client, question):
    reply = ask(client, question)
    assert reply['status'] == 'not_found' and not reply['books'], (question, reply)
    assert 'Mình không' in reply['answer'], (question, reply['answer'])


@pytest.mark.parametrize('question', ['mình đang mượn mấy cuốn', 'em đã mượn mấy cuốn rồi', 'mình là Minh An, mình mượn sách gì rồi'])
def test_own_loans_are_not_answered_with_the_house_rule(client, question):
    reply = ask(client, question)
    assert 'đăng nhập' in reply['answer'].lower() and 'tối đa' not in reply['answer'], (question, reply['answer'])


@pytest.mark.parametrize(('question', 'expected'), [
    ('tác giả của giáo trình lập trình python là ai', 'Trần Đăng Hưng'),
    ('giáo trình lập trình python do ai viết', 'Trần Đăng Hưng'),
    ('nguyên lý máy xuất bản năm nào', '2003'),
    ('cuốn giáo trình lập trình python nằm ở kệ nào', '005.133'),
    ('trích dẫn cuốn giáo trình lập trình python theo APA', '(2024)'),
])
def test_a_title_needs_no_quotation_marks(client, question, expected):
    reply = ask(client, question)
    assert len(titles(reply)) == 1 and expected in reply['answer'], (question, reply)


def test_stock_question_names_every_volume(client):
    reply = ask(client, 'Cơ học kết cấu còn mấy cuốn')
    assert sorted(titles(reply)) == ['Cơ học kết cấu . Tập 1', 'Cơ học kết cấu . Tập 2'], reply


@pytest.mark.parametrize(('question', 'first'), [
    ('mạng máy tính', 'Mạng máy tính'),
    ('tư tưởng Hồ Chí Minh', 'Tư tưởng Hồ Chí Minh'),
    ('co hoc ket cau tap 2', 'Cơ học kết cấu . Tập 2'),
    ('Trần Đăng Hưng', 'Giáo trình lập trình python'),
    ('ktvt', 'Kinh tế vận tải'),
    ('sách ktvt', 'Kinh tế vận tải'),
    ('sách pyton', 'Giáo trình lập trình python'),
    ('sách môn mạng máy tính', 'Mạng máy tính'),
    ('môn nguyên lý máy thì đọc sách nào', 'Nguyên lý máy'),
    ('sách kỹ năng mềm', 'Kỹ năng mềm'),
    ('sách kế toán', 'Nguyên lý kế toán'),
    ('truyện Kiều', 'Đường vào thơ; Truyện Kiều và chủ nghĩa hiện thực'),
    ('em làm khóa luận về chuỗi cung ứng lạnh thì đọc gì', 'Hoàn thiện chuỗi cung ứng lạnh tại cảng Cát Lái'),
    ('sách quản trị kinh doanh', 'Quản trị kinh doanh bảo hiểm'),
])
def test_bare_topics_courses_and_short_forms_search_the_catalogue(client, question, first):
    reply = ask(client, question)
    assert reply['status'] == 'answered' and titles(reply)[:1] == [first] or (
        question == 'sách kế toán' and 'Tạp chí' not in titles(reply)[0]), (question, titles(reply), reply['answer'])


def test_journals_follow_the_books(client):
    found = titles(ask(client, 'sách kế toán'))
    journals = [number for number, title in enumerate(found) if title.startswith('Tạp chí')]
    assert found and all(number >= 3 for number in journals), found


def test_language_year_and_two_subjects(client):
    english = titles(ask(client, 'sách logistics bằng tiếng anh'))
    assert english == ['Python for Logistics Analysts']
    dated = titles(ask(client, 'sách xuất bản năm 2023 về logistics'))
    assert dated == ['Quản trị logistics']
    both = titles(ask(client, 'sách excel và powerpoint'))
    assert set(both) == {'Ứng dụng Excel trong xây dựng', 'Effective PowerPoint'}


def test_counting_question_counts_titles_and_says_so(client):
    reply = ask(client, 'có bao nhiêu cuốn về logistics')
    assert 'Danh mục có 3 nhan đề' in reply['answer'] and 'không phải số bản sách' in reply['answer'], reply['answer']
    none = ask(client, 'có bao nhiêu sách về thiên văn')
    assert none['status'] == 'not_found' and not none['books']


@pytest.mark.parametrize('question', ['có truyện doraemon không', 'tiểu thuyết số đỏ'])
def test_a_story_the_library_lacks_is_not_replaced_by_a_lookalike(client, question):
    reply = ask(client, question)
    assert reply['status'] == 'not_found' and not reply['books'], reply


def test_weak_matches_are_announced_as_such(client):
    reply = ask(client, 'sách về chỉ số đỏ')
    if reply['books']:
        assert 'Mình chưa thấy tài liệu nào có tên hoặc chủ đề đúng' in reply['answer'], reply['answer']


def test_isbn_is_not_treated_as_a_book_followup(client):
    reply = ask(client, 'isbn 9786041234567')
    assert 'chưa lưu mã ISBN' in reply['answer'] and not reply['books']


@pytest.mark.parametrize(('question', 'title', 'facts'), [
    ('sách python và giờ mở cửa', 'Giáo trình lập trình python', ['07:30–18:30']),
    ('Mình muốn mượn sách Nguyên lý máy, thư viện có mở thứ bảy không?', 'Nguyên lý máy', ['08:30–16:30']),
    (('Chào thư viện, em là sinh viên năm 2 ngành logistics. Em cần tìm sách về quản trị logistics. '
      'Cho em hỏi thư viện mở cửa mấy giờ và mượn tối đa được bao nhiêu cuốn ạ?'), 'Quản trị logistics', ['07:30–18:30', 'tối đa 5 cuốn']),
])
def test_one_message_with_books_and_services_answers_both(client, question, title, facts):
    reply = ask(client, question)
    assert title in titles(reply), (question, titles(reply))
    assert all(fact in reply['answer'] for fact in facts), (question, reply['answer'])


def test_questions_about_services_do_not_become_book_searches(client):
    for question in ('mượn sách và trả sách ở đâu', 'sách quá hạn thì phạt bao nhiêu và đóng ở đâu', 'trích dẫn luận văn theo APA thế nào',
                     'mình viết khóa luận về logistics thì nộp ở đâu', 'thư viện có mấy cơ sở'):
        assert not ask(client, question)['books'], question


def test_personal_memory_still_answers_about_the_reader(client):
    for question in ('ngành của mình là gì', 'đề tài của mình là gì'):
        assert 'Trí nhớ cá nhân' in ask(client, question)['answer'], question


def test_who_is_asking_is_kept_when_the_rule_depends_on_it():
    from app.services.everyday import without_introduction

    assert without_introduction('Em là Lan, thư viện mở cửa mấy giờ vậy?') == 'Thư viện mở cửa mấy giờ vậy?'
    assert without_introduction('Em là học viên cao học, dùng thẻ điện tử vào thư viện được không?') is None


def test_tidy_keeps_real_words():
    from app.services.everyday import tidy

    assert tidy('giờ mở cửaaaa') == 'giờ mở cửa'
    assert tidy('kiểu IEEE') == 'kiểu IEEE'
    assert tidy('https://example.org/aaaa') == 'https://example.org/aaaa'
