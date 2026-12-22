"""Unit and real-index integration tests for TV1RankedAdapter (vn_ranker/tv1_adapter.py)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from shared.interfaces import SearchIndexInterface
from vn_ranker.interfaces import NO_MORE_DOCS
from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.normalizer import normalize
from vn_ranker.service import create_http_server, hybrid_search
from vn_ranker.tv1_adapter import TV1PostingIteratorAdapter, TV1RankedAdapter
from vn_ranker.wand import exhaustive_search, wand_search

try:
    from core_index import ViSearchIndex

    _HAS_REAL_TV1 = True
except ImportError:
    ViSearchIndex = None  # type: ignore[assignment,misc]
    _HAS_REAL_TV1 = False


class _NoneTerminatedIterator:
    """Mimics TV1's PostingIterator contract: None terminator and no tf()."""

    def __init__(self, docs: list[int]) -> None:
        self._docs = docs
        self._idx = 0

    def doc(self) -> int | None:
        return self._docs[self._idx] if self._idx < len(self._docs) else None

    def next(self) -> int | None:
        if self._idx < len(self._docs):
            self._idx += 1
        return self.doc()

    def skip_to(self, target: int) -> int | None:
        if self._idx >= len(self._docs):
            return None
        if self._docs[self._idx] >= target:
            return self._docs[self._idx]
        self._idx = bisect_left(self._docs, target, lo=self._idx)
        return self.doc()


class _FakeTV1Index(SearchIndexInterface):
    """Mimics current TV1 ViSearchIndex surface without doc_lengths/tf()/upper bounds."""

    def __init__(self, normalizer=normalize) -> None:
        self._normalizer = normalizer
        self._next_doc_id = 0
        self._active: set[int] = set()
        self._tombstones: set[int] = set()
        self._post_acc: dict[str, list[int]] = defaultdict(list)
        self._pos_acc: dict[tuple[str, int], list[int]] = {}
        self._post_no: dict[str, list[int]] = defaultdict(list)
        self._pos_no: dict[tuple[str, int], list[int]] = {}

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return self._normalizer(text, accent_sensitive=accent_sensitive)

    def add_document(self, text: str) -> int:
        doc_id = self._next_doc_id
        self._next_doc_id += 1
        self._active.add(doc_id)
        for toks, post_map, pos_map in (
            (self.normalize(text, accent_sensitive=True), self._post_acc, self._pos_acc),
            (self.normalize(text, accent_sensitive=False), self._post_no, self._pos_no),
        ):
            grouped: dict[str, list[int]] = defaultdict(list)
            for pos, tok in enumerate(toks):
                grouped[tok].append(pos)
            for tok, plist in grouped.items():
                post_map[tok].append(doc_id)
                pos_map[(tok, doc_id)] = plist
        return doc_id

    def delete_document(self, doc_id: int) -> bool:
        if doc_id not in self._active:
            return False
        self._active.remove(doc_id)
        self._tombstones.add(doc_id)
        return True

    def _side(self, accent_sensitive: bool):
        return (
            (self._post_acc, self._pos_acc)
            if accent_sensitive
            else (self._post_no, self._pos_no)
        )

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        post_map, _ = self._side(accent_sensitive)
        return sum(1 for d in post_map.get(term, []) if d not in self._tombstones)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        post_map, _ = self._side(accent_sensitive)
        return [d for d in post_map.get(term, []) if d not in self._tombstones]

    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> _NoneTerminatedIterator:
        return _NoneTerminatedIterator(
            self.get_postings(term, accent_sensitive=accent_sensitive)
        )

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        if doc_id in self._tombstones:
            return []
        _, pos_map = self._side(accent_sensitive)
        return list(pos_map.get((term, doc_id), []))

    def get_active_docs(self) -> list[int]:
        return sorted(self._active)

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        post_map, _ = self._side(accent_sensitive)
        return sorted(
            t for t, docs in post_map.items() if any(d not in self._tombstones for d in docs)
        )


