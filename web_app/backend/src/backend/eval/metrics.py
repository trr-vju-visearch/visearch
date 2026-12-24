"""Standard Information Retrieval evaluation metrics & Cohen's Kappa computation."""

from __future__ import annotations

import math
import sqlite3
import statistics
from typing import Any


def precision_at_k(ranked_doc_ids: list[int], qrels: dict[int, int], k: int = 10) -> float:
    """Compute binary Precision@k (relevance >= 1 treated as relevant)."""
    if k <= 0:
        return 0.0
    top = ranked_doc_ids[:k]
    if not top:
        return 0.0
    hits = sum(1 for doc_id in top if qrels.get(doc_id, 0) >= 1)
    return hits / float(k)


def average_precision(ranked_doc_ids: list[int], qrels: dict[int, int], k: int | None = None) -> float:
    """Compute Average Precision (AP) against binary relevance (rel >= 1)."""
    total_rel = sum(1 for rel in qrels.values() if rel >= 1)
    if total_rel <= 0:
        return 0.0
    seq = ranked_doc_ids[:k] if k is not None else ranked_doc_ids
    hits = 0
    sum_prec = 0.0
    for idx, doc_id in enumerate(seq, start=1):
        if qrels.get(doc_id, 0) >= 1:
            hits += 1
            sum_prec += hits / float(idx)
    return sum_prec / float(total_rel)


def dcg_at_k(relevances: list[int | float], k: int = 10) -> float:
    if k <= 0:
        return 0.0
    total = 0.0
    for idx, rel in enumerate(relevances[:k]):
        if rel > 0:
            total += (2.0 ** float(rel) - 1.0) / math.log2(idx + 2.0)
    return total


def ndcg_at_k(ranked_doc_ids: list[int], qrels: dict[int, int], k: int = 10) -> float:
    """Compute graded TREC nDCG@k matching visearch-dev/tests/eval_n4_ndcg.py."""
    if k <= 0:
        return 0.0
    ideal_rels = sorted((r for r in qrels.values() if r > 0), reverse=True)
    if not ideal_rels:
        return 0.0
    idcg = dcg_at_k(ideal_rels, k=k)
    if idcg <= 0.0:
        return 0.0
    actual = [max(0, qrels.get(doc_id, 0)) for doc_id in ranked_doc_ids[:k]]
    return dcg_at_k(actual, k=k) / idcg


def cohen_kappa(labels_a: list[int], labels_b: list[int], categories: tuple[int, ...] = (0, 1, 2, 3)) -> tuple[float, float]:
    """Compute unweighted multi-class Cohen's Kappa and observed agreement p_o.

    Returns (kappa, p_o).
    """
    n = len(labels_a)
    if n == 0 or n != len(labels_b):
        return 0.0, 0.0

    agree = sum(1 for a, b in zip(labels_a, labels_b) if a == b)
    p_o = agree / float(n)

    counts_a = {c: 0 for c in categories}
    counts_b = {c: 0 for c in categories}
    for a, b in zip(labels_a, labels_b):
        counts_a[a] = counts_a.get(a, 0) + 1
        counts_b[b] = counts_b.get(b, 0) + 1

    p_e = sum((counts_a.get(c, 0) / float(n)) * (counts_b.get(c, 0) / float(n)) for c in categories)
    if math.isclose(1.0 - p_e, 0.0, abs_tol=1e-12):
        return 1.0, p_o
    kappa = (p_o - p_e) / (1.0 - p_e)
    return kappa, p_o


def interpret_kappa(kappa: float) -> str:
    if kappa >= 0.81:
        return "Almost perfect agreement (Landis & Koch >= 0.81)"
    if kappa >= 0.61:
        return "Substantial agreement (0.61 - 0.80)"
    if kappa >= 0.41:
        return "Moderate agreement (0.41 - 0.60)"
    if kappa >= 0.21:
        return "Fair agreement (0.21 - 0.40)"
    return "Slight / poor agreement (< 0.21)"


