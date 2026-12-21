"""Unit tests for Vietnamese normalization (F1) and TV2 query_engine integration."""

from __future__ import annotations

import unicodedata
import unittest

from query_engine.evaluator import evaluate_ast
from query_engine.optimizer import optimize_ast
from query_engine.parser import parse_boolean_query
from vn_ranker.mock_ranked_index import MockRankedIndex
from vn_ranker.normalizer import (
    normalize,
    normalize_vietnamese_tones,
    strip_vietnamese_accents,
    tokenize_with_spans,
)


class TestVietnameseNormalizer(unittest.TestCase):
    def test_nfc_and_nfd_equivalence(self):
        nfc_text = unicodedata.normalize("NFC", "Nghị định về thuế thu nhập doanh nghiệp")
        nfd_text = unicodedata.normalize("NFD", nfc_text)
        self.assertEqual(normalize(nfc_text, True), normalize(nfd_text, True))
        self.assertEqual(normalize(nfc_text, False), normalize(nfd_text, False))

    def test_old_to_new_tone_normalization(self):
        cases = {
            "hoà": "hòa",
            "hoá": "hóa",
            "hoả": "hỏa",
            "hoã": "hõa",
            "hoạ": "họa",
            "toà": "tòa",
            "khoẻ": "khỏe",
            "xoè": "xòe",
            "thuý": "thúy",
            "thuỷ": "thủy",
            "uỷ": "ủy",
            "tuỳ": "tùy",
            "luỹ": "lũy",
            "qúy": "quý",
            "qủa": "quả",
            "gìa": "già",
            "gì": "gì",
            "giải": "giải",
            "giường": "giường",
            "giỏi": "giỏi",
            "người": "người",
            "thuở": "thuở",
            "tuýp": "tuýp",
            "nghiệp": "nghiệp",
            "quyền": "quyền",
            "quốc": "quốc",
            "covid-19": "covid-19",
            "2026": "2026",
            "café": "café",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_vietnamese_tones(raw), expected)

    def test_idempotence(self):
        sample = "Toà án nhân dân xử vụ hoà giải tại uỷ ban với chi phí thuỷ lợi."
        first = normalize(sample, accent_sensitive=True)
        second = normalize(" ".join(first), accent_sensitive=True)
        self.assertEqual(first, second)

    def test_accent_stripping_handles_d_stroke(self):
        self.assertEqual(
            strip_vietnamese_accents("Đường lối đối ngoại đại đoàn kết"),
            "Duong loi doi ngoai dai doan ket",
        )
        self.assertEqual(
            normalize("Nghị định về thuế", accent_sensitive=False),
            ["nghi", "dinh", "ve", "thue"],
        )

    def test_syllable_split_and_no_stopword_removal(self):
        # Must keep stopwords and split hyphens/underscores to align with TV2 parser & phrases.
        self.assertEqual(
            normalize("Ngân sách nhà nước và COVID-19_test!", accent_sensitive=True),
            ["ngân", "sách", "nhà", "nước", "và", "covid", "19", "test"],
        )

    def test_tokenize_with_spans_exact_alignment(self):
        raw = unicodedata.normalize("NFD", "Hoà bình, Độc lập & Tự do (2026)!")
        nfc = unicodedata.normalize("NFC", raw)
        spans = tokenize_with_spans(raw, accent_sensitive=True)
        self.assertEqual(
            [(tok, nfc[s:e]) for tok, s, e in spans],
            [
                ("hòa", "Hoà"),
                ("bình", "bình"),
                ("độc", "Độc"),
                ("lập", "lập"),
                ("tự", "Tự"),
                ("do", "do"),
                ("2026", "2026"),
            ],
        )

    def test_integration_with_tv2_query_engine(self):
        idx = MockRankedIndex(
            {
                0: "Uỷ ban nhân dân ban hành quyết định về thuỷ lợi và hoà giải.",
                1: "Bộ Tài chính hướng dẫn ngân sách nhà nước và thuế.",
                2: "Luật đầu tư công và cải cách hành chính.",
            }
        )
        ast_raw = parse_boolean_query('ủy ban AND "hòa giải" AND NOT thuế', idx, True)
        ast_opt = optimize_ast(ast_raw, idx, True)
        self.assertEqual(evaluate_ast(ast_opt, idx, True), [0])

        ast_noacc = parse_boolean_query("ngan sach nha nuoc", idx, False)
        self.assertEqual(evaluate_ast(optimize_ast(ast_noacc, idx, False), idx, False), [1])

        idx.delete_document(0)
        self.assertEqual(evaluate_ast(ast_opt, idx, True), [])


if __name__ == "__main__":
    unittest.main()
