"""Regression tests for QA-discovered chatbot routing, catalog, hours, and FAQ bugs."""
from datetime import date

import pytest
from app.main import create_app
from app.services import assistant
from app.services.catalog import BookInput, save_book
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from fastapi.testclient import TestClient

HEADERS = {'X-Requested-With': 'LibraryAssistant'}


@pytest.fixture
def qa_client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('ENABLE_DEMO_RESERVATIONS', 'true')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers=HEADERS) as client:
        with client.app.state.db() as db:
            b1 = save_book(db, BookInput(
                title='Giáo trình lập trình python',
                author='Nguyễn Văn A',
                year='2024',
                kind='books',
                subjects='Lập trình; Python',
                description='Dạng tài liệu: Sách truyền thống\nNhà xuất bản: Xây dựng, 2024\nChỉ số phân loại: 005.133',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=101',
                checked_at=today(),
                published=True,
            ))
            db.execute(
                'INSERT INTO book_marc(book_id,source_url,checked_at,snapshot_sha256,subjects,summary,audience) VALUES (?,?,?,?,?,?,?)',
                (
                    b1['id'],
                    b1['url'],
                    today().isoformat(),
                    'a' * 64,
                    'Lập trình Python',
                    'Nội dung: Tổng quan ngôn ngữ Python, cấu trúc điều khiển và hàm.',
                    'Sinh viên ngành CNTT',
                ),
            )
            save_book(db, BookInput(
                title='Quản lý chi phí dự án "Xây dựng đường mới"',
                author='Trần Văn B',
                year='2023',
                kind='digital',
                subjects='Quản lý dự án; Xây dựng',
                description='Luận văn thạc sĩ quản lý dự án xây dựng.',
                source_url='https://thuvienso.ut.edu.vn/handle/123456789/202',
                checked_at=today(),
                published=True,
            ))
            save_book(db, BookInput(
                title='Giáo trình cơ học đất',
                author='Lê Văn C',
                year='2022',
                kind='books',
                subjects='Cơ học đất; Xây dựng',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=303',
                checked_at=today(),
                published=True,
            ))
            save_book(db, BookInput(
                title='Giáo trình cơ học đất nâng cao',
                author='Phạm Văn D',
                year='2023',
                kind='books',
                subjects='Cơ học đất',
                description='Dạng tài liệu: Sách truyền thống',
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=304',
                checked_at=today(),
                published=True,
            ))
            insert_knowledge(db, KnowledgeInput(
                title='Địa chỉ các cơ sở thư viện UTH',
                question='Thư viện UTH ở đâu?',
                answer='• Cơ sở 1: B301A, số 2 Võ Oanh.\n• Cơ sở 2: P003, đường 10, Thủ Đức.\n• Cơ sở 3: 70 Tô Ký, Quận 12.',
                category='branch_directory',
                source_title='LIC UTH',
                source_url='https://lic.ut.edu.vn/lien-he/',
                checked_at=today(),
                status='reviewed_public',
                published=True,
            ))
        yield client


def test_exact_faq_4_5_17_not_hijacked(qa_client):
    r4 = qa_client.post('/api/chat', json={'message': 'Tìm theo tác giả hoặc nhan đề như thế nào?'}).json()
    assert r4['status'] == 'answered' and r4['mode'] == 'faq'
    assert 'tác giả' in r4['answer'].lower() or 'nhan đề' in r4['answer'].lower()

    r5 = qa_client.post('/api/chat', json={'message': 'Dùng tìm kiếm nâng cao AND OR NOT thế nào?'}).json()
    assert r5['status'] == 'answered' and r5['mode'] == 'faq'
    assert 'AND' in r5['answer'] or 'nâng cao' in r5['answer'].lower()

    r17 = qa_client.post('/api/chat', json={'message': 'Tra cứu thư viện số UTH ở đâu?'}).json()
    assert r17['status'] == 'answered' and r17['mode'] == 'faq'
    assert any('thuvienso.ut.edu.vn' in s.get('url', '') for s in r17['sources'])


