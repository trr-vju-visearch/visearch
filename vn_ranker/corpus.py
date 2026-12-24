"""Streaming Vietnamese corpus builder (N1): viwikisource legal docs + viwiki CC BY-SA.

Streams compressed MediaWiki XML dumps directly over HTTP without saving raw XML/bz2
dumps to disk, cleans wikitext in linear time, and writes contiguous doc_id JSONL outputs:
  - corpus_1k.jsonl
  - corpus_10k.jsonl
  - corpus_100k.jsonl.gz
"""

from __future__ import annotations

import argparse
import bz2
import gzip
import hashlib
import html
import io
import json
import os
import re
import ssl
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import BinaryIO, Iterator

DEFAULT_MIRROR = "https://dumps.wikimedia.your.org"
FALLBACK_MIRROR = "https://dumps.wikimedia.org"
USER_AGENT = "ViSearch-CorpusBuilder/1.0 (academic Vietnamese IR benchmark)"

SOURCE_LEGAL = "viwikisource_legal"
LICENSE_LEGAL = "Public Domain (VN Law) / CC BY-SA 4.0"
SOURCE_WIKI = "viwiki"
LICENSE_WIKI = "CC BY-SA 4.0"

_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)
_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.DOTALL)
_BLOCK_TAG_RE = re.compile(
    r"<(ref|math|gallery|table|style|script|noinclude|timeline|score|hiero|syntaxhighlight|source)\b[^>]*>.*?</\1>",
    flags=re.IGNORECASE | re.DOTALL,
)
_SELF_CLOSING_TAG_RE = re.compile(r"<(?:ref|pages?|br|hr|references)\b[^>]*/?>", flags=re.IGNORECASE)
_ANY_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_EXT_LINK_LABEL_RE = re.compile(r"\[https?://[^\s\]]+\s+([^\]]+)\]")
_EXT_LINK_BARE_RE = re.compile(r"\[https?://[^\s\]]+\]")
_HEADING_RE = re.compile(r"^\s*=+\s*(.*?)\s*=+\s*$", flags=re.MULTILINE)
_MULTI_QUOTES_RE = re.compile(r"'{2,5}")
_LIST_MARKER_RE = re.compile(r"^\s*[*#:;]+\s*", flags=re.MULTILINE)
_WS_RE = re.compile(r"\s+")

_DROP_LINK_PREFIXES = (
    "file:",
    "image:",
    "tập tin:",
    "hình:",
    "category:",
    "thể loại:",
    "media:",
    "wikt:",
    "commons:",
    "wikipedia:",
    "template:",
    "bản mẫu:",
)
_INTERWIKI_PREFIX_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]+)?:", flags=re.IGNORECASE)

_LEGAL_TITLE_RE = re.compile(
    r"(?i)(?:^|[\s/])("
    r"hiến pháp|bộ luật|luật\s|pháp lệnh|nghị định|nghị quyết|"
    r"thông tư|quyết định|chỉ thị|sắc lệnh|điều lệ|quy chế|công ước|hiệp định"
    r")"
)
_LEGAL_CATEGORY_RE = re.compile(
    r"(?i)\[\[\s*(?:thể loại|category)\s*:[^\]]*"
    r"(?:luật|pháp luật|hiến pháp|nghị định|thông tư|pháp lệnh|nghị quyết|văn bản quy phạm)"
)
_DISAMBIG_RE = re.compile(r"(?i)\{\{\s*(?:định hướng|disambig|hndis|trang định hướng)")
_REDIRECT_TEXT_RE = re.compile(r"(?i)^\s*#(?:redirect|đổi)\b")
_PART_FILE_RE = re.compile(r'viwiki-latest-pages-articles-multistream(\d+)\.xml[^"]*\.bz2')


def _build_ssl_context() -> ssl.SSLContext:
    """Use macOS system CA bundle when Python.framework lacks default certs."""
    if os.path.exists("/etc/ssl/cert.pem"):
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return ssl.create_default_context()


