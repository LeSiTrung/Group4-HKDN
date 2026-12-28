"""The plain requests of a library day, with whatever words come around them."""
import json
from pathlib import Path

import pytest
from app.main import create_app
from app.services.assistant import answer_question
from app.services.common_questions import common_reply
from app.services.core_requests import core_request
from app.services.everyday import restate, tidy
from app.services.knowledge import KnowledgeInput, insert_knowledge
from app.services.rag_service import normalize
from fastapi.testclient import TestClient

PACKS = sorted((Path(__file__).resolve().parents[1] / 'data' / 'faq').glob('public-library-*.json'))


@pytest.fixture(scope='module')
def state(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv('LLM_PROVIDER', 'none')
    patch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path_factory.mktemp('core-requests'), testing=True)
    with TestClient(app):
        with app.state.db() as db:
            for pack in PACKS:
                for row in json.loads(pack.read_text(encoding='utf-8')):
                    insert_knowledge(db, KnowledgeInput.model_validate(row))
        yield app.state
    patch.undo()


@pytest.mark.parametrize(('question', 'plain'), [
    ('mượn sách về nhà kiểu gì ạ', 'Mượn sách trên website thế nào?'),
    ('cho em hỏi đến lấy sách đã đăng ký thì cần giấy tờ gì', 'Mượn sách cần mang gì?'),
    ('minh moi cuon duoc trong bao lau', 'Mượn sách được bao lâu?'),
    ('mình đang nợ phí thì có bị sao ko', 'Nợ phí thì có được mượn sách không?'),
    ('đặt sách rồi thì giữ được mấy ngày', 'Đăng ký mượn rồi không đến lấy thì sao?'),
    ('dat sach roi thi lay sach o dau vay', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('cuốn đó hết sách thì khi nào có lại thế', 'Khi nào sách có lại?'),
    ('sách hết rồi thì có đặt trước dc ko ạ', 'Đặt trước sách đã hết bản được không?'),
    ('huỷ giùm em phiếu hồi nãy', 'Hủy đăng ký mượn thế nào?'),
    ('đăng ký xong mấy giờ thì lấy được sách', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('mai em lên lấy sách được chưa', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('đề xuất mua sách AI được không', 'Đề nghị thư viện mua sách thế nào?'),
    ('mình cần sách trong hôm nay thì sao', 'Mượn sách trên website thế nào?'),
    ('tài khoản thư viện số lấy ở đâu', 'Đăng ký tài khoản thư viện số UTH thế nào?'),
    ('trạng thái đã đăng ký nghĩa là gì', 'Phiếu mượn có những trạng thái nào?'),
    ('hướng dẫn em viết tài liệu tham khảo kiểu apa', 'Trích dẫn tài liệu thế nào?'),
    ('thứ 7 em lên cơ sở 3 được không', 'Thư viện cơ sở 3 thứ 7 có mở cửa không?'),
    ('giờ này có ai ở quầy không', 'Thư viện giờ này có mở cửa không?'),
    ('đề xuất thư viện mua sách ở đâu', 'Đề nghị thư viện mua sách thế nào?'),
    ('giảng viên có được mượn sách không ad', 'Sinh viên có được mượn sách không?'),
    ('quen mang the thi lam sao nhi', 'Quên mang thẻ thì có mượn sách được không?'),
    ('nhờ bạn trả sách thì sao ạ', 'Nhờ bạn trả sách hộ được không?'),
    ('bạn ơi trích dẫn tài liệu làm sao', 'Trích dẫn tài liệu thế nào?'),
    ('em góp ý ở đâu ạ', 'Góp ý cho thư viện ở đâu?'),
    ('kiểm tra sách còn bản làm sao thế', 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'),
    ('mã xếp giá thế nào nhỉ', 'Ký hiệu xếp giá là gì?'),
    ('mình làm rách sách thì bị phạt thế nào', 'Làm hỏng sách thì đền thế nào?'),
    ('tra muon phat bao nhieu tien', 'Phí trễ hạn là bao nhiêu?'),
    ('tra muon 3 ngay phat bao nhieu', 'Trả sách trễ 3 ngày phạt bao nhiêu?'),
    ('trả trễ 1 ngày bị gì', 'Trả sách trễ thì sao?'),
    ('trễ 2 cuốn 4 ngày hết nhiêu', 'Trả sách trễ 2 cuốn 4 ngày phạt bao nhiêu?'),
    ('12 ngày trễ là bao nhiêu tiền', 'Trả sách trễ 12 ngày phạt bao nhiêu?'),
    ('mượn sách có cần đăng nhập không', 'Mượn sách có cần tài khoản không?'),
    ('em chưa có tài khoản thì hỏi được không', 'Mượn sách có cần tài khoản không?'),
    ('giáo viên có được mượn lâu hơn không', 'Mượn sách được bao lâu?'),
    ('một người giữ được bao nhiêu sách', 'Mượn tối đa mấy cuốn?'),
    ('sinh viên năm cuối còn mượn sách được không', 'Sinh viên có được mượn sách không?'),
    ('thầy cô có được mượn nhiều sách hơn sinh viên không', 'Mượn tối đa mấy cuốn?'),
    ('cách trích dẫn tài liệu tham khảo theo chuẩn APA', 'Trích dẫn tài liệu thế nào?'),
    ('in 20 trang ở thư viện hết nhiêu tiền', 'Thư viện có máy in, photocopy không?'),
    ('em quên mk tài khoản thư viện', 'Quên mật khẩu thì làm sao?'),
    ('giữa trưa tới đọc sách được không', 'Thư viện có nghỉ trưa không?'),
    ('làm sao biết sách mình đặt đã sẵn sàng', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('bao giờ thì đến lấy sách được sau khi đăng ký', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('em đăng ký mượn mà chưa thấy duyệt', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ('mượn cho lớp được không', 'Mượn sách cho cả nhóm được không?'),
    ('sách giáo trình có bán không', 'Mua giáo trình của trường ở đâu?'),
    ('thư viện có bán sách của nxb giao thông vận tải không', 'Mua giáo trình của trường ở đâu?'),
    ('em làm mất 1 trang sách', 'Làm hỏng sách thì đền thế nào?'),
    ('phạt 1 ngày bao nhiêu', 'Phí trễ hạn là bao nhiêu?'),
    ('cơ sở 1 với cơ sở 3 khác giờ không', 'Thư viện mở cửa mấy giờ?'),
    ('cuốn sách màu xanh em mượn lần trước tên gì', 'Xem lịch sử mượn sách ở đâu?'),
    ('mượn sách cho giảng viên thỉnh giảng', 'Sinh viên có được mượn sách không?'),
    ('thư viện Tô Ký mấy giờ đóng', 'thư viện Tô Ký mấy giờ đóng cửa?'),
])
def test_a_request_keeps_its_answer_however_it_ends(question, plain):
    assert restate(question) == plain
    # The sorting of book requests leaves it alone.
    assert not normalize(tidy(question)).startswith('tim sach')


@pytest.mark.parametrize('question', [
    'nhờ bạn tra sách lập trình python giúp mình được không', 'sách mạng máy tính còn không', 'tìm sách trích dẫn hay',
    'giáo trình hỏng hóc ô tô', 'quy định pháp luật về đường bộ', 'muốn mượn 3 cuốn về lập trình', 'trả lời giúp em câu này', 'nhờ bạn tra 1 cuốn được không', 'tìm sách về đăng nhập một lần',
])
def test_other_messages_are_left_to_the_rest_of_the_assistant(question):
    assert core_request(normalize(question), question) is None


def test_unaccented_muon_is_late_only_beside_a_fine():
    assert core_request('tra muon phat bao nhieu', 'tra muon phat bao nhieu') == 'Phí trễ hạn là bao nhiêu?'
    assert core_request('tra muon the nao', 'trả mượn thế nào') != 'Trả sách trễ thì sao?'


@pytest.mark.parametrize(('question', 'expected'), [
    ('mình trễ hai cuốn 5 ngày phạt nhiêu á', '10.000đ'),
    ('trễ ba quyển 2 hôm phạt bao nhiêu', '6.000đ'),
    ('mượn hộ bạn cùng lớp có ok ko ạ', 'Mỗi người mượn bằng thẻ của chính mình'),
    ('chưa có thẻ cứng thì mượn sách kiểu j', 'xuất trình thẻ'),
    ('sách mượn cs3 mang qua cs1 trả được hong', 'trả ở cơ sở khác'),
    ('đăng kí mượn sách online rồi lấy ở đâu', 'đến quầy thư viện để nhận sách'),
    ('giữ sách giùm em được mấy hôm', '3 ngày'),
    ('lỡ mất cuốn đang mượn thì đền thế nào ạ', 'bồi thường'),
    ('muốn huỷ yêu cầu đặt sách trên web thì sao', 'Hủy đăng ký'),
    ('renew sách trên web ở mục nào ạ', 'Gia hạn'),
    ('sách sắp tới hạn mà e chưa đọc xong thì sao', 'Gia hạn'),
    ('có cách nào reserve book trước ko', 'Đăng ký mượn'),
    ('có xem được thứ tự hàng chờ mượn ko', 'chưa có danh sách'),
    ('xem borrowing history sao á', 'Lịch sử mượn trả'),
    ('hạn trả mấy quyển của em xem ở đâu v', 'đăng nhập'),
    ('kiểm tra giùm em còn nợ quyển nào k', 'đăng nhập'),
    ('em muốn check danh sách sách đã đặt', 'đăng nhập'),
    ('nộp bản mềm khóa luận tốt nghiệp ở đâu v', 'nộp lưu chiểu'),
    ('file luận văn phải là pdf hay word ạ', 'nộp lưu chiểu'),
    ('luận văn có mượn đem về ký túc xá dc ko', 'Không mượn về nhà được'),
    ('tra cuu luan an tien si tren web nao', 'thuvienso.ut.edu.vn'),
    ('ko download dc file pdf tren dspace', 'quyền đọc'),
    ('muốn đọc full text luận văn thì xin quyền ai', 'quyền đọc'),
    ('cho xin link thư viện số với cách login luôn', 'thuvienso.ut.edu.vn'),
    ('đổi mật khẩu bạn đọc ở mục nào z', 'Đổi mật khẩu'),
    ('tk thư viện bị lock rồi phải làm s', 'Tài khoản báo đã khóa'),
    ('mssv đăng nhập thư viện không được ad ơi', 'OPAC'),
    ('e là tân sv đăng kí tài khoản thư viện kiểu j', 'tạo tài khoản'),
    ('may tinh phong doc dung duoc ko a', 'chọn máy'),
    ('cho mình hỏi pass wifi phòng đọc cs 2', 'wifi'),
    ('đặt sách rồi thì giữ được mấy ngày', '3 ngày'),
    ('mình luận văn về nhà được không nhỉ', 'Không mượn về nhà được'),
    ('giang vien co duoc muon sach khong ad', 'Mọi tài khoản bạn đọc đều đăng ký mượn được'),
    ('tra muon 3 ngay phat bao nhieu', '3.000đ'),
    ('muợn sách thì mang j', 'Mang thẻ bạn đọc'),
    ('mình được mượn tối đa mấy cuốn', '5 cuốn'),
    ('trang web bị lỗi thì báo ai', 'kèm tên trang đang mở'),
    ('cho mình hỏi đọc báo ở đâu nhỉ', 'Tạp chí giấy đọc tại thư viện'),
    ('dang ky muon roi ma chua thay sach', 'đến quầy thư viện để nhận sách'),
    ('trễ 2 cuốn 4 ngày hết nhiêu', '8.000đ'),
    ('trả 1 cuốn trước rồi mấy cuốn kia trả sau được không', 'Mỗi cuốn là một phiếu riêng'),
    ('quên trả sách có bị cấm thi không', 'chưa có thông tin đã xác nhận về việc nợ sách ảnh hưởng đến thi'),
    ('ra trường còn thiếu sách thì sao', 'xét tốt nghiệp'),
    ('em muốn phàn nàn nhân viên', 'gửi góp ý cho thư viện'),
    ('phiếu của em sao mất tiêu', 'Lịch sử mượn trả'),
    ('chủ nhật em lên cơ sở 2 được ko', 'nghỉ phục vụ'),
    ('em đăng ký nhầm 2 cuốn giống nhau', 'Hủy đăng ký'),
    ('thư viện quận 12 mấy giờ đóng', 'Thứ Bảy 08:30–16:30'),
    ('sách mã 005.133 là gì', 'nhóm lập trình và phần mềm'),
    ('kệ 658 ở đâu', 'nhóm quản trị'),
    ('sách này còn mấy bản', 'cuốn nào'),
    ('thư viện mình có những dịch vụ gì', 'Mượn liên thư viện'),
    ('muốn đăng ký tài khoản mà không nhận được mail', 'không gửi thư xác nhận khi đăng ký'),
    ('em sắp ra trường cần làm gì với thư viện', 'trả hết sách và đóng phí còn nợ'),
])
def test_requests_are_answered_at_once(state, question, expected):
    answer = answer_question(state, question, [])
    assert expected in answer['answer'], answer['answer'][:300]
    assert not answer.get('unsure') and not answer.get('books')


@pytest.mark.parametrize(('question', 'start'), [
    ('em vừa nhặt được cái thẻ sinh viên', '**Bạn giao món đồ'),
    ('mùa thi thư viện mở mấy giờ', 'Mình chưa có lịch riêng'),
    ('slide của thầy cô có trong thư viện không', '**Thư viện có bài giảng'),
    ('trả sách hôm chủ nhật được không', None),  # "nhật được" is not "nhặt được"
    ('tài liệu ôn thi môn kinh tế vi mô', None),  # "vi mô" is not "mở"
    ('powerpoint', None),
])
def test_words_that_only_look_alike_do_not_bring_the_wrong_guide(question, start):
    reply = common_reply(normalize(question))
    assert reply.answer.startswith(start) if start else not reply or not reply.answer.startswith(('**Bạn giao', 'Mình chưa có lịch', '**Thư viện có bài giảng'))


@pytest.mark.parametrize(('question', 'expected'), [
    # First asked in tests/evaluation/answer-styles-2026-12-27.json, each with another wording.
    ('Em đọc tại chỗ thì mỗi lần được cầm tối đa bao nhiêu cuốn tiếng Việt với ngoại văn?', '2 cuốn tiếng Việt và 1 cuốn ngoại văn'),
    ('đọc tại chỗ lấy được mấy cuốn', '2 cuốn tiếng Việt và 1 cuốn ngoại văn'),
    ('Thư viện trường mình ra đời từ năm nào vậy?', '1991'),
    ('thu vien uth thanh lap khi nao', '1991'),
    ('Cơ sở 3 có bao nhiêu chỗ ngồi và mấy máy tính?', '322 chỗ ngồi và 27 máy tính'),
    ('cs1 có mấy máy tính', '40 máy tính'),
    ('Lỡ tay tô màu lên trang sách thì nội quy phạt bao nhiêu một trang?', '10.000đ mỗi trang'),
    ('viết vào sách thì bị phạt sao', '10.000đ mỗi trang'),
    ('Trả sách rồi, bao lâu sau mới được mượn lại đúng cuốn đó?', '7–10 ngày'),
    ('vừa trả xong muốn mượn lại cuốn đó được không', '7–10 ngày'),
    ('STINET liên kết bao nhiêu đơn vị và có thu phí không?', '44 đơn vị'),
    ('Mật khẩu wifi ở phòng đọc cơ sở 1 là gì?', 'chưa có thông tin đã xác nhận về tên mạng và mật khẩu'),
    ('Tìm bài báo khoa học tiếng Việt thì thư viện giới thiệu nguồn nào?', 'VJOL'),
])
def test_facts_the_library_publishes_are_found_in_other_words(state, question, expected):
    assert expected in answer_question(state, question, [])['answer']


@pytest.mark.parametrize('question', ['sách viết về luật phạt vi phạm giao thông', 'cơ sở 3 còn chỗ ngồi không', 'sách lịch sử thành lập trường'])
def test_similar_words_keep_their_own_reply(state, question):
    answer = answer_question(state, question, [])['answer']
    assert not any(fact in answer for fact in ('10.000đ mỗi trang', '322 chỗ', '1991'))


@pytest.mark.parametrize(('question', 'meant'), [
    ('em mượn 2 cuốn sách in bị trễ 3 ngày', 'Trả sách trễ 2 cuốn 3 ngày phạt bao nhiêu?'),
    ('em trả trễ 2 cuốn 3 ngày', 'Trả sách trễ 2 cuốn 3 ngày phạt bao nhiêu?'),
    ('mượn sách bị trễ 3 ngày', 'Trả sách trễ 3 ngày phạt bao nhiêu?'),
    ('sách điện tử công suất', 'Tìm sách về điện tử công suất'),
])
def test_late_copies_and_power_electronics(question, meant):
    assert core_request(normalize(question), question) == meant