class _BareSearchIndex(SearchIndexInterface):
    """Implements only the 6 methods of SearchIndexInterface (no get_posting_iterator)."""

    def __init__(self, inner: SearchIndexInterface) -> None:
        self._inner = inner

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return self._inner.normalize(text, accent_sensitive=accent_sensitive)

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        return self._inner.get_df(term, accent_sensitive=accent_sensitive)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        return self._inner.get_postings(term, accent_sensitive=accent_sensitive)

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        return self._inner.get_positions(term, doc_id, accent_sensitive=accent_sensitive)

    def get_active_docs(self) -> list[int]:
        return self._inner.get_active_docs()

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        return self._inner.get_vocabulary(accent_sensitive=accent_sensitive)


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
    ("Ủy ban", "Uỷ ban nhân dân thành phố Hồ Chí Minh ban hành quyết định hành chính."),
]


class TestTV1RankedAdapterUnit(unittest.TestCase):
    def _build_pair(self, docs: list[tuple[str, str]] = _SAMPLE_DOCS):
        fake = _FakeTV1Index()
        adapter = TV1RankedAdapter(fake, store_docs=True)
        mock = MockRankedIndex()
        for doc_id, (title, text) in enumerate(docs):
            assigned = adapter.add_document(text, title=title)
            self.assertEqual(assigned, doc_id)
            mock.add_document(doc_id, text)
        return fake, adapter, mock

    def test_posting_iterator_adapter_protocol_and_passthrough(self):
        fake, adapter, _ = self._build_pair()

        it = adapter.get_posting_iterator("thuế", accent_sensitive=True)
        self.assertIsInstance(it, TV1PostingIteratorAdapter)
        self.assertEqual(it.doc(), 1)
        self.assertEqual(it.tf(), 1)
        self.assertEqual(it.skip_to(4), 4)
        self.assertEqual(it.tf(), 1)
        self.assertEqual(it.next(), 6)
        self.assertEqual(it.tf(), 4)
        self.assertEqual(it.skip_to(999), NO_MORE_DOCS)
        self.assertEqual(it.doc(), NO_MORE_DOCS)
        with self.assertRaises(IndexError):
            it.tf()

        missing = adapter.get_posting_iterator("khongtontai", accent_sensitive=True)
        self.assertEqual(missing.doc(), NO_MORE_DOCS)
        self.assertEqual(missing.next(), NO_MORE_DOCS)
        self.assertEqual(missing.skip_to(5), NO_MORE_DOCS)

        # Native RankedIndexInterface iterator pass-through (tf() + NO_MORE_DOCS preserved)
        mock = MockRankedIndex({0: "thuế thuế", 2: "thuế"})
        wrapped_mock = TV1RankedAdapter(mock)
        native_it = wrapped_mock.get_posting_iterator("thuế", accent_sensitive=True)
        self.assertTrue(native_it._has_native_tf)
        self.assertEqual((native_it.doc(), native_it.tf()), (0, 2))
        self.assertEqual((native_it.next(), native_it.tf()), (2, 1))
        self.assertEqual(native_it.next(), NO_MORE_DOCS)
        self.assertIs(wrapped_mock.index, mock)

    def test_parity_wand_exhaustive_and_mock_with_tombstones(self):
        _, adapter, mock = self._build_pair()

        # Soft-delete a dense term doc and an empty/normal doc to test tombstones & avgdl.
        self.assertTrue(adapter.delete_document(4))
        mock.delete_document(4)
        self.assertTrue(adapter.delete_document(5))
        mock.delete_document(5)

        self.assertEqual(adapter.get_num_docs(), mock.get_num_docs())
        self.assertAlmostEqual(
            adapter.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
        )

        queries = [
            ("thuế thu nhập doanh nghiệp", True),
            ("hoà bình", True),
            ("uỷ ban nhân dân", True),
            ("thue thu nhap", False),
            ("cong hoa xa hoi", False),
            ("tri tue nhan tao", False),
        ]
        for model in ("bm25", "tfidf"):
            for raw_q, acc in queries:
                terms = normalize(raw_q, accent_sensitive=acc)
                with self.subTest(model=model, query=raw_q, accent=acc):
                    res_wand = wand_search(
                        terms, adapter, k=5, model=model, accent_sensitive=acc
                    )
                    res_exh = exhaustive_search(
                        terms, adapter, k=5, model=model, accent_sensitive=acc
                    )
                    res_mock = wand_search(
                        terms, mock, k=5, model=model, accent_sensitive=acc
                    )
                    self.assertEqual(res_wand, res_exh)
                    self.assertEqual(res_wand, res_mock)

    def test_prepopulated_index_sync_and_explicit_doc_lengths(self):
        fake = _FakeTV1Index()
        mock = MockRankedIndex()
        explicit_lengths: dict[int, int] = {}
        for i, (_, text) in enumerate(_SAMPLE_DOCS):
            doc_id = fake.add_document(text)
            mock.add_document(doc_id, text)
            explicit_lengths[i] = len(normalize(text, accent_sensitive=True))
        fake.delete_document(1)
        mock.delete_document(1)

        # Adapter rebuilds lengths via sync() when wrapped after indexing + deletion.
        synced = TV1RankedAdapter(fake)
        self.assertEqual(synced.get_num_docs(), mock.get_num_docs())
        self.assertAlmostEqual(
            synced.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
        )
        for d in synced.get_active_docs():
            self.assertEqual(synced.get_doc_length(d), mock.get_doc_length(d))

        # Explicit doc_lengths (dict and sequence) produce identical scores.
        by_dict = TV1RankedAdapter(fake, doc_lengths=explicit_lengths)
        seq_lengths = [explicit_lengths[i] for i in range(len(_SAMPLE_DOCS))]
        by_seq = TV1RankedAdapter(
            fake, doc_lengths=seq_lengths, titles=[t for t, _ in _SAMPLE_DOCS]
        )
        terms = normalize("thuế doanh nghiệp", accent_sensitive=True)
        expected = wand_search(terms, mock, k=5, model="bm25", accent_sensitive=True)
        self.assertEqual(wand_search(terms, synced, k=5, model="bm25"), expected)
        self.assertEqual(wand_search(terms, by_dict, k=5, model="bm25"), expected)
        self.assertEqual(wand_search(terms, by_seq, k=5, model="bm25"), expected)
        self.assertEqual(by_seq.titles[0], "Hòa bình")

    def test_hybrid_search_and_http_service_with_adapter(self):
        _, adapter, _ = self._build_pair()

        res_wand = hybrid_search("hoà bình", adapter, k=5, accent_sensitive=True)
        self.assertEqual(res_wand["status"], "ok")
        self.assertEqual(res_wand["mode_used"], "wand")
        self.assertEqual(res_wand["doc_ids"], [0, 3, 7])
        self.assertEqual(res_wand["results"][0]["title"], "Hòa bình")
        self.assertIn("<mark>Hòa</mark>", res_wand["results"][0]["snippet_html"])

        res_bool = hybrid_search(
            '"thuế thu nhập" AND NOT "ngân sách"',
            adapter,
            k=5,
            accent_sensitive=True,
            fuzzy_terms={"chính", "sách"},
        )
        self.assertEqual(res_bool["status"], "ok")
        self.assertEqual(res_bool["mode_used"], "boolean")
        self.assertEqual(set(res_bool["doc_ids"]), {1, 4, 6})
        by_id = {item["doc_id"]: item for item in res_bool["results"]}
        self.assertEqual(by_id[4]["title"], "Thuế TNCN")
        self.assertNotIn("<script>", by_id[4]["snippet_html"])
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", by_id[4]["snippet_html"])

        res_dm = hybrid_search('NOT ("hòa bình" OR thuế)', adapter, k=20)
        self.assertEqual(res_dm["status"], "ok")
        self.assertNotIn(0, res_dm["doc_ids"])
        self.assertNotIn(1, res_dm["doc_ids"])

        server = create_http_server(adapter, host="127.0.0.1", port=0, quiet=True)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urlopen(f"{base}/health", timeout=5) as resp:
                health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["status"], "ok")
                self.assertEqual(health["num_docs"], len(_SAMPLE_DOCS))
                self.assertFalse(health["cpp_wand_enabled"])

            qs = urlencode({"q": '"thuế thu nhập" AND NOT doanh', "k": "5"})
            with urlopen(f"{base}/search?{qs}", timeout=5) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(payload["status"], "ok")
                self.assertEqual(payload["mode_used"], "boolean")
                self.assertEqual(payload["doc_ids"], [4])
                self.assertEqual(payload["results"][0]["title"], "Thuế TNCN")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_bare_search_index_fallback_and_native_mock_delegation(self):
        fake, _, mock = self._build_pair()
        bare_adapter = TV1RankedAdapter(_BareSearchIndex(fake))
        terms = normalize("thuế doanh nghiệp", accent_sensitive=True)
        expected = wand_search(terms, mock, k=5, model="bm25")
        self.assertEqual(wand_search(terms, bare_adapter, k=5, model="bm25"), expected)

        # Native RankedIndexInterface delegation preserves stats & upper bounds.
        wrapped_mock = TV1RankedAdapter(mock)
        self.assertTrue(wrapped_mock._use_native_stats)
        self.assertTrue(wrapped_mock._has_native_ub)
        self.assertEqual(wrapped_mock.get_num_docs(), mock.get_num_docs())
        self.assertEqual(wrapped_mock.get_avg_doc_length(), mock.get_avg_doc_length())
        self.assertEqual(
            wrapped_mock.get_upper_bound("thuế", model="bm25"),
            mock.get_upper_bound("thuế", model="bm25"),
        )
        self.assertEqual(wand_search(terms, wrapped_mock, k=5, model="bm25"), expected)

    def test_edge_cases_empty_delete_all_and_invalid_model(self):
        empty_adapter = TV1RankedAdapter(_FakeTV1Index())
        self.assertEqual(empty_adapter.get_num_docs(), 0)
        self.assertEqual(empty_adapter.get_avg_doc_length(), 0.0)
        self.assertEqual(empty_adapter.get_doc_length(0), 0)
        self.assertEqual(empty_adapter.get_upper_bound("thuế"), 0.0)
        self.assertEqual(wand_search(["thuế"], empty_adapter, k=5), [])
        self.assertFalse(empty_adapter.delete_document(99))

        with self.assertRaises(ValueError):
            empty_adapter.get_upper_bound("thuế", model="invalid")

        doc_id = empty_adapter.add_document("Một văn bản thử nghiệm.")
        self.assertEqual(empty_adapter.get_num_docs(), 1)
        self.assertTrue(empty_adapter.delete_document(doc_id))
        self.assertFalse(empty_adapter.delete_document(doc_id))
        self.assertEqual(empty_adapter.get_num_docs(), 0)
        self.assertEqual(empty_adapter.get_avg_doc_length(), 0.0)
        self.assertEqual(wand_search(["thử"], empty_adapter, k=5), [])