def _strip_nested_delimited(text: str, open_tok: str, close_tok: str) -> str:
    """Remove arbitrarily nested delimited blocks (e.g. {{...}}, {|...|}) in linear time."""
    olen = len(open_tok)
    clen = len(close_tok)
    if open_tok not in text:
        return text

    out: list[str] = []
    pos = 0
    depth = 0
    n = len(text)
    while pos < n:
        next_open = text.find(open_tok, pos)
        next_close = text.find(close_tok, pos)

        if depth == 0:
            if next_open == -1:
                out.append(text[pos:])
                break
            out.append(text[pos:next_open])
            depth = 1
            pos = next_open + olen
        else:
            if next_close == -1:
                break
            if next_open != -1 and next_open < next_close:
                depth += 1
                pos = next_open + olen
            else:
                depth -= 1
                pos = next_close + clen
                if depth == 0:
                    out.append(" ")
    return "".join(out)


def _replace_wikilinks(text: str) -> str:
    """Resolve [[target|label]] -> label, [[link]] -> link, dropping files/categories."""
    if "[[" not in text:
        return text

    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        start = text.find("[[", pos)
        if start == -1:
            out.append(text[pos:])
            break
        out.append(text[pos:start])

        depth = 1
        cur = start + 2
        while cur < n and depth > 0:
            next_open = text.find("[[", cur)
            next_close = text.find("]]", cur)
            if next_close == -1:
                cur = n
                break
            if next_open != -1 and next_open < next_close:
                depth += 1
                cur = next_open + 2
            else:
                depth -= 1
                cur = next_close + 2

        if depth != 0:
            # Unclosed link bracket; drop marker and stop scanning.
            break

        inner = text[start + 2 : cur - 2]
        lower_inner = inner.lstrip().lower()
        if lower_inner.startswith(_DROP_LINK_PREFIXES):
            out.append(" ")
        elif _INTERWIKI_PREFIX_RE.match(lower_inner) and ":" in lower_inner.split("|", 1)[0]:
            out.append(" ")
        else:
            if "|" in inner:
                label = inner.rsplit("|", 1)[1].strip()
                out.append(label if label else inner.split("|", 1)[0].strip())
            else:
                target = inner.split("#", 1)[0].strip()
                out.append(target)
        pos = cur

    return "".join(out)


def clean_wikitext(raw: str, max_chars: int = 15000) -> str:
    """Clean MediaWiki markup into normalized NFC plain text."""
    if not raw:
        return ""
    text = _COMMENT_RE.sub(" ", raw)
    text = _BLOCK_TAG_RE.sub(" ", text)
    text = _SELF_CLOSING_TAG_RE.sub(" ", text)
    text = _strip_nested_delimited(text, "{|", "|}")
    text = _strip_nested_delimited(text, "{{", "}}")
    text = _replace_wikilinks(text)
    text = _EXT_LINK_LABEL_RE.sub(r"\1", text)
    text = _EXT_LINK_BARE_RE.sub(" ", text)
    text = _ANY_TAG_RE.sub(" ", text)
    text = _HEADING_RE.sub(r" \1 ", text)
    text = _MULTI_QUOTES_RE.sub("", text)
    text = _LIST_MARKER_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("__NOTOC__", " ").replace("__TOC__", " ").replace("__FORCETOC__", " ")
    text = unicodedata.normalize("NFC", text)
    text = _WS_RE.sub(" ", text).strip()

    if max_chars > 0 and len(text) > max_chars:
        cut = text.rfind(" ", 0, max_chars)
        text = text[: cut if cut > max_chars // 2 else max_chars].rstrip()
    return text


def count_tokens(nfc_text: str) -> int:
    """Count syllable tokens consistently with vn_ranker.normalizer.normalize()."""
    return len(_TOKEN_RE.findall(nfc_text.lower()))


def is_legal_wikisource_page(title: str, raw_wikitext: str) -> bool:
    """Return True if a Vietnamese Wikisource ns=0 page looks like a legal document."""
    norm_title = unicodedata.normalize("NFC", title).strip()
    if _LEGAL_TITLE_RE.search(norm_title):
        return True
    if _LEGAL_CATEGORY_RE.search(raw_wikitext):
        return True
    return False


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def iter_mediawiki_pages(stream: BinaryIO) -> Iterator[tuple[str, int, bool, str]]:
    """Stream (title, ns, is_redirect, raw_wikitext) from a bz2-compressed MediaWiki XML stream."""
    with bz2.BZ2File(stream, mode="rb") as xml_stream:
        for _event, elem in ET.iterparse(xml_stream, events=("end",)):
            if _local_tag(elem.tag) != "page":
                continue

            title = ""
            ns = -1
            is_redirect = False
            wikitext = ""

            for child in elem:
                ctag = _local_tag(child.tag)
                if ctag == "title":
                    title = child.text or ""
                elif ctag == "ns":
                    try:
                        ns = int(child.text or "-1")
                    except ValueError:
                        ns = -1
                elif ctag == "redirect":
                    is_redirect = True
                elif ctag == "revision":
                    for rchild in child:
                        if _local_tag(rchild.tag) == "text":
                            wikitext = rchild.text or ""
                            break

            elem.clear()
            yield title, ns, is_redirect, wikitext


def _urlopen_stream(url: str, ssl_ctx: ssl.SSLContext, timeout: int = 30) -> BinaryIO:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx)


