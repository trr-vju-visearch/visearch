import os
import tempfile
import unicodedata
import unittest

from core_index import (
    NO_MORE_DOCS,
    Bitset64,
    EliasFanoList,
    ListPostingIterator,
    SimpleRoaringBitmap,
    VByteList,
    ViSearchIndex,
    diff_sorted,
    intersect_galloping,
    intersect_sorted,
    union_sorted,
)
from vn_ranker.scoring import term_score
from vn_ranker.tv1_adapter import TV1RankedAdapter


def _drain_iter(it) -> list[int]:
    out: list[int] = []
    while (d := it.doc()) != NO_MORE_DOCS:
        out.append(d)
        it.next()
    return out


def _skip_ground_truth(docs: list[int], target: int) -> int:
    for d in docs:
        if d >= target:
            return d
    return NO_MORE_DOCS


class TestSetOps(unittest.TestCase):
    def test_empty_and_disjoint(self) -> None:
        self.assertEqual(intersect_sorted([], [1, 2]), [])
        self.assertEqual(intersect_galloping([], [1, 2]), [])
        self.assertEqual(union_sorted([], [1, 2]), [1, 2])
        self.assertEqual(diff_sorted([], [1, 2]), [])
        self.assertEqual(diff_sorted([1, 2], []), [1, 2])
        self.assertEqual(intersect_sorted([1, 3, 5], [2, 4, 6]), [])
        self.assertEqual(intersect_galloping([1, 3, 5], [2, 4, 6]), [])
        self.assertEqual(union_sorted([1, 3, 5], [2, 4, 6]), [1, 2, 3, 4, 5, 6])
        self.assertEqual(diff_sorted([1, 3, 5], [2, 4, 6]), [1, 3, 5])

    def test_overlap_and_skewed(self) -> None:
        a = [0, 2, 5, 10, 100, 999]
        b = [2, 3, 5, 50, 999, 1000]
        self.assertEqual(intersect_sorted(a, b), [2, 5, 999])
        self.assertEqual(intersect_galloping(a, b), [2, 5, 999])
        self.assertEqual(union_sorted(a, b), [0, 2, 3, 5, 10, 50, 100, 999, 1000])
        self.assertEqual(diff_sorted(a, b), [0, 10, 100])

        small = [5, 500, 4999, 5001]
        large = sorted(set(list(range(0, 5000, 2)) + [500, 5001]))
        expected = intersect_sorted(small, large)
        self.assertEqual(intersect_galloping(small, large), expected)
        self.assertEqual(intersect_galloping(large, small), expected)


class TestBitset64(unittest.TestCase):
    def test_crud_and_word_boundaries(self) -> None:
        docs = [0, 1, 63, 64, 65, 127, 128, 1000]
        bm = Bitset64()
        for d in docs:
            bm.set(d)
        self.assertEqual(bm.count(), len(docs))
        self.assertEqual(bm.to_sorted(), docs)
        self.assertGreater(bm.nbytes(), 0)
        for d in docs:
            self.assertTrue(bm.contains(d))
        self.assertFalse(bm.contains(62))
        self.assertFalse(bm.contains(2000))

        bm.clear(64)
        self.assertFalse(bm.contains(64))
        self.assertEqual(bm.count(), len(docs) - 1)
        bm.clear_all()
        self.assertEqual(bm.count(), 0)
        self.assertEqual(bm.to_sorted(), [])

    def test_set_operations(self) -> None:
        a = [1, 3, 63, 64, 130]
        b = [2, 3, 64, 129, 130, 500]
        ba = Bitset64.from_sorted(a)
        bb = Bitset64.from_sorted(b)
        self.assertEqual((ba & bb).to_sorted(), intersect_sorted(a, b))
        self.assertEqual((ba | bb).to_sorted(), union_sorted(a, b))
        self.assertEqual((ba - bb).to_sorted(), diff_sorted(a, b))


