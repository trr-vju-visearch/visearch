"""Ranking scoring models: Lucene-compatible BM25 and log-scaled TF-IDF (F3, T5)."""

from __future__ import annotations

import math


def bm25_idf(n_docs: int, df: int) -> float:
    """Lucene BM25 IDF: ln(1 + (N - df + 0.5) / (df + 0.5)).

    Strictly positive for all 1 <= df <= N, ensuring w(t, d) >= 0 and U_t >= 0
    for the WAND pruning invariant (T5) and parity with Pyserini/Lucene (N4).
    """
    if n_docs <= 0 or df <= 0:
        return 0.0
    return math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))


def bm25_term_score(
    tf: int,
    doc_len: int,
    avgdl: float,
    n_docs: int,
    df: int,
    k1: float = 1.2,
    b: float = 0.75,
) -> float:
    """Single-term BM25 contribution w_BM25(t, d)."""
    if tf <= 0 or df <= 0 or n_docs <= 0:
        return 0.0
    safe_avgdl = avgdl if avgdl > 0.0 else 1.0
    idf = bm25_idf(n_docs, df)
    denom = tf + k1 * (1.0 - b + b * (doc_len / safe_avgdl))
    return idf * (tf * (k1 + 1.0)) / denom


def tfidf_idf(n_docs: int, df: int) -> float:
    """Smooth positive IDF for TF-IDF: ln(1 + N / df)."""
    if n_docs <= 0 or df <= 0:
        return 0.0
    return math.log(1.0 + n_docs / df)


def tfidf_term_score(tf: int, n_docs: int, df: int) -> float:
    """Single-term log-scaled TF-IDF contribution: (1 + ln(tf)) * ln(1 + N / df)."""
    if tf <= 0 or df <= 0 or n_docs <= 0:
        return 0.0
    return (1.0 + math.log(tf)) * tfidf_idf(n_docs, df)


def term_score(
    model: str,
    tf: int,
    doc_len: int,
    avgdl: float,
    n_docs: int,
    df: int,
    k1: float = 1.2,
    b: float = 0.75,
) -> float:
    """Dispatch single-term weight computation for 'bm25' or 'tfidf'."""
    m = model.lower()
    if m == "bm25":
        return bm25_term_score(tf, doc_len, avgdl, n_docs, df, k1=k1, b=b)
    if m == "tfidf":
        return tfidf_term_score(tf, n_docs, df)
    raise ValueError(f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ 'bm25', 'tfidf'.")
