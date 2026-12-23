"""A message that only names a service is answered with the questions to choose from."""
import pytest
from app.services.everyday import tidy
from app.services.rag_service import normalize
from app.services.service_questions import phrases
from app.services.topic_menu import _NAMED, topic_menu


@pytest.mark.parametrize(('message', 'offered'), [
    ('em muốn hỏi về thẻ', 'Mất thẻ thư viện thì làm sao?'),
    ('cho em hỏi về thẻ thư viện', 'Làm thẻ thư viện thế nào?'),
    ('hỏi về phí', 'Tôi đang nợ bao nhiêu phí?'),
    ('cho hỏi vụ phí với ạ', 'Phí trễ hạn là bao nhiêu?'),
    ('em có thắc mắc về phí phạt', 'Đóng phí trễ hạn ở đâu?'),
    ('em muốn hỏi về mượn sách', 'Mượn tối đa mấy cuốn?'),
    ('em hỏi chuyện mượn trả', 'Trả sách ở đâu?'),
    ('cần hỗ trợ về tài khoản', 'Quên mật khẩu tài khoản web thì làm sao?'),
    ('em hỏi về luận văn', 'Luận văn có mượn về nhà được không?'),
    ('em muốn hỏi về dịch vụ', 'Thư viện mở cửa mấy giờ?'),
])
def test_a_topic_alone_brings_its_questions(message, offered):
    menu = topic_menu(normalize(tidy(message)))
    assert menu.status == 'clarify' and offered in menu.suggestions and 'Bạn cần biết gì về' in menu.answer


@pytest.mark.parametrize('message', ['em muốn hỏi về thẻ với phí', 'thẻ với phí', 'hỏi về thẻ và phí phạt'])
def test_two_topics_bring_questions_about_both(message):
    menu = topic_menu(normalize(message))
    assert menu.suggestions == ['Làm thẻ thư viện thế nào?', 'Mất thẻ thư viện thì làm sao?', 'Phí trễ hạn là bao nhiêu?', 'Tôi đang nợ bao nhiêu phí?']


@pytest.mark.parametrize('message', [
    'hỏi về gia hạn', 'phí', 'mượn sách', 'trả sách trễ phạt bao nhiêu', 'luận văn về phí bảo trì đường bộ', 'sách về thẻ điểm cân bằng',
    'tìm sách với giáo trình kế toán', 'em muốn hỏi về thẻ bị mất', 'em muốn hỏi về logistics', 'mượn sách và trả sách trễ thì sao', 'về nhà'])
def test_a_message_that_asks_more_is_left_to_the_other_rules(message):
    assert topic_menu(normalize(message)) is None


def test_every_question_offered_is_one_the_assistant_knows():
    known = {question for _, question in phrases()} | {'Quy định mượn trả thế nào?', 'Tìm luận văn về logistics'}
    assert not {question for _, (_, questions) in _NAMED for question in questions} - known


@pytest.mark.parametrize(('message', 'searched'), [
    ('em muốn hỏi về logistics', 'Tìm sách về logistics'),
    ('em cần thông tin về bê tông cốt thép', 'Tìm sách về bê tông cốt thép'),
    ('cho em hỏi về kinh tế lượng', 'Tìm sách về kinh tế lượng'),
])
def test_asking_about_a_subject_looks_for_its_books(message, searched):
    assert tidy(message) == searched


@pytest.mark.parametrize('message', ['cho em hỏi về học bổng', 'em muốn hỏi về lịch thi', 'em muốn về nhà'])
def test_another_office_is_no_subject(message):
    assert not tidy(message).startswith('Tìm sách')
