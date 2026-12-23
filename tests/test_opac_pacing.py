from concurrent.futures import ThreadPoolExecutor

import pytest
from app.services import opac_pacing as pacing


@pytest.fixture
def clock(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path))
    value=[1000.0]
    monkeypatch.setattr(pacing.time,'time',lambda:value[0])
    monkeypatch.setattr(pacing.time,'sleep',lambda seconds:value.__setitem__(0,value[0]+seconds))
    return value


def test_separate_calls_share_persisted_request_spacing(clock):
    pacing.wait_for_turn()
    pacing.wait_for_turn()
    assert clock[0]==1010
    pacing.wait_for_turn(minimum_gap=20)
    assert clock[0]==1020
    pacing.wait_for_turn()
    assert clock[0]==1040
    pacing.wait_for_turn()
    assert clock[0]==1060


def test_busy_gate_has_bounded_wait_without_reserving_future_slots(clock):
    pacing.wait_for_turn(minimum_gap=60)
    with pytest.raises(TimeoutError):
        pacing.wait_for_turn(max_wait=2)
    assert clock[0]==1000
    clock[0]=1060
    pacing.wait_for_turn(max_wait=0)


def test_concurrent_claims_never_share_one_slot(clock):
    def claim(_):
        try:
            pacing.wait_for_turn(max_wait=0)
            return True
        except TimeoutError:
            return False
    with ThreadPoolExecutor(max_workers=4) as workers:
        assert sum(workers.map(claim,range(4)))==1


def test_unreadable_clock_is_closed_instead_of_unpaced_request(clock,tmp_path):
    pacing.wait_for_turn()
    (tmp_path/'opac-pacing.json').write_text('{',encoding='utf-8')
    with pytest.raises(ValueError):
        pacing.wait_for_turn()


def test_lock_left_by_a_dead_process_does_not_stop_later_requests(clock,tmp_path):
    lock=tmp_path/'opac-pacing.lock'
    lock.touch()
    clock[0]=lock.stat().st_mtime+5
    ticks=iter(range(99))
    pacing.time.monotonic,real=lambda:next(ticks),pacing.time.monotonic
    try:
        with pytest.raises(OSError):
            pacing.wait_for_turn()
    finally:
        pacing.time.monotonic=real
    clock[0]+=60
    pacing.wait_for_turn()
    assert not lock.exists()


def test_waiting_reader_gets_priority_over_background_collection(clock):
    pacing.wait_for_turn(max_wait=None)
    clock[0]=1001
    pacing.wait_for_turn(max_wait=20)
    assert clock[0]==1010
    pacing.wait_for_turn(max_wait=None)
    assert clock[0]==1021

