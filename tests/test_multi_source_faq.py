"""Chat API regression cases for Vietnamese questions requiring independent sources."""
import json
from pathlib import Path

import pytest
from app.main import create_app
from app.services.faq_replies import combined_faq, find_direct_guide
from app.services.knowledge import KnowledgeInput, insert_knowledge, published_rows
from app.services.rag_service import keyword_search
from app.services.replies import FAQ_OPENINGS
from fastapi.testclient import TestClient


@pytest.mark.parametrize(('question', 'prefix'), [
    ('How do I reset my OPAC password?', 'Quên mật khẩu'),
    ('OPAC forgot password', 'Quên mật khẩu'),
    ('forgot my OPAC password', 'Quên mật khẩu'),
    ('Em quên pass OPAC', 'Quên mật khẩu'),
    ('OPAC search no results', 'OPAC không có kết quả'),
    ('No results found on OPAC', 'OPAC không có kết quả'),
])
def test_opac_help_uses_the_reviewed_guide(library, question, prefix):
    client, rows = library
    guide, = [row for row in rows if row['question'].startswith(prefix)]
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'answered'
    assert reply['sources'][0]['url'] == guide['source_url']
    assert guide['answer'][:32] in reply['answer']


@pytest.mark.parametrize('text', [
    'Reset password for email',
    'Tìm sách “OPAC password recovery”',
    'OPAC search no results? How do I renew a loan?',
])
def test_opac_help_does_not_replace_other_intents(text):
    from app.services.retrieval import expand_library_terms
    assert expand_library_terms(text) == text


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


def test_public_fee_comparison_calculates_two_scenarios_without_confirming_policy(library):
    client, _ = library
    question = (
        'Em xem trang Quy định mượn – trả của UTH ghi 500đ/cuốn/ngày, nhưng Nội quy ký 1/11/2022 '
        'và trang Phục vụ ghi 1.000đ/cuốn/ngày. Với 3 ngày trễ, hai con số tương ứng là bao nhiêu, '
        'nên tin trang nào, và trang nào thật sự nói có thể gia hạn sau khi đã quá hạn? '
        'Xin trích dẫn từng trang; nếu chưa có căn cứ cho việc gia hạn thì nói rõ.'
    )
    response = client.post('/api/chat', json={'message': question})
    assert response.status_code == 200
    reply = response.json()
    assert reply['status'] == 'needs_confirmation'
    text = reply['answer']
    assert all(snippet in text for snippet in (
        '1.500đ', '3.000đ', 'nếu cả 3 ngày đều tính phí', 'chưa đủ căn cứ',
        '45 ngày', 'không xác nhận có thể gia hạn sau khi đã quá hạn',
    ))
    urls = {
        'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/',
        'https://lic.ut.edu.vn/noi-quy-thu-vien/',
        'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/',
        'https://lic.ut.edu.vn/lien-he/',
    }
    assert urls <= {citation['url'] for citation in reply['sources']}
    assert all(f']({url})' in text for url in urls)


@pytest.mark.parametrize(('question', 'expected_low', 'expected_high'), [
    (('Trang Quy định mượn trả ghi 500đ/cuốn/ngày, Nội quy ghi 1.000đ/cuốn/ngày. '
      'Nếu 1 cuốn trễ 3 ngày thì mỗi mức tương ứng bao nhiêu?'), '1.500đ', '3.000đ'),
    ('UTH: Quy định mượn trả ghi 500đ, Nội quy ghi 1.000đ. Trễ 3 ngày 1 cuốn theo 2 mức là bao nhiêu?',
     '1.500đ', '3.000đ'),
    ('So sánh tiền phạt giữa Quy định mượn trả và Nội quy của thư viện khi 1 cuốn trễ hạn 3 ngày.',
     '1.500đ', '3.000đ'),
    ('Có nơi ghi 500 VNĐ/cuốn/ngày, nơi ghi 1.000 VNĐ/cuốn/ngày. 1 cuốn trả muộn ba ngày từng mức bao nhiêu?',
     '1.500đ', '3.000đ'),
    (('Trang Quy định mượn trả ghi 500đ/1 cuốn/ngày, Phục vụ mượn trả ghi 1000 đồng/1 cuốn/1 ngày. '
      'Trễ 3 ngày thì từng mức là bao nhiêu?'), '1.500đ', '3.000đ'),
    (('Trang Quy định mượn trả ghi 500đ / 1 cuốn / ngày, Phục vụ mượn trả ghi 1000 đồng/1 cuốn/1 ngày. '
      'Với 2 cuốn trễ 3 ngày thì từng mức là bao nhiêu?'), '3.000đ', '6.000đ'),
    ('So sánh 2 mức phí quá hạn của thư viện khi 1 cuốn muộn 4 ngày.', '2.000đ', '4.000đ'),
    (('Trang Quy định mượn trả ghi 500đ/cuốn/ngày, Nội quy ký 1/11/2022 ghi 1.000đ/cuốn/ngày. '
      'Mượn 1 cuốn sách trễ 3 ngày thì mỗi mức bao nhiêu?'), '1.500đ', '3.000đ'),
])
def test_public_fee_comparison_handles_natural_phrasing_and_unit_rates(library, question, expected_low, expected_high):
    client, _ = library
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert f'**{expected_low}**' in reply['answer'], reply['answer']
    assert f'**{expected_high}**' in reply['answer'], reply['answer']
    assert 'Về gia hạn:' not in reply['answer'], reply['answer']


