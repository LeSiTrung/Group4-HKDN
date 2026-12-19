"""Rigorous retrieval & streaming ablation harness for the UTH Library Assistant.

Evaluates production and ablated FAQ retrieval configurations on fixed, SHA-256
verified query benchmarks (canonical dev queries vs held-out independent
paraphrase queries vs natural/unaccented paraphrase queries) WITHOUT modifying
any production code under ``backend/app/**``.

Also supports end-to-end ``/api/chat/stream`` evaluation measuring citation
accuracy, TTFT (Time-To-First-Content-Chunk), and total latency across
deployable runtime modes (offline deterministic, vector-enabled deterministic,
and optional live local Ollama).
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from time import perf_counter, perf_counter_ns
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.faq_bm25 import bm25
from app.services.multi_source import combine as multi_combine
from app.services.rag_service import VectorIndex, keyword_search, tokens
from app.services.retrieval import (
    _SUPPLEMENT_GENERIC,
    _answer_terms,
    _words,
    expand_library_terms,
    retrieve_knowledge,
)

from scripts.compare_faq import corpus as load_faq_corpus
from scripts.compare_faq import labels as load_compare_labels
from scripts.evaluate_independent import EXPECTED_HASH as INDEPENDENT_EXPECTED_SHA256
from scripts.evaluate_independent import load_dataset as load_independent_dataset

DEFAULT_BOOTSTRAP_SEED = 20261219
DEFAULT_BOOTSTRAP_RESAMPLES = 5000
NEURAL_CROSS_ENCODER_STATUS = (
    "chưa chạy được vì code production hiện chỉ có BM25 + phrase overlap _rerank "
    "trong backend/app/services/retrieval.py, chưa tích hợp cross-encoder model"
)

# Existing committed natural/paraphrase/unaccented FAQ queries from tests/evaluation/*.json
# mapped unambiguously to canonical FAQ question prefixes in the 44-FAQ public corpus.
NATURAL_PARAPHRASE_SPECS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("tests/evaluation/semantic.json", "semantic-author", "semantic_synonym", ("Tìm theo tác giả hoặc nhan đề",)),
    ("tests/evaluation/semantic.json", "semantic-training", "paraphrase_formal", ("Thư viện có lớp hướng dẫn khai thác cơ sở dữ liệu",)),
    ("tests/evaluation/natural-library-2026-11-03.json", "borrow-preparation", "paraphrase_natural", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/natural-library-2026-11-03.json", "borrow-paperwork", "paraphrase_synonym", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/edge-library-2026-11-03.json", "desk-how", "paraphrase_natural", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/edge-library-2026-11-03.json", "desk-first-time", "paraphrase_natural", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/edge-library-2026-11-03.json", "desk-short", "paraphrase_short", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/edge-library-2026-11-03.json", "online-how", "paraphrase_online", ("Đặt chỗ mượn sách khác gia hạn",)),
    ("tests/evaluation/edge-library-2026-11-03.json", "online-no-accent", "unaccented_paraphrase", ("Đặt chỗ mượn sách khác gia hạn",)),
    ("tests/evaluation/lic-services.json", "electronic-database-overview", "paraphrase_formal", ("Thư viện có những cơ sở dữ liệu điện tử nào",)),
    ("tests/evaluation/lic-services.json", "electronic-database-overview-unaccented", "unaccented_paraphrase", ("Thư viện có những cơ sở dữ liệu điện tử nào",)),
    ("tests/evaluation/uth-comprehensive-2026-11-26.json", "no-diacritics-borrow-guide", "unaccented_paraphrase", ("Làm thủ tục mượn tài liệu tại quầy",)),
    ("tests/evaluation/uth-comprehensive-2026-11-26.json", "no-diacritics-computer-service", "unaccented_paraphrase", ("Tôi có thể sử dụng máy tính và Internet",)),
    ("tests/evaluation/vietnamese-regression.json", "vi-search", "paraphrase_short", ("Dùng tìm kiếm nâng cao AND OR NOT",)),
    ("tests/evaluation/vietnamese-regression.json", "vi-author", "paraphrase_short", ("Tìm theo tác giả hoặc nhan đề",)),
)


# ---------------------------------------------------------------------------
# Pure Retrieval Metrics & Non-Parametric Statistical Rigor
# ---------------------------------------------------------------------------


def dedupe_ranking(ranking: Sequence[Any]) -> list[Any]:
    """Preserve first-occurrence ranking order while removing duplicate doc IDs."""
    return list(dict.fromkeys(ranking))


def recall_at_k(relevant: Sequence[Any] | set[Any], ranking: Sequence[Any], k: int = 5) -> float:
    """Compute binary Recall@K for single- or multi-relevant ground-truth sets."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    if not rel:
        raise ValueError("relevant set must not be empty")
    top_k = dedupe_ranking(ranking)[:k]
    return len(set(top_k) & rel) / len(rel)


def reciprocal_rank(
    relevant: Sequence[Any] | set[Any],
    ranking: Sequence[Any],
    k: int | None = None,
) -> float:
    """Compute Reciprocal Rank (full list when k=None, or truncated at K)."""
    if k is not None and k <= 0:
        raise ValueError("k must be positive when provided")
    rel = set(relevant)
    if not rel:
        raise ValueError("relevant set must not be empty")
    items = dedupe_ranking(ranking)
    if k is not None:
        items = items[:k]
    for rank, doc_id in enumerate(items, 1):
        if doc_id in rel:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(relevant: Sequence[Any] | set[Any], ranking: Sequence[Any], k: int = 5) -> float:
    """Compute binary nDCG@K = DCG@K / IDCG@K with discount 1 / log2(rank + 1)."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    if not rel:
        raise ValueError("relevant set must not be empty")
    top_k = dedupe_ranking(ranking)[:k]
    dcg = sum(1.0 / math.log2(rank + 1) for rank, doc_id in enumerate(top_k, 1) if doc_id in rel)
    ideal_hits = min(k, len(rel))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0.0 else 0.0


def hit_at_k(relevant: Sequence[Any] | set[Any], ranking: Sequence[Any], k: int = 1) -> float:
    """Compute binary Hit@K (1.0 if at least one relevant doc appears in top K)."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    if not rel:
        raise ValueError("relevant set must not be empty")
    top_k = dedupe_ranking(ranking)[:k]
    return 1.0 if any(doc_id in rel for doc_id in top_k) else 0.0


def compute_query_metrics(relevant: Sequence[Any] | set[Any], ranking: Sequence[Any]) -> dict[str, float]:
    """Compute all per-query IR metrics identically for every configuration."""
    return {
        "hit_at1": hit_at_k(relevant, ranking, k=1),
        "recall_at3": recall_at_k(relevant, ranking, k=3),
        "recall_at5": recall_at_k(relevant, ranking, k=5),
        "mrr": reciprocal_rank(relevant, ranking, k=None),
        "mrr_at5": reciprocal_rank(relevant, ranking, k=5),
        "ndcg_at5": ndcg_at_k(relevant, ranking, k=5),
    }


def percentile(values: Sequence[float], pct: float) -> float:
    """Linear-interpolated percentile matching evaluate_rag_quality.py & app/main.py."""
    if not values:
        return 0.0
    if not (0.0 <= pct <= 100.0):
        raise ValueError("pct must be in [0, 100]")
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)


def bootstrap_ci(
    values: Sequence[float],
    stat_fn: Callable[[Sequence[float]], float] = mean,
    *,
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    alpha: float = 0.05,
    decimals: int = 6,
) -> dict[str, Any]:
    """Deterministic percentile bootstrap CI for any scalar sample statistic."""
    sample = [float(v) for v in values]
    n = len(sample)
    if n == 0:
        return {
            "estimate": 0.0,
            "ci95_low": 0.0,
            "ci95_high": 0.0,
            "std_error": 0.0,
            "n": 0,
            "resamples": n_resamples,
            "seed": seed,
        }
    estimate = float(stat_fn(sample))
    if n == 1 or n_resamples <= 0:
        rounded = round(estimate, decimals)
        return {
            "estimate": rounded,
            "ci95_low": rounded,
            "ci95_high": rounded,
            "std_error": 0.0,
            "n": n,
            "resamples": n_resamples,
            "seed": seed,
        }
    rng = random.Random(seed)
    is_mean = stat_fn is mean
    boot: list[float] = []
    if is_mean:
        inv_n = 1.0 / n
        for _ in range(n_resamples):
            total = 0.0
            for _ in range(n):
                total += sample[rng.randrange(n)]
            boot.append(total * inv_n)
    else:
        for _ in range(n_resamples):
            draw = [sample[rng.randrange(n)] for _ in range(n)]
            boot.append(float(stat_fn(draw)))
    boot.sort()
    lo = percentile(boot, (alpha / 2.0) * 100.0)
    hi = percentile(boot, (1.0 - alpha / 2.0) * 100.0)
    boot_mean = sum(boot) / len(boot)
    variance = sum((x - boot_mean) ** 2 for x in boot) / max(1, len(boot) - 1)
    return {
        "estimate": round(estimate, decimals),
        "ci95_low": round(lo, decimals),
        "ci95_high": round(hi, decimals),
        "std_error": round(math.sqrt(variance), decimals),
        "n": n,
        "resamples": n_resamples,
        "seed": seed,
    }


