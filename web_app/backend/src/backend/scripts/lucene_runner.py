"""Standalone Lucene Reference Runner (Pyserini) reusing Member 3's Vietnamese normalizer.

Feeds pre-tokenized text from `vn_ranker.normalizer.normalize` into Pyserini/Lucene's
`JWhiteSpaceAnalyzer` with identical BM25 parameters (k1=1.2, b=0.75), measures
median & p95 latency and compressed Lucene index size, exports a TREC run, and saves
the snapshot into SQLite `eval_runs`.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

from ..config import get_settings
from ..db import DEFAULT_EVAL_QUERIES, db_session, init_db, utc_now_iso


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = math.ceil((pct / 100.0) * len(sorted_vals)) - 1
    return sorted_vals[max(0, min(len(sorted_vals) - 1, idx))]


def _dir_size_mb(directory: Path) -> float:
    if not directory.exists():
        return 0.0
    total = sum(f.stat().st_size for f in directory.rglob("*") if f.is_file())
    return round(total / (1024.0 * 1024.0), 3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Pyserini/Lucene BM25 benchmark using Member 3's exact Vietnamese tokenizer."
    )
    parser.add_argument("--corpus", required=True, help="Path to corpus .jsonl or .jsonl.gz")
    parser.add_argument("--work-dir", default="data/lucene_eval", help="Working directory for Lucene index & TREC runs")
    parser.add_argument("--k", type=int, default=20, help="Top-k candidates per query (default: 20 for N4 pooling)")
    parser.add_argument("--k1", type=float, default=1.2, help="BM25 k1 parameter")
    parser.add_argument("--b", type=float, default=0.75, help="BM25 b parameter")
    parser.add_argument("--threads", type=int, default=4, help="Lucene indexing threads")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine_str = str(settings.engine_path.resolve())
    if engine_str not in sys.path:
        sys.path.insert(0, engine_str)

    # Reuse Member 3's exact tokenizer & Pyserini export helpers from visearch-dev
    from tests.eval_n4_ndcg import export_pyserini_collection, write_trec_run
    from vn_ranker.normalizer import normalize

    try:
        from pyserini.analysis import JWhiteSpaceAnalyzer  # type: ignore[import-not-found]
        from pyserini.search.lucene import LuceneSearcher  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SystemExit(
            "Pyserini is not installed in this environment (requires JDK 21 + `pip install pyserini`).\n"
            f"ImportError: {exc}"
        ) from exc

    import subprocess

    corpus_path = Path(args.corpus)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    searchers: dict[bool, object] = {}
    total_index_mb = 0.0
    corpus_docs = 0

    for acc_flag, tag in ((True, "acc"), (False, "noacc")):
        col_dir = work_dir / f"collection_{tag}"
        idx_dir = work_dir / f"lucene_index_{tag}"
        if not (col_dir / "docs.jsonl").exists():
            n_docs = export_pyserini_collection(corpus_path, col_dir, accent_sensitive=acc_flag)
            corpus_docs = max(corpus_docs, n_docs)
        if not idx_dir.exists() or not any(idx_dir.iterdir()):
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pyserini.index.lucene",
                    "--collection",
                    "JsonCollection",
                    "--input",
                    str(col_dir),
                    "--index",
                    str(idx_dir),
                    "--generator",
                    "DefaultLuceneDocumentGenerator",
                    "--threads",
                    str(args.threads),
                    "--pretokenized",
                ],
                check=True,
            )
        if acc_flag:
            total_index_mb = _dir_size_mb(idx_dir)
        s = LuceneSearcher(str(idx_dir))
        s.set_analyzer(JWhiteSpaceAnalyzer())
        s.set_bm25(k1=args.k1, b=args.b)
        searchers[acc_flag] = s

    runs: dict[str, list[tuple[int, float]]] = {}
    latencies_ms: list[float] = []

    for qid, q_text, _cat, acc in DEFAULT_EVAL_QUERIES:
        q_norm = " ".join(normalize(q_text, accent_sensitive=acc))
        t0 = time.perf_counter()
        hits = searchers[acc].search(q_norm, k=args.k) if q_norm else []  # type: ignore[attr-defined]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        runs[qid] = [(int(h.docid), float(h.score)) for h in hits]

    run_path = work_dir / "pyserini_run.trec"
    write_trec_run(run_path, runs, run_tag="pyserini_lucene_bm25")

    s_lat = sorted(latencies_ms)
    p50 = round(_percentile(s_lat, 50.0), 4)
    p95 = round(_percentile(s_lat, 95.0), 4)

    init_db(settings.db_path, seed_eval=True)
    with db_session(settings.db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO eval_runs (
                run_id, system_name, corpus_size, median_latency_ms, p95_latency_ms,
                compressed_index_mb, ndcg_at_10, precision_at_10, map_score, extra_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, COALESCE((SELECT ndcg_at_10 FROM eval_runs WHERE run_id = 'pyserini_lucene_bm25_100k'), 0.0), NULL, NULL, ?, ?)
            """,
            (
                "pyserini_lucene_bm25_live",
                f"Apache Lucene / Pyserini (BM25 k1={args.k1}, b={args.b}, WhitespaceAnalyzer)",
                corpus_docs,
                p50,
                p95,
                total_index_mb,
                json.dumps(
                    {
                        "data_origin": "measured_live_run",
                        "metric_provenance": {
                            "median_latency_ms": "measured_live_run",
                            "p95_latency_ms": "measured_live_run",
                            "compressed_index_mb": "measured_live_run",
                            "ndcg_at_10": "verified_tv3_100k",
                        },
                        "mean_ms": round(statistics.fmean(s_lat), 4) if s_lat else 0.0,
                        "run_file": str(run_path),
                    }
                ),
                utc_now_iso(),
            ),
        )

    print(
        f"[lucene_runner] queries={len(runs)} | p50={p50:.2f} ms | p95={p95:.2f} ms | "
        f"index={total_index_mb:.2f} MB -> {run_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
