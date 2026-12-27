"""Library questions in the reader's own words: the phrasebook, the closest question, and what is offered when that is unsure."""

import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from app.api import auth
from app.main import create_app
from app.services import meant, nearest_question
from app.services.assistant import answer_question
from app.services.knowledge import KnowledgeInput, insert_knowledge, published_rows
from app.services.nearest_question import (
    NOT_SURE_WHICH,
    UNDERSTOOD,
    Near,
    choices,
    clear_question,
    outside,
    same_question,
    worded_as,
)
from app.services.rag_service import normalize
from app.services.service_questions import phrases
from app.services.topic_request import NOTHING_NAMED
from fastapi.testclient import TestClient

FAQ = Path(__file__).parents[1] / 'data/faq'
CANONICAL = tuple(dict.fromkeys(question for _, question in phrases() if question))
WORDINGS = tuple((text, question) for text, question in phrases() if question and text != question)


@pytest.fixture(scope='module')
def client(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path_factory.mktemp('service-questions'), testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as built:
        # The guides the live website serves: the starting set comes with the database, the reviewed packs are imported.
        with app.state.db() as db:
            for pack in sorted(FAQ.glob('public-library-*.json')):
                for row in json.loads(pack.read_text(encoding='utf-8')):
                    insert_knowledge(db, KnowledgeInput.model_validate(row))
        yield built
    patch.undo()


def ask(client, question, history=()):
    response = client.post('/api/chat', json={'message': question, 'history': list(history)})
    assert response.status_code == 200, response.text
    return response.json()


def without_lead(answer):
    return re.sub(rf'^{re.escape(UNDERSTOOD)}\*\*.*?\*\*\s*', '', answer)


class Words:
    """Stands in for the embedding model: two texts are alike when they share words."""

    def query_embed(self, texts):
        for text in texts:
            vector = np.full(256, 0.02, dtype='float32')
            for word in normalize(text).split():
                vector[sum(ord(letter) * 31 ** place for place, letter in enumerate(word)) % 256] += 1
            yield vector


def with_vectors(model=None):
    model = model or Words()
    return SimpleNamespace(vectors=SimpleNamespace(model=model, query_vector=lambda text: next(iter(model.query_embed([text])))), settings=SimpleNamespace(testing=False))


# The phrasebook ---------------------------------------------------------------------------------------------------------------------------

def test_no_wording_belongs_to_two_questions():
    held = {}
    for text, question in phrases():
        assert held.setdefault(normalize(text), question) == question, text


def test_every_question_of_the_phrasebook_has_an_answer(client):
    weak = [question for question in CANONICAL
            if (reply := answer_question(client.app.state, question)).get('unsure') or reply['status'] == 'not_found' or NOT_SURE_WHICH in reply['answer']]
    # An empty test catalogue has no newest book to name.
    assert [question for question in weak if question != 'Sách mới nhất trong thư viện'] == []


def test_every_wording_is_read_as_its_question():
    assert [(text, question) for text, question in WORDINGS if normalize(text) != normalize(question) and worded_as(text) != question] == []


def test_a_wording_gets_the_answer_of_its_question(client):
    for text, question in WORDINGS[::9]:
        assert without_lead(answer_question(client.app.state, text)['answer']) == without_lead(answer_question(client.app.state, question)['answer']), text


@pytest.mark.parametrize(('message', 'question'), [
    ('Cách mượn sách?', 'Mượn sách trên website thế nào?'),
    ('ad ơi, cách mượn sách ạ', 'Mượn sách trên website thế nào?'),
    ('cach muon sach', 'Mượn sách trên website thế nào?'),
    ('“cách mượn sách”', None),
    ('sách kế toán', None),
])
def test_a_wording_is_known_with_courtesies_and_without_accents(message, question):
    assert worded_as(message) == question


def test_accents_that_were_typed_must_agree():
    assert worded_as('bao lâu thì phải trả sách')
    assert worded_as('bảo lâu thì phải trả sách') is None


def test_an_open_book_keeps_its_own_questions(client):
    history = [{'role': 'user', 'content': 'thư viện mở cửa mấy giờ'}, {'role': 'assistant', 'content': 'Giờ phục vụ thư viện UTH tại cả ba cơ sở: 07:30–18:30.'}]
    assert '5 cuốn' in ask(client, 'một lần mượn được bao nhiêu quyển', history)['answer']


# The closest question ---------------------------------------------------------------------------------------------------------------------

def test_two_questions_worded_alike_are_one():
    near = [Near('Trả sách ở đâu?', 0.9, 0.95), Near('Gia hạn sách thế nào?', 0.88, 0.9)]
    assert same_question(near) == 'Trả sách ở đâu?'
    assert same_question([Near('Trả sách ở đâu?', 0.9, 0.92)]) is None
    assert same_question([Near(None, 0.9, 0.99)]) is None
    assert same_question([]) is None


def test_only_a_question_well_ahead_of_the_others_is_answered():
    ahead = [Near('Trả sách ở đâu?', 0.85, 0.7), Near('Gia hạn sách thế nào?', 0.55, 0.6)]
    assert clear_question(ahead) == 'Trả sách ở đâu?'
    assert clear_question([ahead[0], Near('Gia hạn sách thế nào?', 0.65, 0.6)]) is None
    assert clear_question([Near('Trả sách ở đâu?', 0.75, 0.7), Near('Gia hạn sách thế nào?', 0.2, 0.6)]) is None
    assert clear_question([Near(None, 0.95, 0.7), ahead[1]]) is None
    assert clear_question(ahead[:1]) is None


def test_the_choices_are_the_questions_near_the_best():
    near = [Near('Trả sách ở đâu?', 0.8, 0.7), Near(None, 0.7, 0.6), Near('Gia hạn sách thế nào?', 0.6, 0.6), Near('OPAC là gì?', 0.3, 0.2)]
    assert choices(near) == ['Trả sách ở đâu?', 'Gia hạn sách thế nào?']
    assert choices(near, floor=0.9) == []
    assert choices([Near(None, 0.9, 0.9), near[0]]) == []


def test_a_remark_outside_the_library_offers_nothing():
    assert outside([Near(None, 0.9, 0.9), Near('Trả sách ở đâu?', 0.5, 0.4)])
    assert not outside([Near(None, 0.7, 0.9), Near('Trả sách ở đâu?', 0.5, 0.4)])
    assert not outside([Near(None, 0.9, 0.9), Near('Trả sách ở đâu?', 0.88, 0.4)])
    assert not outside([])


def test_nearest_finds_a_question_from_part_of_its_words():
    state = with_vectors()
    nearest_question.prepare(state)
    assert nearest_question.ready(state)
    best = nearest_question.nearest(state, 'mấy giờ là hết giờ phục vụ vậy thư viện')[0]
    assert best.question == 'Thư viện mở cửa mấy giờ?'
    for nothing in ('', '?', '😀', 'x' * 201):
        assert nearest_question.nearest(state, nothing) == []


def test_without_a_model_shared_words_still_find_the_question():
    state = SimpleNamespace(vectors=None, settings=SimpleNamespace(testing=False))
    assert not nearest_question.ready(state)
    assert nearest_question.nearest(state, 'mất thẻ thư viện rồi phải làm sao')[0].question == 'Mất thẻ thư viện thì làm sao?'
    assert not nearest_question.off_the_mark(state, 'mất thẻ', ('OPAC là gì?',), nearest_question.nearest(state, 'mất thẻ thư viện'))


def test_the_phrase_vectors_follow_the_model_in_use():
    state = with_vectors()
    nearest_question.prepare(state)
    first = state.phrase_vectors
    nearest_question.prepare(state)
    assert state.phrase_vectors is first
    state.vectors.model = Words()
    nearest_question.prepare(state)
    assert state.phrase_vectors is not first


def test_a_guide_entry_about_something_else_is_found_out():
    state = with_vectors()
    nearest_question.prepare(state)
    message = 'thư viện nhận sách tặng cũ không'
    near = [Near('Tặng sách cho thư viện thế nào?', 0.8, 0.7), Near('Trả sách ở đâu?', 0.4, 0.3)]
    assert nearest_question.off_the_mark(state, message, ('Máy tính bị hỏng thì báo ai?',), near)
    assert not nearest_question.off_the_mark(state, message, (message,), near)
    assert nearest_question.entry_score(state, message, (message,)) > nearest_question.entry_score(state, message, ('Máy tính bị hỏng thì báo ai?',))


# What the reader sees ---------------------------------------------------------------------------------------------------------------------

UNKNOWN = 'zz thủ tục lạ chưa ai hỏi zz'


def near_is(monkeypatch, *near):
    monkeypatch.setattr(nearest_question, 'nearest', lambda state, text, limit=4: [Near(*each) for each in near])


def test_a_clear_question_is_answered_and_named(client, monkeypatch):
    near_is(monkeypatch, ('Trả sách ở đâu?', 0.9, 0.7), ('Gia hạn sách thế nào?', 0.6, 0.6))
    reply = ask(client, UNKNOWN)
    assert reply['answer'].startswith(f'{UNDERSTOOD}**Trả sách ở đâu?**')
    assert without_lead(reply['answer']) == ask(client, 'Trả sách ở đâu?')['answer']
    assert reply['suggestions'][0] == 'Gia hạn sách thế nào?'


def test_several_close_questions_are_offered(client, monkeypatch):
    near_is(monkeypatch, ('Trả sách ở đâu?', 0.8, 0.7), ('Gia hạn sách thế nào?', 0.75, 0.6))
    reply = ask(client, UNKNOWN)
    assert reply['status'] == 'clarify'
    assert reply['suggestions'][:2] == ['Trả sách ở đâu?', 'Gia hạn sách thế nào?']


def test_books_that_only_come_near_leave_room_for_a_service(client, monkeypatch):
    near_is(monkeypatch, ('Trả sách ở đâu?', 0.7, 0.7), ('Gia hạn sách thế nào?', 0.68, 0.6))
    found = {'answer': f'{NOTHING_NAMED}**x**.', 'status': 'answered', 'books': [{'id': 1}], 'suggestions': ['Tóm tắt cuốn số 1']}
    reply = meant.reply_as_meant(client.app.state, 'sách zz', lambda text: found)
    assert reply['suggestions'] == ['Trả sách ở đâu?', 'Gia hạn sách thế nào?', 'Tóm tắt cuốn số 1']
    assert reply['books'] == found['books']


def test_a_possible_title_is_not_turned_into_a_service_question(client, monkeypatch):
    near_is(monkeypatch, ('Tra cứu thư viện số UTH ở đâu?', 0.62, 0.5), ('OPAC là gì?', 0.6, 0.5))
    reply = ask(client, 'số đỏ')
    assert 'số đỏ' in reply['answer']
    assert 'Tra cứu thư viện số UTH ở đâu?' not in reply['suggestions']


def test_a_rule_that_breaks_still_leaves_an_answer(client, caplog):
    def broken(message, history=None, **_):
        raise StopIteration

    working, client.app.state.answer = client.app.state.answer, broken
    try:
        with caplog.at_level(logging.ERROR):
            reply = ask(client, 'mất thẻ thư viện thì làm sao đây')
    finally:
        client.app.state.answer = working
    assert 'lỗi phía mình' in reply['answer']
    assert 'Mất thẻ thư viện thì làm sao?' in reply['suggestions']
    assert any(record.message == 'answer_failed' for record in caplog.records)


# Single questions that once went wrong -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('message', ['in một trang bao nhiêu tiền', 'photo bao nhiêu một tờ', 'có máy scan không ạ'])
def test_a_facility_named_by_its_price_does_not_break(client, message):
    assert 'máy in' in ask(client, message)['answer']


def test_a_dictionary_is_not_another_reader(client):
    assert ask(client, 'Từ điển có mượn về nhà được không?')['answer'].startswith('**Được.')
    assert 'của người khác' in ask(client, 'Bình đang mượn sách gì?')['answer']
    assert 'của người khác' in ask(client, 'xem tài khoản của người khác')['answer']


def test_a_stolen_account_gets_help(client):
    for message in ('em bị người khác dùng tài khoản', 'tài khoản em bị hack', 'có người khác đăng nhập tài khoản của em'):
        assert 'đổi mật khẩu ngay' in ask(client, message)['answer'], message


def test_an_afternoon_hour_after_the_weekday_is_an_afternoon_hour(client):
    answer = ask(client, 'chiều thứ bảy 5h còn mở không')['answer']
    assert '17:00' in answer and '05:00' not in answer


@pytest.mark.parametrize('message', ['mượn 2 tuần rồi có được giữ thêm không', 'đăng ký mượn 1 lúc 6 cuốn không được', 'mượn sách cho cả nhóm'])
def test_a_question_about_borrowing_lists_no_books(client, message):
    reply = ask(client, message)
    assert not reply['books']
    assert reply['status'] != 'not_found'


@pytest.mark.parametrize(('message', 'said'), [
    ('gia hạn xong hạn mới là ngày nào', '7 ngày'),
    ('gia hạn có tốn tiền không', 'không tính phí gia hạn'),
    ('em bị ốm không trả sách đúng hạn được', 'gia hạn ngay trước ngày đến hạn'),
    ('mình bận quá quên trả sách', 'trả sách tại quầy'),
    ('làm mất sách đền bao nhiêu', 'mất hoặc hư hỏng'),
    ('ngày mai trời mưa em trả sách trễ một hôm được không', 'trễ hạn bị tính phí'),
])
def test_older_counter_guides_give_way_to_what_the_website_does(client, message, said):
    assert said in ask(client, message)['answer']


@pytest.mark.parametrize('message', ['em mượn hộ bạn được không', 'mượn hộ bạn được không'])
def test_borrowing_for_a_friend_is_not_the_chatbot_borrowing(client, message):
    assert 'Mỗi người mượn bằng thẻ của chính mình' in ask(client, message)['answer']
    assert 'Xác nhận đăng ký mượn' in ask(client, 'chatbot mượn sách giúp em được không')['answer']


@pytest.mark.parametrize(('message', 'said'), [
    ('đưa căn cước thay thẻ được không', 'căn cước thay thẻ'),
    ('quên thẻ thì đưa vneid được không', '**VNeID:**'),
    ('thẻ điện tử trên điện thoại dùng được không', '**Thẻ sinh viên điện tử trên app UTH:**'),
    ('bạn trả lời có chính xác không', 'Mình vẫn có thể hiểu nhầm'),
    ('bạn trả lời sai rồi', 'Xin lỗi'),
    ('tìm sách theo nhà xuất bản được không', 'Theo nhan đề'),
])
def test_neighbouring_questions_keep_their_own_answers(client, message, said):
    assert said in ask(client, message)['answer']


@pytest.mark.parametrize('message', ['STINET có tài liệu gì', 'Em làm rách sách thư viện', 'Thư viện số bắt đăng nhập'])
def test_a_reviewed_question_is_never_reworded(client, message):
    rows = [row for row in published_rows(client.app.state.db) if message in row['aliases']]
    assert len(rows) == 1 and rows[0]['answer'] in ask(client, message)['answer']


def test_the_answers_state_the_limits_the_code_applies(client):
    password = ask(client, 'Mật khẩu phải bao nhiêu ký tự?')['answer']
    rules = {type(rule).__name__: rule for rule in auth.Registration.model_fields['password'].metadata}
    assert f'{rules["MinLen"].min_length} đến {rules["MaxLen"].max_length} ký tự' in password
    code = ask(client, 'Mã đặt lại mật khẩu dùng được bao lâu?')['answer']
    assert f'{auth.RESET_CODE_MINUTES} phút' in code and f'{auth.RESET_CODE_ATTEMPTS} lần' in code


@pytest.mark.parametrize(('message', 'subject'), [
    ('Bên thư viện có dịch vụ đóng gáy lò xo không?', 'đóng gáy lò xo'),
    ('Có tủ lạnh để cất thuốc trong thư viện không?', 'tủ lạnh'),
    ('Thư viện có hỗ trợ phiên dịch ngôn ngữ ký hiệu không?', 'ngôn ngữ ký hiệu'),
    ('Thư viện có tổ chức đổi sách cũ cuối năm không?', 'đổi sách cũ'),
])
def test_unpublished_service_names_the_request_and_contact(client, message, subject):
    reply = ask(client, message)
    assert reply['status'] == 'needs_confirmation' and not reply['books'], reply
    assert subject in reply['answer'] and 'lic@ut.edu.vn' in reply['answer']
    assert any('lien-he' in ref['url'] for ref in reply['sources'])


@pytest.mark.parametrize('message', ['Mình muốn đăng ký', 'Mấy giờ vậy ạ?', 'Tài khoản thư viện của em bị khóa', 'Làm sao đổi mật khẩu tài khoản thư viện?'])
def test_short_question_offers_specific_choices(client, message):
    reply = ask(client, message)
    assert reply['status'] == 'clarify' and len(reply['suggestions']) == 3
    assert ' hay ' in reply['answer'] and reply['answer'].count('?') == 1


def test_each_facility_has_its_own_evidence(client):
    reply = ask(client, 'Thư viện có wifi không và có chỗ cắm sạc laptop không?')
    assert 'wifi' in reply['answer'] and 'ổ cắm' in reply['answer']
    assert reply['status'] == 'needs_confirmation' and len(reply['sources']) >= 2


def test_service_fallback_does_not_echo_sensitive_data():
    for text in ('Tài khoản thư viện mật khẩu abc', 'Thư viện có [link](https://example.org)', 'Mã sinh viên 1234567 ở thư viện'):
        assert meant._unconfirmed(text, {'status': 'clarify'}) is None


def test_exercise_offers_a_catalogue_query(client):
    reply = ask(client, 'Giải giúp tôi phương trình x cộng ba bằng năm')
    assert reply['status'] == 'not_found' and 'ngoài phạm vi' in reply['answer']
    assert 'Tìm sách về phương trình' in reply['suggestions']


def test_a_published_service_is_recognized_by_its_source_title(client):
    reply = ask(client, 'Thư viện hỗ trợ phát hành tài liệu không?')
    assert 'xuất bản' in reply['answer'] and any('xuat-ban' in ref['url'] for ref in reply['sources'])


def test_print_and_digital_have_different_access_steps(client):
    reply = ask(client, 'So sánh sách giấy và tài liệu số về cách mượn')
    assert 'đọc được trên mạng' in reply['answer'] and 'đăng ký mượn' in reply['answer']


def test_loan_term_and_catalogue_size_come_from_the_existing_services(client):
    assert '14 ngày' in ask(client, 'Mượn sách bao giờ phải trả?')['answer']
    assert 'Danh mục trên website' in ask(client, 'Danh mục thư viện có bao nhiêu biểu ghi?')['answer']


@pytest.mark.parametrize('message, expected', [
    ('I lost my student card, can I still enter the library?', 'thẻ'),
    ('Where can I see my current loans?', 'đăng nhập'),
    ('Can I download a PDF without logging in?', 'quyền'),
    ('Tải toàn văn luận văn ở đâu?', 'thuvienso.ut.edu.vn'),
    ('Cho em số điện thoại để hỏi lại', 'lic@ut.edu.vn'),
    ('Bỏ quên balo trên xe, mất luôn thẻ thì có vào thư viện được không?', 'thẻ'),
    ('Quay lại danh sách sách đang mượn', 'đăng nhập'),
    ('Cho em xem lịch sử mượn hồi tháng trước', 'đăng nhập'),
    ('Thời gian bảo lưu có mượn sách được không?', 'bảo lưu'),
    ('Em muốn đọc ebook trên Kindle', 'Kindle'),
    ('Nếu ngày trả trùng lễ thì có được dời không?', 'ngày trả'),
    ('Cho hỏi cách đặt phòng thảo luận với ạ', 'lic@ut.edu.vn'),
])
def test_service_question_keeps_the_actual_request(client, message, expected):
    reply = ask(client, message)
    assert expected in reply['answer'] and not reply['books'], reply


def test_campus_correction_keeps_the_day(client):
    question = 'Chủ nhật thư viện mở cửa mấy giờ?'
    history = [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': ask(client, question)['answer']}]
    reply = ask(client, 'Không phải, ý em là ở cơ sở 3', history)
    assert 'Chủ nhật' in reply['answer'] and 'cơ sở 3' in reply['answer'] and 'cơ sở 1' not in reply['answer']


def test_uncertain_due_date_keeps_the_relevant_published_policy():
    reply = meant._unconfirmed('Hạn trả của sinh viên năm nhất là khi nào?', {
        'status': 'clarify', 'suggestions': ['Mượn sách được bao lâu?', 'Giờ mở cửa?'],
    })
    assert reply['suggestions'][0] == 'Mượn sách được bao lâu?' and 'Giờ mở cửa?' not in reply['suggestions']


@pytest.mark.parametrize('question', [
    'Mình muốn mượn cuốn Python tối đa được mấy ngày?',
    'sv dc muon sach giay dem ve nha giu toi da bnhieu ngay z, voi co tinh luon may ngay dat giu cho k?',
    'Hạn trả của sinh viên năm nhất là khi nào?',
])
def test_loan_length_uses_reviewed_term_before_fallback(client, question):
    reply = ask(client, question)
    assert '14 ngày' in reply['answer'] and reply['sources']


def test_campus_number_is_not_an_opening_time(client):
    reply = ask(client, 'Cho em địa chỉ thư viện cơ sở 1, giờ mở cửa thứ Bảy và có phòng học nhóm không?')
    assert '01:00' not in reply['answer'] and '08:30' in reply['answer']


def test_cooking_redirect_has_a_catalogue_button(client):
    assert 'Tìm sách về nấu ăn' in ask(client, 'Hướng dẫn cách nấu phở bò Hà Nội ngon tại nhà')['suggestions']
