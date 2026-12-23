"""Hybrid search router (WAND + TV2 Boolean AST) and stdlib local HTTP service (127.0.0.1:8001)."""

from __future__ import annotations

import argparse
import gc
import heapq
import json
import math
import re
import threading
import time
from array import array
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from query_engine.bk_tree import expand_ast_fuzzy
from query_engine.evaluator import evaluate_ast
from query_engine.lexer import QuerySyntaxError
from query_engine.optimizer import optimize_ast
from query_engine.parser import (
    ASTNode,
    AndNode,
    NotNode,
    OrNode,
    PhraseNode,
    TermNode,
    parse_boolean_query,
)
from query_engine.service import BooleanQueryService

from .compact_index import CompactRankedIndex
from .interfaces import NO_MORE_DOCS, RankedIndexInterface
from .normalizer import normalize
from .scoring import term_score
from .snippet import generate_snippet
from .wand import ScoredDoc, _wand_cpp, wand_search

_BOOL_OPERATOR_RE = re.compile(r"(?<![\w-])(?:AND|OR|NOT)(?![\w-])")
_MAX_POST_BYTES = 65536
_VALID_MODES = ("auto", "wand", "boolean")
_VALID_MODELS = ("bm25", "tfidf")


def is_boolean_query(raw_query: str) -> bool:
    """Return True when the query contains explicit Boolean/phrase syntax.

    Matches quotes, parentheses, or standalone uppercase AND/OR/NOT so lowercase
    accentless Vietnamese syllables like "not nhac" stay on the WAND fast path.
    """
    if any(ch in raw_query for ch in ('"', "(", ")")):
        return True
    return bool(_BOOL_OPERATOR_RE.search(raw_query))


def _extract_positive_terms(node: ASTNode) -> list[str]:
    """Collect normalized positive query terms while ignoring negated subtrees."""
    if isinstance(node, TermNode):
        return [node.term]
    if isinstance(node, PhraseNode):
        return list(node.terms)
    if isinstance(node, NotNode):
        return []
    if isinstance(node, (AndNode, OrNode)):
        terms: list[str] = []
        for child in node.children:
            terms.extend(_extract_positive_terms(child))
        return terms
    return []


def _rank_boolean_candidates(
    doc_ids: list[int],
    positive_terms: list[str],
    index: RankedIndexInterface,
    k: int,
    model: str,
    accent_sensitive: bool,
    k1: float,
    b: float,
    use_cpp: bool = True,
) -> list[ScoredDoc]:
    """Score sorted Boolean candidate doc_ids with BM25/TF-IDF and exact fsum."""
    if not doc_ids or k <= 0:
        return []
    if not positive_terms:
        return [ScoredDoc(doc_id=d, score=0.0) for d in doc_ids[:k]]

    n_docs = index.get_num_docs()
    if n_docs <= 0:
        return []
    avgdl = index.get_avg_doc_length()
    counts = Counter(positive_terms)

    if (
        use_cpp
        and _wand_cpp is not None
        and hasattr(_wand_cpp, "rank_candidates")
        and hasattr(index, "get_flat_posting_arrays")
        and hasattr(index, "doc_lengths")
    ):
        cpp_terms: list[tuple[object, object, float, int]] = []
        for term, q_weight in counts.items():
            df = index.get_df(term, accent_sensitive=accent_sensitive)
            if df <= 0:
                continue
            d_arr, t_arr = index.get_flat_posting_arrays(term, accent_sensitive=accent_sensitive)
            if not d_arr:
                continue
            cpp_terms.append((d_arr, t_arr, float(q_weight), df))
        if not cpp_terms:
            return [ScoredDoc(doc_id=d, score=0.0) for d in doc_ids[:k]]
        tombstones_arr = (
            index.get_tombstones_sorted() if hasattr(index, "get_tombstones_sorted") else None
        )
        raw_results = _wand_cpp.rank_candidates(
            doc_ids,
            cpp_terms,
            index.doc_lengths,
            n_docs,
            avgdl,
            k,
            model,
            k1,
            b,
            tombstones_arr,
        )
        return [ScoredDoc(doc_id=d, score=s) for d, s in raw_results]

    contribs_by_doc: dict[int, list[float]] = {}
    for term, q_weight in counts.items():
        df = index.get_df(term, accent_sensitive=accent_sensitive)
        if df <= 0:
            continue
        it = index.get_posting_iterator(term, accent_sensitive=accent_sensitive)
        if it.doc() == NO_MORE_DOCS:
            continue
        for doc_id in doc_ids:
            cur = it.skip_to(doc_id)
            if cur == NO_MORE_DOCS:
                break
            if cur == doc_id:
                doc_len = index.get_doc_length(doc_id)
                w = q_weight * term_score(
                    model, it.tf(), doc_len, avgdl, n_docs, df, k1=k1, b=b
                )
                if w > 0.0:
                    contribs_by_doc.setdefault(doc_id, []).append(w)

    scored = [
        ScoredDoc(doc_id=d, score=math.fsum(contribs_by_doc[d]) if d in contribs_by_doc else 0.0)
        for d in doc_ids
    ]
    return heapq.nsmallest(k, scored, key=lambda sd: (-sd.score, sd.doc_id))


