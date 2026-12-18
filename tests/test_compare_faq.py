import csv
import json

import pytest

from scripts.compare_faq import (
    bm25,
    corpus,
    experiment,
    markdown,
    metrics,
    review_sheet,
)


def test_distinct_source_metrics():
    assert metrics([3, 4], [9, 3, 3, 8, 4]) == {
        "hit1": 0,
        "mrr3": 0.5,
        "recall3": 0.5,
        "all3": 0,
        "top3": [9, 3, 8],
        "missing": [4],
    }
    assert metrics([3], [])["recall3"] == 0
    assert metrics([3, 4], [4, 3])["all3"] == 1
    with pytest.raises(ValueError):
        metrics([], [1])


def test_bm25_ties_and_vietnamese():
    assert bm25([])("x") == []
    search = bm25(
        [
            {"id": i, "question": "Đọc sách", "aliases": [], "keywords": [], "answer": "học phí"}
            for i in (9, 2)
        ]
    )
    assert search("hoc phi") == [2, 9]
    assert search("zzz") == []


def test_frozen_population_is_accounted_for(tmp_path):
    report = experiment()
    frozen = report["groups"]["frozen"]["cases"]
    assert len(frozen) == 13
    assert len({c["id"] for c in frozen} | set(report["excluded"])) == 20
    assert len(report["groups"]["dev"]["cases"]) == 20
    for case in frozen:
        assert all(str(i) in report["inventory"] for i in case["expected"])
        assert set(case["scores"]) == {"keyword", "bm25", "pipeline", "fusion", "multi"}
    assert markdown(json.loads(json.dumps(report))) == markdown(report)
    path = tmp_path / "review.csv"
    review_sheet(report, corpus(), path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header, *rows = csv.reader(stream)
    assert len(header) == 7
    expected = {f"{c['id']}-{i}" for c in frozen for i in c["expected"]}
    assert expected <= {row[0] for row in rows}
    assert len(rows) == len({row[0] for row in rows})
    assert all(row[-2:] == ["", ""] for row in rows)


def test_joint_answer_requires_each_part_and_consistent_reviewed_sources():
    from app.services.multi_source import combine, joint_answer

    rows = [
        {
            "id": i,
            "question": q,
            "aliases": [],
            "keywords": [],
            "answer": q,
            "status": "reviewed_public",
            "category": "opac",
        }
        for i, q in enumerate(["Tìm theo tác giả", "Tra cứu nhan đề"], 1)
    ]
    question = "Tìm theo tác giả? Tra cứu nhan đề?"
    assert joint_answer(question, rows, []) == rows
    assert not joint_answer(question + " Bánh kem?", rows, [])
    assert combine("Tìm tác giả? " * 6, rows, [])["overflow"]
    assert not joint_answer(question, rows + [dict(rows[0], id=3, answer="Khác")], [])
    rows[1]["status"] = "needs_confirmation"
    assert not joint_answer(question, rows, [])


def test_ambiguous_parts_do_not_pick_an_arbitrary_source():
    from app.services.multi_source import combine, joint_answer

    rows = [
        {
            "id": i,
            "question": q,
            "aliases": [],
            "keywords": [],
            "answer": q,
            "status": "reviewed_public",
            "category": "opac",
        }
        for i, q in enumerate(
            ["Tìm tác giả sách", "Tìm tác giả báo", "Tra cứu nhan đề"], 1
        )
    ]
    query = "Tìm tác giả? Tra cứu nhan đề?"
    for order in (rows, rows[::-1]):
        first = combine(query, order, [])["coverage"][0]
        assert first["ambiguous"] and first["id"] is None
        assert joint_answer(query, order, []) == []


def test_related_guide_is_unique_and_reviewed():
    from app.services.multi_source import related_guide

    anchor = {"id": 1, "category": "opac", "question": "Không có kết quả?"}
    guide = {
        "id": 2,
        "category": "opac",
        "question": "Tìm theo tác giả hoặc nhan đề",
        "status": "verified",
    }
    query = "OPAC báo 0 kết quả"
    assert related_guide(query, [guide], [anchor]) == guide
    assert related_guide(query, [guide, dict(guide, id=3)], [anchor]) is None
    assert (
        related_guide(query, [dict(guide, status="needs_confirmation")], [anchor])
        is None
    )
    assert related_guide("Làm sao mượn sách?", [guide], [anchor]) is None
