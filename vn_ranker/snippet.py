"""Sliding-window snippet extraction with XSS-safe <mark> highlighting (F3)."""

from __future__ import annotations

import html
import unicodedata
from collections import Counter

from .normalizer import normalize, tokenize_with_spans


def _snap_left(text: str, pos: int, limit: int = 0) -> int:
    """Snap window start left to a word boundary (or stay at 0)."""
    if pos <= limit:
        return limit
    while pos > limit and not text[pos - 1].isspace():
        pos -= 1
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def _snap_right(text: str, pos: int, limit: int | None = None) -> int:
    """Snap window end right/left to a word boundary without exceeding limit."""
    n = len(text) if limit is None else min(limit, len(text))
    if pos >= n:
        return n
    orig = pos
    while pos > 0 and pos < n and not text[pos].isspace():
        pos -= 1
    return orig if pos == 0 else pos


def generate_snippet(
    text: str,
    query_terms: list[str],
    accent_sensitive: bool = True,
    fuzzy_terms: set[str] | None = None,
    window_chars: int = 250,
    min_window: int = 200,
    max_window: int = 300,
) -> str:
    """Select the highest-density 200–300 char window and wrap matches in <mark>...</mark>.

    Supports accented, accentless, old/new tone style, and fuzzy-expanded terms.
    All source text is HTML-escaped to prevent XSS.
    """
    nfc_text = unicodedata.normalize("NFC", text).strip()
    if not nfc_text:
        return ""

    win_len = max(min_window, min(max_window, window_chars))

    target_terms: set[str] = set()
    for term in query_terms:
        target_terms.update(normalize(term, accent_sensitive=accent_sensitive))
    if fuzzy_terms:
        for term in fuzzy_terms:
            target_terms.update(normalize(term, accent_sensitive=accent_sensitive))

    spans = tokenize_with_spans(nfc_text, accent_sensitive=accent_sensitive)
    hits = [(tok, s, e) for tok, s, e in spans if tok in target_terms]

    if not hits:
        if len(nfc_text) <= win_len:
            return html.escape(nfc_text)
        end = _snap_right(nfc_text, win_len, len(nfc_text))
        return html.escape(nfc_text[:end].rstrip()) + "..."

    # Two-pointer sliding window over match hits to find highest density & diversity.
    counts: Counter[str] = Counter()
    left = 0
    best_score = (-1, -1, 0)
    best_span = (hits[0][1], hits[0][2])

    for right, (tok, r_start, r_end) in enumerate(hits):
        counts[tok] += 1
        while left < right and r_end - hits[left][1] > win_len:
            l_tok = hits[left][0]
            counts[l_tok] -= 1
            if counts[l_tok] == 0:
                del counts[l_tok]
            left += 1
        score = (len(counts), right - left + 1, -hits[left][1])
        if score > best_score:
            best_score = score
            best_span = (hits[left][1], r_end)

    # Expand winning span symmetrically to approximately win_len characters.
    span_len = best_span[1] - best_span[0]
    pad = max(0, (win_len - span_len) // 2)
    win_start = max(0, best_span[0] - pad)
    win_end = min(len(nfc_text), best_span[1] + pad)

    # Re-balance if one side hit the document boundary.
    if win_end - win_start < win_len:
        if win_start == 0:
            win_end = min(len(nfc_text), win_len)
        elif win_end == len(nfc_text):
            win_start = max(0, len(nfc_text) - win_len)

    # Snap cleanly to word boundaries while keeping all winning hits inside.
    if win_start > 0:
        snapped_start = _snap_left(nfc_text, win_start, 0)
        if snapped_start <= best_span[0]:
            win_start = snapped_start
    if win_end < len(nfc_text):
        snapped_end = _snap_right(nfc_text, win_end, len(nfc_text))
        if snapped_end >= best_span[1]:
            win_end = snapped_end

    # Ensure no matching token is chopped mid-word inside the chosen window.
    chunks: list[str] = []
    cursor = win_start
    for _, s, e in hits:
        if e <= win_start:
            continue
        if s >= win_end:
            break
        hl_start = max(win_start, s)
        hl_end = min(win_end, e)
        if hl_start > cursor:
            chunks.append(html.escape(nfc_text[cursor:hl_start]))
        chunks.append(f"<mark>{html.escape(nfc_text[hl_start:hl_end])}</mark>")
        cursor = hl_end
    if cursor < win_end:
        chunks.append(html.escape(nfc_text[cursor:win_end]))

    prefix = "..." if win_start > 0 else ""
    suffix = "..." if win_end < len(nfc_text) else ""
    return f"{prefix}{''.join(chunks)}{suffix}"