@unittest.skipUnless(
    _HAS_REAL_TV1, "core_index.ViSearchIndex chưa được merge vào nhánh hiện tại"
)
class TestTV1RankedAdapterWithRealViSearchIndex(unittest.TestCase):
    def test_all_codecs_delta_flush_merge_and_phrase_parity(self):
        for codec in ("elias_fano", "vbyte", "roaring"):
            with self.subTest(codec=codec):
                tv1 = ViSearchIndex(
                    normalizer=normalize, codec=codec, delta_threshold=3
                )
                adapter = TV1RankedAdapter(tv1, store_docs=True)
                mock = MockRankedIndex()
                for doc_id, (title, text) in enumerate(_SAMPLE_DOCS):
                    self.assertEqual(adapter.add_document(text, title=title), doc_id)
                    mock.add_document(doc_id, text)

                # Soft-delete 2 documents across different segments/delta.
                self.assertTrue(adapter.delete_document(2))
                mock.delete_document(2)
                self.assertTrue(adapter.delete_document(6))
                mock.delete_document(6)

                for stage in ("before_merge", "after_merge"):
                    if stage == "after_merge":
                        tv1.merge_segments()
                        adapter.sync()
                    for model in ("bm25", "tfidf"):
                        for raw_q, acc in (
                            ("thuế thu nhập doanh nghiệp", True),
                            ("hoà bình", True),
                            ("thue thu nhap", False),
                            ("cong hoa xa hoi", False),
                        ):
                            terms = normalize(raw_q, accent_sensitive=acc)
                            res_wand = wand_search(
                                terms, adapter, k=5, model=model, accent_sensitive=acc
                            )
                            res_exh = exhaustive_search(
                                terms, adapter, k=5, model=model, accent_sensitive=acc
                            )
                            res_mock = wand_search(
                                terms, mock, k=5, model=model, accent_sensitive=acc
                            )
                            self.assertEqual(res_wand, res_exh, (codec, stage, model, raw_q))
                            self.assertEqual(res_wand, res_mock, (codec, stage, model, raw_q))

                    res_phrase = hybrid_search('"thuế thu nhập" AND NOT doanh', adapter, k=5)
                    self.assertEqual(res_phrase["status"], "ok")
                    self.assertEqual(res_phrase["doc_ids"], [4])

    def test_save_and_load_from_disk_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tv1 = ViSearchIndex(
                normalizer=normalize, codec="elias_fano", delta_threshold=4
            )
            mock = MockRankedIndex()
            titles: dict[int, str] = {}
            docs: dict[int, str] = {}
            for doc_id, (title, text) in enumerate(_SAMPLE_DOCS):
                self.assertEqual(tv1.add_document(text), doc_id)
                mock.add_document(doc_id, text)
                titles[doc_id] = title
                docs[doc_id] = text
            tv1.delete_document(1)
            mock.delete_document(1)
            tv1.save_to_disk(tmp, compact=False)

            loaded = ViSearchIndex.load_from_disk(tmp, normalizer=normalize)
            adapter = TV1RankedAdapter(loaded, docs=docs, titles=titles)

            self.assertEqual(adapter.get_num_docs(), mock.get_num_docs())
            self.assertAlmostEqual(
                adapter.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
            )
            terms = normalize("thuế thu nhập", accent_sensitive=True)
            self.assertEqual(
                wand_search(terms, adapter, k=5),
                wand_search(terms, mock, k=5),
            )
            res_bool = hybrid_search('"thuế thu nhập" AND NOT doanh', adapter, k=5)
            self.assertEqual(res_bool["status"], "ok")
            self.assertEqual(res_bool["doc_ids"], [4])

    def test_real_corpus_100_docs_parity(self):
        corpus_path = Path("data/corpus_1k.jsonl")
        if not corpus_path.is_file():
            self.skipTest("data/corpus_1k.jsonl không tồn tại cục bộ")

        tv1 = ViSearchIndex(
            normalizer=normalize, codec="elias_fano", delta_threshold=25
        )
        adapter = TV1RankedAdapter(tv1)
        mock = MockRankedIndex()
        with corpus_path.open("r", encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i >= 100:
                    break
                rec = json.loads(line)
                doc_id = adapter.add_document(rec["text"], title=rec.get("title", ""))
                mock.add_document(doc_id, rec["text"])

        for d in (3, 17, 42, 65, 88):
            self.assertTrue(adapter.delete_document(d))
            mock.delete_document(d)

        self.assertEqual(adapter.get_num_docs(), mock.get_num_docs())
        self.assertAlmostEqual(
            adapter.get_avg_doc_length(), mock.get_avg_doc_length(), places=12
        )

        queries = [
            ("luật doanh nghiệp", True),
            ("việt nam", True),
            ("nhà nước", True),
            ("chính phủ", True),
            ("cộng hoà xã hội", True),
            ("quyền công dân", True),
            ("bộ luật", True),
            ("lịch sử", True),
            ("hà nội", True),
            ("khoa học", True),
            ("viet nam", False),
            ("luat doanh nghiep", False),
            ("nha nuoc", False),
            ("chinh phu", False),
            ("lich su", False),
        ]
        for raw_q, acc in queries:
            terms = normalize(raw_q, accent_sensitive=acc)
            res_wand = wand_search(terms, adapter, k=10, model="bm25", accent_sensitive=acc)
            res_exh = exhaustive_search(
                terms, adapter, k=10, model="bm25", accent_sensitive=acc
            )
            res_mock = wand_search(terms, mock, k=10, model="bm25", accent_sensitive=acc)
            self.assertEqual(res_wand, res_exh, (raw_q, acc))
            self.assertEqual(res_wand, res_mock, (raw_q, acc))

        hybrid_queries = [
            '"việt nam"',
            '"nhà nước" AND luật',
            "việt AND NOT luật",
            '"hà nội" OR "việt nam"',
            "bộ AND luật",
        ]
        for hq in hybrid_queries:
            res_tv1 = hybrid_search(hq, adapter, k=10, accent_sensitive=True)
            res_mock = hybrid_search(hq, mock, k=10, accent_sensitive=True)
            self.assertEqual(res_tv1["status"], "ok", hq)
            self.assertEqual(res_tv1["doc_ids"], res_mock["doc_ids"], hq)
            self.assertEqual(res_tv1["total_hits"], res_mock["total_hits"], hq)


if __name__ == "__main__":
    unittest.main()
