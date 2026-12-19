"""Unit and fast offline/mock-vector smoke tests for scripts/evaluate_ablation.py."""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.services.rag_service import normalize

from scripts import evaluate_ablation as ab

# ---------------------------------------------------------------------------
# 1. Exact Mathematical Correctness of IR Metrics
# ---------------------------------------------------------------------------


def test_recall_at_k_single_and_multi_relevant():
    assert ab.recall_at_k([10], [10, 2, 3], k=5) == pytest.approx(1.0)
    assert ab.recall_at_k([10], [1, 2, 3, 4, 5, 10], k=5) == pytest.approx(0.0)
    # Multi-relevant: 2 of 3 found in top 5
    assert ab.recall_at_k([1, 2, 3], [9, 2, 8, 3, 7, 1], k=5) == pytest.approx(2.0 / 3.0)
    # Duplicate IDs in ranking must not double-count or steal top-k slots
    assert ab.recall_at_k([1, 2], [9, 9, 9, 1, 2], k=3) == pytest.approx(1.0)
    # Empty ranking
    assert ab.recall_at_k([1, 2], [], k=5) == pytest.approx(0.0)


def test_recall_at_k_validation():
    with pytest.raises(ValueError, match="positive"):
        ab.recall_at_k([1], [1], k=0)
    with pytest.raises(ValueError, match="empty"):
        ab.recall_at_k([], [1], k=5)


def test_reciprocal_rank_full_and_truncated():
    assert ab.reciprocal_rank([5], [5, 1, 2]) == pytest.approx(1.0)
    assert ab.reciprocal_rank([5], [1, 5, 2]) == pytest.approx(0.5)
    # Multi-relevant uses the highest-ranked (first) relevant item
    assert ab.reciprocal_rank([4, 5], [1, 2, 5, 4]) == pytest.approx(1.0 / 3.0)
    # Relevant at rank 7: full MRR = 1/7, MRR@5 = 0.0
    ranking = [10, 11, 12, 13, 14, 15, 99]
    assert ab.reciprocal_rank([99], ranking, k=None) == pytest.approx(1.0 / 7.0)
    assert ab.reciprocal_rank([99], ranking, k=5) == pytest.approx(0.0)
    # Duplicates removed before rank calculation
    assert ab.reciprocal_rank([99], [10, 10, 99], k=5) == pytest.approx(0.5)
    # Empty ranking
    assert ab.reciprocal_rank([1], [], k=None) == pytest.approx(0.0)


def test_ndcg_at_k_exact_binary_values():
    # Perfect single relevant at rank 1
    assert ab.ndcg_at_k([7], [7, 8, 9], k=5) == pytest.approx(1.0)
    # Single relevant at rank 3: DCG = 1/log2(4) = 0.5, IDCG = 1/log2(2) = 1.0
    assert ab.ndcg_at_k([7], [1, 2, 7, 3, 4], k=5) == pytest.approx(0.5)
    # Two relevant docs at ranks 2 and 4
    expected_dcg = (1.0 / math.log2(3)) + (1.0 / math.log2(5))
    expected_idcg = (1.0 / math.log2(2)) + (1.0 / math.log2(3))
    assert ab.ndcg_at_k([20, 40], [10, 20, 30, 40, 50], k=5) == pytest.approx(expected_dcg / expected_idcg)
    # More relevant docs than K: IDCG caps at K=5, so 5 relevant in top 5 yields 1.0
    assert ab.ndcg_at_k([1, 2, 3, 4, 5, 6, 7], [1, 2, 3, 4, 5], k=5) == pytest.approx(1.0)
    # Empty ranking yields 0.0
    assert ab.ndcg_at_k([1, 2], [], k=5) == pytest.approx(0.0)


