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
    # Several chunks can arrive on the same clock tick. call_later does not
    # guarantee FIFO for equal deadlines, which can corrupt PostgreSQL frames.
    pending = asyncio.Queue(maxsize=128)

    async def receive():
        try:
            while data := await source.read(65536):
                await pending.put((loop.time() + delay, data))
        except OSError:
            pass
        await pending.put(None)

    reader = asyncio.create_task(receive())
    try:
        while (chunk := await pending.get()) is not None:
            deadline, data = chunk
            if deadline > loop.time():
                await asyncio.sleep(deadline - loop.time())
            destination.write(data)
            await destination.drain()
    except OSError:
        pass
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        destination.close()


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


def measure_startup(app):
    start = time.perf_counter()
    with TestClient(app) as client:
        opened = time.perf_counter()
        while (
            app.state.catalog_warmup == "warming" and time.perf_counter() - opened < 45
        ):
            time.sleep(0.01)
        require(app.state.catalog_warmup == "ready", "Catalog warmup failed")
        ready = time.perf_counter()
        times = []
        first = None
        for _ in range(3):
            tick = time.perf_counter()
            response = client.get("/api/catalog?q=logistics")
            times.append(round((time.perf_counter() - tick) * 1000, 2))
            response.raise_for_status()
            data = response.json()
            require(data["total"] == 2364 and len(data["items"]) == 20, "Catalog size")
            if first is None:
                first = data
            require(data == first, "Catalog changed")
        return {
            "lifespan_ms": round((opened - start) * 1000, 2),
            "background_ms": round((ready - opened) * 1000, 2),
            "requests_ms": times,
            "first_page": [item["id"] for item in first["items"]],
        }


async def run(master, name, delay_ms, startup):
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
            if startup:
                pg.execute("""
                    INSERT INTO uth_library.books(title,source_url,checked_at,published)
                    SELECT 'Logistics ' || i, 'https://example.test/logistics/' || i,
                           '2026-01-01', TRUE FROM generate_series(1,2364) AS i
                """)
            pg.execute("UPDATE uth_library.users SET role='admin' WHERE id=1")
        async with await asyncio.start_server(proxy, "127.0.0.1", 0) as server:
            url = make_conninfo(dsn, port=server.sockets[0].getsockname()[1])
            if startup:
                os.environ.update(
                    UTH_POSTGRES_URL=url,
                    CATALOG_WARMUP="true",
                    CRAWL_INTERVAL_HOURS="0",
                    CRAWL_SEEDS="",
                )
                return await asyncio.to_thread(
                    measure_startup, create_app(Path(temp) / "data")
                )
            app = create_app(
                Path(temp) / "data", testing=True, postgres_url=url, node="instabox"
            )
            return await asyncio.to_thread(measure, app)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--delay-ms", type=int, default=174)
    parser.add_argument(
        "--startup", action="store_true", help="Time first catalog page after warmup"
    )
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
            results = asyncio.run(run(master, name, args.delay_ms, args.startup))
        finally:
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )
    with args.output.open("x", encoding="utf8") as stream:
        key = "startup" if args.startup else "endpoints"
        json.dump({"delay_ms": args.delay_ms, key: results}, stream, indent=2)


if __name__ == "__main__":
    main()
