"""Chat API regression cases for Vietnamese questions requiring independent sources."""
import json
from pathlib import Path

import pytest
from app.main import create_app
from app.services.assistant import FAQ_OPENINGS, _combined_faq
from app.services.knowledge import KnowledgeInput, insert_knowledge, published_rows
from app.services.rag_service import keyword_search
from fastapi.testclient import TestClient


def test_metadata_cache_observes_edits_and_phrase_boundaries():
    row = {'id': 1, 'question': 'Nội dung mẫu', 'aliases': ['Tài liệu công khai'], 'keywords': ['opac'], 'answer': 'A'}
    assert keyword_search('OPAC', [row])[0][0]['answer'] == 'A'
    row['answer'] = 'B'
    assert keyword_search('OPAC', [row])[0][0]['answer'] == 'B'
    assert not keyword_search('XOPACX', [row])
    row['keywords'][0] = 'proquest'
    assert not keyword_search('OPAC', [row])
    assert keyword_search('ProQuest', [row])
    assert not keyword_search('ProQuest', [])


@pytest.fixture(scope='module')
def library(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp('multi-faq'), testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with app.state.db() as db:
            for path in sorted((Path(__file__).resolve().parents[1] / 'data/faq').glob('public-library-*.json')):
                for row in json.loads(path.read_text(encoding='utf8')):
                    insert_knowledge(db, KnowledgeInput.model_validate(row))
        yield client, published_rows(app.state.db)


@pytest.mark.parametrize(('question', 'expected'), [
    ('Vào phòng đọc cần mang gì? Liên hệ thư viện ở đâu?',
     ('Cần làm gì khi', 'Liên hệ thư viện để')),
    ('Cho em hỏi cách tìm theo tác giả? Làm sao tải ebook?',
     ('Tìm theo tác giả', 'Tìm tài liệu số')),
    ('Thư viện số truy cập ở đâu? OPAC không có kết quả thì làm sao?',
     ('Tra cứu thư viện số', 'OPAC không có kết quả')),
    ('Quên mật khẩu OPAC, với lại tìm theo tên tác giả kiểu gì?',
     ('Quên mật khẩu', 'Tìm theo tác giả')),
    ('Muốn tìm tài liệu số thì vào đâu? Còn thủ tục mượn tại quầy thì sao?',
     ('Tìm tài liệu số', 'Làm thủ tục mượn')),
    ('Quên mật khẩu OPAC thì làm sao? Tìm tài liệu số và tải ebook thế nào?',
     ('Quên mật khẩu', 'Tìm tài liệu số')),
    ('Tra cứu thư viện số UTH ở đâu? Thư viện có những cơ sở dữ liệu điện tử nào?',
     ('Tra cứu thư viện số', 'Thư viện có những cơ sở')),
    ('Cần làm gì khi sử dụng phòng đọc? Có được dùng máy tính và Internet tại thư viện không?',
     ('Cần làm gì khi', 'Tôi có thể sử dụng máy')),
    ('Tìm theo tác giả hoặc nhan đề như thế nào? Xem sách còn bản rỗi ở đâu?',
     ('Tìm theo tác giả', 'Xem sách còn')),
    ('Em quên mk OPAC, đồng thời em muốn biết cách tìm kiếm nâng cao AND OR NOT',
     ('Quên mật khẩu', 'Dùng tìm kiếm nâng')),
    ('Thư viện có lớp hướng dẫn khai thác CSDL cho sinh viên mới không? Làm thủ tục mượn tài liệu tại quầy như thế nào?',
     ('Thư viện có lớp', 'Làm thủ tục mượn')),
    ('Em muốn biết quy định phòng đọc và cách tải ebook',
     ('Cần làm gì khi', 'Tìm tài liệu số')),
    ('Thu vien co nhung csdl nao va quen mk OPAC thi lam sao',
     ('Thư viện có những cơ sở', 'Quên mật khẩu')),
    ('Hướng dẫn tra cứu OPAC? Quên mật khẩu OPAC thì làm sao? Tra cứu thư viện số UTH ở đâu?',
     ('Hướng dẫn tra cứu OPAC', 'Quên mật khẩu', 'Tra cứu thư viện số')),
])
def test_each_section_has_its_own_evidence(library, question, expected):
    client, rows = library
    response = client.post('/api/chat', json={'message': question})
    assert response.status_code == 200
    reply = response.json()
    assert reply['status'] == 'answered' and not reply.get('books'), reply
    assert len(reply['sources']) == len(expected)
    for number, prefix in enumerate(expected, 1):
        row, = [item for item in rows if item['question'].startswith(prefix)]
        assert reply['sources'][number - 1]['url'] == row['source_url']
        body = row['answer'].strip()
        if row['category'] == 'orientation':
            body = body.partition('Dù URL chứa chữ photo-scan')[0].strip()
            assert 'Dù URL' not in reply['answer']
        for opening, replacement in FAQ_OPENINGS:
            if body.startswith(opening):
                body = replacement + body[len(opening):]
                break
        assert f"**{row['question']}**\n\n{body}\n\n[Xem nguồn {number}]({row['source_url']})" in reply['answer']


@pytest.mark.parametrize(('question', 'status', 'fact', 'excluded'), [
    ('Em chưa biết tra cứu, có lớp tập huấn nào cho tân sinh viên không?', 'answered', 'sinh viên đầu khóa', 'Dù URL'),
    ('Em học năm nhất, muốn được hướng dẫn cách sử dụng CSDL thì đăng ký ở đâu?',
     'needs_confirmation', 'lic@ut.edu.vn', 'STINET'),
    ('Có phải đặt chỗ trước khi đến phòng đọc không?', 'needs_confirmation', 'chưa nêu', 'đã đặt'),
    ('Có được dùng laptop trong phòng đọc không?', 'answered', 'máy tính cá nhân', 'tắt máy'),
])
def test_focused_service_answers(library, question, status, fact, excluded):
    client, _ = library
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == status and reply['sources'], reply
    assert fact in reply['answer'] and excluded not in reply['answer']


def test_unknown_service_is_not_silently_skipped(library):
    client, _ = library
    reply = client.post('/api/chat', json={'message': 'Thư viện có nhận in ảnh không? Quên mật khẩu OPAC thì làm sao?'}).json()
    assert reply['status'] == 'needs_confirmation'
    assert reply['answer'].startswith('**Ý 1**') and 'Dùng thông tin tài khoản' in reply['answer']
    assert len(reply['sources']) == 1


def test_mixed_unverified_fee_never_quotes_a_number(library):
    client, rows = library
    query = 'Quên mật khẩu OPAC thì làm sao? Phí quá hạn là bao nhiêu?'
    reply = client.post('/api/chat', json={'message': query}).json()
    assert reply['status'] == 'needs_confirmation'
    assert 'Dùng thông tin tài khoản' in reply['answer'] and 'chưa xác nhận' in reply['answer']
    assert len(reply['sources']) == 2
    changed = [{**r, 'answer': '50000 đồng'} if r['category'] == 'fees' else r for r in rows]
    assert '50000' not in _combined_faq(query, lambda: changed)['answer']


@pytest.mark.parametrize('question', [
    'Tra cứu thư viện số UTH ở đâu? Thời tiết hôm nay thế nào?',
    'Hướng dẫn tra cứu OPAC? Hướng dẫn tra cứu OPAC?',
    'Quên mật khẩu OPAC? Thư viện mở cửa lúc mấy giờ hôm nay?',
    'Tìm tài liệu số và tải ebook thế nào?',
    'Hướng dẫn tra cứu OPAC? Xin gia hạn sách giúp tôi',
    'Tìm sách về quản trị mạng và cách tải ebook',
])
def test_no_unrelated_or_repeated_sections(library, question):
    _, rows = library
    assert _combined_faq(question, lambda: rows) is None


def test_no_combination_for_conflicting_faq(library):
    _, rows = library
    other = next(row for row in rows if row['question'].startswith('Quên mật khẩu'))
    conflict = {**other, 'id': 10000, 'answer': 'Hướng dẫn khác'}
    assert _combined_faq('Hướng dẫn tra cứu OPAC? Quên mật khẩu OPAC thì làm sao?', lambda: [*rows, conflict]) is None


@pytest.mark.parametrize(('question', 'status', 'evidence'), [
    ('OPAC không tìm thấy tài liệu, cần đổi cách tìm thế nào?', 'answered', ['từ khóa ngắn', 'Nhan đề']),
    ('Em quên mật khẩu OPAC, có thể liên hệ ai để hỗ trợ?', 'answered', ['mật khẩu', 'lic@ut.edu.vn']),
    ('Vì sao không truy cập được ProQuest ngoài trường, em muốn xem hướng dẫn sử dụng?',
     'needs_confirmation', ['mạng nội bộ', 'Giant']),
])
def test_related_guides_in_chat_api(library, question, status, evidence):
    client, _ = library
    response = client.post('/api/chat', json={'message': question})
    reply = response.json()
    assert reply['status'] == status, reply
    assert all(part in reply['answer'] for part in evidence), reply
    assert reply['sources']
