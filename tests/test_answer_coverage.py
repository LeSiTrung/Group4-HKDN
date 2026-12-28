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
        depth=0,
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


def test_guide_requires_independent_topic_and_passage_evidence():
    atlas = guide(1, "Tra cứu bản đồ địa hình", answer="Bật lớp đường đồng mức.")
    query = "Tra cứu bản đồ địa hình trên OPAC để thấy đường đồng mức"
    assert retrieval.supported_guide(query, [atlas]) == atlas
    assert retrieval.supported_guide(query, [atlas, dict(atlas, id=2, answer="Khác")]) is None
    assert retrieval.supported_guide(query, [dict(atlas, answer="Chỉ có bản đồ.")]) is None
    assert retrieval.supported_guide(query, [dict(atlas, source_url="")]) is None
    assert retrieval.supported_guide(query, [dict(atlas, status="needs_confirmation")]) is None
    for category in ("fees", "policy", "hours", "hours_reference", "renewal"):
        assert retrieval.supported_guide(query, [dict(atlas, category=category)]) is None


def test_existing_guide_needs_a_distinct_supported_second_clause():
    atlas = guide(1, "Bản đồ địa hình trên OPAC", answer="Bật lớp đường đồng mức.")
    periodical = guide(2, "Tra cứu tạp chí", answer="Chọn số đặc biệt.")
    rows = [atlas, periodical]
    first = "Bản đồ địa hình trên OPAC xem đường đồng mức ở đâu"
    ctx = turn(first + ", tra cứu tạp chí số đặc biệt thế nào?", rows)
    reply = assistant._specific_guides(ctx, rows, atlas)
    assert reply["status"] == "answered"
    assert all(row["answer"] in reply["answer"] for row in rows)
    for second in (first, "tôi muốn thuê máy chiếu", "gia hạn tạp chí số đặc biệt"):
        assert assistant._specific_guides(turn(first + ", " + second, rows), rows, atlas) is None
    assert assistant._specific_guides(ctx, rows, guide(3, "Bản đồ khác")) is None


def test_shared_reference_only_identifies_rows_with_visible_excerpts():
    from scripts.evaluate_answer_coverage import citation_ids

    page = {"url": "https://example.org/guide", "title": "Guide", "checked_at": "2026-01-01"}
    refs = {1: {**page, "excerpt": "First"}, 2: {**page, "excerpt": "Second"}}
    assert citation_ids([page], refs) == []
    assert citation_ids([{**page, "excerpt": "Second"}], refs) == [2]
    assert citation_ids([{**page, "excerpt": "First\nSecond"}], refs) == [1, 2]


def test_matching_search_terms_do_not_make_an_external_tool_in_scope():
    row = guide(1, "Lọc kết quả nhiều điều kiện", answer="Chọn trường dữ liệu để kết hợp nhiều điều kiện.")
    question = "Lọc kết quả nhiều điều kiện theo trường dữ liệu trong Excel?"
    assert retrieval.supported_guide(question, [row]) == row
    assert assistant._specific_guides(turn(question, [row]), [row]) is None


def test_specific_resource_cannot_override_access_notice():
    notice = guide(1, "ProQuest từ xa", category="resources", status="needs_confirmation")
    named = guide(2, "ProQuest tài liệu kỹ thuật", category="web_resources", answer="Đọc bài nghiên cứu.")
    reply = assistant._named_resource_reply(
        [notice, named], [], "proquest tai lieu ky thuat doc bai nghien cuu"
    )
    assert reply["status"] == "needs_confirmation"
    assert notice["answer"] in reply["answer"]


