"""End-to-end integration tests calling TV1 ViSearchIndex directly with TV2 and TV3."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import threading
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core_index import ViSearchIndex
from query_engine.service import BooleanQueryService
from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.normalizer import normalize
from vn_ranker.service import (
    JsonlDocStore,
    create_http_server,
    hybrid_search,
    load_service_index,
)
from vn_ranker.wand import exhaustive_search, wand_search

_SAMPLE_DOCS: list[tuple[str, str]] = [
    ("Hòa bình", "Hòa bình ổn định và hợp tác phát triển kinh tế khu vực."),
    ("Thuế DN", "Nghị định quy định luật thuế thu nhập doanh nghiệp nhà nước."),
    ("Thuế GTGT", "Bộ Tài chính hướng dẫn thuế giá trị gia tăng và ngân sách."),
    ("Hà Nội", "Cộng hòa xã hội chủ nghĩa Việt Nam với thủ đô Hà Nội."),
    ("Thuế TNCN", "Thuế thu nhập cá nhân và chính sách miễn giảm <script>alert(1)</script>."),
    ("Rỗng", ""),
    ("Thuế lặp", "Thuế thuế doanh nghiệp nộp thuế thu nhập doanh nghiệp theo luật thuế."),
    ("Hiến pháp", "Hiến pháp nước Cộng hoà xã hội chủ nghĩa Việt Nam năm 2013."),
    ("Luật dân sự", "Bộ luật dân sự điều chỉnh hợp đồng mua bán tài sản và bồi thường."),
    ("Đất đai", "Pháp luật về đất đai quy định quyền sử dụng đất của công dân."),
    ("Trí tuệ nhân tạo", "Khoa học máy tính trí tuệ nhân tạo và thuật toán tìm kiếm văn bản."),
    (
        "Ủy ban",
        "Uỷ ban nhân dân thành phố Hồ Chí Minh ban hành quyết định hành chính.",
    ),
]


@contextmanager
def _load_tv4_engine_loader(repo_root: Path):
    """Load TV4's config.py and engine_loader.py without importing FastAPI/uvicorn."""
    backend_src = repo_root / "web_app/backend/src/backend"
    config_path = backend_src / "config.py"
    loader_path = backend_src / "adapters/engine_loader.py"
    added_keys: list[str] = []

    def _register(name: str, mod: types.ModuleType) -> None:
        sys.modules[name] = mod
        added_keys.append(name)

    try:
        pkg = types.ModuleType("_tv4_backend")
        pkg.__path__ = [str(backend_src)]
        _register("_tv4_backend", pkg)

        cfg_spec = importlib.util.spec_from_file_location(
            "_tv4_backend.config", config_path
        )
        assert cfg_spec is not None and cfg_spec.loader is not None
        cfg_mod = importlib.util.module_from_spec(cfg_spec)
        _register("_tv4_backend.config", cfg_mod)
        cfg_spec.loader.exec_module(cfg_mod)

        adapters_pkg = types.ModuleType("_tv4_backend.adapters")
        adapters_pkg.__path__ = [str(backend_src / "adapters")]
        _register("_tv4_backend.adapters", adapters_pkg)

        ldr_spec = importlib.util.spec_from_file_location(
            "_tv4_backend.adapters.engine_loader", loader_path
        )
        assert ldr_spec is not None and ldr_spec.loader is not None
        ldr_mod = importlib.util.module_from_spec(ldr_spec)
        _register("_tv4_backend.adapters.engine_loader", ldr_mod)
        ldr_spec.loader.exec_module(ldr_mod)

        yield ldr_mod
    finally:
        for key in reversed(added_keys):
            sys.modules.pop(key, None)


