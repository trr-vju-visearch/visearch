"""Integration tests verifying TV2 query_engine compatibility with TV3 vn_ranker."""

from __future__ import annotations

import math
import unittest

from query_engine.evaluator import evaluate_ast
from query_engine.optimizer import optimize_ast
from query_engine.parser import parse_boolean_query
from vn_ranker.compact_index import CompactRankedIndex
from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.normalizer import normalize
from vn_ranker.scoring import bm25_term_score
from vn_ranker.snippet import generate_snippet


class TestIntegrationTV2TV3(unittest.TestCase):
    def setUp(self) -> None:
        self.docs: dict[int, str] = {
            0: "Hòa bình ổn định và hợp tác phát triển kinh tế khu vực.",
            1: "Nghị định quy định luật thuế thu nhập doanh nghiệp nhà nước.",
            2: "Bộ Tài chính hướng dẫn thuế giá trị gia tăng và ngân sách.",
            3: "Cộng hòa xã hội chủ nghĩa Việt Nam với thủ đô Hà Nội.",
            4: "Thuế thu nhập cá nhân và chính sách miễn giảm <script>alert(1)</script>.",
        }
        self.mock = MockRankedIndex(self.docs)
        self.compact = CompactRankedIndex.from_documents(
            ((doc_id, f"doc-{doc_id}", self.docs[doc_id]) for doc_id in sorted(self.docs)),
            build_noacc=True,
        )

    def _run_bool(self, query: str, index, accent_sensitive: bool = True) -> list[int]:
        ast_raw = parse_boolean_query(query, index, accent_sensitive=accent_sensitive)
        ast_opt = optimize_ast(ast_raw, index, accent_sensitive=accent_sensitive)
        return evaluate_ast(ast_opt, index, accent_sensitive=accent_sensitive)

    def test_tone_style_and_accent_insensitive_with_mock_index(self):
        # Old-style tone "hoà" must match new-style "hòa" in doc 0.
        self.assertEqual(self._run_bool("hoà bình", self.mock, accent_sensitive=True), [0])
        self.assertEqual(
            self._run_bool("thue thu nhap", self.mock, accent_sensitive=False),
            [1, 4],
        )

    def test_phrase_boolean_demorgan_and_tombstone_with_mock_index(self):
        self.assertEqual(self._run_bool('"thuế thu nhập"', self.mock), [1, 4])
        self.assertEqual(
            self._run_bool('NOT ("hòa bình" OR "thuế thu nhập")', self.mock),
            [2, 3],
        )
        # Soft-delete doc 4 and verify both phrase and NOT respect tombstone.
        self.mock.delete_document(4)
        self.assertEqual(self._run_bool('"thuế thu nhập"', self.mock), [1])
        self.assertEqual(self._run_bool("NOT thuế", self.mock), [0, 3])

    def test_boolean_parity_between_compact_and_mock_index(self):
        queries = [
            ("thuế AND nhà", True),
            ("thuế OR bình", True),
            ("NOT (thuế OR bình)", True),
            ("thue AND doanh", False),
            ("viet AND nam", False),
        ]
        for q, acc in queries:
            with self.subTest(query=q, accent=acc):
                self.assertEqual(
                    self._run_bool(q, self.compact, accent_sensitive=acc),
                    self._run_bool(q, self.mock, accent_sensitive=acc),
                )
        # Documented architectural constraint: CompactRankedIndex is non-positional.
        self.assertEqual(self.compact.get_positions("thuế", 1, accent_sensitive=True), [])

    def test_end_to_end_boolean_bm25_and_snippet_with_fuzzy_and_xss(self):
        query = 'thuế AND NOT "ngân sách"'
        matched_ids = self._run_bool(query, self.mock, accent_sensitive=True)
        self.assertEqual(matched_ids, [1, 4])

        # Hybrid step: score Boolean-filtered docs with BM25 and extract XSS-safe snippet.
        score_terms = normalize("thuế thu nhập", accent_sensitive=True)
        n_docs = self.mock.get_num_docs()
        avgdl = self.mock.get_avg_doc_length()

        scored: list[tuple[float, int]] = []
        for doc_id in matched_ids:
            parts: list[float] = []
            dlen = self.mock.get_doc_length(doc_id)
            for term in score_terms:
                df = self.mock.get_df(term, accent_sensitive=True)
                tf = sum(1 for tok in self.mock.normalize(self.docs[doc_id], True) if tok == term)
                parts.append(bm25_term_score(tf, dlen, avgdl, n_docs, df))
            scored.append((math.fsum(parts), doc_id))

        scored.sort(key=lambda item: (-item[0], item[1]))
        self.assertEqual({d for _, d in scored}, {1, 4})

        # Simulated BK-Tree fuzzy correction term "doanh" / "nghiệp" highlighted safely.
        snippet_4 = generate_snippet(
            self.docs[4],
            query_terms=["thuế"],
            accent_sensitive=True,
            fuzzy_terms={"chính", "sách"},
        )
        self.assertIn("<mark>Thuế</mark>", snippet_4)
        self.assertIn("<mark>chính</mark>", snippet_4)
        self.assertIn("<mark>sách</mark>", snippet_4)
        self.assertNotIn("<script>", snippet_4)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", snippet_4)


if __name__ == "__main__":
    unittest.main()
