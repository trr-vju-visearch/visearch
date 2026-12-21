"""WAND top-k dynamic pruning algorithm and exact exhaustive baseline (F3, T5, N2)."""

from __future__ import annotations

import heapq
import math
from collections import Counter
from dataclasses import dataclass

from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .scoring import bm25_idf, term_score, tfidf_idf

try:
    from . import _wand_cpp  # type: ignore[attr-defined]
except ImportError:
    _wand_cpp = None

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


class _TermCursor:
    __slots__ = ("term", "iterator", "doc_id", "weight", "upper_bound", "df", "idf", "is_bm25", "k1_p1", "k1", "one_minus_b", "b", "safe_avgdl")

    def __init__(
        self,
        term: str,
        iterator: PostingIterator,
        doc_id: int,
        weight: float,
        upper_bound: float,
        df: int,
        idf: float,
        is_bm25: bool,
        k1_p1: float,
        k1: float,
        one_minus_b: float,
        b: float,
        safe_avgdl: float,
    ) -> None:
        self.term = term
        self.iterator = iterator
        self.doc_id = doc_id
        self.weight = weight
        self.upper_bound = upper_bound
        self.df = df
        self.idf = idf
        self.is_bm25 = is_bm25
        self.k1_p1 = k1_p1
        self.k1 = k1
        self.one_minus_b = one_minus_b
        self.b = b
        self.safe_avgdl = safe_avgdl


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
    use_cpp: bool = True,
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
    m = model.lower()
    if m not in ("bm25", "tfidf"):
        raise ValueError(f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ 'bm25', 'tfidf'.")
    is_bm25 = m == "bm25"

    # Zero-copy C++ fast path when compiled and supported by the index.
    if (
        use_cpp
        and _wand_cpp is not None
        and hasattr(index, "get_flat_posting_arrays")
        and hasattr(index, "doc_lengths")
    ):
        cpp_terms: list[tuple[object, object, float, float, int]] = []
        cand_total = 0
        for term, q_weight in weights.items():
            df = index.get_df(term, accent_sensitive=accent_sensitive)
            if df <= 0:
                continue
            ub = index.get_upper_bound(
                term, model=m, accent_sensitive=accent_sensitive, k1=k1, b=b
            )
            if ub <= 0.0:
                continue
            d_arr, t_arr = index.get_flat_posting_arrays(term, accent_sensitive=accent_sensitive)
            if not d_arr:
                continue
            cpp_terms.append((d_arr, t_arr, q_weight, q_weight * ub, df))
            cand_total += df
        if stats is not None:
            stats.candidate_postings_total += cand_total
        if not cpp_terms:
            return []
        tombstones_arr = (
            index.get_tombstones_sorted() if hasattr(index, "get_tombstones_sorted") else None
        )
        raw_results, docs_scored, skip_calls, pivot_iters = _wand_cpp.wand_search(
            cpp_terms,
            index.doc_lengths,
            n_docs,
            avgdl,
            k,
            m,
            k1,
            b,
            tombstones_arr,
        )
        if stats is not None:
            stats.docs_scored += docs_scored
            stats.skip_calls += skip_calls
            stats.pivot_iterations += pivot_iters
        return [ScoredDoc(doc_id=d, score=s) for d, s in raw_results]

    safe_avgdl = avgdl if avgdl > 0.0 else 1.0
    one_minus_b = 1.0 - b
    k1_p1 = k1 + 1.0
    fsum = math.fsum
    log = math.log
    heappush = heapq.heappush
    heapreplace = heapq.heapreplace

    active: list[_TermCursor] = []
    cand_total = 0
    for term, q_weight in weights.items():
        df = index.get_df(term, accent_sensitive=accent_sensitive)
        if df <= 0:
            continue
        ub = index.get_upper_bound(
            term, model=m, accent_sensitive=accent_sensitive, k1=k1, b=b
        )
        if ub <= 0.0:
            continue
        it = index.get_posting_iterator(term, accent_sensitive=accent_sensitive)
        cur_doc = it.doc()
        if cur_doc == NO_MORE_DOCS:
            continue
        idf = bm25_idf(n_docs, df) if is_bm25 else tfidf_idf(n_docs, df)
        active.append(
            _TermCursor(
                term=term,
                iterator=it,
                doc_id=cur_doc,
                weight=q_weight,
                upper_bound=q_weight * ub,
                df=df,
                idf=idf,
                is_bm25=is_bm25,
                k1_p1=k1_p1,
                k1=k1,
                one_minus_b=one_minus_b,
                b=b,
                safe_avgdl=safe_avgdl,
            )
        )
        cand_total += df

    if stats is not None:
        stats.candidate_postings_total += cand_total

    if not active:
        return []

    top_k: list[tuple[float, int]] = []  # min-heap of (score, -doc_id)
    get_doc_length = index.get_doc_length
    pivot_iters = 0
    docs_scored = 0
    skip_calls = 0

    while active:
        pivot_iters += 1
        active.sort(key=lambda c: (c.doc_id, c.term))

        if len(top_k) < k:
            pivot_idx = 0
        else:
            cutoff = top_k[0][0] - _FLOAT_EPS
            pivot_idx = -1
            running_ub = 0.0
            for idx, cur in enumerate(active):
                running_ub += cur.upper_bound
                if running_ub >= cutoff:
                    # Re-check with exact fsum only near boundary to avoid rounding over-pruning.
                    if running_ub >= cutoff + 1e-9 or fsum(c.upper_bound for c in active[: idx + 1]) >= cutoff:
                        pivot_idx = idx
                        break
            if pivot_idx == -1:
                break

        pivot_doc = active[pivot_idx].doc_id
        if pivot_doc == NO_MORE_DOCS:
            break

        if active[0].doc_id == pivot_doc:
            # Exact evaluation across all cursors aligned at pivot_doc.
            doc_len = get_doc_length(pivot_doc)
            contribs: list[float] = []
            matched: list[_TermCursor] = []
            for cur in active:
                if cur.doc_id != pivot_doc:
                    break
                tf = cur.iterator.tf()
                if tf > 0:
                    # Match scoring.py operation order exactly for bit-for-bit IEEE-754 parity.
                    if cur.is_bm25:
                        denom = tf + cur.k1 * (cur.one_minus_b + cur.b * (doc_len / cur.safe_avgdl))
                        contribs.append(cur.weight * (cur.idf * (tf * cur.k1_p1) / denom))
                    else:
                        contribs.append(cur.weight * ((1.0 + log(tf)) * cur.idf))
                matched.append(cur)

            score = fsum(contribs)
            docs_scored += 1

            entry = (score, -pivot_doc)
            if len(top_k) < k:
                heappush(top_k, entry)
            elif entry > top_k[0]:
                heapreplace(top_k, entry)

            removed = False
            for cur in matched:
                nxt = cur.iterator.next()
                cur.doc_id = nxt
                if nxt == NO_MORE_DOCS:
                    removed = True
            if removed:
                active = [c for c in active if c.doc_id != NO_MORE_DOCS]
        else:
            # Pick the cursor strictly before pivot_doc with the largest df to maximize skip distance.
            advance_cur = max(
                (c for c in active[:pivot_idx] if c.doc_id < pivot_doc),
                key=lambda c: (c.df, c.term),
            )
            nxt = advance_cur.iterator.skip_to(pivot_doc)
            advance_cur.doc_id = nxt
            skip_calls += 1
            if nxt == NO_MORE_DOCS:
                active = [c for c in active if c.doc_id != NO_MORE_DOCS]

    if stats is not None:
        stats.docs_scored += docs_scored
        stats.skip_calls += skip_calls
        stats.pivot_iterations += pivot_iters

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