def test_tentative_alternative_and_facts_are_independent(monkeypatch):
    from scripts import evaluate_answer_coverage as coverage

    guide = {"id": 2, "title": "Guide", "url": "test"}
    reply = {
        "status": "needs_confirmation",
        "answer": coverage.assistant.CLOSEST_GUIDE + "Trang 12. Năm 2024",
        "sources": [guide],
    }
    monkeypatch.setattr(coverage.assistant, "answer_question", lambda *_: reply)
    monkeypatch.setattr(coverage, "reply_as_meant", lambda _, message, answer: answer(message))
    monkeypatch.setattr(coverage.replies, "source", lambda row: row)
    monkeypatch.setattr(coverage.study, "retrieve_knowledge", lambda *_: {"ranked": []})
    case = {"id": "one", "query": "?", "expected_ids": [1], "alt_ids": [2], "facts": [r"trang \d+", "năm 2024"]}

    summary = coverage.measure(
        [case, dict(case, id="two", expected_ids=[2], facts=["trang", "2025"])],
        SimpleNamespace(vectors=None), [guide], {2: 2},
    )["summary"]
    assert summary["with_facts"] == 2
    assert summary["all_facts"] == summary["helpful"] == summary["all_cited"] == 1
    assert summary["helpful_including_alt"] == 2
    assert summary["wrong_source"] == 0
    assert summary["wrong_by_kind"] == summary["helpful_by_kind"] == {"closest_guide": 1}
    assert coverage.score_reply({"expected_ids": []}, reply, [])["all_facts"] is None


def test_paired_guides_need_two_topics_and_current_sources(monkeypatch):
    monkeypatch.setenv("ENABLE_VECTORS", "true")
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "true")
    rows = [
        guide(1, "Xem bản đồ địa hình trên OPAC", answer="Chọn lớp đường đồng mức."),
        guide(2, "Thư viện có kho báo điện tử?", answer="Mở kho báo điện tử.", status="needs_confirmation"),
    ]
    ctx = turn("Xem bản đồ địa hình trên OPAC? Thư viện có kho báo điện tử?", rows)
    ctx.original_question = ctx.question
    ctx.state = SimpleNamespace(settings=SimpleNamespace(testing=False), db=None)
    monkeypatch.setattr(assistant, "published_rows", lambda *args, **kwargs: rows)
    reply = assistant._paired_guides(ctx)
    assert reply["status"] == "needs_confirmation"
    assert reply["answer"].startswith(assistant.CLOSEST_GUIDE)
    assert all(row["answer"] in reply["answer"] for row in rows)
    assert "xác nhận" in reply["answer"]
    assert "review" not in reply["sources"][1]
    assert reply["sources"][1]["excerpt"] == rows[1]["answer"]
    assert assistant.source(dict(rows[1], answer="đ" * 421))["excerpt"] == "đ" * 420 + "…"
    monkeypatch.setattr(assistant, "published_rows", lambda *args, **kwargs: rows[:1])
    assert assistant._paired_guides(ctx) is None


def test_phrase_support_excludes_conflicts_sensitive_and_incidental_mentions():
    atlas = guide(1, "OPAC có bản đồ địa hình?", answer="Mở lớp đường đồng mức.")
    question = "OPAC hiển thị bản đồ địa hình và đường đồng mức?"
    assert retrieval.clause_guide(question, [atlas], independent=True) == atlas
    assert retrieval.clause_guide("OPAC có bản đồ địa hình?", [atlas], independent=True) is None
    assert retrieval.clause_guide(question, [atlas, dict(atlas, id=2)]) is None
    assert retrieval.clause_guide(question, [dict(atlas, category="fees")]) is None
    assert retrieval.clause_guide(question, [dict(atlas, source_url="")]) is None


@pytest.mark.parametrize("question", [
    "Tôi đang nợ bao nhiêu phí? Thư viện có kho báo điện tử?",
    "Giải bài tập OPAC và kho báo điện tử của thư viện",
    "Tôi đang mượn những sách nào?",
    "Phí truy cập ProQuest và STINET là bao nhiêu?",
])
def test_early_guides_leave_account_fees_and_outside_tasks_alone(question, monkeypatch):
    monkeypatch.setenv("ENABLE_VECTORS", "true")
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "true")
    ctx = turn(question, [])
    ctx.original_question = question
    ctx.state = SimpleNamespace(settings=SimpleNamespace(testing=False))
    ctx.published_rows = lambda: pytest.fail("Must defer before matching sources")
    assert assistant._explicit_guides(ctx, list) is None