def test_ui_action_prompts_and_titles_with_internal_quotes(qa_client, monkeypatch):
    monkeypatch.setattr(
        assistant, 'get_availability',
        lambda url: {'status': 'available', 'available': 2, 'total': 2, 'checked_at': '2026-11-29T09:00:00+07:00'},
    )
    # "Hỏi trợ lý về tài liệu này" button prompt
    r_ask = qa_client.post('/api/chat', json={
        'message': 'Cho tôi biết thông tin và tóm tắt tài liệu "Giáo trình lập trình python"',
    }).json()
    assert r_ask['status'] == 'answered' and r_ask['mode'] == 'catalog'
    assert len(r_ask['books']) == 1 and 'Tổng quan ngôn ngữ Python' in r_ask['answer']

    # "Kiểm tra tình trạng mượn" chip prompt
    r_avail = qa_client.post('/api/chat', json={
        'message': 'Kiểm tra tình trạng mượn của "Giáo trình lập trình python"',
    }).json()
    assert r_avail['status'] == 'answered' and r_avail['mode'] == 'catalog'
    assert '2/2 bản rỗi' in r_avail['answer']

    # Titles containing internal double quotes (both raw "..." and guillemets «...»)
    for wrapped in (
        'Tóm tắt nội dung tài liệu "Quản lý chi phí dự án "Xây dựng đường mới""',
        'Tóm tắt nội dung tài liệu «Quản lý chi phí dự án "Xây dựng đường mới"»',
    ):
        r_quote = qa_client.post('/api/chat', json={'message': wrapped}).json()
        assert r_quote['mode'] == 'catalog' and len(r_quote['books']) == 1
        assert r_quote['books'][0]['title'] == 'Quản lý chi phí dự án "Xây dựng đường mới"'

    # Polite attribute wrappers and format question
    r_author = qa_client.post('/api/chat', json={'message': 'Hãy cho mình biết tác giả của "Giáo trình lập trình python"'}).json()
    assert r_author['status'] == 'answered' and 'Nguyễn Văn A' in r_author['answer']

    r_fmt = qa_client.post('/api/chat', json={'message': 'sách "Giáo trình lập trình python" có bản in hay bản số?'}).json()
    assert r_fmt['status'] == 'answered' and 'sách giấy' in r_fmt['answer'].lower()

    r_info = qa_client.post('/api/chat', json={'message': 'cho mình xem thông tin sách "Giáo trình lập trình python"'}).json()
    assert r_info['status'] == 'answered' and r_info['mode'] == 'catalog' and len(r_info['books']) == 1


def test_hours_clock_abbreviations_campus_and_followup(qa_client, monkeypatch):
    monkeypatch.setattr(assistant, 'today', lambda: date(2026, 11, 30))

    r_clock = qa_client.post('/api/chat', json={'message': '15h30 thư viện còn mở cửa không?'}).json()
    assert r_clock['status'] == 'answered' and '15:30' in r_clock['answer']

    r_sat_late = qa_client.post('/api/chat', json={'message': 'Thứ 7 17:00 thư viện còn mở không?'}).json()
    assert r_sat_late['status'] == 'answered' and '17:00' in r_sat_late['answer'] and 'ngoài giờ' in r_sat_late['answer'].lower()

    r_t7 = qa_client.post('/api/chat', json={'message': 'T7 thư viện có mở cửa không?'}).json()
    assert r_t7['status'] == 'answered' and 'Thứ Bảy' in r_t7['answer'] and '08:30–16:30' in r_t7['answer']

    r_cn = qa_client.post('/api/chat', json={'message': 'CN có mở cửa không?'}).json()
    assert r_cn['status'] == 'answered' and 'Chủ nhật' in r_cn['answer'] and 'nghỉ phục vụ' in r_cn['answer'].lower()

    r_campus = qa_client.post('/api/chat', json={'message': 'ngày mai lúc 10h ở cơ sở 2 có mở không?'}).json()
    assert r_campus['status'] == 'answered' and 'cơ sở 2' in r_campus['answer'].lower() and '10:00' in r_campus['answer']

    r_bt = qa_client.post('/api/chat', json={'message': 'ngày kia lúc 14h30 ở bình thạnh có mở không?'}).json()
    assert r_bt['status'] == 'answered' and 'cơ sở 1' in r_bt['answer'].lower() and '14:30' in r_bt['answer']

    r_may_h = qa_client.post('/api/chat', json={'message': 'thu vien mo may h'}).json()
    assert r_may_h['status'] == 'answered' and '07:30–18:30' in r_may_h['answer']

    # Follow-up time query inherits active hours context
    r_follow = qa_client.post('/api/chat', json={
        'message': 'Còn 19h thì sao?',
        'history': [
            {'role': 'user', 'content': '15h30 thư viện còn mở cửa không?'},
            {'role': 'assistant', 'content': r_clock['answer']},
        ],
    }).json()
    assert r_follow['status'] == 'answered' and '19:00' in r_follow['answer'] and 'ngoài giờ' in r_follow['answer'].lower()


