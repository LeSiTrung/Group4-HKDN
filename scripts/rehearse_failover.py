"""Run the Worker against two loopback Uvicorn instances on a disposable PostgreSQL 16."""

import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn
from benchmark_isolated import require_disposable_postgres
from check_origin import check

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


async def main():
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

    async def verify(expected, primary):
        port, cluster = primary
        if cluster != standby[1]:
            raise RuntimeError("Different test clusters")
        config = {
            "laptop": port,
            "instabox": standby[0],
            "cluster": cluster,
            "expected": expected,
        }
        process.stdin.write((json.dumps(config) + "\n").encode())
        await process.stdin.drain()
        if (await asyncio.wait_for(process.stdout.readline(), 30)).strip() != b"PASS":
            raise RuntimeError(f"Worker failed for {expected}")
        print(f"PASS {expected or 'both offline'}", flush=True)

    def monitor(origin_info, node, *, online=True):
        port, cluster = origin_info
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=6
        ) as client:
            result = check(client, cluster=cluster, node=node)
        if result["ok"] != online:
            raise RuntimeError(f"Unexpected monitor result for {node}: {result}")
        print(f"Monitor {node}: {result}", flush=True)

    process = await asyncio.create_subprocess_exec(
        "node",
        str(ROOT / "scripts/rehearse_worker.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        with (
            tempfile.TemporaryDirectory() as directory,
            postgres_fixture(directory) as dsn,
        ):
            with origin(directory, dsn, "instabox") as standby:
                monitor(standby, "instabox")
                with origin(directory, dsn, "laptop") as primary:
                    monitor(primary, "laptop")
                    await verify("laptop", primary)
                await verify("instabox", primary)
                monitor(primary, "laptop", online=False)
                with origin(directory, dsn, "laptop") as restarted:
                    monitor(restarted, "laptop")
                    await verify("instabox", restarted)
                    # The production Worker prefers the standby for 30s after primary loss.
                    await asyncio.sleep(31)
                    await verify("laptop", restarted)
            await verify(None, restarted)
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError("Worker subprocess failed")


if __name__ == "__main__":
    asyncio.run(main())