def paired_bootstrap_test(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    *,
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    alpha: float = 0.05,
    decimals: int = 6,
) -> dict[str, Any]:
    """Paired bootstrap 95% CI + exact paired randomization (sign-flip) p-value.

    Computes ``delta = mean(scores_b) - mean(scores_a)`` over paired queries.
    Positive ``delta`` indicates system B outperforms system A.
    """
    a = [float(x) for x in scores_a]
    b = [float(x) for x in scores_b]
    if len(a) != len(b):
        raise ValueError("Paired score sequences must have equal length")
    n = len(a)
    if n == 0:
        return {
            "delta": 0.0,
            "ci95_low": 0.0,
            "ci95_high": 0.0,
            "p_value_two_sided": 1.0,
            "significant_ci95": False,
            "significant_p05": False,
            "wins_b": 0,
            "losses_b": 0,
            "ties": 0,
            "n": 0,
            "resamples": n_resamples,
            "seed": seed,
        }
    diffs = [y - x for x, y in zip(a, b, strict=True)]
    delta = sum(diffs) / n
    wins_b = sum(1 for d in diffs if d > 1e-12)
    losses_b = sum(1 for d in diffs if d < -1e-12)
    ties = n - wins_b - losses_b

    boot_summary = bootstrap_ci(diffs, mean, n_resamples=n_resamples, seed=seed, alpha=alpha, decimals=decimals)

    # Exact two-sided paired randomization test (Smucker, Allan & Carterette, CIKM 2007)
    nonzero = [d for d in diffs if abs(d) > 1e-12]
    if not nonzero or n_resamples <= 0:
        p_val = 1.0
    else:
        obs_abs = abs(sum(nonzero))
        rng = random.Random(seed + 1)
        extreme = 0
        for _ in range(n_resamples):
            perm_sum = 0.0
            for d in nonzero:
                perm_sum += d if rng.getrandbits(1) else -d
            if abs(perm_sum) >= obs_abs - 1e-12:
                extreme += 1
        p_val = (extreme + 1) / (n_resamples + 1)

    lo = boot_summary["ci95_low"]
    hi = boot_summary["ci95_high"]
    return {
        "delta": round(delta, decimals),
        "ci95_low": lo,
        "ci95_high": hi,
        "p_value_two_sided": round(p_val, 6),
        "significant_ci95": bool(lo > 0.0 or hi < 0.0),
        "significant_p05": bool(p_val < alpha),
        "wins_b": wins_b,
        "losses_b": losses_b,
        "ties": ties,
        "n": n,
        "resamples": n_resamples,
        "seed": seed,
    }


# ---------------------------------------------------------------------------
# Fixed Corpus & Multi-Group Query Benchmark Loading (SHA-256 Verified)
# ---------------------------------------------------------------------------


def canonical_sha256(obj: Any) -> str:
    payload = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_corpus_variant(*, exclude_dec16: bool = False) -> list[dict[str, Any]]:
    """Load the Git-tracked public FAQ corpus with deterministic 1-based IDs."""
    directory = ROOT / "data/faq"
    pack_paths = [
        directory / "library.json",
        *sorted(
            p
            for p in directory.glob("public-library-*.json")
            if not (exclude_dec16 and "2026-12-16" in p.name)
        ),
    ]
    rows: list[dict[str, Any]] = []
    for path in pack_paths:
        for entry in json.loads(path.read_text(encoding="utf-8")):
            rows.append({"aliases": [], "keywords": [], **entry, "id": len(rows) + 1})
    return rows