def test_greetings_courtesy_help_policies_and_ordinals(qa_client):
    for q in ('Xin chào trợ lý thư viện', 'Chào chatbot', 'Chào buổi sáng'):
        r = qa_client.post('/api/chat', json={'message': q}).json()
        assert r['status'] == 'answered' and r['mode'] == 'faq' and 'Chào bạn' in r['answer']

    for q in ('Cảm ơn nhiều ạ', 'Dạ cảm ơn', 'Thanks bạn nhiều'):
        r = qa_client.post('/api/chat', json={'message': q}).json()
        assert r['status'] == 'answered' and 'Rất vui' in r['answer']

    r_bye = qa_client.post('/api/chat', json={'message': 'Tạm biệt'}).json()
    assert r_bye['status'] == 'answered' and 'tạm biệt' in r_bye['answer'].lower()

    for q in ('Chatbot làm được những gì?', 'Hướng dẫn sử dụng chatbot này'):
        r = qa_client.post('/api/chat', json={'message': q}).json()
        assert r['status'] == 'answered' and 'trợ lý thư viện UTH' in r['answer']

    r_chat_borrow = qa_client.post('/api/chat', json={'message': 'Cho mình mượn cuốn sách này ngay trong chatbot được không?'}).json()
    assert r_chat_borrow['status'] == 'answered' and r_chat_borrow['mode'] == 'demo_reservation'
    assert 'chưa thể mượn sách thật ngay trong chatbot' in r_chat_borrow['answer'].lower()

    r_cs1 = qa_client.post('/api/chat', json={'message': 'CS1 ở đâu?'}).json()
    assert r_cs1['status'] == 'answered' and 'Võ Oanh' in r_cs1['answer']

    r_lost = qa_client.post('/api/chat', json={'message': 'Mất thẻ sinh viên thì sao?'}).json()
    assert r_lost['status'] == 'needs_confirmation' and 'thẻ' in r_lost['answer'].lower()

    r_new_card = qa_client.post('/api/chat', json={'message': 'Làm thẻ thư viện ở đâu?'}).json()
    assert r_new_card['status'] == 'needs_confirmation' and 'thẻ thư viện' in r_new_card['answer'].lower()

    r_quota = qa_client.post('/api/chat', json={'message': 'Mượn tối đa mấy cuốn sách?'}).json()
    assert r_quota['status'] == 'needs_confirmation'

    r_colloquial = qa_client.post('/api/chat', json={'message': 'tìm giúp e giáo trình cơ học đất'}).json()
    assert r_colloquial['status'] == 'answered' and r_colloquial['mode'] == 'catalog' and len(r_colloquial['books']) >= 2

    r_oos = qa_client.post('/api/chat', json={'message': 'Viết giúp em code Python tính giai thừa'}).json()
    assert r_oos['status'] == 'not_found' and 'không trả lời kiến thức chung' in r_oos['answer'].lower()

    # Short 3-word code request must also return out-of-scope (not_found), never clarify
    r_oos_short = qa_client.post('/api/chat', json={'message': 'viết code python'}).json()
    assert r_oos_short['status'] == 'not_found' and 'ngoài phạm vi' in r_oos_short['answer'].lower()

    # Digital resource starter explains in-chatbot access first and provides digital suggestions
    r_digital = qa_client.post('/api/chat', json={'message': 'Làm thế nào để truy cập tài liệu điện tử?'}).json()
    assert r_digital['status'] == 'answered' and r_digital['mode'] == 'faq'
    assert 'ngay trong chatbot' in r_digital['answer'].lower()
    assert 'Tra cứu tài liệu' in r_digital['answer']
    assert 'điều kiện truy cập' in r_digital['answer']
    assert len(r_digital['suggestions']) == 3

    # Orientation/training workshop questions must not be hijacked by hours ("có mở buổi...") or OPAC search_guidance ("tra cứu ... như thế nào")
    with qa_client.app.state.db() as db:
        insert_knowledge(db, KnowledgeInput(
            title='Lớp tập huấn kỹ năng thông tin',
            question='Thư viện có tổ chức lớp hướng dẫn khai thác cơ sở dữ liệu cho sinh viên mới không?',
            answer='Thư viện tổ chức các lớp tập huấn kỹ năng tra cứu và khai thác cơ sở dữ liệu cho sinh viên đầu khóa.',
            keywords=['tập huấn', 'lớp hướng dẫn', 'cơ sở dữ liệu', 'sinh viên'],
            category='orientation',
            source_title='LIC UTH',
            source_url='https://lic.ut.edu.vn/lop-tap-huan/',
            checked_at=today(),
            status='reviewed_public',
            published=True,
        ))
    r_workshop1 = qa_client.post('/api/chat', json={'message': 'Thư viện có mở buổi tập huấn khai thác cơ sở dữ liệu cho sinh viên đầu khóa không?'}).json()
    assert r_workshop1['status'] == 'answered' and 'tập huấn' in r_workshop1['answer'].lower()
    assert '07:30' not in r_workshop1['answer']

    r_workshop2 = qa_client.post('/api/chat', json={'message': 'Thư viện tổ chức các lớp tập huấn kỹ năng tra cứu tài nguyên thông tin cho sinh viên như thế nào?'}).json()
    assert r_workshop2['status'] == 'answered' and 'tập huấn' in r_workshop2['answer'].lower()
    assert 'HDSD_TRACUU_OPAC' not in str(r_workshop2['sources'])

    # Signed-in stateful ordinal follow-ups ("Cuốn số 2 do ai viết?", "Cuốn đầu tác giả là ai?")
    assert qa_client.post('/api/auth/register', json={
        'name': 'Ordinal Tester', 'email': 'ordinal@example.test', 'password': 'ordinal-test-password-123',
    }).status_code == 201
    first = qa_client.post('/api/chat', json={'message': 'tìm giúp e giáo trình cơ học đất'}).json()
    cid = first['conversation_id']
    assert len(first['books']) >= 2

    second = qa_client.post('/api/chat', json={'message': 'Cuốn số 2 do ai viết?', 'conversation_id': cid}).json()
    assert second['status'] == 'answered' and second['mode'] == 'catalog'
    assert first['books'][1]['author'] in second['answer']

    third = qa_client.post('/api/chat', json={'message': 'Cuốn đầu tác giả là ai?', 'conversation_id': cid}).json()
    assert third['status'] == 'answered' and third['mode'] == 'catalog'
    assert first['books'][0]['author'] in third['answer']


