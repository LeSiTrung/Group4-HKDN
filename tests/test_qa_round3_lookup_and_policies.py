"""Regression tests for round-3 QA report: OPAC ID priority, criteria/correction lookup, study rooms, and ILL."""

import json
import time
from datetime import date
from pathlib import Path

import pytest
from app.main import create_app
from app.services import catalog
from app.services.knowledge import KnowledgeInput, insert_knowledge
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {'X-Requested-With': 'LibraryAssistant', 'Origin': 'http://app.example'}


def _append_turn(history, question, reply):
    ids = [b['id'] for b in (reply.get('books') or [])][:5]
    list_ids = reply.get('list_book_ids') or ids
    return [
        *history,
        {'role': 'user', 'content': question},
        {
            'role': 'assistant',
            'content': reply['answer'],
            'book_ids': ids,
            'list_book_ids': list_ids,
            'summary': reply.get('summary'),
        },
    ]


@pytest.fixture
def qa_client(tmp_path, monkeypatch):
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ALLOWED_ORIGINS', 'http://app.example')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        with client.app.state.db() as db:
            books = [
                catalog.BookInput(
                    title='Giáo trình Nhiên liệu và năng lượng mới trong ô tô : Dành cho ngành kỹ thuật ô tô',
                    author='TS. Trần Việt Dũng (Chủ biên), TS. Cao Đào Nam; PGS.TS. Nguyễn Thị Thanh Xuân',
                    year='2026',
                    kind='books',
                    subjects='TV Cơ khí ô tô; TV Nhiên liệu; TV Năng lượng mới;',
                    description=(
                        'Thông tin xuất bản: TP. Hồ Chí Minh : Giao thông vận tải , 2026\n'
                        'Dạng tài liệu: Sách truyền thống\n'
                        'Chỉ số Phân loại thập phân Dewey: 629.2  GI108TR/26'
                    ),
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=27044',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Giáo trình ngôn ngữ lập trình C',
                    author='Phan Thanh Toàn; Nguyễn Thế Lộc',
                    year='2018',
                    kind='books',
                    subjects='TV Công nghệ thông tin;',
                    description=(
                        'Thông tin xuất bản: H.: Đai học Sư phạm , 2018\n'
                        'Dạng tài liệu: Sách truyền thống\n'
                        'Chỉ số Phân loại thập phân Dewey: 005.133  GI108TR/21'
                    ),
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=20513',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Giáo trình ngôn ngữ lập trình C : Sách dùng cho các trường đào tạo hệ THCN',
                    author='ThS. Tiêu Kim Cương',
                    year='2009',
                    kind='books',
                    subjects='TV Công nghệ thông tin;',
                    description='Thông tin xuất bản: H.: Giao thông vận tải , 2009\nDạng tài liệu: Sách truyền thống',
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=381',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Giáo trình ngôn ngữ lập trình C/C++',
                    author='TS. Nguyễn Ngọc Cương (Chủ biên); ThS. Nguyễn Đình Nghĩa',
                    year='2011',
                    kind='books',
                    subjects='TV Công nghệ thông tin;',
                    description='Thông tin xuất bản: H.: Giáo dục , 2011\nDạng tài liệu: Sách truyền thống',
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=354',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Giáo trình ngôn ngữ lập trình C++',
                    author='TS. Vũ Việt Vũ (chủ biên); ThS. Phùng Thị Thu Hiền',
                    year='2017',
                    kind='books',
                    subjects='TV Công nghệ thông tin;',
                    description=(
                        'Thông tin xuất bản: Hà Nội : Mỹ Thuật , 2017\n'
                        'Dạng tài liệu: Sách truyền thống\n'
                        'Chỉ số Phân loại thập phân Dewey: 005.133  GI108TR'
                    ),
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=26497',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Ngôn ngữ lập trình C++',
                    author='Quách Tuấn Ngọc',
                    year='2003',
                    kind='books',
                    subjects='TV Công nghệ thông tin;',
                    description='Thông tin xuất bản: H.: Giáo dục , 2003',
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=171',
                    checked_at=date(2026, 11, 2),
                    published=True,
                ),
                catalog.BookInput(
                    title='Chẩn đoán và bảo dưỡng kỹ thuật ô tô',
                    author='Ngô Hắc Hùng',
                    year='2008',
                    kind='books',
                    subjects='TV Cơ khí ô tô;',
                    description=(
                        'Thông tin xuất bản: H.: Giao thông vận tải , 2008\n'
                        'Dạng tài liệu: Sách truyền thống\n'
                        'Chỉ số Phân loại thập phân Dewey: 629.28  CH121Đ/08'
                    ),
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1106',
                    checked_at=date(2026, 11, 1),
                    published=True,
                ),
                catalog.BookInput(
                    title='Chẩn đoán và bảo dưỡng kỹ thuật ô tô',
                    author='Ngô Hắc Hùng',
                    year='2001',
                    kind='books',
                    subjects='TV Cơ khí ô tô;',
                    description=(
                        'Thông tin xuất bản: Giao thông vận tải , 2001\n'
                        'Dạng tài liệu: Sách truyền thống\n'
                        'Chỉ số Phân loại thập phân Dewey: 629.28  CH121Đ/02'
                    ),
                    source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=8542',
                    checked_at=date(2026, 11, 1),
                    published=True,
                ),
            ]
            for entry in books:
                catalog.save_book(db, entry)
            for pack_name in ('public-library-2026-10-31.json', 'public-library-2026-11-12.json'):
                for row in json.loads((ROOT / 'data' / 'faq' / pack_name).read_text(encoding='utf-8')):
                    insert_knowledge(db, KnowledgeInput.model_validate(row))
        yield client


