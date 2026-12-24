"""External engine loader & runtime manager keeping visearch-dev strictly decoupled."""

from __future__ import annotations

import html
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from ..config import BackendSettings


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
        self.boolean_service = BooleanQueryService(
            self.ranked_adapter,
            bktree_min_df=1,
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

    def add_document(self, text: str, title: str = "", file_path: Path | None = None) -> tuple[int, int]:
        with self._lock:
            doc_id = int(self.ranked_adapter.add_document(text, title=title))
            token_count = int(self.vi_index.get_doc_length(doc_id))
            (self.texts_dir / f"{doc_id}.txt").write_text(text, encoding="utf-8")
            (self.texts_dir / f"{doc_id}.title").write_text(title, encoding="utf-8")
            self.boolean_service.invalidate_bktree()
            self.vi_index.save_to_disk(str(self.index_dir), compact=False)
            self.ranked_adapter.sync()
            return doc_id, token_count

    def delete_document(self, doc_id: int) -> bool:
        with self._lock:
            deleted = bool(self.ranked_adapter.delete_document(doc_id))
            if deleted:
                self.boolean_service.invalidate_bktree()
                self.vi_index.save_to_disk(str(self.index_dir), compact=False)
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

            error_pos: int | None = None
            if res.get("status") == "error":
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
                    if fuzzy:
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

    def get_stats_snapshot(self) -> dict[str, Any]:
        with self._lock:
            stats = dict(self.vi_index.get_stats())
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
                stats["live_codecs"] = {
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
                stats["live_codecs"] = None
            return stats


_RUNTIME_LOCK = threading.Lock()
_RUNTIMES: dict[tuple[str, str], ExternalEngineRuntime | MockFallbackRuntime] = {}


def get_engine_runtime(settings: BackendSettings) -> ExternalEngineRuntime | MockFallbackRuntime:
    key = (str(settings.engine_path.resolve()), str(settings.index_dir.resolve()))
    with _RUNTIME_LOCK:
        runtime = _RUNTIMES.get(key)
        if runtime is not None:
            return runtime
        has_teammate_modules = (
            (settings.engine_path / "core_index").is_dir()
            and (settings.engine_path / "query_engine").is_dir()
            and (settings.engine_path / "vn_ranker").is_dir()
        )
        if has_teammate_modules:
            runtime = ExternalEngineRuntime(settings.engine_path, settings.index_dir)
        else:
            runtime = MockFallbackRuntime(settings.index_dir)
        _RUNTIMES[key] = runtime
        return runtime


def reset_runtime_cache() -> None:
    with _RUNTIME_LOCK:
        _RUNTIMES.clear()