def test_duplicate_titles_disambiguate_by_book_id_and_bare_ordinal(qa_client, monkeypatch):
    with qa_client.app.state.db() as db:
        dup1 = save_book(db, BookInput(
            title='Đánh giá quy trình giao nhận container Phương Đông',
            author='Văn Duy; ThS. Nguyễn Thị Minh Hạnh',
            year='2024',
            kind='digital',
            subjects='Logistics',
            description='Mô tả riêng của bản thứ nhất.',
            source_url='https://thuvienso.ut.edu.vn/items/dup-1',
            checked_at=today(),
            published=True,
        ))
        dup2 = save_book(db, BookInput(
            title='Đánh giá quy trình giao nhận container Phương Đông',
            author='Văn Duy',
            year='2024',
            kind='books',
            subjects='Logistics',
            description='Dạng tài liệu: Sách truyền thống\nMô tả riêng của bản thứ hai.',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9902',
            checked_at=today(),
            published=True,
        ))
    monkeypatch.setattr(
        assistant, 'get_availability',
        lambda url: {'status': 'available', 'available': 3, 'total': 3, 'checked_at': '2026-11-29T10:00:00+07:00'},
    )

    # 1. Text-only query on duplicate title clarifies AND offers clickable ordinal suggestions
    r_ambig = qa_client.post('/api/chat', json={
        'message': 'Tóm tắt nội dung tài liệu "Đánh giá quy trình giao nhận container Phương Đông"',
    }).json()
    assert r_ambig['status'] == 'clarify' and len(r_ambig['books']) == 2
    assert r_ambig['suggestions'][:2] == ['Cuốn thứ nhất', 'Cuốn thứ hai']

    # 2. Clicking a card chip sends book_id -> resolves THAT exact book without looping
    r_sum1 = qa_client.post('/api/chat', json={
        'message': 'Tóm tắt nội dung tài liệu "Đánh giá quy trình giao nhận container Phương Đông"',
        'book_id': dup1['id'],
    }).json()
    assert r_sum1['mode'] == 'catalog' and len(r_sum1['books']) == 1 and r_sum1['books'][0]['id'] == dup1['id']
    assert 'Mô tả riêng của bản thứ nhất' in r_sum1['answer']

    # 3. Checking availability on digital book by book_id clearly explains it's digital
    r_avail_dig = qa_client.post('/api/chat', json={
        'message': 'Kiểm tra tình trạng mượn của "Đánh giá quy trình giao nhận container Phương Đông"',
        'book_id': dup1['id'],
    }).json()
    assert r_avail_dig['status'] == 'answered' and r_avail_dig['mode'] == 'catalog'
    assert 'tài liệu số' in r_avail_dig['answer'].lower()
    assert len(r_avail_dig['books']) == 1 and r_avail_dig['books'][0]['id'] == dup1['id']

    # 4. Checking availability on print duplicate by book_id checks live OPAC directly
    r_avail_print = qa_client.post('/api/chat', json={
        'message': 'Kiểm tra tình trạng mượn của "Đánh giá quy trình giao nhận container Phương Đông"',
        'book_id': dup2['id'],
    }).json()
    assert r_avail_print['status'] == 'answered' and '3/3 bản rỗi' in r_avail_print['answer']
    assert '(kiểm tra lúc 10:00 ngày 29/11/2026)' in r_avail_print['answer']
    assert '+07:00' not in r_avail_print['answer']
    assert len(r_avail_print['books']) == 1 and r_avail_print['books'][0]['id'] == dup2['id']

    # 5. Bare ordinal follow-up ("Cuốn thứ hai") after clarify inherits the previous attribute
    history = [
        {'role': 'user', 'content': 'Tóm tắt nội dung tài liệu "Đánh giá quy trình giao nhận container Phương Đông"'},
        {'role': 'assistant', 'content': r_ambig['answer'], 'book_ids': [b['id'] for b in r_ambig['books']]},
    ]
    r_ord = qa_client.post('/api/chat', json={'message': 'Cuốn thứ hai', 'history': history}).json()
    assert r_ord['mode'] == 'catalog' and len(r_ord['books']) == 1
    expected_desc = 'Mô tả riêng của bản thứ hai' if r_ambig['books'][1]['id'] == dup2['id'] else 'Mô tả riêng của bản thứ nhất'
    assert expected_desc in r_ord['answer']


