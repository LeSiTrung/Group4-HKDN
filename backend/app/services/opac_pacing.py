"""One durable request clock shared by OPAC workers on the same data volume."""
import json
import os
import time
from contextlib import contextmanager

from ..config import Settings

_STALE_LOCK_SECONDS = 30
_pause = time.sleep


@contextmanager
def _only_one(path):
    """A lock file next to the clock: it also works between processes, on Linux and Windows."""
    give_up = time.monotonic() + 2
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - path.stat().st_mtime > _STALE_LOCK_SECONDS:  # its owner died
                    path.unlink(missing_ok=True)
            except OSError:
                pass
            if time.monotonic() > give_up:
                raise OSError('The OPAC request clock is busy') from None
            _pause(0.02)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def wait_for_turn(*, minimum_gap=10, max_wait=20):
    path = Settings.load().data_dir / 'opac-pacing.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + max_wait if max_wait is not None else None
    while True:
        with _only_one(path.with_suffix('.lock')):
            clock = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'next_at': 0, 'gap': 10, 'reader_until': 0}
            now = time.time()
            delay = max(0, clock['next_at'] - now)
            if deadline is not None and delay:
                clock['reader_until'] = max(clock['reader_until'], deadline)
            elif deadline is None:
                delay = max(delay, clock['reader_until'] - now)
            if not delay:
                clock['gap'] = max(10, minimum_gap, clock['gap'])
                clock['next_at'] = now + clock['gap']
            draft = path.with_suffix('.tmp')
            draft.write_text(json.dumps(clock), encoding='utf-8')
            draft.replace(path)
            if not delay:
                return
        if deadline is not None and now + delay > deadline:
            raise TimeoutError('OPAC request queue is busy')
        time.sleep(min(delay, 1))
