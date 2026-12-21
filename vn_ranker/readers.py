"""Document readers for TXT, PDF (PyMuPDF), and DOCX (python-docx) — F1."""

from __future__ import annotations

import unicodedata
from pathlib import Path


def read_txt(path: str | Path) -> str:
    """Read a plain text file as NFC-normalized UTF-8 (with cp1258/latin-1 fallback)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp: {p}")
    for encoding in ("utf-8-sig", "cp1258", "latin-1"):
        try:
            return unicodedata.normalize("NFC", p.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    return unicodedata.normalize("NFC", p.read_text(encoding="utf-8", errors="replace"))


def read_pdf(path: str | Path) -> str:
    """Extract text from a PDF file using PyMuPDF."""
    import pymupdf

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp: {p}")
    with pymupdf.open(p) as doc:
        pages = [page.get_text("text") for page in doc]
    return unicodedata.normalize("NFC", "\n".join(pages))


def read_docx(path: str | Path) -> str:
    """Extract paragraphs and table cells from a DOCX file using python-docx."""
    from docx import Document

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp: {p}")
    doc = Document(str(p))
    parts: list[str] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)

    for table in doc.tables:
        for row in table.rows:
            seen_cells: set[int] = set()
            row_texts: list[str] = []
            for cell in row.cells:
                # Avoid duplicating horizontally merged cells sharing the same XML element.
                cell_id = id(cell._tc)
                if cell_id in seen_cells:
                    continue
                seen_cells.add(cell_id)
                text = " ".join(
                    line.strip() for line in cell.text.splitlines() if line.strip()
                )
                if text:
                    row_texts.append(text)
            if row_texts:
                parts.append(" | ".join(row_texts))

    return unicodedata.normalize("NFC", "\n".join(parts))


def read_document(path: str | Path) -> str:
    """Dispatch document extraction by extension (.txt, .pdf, .docx)."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".txt":
        return read_txt(p)
    if suffix == ".pdf":
        return read_pdf(p)
    if suffix == ".docx":
        return read_docx(p)
    raise ValueError(
        f"Định dạng tệp không được hỗ trợ: '{suffix}'. Chỉ hỗ trợ .txt, .pdf, .docx."
    )
