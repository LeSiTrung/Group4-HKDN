"""Rank current FAQ rows and check each part before presenting joint answers."""

import re
from collections import Counter

from .faq_bm25 import bm25
from .rag_service import normalize, tokens


def parts(query):
    split = re.split(
        r"[?;!\n]+|\s+(?:và nếu|đồng thời cho (?:em|tôi) hỏi|ngoài ra)\s+",
        query,
        flags=re.IGNORECASE,
    )
    return [s.strip() for s in split if tokens(s)] or [query]


def related_guide(query, rows, anchors):
    """Find a unique reviewed next step for a matching troubleshooting FAQ."""
    text = normalize(query)
    rules = (
        (
            "opac",
            "khong co ket qua",
            r"khong (?:co|ra|tim thay)|(?:ra|ket qua) (?:so )?0|0 ket qua",
            "tac gia hoac nhan de",
        ),
        (
            "support",
            "quen mat khau",
            r"lien he|ben nao|ho tro|email|nho ai|hoi ai",
            "lien he thu vien",
        ),
        (
            "resources",
            "truy cap",
            r"huong dan|cach (?:xu ly|su dung)|lam sao",
            "huong dan su dung tung co so du lieu",
        ),
    )
    for anchor in anchors:
        for category, issue, intent, detail in rules:
            if (
                anchor["category"] != category
                or issue not in normalize(anchor["question"])
                or not re.search(r"\b(?:" + intent + r")\b", text)
            ):
                continue
            choices = [
                r
                for r in rows
                if r["category"] == category
                and r["id"] != anchor["id"]
                and detail in normalize(r["question"])
            ]
            if len(choices) == 1 and choices[0]["status"] in (
                "reviewed_public",
                "verified",
            ):
                return choices[0]
    return None


def combine(query, rows, ranked, *, use_parts=True, search=None):
    """Weighted reciprocal ranks. Never interpret BM25 scores as confidence."""
    base = [row["id"] for row, _ in ranked]
    units = parts(query) if use_parts else [query]
    votes = Counter()

    def vote(ids, weight):
        for position, key in enumerate(ids[:10], 1):
            votes[key] += weight / (position + 2)

    vote(base, 1)
    if len(normalize(query).split()) >= 8 or len(units) > 1:
        if search is None:
            search = bm25(rows)
        vote(search(query), 2)
        if len(units) > 1:
            for part in units[:4]:
                vote(search(part), 1 / len(units))
    by_id = {row["id"]: row for row in rows}
    ordered = [key for key in sorted(votes, key=lambda key: (-votes[key], key)) if key in by_id]
    if use_parts:
        guide = related_guide(query, rows, [by_id[key] for key in ordered[:2]])
        if guide and guide["id"] not in ordered[:3] and guide["id"] in by_id:
            ordered.insert(2, guide["id"])
    candidates = [by_id[key] for key in ordered[:3]]
    coverage = []
    for unit in units[:4]:
        words = tokens(unit)
        matches = []
        for row in candidates:
            meta = tokens(
                " ".join([row["question"], *row["aliases"], *row["keywords"]])
            )
            overlap = words & (meta | tokens(row["answer"]))
            if (
                len(overlap) >= 2
                and len(overlap) / len(words) >= 0.45
                and len(words & meta) >= 2
            ):
                matches.append((len(overlap) + len(words & meta), row["id"]))
        matches.sort(key=lambda x: -x[0])
        ambiguous = len(matches) > 1 and matches[0][0] == matches[1][0]
        coverage.append(
            {
                "part": unit,
                "id": matches[0][1] if matches and not ambiguous else None,
                "ambiguous": ambiguous,
            }
        )
    return {"ids": ordered[:3], "coverage": coverage, "overflow": len(units) > 4}


def joint_answer(query, rows, ranked):
    units = parts(query)
    if len(units) < 2:
        return None
    if len(units) > 4:
        return []
    check = combine(query, rows, ranked)
    ids = list(dict.fromkeys(item["id"] for item in check["coverage"]))
    if None in ids:
        return []
    chosen = {r["id"]: r for r in rows if r["id"] in ids}
    safe_categories = {
        "search",
        "catalog",
        "opac",
        "resources",
        "digital",
        "reading_room",
        "training",
        "search_guide",
        "catalog_guide",
    }
    for row in chosen.values():
        if (
            row["status"] not in ("reviewed_public", "verified")
            or row["category"] not in safe_categories
        ):
            return []
        if any(
            normalize(r["question"]) == normalize(row["question"])
            and r["answer"].strip() != row["answer"].strip()
            for r in rows
        ):
            return []
    return [chosen[i] for i in ids]