def test_hit_at_k_and_compute_query_metrics():
    assert ab.hit_at_k([3], [3, 4], k=1) == pytest.approx(1.0)
    assert ab.hit_at_k([3], [4, 3], k=1) == pytest.approx(0.0)
    assert ab.hit_at_k([3], [], k=1) == pytest.approx(0.0)

    m = ab.compute_query_metrics([10, 20], [99, 10, 88, 77, 66, 20])
    assert m["hit_at1"] == pytest.approx(0.0)
    assert m["recall_at3"] == pytest.approx(0.5)
    assert m["recall_at5"] == pytest.approx(0.5)
    assert m["mrr"] == pytest.approx(0.5)
    assert m["mrr_at5"] == pytest.approx(0.5)
    expected_ndcg = (1.0 / math.log2(3)) / ((1.0 / math.log2(2)) + (1.0 / math.log2(3)))
    assert m["ndcg_at5"] == pytest.approx(expected_ndcg)


def test_percentile_linear_interpolation():
    assert ab.percentile([], 50.0) == 0.0
    assert ab.percentile([42.5], 95.0) == pytest.approx(42.5)
    assert ab.percentile([10.0, 20.0, 30.0, 40.0], 50.0) == pytest.approx(25.0)
    assert ab.percentile([1.0, 2.0, 3.0, 4.0, 5.0], 95.0) == pytest.approx(4.8)
    with pytest.raises(ValueError, match="pct"):
        ab.percentile([1.0, 2.0], 105.0)


# ---------------------------------------------------------------------------
# 2. Determinism & Statistical Properties of Bootstrap CI & Paired Tests
# ---------------------------------------------------------------------------


def test_bootstrap_ci_determinism_and_invariants():
    sample = [0.0, 0.25, 0.5, 0.5, 0.75, 1.0, 1.0, 1.0, 0.5, 0.8]
    r1 = ab.bootstrap_ci(sample, n_resamples=1000, seed=20261219)
    r2 = ab.bootstrap_ci(sample, n_resamples=1000, seed=20261219)
    assert r1 == r2
    assert r1["ci95_low"] <= r1["estimate"] <= r1["ci95_high"]
    assert r1["std_error"] > 0.0

    # Constant sample collapses CI width to zero
    const = ab.bootstrap_ci([0.75] * 15, n_resamples=500, seed=20261219)
    assert const["estimate"] == pytest.approx(0.75)
    assert const["ci95_low"] == pytest.approx(0.75)
    assert const["ci95_high"] == pytest.approx(0.75)
    assert const["std_error"] == pytest.approx(0.0)


def test_bootstrap_ci_empirical_coverage_and_shrinkage():
    rng = random.Random(12345)
    true_p = 0.7
    covered = 0
    trials = 40
    for trial in range(trials):
        draw = [1.0 if rng.random() < true_p else 0.0 for _ in range(40)]
        ci = ab.bootstrap_ci(draw, n_resamples=400, seed=5000 + trial)
        if ci["ci95_low"] <= true_p <= ci["ci95_high"]:
            covered += 1
    # Nominal 95% CI on n=40 Bernoulli should cover true mean in >= 85% of 40 trials
    assert covered >= 34

    # Larger sample size yields tighter CI width
    small = [1.0, 0.0] * 10
    large = [1.0, 0.0] * 80
    ci_small = ab.bootstrap_ci(small, n_resamples=800, seed=20261219)
    ci_large = ab.bootstrap_ci(large, n_resamples=800, seed=20261219)
    assert (ci_large["ci95_high"] - ci_large["ci95_low"]) < (ci_small["ci95_high"] - ci_small["ci95_low"])


