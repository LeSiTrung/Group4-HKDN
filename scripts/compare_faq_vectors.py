"""Run the optional FAQ ablation on a verified local embedding export."""

import json
import os
import sys
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.rag_service import VectorIndex, row_fingerprint

from scripts.compare_faq import (
    combine,
    corpus,
    labels,
    load_dataset,
    metrics,
    retrieve_knowledge,
)


def compare(index, rows, cases):
    results = []
    for code, question, expected in cases:
        result = retrieve_knowledge(question, rows, index)
        if result["degraded"]:
            raise RuntimeError("Vector retrieval degraded on " + code)
        ranked = result["ranked"]
        combined = combine(question, rows, ranked)
        results.append(
            {
                "id": code,
                "method": result["method"],
                "hybrid": metrics(expected, [row["id"] for row, _ in ranked]),
                "hybrid_multi": metrics(expected, combined["ids"]),
            }
        )
    return {
        "cases": results,
        "summary": {
            method: {
                key: round(mean(r[method][key] for r in results), 6)
                for key in ("hit1", "mrr3", "recall3", "all3")
            }
            for method in ("hybrid", "hybrid_multi")
        },
    }


def main():
    if not os.getenv("EMBEDDING_EXPORT") or os.getenv("QDRANT_URL"):
        raise SystemExit(
            "Set EMBEDDING_EXPORT and unset QDRANT_URL for an isolated local index."
        )
    rows = corpus()
    data, digest = load_dataset()
    groups, _ = labels(data, rows)
    with TemporaryDirectory() as work:
        index = VectorIndex(
            SimpleNamespace(data_dir=Path(work), testing=True, rag_fastembed_threads=2)
        )
        try:
            report = {
                "model_export": Path(os.environ["EMBEDDING_EXPORT"]).name,
                "dataset_sha256": digest,
                "rows_fingerprint": row_fingerprint(rows),
                "groups": {
                    key: compare(index, rows, cases) for key, cases in groups.items()
                },
            }
            print(json.dumps(report, ensure_ascii=True))
        finally:
            index.close()


if __name__ == "__main__":
    main()
