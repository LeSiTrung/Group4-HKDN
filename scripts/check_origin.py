"""Check one loopback application from the same host. Never prints response bodies."""

import argparse
import json

import httpx

if __package__:
    from .benchmark_load import loopback_url
else:
    from benchmark_load import loopback_url


def check(
    client, *, cluster=None, node=None, require_vectors=False, require_ollama=False,
    require_catalog=False,
):
    alerts = []
    statuses = {}
    bodies = {}
    for path in ("/health", "/ready"):
        try:
            response = client.get(path, follow_redirects=False)
            statuses[path] = response.status_code
            if response.status_code == 429:
                # Both endpoints spend the same probe budget. Do not retry
                # against the other endpoint after exhausting it.
                alerts.append(path + ":rate_limited")
                break
            if response.status_code != 200:
                alerts.append(path + ":http")
                continue
            data = response.json()
            if not isinstance(data, dict):
                raise TypeError
            bodies[path] = data
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            alerts.append(path + ":invalid_or_unreachable")

    def obj(value):
        return value if isinstance(value, dict) else {}

    if "/health" in bodies:
        health = bodies["/health"]
        if health.get("status") != "ok" or health.get("database") is not True:
            alerts.append("database_unhealthy")
        if health.get("database_engine") != "postgresql":
            alerts.append("unexpected_database_engine")
        caps = obj(health.get("capabilities"))
        if require_catalog and caps.get("catalog_warmup") != "ready":
            alerts.append("catalog_not_warm")
        vectors = obj(caps.get("vectors"))
        if require_vectors and not (
            vectors.get("configured") is True
            and vectors.get("storage") == "server"
            and vectors.get("ready") is True
        ):
            alerts.append("vector_index_not_ready")
        if require_ollama and caps.get("llm_provider") != "ollama":
            alerts.append("unexpected_llm_provider")
        if require_ollama and caps.get("llm_degraded") is not False:
            alerts.append("inference_degraded_or_unknown")
    if "/ready" in bodies:
        ready = bodies["/ready"]
        checks = obj(ready.get("checks"))
        if ready.get("status") != "ready" or checks.get("database") is not True:
            alerts.append("database_not_ready")
        if checks.get("model") is not True:
            alerts.append("model_not_ready")
        if cluster is not None and ready.get("cluster") != cluster:
            alerts.append("wrong_cluster")
        if node is not None and ready.get("node") != node:
            alerts.append("wrong_node")
    return {"ok": not alerts, "alerts": alerts, "http": statuses}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", type=loopback_url)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--node", choices=("laptop", "instabox"), required=True)
    parser.add_argument("--require-vectors", action="store_true")
    parser.add_argument("--require-ollama", action="store_true")
    parser.add_argument("--require-catalog", action="store_true")
    args = parser.parse_args()
    with httpx.Client(base_url=args.url, trust_env=False, timeout=6) as client:
        result = check(
            client,
            cluster=args.cluster,
            node=args.node,
            require_vectors=args.require_vectors,
            require_ollama=args.require_ollama,
            require_catalog=args.require_catalog,
        )
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
