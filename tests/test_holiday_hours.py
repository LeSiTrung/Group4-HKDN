"""Holiday hours must not inherit ordinary weekday opening windows."""
import json
from datetime import date

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

HOLIDAY_POLICY = 'https://lic.ut.edu.vn/thu-vien-dien-tu/'
HOLIDAY_CALENDAR = 'https://vanban.chinhphu.vn/?docid=198540&lang=vi&pageid=27160'
CONTACT = 'https://lic.ut.edu.vn/lien-he/'
NOTICE = 'https://example.test/synthetic-holiday-notice/'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setattr('app.services.assistant.today', lambda: date(2026, 12, 31))
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as session:
        yield session


@pytest.mark.parametrize('question,day,name,campuses', [
    ('Trưa thứ Sáu 01/01/2027 lúc 12:30, thư viện cơ sở 1 và 3 có mở cửa không?',
     '01/01/2027', 'Tết Dương lịch', ('Cơ sở 1', 'Cơ sở 3')),
    ('Dịp lễ 30/4, thư viện cơ sở 3 còn phục vụ buổi trưa không?',
     '30/04', 'Ngày Chiến thắng', ('Cơ sở 3',)),
    ('Thu vien An Khanh co mo cua luc 9 gio ngay 30 thang 4 nam 2027 khong?',
     '30/04/2027', 'Ngày Chiến thắng', ('Cơ sở 2',)),
    ('Ngày mai thư viện Tô Ký có mở cửa lúc 9 giờ không?',
     '01/01/2027', 'Tết Dương lịch', ('Cơ sở 3',)),
    ('Thư viện UTH có mở cửa ngày 2/9 không?',
     '02/09', 'Quốc khánh', ('Cơ sở 1', 'Cơ sở 2', 'Cơ sở 3')),
])
def test_fixed_holiday_uses_public_policy_without_inventing_day_specific_hours(client, question, day, name, campuses):
    reply = client.post('/api/chat', json={'message': question}).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(label in reply['answer'] for label in (day, name, *campuses, 'chưa xác nhận')), reply
    assert '07:30–18:30' not in reply['answer'] and 'chưa ghi rõ giờ nghỉ trưa' not in reply['answer']
    assert {ref['url'] for ref in reply['sources']} == {HOLIDAY_CALENDAR, HOLIDAY_POLICY, CONTACT}
    assert not reply['books']


def schedule(client, branch, since, until, *, closed=False):
    day = date(2027, 1, 1)
    with client.app.state.db() as db:
        db.execute(
            'INSERT INTO schedules(branch,weekday,opens,closes,valid_from,valid_until,note,verified_by,'
            'source_url,source_title,checked_at,closed) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            (branch, day.weekday(), '08:00', '14:00', since, until, 'Lịch kiểm thử',
             'Fixture', NOTICE, 'Thử nghiệm lịch riêng', '2026-12-31', closed),
        )


@pytest.mark.parametrize('ask_two', [False, True])
def test_date_specific_notice_overrides_holiday_rule_only_at_named_campus(client, ask_two):
    schedule(client, '1', '2027-01-01', '2027-01-01')
    schedule(client, '3', '2026-12-01', '2027-01-31')  # regular Friday schedule, not a holiday notice
    where = 'cơ sở 1 và 3' if ask_two else 'cơ sở 1'
    question = f'Tết Dương lịch 01/01/2027, thư viện {where} có mở cửa lúc 12:30 không?'
    response = client.post('/api/chat/stream', json={'message': question})
    assert response.status_code == 200
    done = next(frame for frame in response.text.split('\n\n') if frame.startswith('event: done'))
    reply = json.loads(done.split('data: ', 1)[1])
    assert reply['status'] == ('needs_confirmation' if ask_two else 'answered'), reply
    assert '08:00–14:00' in reply['answer'] and 'trong khung giờ phục vụ' in reply['answer']
    if ask_two:
        assert 'Cơ sở 3: chưa xác nhận' in reply['answer']
    assert NOTICE in {source['url'] for source in reply['sources']}


