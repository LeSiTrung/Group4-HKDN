"""Time API reads with delayed PostgreSQL replies on an isolated loopback database."""

import argparse
import asyncio
import json
import os
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from rehearse_postgres import COOKIE, require, seed


async def forward(source, destination, delay):
    # Schedule chunks independently. Sleeping after each chunk would also
    # throttle bandwidth, exaggerating the latency of a large result.
    loop = asyncio.get_running_loop()
    try:
        while data := await source.read(65536):
            loop.call_later(delay, destination.write, data)
    except OSError:
        pass
    finally:
        loop.call_later(delay, destination.close)


def measure(app):
    results = {}
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        for path in (
            "/health",
            "/ready",
            "/api/catalog?q=python",
            "/api/admin/runtime",
        ):
            if path.endswith("/runtime"):
                require(client.get(path).status_code == 401, "Guest access to runtime")
                client.cookies.set("library_session", COOKIE)
            samples = []
            for i in range(6):
                start = time.perf_counter()
                response = client.get(path)
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                response.raise_for_status()
                data = response.json()
                if path == "/health":
                    require(data["knowledge_count"] == 1 and data["database"], path)
                elif path == "/ready":
                    require(data["status"] == "ready", path)
                elif path.startswith("/api/catalog"):
                    require(data["items"][0]["circulation"]["available"] == 2, path)
                else:
                    require(
                        data["database"]["engine"] == "postgresql"
                        and "outbox" in data["database"],
                        path,
                    )
                if i:  # Exclude one warm-up per endpoint.
                    samples.append(elapsed)
            results[path] = {"ms": samples, "median_ms": statistics.median(samples)}
    return results


async def run(master, name, delay_ms):
    from app.main import create_app
    from scripts.migrate_to_postgres import migrate

    port = int(conninfo_to_dict(master).get("port", 5432))

    async def proxy(reader, writer):
        db_reader, db_writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.gather(
            forward(reader, db_writer, 0), forward(db_reader, writer, delay_ms / 1000)
        )

    with tempfile.TemporaryDirectory() as temp:
        dsn = make_conninfo(master, dbname=name, sslmode="disable")
        path = Path(temp) / "seed.sqlite3"
        seed(path)
        migrate(dsn, sqlite_path=path)
        with psycopg.connect(dsn) as pg:
            pg.execute("UPDATE uth_library.users SET role='admin' WHERE id=1")
        async with await asyncio.start_server(proxy, "127.0.0.1", 0) as server:
            url = make_conninfo(dsn, port=server.sockets[0].getsockname()[1])
            app = create_app(
                Path(temp) / "data", testing=True, postgres_url=url, node="instabox"
            )
            return await asyncio.to_thread(measure, app)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--delay-ms", type=int, default=174)
    args = parser.parse_args()
    require(
        0 <= args.delay_ms <= 500 and not args.output.exists(),
        "Use 0..500 ms and a new output path",
    )
    master = os.environ.get("UTH_TEST_PG", "")
    info = conninfo_to_dict(master)
    require(
        os.getenv("UTH_BENCHMARK_DISPOSABLE_PG") == "1"
        and info.get("host") == "127.0.0.1"
        and not ({"service", "hostaddr"} & info.keys()),
        "Requires disposable loopback PostgreSQL",
    )
    for key in list(os.environ):
        if key.startswith(("PG", "UTH_", "ZALO_", "LLM_", "SMTP_", "QDRANT")):
            del os.environ[key]
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        LLM_PROVIDER="none",
        ENABLE_VECTORS="false",
        ENABLE_CIRCULATION="true",
        CATALOG_WARMUP="false",
    )
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "backend"), str(root)]
    name = "latency_" + uuid.uuid4().hex
    with psycopg.connect(master, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            results = asyncio.run(run(master, name, args.delay_ms))
        finally:
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )
    with args.output.open("x", encoding="utf8") as stream:
        json.dump({"delay_ms": args.delay_ms, "endpoints": results}, stream, indent=2)


if __name__ == "__main__":
    main()
