"""N2 Acceptance Test: 1,000 queries verifying WAND == exhaustive ranking 100%."""

from __future__ import annotations

import random
import time
import unittest

from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.scoring import bm25_idf, bm25_term_score, tfidf_term_score
from vn_ranker.wand import WandStats, exhaustive_search, wand_search

COMMON_TERMS = ["và", "của", "là", "có", "trong", "được", "cho", "về"]
DOMAIN_TERMS = [
    "thuế",
    "ngân",
    "sách",
    "nhà",
    "nước",
    "chính",
    "phủ",
    "nghị",
    "định",
    "thông",
    "tư",
    "luật",
    "doanh",
    "nghiệp",
    "tài",
    "hành",
    "quyết",
    "giá",
    "trị",
    "gia",
    "tăng",
    "hòa",
    "giải",
    "thủy",
    "lợi",
    "ủy",
    "ban",
    "đào",
    "tạo",
    "đại",
    "học",
    "toán",
    "rời",
    "rạc",
    "chỉ",
    "mục",
    "ngược",
    "tìm",
    "kiếm",
    "văn",
    "bản",
    "tiếng",
    "việt",
    "xếp",
    "hạng",
    "nén",
    "dữ",
    "liệu",
    "kiểm",
    "thử",
    "tối",
    "ưu",
    "bộ",
    "công",
    "thương",
    "giáo",
    "dục",
    "y",
    "tế",
    "giao",
    "thông",
    "nông",
    "môi",
    "trường",
    "biến",
    "đổi",
    "khí",
    "hậu",
    "năng",
    "lượng",
    "tái",
    "điện",
    "tử",
    "phần",
    "mềm",
    "bảo",
    "mật",
    "mạng",
]
OOV_TERMS = ["khongtontai1", "zyxwvut", "từlạ99"]


def build_1000_doc_corpus(seed: int = 2026) -> MockRankedIndex:
    """Create 1,000 Vietnamese synthetic docs (with df > N/2 terms and tombstones)."""
    rng = random.Random(seed)
    n_docs = 1000
    zipf_weights = [1.0 / (i + 1) for i in range(len(DOMAIN_TERMS))]

    docs: dict[int, str] = {}
    for doc_id in range(n_docs):
        length = rng.randint(15, 120)
        tokens: list[str] = []
        # Ensure high-frequency common terms have df > N/2.
        for ct in COMMON_TERMS:
            if rng.random() < 0.72:
                tokens.extend([ct] * rng.randint(1, 3))
        remaining = max(5, length - len(tokens))
        tokens.extend(rng.choices(DOMAIN_TERMS, weights=zipf_weights, k=remaining))
        rng.shuffle(tokens)
        docs[doc_id] = " ".join(tokens)

    index = MockRankedIndex(docs)
    # Soft-delete 30 docs to test tombstone skipping during WAND skip_to & upper bounds.
    for deleted_id in rng.sample(range(n_docs), 30):
        index.delete_document(deleted_id)
    return index


def run_1000_wand_tests() -> tuple[int, float, float]:
    index = build_1000_doc_corpus(seed=2026)
    rng = random.Random(202603)
    vocab_pool = COMMON_TERMS + DOMAIN_TERMS + OOV_TERMS

    total_queries = 1000
    total_docs_scored = 0
    total_candidate_postings = 0

    t0 = time.perf_counter()
    for idx in range(1, total_queries + 1):
        model = "bm25" if idx <= 750 else "tfidf"
        accent_sensitive = (idx % 4) != 0
        k = rng.choice([5, 10, 20])
        q_len = rng.randint(1, 6)
        raw_terms = [rng.choice(vocab_pool) for _ in range(q_len)]
        query_terms: list[str] = []
        for rt in raw_terms:
            query_terms.extend(index.normalize(rt, accent_sensitive=accent_sensitive))

        stats = WandStats()
        actual = wand_search(
            query_terms,
            index,
            k=k,
            model=model,
            accent_sensitive=accent_sensitive,
            stats=stats,
        )
        expected = exhaustive_search(
            query_terms,
            index,
            k=k,
            model=model,
            accent_sensitive=accent_sensitive,
        )
        assert actual == expected, (
            f"SAI KHỚP tại truy vấn #{idx} (model={model}, accent={accent_sensitive}, k={k})\n"
            f"  query   ={query_terms}\n"
            f"  actual  ={actual}\n"
            f"  expected={expected}"
        )
        total_docs_scored += stats.docs_scored
        total_candidate_postings += stats.candidate_postings_total

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    pruned_pct = (
        (1.0 - total_docs_scored / total_candidate_postings) * 100.0
        if total_candidate_postings > 0
        else 0.0
    )
    print(
        f"[PASS] Khớp 100% ({total_queries}/{total_queries}) truy vấn WAND vs vét cạn "
        f"trong {elapsed_ms:.1f} ms | Đã chấm {total_docs_scored:,}/{total_candidate_postings:,} "
        f"postings (cắt tỉa {pruned_pct:.1f}%)."
    )
    return total_queries, elapsed_ms, pruned_pct


class TestWandRanking(unittest.TestCase):
    def test_positive_idf_when_df_exceeds_half_n(self):
        # Lucene BM25 IDF must stay > 0 even when df > N/2 so U_t >= 0 holds for WAND.
        self.assertGreater(bm25_idf(1000, 900), 0.0)
        self.assertGreater(bm25_idf(1000, 1000), 0.0)
        self.assertGreater(bm25_term_score(2, 50, 50.0, 1000, 950), 0.0)
        self.assertGreater(tfidf_term_score(2, 1000, 950), 0.0)

    def test_deterministic_tie_breaking_smaller_doc_id_wins(self):
        docs = {i: "thuế ngân sách nhà nước" for i in range(15)}
        index = MockRankedIndex(docs)
        res = wand_search(["thuế", "ngân"], index, k=5, model="bm25")
        exp = exhaustive_search(["thuế", "ngân"], index, k=5, model="bm25")
        self.assertEqual(res, exp)
        self.assertEqual([d.doc_id for d in res], [0, 1, 2, 3, 4])

    def test_edge_cases(self):
        index = MockRankedIndex({0: "thuế thu nhập doanh nghiệp"})
        self.assertEqual(wand_search([], index, k=10), [])
        self.assertEqual(wand_search(["thuế"], index, k=0), [])
        self.assertEqual(wand_search(["khongtontai"], index, k=10), [])
        self.assertEqual(wand_search({"thuế": 1.0, "thu": 0.5}, index, k=5), exhaustive_search({"thuế": 1.0, "thu": 0.5}, index, k=5))

    def test_1000_queries_wand_matches_exhaustive(self):
        total, _, _ = run_1000_wand_tests()
        self.assertEqual(total, 1000)


if __name__ == "__main__":
    run_1000_wand_tests()
