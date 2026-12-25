"""Standalone N4 Top-20 Pooling & Dual-Annotator Cohen's Kappa Script.

Pools top-20 results per query from ViSearch and Lucene TREC runs across the 50+ test
queries, exports blank/pre-filled CSV sheets for two independent annotators, or imports
completed dual-annotator CSV sheets into SQLite `eval_judgments` and computes Cohen's Kappa.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from ..config import get_settings
from ..db import DEFAULT_EVAL_QUERIES, db_session, init_db, utc_now_iso
from ..eval.metrics import cohen_kappa, interpret_kappa


def _read_trec_top_k(path: Path, top_k: int = 20) -> dict[str, list[int]]:
    runs: dict[str, list[tuple[int, int]]] = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 5:
                continue
            qid, doc_id, rank = parts[0], int(parts[2]), int(parts[3])
            if rank <= top_k:
                runs.setdefault(qid, []).append((rank, doc_id))
    return {qid: [d for _r, d in sorted(items)[:top_k]] for qid, items in runs.items()}


def export_pool_csv(
    visearch_trec: Path | None,
    lucene_trec: Path | None,
    out_csv: Path,
    db_path: Path,
    top_k: int = 20,
) -> int:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict[str, object]] = []

    if visearch_trec and lucene_trec and visearch_trec.is_file() and lucene_trec.is_file():
        vi_map = _read_trec_top_k(visearch_trec, top_k=top_k)
        lu_map = _read_trec_top_k(lucene_trec, top_k=top_k)
        for qid, q_text, _cat, _acc in DEFAULT_EVAL_QUERIES:
            vi_list = vi_map.get(qid, [])
            lu_list = lu_map.get(qid, [])
            vi_ranks = {d: idx + 1 for idx, d in enumerate(vi_list)}
            lu_ranks = {d: idx + 1 for idx, d in enumerate(lu_list)}
            pooled_ids = list(dict.fromkeys([*vi_list, *lu_list]))
            for doc_id in pooled_ids:
                in_vi = doc_id in vi_ranks
                in_lu = doc_id in lu_ranks
                pool_src = "both" if (in_vi and in_lu) else ("visearch_only" if in_vi else "lucene_only")
                rows_out.append(
                    {
                        "qid": qid,
                        "query_text": q_text,
                        "doc_id": doc_id,
                        "rank_visearch": vi_ranks.get(doc_id, ""),
                        "rank_lucene": lu_ranks.get(doc_id, ""),
                        "source_pool": pool_src,
                        "annotator_1": "",
                        "annotator_2": "",
                    }
                )
    else:
        with db_session(db_path) as conn:
            db_rows = conn.execute(
                """
                SELECT j.qid, q.query_text, j.doc_id, j.rank_visearch, j.rank_lucene,
                       j.source_pool, j.annotator_1, j.annotator_2
                FROM eval_judgments j
                JOIN eval_queries q ON q.qid = j.qid
                ORDER BY j.qid, COALESCE(j.rank_visearch, 9999), j.doc_id
                """
            ).fetchall()
            rows_out = [dict(r) for r in db_rows]

    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "qid",
                "query_text",
                "doc_id",
                "rank_visearch",
                "rank_lucene",
                "source_pool",
                "annotator_1",
                "annotator_2",
            ],
        )
        writer.writeheader()
        writer.writerows(rows_out)
    return len(rows_out)


def import_judgments_csv(in_csv: Path, db_path: Path) -> dict[str, object]:
    labels_a1: list[int] = []
    labels_a2: list[int] = []
    records: list[tuple[str, int, int | None, int | None, str, int, int, int]] = []

    with in_csv.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            qid = str(row["qid"]).strip()
            doc_id = int(row["doc_id"])
            rk_vi = int(row["rank_visearch"]) if str(row.get("rank_visearch", "")).strip() else None
            rk_lu = int(row["rank_lucene"]) if str(row.get("rank_lucene", "")).strip() else None
            src = str(row.get("source_pool") or "both").strip()
            a1 = max(0, min(3, int(row["annotator_1"])))
            a2 = max(0, min(3, int(row["annotator_2"])))
            consensus = round((a1 + a2) / 2)
            labels_a1.append(a1)
            labels_a2.append(a2)
            records.append((qid, doc_id, rk_vi, rk_lu, src, a1, a2, consensus))

    with db_session(db_path) as conn:
        conn.execute("DELETE FROM eval_judgments")
        conn.executemany(
            """
            INSERT OR REPLACE INTO eval_judgments (
                qid, doc_id, rank_visearch, rank_lucene, source_pool,
                annotator_1, annotator_2, consensus_rel
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            records,
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO eval_meta (key, value, updated_at)
            VALUES ('judgments_origin', 'imported_pooled_judgments', ?)
            """,
            (utc_now_iso(),),
        )

    graded_k, p_o = cohen_kappa(labels_a1, labels_a2, categories=(0, 1, 2, 3))
    bin_k, _ = cohen_kappa(
        [1 if x >= 1 else 0 for x in labels_a1],
        [1 if x >= 1 else 0 for x in labels_a2],
        categories=(0, 1),
    )
    return {
        "imported_pairs": len(records),
        "graded_kappa": round(graded_k, 4),
        "binary_kappa": round(bin_k, 4),
        "observed_agreement": round(p_o, 4),
        "interpretation": interpret_kappa(graded_k),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Top-20 pooling & dual-annotator Cohen's Kappa tool (N4).")
    parser.add_argument("--action", choices=("export", "import", "kappa"), default="kappa")
    parser.add_argument("--visearch-run", default=None, help="Optional ViSearch TREC run file")
    parser.add_argument("--lucene-run", default=None, help="Optional Pyserini/Lucene TREC run file")
    parser.add_argument("--csv", default="data/n4_pooled_judgments.csv", help="CSV file for export/import")
    parser.add_argument("--top-k", type=int, default=20, help="Pool depth per system (default: 20)")
    args = parser.parse_args(argv)

    settings = get_settings()
    init_db(settings.db_path, seed_eval=True)

    if args.action == "export":
        count = export_pool_csv(
            Path(args.visearch_run) if args.visearch_run else None,
            Path(args.lucene_run) if args.lucene_run else None,
            Path(args.csv),
            settings.db_path,
            top_k=args.top_k,
        )
        print(f"[pooling_n4] exported {count} pooled top-{args.top_k} pairs -> {args.csv}")
        return 0

    if args.action == "import":
        res = import_judgments_csv(Path(args.csv), settings.db_path)
        print(
            f"[pooling_n4] imported={res['imported_pairs']} | graded_kappa={res['graded_kappa']} | "
            f"binary_kappa={res['binary_kappa']} | agreement={res['observed_agreement']} ({res['interpretation']})"
        )
        return 0

    with db_session(settings.db_path) as conn:
        rows = conn.execute("SELECT annotator_1, annotator_2 FROM eval_judgments").fetchall()
    a1 = [int(r["annotator_1"]) for r in rows]
    a2 = [int(r["annotator_2"]) for r in rows]
    gk, po = cohen_kappa(a1, a2, categories=(0, 1, 2, 3))
    bk, _ = cohen_kappa([1 if x >= 1 else 0 for x in a1], [1 if x >= 1 else 0 for x in a2], categories=(0, 1))
    print(
        f"[pooling_n4] pairs={len(rows)} | Cohen's Kappa (graded 0..3)={gk:.4f} | "
        f"Cohen's Kappa (binary)={bk:.4f} | observed_agreement={po:.4f} ({interpret_kappa(gk)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
