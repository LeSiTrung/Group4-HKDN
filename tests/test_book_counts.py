"""How many books a message asks for is a number of cards, never a word to look for in titles."""
import pytest
from app.main import create_app
from app.services.asked_subject import books_in_language, counted_books, plain_request
from app.services.catalog import BookInput, save_book
from app.services.core_requests import core_request
from app.services.knowledge import today
from app.services.rag_service import normalize
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as built:
        with built.app.state.db() as db:
            for number, title in enumerate(['Giáo trình logistics', 'Logistics căn bản', 'Quản trị logistics', 'Logistics : CD 2', 'Logistics : CD 1']):
                save_book(db, BookInput(title=title, author='Tác giả', year='2020', kind='books', checked_at=today(), published=True,
                                        source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={800 + number}'))
        yield built


@pytest.mark.parametrize(('message', 'request_'), [
    ('giúp em 2 cuốn sách về logistics', 'Tìm 2 cuốn sách về logistics'),
    ('cho em 3 cuốn logistics', 'Tìm 3 cuốn sách logistics'),
    ('cho em hai cuốn sách về kế toán', 'Tìm 2 cuốn sách về kế toán'),
    ('em cần 5 tài liệu tham khảo về an toàn hàng hải', 'Tìm 5 cuốn tài liệu về an toàn hàng hải'),
    ('em can 3 tai lieu ve cau duong', 'Tim 3 cuon tai lieu ve cau duong'),
    ('gợi ý 4 giáo trình về kinh tế vĩ mô', 'Gợi ý 4 cuốn giáo trình về kinh tế vĩ mô'),
    ('cho em 3 cuốn hay nhất về logistics', 'Gợi ý 3 cuốn sách về logistics'),
    ('top 5 sách logistics', 'Tìm 5 cuốn sách logistics'),
    ('cho em 2 sách tiếng anh về logistics', 'Tìm 2 cuốn sách tiếng anh về logistics'),
])
def test_the_number_of_books_is_kept_as_a_count(message, request_):
    assert counted_books(message) == request_


@pytest.mark.parametrize('message', [
    'em mượn 2 cuốn sách', 'trả 2 cuốn sách', '2 cuốn này', 'cuốn 2', 'sức bền vật liệu 2', 'em cần 2 cuốn giống nhau', 'em mất 2 cuốn sách về logistics',
    'tìm 3 cuốn sách của nguyễn văn a', '100 câu hỏi về logistics', 'toán cao cấp 3', 'cho em 50 cuốn sách về logistics',
    '2 cuốn trễ 10 ngày', 'em có 2 cuốn trễ 3 ngày', 'em có 3 cuốn đang mượn', 'cho em gia hạn 2 cuốn', '3 cuốn logistics', 'cho em trả 2 cuốn quá hạn'])
def test_other_numbers_are_left_alone(message):
    assert counted_books(message) is None


def test_books_in_one_language_are_told_from_books_that_teach_it():
    assert books_in_language('cho em 2 sách tiếng anh về logistics') == 'Tìm 2 cuốn sách tiếng anh về logistics'
    assert books_in_language('gợi ý em 2 cuốn sách học tiếng anh') is None
    assert books_in_language('cho em 2 cuốn về logistics') is None


@pytest.mark.parametrize(('message', 'request_'), [
    ('em muốn mượn 2 cuốn sách về logistics', 'em muốn mượn sách logistics'),
    ('em muốn mượn hai quyển về kế toán', 'em muốn mượn sách kế toán'),
    ('em muốn mượn sách về logistics', 'em muốn mượn sách logistics'),
])
def test_borrowing_some_books_on_a_subject_looks_for_the_subject(message, request_):
    assert plain_request(message) == request_


@pytest.mark.parametrize(('message', 'question'), [
    ('em mượn 4 quyển về nhà được ko', 'Mượn 4 cuốn một lần được không?'),
    ('mượn 7 cuốn về được không ạ', 'Mượn 7 cuốn một lần được không?'),
    ('em muốn mượn hai cuốn về nhà', 'Mượn 2 cuốn một lần được không?'),
    ('em mượn 2 cuốn sách về nhà được mấy ngày', 'Mượn sách được bao lâu?'),
    ('mượn 3 quyển trong bao lâu', 'Mượn sách được bao lâu?'),
    ('trả 2 cuốn trước 1 cuốn sau được không', 'Trả từng cuốn được không?'),
    ('em có 2 cuốn trễ 3 ngày', 'Trả sách trễ 2 cuốn 3 ngày phạt bao nhiêu?'),
    ('2 cuốn quá hạn 1 tuần', 'Trả sách trễ 2 cuốn 7 ngày phạt bao nhiêu?'),
    ('em đang giữ hai cuốn quá hạn', 'Trả sách trễ thì sao?'),
    ('em mất 2 cuốn', 'Làm mất sách thì đền thế nào?'),
    ('em có 3 cuốn đang mượn', 'Tôi đang mượn những sách nào?'),
])
def test_borrowing_some_books_at_once(message, question):
    assert core_request(normalize(message), message) == question


@pytest.mark.parametrize(('message', 'cards'), [('giúp em 2 cuốn sách về logistics', 2), ('cho em 1 cuốn về logistics', 1)])
def test_as_many_cards_as_asked_for(client, message, cards):
    reply = client.post('/api/chat', json={'message': message}).json()
    assert len(reply['books']) == cards and not any('CD' in book['title'] for book in reply['books']), reply