class TestPostingCodecs(unittest.TestCase):
    DATASETS = [
        [],
        [0],
        [42],
        [0, 3, 7, 64, 129, 1000, 65535, 65536, 131073],
        list(range(0, 5000)) + [10000, 65536, 65537, 131072],
    ]

    def _build_codec(self, codec: str, docs: list[int]):
        if codec == "vbyte":
            return VByteList(docs)
        if codec == "elias_fano":
            return EliasFanoList(docs)
        return SimpleRoaringBitmap.from_sorted(docs)

    def _decode_codec(self, codec: str, obj) -> list[int]:
        return obj.to_sorted() if codec == "roaring" else obj.to_list()

    def test_list_posting_iterator_and_tf(self) -> None:
        it_empty = ListPostingIterator([])
        self.assertEqual(it_empty.doc(), NO_MORE_DOCS)
        self.assertEqual(it_empty.next(), NO_MORE_DOCS)
        self.assertEqual(it_empty.skip_to(10), NO_MORE_DOCS)
        with self.assertRaises(IndexError):
            it_empty.tf()

        docs = [2, 5, 10, 20, 50]
        tfs = [3, 1, 7, 2, 4]
        self.assertEqual(_drain_iter(ListPostingIterator(docs)), docs)
        it = ListPostingIterator(docs, tfs)
        self.assertEqual((it.skip_to(1), it.tf()), (2, 3))
        self.assertEqual((it.skip_to(2), it.tf()), (2, 3))
        self.assertEqual((it.skip_to(11), it.tf()), (20, 2))
        self.assertEqual((it.skip_to(20), it.tf()), (20, 2))
        self.assertEqual(it.skip_to(99), NO_MORE_DOCS)
        self.assertEqual(it.doc(), NO_MORE_DOCS)
        with self.assertRaises(IndexError):
            it.tf()

    def test_codecs_roundtrip_and_skip_to(self) -> None:
        for codec in ("vbyte", "elias_fano", "roaring"):
            for docs in self.DATASETS:
                with self.subTest(codec=codec, size=len(docs)):
                    obj = self._build_codec(codec, docs)
                    self.assertEqual(len(obj), len(docs))
                    self.assertEqual(self._decode_codec(codec, obj), docs)
                    if docs:
                        self.assertGreater(obj.nbytes(), 0)
                        self.assertGreater(obj.bits_per_element(), 0.0)

                    it_all = obj.iterator()
                    seen: list[int] = []
                    while (d := it_all.doc()) != NO_MORE_DOCS:
                        seen.append(d)
                        self.assertEqual(it_all.tf(), 1)
                        it_all.next()
                    self.assertEqual(seen, docs)
                    self.assertEqual(it_all.next(), NO_MORE_DOCS)
                    self.assertEqual(it_all.skip_to(999999), NO_MORE_DOCS)
                    with self.assertRaises(IndexError):
                        it_all.tf()

                    if docs:
                        it_before = obj.iterator()
                        self.assertEqual(it_before.skip_to(-1), docs[0])
                        self.assertEqual(it_before.skip_to(docs[0]), docs[0])

                        it = obj.iterator()
                        targets = [
                            0, 0, 1, 64, 65, 500, 4999, 5000,
                            10000, 65535, 65536, 131072, 200000,
                        ]
                        for t in targets:
                            expected = _skip_ground_truth(docs, t)
                            self.assertEqual(it.skip_to(t), expected)
                            self.assertEqual(it.doc(), expected)

    def test_vbyte_ef_iterator_with_tfs(self) -> None:
        docs = list(range(0, 400, 2)) + [1000, 2000]
        tfs = [(i % 9) + 1 for i in range(len(docs))]
        doc_to_tf = dict(zip(docs, tfs))

        from core_index import EliasFanoPostingIterator, VBytePostingIterator

        vb = VByteList(docs)
        ef = EliasFanoList(docs)
        for it in (VBytePostingIterator(vb, tfs), EliasFanoPostingIterator(ef, tfs)):
            for target in (0, 7, 128, 250, 1000, 2000, 5000):
                d = it.skip_to(target)
                expected = _skip_ground_truth(docs, target)
                self.assertEqual(d, expected)
                if d != NO_MORE_DOCS:
                    self.assertEqual(it.tf(), doc_to_tf[d])

    def test_roaring_set_ops_mixed_containers(self) -> None:
        sparse_a = [1, 5, 65536, 70000, 131075]
        sparse_b = [5, 10, 65536, 131072, 131075]
        dense_a = list(range(0, 5000)) + [65536, 65540]
        dense_b = list(range(2500, 7500)) + [65540, 131075]

        for a, b in ((sparse_a, sparse_b), (dense_a, sparse_b), (dense_a, dense_b)):
            ra = SimpleRoaringBitmap.from_sorted(a)
            rb = SimpleRoaringBitmap.from_sorted(b)
            self.assertEqual((ra & rb).to_sorted(), intersect_sorted(a, b))
            self.assertEqual((ra | rb).to_sorted(), union_sorted(a, b))
            self.assertEqual((ra - rb).to_sorted(), diff_sorted(a, b))
            self.assertEqual(len(ra & rb), len(intersect_sorted(a, b)))
            for d in a[:5] + a[-2:]:
                self.assertTrue(ra.contains(d))
            self.assertFalse(ra.contains(999999))


