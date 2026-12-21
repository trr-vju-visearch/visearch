"""WAND top-k dynamic pruning algorithm and exact exhaustive baseline (F3, T5, N2)."""

from __future__ import annotations

import heapq
import math
from collections import Counter
from dataclasses import dataclass

from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .scoring import term_score

# Floating-point margin so IEEE-754 rounding never over-prunes a boundary or tie-break doc.
_FLOAT_EPS: float = 1e-12


@dataclass(frozen=True)
class ScoredDoc:
    doc_id: int
    score: float


@dataclass
class WandStats:
    docs_scored: int = 0
    skip_calls: int = 0
    pivot_iterations: int = 0
    candidate_postings_total: int = 0


@dataclass
class _TermCursor:
    term: str
    iterator: PostingIterator
    weight: float
    upper_bound: float
    df: int


def _to_weight_map(query_terms: list[str] | dict[str, float]) -> dict[str, float]:
    if isinstance(query_terms, dict):
        return {t: float(w) for t, w in query_terms.items() if w > 0.0}
    counts = Counter(query_terms)
    return {t: float(c) for t, c in counts.items() if c > 0}


def wand_search(
    query_terms: list[str] | dict[str, float],
    index: RankedIndexInterface,
    k: int = 10,
    model: str = "bm25",
    accent_sensitive: bool = True,
    k1: float = 1.2,
    b: float = 0.75,
    stats: WandStats | None = None,
) -> list[ScoredDoc]:
    """Top-k ranked retrieval using Broder et al. WAND with deterministic tie-breaking.

    Tie-breaking rule: higher score first; on equal score, smaller doc_id wins.
    Min-heap stores (score, -doc_id) so heap[0] is always the worst document in top-k.
    """
    if k <= 0:
        return []
    weights = _to_weight_map(query_terms)
    if not weights:
        return []

    n_docs = index.get_num_docs()
    if n_docs <= 0:
        return []
    avgdl = index.get_avg_doc_length()

    active: list[_TermCursor] = []
    for term, q_weight in weights.items():
        df = index.get_df(term, accent_sensitive=accent_sensitive)
        if df <= 0:
            continue
        ub = index.get_upper_bound(
            term, model=model, accent_sensitive=accent_sensitive, k1=k1, b=b
        )
        if ub <= 0.0:
            continue
        it = index.get_posting_iterator(term, accent_sensitive=accent_sensitive)
        if it.doc() == NO_MORE_DOCS:
            continue
        active.append(
            _TermCursor(
                term=term,
                iterator=it,
                weight=q_weight,
                upper_bound=q_weight * ub,
                df=df,
            )
        )
        if stats is not None:
            stats.candidate_postings_total += df

    if not active:
        return []

    top_k: list[tuple[float, int]] = []  # min-heap of (score, -doc_id)

    while active:
        if stats is not None:
            stats.pivot_iterations += 1

        active.sort(key=lambda c: (c.iterator.doc(), c.term))

        if len(top_k) < k:
            pivot_idx = 0
        else:
            threshold = top_k[0][0]
            cutoff = threshold - _FLOAT_EPS
            pivot_idx = -1
            running_ubs: list[float] = []
            for idx, cur in enumerate(active):
                running_ubs.append(cur.upper_bound)
                if math.fsum(running_ubs) >= cutoff:
                    pivot_idx = idx
                    break
            if pivot_idx == -1:
                break

        pivot_doc = active[pivot_idx].iterator.doc()
        if pivot_doc == NO_MORE_DOCS:
            break

        if active[0].iterator.doc() == pivot_doc:
            # Exact evaluation across all cursors aligned at pivot_doc.
            doc_len = index.get_doc_length(pivot_doc)
            contribs: list[float] = []
            matched: list[_TermCursor] = []
            for cur in active:
                if cur.iterator.doc() != pivot_doc:
                    break
                tf = cur.iterator.tf()
                contribs.append(
                    cur.weight
                    * term_score(
                        model, tf, doc_len, avgdl, n_docs, cur.df, k1=k1, b=b
                    )
                )
                matched.append(cur)

            score = math.fsum(contribs)
            if stats is not None:
                stats.docs_scored += 1

            entry = (score, -pivot_doc)
            if len(top_k) < k:
                heapq.heappush(top_k, entry)
            elif entry > top_k[0]:
                heapq.heapreplace(top_k, entry)

            for cur in matched:
                cur.iterator.next()
            active = [c for c in active if c.iterator.doc() != NO_MORE_DOCS]
        else:
            # Pick the cursor strictly before pivot_doc with the largest df to maximize skip distance.
            advance_cur = max(
                (c for c in active[:pivot_idx] if c.iterator.doc() < pivot_doc),
                key=lambda c: (c.df, c.term),
            )
            advance_cur.iterator.skip_to(pivot_doc)
            if stats is not None:
                stats.skip_calls += 1
            if advance_cur.iterator.doc() == NO_MORE_DOCS:
                active = [c for c in active if c.iterator.doc() != NO_MORE_DOCS]

    top_k.sort(reverse=True)
    return [ScoredDoc(doc_id=-neg_doc, score=score) for score, neg_doc in top_k]


def exhaustive_search(
    query_terms: list[str] | dict[str, float],
    index: RankedIndexInterface,
    k: int = 10,
    model: str = "bm25",
    accent_sensitive: bool = True,
    k1: float = 1.2,
    b: float = 0.75,
) -> list[ScoredDoc]:
    """Exact exhaustive DAAT/TAAT baseline for N2 correctness verification against WAND."""
    if k <= 0:
        return []
    weights = _to_weight_map(query_terms)
    if not weights:
        return []

    n_docs = index.get_num_docs()
    if n_docs <= 0:
        return []
    avgdl = index.get_avg_doc_length()

    doc_contribs: dict[int, list[float]] = {}
    for term, q_weight in weights.items():
        df = index.get_df(term, accent_sensitive=accent_sensitive)
        if df <= 0:
            continue
        it = index.get_posting_iterator(term, accent_sensitive=accent_sensitive)
        while it.doc() != NO_MORE_DOCS:
            d = it.doc()
            tf = it.tf()
            doc_len = index.get_doc_length(d)
            w = q_weight * term_score(model, tf, doc_len, avgdl, n_docs, df, k1=k1, b=b)
            if w > 0.0:
                doc_contribs.setdefault(d, []).append(w)
            it.next()

    scored = [
        ScoredDoc(doc_id=d, score=math.fsum(parts)) for d, parts in doc_contribs.items()
    ]
    scored.sort(key=lambda sd: (-sd.score, sd.doc_id))
    return scored[:k]
