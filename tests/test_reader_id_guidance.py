"""Reader credential guidance grounded only in public UTH documents."""
import json

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

STUDENT_CARD = 'https://daotao.ut.edu.vn/huong-dan-su-dung-the-sinh-vien-dien-tu-uth/'
LOAN_RULE = 'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/'
QUICK_HELP = 'https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/'
SUPPORT = 'https://support.ut.edu.vn/'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as session:
        yield session


@pytest.mark.parametrize('question', [
    'Em quên thẻ sinh viên. Mượn sách ở thư viện UTH thì dùng VNeID hay thẻ sinh viên điện tử trên app UTH?',
    'Em chi co CCCD tren VN eID, ra quay thu thu muon tai lieu thi co chap nhan khong?',
    'Khi vào phòng đọc UTH thì xuất trình VNeID thay thẻ được không ạ?',
    'Em không đăng nhập được app UTH, dùng VNeID để vào thư viện được không?',
])
def test_vneid_and_uth_card_are_not_treated_as_interchangeable(client, question):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(text in reply['answer'] for text in ('VNeID', 'chưa tìm thấy', 'đại học chính quy', 'trực tiếp', SUPPORT))
    assert 'VNeID không được chấp nhận' not in reply['answer']
    assert {source['url'] for source in reply['sources']} == {STUDENT_CARD, LOAN_RULE, QUICK_HELP}
    assert reply['mode'] == 'faq' and not reply['books']


@pytest.mark.parametrize('question,status,expected', [
    ('Em có thể xuất trình thẻ sinh viên điện tử trên ứng dụng UTH khi vào thư viện không?',
     'answered', ('đại học chính quy', 'trực tiếp')),
    ('Dùng thẻ sinh viên điện tử trên app UTH để thay thẻ cứng được không?',
     'answered', ('đại học chính quy', 'trực tiếp')),
    ('Ảnh chụp thẻ sinh viên điện tử trên app UTH có dùng để vào thư viện được không?',
     'needs_confirmation', ('ảnh chụp', 'trực tiếp')),
    ('Em là học viên cao học, dùng thẻ sinh viên điện tử trong app UTH vào thư viện được không?',
     'needs_confirmation', ('đại học chính quy', 'không nêu')),
])
def test_app_card_guidance_preserves_who_it_applies_to_and_how_to_show_it(client, question, status, expected):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == status, reply
    assert all(fragment in reply['answer'] for fragment in expected), reply
    assert STUDENT_CARD in {ref['url'] for ref in reply['sources']}, reply
    if status == 'needs_confirmation':
        assert SUPPORT in reply['answer']
    assert not reply['books']


@pytest.mark.parametrize('signed_in', [False, True])
def test_confirmation_where_followup_keeps_the_card_topic_over_json_and_sse(client, signed_in):
    question = 'Dùng VNeID thay thẻ sinh viên để vào thư viện UTH được không?'
    if signed_in:
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': 'card-context@example.test', 'password': 'test-only-reader-pass',
        }).status_code == 201
    initial = client.post('/api/chat', json={'message': question})
    assert initial.status_code == 200
    first = initial.json()
    payload = {'message': 'Vậy hỏi ở đâu để xác nhận trước khi đi?'}
    if signed_in:
        payload['conversation_id'] = first['conversation_id']
    else:
        payload['history'] = [
            {'role': 'user', 'content': question},
            {'role': 'assistant', 'content': first['answer']},
        ]
    response = client.post('/api/chat/stream', json=payload)
    assert response.status_code == 200
    done = next(frame for frame in response.text.split('\n\n') if frame.startswith('event: done'))
    reply = json.loads(done.split('data: ', 1)[1])
    assert reply['status'] == 'needs_confirmation', reply
    assert all(fragment in reply['answer'] for fragment in ('VNeID', SUPPORT, 'quầy'))
    assert QUICK_HELP in {source['url'] for source in reply['sources']}
    assert not reply['books']


@pytest.mark.parametrize('followup,status,expected', [
    ('Còn VNeID thì sao?', 'needs_confirmation', ('VNeID', 'chưa tìm thấy')),
    ('Vậy hỏi ở đâu để xác nhận?', 'answered', (SUPPORT, 'Trang cá nhân GV/Sinh viên')),
])
def test_uth_card_followup_can_check_an_alternative_or_get_help(client, followup, status, expected):
    previous = 'Em xuất trình thẻ sinh viên điện tử trên app UTH vào thư viện được không?'
    payload = {'message': followup, 'history': [
        {'role': 'user', 'content': previous},
        {'role': 'assistant', 'content': 'Hướng dẫn thẻ sinh viên điện tử UTH.'},
    ]}
    reply = client.post('/api/chat', json=payload).json()
    assert reply['status'] == status, reply
    assert all(text in reply['answer'] for text in expected), reply


