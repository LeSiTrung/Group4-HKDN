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


def test_vector_labels_follow_the_loaded_model():
    export = {"source": "verified_local_onnx_export", "model_name": "uth-e5small-abc", "quantization": "int8"}
    assert ab._vector_label(export) == "fine-tuned uth-e5small-abc INT8"
    base = {"source": "base_fastembed_default", "model_name": "custom/model"}
    assert ab._vector_label(base) == "base FastEmbed custom/model"


def test_ablation_prefers_current_export_and_keeps_legacy_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(ab, "ROOT", tmp_path)
    monkeypatch.delenv("EMBEDDING_EXPORT", raising=False)
    selected = []
    monkeypatch.setattr(ab, "run_ablation", lambda **kw: selected.append(kw["embedding_export"]))
    monkeypatch.setattr(ab, "format_console_summary", lambda report: "")
    for model in ("uth-minilm-2026-11-26", "uth-e5small-2026-12-22-faq"):
        export = tmp_path / "training/runtime" / model / "onnx-int8-parity.json"
        export.parent.mkdir(parents=True)
        export.touch()
        ab.main(["--output", str(tmp_path / "report.json")])
        assert selected[-1] == export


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


def test_iqr_exact_values():
    assert ab.iqr([]) == 0.0
    assert ab.iqr([7.5]) == pytest.approx(0.0)
    assert ab.iqr([5.0, 5.0, 5.0, 5.0]) == pytest.approx(0.0)
    # [10, 20, 30, 40, 50]: p25=20, p75=40 -> IQR=20
    assert ab.iqr([50.0, 10.0, 40.0, 20.0, 30.0]) == pytest.approx(20.0)
    # [10, 20, 30, 40]: p25=17.5, p75=32.5 -> IQR=15.0
    assert ab.iqr([10.0, 20.0, 30.0, 40.0]) == pytest.approx(15.0)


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
    ids_forced = ab.hybrid_rrf_forced_rerank(query, rows, mock_vec)
    assert ids_gated
    assert ids_ungated
    assert ids_forced
    assert len(ids_gated) == len(set(ids_gated))
    assert len(ids_forced) == len(set(ids_forced))
    assert set(ids_forced) == set(ids_gated)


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
        "hybrid_rrf_forced_rerank",
        "hybrid_rrf_rerank",
        "hybrid_multi",
    ):
        assert all_cfgs[expected_cfg]["status"] == "ok"
        assert 0.0 <= all_cfgs[expected_cfg]["metrics"]["recall_at5"]["estimate"] <= 1.0
        assert 0.0 <= all_cfgs[expected_cfg]["metrics"]["ndcg_at5"]["estimate"] <= 1.0
        assert all_cfgs[expected_cfg]["latency_ms"]["uncached_p50_ms"]["estimate"] >= 0.0
        assert all_cfgs[expected_cfg]["latency_ms"]["uncached_iqr_ms"]["estimate"] >= 0.0

    paired_frozen = mock_report["retrieval_ablation"]["paired_comparisons"]["frozen_paraphrase"]
    assert "hybrid_rrf_rerank_vs_keyword_only" in paired_frozen
    assert "hybrid_rrf_rerank_vs_vector_only" in paired_frozen
    assert "hybrid_rrf_rerank_vs_hybrid_rrf" in paired_frozen
    assert mock_report["corpus_expansion_diagnostic"]["faq_count_before"] == 34
    assert mock_report["corpus_expansion_diagnostic"]["faq_count_after"] == 44
    text = ab.format_console_summary(mock_report)
    assert "UTH Library Retrieval Ablation" in text
    assert "frozen_paraphrase" in text
    assert "paraphrase_heldout_v2" in text


# ---------------------------------------------------------------------------
# 5. Round 2: Held-Out Paraphrase v2 Integrity, Multi-Run Variance/CI & E2E
# ---------------------------------------------------------------------------


