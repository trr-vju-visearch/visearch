"""Owner-only IR Evaluation & ViSearch vs. Lucene Benchmark endpoints (/api/eval/*)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..auth import AuthenticatedOwner, require_org_owner
from ..config import BackendSettings, get_settings
from ..db import db_session
from ..eval.metrics import compute_eval_summary_from_sqlite
from ..schemas import (
    BenchmarkSystemRowModel,
    BenchmarkTargetsCheckModel,
    EvalBenchmarkResponse,
    EvalMetricsResponse,
)

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.get("/metrics", response_model=EvalMetricsResponse)
def get_eval_metrics(
    k: int = Query(default=10, ge=1, le=20),
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> EvalMetricsResponse:
    with db_session(settings.db_path) as conn:
        summary = compute_eval_summary_from_sqlite(conn, k=k)
    return EvalMetricsResponse(**summary)


@router.get("/benchmark", response_model=EvalBenchmarkResponse)
def get_eval_benchmark(
    _owner: AuthenticatedOwner = Depends(require_org_owner),
    settings: BackendSettings = Depends(get_settings),
) -> EvalBenchmarkResponse:
    with db_session(settings.db_path) as conn:
        rows = conn.execute(
            """
            SELECT run_id, system_name, corpus_size, median_latency_ms, p95_latency_ms,
                   compressed_index_mb, ndcg_at_10, precision_at_10, map_score, created_at
            FROM eval_runs
            ORDER BY run_id ASC
            """
        ).fetchall()

    items = [BenchmarkSystemRowModel(**dict(r)) for r in rows]
    visearch_row = next((r for r in items if "visearch" in r.run_id.lower()), None)
    lucene_row = next(
        (r for r in items if "lucene" in r.run_id.lower() or "pyserini" in r.run_id.lower()),
        None,
    )

    targets: BenchmarkTargetsCheckModel | None = None
    if visearch_row and lucene_row:
        lat_ratio = round(
            visearch_row.median_latency_ms / max(0.001, lucene_row.median_latency_ms), 3
        )
        size_ratio = round(
            visearch_row.compressed_index_mb / max(0.001, lucene_row.compressed_index_mb), 3
        )
        ndcg_delta = round(visearch_row.ndcg_at_10 - lucene_row.ndcg_at_10, 4)
        targets = BenchmarkTargetsCheckModel(
            latency_ratio_vs_lucene=lat_ratio,
            latency_target_max_ratio=5.0,
            latency_passed=(lat_ratio <= 5.0),
            index_size_ratio_vs_lucene=size_ratio,
            index_size_target_max_ratio=1.5,
            index_size_passed=(size_ratio <= 1.5),
            ndcg_delta_vs_lucene=ndcg_delta,
            ndcg_max_allowed_drop=0.02,
            ndcg_passed=(ndcg_delta >= -0.02),
        )

    return EvalBenchmarkResponse(rows=items, targets=targets)