@pytest.mark.parametrize('question', [
    'VNeID là gì?',
    'Dùng VNeID để đăng nhập thư viện số UTH được không?',
    'Dùng VNeID để đăng nhập vào tài khoản thư viện UTH được không?',
    'Tìm sách về VNeID và chuyển đổi số.',
    'Tìm giúp em cuốn sách về thẻ sinh viên điện tử UTH và cách dùng ở thư viện.',
    'Em dùng VNeID mượn sách ở thư viện Bách Khoa được không?',
    'Tôi quên thẻ sinh viên thì làm sao?',
    'Vậy hỏi ở đâu để xác nhận trước khi đi?',
])
def test_other_topics_are_not_given_uth_card_policy(client, question):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert STUDENT_CARD not in {source['url'] for source in reply['sources']}


_CARD_START = 'Em xuất trình thẻ sinh viên điện tử trên app UTH vào thư viện được không?'


@pytest.mark.parametrize('signed_in', [False, True])
@pytest.mark.parametrize('followup,caveat', [
    ('Nếu em chỉ có ảnh chụp màn hình thì sao?', 'không xác nhận ảnh chụp'),
    ('Còn học viên cao học thì có dùng được không?', 'không nêu áp dụng cho nhóm bạn hỏi'),
])
def test_short_app_card_limitation_keeps_scope_and_sources(client, signed_in, followup, caveat):
    if signed_in:
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': 'card-limits@example.test', 'password': 'test-only-reader-pass',
        }).status_code == 201
    first = client.post('/api/chat', json={'message': _CARD_START}).json()
    assert first['status'] == 'answered', first
    payload = {'message': followup}
    if signed_in:
        payload['conversation_id'] = first['conversation_id']
        response = client.post('/api/chat/stream', json=payload)
        assert response.status_code == 200
        done = next(frame for frame in response.text.split('\n\n') if frame.startswith('event: done'))
        reply = json.loads(done.split('data: ', 1)[1])
    else:
        payload['history'] = [
            {'role': 'user', 'content': _CARD_START},
            {'role': 'assistant', 'content': first['answer']},
        ]
        reply = client.post('/api/chat', json=payload).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(fragment in reply['answer'] for fragment in (caveat, 'đại học chính quy', 'trực tiếp', SUPPORT)), reply
    assert {source['url'] for source in reply['sources']} == {STUDENT_CARD, QUICK_HELP}
    assert not reply['books']


@pytest.mark.parametrize('previous', [
    None,
    'Thư viện có mở cửa vào thứ Bảy không?',
    'Dùng VNeID thay thẻ sinh viên để vào thư viện UTH được không?',
])
def test_short_app_card_limitation_without_current_card_context_does_not_cite_policy(client, previous):
    history = [] if previous is None else [
        {'role': 'user', 'content': _CARD_START},
        {'role': 'assistant', 'content': 'Hướng dẫn thẻ sinh viên điện tử UTH.'},
        {'role': 'user', 'content': previous},
        {'role': 'assistant', 'content': 'Câu trả lời ở lượt trước.'},
    ]
    reply = client.post('/api/chat', json={
        'message': 'Nếu em chỉ có ảnh chụp màn hình thì sao?', 'history': history,
    }).json()
    assert STUDENT_CARD not in {ref['url'] for ref in reply['sources']}
    assert 'không xác nhận ảnh chụp' not in reply['answer']


def test_next_unrelated_turn_does_not_revive_earlier_card_question(client):
    history = [
        {'role': 'user', 'content': 'Dùng VNeID thay thẻ sinh viên để vào thư viện UTH được không?'},
        {'role': 'assistant', 'content': 'Câu trả lời thử.'},
        {'role': 'user', 'content': 'Thư viện có mở cửa vào thứ Bảy không?'},
    ]
    result = client.post('/api/chat', json={'message': 'Vậy hỏi ở đâu để xác nhận?', 'history': history}).json()
    assert STUDENT_CARD not in {source['url'] for source in result['sources']}
    assert 'VNeID' not in result['answer']