def test_heldout_v2_schema_valid_corpus_mapping_and_zero_overlap():
    rows = ab.load_faq_corpus()
    by_id = {r["id"]: r for r in rows}
    v2_path = ROOT / "tests/evaluation/paraphrase-heldout-v2.json"
    raw_payload = json.loads(v2_path.read_text(encoding="utf-8"))

    assert raw_payload["dataset_id"] == "paraphrase-heldout-v2"
    assert raw_payload["language"] == "vi"
    assert raw_payload["sub_type_counts"] == {
        "single_colloquial": 10,
        "multi_intent_compound": 8,
        "unaccented_slang": 6,
    }
    assert len(raw_payload["cases"]) == 24

    v2_cases, file_sha, spec_sha = ab.load_heldout_v2_group(rows, v2_path)
    assert len(v2_cases) == 24
    assert len(file_sha) == 64
    assert len(spec_sha) == 64

    subtype_counts: dict[str, int] = {}
    for raw_item, loaded in zip(raw_payload["cases"], v2_cases, strict=True):
        st = raw_item["sub_type"]
        subtype_counts[st] = subtype_counts.get(st, 0) + 1
        assert raw_item["rationale"].strip()
        assert loaded["expected_ids"] == raw_item["expected_faq_ids"]
        if st == "multi_intent_compound":
            assert len(loaded["expected_ids"]) == 2
        else:
            assert len(loaded["expected_ids"]) == 1
        for fid in loaded["expected_ids"]:
            assert fid in by_id
        for url in loaded["expected_urls"]:
            assert ab._valid_https_url(url)
            assert url in {r["source_url"] for r in rows}

    assert subtype_counts == {
        "single_colloquial": 10,
        "multi_intent_compound": 8,
        "unaccented_slang": 6,
    }

    # Verify Round 1 48-query SHA-256 is 100% preserved and zero overlap exists
    bench = ab.load_benchmark(rows, include_heldout_v2=True)
    assert bench["query_benchmark_sha256"] == "f98f8e3724183d0fdd5f9230e0e8bfe9070483273cee78ae31878dde2e68ad2a"
    assert bench["counts"]["paraphrase_heldout_v2"] == 24
    assert bench["counts"]["all_paraphrase_with_v2"] == 52
    assert bench["counts"]["all_pooled_with_v2"] == 72

    r1_cases = [
        c
        for g in ("dev_canonical", "frozen_paraphrase", "natural_paraphrase")
        for c in bench["groups"][g]
    ]
    r1_exact = {c["query"] for c in r1_cases}
    r1_norm = {normalize(c["query"]) for c in r1_cases}
    v2_norm = [normalize(c["query"]) for c in v2_cases]
    assert len(v2_norm) == len(set(v2_norm)) == 24
    for c in v2_cases:
        assert c["query"] not in r1_exact
        assert normalize(c["query"]) not in r1_norm


