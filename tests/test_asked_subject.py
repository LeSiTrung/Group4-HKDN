"""Reading the subject and the years out of a request, whatever its wording."""

from datetime import date
from time import perf_counter

import pytest
from app.services import publication_year
from app.services.asked_subject import is_no_subject, plain_request, wanted_file
from app.services.everyday import restate, tidy
from app.services.followup import read_refinement, sets_level
from app.services.publication_year import period_label, read_period
from app.services.topic_request import typed_query


@pytest.mark.parametrize('wording', [
    'cho em xin sách về {}', 'thầy yêu cầu em tìm tài liệu về {}', 'có cuốn nào nói về {} không ạ', 'mai em thi {}, có sách nào không',
    'em đang làm đồ án về {}', 'do you have any books about {}', 'mình học môn {} thì đọc sách gì', 'muốn học {} thì nên bắt đầu từ đâu',
    'em muốn tìm hiểu thêm về {}', 'chủ đề {}', 'gợi ý cho em vài cuốn sách về {} với',
])
@pytest.mark.parametrize('topic', ['mạng máy tính', 'vận tải hàng không', 'kế toán chi phí', 'an toàn hàng hải', 'kết cấu thép'])
def test_the_subject_is_read_from_any_wording(wording, topic):
    assert plain_request(wording.format(topic)).endswith(f'về {topic}')


@pytest.mark.parametrize('text', [
    'sách này của ai', 'sách nào mình đã trả', 'sách logistics còn không', 'em muốn trả sách', 'tài liệu gì hay', 'sách mượn được mấy ngày',
    'thư viện có cho mượn sách không', 'học ở thư viện được không', 'sách "Mạng máy tính" của ai', 'giờ mở cửa', 'phí trễ hạn là bao nhiêu',
    'sách ở cơ sở 2', 'tài khoản của em bị khóa', 'https://lic.ut.edu.vn/sach',
])
def test_other_questions_are_left_alone(text):
    assert plain_request(text) is None


def test_languages_are_studied_not_filtered():
    assert plain_request('em muốn học tiếng nhật n4') == 'Sách học tiếng nhật n4'
    assert plain_request('tìm sách về tiếng Anh') == 'Sách học tiếng Anh'


def test_the_writer_may_come_first():
    assert plain_request('có sách của Philip Kotler về marketing không') == 'Tìm sách marketing của tác giả Philip Kotler'


@pytest.mark.parametrize(('text', 'topic'), [
    ('pdf sách python', 'python'), ('ebook kinh tế vi mô', 'kinh tế vi mô'), ('em cần file pdf giáo trình cơ học đất', 'cơ học đất'),
    ('bản mềm giáo trình logistics', 'logistics'), ('ebook tải ở đâu', ''), ('ebook có tải về được không', ''), ('tài liệu số', ''),
    ('ebook tiếng Anh', ''), ('ebook của thư viện', ''),
])
def test_a_request_for_the_file_names_its_subject(text, topic):
    assert wanted_file(text) == topic


def test_words_are_compared_with_their_accents():
    # "Máy" is a machine and "mấy" asks how many; "hàng không" does not end in a question word.
    assert not is_no_subject('nguyên lý máy') and is_no_subject('mấy cuốn')
    assert plain_request('tìm sách về vận tải hàng không').endswith('hàng không')
    assert typed_query('Tài liệu về tài chính', 'tai chinh') == 'tài chính'


@pytest.mark.parametrize(('text', 'meaning'), [
    ('Tìm sách kinh tế vi mô của Mankiw', 'Tìm sách kinh tế vi mô tác giả Mankiw'),
    ('sách nói về quy mô của doanh nghiệp', 'Tìm sách về quy mô doanh nghiệp'),
])
def test_scale_of_something_is_not_an_opening_hour(text, meaning):
    assert tidy(text) == meaning