@pytest.mark.parametrize(
    'question',
    [
        'Cho mình hỏi một cuốn: Giáo trình Nhiên liệu và năng lượng mới trong ô tô, Trần Việt Dũng, năm 2026, xin NXB, mã xếp giá và link.',
        'Hỏi một cuốn "Giáo trình Nhiên liệu và năng lượng mới trong ô tô" của Trần Việt Dũng năm 2026, xin NXB, mã xếp giá và link',
        'Giáo trình Nhiên liệu và năng lượng mới trong ô tô, tác giả Trần Việt Dũng, 2026, xin NXB, mã xếp giá và link',
    ],
)
def test_case1_automotive_fuel_27044_with_author_and_year(qa_client, question):
    reply = qa_client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'answered' and reply['mode'] == 'catalog', reply
    assert [catalog.book_opac_id(b) for b in reply['books']] == ['27044'], reply
    assert 'Giao thông vận tải' in reply['answer']
    assert '629.2 GI108TR/26' in reply['answer']
    assert 'intItemId=27044' in reply['answer']


@pytest.mark.parametrize(
    'question',
    [
        'tim sach giao trinh ngon ngu lap trinh c cua phan thanh toan, nguyen the loc, nam 2018, khong lay c++',
        'giao trinh ngon ngu lap trinh c cua phan thanh toan va nguyen the loc nam 2018, khong lay c++',
        'giao trinh ngon ngu lap trinh c, phan thanh toan, nguyen the loc, 2018, khong lay c++',
        'Tìm sách Giáo trình ngôn ngữ lập trình C của tác giả Phan Thanh Toàn năm 2018, không lấy C++',
    ],
)
def test_case2_unaccented_c_book_20513_excludes_cpp(qa_client, question):
    reply = qa_client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'answered' and reply['mode'] == 'catalog', reply
    assert [catalog.book_opac_id(b) for b in reply['books']] == ['20513'], reply
    assert 'intItemId=20513' in reply['answer']
    assert 'C++' not in reply['books'][0]['title']


def test_case3_and_4_exact_cpp_then_correction_to_c_20513(qa_client):
    history = []
    q1 = 'Giáo trình ngôn ngữ lập trình C++'
    r1 = qa_client.post('/api/chat', json={'message': q1, 'history': history}).json()
    assert r1['status'] == 'answered'
    assert [catalog.book_opac_id(b) for b in r1['books']] == ['26497'], r1
    history = _append_turn(history, q1, r1)

    q2 = 'Đính chính ngay sau đó: mình cần cuốn C của Phan Thanh Toàn và Nguyễn Thế Lộc, năm 2018, không phải C++, chỉ xin link'
    r2 = qa_client.post('/api/chat', json={'message': q2, 'history': history}).json()
    assert r2['status'] == 'answered' and r2['mode'] == 'catalog', r2
    assert [catalog.book_opac_id(b) for b in r2['books']] == ['20513'], r2
    assert 'intItemId=20513' in r2['answer']
    assert '26497' not in r2['answer']

    # Correction switching C++ -> C with year even when authors are omitted.
    q2_short = 'Đính chính: mình cần cuốn C, năm 2018, không phải C++, chỉ xin link'
    r2_short = qa_client.post('/api/chat', json={'message': q2_short, 'history': history}).json()
    assert r2_short['status'] == 'answered'
    assert [catalog.book_opac_id(b) for b in r2_short['books']] == ['20513'], r2_short