def test_multirun_variance_cv_and_bootstrap_ci_math():
    # Exact sample stdev, IQR & CV% check: [10.0, 20.0, 30.0] -> mean=20.0, stdev=10.0, iqr=10.0, cv=50.0%
    across = ab.summarize_across_runs([10.0, 20.0, 30.0], decimals=4)
    assert across["n_runs"] == 3
    assert across["mean"] == pytest.approx(20.0)
    assert across["stdev"] == pytest.approx(10.0)
    assert across["min"] == pytest.approx(10.0)
    assert across["max"] == pytest.approx(30.0)
    assert across["iqr"] == pytest.approx(10.0)
    assert across["cv_pct"] == pytest.approx(50.0)

    # Single run collapses stdev, iqr & cv_pct to 0.0
    single = ab.summarize_across_runs([12.5])
    assert single["stdev"] == 0.0
    assert single["iqr"] == 0.0
    assert single["cv_pct"] == 0.0

    # Empty list returns None cleanly
    empty = ab.summarize_across_runs([])
    assert empty["n_runs"] == 0
    assert empty["mean"] is None
    assert empty["iqr"] is None

    # Multi-run latency summary over 3 runs × 4 observations
    per_run_obs = [
        [10.0, 12.0, 14.0, 20.0],
        [11.0, 13.0, 15.0, 22.0],
        [9.0, 11.0, 13.0, 18.0],
    ]
    lat = ab.summarize_latency_multirun(per_run_obs, n_resamples=400, seed=20261219, decimals=3)
    assert lat["n_runs"] == 3
    assert lat["total_observations"] == 12
    assert len(lat["per_run"]) == 3
    assert lat["per_run_p50"] == [13.0, 14.0, 12.0]
    assert lat["per_run_iqr"] == [4.0, 4.25, 3.75]
    assert lat["across_runs"]["p50"]["mean"] == pytest.approx(13.0)
    assert lat["across_runs"]["p50"]["stdev"] == pytest.approx(1.0)
    assert lat["across_runs"]["p50"]["min"] == pytest.approx(12.0)
    assert lat["across_runs"]["p50"]["max"] == pytest.approx(14.0)
    assert lat["across_runs"]["p50"]["iqr"] == pytest.approx(1.0)
    assert lat["across_runs"]["p50"]["cv_pct"] == pytest.approx(100.0 / 13.0, abs=0.02)
    assert lat["across_runs"]["iqr"]["mean"] == pytest.approx(4.0)
    assert lat["p25"] <= lat["p50"]["estimate"] <= lat["p75"]
    assert lat["iqr"]["estimate"] == pytest.approx(lat["p75"] - lat["p25"], abs=1e-3)
    assert lat["iqr"]["ci95_low"] <= lat["iqr"]["estimate"] <= lat["iqr"]["ci95_high"]
    assert lat["p50"]["ci95_low"] <= lat["p50"]["estimate"] <= lat["p50"]["ci95_high"]
    assert lat["p95"]["ci95_low"] <= lat["p95"]["estimate"] <= lat["p95"]["ci95_high"]
    assert lat["mean_ci"]["ci95_low"] <= lat["mean_ci"]["estimate"] <= lat["mean_ci"]["ci95_high"]
    assert lat["stdev"] > 0.0
    assert lat["min"] == pytest.approx(9.0)
    assert lat["max"] == pytest.approx(22.0)

    # Query-level cluster aggregation over aligned per-query medians: [10, 12, 14, 20]
    ql = lat["query_level"]
    assert ql is not None
    assert ql["n_queries"] == 4
    assert ql["p50"]["estimate"] == pytest.approx(13.0)
    assert ql["iqr"]["estimate"] == pytest.approx(4.0)
    assert ql["p50"]["ci95_low"] <= ql["p50"]["estimate"] <= ql["p50"]["ci95_high"]
    assert ql["p95"]["ci95_low"] <= ql["p95"]["estimate"] <= ql["p95"]["ci95_high"]
    assert ql["iqr"]["ci95_low"] <= ql["iqr"]["estimate"] <= ql["iqr"]["ci95_high"]

    # Ragged runs (unequal per-run counts) omit query_level cleanly
    ragged = ab.summarize_latency_multirun([[10.0, 20.0], [15.0]], n_resamples=100, seed=20261219)
    assert ragged["query_level"] is None
    assert ragged["total_observations"] == 3

    # Empty multi-run observations (e.g., rag_only in no_llm mode)
    empty_lat = ab.summarize_latency_multirun([[], []], n_resamples=100, seed=20261219)
    assert empty_lat["total_observations"] == 0
    assert empty_lat["p50"] is None
    assert empty_lat["iqr"] is None
    assert empty_lat["query_level"] is None
    assert empty_lat["across_runs"]["p50"]["mean"] is None


def test_rerank_displacement_and_subtype_breakdown_on_mock_vectors():
    mock_report = ab.run_ablation(
        mock_vectors=_MockVectorIndex(),
        n_resamples=20,
        seed=20261219,
        timing_rounds=1,
    )
    hv2 = mock_report["heldout_v2"]
    assert hv2["n_queries"] == 24
    assert len(hv2["heldout_v2_file_sha256"]) == 64
    assert len(hv2["heldout_v2_sha256"]) == 64
    assert set(hv2["subtype_breakdown"].keys()) == {
        "single_colloquial",
        "multi_intent_compound",
        "unaccented_slang",
    }
    disp = hv2["rerank_displacement"]["int8_or_primary"]
    assert disp["n_queries"] == 24
    assert disp["n_regressions"] == len(disp["regressions"])
    assert disp["n_improvements"] == len(disp["improvements"])
    forced_disp = hv2["rerank_displacement"]["forced_legacy_rerank_vs_rrf"]
    assert forced_disp["n_queries"] == 24
    assert forced_disp["n_regressions"] == len(forced_disp["regressions"])
    paired_hv2 = mock_report["retrieval_ablation"]["paired_comparisons"]["paraphrase_heldout_v2"]
    assert "hybrid_rrf_rerank_vs_hybrid_rrf" in paired_hv2
    assert "hybrid_rrf_forced_rerank_vs_hybrid_rrf" in paired_hv2
    assert "hybrid_multi_vs_hybrid_rrf_rerank" in paired_hv2
    assert "hybrid_rrf_vs_keyword_rerank" in paired_hv2