def test_bare_textbook_title_tim_kiem_verb_and_has_summary_flag(qa_client):
    with qa_client.app.state.db() as db:
        # Unrelated road construction thesis sharing Vietnamese tokens "lập", "kiểm", "trình", "giao"
        road = save_book(db, BookInput(
            title='Lập kế hoạch và kiểm soát tiến độ, chi phí công trình đường quy hoạch số 25, Thị trấn Ngãi Giao',
            author='Nguyễn Trường An',
            year='2016',
            kind='digital',
            subjects='Xây dựng',
            description='',
            source_url='https://thuvienso.ut.edu.vn/items/road-25',
            checked_at=today(),
            published=True,
        ))
        assert road['has_summary'] is False

    # Bare title starting with "Giáo trình" routes to catalog, not publishing FAQ
    r_bare = qa_client.post('/api/chat', json={'message': 'Giáo trình lập trình python'}).json()
    assert r_bare['status'] == 'answered' and r_bare['mode'] == 'catalog'
    assert len(r_bare['books']) == 1 and r_bare['books'][0]['title'] == 'Giáo trình lập trình python'
    assert r_bare['books'][0]['has_summary'] is True

    # "tìm kiếm Giáo trình lập trình python" strips "tìm kiếm" and never returns the road thesis
    r_tk = qa_client.post('/api/chat', json={'message': 'tìm kiếm Giáo trình lập trình python'}).json()
    assert r_tk['status'] == 'answered' and r_tk['mode'] == 'catalog'
    titles = [b['title'] for b in r_tk['books']]
    assert 'Giáo trình lập trình python' in titles
    assert not any('Ngãi Giao' in t for t in titles)

    # Books without MARC summary and with only OPAC boilerplate description have has_summary=False
    r_chd = qa_client.post('/api/chat', json={'message': 'Giáo trình cơ học đất'}).json()
    assert r_chd['status'] == 'answered' and r_chd['mode'] == 'catalog'
    assert all(b['has_summary'] is False for b in r_chd['books'])


