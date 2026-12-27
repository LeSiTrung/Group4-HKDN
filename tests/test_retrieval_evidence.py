"""Evidence selection must not change the confidence used for direct replies."""

import json
from types import SimpleNamespace

import pytest
from app.services import retrieval

from scripts import evaluate_retrieval_current as evaluation


def faq(key, question):
    return {
        "id": key,
        "question": question,
        "keywords": [],
        "aliases": [],
        "answer": question,
        "category": "facilities",
        "status": "reviewed_public",
    }


@pytest.fixture
def rows():
    return [
        faq(90, "Atlas Bắc Cực"),
        faq(25, "Máy in laser"),
        faq(34, "Máy quét tài liệu"),
        faq(62, "Bản đồ Atlas"),
    ]


def semantic(*hits):
    return SimpleNamespace(
        search_chunks=lambda *args: [
            {"row": row, "score": score, "text": row["answer"]} for row, score in hits
        ]
    )


@pytest.mark.parametrize("join", [" với ", " còn ", ", ", " va ", "; "])
def test_multiple_clauses_supply_evidence_without_raising_confidence(rows, join):
    query = join.join(row["question"] for row in rows[:3])
    found = retrieval.retrieve_knowledge(query, rows, semantic((rows[0], 0.75)))
    assert found["decision_ranked"] == [(rows[0], 0.75)]
    assert [row for row, _ in found["ranked"]] == rows[:3]
    assert all(score < 0.5 for _, score in found["ranked"][1:])
    assert [item["text"] for item in found["evidence"]] == [
        r["answer"] for r in rows[:3]
    ]


def test_full_text_needs_an_anchor_and_metadata_support(rows):
    question = "Atlas Bắc Cực và máy in laser"
    # These narrow services have no whole-query match. BM25 alone cannot answer.
    empty = retrieval.retrieve_knowledge(question, rows)
    assert empty["ranked"] == empty["evidence"] == []
    rows[3]["answer"] = "Máy in laser"
    found = retrieval.retrieve_knowledge(
        "Máy in laser dùng loại mực gì", rows, semantic((rows[0], 0.6))
    )
    assert rows[3] not in [row for row, _ in found["ranked"]]


def test_split_work_is_bounded_and_exact_matches_are_untouched(rows, monkeypatch):
    calls = []
    search = retrieval._bm25_rank

    def record(query, snapshot):
        # The existing lexical fallback searches a separate service-filtered snapshot.
        if snapshot == rows:
            calls.append(query)
        return search(query, snapshot)

    monkeypatch.setattr(retrieval, "_bm25_rank", record)
    query = "; ".join(row["question"] for row in rows)
    rows[0]["aliases"] = [query]
    result = retrieval.retrieve_knowledge(query, rows)
    assert result["ranked"] == result["decision_ranked"] == [(rows[0], 10)]
    assert not calls
    rows[0]["aliases"].clear()
    retrieval.retrieve_knowledge(query, rows, semantic((rows[0], 0.75)))
    assert len(calls) == 4  # three clauses and the complete request


def test_semantic_candidates_keep_current_rows_and_disabled_lexical_stays_off(
    rows, monkeypatch
):
    query = "Atlas Bắc Cực, máy in laser"
    stale = dict(rows[1], answer="Former answer")
    vectors = semantic((rows[0], 0.7), (stale, 0.65), (rows[2], 0.62))
    result = retrieval.retrieve_knowledge(query, rows, vectors)
    assert [row for row, _ in result["ranked"]] == [rows[0], rows[2], rows[1]]
    assert all(e["text"] != stale["answer"] for e in result["evidence"])
    monkeypatch.setenv("RRF_WEIGHT_LEXICAL", "0")
    result = retrieval.retrieve_knowledge(query, rows, vectors)
    assert [row for row, _ in result["ranked"]] == [rows[0], rows[2]]


def test_report_compares_both_cutoffs_against_frozen_keyword_plus(
    tmp_path, monkeypatch
):
    rows = [faq(i, f"Guide {i}") for i in range(1, 7)]
    monkeypatch.setattr(evaluation, "DATA", tmp_path)
    path = tmp_path / "retrieval-final-2026-12-28.json"
    path.write_text(
        json.dumps(
            [
                {
                    "split": "final",
                    "query": "example",
                    "id": "example",
                    "expected_question_prefixes": ["Guide 4", "Guide 6"],
                }
            ]
        ),
        encoding="utf-8",
    )
    cases = evaluation.cases_for("final", rows)
    original = [(row, 0.5) for row in rows]

    def retrieve(query, rows, vectors=None):
        return {
            "decision_ranked": original,
            "ranked": original[3:] if vectors else original[5:],
            "channels": {},
        }

    monkeypatch.setattr(evaluation.study, "retrieve_knowledge", retrieve)
    vectors = SimpleNamespace(search=lambda *args: [])
    report = evaluation.compare(cases, rows, vectors)
    metrics = report["metrics"]
    assert metrics["keyword_plus"]["mrr"] == 0.25
    assert metrics["keyword_plus"]["recall3"] == 0
    assert metrics["keyword_plus"]["recall5"] == 0.5
    assert metrics["offline"]["hit1"] == 1
    assert metrics["hybrid"]["recall3"] == 1
    assert metrics["keyword_plus"]["hybrid_vs"]["recall5"]["better"] == 1
    assert report["questions"][0]["hybrid_vs"]["previous"]["recall3"] == "better"
