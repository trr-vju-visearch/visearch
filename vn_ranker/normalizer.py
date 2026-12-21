"""Vietnamese text normalization (F1): NFC, new-style tone placement, accent stripping, syllable tokenization."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# 12 Vietnamese base vowels -> (untone, sac, huyen, hoi, nga, nang)
_VOWEL_TONE_ROWS: dict[str, tuple[str, ...]] = {
    "a": ("a", "á", "à", "ả", "ã", "ạ"),
    "ă": ("ă", "ắ", "ằ", "ẳ", "ẵ", "ặ"),
    "â": ("â", "ấ", "ầ", "ẩ", "ẫ", "ậ"),
    "e": ("e", "é", "è", "ẻ", "ẽ", "ẹ"),
    "ê": ("ê", "ế", "ề", "ể", "ễ", "ệ"),
    "i": ("i", "í", "ì", "ỉ", "ĩ", "ị"),
    "o": ("o", "ó", "ò", "ỏ", "õ", "ọ"),
    "ô": ("ô", "ố", "ồ", "ổ", "ỗ", "ộ"),
    "ơ": ("ơ", "ớ", "ờ", "ở", "ỡ", "ợ"),
    "u": ("u", "ú", "ù", "ủ", "ũ", "ụ"),
    "ư": ("ư", "ứ", "ừ", "ử", "ữ", "ự"),
    "y": ("y", "ý", "ỳ", "ỷ", "ỹ", "ỵ"),
}

_CHAR_TO_BASE_TONE: dict[str, tuple[str, int]] = {}
_STRIP_MAP: dict[str, str] = {"đ": "d", "Đ": "D"}
for _base, _forms in _VOWEL_TONE_ROWS.items():
    _plain_lower = (
        _base.replace("ă", "a")
        .replace("â", "a")
        .replace("ê", "e")
        .replace("ô", "o")
        .replace("ơ", "o")
        .replace("ư", "u")
    )
    _plain_upper = _plain_lower.upper()
    for _tone_idx, _ch in enumerate(_forms):
        _CHAR_TO_BASE_TONE[_ch] = (_base, _tone_idx)
        _STRIP_MAP[_ch] = _plain_lower
        _STRIP_MAP[_ch.upper()] = _plain_upper

_STRIP_TRANS = str.maketrans(_STRIP_MAP)
_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)

# Ordered longest-first so digraphs/trigraphs match before single letters.
_ONSETS: tuple[str, ...] = (
    "ngh",
    "ng",
    "nh",
    "ch",
    "tr",
    "th",
    "ph",
    "kh",
    "gh",
    "b",
    "c",
    "d",
    "đ",
    "f",
    "g",
    "h",
    "k",
    "l",
    "m",
    "n",
    "p",
    "q",
    "r",
    "s",
    "t",
    "v",
    "w",
    "x",
    "z",
)
_VALID_CODAS: frozenset[str] = frozenset({"", "c", "ch", "m", "n", "ng", "nh", "p", "t"})
_MODIFIED_PRIORITY: tuple[str, ...] = ("ê", "ơ", "ô", "â", "ă")


def strip_vietnamese_accents(text: str) -> str:
    """Strip Vietnamese diacritics (including đ/Đ -> d/D) using a precompiled translation table."""
    stripped = text.translate(_STRIP_TRANS)
    if stripped.isascii():
        return stripped
    # Fallback for any remaining combining marks or non-NFC sequences.
    decomposed = unicodedata.normalize("NFD", stripped)
    cleaned = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", cleaned)


@lru_cache(maxsize=65536)
def _normalize_syllable_tone(word: str) -> str:
    """Move a single Vietnamese tone mark to the canonical new-style position (kiểu mới).

    Expects lowercase NFC input. Returns the word unchanged if it does not look like
    a single-tone Vietnamese syllable (e.g., numbers, foreign words, untoned words).
    """
    n = len(word)
    if n <= 1:
        return word

    onset = ""
    carry_tone = 0
    idx = 0

    # Special Vietnamese onset "qu" followed by at least one vowel.
    if (
        n >= 3
        and word[0] == "q"
        and word[1] in _CHAR_TO_BASE_TONE
        and _CHAR_TO_BASE_TONE[word[1]][0] == "u"
        and word[2] in _CHAR_TO_BASE_TONE
    ):
        onset = "qu"
        carry_tone = _CHAR_TO_BASE_TONE[word[1]][1]
        idx = 2
    # Special Vietnamese onset "gi" followed by at least one vowel (keeps bare "gì", "gìn" as g + i).
    elif (
        n >= 3
        and word[0] == "g"
        and word[1] in _CHAR_TO_BASE_TONE
        and _CHAR_TO_BASE_TONE[word[1]][0] == "i"
        and word[2] in _CHAR_TO_BASE_TONE
    ):
        onset = "gi"
        carry_tone = _CHAR_TO_BASE_TONE[word[1]][1]
        idx = 2
    else:
        for cand in _ONSETS:
            if word.startswith(cand):
                onset = cand
                idx = len(cand)
                break

    v_start = idx
    base_vowels: list[str] = []
    tones: list[int] = []
    if carry_tone:
        tones.append(carry_tone)

    while idx < n and word[idx] in _CHAR_TO_BASE_TONE:
        base, tone = _CHAR_TO_BASE_TONE[word[idx]]
        base_vowels.append(base)
        if tone:
            tones.append(tone)
        idx += 1

    if not base_vowels or len(tones) != 1:
        return word

    coda = word[idx:]
    if coda not in _VALID_CODAS:
        return word

    tone = tones[0]
    vlen = len(base_vowels)

    if vlen == 1:
        target = 0
    else:
        target = -1
        for mod in _MODIFIED_PRIORITY:
            if mod in base_vowels:
                target = base_vowels.index(mod)
                break
        if target == -1:
            if vlen == 3:
                target = 1
            else:
                if coda != "":
                    target = 1
                else:
                    # Kiểu mới: open diphthongs (including oa/oe/uy) place the tone on the first vowel.
                    target = 0

    rebuilt = list(base_vowels)
    rebuilt[target] = _VOWEL_TONE_ROWS[base_vowels[target]][tone]
    candidate = onset + "".join(rebuilt) + coda
    return candidate if v_start <= n else word


def normalize_vietnamese_tones(text: str) -> str:
    """Normalize Vietnamese tone placement to new-style (kiểu mới) across a text."""
    nfc = unicodedata.normalize("NFC", text).lower()
    return _TOKEN_RE.sub(lambda m: _normalize_syllable_tone(m.group(0)), nfc)


def normalize(text: str, accent_sensitive: bool = True) -> list[str]:
    """Canonical syllable-level normalizer shared by indexing, querying, and evaluation.

    Pipeline: Unicode NFC -> lowercase -> (new-style tone normalization OR accent stripping)
    -> Unicode alphanumeric syllable split (no stopword removal to preserve phrase positions).
    """
    nfc = unicodedata.normalize("NFC", text).lower()
    if not accent_sensitive:
        return _TOKEN_RE.findall(strip_vietnamese_accents(nfc))
    return [_normalize_syllable_tone(tok) for tok in _TOKEN_RE.findall(nfc)]


def tokenize_with_spans(
    text: str, accent_sensitive: bool = True
) -> list[tuple[str, int, int]]:
    """Return (normalized_token, start, end) aligned to unicodedata.normalize('NFC', text)."""
    nfc = unicodedata.normalize("NFC", text)
    spans: list[tuple[str, int, int]] = []
    for match in _TOKEN_RE.finditer(nfc):
        raw = match.group(0).lower()
        norm_tok = (
            _normalize_syllable_tone(raw)
            if accent_sensitive
            else strip_vietnamese_accents(raw)
        )
        spans.append((norm_tok, match.start(), match.end()))
    return spans