def test_opac_answers_include_inline_clickable_opac_link(qa_client, monkeypatch):
    monkeypatch.setattr(qa_client.app.state.settings, 'demo_reservations', False)
    # OPAC guidance and OPAC-linked flows include clickable Markdown OPAC link in the answer
    for msg in (
        'Làm thế nào để tra cứu sách tại thư viện?',
        'Làm thế nào để truy cập tài liệu điện tử?',
        'Tìm sách truyền thống trên OPAC thế nào?',
        'Xem những sách tôi đang mượn ở đâu?',
        'Tôi muốn gia hạn sách',
        'Tôi muốn đăng ký mượn sách',
    ):
        resp = qa_client.post('/api/chat', json={'message': msg}).json()
        assert '[OPAC Thư viện UTH](https://opacthuvien.ut.edu.vn/opac/)' in resp['answer'], (msg, resp)

    # Advanced search links directly to OSearchAdvanced.aspx
    r_adv = qa_client.post('/api/chat', json={'message': 'Dùng tìm kiếm nâng cao AND OR NOT thế nào?'}).json()
    assert '[Tìm kiếm nâng cao trên OPAC UTH](https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx)' in r_adv['answer'], r_adv

    # Catalog not-found links directly to Oshow.aspx search URL and sets mode='catalog'
    r_nf = qa_client.post('/api/chat', json={'message': 'Tìm sách xyz999khongtontai'}).json()
    assert r_nf['status'] == 'not_found' and r_nf['mode'] == 'catalog'
    assert '[Tìm trực tiếp trên OPAC UTH](https://opacthuvien.ut.edu.vn/opac/Oshow.aspx?' in r_nf['answer'], r_nf

    # Non-OPAC responses (greeting, hours, out-of-scope) must NOT have OPAC links appended
    for msg in ('Xin chào', 'Thư viện mở cửa lúc mấy giờ?', 'viết code python'):
        resp = qa_client.post('/api/chat', json={'message': msg}).json()
        assert 'opacthuvien.ut.edu.vn/opac' not in resp['answer'], (msg, resp)


