"""Thin adapter wiring /api/search to TV1, TV2, and TV3 modules + SQLite query_logs."""

from __future__ import annotations

import time

from ..config import BackendSettings
from ..db import get_documents_metadata_map, log_query_execution
from ..schemas import (
    SearchRequestModel,
    SearchResponseModel,
    SearchResultItemModel,
    SearchTimingsModel,
)
from .engine_loader import get_engine_runtime


def execute_search_request(
    req: SearchRequestModel,
    settings: BackendSettings,
) -> tuple[int, SearchResponseModel]:
    """Execute search via teammate engine modules, enrich metadata, and log timings."""
    runtime = get_engine_runtime(settings)
    t_wall0 = time.perf_counter()

    raw = runtime.search(
        req.query,
        mode=req.mode,
        top_k=req.top_k,
        fuzzy=req.fuzzy,
        fuzzy_max_dist=req.fuzzy_max_dist,
        accent_insensitive=req.accent_insensitive,
    )

    wall_ms = (time.perf_counter() - t_wall0) * 1000.0
    m = raw.get("metrics") or {}
    parse_ms = round(float(m.get("parse_ms", 0.0)), 4)
    fuzzy_expand_ms = round(float(m.get("fuzzy_expand_ms", 0.0)), 4)
    optimize_ms = round(float(m.get("optimize_ms", 0.0)), 4)
    eval_ms = round(float(m.get("eval_ms", 0.0)), 4)
    snippet_ms = round(float(m.get("snippet_ms", 0.0)), 4)
    core_ms = round(fuzzy_expand_ms + optimize_ms + eval_ms, 4)
    total_ms = round(max(float(m.get("total_ms", 0.0)), wall_ms), 4)

    timings = SearchTimingsModel(
        parse_ms=parse_ms,
        core_ms=core_ms,
        snippet_ms=snippet_ms,
        total_ms=total_ms,
        fuzzy_expand_ms=fuzzy_expand_ms,
        optimize_ms=optimize_ms,
        eval_ms=eval_ms,
    )

    raw_results = raw.get("results") or []
    hit_doc_ids = [int(item["doc_id"]) for item in raw_results]
    meta_map = get_documents_metadata_map(settings.db_path, hit_doc_ids)

    enriched_results: list[SearchResultItemModel] = []
    for item in raw_results:
        doc_id = int(item["doc_id"])
        meta = meta_map.get(doc_id, {})
        title = meta.get("title") or item.get("title") or f"Document #{doc_id}"
        score_val = None if req.mode == "boolean" else round(float(item.get("score", 0.0)), 4)
        enriched_results.append(
            SearchResultItemModel(
                doc_id=doc_id,
                title=str(title),
                filename=meta.get("filename"),
                file_type=meta.get("file_type"),
                uploaded_at=meta.get("uploaded_at"),
                score=score_val,
                snippet_html=str(item.get("snippet_html", "")),
            )
        )

    status_str = "ok" if raw.get("status") == "ok" else "error"
    total_hits = int(raw.get("total_hits", 0))

    log_query_execution(
        settings.db_path,
        query_text=req.query,
        mode=req.mode,
        top_k=req.top_k,
        fuzzy=req.fuzzy,
        fuzzy_max_dist=req.fuzzy_max_dist,
        accent_insensitive=req.accent_insensitive,
        total_hits=total_hits,
        status=status_str,
        parse_ms=parse_ms,
        core_ms=core_ms,
        snippet_ms=snippet_ms,
        total_ms=total_ms,
    )

    response = SearchResponseModel(
        status=status_str,
        error=raw.get("error"),
        error_pos=raw.get("error_pos"),
        mode=req.mode,
        mode_used=raw.get("mode_used"),
        doc_ids=[int(d) for d in (raw.get("doc_ids") or [])],
        total_hits=total_hits,
        results=enriched_results,
        spell_corrections=raw.get("spell_corrections") or {},
        fuzzy_terms=raw.get("fuzzy_terms") or [],
        ast_raw=raw.get("ast_raw"),
        ast_optimized=raw.get("ast_optimized"),
        timings=timings,
        metrics=timings,
    )
    http_code = 200 if status_str == "ok" else 400
    return http_code, response
