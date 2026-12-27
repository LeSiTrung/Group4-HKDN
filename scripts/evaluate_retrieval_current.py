"""Offline comparison on all public FAQs. Run with python -m scripts.evaluate_retrieval_current."""

import argparse
import json
import tempfile
from pathlib import Path
from statistics import mean

from scripts import evaluate_ablation as study

DATA = [
    study.ROOT / f"tests/evaluation/retrieval-{name}-2026-12-28.json"
    for name in ("blind", "confirm")
]


def cases_for(split, rows):
    if split == "old72":
        original = study.load_faq_corpus()
        if rows[: len(original)] != original:
            raise ValueError("Study FAQ IDs changed")
        return study.load_benchmark(original)["groups"]["all_pooled_with_v2"]
    cases = []
    for case in [
        c for p in DATA if p.exists() for c in json.loads(p.read_text(encoding="utf-8"))
    ]:
        if case["split"] != split:
            continue
        expected = []
        for prefix in case["expected_question_prefixes"]:
            (row_id,) = [r["id"] for r in rows if r["question"].startswith(prefix)]
            expected.append(row_id)
        cases.append({**case, "expected_ids": expected})
    return cases


def compare(cases, rows, vectors):
    scores = {name: [] for name in ("hybrid", "keyword_plus", "vector", "keyword")}
    misses = []
    for case in cases:
        query, expected = case["query"], case["expected_ids"]
        expanded = study.expand_library_terms(query)
        hybrid = study.retrieve_knowledge(query, rows, vectors=vectors)
        results = {
            "hybrid": hybrid["ranked"],
            "keyword_plus": study.retrieve_knowledge(query, rows)["ranked"],
            "vector": vectors.search(expanded, rows),
            "keyword": study.keyword_search(expanded, rows),
        }
        top = {}
        for name, hits in results.items():
            ranking = study.dedupe_ranking([r["id"] for r, _ in hits])
            top[name] = ranking[:5]
            scores[name].append(
                (
                    study.recall_at_k(expected, ranking, 5),
                    study.hit_at_k(expected, ranking, 1),
                )
            )
        if scores["hybrid"][-1][0] < 1:
            losses = [
                name
                for name, values in scores.items()
                if values[-1][0] > scores["hybrid"][-1][0]
            ]
            misses.append(
                {
                    "id": case["id"],
                    "query": query,
                    "expected": expected,
                    "channels": hybrid["channels"],
                    "top5": top,
                    "worse_than": losses,
                }
            )
    metrics = {}
    for name, values in scores.items():
        recall, hit = zip(*values, strict=True)
        metrics[name] = {"recall5": mean(recall), "hit1": mean(hit)}
        if name != "hybrid":
            delta = [h[0] - r for h, r in zip(scores["hybrid"], recall, strict=True)]
            metrics[name]["hybrid_vs"] = {
                "better": sum(d > 0 for d in delta),
                "worse": sum(d < 0 for d in delta),
                "same": delta.count(0),
            }
    return {
        "n": len(cases),
        "metrics": metrics,
        "worse": [m["id"] for m in misses if m["worse_than"]],
        "misses": misses,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--splits",
        nargs="+",
        choices=["old72", "dev", "blind", "confirm"],
        default=["old72", "dev"],
    )
    args = parser.parse_args()
    rows = study.load_corpus_variant(full=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        vectors, meta = study.build_vector_index_from_export(
            rows, args.export, Path(tmp)
        )
        try:
            report = {
                "model": meta["model_name"],
                "corpus": study.canonical_sha256(rows),
                "rows": len(rows),
            }
            for split in dict.fromkeys(args.splits):
                result = compare(cases_for(split, rows), rows, vectors)
                report[split] = result
                print(split, result["metrics"], result["worse"])
                args.output.write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
        finally:
            vectors.close()


if __name__ == "__main__":
    main()