def test_summary_strips_snapshot_boilerplate_and_includes_structured_context(qa_client):
    with qa_client.app.state.db() as db:
        snap_book = save_book(db, BookInput(
            title='10 năm Olympic cơ học thử nghiệm',
            author='GS. TS. Đào Huy Bích (Chủ biên)',
            year='1998',
            kind='books',
            subjects='Cơ học; TV Kỹ thuật cơ khí; Tiếng Việt; Olympic cơ học',
            description=(
                'Giới thiệu các kỳ thi Olympic cơ học từ 1989 - 1998. '
                'Metadata được đọc trực tiếp từ bản ghi OPAC ngày 28/10/2026; '
                'đây là bản chụp thông tin thư mục, không phải trạng thái còn sách hiện tại.'
            ),
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=991967',
            checked_at=today(),
            published=True,
        ))
        marc_book = save_book(db, BookInput(
            title='Cơ học kết cấu nâng cao',
            author='Nguyễn Văn K',
            year='2008',
            kind='books',
            subjects='Cơ học kết cấu; TV Xây dựng cầu đường',
            description='Dạng tài liệu: Sách truyền thống',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=995629',
            checked_at=today(),
            published=True,
        ))
        db.execute(
            'INSERT INTO book_marc(book_id,source_url,checked_at,snapshot_sha256,subjects,summary,audience) VALUES (?,?,?,?,?,?,?)',
            (
                marc_book['id'],
                marc_book['url'],
                '2026-11-03',
                'b' * 64,
                'Cơ học kết cấu',
                'Nội dung: Sách giới thiệu đề thi Olympic.Nội dung gồm 3 phần chính.',
                'Sinh viên ngành Xây dựng',
            ),
        )

    # 1. Description-based summary strips internal OPAC snapshot boilerplate and formats context cleanly
    r_snap = qa_client.post('/api/chat', json={
        'message': 'Tóm tắt nội dung tài liệu "10 năm Olympic cơ học thử nghiệm"',
        'book_id': snap_book['id'],
    }).json()
    assert r_snap['mode'] == 'catalog' and r_snap['status'] == 'needs_confirmation'
    assert 'Giới thiệu các kỳ thi Olympic cơ học từ 1989 - 1998.' in r_snap['answer']
    assert 'Metadata được đọc trực tiếp' not in r_snap['answer']
    assert 'bản chụp thông tin thư mục' not in r_snap['answer']
    assert 'Tác giả: GS. TS. Đào Huy Bích (Chủ biên)' in r_snap['answer']
    assert 'Chủ đề: Cơ học; Olympic cơ học' in r_snap['answer']
    assert 'TV Kỹ thuật cơ khí' not in r_snap['answer']
    assert '**Tóm tắt nội dung (theo mô tả biểu ghi):**' in r_snap['answer']

    # 2. MARC summary strips duplicate "Nội dung:" prefix, fixes missing period spacing, and keeps exact MARC source
    r_marc = qa_client.post('/api/chat', json={
        'message': 'Tóm tắt nội dung tài liệu "Cơ học kết cấu nâng cao"',
        'book_id': marc_book['id'],
    }).json()
    assert r_marc['mode'] == 'catalog' and r_marc['status'] == 'answered'
    assert '**Tóm tắt nội dung:**\nSách giới thiệu đề thi Olympic. Nội dung gồm 3 phần chính.' in r_marc['answer']
    assert 'Đối tượng đọc: Sinh viên ngành Xây dựng' in r_marc['answer']
    assert r_marc['sources'] == [{'title': 'Cơ học kết cấu nâng cao', 'url': marc_book['url'], 'checked_at': '2026-11-03'}]