@pytest.mark.parametrize(('text', 'plain'), [
    ('cho em mượn sách', 'Mượn sách trên website thế nào?'),
    ('em tìm sách mà không thấy', 'Không tìm thấy sách cần thì làm sao?'),
    ('thư viện có bán sách không', 'Mua giáo trình ở đâu?'),
    ('trường có sách bán không', 'Mua giáo trình ở đâu?'),
    ('em muốn đặt trước sách', 'Mượn sách trên website thế nào?'),
    ('tra cứu bằng mã xếp giá', 'Hướng dẫn tra cứu OPAC'),
])
def test_whole_sentences_that_mean_a_known_question(text, plain):
    assert restate(tidy(text)) == plain


@pytest.fixture
def in_2026(monkeypatch):
    monkeypatch.setattr(publication_year, 'today', lambda: date(2026, 12, 23))


@pytest.mark.usefixtures('in_2026')
@pytest.mark.parametrize(('text', 'since', 'until'), [
    ('sách python từ năm 2020', 2020, 0), ('sách python sau 2015', 2016, 0), ('sách logistics trước năm 2010', 0, 2009),
    ('sách logistics từ 2018 đến 2022', 2018, 2022), ('sách logistics xuất bản năm 2021', 2021, 2021), ('sách kế toán năm nay', 2026, 2026),
    ('sách kế toán 5 năm gần đây', 2021, 0), ('books on python after 2019', 2020, 0), ('books on python before 2010', 0, 2009),
])
def test_publication_years_are_read(text, since, until):
    period = read_period(text)
    assert (period.since, period.until) == (since, until)


@pytest.mark.usefixtures('in_2026')
@pytest.mark.parametrize('text', ['sách python', 'mượn sách mấy ngày', 'thư viện có 2000 cuốn không', 'tiêu chuẩn TCVN 2737', 'ngày 25/12/2026 thư viện có mở cửa không'])
def test_other_numbers_are_not_years(text):
    period = read_period(text)
    assert period is None or period.bare


def test_a_period_reads_as_it_was_asked():
    assert period_label(2018, 2022) == 'từ năm 2018 đến năm 2022'
    assert (period_label(2020, 0), period_label(0, 2009), period_label(2021, 2021)) == ('từ năm 2020', 'đến năm 2009', 'năm 2021')


@pytest.mark.parametrize('text', [
    'sách ' * 40, 'em mình tôi ' * 25 + 'học', 'có cho xin tìm giúp ' * 12 + 'sách', 'về ' * 60, 'pdf của ' * 25, 'Sách của A B C D E F G H I K L M ' * 5,
    'từ năm 2020 đến ' * 15, 'cuốn quyển ' * 20 + 'về', 'thi ôn thi ' * 20,
])
def test_long_and_repetitive_messages_stay_fast(text):
    started = perf_counter()
    plain_request(text[:200])
    wanted_file(text[:160])
    read_period(text[:200])
    tidy(text[:300])
    restate(text[:160])
    assert perf_counter() - started < 1


def test_a_filter_after_a_language_request_keeps_the_language():
    history = [{'role': 'user', 'content': 'sách học tiếng anh'}, {'role': 'assistant', 'content': 'Đây là 2 cuốn', 'list_book_ids': [1, 2], 'book_ids': [1, 2]}]
    wanted = read_refinement('ebook thôi', history)
    assert (wanted.topic, wanted.kind) == ('tiếng Anh', 'digital')
    assert sets_level('cho người mới bắt đầu') and not sets_level('ebook thôi')


@pytest.mark.parametrize('text', ['em muốn học nâng cao', 'Toi co the muon sach qua chatbot khong?', 'nhờ bạn lấy sách giùm được không', 'còn sách kinh tế vi mô không', 'tải sách về máy được không', 'giáo trình python do ai viết'])
def test_levels_services_and_copies_are_not_subjects(text):
    assert plain_request(text) is None


@pytest.mark.parametrize('text', ['những sách để học IT tốt hơn', 'có sách nào giúp mình hiểu IT hơn không', 'sách nào học IT cho dễ hiểu'])
def test_learning_goals_ask_for_advice(text):
    assert plain_request(text) == 'Gợi ý sách về IT'


def test_programming_languages_keep_their_signs():
    assert typed_query('Tìm sách điện tử về lập trình C++', 'lap trinh c++') == 'lập trình C++'
    assert typed_query('giáo trình C# cơ bản', 'c# co ban') == 'C# cơ bản'
