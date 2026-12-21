"""Offline unit tests for vn_ranker.corpus (no network access required)."""

from __future__ import annotations

import bz2
import io
import tempfile
import unittest
from pathlib import Path

from vn_ranker.corpus import (
    LICENSE_LEGAL,
    LICENSE_WIKI,
    SOURCE_LEGAL,
    SOURCE_WIKI,
    build_corpus,
    clean_wikitext,
    is_legal_wikisource_page,
    iter_corpus,
)
from vn_ranker.normalizer import normalize


def _make_dump_bytes(pages: list[tuple[str, int, bool, str]]) -> bytes:
    parts = ['<mediawiki xmlns="http://www.mediawiki.org/xml/export-0.11/">']
    for title, ns, is_redirect, text in pages:
        esc_title = (
            title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        esc_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        redir = '<redirect title="Other"/>' if is_redirect else ""
        parts.append(
            f"<page><title>{esc_title}</title><ns>{ns}</ns>{redir}"
            f"<revision><text>{esc_text}</text></revision></page>"
        )
    parts.append("</mediawiki>")
    return bz2.compress("".join(parts).encode("utf-8"))


class TestCorpusBuilder(unittest.TestCase):
    def test_clean_wikitext_strips_markup_and_nested_templates(self):
        raw = (
            "<!-- secret -->{{Infobox|a={{nested|b}}|c=1}}\n"
            "{| class='wikitable'\n| cell1 || cell2\n|}\n"
            "== Giới thiệu ==\n"
            "'''Việt Nam''' là [[quốc gia]] ở [[Đông Nam Á|khu vực ĐNA]] "
            "có [https://example.com nguồn tham khảo] và <ref>citation</ref>."
            "[[Tập tin:Flag.png|thumb|Cờ]][[Thể loại:Việt Nam]]"
        )
        cleaned = clean_wikitext(raw)
        self.assertNotIn("Infobox", cleaned)
        self.assertNotIn("nested", cleaned)
        self.assertNotIn("wikitable", cleaned)
        self.assertNotIn("citation", cleaned)
        self.assertNotIn("Flag.png", cleaned)
        self.assertNotIn("Thể loại", cleaned)
        self.assertIn("Giới thiệu", cleaned)
        self.assertIn("Việt Nam là quốc gia ở khu vực ĐNA", cleaned)
        self.assertIn("nguồn tham khảo", cleaned)

    def test_legal_page_classifier(self):
        self.assertTrue(is_legal_wikisource_page("Luật Doanh nghiệp 2020", "Nội dung"))
        self.assertTrue(
            is_legal_wikisource_page(
                "Bộ luật Dân sự nước Cộng hòa xã hội chủ nghĩa Việt Nam", "Nội dung"
            )
        )
        self.assertTrue(
            is_legal_wikisource_page("Văn bản mẫu", "[[Thể loại:Luật pháp Việt Nam]]")
        )
        self.assertFalse(is_legal_wikisource_page("Truyện Kiều", "Trăm năm trong cõi người ta"))

    def test_build_corpus_filters_interleaves_and_preserves_length(self):
        legal_body = (
            "Điều 1. Phạm vi điều chỉnh của văn bản quy phạm pháp luật này quy định "
            "về quyền và nghĩa vụ của cơ quan nhà nước, tổ chức kinh tế và công dân "
            "trong việc thực hiện thuế thu nhập doanh nghiệp và ngân sách nhà nước."
        )
        wiki_body_1 = (
            "Hà Nội là thủ đô của nước Cộng hòa xã hội chủ nghĩa Việt Nam, nằm ở "
            "khu vực đồng bằng sông Hồng và có lịch sử văn hiến hơn một nghìn năm "
            "với nhiều di tích kiến trúc, trường đại học lớn và trung tâm nghiên cứu."
        )
        wiki_body_2 = (
            "Thành phố Hồ Chí Minh là trung tâm kinh tế, tài chính, thương mại và "
            "khoa học công nghệ năng động ở phía Nam Việt Nam với dân số đông đảo "
            "cùng hệ thống cảng biển quốc tế kết nối giao thương toàn cầu."
        )

        legal_bz2 = _make_dump_bytes(
            [
                ("Luật Doanh nghiệp 2020", 0, False, legal_body),
                ("Nghị định redirect", 0, True, "#REDIRECT [[Luật Doanh nghiệp 2020]]"),
                ("Thể loại:Luật", 14, False, legal_body),
                ("Truyện Kiều", 0, False, wiki_body_1),
                ("Luật ngắn", 0, False, "Quá ngắn."),
            ]
        )
        wiki_bz2 = _make_dump_bytes(
            [
                ("Hà Nội", 0, False, wiki_body_1),
                ("Hà Nội (định hướng)", 0, False, wiki_body_1),
                ("Hà Nội", 0, False, wiki_body_1),  # duplicate title
                ("Bản sao Hà Nội", 0, False, wiki_body_1),  # duplicate text hash
                ("Thành phố Hồ Chí Minh", 0, False, wiki_body_2),
                ("Redirect wiki", 0, False, "#đổi [[Hà Nội]]"),
                ("Stub", 0, False, "Trang sơ khai ngắn."),
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            legal_path = tmp_path / "legal.xml.bz2"
            wiki_path = tmp_path / "wiki.xml.bz2"
            legal_path.write_bytes(legal_bz2)
            wiki_path.write_bytes(wiki_bz2)

            out_dir = tmp_path / "out"
            summary = build_corpus(
                output_dir=out_dir,
                target=10,
                max_legal=5,
                min_chars=80,
                min_tokens=15,
                local_viwikisource=legal_path,
                local_viwiki=wiki_path,
            )

            self.assertEqual(summary["total"], 3)
            self.assertEqual(summary["sources"][SOURCE_LEGAL], 1)
            self.assertEqual(summary["sources"][SOURCE_WIKI], 2)

            docs_1k = list(iter_corpus(out_dir / "corpus_1k.jsonl"))
            docs_10k = list(iter_corpus(out_dir / "corpus_10k.jsonl"))
            docs_100k = list(iter_corpus(out_dir / "corpus_100k.jsonl.gz"))
            self.assertEqual(docs_1k, docs_10k)
            self.assertEqual(docs_1k, docs_100k)
            self.assertEqual([d["doc_id"] for d in docs_1k], [0, 1, 2])

            for d in docs_1k:
                self.assertEqual(
                    set(d.keys()), {"doc_id", "title", "source", "license", "length", "text"}
                )
                self.assertEqual(d["length"], len(normalize(d["text"], accent_sensitive=True)))
                if d["source"] == SOURCE_LEGAL:
                    self.assertEqual(d["license"], LICENSE_LEGAL)
                else:
                    self.assertEqual(d["license"], LICENSE_WIKI)


if __name__ == "__main__":
    unittest.main()