def test_paired_bootstrap_test_significance_and_ties():
    # Identical scores -> delta=0, p=1.0, not significant
    same = ab.paired_bootstrap_test([0.5, 1.0, 0.0, 0.75], [0.5, 1.0, 0.0, 0.75], n_resamples=500, seed=20261219)
    assert same["delta"] == 0.0
    assert same["ci95_low"] == 0.0
    assert same["ci95_high"] == 0.0
    assert same["p_value_two_sided"] == 1.0
    assert same["significant_ci95"] is False
    assert same["significant_p05"] is False
    assert same["ties"] == 4

    # Clear positive improvement -> significant under both CI and sign-flip p-value
    a = [0.0, 0.0, 0.5, 0.0, 0.5, 0.0, 0.5, 0.0, 0.0, 0.5, 0.0, 0.0]
    b = [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 1.0, 1.0, 0.5, 1.0, 1.0, 0.5]
    pos = ab.paired_bootstrap_test(a, b, n_resamples=1000, seed=20261219)
    assert pos["delta"] > 0.5
    assert pos["ci95_low"] > 0.0
    assert pos["significant_ci95"] is True
    assert pos["significant_p05"] is True
    assert pos["wins_b"] == 12
    assert pos["losses_b"] == 0

    # Swapping (b, a) negates delta and swaps wins/losses
    neg = ab.paired_bootstrap_test(b, a, n_resamples=1000, seed=20261219)
    assert neg["delta"] == pytest.approx(-pos["delta"])
    assert neg["losses_b"] == 12
    assert neg["wins_b"] == 0
    assert neg["significant_ci95"] is True

    with pytest.raises(ValueError, match="equal length"):
        ab.paired_bootstrap_test([1.0], [1.0, 0.0])


# ---------------------------------------------------------------------------
# 3. Deterministic Mock Vector Backend & RRF Fusion Behavior
# ---------------------------------------------------------------------------


class _MockVectorIndex:
    """Fast deterministic token-overlap vector mock matching VectorIndex's interface."""

    def __init__(self) -> None:
        self._query_vectors: dict[str, list[float]] = {}
        self._row_tokens: dict[int, set[str]] = {}

    def _tokens_for(self, row: dict) -> set[str]:
        rid = row["id"]
        cached = self._row_tokens.get(rid)
        if cached is None:
            cached = set(normalize(row["question"] + " " + row["answer"]).split())
            self._row_tokens[rid] = cached
        return cached

    def search_chunks(self, question: str, rows: list[dict], namespace: str = "knowledge", source_ids=None):
        q_tokens = set(normalize(question).split())
        scored = []
        for row in rows:
            r_tokens = self._tokens_for(row)
            overlap = len(q_tokens & r_tokens) / max(1, len(q_tokens))
            if overlap >= 0.15:
                scored.append((overlap, row))
        scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
        return [
            {
                "row": row,
                "text": row["answer"][:200],
                "score": min(0.95, 0.45 + score * 0.5),
                "chunk_id": f"mock-{row['id']}",
            }
            for score, row in scored[:6]
        ]

    def search(self, question: str, rows: list[dict], namespace: str = "knowledge", source_ids=None):
        return [(hit["row"], hit["score"]) for hit in self.search_chunks(question, rows, namespace, source_ids)]


def test_hybrid_rrf_no_rerank_fuses_channels_deterministically():
    rows = ab.load_faq_corpus()
    mock_vec = _MockVectorIndex()
    query = "Em lần đầu vào phòng đọc, có mang laptop với vở theo được không?"
    ids_gated = ab.hybrid_rrf_no_rerank(query, rows, mock_vec, gate_strong=True, include_supplement=True)
    ids_ungated = ab.hybrid_rrf_no_rerank(query, rows, mock_vec, gate_strong=False, include_supplement=True)
    assert ids_gated
    assert ids_ungated
    assert len(ids_gated) == len(set(ids_gated))


# ---------------------------------------------------------------------------
# 4. Benchmark Integrity & Fast Offline / Mock-Vector Smoke Execution (<2s)
# ---------------------------------------------------------------------------


