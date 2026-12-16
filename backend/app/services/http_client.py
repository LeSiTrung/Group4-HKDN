"""Reusable HTTP connections with an independent pool per integration."""

from contextlib import contextmanager
from threading import Lock

import httpx


class ClientPool:
    def __init__(self):
        self._lock = Lock()
        self._client: httpx.Client | None = None

    @contextmanager
    def borrow(self):
        with self._lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    timeout=httpx.Timeout(10, connect=5),
                    follow_redirects=False,
                    trust_env=False,
                    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                )
            client = self._client
        yield client

    def close(self) -> None:
        with self._lock:
            if self._client is not None and not self._client.is_closed:
                self._client.close()
            self._client = None
