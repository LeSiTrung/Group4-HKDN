"""Questions about an author, the same author, and papers the assistant must not write."""

import pytest
from app.main import create_app
from app.services.catalog import BookInput, book_citations, citation_authors, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    built = create_app(tmp_path_factory.mktemp('authors'), testing=True)
    rows = [('Nhập môn Python', 'Trần Đăng Hưng (chủ biên); Lê Thị Hoa'), ('Tiểu sử Đăng Hưng', 'Phạm Quốc Trần'),
            *((f'Quản trị chuỗi cung ứng tập {n}', 'ThS. Bùi Văn Hùng') for n in range(1, 8)),
            ('Bài giảng ngành logistics', 'Đỗ Thị Mai')]
    with TestClient(built, headers=HEADERS):
        with built.state.db() as db:
            for number, (title, author) in enumerate(rows):
                save_book(db, BookInput(
                    title=title, author=author, year='2024', kind='books', checked_at=today(), published=True,
                    source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={800 + number}'))
        yield built
    patch.undo()


@pytest.fixture
def ask(app):
    client = TestClient(app, headers=HEADERS)
    history = []

    def send(message):
        reply = client.post('/api/chat', json={'message': message, 'history': history[-6:]}).json()
        history.extend((
            {'role': 'user', 'content': message},
            {'role': 'assistant', 'content': reply['answer'], 'book_ids': [book['id'] for book in reply.get('books', [])],
             'list_book_ids': reply.get('list_book_ids', [])},
        ))
        return reply

    return send


@pytest.mark.parametrize('question', [
    'Có sách của tác giả Trần Đăng Hưng không?', 'Thư viện có sách nào của Trần Đăng Hưng không ạ?', 'co sach cua tran dang hung khong',
    'Trần Đăng Hưng viết sách gì?', 'Tác giả Trần Đăng Hưng có những sách nào?', 'Sách của Trần Đăng Hưng',
])
def test_every_way_of_naming_an_author_searches_the_author(ask, question):
    assert [book['title'] for book in ask(question)['books']] == ['Nhập môn Python']


def test_an_unknown_author_is_not_replaced_by_similar_titles(ask):
    reply = ask('Có sách của Nguyễn Hưng Đăng không?')
    assert reply['status'] == 'not_found' and not reply['books']


@pytest.mark.parametrize('question', ['Sách của ngành logistics', 'Có sách của ngành logistics không?'])
def test_a_field_of_study_is_not_an_author(ask, question):
    assert 'Bài giảng ngành logistics' in [book['title'] for book in ask(question)['books']]


def test_other_books_by_the_same_author(ask):
    assert 'tìm một cuốn trước' in ask('Có cuốn nào khác của tác giả này không?')['answer']
    ask('Sách của Trần Đăng Hưng')
    for question in ('Có cuốn nào khác của tác giả này không?', 'Tác giả đó còn viết sách gì nữa?', 'Sách cùng tác giả'):
        reply = ask(question)
        assert 'chỉ có **Nhập môn Python** của tác giả Trần Đăng Hưng' in reply['answer'], question
    listed = ask('Tìm sách quản trị chuỗi cung ứng')['books']
    unclear = ask('Sách cùng tác giả')
    assert unclear['status'] == 'clarify' and unclear['books'] == listed
    reply = ask('Sách cùng tác giả cuốn số 2')
    assert 'còn 6 tài liệu có tên Bùi Văn Hùng' in reply['answer'] and len(reply['books']) == 5
    assert listed[1]['title'] not in [book['title'] for book in reply['books']]


@pytest.mark.parametrize('question', [
    'Viết hộ em luận văn', 'Tạo giúp mình đề cương luận văn', 'Viết giúp mình tiểu luận về logistics nhé', 'Làm hộ mình bài tập lớn',
    'viet ho minh luan van ve logistics',
])
def test_it_does_not_write_the_paper_but_offers_sources(ask, question):
    reply = ask(question)
    assert reply['status'] == 'clarify' and 'không viết hộ' in reply['answer'] and 'Tìm luận văn' in reply['suggestions'][0]
    assert ('logistics' in reply['suggestions'][0]) and not reply['sources']


def test_writing_guidance_and_reading_plans_are_not_ghostwriting(ask):
    assert 'khoa ban hành' in ask('Cách trình bày luận văn tốt nghiệp')['answer']
    for question in ('Lập giúp mình lộ trình đọc cho đồ án kế toán', 'Tìm sách về cách viết luận văn', 'Làm sao để mượn luận văn?'):
        assert 'không viết hộ' not in ask(question)['answer'], question


@pytest.mark.parametrize(('author', 'cited'), [
    ('TS. Nguyễn Văn Hinh (Chủ biên); ThS. Đặng Thị Bích Hoài, ThS. Nguyễn Thị Hồng Thu',
     ['Nguyễn Văn Hinh', 'Đặng Thị Bích Hoài', 'Nguyễn Thị Hồng Thu']),
    ('Lê Tùng; GVHD. ThS. Nguyễn Hữu Vĩnh San', ['Lê Tùng']),
    ('Al Ries; Hoài Thanh, Mai Nga (dịch)', ['Al Ries']),
    ('Hà Vũ Hiển (dịch)', ['Hà Vũ Hiển']),
    ('Jurafsky, Martin', ['Jurafsky, Martin']),
    ('PGS. TS. Điện trưởng Nguyễn Hữu Khương', ['Nguyễn Hữu Khương']),
    ('', []), (None, []),
])
def test_a_citation_names_the_writers_only(author, cited):
    """The same cases as "cites the writers of" in frontend/tests/upgrades.test.jsx."""
    assert citation_authors(author) == cited


def test_the_citation_text_has_clean_punctuation():
    apa, ieee = book_citations({'title': 'Sách A : Tập 1', 'author': 'TS. Lê A (Chủ biên); Trần Thị B', 'year': '2024', 'url': 'https://example.test'})
    assert apa.startswith('Lê A & Trần Thị B. (2024). Sách A: Tập 1. Thư viện')
    assert ieee.startswith('Lê A, Trần Thị B, "Sách A: Tập 1," Thư viện')
