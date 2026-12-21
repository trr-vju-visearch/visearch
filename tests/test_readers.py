"""Unit tests for TXT, DOCX (including tables), and PDF readers (F1)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from vn_ranker.readers import read_document


class TestDocumentReaders(unittest.TestCase):
    def test_read_txt_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.txt"
            content = "Nghị định về thuế giá trị gia tăng năm 2026."
            p.write_text(content, encoding="utf-8")
            self.assertEqual(read_document(p), content)

    def test_read_docx_paragraphs_and_tables(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.docx"
            doc = Document()
            doc.add_paragraph("Điều 1. Phạm vi điều chỉnh của văn bản pháp luật.")
            table = doc.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Cơ quan ban hành"
            table.cell(0, 1).text = "Chính phủ"
            doc.save(str(p))

            extracted = read_document(p)
            self.assertIn("Phạm vi điều chỉnh", extracted)
            self.assertIn("Cơ quan ban hành", extracted)
            self.assertIn("Chính phủ", extracted)

    def test_read_pdf_pymupdf(self):
        import pymupdf

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            # Built-in Base14 fonts render ASCII reliably across environments; also verify extraction.
            page.insert_text((72, 72), "ViSearch PDF test document 2026 - inverted index")
            doc.save(str(p))
            doc.close()

            extracted = read_document(p)
            self.assertIn("ViSearch PDF test document 2026", extracted)

    def test_unsupported_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "data.csv"
            bad.write_text("a,b\n1,2", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_document(bad)
            with self.assertRaises(FileNotFoundError):
                read_document(Path(tmp) / "nonexistent.txt")


if __name__ == "__main__":
    unittest.main()
