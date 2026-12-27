"""Conversations: short messages that need the earlier turns, and questions about the reader's own account."""

from datetime import date

import pytest
from app.main import create_app
from app.services.catalog import BookInput, save_book
from app.services.knowledge import today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}
PRINT = 'Dạng tài liệu: Sách truyền thống\nChỉ số Phân loại thập phân Dewey: 005.133'
NOW = date(2026, 12, 22)
BOOKS = (
    # title, author, year, kind, subjects
    ('Giáo trình lập trình python', 'Trần Đăng Hưng', '2024', 'books', 'Python; Tiếng Việt'),
    ('Python nhập môn', 'Lê Bình', '2019', 'books', 'Python; Tiếng Việt'),
    ('Python nâng cao', 'Lê Bình', '2021', 'books', 'Python; Tiếng Việt'),
    ('Python for Everybody', 'Charles Severance', '2016', 'digital', 'Python; Tiếng Anh'),
    ('Python Crash Course', 'Eric Matthes', '2023', 'digital', 'Python; Tiếng Anh'),
    ('Python Cookbook', 'David Beazley', '2013', 'digital', 'Python; Tiếng Anh'),
    ('Fluent Python', 'Luciano Ramalho', '2022', 'digital', 'Python; Tiếng Anh'),
    ('Nguyên lý kế toán', 'Phan Đức Dũng', '2012', 'books', 'Kế toán'),
    ('Kế toán quản trị', 'Phạm Văn Dược', '2009', 'books', 'Kế toán'),
    ('Giải tích 1', 'Nguyễn Đình Trí', '2015', 'books', 'Giải tích'),
    ('Giải tích 2', 'Nguyễn Đình Trí', '2016', 'books', 'Giải tích'),
    ('Kinh tế vi mô', 'Lê Bảo Lâm', '2016', 'books', 'Kinh tế vi mô'),
    ('An toàn hàng hải', 'Võ Nam', '2014', 'books', 'Hàng hải'),
    ('Phát triển logistics tại Hải Phòng: Luận văn thạc sĩ', 'Vũ Lan', '2022', 'digital', 'Logistics'),
    ('Tối ưu kho logistics: Luận văn thạc sĩ', 'Đỗ Hà', '2025', 'digital', 'Logistics'),
    ('Quản trị logistics', 'Lê Minh', '2020', 'books', 'Logistics'),
)


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    patch.setenv('ENABLE_CIRCULATION', 'true')
    for module in ('opening_hours', 'everyday', 'followup', 'circulation', 'visit_plan'):
        patch.setattr(f'app.services.{module}.today', lambda: NOW)
    application = create_app(tmp_path_factory.mktemp('followups'), testing=True)
    with TestClient(application, headers=HEADERS) as opened:
        with application.state.db() as db:
            ids = {}
            for number, (title, author, year, kind, subjects) in enumerate(BOOKS):
                ids[title] = save_book(db, BookInput(
                    title=title, author=author, year=year, kind=kind, subjects=subjects, description=PRINT if kind == 'books' else '',
                    source_url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={5000 + number}',
                    checked_at=today(), published=True))
        for name, email in (('Nguyễn Minh An', 'an@example.test'), ('Trần Gia Bình', 'binh@example.test'), ('Lê Thảo Chi', 'chi@example.test')):
            reply = opened.post('/api/auth/register', json={'name': name, 'email': email, 'password': 'mat-khau-thu-123'})
            assert reply.status_code in (200, 201), reply.text
        with application.state.db() as db:
            users = dict(db.execute('SELECT email, id FROM users').fetchall())
            books = {row['title']: row['id'] for row in db.execute('SELECT id, title FROM books').fetchall()}
            loans = (
                ('an', 'Nguyên lý kế toán', 'checked_out', '2026-12-24', None, '', None),
                ('an', 'Kinh tế vi mô', 'reserved', None, None, '', '2026-12-25'),
                ('an', 'An toàn hàng hải', 'returned', '2026-12-18', '2026-12-16T03:00:00Z', '', None),
                ('binh', 'Kế toán quản trị', 'checked_out', '2026-12-17', None, '', None),
            )
            for who, title, status, due, returned, _, hold in loans:
                db.execute(
                    'INSERT INTO catalog_loans(book_id, user_id, status, due_date, returned_at, hold_until, checked_out_at) VALUES (?,?,?,?,?,?,?)',
                    (books[title], users[f'{who}@example.test'], status, due, returned, hold, None if status == 'reserved' else '2026-12-10T03:00:00Z'))
        yield application
    patch.undo()


