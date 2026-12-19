import unittest
from query_engine.lexer import QuerySyntaxError
from query_engine.mock_index import MockIndex
from query_engine.parser import (
    AndNode,
    NotNode,
    OrNode,
    PhraseNode,
    TermNode,
    parse_boolean_query,
)


class TestDay1ParserAndMockIndex(unittest.TestCase):
    def setUp(self):
        self.index = MockIndex()

    def test_mock_index_accent_and_tombstone(self):
        self.assertEqual(self.index.get_postings("thuế", accent_sensitive=True), [1, 3, 7])
        self.assertEqual(self.index.get_postings("thue", accent_sensitive=False), [1, 3, 7])
        self.index.delete_document(3)
        self.assertEqual(self.index.get_postings("thuế", accent_sensitive=True), [1, 7])
        self.assertNotIn(3, self.index.get_active_docs())

    def test_operator_precedence(self):
        # NOT > AND > OR: thuế OR chính AND phủ => thuế OR (chính AND phủ)
        ast = parse_boolean_query("thuế OR chính AND phủ", self.index)
        self.assertIsInstance(ast, OrNode)
        self.assertIsInstance(ast.children[0], TermNode)
        self.assertIsInstance(ast.children[1], AndNode)

    def test_implicit_and_and_phrase(self):
        ast = parse_boolean_query('NOT (thuế OR "ngân sách nhà nước")', self.index)
        self.assertIsInstance(ast, NotNode)
        self.assertIsInstance(ast.child, OrNode)
        self.assertIsInstance(ast.child.children[1], PhraseNode)
        self.assertEqual(ast.child.children[1].terms, ["ngân", "sách", "nhà", "nước"])

        # Hai từ đứng cạnh nhau tự hiểu là AND
        ast_imp = parse_boolean_query("chính phủ", self.index)
        self.assertIsInstance(ast_imp, AndNode)

    def test_to_dict_json_structure(self):
        ast = parse_boolean_query('thuế AND "ngân sách"', self.index)
        data = ast.to_dict(self.index, accent_sensitive=True)
        self.assertEqual(data["type"], "AND")
        self.assertEqual(data["children"][0]["df"], 3)
        self.assertEqual(data["children"][1]["type"], "PHRASE")

    def test_syntax_errors_caught(self):
        bad_queries = [
            "",
            "   ",
            "thuế AND (",
            "(thuế OR luật))",
            'thuế AND "chưa đóng ngoặc',
            "thuế AND OR luật",
            "()",
            "thuế @ luật",
        ]
        for q in bad_queries:
            with self.subTest(query=q):
                with self.assertRaises(QuerySyntaxError):
                    parse_boolean_query(q, self.index)


if __name__ == "__main__":
    unittest.main()