"""Five independent loopback trials with a fresh API, client and PostgreSQL database per trial."""
import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
from contextlib import AsyncExitStack
from pathlib import Path
from time import perf_counter

import httpx

if __package__:
    from .benchmark_load import loopback_url, summarize
else:
    from benchmark_load import loopback_url, summarize

# Canonical JSON of the two public fixture pages at dad6f36. Includes order and stock.
EXPECTED = {
    "/api/catalog?q=Python": "7899b2601cd622481dff80ab440a8781a8df82091475d3f6d19f229b0dbcb1b7",
    "/api/catalog?q=Python&source=local&field=all&page_size=5":
        "c2f573ac947937052cb4d880071bc4b79d07c8c34089abc589ba773c6274446c",
}


async def trial(url):
    report = {}
    # One transport per user; a shared pool serializes connection selection under load.
    async with AsyncExitStack() as stack:
        clients = [await stack.enter_async_context(httpx.AsyncClient(
            base_url=url, timeout=20, trust_env=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        )) for _ in range(50)]
        for size, path in [(20, "/api/catalog?q=Python"),
                           (5, "/api/catalog?q=Python&source=local&field=all&page_size=5")]:
            async def request(client, _path=path, _size=size):
                started = perf_counter()
                code = digest = None
                try:
                    response = await client.get(_path)
                    elapsed = perf_counter() - started
                    code = response.status_code
                    data = response.json()
                    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
                    valid = (code == 200 and data["page"] == 1 and data["page_size"] == _size
                             and data["source"] == "local" and data["total"] == 250
                             and len(data["items"]) == _size
                             and len({book["id"] for book in data["items"]}) == _size
                             and all("python" in book["title"].lower() for book in data["items"]))
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    valid = False
                    elapsed = perf_counter() - started
                return {
                    "elapsed_ms": round(elapsed * 1000, 3),
                    "http_status": code,
                    "mode": digest,
                    "ok": valid,
                }

            probes = [await request(clients[0]) for _ in range(4)]
            phases = []
            for users in (10, 25, 50):
                async def user(client, _users=users, _request=request):
                    return [await _request(client) for _ in range(100 // _users)]

                started = perf_counter()
                results = await asyncio.gather(*(user(client) for client in clients[:users]))
                rows = [row for batch in results for row in batch]
                stats = summarize(rows, perf_counter() - started)
                phases.append({"users": users, **stats, "samples_ms": [r["elapsed_ms"] for r in rows]})
                print(size, users, stats["p95_ms"], stats["failed"], flush=True)
            report[path] = {"probes": probes, "phases": phases}
    return report


def passed(trials):
    if len(trials) != 5 or any(run.keys() != EXPECTED.keys() for run in trials):
        return False
    for path, expected in EXPECTED.items():
        for run in trials:
            probes = run[path]["probes"]
            if len(probes) != 4 or any(not p["ok"] or p["mode"] != expected for p in probes):
                return False
            phases = run[path]["phases"]
            if [p["users"] for p in phases] != [10, 25, 50]:
                return False
            for phase in phases:
                if phase["failed"] or phase["modes"] != {expected: 100}:
                    return False
                if phase["users"] == 50 and phase["p95_ms"] > 500:
                    return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--probe", type=loopback_url, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.probe:
        args.output.write_text(json.dumps(asyncio.run(trial(args.probe))), encoding="utf-8")
        return 0
    trials = []
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "trial.json"
        for _ in range(5):
            subprocess.run([sys.executable, str(Path(__file__).with_name("benchmark_isolated.py")),
                            "--postgres", "--catalog-gate", "--output", str(sample)], check=True)
            trials.append(json.loads(sample.read_text(encoding="utf-8")))
            args.output.write_text(json.dumps(trials, indent=2) + "\n", encoding="utf-8")
    return 0 if passed(trials) else 1


if __name__ == "__main__":
    raise SystemExit(main())
