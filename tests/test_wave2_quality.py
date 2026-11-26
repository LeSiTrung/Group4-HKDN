"""Wave 2 regression tests for English-title FTS5 lookup, multi-turn hours, grounded quality, and static checks."""
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.database.connection import Store
from app.main import create_app
from app.services import catalog, llm_service
from app.services.catalog import BookInput, save_book
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from scripts.benchmark_load import loopback_url


def _add_book(db_factory, title, **changes):
    with db_factory() as db:
        count = db.execute('SELECT COUNT(*) FROM books').fetchone()[0]
        return save_book(
            db,
            BookInput(
                title=title,
                author=changes.pop('author', 'Miroslav Kubat'),
                year=changes.pop('year', '2021'),
                kind=changes.pop('kind', 'digital'),
                subjects=changes.pop('subjects', 'Machine Learning; Computer Science'),
                description=changes.pop('description', ''),
                source_url=changes.pop('source_url', f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={9000 + count}'),
                checked_at=today(),
                published=changes.pop('published', True),
            ),
        )


def test_english_title_with_articles_and_introduction_matches_exact_record_without_vietnamese_synonym_noise(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        ml_book = _add_book(
            client.app.state.db,
            'An Introduction to Machine Learning',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=15962',
        )
        # Unrelated Vietnamese mechanical/automotive books containing separate words "an", "to", "hoc", "may".
        _add_book(
            client.app.state.db,
            'Giáo trình hướng dẫn đồ án công nghệ chế tạo máy',
            author='Nguyễn Văn Mẫu',
            kind='books',
            subjects='Cơ khí ô tô; Môn học cơ bản',
            description='Tài liệu môn học đồ án chế tạo máy ô tô cho sinh viên đại học.',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5377',
        )
        _add_book(
            client.app.state.db,
            'An introduction to GMDSS',
            author='Author B',
            subjects='Hàng hải; Đại học',
            description='Tài liệu máy thông tin hàng hải cho sinh viên đại học.',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5827',
        )

        # Direct chat search resolves exact OPAC English title without recommendation hijack or mechanical pollution.
        reply = client.post('/api/chat', json={'message': 'Tìm sách An Introduction to Machine Learning'}).json()
        assert reply['status'] == 'answered' and reply['mode'] == 'catalog', reply
        assert [b['id'] for b in reply['books']] == [ml_book['id']], reply
        assert reply['sources'][0]['url'] == 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=15962'

        # Even explicit recommendation phrasing does not pull unrelated Vietnamese "đồ án ... chế tạo máy" hits.
        rec = client.post('/api/chat', json={'message': 'Gợi ý sách An Introduction to Machine Learning'}).json()
        assert rec['status'] == 'answered', rec
        assert [b['id'] for b in rec['books']] == [ml_book['id']], rec


def test_english_article_relaxation_recovers_title_while_preserving_oov_and_vietnamese_precision(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    store = Store(tmp_path / 'english-relax.sqlite3')
    target = _add_book(store.connect, 'Python Algorithms Handbook', subjects='Computer Science')
    vn_book = _add_book(store.connect, 'Đồ án ô tô cơ bản', subjects='Cơ khí ô tô')
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))

    # Extra English articles/prepositions ("an", "the", "of", "to") relax cleanly to exact content words.
    found = catalog.search_books(state, 'The Handbook of Python Algorithms')
    assert [b['id'] for b in found] == [target['id']]

    # OOV / gibberish with English prepositions still returns empty list.
    assert catalog.search_books(state, 'The quuxzzvector of zzzyyintegration') == []
    assert catalog.search_books(state, 'Python practical exercises') == []

    # Vietnamese accented words ("án", "tô") remain untouched and searchable.
    vn_found = catalog.search_books(state, 'Đồ án ô tô')
    assert [b['id'] for b in vn_found] == [vn_book['id']]


def test_bilingual_synonym_requires_contiguous_target_phrase(tmp_path, monkeypatch):
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    store = Store(tmp_path / 'bilingual-phrase.sqlite3')
    real_vn_ml = _add_book(store.connect, 'Giáo trình học máy ứng dụng', subjects='Trí tuệ nhân tạo')
    _add_book(
        store.connect,
        'Đồ án môn học chế tạo máy',
        subjects='Cơ khí',
        description='Tài liệu đại học về chế tạo máy.',
    )
    state = SimpleNamespace(db=store.connect, settings=SimpleNamespace(testing=True))

    found = catalog.search_books(state, 'Machine Learning')
    assert [b['id'] for b in found] == [real_vn_ml['id']]


@pytest.mark.parametrize('followup', [
    'Còn cơ sở 2 thứ Bảy thì sao?',
    'Còn thứ Bảy cơ sở 2 thì sao?',
    'Còn thứ Bảy ở cơ sở 2 thì sao?',
    'Còn An Khánh thứ Bảy thì sao?',
])
def test_multiturn_hours_campus_and_day_switch_answers_safely(tmp_path, monkeypatch, followup):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        day = today().isoformat()
        # Verified schedule on campus 1 today must NOT leak into campus 2 Saturday follow-up.
        with client.app.state.db() as db:
            db.execute(
                'INSERT INTO schedules(branch,weekday,opens,closes,valid_from,valid_until,verified_by,source_url,source_title,checked_at) '
                'VALUES (?,?,?,?,?,?,?,?,?,?)',
                ('1', today().weekday(), '08:00', '17:00', day, day, 'Synthetic operator', 'https://lic.ut.edu.vn/today-c1', 'Today C1', day),
            )
        history = [{'role': 'user', 'content': 'Giờ mở cửa hôm nay cơ sở 1'}]
        reply = client.post('/api/chat', json={'message': followup, 'history': history}).json()
        assert reply['status'] == 'answered' and reply['mode'] == 'faq', reply
        assert not reply['books']
        assert 'cơ sở 2' in reply['answer'].lower() and '08:30–16:30' in reply['answer'], reply
        assert '08:00' not in reply['answer'] and 'cơ sở 1' not in reply['answer'].lower(), reply
        assert any('2024/11/' in s['url'] for s in reply['sources']), reply

        # Subsequent day-only follow-up keeps campus 2 from the combined switch turn.
        history.extend([
            {'role': 'user', 'content': followup},
            {'role': 'assistant', 'content': reply['answer']},
        ])
        next_reply = client.post('/api/chat', json={'message': 'Còn Chủ nhật?', 'history': history}).json()
        assert next_reply['status'] == 'answered' and 'cơ sở 2' in next_reply['answer'].lower(), next_reply
        assert 'nghỉ phục vụ' in next_reply['answer'].lower(), next_reply


@pytest.mark.parametrize('history,followup', [
    ([], 'Còn cơ sở 2 thứ Bảy thì sao?'),
    ([{'role': 'user', 'content': 'Giờ mở cửa hôm nay cơ sở 1'}, {'role': 'user', 'content': 'Tìm sách Python'}],
     'Còn cơ sở 2 thứ Bảy thì sao?'),
    ([{'role': 'user', 'content': 'Giờ mở cửa hôm nay cơ sở 1'}], 'Còn cơ sở 12 thứ Bảy thì sao?'),
])
def test_multiturn_hours_campus_day_switch_keeps_safety_boundaries(tmp_path, monkeypatch, history, followup):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        reply = client.post('/api/chat', json={'message': followup, 'history': history}).json()
        assert reply['status'] in ('clarify', 'not_found'), reply
        assert not reply['books']
        assert not any('2024/11/' in s['url'] for s in reply['sources']), reply


def test_metadata_deduplicates_format_and_separates_abstract_from_opac_boilerplate(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        _add_book(
            client.app.state.db,
            'Giáo trình lập trình python',
            author='Trần Đăng Hưng (chủ biên); Đặng Thành Trung',
            year='2024',
            kind='books',
            subjects='Tiếng Việt; Python',
            description='Thông tin xuất bản: Hà Nội : ĐH Sư phạm, 2024\nDạng tài liệu: Sách truyền thống\nChỉ số Phân loại thập phân Dewey: 005.133',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=26521',
        )
        _add_book(
            client.app.state.db,
            'Nghiên cứu logistics bền vững tỉnh Đắk Lắk',
            author='Hồ Văn Lời',
            year='2025',
            kind='digital',
            subjects='Logistics bền vững; Đắk Lắk',
            description='Bài báo xây dựng mô hình dự báo nhu cầu vận tải và đề xuất giải pháp logistics bền vững.',
            source_url='https://thuvienso.ut.edu.vn/items/19d2bcac-32de-4298-a915-beb02299ea61',
        )

        # Format attribute must not be repeated twice in the answer sentence.
        fmt = client.post('/api/chat', json={
            'message': 'Tìm cho em cuốn giáo trình Python tiếng Việt có Trần Đăng Hưng chủ biên. '
                       'Bản ghi thư viện ghi tên tài liệu, những người tham gia và năm nào? Đây là sách giấy hay tài liệu số?'
        }).json()
        assert fmt['status'] == 'answered', fmt
        assert fmt['answer'].count('là sách giấy') == 1, fmt

        # Boilerplate-only OPAC description is not presented as a content summary.
        boilerplate = client.post('/api/chat', json={'message': 'Tóm tắt sách “Giáo trình lập trình python”'}).json()
        assert boilerplate['status'] == 'needs_confirmation', boilerplate
        assert 'chưa xác nhận tóm tắt nội dung' in boilerplate['answer'], boilerplate
        assert 'Đây là phần mô tả trong biểu ghi' not in boilerplate['answer'], boilerplate

        # Real description abstract is shown with unverified-full-text notice without contradictory missing-summary line.
        abstract = client.post('/api/chat', json={'message': 'Tóm tắt tài liệu “Nghiên cứu logistics bền vững tỉnh Đắk Lắk”'}).json()
        assert abstract['status'] == 'needs_confirmation', abstract
        assert 'dự báo nhu cầu vận tải' in abstract['answer'], abstract
        assert 'Đây là phần mô tả trong biểu ghi. Mình chưa kiểm chứng toàn văn.' in abstract['answer'], abstract
        assert 'chưa xác nhận tóm tắt nội dung' not in abstract['answer'], abstract


def test_named_resource_access_and_multipart_faq_synthesis(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            insert_knowledge(db, KnowledgeInput(
                title='Hướng dẫn truy cập ProQuest theo thông báo công khai',
                question='Vì sao tôi có thể cần dùng mạng của trường để truy cập ProQuest?',
                answer='Thông báo ngày 06/09/2022 hướng dẫn dùng mạng nội bộ trường để truy cập ProQuest Central; chưa xác nhận truy cập từ xa hiện nay.',
                keywords=['proquest', 'mạng nội bộ', 'ngoài trường'],
                category='resources',
                source_title='LIC ProQuest',
                source_url='https://lic.ut.edu.vn/thong-bao-ve-viec-khai-thac-cac-co-so-du-lieu/',
                checked_at=today(),
                status='needs_confirmation',
                published=True,
            ))
            insert_knowledge(db, KnowledgeInput(
                title='Danh mục hướng dẫn cơ sở dữ liệu',
                question='Tìm hướng dẫn sử dụng từng cơ sở dữ liệu thư viện ở đâu?',
                answer='Trang Hướng dẫn tập hợp tài liệu cho ProQuest Central và STINET. Việc có hướng dẫn không đồng nghĩa tài khoản được tải mọi tài liệu.',
                keywords=['hướng dẫn cơ sở dữ liệu', 'stinet', 'proquest'],
                category='resources',
                source_title='LIC Guides',
                source_url='https://lic.ut.edu.vn/dich-vu-thu-vien/huong-dan-su-dung-tai-nguyen-thu-vien/',
                checked_at=today(),
                status='reviewed_public',
                published=True,
            ))
            insert_knowledge(db, KnowledgeInput(
                title='Sử dụng phòng đọc',
                question='Cần làm gì khi sử dụng phòng đọc của thư viện?',
                answer='Xuất trình thẻ sinh viên; được mang laptop và tập vở vào phòng đọc. Không tự mang tài liệu ra khỏi phòng đọc.',
                keywords=['phòng đọc', 'đọc tại chỗ'],
                category='reading_room',
                source_title='LIC Reading Room',
                source_url='https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-phong-doc/',
                checked_at=today(),
                status='reviewed_public',
                published=True,
            ))
            insert_knowledge(db, KnowledgeInput(
                title='Các bước làm thủ tục mượn tại quầy',
                question='Làm thủ tục mượn tài liệu tại quầy như thế nào?',
                answer='Mang sách ra quầy thủ thư làm thủ tục ghi mượn và kiểm tra tình trạng sách trước khi nhận.',
                keywords=['thủ tục mượn', 'quầy thủ thư'],
                category='borrowing_guide',
                source_title='LIC Borrowing',
                source_url='https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/',
                checked_at=today(),
                status='reviewed_public',
                published=True,
            ))

        # Long conversational ProQuest remote-access question recovers both the notice and the guide with needs_confirmation.
        proquest = client.post('/api/chat', json={
            'message': 'Ở trường em vào được ProQuest, về nhà lại không vào được. '
                       'Có phải lúc nào cũng dùng tài khoản trường là tải hết được không? '
                       'Cho em cách xử lý dựa trên hướng dẫn thư viện.'
        }).json()
        assert proquest['status'] == 'needs_confirmation', proquest
        assert 'mạng nội bộ' in proquest['answer'] and 'tải mọi tài liệu' in proquest['answer'], proquest
        assert {s['url'] for s in proquest['sources']} == {
            'https://lic.ut.edu.vn/thong-bao-ve-viec-khai-thac-cac-co-so-du-lieu/',
            'https://lic.ut.edu.vn/dich-vu-thu-vien/huong-dan-su-dung-tai-nguyen-thu-vien/',
        }

        # Multi-part reading-room + take-home borrowing question returns both reviewed guides.
        combo = client.post('/api/chat', json={
            'message': 'Em lần đầu vào phòng đọc, có mang laptop với vở theo được không? '
                       'Nếu tìm được sách trên kệ rồi muốn đem về thì em phải làm những gì?'
        }).json()
        assert combo['status'] == 'answered', combo
        assert 'laptop' in combo['answer'] and 'quầy thủ thư' in combo['answer'], combo
        assert {s['url'] for s in combo['sources']} == {
            'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-phong-doc/',
            'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/',
        }


def test_llm_multipart_prompt_preserves_contract_and_grounding(monkeypatch):
    llm_service.clear_cache()
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    captured = []

    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={'message': {'content': json.dumps({'answer': '1,2'})}})

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    rows = [
        {'id': 10, 'answer': 'Xuất trình thẻ sinh viên để dùng máy tính. Báo thủ thư khi máy hỏng.'},
    ]
    out = llm_service.generate_answer('Dùng máy tính cần thẻ gì và máy hỏng báo ai?', rows)
    assert out == {
        'answer': 'Xuất trình thẻ sinh viên để dùng máy tính.\n\nBáo thủ thư khi máy hỏng.',
        'source_ids': [10],
    }
    sys_msg = captured[0]['messages'][0]['content']
    user_msg = captured[0]['messages'][-1]['content']
    assert 'nhiều ý' in sys_msg and '<verified_library_evidence>' in sys_msg
    assert user_msg.startswith('Câu hỏi: Dùng máy tính cần thẻ gì và máy hỏng báo ai?\nBằng chứng tham khảo:\n<verified_library_evidence>\n')


def test_benchmark_loopback_url_validates_ports():
    assert loopback_url('http://127.0.0.1:8000/') == 'http://127.0.0.1:8000'
    for bad in ('http://127.0.0.1:0', 'http://127.0.0.1:99999', 'http://127.0.0.1:abc'):
        with pytest.raises(ValueError):
            loopback_url(bad)