def test_case5_6_7_editions_disambiguation_year_switch_and_opac_8542(qa_client):
    history = []
    q1 = 'Chẩn đoán và bảo dưỡng kỹ thuật ô tô của Ngô Hắc Hùng'
    r1 = qa_client.post('/api/chat', json={'message': q1, 'history': history}).json()
    assert r1['status'] == 'clarify' and r1['mode'] == 'catalog', r1
    assert {catalog.book_opac_id(b) for b in r1['books']} == {'1106', '8542'}
    assert '2008' in r1['answer'] and '2001' in r1['answer']
    assert 'intItemId=1106' in r1['answer'] and 'intItemId=8542' in r1['answer']
    history = _append_turn(history, q1, r1)

    q2 = 'Mình hỏi đúng bản 2008'
    r2 = qa_client.post('/api/chat', json={'message': q2, 'history': history}).json()
    assert r2['status'] == 'answered'
    assert [catalog.book_opac_id(b) for b in r2['books']] == ['1106'], r2
    assert '629.28 CH121Đ/08' in r2['answer']
    assert 'intItemId=1106' in r2['answer']
    history = _append_turn(history, q2, r2)

    q3 = 'Đính chính sang bản 2001, nêu rõ mã 8542, xin NXB và ký hiệu'
    r3 = qa_client.post('/api/chat', json={'message': q3, 'history': history}).json()
    assert r3['status'] == 'answered' and r3['mode'] == 'catalog', r3
    assert [catalog.book_opac_id(b) for b in r3['books']] == ['8542'], r3
    assert 'Giao thông vận tải' in r3['answer']
    assert '629.28 CH121Đ/02' in r3['answer']
    assert 'intItemId=8542' in r3['answer']
    history = _append_turn(history, q3, r3)

    # Switch back to 2008 without repeating OPAC ID.
    r4 = qa_client.post('/api/chat', json={'message': 'Đổi sang bản 2008', 'history': history}).json()
    assert r4['status'] == 'answered'
    assert [catalog.book_opac_id(b) for b in r4['books']] == ['1106'], r4


