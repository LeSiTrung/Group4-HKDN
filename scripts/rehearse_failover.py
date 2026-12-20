"""Run the Worker against two loopback Uvicorn instances on a disposable PostgreSQL 16."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn

from benchmark_isolated import require_disposable_postgres

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def origin(directory, dsn, node):
    from app.main import create_app

    app = create_app(Path(directory) / node, testing=True, postgres_url=dsn, node=node)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="warning")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError(f"{node} failed to start")
                time.sleep(0.05)
            yield port, str(app.state.store.cluster_id)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError(f"{node} failed to stop")


def main():
    require_disposable_postgres(os.getenv("UTH_TEST_PG"), os.environ)
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        UTH_DATABASE_URL="",
        UTH_POSTGRES_URL="",
        UTH_NODE="",
        UTH_DEFENSE_DEMO="0",
        UTH_ORIGIN_SECRET="",
        QDRANT_URL="",
        ENABLE_VECTORS="false",
        LLM_PROVIDER="none",
        ALLOWED_ORIGINS="https://junndung.tech",
    )
    sys.path.insert(0, str(ROOT / "backend"))
    from _postgres_test import postgres_fixture

    def check(expected, primary, session=None):
        port, cluster = primary
        if cluster != standby[1]:
            raise RuntimeError("Different test clusters")
        config = dict(
            laptop=port,
            instabox=standby[0],
            cluster=cluster,
            expected=expected,
            **(session or {}),
        )
        result = subprocess.run(
            ["node", str(ROOT / "scripts/rehearse_worker.mjs")],
            input=json.dumps(config),
            text=True,
            stdout=subprocess.PIPE,
            timeout=30,
            check=True,
        )
        print(f"PASS {expected}: catalog and authenticated session")
        return json.loads(result.stdout)

    with tempfile.TemporaryDirectory() as directory, postgres_fixture(directory) as dsn:
        with origin(directory, dsn, "instabox") as standby:
            with origin(directory, dsn, "laptop") as primary:
                session = check("laptop", primary)
            check("instabox", primary, session)
            with origin(directory, dsn, "laptop") as restarted:
                check("laptop", restarted, session)


if __name__ == "__main__":
    main()
