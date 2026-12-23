"""Tables worked out from the whole catalogue: titles, publishers, the words to repair spelling with.

With 28.000 records each takes from half a second to several seconds, and every edit puts them out of date. A reader never
waits for that: the old table answers while one thread builds the new one and leaves most of the processor to the requests.
"""
import logging
import threading
from time import monotonic, perf_counter, sleep
from typing import NamedTuple

logger = logging.getLogger(__name__)


def unhurried(items):
    """Goes through `items` in short bursts with a longer rest after each, so the threads that answer readers go first."""
    begun = perf_counter()
    for item in items:
        yield item
        spent = perf_counter() - begun
        if spent > 0.002:
            sleep(3 * spent)
            begun = perf_counter()


class _Held(NamedTuple):
    revision: int
    value: object
    ready_at: float


class Table:
    """What `build(db_factory, steps)` makes of the catalogue, kept until the catalogue changes. `steps` wraps its long loops.

    `large(value)` tells whether the old value may serve a little longer; a small library gets the new one at once. Importing
    a thousand books is a thousand edits, so the next build starts `pause` seconds after the last one at the earliest.
    """

    def __init__(self, name, build, *, large, pause):
        self.name, self.build, self.large, self.pause = name, build, large, pause
        self._held, self._building = {}, threading.Lock()

    def get(self, db_factory, revision):
        held = self._held.get(db_factory)
        if held and held.revision == revision:
            return held.value
        if held and self.large(held.value):
            self._renew(db_factory, revision, held)
            return held.value
        with self._building:
            held = self._held.get(db_factory)
            return held.value if held and held.revision == revision else self._keep(db_factory, revision, self.build(db_factory, iter))

    def _keep(self, db_factory, revision, value):
        self._held = {**dict([kept for kept in self._held.items() if kept[0] != db_factory][-1:]), db_factory: _Held(revision, value, monotonic())}
        return value

    def _renew(self, db_factory, revision, held):
        if monotonic() < held.ready_at + self.pause or not self._building.acquire(blocking=False):
            return

        def work():
            try:
                self._keep(db_factory, revision, self.build(db_factory, unhurried))
            except Exception as exc:  # noqa: BLE001 - the old table goes on serving, the next question after the pause tries again
                logger.warning('catalog_table_failed', extra={'error_type': type(exc).__name__})
                self._keep(db_factory, held.revision, held.value)
            finally:
                self._building.release()

        threading.Thread(target=work, name=self.name, daemon=True).start()
