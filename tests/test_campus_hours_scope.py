import json
from datetime import date
from pathlib import Path

import pytest
from app.main import create_app
from app.services.knowledge import KnowledgeInput, insert_knowledge
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        pack = Path('data/faq/public-library-2026-11-12.json')
        with client.app.state.db() as db:
            for row in json.loads(pack.read_text(encoding='utf-8')):
                entry = KnowledgeInput.model_validate(row)
                if not db.execute(
                    'SELECT 1 FROM knowledge WHERE question=? AND source_url=?',
                    (entry.question, entry.source_url),
                ).fetchone():
                    insert_knowledge(db, entry)
        yield client


def test_campus_an_khanh_standalone_and_followup_are_in_scope(client, monkeypatch):
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 7))
    standalone = client.post('/api/chat', json={'message': 'vậy còn cơ sở ở An Khánh'}).json()
    assert standalone['status'] == 'answered', standalone
    assert 'ngoài phạm vi' not in standalone['answer'].lower()
    assert 'P003' in standalone['answer'] and 'số 10 đường số 12' in standalone['answer'] and 'An Khánh' in standalone['answer']
    assert '07:30–18:30' in standalone['answer'] and '08:30–16:30' in standalone['answer']
    assert any(s['url'] == 'https://lic.ut.edu.vn/' for s in standalone['sources'])
    assert any('/2024/11/' in s['url'] for s in standalone['sources'])

    history = [{'role': 'user', 'content': 'Thư viện mở cửa lúc mấy giờ hôm nay?'}]
    followup = client.post('/api/chat', json={'message': 'vậy còn cơ sở ở An Khánh', 'history': history}).json()
    assert followup['status'] == 'answered', followup
    assert 'Cơ sở 2' in followup['answer'] and 'P003' in followup['answer'] and '07:30–18:30' in followup['answer']
    assert 'Cơ sở 1' not in followup['answer'] and 'Cơ sở 3' not in followup['answer']


def test_cs2_of_school_location_is_in_scope_with_address_and_hours(client):
    reply = client.post('/api/chat', json={'message': 'cs2 của trường nằm ở đâu'}).json()
    assert reply['status'] == 'answered', reply
    assert 'ngoài phạm vi' not in reply['answer'].lower()
    assert 'P003' in reply['answer'] and 'số 10 đường số 12' in reply['answer'] and 'An Khánh' in reply['answer']
    assert '07:30–18:30' in reply['answer'] and '08:30–16:30' in reply['answer']
    assert any(s['url'] == 'https://lic.ut.edu.vn/' for s in reply['sources'])


@pytest.mark.parametrize('question,expected_tokens', [
    ('cs1 của trường nằm ở đâu', ('Cơ sở 1', 'B301A', 'Võ Oanh', '07:30–18:30')),
    ('cs3 của trường ở đâu?', ('Cơ sở 3', '70 Tô Ký', 'Trung Mỹ Tây', '07:30–18:30')),
    ('cơ sở Võ Oanh nằm ở đâu', ('Cơ sở 1', 'B301A', 'Võ Oanh')),
    ('cơ sở Tô Ký ở đâu', ('Cơ sở 3', '70 Tô Ký')),
    ('Các cơ sở của trường UTH ở đâu?', ('Cơ sở 1', 'Võ Oanh', 'Cơ sở 2', 'An Khánh', 'Cơ sở 3', 'Tô Ký')),
])
def test_other_campus_queries_answer_with_verified_addresses_and_hours(client, question, expected_tokens):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'answered', reply
    assert all(token in reply['answer'] for token in expected_tokens), reply


def test_today_hours_lists_each_campus_separately_with_full_address(client, monkeypatch):
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 7))
    reply = client.post('/api/chat', json={'message': 'Thư viện mở cửa lúc mấy giờ hôm nay?'}).json()
    assert reply['status'] == 'answered', reply
    assert 'lịch chung' not in reply['answer'].lower()
    lines = [line for line in reply['answer'].splitlines() if line.startswith('• Cơ sở ')]
    assert len(lines) == 3, reply
    assert 'B301A' in lines[0] and 'Võ Oanh' in lines[0] and '07:30–18:30' in lines[0]
    assert 'P003' in lines[1] and 'An Khánh' in lines[1] and '07:30–18:30' in lines[1]
    assert '70 Tô Ký' in lines[2] and 'Trung Mỹ Tây' in lines[2] and '07:30–18:30' in lines[2]


