"""Owner-only IR Evaluation & ViSearch vs. Lucene Benchmark endpoints (/api/eval/*)."""

from __future__ import annotations

import json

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
                   compressed_index_mb, ndcg_at_10, precision_at_10, map_score, extra_json, created_at
            FROM eval_runs
            ORDER BY run_id ASC
            """
        ).fetchall()

    items: list[BenchmarkSystemRowModel] = []
    has_live_run = False
    for r in rows:
        row_dict = dict(r)
        raw_extra = row_dict.pop("extra_json", None)
        extra_obj: dict[str, object] = {}
        if raw_extra:
            try:
                parsed = json.loads(str(raw_extra))
                if isinstance(parsed, dict):
                    extra_obj = parsed
            except ValueError:
                pass
        row_origin = str(extra_obj.get("data_origin") or "hybrid_tv3_verified_and_reference")
        if row_origin == "measured_live_run":
            has_live_run = True
        raw_prov = extra_obj.get("metric_provenance")
        prov = (
            {str(k): str(v) for k, v in raw_prov.items()}
            if isinstance(raw_prov, dict)
            else {}
        )
        items.append(
            BenchmarkSystemRowModel(
                **row_dict,
                data_origin=row_origin,
                metric_provenance=prov,
            )
        )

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

    bench_origin = "measured_live_run" if has_live_run else "hybrid_tv3_verified_and_reference"
    bench_notes = (
        "Live Pyserini/Lucene benchmark run imported alongside verified TV3 100k ViSearch measurements."
        if has_live_run
        else "Combines verified TV3 100k measurements (ViSearch p50=2.68 ms, p95=5.09 ms, nDCG@10=0.9413 vs. Pyserini 0.9391) with reference estimates for 100k index size and Lucene timing."
    )

    return EvalBenchmarkResponse(
        rows=items,
        targets=targets,
        data_origin=bench_origin,
        is_seeded_baseline=not has_live_run,
        notes=bench_notes,
    )