class Talk:
    """One conversation, sent the way the browser sends it."""

    def __init__(self, app, who=None):
        self.client, self.who, self.history, self.conversation = TestClient(app, headers=HEADERS), who, [], None
        if who:
            reply = self.client.post('/api/auth/login', json={'email': f'{who}@example.test', 'password': 'mat-khau-thu-123'})
            assert reply.status_code == 200, reply.text

    def say(self, message):
        body = {'message': message}
        if not self.who:
            body['history'] = self.history[-20:]
        elif self.conversation:
            body['conversation_id'] = self.conversation
        response = self.client.post('/api/chat', json=body)
        assert response.status_code == 200, (message, response.text)
        reply = response.json()
        self.conversation = reply.get('conversation_id') or self.conversation
        turn = {'role': 'assistant', 'content': reply['answer'], 'book_ids': [book['id'] for book in reply.get('books') or []][:5],
                'list_book_ids': (reply.get('list_book_ids') or [])[:5]}
        if reply.get('summary'):
            turn['summary'] = reply['summary']
        self.history += [{'role': 'user', 'content': message}, turn]
        return reply


def titles(reply):
    return [book['title'] for book in reply.get('books') or []]


@pytest.fixture
def guest(app):
    return Talk(app)


def test_questions_about_one_book_keep_that_book(guest):
    listed = titles(guest.say('sách python'))
    first = next(title for title in listed if title == 'Giáo trình lập trình python')
    guest.say(f'cuốn số {listed.index(first) + 1} còn không')
    for message, expected in (
        ('tóm tắt đi', first), ('tác giả là ai', 'Trần Đăng Hưng'), ('của ai viết', 'Trần Đăng Hưng'), ('xuất bản năm nào', '2024'),
        ('trích dẫn cuốn đó', 'APA 7'), ('nó nằm ở kệ nào', '005.133'), ('kết luận của nó là gì', first), ('đọc online được không', 'Chưa có bản đọc trực tuyến'),
    ):
        reply = guest.say(message)
        assert titles(reply) == [first] and expected in reply['answer'], (message, reply['answer'])
    borrowed = guest.say('mượn cuốn đó')
    assert borrowed['circulation_action']['title'] == first
    assert titles(guest.say('thế cuốn thứ 2 thì sao')) == [listed[1]]


def test_numbers_without_so_and_the_last_book(guest):
    listed = titles(guest.say('sách python'))
    assert titles(guest.say('cuốn 2')) == [listed[1]]
    assert titles(guest.say('tóm tắt cuốn 3')) == [listed[2]]
    assert titles(guest.say('cuốn cuối')) == [listed[-1]]
    beyond = guest.say('cuốn 9')
    assert beyond['status'] == 'clarify' and f'có {len(listed)} tài liệu' in beyond['answer']
    # Opening hours in between do not make the reader search again.
    guest.say('thư viện mở cửa mấy giờ')
    assert titles(guest.say('cuốn số 1')) == [listed[0]]


def test_borrowing_by_number_is_not_mistaken_for_a_pick(guest):
    listed = titles(guest.say('sách kế toán'))
    reply = guest.say('mượn cuốn số 1')
    assert reply['circulation_action']['type'] == 'login_required' and titles(reply) == [listed[0]]


def test_filters_add_up(guest):
    guest.say('sách python')
    printed = titles(guest.say('chỉ sách giấy thôi'))
    assert set(printed) == {'Giáo trình lập trình python', 'Python nhập môn', 'Python nâng cao'}
    recent = guest.say('từ năm 2020 trở lại đây')
    assert set(titles(recent)) == {'Giáo trình lập trình python', 'Python nâng cao'}
    assert 'sách giấy, từ năm 2020' in recent['answer']
    assert titles(guest.say('có cuốn nào mới hơn không')) == ['Giáo trình lập trình python', 'Python nâng cao']


def test_years_can_be_left_out(guest):
    guest.say('sách python')
    assert not {'Python for Everybody', 'Python Cookbook', 'Python nhập môn'} & set(titles(guest.say('loại bỏ sách trước 2020')))
    assert set(titles(guest.say('không lấy cuốn nào sau 2021'))) >= {'Python nhập môn', 'Python nâng cao'}


