"""Unit tests for hybrid search router and local HTTP service (vn_ranker/service.py)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from query_engine.service import BooleanQueryService
from vn_ranker.compact_index import CompactRankedIndex
from vn_ranker.corpus import iter_corpus
from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.service import (
    JsonlDocStore,
    _rank_boolean_candidates,
    create_http_server,
    hybrid_search,
    is_boolean_query,
    load_service_index,
)
from vn_ranker.wand import _wand_cpp


class TestHybridSearchAndService(unittest.TestCase):
    def setUp(self) -> None:
        self.docs: dict[int, str] = {
            0: "Hòa bình ổn định và hợp tác phát triển kinh tế khu vực.",
            1: "Nghị định quy định luật thuế thu nhập doanh nghiệp nhà nước.",
            2: "Bộ Tài chính hướng dẫn thuế giá trị gia tăng và ngân sách.",
            3: "Cộng hòa xã hội chủ nghĩa Việt Nam với thủ đô Hà Nội.",
            4: "Thuế thu nhập cá nhân và chính sách miễn giảm <script>alert(1)</script>.",
        }
        self.mock = MockRankedIndex(self.docs)

    def test_is_boolean_query_detection(self):
        self.assertFalse(is_boolean_query("luật doanh nghiệp nhà nước"))
        self.assertFalse(is_boolean_query("not nhac viet nam"))
        self.assertFalse(is_boolean_query("and or not"))
        self.assertTrue(is_boolean_query("thuế AND nhà nước"))
        self.assertTrue(is_boolean_query("thuế OR luật"))
        self.assertTrue(is_boolean_query("NOT thuế"))
        self.assertTrue(is_boolean_query('"ngân sách nhà nước"'))
        self.assertTrue(is_boolean_query("(thuế OR luật) doanh nghiệp"))

    def test_hybrid_search_wand_and_boolean_modes(self):
        # Free-text routes to WAND (OR-semantics ranked retrieval): doc 0 ("hòa"+"bình") beats doc 3 ("hòa").
        res_wand = hybrid_search("hoà bình", self.mock, k=5, accent_sensitive=True)
        self.assertEqual(res_wand["status"], "ok")
        self.assertEqual(res_wand["mode_used"], "wand")
        self.assertEqual(res_wand["doc_ids"], [0, 3])
        self.assertIsNone(res_wand["ast_raw"])
        self.assertIn("<mark>Hòa</mark>", res_wand["results"][0]["snippet_html"])

        # Accent-insensitive free-text (OR-semantics): docs 1 & 4 match all 3 terms, doc 2 ("thuế") & doc 3 ("thủ") match 1 term.
        res_noacc = hybrid_search("thue thu nhap", self.mock, k=5, accent_sensitive=False)
        self.assertEqual(res_noacc["status"], "ok")
        self.assertEqual(set(res_noacc["doc_ids"][:2]), {1, 4})
        self.assertEqual(set(res_noacc["doc_ids"]), {1, 2, 3, 4})

        # Boolean with NOT + PhraseNode + XSS escaping + fuzzy highlight; negated term not highlighted.
        res_bool = hybrid_search(
            'thuế AND NOT "ngân sách"',
            self.mock,
            k=5,
            accent_sensitive=True,
            fuzzy_terms={"chính", "sách"},
            spell_corrections={"nghi dinh": ["nghị định"]},
        )
        self.assertEqual(res_bool["status"], "ok")
        self.assertEqual(res_bool["mode_used"], "boolean")
        self.assertEqual(res_bool["total_hits"], 2)
        self.assertEqual(set(res_bool["doc_ids"]), {1, 4})
        self.assertIsNotNone(res_bool["ast_raw"])
        self.assertIsNotNone(res_bool["ast_optimized"])
        self.assertEqual(res_bool["spell_corrections"], {"nghi dinh": ["nghị định"]})
        by_id = {item["doc_id"]: item for item in res_bool["results"]}
        self.assertNotIn("<script>", by_id[4]["snippet_html"])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", by_id[4]["snippet_html"])
        self.assertNotIn("<mark>ngân</mark>", by_id[4]["snippet_html"])

        # De Morgan case: NOT (A OR B) has no positive terms and still returns valid docs.
        res_demorgan = hybrid_search('NOT ("hòa bình" OR "thuế thu nhập")', self.mock, k=5)
        self.assertEqual(res_demorgan["status"], "ok")
        self.assertEqual(res_demorgan["doc_ids"], [2, 3])
        self.assertEqual(res_demorgan["total_hits"], 2)

        # Syntax & parameter errors return status="error".
        res_bad_syntax = hybrid_search("thuế AND (", self.mock)
        self.assertEqual(res_bad_syntax["status"], "error")
        self.assertIn("Lỗi cú pháp", res_bad_syntax["error"])
        self.assertIsInstance(res_bad_syntax["error_pos"], int)
        self.assertGreaterEqual(res_bad_syntax["error_pos"], 0)

        res_bad_k = hybrid_search("thuế", self.mock, k=0)
        self.assertEqual(res_bad_k["status"], "error")

    def test_compact_index_with_jsonl_docstore(self):
        records = [
            {"doc_id": 0, "title": "Văn bản 0", "text": "Luật doanh nghiệp nhà nước Việt Nam."},
            {"doc_id": 1, "title": "Văn bản 1", "text": "Nghị định thuế thu nhập doanh nghiệp."},
        ]
        compact = CompactRankedIndex.from_documents(
            ((r["doc_id"], r["title"], r["text"]) for r in records),
            build_noacc=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "compact.pkl"
            compact.save(cache_path)
            loaded_compact, loaded_source = load_service_index(cache=str(cache_path))
            self.assertIsInstance(loaded_compact, CompactRankedIndex)
            self.assertEqual(loaded_source, str(cache_path))
            jsonl_path = Path(tmp) / "docs.jsonl"
            with jsonl_path.open("w", encoding="utf-8") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            with JsonlDocStore(jsonl_path) as store:
                self.assertTrue(store.enabled)
                res = hybrid_search(
                    "doanh nghiệp",
                    loaded_compact,
                    k=5,
                    doc_text_getter=store.get_text,
                    doc_title_getter=store.get_title,
                )
                self.assertEqual(res["status"], "ok")
                self.assertEqual(res["mode_used"], "wand")
                self.assertEqual(len(res["results"]), 2)
                self.assertTrue(
                    all("<mark>doanh</mark>" in r["snippet_html"] for r in res["results"])
                )

    def test_http_server_endpoints(self):
        server = create_http_server(self.mock, host="127.0.0.1", port=0, quiet=True)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            # GET /health
            with urlopen(f"{base}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["status"], "ok")
                self.assertEqual(health["num_docs"], 5)

            # GET /search (WAND ranks doc 0 with "hòa"+"bình" above doc 3 with "hòa")
            qs = urlencode({"q": "hoà bình", "k": "5", "accent": "1"})
            with urlopen(f"{base}/search?{qs}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["doc_ids"], [0, 3])
                self.assertEqual(data["mode_used"], "wand")

            # POST /search
            payload = json.dumps(
                {
                    "query": "thuế AND NOT ngân",
                    "k": 5,
                    "mode": "auto",
                    "model": "bm25",
                    "accent_sensitive": True,
                    "fuzzy_terms": ["chính"],
                    "spell_corrections": {"thue": ["thuế"]},
                },
                ensure_ascii=False,
            ).encode("utf-8")
            req = Request(
                f"{base}/search",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["mode_used"], "boolean")
                self.assertEqual(set(data["doc_ids"]), {1, 4})

            # 400 on syntax error
            bad_qs = urlencode({"q": "thuế AND ("})
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"{base}/search?{bad_qs}", timeout=5)
            self.assertEqual(ctx.exception.code, 400)

            # 400 on k=0
            bad_k = urlencode({"q": "thuế", "k": "0"})
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"{base}/search?{bad_k}", timeout=5)
            self.assertEqual(ctx.exception.code, 400)

            # 400 on malformed JSON
            bad_req = Request(
                f"{base}/search",
                data=b"{not-json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)

            # 404 on unknown route
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"{base}/unknown", timeout=5)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_hybrid_search_bktree_fuzzy_wand_and_boolean(self):
        svc = BooleanQueryService(self.mock, eager_build_bktree=False)

        # Free-text WAND query with typo "thuếe" -> corrects to "thuế" and highlights it.
        res_wand = hybrid_search(
            "thuếe doanh nghiệp",
            self.mock,
            k=5,
            accent_sensitive=True,
            boolean_service=svc,
        )
        self.assertEqual(res_wand["status"], "ok")
        self.assertEqual(res_wand["mode_used"], "wand")
        self.assertIn("thuếe", res_wand["spell_corrections"])
        self.assertIn("thuế", res_wand["spell_corrections"]["thuếe"])
        self.assertIn("thuế", res_wand["fuzzy_terms"])
        self.assertGreaterEqual(res_wand["metrics"]["fuzzy_expand_ms"], 0.0)
        self.assertEqual(res_wand["doc_ids"][0], 1)
        self.assertIn("<mark>thuế</mark>", res_wand["results"][0]["snippet_html"])

        # Boolean query with typo "thuếe" + phrase "ngân sách" -> matches doc 2.
        res_bool = hybrid_search(
            'thuếe AND "ngân sách"',
            self.mock,
            k=5,
            accent_sensitive=True,
            boolean_service=svc,
        )
        self.assertEqual(res_bool["status"], "ok")
        self.assertEqual(res_bool["mode_used"], "boolean")
        self.assertIn("thuếe", res_bool["spell_corrections"])
        self.assertIn("thuế", res_bool["fuzzy_terms"])
        self.assertEqual(res_bool["doc_ids"], [2])
        self.assertIn("<mark>thuế</mark>", res_bool["results"][0]["snippet_html"])

        # Explicit enable_fuzzy=False disables BK-Tree correction.
        res_no_fuzzy = hybrid_search(
            'thuếe AND "ngân sách"',
            self.mock,
            k=5,
            accent_sensitive=True,
            boolean_service=svc,
            enable_fuzzy=False,
        )
        self.assertEqual(res_no_fuzzy["status"], "ok")
        self.assertEqual(res_no_fuzzy["doc_ids"], [])
        self.assertEqual(res_no_fuzzy["spell_corrections"], {})
        self.assertEqual(res_no_fuzzy["fuzzy_terms"], [])

    def test_http_server_bktree_fuzzy_health_and_search(self):
        server = create_http_server(
            self.mock, host="127.0.0.1", port=0, enable_fuzzy=True, quiet=True
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urlopen(f"{base}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(health["fuzzy_enabled"])

            qs = urlencode({"q": "thuếe doanh nghiệp", "k": "5", "accent": "1"})
            with urlopen(f"{base}/search?{qs}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["mode_used"], "wand")
                self.assertIn("thuếe", data["spell_corrections"])
                self.assertIn("thuế", data["fuzzy_terms"])
                self.assertEqual(data["doc_ids"][0], 1)

            qs_off = urlencode({"q": 'thuếe AND "ngân sách"', "fuzzy": "0"})
            with urlopen(f"{base}/search?{qs_off}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["doc_ids"], [])
                self.assertEqual(data["fuzzy_terms"], [])

            payload = json.dumps(
                {
                    "query": 'thuếe AND "ngân sách"',
                    "k": 5,
                    "enable_fuzzy": False,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            req = Request(
                f"{base}/search",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["doc_ids"], [])
                self.assertEqual(data["spell_corrections"], {})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_rank_boolean_candidates_cpp_matches_python_bit_for_bit(self):
        if _wand_cpp is None or not hasattr(_wand_cpp, "rank_candidates"):
            self.skipTest("_wand_cpp.rank_candidates is not compiled")

        corpus_path = Path("data/corpus_1k.jsonl")
        if corpus_path.is_file():
            records = [
                (r["doc_id"], r.get("title", ""), r["text"])
                for r in iter_corpus(corpus_path)
            ][:120]
        else:
            base_texts = [
                "Luật thuế thu nhập doanh nghiệp và quy định ngân sách nhà nước.",
                "Hòa bình ổn định hợp tác phát triển kinh tế Việt Nam.",
                "Chính sách giáo dục đại học tại Hà Nội và Hồ Chí Minh.",
                "Thuế giá trị gia tăng và hóa đơn điện tử doanh nghiệp.",
                "Quy định xử phạt vi phạm hành chính trong lĩnh vực giao thông.",
                "Thị trường chứng khoán ngân hàng thương mại cổ phần Việt Nam.",
            ]
            records = [
                (i, f"Tài liệu {i}", f"{base_texts[i % len(base_texts)]} " * ((i % 4) + 1))
                for i in range(40)
            ]

        compact = CompactRankedIndex.from_documents(records, build_noacc=True)
        for dead_id in (2, 7, 15):
            if dead_id < compact.get_num_docs():
                compact.delete_document(dead_id)

        active_docs = compact.get_active_docs()
        subset_docs = active_docs[::2]

        cases = [
            (["thuế", "doanh", "nghiệp"], 10, "bm25", True, 1.2, 0.75),
            (["thuế", "thuế", "luật"], 10, "bm25", True, 1.2, 0.75),
            (["thuế", "luật", "nhà", "nước"], 15, "bm25", True, 1.5, 0.5),
            (["thue", "doanh", "nghiep"], 10, "bm25", False, 1.2, 0.75),
            (["việt", "nam", "hà", "nội"], 12, "tfidf", True, 1.2, 0.75),
            (["viet", "nam", "kinh", "te"], 12, "tfidf", False, 1.2, 0.75),
            (["khongtontaixyz"], 5, "bm25", True, 1.2, 0.75),
            ([], 5, "bm25", True, 1.2, 0.75),
        ]
        for terms, k, model, acc, k1, b in cases:
            res_cpp = _rank_boolean_candidates(
                subset_docs, terms, compact, k=k, model=model, accent_sensitive=acc, k1=k1, b=b, use_cpp=True
            )
            res_py = _rank_boolean_candidates(
                subset_docs, terms, compact, k=k, model=model, accent_sensitive=acc, k1=k1, b=b, use_cpp=False
            )
            self.assertEqual(res_cpp, res_py, msg=f"Mismatch for {terms}, {model}, acc={acc}, k1={k1}, b={b}")

        # Verify all-OOV positive terms return first k doc_ids with score 0.0.
        res_oov = _rank_boolean_candidates(
            subset_docs, ["khongtontaixyz"], compact, k=5, model="bm25", accent_sensitive=True, k1=1.2, b=0.75, use_cpp=True
        )
        self.assertEqual([(sd.doc_id, sd.score) for sd in res_oov], [(d, 0.0) for d in subset_docs[:5]])

        # Verify end-to-end hybrid_search Boolean queries match bit-for-bit.
        bool_queries = [
            "việt AND nam",
            "thuế OR luật",
            "doanh AND NOT thuế",
            "NOT thuế",
        ]
        for q in bool_queries:
            r_cpp = hybrid_search(q, compact, k=10, use_cpp=True)
            r_py = hybrid_search(q, compact, k=10, use_cpp=False)
            self.assertEqual(r_cpp["status"], "ok")
            self.assertEqual(r_cpp["mode_used"], "boolean")
            self.assertEqual(r_cpp["doc_ids"], r_py["doc_ids"])
            self.assertEqual(
                [item["score"] for item in r_cpp["results"]],
                [item["score"] for item in r_py["results"]],
            )

        # Unsorted doc_ids must raise ValueError.
        with self.assertRaises(ValueError):
            _wand_cpp.rank_candidates(
                [5, 3, 1],
                [],
                compact.doc_lengths,
                compact.get_num_docs(),
                compact.get_avg_doc_length(),
                5,
                "bm25",
                1.2,
                0.75,
                compact.get_tombstones_sorted(),
            )


if __name__ == "__main__":
    unittest.main()
