"""A guide offered after abstention must be relevant, current and visibly tentative."""

from types import SimpleNamespace

import pytest
from app.services import assistant, retrieval


@pytest.fixture
def guide():
    return {
        "id": 1,
        "question": "Thư viện có bản đồ địa hình không?",
        "answer": "Mở lớp địa hình trong bộ bản đồ.",
        "aliases": [],
        "keywords": [],
        "category": "resources",
        "status": "reviewed_public",
        "published": True,
        "source_url": "https://example.org/map",
        "source_title": "Atlas",
        "checked_at": "2026-01-01",
    }


def found(guide, score=0.6):
    return {"ranked": [(guide, 1)], "semantic_leads": [(guide, score)], "degraded": False}


@pytest.mark.parametrize("score,runner,accepted", [(0.7, 0.55, True), (0.7, 0.65, False), (0.6, 0.45, False)])
def test_raw_margin_is_between_distinct_current_guides(monkeypatch, guide, score, runner, accepted):
    other = dict(guide, id=2, question="Tập bản đồ", answer="Tra cứu địa danh.")
    rows = [guide, other]
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "true")
    monkeypatch.setattr(retrieval, "keyword_search", lambda *_: [(other, 0.7)])
    monkeypatch.setattr(retrieval, "_bm25_rank", lambda *_: [2, 1])
    hits = [
        {"row": row, "text": row["answer"], "score": value}
        for row, value in [(dict(guide, answer="Cũ"), 1), (guide, score), (guide, score), (other, runner)]
    ]
    vectors = SimpleNamespace(search_chunks=lambda *_: hits)
    question = "Có atlas địa hình?"
    result = retrieval.retrieve_knowledge(question, rows, vectors)
    assert result["semantic_leads"] == ((guide, score), (other, runner))
    assert retrieval.closest_guide(question, rows, result) == (guide if accepted else None)


def test_lexical_support_needs_a_phrase_and_overlap(guide):
    result = dict(found(guide), semantic_leads=[])
    assert retrieval.closest_guide("mo lop dia hinh trong bo ban do", [guide], result) == guide
    assert retrieval.closest_guide("địa hình", [guide], result) is None
    assert retrieval.closest_guide("bộ hình lớp mở địa", [guide], result) is None
    assert retrieval.closest_guide("địa hình", [guide], found(guide, 0.5)) == guide
    query = "Tôi muốn in màu địa hình"
    assert retrieval.closest_guide(query, [guide], found(guide), ["In màu thế nào?"]) is None


@pytest.mark.parametrize("category", ["fees", "policy", "hours", "renewal", "hours_reference"])
def test_sensitive_categories_never_become_suggestions(guide, category):
    row = dict(guide, category=category)
    assert retrieval.closest_guide(row["question"], [row], found(row)) is None


@pytest.fixture
def turn(monkeypatch, guide):
    monkeypatch.setenv("ENABLE_VECTORS", "true")
    monkeypatch.setenv("ENABLE_HYBRID_SEARCH", "true")
    monkeypatch.setattr(assistant, "published_rows", lambda *args, **kwargs: [guide])
    state = SimpleNamespace(settings=SimpleNamespace(testing=False), db=None)

    def build(question, history=None):
        return assistant.Turn(state, question, question, question, retrieval.normalize(question),
                              history, None, None, None, None, 0, lambda: [guide])
    return build


def test_pending_notice_link_and_alternative_survive(guide, turn, monkeypatch):
    guide["status"] = "needs_confirmation"
    ctx = turn("Thư viện có atlas địa hình?")
    fallback = assistant.result("Chọn", "clarify", suggestions=[guide["question"], "Liên hệ thủ thư"])
    reply = assistant._suggest_guide(ctx, fallback, found(guide))
    assert reply["status"] == "needs_confirmation"
    assert reply["answer"].startswith(assistant.CLOSEST_GUIDE)
    assert guide["answer"] in reply["answer"] and "xác nhận" in reply["answer"]
    assert reply["sources"] == [assistant.source(guide)]
    assert reply["suggestions"] == ["Liên hệ thủ thư"]
    monkeypatch.setattr(assistant, "published_rows", lambda *args, **kwargs: [])
    assert assistant._suggest_guide(ctx, fallback, found(guide)) is fallback


@pytest.mark.parametrize("question", [
    "Thời tiết địa hình miền núi",
    "Giải bài tập địa hình thư viện",
    "Thư viện có phí sử dụng bản đồ địa hình không?",
    "Gia hạn bản đồ địa hình thư viện",
    "Đặt trước bản đồ địa hình trên OPAC",
    "Đăng ký mượn bản đồ địa hình của thư viện",
    "Tài khoản thư viện để mở bản đồ địa hình",
    "Giờ mở cửa thư viện bản đồ địa hình",
])
def test_redirects_and_policy_are_preserved(turn, guide, question):
    fallback = assistant.library_redirect(question)
    assert assistant._suggest_guide(turn(question), fallback, found(guide)) is fallback


def test_search_followup_conflict_and_degradation_are_preserved(turn, guide):
    question = "Tìm sách về dịch vụ bản đồ địa hình"
    reply = assistant.result("Không có sách", "not_found", mode="catalog")
    assert assistant._suggest_guide(turn(question), reply, found(guide)) is reply
    ctx = turn(guide["question"], history=[{"role": "user", "content": "Còn gì nữa?"}])
    reply = assistant.result("Hỏi lại", "clarify")
    assert assistant._suggest_guide(ctx, reply, found(guide)) is reply
    assert retrieval.closest_guide(question, [guide], dict(found(guide), degraded=True)) is None
    conflict = dict(guide, id=2, answer="Khác")
    assert retrieval.closest_guide(question, [guide, conflict], found(guide)) is None


def test_missing_book_and_sensitive_dead_ends_need_both_searches(turn, guide, monkeypatch):
    guide.update(question="Mượn bản đồ địa hình có phải đóng phí không?", answer="Phí mượn bản đồ chưa được xác nhận.",
                 category="fees", status="needs_confirmation")
    other = dict(guide, id=2, question="Tập bản đồ", answer="Tra cứu địa danh.")
    monkeypatch.setattr(assistant, "published_rows", lambda *args, **kwargs: [guide, other])
    ctx = turn("Thư viện có tính phí bản đồ địa hình không?")
    reply = assistant.result("Không có sách", "not_found", mode="catalog")
    for lead, offered in ((guide, True), (other, False)):
        monkeypatch.setattr(retrieval, "_bm25_rank", lambda *_, lead=lead: [lead["id"], 1])
        got = assistant._suggest_guide(ctx, reply, found(guide))
        assert (got is not reply) is offered
        if offered:
            assert got["status"] == "needs_confirmation" and got["answer"].startswith(assistant.CLOSEST_GUIDE)
    monkeypatch.setattr(retrieval, "_bm25_rank", lambda *_: [1])
    assert assistant._suggest_guide(ctx, reply, found(guide, 0.4)) is reply
    found_books = assistant.result("Có sách", "answered", mode="catalog")
    assert assistant._suggest_guide(ctx, found_books, found(guide)) is found_books
