"""Evaluate FAQ answers and retrieval offline with a local E5 export and UTH_TEST_PG.

Run from the repository root with python -m scripts.evaluate_answer_coverage
--export MODEL --output REPORT FILE [FILE ...]. Use --old72 for the study set.
"""

import argparse
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.main import create_app
from app.services import assistant, catalog, nearest_question, replies
from app.services.integrations import IntegrationError
from app.services.knowledge import published_rows
from app.services.meant import reply_as_meant
from fastapi.testclient import TestClient

from scripts import evaluate_rag_quality as rag
from scripts._postgres_test import postgres_fixture
from scripts.evaluate_retrieval_current import cases_for, study


@contextmanager
def offline(export):
    with ExitStack() as stack:
        stack.enter_context(
            patch.dict(
                os.environ, LLM_PROVIDER="none", ENABLE_VECTORS="false", ENABLE_HYBRID_SEARCH="true", QDRANT_URL=""
            )
        )
        stack.enter_context(patch("app.services.integrations._client", side_effect=IntegrationError("Offline")))
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        app = create_app(directory, testing=True, postgres_url=stack.enter_context(postgres_fixture()))
        stack.enter_context(TestClient(app))
        rag._seed_public_faq_packs(app)
        state = app.state
        rows = published_rows(state.db)
        state.vectors.close()
        state.vectors, _ = study.build_vector_index_from_export(rows, export, directory)
        state.settings = replace(state.settings, testing=False)
        state.vectors.prepare_books(lambda: catalog.semantic_catalog(state.db)[1])
        state.vectors.book_job.result()
        nearest_question.prepare(state)
        os.environ["ENABLE_VECTORS"] = "true"
        yield state, rows


def citation_ids(sources, refs):
    # Match the public citation as displayed. A page can describe several FAQs.
    # For shared references only credit complete excerpts, including merged ones.
    ids = set()
    for ref in sources:
        matches = [
            (key, item)
            for key, item in refs.items()
            if all(item.get(field) == ref.get(field) for field in ("title", "url", "checked_at"))
        ]
        for key, item in matches:
            if len(matches) == 1 or item.get("excerpt") and item["excerpt"] in ref.get("excerpt", ""):
                ids.add(key)
    return sorted(ids)


def page(url):
    return (url or "").split("#")[0]


def cites_page(case, response, entries):
    """Whether a cited page is the official page of an expected or alternate entry.

    Coded answers cite the library page itself, not the FAQ entry taken from it. The entries on opening
    hours come from two editions of one guide, so a question labelled with either accepts both.
    """
    wanted = [entries[key] for key in (*case["expected_ids"], *case.get("alt_ids", ())) if key in entries]
    if any(row.get("category") in ("hours", "hours_reference") for row in wanted):
        wanted += [row for row in entries.values() if row.get("category") in ("hours", "hours_reference")]
    pages = {page(row.get("source_url")) for row in wanted}
    return bool(pages.intersection(page(ref["url"]) for ref in response["sources"]))


def reply_kind(result):
    response = result["response"]
    if response["answer"].startswith(assistant.CLOSEST_GUIDE):
        return "closest_guide"
    return response["status"]


def score_reply(case, response, cited):
    facts = case.get("facts") or []
    return {
        "matched": len(set(case["expected_ids"]).intersection(cited)),
        "alt_matched": bool(set(case.get("alt_ids", ())).intersection(cited)),
        "all_facts": all(re.search(pattern, response["answer"].lower()) for pattern in facts) if facts else None,
    }


def measure(cases, state, rows, ids):
    refs = {ids[row["id"]]: replies.source(row) for row in rows}
    entries = {ids[row["id"]]: row for row in rows}
    results = []
    for case in cases:
        query = case["query"]
        expected = set(case["expected_ids"])
        start = perf_counter()
        # The chat endpoint rereads unresolved messages here. Measuring answer_question alone skips that step.
        # The endpoint also needs its own mark back, so a reply that drops it stops the measurement here.
        response = reply_as_meant(state, query, lambda text: {**assistant.answer_question(state, text), "_summary_question": text})
        response.pop("_summary_question")
        ms = round((perf_counter() - start) * 1000, 2)
        cited = citation_ids(response["sources"], refs)
        ranked = study.retrieve_knowledge(query, rows, state.vectors)["ranked"]
        top = [ids[row["id"]] for row, _ in ranked[:5]]
        results.append(
            {
                "id": case["id"],
                "query": query,
                "expected": sorted(expected),
                "cited": cited,
                **score_reply(case, response, cited),
                "page_matched": cites_page(case, response, entries),
                "top5": top,
                "ms": ms,
                "response": response,
            }
        )
    labeled = [r for r in results if r["expected"]]
    times = [r["ms"] for r in results]
    summary = {
        "p95_ms": round(quantiles(times, n=100, method="inclusive")[94], 2) if len(times) > 1 else times[0],
        "with_facts": sum(r["all_facts"] is not None for r in results),
        "all_facts": sum(r["all_facts"] is True for r in results),
        "helpful_including_alt": sum(bool(r["matched"] or r["alt_matched"]) for r in labeled),
        "official_page": sum(r["matched"] > 0 or r["alt_matched"] or r["page_matched"] for r in labeled),
        "wrong_by_kind": Counter(reply_kind(r) for r in labeled if not r["matched"]),
        "n": len(results),
        "reply_kinds": Counter(reply_kind(r) for r in results),
        "statuses": Counter(r["response"]["status"] for r in results),
        "helpful": sum(bool(r["matched"]) for r in labeled),
        "helpful_by_kind": Counter(reply_kind(r) for r in labeled if r["matched"]),
        "unsupported_by_kind": Counter(reply_kind(r) for r in results if not r["expected"]),
        "median_ms": median(r["ms"] for r in results),
    }
    if labeled:
        summary.update(
            citation_recall=mean(r["matched"] / len(r["expected"]) for r in labeled),
            all_cited=sum(r["matched"] == len(r["expected"]) for r in labeled),
            wrong_source=sum(reply_kind(r) == "answered" and not r["matched"] for r in labeled),
            hit1=mean(study.hit_at_k(r["expected"], r["top5"], 1) for r in labeled),
        )
        for k in (3, 5):
            summary[f"recall{k}"] = mean(study.recall_at_k(r["expected"], r["top5"], k) for r in labeled)
    return {"summary": summary, "questions": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--old72", action="store_true")
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.files and not args.old72:
        parser.error("Provide a JSON file or --old72")
    corpus = study.load_corpus_variant(full=True)
    sets = defaultdict(list)
    if args.old72:
        sets["old72"] = cases_for("old72", corpus)

    def resolve(prefixes):
        ids = []
        for prefix in prefixes:
            (key,) = [r["id"] for r in corpus if r["question"].startswith(prefix)]
            ids.append(key)
        return ids

    for path in args.files:
        for case in json.loads(path.read_text(encoding="utf-8-sig")):
            sets[case["split"]].append({
                **case,
                "expected_ids": resolve(case["expected_question_prefixes"]),
                "alt_ids": resolve(case.get("alt_question_prefixes", [])),
            })
    report = {}
    lookup = {r["question"]: r["id"] for r in corpus}
    with offline(args.export) as (state, rows):
        ids = {row["id"]: lookup[row["question"]] for row in rows}
        for name, cases in sets.items():
            report[name] = measure(cases, state, rows, ids)
            print(name, report[name]["summary"], flush=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
