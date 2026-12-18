"""Full-text FAQ baseline for offline experiments and staff inspection only."""

import math
from collections import Counter

from .rag_service import normalize


def bm25(rows):
    """Build an index over an already filtered snapshot. Scores are not probabilities."""
    docs = [
        Counter(
            normalize(
                " ".join([r["question"], *r["aliases"], *r["keywords"], r["answer"]])
            ).split()
        )
        for r in rows
    ]
    sizes = [sum(doc.values()) for doc in docs]
    avg = sum(sizes) / len(docs) if docs else 0
    counts = Counter(term for doc in docs for term in doc)
    weights = {
        term: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
        for term, n in counts.items()
    }

    def search(query):
        terms = sorted(set(normalize(query).split()) & weights.keys())
        if not terms:
            return []
        scores = []
        for row, doc, size in zip(rows, docs, sizes, strict=True):
            score = sum(
                weights[t] * doc[t] * 2.2 / (doc[t] + 1.2 * (0.25 + 0.75 * size / avg))
                for t in terms
            )
            if score > 0:
                scores.append((-score, row["id"]))
        return [i for _, i in sorted(scores)]

    return search