def load_natural_paraphrase_group(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Load unambiguous natural/paraphrase/unaccented FAQ queries from tests/evaluation/*.json."""
    file_cache: dict[str, list[dict[str, Any]]] = {}
    file_hashes: dict[str, str] = {}
    cases: list[dict[str, Any]] = []

    def match_prefix(prefix: str) -> int:
        matches = [r["id"] for r in rows if r["question"].startswith(prefix)]
        if len(matches) != 1:
            raise ValueError(f"Expected unique FAQ match for prefix {prefix!r}, got {matches}")
        return matches[0]

    for rel_path, case_id, subtype, prefixes in NATURAL_PARAPHRASE_SPECS:
        if rel_path not in file_cache:
            full_path = ROOT / rel_path
            raw_bytes = full_path.read_bytes()
            file_hashes[rel_path] = hashlib.sha256(raw_bytes).hexdigest()
            file_cache[rel_path] = json.loads(raw_bytes.decode("utf-8"))
        matched_case = next((c for c in file_cache[rel_path] if c.get("id") == case_id), None)
        if matched_case is None:
            raise ValueError(f"Missing case {case_id!r} in {rel_path}")
        expected_ids = [match_prefix(p) for p in prefixes]
        cases.append(
            {
                "id": f"nat-{case_id}",
                "source_file": rel_path,
                "source_case_id": case_id,
                "subtype": subtype,
                "query": matched_case["message"],
                "expected_ids": expected_ids,
            }
        )
    return cases, file_hashes


def load_benchmark(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Build all non-overlapping fixed query groups and aggregate views."""
    dataset, indep_digest = load_independent_dataset()
    raw_groups, excluded = load_compare_labels(dataset, rows)
    by_id = {row["id"]: row for row in rows}

    def enrich(items: list[tuple[str, str, list[int]]], group_name: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for cid, query, exp_ids in items:
            out.append(
                {
                    "id": cid,
                    "group": group_name,
                    "query": query,
                    "expected_ids": list(exp_ids),
                    "expected_urls": list(dict.fromkeys(by_id[i]["source_url"] for i in exp_ids)),
                }
            )
        return out

    dev_cases = enrich(raw_groups["dev"], "dev_canonical")
    frozen_cases = enrich(raw_groups["frozen"], "frozen_paraphrase")
    natural_raw, natural_file_hashes = load_natural_paraphrase_group(rows)
    natural_cases = [
        {
            "id": item["id"],
            "group": "natural_paraphrase",
            "subtype": item["subtype"],
            "source_file": item["source_file"],
            "query": item["query"],
            "expected_ids": item["expected_ids"],
            "expected_urls": list(dict.fromkeys(by_id[i]["source_url"] for i in item["expected_ids"])),
        }
        for item in natural_raw
    ]

    groups = {
        "dev_canonical": dev_cases,
        "frozen_paraphrase": frozen_cases,
        "natural_paraphrase": natural_cases,
        "all_paraphrase": [*frozen_cases, *natural_cases],
        "dev_plus_frozen": [*dev_cases, *frozen_cases],
        "all_pooled": [*dev_cases, *frozen_cases, *natural_cases],
    }
    base_spec = {
        "dev_canonical": [(c["id"], c["query"], c["expected_ids"]) for c in dev_cases],
        "frozen_paraphrase": [(c["id"], c["query"], c["expected_ids"]) for c in frozen_cases],
        "natural_paraphrase": [(c["id"], c["query"], c["expected_ids"]) for c in natural_cases],
    }
    return {
        "groups": groups,
        "excluded_independent_cases": excluded,
        "independent_dataset_sha256": indep_digest,
        "independent_expected_sha256": INDEPENDENT_EXPECTED_SHA256,
        "natural_source_file_sha256": natural_file_hashes,
        "query_benchmark_sha256": canonical_sha256(base_spec),
        "counts": {name: len(items) for name, items in groups.items()},
    }


# ---------------------------------------------------------------------------
# Retrieval Configuration Builders (Zero Production Code Changes)
# ---------------------------------------------------------------------------


def _lexical_with_supplement(question: str, rows: list[dict[str, Any]]) -> tuple[list[tuple[dict[str, Any], float]], bool]:
    """Reproduce the exact pre-vector lexical + IDF supplement stage from retrieval.py."""
    ranked = keyword_search(question, rows)
    query_tokens = tokens(question)
    lexical = {row["id"]: (row, score) for row, score in ranked}
    strong = bool(ranked and ranked[0][1] >= 0.85)
    if not strong:
        metadata = {row["id"]: query_tokens.intersection(_words(row)) for row in rows}
        answers = {row["id"]: query_tokens.intersection(_answer_terms(row["answer"])) for row in rows}
        content = {row_id: terms | answers[row_id] for row_id, terms in metadata.items()}
        frequency = Counter(token for terms in content.values() for token in terms)
        missing = query_tokens - content[ranked[0][0]["id"]] if ranked else query_tokens
        terms = missing & frequency.keys()
        weights = {token: 1 + math.log((len(rows) + 1) / (frequency[token] + 1)) for token in terms}
        total = sum(weights.values()) or 1
        for row in rows:
            row_id = row["id"]
            matched = terms & content[row_id]
            specific = matched - _SUPPLEMENT_GENERIC
            if row_id not in lexical and len(matched) >= 2 and len(specific) >= 2:
                intent = sum(weights[token] for token in terms & metadata[row_id]) / total
                body = sum(weights[token] for token in terms & answers[row_id]) / total
                if intent == 0 and len(specific) < 3 and body < 0.75:
                    continue
                score = min(0.84, 0.2 + intent * 0.5 + body * 0.4)
                if score >= 0.45:
                    lexical[row_id] = (row, score)
        ranked = sorted(lexical.values(), key=lambda pair: (-pair[1], pair[0]["id"]))
    return ranked, strong


def hybrid_rrf_no_rerank(
    question: str,
    rows: list[dict[str, Any]],
    vectors: Any,
    *,
    gate_strong: bool = True,
    include_supplement: bool = True,
    rrf_k: int = 60,
) -> list[int]:
    """Exact production RRF (1/(60+rank)) fusion stage WITHOUT ``_rerank``."""
    expanded = expand_library_terms(question)
    if include_supplement:
        ranked, strong = _lexical_with_supplement(expanded, rows)
    else:
        ranked = keyword_search(expanded, rows)
        strong = bool(ranked and ranked[0][1] >= 0.85)
    current = {row["id"]: row for row in rows}
    try:
        query_fits = len(expanded.encode("utf-8")) <= 384
    except UnicodeEncodeError:
        query_fits = False

    semantic_rows: dict[int, tuple[dict[str, Any], float]] = {}
    if vectors is not None and (not gate_strong or not strong) and query_fits:
        for hit in vectors.search_chunks(expanded, rows):
            row = current.get(hit["row"]["id"])
            if row is not None and row == hit["row"]:
                semantic_rows.setdefault(row["id"], (row, float(hit["score"])))

    if semantic_rows:
        fused: dict[int, float] = {}
        for channel in (ranked, list(semantic_rows.values())):
            for rank, (row, _score) in enumerate(channel, 1):
                fused[row["id"]] = fused.get(row["id"], 0.0) + 1.0 / (rrf_k + rank)
        return sorted(fused, key=lambda row_id: (-fused[row_id], row_id))
    return [row["id"] for row, _ in ranked]


def clear_vector_query_cache(vectors: Any) -> None:
    """Clear VectorIndex's 120s query-embedding LRU cache so uncached timing is honest."""
    cache = getattr(vectors, "_query_vectors", None)
    if cache is not None and hasattr(cache, "clear"):
        cache.clear()


def build_vector_index_from_export(
    rows: list[dict[str, Any]],
    export_path: Path,
    work_dir: Path,
    *,
    threads: int = 2,
) -> tuple[VectorIndex, dict[str, Any]]:
    """Build an isolated local Qdrant + verified local ONNX VectorIndex (read-only on export)."""
    prev_export = os.environ.get("EMBEDDING_EXPORT")
    prev_qdrant = os.environ.get("QDRANT_URL")
    os.environ["EMBEDDING_EXPORT"] = str(export_path.resolve(strict=True))
    os.environ["QDRANT_URL"] = ""
    try:
        index = VectorIndex(SimpleNamespace(data_dir=work_dir, testing=True, rag_fastembed_threads=threads))
        t0 = perf_counter()
        index._init(model=True)
        model_load_ms = (perf_counter() - t0) * 1000.0
        t1 = perf_counter()
        index.rebuild(rows, namespace="knowledge")
        index_build_ms = (perf_counter() - t1) * 1000.0
        meta = {
            "source": "verified_local_onnx_export",
            "export_report": str(export_path.resolve()),
            "model_name": index.model_name,
            "quantization": index.local_export.get("quantization") if index.local_export else "unknown",
            "model_file": index.local_export.get("model_file") if index.local_export else None,
            "model_load_ms": round(model_load_ms, 2),
            "index_build_ms": round(index_build_ms, 2),
            "chunks": index.namespaces.get("knowledge", {}).get("chunks", 0),
        }
        return index, meta
    finally:
        if prev_export is None:
            os.environ.pop("EMBEDDING_EXPORT", None)
        else:
            os.environ["EMBEDDING_EXPORT"] = prev_export
        if prev_qdrant is None:
            os.environ.pop("QDRANT_URL", None)
        else:
            os.environ["QDRANT_URL"] = prev_qdrant


def build_vector_index_from_base_model(
    rows: list[dict[str, Any]],
    work_dir: Path,
    *,
    base_cache_source: Path | None = None,
    threads: int = 2,
) -> tuple[VectorIndex, dict[str, Any]]:
    """Build an isolated local Qdrant + base FastEmbed MiniLM VectorIndex.

    When ``base_cache_source`` is provided, copies the cached HuggingFace/FastEmbed
    model folder into ``work_dir/models`` (read-only on source!) so no files outside
    the temp directory are written or mutated.
    """
    prev_export = os.environ.get("EMBEDDING_EXPORT")
    prev_qdrant = os.environ.get("QDRANT_URL")
    os.environ["EMBEDDING_EXPORT"] = ""
    os.environ["QDRANT_URL"] = ""
    try:
        copied_cache = False
        if base_cache_source is not None and base_cache_source.is_dir():
            dest = work_dir / "models" / base_cache_source.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(base_cache_source, dest)
            copied_cache = True
        index = VectorIndex(SimpleNamespace(data_dir=work_dir, testing=True, rag_fastembed_threads=threads))
        t0 = perf_counter()
        index._init(model=True)
        model_load_ms = (perf_counter() - t0) * 1000.0
        t1 = perf_counter()
        index.rebuild(rows, namespace="knowledge")
        index_build_ms = (perf_counter() - t1) * 1000.0
        meta = {
            "source": "base_fastembed_cached_copy" if copied_cache else "base_fastembed_default",
            "model_name": index.model_name,
            "quantization": "base_onnx_q",
            "model_load_ms": round(model_load_ms, 2),
            "index_build_ms": round(index_build_ms, 2),
            "chunks": index.namespaces.get("knowledge", {}).get("chunks", 0),
        }
        return index, meta
    finally:
        if prev_export is None:
            os.environ.pop("EMBEDDING_EXPORT", None)
        else:
            os.environ["EMBEDDING_EXPORT"] = prev_export
        if prev_qdrant is None:
            os.environ.pop("QDRANT_URL", None)
        else:
            os.environ["QDRANT_URL"] = prev_qdrant


# ---------------------------------------------------------------------------
# Retrieval Execution & Statistical Aggregation
# ---------------------------------------------------------------------------


def evaluate_config_on_queries(
    name: str,
    description: str,
    fn: Callable[[str], list[int]],
    all_unique_cases: list[dict[str, Any]],
    *,
    vectors_to_clear: Any = None,
    timing_rounds: int = 3,
    top_k_cap: int | None = None,
) -> dict[str, Any]:
    """Run one retrieval config over all unique queries with warm-up + uncached/cached timing."""
    # Warm-up pass: capture exact deterministic rankings, discard cold timings.
    rankings_by_id: dict[str, list[int]] = {}
    metrics_by_id: dict[str, dict[str, float]] = {}
    for case in all_unique_cases:
        ranked_ids = dedupe_ranking(fn(case["query"]))
        rankings_by_id[case["id"]] = ranked_ids
        metrics_by_id[case["id"]] = compute_query_metrics(case["expected_ids"], ranked_ids)

    # Uncached warm steady-state timing: clear query-embedding cache before each timed query
    # so vector configs measure actual ONNX inference + Qdrant search rather than LRU hits.
    uncached_ms_by_id: dict[str, list[float]] = {c["id"]: [] for c in all_unique_cases}
    for _ in range(max(1, timing_rounds)):
        for case in all_unique_cases:
            if vectors_to_clear is not None:
                clear_vector_query_cache(vectors_to_clear)
            t0 = perf_counter_ns()
            fn(case["query"])
            elapsed_ms = (perf_counter_ns() - t0) / 1_000_000.0
            uncached_ms_by_id[case["id"]].append(elapsed_ms)

    # Cached repeat timing (only meaningful for vector configs with 120s query-vector LRU cache).
    cached_ms_by_id: dict[str, list[float]] = {}
    if vectors_to_clear is not None:
        cached_ms_by_id = {c["id"]: [] for c in all_unique_cases}
        # Populate cache once per query
        for case in all_unique_cases:
            fn(case["query"])
        for _ in range(max(1, timing_rounds)):
            for case in all_unique_cases:
                t0 = perf_counter_ns()
                fn(case["query"])
                cached_ms_by_id[case["id"]].append((perf_counter_ns() - t0) / 1_000_000.0)

    per_query_uncached_median = {
        cid: percentile(samples, 50.0) for cid, samples in uncached_ms_by_id.items()
    }
    per_query_cached_median = (
        {cid: percentile(samples, 50.0) for cid, samples in cached_ms_by_id.items()}
        if cached_ms_by_id
        else None
    )

    return {
        "name": name,
        "status": "ok",
        "description": description,
        "top_k_cap": top_k_cap,
        "timing_rounds": max(1, timing_rounds),
        "rankings_by_id": rankings_by_id,
        "metrics_by_id": metrics_by_id,
        "uncached_ms_by_id": uncached_ms_by_id,
        "per_query_uncached_ms": per_query_uncached_median,
        "cached_ms_by_id": cached_ms_by_id if cached_ms_by_id else None,
        "per_query_cached_ms": per_query_cached_median,
    }


def summarize_config_for_group(
    config_run: dict[str, Any],
    cases: list[dict[str, Any]],
    *,
    n_resamples: int,
    seed: int,
) -> dict[str, Any]:
    """Aggregate IR metrics & latency percentiles with 95% bootstrap CIs for a query group."""
    if config_run.get("status") != "ok":
        return {"status": config_run.get("status"), "error": config_run.get("error")}

    metric_keys = ("hit_at1", "recall_at3", "recall_at5", "mrr", "mrr_at5", "ndcg_at5")
    metrics_summary: dict[str, Any] = {}
    for idx, key in enumerate(metric_keys):
        vals = [config_run["metrics_by_id"][c["id"]][key] for c in cases]
        metrics_summary[key] = bootstrap_ci(
            vals,
            mean,
            n_resamples=n_resamples,
            seed=seed + idx * 17,
            decimals=6,
        )

    # Latency over all timed samples in the group AND per-query median latency
    uncached_per_query = [config_run["per_query_uncached_ms"][c["id"]] for c in cases]
    uncached_all_samples = [
        ms for c in cases for ms in config_run["uncached_ms_by_id"][c["id"]]
    ]
    latency_summary: dict[str, Any] = {
        "uncached_p50_ms": bootstrap_ci(
            uncached_per_query,
            lambda xs: percentile(xs, 50.0),
            n_resamples=n_resamples,
            seed=seed + 101,
            decimals=3,
        ),
        "uncached_p95_ms": bootstrap_ci(
            uncached_per_query,
            lambda xs: percentile(xs, 95.0),
            n_resamples=n_resamples,
            seed=seed + 103,
            decimals=3,
        ),
        "uncached_mean_ms": round(mean(uncached_per_query), 3) if uncached_per_query else 0.0,
        "uncached_all_samples_p50_ms": round(percentile(uncached_all_samples, 50.0), 3),
        "uncached_all_samples_p95_ms": round(percentile(uncached_all_samples, 95.0), 3),
        "samples": len(uncached_all_samples),
    }
    if config_run.get("per_query_cached_ms") is not None:
        cached_per_query = [config_run["per_query_cached_ms"][c["id"]] for c in cases]
        latency_summary["cached_repeat_p50_ms"] = round(percentile(cached_per_query, 50.0), 3)
        latency_summary["cached_repeat_p95_ms"] = round(percentile(cached_per_query, 95.0), 3)

    per_case_records = [
        {
            "id": c["id"],
            "expected_ids": c["expected_ids"],
            "top5": config_run["rankings_by_id"][c["id"]][:5],
            "metrics": {k: round(v, 6) for k, v in config_run["metrics_by_id"][c["id"]].items()},
            "uncached_ms": round(config_run["per_query_uncached_ms"][c["id"]], 3),
        }
        for c in cases
    ]

    return {
        "status": "ok",
        "n_queries": len(cases),
        "top_k_cap": config_run.get("top_k_cap"),
        "metrics": metrics_summary,
        "latency_ms": latency_summary,
        "cases": per_case_records,
    }


def compute_corpus_expansion_diagnostic(rows_44: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare offline retrieve_knowledge on 34 FAQs (Dec 15) vs 44 FAQs (Dec 16+) on frozen_paraphrase."""
    rows_34 = load_corpus_variant(exclude_dec16=True)
    dataset, _ = load_independent_dataset()
    groups_34, _ = load_compare_labels(dataset, rows_34)
    groups_44, _ = load_compare_labels(dataset, rows_44)
    by_id_44 = {r["id"]: r["question"] for r in rows_44}

    shifted_cases: list[dict[str, Any]] = []
    hits_34 = hits_44 = 0
    rec5_34: list[float] = []
    rec5_44: list[float] = []
    for (cid, query, exp34), (_, _, exp44) in zip(groups_34["frozen"], groups_44["frozen"], strict=True):
        r34 = [r["id"] for r, _ in retrieve_knowledge(query, rows_34, vectors=None)["ranked"]]
        r44 = [r["id"] for r, _ in retrieve_knowledge(query, rows_44, vectors=None)["ranked"]]
        m34 = compute_query_metrics(exp34, r34)
        m44 = compute_query_metrics(exp44, r44)
        hits_34 += int(m34["hit_at1"])
        hits_44 += int(m44["hit_at1"])
        rec5_34.append(m34["recall_at5"])
        rec5_44.append(m44["recall_at5"])
        if r34[:3] != r44[:3]:
            shifted_cases.append(
                {
                    "id": cid,
                    "expected_ids": exp44,
                    "top3_on_34_faqs": r34[:3],
                    "top3_on_44_faqs": r44[:3],
                    "top1_question_on_44_faqs": by_id_44[r44[0]] if r44 else None,
                    "hit1_34": m34["hit_at1"],
                    "hit1_44": m44["hit_at1"],
                }
            )
    n = len(groups_44["frozen"])
    return {
        "description": (
            "Diagnoses why frozen_paraphrase Hit@1 dropped after public-library-2026-12-16.json "
            "expanded the corpus from 34 to 44 FAQs (and vs docs/validation/faq-2026-12-15/summary.md)."
        ),
        "faq_count_before": len(rows_34),
        "faq_count_after": len(rows_44),
        "dec15_summary_reported_pipeline_hit1": 0.615385,
        "offline_keyword_rerank_on_34_faqs": {
            "hit_at1": round(hits_34 / n, 6),
            "recall_at5": round(mean(rec5_34), 6),
        },
        "offline_keyword_rerank_on_44_faqs": {
            "hit_at1": round(hits_44 / n, 6),
            "recall_at5": round(mean(rec5_44), 6),
        },
        "hit1_delta_vs_dec15_report": round((hits_44 / n) - 0.615385, 6),
        "shifted_cases": shifted_cases,
    }


# ---------------------------------------------------------------------------
# End-to-End /api/chat/stream Accuracy, Citation & Speed (TTFT + Total)
# ---------------------------------------------------------------------------


def _valid_https_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlsplit(url.strip())
    return parsed.scheme == "https" and bool(parsed.netloc)


def _probe_ollama(ollama_url: str, model_name: str) -> tuple[bool, str]:
    try:
        import httpx

        resp = httpx.get(ollama_url.rstrip("/") + "/api/tags", timeout=2.5, trust_env=False)
        resp.raise_for_status()
        models = [m.get("name", "") for m in resp.json().get("models", [])]
        if model_name in models:
            return True, f"reachable with model {model_name}"
        return False, f"Ollama đang chạy tại {ollama_url} nhưng thiếu model {model_name} (hiện có: {models})"
    except Exception as exc:  # noqa: BLE001
        return False, f"không kết nối được Ollama tại {ollama_url}: {type(exc).__name__}: {exc}"


def _probe_chat_stream_once(client: Any, message: str) -> dict[str, Any]:
    """Measure SSE stage timings, TTFT (first content chunk), and total latency."""
    t0 = perf_counter_ns()
    stages: dict[str, float] = {}
    ttft_ms: float | None = None
    event_name: str | None = None
    done_payload: dict[str, Any] | None = None

    with client.stream(
        "POST",
        "/api/chat/stream",
        headers={"X-Requested-With": "LibraryAssistant", "Accept": "text/event-stream"},
        json={"message": message},
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:])
                elapsed_ms = (perf_counter_ns() - t0) / 1_000_000.0
                if event_name == "error":
                    raise RuntimeError(f"/api/chat/stream returned SSE error: {data}")
                if event_name == "status":
                    stage = data.get("stage", "unknown")
                    stages.setdefault(stage, round(elapsed_ms, 3))
                elif event_name == "delta" and data.get("text"):
                    if ttft_ms is None:
                        ttft_ms = elapsed_ms
                elif event_name == "done":
                    if ttft_ms is None:
                        ttft_ms = elapsed_ms
                    done_payload = data
                    total_ms = elapsed_ms
                    return {
                        "retrieving_ms": stages.get("retrieving"),
                        "generating_ms": stages.get("generating"),
                        "ttft_ms": round(ttft_ms, 3),
                        "total_ms": round(total_ms, 3),
                        "mode": done_payload.get("mode"),
                        "status": done_payload.get("status"),
                        "sources": [s.get("url", "") for s in (done_payload.get("sources") or [])],
                        "answer_len": len(done_payload.get("answer") or ""),
                    }
    raise RuntimeError("Missing final 'done' SSE event from /api/chat/stream")


def run_e2e_stream_mode(
    mode_name: str,
    *,
    enable_vectors: bool,
    llm_provider: str,
    llm_model: str,
    ollama_url: str,
    llm_num_gpu: int = 0,
    embedding_export: Path | None,
    base_cache_source: Path | None,
    groups: dict[str, list[dict[str, Any]]],
    corpus_urls: set[str],
    n_resamples: int,
    seed: int,
) -> dict[str, Any]:
    """Run real FastAPI /api/chat/stream end-to-end benchmark on isolated temp DB."""
    if llm_provider == "ollama":
        ok, detail = _probe_ollama(ollama_url, llm_model)
        if not ok:
            return {"name": mode_name, "status": f"chưa chạy được vì {detail}"}

    from app.main import create_app
    from app.services.knowledge import published_rows
    from fastapi.testclient import TestClient

    from scripts.evaluate_rag_quality import _seed_public_faq_packs

    env_overrides = {
        "PYTHON_DOTENV_DISABLED": "1",
        "UTH_DATABASE_URL": "",
        "UTH_NODE": "",
        "QDRANT_URL": "",
        "CRAWL_INTERVAL_HOURS": "0",
        "ENABLE_CIRCULATION_OPAC_SYNC": "false",
        "CATALOG_WARMUP": "false",
        "LLM_WARMUP": "false",
        "RAG_FASTEMBED_THREADS": "2",
        "ENABLE_VECTORS": "true" if enable_vectors else "false",
        "LLM_PROVIDER": llm_provider,
        "LLM_MODEL": llm_model,
        "LLM_NUM_GPU": str(llm_num_gpu),
        "OLLAMA_URL": ollama_url,
        "LLM_TIMEOUT": "45",
        "LLM_CACHE_TTL": "0",
        "EMBEDDING_EXPORT": str(embedding_export.resolve()) if (enable_vectors and embedding_export) else "",
    }
    saved_env = {k: os.environ.get(k) for k in env_overrides}
    os.environ.update(env_overrides)

    try:
        with tempfile.TemporaryDirectory() as work_dir_str:
            work_dir = Path(work_dir_str)
            if enable_vectors and embedding_export is None and base_cache_source is not None and base_cache_source.is_dir():
                dest = work_dir / "models" / base_cache_source.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(base_cache_source, dest)

            app = create_app(work_dir, testing=False)
            with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
                if enable_vectors and getattr(app.state, "vectors", None) is not None:
                    job = app.state.vectors.knowledge_job
                    if job is not None:
                        job.result()
                _seed_public_faq_packs(app)
                krows = published_rows(app.state.db)
                vector_setup_ms = 0.0
                if enable_vectors:
                    t_vec = perf_counter()
                    app.state.vectors.rebuild(krows, "knowledge")
                    app.state.vectors._init(model=True)
                    vector_setup_ms = round((perf_counter() - t_vec) * 1000.0, 2)

                # Explicit warm-up request (discarded from latency stats)
                _probe_chat_stream_once(client, "Hướng dẫn tra cứu OPAC")
                cold_rag_warmup_ms: float | None = None
                if llm_provider == "ollama":
                    warm_rag = _probe_chat_stream_once(
                        client,
                        "Thư viện tổ chức lớp hướng dẫn sử dụng và khai thác cơ sở dữ liệu cho bạn đọc như thế nào?",
                    )
                    cold_rag_warmup_ms = warm_rag["total_ms"]

                unique_cases = groups["all_pooled"]
                per_case: dict[str, dict[str, Any]] = {}
                for case in unique_cases:
                    if enable_vectors:
                        clear_vector_query_cache(app.state.vectors)
                    res = _probe_chat_stream_once(client, case["query"])
                    emitted = res["sources"]
                    expected_urls = set(case["expected_urls"])
                    matched_urls = set(emitted) & expected_urls
                    cit_any = 1.0 if matched_urls else 0.0
                    cit_recall = len(matched_urls) / len(expected_urls) if expected_urls else 0.0
                    all_valid_https = all(_valid_https_url(u) and u in corpus_urls for u in emitted)
                    not_abstained_empty = 1.0 if res["status"] != "not_found" and res["answer_len"] > 0 else 0.0
                    per_case[case["id"]] = {
                        **res,
                        "expected_urls": case["expected_urls"],
                        "citation_any_hit": cit_any,
                        "citation_recall": round(cit_recall, 6),
                        "all_valid_corpus_https": all_valid_https,
                        "answered_or_confirmed": not_abstained_empty,
                    }

                group_summaries: dict[str, Any] = {}
                for gname, gcases in groups.items():
                    recs = [per_case[c["id"]] for c in gcases]
                    ttfts = [r["ttft_ms"] for r in recs]
                    totals = [r["total_ms"] for r in recs]
                    modes = Counter(r["mode"] for r in recs)
                    statuses = Counter(r["status"] for r in recs)
                    rag_ttfts = [r["ttft_ms"] for r in recs if r["mode"] == "rag"]
                    det_ttfts = [r["ttft_ms"] for r in recs if r["mode"] != "rag"]
                    group_summaries[gname] = {
                        "n_queries": len(gcases),
                        "citation_any_hit": bootstrap_ci(
                            [r["citation_any_hit"] for r in recs], mean, n_resamples=n_resamples, seed=seed + 301
                        ),
                        "citation_recall": bootstrap_ci(
                            [r["citation_recall"] for r in recs], mean, n_resamples=n_resamples, seed=seed + 307
                        ),
                        "valid_corpus_https_rate": round(
                            mean(1.0 if r["all_valid_corpus_https"] else 0.0 for r in recs), 6
                        ),
                        "answered_or_confirmed_rate": round(
                            mean(r["answered_or_confirmed"] for r in recs), 6
                        ),
                        "ttft_ms": {
                            "p50": bootstrap_ci(
                                ttfts, lambda xs: percentile(xs, 50.0), n_resamples=n_resamples, seed=seed + 311, decimals=3
                            ),
                            "p95": bootstrap_ci(
                                ttfts, lambda xs: percentile(xs, 95.0), n_resamples=n_resamples, seed=seed + 313, decimals=3
                            ),
                            "mean": round(mean(ttfts), 3),
                            "max": round(max(ttfts), 3),
                        },
                        "total_ms": {
                            "p50": bootstrap_ci(
                                totals, lambda xs: percentile(xs, 50.0), n_resamples=n_resamples, seed=seed + 317, decimals=3
                            ),
                            "p95": bootstrap_ci(
                                totals, lambda xs: percentile(xs, 95.0), n_resamples=n_resamples, seed=seed + 331, decimals=3
                            ),
                            "mean": round(mean(totals), 3),
                            "max": round(max(totals), 3),
                        },
                        "rag_only_ttft_ms": {
                            "count": len(rag_ttfts),
                            "p50": round(percentile(rag_ttfts, 50.0), 3) if rag_ttfts else None,
                            "p95": round(percentile(rag_ttfts, 95.0), 3) if rag_ttfts else None,
                            "mean": round(mean(rag_ttfts), 3) if rag_ttfts else None,
                        },
                        "deterministic_only_ttft_ms": {
                            "count": len(det_ttfts),
                            "p50": round(percentile(det_ttfts, 50.0), 3) if det_ttfts else None,
                            "p95": round(percentile(det_ttfts, 95.0), 3) if det_ttfts else None,
                        },
                        "by_mode": dict(modes),
                        "by_status": dict(statuses),
                    }

                return {
                    "name": mode_name,
                    "status": "ok",
                    "settings": {
                        "enable_vectors": enable_vectors,
                        "embedding_export": str(embedding_export.name) if (enable_vectors and embedding_export) else None,
                        "llm_provider": llm_provider,
                        "llm_model": llm_model if llm_provider != "none" else None,
                        "llm_num_gpu": llm_num_gpu if llm_provider == "ollama" else None,
                        "includes_llm_generation": llm_provider != "none",
                        "cold_rag_warmup_ms": cold_rag_warmup_ms,
                        "faq_count_loaded": len(krows),
                        "vector_setup_ms": vector_setup_ms,
                    },
                    "groups": group_summaries,
                    "per_case": per_case,
                }
    except Exception as exc:  # noqa: BLE001
        return {"name": mode_name, "status": f"chưa chạy được vì {type(exc).__name__}: {exc}"}
    finally:
        for k, prev in saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        gc.collect()


# ---------------------------------------------------------------------------
# Full Ablation Orchestrator
# ---------------------------------------------------------------------------


def _git_commit_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _build_recommendation(report: dict[str, Any]) -> dict[str, Any]:
    """Synthesize concrete, dynamically computed evidence-backed recommendations."""
    ret_groups = report["retrieval_ablation"]["groups"]
    frozen = ret_groups["frozen_paraphrase"]["configs"]
    natural = ret_groups["natural_paraphrase"]["configs"]
    all_para = ret_groups["all_paraphrase"]["configs"]
    dev = ret_groups["dev_canonical"]["configs"]
    pooled = ret_groups["all_pooled"]["configs"]
    paired = report["retrieval_ablation"]["paired_comparisons"]

    def _m(group_cfg: dict[str, Any], cfg: str, metric: str) -> float | None:
        item = group_cfg.get(cfg)
        if not item or item.get("status") != "ok":
            return None
        return item["metrics"][metric]["estimate"]

    def _lat(group_cfg: dict[str, Any], cfg: str, key: str) -> float | None:
        item = group_cfg.get(cfg)
        if not item or item.get("status") != "ok":
            return None
        return item["latency_ms"][key]["estimate"]

    def _pp(val: float) -> str:
        return f"{val * 100.0:.2f}%"

    def _dpp(a: float, b: float) -> str:
        return f"{(b - a) * 100.0:+.2f}pp"

    e2e = report.get("e2e_stream_benchmark") or {}
    e2e_modes = e2e.get("modes") or {}
    primary_backend = (report.get("vector_backends") or {}).get("primary") or {}
    vectors_ok = frozen.get("hybrid_rrf_rerank", {}).get("status") == "ok"

    frozen_kw_rec5 = _m(frozen, "keyword_only", "recall_at5")
    frozen_off_rec5 = _m(frozen, "keyword_rerank", "recall_at5")
    frozen_hyb_rec5 = _m(frozen, "hybrid_rrf_rerank", "recall_at5")
    nat_off_rec5 = _m(natural, "keyword_rerank", "recall_at5")
    nat_hyb_rec5 = _m(natural, "hybrid_rrf_rerank", "recall_at5")
    nat_off_h1 = _m(natural, "keyword_rerank", "hit_at1")
    nat_hyb_h1 = _m(natural, "hybrid_rrf_rerank", "hit_at1")
    all_para_off_rec5 = _m(all_para, "keyword_rerank", "recall_at5")
    all_para_hyb_rec5 = _m(all_para, "hybrid_rrf_rerank", "recall_at5")
    dev_hyb_rec5 = _m(dev, "hybrid_rrf_rerank", "recall_at5")
    frozen_rrf_h1 = _m(frozen, "hybrid_rrf", "hit_at1")
    frozen_rrf_mrr = _m(frozen, "hybrid_rrf", "mrr")
    frozen_hyb_h1 = _m(frozen, "hybrid_rrf_rerank", "hit_at1")
    frozen_hyb_mrr = _m(frozen, "hybrid_rrf_rerank", "mrr")

    # Dynamically count unaccented queries where vector_only returned empty vs hybrid_rrf_rerank recovered.
    unaccented_ids = (
        "ind-lib-02",
        "nat-online-no-accent",
        "nat-electronic-database-overview-unaccented",
        "nat-no-diacritics-borrow-guide",
        "nat-no-diacritics-computer-service",
    )
    vec_empty_unaccented: list[str] = []
    hyb_hit_on_vec_empty = 0
    hyb_hit_unaccented = 0
    if vectors_ok:
        vec_cases = {c["id"]: c for c in pooled["vector_only"]["cases"]}
        hyb_cases = {c["id"]: c for c in pooled["hybrid_rrf_rerank"]["cases"]}
        for cid in unaccented_ids:
            vc = vec_cases.get(cid)
            hc = hyb_cases.get(cid)
            if hc and hc["metrics"]["recall_at5"] > 0.0:
                hyb_hit_unaccented += 1
            if vc and not vc["top5"]:
                vec_empty_unaccented.append(cid)
                if hc and hc["metrics"]["recall_at5"] > 0.0:
                    hyb_hit_on_vec_empty += 1

    # Dynamic deployable configuration recommendation reflecting what actually ran.
    if not vectors_ok:
        rec_text = (
            "Offline-only run (vectors skipped/unavailable): current offline default is "
            "ENABLE_VECTORS=false + LLM_PROVIDER=none; re-run with local ONNX export or FastEmbed "
            "enabled to quantify hybrid vector recovery."
        )
    else:
        backend_src = primary_backend.get("source", "vector_backend")
        quant = primary_backend.get("quantization") or "unknown"
        if backend_src == "verified_local_onnx_export":
            model_cfg = (
                "ENABLE_VECTORS=true + EMBEDDING_EXPORT=<verified local onnx-int8-parity.json> "
                "+ LLM_PROVIDER=none"
            )
        elif backend_src == "mock_vectors":
            model_cfg = "mock_vectors smoke run (not a production model)"
        else:
            model_cfg = "ENABLE_VECTORS=true (base FastEmbed MiniLM) + LLM_PROVIDER=none"

        parts_rec: list[str] = [f"{model_cfg} ({quant})"]
        if frozen_off_rec5 is not None and frozen_hyb_rec5 is not None:
            parts_rec.append(
                f"frozen_paraphrase Recall@5 {_pp(frozen_off_rec5)} -> {_pp(frozen_hyb_rec5)} "
                f"({_dpp(frozen_off_rec5, frozen_hyb_rec5)} vs offline)"
            )
        int8_e2e = e2e_modes.get("e2e_vectors_int8_no_llm")
        if int8_e2e and int8_e2e.get("status") == "ok":
            p50 = int8_e2e["groups"]["all_pooled"]["ttft_ms"]["p50"]["estimate"]
            p95 = int8_e2e["groups"]["all_pooled"]["ttft_ms"]["p95"]["estimate"]
            parts_rec.append(f"E2E /api/chat/stream TTFT p50={p50:.2f}ms / p95={p95:.2f}ms")
        cpu_e2e = e2e_modes.get("e2e_vectors_int8_ollama_cpu")
        gpu_e2e = e2e_modes.get("e2e_vectors_int8_ollama_gpu")
        if (
            cpu_e2e
            and gpu_e2e
            and cpu_e2e.get("status") == "ok"
            and gpu_e2e.get("status") == "ok"
            and cpu_e2e["groups"]["all_pooled"]["rag_only_ttft_ms"]["p50"]
            and gpu_e2e["groups"]["all_pooled"]["rag_only_ttft_ms"]["p50"]
        ):
            cpu_rag = cpu_e2e["groups"]["all_pooled"]["rag_only_ttft_ms"]["p50"]
            gpu_rag = gpu_e2e["groups"]["all_pooled"]["rag_only_ttft_ms"]["p50"]
            speedup = cpu_rag / gpu_rag
            parts_rec.append(
                f"if Ollama synthesis is enabled, set LLM_NUM_GPU=-1 "
                f"({speedup:.1f}x faster warm RAG TTFT: {gpu_rag:.1f}ms vs {cpu_rag:.1f}ms on CPU)"
            )
        rec_text = "; ".join(parts_rec)

    diag: list[str] = [
        (
            "1. Corpus expansion interference (Dec 16 pack, 34 -> 44 FAQs): FAQ #37 "
            "('Có được mang laptop vào phòng đọc không?') directly competes with FAQ #19 on ind-lib-01, "
            "and the larger IDF denominator pushes ind-lib-06 below the 0.45 supplement cutoff offline."
        ),
        (
            f"2. Strict lexical threshold failure: pure keyword_search (Config A) gets "
            f"{_pp(frozen_kw_rec5) if frozen_kw_rec5 is not None else 'N/A'} Recall@5 on all 13 frozen "
            "multi-sentence paraphrases because coverage >= 0.65 cannot be satisfied on verbose student queries."
        ),
    ]
    if vectors_ok:
        if vec_empty_unaccented:
            diag.append(
                f"3. Unaccented Vietnamese failure in pure semantic search: vector_only (Config B) returned empty "
                f"results on {len(vec_empty_unaccented)}/{len(unaccented_ids)} unaccented Vietnamese paraphrases "
                f"({', '.join(vec_empty_unaccented)}) due to the 0.45 cosine threshold; hybrid_rrf_rerank recovered "
                f"{hyb_hit_on_vec_empty}/{len(vec_empty_unaccented)} of those vector-empty queries "
                f"({hyb_hit_unaccented}/{len(unaccented_ids)} unaccented queries overall)."
            )
        else:
            diag.append(
                f"3. Unaccented Vietnamese check: hybrid_rrf_rerank achieved Recall@5 > 0 on "
                f"{hyb_hit_unaccented}/{len(unaccented_ids)} unaccented queries."
            )
        if (
            frozen_off_rec5 is not None
            and frozen_hyb_rec5 is not None
            and nat_off_rec5 is not None
            and nat_hyb_rec5 is not None
            and nat_off_h1 is not None
            and nat_hyb_h1 is not None
            and all_para_off_rec5 is not None
            and all_para_hyb_rec5 is not None
            and dev_hyb_rec5 is not None
        ):
            diag.append(
                f"4. Hybrid RRF recovery ({primary_backend.get('quantization', 'vector')}): enabling vectors raises "
                f"frozen_paraphrase Recall@5 from {_pp(frozen_off_rec5)} to {_pp(frozen_hyb_rec5)} "
                f"({_dpp(frozen_off_rec5, frozen_hyb_rec5)}), natural_paraphrase Recall@5 from "
                f"{_pp(nat_off_rec5)} to {_pp(nat_hyb_rec5)} ({_dpp(nat_off_rec5, nat_hyb_rec5)}) "
                f"[Hit@1 {_pp(nat_off_h1)} -> {_pp(nat_hyb_h1)}, {_dpp(nat_off_h1, nat_hyb_h1)}], "
                f"and all_paraphrase (n=28) Recall@5 from {_pp(all_para_off_rec5)} to {_pp(all_para_hyb_rec5)} "
                f"({_dpp(all_para_off_rec5, all_para_hyb_rec5)}), while preserving {_pp(dev_hyb_rec5)} Recall@5 on dev_canonical."
            )
        if (
            frozen_rrf_h1 is not None
            and frozen_hyb_h1 is not None
            and frozen_rrf_mrr is not None
            and frozen_hyb_mrr is not None
        ):
            diag.append(
                "5. Future code improvement (not applied here per read-only scope): preserving RRF rank scores "
                "instead of uncalibrated max(lexical, cosine) before _rerank() — or disabling _rerank() when RRF "
                f"already fused both channels — shifts frozen_paraphrase Hit@1 from {_pp(frozen_hyb_h1)} to "
                f"{_pp(frozen_rrf_h1)} ({_dpp(frozen_hyb_h1, frozen_rrf_h1)}) and MRR from "
                f"{frozen_hyb_mrr:.4f} to {frozen_rrf_mrr:.4f} ({frozen_rrf_mrr - frozen_hyb_mrr:+.4f})."
            )

    return {
        "recommended_deployable_config_now": rec_text,
        "evidence_summary": {
            "production_hybrid_vs_offline_default_on_frozen_paraphrase": {
                "offline_keyword_rerank_recall5": frozen_off_rec5,
                "hybrid_rrf_rerank_recall5": frozen_hyb_rec5,
                "paired_recall5": paired.get("frozen_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("recall_at5"),
                "paired_mrr": paired.get("frozen_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("mrr"),
                "paired_hit1": paired.get("frozen_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("hit_at1"),
            },
            "production_hybrid_vs_offline_default_on_all_paraphrase_n28": {
                "offline_keyword_rerank_recall5": all_para_off_rec5,
                "hybrid_rrf_rerank_recall5": all_para_hyb_rec5,
                "paired_recall5": paired.get("all_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("recall_at5"),
                "paired_ndcg5": paired.get("all_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("ndcg_at5"),
                "paired_mrr": paired.get("all_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("mrr"),
                "paired_hit1": paired.get("all_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_keyword_rerank", {})
                .get("hit_at1"),
            },
            "rerank_ablation_finding_on_frozen_paraphrase": {
                "hybrid_rrf_no_rerank_hit1": frozen_rrf_h1,
                "hybrid_rrf_no_rerank_mrr": frozen_rrf_mrr,
                "hybrid_rrf_rerank_hit1": frozen_hyb_h1,
                "hybrid_rrf_rerank_mrr": frozen_hyb_mrr,
                "paired_hit1": paired.get("frozen_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_hybrid_rrf", {})
                .get("hit_at1"),
                "paired_mrr": paired.get("frozen_paraphrase", {})
                .get("hybrid_rrf_rerank_vs_hybrid_rrf", {})
                .get("mrr"),
                "root_cause": (
                    "backend/app/services/retrieval.py lines 199-205 discard RRF rank scores after sorting "
                    "and pass uncalibrated max(lexical_score, cosine_score) into _rerank(), allowing "
                    "metadata-only BM25 boosts from short newly-added FAQs (e.g., FAQ #37) to override "
                    "RRF consensus winners on multi-sentence paraphrased queries."
                ),
            },
            "retrieval_latency_tradeoff_all_pooled_n48": {
                "keyword_rerank_p50_ms": _lat(pooled, "keyword_rerank", "uncached_p50_ms"),
                "keyword_rerank_p95_ms": _lat(pooled, "keyword_rerank", "uncached_p95_ms"),
                "hybrid_rrf_rerank_p50_ms": _lat(pooled, "hybrid_rrf_rerank", "uncached_p50_ms"),
                "hybrid_rrf_rerank_p95_ms": _lat(pooled, "hybrid_rrf_rerank", "uncached_p95_ms"),
                "dev_canonical_hybrid_recall5": dev_hyb_rec5,
            },
            "e2e_stream_modes_all_pooled_n48": {
                mode_name: {
                    "status": m.get("status"),
                    "citation_recall": m["groups"]["all_pooled"]["citation_recall"]["estimate"]
                    if m.get("status") == "ok"
                    else None,
                    "citation_any_hit": m["groups"]["all_pooled"]["citation_any_hit"]["estimate"]
                    if m.get("status") == "ok"
                    else None,
                    "ttft_p50_ms": m["groups"]["all_pooled"]["ttft_ms"]["p50"]["estimate"]
                    if m.get("status") == "ok"
                    else None,
                    "ttft_p95_ms": m["groups"]["all_pooled"]["ttft_ms"]["p95"]["estimate"]
                    if m.get("status") == "ok"
                    else None,
                    "rag_count": m["groups"]["all_pooled"]["rag_only_ttft_ms"]["count"]
                    if m.get("status") == "ok"
                    else None,
                }
                for mode_name, m in e2e_modes.items()
            },
        },
        "paraphrase_drop_diagnosis": diag,
    }


def run_ablation(
    *,
    embedding_export: Path | None = None,
    base_cache_source: Path | None = None,
    offline_only: bool = False,
    mock_vectors: Any = None,
    run_e2e_stream: bool = False,
    ollama_url: str = "http://127.0.0.1:11434",
    ollama_model: str = "qwen3:1.7b",
    n_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    timing_rounds: int = 3,
    threads: int = 2,
) -> dict[str, Any]:
    """Execute the full retrieval ablation (and optional E2E /api/chat/stream benchmark)."""
    rows = load_faq_corpus()
    corpus_sha256 = canonical_sha256(rows)
    benchmark = load_benchmark(rows)
    groups = benchmark["groups"]
    all_unique_cases = groups["all_pooled"]
    bm25_search = bm25(rows)

    config_runs: dict[str, dict[str, Any]] = {}
    vector_backends: dict[str, Any] = {}

    # Offline / always-available configurations
    config_runs["keyword_only"] = evaluate_config_on_queries(
        "keyword_only",
        "Config A: Production lexical keyword_search(expand_library_terms(q), rows) without supplement, vectors, or _rerank.",
        lambda q: [r["id"] for r, _ in keyword_search(expand_library_terms(q), rows)],
        all_unique_cases,
        timing_rounds=timing_rounds,
    )
    config_runs["bm25_fulltext"] = evaluate_config_on_queries(
        "bm25_fulltext",
        "Config A2: Existing full-text BM25 baseline app.services.faq_bm25.bm25(rows) over question+aliases+keywords+answer.",
        lambda q: bm25_search(expand_library_terms(q)),
        all_unique_cases,
        timing_rounds=timing_rounds,
    )
    config_runs["keyword_rerank"] = evaluate_config_on_queries(
        "keyword_rerank",
        "Config E: Production offline default retrieve_knowledge(q, rows, vectors=None) (lexical + IDF supplement + BM25/phrase _rerank).",
        lambda q: [r["id"] for r, _ in retrieve_knowledge(q, rows, vectors=None)["ranked"]],
        all_unique_cases,
        timing_rounds=timing_rounds,
    )
    config_runs["offline_multi"] = evaluate_config_on_queries(
        "offline_multi",
        "Config F: Existing multi_source.combine(q, rows, retrieve_knowledge(..., vectors=None)['ranked']) (top-3 output cap).",
        lambda q: multi_combine(q, rows, retrieve_knowledge(q, rows, vectors=None)["ranked"], search=bm25_search)["ids"],
        all_unique_cases,
        timing_rounds=timing_rounds,
        top_k_cap=3,
    )

    def _register_vector_configs(
        vec_obj: Any,
        suffix: str,
        label: str,
        *,
        include_ungated_and_multi: bool,
    ) -> None:
        config_runs[f"vector_only{suffix}"] = evaluate_config_on_queries(
            f"vector_only{suffix}",
            f"Config B ({label}): Pure semantic VectorIndex.search(expand_library_terms(q), rows) (cosine threshold 0.45, top 6).",
            lambda q, v=vec_obj: [r["id"] for r, _ in v.search(expand_library_terms(q), rows)],
            all_unique_cases,
            vectors_to_clear=vec_obj,
            timing_rounds=timing_rounds,
        )
        config_runs[f"hybrid_rrf{suffix}"] = evaluate_config_on_queries(
            f"hybrid_rrf{suffix}",
            f"Config C ({label}): Production Hybrid RRF (k=60) combining lexical+supplement + vector channels with strong>=0.85 gate, WITHOUT _rerank.",
            lambda q, v=vec_obj: hybrid_rrf_no_rerank(q, rows, v, gate_strong=True, include_supplement=True),
            all_unique_cases,
            vectors_to_clear=vec_obj,
            timing_rounds=timing_rounds,
        )
        if include_ungated_and_multi:
            config_runs[f"hybrid_rrf_ungated{suffix}"] = evaluate_config_on_queries(
                f"hybrid_rrf_ungated{suffix}",
                f"Config C2 ({label}): Hybrid RRF (k=60) WITHOUT strong>=0.85 short-circuit gate and WITHOUT _rerank.",
                lambda q, v=vec_obj: hybrid_rrf_no_rerank(q, rows, v, gate_strong=False, include_supplement=True),
                all_unique_cases,
                vectors_to_clear=vec_obj,
                timing_rounds=timing_rounds,
            )
            config_runs[f"hybrid_rrf_no_supplement{suffix}"] = evaluate_config_on_queries(
                f"hybrid_rrf_no_supplement{suffix}",
                f"Config C3 ({label}): Pure keyword_search + vector RRF (k=60) WITHOUT IDF supplement and WITHOUT _rerank.",
                lambda q, v=vec_obj: hybrid_rrf_no_rerank(q, rows, v, gate_strong=False, include_supplement=False),
                all_unique_cases,
                vectors_to_clear=vec_obj,
                timing_rounds=timing_rounds,
            )
        config_runs[f"hybrid_rrf_rerank{suffix}"] = evaluate_config_on_queries(
            f"hybrid_rrf_rerank{suffix}",
            f"Config D ({label}): Exact production retrieve_knowledge(q, rows, vectors=vec) (lexical + supplement + RRF k=60 + BM25/phrase _rerank).",
            lambda q, v=vec_obj: [r["id"] for r, _ in retrieve_knowledge(q, rows, vectors=v)["ranked"]],
            all_unique_cases,
            vectors_to_clear=vec_obj,
            timing_rounds=timing_rounds,
        )
        if include_ungated_and_multi:
            config_runs[f"hybrid_multi{suffix}"] = evaluate_config_on_queries(
                f"hybrid_multi{suffix}",
                f"Config G ({label}): Existing multi_source.combine(q, rows, retrieve_knowledge(..., vectors=vec)['ranked']) (top-3 output cap).",
                lambda q, v=vec_obj: multi_combine(
                    q, rows, retrieve_knowledge(q, rows, vectors=v)["ranked"], search=bm25_search
                )["ids"],
                all_unique_cases,
                vectors_to_clear=vec_obj,
                timing_rounds=timing_rounds,
                top_k_cap=3,
            )

    def _mark_vector_unavailable(suffix: str, reason: str, *, include_extra: bool) -> None:
        names = [f"vector_only{suffix}", f"hybrid_rrf{suffix}", f"hybrid_rrf_rerank{suffix}"]
        if include_extra:
            names.extend([
                f"hybrid_rrf_ungated{suffix}",
                f"hybrid_rrf_no_supplement{suffix}",
                f"hybrid_multi{suffix}",
            ])
        for cfg_name in names:
            config_runs[cfg_name] = {
                "name": cfg_name,
                "status": f"chưa chạy được vì {reason}",
                "error": reason,
            }

    # Vector backends
    if mock_vectors is not None:
        vector_backends["primary"] = {"source": "mock_vectors", "model_name": "mock/deterministic-test"}
        _register_vector_configs(mock_vectors, "", "mock_vectors", include_ungated_and_multi=True)
    elif offline_only:
        reason = "chế độ --offline-only được chỉ định (không tải ONNX/Qdrant)"
        vector_backends["primary"] = {"status": f"chưa chạy được vì {reason}"}
        _mark_vector_unavailable("", reason, include_extra=True)
    else:
        # Primary vector backend: prefer verified local INT8 ONNX export if supplied/found; else base FastEmbed.
        with tempfile.TemporaryDirectory() as primary_dir:
            vec_primary = None
            try:
                if embedding_export is not None:
                    vec_primary, meta = build_vector_index_from_export(
                        rows, embedding_export, Path(primary_dir), threads=threads
                    )
                    label = f"fine-tuned UTH MiniLM {meta.get('quantization', 'onnx').upper()}"
                else:
                    vec_primary, meta = build_vector_index_from_base_model(
                        rows, Path(primary_dir), base_cache_source=base_cache_source, threads=threads
                    )
                    label = "base FastEmbed MiniLM"
                vector_backends["primary"] = {"status": "ok", **meta}
                _register_vector_configs(vec_primary, "", label, include_ungated_and_multi=True)
            except Exception as exc:  # noqa: BLE001
                err_msg = f"{type(exc).__name__}: {exc}"
                vector_backends["primary"] = {"status": f"chưa chạy được vì {err_msg}", "error": err_msg}
                _mark_vector_unavailable("", err_msg, include_extra=True)
            finally:
                if vec_primary is not None:
                    vec_primary.close()

        # Secondary comparison backend: when primary used fine-tuned export AND base cache exists, compare head-to-head!
        if embedding_export is not None and base_cache_source is not None and base_cache_source.is_dir():
            with tempfile.TemporaryDirectory() as base_dir:
                vec_base = None
                try:
                    vec_base, base_meta = build_vector_index_from_base_model(
                        rows, Path(base_dir), base_cache_source=base_cache_source, threads=threads
                    )
                    vector_backends["base_fastembed"] = {"status": "ok", **base_meta}
                    _register_vector_configs(
                        vec_base, "_base", "base FastEmbed MiniLM", include_ungated_and_multi=False
                    )
                except Exception as exc:  # noqa: BLE001
                    err_msg = f"{type(exc).__name__}: {exc}"
                    vector_backends["base_fastembed"] = {"status": f"chưa chạy được vì {err_msg}", "error": err_msg}
                    _mark_vector_unavailable("_base", err_msg, include_extra=False)
                finally:
                    if vec_base is not None:
                        vec_base.close()

    # Aggregate metrics per group
    group_reports: dict[str, Any] = {}
    for g_idx, (gname, gcases) in enumerate(groups.items()):
        cfg_summaries: dict[str, Any] = {}
        for c_idx, (cname, crun) in enumerate(config_runs.items()):
            cfg_summaries[cname] = summarize_config_for_group(
                crun,
                gcases,
                n_resamples=n_resamples,
                seed=seed + g_idx * 1000 + c_idx * 31,
            )
        group_reports[gname] = {
            "n_queries": len(gcases),
            "configs": cfg_summaries,
        }

    # Paired bootstrap significance comparisons
    comparison_pairs: list[tuple[str, str]] = [
        ("hybrid_rrf_rerank", "keyword_only"),
        ("hybrid_rrf_rerank", "vector_only"),
        ("hybrid_rrf_rerank", "keyword_rerank"),
        ("hybrid_rrf_rerank", "hybrid_rrf"),
        ("hybrid_rrf", "keyword_rerank"),
        ("hybrid_rrf", "keyword_only"),
        ("hybrid_rrf", "vector_only"),
        ("hybrid_multi", "hybrid_rrf_rerank"),
        ("hybrid_multi", "keyword_rerank"),
        ("bm25_fulltext", "keyword_rerank"),
    ]
    if "hybrid_rrf_rerank_base" in config_runs:
        comparison_pairs.extend([
            ("hybrid_rrf_rerank", "hybrid_rrf_rerank_base"),
            ("hybrid_rrf", "hybrid_rrf_base"),
            ("vector_only", "vector_only_base"),
        ])

    paired_reports: dict[str, dict[str, Any]] = {}
    compare_metrics = ("hit_at1", "recall_at5", "mrr", "ndcg_at5")
    for g_idx, (gname, gcases) in enumerate(groups.items()):
        g_pairs: dict[str, Any] = {}
        for p_idx, (cfg_b, cfg_a) in enumerate(comparison_pairs):
            run_a = config_runs.get(cfg_a)
            run_b = config_runs.get(cfg_b)
            if not run_a or not run_b or run_a.get("status") != "ok" or run_b.get("status") != "ok":
                continue
            pair_key = f"{cfg_b}_vs_{cfg_a}"
            metric_tests: dict[str, Any] = {}
            for m_idx, mkey in enumerate(compare_metrics):
                scores_a = [run_a["metrics_by_id"][c["id"]][mkey] for c in gcases]
                scores_b = [run_b["metrics_by_id"][c["id"]][mkey] for c in gcases]
                metric_tests[mkey] = paired_bootstrap_test(
                    scores_a,
                    scores_b,
                    n_resamples=n_resamples,
                    seed=seed + 50000 + g_idx * 1000 + p_idx * 50 + m_idx * 7,
                )
            g_pairs[pair_key] = metric_tests
        paired_reports[gname] = g_pairs

    # Optional end-to-end /api/chat/stream benchmark
    e2e_stream_report: dict[str, Any] | None = None
    if run_e2e_stream:
        corpus_urls = {r["source_url"] for r in rows}
        e2e_modes: dict[str, Any] = {}
        e2e_modes["e2e_offline_no_llm"] = run_e2e_stream_mode(
            "e2e_offline_no_llm",
            enable_vectors=False,
            llm_provider="none",
            llm_model="",
            ollama_url=ollama_url,
            embedding_export=None,
            base_cache_source=None,
            groups=groups,
            corpus_urls=corpus_urls,
            n_resamples=n_resamples,
            seed=seed + 80000,
        )
        if not offline_only and embedding_export is not None:
            e2e_modes["e2e_vectors_int8_no_llm"] = run_e2e_stream_mode(
                "e2e_vectors_int8_no_llm",
                enable_vectors=True,
                llm_provider="none",
                llm_model="",
                ollama_url=ollama_url,
                embedding_export=embedding_export,
                base_cache_source=None,
                groups=groups,
                corpus_urls=corpus_urls,
                n_resamples=n_resamples,
                seed=seed + 81000,
            )
            e2e_modes["e2e_vectors_int8_ollama_cpu"] = run_e2e_stream_mode(
                "e2e_vectors_int8_ollama_cpu",
                enable_vectors=True,
                llm_provider="ollama",
                llm_model=ollama_model,
                ollama_url=ollama_url,
                llm_num_gpu=0,
                embedding_export=embedding_export,
                base_cache_source=None,
                groups=groups,
                corpus_urls=corpus_urls,
                n_resamples=n_resamples,
                seed=seed + 82000,
            )
            e2e_modes["e2e_vectors_int8_ollama_gpu"] = run_e2e_stream_mode(
                "e2e_vectors_int8_ollama_gpu",
                enable_vectors=True,
                llm_provider="ollama",
                llm_model=ollama_model,
                ollama_url=ollama_url,
                llm_num_gpu=-1,
                embedding_export=embedding_export,
                base_cache_source=None,
                groups=groups,
                corpus_urls=corpus_urls,
                n_resamples=n_resamples,
                seed=seed + 82500,
            )
        if not offline_only and base_cache_source is not None and base_cache_source.is_dir():
            e2e_modes["e2e_vectors_base_no_llm"] = run_e2e_stream_mode(
                "e2e_vectors_base_no_llm",
                enable_vectors=True,
                llm_provider="none",
                llm_model="",
                ollama_url=ollama_url,
                embedding_export=None,
                base_cache_source=base_cache_source,
                groups=groups,
                corpus_urls=corpus_urls,
                n_resamples=n_resamples,
                seed=seed + 83000,
            )

        # Paired E2E citation & TTFT comparisons (INT8 no-LLM vs offline; INT8 Ollama vs INT8 no-LLM)
        e2e_paired: dict[str, Any] = {}
        e2e_pair_specs = [
            ("e2e_vectors_int8_no_llm", "e2e_offline_no_llm"),
            ("e2e_vectors_int8_ollama_cpu", "e2e_vectors_int8_no_llm"),
            ("e2e_vectors_int8_ollama_gpu", "e2e_vectors_int8_no_llm"),
            ("e2e_vectors_int8_ollama_gpu", "e2e_vectors_int8_ollama_cpu"),
            ("e2e_vectors_int8_no_llm", "e2e_vectors_base_no_llm"),
        ]
        for gname in ("dev_canonical", "frozen_paraphrase", "all_paraphrase", "all_pooled"):
            gcases = groups[gname]
            g_res: dict[str, Any] = {}
            for m_b, m_a in e2e_pair_specs:
                ra, rb = e2e_modes.get(m_a), e2e_modes.get(m_b)
                if not ra or not rb or ra.get("status") != "ok" or rb.get("status") != "ok":
                    continue
                g_res[f"{m_b}_vs_{m_a}"] = {
                    "citation_recall": paired_bootstrap_test(
                        [ra["per_case"][c["id"]]["citation_recall"] for c in gcases],
                        [rb["per_case"][c["id"]]["citation_recall"] for c in gcases],
                        n_resamples=n_resamples,
                        seed=seed + 90001,
                    ),
                    "citation_any_hit": paired_bootstrap_test(
                        [ra["per_case"][c["id"]]["citation_any_hit"] for c in gcases],
                        [rb["per_case"][c["id"]]["citation_any_hit"] for c in gcases],
                        n_resamples=n_resamples,
                        seed=seed + 90007,
                    ),
                    "ttft_ms_delta": paired_bootstrap_test(
                        [ra["per_case"][c["id"]]["ttft_ms"] for c in gcases],
                        [rb["per_case"][c["id"]]["ttft_ms"] for c in gcases],
                        n_resamples=n_resamples,
                        seed=seed + 90013,
                        decimals=3,
                    ),
                }
            e2e_paired[gname] = g_res

        # Strip per_case verbosity only? Keep compact per_case for full auditability!
        e2e_stream_report = {
            "endpoint": "POST /api/chat/stream",
            "ttft_definition": (
                "Elapsed milliseconds from POST dispatch to first SSE content event "
                "('delta' with text or 'done' with verified answer), excluding 'status' events."
            ),
            "modes": e2e_modes,
            "paired_comparisons": e2e_paired,
        }

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "commit_sha": _git_commit_sha(),
        "methodology": {
            "bootstrap_resamples": n_resamples,
            "bootstrap_seed": seed,
            "confidence_level": 0.95,
            "paired_significance_test": "percentile_bootstrap_ci95_and_exact_sign_flip_randomization_two_sided",
            "timing_rounds_per_query": timing_rounds,
            "vector_cache_policy": (
                "Uncached steady-state timings clear VectorIndex._query_vectors before each timed query "
                "(after ONNX warm-up); cached repeat timings are reported separately."
            ),
            "production_code_modified": False,
        },
        "unsupported_components": {
            "neural_cross_encoder_rerank": NEURAL_CROSS_ENCODER_STATUS,
        },
        "corpus": {
            "faq_count": len(rows),
            "reviewed_public_count": sum(1 for r in rows if r["status"] == "reviewed_public"),
            "needs_confirmation_count": sum(1 for r in rows if r["status"] == "needs_confirmation"),
            "corpus_sha256": corpus_sha256,
            "sources": ["data/faq/library.json", "data/faq/public-library-*.json"],
        },
        "benchmark": {
            "counts": benchmark["counts"],
            "query_benchmark_sha256": benchmark["query_benchmark_sha256"],
            "independent_dataset_sha256": benchmark["independent_dataset_sha256"],
            "natural_source_file_sha256": benchmark["natural_source_file_sha256"],
            "excluded_independent_cases": benchmark["excluded_independent_cases"],
        },
        "vector_backends": vector_backends,
        "corpus_expansion_diagnostic": compute_corpus_expansion_diagnostic(rows),
        "retrieval_ablation": {
            "config_descriptions": {
                name: run.get("description", run.get("status")) for name, run in config_runs.items()
            },
            "groups": group_reports,
            "paired_comparisons": paired_reports,
        },
        "e2e_stream_benchmark": e2e_stream_report,
    }
    report["recommendation"] = _build_recommendation(report)
    return report


def format_console_summary(report: dict[str, Any]) -> str:
    """Format a compact, readable summary table for stdout."""
    lines = [
        f"=== UTH Library Retrieval Ablation (commit={report['commit_sha']}, FAQs={report['corpus']['faq_count']}) ===",
        f"corpus_sha256={report['corpus']['corpus_sha256']}",
        f"query_benchmark_sha256={report['benchmark']['query_benchmark_sha256']}",
        f"neural_cross_encoder_rerank: {report['unsupported_components']['neural_cross_encoder_rerank']}",
        "",
    ]
    for gname in ("dev_canonical", "frozen_paraphrase", "natural_paraphrase", "all_paraphrase", "all_pooled"):
        g = report["retrieval_ablation"]["groups"][gname]
        lines.append(f"--- Group: {gname} (n={g['n_queries']}) ---")
        lines.append(
            f"{'Config':26s} | {'Hit@1':>18s} | {'Recall@5':>18s} | {'MRR':>18s} | {'nDCG@5':>18s} | {'p50/p95 ms':>15s}"
        )
        for cname, cdata in g["configs"].items():
            if cdata.get("status") != "ok":
                lines.append(f"{cname:26s} | {cdata.get('status')}")
                continue
            m = cdata["metrics"]
            lat = cdata["latency_ms"]

            def fmt(key: str, metrics_map: dict[str, Any] = m) -> str:
                x = metrics_map[key]
                return f"{x['estimate']:.3f}[{x['ci95_low']:.2f},{x['ci95_high']:.2f}]"

            lat_s = f"{lat['uncached_p50_ms']['estimate']:.2f}/{lat['uncached_p95_ms']['estimate']:.2f}"
            lines.append(
                f"{cname:26s} | {fmt('hit_at1'):>18s} | {fmt('recall_at5'):>18s} | "
                f"{fmt('mrr'):>18s} | {fmt('ndcg_at5'):>18s} | {lat_s:>15s}"
            )
        lines.append("")

    e2e = report.get("e2e_stream_benchmark")
    if e2e:
        lines.append("--- End-to-End /api/chat/stream (all_pooled n=48) ---")
        for mname, mdata in e2e["modes"].items():
            if mdata.get("status") != "ok":
                lines.append(f"  {mname:26s}: {mdata.get('status')}")
                continue
            g = mdata["groups"]["all_pooled"]
            gp = mdata["groups"]["frozen_paraphrase"]
            lines.append(
                f"  {mname:26s}: cit_recall={g['citation_recall']['estimate']:.3f} "
                f"(frozen={gp['citation_recall']['estimate']:.3f}) | "
                f"TTFT p50/p95={g['ttft_ms']['p50']['estimate']:.1f}/{g['ttft_ms']['p95']['estimate']:.1f}ms | "
                f"RAG calls={g['rag_only_ttft_ms']['count']} (p50={g['rag_only_ttft_ms']['p50']})"
            )
        lines.append("")
    return "\n".join(lines)


def _auto_detect_path(candidates: Sequence[Path]) -> Path | None:
    for path in candidates:
        if path.exists():
            return path
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path.")
    parser.add_argument(
        "--embedding-export",
        type=Path,
        default=None,
        help="Optional verified local onnx-int8-parity.json or onnx-parity.json path (read-only).",
    )
    parser.add_argument(
        "--base-model-cache",
        type=Path,
        default=None,
        help="Optional cached FastEmbed base model folder to copy read-only into temp dir for head-to-head comparison.",
    )
    parser.add_argument("--offline-only", action="store_true", help="Skip ONNX/Qdrant vector configs (fast offline mode).")
    parser.add_argument("--e2e-stream", action="store_true", help="Also run end-to-end /api/chat/stream TTFT + citation benchmark.")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-model", default="qwen3:1.7b")
    parser.add_argument("--bootstrap-resamples", type=int, default=DEFAULT_BOOTSTRAP_RESAMPLES)
    parser.add_argument("--seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    parser.add_argument("--timing-rounds", type=int, default=3)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args(argv)

    embedding_export = args.embedding_export
    if embedding_export is None and not args.offline_only:
        env_export = os.getenv("EMBEDDING_EXPORT", "").strip()
        if env_export and Path(env_export).is_file():
            embedding_export = Path(env_export)
        else:
            embedding_export = _auto_detect_path([
                ROOT / "training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json",
            ])

    base_cache = args.base_model_cache
    if base_cache is None and not args.offline_only:
        base_cache = _auto_detect_path([
            ROOT / "backend/runtime/models/models--Qdrant--paraphrase-multilingual-MiniLM-L12-v2-onnx-Q",
        ])

    report = run_ablation(
        embedding_export=embedding_export,
        base_cache_source=base_cache,
        offline_only=args.offline_only,
        run_e2e_stream=args.e2e_stream,
        ollama_url=args.ollama_url,
        ollama_model=args.ollama_model,
        n_resamples=args.bootstrap_resamples,
        seed=args.seed,
        timing_rounds=args.timing_rounds,
        threads=args.threads,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = format_console_summary(report)
    sys.stdout.buffer.write((summary + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