def discover_viwiki_part_urls(mirror: str, ssl_ctx: ssl.SSLContext) -> list[str]:
    """Discover ordered viwiki multistream part URLs (excluding -index files)."""
    index_url = f"{mirror.rstrip('/')}/viwiki/latest/"
    with _urlopen_stream(index_url, ssl_ctx, timeout=20) as resp:
        listing = resp.read().decode("utf-8", errors="ignore")

    matches: dict[int, str] = {}
    for m in _PART_FILE_RE.finditer(listing):
        part_num = int(m.group(1))
        fname = m.group(0)
        if "-index" in fname:
            continue
        matches[part_num] = f"{index_url}{fname}"

    if matches:
        return [matches[k] for k in sorted(matches)]
    return [f"{index_url}viwiki-latest-pages-articles-multistream.xml.bz2"]


def _text_fingerprint(text: str) -> bytes:
    return hashlib.sha256(text[:512].encode("utf-8")).digest()


def _make_record(
    title: str,
    raw_wikitext: str,
    source: str,
    license_name: str,
    seen_titles: set[str],
    seen_fps: set[bytes],
    min_chars: int,
    min_tokens: int,
    max_chars: int,
) -> dict | None:
    clean_title = unicodedata.normalize("NFC", title).strip()
    if not clean_title:
        return None
    title_key = clean_title.lower()
    if title_key in seen_titles:
        return None
    if "(định hướng)" in title_key or _DISAMBIG_RE.search(raw_wikitext):
        return None
    if _REDIRECT_TEXT_RE.match(raw_wikitext):
        return None

    text = clean_wikitext(raw_wikitext, max_chars=max_chars)
    if len(text) < min_chars:
        return None

    length = count_tokens(text)
    if length < min_tokens:
        return None

    fp = _text_fingerprint(text)
    if fp in seen_fps:
        return None

    seen_titles.add(title_key)
    seen_fps.add(fp)
    return {
        "title": clean_title,
        "source": source,
        "license": license_name,
        "length": length,
        "text": text,
    }


def _collect_legal_docs(
    ssl_ctx: ssl.SSLContext,
    mirror: str,
    max_legal: int,
    seen_titles: set[str],
    seen_fps: set[bytes],
    min_chars: int,
    min_tokens: int,
    max_chars: int,
    local_path: Path | None = None,
) -> list[dict]:
    if max_legal <= 0:
        return []

    t0 = time.perf_counter()
    legal_docs: list[dict] = []
    scanned = 0

    def _consume(stream: BinaryIO) -> None:
        nonlocal scanned
        for title, ns, is_redirect, raw in iter_mediawiki_pages(stream):
            scanned += 1
            if ns != 0 or is_redirect:
                continue
            if not is_legal_wikisource_page(title, raw):
                continue
            rec = _make_record(
                title,
                raw,
                SOURCE_LEGAL,
                LICENSE_LEGAL,
                seen_titles,
                seen_fps,
                min_chars,
                min_tokens,
                max_chars,
            )
            if rec is None:
                continue
            legal_docs.append(rec)
            if len(legal_docs) % 500 == 0:
                print(
                    f"[legal] kept={len(legal_docs):,} scanned={scanned:,} "
                    f"elapsed={time.perf_counter() - t0:.1f}s",
                    flush=True,
                )
            if len(legal_docs) >= max_legal:
                break

    if local_path is not None:
        print(f"[legal] reading local stream: {local_path}", flush=True)
        with local_path.open("rb") as f:
            _consume(f)
    else:
        mirrors = [mirror]
        if mirror.rstrip("/") != FALLBACK_MIRROR:
            mirrors.append(FALLBACK_MIRROR)
        last_err: Exception | None = None
        for m in mirrors:
            url = f"{m.rstrip('/')}/viwikisource/latest/viwikisource-latest-pages-articles.xml.bz2"
            print(f"[legal] streaming: {url}", flush=True)
            try:
                with _urlopen_stream(url, ssl_ctx, timeout=45) as resp:
                    _consume(resp)
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                print(f"[legal] mirror error ({m}): {exc}", flush=True)
        if last_err is not None and not legal_docs:
            raise RuntimeError(f"Failed to stream viwikisource: {last_err}") from last_err

    print(
        f"[legal] done: kept={len(legal_docs):,} scanned={scanned:,} "
        f"elapsed={time.perf_counter() - t0:.1f}s",
        flush=True,
    )
    return legal_docs


