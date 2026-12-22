import random
import unittest
from query_engine.bk_tree import BKTree, levenshtein_distance
from query_engine.mock_index import MockIndex
from query_engine.parser import AndNode, TermNode, parse_boolean_query
from query_engine.service import BooleanQueryService


class TestStage3BKTreeAndService(unittest.TestCase):
    def setUp(self):
        self.index = MockIndex()
        self.service = BooleanQueryService(self.index, eager_build_bktree=True)

    def test_levenshtein_properties(self):
        self.assertEqual(levenshtein_distance("", ""), 0)
        self.assertEqual(levenshtein_distance("thuế", "thuế"), 0)
        self.assertEqual(levenshtein_distance("thuế", "thuếe"), 1)
        self.assertEqual(levenshtein_distance("chính", "chinh"), 1)
        # Tính đối xứng và bất đẳng thức tam giác
        a, b, c = "nghi", "nghị", "nghĩa"
        self.assertEqual(levenshtein_distance(a, b), levenshtein_distance(b, a))
        self.assertLessEqual(
            levenshtein_distance(a, c),
            levenshtein_distance(a, b) + levenshtein_distance(b, c),
        )

    def test_bktree_matches_bruteforce_100_percent(self):
        rng = random.Random(2026)
        alphabet = "abcdeghiklmnopqrstuvxy"
        vocab = set(self.index.get_vocabulary(accent_sensitive=True))
        while len(vocab) < 250:
            w = "".join(rng.choice(alphabet) for _ in range(rng.randint(3, 8)))
            vocab.add(w)
        vocab_list = sorted(vocab)

        tree = BKTree(min_df=1, min_word_len=2)
        for idx, word in enumerate(vocab_list, start=1):
            tree.insert(word, df=(idx % 10) + 1)

        total_visited = 0
        total_possible = 0
        sample_queries = vocab_list[:60] + ["thuếe", "chínhh", "ngânx", "doanhh", "luậtt"]

        for q in sample_queries:
            for max_d in (0, 1, 2):
                res, stats = tree.search(q, max_dist=max_d)
                actual_words = {w for w, _, _ in res}
                expected_words = {
                    w for w in vocab_list if levenshtein_distance(q, w) <= max_d
                }
                self.assertEqual(
                    actual_words,
                    expected_words,
                    f"Sai khớp BK-Tree tại query={q!r}, max_dist={max_d}",
                )
                if max_d == 1:
                    total_visited += stats["nodes_visited"]
                    total_possible += stats["total_nodes"]

        # Xác nhận BK-Tree thực sự cắt tỉa được nhánh ở d=1
        self.assertLess(total_visited, total_possible)

    def test_bktree_min_df_filter(self):
        tree = BKTree(min_df=3, min_word_len=2)
        self.assertFalse(tree.insert("hiem", df=1))
        self.assertFalse(tree.insert("vua", df=2))
        self.assertTrue(tree.insert("phobien", df=5))
        self.assertEqual(tree.size, 1)

    def test_service_fuzzy_correction_and_ast(self):
        # Gõ nhầm "thuếe" (thiếu/thừa 1 ký tự so với "thuế")
        resp = self.service.search('thuếe AND "ngân sách"', accent_sensitive=True)
        self.assertEqual(resp["status"], "ok")
        self.assertIsNone(resp["error"])
        self.assertIn("thuếe", resp["spell_corrections"])
        self.assertIn("thuế", resp["spell_corrections"]["thuếe"])
        self.assertIn("thuế", resp["fuzzy_terms"])
        self.assertEqual(resp["doc_ids"], [3])
        self.assertEqual(resp["total_hits"], 1)
        self.assertIsNotNone(resp["ast_raw"])
        self.assertIsNotNone(resp["ast_optimized"])
        self.assertGreaterEqual(resp["metrics"]["total_ms"], 0.0)

    def test_service_syntax_error_graceful(self):
        resp = self.service.search("thuế AND (", accent_sensitive=True)
        self.assertEqual(resp["status"], "error")
        self.assertIsNotNone(resp["error"])
        self.assertEqual(resp["doc_ids"], [])
        self.assertEqual(resp["total_hits"], 0)
        self.assertIsNone(resp["ast_raw"])

    def test_lowercase_not_treated_as_term(self):
        ast = parse_boolean_query("not nhạc", self.index)
        self.assertIsInstance(ast, AndNode)
        self.assertIsInstance(ast.children[0], TermNode)
        self.assertEqual(ast.children[0].term, "not")

    def test_suggest_for_free_query_helper(self):
        corr, fuzzy_terms, elapsed = self.service.suggest_for_free_query(
            "thuếe doanhh", accent_sensitive=True
        )
        self.assertIn("thuếe", corr)
        self.assertIn("thuế", fuzzy_terms)
        self.assertGreaterEqual(elapsed, 0.0)


if __name__ == "__main__":
    unittest.main()