"""What a reader needs, said in everyday words: how to do something, what to leave out, whose books to show."""

import pytest
from app.main import create_app
from app.services.advanced_search import advanced_answer
from app.services.book_wording import parse_exact_topic
from app.services.catalog import (
    _BILINGUAL_SYNONYMS,
    SPELLED_SYNONYMS,
    BookInput,
    normalize_catalog,
    save_book,
    titles_with_words,
)
from app.services.everyday import restate, tidy
from app.services.knowledge import today
from app.services.reading_need import (
    is_left_out,
    left_out,
    only_left_out,
    plain_need,
    read_publisher,
)
from app.services.recommendations import is_recommendation_request, recommendation_topic
from app.services.topic_request import (
    closest_first,
    is_thesis,
    main_topic,
    names_topic,
    nearest,
    origin_note,
    search_topic,
    topic_share,
    typed_first,
)
from fastapi.testclient import TestClient

THESIS = 'Dạng tài liệu: Luận án, luận văn'


def printed(house, place='H.', year='2020'):
    return f'Thông tin xuất bản: {place}: {house} , {year}\nDạng tài liệu: Sách truyền thống'


RECORDS = (
    ('Toán cao cấp . Tập 1', 'books', 'Tiếng Việt;', printed('Giáo dục')),
    ('Nguyên lý kế toán', 'books', 'Tiếng Việt;', printed('Thống kê')),
    ('An toàn lao động', 'books', 'Tiếng Việt;', printed('Lao động')),
    ('Kỹ năng quản lý thời gian', 'books', 'Tiếng Việt;', printed('Lao động - Xã hội')),
    ('Xây dựng không gian văn hóa và quản lý di sản', 'books', 'Tiếng Việt;', printed('Xây dựng')),
    ('Giải pháp giảm ùn tắc giao thông : Khóa luận tốt nghiệp', 'books', 'Khóa luận; KL Giao thông;', THESIS),
    ('Kinh tế cảng biển', 'books', 'Tiếng Việt;', printed('Giao thông vận tải')),
    ('Khai thác cảng biển Cát Lái : Luận văn thạc sĩ', 'books', 'Luận văn;', THESIS),
    ('Seaport economics', 'books', 'Tiếng Anh; TA cảng biển;', printed('Routledge', 'London')),
    ('Thiết kế cầu thép', 'books', 'Tiếng Việt;', printed('Giao thông vận tải')),
    ('Nhu cầu nhân lực ngành vận tải', 'books', 'Tiếng Việt;', printed('Thống kê')),
    ('Trí tuệ nhân tạo', 'books', 'Tiếng Việt;', printed('Khoa học và Kỹ thuật')),
    ('Ai nói voi không thể khiêu vũ', 'books', 'Tiếng Việt;', printed('Trẻ')),
    ('Cái bong bóng lợn : Tuyển tập truyện ngắn', 'books', 'Tiếng Việt; Văn học;', printed('Hội Nhà văn')),
    ('Kinh tế Việt Nam và thế giới', 'books', 'Tiếng Việt;', printed('Thống kê')),
    ('Sổ tay đồ án nội thất', 'books', 'Tiếng Việt;', printed('Xây dựng')),
    # A title that is also the name of a publisher.
    ('Giao thông vận tải', 'books', 'Tiếng Việt;', printed('Thống kê')),
)


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path_factory.mktemp('reading-need'), testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as built:
        with app.state.db() as db:
            for number, (title, kind, subjects, description) in enumerate(RECORDS):
                save_book(db, BookInput(title=title, author='Tác giả', year='2020', kind=kind, subjects=subjects, description=description, checked_at=today(), published=True,
                                        source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={900 + number}'))
        yield built
    patch.undo()


def ask(client, question):
    response = client.post('/api/chat', json={'message': question})
    assert response.status_code == 200, response.text
    return response.json()


def titles(client, question):
    return [book['title'] for book in ask(client, question).get('books') or []]


@pytest.mark.parametrize(('question', 'plain'), [
    ('sách dạy cách quản lý thời gian', 'Tìm sách về quản lý thời gian'),
    ('có cuốn nào chỉ cách quản lý thời gian cho sinh viên không', 'Tìm sách về quản lý thời gian'),
    ('em muốn học cách thuyết trình', 'Tìm sách về thuyết trình'),
    ('sách giải thích vì sao tàu nổi', 'Tìm sách về tàu nổi'),
    ('mình muốn đọc gì đó về tâm lý học', 'Tìm sách về tâm lý học'),
    ('có gì hay về robot không', 'Tìm sách về robot'),
    ('nghiên cứu về hành vi khách hàng', 'Tìm sách về hành vi khách hàng'),
    ('đề thi môn triết học ở đâu', 'Sách ôn thi môn triết học'),
    ('đề cương ôn tập pháp luật đại cương', 'Sách ôn thi môn pháp luật đại cương'),
    ('sách cho dân it', 'Tìm sách về công nghệ thông tin'),
    ('sách cho người mất gốc tiếng anh', 'Tìm sách tiếng anh cho người mới bắt đầu'),
    ('sách tiếng anh cho người mất gốc', 'Tìm sách tiếng anh cho người mới bắt đầu'),
    ('em mất gốc toán thì nên đọc sách gì', 'Tìm sách toán cho người mới bắt đầu'),
    ('hướng dẫn viết luận văn', 'Tìm sách về phương pháp nghiên cứu khoa học'),
    ('máy tàu thủy sách nào hay', 'Tìm sách về máy tàu thủy'),
    ('may tau thuy sach nao hay', 'Tim sach ve may tau thuy'),
])
def test_a_need_becomes_a_plain_request(question, plain):
    assert plain_need(question) == plain


@pytest.mark.parametrize('question', [
    'hướng dẫn cách gia hạn sách', 'làm sao để mượn sách về nhà', 'cách tải ebook', 'có gì mới ở thư viện không', 'sách dạy con làm giàu', 'vì sao tài khoản mình bị khóa',
    'mình muốn đọc thêm về quy định mượn sách', 'em muốn biết cách nộp luận văn', 'có gì trên tầng 2 không', 'giúp em viết luận văn', 'đề thi các năm', 'nghiên cứu về dspace',
    'sách về cách mạng tháng tám', 'sách cách nhiệt',
])
def test_questions_about_the_library_are_not_needs(question):
    assert plain_need(question) is None


@pytest.mark.parametrize(('question', 'meaning'), [
    ('chỉ mình cách tải ebook', 'Tìm tài liệu số và tải ebook thế nào?'), ('cách tải ebook', 'Tìm tài liệu số và tải ebook thế nào?'),
    ('trừ thứ 7 ra thư viện mở ngày nào', 'Thư viện mở cửa lúc mấy giờ?'), ('thư viện mở cửa ngày nào', 'Thư viện mở cửa lúc mấy giờ?'),
    ('có gì trên tầng 2 không', 'Thư viện UTH ở đâu?'),
])
def test_library_questions_keep_their_meaning(question, meaning):
    assert restate(tidy(question)) == meaning


def test_what_is_new_lists_this_years_books():
    assert restate('có gì mới ở thư viện không') == f'Sách xuất bản năm {today().year}'


@pytest.mark.parametrize(('question', 'topic', 'kinds', 'other'), [
    ('không cần luận văn, tìm sách về cảng biển', 'cảng biển', ('thesis',), ''),
    ('tìm sách về cảng biển nhưng không phải luận văn', 'cảng biển', ('thesis',), ''),
    ('sách về logistics trừ tạp chí và luận văn', 'logistics', ('journal', 'thesis'), ''),
    ('ngoài sách logistics còn sách nào về kho bãi không', 'kho bãi', (), 'logistics'),
])
def test_what_to_leave_out_is_read(question, topic, kinds, other):
    found = left_out(question)
    assert (found[0], found[3], found[4]) == (topic, kinds, other)


@pytest.mark.parametrize('question', [
    'ngoài giờ hành chính thư viện có mở không', 'trừ thứ 7 ra thư viện mở ngày nào', 'ngoài cơ sở 1 còn cơ sở nào nữa', 'không phải sinh viên có mượn sách được không',
    'không mang thẻ có vào được không', 'trả sách ngoài giờ được không', 'ngoài thẻ sinh viên ra cần gì để mượn sách',
])
def test_a_rule_question_leaves_nothing_out(question):
    assert left_out(question) is None


def test_a_filter_on_its_own_narrows_the_last_search():
    assert only_left_out('không lấy luận văn nhé') == ('thesis',)
    assert only_left_out('không lấy được sách') == ()


def test_theses_are_told_from_books_about_projects():
    assert is_thesis({'title': 'Cảng biển : Luận văn thạc sĩ'}) and is_thesis({'title': 'Cảng biển', 'subjects': 'Khóa luận; KL Kinh tế;'})
    assert is_thesis({'title': 'Cảng biển', 'description': THESIS})
    assert not is_thesis({'title': 'Sổ tay đồ án nội thất', 'subjects': 'Tiếng Việt;', 'description': 'Dạng tài liệu: Sách truyền thống'})
    assert not is_left_out({'title': 'Sổ tay đồ án nội thất', 'kind': 'books'}, ('thesis',))


def test_a_topic_is_named_only_when_its_syllables_stand_together():
    assert topic_share('quản lý thời gian', {'title': 'Kỹ năng quản lý thời gian'}) == 1
    # "Không gian" and "quản lý" hold three of the four syllables, and nothing about time.
    assert topic_share('quản lý thời gian', {'title': 'Xây dựng không gian văn hóa và quản lý di sản'}) == 0.5
    assert names_topic('quản trị mạng', [{'title': 'Quản trị mạng máy tính'}])
    assert not names_topic('quản trị mạng', [{'title': 'Quản trị nhân sự'}])
    assert not names_topic('đường', [{'title': 'Dương lịch'}])
    # "Tài", "không" and "sách" are half of these subjects, not filler words.
    assert not names_topic('báo cáo tài chính', [{'title': 'Báo cáo chính trị của Ban chấp hành'}])
    assert not names_topic('hàng không', [{'title': 'Bảo hiểm hàng hải'}]) and names_topic('hàng không', [{'title': 'Vận tải hàng không'}])
    assert not names_topic('chính sách thuế', [{'title': 'Thuế và chính trị'}])
    assert names_topic('van tai hang khong', [{'title': 'Vận tải hàng không'}]) and not names_topic('co khi', [{'title': 'Khi mùa xuân về'}])


def test_a_place_is_not_the_topic():
    assert main_topic('truyện ngắn việt nam') == 'truyện ngắn'
    assert main_topic('kẹt xe ở tp hcm') == 'kẹt xe'
    assert main_topic('truyện ngắn nga') == 'truyện ngắn' and main_topic('tiểu thuyết của pháp') == 'tiểu thuyết'
    # Nothing else is left, so the place is the topic.
    assert main_topic('việt nam') == 'việt nam'
    assert origin_note('tiểu thuyết nước ngoài') and not origin_note('truyện ngắn') and not origin_note('kinh tế thế giới')


@pytest.mark.parametrize('question', ['tìm truyện ngắn nga', 'tìm truyện ngắn việt nam', 'tìm truyện dài', 'tìm truyện thế giới'])
def test_a_kind_of_story_is_not_a_title(question):
    assert parse_exact_topic(question) is None


def test_every_vietnamese_synonym_has_its_accents():
    for _, targets in _BILINGUAL_SYNONYMS:
        for target in targets:
            spelled = SPELLED_SYNONYMS.get(target)
            assert spelled is None or normalize_catalog(spelled) == target
    everyday = next(place for place, (source, _) in enumerate(_BILINGUAL_SYNONYMS) if source == 'ket xe')
    named = {target for _, targets in _BILINGUAL_SYNONYMS[everyday:] for target in targets if target != 'blockchain'}
    assert named <= set(SPELLED_SYNONYMS)


def test_books_come_before_theses_and_editions_do_not_fill_the_list():
    rows = [{'id': n, 'title': title, 'subjects': subjects} for n, (title, subjects) in enumerate((
        ('Cảng biển', 'Luận văn;'), ('Cảng biển', ''), ('Cảng biển', ''), ('Cảng biển', ''), ('Kinh tế cảng biển', ''), ('Vận tải biển', '')))]
    assert [book['id'] for book in closest_first('cảng biển', rows)] == [1, 2, 4, 3, 0, 5]


def test_titles_with_every_word_are_found_in_any_order(client):
    assert [book['title'] for book in titles_with_words(client.app.state.db, 'biển cảng kinh tế')] == ['Kinh tế cảng biển']
    assert titles_with_words(client.app.state.db, 'của và') == []


@pytest.mark.parametrize(('topic', 'first', 'absent'), [
    ('toán', 'Toán cao cấp . Tập 1', 'An toàn lao động'), ('cầu', 'Thiết kế cầu thép', 'Nhu cầu nhân lực ngành vận tải'), ('AI', 'Trí tuệ nhân tạo', 'Ai nói voi không thể khiêu vũ'),
    ('kẹt xe', 'Giải pháp giảm ùn tắc giao thông : Khóa luận tốt nghiệp', 'Kinh tế cảng biển'),
])
def test_a_short_or_everyday_topic_finds_its_records(client, topic, first, absent):
    found = [book['title'] for book in search_topic(client.app.state, topic)[0]]
    assert found[0] == first
    assert absent not in found[:1]


def test_the_publisher_filters_the_list(client):
    topic, house, held = read_publisher(client.app.state, 'sách của nhà xuất bản giao thông vận tải về cảng biển')
    assert (topic, house, len(held)) == ('cảng biển', 'Giao thông vận tải', 2)
    assert titles(client, 'sách về cảng biển của NXB Giao thông vận tải') == ['Kinh tế cảng biển']
    assert set(titles(client, 'có sách của nhà xuất bản giao thông vận tải không')) == {'Kinh tế cảng biển', 'Thiết kế cầu thép'}
    # No such publisher: the ordinary routes decide.
    assert read_publisher(client.app.state, 'sách toán của nxb không có thật') is None


def test_a_missing_publisher_is_said_before_the_other_books(client):
    reply = ask(client, 'sách về cảng biển của NXB Giáo dục')
    assert reply['answer'].startswith('Mình chưa thấy tài liệu nào về **cảng biển** của NXB Giáo dục')
    assert 'Kinh tế cảng biển' in [book['title'] for book in reply['books']]


def test_left_out_kinds_are_not_shown(client):
    assert set(titles(client, 'sách về cảng biển nhưng không phải luận văn')) == {'Kinh tế cảng biển', 'Seaport economics'}
    assert titles(client, 'không cần sách tiếng anh, chỉ cần sách tiếng việt về cảng biển')[0] == 'Kinh tế cảng biển'
    assert advanced_answer(client.app.state, 'sách về cảng biển nhưng không phải luận văn', [], None) is None


def test_a_list_that_misses_the_topic_says_so(client):
    reply = ask(client, 'sách về nuôi cá cảnh')
    assert 'phù hợp nhất' not in reply['answer'] and 'tìm được' not in reply['answer']


@pytest.mark.parametrize(('question', 'words'), [
    ('sách nào dày nhất', 'không ghi số trang'), ('cuốn nào mỏng nhất trong thư viện', 'không ghi số trang'), ('sách nào đắt nhất', 'không ghi số trang'),
    ('sách cũ nhất thư viện', 'Năm cũ nhất'), ('giúp em viết luận văn', 'không viết hộ'),
])
def test_questions_the_catalogue_cannot_rank(client, question, words):
    reply = ask(client, question)
    assert words in reply['answer'] and not reply.get('books')


@pytest.mark.parametrize(('question', 'plain'), [
    ('em muốn cải thiện kỹ năng lập trình', 'Gợi ý sách về kỹ năng lập trình'),
    ('muốn rèn luyện kỹ năng giao tiếp', 'Gợi ý sách về kỹ năng giao tiếp'),
    ('em cần nâng cao kiến thức về logistics thì nên đọc sách gì', 'Gợi ý sách về logistics'),
    ('thư viện nên cải thiện wifi', None),
    ('em muốn cải thiện chất lượng phòng đọc của thư viện', None),
])
def test_a_skill_to_improve_is_a_subject(question, plain):
    assert plain_need(question) == plain


def test_principles_name_a_subject_not_an_easy_book():
    assert recommendation_topic('em muốn học nguyên lý máy') == ('nguyen ly may', None)
    assert recommendation_topic('sách nhập môn kế toán') == ('ke toan', 'beginner')
    assert not is_recommendation_request('sách nguyên lý máy tiếng Việt')
    assert recommendation_topic('tìm sách giúp cải thiện kỹ năng thuyết trình trước đám đông')[0] == 'thuyet trinh'
    assert 'ky nang mem' in recommendation_topic('gợi ý sách kỹ năng mềm')[0]


def test_an_english_word_after_a_vietnamese_topic():
    assert restate('mạng máy tính books') == 'Tìm sách mạng máy tính'
    assert restate('java books') == 'Tìm sách java'


def test_the_search_page_puts_the_typed_accents_first():
    books = [{'id': number, 'title': title} for number, title in enumerate(['An toàn lao động', 'Kế toán', 'Toán cao cấp', 'Vật lý', 'Mathematics'])]
    assert [book['title'] for book in typed_first('toán', books)] == ['Kế toán', 'Toán cao cấp', 'Vật lý', 'Mathematics', 'An toàn lao động']
    # Without accents nothing tells the spellings apart.
    assert typed_first('toan', books) is books


def test_the_search_page_and_its_first_page_agree(client):
    titles = [book['title'] for book in client.get('/api/catalog', params={'q': 'toán'}).json()['items']]
    assert titles.index('Toán cao cấp . Tập 1') < titles.index('An toàn lao động')


def test_several_books_on_the_topic_leave_the_distant_ones_out():
    named = [{'id': number, 'title': f'Phong thủy {number}'} for number in range(3)]
    distant = {'id': 9, 'title': 'Thủy lực'}
    assert nearest('phong thủy', [*named, distant], {9}) == named
    assert distant in nearest('phong thủy', [*named[:2], distant], {9})


def test_a_dated_list_without_the_topic_says_so(client):
    reply = client.post('/api/chat', json={'message': 'luận văn về nuôi cá cảnh'}).json()
    assert not reply.get('books') or 'chưa' in reply['answer'].lower()


def test_books_to_borrow_start_with_the_subject(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    titles = [f'Báo cáo {number} của ngành logistics' for number in range(6)] + ['Logistics căn bản', 'Giáo trình logistics']
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as built:
        with app.state.db() as db:
            for number, title in enumerate(titles):
                save_book(db, BookInput(title=title, author='Tác giả', year='2020', kind='books', description=printed('Thống kê'), checked_at=today(), published=True,
                                        source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={700 + number}'))
        shown = [book['title'] for book in built.post('/api/chat', json={'message': 'em muốn mượn sách về logistics'}).json()['books']]
    assert set(shown[:2]) == {'Logistics căn bản', 'Giáo trình logistics'}


@pytest.mark.parametrize('without', ['nhưng không phải', 'loại trừ', 'trừ'])
def test_excluded_subject_after_the_requested_one(client, without):
    reply = ask(client, f'Tìm sách về cảng biển {without} khai thác cảng biển')
    assert 'Kinh tế cảng biển' in [b['title'] for b in reply['books']]
    assert all('Khai thác' not in b['title'] for b in reply['books'])
    assert 'không gồm khai thác cảng biển' in reply['answer']


def test_a_negated_author_is_not_a_subject_filter(client):
    reply = ask(client, 'Tìm sách kế toán không phải tác giả Nguyễn Văn Nam')
    assert not reply['books'] and reply['status'] == 'clarify'


def test_story_before_a_complete_catalogue_request(client):
    reply = ask(client, 'Em đang làm báo cáo ở công ty, trên mạng không thấy, thư viện có sách về an toàn lao động không?')
    assert reply['books'][0]['title'] == 'An toàn lao động'


@pytest.mark.parametrize('rest', ['không phải Trần An', 'nhưng không phải sách nâng cao'])
def test_an_author_or_level_left_out_is_not_silently_ignored(client, rest):
    assert not ask(client, f'Tìm sách về kế toán {rest}').get('books')
