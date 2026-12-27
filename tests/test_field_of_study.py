"""A subject of study that shares a word, or only its letters, with something the library does."""
import pytest
from app.main import create_app
from app.services import field_of_study, spelling
from app.services.catalog import BookInput, _fts_fetch, save_book
from app.services.everyday import everyday_reply
from app.services.field_of_study import field_named
from app.services.knowledge import today
from app.services.spelling import Speller
from app.services.topic_request import NOTHING_NAMED, names_topic
from fastapi.testclient import TestClient

# Title -> subject headings.
BOOKS = {
    'Ứng dụng máy tính điện tử': 'Điện tử',
    'Pháp luật về hợp đồng lao động': 'Luật kinh tế',
    'Nền kinh tế Việt Nam thời kỳ mở cửa': 'Kinh tế',
    'Nhập môn máy tính lượng tử': 'Tin học',
    'Thi công nhà cao tầng': 'Xây dựng; TV Kỹ thuật xây dựng',
    'Tổ chức công trường': 'Xây dựng; TV Kỹ thuật xây dựng',
    'Tính toán đê chắn sóng': 'Công trình biển',
    'Gia công chất dẻo': 'Vật liệu',
    'Truyền thông không dây': 'Điện tử',
    'Đánh giá sự hài lòng của khách hàng': 'Thương mại',
    'Quản trị quan hệ khách hàng': 'Thương mại',
    'Chăm sóc khách hàng': 'Thương mại',
    'Thành lập bản đồ địa chính': 'Trắc địa',
    'Khai thác mỏ lộ thiên': 'Mỏ',
    'Huấn luyện trực tuyến': 'Phương pháp bottom-up; Khóa luận',
    'Công suất động cơ tàu': 'Chỉ số CII; Khoa luận',
    'Quả đắng': 'Tiểu thuyết hình sự Mỹ',
    'Kinh tế vận tải': 'Kinh tế',
    'Phân tích tín hiệu thị trường': 'Kinh tế',
}
# "Lượng tử hóa" is rounding a signal, not quantum physics.
SUMMARIES = {'Phân tích tín hiệu thị trường': 'Lượng tử hóa dữ liệu giá'}


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path_factory.mktemp('fields'), testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as built:
        with app.state.db() as db:
            for number, (title, subjects) in enumerate(BOOKS.items()):
                save_book(db, BookInput(title=title, author='Lê Văn Hai' if 'vận tải' in title else 'Trần Thị Lan', year='2015', kind='books', subjects=f'Tiếng Việt; {subjects};',
                                        description=f'Dạng tài liệu: Sách truyền thống\n{SUMMARIES.get(title, "")}', checked_at=today(), published=True,
                                        source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={900 + number}'))
        # A test catalogue is far smaller than the real one, so the words it proves are handed over.
        texts, _enough, headings, added = spelling._texts(app.state.db)
        texts.update({title: 5 for title in BOOKS})
        known = Speller(texts, headings=headings, added=added)
        for module in (spelling, field_of_study):
            patch.setattr(module, 'speller', lambda state: known)
        yield built
    patch.undo()


def ask(client, question):
    response = client.post('/api/chat', json={'message': question})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(('question', 'title'), [
    ('may tinh dien tu', 'Ứng dụng máy tính điện tử'),
    ('may tinh luong tu', 'Nhập môn máy tính lượng tử'),
    ('gia han hop dong', 'Pháp luật về hợp đồng lao động'),
    ('mo cua nen kinh te', 'Nền kinh tế Việt Nam thời kỳ mở cửa'),
    ('gia hạn hợp đồng', 'Pháp luật về hợp đồng lao động'),
    ('Tìm sách về gia hạn hợp đồng', 'Pháp luật về hợp đồng lao động'),
    ('mở cửa nền kinh tế', 'Nền kinh tế Việt Nam thời kỳ mở cửa'),
    ('máy tính lượng tử', 'Nhập môn máy tính lượng tử'),
    ('xây dựng', 'Thi công nhà cao tầng'),
    ('kỹ thuật xây dựng', 'Tổ chức công trường'),
    ('đê chắn sóng', 'Tính toán đê chắn sóng'),
    ('chất dẻo', 'Gia công chất dẻo'),
    ('truyền thông không dây', 'Truyền thông không dây'),
    ('bản đồ', 'Thành lập bản đồ địa chính'),
    ('sách về bản đồ địa chính', 'Thành lập bản đồ địa chính'),
    ('phương pháp bottom-up', 'Huấn luyện trực tuyến'),
    ('sách về phương pháp bottom-up', 'Huấn luyện trực tuyến'),
    ('chỉ số cii', 'Công suất động cơ tàu'),
    ('tiểu thuyết hình sự mỹ', 'Quả đắng'),
    ('sự hài lòng của khách hàng', 'Đánh giá sự hài lòng của khách hàng'),
])
def test_a_subject_gets_books(client, question, title):
    reply = ask(client, question)
    assert title in [book['title'] for book in reply['books']], reply['answer']


@pytest.mark.parametrize('question', [
    'may tinh phong doc', 'gia han sach', 'gio mo cua', 'gia han hop dong o dau?',
    'gia hạn sách', 'gia hạn', 'mở cửa', 'giờ mở cửa', 'quên mật khẩu', 'liên hệ thư viện', 'dùng máy tính ở thư viện', 'phí trễ hạn', 'phí và lệ phí', 'đăng ký thẻ', 'luận văn', 'giáo trình',
    'gia hạn thành công', 'em mở hợp đồng thẻ được không', 'gia hạn hợp đồng ở đâu?',
])
def test_the_service_keeps_its_answer(client, question):
    assert not ask(client, question)['books']
    assert field_named(client.app.state, question, lambda: ()) is None


def test_a_heading_is_no_slip_unless_its_repair_is_a_heading_too(client):
    state = client.app.state
    assert spelling.read(state, 'phương pháp bottom-up').text == 'phương pháp bottom-up'
    assert spelling.read(state, 'Tìm sách về chỉ số cii').text == 'Tìm sách về chỉ số cii'
    # One record says "Khoa luận" by mistake.
    assert spelling.read(state, 'khoa luận').text == 'khóa luận'


def test_the_headings_and_the_summary_do_not_add_up():
    signals = {'title': 'Xử lý số tín hiệu', 'subjects': 'Mạng máy tính và truyền thông dữ liệu', 'marc': {'summary': 'Lấy mẫu và khôi phục tín hiệu - Lượng tử hóa'}}
    assert not names_topic('máy tính lượng tử', [signals])
    assert names_topic('mạng máy tính', [signals]) and names_topic('lượng tử hóa', [signals])
    assert names_topic('máy tính lượng tử', [{**signals, 'marc': {'summary': 'Nguyên lý của máy tính lượng tử'}}])


@pytest.mark.parametrize('question', ['sách về kinh tế lượng tử', 'gợi ý sách về kinh tế lượng tử'])
def test_the_rarest_part_leads_the_closest_books(client, question):
    # One record is filed under "Kinh tế" and its summary says "lượng tử hóa". It holds every word and is on neither.
    reply = ask(client, question)
    assert reply['answer'].startswith(NOTHING_NAMED), reply['answer']
    assert reply['books'][0]['title'] == 'Nhập môn máy tính lượng tử'
    assert len({book['title'] for book in reply['books']}) == len(reply['books'])


def test_the_closest_books_keep_to_the_number_asked_for(client):
    assert len(ask(client, 'tìm 1 cuốn sách về kinh tế lượng tử')['books']) == 1


def test_a_missing_subject_is_named(client):
    # "Cửa" folds to the letters of "của", which names a writer.
    assert 'tài liệu nào về **đóng cửa mỏ**' in ask(client, 'tìm sách về đóng cửa mỏ')['answer']
    # "Vay" is a loan here, not "vậy" at the end of a sentence.
    assert 'tài liệu nào về **trả nợ vay**' in ask(client, 'tìm sách về trả nợ vay')['answer']


def test_a_writer_is_no_part_of_the_subject(client):
    reply = ask(client, 'sách xây dựng của lê văn hai')
    assert 'Thi công nhà cao tầng' not in [book['title'] for book in reply['books']]


@pytest.mark.parametrize('question', ['tính toán đê chắn sóng', 'biện pháp tu từ', 'từ từ đã', 'chất dẻo', 'hầm đèo Hải Vân', 'mức độ hài lòng'])
def test_the_same_letters_are_no_cry_for_help_and_no_insult(question):
    assert everyday_reply(question) is None


@pytest.mark.parametrize(('question', 'answer'), [
    ('em chán sống rồi', 'rất tiếc khi nghe'), ('chan song qua', 'rất tiếc khi nghe'), ('muôn chêt quá', 'rất tiếc khi nghe'), ('đéo hiểu gì', 'chưa đúng ý bạn'), ('ngu vãi', 'chưa đúng ý bạn'), ('deo hieu', 'chưa đúng ý bạn'),
])
def test_the_real_ones_are_still_heard(question, answer):
    assert answer in everyday_reply(question).answer


def test_records_of_equal_rank_keep_one_order(client):
    # An edit moves the row to the end of the table, and an unordered query returns it last.
    with client.app.state.db() as db:
        first = db.execute("SELECT id FROM books WHERE title='Pháp luật về hợp đồng lao động'").fetchone()['id']
        db.execute("UPDATE books SET description=description || ' ' WHERE id=?", (first,))
    found = [row['id'] for row in _fts_fetch(client.app.state.db, '"tieng" AND "viet"')]
    assert found == sorted(found) and first in found