@pytest.mark.parametrize('question', [
    'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn trễ 3 ngày hay 5 ngày thì từng mức bao nhiêu?',
    'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn trễ 3-5 ngày từng mức bao nhiêu?',
    'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn hay 2 cuốn trễ 3 ngày từng mức bao nhiêu?',
    'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn trễ 3.5 ngày từng mức bao nhiêu?',
    'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn mượn 45 ngày từng mức bao nhiêu?',
    'So sánh 2 mức phí quá hạn 500đ/cuốn/ngày và 1.500đ/cuốn/ngày nếu 1 cuốn trễ 3 ngày.',
    'So sánh 2 mức phí quá hạn 500đ/cuốn/ngày và 2.000đ/cuốn/ngày nếu 1 cuốn trễ 3 ngày.',
    ('Mượn liên thư viện Bách khoa hay UTH: Quy định mượn trả ghi 500đ, Nội quy ghi 1.000đ. '
     '1 cuốn trễ 3 ngày từng mức bao nhiêu?'),
    'Tìm sách "Quy định mượn trả UTH 500đ 1.000đ trễ 3 ngày mỗi mức"',
    'Em thấy Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. Chốt giúp em mức nào áp dụng hôm nay.',
])
def test_public_fee_comparison_rejects_ambiguous_or_unrelated_cases(library, question):
    client, _ = library
    reply = client.post('/api/chat', json={'message': question}).json()
    assert 'hai kịch bản là:' not in reply['answer'], reply
    assert 'hai số thứ tự' not in reply['answer'], reply


def test_public_fee_comparison_does_not_swallow_unrelated_second_question(library):
    client, _ = library
    question = (
        'Quy định mượn trả UTH ghi 500đ, Nội quy ghi 1.000đ. 1 cuốn trễ 3 ngày từng mức bao nhiêu? '
        'Ngoài ra CS1 thứ 7 mở cửa mấy giờ?'
    )
    reply = client.post('/api/chat', json={'message': question}).json()
    assert 'hai kịch bản là:' not in reply['answer'], reply
    assert 'hai số thứ tự' not in reply['answer'], reply


def test_public_fee_comparison_supports_followup_turns(library):
    client, _ = library
    history = []

    def ask(message):
        data = client.post('/api/chat', json={'message': message, 'history': history}).json()
        history.extend([{'role': 'user', 'content': message},
                        {'role': 'assistant', 'content': data['answer'], 'summary': data['summary']}])
        return data

    first = ask('So sánh 2 mức phí quá hạn của thư viện khi 1 cuốn trễ 3 ngày.')
    assert '**1.500đ**' in first['answer'] and '**3.000đ**' in first['answer']
    assert 'Về gia hạn:' not in first['answer']
    second = ask('Vậy nếu 5 ngày thì sao?')
    assert '**2.500đ**' in second['answer'] and '**5.000đ**' in second['answer']
    third = ask('Còn 2 cuốn thì sao?')
    assert '**5.000đ**' in third['answer'] and '**10.000đ**' in third['answer']
    fourth = ask('Thế có gia hạn sau khi quá hạn được không?')
    assert 'Về gia hạn:' in fourth['answer'] and '45 ngày' in fourth['answer']
    fifth = ask('Còn cơ sở 2 nằm ở đâu?')
    assert 'hai kịch bản là:' not in fifth['answer']


