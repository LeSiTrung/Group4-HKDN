"""Readers do not wait while the tables made from the whole catalogue are built again after an edit."""
import threading
import time

import pytest
from app.services.catalog_tables import Table, unhurried


def wait_for(happened):
    deadline = time.monotonic() + 5
    while not happened() and time.monotonic() < deadline:
        time.sleep(.005)
    assert happened()


class Builds:
    """A build that can be held back, and counts how many run at the same time."""

    def __init__(self):
        self.go, self.started, self.running, self.most, self.fail = threading.Event(), 0, 0, 0, False
        self.go.set()

    def __call__(self, source, steps):
        self.started += 1
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            assert self.go.wait(5)
            if self.fail:
                raise OSError('database is away')
            return [*steps([source, self.started])]
        finally:
            self.running -= 1


@pytest.fixture
def builds():
    made = Builds()
    yield made
    made.go.set()


def test_the_old_table_answers_while_the_new_one_is_built(builds):
    table = Table('test', builds, large=lambda _: True, pause=0)
    assert table.get('db', 1) == ['db', 1]
    builds.go.clear()
    begun = time.monotonic()
    assert [table.get('db', 2) for _ in range(20)] == [['db', 1]] * 20
    assert time.monotonic() - begun < 1 and builds.started == 2
    builds.go.set()
    wait_for(lambda: table.get('db', 2) == ['db', 2])
    assert builds.most == 1


def test_many_edits_in_a_row_are_read_once_per_pause(builds):
    table = Table('test', builds, large=lambda _: True, pause=60)
    for revision in range(1, 30):
        assert table.get('db', revision) == ['db', 1]
    assert builds.started == 1


def test_a_small_library_gets_the_new_table_at_once_and_everyone_shares_one_build(builds):
    table = Table('test', builds, large=lambda _: False, pause=60)
    assert table.get('db', 1) == ['db', 1]
    builds.go.clear()
    found = []
    readers = [threading.Thread(target=lambda: found.append(table.get('db', 2))) for _ in range(6)]
    for reader in readers:
        reader.start()
    builds.go.set()
    for reader in readers:
        reader.join(5)
    assert found == [['db', 2]] * 6 and builds.started == 2


def test_a_failed_build_leaves_the_old_table_and_is_tried_again(builds):
    table = Table('test', builds, large=lambda _: True, pause=0)
    table.get('db', 1)
    builds.fail = True
    assert table.get('db', 2) == ['db', 1]
    wait_for(lambda: builds.started >= 2 and not builds.running and not table._building.locked())
    builds.fail = False
    assert table.get('db', 2) == ['db', 1]
    wait_for(lambda: table.get('db', 2)[0] == 'db' and table.get('db', 2)[1] > 2)


def test_two_databases_do_not_share_a_table(builds):
    table = Table('test', builds, large=lambda _: False, pause=0)
    assert table.get('one', 1) == ['one', 1] and table.get('two', 1) == ['two', 2] and table.get('one', 1) == ['one', 1]


def test_a_background_build_rests_more_than_it_works():
    begun = time.perf_counter()
    worked = 0.0
    for _ in unhurried(range(40)):
        started = time.perf_counter()
        while time.perf_counter() - started < .001:
            pass
        worked += time.perf_counter() - started
    assert time.perf_counter() - begun > 2.5 * worked