def test_loose_wording_still_filters_the_list(guest):
    listed = titles(guest.say('sách python'))
    assert titles(guest.say('cái thứ 2 của ai')) == [listed[1]]
    guest.say('sách python')
    assert titles(guest.say('mới hơn 2021')) and all(int(book['year']) > 2021 for book in guest.say('mới hơn 2021')['books'])
    guest.say('sách kinh tế vi mô')
    assert titles(guest.say('cuốn nào phù hợp năm nhất')) == ['Kinh tế vi mô']


def test_a_remark_about_the_list_does_not_end_the_search(guest):
    guest.say('sách python')
    guest.say('mắc quá')
    digital = guest.say('có bản điện tử không')
    assert 'python' in digital['answer'] and all(book['kind'] == 'digital' for book in digital['books'])
    assert titles(guest.say('khó quá có cuốn nào dễ hơn không'))[0] in ('Python nhập môn', 'Python for Everybody', 'Python Crash Course')


def test_an_empty_filter_does_not_trap_the_next_one(guest):
    guest.say('sách python')
    assert titles(guest.say('trước năm 2000')) == []
    english = titles(guest.say('chỉ lấy bản tiếng anh'))
    assert set(english) == {'Python for Everybody', 'Python Crash Course', 'Python Cookbook', 'Fluent Python'}


def test_more_books_are_never_the_ones_already_shown(guest):
    first = titles(guest.say('sách python'))
    second = titles(guest.say('còn cuốn nào khác không'))
    assert second and not set(first) & set(second) and all('ython' in title for title in second)
    done = guest.say('xem thêm')
    assert not titles(done) and 'Bạn đã xem hết' in done['answer']


def test_more_books_without_a_subject_asks_for_one(guest):
    reply = guest.say('sách khác')
    assert reply['status'] == 'clarify' and 'chủ đề nào' in reply['answer']


def test_level_filter_reads_the_titles(guest):
    guest.say('sách python')
    assert titles(guest.say('cuốn nào phù hợp cho người mới')) == ['Python nhập môn']
    assert titles(guest.say('nâng cao')) == ['Python nâng cao']


def test_newest_keeps_the_kind_of_document(guest):
    guest.say('luận văn logistics')
    reply = guest.say('có cuốn nào mới hơn không')
    assert titles(reply)[0].startswith('Tối ưu kho logistics') and 'luận văn mới nhất về **logistics**' in reply['answer']


def test_a_subject_can_follow_an_open_request(guest):
    guest.say('mình cần sách')
    assert 'Giải tích 1' in titles(guest.say('môn giải tích'))
    assert titles(guest.say('tập 2'))[0] == 'Giải tích 2'
    guest.say('thôi, tìm sách kinh tế vi mô')
    assert guest.history[-1]['book_ids']


def test_service_followups_keep_their_subject(guest):
    for opening, turns in (
        ('phí trễ hạn bao nhiêu', (('2 cuốn trễ 10 ngày', '20.000đ'), ('đóng ở đâu', 'quầy'), ('không đóng thì sao', 'chưa thể đăng ký mượn thêm'))),
        ('mượn sách thế nào', (('được mấy cuốn', 'tối đa 5 cuốn'), ('bao lâu', '14 ngày'), ('nếu làm mất thì sao', 'báo thư viện'))),
        ('gia hạn sách thế nào', (('được mấy lần', '1 lần'), ('thêm được bao nhiêu ngày', '7 ngày'))),
        ('phí phạt tính sao vậy', (('nếu không trả luôn thì sao', 'Bạn trả càng sớm thì phí càng ít'),)),
        ('thư viện mở cửa mấy giờ', (('còn chủ nhật', 'nghỉ phục vụ'), ('thế lễ thì sao', 'Lễ, Tết'))),
    ):
        guest.history = []
        guest.say(opening)
        for message, expected in turns:
            reply = guest.say(message)
            assert expected in reply['answer'] and not titles(reply), (opening, message, reply['answer'])


def test_the_place_asked_about_is_the_library_not_a_shelf(guest):
    guest.say('sách python')
    guest.say('thư viện mở cửa mấy giờ')
    assert 'Võ Oanh' in guest.say('ở đâu')['answer']


def test_english_followups(guest):
    listed = titles(guest.say('i need books about python'))
    assert titles(guest.say('the first one')) == listed[:1]
    assert titles(guest.say('who wrote it?')) == listed[:1]
    assert not set(titles(guest.say('show me more'))) & set(listed)


