"""External engine loader & runtime manager keeping visearch-dev strictly decoupled."""

from __future__ import annotations

import html
import logging
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from ..config import BackendSettings, has_engine_modules

logger = logging.getLogger("uvicorn.error")

COMPACT_SEGMENT_THRESHOLD = 16


def _compute_bktree_min_df(num_docs: int) -> int:
    """Scale BK-Tree minimum document frequency with corpus size to avoid indexing hapax terms."""
    if num_docs >= 10_000:
        return 5
    if num_docs >= 1_000:
        return 2
    return 1


def _ast_has_oov(node: Any, index: Any, accent_sensitive: bool) -> bool:
    """Return True if any leaf term in the parsed AST has df == 0."""
    term = getattr(node, "term", None)
    if isinstance(term, str):
        return int(index.get_df(term, accent_sensitive=accent_sensitive)) == 0
    terms = getattr(node, "terms", None)
    if isinstance(terms, list):
        return any(int(index.get_df(t, accent_sensitive=accent_sensitive)) == 0 for t in terms)
    child = getattr(node, "child", None)
    if child is not None:
        return _ast_has_oov(child, index, accent_sensitive)
    children = getattr(node, "children", None)
    if isinstance(children, list):
        return any(_ast_has_oov(c, index, accent_sensitive) for c in children)
    return False


class MockQuerySyntaxError(ValueError):
    """Minimal fallback syntax error used ONLY if external visearch-dev is absent."""

    def __init__(self, message: str, pos: int = 0) -> None:
        super().__init__(message)
        self.pos = pos


class MockFallbackRuntime:
    """Clearly marked minimal mock stub matching shared/interfaces.py contracts.

    Activated ONLY when `VISEARCH_ENGINE_PATH` is missing on disk so unit tests can
    still exercise FastAPI endpoints without copying teammate algorithms.
    """

    is_mock = True

    def __init__(self, index_dir: Path) -> None:
        self.index_dir = index_dir
        self._lock = threading.RLock()
        self._docs: dict[int, tuple[str, str]] = {}
        self._deleted: set[int] = set()
        self._next_id = 0

    def add_document(self, text: str, title: str = "", file_path: Path | None = None) -> tuple[int, int]:
        with self._lock:
            doc_id = self._next_id
            self._next_id += 1
            self._docs[doc_id] = (title, text)
            return doc_id, len(text.split())

    def delete_document(self, doc_id: int) -> bool:
        with self._lock:
            if doc_id not in self._docs or doc_id in self._deleted:
                return False
            self._deleted.add(doc_id)
            return True

    def extract_file_text(self, path: Path) -> str:
        if path.suffix.lower() == ".txt":
            return path.read_text(encoding="utf-8", errors="replace")
        raise ValueError("Mock fallback only reads .txt when visearch-dev is unavailable.")

    def search(
        self,
        raw_query: str,
        *,
        mode: str,
        top_k: int,
        fuzzy: bool,
        fuzzy_max_dist: int,
        accent_insensitive: bool,
    ) -> dict[str, Any]:
        q = raw_query.strip()
        if not q:
            return {
                "status": "error",
                "error": "Truy vấn không được để trống.",
                "error_pos": 0,
                "mode_used": mode,
                "doc_ids": [],
                "total_hits": 0,
                "results": [],
                "spell_corrections": {},
                "fuzzy_terms": [],
                "ast_raw": None,
                "ast_optimized": None,
                "metrics": {
                    "parse_ms": 0.01,
                    "fuzzy_expand_ms": 0.0,
                    "optimize_ms": 0.0,
                    "eval_ms": 0.0,
                    "snippet_ms": 0.0,
                    "total_ms": 0.01,
                },
            }
        terms = [t.lower() for t in q.replace('"', "").split() if t not in ("AND", "OR", "NOT")]
        hits = []
        for doc_id, (title, text) in self._docs.items():
            if doc_id in self._deleted:
                continue
            low = text.lower()
            matched = sum(1 for t in terms if t in low)
            if matched > 0:
                safe = html.escape(text[:240])
                for t in terms:
                    if t:
                        safe = safe.replace(t, f"<mark>{html.escape(t)}</mark>")
                hits.append(
                    {
                        "doc_id": doc_id,
                        "title": title,
                        "score": float(matched),
                        "snippet_html": safe,
                    }
                )
        ast_node = {
            "type": "AND" if len(terms) > 1 else "TERM",
            "label": "AND" if len(terms) > 1 else (terms[0] if terms else q),
            "df": len(hits) if len(terms) <= 1 else None,
            "children": (
                [{"type": "TERM", "label": t, "df": len(hits), "children": []} for t in terms]
                if len(terms) > 1
                else []
            ),
        }
        return {
            "status": "ok",
            "error": None,
            "error_pos": None,
            "mode_used": "boolean" if mode == "boolean" else "wand",
            "doc_ids": [h["doc_id"] for h in hits[:top_k]],
            "total_hits": len(hits),
            "results": hits[:top_k],
            "spell_corrections": {},
            "fuzzy_terms": [],
            "ast_raw": ast_node,
            "ast_optimized": ast_node,
            "metrics": {
                "parse_ms": 0.05,
                "fuzzy_expand_ms": 0.01,
                "optimize_ms": 0.02,
                "eval_ms": 0.10,
                "snippet_ms": 0.05,
                "total_ms": 0.23,
            },
        }

    def get_health_counts(self) -> dict[str, int]:
        with self._lock:
            return {
                "active_docs": len(self._docs) - len(self._deleted),
                "deleted_docs": len(self._deleted),
            }

    def get_stats_snapshot(self) -> dict[str, Any]:
        active = len(self._docs) - len(self._deleted)
        return {
            "codec": "mock",
            "active_docs": active,
            "deleted_docs": len(self._deleted),
            "total_active_tokens": 0,
            "avg_doc_length": 0.0,
            "accent": {"vocab": 0, "total_postings": 0, "posting_bytes": 0, "bits_per_posting": 0.0},
            "no_accent": {"vocab": 0, "total_postings": 0, "posting_bytes": 0, "bits_per_posting": 0.0},
            "live_codecs": None,
        }