class TestViSearchIndex(unittest.TestCase):
    def test_invalid_codec_raises(self) -> None:
        with self.assertRaises(ValueError):
            ViSearchIndex(codec="invalid_codec")

    def test_all_codecs_full_lifecycle(self) -> None:
        for codec in ("vbyte", "elias_fano", "roaring"):
            with self.subTest(codec=codec):
                self._check_codec_lifecycle(codec)

    def _check_codec_lifecycle(self, codec: str) -> None:
        idx = ViSearchIndex(codec=codec, delta_threshold=3)
        d0 = idx.add_document("Đường phố Hà Nội rất đẹp")
        d1 = idx.add_document(unicodedata.normalize("NFD", "duong pho hà nội"))
        d2 = idx.add_document("mèo con mèo con chạy nhanh")
        d3 = idx.add_document("hà nội mùa thu lá bay")
        d4 = idx.add_document("tìm kiếm toàn văn hà nội")
        d5 = idx.add_document("")

        self.assertEqual(idx.get_postings("đường", accent_sensitive=True), [d0])
        self.assertEqual(idx.get_postings("duong", accent_sensitive=True), [d1])
        self.assertEqual(idx.get_postings("duong", accent_sensitive=False), [d0, d1])
        self.assertEqual(idx.get_postings("hà", accent_sensitive=True), [d0, d1, d3, d4])
        self.assertEqual(idx.get_postings("ha", accent_sensitive=False), [d0, d1, d3, d4])
        self.assertEqual(idx.get_df("nội", accent_sensitive=True), 4)
        self.assertEqual(idx.get_df("pho", accent_sensitive=False), 2)
        self.assertEqual(idx.get_postings("phố", accent_sensitive=True), [d0])
        self.assertEqual(idx.get_positions("mèo", d2, accent_sensitive=True), [0, 2])
        self.assertEqual(idx.get_positions("con", d2, accent_sensitive=True), [1, 3])
        self.assertEqual(idx.get_positions("khôngtồntại", d2), [])

        # Kiểm tra tf() qua K-way merge iterator
        it_cat = idx.get_posting_iterator("mèo", accent_sensitive=True)
        self.assertEqual((it_cat.doc(), it_cat.tf()), (d2, 2))
        self.assertEqual(it_cat.next(), NO_MORE_DOCS)
        with self.assertRaises(IndexError):
            it_cat.tf()

        # Xóa trong cả segment đã flush lẫn delta chưa flush
        self.assertTrue(idx.delete_document(d1))
        self.assertFalse(idx.delete_document(d1))
        self.assertFalse(idx.delete_document(999))
        self.assertTrue(idx.delete_document(d2))

        self.assertEqual(idx.get_active_docs(), [d0, d3, d4, d5])
        self.assertEqual(idx.get_postings("hà", accent_sensitive=True), [d0, d3, d4])
        self.assertEqual(idx.get_df("hà", accent_sensitive=True), 3)
        self.assertEqual(idx.get_df("mèo", accent_sensitive=True), 0)
        self.assertNotIn("mèo", idx.get_vocabulary(accent_sensitive=True))
        self.assertEqual(idx.get_positions("mèo", d2, accent_sensitive=True), [])

        it = idx.get_posting_iterator("hà", accent_sensitive=True)
        self.assertEqual((it.doc(), it.tf()), (d0, 1))
        self.assertEqual((it.skip_to(d1), it.tf()), (d3, 1))
        self.assertEqual((it.skip_to(d3), it.tf()), (d3, 1))
        self.assertEqual((it.next(), it.tf()), (d4, 1))
        self.assertEqual(it.next(), NO_MORE_DOCS)
        self.assertEqual(it.skip_to(100), NO_MORE_DOCS)

        # Save/load không nén (giữ nguyên tombstone + doc_lengths.bin)
        with tempfile.TemporaryDirectory() as tmpdir:
            idx.save_to_disk(tmpdir, compact=False)
            loaded = ViSearchIndex.load_from_disk(tmpdir)
            self.assertEqual(loaded.get_stats()["codec"], codec)
            self.assertEqual(loaded.get_stats()["deleted_docs"], 2)
            self.assertEqual(loaded.get_active_docs(), [d0, d3, d4, d5])
            self.assertEqual(loaded.get_postings("hà", accent_sensitive=True), [d0, d3, d4])
            self.assertEqual(loaded.get_df("hà", accent_sensitive=True), 3)
            self.assertEqual(loaded.get_num_docs(), idx.get_num_docs())
            self.assertAlmostEqual(loaded.get_avg_doc_length(), idx.get_avg_doc_length())
            for d in (d0, d1, d2, d3, d4, d5):
                self.assertEqual(loaded.get_doc_length(d), idx.get_doc_length(d))
            self.assertEqual(loaded.get_positions("phố", d0, accent_sensitive=True), [1])

        # Compact merge xóa sạch tombstone và gom về 1 segment
        idx.merge_segments()
        stats = idx.get_stats()
        self.assertEqual(stats["deleted_docs"], 0)
        self.assertEqual(stats["active_docs"], 4)
        self.assertLessEqual(stats["accent"]["segments"], 1)

        d6 = idx.add_document("hà nội về đêm")
        idx.merge_in_background()
        idx.wait_for_merge()
        self.assertEqual(idx.get_postings("hà", accent_sensitive=True), [d0, d3, d4, d6])

        with tempfile.TemporaryDirectory() as tmpdir:
            idx.save_to_disk(tmpdir, compact=True)
            reloaded = ViSearchIndex.load_from_disk(tmpdir)
            self.assertEqual(reloaded.get_stats()["deleted_docs"], 0)
            self.assertEqual(reloaded.get_stats()["accent"]["segments"], 1)
            self.assertEqual(reloaded.get_active_docs(), [d0, d3, d4, d5, d6])
            self.assertEqual(reloaded.get_doc_length(d6), 4)
            self.assertEqual(reloaded.get_positions("đêm", d6, accent_sensitive=True), [3])

    def test_wand_bm25_api_and_adapter_native_delegation(self) -> None:
        idx = ViSearchIndex(codec="elias_fano", delta_threshold=2)
        self.assertEqual(idx.get_num_docs(), 0)
        self.assertEqual(idx.get_avg_doc_length(), 0.0)
        self.assertEqual(idx.get_doc_length(0), 0)
        self.assertEqual(idx.get_upper_bound("thuế", model="bm25"), 0.0)
        with self.assertRaises(ValueError):
            idx.get_upper_bound("thuế", model="invalid")

        d0 = idx.add_document("thuế giá trị gia tăng")
        d1 = idx.add_document("thuế thuế thuế doanh nghiệp")
        d2 = idx.add_document("luật đất đai việt nam rất dài")

        self.assertEqual(list(idx.doc_lengths), [5, 5, 7])
        self.assertEqual(idx.get_num_docs(), 3)
        self.assertAlmostEqual(idx.get_avg_doc_length(), (5 + 5 + 7) / 3)
        self.assertEqual(idx.get_doc_length(d1), 5)
        self.assertEqual(idx.get_doc_length(99), 0)

        for model in ("bm25", "tfidf"):
            expected_ub = max(
                term_score(
                    model,
                    len(idx.get_positions("thuế", d, accent_sensitive=True)),
                    idx.get_doc_length(d),
                    idx.get_avg_doc_length(),
                    idx.get_num_docs(),
                    idx.get_df("thuế", accent_sensitive=True),
                    k1=1.2,
                    b=0.75,
                )
                for d in (d0, d1)
            )
            self.assertAlmostEqual(
                idx.get_upper_bound("thuế", model=model), expected_ub, places=12
            )

        # Kiểm tra TV1RankedAdapter nhận đúng native stats & UB
        adapter = TV1RankedAdapter(idx)
        self.assertTrue(adapter._use_native_stats)
        self.assertTrue(adapter._has_native_ub)
        self.assertAlmostEqual(
            adapter.get_upper_bound("thuế", model="bm25"),
            idx.get_upper_bound("thuế", model="bm25"),
            places=12,
        )

        # Xóa d1 phải cập nhật num_docs, avgdl và vô hiệu hóa cache UB
        self.assertTrue(idx.delete_document(d1))
        self.assertEqual(idx.get_num_docs(), 2)
        self.assertEqual(idx.get_doc_length(d1), 0)
        self.assertAlmostEqual(idx.get_avg_doc_length(), (5 + 7) / 2)
        expected_after = term_score(
            "bm25", 1, 5, 6.0, 2, 1, k1=1.2, b=0.75
        )
        self.assertAlmostEqual(
            idx.get_upper_bound("thuế", model="bm25"), expected_after, places=12
        )

        # Tương thích ngược khi thiếu doc_lengths.bin
        with tempfile.TemporaryDirectory() as tmpdir:
            idx.save_to_disk(tmpdir, compact=False)
            os.remove(os.path.join(tmpdir, "doc_lengths.bin"))
            rebuilt = ViSearchIndex.load_from_disk(tmpdir)
            self.assertEqual(rebuilt.get_num_docs(), 2)
            self.assertEqual(rebuilt.get_doc_length(d0), 5)
            self.assertEqual(rebuilt.get_doc_length(d2), 7)
            self.assertEqual(rebuilt.get_doc_length(d1), 0)
            self.assertAlmostEqual(rebuilt.get_avg_doc_length(), 6.0)


if __name__ == "__main__":
    unittest.main()