@pytest.mark.parametrize('question', [
    'Bình đang mượn sách gì', 'Nguyễn Văn An đã trả sách chưa', 'ai đang mượn cuốn Kinh tế vi mô', 'xem phiếu của bạn An',
])
def test_naming_another_reader_is_refused(app, question):
    for who in (None, 'chi'):
        reply = Talk(app, who).say(question)
        assert reply['status'] == 'not_found' and 'người khác' in reply['answer'] and not titles(reply), (who, reply['answer'])


@pytest.mark.parametrize('question', ['Sinh viên đang mượn sách có được mượn thêm không', 'Sách đang mượn xem ở đâu'])
def test_a_noun_at_the_start_is_not_a_name(guest, question):
    assert 'người khác' not in guest.say(question)['answer']


@pytest.mark.parametrize(('who', 'question', 'expected'), [
    ('an', 'mình còn mượn được mấy cuốn nữa', 'mượn thêm được 3 cuốn'),
    ('an', 'lịch sử mượn của tôi', 'An toàn hàng hải'),
    ('an', 'sách nào mình đã trả', 'đã trả 16/12/2026'),
    ('an', 'cuốn nào sắp đến hạn', 'hạn trả 24/12/2026'),
    ('an', 'phiếu của mình tới đâu rồi', 'giữ đến 25/12/2026'),
    ('an', 'mình là ai', 'Nguyễn Minh An'),
    ('an', 'đổi email được không', 'chưa cho tự đổi tên hoặc email'),
    ('binh', 'sách nào của mình quá hạn', 'Quá hạn 5 ngày'),
    ('binh', 'tại sao mình bị phạt', '5.000đ'),
    ('binh', 'mình mượn thêm sách được không', 'chưa mượn thêm được'),
    ('binh', 'tại sao không mượn được', 'còn 1 cuốn quá hạn'),
    ('binh', 'trả sách rồi mà vẫn báo nợ', 'Trả sách và đóng phí là hai bước riêng'),
    ('chi', 'mình còn mượn được mấy cuốn nữa', 'mượn thêm được 5 cuốn'),
    ('chi', 'lịch sử mượn của tôi', 'chưa có phiếu nào'),
    ('chi', 'tủ sách của mình có gì', 'Tủ sách của bạn đang trống'),
])
def test_own_account_questions_read_the_readers_own_rows(app, who, question, expected):
    reply = Talk(app, who).say(question)
    assert expected in reply['answer'] and not titles(reply), reply['answer']


@pytest.mark.parametrize('question', ['lịch sử mượn của tôi', 'mình còn mượn được mấy cuốn nữa', 'tủ sách của mình có gì', 'cuốn nào sắp đến hạn'])
def test_own_account_questions_ask_a_guest_to_sign_in(guest, question):
    reply = guest.say(question)
    assert reply['circulation_action']['type'] == 'login_required' and 'đăng nhập' in reply['answer'].lower()


def test_guests_still_get_the_steps_for_cancelling(guest):
    assert 'Hủy đăng ký' in guest.say('muốn hủy đăng ký mượn')['answer']


def test_numbers_after_the_loan_list_mean_those_loans(app):
    talk = Talk(app, 'an')
    talk.say('tôi đang mượn những sách nào')
    renew = talk.say('gia hạn cuốn đầu tiên')['circulation_action']
    assert (renew['type'], renew['suggested_action'], renew['title']) == ('manage_loan', 'renew', 'Nguyên lý kế toán')
    cancel = talk.say('hủy cuốn 2')['circulation_action']
    assert (cancel['suggested_action'], cancel['title']) == ('cancel', 'Kinh tế vi mô')

def test_courtesy_preserves_language_and_more_filters(guest):
    guest.say('sách python')
    english = titles(guest.say('có bản tiếng anh không vậy'))
    assert set(english) == {'Python for Everybody', 'Python Crash Course', 'Python Cookbook', 'Fluent Python'}
    more = guest.say('thêm vài cuốn nữa nha ad')
    assert 'nữa**' not in more['answer']
    assert all('Python' in title for title in titles(more))


def test_spelled_ordinal_with_availability_question(guest):
    listed = titles(guest.say('sách python'))
    assert titles(guest.say('quyển thứ ba còn bản nào ko')) == [listed[2]]