def test_conflicting_verified_day_notices_do_not_pick_a_definite_answer(client):
    schedule(client, '3', '2027-01-01', '2027-01-01')
    schedule(client, '3', '2027-01-01', '2027-01-01', closed=True)
    reply = client.post('/api/chat', json={
        'message': 'Ngày 01/01/2027 thư viện Tô Ký có mở cửa lúc 12:30 không?',
    }).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert 'chưa thống nhất' in reply['answer'], reply
    assert NOTICE in {source['url'] for source in reply['sources']}


def test_holiday_date_is_kept_when_switching_campus_in_a_followup(client):
    prior = 'Ngày 01/01/2027 thư viện cơ sở 1 có mở cửa không?'
    history = [{'role': 'user', 'content': prior}]
    reply = client.post('/api/chat', json={
        'message': 'Còn Tô Ký thì sao?', 'history': history,
    }).json()
    assert reply['status'] == 'needs_confirmation', reply
    assert all(label in reply['answer'] for label in ('01/01/2027', 'Tết Dương lịch', 'Cơ sở 3'))
    assert 'Cơ sở 1' not in reply['answer']


def test_multiple_holiday_dates_do_not_silently_pick_one(client):
    reply = client.post('/api/chat', json={
        'message': 'Thư viện cơ sở 2 có mở cửa trưa 30/4 hoặc 1/5/2027 không?',
    }).json()
    assert reply['status'] == 'clarify', reply
    assert HOLIDAY_CALENDAR not in {ref['url'] for ref in reply['sources']}


@pytest.mark.parametrize('path', ['/api/chat', '/api/chat/stream'])
@pytest.mark.parametrize('when', ['Thứ Hai 01/01/2027', 'T5 2027-01-01'])
def test_holiday_date_and_weekday_must_agree_before_using_notices(client, path, when):
    schedule(client, '3', '2027-01-01', '2027-01-01')
    response = client.post(path, json={
        'message': f'{when}, thư viện Tô Ký có mở cửa lúc 9 giờ không?',
    })
    assert response.status_code == 200
    if path.endswith('/stream'):
        done = next(frame for frame in response.text.split('\n\n') if frame.startswith('event: done'))
        reply = json.loads(done.split('data: ', 1)[1])
    else:
        reply = response.json()
    assert reply['status'] == 'clarify', reply
    assert '01/01/2027 là Thứ Sáu' in reply['answer'], reply
    assert not reply['sources'] and not reply['books']
    assert '08:00–14:00' not in reply['answer']


def test_implicit_now_checks_the_holiday_before_ordinary_lunch_hours(client, monkeypatch):
    question = {'message': 'Thư viện cơ sở 3 còn mở cửa lúc 12:30 không?'}
    monkeypatch.setattr('app.services.assistant.today', lambda: date(2027, 1, 1))
    holiday = client.post('/api/chat', json=question).json()
    assert holiday['status'] == 'needs_confirmation', holiday
    assert all(token in holiday['answer'] for token in ('01/01/2027', 'Tết Dương lịch', '12:30')), holiday
    assert HOLIDAY_POLICY in {ref['url'] for ref in holiday['sources']}
    assert 'chưa ghi rõ giờ nghỉ trưa' not in holiday['answer']

    monkeypatch.setattr('app.services.assistant.today', lambda: date(2027, 1, 8))
    regular = client.post('/api/chat', json=question).json()
    assert 'chưa ghi rõ giờ nghỉ trưa' in regular['answer'], regular
    assert HOLIDAY_POLICY not in {ref['url'] for ref in regular['sources']}


def test_ordinary_friday_and_lunar_reference_do_not_use_fixed_holidays(client):
    regular = client.post('/api/chat', json={
        'message': 'Thư viện Tô Ký có mở cửa vào thứ Sáu lúc 9 giờ không?',
    }).json()
    assert regular['status'] == 'answered' and '07:30–18:30' in regular['answer'], regular
    lunar = client.post('/api/chat', json={
        'message': 'Thư viện UTH có mở cửa ngày 1/1 âm lịch trong Tết Nguyên đán không?',
    }).json()
    assert all(not reply['books'] and HOLIDAY_CALENDAR not in {ref['url'] for ref in reply['sources']}
               for reply in (regular, lunar))
