"""Books on two subjects side by side, and corrections that only name what was meant."""
import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.compared_topics import topics_compared
from app.services.knowledge import today
from app.services.recommendations import recommend_books
from fastapi.testclient import TestClient

TITLES = ('Kinh tế vi mô', 'Bài tập kinh tế vi mô', 'Kinh tế vĩ mô', 'Giáo trình kinh tế vĩ mô cơ bản', 'Bài giảng nguyên lý kinh tế vi mô',
          'Java lập trình mạng', 'Giáo trình lập trình Python')


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            for number, title in enumerate(TITLES, 1):
                save_book(db, BookInput(title=title, published=True, checked_at=today(), source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={700 + number}'))
        yield client


def talk(client, *messages):
    history = []
    for message in messages:
        reply = client.post('/api/chat', json={'message': message, 'history': history})
        assert reply.status_code == 200, reply.text
        reply = reply.json()
        history += [{'role': 'user', 'content': message},
                    {'role': 'assistant', 'content': reply['answer'], 'book_ids': [book['id'] for book in reply.get('books') or []][:5]}]
    return reply


@pytest.mark.parametrize('question, topics, new', [
    ('so sánh sách kinh tế vi mô và kinh tế vĩ mô cho người mới', ('kinh tế vi mô', 'kinh tế vĩ mô'), True),
    ('sách kinh tế vi mô với kinh tế vĩ mô khác nhau gì', ('kinh tế vi mô', 'kinh tế vĩ mô'), False),
    ('kinh tế vi mô khác kinh tế vĩ mô chỗ nào', ('kinh tế vi mô', 'kinh tế vĩ mô'), False),
    ('so sanh sach java va python', ('java', 'python'), False),
    ('em nên học C++ hay Python trước ạ', ('C++', 'Python'), False),
    ('java với python cái nào dễ hơn', ('java', 'python'), False),
    ('thủy lực công trình với cơ lưu chất khác gì nhau, có sách không', ('thủy lực công trình', 'cơ lưu chất'), False),
])
def test_two_subjects_are_read_from_everyday_wording(question, topics, new):
    assert topics_compared(question) == (topics, new)


@pytest.mark.parametrize('question', [
    'so sánh cuốn số 1 và cuốn số 3', 'so sánh cuốn này với cuốn kia', 'so sánh "Kinh tế vi mô" và "Kinh tế vĩ mô"', 'cơ sở 1 và cơ sở 2 khác nhau gì',
    'opac và dspace khác nhau thế nào', 'đọc tại chỗ với mượn về nhà khác gì nhau', 'so sánh thẻ sinh viên và thẻ thư viện', 'nên mượn sách hay đọc tại chỗ',
    'giáo trình và sách tham khảo khác nhau gì', 'nên chọn sách in hay sách điện tử', 'nên đọc sách nào trước', 'sách về cung và cầu', 'a' * 5000 + ' và b khác nhau gì'])
def test_books_already_named_and_library_services_are_not_subjects(question):
    assert topics_compared(question) is None


def test_each_subject_gets_its_own_books_in_one_numbered_list(client):
    reply = talk(client, 'so sánh sách kinh tế vi mô và kinh tế vĩ mô')
    titles = [book['title'] for book in reply['books']]
    assert reply['status'] == 'answered' and len(titles) == 4 and len(reply['sources']) == 4
    assert all('vi mô' in title for title in titles[:2]) and all('vĩ mô' in title for title in titles[2:])
    assert 'cuốn số 1 và 2' in reply['answer'] and 'cuốn số 3 và 4' in reply['answer']
    compared = talk(client, 'so sánh sách kinh tế vi mô và kinh tế vĩ mô', reply['suggestions'][0])
    assert compared['answer'].startswith('Đối chiếu theo biểu ghi') and [book['title'] for book in compared['books']] == [titles[0], titles[2]]


def test_a_subject_without_books_is_named(client):
    reply = talk(client, 'so sánh sách java và môn đan len')
    assert [book['title'] for book in reply['books']] == ['Java lập trình mạng']
    assert '**đan len**: mình chưa thấy cuốn nào' in reply['answer']


def test_beginner_advice_keeps_words_that_differ_only_in_their_marks_apart(client):
    titles = [book['title'] for book in recommend_books(client.app.state, 'Gợi ý sách về kinh tế vi mô cho người mới')['books']]
    assert titles == ['Bài giảng nguyên lý kinh tế vi mô']


@pytest.mark.parametrize('question', ['giữ sách đặt trước được bao lâu', 'sách đặt trước giữ được mấy ngày', 'đăng ký mượn trên web xong thư viện giữ sách bao lâu', 'phiếu đăng ký giữ được mấy hôm'])
def test_a_reserved_book_is_kept_three_days(client, question):
    assert 'giữ sách cho bạn 3 ngày' in talk(client, question)['answer']


def test_a_borrowed_book_is_still_kept_fourteen_days(client):
    assert '14 ngày' in talk(client, 'mượn sách giữ được bao lâu')['answer']


def test_naming_what_was_meant_asks_the_question_before_again(client):
    assert 'giữ sách cho bạn 3 ngày' in talk(client, 'được mượn mấy cuốn vậy', 'thế giữ được bao lâu', 'ý mình là sách đặt trước ấy')['answer']
    assert [book['title'] for book in talk(client, 'giờ mở cửa', 'ý mình là sách java ấy')['books']] == ['Java lập trình mạng']


def test_a_purpose_after_a_choice_is_not_a_third_subject():
    assert topics_compared('Nên học C hay Java trước nếu muốn làm ứng dụng?') == (('lập trình C', 'Java'), False)


def test_an_ordinal_survives_a_loan_question(client):
    first = talk(client, 'Tìm sách kinh tế vi mô')['books'][0]
    reply = talk(client, 'Tìm sách kinh tế vi mô', 'Cuốn thứ hai còn không?', 'Mượn được bao lâu?', 'Còn cuốn đầu thì sao?')
    assert reply['books'][0]['id'] == first['id']


def test_switch_and_return_preserve_only_the_requested_topics_filters(client):
    reply = talk(client, 'Tìm sách về kinh tế vi mô', 'Chỉ tiếng Việt thôi', 'Đổi sang Python', 'Quay lại kinh tế vi mô đi')
    assert 'tiếng Việt' in reply['answer'] and reply['books']
    assert all('vi mô' in b['title'] for b in reply['books'])
    clear = talk(client, 'Tìm sách về kinh tế vi mô', 'Chỉ tiếng Việt thôi', 'Bỏ điều kiện ngôn ngữ đi')
    assert 'tiếng Việt' not in clear['answer'] and clear['books']
    assert all('vi mô' in b['title'] for b in clear['books'])


def test_switch_sets_the_subject_for_the_next_turn(client):
    reply = talk(client, 'Tìm sách về kinh tế vi mô', 'Chuyển sang Python', 'Có sách mới hơn không?')
    assert reply['books'] and all('Python' in b['title'] for b in reply['books'])
