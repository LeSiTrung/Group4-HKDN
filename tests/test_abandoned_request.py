"""A browser that leaves before the answer starts is not a server fault."""

import asyncio

from app.main import ObservabilityMiddleware


class Recorder:
    def __init__(self):
        self.calls = []

    def record(self, status, latency_ms, count_5xx=False):
        self.calls.append((status, count_5xx))


def _run(app):
    metrics = Recorder()
    scope = {'type': 'http', 'method': 'GET', 'path': '/assets/index.js', 'headers': [], 'client': ('127.0.0.1', 1)}

    async def receive():
        return {'type': 'http.disconnect'}

    async def send(message):
        return None

    try:
        asyncio.run(ObservabilityMiddleware(app, metrics)(scope, receive, send))
    except RuntimeError:
        pass
    return metrics.calls


def test_no_response_started_is_recorded_as_499_and_a_crash_still_counts_as_500():
    async def left(scope, receive, send):
        return None

    async def crashed(scope, receive, send):
        raise RuntimeError('boom')

    assert _run(left) == [(499, False)]
    assert _run(crashed) == [(500, True)]