def compute_eval_summary_from_sqlite(conn: sqlite3.Connection, k: int = 10) -> dict[str, Any]:
    """Compute Precision@k, MAP, nDCG@k, and Cohen's Kappa from eval_queries & eval_judgments."""
    queries = conn.execute(
        "SELECT qid, query_text, category, accent_sensitive FROM eval_queries ORDER BY qid"
    ).fetchall()
    judgments = conn.execute(
        """
        SELECT qid, doc_id, rank_visearch, annotator_1, annotator_2, consensus_rel
        FROM eval_judgments
        ORDER BY qid, COALESCE(rank_visearch, 9999), doc_id
        """
    ).fetchall()

    qrels_by_q: dict[str, dict[int, int]] = {}
    ranked_by_q: dict[str, list[tuple[int, int]]] = {}
    labels_a1: list[int] = []
    labels_a2: list[int] = []

    for row in judgments:
        qid = str(row["qid"])
        doc_id = int(row["doc_id"])
        rel = int(row["consensus_rel"])
        a1 = int(row["annotator_1"])
        a2 = int(row["annotator_2"])
        labels_a1.append(a1)
        labels_a2.append(a2)
        qrels_by_q.setdefault(qid, {})[doc_id] = rel
        if row["rank_visearch"] is not None:
            ranked_by_q.setdefault(qid, []).append((int(row["rank_visearch"]), doc_id))

    all_p: list[float] = []
    all_ap: list[float] = []
    all_ndcg: list[float] = []
    cat_buckets: dict[str, list[tuple[float, float, float]]] = {}

    for q in queries:
        qid = str(q["qid"])
        cat = str(q["category"])
        ordered_docs = [doc_id for _rk, doc_id in sorted(ranked_by_q.get(qid, []))]
        qrel = qrels_by_q.get(qid, {})
        p_val = precision_at_k(ordered_docs, qrel, k=k)
        ap_val = average_precision(ordered_docs, qrel, k=20)
        ndcg_val = ndcg_at_k(ordered_docs, qrel, k=k)
        all_p.append(p_val)
        all_ap.append(ap_val)
        all_ndcg.append(ndcg_val)
        cat_buckets.setdefault(cat, []).append((p_val, ap_val, ndcg_val))

    graded_k, p_o = cohen_kappa(labels_a1, labels_a2, categories=(0, 1, 2, 3))
    bin_a1 = [1 if x >= 1 else 0 for x in labels_a1]
    bin_a2 = [1 if x >= 1 else 0 for x in labels_a2]
    binary_k, _ = cohen_kappa(bin_a1, bin_a2, categories=(0, 1))

    by_category = []
    for cat, vals in sorted(cat_buckets.items()):
        by_category.append(
            {
                "category": cat,
                "num_queries": len(vals),
                "precision_at_10": round(statistics.fmean(v[0] for v in vals), 4),
                "map_score": round(statistics.fmean(v[1] for v in vals), 4),
                "ndcg_at_10": round(statistics.fmean(v[2] for v in vals), 4),
            }
        )

    meta_row = conn.execute(
        "SELECT value FROM eval_meta WHERE key = 'judgments_origin'"
    ).fetchone()
    if meta_row is not None:
        data_origin = str(meta_row["value"])
    else:
        sample = conn.execute(
            "SELECT MIN(doc_id) AS min_id, COUNT(*) AS cnt FROM eval_judgments WHERE qid = 'Q01'"
        ).fetchone()
        data_origin = (
            "seeded_demo_baseline"
            if sample and sample["min_id"] == 1001 and sample["cnt"] == 20
            else "imported_pooled_judgments"
        )
    is_seeded = data_origin == "seeded_demo_baseline"
    notes = (
        "Seeded deterministic demo baseline for pipeline verification (import dual-annotator CSV via `visearch-eval-pool --action import` to replace with live judgments)."
        if is_seeded
        else "Imported dual-annotator pooled relevance judgments."
    )

    return {
        "num_queries": len(queries),
        "k": k,
        "precision_at_k": round(statistics.fmean(all_p), 4) if all_p else 0.0,
        "map_score": round(statistics.fmean(all_ap), 4) if all_ap else 0.0,
        "ndcg_at_k": round(statistics.fmean(all_ndcg), 4) if all_ndcg else 0.0,
        "cohen_kappa": {
            "graded_kappa": round(graded_k, 4),
            "binary_kappa": round(binary_k, 4),
            "observed_agreement": round(p_o, 4),
            "num_judged_pairs": len(labels_a1),
            "interpretation": interpret_kappa(graded_k),
        },
        "by_category": by_category,
        "data_origin": data_origin,
        "is_seeded_baseline": is_seeded,
        "notes": notes,
    }