def _iter_wiki_docs(
    ssl_ctx: ssl.SSLContext,
    mirror: str,
    target_wiki: int,
    seen_titles: set[str],
    seen_fps: set[bytes],
    min_chars: int,
    min_tokens: int,
    max_chars: int,
    local_path: Path | None = None,
) -> Iterator[dict]:
    if target_wiki <= 0:
        return

    yielded = 0
    scanned = 0
    t0 = time.perf_counter()

    def _consume_stream(stream: BinaryIO) -> Iterator[dict]:
        nonlocal yielded, scanned
        for title, ns, is_redirect, raw in iter_mediawiki_pages(stream):
            scanned += 1
            if ns != 0 or is_redirect:
                continue
            rec = _make_record(
                title,
                raw,
                SOURCE_WIKI,
                LICENSE_WIKI,
                seen_titles,
                seen_fps,
                min_chars,
                min_tokens,
                max_chars,
            )
            if rec is None:
                continue
            yielded += 1
            if yielded % 10000 == 0:
                print(
                    f"[viwiki] kept={yielded:,}/{target_wiki:,} scanned={scanned:,} "
                    f"elapsed={time.perf_counter() - t0:.1f}s",
                    flush=True,
                )
            yield rec
            if yielded >= target_wiki:
                return

    if local_path is not None:
        print(f"[viwiki] reading local stream: {local_path}", flush=True)
        with local_path.open("rb") as f:
            yield from _consume_stream(f)
        return

    mirrors = [mirror]
    if mirror.rstrip("/") != FALLBACK_MIRROR:
        mirrors.append(FALLBACK_MIRROR)

    for m in mirrors:
        if yielded >= target_wiki:
            break
        try:
            part_urls = discover_viwiki_part_urls(m, ssl_ctx)
        except Exception as exc:
            print(f"[viwiki] failed to list parts on {m}: {exc}", flush=True)
            continue

        for url in part_urls:
            if yielded >= target_wiki:
                break
            print(f"[viwiki] streaming: {url}", flush=True)
            try:
                with _urlopen_stream(url, ssl_ctx, timeout=45) as resp:
                    yield from _consume_stream(resp)
            except Exception as exc:
                print(f"[viwiki] stream error on {url}: {exc}", flush=True)
                continue