def test_campus3_today_5pm_answers_directly_yes_no_with_address(client, monkeypatch):
    # Monday 07/12/2026 -> open until 18:30 -> direct "Có"
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 7))
    open_reply = client.post('/api/chat', json={'message': 'cơ sở 3 hôm nay 5 giờ chiều có mở không'}).json()
    assert open_reply['status'] == 'answered', open_reply
    assert open_reply['answer'].startswith('Có, cơ sở 3 mở cửa lúc 17:00'), open_reply
    assert 'mở cửa đến 18:30' in open_reply['answer']
    assert '70 Tô Ký' in open_reply['answer'] and 'Trung Mỹ Tây' in open_reply['answer']

    # Saturday 12/12/2026 -> closes at 16:30 -> direct "Không"
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 12))
    closed_reply = client.post('/api/chat', json={'message': 'cơ sở 3 hôm nay 5 giờ chiều có mở không'}).json()
    assert closed_reply['status'] == 'answered', closed_reply
    assert closed_reply['answer'].startswith('Không, cơ sở 3 đã đóng cửa lúc 17:00'), closed_reply
    assert '08:30–16:30' in closed_reply['answer'] and '70 Tô Ký' in closed_reply['answer']

    # Sunday 13/12/2026 -> closed all day -> direct "Không"
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 13))
    sunday_reply = client.post('/api/chat', json={'message': 'cơ sở 3 hôm nay 5 giờ chiều có mở không'}).json()
    assert sunday_reply['status'] == 'answered', sunday_reply
    assert sunday_reply['answer'].startswith('Không, cơ sở 3 nghỉ phục vụ'), sunday_reply
    assert '70 Tô Ký' in sunday_reply['answer']


def test_unknown_campus_clarifies_and_general_non_library_stays_out_of_scope(client):
    unknown = client.post('/api/chat', json={'message': 'cs4 của trường nằm ở đâu'}).json()
    assert unknown['status'] == 'clarify', unknown
    assert '3 cơ sở' in unknown['answer']

    for oos in ('Bình Thạnh hôm nay có mưa không?', 'Thủ đô của Pháp là gì?', 'Cơ sở dữ liệu SQL là gì?'):
        reply = client.post('/api/chat', json={'message': oos}).json()
        assert reply['status'] == 'not_found', (oos, reply)
        assert 'ngoài phạm vi' in reply['answer'].lower(), (oos, reply)


def _hours_payload(response, path):
    assert response.status_code == 200, response.text
    if path == '/api/chat':
        return response.json()
    frames = response.text.split('\n\n')
    done = [frame for frame in frames if frame.startswith('event: done\n')]
    assert len(done) == 1
    return json.loads(done[0].split('data: ', 1)[1])


@pytest.mark.parametrize('path', ['/api/chat', '/api/chat/stream'])
@pytest.mark.parametrize('previous,message,campus,reason', [
    ('Thư viện cơ sở 1 có mở cửa ngày 30/4/2027 không?',
     'Không, ý em là 2/9/2027, vẫn cơ sở 3 nhé.', 'Cơ sở 3', 'chưa xác nhận'),
    ('Giờ mở cửa cơ sở 1 lúc 9:30 ngày 30/4/2027 thế nào?',
     'Ý mình là ngày 2027-09-02.', 'Cơ sở 1', 'lúc 09:30'),
])
def test_explicit_holiday_date_correction_keeps_hours_scope(client, path, previous, message, campus, reason):
    response = client.post(path, json={'message': message, 'history': [
        {'role': 'user', 'content': previous},
        {'role': 'assistant', 'content': 'Chưa xác nhận lịch riêng ngày lễ.'},
    ]})
    reply = _hours_payload(response, path)
    assert reply['status'] == 'needs_confirmation', reply
    assert all(fragment in reply['answer'] for fragment in ('02/09/2027', 'Quốc khánh', campus, reason))
    assert '30/04/2027' not in reply['answer'] and not reply['books']
    assert [line.split(':', 1)[0] for line in reply['answer'].splitlines() if line.startswith('• Cơ sở')] == [f'• {campus}']
    assert any('vanban.chinhphu.vn' in ref['url'] for ref in reply['sources'])


