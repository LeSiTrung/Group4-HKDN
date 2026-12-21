"""Run public FAQ checks on disposable PostgreSQL and a private Qdrant server."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path
from statistics import mean
from time import perf_counter, sleep
from unittest.mock import patch

import httpx
from evaluate_rag_quality import (
    PUBLIC_FAQ_SUITES,
    _seed_public_faq_packs,
    failures,
    score_results,
)
from psycopg.conninfo import conninfo_to_dict

IMAGE = "qdrant/qdrant:v1.20.0"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=60).strip()


def check_chat(client, cases):
    results = []
    for case in cases:
        start = perf_counter()
        response = client.post(
            "/api/chat", json={k: case[k] for k in ("message", "history") if k in case}
        )
        response.raise_for_status()
        data = response.json()
        errors = failures(case, data)
        results.append(
            {
                "id": case["id"],
                "passed": not errors,
                "errors": errors,
                "response": data,
                "elapsed_ms": 1000 * (perf_counter() - start),
            }
        )
    metrics = score_results(cases, results)
    metrics["failures"] = {r["id"]: r["errors"] for r in results if not r["passed"]}
    metrics["with_history"] = {
        r["id"]: r["passed"]
        for c, r in zip(cases, results, strict=True)
        if c.get("history")
    }
    return metrics


def check_paraphrases(client, cases):
    missing = []
    scores = []
    for case in cases:
        response = client.post("/api/chat", json={"message": case["query"]})
        response.raise_for_status()
        sources = {row["url"] for row in response.json()["sources"]}
        expected = set(case["expected_urls"])
        scores.append(len(sources & expected) / len(expected))
        if not sources & expected:
            missing.append(case["id"])
    return {
        "n": len(cases),
        "missing_expected_url": missing,
        "citation_recall": round(mean(scores), 6),
    }


def ranking(state, rows, benchmark):
    from app.services.retrieval import retrieve_knowledge
    from evaluate_ablation import compute_query_metrics

    summary = {}
    by_id = {}
    for case in benchmark["groups"]["all_pooled_with_v2"]:
        ids = case["expected_ids"]
        query = case["query"]
        pools = {
            "lexical": retrieve_knowledge(query, rows)["ranked"],
            "vector": state.vectors.search(query, rows),
            "hybrid": retrieve_knowledge(query, rows, state.vectors)["ranked"],
        }
        by_id[case["id"]] = {
            name: compute_query_metrics(ids, [row["id"] for row, _ in ranked])
            for name, ranked in pools.items()
        }
    for group in (
        "dev_canonical",
        "frozen_paraphrase",
        "natural_paraphrase",
        "paraphrase_heldout_v2",
        "all_pooled_with_v2",
    ):
        scores = [by_id[c["id"]] for c in benchmark["groups"][group]]
        summary[group] = {"n": len(scores)}
        for name, metrics in scores[0].items():
            summary[group][name] = {
                k: round(mean(row[name][k] for row in scores), 6) for k in metrics
            }
    return {
        "groups": summary,
        "query_sha256": benchmark["query_benchmark_sha256"],
        "heldout_sha256": benchmark["heldout_v2_sha256"],
    }


def wait_ready(url):
    with httpx.Client(base_url=url, trust_env=False, timeout=1) as probe:
        for _ in range(50):
            try:
                if probe.get("/readyz").is_success:
                    return
            except httpx.TransportError:
                pass
            sleep(0.2)
    raise RuntimeError("Disposable Qdrant failed readiness")


def recover_outbox(state, container, url):
    """Exercise a committed publication during outage, retry and withdrawal."""
    from app.services import vector_outbox as queue

    store, vectors = state.store, state.vectors

    def counters():
        with store.connect(read_only=True) as db:
            return queue.outbox_stats(db)

    with store.connect() as db:
        source_id = db.execute(
            "INSERT INTO books(title,kind,source_url,checked_at,published) "
            "VALUES('Recovery fixture','books','https://example.test/recovery','2026-12-20',TRUE) RETURNING id"
        ).fetchone()[0]
    failure = queue.process_once(store, vectors, "fixture-offline")
    pending = counters()
    if failure["deferred"] != 1 or pending["pending"] != 1 or pending["failed"]:
        raise RuntimeError(f"Expected one retryable event: {failure}, {pending}")
    started = perf_counter()
    docker("start", container)
    wait_ready(url)
    ready_ms = round((perf_counter() - started) * 1000, 2)
    # Respect the actual PostgreSQL next_attempt_at, including the initial backoff.
    while perf_counter() - started < 45:
        retry = queue.process_once(store, vectors, "fixture-recovery")
        if retry["claimed"]:
            break
        sleep(0.5)
    else:
        raise RuntimeError("Outbox never retried the publication")
    if retry["succeeded"] != 1 or source_id not in vectors.collection_source_ids("books"):
        raise RuntimeError(f"Published book missing after retry: {retry}")
    synced_ms = round((perf_counter() - started) * 1000, 2)
    with store.connect() as db:
        db.execute("UPDATE books SET published=FALSE WHERE id=?", (source_id,))
    withdrawal = queue.process_once(store, vectors, "fixture-withdrawal")
    final = counters()
    parity = queue.reconcile(store, vectors, enqueue_missing=False, delete_orphans=False)
    if (withdrawal["succeeded"] != 1 or source_id in vectors.collection_source_ids("books")
            or any(final[k] for k in ("pending", "processing", "failed"))
            or any(ns["missing"] or ns["orphans"] for ns in parity.values())):
        raise RuntimeError(f"Incomplete recovery: {withdrawal}, {final}, {parity}")
    return {
        "deferred": failure,
        "during_outage": pending,
        "ready_ms": ready_ms,
        "synced_ms": synced_ms,
        "retry": retry,
        "withdrawal": withdrawal,
        "final": final,
        "parity": parity,
    }


def run(export, *, recovery=False):
    pg = os.environ.get("UTH_TEST_PG", "")
    if recovery:
        from benchmark_isolated import require_disposable_postgres

        require_disposable_postgres(pg, os.environ)
    config = conninfo_to_dict(pg)
    if (
        config.get("host") not in ("127.0.0.1", "::1")
        or "hostaddr" in config
        or "service" in config
    ):
        raise ValueError("Set UTH_TEST_PG to a dedicated loopback test database")
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "DOCKER_HOST",
            "DOCKER_CONFIG",
        )
        if k in os.environ
    }
    if os.getenv("DOCKER_HOST") or not docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").startswith(("unix://", "npipe://")):
        raise ValueError("Use local Docker for the Qdrant fixture")
    with ExitStack() as stack:
        # A dynamically published Docker port can change after stop/start.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        container = docker(
            "run",
            "--pull=never",
            "-d",
            "-p",
            f"127.0.0.1:{port}:6333",
            "-e",
            "QDRANT__TELEMETRY_DISABLED=true",
            IMAGE,
        )
        stack.callback(docker, "rm", "-fv", container)
        url = f"http://127.0.0.1:{port}"
        wait_ready(url)
        env.update(
            PYTHON_DOTENV_DISABLED="1",
            UTH_TEST_PG=pg,
            HF_HUB_OFFLINE="1",
            QDRANT_URL=url,
            EMBEDDING_EXPORT=str(export.resolve(strict=True)),
            LLM_PROVIDER="none",
            ENABLE_VECTORS="true",
        )
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        from _postgres_test import postgres_fixture
        from app.main import create_app
        from app.services.integrations import IntegrationError
        from app.services.knowledge import published_rows
        from app.services.retrieval import RetrievalMetrics
        from app.services.vector_outbox import rebuild_with_metadata
        from evaluate_ablation import load_benchmark
        from fastapi.testclient import TestClient

        stack.enter_context(
            patch(
                "app.services.opac_availability._fetch",
                side_effect=IntegrationError("Offline"),
            )
        )
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        dsn = stack.enter_context(postgres_fixture(directory))
        app = create_app(Path(directory), testing=True, postgres_url=dsn)
        headers = {"X-Requested-With": "LibraryAssistant"}
        online = stack.enter_context(
            TestClient(app, headers=headers, client=("127.0.0.2", 50000))
        )
        # Each scenario has its own reader. The first client owns the shared app lifespan.
        outage = TestClient(app, headers=headers, client=("127.0.0.3", 50001))
        stack.callback(outage.close)
        _seed_public_faq_packs(app)
        # Suppress background workers during startup, then enable the actual vector routing.
        app.state.settings.testing = False
        for namespace in ("knowledge", "books"):
            rebuild_with_metadata(app.state.store, app.state.vectors, namespace)
        cases = [
            c
            for path in PUBLIC_FAQ_SUITES
            for c in json.loads(path.read_text(encoding="utf8"))
        ]
        rows = published_rows(app.state.db)
        benchmark = load_benchmark(rows)
        report = {
            "image": IMAGE,
            "model_manifest_sha256": hashlib.sha256(export.read_bytes()).hexdigest(),
            "ranking": ranking(app.state, rows, benchmark),
            "index": app.state.vectors.status(),
        }
        for mode, client, ip in (
            ("online", online, "127.0.0.4"),
            ("outage", outage, "127.0.0.5"),
        ):
            if mode == "outage":
                if recovery:
                    from app.services.vector_outbox import process_once

                    seed = process_once(app.state.store, app.state.vectors, "fixture-seed", limit=200)
                    if seed["claimed"] != seed["succeeded"]:
                        raise RuntimeError(f"Seed events not synchronized: {seed}")
                    report["seed"] = seed
                docker("stop", container)
            app.state.retrieval_metrics = RetrievalMetrics()
            report[mode] = check_chat(client, cases)
            exploratory = TestClient(app, headers=headers, client=(ip, 50002))
            stack.callback(exploratory.close)
            report[mode]["exploratory"] = check_paraphrases(
                exploratory, benchmark["groups"]["all_pooled_with_v2"]
            )
            report[mode]["retrieval"] = app.state.retrieval_metrics.snapshot()
        if recovery:
            report["recovery"] = recover_outbox(app.state, container, url)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding-export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recovery", action="store_true", help="Verify outbox replay after a real restart")
    args = parser.parse_args()
    report = run(args.embedding_export, recovery=args.recovery)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    for mode in ("online", "outage"):
        print(
            mode,
            report[mode]["overall"],
            report[mode]["failures"],
            report[mode]["retrieval"],
        )
    ok = (
        not report["online"]["failures"]
        and not report["outage"]["failures"]
        and report["online"]["retrieval"]["knowledge"]["hybrid"] > 0
        and report["outage"]["retrieval"]["knowledge"]["degraded"] > 0
    )
    raise SystemExit(0 if ok else 1)
