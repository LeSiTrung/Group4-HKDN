"""Answer routing and evidence ranking on small, independent guide snapshots."""

from types import SimpleNamespace

import pytest
from app.services import assistant, retrieval


def guide(key, question, **changes):
    return {
        "id": key,
        "question": question,
        "answer": question,
        "aliases": [],
        "keywords": [],
        "category": "opac",
        "status": "reviewed_public",
        "source_url": "https://example.org/guide",
        "source_title": "Guide",
        "checked_at": "2026-01-01",
        "published": True,
        **changes,
    }


@pytest.mark.parametrize("score,expected", [(0.72, 2), (0.45, 1)])
def test_full_text_and_semantic_agreement_only_reorders_evidence(monkeypatch, score, expected):
    first = guide(1, "Bảng chỉ dẫn")
    second = guide(2, "Phân loại bản đồ", category="web_resources")
    rows = [first, second]
    monkeypatch.setattr(retrieval, "keyword_search", lambda *_: [(first, 0.55)])
    vectors = SimpleNamespace(
        search_chunks=lambda *_: [{"row": second, "score": score, "text": second["answer"]}]
    )
    found = retrieval.retrieve_knowledge("Phân loại bản đồ địa hình", rows, vectors)
    assert found["decision_ranked"][0][0] == first
    assert found["ranked"][0][0]["id"] == found["evidence"][0]["source_id"] == expected
    original = {row["id"]: value for row, value in found["decision_ranked"]}
    assert all(value <= original[row["id"]] for row, value in found["ranked"])


def turn(question, rows):
    return SimpleNamespace(
        question=question,
        intent_q=retrieval.normalize(question),
        history=None,
        unquoted=question,
        raw_opac_id=None,
        book_id=None,
        published_rows=lambda: rows,
    )


def test_branch_totals_keep_the_directory_and_pending_review():
    rows = [
        guide(
            n,
            f"Cơ sở {n} có mấy chỗ ngồi?",
            category="facilities",
            answer=f"{n}00 chỗ ngồi.",
            status="needs_confirmation",
        )
        for n in [1, 2]
    ]
    where = {"answer": "Tầng B", "status": "answered", "sources": [{"title": "Directory"}]}
    ctx = turn("Sức chứa của phòng đọc cơ sở 2?", rows)
    reply = assistant._campus_capacity(ctx, where)
    assert reply["status"] == "needs_confirmation"
    assert "Tầng B" in reply["answer"] and "200" in reply["answer"] and "100" not in reply["answer"]
    assert len(reply["sources"]) == 2
    rows.append(dict(rows[1], id=3, answer="Khác"))
    assert assistant._campus_capacity(ctx, where) is None


@pytest.mark.parametrize(
    "query",
    [
        "Còn bao nhiêu chỗ ngồi cơ sở 1?",
        "Cơ sở 1 có bao nhiêu máy tính trống?",
        "Sức chứa tại cơ sở 1 và 2?",
        "Sức chứa cơ sở 1 và phí đăng ký?",
        "Cơ sở 1 có bao nhiêu máy tính?",
    ],
)
def test_branch_totals_need_complete_relevant_evidence(query):
    row = guide(1, "Cơ sở 1 có mấy chỗ ngồi?", category="facilities")
    assert assistant._campus_capacity(turn(query, [row]), None) is None