def test_opac_id_direct_url_missing_and_year_mismatch(qa_client):
    bare = qa_client.post('/api/chat', json={'message': 'mã OPAC 8542'}).json()
    assert bare['status'] == 'answered' and [catalog.book_opac_id(b) for b in bare['books']] == ['8542']

    by_url = qa_client.post(
        '/api/chat',
        json={'message': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=8542 xin NXB và ký hiệu'},
    ).json()
    assert by_url['status'] == 'answered' and [catalog.book_opac_id(b) for b in by_url['books']] == ['8542']
    assert '629.28 CH121Đ/02' in by_url['answer']

    missing = qa_client.post('/api/chat', json={'message': 'mã OPAC 9999999'}).json()
    assert missing['status'] == 'not_found' and not missing['books']
    assert '9999999' in missing['answer'] and 'opacthuvien.ut.edu.vn/opac/' in missing['answer']

    mismatch = qa_client.post('/api/chat', json={'message': 'mã 8542 bản 2008 xin NXB'}).json()
    assert mismatch['status'] == 'answered'
    assert [catalog.book_opac_id(b) for b in mismatch['books']] == ['8542']
    assert '2001' in mismatch['answer'] and '1106' in mismatch['answer']

    # Student ID must never be mistaken for an OPAC ID.
    assert catalog.extract_opac_item_id('MSSV 8542 đang mượn sách gì?') is None
    assert catalog.extract_opac_item_id('Mã OTP 8542') is None


def test_case8_and_9_group_room_info_and_booking_negation(qa_client):
    history = []
    q1 = 'Cho mình hỏi quy định phòng học nhóm: có được mang laptop không, cần thẻ gì, có phải đặt trước không, số người và thời lượng thế nào?'
    r1 = qa_client.post('/api/chat', json={'message': q1, 'history': history}).json()
    assert r1['status'] == 'needs_confirmation' and r1['mode'] == 'faq' and not r1['books'], r1
    assert 'phuc-vu-phong-doc' in r1['answer']
    assert 'hoc-tap-ca-nhan-hoc-nhom' in r1['answer']
    assert 'laptop' in r1['answer'].lower() and 'thẻ' in r1['answer'].lower()
    assert 'số lượng người' in r1['answer'].lower() and 'thời lượng' in r1['answer'].lower()
    assert 'phòng đọc' in r1['answer'].lower() and 'chưa có xác nhận riêng' in r1['answer'].lower()
    history = _append_turn(history, q1, r1)

    q2 = 'Mình không đặt phòng, chỉ hỏi được mang laptop không, cần thẻ gì và xin nguồn'
    r2 = qa_client.post('/api/chat', json={'message': q2, 'history': history}).json()
    assert r2['status'] == 'needs_confirmation' and r2['mode'] == 'faq' and not r2['books'], r2
    assert 'phuc-vu-phong-doc' in r2['answer']
    assert 'laptop' in r2['answer'].lower() and 'thẻ' in r2['answer'].lower()
    assert 'chưa có xác nhận riêng' in r2['answer'].lower()
    assert 'chưa có kết nối đặt phòng' not in r2['answer'].lower()
    assert any('phuc-vu-phong-doc' in s['url'] for s in r2['sources'])


def test_case10_interlibrary_loan_take_home_policy_and_legacy_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    monkeypatch.setenv('ALLOWED_ORIGINS', 'http://app.example')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        # 1. Announcement-only KB (no PDF policy row yet) must NOT fabricate take-home rules.
        with client.app.state.db() as db:
            for row in json.loads((ROOT / 'data' / 'faq' / 'public-library-2026-10-31.json').read_text(encoding='utf-8')):
                insert_knowledge(db, KnowledgeInput.model_validate(row))
        ann = client.post('/api/chat', json={'message': 'Mượn liên thư viện Bách khoa có được mang sách về không?'}).json()
        assert ann['status'] == 'needs_confirmation', ann
        assert 'chưa đủ nội dung chính sách chi tiết' in ann['answer'].lower()
        assert 'https://lic.ut.edu.vn/' in ann['answer']

        # 2. Legacy short PDF row (simulating existing deployed DB) appends verified eligibility note + inline PDF link.
        with client.app.state.db() as db:
            insert_knowledge(
                db,
                KnowledgeInput(
                    title='Chính sách mượn liên thư viện UTH và Đại học Bách khoa',
                    question='Mượn liên thư viện giữa UTH và Đại học Bách khoa được thực hiện thế nào?',
                    aliases=['Chính sách mượn liên thư viện'],
                    keywords=['mượn liên thư viện', 'MLTV'],
                    answer=(
                        'Văn bản LIC công bố cho dịch vụ mượn liên thư viện giữa UTH và Đại học Bách khoa, ĐHQG-HCM ghi áp dụng từ 01/07/2025.\n\n'
                        'Theo văn bản, mỗi lần có thể mượn tối đa 5 cuốn trong tối đa 30 ngày kể từ lúc nhận. Gia hạn 7 ngày. Miễn phí mượn, người mượn trả phí vận chuyển.\n\n'
                        'Hãy xác nhận tình trạng áp dụng với thư viện cấp tài khoản.'
                    ),
                    category='interlibrary',
                    source_url='https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf',
                    source_title='LIC UTH — Chính sách mượn liên thư viện với Đại học Bách khoa',
                    checked_at=date(2026, 11, 12),
                    status='needs_confirmation',
                    published=True,
                ),
            )
        legacy = client.post('/api/chat', json={'message': 'Mượn liên thư viện Bách khoa thì sao, có được mang sách về không?'}).json()
        assert legacy['status'] == 'needs_confirmation', legacy
        for expected in ('02 bản', 'bản duy nhất', 'quý hiếm', 'đọc tại chỗ', 'không chứng minh', 'Chinhsachmuonlienthuvien.pdf'):
            assert expected in legacy['answer'], (expected, legacy['answer'])
        assert [s['url'].endswith('Chinhsachmuonlienthuvien.pdf') for s in legacy['sources']] == [True]


def test_updated_public_pack_2026_11_12_interlibrary_has_no_duplicate_note(qa_client):
    reply = qa_client.post('/api/chat', json={'message': 'Mượn liên thư viện Bách khoa có được mang sách về không?'}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert reply['answer'].count('không chứng minh') == 1
    assert 'Chinhsachmuonlienthuvien.pdf' in reply['answer']
    assert '01/07/2025' in reply['answer'] and '1–3 ngày làm việc' in reply['answer']


def test_criteria_parser_stays_fast_on_adversarial_input():
    payload = 'của ' + 'a ' * 400 + ', không phải ' + 'b ' * 400
    started = time.perf_counter()
    assert catalog.parse_book_criteria(payload)['has_concrete'] is False
    assert catalog.extract_opac_item_id(payload) is None
    assert catalog.extract_edition_year_followup(payload) is None
    assert time.perf_counter() - started < 0.1


@pytest.mark.parametrize(('message', 'expected_id', 'expected_year'), [
    ('Mình hỏi đúng bản 2001, không phải bản 2008', '8542', '2001'),
    ('ban 2001, khong phai ban 2008, xin nxb', '8542', '2001'),
    ('Không phải bản 2008, mình hỏi đúng bản 2001', '8542', '2001'),
    ('Mình hỏi đúng bản 2008, không phải bản 2001', '1106', '2008'),
    ('ban 2008, khong phai ban 2001, xin nxb', '1106', '2008'),
    ('Bản 2001 chứ không phải bản 2008', '8542', '2001'),
    ('ban 2001 chu khong phai ban 2008', '8542', '2001'),
    ('Đổi sang bản 2001 chứ đừng lấy bản 2008', '8542', '2001'),
    ('Không phải bản 2008 mà là bản 2001', '8542', '2001'),
    ('khong phai ban 2001 ma la ban 2008', '1106', '2008'),
])
def test_followup_edition_honors_an_explicitly_rejected_year(qa_client, message, expected_id, expected_year):
    lookup = 'Chẩn đoán và bảo dưỡng kỹ thuật ô tô của Ngô Hắc Hùng'
    choices = qa_client.post('/api/chat', json={'message': lookup}).json()
    assert choices['status'] == 'clarify'
    assert {catalog.book_opac_id(book) for book in choices['books']} == {'1106', '8542'}
    payload = {'message': message, 'history': _append_turn([], lookup, choices)}

    response = qa_client.post('/api/chat', json=payload)
    assert response.status_code == 200
    reply = response.json()
    assert (reply['status'], reply['mode']) == ('answered', 'catalog'), reply
    assert [catalog.book_opac_id(book) for book in reply['books']] == [expected_id], reply
    assert reply['books'][0]['year'] == expected_year
    assert 'intItemId=' + expected_id in reply['answer']
    other_id = '1106' if expected_id == '8542' else '8542'
    assert 'intItemId=' + other_id not in reply['answer']
    expected_url = f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={expected_id}'
    assert [source['url'] for source in reply['sources']] == [expected_url]

    stream = qa_client.post('/api/chat/stream', json=payload)
    assert stream.status_code == 200
    done = [json.loads(block[len('event: done\ndata: '):]) for block in stream.text.split('\n\n')
            if block.startswith('event: done\ndata: ')]
    assert len(done) == 1
    for key in ('answer', 'status', 'mode', 'books', 'sources'):
        assert done[0][key] == reply[key]


@pytest.mark.parametrize('message', ['Không phải bản 2008.', 'khong phai ban 2008'])
def test_followup_rejection_alone_does_not_select_the_rejected_year(qa_client, message):
    lookup = 'Chẩn đoán và bảo dưỡng kỹ thuật ô tô của Ngô Hắc Hùng'
    choices = qa_client.post('/api/chat', json={'message': lookup}).json()
    assert choices['status'] == 'clarify'
    reply = qa_client.post('/api/chat', json={
        'message': message, 'history': _append_turn([], lookup, choices),
    }).json()
    if reply['status'] == 'answered':
        assert all(book['year'] != '2008' for book in reply['books']), reply
        assert all('intItemId=1106' not in source['url'] for source in reply['sources']), reply