@pytest.mark.parametrize('place', ['cuốn thứ hai', 'quyển thứ 2', 'cuốn 2', 'cuốn số 2'])
def test_similar_books_accepts_every_way_to_name_a_position(guest, place):
    second = titles(guest.say('sách python'))[1]
    reply = guest.say(f'có cuốn nào tương tự {place} không')
    assert f'liên quan đến “{second}”' in reply['answer'] and titles(reply), reply['answer']


def ask(app, question, who=None):
    return Talk(app, who).say(question)


@pytest.mark.parametrize(('question', 'lead'), [
    ('mai em ghé lấy sách được không', 'Được. Ngày mai'),
    ('hôm nay 18h em qua lấy sách kịp không', 'Được. Hôm nay'),
    ('hôm nay 20h em qua lấy sách kịp không', 'Chưa được. Hôm nay'),
    ('chủ nhật em lên cs2 lấy sách', 'Không kịp.'),
])
def test_visit_answers_with_a_verdict_for_that_day(app, monkeypatch, question, lead):
    monkeypatch.setattr('app.services.visit_plan._now_clock', lambda: '09:00')
    reply = ask(app, question, 'an')
    assert reply['answer'].startswith(f'**{lead}'), reply['answer']
    assert 'Kinh tế vi mô' in reply['answer'] and 'Nguyên lý kế toán' not in reply['answer']
    assert 'thẻ bạn đọc' in reply['answer'] and 'giữ đến hết 25/12/2026' in reply['answer']


def test_closed_or_late_day_offers_the_nearest_open_one(app, monkeypatch):
    monkeypatch.setattr('app.services.visit_plan._now_clock', lambda: '09:00')
    assert '**Thứ Sáu 25/12/2026**' in ask(app, 'chủ nhật em lên cs2 lấy sách', 'an')['answer']
    with app.state.db() as db:
        db.execute("INSERT INTO schedules(branch,weekday,opens,closes,valid_from,valid_until,closed,note,source_title,source_url,checked_at,verified_by) "
                   "VALUES ('2',2,'','','2026-12-23','2026-12-23',TRUE,'Bảo trì','Thông báo','https://lic.ut.edu.vn/bao-tri','2026-12-20',(SELECT min(id) FROM users))")
    try:
        closed = ask(app, 'mai em ghé cơ sở 2 lấy sách được không', 'an')
        assert closed['answer'].startswith('**Chưa được. Ngày mai') and '**Hôm nay (Thứ Ba 22/12/2026)**' in closed['answer'], closed['answer']
        # Only that campus is closed.
        assert ask(app, 'mai em ghé cơ sở 1 lấy sách được không', 'an')['answer'].startswith('**Được.')
    finally:
        with app.state.db() as db:
            db.execute("DELETE FROM schedules WHERE note='Bảo trì'")


def test_visit_to_return_counts_the_fee_up_to_that_day(app):
    reply = ask(app, 'mai em ghé trả sách được không', 'binh')
    assert 'Kế toán quản trị' in reply['answer'] and 'trễ 6 ngày, phí tạm tính 6.000đ' in reply['answer'], reply['answer']
    assert '6.000đ phí trễ hạn' in reply['answer'] and 'Kinh tế vi mô' not in reply['answer']


def test_briefing_puts_the_urgent_things_first(app):
    late = ask(app, 'hôm nay em cần làm gì', 'binh')['answer']
    assert '1. **Trả ngay Kế toán quản trị**' in late and 'trễ 5 ngày' in late
    busy = ask(app, 'em có việc gì với thư viện không', 'an')['answer']
    assert busy.startswith('**Bạn có 2 việc') and busy.index('Kinh tế vi mô') < busy.index('Nguyên lý kế toán')
    assert ask(app, 'tóm tắt tình hình mượn của em', 'chi')['answer'].startswith('**Hôm nay bạn không có việc gì gấp')


def test_guest_and_other_questions_do_not_get_a_plan(app):
    guest = ask(app, 'mai em ghé lấy sách được không')
    assert guest['circulation_action']['type'] == 'login_required' and 'Kinh tế vi mô' not in guest['answer']
    for question in ('trả sách trễ 3 ngày phạt bao nhiêu', 'mai thư viện mở cửa không', 'tìm sách lấy nét chụp ảnh', 'sách mượn cs3 mang qua cs1 trả được không',
                     'hôm nay em quên thẻ nên nhờ bạn ra quầy lấy sách'):
        reply = ask(app, question, 'an')
        assert 'Mang theo' not in reply['answer'], (question, reply['answer'])


