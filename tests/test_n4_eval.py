"""Unit tests for the N4 evaluation harness (tests/eval_n4_ndcg.py)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.eval_n4_ndcg import (
    N4_QUERIES,
    _merge_runs,
    build_silver_qrels,
    compare_rankings,
    dcg_at_k,
    export_pyserini_collection,
    main as eval_n4_main,
    ndcg_at_k,
    read_qrels,
    read_trec_run,
    run_visearch_queries,
    write_qrels,
    write_trec_run,
)
from vn_ranker.compact_index import CompactRankedIndex


class TestN4EvalHarness(unittest.TestCase):
    def test_n4_query_set_composition(self):
        self.assertEqual(len(N4_QUERIES), 50)
        acc_count = sum(1 for _, _, acc in N4_QUERIES if acc)
        noacc_count = sum(1 for _, _, acc in N4_QUERIES if not acc)
        self.assertEqual(acc_count, 40)
        self.assertEqual(noacc_count, 10)
        self.assertEqual(len({qid for qid, _, _ in N4_QUERIES}), 50)

    def test_dcg_and_ndcg(self):
        # Ideal ordering gives 1.0
        qrels = {10: 3, 20: 2, 30: 1, 40: 0}
        self.assertAlmostEqual(ndcg_at_k([10, 20, 30, 40], qrels, k=10), 1.0, places=12)
        # Reversed ordering is strictly less than 1.0
        rev_score = ndcg_at_k([40, 30, 20, 10], qrels, k=10)
        self.assertGreater(rev_score, 0.0)
        self.assertLess(rev_score, 1.0)
        # Truncation at k
        self.assertAlmostEqual(dcg_at_k([3, 2, 1], k=1), 7.0, places=12)
        self.assertAlmostEqual(ndcg_at_k([10, 99], qrels, k=1), 1.0, places=12)
        # Empty / all-zero qrels return 0.0
        self.assertEqual(ndcg_at_k([10, 20], {}, k=10), 0.0)
        self.assertEqual(ndcg_at_k([10, 20], {10: 0, 20: 0}, k=10), 0.0)

    def test_trec_run_and_qrels_roundtrip(self):
        runs = {
            "Q01": [(5, 3.5), (2, 3.5), (9, 1.25)],
            "Q02": [(7, 4.1)],
        }
        qrels = {
            "Q01": {2: 3, 5: 2, 9: 0},
            "Q02": {7: 1},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run_path = Path(tmp) / "run.trec"
            qrels_path = Path(tmp) / "qrels.txt"
            write_trec_run(run_path, runs, run_tag="unit")
            write_qrels(qrels_path, qrels)

            loaded_runs = read_trec_run(run_path)
            loaded_qrels = read_qrels(qrels_path)
            # Tie on score 3.5 must keep smaller doc_id first.
            self.assertEqual([d for d, _ in loaded_runs["Q01"]], [2, 5, 9])
            self.assertEqual([d for d, _ in loaded_runs["Q02"]], [7])
            self.assertAlmostEqual(loaded_runs["Q01"][0][1], 3.5, places=6)
            self.assertEqual(loaded_qrels, qrels)

    def test_export_pyserini_collection_normalizes_tones_and_accents(self):
        records = [
            {"doc_id": 0, "title": "T0", "text": "Hoà bình uỷ ban thuý kiều"},
            {"doc_id": 1, "title": "T1", "text": "Đất nước Việt Nam"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "mini.jsonl"
            with corpus.open("w", encoding="utf-8") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

            acc_dir = Path(tmp) / "acc"
            noacc_dir = Path(tmp) / "noacc"
            self.assertEqual(export_pyserini_collection(corpus, acc_dir, True), 2)
            self.assertEqual(export_pyserini_collection(corpus, noacc_dir, False), 2)

            acc_rows = [json.loads(line) for line in (acc_dir / "docs.jsonl").read_text(encoding="utf-8").splitlines()]
            noacc_rows = [json.loads(line) for line in (noacc_dir / "docs.jsonl").read_text(encoding="utf-8").splitlines()]

            self.assertEqual(acc_rows[0], {"id": "0", "contents": "hòa bình ủy ban thúy kiều"})
            self.assertEqual(noacc_rows[1], {"id": "1", "contents": "dat nuoc viet nam"})

    def test_compare_rankings_handles_lucene_constant_factor_and_swaps(self):
        # Lucene 9 omits (k1 + 1) = 2.2 constant factor; ranking is identical.
        k1 = 1.2
        vi_runs = {
            "Q01": [(1, 2.2 * 4.0), (2, 2.2 * 3.0), (3, 2.2 * 1.0)],
            "Q02": [],
        }
        py_runs = {
            "Q01": [(1, 4.0), (2, 3.0), (3, 1.0)],
            "Q02": [],
        }
        qrels = {"Q01": {1: 3, 2: 2, 3: 1}}

        same = compare_rankings(vi_runs, py_runs, qrels=qrels, k=10, k1=k1)
        self.assertAlmostEqual(same["proxy_ndcg_vs_pyserini"], 1.0, places=12)
        self.assertAlmostEqual(same["abs_delta_ndcg"], 0.0, places=12)
        self.assertAlmostEqual(same["top_k_recall"], 1.0, places=12)
        self.assertAlmostEqual(same["exact_rank_match_rate"], 1.0, places=12)
        self.assertAlmostEqual(same["mean_score_ratio"], 2.2, places=6)

        swapped_vi = {"Q01": [(3, 2.2 * 4.0), (2, 2.2 * 3.0), (1, 2.2 * 1.0)]}
        swapped_py = {"Q01": [(1, 4.0), (2, 3.0), (3, 1.0)]}
        diff = compare_rankings(swapped_vi, swapped_py, qrels=qrels, k=10, k1=k1)
        self.assertLess(diff["proxy_ndcg_vs_pyserini"], 1.0)
        self.assertGreater(diff["abs_delta_ndcg"], 0.0)
        self.assertEqual(diff["exact_rank_match_rate"], 0.0)

    def test_run_visearch_and_build_silver_qrels(self):
        docs = [
            (0, "Luật doanh nghiệp nhà nước", "Quy định về doanh nghiệp nhà nước và vốn."),
            (1, "Kinh tế thị trường", "Trong nền kinh tế có luật doanh nghiệp nhà nước áp dụng."),
            (2, "Tin tức thể thao", "Đội tuyển bóng đá và huấn luyện viên."),
            (3, "Hành chính công", "Thông tư hướng dẫn thủ tục doanh nghiệp."),
        ]
        idx = CompactRankedIndex.from_documents(docs, build_noacc=True)
        mini_queries = [("Q01", "luật doanh nghiệp nhà nước", True)]
        runs, latencies = run_visearch_queries(idx, mini_queries, k=10, use_cpp=True)
        self.assertEqual(len(latencies), 1)
        # CompactRankedIndex indexes `text`, so doc 1 (all 5 query terms in text) ranks above doc 0 (missing "luật").
        self.assertEqual(runs["Q01"][0][0], 1)

        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "docs.jsonl"
            with corpus.open("w", encoding="utf-8") as f:
                for doc_id, title, text in docs:
                    f.write(
                        json.dumps(
                            {"doc_id": doc_id, "title": title, "text": text},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            qrels = build_silver_qrels(corpus, runs, mini_queries)
            self.assertEqual(qrels["Q01"][0], 3)  # all query terms in title
            self.assertEqual(qrels["Q01"][1], 2)  # exact phrase in text
            self.assertNotIn(2, qrels["Q01"])  # non-matching doc not pooled

    def test_compare_mode_build_qrels_pools_both_runs(self):
        from unittest.mock import patch

        docs = [
            {"doc_id": 0, "title": "Luật doanh nghiệp nhà nước", "text": "Quy định chung."},
            {"doc_id": 1, "title": "Kinh tế", "text": "Áp dụng luật doanh nghiệp nhà nước."},
        ]
        vi_runs = {"Q01": [(1, 2.2 * 3.0)]}
        py_runs = {"Q01": [(0, 2.5)]}
        merged = _merge_runs(vi_runs, py_runs, [("Q01", "luật doanh nghiệp nhà nước", True)])
        self.assertEqual({d for d, _ in merged["Q01"]}, {0, 1})

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            corpus = base / "docs.jsonl"
            with corpus.open("w", encoding="utf-8") as f:
                for rec in docs:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            vi_path = base / "visearch_run.trec"
            py_path = base / "pyserini_run.trec"
            qrels_path = base / "qrels_silver.txt"
            write_trec_run(vi_path, vi_runs, run_tag="vi")
            write_trec_run(py_path, py_runs, run_tag="py")

            argv = [
                "eval_n4_ndcg.py",
                "--mode",
                "compare",
                "--corpus",
                str(corpus),
                "--out-dir",
                str(base),
                "--visearch-run",
                str(vi_path),
                "--pyserini-run",
                str(py_path),
                "--qrels",
                str(qrels_path),
                "--build-qrels",
            ]
            with patch("sys.argv", argv):
                eval_n4_main()

            self.assertTrue(qrels_path.exists())
            qrels = read_qrels(qrels_path)
            # Pooled qrels must include doc 0 (from Pyserini run) and doc 1 (from ViSearch run).
            self.assertEqual(qrels["Q01"][0], 3)
            self.assertEqual(qrels["Q01"][1], 2)


if __name__ == "__main__":
    unittest.main()
