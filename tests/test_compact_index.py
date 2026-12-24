"""Parity & correctness tests for CompactRankedIndex and C++17 WAND (N2, F3, F5)."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from tests.test_wand_1000 import (
    COMMON_TERMS,
    DOMAIN_TERMS,
    OOV_TERMS,
    build_1000_doc_corpus,
)
from vn_ranker.compact_index import CompactRankedIndex
from vn_ranker.normalizer import normalize
from vn_ranker.wand import WandStats, _wand_cpp, exhaustive_search, wand_search


def _compact_from_mock(mock) -> CompactRankedIndex:
    docs = ((doc_id, f"doc-{doc_id}", mock.docs[doc_id]) for doc_id in sorted(mock.docs))
    idx = CompactRankedIndex.from_documents(docs, build_noacc=True)
    for ts_id in sorted(mock.tombstones):
        idx.delete_document(ts_id)
    return idx


class TestCompactIndexAndCppWand(unittest.TestCase):
    def test_1000_queries_cpp_and_python_match_exhaustive(self):
        self.assertIsNotNone(_wand_cpp, "C++ extension _wand_cpp should be compiled and importable")
        mock = build_1000_doc_corpus(seed=2026)
        compact = _compact_from_mock(mock)

        rng = random.Random(202603)
        vocab_pool = COMMON_TERMS + DOMAIN_TERMS + OOV_TERMS

        for q_idx in range(1, 1001):
            model = "bm25" if q_idx <= 750 else "tfidf"
            accent = (q_idx % 4) != 0
            k = rng.choice([5, 10, 20])
            q_len = rng.randint(1, 6)
            query_terms: list[str] = []
            for _ in range(q_len):
                query_terms.extend(
                    normalize(rng.choice(vocab_pool), accent_sensitive=accent)
                )

            stats_cpp = WandStats()
            stats_py = WandStats()
            res_cpp = wand_search(
                query_terms, compact, k=k, model=model, accent_sensitive=accent, stats=stats_cpp, use_cpp=True
            )
            res_py = wand_search(
                query_terms, compact, k=k, model=model, accent_sensitive=accent, stats=stats_py, use_cpp=False
            )
            exp = exhaustive_search(
                query_terms, compact, k=k, model=model, accent_sensitive=accent
            )

            self.assertEqual(res_cpp, exp, f"C++ mismatch at query #{q_idx}: {query_terms}")
            self.assertEqual(res_py, exp, f"Python compact mismatch at query #{q_idx}: {query_terms}")
            self.assertEqual(stats_cpp.docs_scored, stats_py.docs_scored)
            self.assertEqual(stats_cpp.candidate_postings_total, stats_py.candidate_postings_total)

    def test_save_and_load_roundtrip(self):
        idx = CompactRankedIndex.from_documents(
            [
                (0, "Luật", "Thuế thu nhập doanh nghiệp và ngân sách nhà nước"),
                (1, "Wiki", "Hà Nội là thủ đô của Việt Nam"),
            ],
            build_noacc=True,
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "idx.pkl"
            idx.save(cache_path)
            loaded = CompactRankedIndex.load(cache_path)
            self.assertEqual(loaded.get_num_docs(), 2)
            self.assertEqual(
                wand_search(["thuế", "nhà", "nước"], loaded, k=5, use_cpp=True),
                wand_search(["thuế", "nhà", "nước"], idx, k=5, use_cpp=False),
            )

    def test_real_corpus_1k_if_present(self):
        corpus_1k = Path("data/corpus_1k.jsonl")
        if not corpus_1k.exists():
            self.skipTest("data/corpus_1k.jsonl not present")
        idx = CompactRankedIndex.from_jsonl(corpus_1k, build_noacc=True, progress_every=0)
        self.assertEqual(idx.get_num_docs(), 1000)
        queries = [
            ("bộ luật dân sự việt nam", True),
            ("tiếng việt ngôn ngữ", True),
            ("cong hoa xa hoi chu nghia", False),
            ("thuế thu nhập doanh nghiệp", True),
        ]
        for q, acc in queries:
            terms = normalize(q, accent_sensitive=acc)
            self.assertEqual(
                wand_search(terms, idx, k=10, model="bm25", accent_sensitive=acc, use_cpp=True),
                exhaustive_search(terms, idx, k=10, model="bm25", accent_sensitive=acc),
            )
            self.assertEqual(
                wand_search(terms, idx, k=10, model="tfidf", accent_sensitive=acc, use_cpp=True),
                exhaustive_search(terms, idx, k=10, model="tfidf", accent_sensitive=acc),
            )


if __name__ == "__main__":
    unittest.main()
