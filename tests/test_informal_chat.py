"""Informal questions resolved from the public catalogue and the current conversation."""

import pytest
from app.main import create_app
from app.services.book_wording import plain_book_request
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

RECORDS = (
    ('Hàng hải : Maritime Studies', 'Lê An', '2014'),
    ('Từ điển kinh tế', 'Trần Văn An', '2013'),
    ('Giáo trình cơ khí đại cương', 'Lê Trí', '2015'),
    ('Trí tuệ nhân tạo', 'Mai Hà', '2021'),
    ('An Introduction to Machine Learning', 'Bình', '2020'),
    ('Dự báo bằng học máy : Luận văn thạc sĩ', 'Hoàng', '2024'),
    ('Internet of Things', 'Lan', '2018'),
    ('Lập trình IoT', 'Hà', '2022'),
    ('Kinh tế vận tải', 'Mai', '2012'),
    ('Chăm sóc y tế', 'Nguyễn Viết Trung', '2014'),
    ('Y tế', 'Nguyễn Việt Trung', '2013'),
    ('Cầu bê tông cốt thép', 'GS. TS. Nguyễn Viết Trung (Chủ biên)', '2005'),
    ('Cầu bê tông cốt thép', 'Nguyễn Viết Trung', '2011'),
    ('Giáo trình kết cấu bê tông cốt thép', 'Nam', '2010'),
    ('Quản trị logistics', 'Lê Minh', '2020'),
    ('Vận tải biển', 'Trần Hùng', '2019'),
    ('Động cơ Diesel', 'Nguyễn Minh', '2001'),
    ('Động cơ Diesel tàu thủy', 'Trần Mai', '2021'),
    ('Động cơ Diesel cơ bản', 'Hồ An', '2021'),
)


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    patch.setenv('ENABLE_CIRCULATION', 'true')
    app = create_app(tmp_path_factory.mktemp('informal'), testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as opened:
        with app.state.db() as db:
            for i, (title, author, year) in enumerate(RECORDS):
                english = title in {'Từ điển kinh tế', 'Hàng hải : Maritime Studies'}
                book = save_book(db, BookInput(
                    title=title, author=author, year=year, kind='books',
                    subjects='Hàng hải; Tiếng Anh' if english else '',
                    description='Ngôn ngữ: Tiếng Anh' if english
                    else 'Ngôn ngữ: Tiếng Việt\nLần xuất bản: 2',
                    source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={8000+i}',
                    checked_at=today(), published=True))
                if title.startswith('Động cơ'):
                    db.execute('INSERT INTO catalog_stock(book_id,total_copies) VALUES (?,?)', (book['id'], 3))
        yield opened
    patch.undo()


@pytest.fixture
def ask(client):
    history = []

    def send(message):
        response = client.post('/api/chat', json={'message': message, 'history': history})
        assert response.status_code == 200, response.text
        reply = response.json()
        history.extend([{'role': 'user', 'content': message},
                        {'role': 'assistant', 'content': reply['answer'][:1500], 'summary': reply.get('summary'),
                         'book_ids': [b['id'] for b in reply.get('books', [])],
                         'list_book_ids': reply.get('list_book_ids') or []}])
        return reply
    return send


@pytest.mark.parametrize(('message', 'expected'), [
    ('sao em ko vô đc tài khoản', 'ba tài khoản'),
    ('tài khoản em vô không được', 'ba tài khoản'),
    ('em quên mật khẩu rồi giờ sao', 'Quên mật khẩu?'),
    ('em quen mk roi gio lam sao', 'Quên mật khẩu?'),
    ('quên mật khẩu thư viện số', 'thuvienso.ut.edu.vn'),
    ('tải pdf giáo trình được không', 'Quyền xem và tải'),
    ('tai giao trinh dang pdf dc k', 'Quyền xem và tải'),
    ('sách điện tử có tải về máy được ko', 'tải'),
    ('em tìm luận văn trên dspace ở đâu', 'thuvienso.ut.edu.vn'),
    ('phí làm thẻ bạn đọc', 'lic@ut.edu.vn'),
])
def test_service(ask, message, expected):
    reply = ask(message)
    assert expected in reply['answer'] and reply['sources'], reply


@pytest.mark.parametrize(('message', 'title'), [
    ('em muốn học AI thì nên đọc gì', 'Trí tuệ nhân tạo'),
    ('sách ML cho người mới', 'An Introduction to Machine Learning'),
    ('học máy cho người mới', 'An Introduction to Machine Learning'),
    ('sách học máy cho người mới bắt đầu', 'An Introduction to Machine Learning'),
    ('sách IoT', 'Internet of Things'),
    ('sách của thầy Nguyễn Viết Trung', 'Cầu bê tông cốt thép'),
    ('sách tác giả Nguyễn Việt Trung', 'Y tế'),
    ('thầy cô yêu cầu đọc giáo trình vận tải biển, thư viện có không', 'Vận tải biển'),
    ('thầy dặn đọc giáo trình vận tải biển bên mình có ko', 'Vận tải biển'),
    ('giao trinh BTCT', 'Giáo trình kết cấu bê tông cốt thép'),
    ('em cần đọc về động cơ diesel', 'Động cơ Diesel'),
])
def test_subject_or_author(ask, message, title):
    reply = ask(message)
    assert reply['books'] and reply['books'][0]['title'] == title, reply


@pytest.mark.parametrize('message', ['sách của ai', 'ai viết cuốn này', 'sách Ái', 'sách 250 ml', 'tìm sách "AI"'])
def test_short_forms_require_a_subject(message):
    assert not plain_book_request(message)


def test_who_is_not_ai(ask):
    assert not ask('sách của ai')['books']
    assert 'Mai Hà' in ask('ai viết cuốn Trí tuệ nhân tạo')['answer']


@pytest.mark.parametrize('message', ['em bí đề tài tốt nghiệp ngành logistics quá', 'em chưa biết chọn đề tài khóa luận về vận tải biển'])
def test_research_help(ask, message):
    reply = ask(message)
    assert 'Chủ đề nghiên cứu' in reply['answer'] and reply['books'] and reply['sources']


def test_apa_uses_the_selected_edition(ask):
    choices = ask('trích dẫn APA giúp em cuốn Cầu bê tông cốt thép')
    assert choices['status'] == 'clarify' and len(choices['books']) == 2
    assert '2005' in choices['answer'] and '2011' in choices['answer']
    citation = ask('cuốn thứ hai')
    assert 'APA 7' in citation['answer'] and choices['books'][1]['year'] in citation['answer']


def test_apa_for_unique_title(ask):
    answer = ask('trích dẫn theo APA giúp mình cuốn Kinh tế vận tải')['answer']
    assert 'APA 7' in answer and 'Mai' in answer and '2012' in answer


def test_borrowing_context(ask):
    ask('mượn sách như thế nào')
    assert 'thẻ bạn đọc' in ask('cần mang gì theo')['answer']
    reply = ask('mất bao lâu')
    assert reply['status'] == 'needs_confirmation' and 'thời gian chờ' in reply['answer']
    assert 'lic@ut.edu.vn' in reply['answer'] and 'số trang' not in reply['answer']


@pytest.mark.parametrize(('order', 'count'), [('mới', 2), ('cũ', 1)])
def test_copy_counts_follow_extrema_including_ties(ask, order, count):
    ask('sách động cơ diesel')
    ask(f'cuốn nào {order} nhất')
    reply = ask('còn mấy cuốn')
    assert reply['answer'].count('3/3') == count and len(reply['books']) == count, reply


def test_list_authors(ask):
    books = ask('sách về động cơ diesel')['books']
    reply = ask('của tác giả nào')
    assert len(books) >= 2 and all(book['author'] in reply['answer'] for book in books)


def test_compare_first_two(ask):
    books = ask('sách về động cơ diesel')['books']
    reply = ask('khác nhau chỗ nào giữa 2 cuốn đầu')
    assert [b['id'] for b in reply['books']] == [b['id'] for b in books[:2]]
    for fact in ('Tác giả', 'Năm xuất bản', 'Tiếng Việt', 'Ấn bản — 2', 'Sách giấy', '3 bản'):
        assert reply['answer'].count(fact) == 2, reply


@pytest.mark.parametrize(('short', 'subject'), [
    ('KTVT', 'kinh tế vận tải'), ('CNTT', 'công nghệ thông tin'), ('GTVT', 'giao thông vận tải'),
    ('XSTK', 'xác suất thống kê'), ('BTCT', 'bê tông cốt thép'), ('QTKD', 'quản trị kinh doanh'),
])
def test_other_course_names(short, subject):
    assert subject in plain_book_request(f'sách về {short}')


def test_unknown_topic_does_not_invent_a_reading_list(ask):
    reply = ask('bí đề tài tốt nghiệp ngành zzzqqq')
    assert reply['status'] == 'needs_confirmation' and 'lic@ut.edu.vn' in reply['answer']
    assert not reply['books']


@pytest.mark.parametrize(('message', 'expected'), [
    ('muon 1 lan 6 cuon co dc ko', 'tối đa 5'),
    ('em tới quầy nào để trả giáo trình', 'quầy mượn'),
    ('trễ hạn hai cuốn mỗi cuốn 4 ngày bị tính sao', '2 × 4'),
    ('em ở cơ sở quận 12 thì trả sách ở đâu', '70 Tô Ký'),
    ('mat khau web quen mat roi ad', 'mã'),
    ('đổi email đã đăng kí ở đâu ạ', 'chưa cho tự đổi'),
    ('đăng nhập opac bằng tài khoản web này được không', 'ba tài khoản riêng'),
    ('em cần tải bản pdf giáo trình về laptop để đọc offline được ko', 'Quyền xem và tải'),
    ('từ nhà vào thư viện số có được không ad', 'thuvienso.ut.edu.vn'),
    ('em ra trường rồi còn mượn được không', 'hỏi thư viện'),
    ('em sắp làm khóa luận về logistics, nên tham khảo sách gì', 'Chủ đề nghiên cứu'),
])
def test_reader_variations(ask, message, expected):
    assert expected in ask(message)['answer']


def test_waiting_for_a_loan(ask):
    assert 'nhận sách tại quầy' in ask('em muốn đem sách về ký túc xá thì làm thế nào')['answer']
    ask('mang theo giấy tờ gì vậy')
    assert 'thời gian chờ' in ask('đợi bao lâu')['answer']


def test_lunch_at_previous_campus(ask):
    ask('sáng mai cs3 mấy giờ mở')
    answer = ask('ở đó có làm việc buổi trưa ko')['answer']
    assert 'trưa' in answer and 'cơ sở 3' in answer


def test_list_variations(ask):
    books = ask('sách động cơ diesel')['books']
    authors = ask('cho em xin tên tác giả')['answer']
    assert all(b['author'] in authors for b in books)
    ask('cuốn nào ra gần đây nhất')
    assert ask('còn mấy bản vậy')['answer'].count('3/3') == 2


def test_polite_author_request(ask):
    assert ask('em cần sách của thầy Nguyễn Viết Trung')['status'] == 'answered'


def test_availability_by_title_and_author(ask):
    reply = ask('ad có cuốn Cầu bê tông cốt thép của Nguyễn Viết Trung ko')
    assert [b['title'] for b in reply['books']] == ['Cầu bê tông cốt thép'] * 2


def test_digital_subject_wording():
    from app.services.everyday import tidy
    assert tidy('tìm sách số về quản trị kho') == 'Tìm tài liệu số về quản trị kho'


def test_new_mechanical_engineering_student(ask):
    books = ask('sách hay cho sinh viên năm nhất ngành cơ khí')['books']
    assert books[0]['title'] == 'Giáo trình cơ khí đại cương'


def test_language_followup_keeps_title_matches_over_broad_shelf_tags(ask):
    ask('sách hàng hải')
    books = ask('có bản tiếng Anh không')['books']
    assert [b['title'] for b in books] == ['Hàng hải : Maritime Studies']


@pytest.mark.parametrize('typed, meant', [
    ('mượn sách kiểu j', 'mượn sách kiểu gì'),
    ('mượn sách kiểu nào', 'mượn sách thế nào'),
    ('em cần 3 nguồn tham khảo về logistics', 'em cần 3 tài liệu về logistics'),
    ('can may nguon tham khao ve logistics', 'can may tai lieu ve logistics'),
    ('tìm nguồn tham khảo an toàn giao thông', 'tìm tài liệu về an toàn giao thông'),
    ('nguồn nào mới nhất', 'cuốn nào mới nhất'),
    ('sách kế toán cho người mới học', 'sách kế toán cho người mới bắt đầu'),
    ('nguồn điện một chiều', 'nguồn điện một chiều'),
    ('sách về nguồn nhân lực', 'sách về nguồn nhân lực'),
    ('nguồn vốn đầu tư', 'nguồn vốn đầu tư'),
    ('cuốn “Người mới học”', 'cuốn “Người mới học”'),
])
def test_words_students_use(typed, meant):
    from app.services.everyday import plain_words
    assert plain_words(typed) == meant


def test_that_book_is_the_newest_one_just_named(ask):
    ask('sách vận tải')
    newest = ask('nguồn nào mới nhất')
    assert 'xuất bản năm 2019' in newest['answer']
    cited = ask('trích dẫn cuốn đó theo APA')
    assert cited['status'] == 'answered'
    assert 'Trần Hùng' in cited['answer'] or 'Trần, H' in cited['answer']


@pytest.mark.parametrize('question, words', [
    ('app thư viện tải ở đâu', 'Không có ứng dụng riêng'),
    ('lấy lại mật khẩu thư viện số', 'thuvienso.ut.edu.vn'),
])
def test_app_and_digital_library_password(ask, question, words):
    assert words in ask(question)['answer']