@pytest.mark.parametrize('path', ['/api/chat', '/api/chat/stream'])
@pytest.mark.parametrize('previous,message', [
    (None, 'Ý em là ngày 02/09/2027, vẫn cơ sở 3 nhé.'),
    ('Em cần ấn bản khác của cuốn giáo trình lập trình Python.',
     'Ý em là ngày 02/09/2027, vẫn cơ sở 3 nhé.'),
    ('Thư viện số UTH có mở cửa ngày 30/4/2027 không?',
     'Ý em là ngày 02/09/2027, vẫn cơ sở 3 nhé.'),
    ('Thư viện cơ sở 1 có mở cửa ngày 30/4/2027 không?',
     'Ý em là ngày 03/09/2027, vẫn cơ sở 3 nhé.'),
])
def test_explicit_holiday_date_correction_does_not_hijack_other_contexts(client, path, previous, message):
    history = [{'role': 'user', 'content': previous}] if previous else []
    reply = _hours_payload(client.post(path, json={'message': message, 'history': history}), path)
    assert 'Quốc khánh' not in reply['answer'] and 'Ngày Chiến thắng' not in reply['answer']
    assert not any('vanban.chinhphu.vn' in ref['url'] for ref in reply['sources'])


def test_short_still_open_questions_ask_about_the_library(client, monkeypatch):
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 21))
    for question in ('17h còn mở không?', '17:00 còn mở không', '5h chiều còn mở không', '5h chieu con mo ko'):
        reply = client.post('/api/chat', json={'message': question}).json()
        assert reply['status'] == 'answered' and 'lúc 17:00' in reply['answer'], (question, reply['answer'])
        assert 'Có, mở cửa đến 18:30' in reply['answer'] and reply['sources'], (question, reply['answer'])
    for question, day in (('chủ nhật mở không', 'Chủ nhật'), ('thứ 7 còn mở không', 'Thứ Bảy'), ('mai mở không', 'Thứ Ba 22/12/2026')):
        reply = client.post('/api/chat', json={'message': question}).json()
        assert reply['status'] == 'answered' and day in reply['answer'], (question, reply['answer'])


def test_still_open_rewrite_leaves_other_questions_alone():
    from app.services.retrieval import expand_library_terms

    for question in ('Cuốn này còn mở bán không', 'Phòng gym mở không', 'Mở tài khoản không được', 'Link không mở được', 'Kho mở là gì'):
        assert 'mở cửa' not in expand_library_terms(question).lower(), question

def test_campus_and_day_after_short_followup(client):
    turns = []
    for question, expected in (
        ('thư viện cơ sở 1 làm việc khung giờ nào ạ', 'B301A'),
        ('còn cs 2 thì s ạ', 'P003'),
        ('thế bên cơ sở 3 ngày t7', '08:30–16:30'),
    ):
        reply = client.post('/api/chat', json={'message': question, 'history': turns}).json()
        assert expected in reply['answer'] and reply['sources'], reply
        turns.extend([{'role': 'user', 'content': question}, {'role': 'assistant', 'content': reply['answer'], 'summary': reply['summary']}])
    assert 'cơ sở 3' in reply['answer'] and 'Thứ Bảy' in reply['answer']


@pytest.mark.parametrize(('question', 'expected'), [
    ('lich lam viec co so 1 voi 3', ('B301A', 'Tô Ký')),
    ('cho e xin opening hours cs 2 với', ('P003', '07:30')),
    ('cn thư viện uth có cho vô ngồi học ko', ('Chủ nhật', 'nghỉ phục vụ')),
    ('mai bên cs3 có mở buổi sáng khum', ('Tô Ký', 'Thứ Ba')),
    ('hôm nay 18h qua cs2 còn kịp ko', ('Có, cơ sở 2 mở cửa lúc 18:00', '18:30')),
    ('cs2 mở lúc nào và mượn sách cần gì', ('P003', 'thẻ bạn đọc')),
    ('mượn tối đa mấy cuốn với trong bao lâu vậy ạ', ('5 cuốn', '14 ngày')),
])
def test_colloquial_hours_and_combined_requests(client, monkeypatch, question, expected):
    monkeypatch.setattr('app.services.opening_hours.today', lambda: date(2026, 12, 7))
    reply = client.post('/api/chat', json={'message': question}).json()
    assert all(term in reply['answer'] for term in expected), reply['answer']
    assert reply['sources']