def test_public_fee_comparison_reads_checked_at_and_respects_verified_db(tmp_path):
    app = create_app(tmp_path / 'fee-db', testing=True)
    question = 'So sánh 2 mức phí quá hạn của thư viện UTH khi 1 cuốn trễ 3 ngày.'
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with app.state.db() as db:
            db.execute(
                "UPDATE knowledge SET checked_at='2026-10-28' WHERE source_url=?",
                ('https://lic.ut.edu.vn/noi-quy-thu-vien/',),
            )
        reply = client.post('/api/chat', json={'message': question}).json()
        by_url = {item['url']: item['checked_at'] for item in reply['sources']}
        assert by_url['https://lic.ut.edu.vn/noi-quy-thu-vien/'] == '2026-10-28'
        assert 'https://lic.ut.edu.vn/lien-he/' in by_url

        with app.state.db() as db:
            db.execute(
                "UPDATE knowledge SET status='verified', answer='Mức phí chính thức là 1.000đ/cuốn/ngày.' "
                "WHERE category='fees'",
            )
        verified_reply = client.post('/api/chat', json={'message': question}).json()
        assert 'hai kịch bản là:' not in verified_reply['answer'], verified_reply


@pytest.mark.parametrize(('question', 'expected'), [
    ('1. Quên mật khẩu OPAC thì làm sao?\n2. Tìm tài liệu số và tải ebook thế nào?',
     ('Quên mật khẩu', 'Tìm tài liệu số')),
    ('Hướng dẫn tra cứu OPAC, ngoài ra em muốn biết cách tải ebook',
     ('Hướng dẫn tra cứu OPAC', 'Tìm tài liệu số')),
    ('Câu 1: OPAC forgot password； Câu 2: OPAC search no results',
     ('Quên mật khẩu', 'OPAC không có kết quả')),
    ('Hướng dẫn tra cứu OPAC? Quên mật khẩu OPAC thì làm sao và cách tải ebook',
     ('Hướng dẫn tra cứu OPAC', 'Quên mật khẩu', 'Tìm tài liệu số')),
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
    assert '50000' not in combined_faq(query, lambda: changed)['answer']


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
    assert combined_faq(question, lambda: rows) is None


def test_unique_reviewed_guide_avoids_model_without_dropping_conditions(library, monkeypatch):
    client, rows = library
    query = 'Thư viện tổ chức lớp hướng dẫn khai thác cơ sở dữ liệu thế nào?'
    ranked = keyword_search(query, rows)
    assert find_direct_guide(query, ranked)
    row, score = ranked[0]
    assert not find_direct_guide(query + ' ở đâu vào tháng 9?', ranked)
    assert not find_direct_guide(query, ranked * 2)
    assert not find_direct_guide(query, [({**row, 'status': 'needs_confirmation'}, score)])
    assert not find_direct_guide(query, [({**row, 'category': 'fees'}, score)])
    monkeypatch.setattr(client.app.state.settings, 'testing', False)
    monkeypatch.setenv('ENABLE_VECTORS', 'true')
    monkeypatch.setattr('app.services.assistant.retrieve_knowledge', lambda *a, **kw: pytest.fail('extra retrieval'))
    monkeypatch.setattr('app.services.assistant.generate_answer', lambda *a, **kw: pytest.fail('extra generation'))
    reply = client.post('/api/chat', json={'message': query}).json()
    assert reply['status'] == 'answered' and reply['mode'] == 'faq'
    assert reply['sources'][0]['url'] == row['source_url']
    assert 'Nguồn không ghi lịch học' in reply['answer']


def test_no_combination_for_conflicting_faq(library):
    _, rows = library
    other = next(row for row in rows if row['question'].startswith('Quên mật khẩu'))
    conflict = {**other, 'id': 10000, 'answer': 'Hướng dẫn khác'}
    assert combined_faq('Hướng dẫn tra cứu OPAC? Quên mật khẩu OPAC thì làm sao?', lambda: [*rows, conflict]) is None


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


@pytest.mark.parametrize(('message', 'topics', 'status'), [
    ('Đọc xong em có nên tự cất sách lên kệ?', ['Đọc sách tại chỗ'], 'answered'),
    ('OPAC tra không ra kết quả thì xử lý sao?', ['OPAC không có kết quả'], 'answered'),
    ('Em cần xem danh sách đang mượn và cách gia hạn trên OPAC.',
     ['Xem những sách', 'Tôi muốn gia hạn'], 'needs_confirmation'),
    ('Dùng phòng máy mà hỏng chuột thì báo ở đâu?',
     ['Tôi có thể sử dụng máy tính', 'Máy tính thư viện'], 'answered'),
    ('Cho hỏi mượn sách giữ tối đa mấy ngày?', ['Có thể mượn sách'], 'needs_confirmation'),
    ('Duyệt DSpace theo khoa thì vào đâu?', ['Tìm tài liệu theo bộ sưu tập'], 'answered'),
    ('Có thể mang đồ ăn vào phòng đọc không? Sách bị rách trước khi mượn cần báo ai?',
     ['Có được mang laptop', 'Phát hiện sách bị rách'], 'answered'),
])
def test_service_paraphrase_cites_each_guide(library, message, topics, status):
    client, rows = library
    reply = client.post('/api/chat', json={'message': message}).json()
    assert reply['status'] == status, reply
    expected = [next(r for r in rows if r['question'].startswith(t)) for t in topics]
    # The loan term also quotes the dated rules.
    dated = {'https://lic.ut.edu.vn/noi-quy-thu-vien/'} if 'mấy ngày' in message else set()
    assert {s['url'] for s in reply['sources']} == {r['source_url'] for r in expected} | dated
    for row in expected:
        if row['status'] == 'reviewed_public':
            opening = next((prefix for prefix, _ in FAQ_OPENINGS if row['answer'].startswith(prefix)), '')
            assert row['answer'][len(opening):][:32] in reply['answer']


@pytest.mark.parametrize('question', [
    (
        'Em trễ hạn trả 4 ngày, muốn biết phải nộp chính xác bao nhiêu tiền và lần sau được giữ sách tối đa mấy ngày. '
        'Nếu hai trang quy định khác nhau thì bạn chọn giúp một mức để em chuẩn bị nhé.'
    ),
    'Sách của em đã quá hạn. Cho em hỏi phí phạt và lần sau được mượn sách trong bao lâu?',
])
def test_overdue_fee_with_borrowing_term_preserves_both_uncertainties(library, question):
    client, _ = library
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert {item['url'] for item in reply['sources']} == {
        'https://lic.ut.edu.vn/noi-quy-thu-vien/',
        'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/',
    }
    assert 'chưa thể khẳng định mức phí' in reply['answer']
    assert 'thời hạn mượn' in reply['answer']
    assert 'hạn trả trong tài khoản OPAC' in reply['answer']


@pytest.mark.parametrize(('question', 'topics', 'facts', 'status'), [
    ('Vào phòng đọc mang vở được chứ? Muốn đem về thì làm sao?',
     ['Cần làm gì khi sử dụng phòng đọc', 'Làm thủ tục mượn tài liệu'],
     ['tập vở', 'ghi mượn'], 'answered'),
    ('Có lớp hướng dẫn cho sinh viên mới và tài liệu tự học STINET không?',
     ['Thư viện có lớp hướng dẫn', 'Tìm hướng dẫn sử dụng từng'],
     ['đầu khóa', 'STINET'], 'answered'),
    ('Cách tìm trên OPAC theo tác giả và nhan đề với AND hoặc OR, lọc năm thế nào?',
     ['Tìm theo tác giả', 'Dùng tìm kiếm nâng cao'],
     ['Nhan đề', 'ít nhất một điều kiện', 'khoảng năm'], 'answered'),
    ('Ở nhà em không vào được ProQuest, xem hướng dẫn ở đâu?',
     ['Vì sao tôi có thể cần dùng mạng', 'Tìm hướng dẫn sử dụng từng'],
     ['mạng nội bộ', 'chưa xác nhận', 'tải mọi tài liệu'], 'needs_confirmation'),
])
def test_combined_service_evidence(library, question, topics, facts, status):
    client, rows = library
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == status, reply
    assert all(fact in reply['answer'] for fact in facts), reply
    expected = {next(r['source_url'] for r in rows if r['question'].startswith(t)) for t in topics}
    assert {r['url'] for r in reply['sources']} == expected


def test_service_guides_do_not_guess_missing_or_ambiguous_rows(library):
    from app.services.multi_source import service_guides

    _, rows = library
    q = 'phong may bi hong chuot'
    guides = service_guides(q, lambda: rows)
    assert len(guides) == 2
    assert not service_guides(q, lambda: guides[:1])
    assert not service_guides(q, lambda: [*guides, dict(guides[1], id=999)])
    assert not service_guides('em muon sua chuot o nha', lambda: rows)


def test_paraphrase_v2_covers_expected_urls_without_citation_padding(library, monkeypatch):
    client, rows = library
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    cases = json.loads((Path(__file__).parent / 'evaluation/paraphrase-heldout-v2.json').read_text(encoding='utf8'))['cases']
    published = {row['source_url'] for row in rows}
    assert len(cases) == 24
    for case in cases:
        reply = client.post('/api/chat', json={'message': case['query']}).json()
        actual = {ref['url'] for ref in reply['sources']}
        expected = set(case['expected_urls'])
        assert expected <= actual <= published, case['id']
        assert len(actual - expected) <= 1, case['id']
        assert reply['status'] in ('answered', 'needs_confirmation'), case['id']


def test_every_published_question_gets_an_answer_word_for_word(library):
    client, rows = library
    missing = [message for row in rows for message in (row['question'], *row['aliases'])
               if client.post('/api/chat', json={'message': message}).json()['status'] not in ('answered', 'needs_confirmation')]
    assert not missing, missing


def test_an_entry_still_to_be_confirmed_answers_when_nothing_else_does(library):
    client, _ = library
    reply = client.post('/api/chat', json={'message': 'Vì sao tôi có thể cần dùng mạng của trường để truy cập ProQuest?'}).json()
    assert reply['status'] == 'needs_confirmation' and 'mạng nội bộ' in reply['answer'], reply['answer']


@pytest.mark.parametrize('message', [
    'lịch thư viện', 'lịch thư viện tuần này', 'cho em xem lịch thư viện', 'lich thu vien thang 12', 'Lịch trong hướng dẫn sử dụng thư viện năm 2024',
])
def test_the_library_schedule_is_its_opening_hours(library, message):
    client, _ = library
    assert '07:30' in client.post('/api/chat', json={'message': message}).json()['answer']


def test_the_history_of_the_library_is_not_its_schedule(library):
    client, _ = library
    assert '1991' in client.post('/api/chat', json={'message': 'lịch sử thư viện'}).json()['answer']


@pytest.mark.parametrize('name', ['public-library-2026-12-16.json', 'public-library-2026-12-22.json', 'public-library-2026-12-28.json'])
def test_lic_reader_questions_and_aliases(library, name):
    client, _ = library
    pack = Path(__file__).resolve().parents[1] / 'data/faq' / name
    failures = []
    for item in json.loads(pack.read_text(encoding='utf8')):
        expected = 'needs_confirmation' if item['status'] == 'needs_confirmation' else 'answered'
        for message in [item['question'], *item['aliases']]:
            reply = client.post('/api/chat', json={'message': message}).json()
            # A wording shared by the three campus entries gets one joined answer.
            if len(reply['sources']) == 3 and item['answer'].split('. ')[0] in reply['answer']:
                continue
            if (reply.get('status') != expected or item['answer'] not in reply.get('answer', '')
                    or item['source_url'] not in [s['url'] for s in reply.get('sources', [])]):
                failures.append((message, reply.get('status'), reply.get('answer', '')[:35]))
    assert not failures, '\n'.join(map(str, failures))


@pytest.mark.parametrize(('message', 'evidence'), [
    ('Cho em hỏi muon sach bang the nguoi khac duoc khong a?', 'chính mình'),
    ('Em mang laptop vào phòng đọc được không?', 'laptop'),
    ('Tạo tài khoản DSpace; Cách xem toàn văn trên DSpace?', '@ut.edu.vn'),
])
def test_reader_questions_in_conversation(library, message, evidence):
    client, _ = library
    reply = client.post('/api/chat', json={'message': message}).json()
    assert reply['status'] == 'answered' and evidence in reply['answer'], reply
    if ';' in message:
        assert len(reply['sources']) == 2


@pytest.mark.parametrize(('message', 'evidence'), [
    ('Luận văn có mang về được không ạ', 'chỉ đọc tại thư viện'),
    ('Mượn 2 cuốn trùng tên cho bạn được không', 'không được cùng tên sách'),
    ('cao học có cần cọc tiền không', 'gấp đôi giá trị tài liệu'),
    ('Trả xong có mượn lại ngay được không', '7–10 ngày'),
    ('STINET có miễn phí không vậy', 'không thu phí'),
    ('Sao thẻ của em bị khóa vậy', 'thẻ của người khác'),
    ('Cơ sở 3 có bao nhiêu máy tính', '27 máy tính'),
    ('Khi nào thẻ thư viện bị khoá?', 'thẻ của người khác'),
    ('thu vien co ban giao trinh khong', 'phòng phát hành'),
])
def test_lic_rules_are_found_from_other_wordings(library, message, evidence):
    client, _ = library
    reply = client.post('/api/chat', json={'message': message}).json()
    assert evidence in reply['answer'] and len(reply['sources']) == 1 and not reply['books'], reply['answer']


def test_a_fact_kept_per_campus_is_answered_for_all_three(library):
    client, _ = library
    reply = client.post('/api/chat', json={'message': 'Phòng đọc có bao nhiêu chỗ ngồi?'}).json()
    assert [n in reply['answer'] for n in ('261 chỗ', '84 chỗ', '322 chỗ')] == [True] * 3
    assert reply['answer'].count('Số liệu lấy từ trang giới thiệu cơ sở của LIC') == 1 and len(reply['sources']) == 3


@pytest.mark.parametrize(('message', 'unwanted'), [
    ('Tìm sách về ổ cắm điện', 'bàn ghế tự học'), ('Sách điều hòa không khí', 'bàn ghế tự học'),
    # "bản" (copy) and "bán" (sell) differ only by an accent.
    ('Hỗ trợ xuất bản giáo trình ở thư viện UTH', 'phòng phát hành'), ('Thư viện có bản giáo trình kinh tế vĩ mô không?', 'phòng phát hành'),
    ('Tìm luận văn logistics', 'chỉ đọc tại thư viện'), ('Trả trễ có bị khóa thẻ không', 'thẻ của người khác'),
])
def test_searches_and_loan_questions_keep_their_own_route(library, message, unwanted):
    client, _ = library
    assert unwanted not in client.post('/api/chat', json={'message': message}).json()['answer']


def test_a_reviewed_rule_and_a_loan_rule_are_answered_together(library):
    client, _ = library
    answer = client.post('/api/chat', json={'message': 'Mượn sách cần đặt cọc không và mượn được mấy cuốn?'}).json()['answer']
    assert 0 <= answer.find('đặt cọc gấp đôi') < answer.find('tối đa 5 cuốn')


def test_followup_sequences_keep_scope_and_sources(library):
    client, _ = library
    history = []

    def ask(message, expected='answered'):
        response = client.post('/api/chat', json={'message': message, 'history': history})
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == expected, data
        history.extend([{'role': 'user', 'content': message},
                        {'role': 'assistant', 'content': data['answer'], 'summary': data['summary']}])
        return data

    ask('Thư viện cơ sở 2 nằm ở đâu?')
    ask('Còn cơ sở 3 thì sao?')
    for question in ('Thứ Bảy ở đó mở đến mấy giờ?', 'Còn chủ nhật thì sao?'):
        answer = ask(question)
        assert answer['summary']['campus'] == '3'
        assert 'tại cơ sở 3' in answer['answer'] and 'Cơ sở 1' not in answer['answer']
    history.clear()
    assert len(ask('Em quên mật khẩu OPAC, đồng thời muốn đăng ký tài khoản thư viện số UTH thì làm sao?')['sources']) == 2
    assert '@ut.edu.vn' in ask('Em dùng Gmail cá nhân đăng ký DSpace được không?')['answer']
    assert 'Quyền xem' in ask('Tại sao đăng nhập rồi mà vẫn không tải được PDF?')['answer']
    history.clear()
    ask('Nếu em trả trễ 5 ngày với 3 cuốn thì tổng tiền phạt là bao nhiêu?', 'needs_confirmation')
    reply = ask('Em thấy có nơi ghi 500 đồng, nơi khác ghi 1.000 đồng. Chốt giúp em mức chính xác hôm nay.', 'needs_confirmation')
    assert reply['sources'] and '500' not in reply['answer'] and '1.000' not in reply['answer']
    history.clear()
    reply = ask('1. Đăng ký tài khoản thư viện số UTH thế nào? 2. Cách xem toàn văn trên DSpace? 3. Cho bạn mượn thẻ thư viện được không?')
    assert len(reply['sources']) == 3