class JsonlDocStore:
    """Thread-safe byte-offset reader for uncompressed JSONL corpus files."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._offsets: array[int] = array("Q")
        self._fh = None
        self._lock = threading.Lock()
        # .jsonl.gz không hỗ trợ random seek nên tạm fallback sang tiêu đề.
        if self.path.suffix == ".gz" or not self.path.is_file():
            return

        with self.path.open("rb") as scan:
            while True:
                pos = scan.tell()
                line = scan.readline()
                if not line:
                    break
                if line.strip():
                    self._offsets.append(pos)
        self._fh = self.path.open("rb")

    @property
    def enabled(self) -> bool:
        return self._fh is not None

    def _read_record(self, doc_id: int) -> dict[str, Any] | None:
        if self._fh is None or doc_id < 0 or doc_id >= len(self._offsets):
            return None
        with self._lock:
            if self._fh is None:
                return None
            self._fh.seek(self._offsets[doc_id])
            raw = self._fh.readline()
        if not raw:
            return None
        rec = json.loads(raw.decode("utf-8"))
        if rec.get("doc_id") not in (None, doc_id):
            return None
        return rec

    def get_text(self, doc_id: int) -> str:
        rec = self._read_record(doc_id)
        return str(rec.get("text", "")) if rec is not None else ""

    def get_title(self, doc_id: int) -> str:
        rec = self._read_record(doc_id)
        return str(rec.get("title", "")) if rec is not None else ""

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                self._fh.close()
                self._fh = None

    def __enter__(self) -> JsonlDocStore:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def _ast_has_oov_term(
    node: ASTNode, index: RankedIndexInterface, accent_sensitive: bool
) -> bool:
    """Return True if any term in node has df == 0 so BK-Tree is built lazily only when needed."""
    if isinstance(node, TermNode):
        return index.get_df(node.term, accent_sensitive=accent_sensitive) == 0
    if isinstance(node, PhraseNode):
        return any(
            index.get_df(t, accent_sensitive=accent_sensitive) == 0 for t in node.terms
        )
    if isinstance(node, NotNode):
        return _ast_has_oov_term(node.child, index, accent_sensitive)
    if isinstance(node, (AndNode, OrNode)):
        return any(_ast_has_oov_term(c, index, accent_sensitive) for c in node.children)
    return False


def _merge_unique_terms(base: list[str], extra: list[str]) -> list[str]:
    seen = set(base)
    out = list(base)
    for term in extra:
        if term not in seen:
            seen.add(term)
            out.append(term)
    return out


def _error_response(
    error_message: str,
    *,
    error_pos: int | None = None,
    mode_used: str | None = None,
    spell_corrections: dict[str, list[str]] | None = None,
    fuzzy_terms: list[str] | None = None,
    parse_ms: float = 0.0,
    total_ms: float = 0.0,
) -> dict[str, Any]:
    return {
        "status": "error",
        "error": error_message,
        "error_pos": error_pos,
        "mode_used": mode_used,
        "doc_ids": [],
        "total_hits": 0,
        "results": [],
        "spell_corrections": dict(spell_corrections or {}),
        "fuzzy_terms": list(fuzzy_terms or []),
        "ast_raw": None,
        "ast_optimized": None,
        "metrics": {
            "parse_ms": round(parse_ms, 4),
            "fuzzy_expand_ms": 0.0,
            "optimize_ms": 0.0,
            "eval_ms": 0.0,
            "snippet_ms": 0.0,
            "total_ms": round(total_ms, 4),
        },
    }


def hybrid_search(
    raw_query: str,
    index: RankedIndexInterface,
    *,
    k: int = 10,
    mode: str = "auto",
    model: str = "bm25",
    accent_sensitive: bool = True,
    k1: float = 1.2,
    b: float = 0.75,
    fuzzy_terms: set[str] | list[str] | None = None,
    spell_corrections: dict[str, list[str]] | None = None,
    boolean_service: BooleanQueryService | None = None,
    enable_fuzzy: bool = True,
    max_fuzzy_dist: int = 2,
    top_k_fuzzy: int = 3,
    _bktree_lock: threading.Lock | None = None,
    doc_text_getter: Callable[[int], str] | None = None,
    doc_title_getter: Callable[[int], str] | None = None,
    use_cpp: bool = True,
) -> dict[str, Any]:
    """Execute free-text WAND or Boolean AST + BK-Tree fuzzy + BM25/TF-IDF + XSS-safe snippets."""
    t_total0 = time.perf_counter()
    merged_spell: dict[str, list[str]] = dict(spell_corrections or {})
    if fuzzy_terms is None:
        merged_fuzzy: list[str] = []
    elif isinstance(fuzzy_terms, list):
        merged_fuzzy = _merge_unique_terms([], fuzzy_terms)
    else:
        merged_fuzzy = sorted(fuzzy_terms)

    if not isinstance(raw_query, str) or not raw_query.strip():
        return _error_response(
            "Truy vấn không được để trống.",
            spell_corrections=merged_spell,
            fuzzy_terms=merged_fuzzy,
            total_ms=(time.perf_counter() - t_total0) * 1000.0,
        )
    if isinstance(k, bool) or not isinstance(k, int) or k < 1 or k > 1000:
        return _error_response(
            "Tham số k phải là số nguyên trong khoảng [1, 1000].",
            spell_corrections=merged_spell,
            fuzzy_terms=merged_fuzzy,
            total_ms=(time.perf_counter() - t_total0) * 1000.0,
        )
    if mode not in _VALID_MODES:
        return _error_response(
            f"Tham số mode không hợp lệ: '{mode}'. Chỉ hỗ trợ: {', '.join(_VALID_MODES)}.",
            spell_corrections=merged_spell,
            fuzzy_terms=merged_fuzzy,
            total_ms=(time.perf_counter() - t_total0) * 1000.0,
        )
    m = model.lower() if isinstance(model, str) else ""
    if m not in _VALID_MODELS:
        return _error_response(
            f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ: {', '.join(_VALID_MODELS)}.",
            spell_corrections=merged_spell,
            fuzzy_terms=merged_fuzzy,
            total_ms=(time.perf_counter() - t_total0) * 1000.0,
        )

    def _default_title(doc_id: int) -> str:
        if doc_title_getter is not None:
            return doc_title_getter(doc_id)
        titles = getattr(index, "titles", None)
        if isinstance(titles, dict):
            return str(titles.get(doc_id, ""))
        if titles is not None and 0 <= doc_id < len(titles):
            return str(titles[doc_id])
        return ""

    def _default_text(doc_id: int) -> str:
        if doc_text_getter is not None:
            txt = doc_text_getter(doc_id)
            if txt:
                return txt
        docs = getattr(index, "docs", None)
        if isinstance(docs, dict):
            txt = docs.get(doc_id, "")
            if txt:
                return str(txt)
        return _default_title(doc_id)

    use_boolean = (mode == "boolean") or (mode == "auto" and is_boolean_query(raw_query))
    parse_ms = 0.0
    fuzzy_expand_ms = 0.0
    optimize_ms = 0.0
    eval_ms = 0.0
    snippet_ms = 0.0
    ast_raw_dict: dict[str, Any] | None = None
    ast_opt_dict: dict[str, Any] | None = None
    highlight_terms: list[str]
    scored: list[ScoredDoc]
    total_hits: int

    if use_boolean:
        mode_used = "boolean"
        t_parse0 = time.perf_counter()
        try:
            ast_raw_node = parse_boolean_query(raw_query, index, accent_sensitive=accent_sensitive)
        except QuerySyntaxError as exc:
            parse_ms = (time.perf_counter() - t_parse0) * 1000.0
            return _error_response(
                str(exc),
                error_pos=exc.pos,
                mode_used=mode_used,
                spell_corrections=merged_spell,
                fuzzy_terms=merged_fuzzy,
                parse_ms=parse_ms,
                total_ms=(time.perf_counter() - t_total0) * 1000.0,
            )
        parse_ms = (time.perf_counter() - t_parse0) * 1000.0

        ast_to_opt = ast_raw_node
        if (
            boolean_service is not None
            and enable_fuzzy
            and _ast_has_oov_term(ast_raw_node, index, accent_sensitive)
        ):
            t_fz0 = time.perf_counter()
            if _bktree_lock is not None:
                with _bktree_lock:
                    bk_tree = boolean_service.get_bktree(accent_sensitive=accent_sensitive)
            else:
                bk_tree = boolean_service.get_bktree(accent_sensitive=accent_sensitive)
            ast_to_opt, auto_corr = expand_ast_fuzzy(
                ast_raw_node,
                index,
                bk_tree,
                accent_sensitive=accent_sensitive,
                max_dist=max_fuzzy_dist,
                top_k=top_k_fuzzy,
            )
            fuzzy_expand_ms = (time.perf_counter() - t_fz0) * 1000.0
            for src_term, cands in auto_corr.items():
                merged_spell.setdefault(src_term, cands)
                merged_fuzzy = _merge_unique_terms(merged_fuzzy, cands)

        t_opt0 = time.perf_counter()
        ast_opt_node = optimize_ast(ast_to_opt, index, accent_sensitive=accent_sensitive)
        optimize_ms = (time.perf_counter() - t_opt0) * 1000.0

        t_eval0 = time.perf_counter()
        matched_ids = evaluate_ast(ast_opt_node, index, accent_sensitive=accent_sensitive)
        highlight_terms = _extract_positive_terms(ast_opt_node)
        scored = _rank_boolean_candidates(
            matched_ids,
            highlight_terms,
            index,
            k=k,
            model=m,
            accent_sensitive=accent_sensitive,
            k1=k1,
            b=b,
            use_cpp=use_cpp,
        )
        eval_ms = (time.perf_counter() - t_eval0) * 1000.0

        total_hits = len(matched_ids)
        ast_raw_dict = ast_raw_node.to_dict(index, accent_sensitive=accent_sensitive)
        ast_opt_dict = ast_opt_node.to_dict(index, accent_sensitive=accent_sensitive)
    else:
        mode_used = "wand"
        t_parse0 = time.perf_counter()
        raw_tokens = index.normalize(raw_query, accent_sensitive=accent_sensitive)
        parse_ms = (time.perf_counter() - t_parse0) * 1000.0

        wand_terms = list(raw_tokens)
        highlight_terms = list(raw_tokens)
        if (
            boolean_service is not None
            and enable_fuzzy
            and any(index.get_df(t, accent_sensitive=accent_sensitive) == 0 for t in raw_tokens)
        ):
            t_fz0 = time.perf_counter()
            if _bktree_lock is not None:
                with _bktree_lock:
                    boolean_service.get_bktree(accent_sensitive=accent_sensitive)
            auto_corr, auto_fuzzy, _ = boolean_service.suggest_for_free_query(
                raw_query,
                accent_sensitive=accent_sensitive,
                max_dist=max_fuzzy_dist,
                top_k=top_k_fuzzy,
            )
            fuzzy_expand_ms = (time.perf_counter() - t_fz0) * 1000.0
            for src_term, cands in auto_corr.items():
                merged_spell.setdefault(src_term, cands)
            merged_fuzzy = _merge_unique_terms(merged_fuzzy, auto_fuzzy)
            if auto_corr:
                expanded_wand: list[str] = []
                for tok in raw_tokens:
                    if tok in auto_corr:
                        expanded_wand.extend(auto_corr[tok])
                    else:
                        expanded_wand.append(tok)
                wand_terms = expanded_wand

        t_eval0 = time.perf_counter()
        if wand_terms:
            scored = wand_search(
                wand_terms,
                index,
                k=k,
                model=m,
                accent_sensitive=accent_sensitive,
                k1=k1,
                b=b,
                use_cpp=use_cpp,
            )
        else:
            scored = []
        eval_ms = (time.perf_counter() - t_eval0) * 1000.0
        total_hits = len(scored)

    fuzzy_terms_set = set(merged_fuzzy) if merged_fuzzy else None
    t_snip0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    for sd in scored:
        title = _default_title(sd.doc_id)
        text = _default_text(sd.doc_id)
        snippet_html = generate_snippet(
            text,
            query_terms=highlight_terms,
            accent_sensitive=accent_sensitive,
            fuzzy_terms=fuzzy_terms_set,
        )
        results.append(
            {
                "doc_id": sd.doc_id,
                "title": title,
                "score": float(sd.score),
                "snippet_html": snippet_html,
            }
        )
    snippet_ms = (time.perf_counter() - t_snip0) * 1000.0
    total_ms = (time.perf_counter() - t_total0) * 1000.0

    return {
        "status": "ok",
        "error": None,
        "mode_used": mode_used,
        "doc_ids": [sd.doc_id for sd in scored],
        "total_hits": total_hits,
        "results": results,
        "spell_corrections": merged_spell,
        "fuzzy_terms": merged_fuzzy,
        "ast_raw": ast_raw_dict,
        "ast_optimized": ast_opt_dict,
        "metrics": {
            "parse_ms": round(parse_ms, 4),
            "fuzzy_expand_ms": round(fuzzy_expand_ms, 4),
            "optimize_ms": round(optimize_ms, 4),
            "eval_ms": round(eval_ms, 4),
            "snippet_ms": round(snippet_ms, 4),
            "total_ms": round(total_ms, 4),
        },
    }


def _parse_bool_param(raw: str, default: bool = True) -> bool:
    val = raw.strip().lower()
    if val in ("1", "true", "yes"):
        return True
    if val in ("0", "false", "no"):
        return False
    raise ValueError(f"Giá trị boolean không hợp lệ: '{raw}'.")


def create_http_server(
    index: RankedIndexInterface,
    *,
    host: str = "127.0.0.1",
    port: int = 8001,
    doc_text_getter: Callable[[int], str] | None = None,
    doc_title_getter: Callable[[int], str] | None = None,
    boolean_service: BooleanQueryService | None = None,
    enable_fuzzy: bool = True,
    bktree_min_df: int | None = None,
    use_cpp: bool = True,
    quiet: bool = False,
) -> ThreadingHTTPServer:
    """Create a stdlib ThreadingHTTPServer exposing /health and /search."""
    cpp_enabled = bool(
        use_cpp and _wand_cpp is not None and hasattr(index, "get_flat_posting_arrays")
    )
    active_boolean_service: BooleanQueryService | None = boolean_service
    if enable_fuzzy and active_boolean_service is None:
        min_df = (
            bktree_min_df
            if bktree_min_df is not None
            else (5 if index.get_num_docs() >= 10000 else 1)
        )
        active_boolean_service = BooleanQueryService(
            index, bktree_min_df=min_df, eager_build_bktree=False
        )
    bktree_lock = threading.Lock()

    class _ViSearchHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if not quiet:
                super().log_message(format, *args)

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "num_docs": index.get_num_docs(),
                        "avg_doc_length": index.get_avg_doc_length(),
                        "cpp_wand_enabled": cpp_enabled,
                        "fuzzy_enabled": bool(enable_fuzzy and active_boolean_service is not None),
                    },
                )
                return

            if parsed.path == "/search":
                qs = parse_qs(parsed.query, keep_blank_values=True)
                raw_query = qs.get("q", [""])[0]
                raw_k = qs.get("k", ["10"])[0]
                mode = qs.get("mode", ["auto"])[0]
                model = qs.get("model", ["bm25"])[0]
                raw_acc = qs.get("accent", ["1"])[0]
                raw_fuzzy_flag = qs.get("fuzzy", ["1"])[0]
                try:
                    k_val = int(raw_k)
                    accent_val = _parse_bool_param(raw_acc, default=True)
                    fuzzy_flag = _parse_bool_param(raw_fuzzy_flag, default=True)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, _error_response(str(exc)))
                    return

                res = hybrid_search(
                    raw_query,
                    index,
                    k=k_val,
                    mode=mode,
                    model=model,
                    accent_sensitive=accent_val,
                    boolean_service=active_boolean_service,
                    enable_fuzzy=bool(enable_fuzzy and fuzzy_flag),
                    _bktree_lock=bktree_lock,
                    doc_text_getter=doc_text_getter,
                    doc_title_getter=doc_title_getter,
                    use_cpp=use_cpp,
                )
                code = HTTPStatus.OK if res["status"] == "ok" else HTTPStatus.BAD_REQUEST
                self._send_json(code, res)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"status": "error", "error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/search":
                self._send_json(HTTPStatus.NOT_FOUND, {"status": "error", "error": "Not found"})
                return

            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, _error_response("Thiếu header Content-Length.")
                )
                return
            try:
                content_len = int(raw_len)
            except ValueError:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, _error_response("Content-Length không hợp lệ.")
                )
                return
            if content_len < 0:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, _error_response("Content-Length không hợp lệ.")
                )
                return
            if content_len > _MAX_POST_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    _error_response(f"Payload vượt quá giới hạn {_MAX_POST_BYTES} bytes."),
                )
                return

            raw_body = self.rfile.read(content_len)
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, _error_response(f"JSON không hợp lệ: {exc}")
                )
                return
            if not isinstance(data, dict):
                self._send_json(
                    HTTPStatus.BAD_REQUEST, _error_response("Body JSON phải là một object.")
                )
                return

            raw_query = data.get("query", "")
            k_val = data.get("k", 10)
            mode = data.get("mode", "auto")
            model = data.get("model", "bm25")
            accent_val = data.get("accent_sensitive", True)
            req_enable_fuzzy = data.get("enable_fuzzy", True)
            raw_fuzzy = data.get("fuzzy_terms")
            raw_spell = data.get("spell_corrections")

            if not isinstance(accent_val, bool):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    _error_response("accent_sensitive phải là kiểu boolean."),
                )
                return
            if not isinstance(req_enable_fuzzy, bool):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    _error_response("enable_fuzzy phải là kiểu boolean."),
                )
                return
            fuzzy_list: list[str] | None = None
            if raw_fuzzy is not None:
                if not isinstance(raw_fuzzy, list) or not all(isinstance(x, str) for x in raw_fuzzy):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        _error_response("fuzzy_terms phải là danh sách chuỗi."),
                    )
                    return
                fuzzy_list = raw_fuzzy
            spell_map: dict[str, list[str]] | None = None
            if raw_spell is not None:
                if not isinstance(raw_spell, dict) or not all(
                    isinstance(key, str)
                    and isinstance(val, list)
                    and all(isinstance(item, str) for item in val)
                    for key, val in raw_spell.items()
                ):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        _error_response("spell_corrections phải là dict[str, list[str]]."),
                    )
                    return
                spell_map = raw_spell

            res = hybrid_search(
                raw_query,
                index,
                k=k_val,
                mode=mode,
                model=model,
                accent_sensitive=accent_val,
                fuzzy_terms=fuzzy_list,
                spell_corrections=spell_map,
                boolean_service=active_boolean_service,
                enable_fuzzy=bool(enable_fuzzy and req_enable_fuzzy),
                _bktree_lock=bktree_lock,
                doc_text_getter=doc_text_getter,
                doc_title_getter=doc_title_getter,
                use_cpp=use_cpp,
            )
            code = HTTPStatus.OK if res["status"] == "ok" else HTTPStatus.BAD_REQUEST
            self._send_json(code, res)

    class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    return _ReusableThreadingHTTPServer((host, port), _ViSearchHandler)


def load_service_index(
    *,
    cache: str = "data/index_100k.pkl",
    tv1_index: str | None = None,
) -> tuple[RankedIndexInterface, str]:
    """Load either a TV1 ViSearchIndex directory or a CompactRankedIndex cache."""
    if tv1_index:
        from core_index import ViSearchIndex

        return ViSearchIndex.load_from_disk(tv1_index, normalizer=normalize), tv1_index
    return CompactRankedIndex.load(cache), cache


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run local ViSearch HTTP service (stdlib, 127.0.0.1:8001)."
    )
    parser.add_argument("--cache", default="data/index_100k.pkl")
    parser.add_argument(
        "--tv1-index",
        default=None,
        help="Optional ViSearchIndex.save_to_disk() directory (takes precedence over --cache).",
    )
    parser.add_argument("--corpus", default=None, help="Optional uncompressed .jsonl for snippets.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--no-cpp", action="store_true")
    parser.add_argument("--no-fuzzy", action="store_true")
    parser.add_argument("--bktree-min-df", type=int, default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    t0 = time.perf_counter()
    index, loaded_source = load_service_index(cache=args.cache, tv1_index=args.tv1_index)
    # Freeze long-lived index containers so request allocations do not trigger ~400ms gen-1/2 GC pauses.
    gc.collect()
    gc.freeze()
    print(
        f"[service] loaded {loaded_source} ({index.get_num_docs():,} docs) "
        f"in {time.perf_counter() - t0:.2f}s",
        flush=True,
    )

    doc_store: JsonlDocStore | None = None
    doc_text_getter: Callable[[int], str] | None = None
    doc_title_getter: Callable[[int], str] | None = None
    if args.corpus:
        doc_store = JsonlDocStore(args.corpus)
        if doc_store.enabled:
            doc_text_getter = doc_store.get_text
            doc_title_getter = doc_store.get_title
            print(f"[service] attached JsonlDocStore: {args.corpus}", flush=True)
        else:
            print(
                f"[service] warning: {args.corpus} not seekable (.gz or missing); "
                "falling back to titles for snippets",
                flush=True,
            )

    server = create_http_server(
        index,
        host=args.host,
        port=args.port,
        doc_text_getter=doc_text_getter,
        doc_title_getter=doc_title_getter,
        enable_fuzzy=not args.no_fuzzy,
        bktree_min_df=args.bktree_min_df,
        use_cpp=not args.no_cpp,
        quiet=args.quiet,
    )
    actual_host, actual_port = server.server_address[:2]
    print(f"[service] listening on http://{actual_host}:{actual_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[service] shutting down...", flush=True)
    finally:
        server.server_close()
        if doc_store is not None:
            doc_store.close()


if __name__ == "__main__":
    main()
