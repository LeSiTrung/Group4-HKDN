"""Answer routing and evidence ranking on small, independent guide snapshots."""

from types import SimpleNamespace

import pytest
from app.services import retrieval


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
        **changes,
    }


@pytest.mark.parametrize("score,expected", [(0.72, 2), (0.45, 1)])
def test_full_text_and_semantic_agreement_only_reorders_evidence(monkeypatch, score, expected):
    first = guide(1, "Bảng chỉ dẫn")
    second = guide(2, "Phân loại bản đồ", category="web_resources")
    rows = [first, second]
    monkeypatch.setattr(retrieval, "keyword_search", lambda *_: [(first, .55)])
    vectors = SimpleNamespace(search_chunks=lambda *_: [
        {"row": second, "score": score, "text": second["answer"]}
    ])
    found = retrieval.retrieve_knowledge("Phân loại bản đồ địa hình", rows, vectors)
    assert found["decision_ranked"][0][0] == first
    assert found["ranked"][0][0]["id"] == found["evidence"][0]["source_id"] == expected
    original = {row["id"]: value for row, value in found["decision_ranked"]}
    assert all(value <= original[row["id"]] for row, value in found["ranked"])