@pytest.mark.parametrize('signed_in', [False, True])
def test_only_requested_vneid_answer_ignores_explicitly_excluded_hours(client, monkeypatch, signed_in):
    from app.services import assistant

    used_faq = []
    original = assistant.published_rows

    def track_published(*args, **kwargs):
        used_faq.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(assistant, 'published_rows', track_published)
    question = ('Em không hỏi giờ mở cửa, chỉ muốn hỏi dùng VNeID '
                'thay thẻ sinh viên để vào thư viện UTH được không?')
    if signed_in:
        assert client.post('/api/auth/register', json={
            'name': 'Fixture Reader', 'email': 'exclusive-card@example.test', 'password': 'test-only-reader-pass',
        }).status_code == 201
        response = client.post('/api/chat/stream', json={'message': question})
        done = next(frame for frame in response.text.split('\n\n') if frame.startswith('event: done'))
        reply = json.loads(done.split('data: ', 1)[1])
    else:
        reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(text in reply['answer'] for text in ('VNeID', 'chưa tìm thấy', SUPPORT)), reply
    assert {ref['url'] for ref in reply['sources']} == {STUDENT_CARD, LOAN_RULE, QUICK_HELP}
    assert '18:30' not in reply['answer'] and not reply['books'] and not used_faq
    if signed_in:
        history = client.get(f"/api/conversations/{reply['conversation_id']}").json()
        assert history['messages'][0]['content'] == question
        with client.app.state.db() as db:
            stored = db.execute('SELECT summary FROM conversation_summaries WHERE conversation_id=?',
                                (reply['conversation_id'],)).fetchone()[0]
            assert json.loads(stored)['active'] != 'hours'
    else:
        assert reply['summary']['active'] != 'hours'


def test_only_requested_public_holiday_keeps_its_evidence_and_no_vneid_policy(client):
    reply = client.post('/api/chat', json={
        'message': 'Mình không hỏi về VNeID mà chỉ hỏi thư viện Tô Ký có mở cửa 01/01/2027 lúc 9 giờ không?',
    }).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(text in reply['answer'] for text in ('01/01/2027', 'Tết Dương lịch', 'Cơ sở 3', '09:00')), reply
    assert 'VNeID' not in reply['answer']
    assert {ref['url'] for ref in reply['sources']} == {
        'https://vanban.chinhphu.vn/?docid=198540&lang=vi&pageid=27160',
        'https://lic.ut.edu.vn/thu-vien-dien-tu/',
        'https://lic.ut.edu.vn/lien-he/',
    }


def test_only_requested_uth_app_card_does_not_treat_vneid_as_asked(client):
    reply = client.post('/api/chat', json={
        'message': 'Em không hỏi VNeID; em chỉ muốn biết thẻ sinh viên điện tử trên app UTH '
                   'có dùng để vào thư viện không?',
    }).json()
    assert reply['status'] == 'answered', reply
    assert all(text in reply['answer'] for text in ('đại học chính quy', 'trực tiếp')), reply
    assert 'VNeID' not in reply['answer']
    assert {ref['url'] for ref in reply['sources']} == {STUDENT_CARD}


def test_not_having_vneid_is_not_an_explicit_topic_exclusion(client):
    reply = client.post('/api/chat', json={
        'message': 'Em không có VNeID trên máy. Quầy thư viện UTH có nhận VNeID thay thẻ sinh viên không?',
    }).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert 'VNeID' in reply['answer']
    assert {ref['url'] for ref in reply['sources']} == {STUDENT_CARD, LOAN_RULE, QUICK_HELP}

@pytest.mark.parametrize("signed_in", [False, True])
def test_contact_after_selecting_vneid_keeps_only_requested_context(client, signed_in):
    question = "Em không hỏi giờ mở cửa, chỉ hỏi dùng VNeID thay thẻ vào thư viện UTH được không?"
    if signed_in:
        assert client.post("/api/auth/register", json={
            "name": "Fixture", "email": "selected@example.test", "password": "test-only-reader-pass",
        }).status_code == 201
    first = client.post("/api/chat", json={"message": question}).json()
    followup = {"message": "Vậy hỏi ở đâu để xác nhận?"}
    if signed_in:
        followup["conversation_id"] = first["conversation_id"]
    else:
        followup["history"] = [
            {"role": "user", "content": question},
            {"role": "assistant", "content": first["answer"]},
        ]
    response = client.post("/api/chat/stream", json=followup)
    frame = next(f for f in response.text.split("\n\n") if f.startswith("event: done"))
    reply = json.loads(frame.split("data: ", 1)[1])
    assert reply["status"] == "needs_confirmation", reply
    assert SUPPORT in reply["answer"] and "VNeID" in reply["answer"]
    assert {s["url"] for s in reply["sources"]} == {LOAN_RULE, QUICK_HELP}


def test_contact_after_selecting_hours_does_not_revive_excluded_card(client):
    question = "Không hỏi VNeID, chỉ hỏi thư viện Tô Ký có mở cửa ngày 01/01/2027 không?"
    reply = client.post("/api/chat", json={
        "message": "Vậy hỏi ở đâu để xác nhận?",
        "history": [{"role": "user", "content": question}],
    }).json()
    assert "VNeID" not in reply["answer"]