class ExternalEngineRuntime:
    """Thin stateful wrapper around external visearch-dev modules (TV1 + TV2 + TV3)."""

    is_mock = False

    def __init__(self, engine_path: Path, index_dir: Path) -> None:
        self.engine_path = engine_path
        self.index_dir = index_dir
        self.texts_dir = index_dir / "texts"
        self._lock = threading.RLock()
        self._bktree_lock = threading.Lock()

        engine_str = str(engine_path.resolve())
        if engine_str not in sys.path:
            sys.path.insert(0, engine_str)

        # Import directly from external read-only teammate modules in visearch-dev
        from core_index.elias_fano import EliasFanoList
        from core_index.index_core import ViSearchIndex
        from core_index.roaring_ops import SimpleRoaringBitmap
        from core_index.vbyte import VByteList
        from query_engine.bk_tree import expand_ast_fuzzy
        from query_engine.lexer import QuerySyntaxError
        from query_engine.optimizer import optimize_ast
        from query_engine.parser import parse_boolean_query
        from query_engine.service import BooleanQueryService
        from vn_ranker.normalizer import normalize
        from vn_ranker.readers import read_document
        from vn_ranker.service import hybrid_search
        from vn_ranker.tv1_adapter import TV1RankedAdapter

        self._ViSearchIndex = ViSearchIndex
        self._VByteList = VByteList
        self._EliasFanoList = EliasFanoList
        self._SimpleRoaringBitmap = SimpleRoaringBitmap
        self._BooleanQueryService = BooleanQueryService
        self._parse_boolean_query = parse_boolean_query
        self._optimize_ast = optimize_ast
        self._expand_ast_fuzzy = expand_ast_fuzzy
        self._QuerySyntaxError = QuerySyntaxError
        self._normalize: Callable[[str, bool], list[str]] = normalize
        self._read_document: Callable[[str | Path], str] = read_document
        self._hybrid_search = hybrid_search
        self._TV1RankedAdapter = TV1RankedAdapter

        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.texts_dir.mkdir(parents=True, exist_ok=True)

        meta_file = self.index_dir / "meta.json"
        if meta_file.is_file():
            self.vi_index = ViSearchIndex.load_from_disk(
                str(self.index_dir), normalizer=normalize
            )
        else:
            # Start with an empty index on fresh boot (0 documents until /admin upload)
            self.vi_index = ViSearchIndex(
                normalizer=normalize, codec="elias_fano", delta_threshold=250
            )

        self.ranked_adapter = TV1RankedAdapter(self.vi_index, store_docs=True)
        self._hydrate_cached_texts()
        self._live_codecs_cache: dict[str, Any] | None = None
        self._live_codecs_dirty: bool = True
        self.boolean_service = BooleanQueryService(
            self.ranked_adapter,
            bktree_min_df=_compute_bktree_min_df(self.vi_index.get_num_docs()),
            bktree_min_word_len=2,
            eager_build_bktree=False,
        )

    def _hydrate_cached_texts(self) -> None:
        """Reload extracted document texts from disk so `<mark>` snippets survive restarts."""
        for doc_id in self.vi_index.get_active_docs():
            txt_file = self.texts_dir / f"{doc_id}.txt"
            title_file = self.texts_dir / f"{doc_id}.title"
            if txt_file.is_file():
                self.ranked_adapter.docs[doc_id] = txt_file.read_text(encoding="utf-8")
            if title_file.is_file():
                self.ranked_adapter.titles[doc_id] = title_file.read_text(encoding="utf-8")

    def extract_file_text(self, path: Path) -> str:
        return self._read_document(path)

    def normalize_tokens(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return self._normalize(text, accent_sensitive)

    def _persist_index(self) -> None:
        """Persist index state to disk, periodically compacting segments to prevent O(N^2) rewrites."""
        stats = self.vi_index.get_stats()
        seg_accent = int((stats.get("accent") or {}).get("segments", 0))
        seg_noaccent = int((stats.get("no_accent") or {}).get("segments", 0))
        seg_count = max(seg_accent, seg_noaccent)
        active_docs = int(stats.get("active_docs", 0))
        deleted_docs = int(stats.get("deleted_docs", 0))
        total_docs = active_docs + deleted_docs
        high_tombstones = (
            deleted_docs >= 10 and total_docs > 0 and (deleted_docs / float(total_docs)) >= 0.25
        )
        should_compact = (seg_count >= COMPACT_SEGMENT_THRESHOLD) or high_tombstones
        self.vi_index.save_to_disk(str(self.index_dir), compact=should_compact)
        if should_compact:
            post_stats = self.vi_index.get_stats()
            n_seg_acc = int((post_stats.get("accent") or {}).get("segments", 0))
            n_seg_noacc = int((post_stats.get("no_accent") or {}).get("segments", 0))
            for seg_file in self.index_dir.glob("seg_accent_*.bin"):
                suffix = seg_file.stem.removeprefix("seg_accent_")
                if suffix.isdigit() and int(suffix) >= n_seg_acc:
                    seg_file.unlink(missing_ok=True)
            for seg_file in self.index_dir.glob("seg_noaccent_*.bin"):
                suffix = seg_file.stem.removeprefix("seg_noaccent_")
                if suffix.isdigit() and int(suffix) >= n_seg_noacc:
                    seg_file.unlink(missing_ok=True)

    def add_document(self, text: str, title: str = "", file_path: Path | None = None) -> tuple[int, int]:
        with self._lock:
            doc_id = int(self.ranked_adapter.add_document(text, title=title))
            token_count = int(self.vi_index.get_doc_length(doc_id))
            (self.texts_dir / f"{doc_id}.txt").write_text(text, encoding="utf-8")
            (self.texts_dir / f"{doc_id}.title").write_text(title, encoding="utf-8")
            self._live_codecs_dirty = True
            self.boolean_service.bktree_min_df = _compute_bktree_min_df(
                self.vi_index.get_num_docs()
            )
            self.boolean_service.invalidate_bktree()
            self._persist_index()
            self.ranked_adapter.sync()
            return doc_id, token_count

    def delete_document(self, doc_id: int) -> bool:
        with self._lock:
            deleted = bool(self.ranked_adapter.delete_document(doc_id))
            if deleted:
                self._live_codecs_dirty = True
                self.boolean_service.bktree_min_df = _compute_bktree_min_df(
                    self.vi_index.get_num_docs()
                )
                self.boolean_service.invalidate_bktree()
                self._persist_index()
                self.ranked_adapter.sync()
            return deleted

    def search(
        self,
        raw_query: str,
        *,
        mode: str,
        top_k: int,
        fuzzy: bool,
        fuzzy_max_dist: int,
        accent_insensitive: bool,
    ) -> dict[str, Any]:
        accent_sensitive = not accent_insensitive
        engine_mode = "boolean" if mode == "boolean" else "auto"
        ranking_model = "tfidf" if mode == "tfidf" else "bm25"

        with self._lock:
            # Capture exact error_pos from TV2's parser when in boolean syntax error cases
            res = self._hybrid_search(
                raw_query,
                self.ranked_adapter,
                k=top_k,
                mode=engine_mode,
                model=ranking_model,
                accent_sensitive=accent_sensitive,
                boolean_service=self.boolean_service,
                enable_fuzzy=fuzzy,
                max_fuzzy_dist=fuzzy_max_dist,
                _bktree_lock=self._bktree_lock,
                doc_text_getter=lambda d: self.ranked_adapter.docs.get(d, ""),
                doc_title_getter=lambda d: self.ranked_adapter.titles.get(d, ""),
            )

            if res.get("status") == "error":
                error_pos: int | None = res.get("error_pos")
                if error_pos is None:
                    try:
                        self._parse_boolean_query(
                            raw_query, self.ranked_adapter, accent_sensitive=accent_sensitive
                        )
                    except self._QuerySyntaxError as exc:
                        error_pos = getattr(exc, "pos", None)
                res["error_pos"] = error_pos
                return res

            # Ensure ast_raw and ast_optimized are ALWAYS populated even on free-text WAND path
            # so the Svelte Flow Query Tree Visualizer can inspect Before/After optimization.
            if res.get("ast_raw") is None and raw_query.strip():
                try:
                    ast_raw_node = self._parse_boolean_query(
                        raw_query, self.ranked_adapter, accent_sensitive=accent_sensitive
                    )
                    ast_to_opt = ast_raw_node
                    if fuzzy and _ast_has_oov(
                        ast_raw_node, self.ranked_adapter, accent_sensitive
                    ):
                        with self._bktree_lock:
                            bk_tree = self.boolean_service.get_bktree(
                                accent_sensitive=accent_sensitive
                            )
                        ast_to_opt, _ = self._expand_ast_fuzzy(
                            ast_raw_node,
                            self.ranked_adapter,
                            bk_tree,
                            accent_sensitive=accent_sensitive,
                            max_dist=fuzzy_max_dist,
                        )
                    ast_opt_node = self._optimize_ast(
                        ast_to_opt, self.ranked_adapter, accent_sensitive=accent_sensitive
                    )
                    res["ast_raw"] = ast_raw_node.to_dict(
                        self.ranked_adapter, accent_sensitive=accent_sensitive
                    )
                    res["ast_optimized"] = ast_opt_node.to_dict(
                        self.ranked_adapter, accent_sensitive=accent_sensitive
                    )
                except self._QuerySyntaxError:
                    pass

            res["error_pos"] = None
            return res

    def get_health_counts(self) -> dict[str, int]:
        with self._lock:
            stats = self.vi_index.get_stats()
            return {
                "active_docs": int(stats.get("active_docs", 0)),
                "deleted_docs": int(stats.get("deleted_docs", 0)),
            }

    def get_stats_snapshot(self) -> dict[str, Any]:
        with self._lock:
            stats = dict(self.vi_index.get_stats())
            if self._live_codecs_dirty:
                vocab = self.vi_index.get_vocabulary(accent_sensitive=True)
                total_postings = 0
                vb_bytes = 0
                ef_bytes = 0
                rb_bytes = 0
                for term in vocab:
                    postings = self.vi_index.get_postings(term, accent_sensitive=True)
                    if not postings:
                        continue
                    total_postings += len(postings)
                    vb_bytes += self._VByteList(postings).nbytes()
                    ef_bytes += self._EliasFanoList(postings).nbytes()
                    rb_bytes += self._SimpleRoaringBitmap.from_sorted(postings).nbytes()

                if total_postings > 0:
                    self._live_codecs_cache = {
                        "total_postings": total_postings,
                        "vbyte": {
                            "bytes": vb_bytes,
                            "bpe": round(vb_bytes * 8.0 / total_postings, 2),
                        },
                        "elias_fano": {
                            "bytes": ef_bytes,
                            "bpe": round(ef_bytes * 8.0 / total_postings, 2),
                        },
                        "roaring": {
                            "bytes": rb_bytes,
                            "bpe": round(rb_bytes * 8.0 / total_postings, 2),
                        },
                    }
                else:
                    self._live_codecs_cache = None
                self._live_codecs_dirty = False

            stats["live_codecs"] = self._live_codecs_cache
            return stats


_RUNTIME_LOCK = threading.Lock()
_RUNTIMES: dict[tuple[str, str], ExternalEngineRuntime | MockFallbackRuntime] = {}


def get_engine_runtime(settings: BackendSettings) -> ExternalEngineRuntime | MockFallbackRuntime:
    key = (str(settings.engine_path.resolve()), str(settings.index_dir.resolve()))
    with _RUNTIME_LOCK:
        runtime = _RUNTIMES.get(key)
        if runtime is not None:
            return runtime
        if has_engine_modules(settings.engine_path):
            runtime = ExternalEngineRuntime(settings.engine_path, settings.index_dir)
        else:
            logger.warning(
                "[ViSearch backend] Core engine modules (core_index/index_core.py, query_engine/service.py, "
                "vn_ranker/service.py) not found at '%s'; starting in mock_fallback mode. "
                "If running Docker Compose from a split branch checkout, set VISEARCH_ENGINE_PATH=../../visearch-dev in web_app/.env.",
                settings.engine_path,
            )
            runtime = MockFallbackRuntime(settings.index_dir)
        _RUNTIMES[key] = runtime
        return runtime


def reset_runtime_cache() -> None:
    with _RUNTIME_LOCK:
        _RUNTIMES.clear()