class TestIntegrationTV1TV2TV3(unittest.TestCase):
    def _build_pair(self, *, codec: str = "elias_fano", delta_threshold: int = 3):
        tv1 = ViSearchIndex(
            normalizer=normalize, codec=codec, delta_threshold=delta_threshold
        )
        mock = MockRankedIndex()
        titles: dict[int, str] = {}
        texts: dict[int, str] = {}
        for expected_id, (title, text) in enumerate(_SAMPLE_DOCS):
            doc_id = tv1.add_document(text)
            self.assertEqual(doc_id, expected_id)
            mock.add_document(doc_id, text)
            titles[doc_id] = title
            texts[doc_id] = text
        return tv1, mock, titles, texts

    def test_direct_wand_and_exhaustive_all_codecs_and_merge(self) -> None:
        queries = [
            ("thuế thu nhập doanh nghiệp", True),
            ("hoà bình", True),
            ("uỷ ban nhân dân", True),
            ("thue thu nhap", False),
            ("cong hoa xa hoi", False),
        ]
        for codec in ("elias_fano", "vbyte", "roaring"):
            with self.subTest(codec=codec):
                tv1, mock, _, _ = self._build_pair(codec=codec, delta_threshold=3)
                # Delete one doc in a flushed segment and one in the pending delta.
                self.assertTrue(tv1.delete_document(2))
                mock.delete_document(2)
                self.assertTrue(tv1.delete_document(10))
                mock.delete_document(10)

                for stage in ("before_merge", "after_merge"):
                    if stage == "after_merge":
                        tv1.merge_segments()
                    self.assertEqual(tv1.get_num_docs(), mock.get_num_docs())
                    self.assertAlmostEqual(
                        tv1.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
                    )
                    for model in ("bm25", "tfidf"):
                        for raw_q, acc in queries:
                            terms = normalize(raw_q, accent_sensitive=acc)
                            res_wand = wand_search(
                                terms, tv1, k=5, model=model, accent_sensitive=acc
                            )
                            res_exh = exhaustive_search(
                                terms, tv1, k=5, model=model, accent_sensitive=acc
                            )
                            res_mock = wand_search(
                                terms, mock, k=5, model=model, accent_sensitive=acc
                            )
                            self.assertEqual(res_wand, res_exh, (codec, stage, model, raw_q))
                            self.assertEqual(res_wand, res_mock, (codec, stage, model, raw_q))

    def test_direct_hybrid_boolean_phrase_bktree_and_syntax_error(self) -> None:
        tv1, mock, titles, texts = self._build_pair(codec="elias_fano", delta_threshold=4)
        svc_tv1 = BooleanQueryService(tv1, eager_build_bktree=False)
        svc_mock = BooleanQueryService(mock, eager_build_bktree=False)

        # Free-text WAND with old-style tone mark.
        res_old_tone = hybrid_search(
            "hoà bình",
            tv1,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_tv1,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        res_old_tone_mock = hybrid_search(
            "hoà bình",
            mock,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_mock,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        self.assertEqual(res_old_tone["status"], "ok")
        self.assertEqual(res_old_tone["mode_used"], "wand")
        self.assertEqual(res_old_tone["doc_ids"], res_old_tone_mock["doc_ids"])
        self.assertIn("<mark>Hòa</mark>", res_old_tone["results"][0]["snippet_html"])

        # Accent-insensitive free-text WAND.
        res_noacc = hybrid_search(
            "thue thu nhap",
            tv1,
            k=5,
            accent_sensitive=False,
            boolean_service=svc_tv1,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        res_noacc_mock = hybrid_search(
            "thue thu nhap",
            mock,
            k=5,
            accent_sensitive=False,
            boolean_service=svc_mock,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        self.assertEqual(res_noacc["status"], "ok")
        self.assertEqual(res_noacc["mode_used"], "wand")
        self.assertEqual(res_noacc["doc_ids"], res_noacc_mock["doc_ids"])

        # Free-text WAND with typo -> BK-Tree expands "thuếe" -> "thuế".
        res_wand_fuzzy = hybrid_search(
            "thuếe doanh nghiệp",
            tv1,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_tv1,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        self.assertEqual(res_wand_fuzzy["status"], "ok")
        self.assertEqual(res_wand_fuzzy["mode_used"], "wand")
        self.assertIn("thuếe", res_wand_fuzzy["spell_corrections"])
        self.assertIn("thuế", res_wand_fuzzy["fuzzy_terms"])
        self.assertIn("<mark>thuế</mark>", res_wand_fuzzy["results"][0]["snippet_html"])

        # Boolean + PhraseNode + NOT + XSS escaping matches MockRankedIndex.
        q_bool = '"thuế thu nhập" AND NOT "ngân sách"'
        res_bool = hybrid_search(
            q_bool,
            tv1,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_tv1,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        res_bool_mock = hybrid_search(
            q_bool,
            mock,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_mock,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        self.assertEqual(res_bool["status"], "ok")
        self.assertEqual(res_bool["mode_used"], "boolean")
        self.assertEqual(res_bool["doc_ids"], res_bool_mock["doc_ids"])
        self.assertEqual(res_bool["total_hits"], res_bool_mock["total_hits"])
        self.assertEqual(
            [r["score"] for r in res_bool["results"]],
            [r["score"] for r in res_bool_mock["results"]],
        )
        by_id = {r["doc_id"]: r for r in res_bool["results"]}
        self.assertNotIn("<script>", by_id[4]["snippet_html"])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", by_id[4]["snippet_html"])

        # Boolean with typo -> BK-Tree expands "thuếe" -> "thuế".
        res_bool_fuzzy = hybrid_search(
            'thuếe AND "ngân sách"',
            tv1,
            k=5,
            accent_sensitive=True,
            boolean_service=svc_tv1,
            doc_text_getter=texts.get,
            doc_title_getter=titles.get,
        )
        self.assertEqual(res_bool_fuzzy["status"], "ok")
        self.assertEqual(res_bool_fuzzy["mode_used"], "boolean")
        self.assertIn("thuếe", res_bool_fuzzy["spell_corrections"])
        self.assertIn("thuế", res_bool_fuzzy["fuzzy_terms"])
        self.assertEqual(res_bool_fuzzy["doc_ids"], [2])

        # De Morgan negation.
        res_dm = hybrid_search(
            'NOT ("hòa bình" OR thuế)',
            tv1,
            k=20,
            accent_sensitive=True,
            boolean_service=svc_tv1,
        )
        self.assertEqual(res_dm["status"], "ok")
        self.assertNotIn(0, res_dm["doc_ids"])
        self.assertNotIn(1, res_dm["doc_ids"])

        # Syntax error exposes integer error_pos matching TV2 contract.
        res_err = hybrid_search("thuế AND (", tv1, boolean_service=svc_tv1)
        self.assertEqual(res_err["status"], "error")
        self.assertIsInstance(res_err["error_pos"], int)
        self.assertGreaterEqual(res_err["error_pos"], 0)

    def test_load_service_index_tv1_jsonl_docstore_and_http_server(self) -> None:
        tv1, _, _, _ = self._build_pair(codec="elias_fano", delta_threshold=4)
        self.assertTrue(tv1.delete_document(2))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            idx_dir = tmp_path / "tv1_idx"
            jsonl_path = tmp_path / "docs.jsonl"
            tv1.save_to_disk(str(idx_dir), compact=False)
            with jsonl_path.open("w", encoding="utf-8") as f:
                for doc_id, (title, text) in enumerate(_SAMPLE_DOCS):
                    f.write(
                        json.dumps(
                            {"doc_id": doc_id, "title": title, "text": text},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

            loaded_tv1, loaded_source = load_service_index(tv1_index=str(idx_dir))
            self.assertEqual(loaded_source, str(idx_dir))
            self.assertIsInstance(loaded_tv1, ViSearchIndex)

            with JsonlDocStore(jsonl_path) as store:
                server = create_http_server(
                    loaded_tv1,
                    host="127.0.0.1",
                    port=0,
                    doc_text_getter=store.get_text,
                    doc_title_getter=store.get_title,
                    enable_fuzzy=True,
                    quiet=True,
                )
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{port}"
                try:
                    with urlopen(f"{base}/health", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        health = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(health["status"], "ok")
                        self.assertEqual(health["num_docs"], len(_SAMPLE_DOCS) - 1)
                        self.assertFalse(health["cpp_wand_enabled"])
                        self.assertTrue(health["fuzzy_enabled"])

                    qs = urlencode({"q": "thuếe doanh nghiệp", "k": "5"})
                    with urlopen(f"{base}/search?{qs}", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        data = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(data["status"], "ok")
                        self.assertEqual(data["mode_used"], "wand")
                        self.assertIn("thuếe", data["spell_corrections"])
                        self.assertIn("thuế", data["fuzzy_terms"])
                        self.assertTrue(data["results"][0]["title"])
                        self.assertIn("<mark>", data["results"][0]["snippet_html"])

                    req = Request(
                        f"{base}/search",
                        data=json.dumps(
                            {
                                "query": '"thuế thu nhập" AND NOT doanh',
                                "k": 5,
                            },
                            ensure_ascii=False,
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlopen(req, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        data = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(data["status"], "ok")
                        self.assertEqual(data["mode_used"], "boolean")
                        self.assertEqual(data["doc_ids"], [4])
                        self.assertIsNotNone(data["ast_raw"])
                        self.assertIsNotNone(data["ast_optimized"])
                        self.assertNotIn("<script>", data["results"][0]["snippet_html"])
                        self.assertIn(
                            "&lt;script&gt;alert(1)&lt;/script&gt;",
                            data["results"][0]["snippet_html"],
                        )

                    bad_qs = urlencode({"q": "thuế AND ("})
                    with self.assertRaises(HTTPError) as ctx:
                        urlopen(f"{base}/search?{bad_qs}", timeout=5)
                    self.assertEqual(ctx.exception.code, 400)
                    err_body = json.loads(ctx.exception.read().decode("utf-8"))
                    self.assertEqual(err_body["status"], "error")
                    self.assertIsInstance(err_body["error_pos"], int)
                    self.assertGreaterEqual(err_body["error_pos"], 0)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)

    def test_direct_real_corpus_100_docs_tv1_tv2_tv3(self) -> None:
        corpus_path = Path("data/corpus_1k.jsonl")
        if not corpus_path.is_file():
            self.skipTest("data/corpus_1k.jsonl không tồn tại")

        tv1 = ViSearchIndex(
            normalizer=normalize, codec="elias_fano", delta_threshold=25
        )
        mock = MockRankedIndex()
        titles: dict[int, str] = {}
        texts: dict[int, str] = {}
        with corpus_path.open("r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= 100:
                    break
                rec = json.loads(line)
                doc_id = tv1.add_document(rec["text"])
                mock.add_document(doc_id, rec["text"])
                titles[doc_id] = rec.get("title", "")
                texts[doc_id] = rec["text"]

        for dead_id in (3, 17, 42, 65, 88):
            self.assertTrue(tv1.delete_document(dead_id))
            mock.delete_document(dead_id)

        self.assertEqual(tv1.get_num_docs(), mock.get_num_docs())
        self.assertAlmostEqual(
            tv1.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
        )

        wand_queries = [
            ("luật doanh nghiệp", True, "bm25"),
            ("việt nam", True, "bm25"),
            ("nhà nước", True, "tfidf"),
            ("chính phủ", True, "tfidf"),
            ("viet nam", False, "bm25"),
            ("luat doanh nghiep", False, "bm25"),
            ("nha nuoc", False, "tfidf"),
            ("chinh phu", False, "tfidf"),
        ]
        for raw_q, acc, model in wand_queries:
            terms = normalize(raw_q, accent_sensitive=acc)
            res_tv1 = wand_search(terms, tv1, k=10, model=model, accent_sensitive=acc)
            res_mock = wand_search(terms, mock, k=10, model=model, accent_sensitive=acc)
            self.assertEqual(res_tv1, res_mock, (raw_q, acc, model))

        svc_tv1 = BooleanQueryService(tv1, bktree_min_df=2, eager_build_bktree=False)
        svc_mock = BooleanQueryService(mock, bktree_min_df=2, eager_build_bktree=False)
        hybrid_queries = [
            '"việt nam"',
            '"nhà nước" AND luật',
            "việt AND NOT luật",
            '"hà nội" OR "việt nam"',
            "luậtt doanh nghiệp",
        ]
        for hq in hybrid_queries:
            res_tv1 = hybrid_search(
                hq,
                tv1,
                k=10,
                accent_sensitive=True,
                boolean_service=svc_tv1,
                doc_text_getter=texts.get,
                doc_title_getter=titles.get,
            )
            res_mock = hybrid_search(
                hq,
                mock,
                k=10,
                accent_sensitive=True,
                boolean_service=svc_mock,
                doc_text_getter=texts.get,
                doc_title_getter=titles.get,
            )
            self.assertEqual(res_tv1["status"], "ok", hq)
            self.assertEqual(res_tv1["doc_ids"], res_mock["doc_ids"], hq)
            self.assertEqual(res_tv1["total_hits"], res_mock["total_hits"], hq)
            self.assertEqual(
                [r["score"] for r in res_tv1["results"]],
                [r["score"] for r in res_mock["results"]],
                hq,
            )
            if hq == "luậtt doanh nghiệp":
                self.assertIn("luậtt", res_tv1["spell_corrections"])
                self.assertIn("luật", res_tv1["fuzzy_terms"])

    def test_tv4_external_engine_runtime_compatibility(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        engine_loader_path = (
            repo_root / "web_app/backend/src/backend/adapters/engine_loader.py"
        )
        if not engine_loader_path.is_file():
            self.skipTest("web_app/backend/src/backend/adapters/engine_loader.py không tồn tại")

        from docx import Document
        import pymupdf

        with _load_tv4_engine_loader(repo_root) as loader_mod:
            ExternalEngineRuntime = loader_mod.ExternalEngineRuntime
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                index_dir = tmp_path / "index_state"
                runtime = ExternalEngineRuntime(repo_root, index_dir)
                self.assertFalse(runtime.is_mock)

                # Fresh boot starts empty (0 docs).
                self.assertEqual(
                    runtime.get_health_counts(),
                    {"active_docs": 0, "deleted_docs": 0},
                )
                stats0 = runtime.get_stats_snapshot()
                self.assertEqual(stats0["active_docs"], 0)
                self.assertIsNone(stats0["live_codecs"])
                for empty_mode in ("bm25", "boolean"):
                    res_empty = runtime.search(
                        "luật doanh nghiệp",
                        mode=empty_mode,
                        top_k=5,
                        fuzzy=True,
                        fuzzy_max_dist=2,
                        accent_insensitive=False,
                    )
                    self.assertEqual(res_empty["status"], "ok")
                    self.assertEqual(res_empty["total_hits"], 0)
                    self.assertEqual(res_empty["results"], [])

                # Create and ingest TXT, DOCX (paragraph + table), and PDF.
                txt_path = tmp_path / "legal.txt"
                txt_path.write_text(
                    "Nghị định quy định luật thuế thu nhập doanh nghiệp nhà nước "
                    "<script>alert(1)</script>.",
                    encoding="utf-8",
                )

                docx_path = tmp_path / "policy.docx"
                doc = Document()
                doc.add_paragraph(
                    "Uỷ ban nhân dân ban hành hướng dẫn thuế giá trị gia tăng."
                )
                tbl = doc.add_table(rows=1, cols=2)
                tbl.cell(0, 0).text = "Cơ quan"
                tbl.cell(0, 1).text = "Bộ Tài chính"
                doc.save(str(docx_path))

                pdf_path = tmp_path / "paper.pdf"
                pdf = pymupdf.open()
                page = pdf.new_page()
                page.insert_text(
                    (72, 72), "ViSearch inverted index retrieval benchmark document 2026"
                )
                pdf.save(str(pdf_path))
                pdf.close()

                ingested = [
                    (txt_path, "Legal TXT"),
                    (docx_path, "Policy DOCX"),
                    (pdf_path, "Paper PDF"),
                ]
                for expected_id, (path, title) in enumerate(ingested):
                    extracted = runtime.extract_file_text(path)
                    doc_id, tok_cnt = runtime.add_document(extracted, title=title)
                    self.assertEqual(doc_id, expected_id)
                    self.assertGreater(tok_cnt, 0)

                # BM25 free-text + XSS escaping + populated AST for visualizer.
                self.assertEqual(
                    runtime.get_health_counts(),
                    {"active_docs": 3, "deleted_docs": 0},
                )
                res_bm25 = runtime.search(
                    "thuế thu nhập doanh nghiệp",
                    mode="bm25",
                    top_k=5,
                    fuzzy=True,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_bm25["status"], "ok")
                self.assertEqual(res_bm25["doc_ids"][0], 0)
                top_snip = res_bm25["results"][0]["snippet_html"]
                self.assertIn("<mark>", top_snip)
                self.assertNotIn("<script>", top_snip)
                self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", top_snip)
                self.assertIsNotNone(res_bm25["ast_raw"])
                self.assertIsNotNone(res_bm25["ast_optimized"])
                # All terms have df > 0 -> BK-Tree must stay lazily unbuilt on WAND path.
                self.assertEqual(runtime.boolean_service._bk_trees, {})

                # TF-IDF accent-insensitive search hits DOCX table & paragraph.
                res_tfidf = runtime.search(
                    "uy ban nhan dan bo tai chinh",
                    mode="tfidf",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=True,
                )
                self.assertEqual(res_tfidf["status"], "ok")
                self.assertIn(1, res_tfidf["doc_ids"])

                # BK-Tree fuzzy expansion on free-text BM25.
                res_fuzzy = runtime.search(
                    "thuếe doanh nghiệp",
                    mode="bm25",
                    top_k=5,
                    fuzzy=True,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_fuzzy["status"], "ok")
                self.assertIn("thuếe", res_fuzzy["spell_corrections"])
                self.assertIn("thuế", res_fuzzy["fuzzy_terms"])
                # OOV term triggers lazy BK-Tree construction for accent-sensitive index.
                self.assertIn(True, runtime.boolean_service._bk_trees)

                # Boolean phrase + NOT.
                res_bool = runtime.search(
                    '"thuế thu nhập" AND NOT "ngân sách"',
                    mode="boolean",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_bool["status"], "ok")
                self.assertEqual(res_bool["doc_ids"], [0])
                self.assertIsNotNone(res_bool["ast_raw"])
                self.assertIsNotNone(res_bool["ast_optimized"])

                # Syntax error & empty query edge cases.
                res_syn = runtime.search(
                    "thuế AND (",
                    mode="boolean",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_syn["status"], "error")
                self.assertIsInstance(res_syn["error_pos"], int)
                self.assertGreaterEqual(res_syn["error_pos"], 0)

                res_blank = runtime.search(
                    "",
                    mode="bm25",
                    top_k=5,
                    fuzzy=True,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_blank["status"], "error")
                self.assertEqual(res_blank["error_pos"], 0)

                # Live codec stats computed across all 3 codecs.
                stats_live = runtime.get_stats_snapshot()
                self.assertEqual(stats_live["active_docs"], 3)
                self.assertEqual(stats_live["deleted_docs"], 0)
                live_codecs = stats_live["live_codecs"]
                self.assertIsNotNone(live_codecs)
                for codec in ("elias_fano", "vbyte", "roaring"):
                    self.assertGreater(live_codecs[codec]["bytes"], 0)
                    self.assertGreater(live_codecs[codec]["bpe"], 0)
                self.assertFalse(runtime._live_codecs_dirty)
                self.assertEqual(
                    runtime.get_stats_snapshot()["live_codecs"], live_codecs
                )

                # Delete doc 0 (tombstone).
                self.assertTrue(runtime.delete_document(0))
                self.assertEqual(
                    runtime.get_health_counts(),
                    {"active_docs": 2, "deleted_docs": 1},
                )
                res_after_del = runtime.search(
                    "doanh nghiệp",
                    mode="bm25",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertNotIn(0, res_after_del["doc_ids"])
                stats_del = runtime.get_stats_snapshot()
                self.assertEqual(stats_del["active_docs"], 2)
                self.assertEqual(stats_del["deleted_docs"], 1)

                # Reload from disk and confirm hydrated text snippets survive restart.
                runtime2 = ExternalEngineRuntime(repo_root, index_dir)
                stats_reload = runtime2.get_stats_snapshot()
                self.assertEqual(stats_reload["active_docs"], 2)
                self.assertEqual(stats_reload["deleted_docs"], 1)
                res_reload_del = runtime2.search(
                    "doanh nghiệp",
                    mode="bm25",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertNotIn(0, res_reload_del["doc_ids"])
                res_reload_ok = runtime2.search(
                    "ủy ban",
                    mode="bm25",
                    top_k=5,
                    fuzzy=False,
                    fuzzy_max_dist=2,
                    accent_insensitive=False,
                )
                self.assertEqual(res_reload_ok["status"], "ok")
                self.assertEqual(res_reload_ok["doc_ids"], [1])
                self.assertIn("<mark>", res_reload_ok["results"][0]["snippet_html"])


if __name__ == "__main__":
    unittest.main()
