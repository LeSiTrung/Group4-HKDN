"""Recompute PR #6 measurements from the archived samples, without database access."""

import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median, quantiles

from catalog_gate import EXPECTED, passed

ROOT = Path(__file__).resolve().parents[1] / "docs" / "validation"


def read(name):
    return json.loads((ROOT / f"hkdn-{name}.json").read_text(encoding="utf-8"))


def check_load(name):
    trials = read(name)
    if len(trials) != 5:
        raise ValueError(f"{name}: expected five trials")
    for path, digest in EXPECTED.items():
        values = {10: [], 25: [], 50: []}
        for trial in trials:
            page = trial[path]
            if len(page["probes"]) != 4 or any(
                not p["ok"] or p["http_status"] != 200 or p["mode"] != digest
                for p in page["probes"]
            ):
                raise ValueError(f"{name}: probe mismatch")
            for users, phase in zip(values, page["phases"], strict=True):
                samples = phase["samples_ms"]
                if (
                    phase["users"] != users
                    or phase["requests"] != 100
                    or phase["successful"] != 100
                    or phase["failed"] != 0
                    or phase["http_statuses"] != {"200": 100}
                    or phase["modes"] != {digest: 100}
                    or len(samples) != 100
                    or any(not isfinite(t) or t < 0 for t in samples)
                ):
                    raise ValueError(f"{name}: invalid phase at {users} users")
                p95 = quantiles(samples, n=100, method="inclusive")[94]
                if not isclose(p95, phase["p95_ms"], abs_tol=0.005001):
                    raise ValueError(f"{name}: p95 mismatch")
                values[users].append(phase["p95_ms"])
        medians = [median(v) for v in values.values()]
        print(name, path, "median p95 (ms)", medians, "50 users", values[50])
    result = passed(trials)
    print(name, "PASS" if result else "FAIL")
    return result


def check_ai(reference="ai-before-pr6", candidate="ai-pr6"):
    before, after = read(reference), read(candidate)
    for key in ("image", "model_manifest_sha256", "ranking"):
        if before[key] != after[key]:
            raise ValueError(f"Different AI comparison data: {key}")
    for mode in ("online", "outage"):
        for data in (before, after):
            data[mode].pop("latency_ms")
        report = after[mode]
        if (
            before[mode] != report
            or report["overall"]["passed"] != 92
            or report["overall"]["total"] != 92
            or report["exploratory"]["n"] != 72
            or report["exploratory"]["citation_recall"] != 1
            or report["failures"]
        ):
            raise ValueError(f"Quality regression or changed fixture: {mode}")
        print(mode, "PASS", report["overall"], report["exploratory"])


def check_recovery():
    check_ai("ai-pr6", "resilience-qdrant")
    vector = read("resilience-qdrant")
    recovery = vector["recovery"]
    if (recovery["deferred"]["deferred"] != 1 or recovery["during_outage"]["pending"] != 1
            or recovery["retry"]["succeeded"] != 1 or recovery["withdrawal"]["succeeded"] != 1
            or any(recovery["final"][key] for key in ("failed", "pending", "processing"))):
        raise ValueError("Incomplete vector replay")
    for ns in ("books", "knowledge"):
        stats = recovery["parity"][ns]
        if not stats["expected"] or stats["expected"] != stats["indexed"] or stats["missing"] or stats["orphans"]:
            raise ValueError(f"Index mismatch: {ns}")
    gpu = read("resilience-gpu")
    summary = gpu["ollama"]["summary"]
    if (any(gpu[key] != vector["ranking"][key] for key in ("query_sha256", "heldout_sha256"))
            or gpu["ollama"]["status"] != "ok" or gpu["ollama"]["settings"]["llm_num_gpu"] != -1
            or summary["total_observations"] != 216 or summary["n_queries"] != 72
            or summary["citation_recall"]["estimate"] != 1 or summary["citation_unstable_queries"]
            or summary["valid_corpus_https_rate"] != 1 or summary["by_mode"] != {"faq": 207, "rag": 9}):
        raise ValueError("Unexpected GPU evaluation")
    pg = read("resilience-postgres")
    drill = pg["outage_drill"]
    if (not pg["exact_restore"]["ok"] or pg["sanitized_tables_matched"] != 30
            or drill["outage"]["ok"] or drill["outage"]["http"] != {"/health": 503, "/ready": 503}
            or not all(drill[k] for k in ("restricted_role", "heartbeat", "queue_recovery", "request_ids"))
            or drill["anonymous_runtime"] not in (401, 403) or drill["stock_after"] != 4):
        raise ValueError("Incomplete database drill")
    print("Qdrant replay, GPU citations and PostgreSQL recovery PASS")


if __name__ == "__main__":
    baseline = check_load("baseline")
    candidate = check_load("candidate")
    # The concurrent diagnostic has a known page_size=5 miss. Always report it.
    check_load("concurrent")
    check_ai()
    loads = [check_load("resilience-" + name) for name in ("before", "pilot", "repeat", "release")]
    check_recovery()
    if not baseline or not candidate or not all(loads):
        raise SystemExit(1)
