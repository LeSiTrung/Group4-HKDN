"""A clear service question names one guide; a book, a subject or a second question does not."""
import json
from pathlib import Path

import pytest
from app.services import retrieval
from app.services.asked_service import _SERVICES, asked_service

FAQ = Path(__file__).parents[1] / 'data' / 'faq'
ROWS = [row for path in (FAQ / 'library.json', *sorted(FAQ.glob('public-library-*.json')))
        for row in json.loads(path.read_text(encoding='utf-8-sig'))]


def test_every_rule_names_a_published_question():
    assert {title for title, *_ in _SERVICES} <= {row['question'] for row in ROWS}


@pytest.mark.parametrize(('question', 'prefix'), [
    ('Cách tìm sách trên OPAC gồm những bước nào?', 'Hướng dẫn tra cứu OPAC'),
    ('Tìm sách giấy trên OPAC thì chọn mục nào?', 'Tìm sách truyền thống'),
    ('Muốn tìm ebook trên OPAC thì làm thế nào?', 'Tìm tài liệu số'),
    ('Làm sao biết sách còn bản để mượn?', 'Xem sách còn bản rỗi'),
    ('Website thư viện số của trường là gì?', 'Tra cứu thư viện số'),
    ('Số điện thoại thư viện cơ sở 3 là gì?', 'Số điện thoại thư viện từng cơ sở'),
    ('Mượn liên thư viện trả trễ bị phạt bao nhiêu?', 'Phí phạt của dịch vụ mượn liên thư viện'),
    ('Thư viện có máy lạnh và ổ cắm không?', 'Thư viện có máy lạnh'),
    ('Mua giáo trình của trường thì đến đâu?', 'Mua giáo trình'),
    ('Muốn đặt mượn trước trên OPAC thì thao tác thế nào?', 'Đặt chỗ mượn sách'),
    ('Muốn liên hệ thư viện thì qua kênh nào?', 'Liên hệ thư viện'),
    ('Viết ghi chú vào sách thư viện thì bị phạt bao nhiêu?', 'Viết hoặc vẽ'),
    ('Vừa trả sách, em mượn lại cuốn đó được không?', 'Vừa trả sách xong'),
])
def test_clear_service_question_finds_its_guide(question, prefix):
    assert asked_service(question).startswith(prefix)


@pytest.mark.parametrize('question', [
    'Tìm sách kinh tế vĩ mô trên OPAC ở đâu?',
    'Tìm bài báo tiếng Việt về bê tông cốt thép ở đâu?',
    'Giáo trình mạng máy tính trong thư viện dùng được không?',
    'Quên mật khẩu đăng nhập OPAC thì làm sao?',
    'Em để quên sạc laptop ở thư viện thì hỏi ai?',
    'Thư viện có ổ cắm không và mấy giờ mở cửa?',
    'Sách điều hòa không khí có ở thư viện không?',
    'Tìm sách Python và hướng dẫn tra cứu trên OPAC',
    'Tra cứu trên OPAC thế nào và trả sách ở đâu?',
    'Sau khi tìm sách trên OPAC, làm thế nào để mượn sách tại quầy?',
    'Đề nghị thư viện mua thêm giáo trình ở đâu?',
])
def test_subject_or_second_question_is_left_to_other_routes(question):
    assert asked_service(question) is None


def _row(key, category='opac'):
    return {'id': key, 'question': f'Câu {key}', 'title': '', 'aliases': [], 'keywords': [], 'answer': '', 'category': category,
            'status': 'reviewed_public', 'source_url': f'https://example.org/{key}'}


@pytest.mark.parametrize(('semantic', 'words', 'dead_end', 'expected'), [
    ([(1, 0.7), (2, 0.6)], [1, 2], False, 1),
    ([(1, 0.62), (2, 0.6)], [1, 2], False, None),  # No clear lead: keep the reply.
    ([(1, 0.7), (2, 0.6)], [2, 1], False, None),
    ([(1, 0.7), (2, 0.6)], [2, 1], True, 1),
    ([(1, 0.7), (2, 0.6)], [2, 3], True, None),
])
def test_a_guide_needs_the_searches_to_agree(monkeypatch, semantic, words, dead_end, expected):
    rows = {key: _row(key) for key in (1, 2, 3)}
    monkeypatch.setattr(retrieval, '_bm25_rank', lambda question, held: words)
    found = {'degraded': False, 'ranked': [(rows[1], 0.7)], 'semantic_leads': [(rows[key], score) for key, score in semantic]}
    guide = retrieval.agreed_guide('câu hỏi', list(rows.values()), found, dead_end=dead_end)
    assert (guide and guide['id']) == expected