def test_combined_conditions_and_followups(guest):
    first = guest.say('sach python tieng viet sau 2018 moi nhat truoc')
    assert [b['year'] for b in first['books']] == ['2024', '2021', '2019']
    assert 'tiếng Việt' in first['answer']
    assert titles(guest.say('chỉ lấy bản in')) == titles(first)
    assert [b['year'] for b in guest.say('sau 2020 thôi')['books']] == ['2024', '2021']
    reply = guest.say('mới nhất trước')
    assert [b['year'] for b in reply['books']] == ['2024', '2021']
    assert all(word in reply['answer'] for word in ('tiếng Việt', 'sách giấy', '2021', 'mới nhất trước'))


def test_combined_range_and_language_evidence(guest):
    reply = guest.say('tài liệu số tiếng Anh về python từ 2022 đến 2023')
    assert set(titles(reply)) == {'Python Crash Course', 'Fluent Python'}
    assert len(reply['sources']) == 2
    reply = guest.say('sách kế toán tiếng Việt bản in trước 2011')
    # The record has no language label, the title is Vietnamese.
    assert titles(reply) == ['Kế toán quản trị'] and 'bỏ bộ lọc' not in reply['answer']


def test_combined_stock_is_never_inferred_from_default_copies(guest):
    reply = guest.say('sách python bản in tiếng Việt còn mượn được sau 2020')
    assert reply['status'] == 'needs_confirmation'
    assert 'bỏ bộ lọc **còn bản cho mượn theo kho website**' in reply['answer']
    assert {b['year'] for b in reply['books']} == {'2021', '2024'}


@pytest.mark.parametrize(('question', 'topic', 'kept'), [
    ('em cần 3 cuốn marketing tiếng việt từ 2019', 'marketing', {'count': 3, 'language': 'viet', 'since': 2019}),
    ('giáo trình toán cao cấp cho sinh viên năm nhất, mới nhất trước', 'toán cao cấp', {'label': 'giáo trình', 'newest': True}),
    ('tìm luận văn thạc sĩ về cảng biển mới nhất', 'cảng biển', {'label': 'luận văn', 'newest': True}),
    ('sách còn mượn được mà mới nhất về kế toán', 'kế toán', {'available': True, 'newest': True}),
    ('sách trước năm 2000 về thủy lợi', 'thủy lợi', {'until': 1999}),
    ('em cần giáo trình xác suất thống kê bản mới nhất', 'xác suất thống kê', {'label': 'giáo trình', 'newest': True}),
    ('tim sach logistics tieng anh giup minh nha', 'logistics', {'language': 'anh'}),
    ('sách cơ sở dữ liệu tiếng anh', 'cơ sở dữ liệu', {'language': 'anh'}),
    ('sách từ 2015 về mã hóa tiếng anh', 'mã hóa', {'since': 2015, 'language': 'anh'}),
])
def test_conditions_are_kept_wherever_they_stand(question, topic, kept):
    from app.services.followup import combined_search
    wanted = combined_search(question)
    assert wanted.topic == topic and {name: getattr(wanted, name) for name in kept} == kept


@pytest.mark.parametrize('question', ['em mượn 2 cuốn sách in bị trễ 3 ngày', 'sách ngữ pháp tiếng anh', 'sách tiếng anh', 'sách in quá hạn thì sao', 'năm 2020 thư viện mở cửa mấy giờ'])
def test_service_and_language_study_questions_are_not_filtered_searches(question):
    from app.services.followup import combined_search
    assert combined_search(question) is None


def test_switch_to_print_keeps_the_topic(guest):
    guest.say('sách python')
    assert '**python** (sách giấy)' in guest.say('đổi sang sách giấy')['answer']


def test_vietnamese_title_on_an_english_shelf_is_not_an_english_book():
    from app.services.book_wording import in_language
    shelf = {'title': 'Lập trình ứng dụng cơ sở dữ liệu', 'subjects': 'TA Công nghệ thông tin;', 'description': ''}
    assert in_language(shelf, 'viet') and not in_language(shelf, 'anh')
    taught = {'title': 'Từ điển cách dùng Tiếng Anh', 'subjects': 'TA Ngoại ngữ; Tiếng Anh;', 'description': ''}
    assert in_language(taught, 'anh')
