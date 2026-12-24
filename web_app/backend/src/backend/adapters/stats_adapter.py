"""Thin adapter combining TV1 ViSearchIndex codec stats with SQLite query_logs latencies."""

from __future__ import annotations

import math
import statistics

from ..config import BackendSettings
from ..db import db_session
from ..schemas import (
    AdminStatsResponse,
    CodecComparisonRowModel,
    LatencyBucketModel,
    ModeLatencySummaryModel,
)
from .engine_loader import get_engine_runtime


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = math.ceil((pct / 100.0) * len(sorted_vals)) - 1
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return round(sorted_vals[idx], 4)


def _summarize_latencies(mode: str, values: list[float]) -> ModeLatencySummaryModel:
    if not values:
        return ModeLatencySummaryModel(
            mode=mode, count=0, p50_ms=0.0, p95_ms=0.0, mean_ms=0.0, max_ms=0.0
        )
    s = sorted(values)
    return ModeLatencySummaryModel(
        mode=mode,
        count=len(s),
        p50_ms=_percentile(s, 50.0),
        p95_ms=_percentile(s, 95.0),
        mean_ms=round(statistics.fmean(s), 4),
        max_ms=round(s[-1], 4),
    )


def get_admin_stats(settings: BackendSettings) -> AdminStatsResponse:
    runtime = get_engine_runtime(settings)
    idx_stats = runtime.get_stats_snapshot()

    with db_session(settings.db_path) as conn:
        active_sql = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM documents WHERE status = 'active'"
            ).fetchone()["cnt"]
        )
        deleted_sql = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM documents WHERE status = 'deleted'"
            ).fetchone()["cnt"]
        )
        log_rows = conn.execute(
            "SELECT mode, total_ms FROM query_logs WHERE status = 'ok' ORDER BY id DESC LIMIT 5000"
        ).fetchall()

    all_lat: list[float] = []
    by_mode_map: dict[str, list[float]] = {"bm25": [], "tfidf": [], "boolean": []}
    buckets = {
        "0-5 ms": 0,
        "5-10 ms": 0,
        "10-30 ms": 0,
        "30-100 ms": 0,
        "100-200 ms": 0,
        "200+ ms": 0,
    }

    for r in log_rows:
        ms = float(r["total_ms"])
        m = str(r["mode"])
        all_lat.append(ms)
        by_mode_map.setdefault(m, []).append(ms)
        if ms < 5.0:
            buckets["0-5 ms"] += 1
        elif ms < 10.0:
            buckets["5-10 ms"] += 1
        elif ms < 30.0:
            buckets["10-30 ms"] += 1
        elif ms < 100.0:
            buckets["30-100 ms"] += 1
        elif ms < 200.0:
            buckets["100-200 ms"] += 1
        else:
            buckets["200+ ms"] += 1

    all_sorted = sorted(all_lat)
    overall_p50 = _percentile(all_sorted, 50.0)
    overall_p95 = _percentile(all_sorted, 95.0)

    latency_by_mode = [
        _summarize_latencies(m, by_mode_map.get(m, [])) for m in ("boolean", "bm25", "tfidf")
    ]
    histogram = [LatencyBucketModel(bucket=k, count=v) for k, v in buckets.items()]

    live_codecs = idx_stats.get("live_codecs")
    if live_codecs:
        total_postings = max(1, int(live_codecs["total_postings"]))
        raw_bytes = total_postings * 4
        ef = live_codecs["elias_fano"]
        vb = live_codecs["vbyte"]
        rb = live_codecs["roaring"]
        # Estimated Lucene Block-Packed FOR posting footprint (~6.4 bits/posting)
        lucene_est_bytes = max(1, round(total_postings * 6.4 / 8.0))
        codec_rows = [
            CodecComparisonRowModel(
                codec="elias_fano",
                label="ViSearch Elias-Fano (Active)",
                compressed_bytes=int(ef["bytes"]),
                bits_per_element=float(ef["bpe"]),
                ratio_vs_raw_u32=round(raw_bytes / max(1, int(ef["bytes"])), 2),
                source="live_index",
                notes="Quasi-succinct monotone encoding with O(1) select0 skip samples",
            ),
            CodecComparisonRowModel(
                codec="vbyte",
                label="ViSearch VByte (Gap + Skip)",
                compressed_bytes=int(vb["bytes"]),
                bits_per_element=float(vb["bpe"]),
                ratio_vs_raw_u32=round(raw_bytes / max(1, int(vb["bytes"])), 2),
                source="live_index",
                notes="Byte-aligned delta encoding with block skip table",
            ),
            CodecComparisonRowModel(
                codec="roaring",
                label="ViSearch Roaring Bitmap",
                compressed_bytes=int(rb["bytes"]),
                bits_per_element=float(rb["bpe"]),
                ratio_vs_raw_u32=round(raw_bytes / max(1, int(rb["bytes"])), 2),
                source="live_index",
                notes="Hybrid 16-bit sorted array / 65536-bit bitmap containers",
            ),
            CodecComparisonRowModel(
                codec="lucene_for",
                label="Apache Lucene 10.4 (PForDelta Reference)",
                compressed_bytes=lucene_est_bytes,
                bits_per_element=6.40,
                ratio_vs_raw_u32=5.00,
                source="benchmark_reference",
                notes="Lucene104PostingsFormat 128-doc packed blocks reference",
            ),
        ]
    else:
        # Verified TV1 benchmark numbers from visearch-dev/benchmarks/results_member1.json
        # shown when live index currently has 0 uploaded documents.
        codec_rows = [
            CodecComparisonRowModel(
                codec="elias_fano",
                label="ViSearch Elias-Fano (Default Codec)",
                compressed_bytes=14904,
                bits_per_element=5.00,
                ratio_vs_raw_u32=6.40,
                source="benchmark_reference",
                notes="TV1 verified e2e benchmark (23,860 postings; switches to live stats upon upload)",
            ),
            CodecComparisonRowModel(
                codec="vbyte",
                label="ViSearch VByte (Gap + Skip)",
                compressed_bytes=25860,
                bits_per_element=8.67,
                ratio_vs_raw_u32=3.69,
                source="benchmark_reference",
                notes="TV1 verified e2e benchmark (byte-aligned delta + skip pointers)",
            ),
            CodecComparisonRowModel(
                codec="roaring",
                label="ViSearch Roaring Bitmap",
                compressed_bytes=48488,
                bits_per_element=16.26,
                ratio_vs_raw_u32=1.97,
                source="benchmark_reference",
                notes="TV1 verified e2e benchmark (2.00 bpe on dense >=10% lists)",
            ),
            CodecComparisonRowModel(
                codec="lucene_for",
                label="Apache Lucene 10.4 (Pyserini Reference)",
                compressed_bytes=19088,
                bits_per_element=6.40,
                ratio_vs_raw_u32=5.00,
                source="benchmark_reference",
                notes="Lucene104PostingsFormat PForDelta reference baseline",
            ),
        ]

    active_docs = max(int(idx_stats.get("active_docs", 0)), active_sql)
    deleted_docs = max(int(idx_stats.get("deleted_docs", 0)), deleted_sql)

    return AdminStatsResponse(
        active_docs=active_docs,
        deleted_docs=deleted_docs,
        total_docs=active_docs + deleted_docs,
        total_active_tokens=int(idx_stats.get("total_active_tokens", 0)),
        avg_doc_length=round(float(idx_stats.get("avg_doc_length", 0.0)), 2),
        vocab_accent=int((idx_stats.get("accent") or {}).get("vocab", 0)),
        vocab_no_accent=int((idx_stats.get("no_accent") or {}).get("vocab", 0)),
        active_codec=str(idx_stats.get("codec", "elias_fano")),
        total_queries_logged=len(all_lat),
        overall_p50_ms=overall_p50,
        overall_p95_ms=overall_p95,
        latency_by_mode=latency_by_mode,
        latency_histogram=histogram,
        thresholds_ms={
            "boolean_median_ms": 10.0,
            "ranked_median_ms": 30.0,
            "ranked_p95_ms": 200.0,
        },
        codec_comparison=codec_rows,
    )
