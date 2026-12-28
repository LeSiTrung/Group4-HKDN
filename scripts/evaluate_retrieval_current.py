"""Offline comparison on all public FAQs. Run with python -m scripts.evaluate_retrieval_current."""

import argparse
import json
import tempfile
from pathlib import Path
from statistics import mean

from scripts import evaluate_ablation as study

DATA = study.ROOT / "tests/evaluation"


def cases_for(split, rows):
    if split == "old72":
        original = study.load_faq_corpus()
        if rows[: len(original)] != original:
            raise ValueError("Study FAQ IDs changed")
        return study.load_benchmark(original)["groups"]["all_pooled_with_v2"]
    # Dev and blind share a file. Only open the explicitly requested data.
    name = "blind" if split == "dev" else split
    path = DATA / f"retrieval-{name}-2026-12-28.json"
    if split in ("answer_final_2", "answer_final_3", "answer_final_4"):
        path = DATA / f"answers-final-{split[-1]}-2026-12-28.json"
    cases = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        # Questions the FAQs do not answer have no source to retrieve.
        if case["split"] != split or not case["expected_question_prefixes"]:
            continue
        expected = []
        for prefix in case["expected_question_prefixes"]:
            (row_id,) = [r["id"] for r in rows if r["question"].startswith(prefix)]
            expected.append(row_id)
        cases.append({**case, "expected_ids": expected})
    if not cases:
        raise ValueError(f"No cases for {split} in {path}")
    return cases


def _metrics(expected, ranking):
    return {
        "recall3": study.recall_at_k(expected, ranking, 3),
        "recall5": study.recall_at_k(expected, ranking, 5),
        "hit1": study.hit_at_k(expected, ranking, 1),
        "mrr": study.reciprocal_rank(expected, ranking),
    }


def _compare(value, baseline):
    if value == baseline:
        return "same"
    return "better" if value > baseline else "worse"


def compare(cases, rows, vectors):
    questions = []
    for case in cases:
        query, expected = case["query"], case["expected_ids"]
        expanded = study.expand_library_terms(query)
        hybrid = study.retrieve_knowledge(query, rows, vectors=vectors)
        offline = study.retrieve_knowledge(query, rows)
        # The confidence ranking is the complete bffe977 pipeline, including
        # related guides and the semantic top-five reservation, before expansion.
        results = {
            "hybrid": hybrid["ranked"],
            "previous": hybrid["decision_ranked"],
            "keyword_plus": offline["decision_ranked"],
            "vector": vectors.search(expanded, rows),
            "keyword": study.keyword_search(expanded, rows),
            "offline": offline["ranked"],
        }
        top, scores, comparisons = {}, {}, {}
        for name, hits in results.items():
            ranking = study.dedupe_ranking([r["id"] for r, _ in hits])
            top[name] = ranking[:5]
            scores[name] = _metrics(expected, ranking)
            if name != "hybrid":
                comparisons[name] = {
                    key: _compare(scores["hybrid"][key], scores[name][key])
                    for key in ("recall3", "recall5")
                }
        questions.append(
            {
                "id": case["id"],
                "query": query,
                "expected": expected,
                "channels": hybrid["channels"],
                "top5": top,
                "scores": scores,
                "hybrid_vs": comparisons,
            }
        )

    metrics = {}
    for name, values in questions[0]["scores"].items():
        metrics[name] = {
            key: mean(q["scores"][name][key] for q in questions) for key in values
        }
        if name == "hybrid":
            continue
        metrics[name]["hybrid_vs"] = {}
        for key in ("recall3", "recall5"):
            outcomes = [q["hybrid_vs"][name][key] for q in questions]
            metrics[name]["hybrid_vs"][key] = {
                label: outcomes.count(label) for label in ("better", "worse", "same")
            }
    return {
        "n": len(questions),
        "metrics": metrics,
        "worse": {
            key: [
                q["id"]
                for q in questions
                if any(result[key] == "worse" for result in q["hybrid_vs"].values())
            ]
            for key in ("recall3", "recall5")
        },
        "questions": questions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--splits",
        nargs="+",
        choices=["old72", "dev", "blind", "confirm", "final", "answer_final_2", "answer_final_3", "answer_final_4"],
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
