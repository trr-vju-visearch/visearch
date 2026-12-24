"""Standalone Metric Verifier exporting JSON & CSV snapshots for /api/eval/*."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from ..config import get_settings
from ..db import db_session, init_db
from ..eval.metrics import compute_eval_summary_from_sqlite


def verify_and_export(db_path: Path, out_dir: Path | None = None, k: int = 10) -> dict[str, object]:
    with db_session(db_path) as conn:
        metrics_summary = compute_eval_summary_from_sqlite(conn, k=k)
        bench_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT run_id, system_name, corpus_size, median_latency_ms, p95_latency_ms,
                       compressed_index_mb, ndcg_at_10, precision_at_10, map_score, extra_json, created_at
                FROM eval_runs
                ORDER BY run_id ASC
                """
            ).fetchall()
        ]

    vi = next((r for r in bench_rows if "visearch" in str(r["run_id"]).lower()), None)
    lu = next(
        (r for r in bench_rows if "lucene" in str(r["run_id"]).lower() or "pyserini" in str(r["run_id"]).lower()),
        None,
    )
    checks: dict[str, object] = {}
    if vi and lu:
        lat_ratio = float(vi["median_latency_ms"]) / max(0.001, float(lu["median_latency_ms"]))
        sz_ratio = float(vi["compressed_index_mb"]) / max(0.001, float(lu["compressed_index_mb"]))
        ndcg_diff = float(vi["ndcg_at_10"]) - float(lu["ndcg_at_10"])
        checks = {
            "latency_ratio_vs_lucene": round(lat_ratio, 4),
            "latency_le_5x_pass": lat_ratio <= 5.0,
            "index_size_ratio_vs_lucene": round(sz_ratio, 4),
            "index_size_le_1_5x_pass": sz_ratio <= 1.5,
            "ndcg_delta_vs_lucene": round(ndcg_diff, 4),
            "ndcg_drop_le_0_02_pass": ndcg_diff >= -0.02,
        }

    snapshot: dict[str, object] = {
        "metrics": metrics_summary,
        "benchmark_runs": bench_rows,
        "n3_n4_checks": checks,
    }

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "eval_snapshot.json").write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if bench_rows:
            with (out_dir / "benchmark_comparison.csv").open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(bench_rows[0].keys()))
                writer.writeheader()
                writer.writerows(bench_rows)

    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify Precision@k, MAP, nDCG@k, Cohen's Kappa, and Lucene N3/N4 targets."
    )
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--out-dir", default=None, help="Optional directory to write JSON/CSV snapshots")
    parser.add_argument(
        "--db-path",
        default=None,
        help="Optional path to SQLite database (defaults to get_settings().db_path)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    db_path = Path(args.db_path) if args.db_path else settings.db_path
    init_db(db_path, seed_eval=True)
    snap = verify_and_export(
        db_path,
        out_dir=Path(args.out_dir) if args.out_dir else None,
        k=args.k,
    )
    m = snap["metrics"]  # type: ignore[assignment]
    ck = m["cohen_kappa"]  # type: ignore[index]
    print(
        f"[verify_metrics] queries={m['num_queries']} | P@{args.k}={m['precision_at_k']:.4f} | "  # type: ignore[index]
        f"MAP={m['map_score']:.4f} | nDCG@{args.k}={m['ndcg_at_k']:.4f} | "  # type: ignore[index]
        f"Cohen's Kappa={ck['graded_kappa']:.4f} (binary={ck['binary_kappa']:.4f})"
    )
    if snap["n3_n4_checks"]:
        print(f"[verify_metrics] N3/N4 checks: {json.dumps(snap['n3_n4_checks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