def test_benchmark_integrity_and_zero_group_overlap():
    rows = ab.load_faq_corpus()
    assert len(rows) == 44
    bench = ab.load_benchmark(rows)
    assert bench["counts"]["dev_canonical"] == 20
    assert bench["counts"]["frozen_paraphrase"] == 13
    assert bench["counts"]["natural_paraphrase"] == 15
    assert bench["counts"]["all_paraphrase"] == 28
    assert bench["counts"]["dev_plus_frozen"] == 33
    assert bench["counts"]["all_pooled"] == 48
    assert len(bench["independent_dataset_sha256"]) == 64
    assert len(bench["query_benchmark_sha256"]) == 64

    base_ids = [
        c["id"]
        for g in ("dev_canonical", "frozen_paraphrase", "natural_paraphrase")
        for c in bench["groups"][g]
    ]
    assert len(base_ids) == len(set(base_ids)) == 48


def test_smoke_run_ablation_offline_and_mock_vectors(tmp_path: Path):
    # 1. Offline-only CLI smoke test: graceful unavailable vector status, exit 0
    out_json = tmp_path / "offline-ablation.json"
    rc = ab.main([
        "--offline-only",
        "--bootstrap-resamples",
        "20",
        "--timing-rounds",
        "1",
        "--output",
        str(out_json),
    ])
    assert rc == 0
    offline_report = json.loads(out_json.read_text(encoding="utf-8"))
    assert offline_report["corpus"]["faq_count"] == 44
    assert "chưa chạy được vì" in offline_report["unsupported_components"]["neural_cross_encoder_rerank"]
    frozen_cfgs = offline_report["retrieval_ablation"]["groups"]["frozen_paraphrase"]["configs"]
    assert frozen_cfgs["keyword_only"]["status"] == "ok"
    assert frozen_cfgs["keyword_rerank"]["status"] == "ok"
    assert frozen_cfgs["vector_only"]["status"].startswith("chưa chạy được vì")
    assert "Offline-only run" in offline_report["recommendation"]["recommended_deployable_config_now"]
    assert len(offline_report["recommendation"]["paraphrase_drop_diagnosis"]) == 2

    # 2. Mock-vector smoke test: exercises every retrieval config + paired tests
    mock_report = ab.run_ablation(
        mock_vectors=_MockVectorIndex(),
        n_resamples=20,
        seed=20261219,
        timing_rounds=1,
    )
    assert "mock_vectors" in mock_report["recommendation"]["recommended_deployable_config_now"]
    assert len(mock_report["recommendation"]["paraphrase_drop_diagnosis"]) == 5
    all_cfgs = mock_report["retrieval_ablation"]["groups"]["all_pooled"]["configs"]
    for expected_cfg in (
        "keyword_only",
        "bm25_fulltext",
        "keyword_rerank",
        "offline_multi",
        "vector_only",
        "hybrid_rrf",
        "hybrid_rrf_ungated",
        "hybrid_rrf_no_supplement",
        "hybrid_rrf_rerank",
        "hybrid_multi",
    ):
        assert all_cfgs[expected_cfg]["status"] == "ok"
        assert 0.0 <= all_cfgs[expected_cfg]["metrics"]["recall_at5"]["estimate"] <= 1.0
        assert 0.0 <= all_cfgs[expected_cfg]["metrics"]["ndcg_at5"]["estimate"] <= 1.0
        assert all_cfgs[expected_cfg]["latency_ms"]["uncached_p50_ms"]["estimate"] >= 0.0

    paired_frozen = mock_report["retrieval_ablation"]["paired_comparisons"]["frozen_paraphrase"]
    assert "hybrid_rrf_rerank_vs_keyword_only" in paired_frozen
    assert "hybrid_rrf_rerank_vs_vector_only" in paired_frozen
    assert "hybrid_rrf_rerank_vs_hybrid_rrf" in paired_frozen
    assert mock_report["corpus_expansion_diagnostic"]["faq_count_before"] == 34
    assert mock_report["corpus_expansion_diagnostic"]["faq_count_after"] == 44
    text = ab.format_console_summary(mock_report)
    assert "UTH Library Retrieval Ablation" in text
    assert "frozen_paraphrase" in text