def build_corpus(
    output_dir: str | Path = "data",
    target: int = 100000,
    max_legal: int = 5000,
    min_chars: int = 200,
    min_tokens: int = 40,
    max_chars: int = 15000,
    mirror: str = DEFAULT_MIRROR,
    local_viwikisource: str | Path | None = None,
    local_viwiki: str | Path | None = None,
) -> dict[str, int | dict[str, int]]:
    """Build interleaved legal + Wikipedia Vietnamese corpus files with contiguous doc_ids."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ssl_ctx = _build_ssl_context()

    seen_titles: set[str] = set()
    seen_fps: set[bytes] = set()
    t_start = time.perf_counter()

    legal_docs = _collect_legal_docs(
        ssl_ctx=ssl_ctx,
        mirror=mirror,
        max_legal=max_legal,
        seen_titles=seen_titles,
        seen_fps=seen_fps,
        min_chars=min_chars,
        min_tokens=min_tokens,
        max_chars=max_chars,
        local_path=Path(local_viwikisource) if local_viwikisource else None,
    )

    path_1k = out_dir / "corpus_1k.jsonl"
    path_10k = out_dir / "corpus_10k.jsonl"
    path_100k = out_dir / "corpus_100k.jsonl.gz"

    counts_by_source: dict[str, int] = {SOURCE_LEGAL: 0, SOURCE_WIKI: 0}
    doc_id = 0
    legal_idx = 0
    wiki_streak = 0

    with (
        path_1k.open("w", encoding="utf-8") as f1k,
        path_10k.open("w", encoding="utf-8") as f10k,
        gzip.open(path_100k, "wt", encoding="utf-8", compresslevel=6) as f100k,
    ):

        def _emit(rec: dict) -> None:
            nonlocal doc_id
            record = {
                "doc_id": doc_id,
                "title": rec["title"],
                "source": rec["source"],
                "license": rec["license"],
                "length": rec["length"],
                "text": rec["text"],
            }
            line = json.dumps(record, ensure_ascii=False) + "\n"
            f100k.write(line)
            if doc_id < 1000:
                f1k.write(line)
            if doc_id < 10000:
                f10k.write(line)
            counts_by_source[rec["source"]] = counts_by_source.get(rec["source"], 0) + 1
            doc_id += 1

        target_wiki = max(0, target - len(legal_docs))
        wiki_iter = _iter_wiki_docs(
            ssl_ctx=ssl_ctx,
            mirror=mirror,
            target_wiki=target_wiki,
            seen_titles=seen_titles,
            seen_fps=seen_fps,
            min_chars=min_chars,
            min_tokens=min_tokens,
            max_chars=max_chars,
            local_path=Path(local_viwiki) if local_viwiki else None,
        )

        # Interleave 1 legal doc per 9 wiki docs so 1k, 10k, and 100k all mix both sources.
        for wrec in wiki_iter:
            if doc_id >= target:
                break
            if legal_idx < len(legal_docs) and wiki_streak >= 9:
                _emit(legal_docs[legal_idx])
                legal_idx += 1
                wiki_streak = 0
                if doc_id >= target:
                    break
            _emit(wrec)
            wiki_streak += 1

        while legal_idx < len(legal_docs) and doc_id < target:
            _emit(legal_docs[legal_idx])
            legal_idx += 1

    elapsed = time.perf_counter() - t_start
    print(
        f"[done] total={doc_id:,} docs ({counts_by_source}) in {elapsed:.1f}s\n"
        f"  - {path_1k}: {path_1k.stat().st_size / 1e6:.2f} MB\n"
        f"  - {path_10k}: {path_10k.stat().st_size / 1e6:.2f} MB\n"
        f"  - {path_100k}: {path_100k.stat().st_size / 1e6:.2f} MB",
        flush=True,
    )
    return {"total": doc_id, "sources": counts_by_source}


def iter_corpus(path: str | Path) -> Iterator[dict]:
    """Yield parsed JSONL records from a .jsonl or .jsonl.gz corpus file."""
    p = Path(path)
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build licensed Vietnamese corpus (viwikisource legal + viwiki CC BY-SA)."
    )
    parser.add_argument("--output-dir", default="data", help="Output directory (default: data)")
    parser.add_argument("--target", type=int, default=100000, help="Target total doc count")
    parser.add_argument("--max-legal", type=int, default=5000, help="Max legal docs from viwikisource")
    parser.add_argument("--min-chars", type=int, default=200, help="Minimum cleaned text chars")
    parser.add_argument("--min-tokens", type=int, default=40, help="Minimum syllable tokens")
    parser.add_argument("--max-chars", type=int, default=15000, help="Maximum cleaned text chars")
    parser.add_argument("--mirror", default=DEFAULT_MIRROR, help="Wikimedia dump mirror URL")
    parser.add_argument("--local-viwikisource", default=None, help="Optional local .xml.bz2 path")
    parser.add_argument("--local-viwiki", default=None, help="Optional local .xml.bz2 path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    build_corpus(
        output_dir=args.output_dir,
        target=args.target,
        max_legal=args.max_legal,
        min_chars=args.min_chars,
        min_tokens=args.min_tokens,
        max_chars=args.max_chars,
        mirror=args.mirror,
        local_viwikisource=args.local_viwikisource,
        local_viwiki=args.local_viwiki,
    )


if __name__ == "__main__":
    main()
