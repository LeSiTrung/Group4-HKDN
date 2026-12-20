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


def check_ai():
    before, after = read("ai-before-pr6"), read("ai-pr6")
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


if __name__ == "__main__":
    baseline = check_load("baseline")
    candidate = check_load("candidate")
    # The concurrent diagnostic has a known page_size=5 miss. Always report it.
    check_load("concurrent")
    check_ai()
    if not baseline or not candidate:
        raise SystemExit(1)
