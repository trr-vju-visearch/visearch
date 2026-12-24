"""Unit tests for sliding-window snippet extraction & XSS-safe highlighting (F3)."""

from __future__ import annotations

import unittest

from vn_ranker.snippet import generate_snippet


class TestSnippetGeneration(unittest.TestCase):
    def test_selects_highest_density_window_within_bounds(self):
        filler = "Đây là đoạn văn bản giới thiệu chung không chứa thông tin quan trọng nào. " * 8
        hot = "Nghị định về thuế thu nhập doanh nghiệp và ngân sách nhà nước năm 2026 rất quan trọng."
        doc = filler + hot + " " + filler

        snippet = generate_snippet(
            doc, ["thuế", "ngân", "sách"], accent_sensitive=True, window_chars=250
        )
        self.assertIn("<mark>thuế</mark>", snippet)
        self.assertIn("<mark>ngân</mark>", snippet)
        self.assertIn("<mark>sách</mark>", snippet)
        # Check visible length (stripping <mark> tags and ellipsis) stays reasonable.
        plain = snippet.replace("<mark>", "").replace("</mark>", "").strip(".")
        self.assertGreaterEqual(len(plain), 180)
        self.assertLessEqual(len(plain), 305)

    def test_accentless_and_tone_style_highlighting(self):
        doc = "Chính phủ thúc đẩy hoà giải cơ sở và phát triển thuỷ lợi bền vững."
        s_tone = generate_snippet(doc, ["hòa", "thủy"], accent_sensitive=True)
        self.assertIn("<mark>hoà</mark>", s_tone)
        self.assertIn("<mark>thuỷ</mark>", s_tone)

        s_noacc = generate_snippet(doc, ["chinh", "phu", "thuy"], accent_sensitive=False)
        self.assertIn("<mark>Chính</mark>", s_noacc)
        self.assertIn("<mark>phủ</mark>", s_noacc)
        self.assertIn("<mark>thuỷ</mark>", s_noacc)

    def test_fuzzy_term_highlighting(self):
        doc = "Văn bản hướng dẫn thực hiện nghị định mới của Chính phủ."
        snippet = generate_snippet(
            doc,
            ["nghi"],
            accent_sensitive=True,
            fuzzy_terms={"nghị", "định"},
        )
        self.assertIn("<mark>nghị</mark>", snippet)
        self.assertIn("<mark>định</mark>", snippet)

    def test_xss_escape(self):
        doc = "<script>alert('xss')</script> thuế thu nhập <b>doanh nghiệp</b>"
        snippet = generate_snippet(doc, ["thuế"], accent_sensitive=True)
        self.assertNotIn("<script>", snippet)
        self.assertIn("&lt;script&gt;", snippet)
        self.assertIn("<mark>thuế</mark>", snippet)

    def test_no_hit_fallback_and_empty(self):
        self.assertEqual(generate_snippet("", ["thuế"]), "")
        long_doc = "Văn bản pháp luật về giao thông đường bộ Việt Nam. " * 15
        snippet = generate_snippet(long_doc, ["khongtontai"], window_chars=220)
        self.assertNotIn("<mark>", snippet)
        self.assertTrue(snippet.endswith("..."))


if __name__ == "__main__":
    unittest.main()