def test_e2e_modes_filter_rejects_unknown_mode():
    with pytest.raises(ValueError, match="Unknown e2e mode"):
        ab.run_ablation(
            offline_only=True,
            run_e2e_stream=True,
            e2e_modes_filter=["not_a_real_mode"],
            n_resamples=10,
            timing_rounds=1,
        )


def test_smoke_offline_e2e_stream_multirun_cli(tmp_path: Path, monkeypatch):
    # A developer's direct-mode DSN must never supersede the temporary fixture.
    monkeypatch.setenv("UTH_POSTGRES_URL", "postgresql://127.0.0.1:1/forbidden")
    out_json = tmp_path / "offline-e2e-2runs.json"
    rc = ab.main([
        "--offline-only",
        "--e2e-stream",
        "--e2e-runs",
        "2",
        "--bootstrap-resamples",
        "20",
        "--timing-rounds",
        "1",
        "--output",
        str(out_json),
    ])
    assert rc == 0
    report = json.loads(out_json.read_text(encoding="utf-8"))
    e2e = report["e2e_stream_benchmark"]
    assert e2e["e2e_runs"] == 2
    mode = e2e["modes"]["e2e_offline_no_llm"]
    assert mode["status"] == "ok"
    assert mode["settings"]["e2e_runs"] == 2
    assert mode["settings"]["warmup_excluded_from_metrics"] is True
    assert mode["settings"]["warmup_requests_per_run"] >= 1

    for gname, expected_q in (
        ("all_pooled", 48),
        ("paraphrase_heldout_v2", 24),
        ("all_pooled_with_v2", 72),
    ):
        g = mode["groups"][gname]
        assert g["n_queries"] == expected_q
        assert g["n_runs"] == 2
        assert g["total_observations"] == expected_q * 2
        assert g["valid_corpus_https_rate"] == pytest.approx(1.0)
        for metric_key in ("ttft_ms", "total_ms"):
            m = g[metric_key]
            assert len(m["per_run"]) == 2
            assert len(m["per_run_p50"]) == 2
            assert len(m["per_run_p95"]) == 2
            assert len(m["per_run_iqr"]) == 2
            assert m["across_runs"]["p50"]["n_runs"] == 2
            assert m["across_runs"]["p50"]["stdev"] >= 0.0
            assert m["across_runs"]["p50"]["cv_pct"] >= 0.0
            assert m["across_runs"]["iqr"]["n_runs"] == 2
            assert m["p50"]["ci95_low"] <= m["p50"]["estimate"] <= m["p50"]["ci95_high"]
            assert m["p95"]["ci95_low"] <= m["p95"]["estimate"] <= m["p95"]["ci95_high"]
            assert m["iqr"]["ci95_low"] <= m["iqr"]["estimate"] <= m["iqr"]["ci95_high"]
            assert m["mean_ci"]["ci95_low"] <= m["mean_ci"]["estimate"] <= m["mean_ci"]["ci95_high"]
            assert m["query_level"] is not None
            assert m["query_level"]["n_queries"] == expected_q
            assert m["query_level"]["p50"]["ci95_low"] <= m["query_level"]["p50"]["estimate"] <= m["query_level"]["p50"]["ci95_high"]
        # No RAG calls in offline no-LLM mode
        assert g["rag_only_ttft_ms"]["total_observations"] == 0
        assert g["rag_only_total_ms"]["total_observations"] == 0

    # Verify total_ms >= ttft_ms on every single recorded observation
    for rec in mode["per_case"].values():
        assert len(rec["runs"]) == 2
        for obs in rec["runs"]:
            assert obs["total_ms"] >= obs["ttft_ms"]
