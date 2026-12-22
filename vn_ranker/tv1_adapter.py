"""Thin RankedIndexInterface adapter for TV1's core_index.ViSearchIndex (and compatible indexes)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from shared.interfaces import SearchIndexInterface

from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .mock_ranked_index import ListPostingIterator
from .scoring import term_score

_VALID_MODELS = ("bm25", "tfidf")


class TV1PostingIteratorAdapter(PostingIterator):
    """Wraps a TV1 PostingIterator (None terminator, optional tf()) to TV3's contract."""

    __slots__ = ("_raw", "_index", "_term", "_accent_sensitive", "_has_native_tf")

    def __init__(
        self,
        raw_iter: Any,
        index: SearchIndexInterface,
        term: str,
        accent_sensitive: bool = True,
    ) -> None:
        self._raw = raw_iter
        self._index = index
        self._term = term
        self._accent_sensitive = accent_sensitive
        self._has_native_tf = callable(getattr(raw_iter, "tf", None))

    def doc(self) -> int:
        d = self._raw.doc()
        return NO_MORE_DOCS if d is None else d

    def tf(self) -> int:
        d = self.doc()
        if d == NO_MORE_DOCS:
            raise IndexError("PostingIterator đã kết thúc.")
        if self._has_native_tf:
            return int(self._raw.tf())
        # shortcut: derives tf from get_positions() when TV1 iterator lacks tf(); replace once core_index stores tf natively
        return len(
            self._index.get_positions(self._term, d, accent_sensitive=self._accent_sensitive)
        )

    def next(self) -> int:
        d = self._raw.next()
        return NO_MORE_DOCS if d is None else d

    def skip_to(self, target: int) -> int:
        d = self._raw.skip_to(target)
        return NO_MORE_DOCS if d is None else d


class TV1RankedAdapter(RankedIndexInterface):
    """Adapts a SearchIndexInterface (e.g. TV1 ViSearchIndex) to RankedIndexInterface.

    Automatically delegates native stats/upper-bound/tf methods when the wrapped index
    provides them, and falls back to adapter-managed doc_lengths and cached upper bounds
    otherwise. Does not import core_index directly.
    """

    def __init__(
        self,
        index: SearchIndexInterface,
        *,
        doc_lengths: Mapping[int, int] | Sequence[int] | None = None,
        docs: Mapping[int, str] | None = None,
        titles: Mapping[int, str] | Sequence[str] | None = None,
        store_docs: bool = False,
    ) -> None:
        self._index = index
        self._store_docs = store_docs
        self.docs: dict[int, str] = dict(docs) if docs is not None else {}
        if isinstance(titles, Mapping):
            self.titles: dict[int, str] = {int(k): str(v) for k, v in titles.items()}
        elif titles is not None and not isinstance(titles, (str, bytes)):
            self.titles = {i: str(v) for i, v in enumerate(titles)}
        else:
            self.titles = {}

        self._has_native_stats = (
            callable(getattr(index, "get_doc_length", None))
            and callable(getattr(index, "get_avg_doc_length", None))
            and callable(getattr(index, "get_num_docs", None))
        )
        self._use_native_stats = self._has_native_stats and doc_lengths is None
        self._has_native_ub = callable(getattr(index, "get_upper_bound", None))

        self._doc_lengths: dict[int, int] = {}
        self._total_active_tokens: int = 0
        self._active_doc_count: int = 0
        self._ub_cache: dict[tuple[bool, str, float, float, str], float] = {}

        if doc_lengths is not None:
            if isinstance(doc_lengths, Mapping):
                self._doc_lengths = {int(k): int(v) for k, v in doc_lengths.items()}
            else:
                self._doc_lengths = {i: int(v) for i, v in enumerate(doc_lengths)}
            active_docs = self._index.get_active_docs()
            self._active_doc_count = len(active_docs)
            self._total_active_tokens = sum(self._doc_lengths.get(d, 0) for d in active_docs)
        elif not self._use_native_stats:
            self.sync()

    @property
    def index(self) -> SearchIndexInterface:
        return self._index

    def sync(self) -> None:
        """Rebuild adapter-side doc_lengths/active stats from the wrapped index and clear UB cache."""
        self._ub_cache.clear()
        if self._use_native_stats:
            return
        active_docs = self._index.get_active_docs()
        lengths: dict[int, int] = {d: 0 for d in active_docs}
        if active_docs:
            for term in self._index.get_vocabulary(accent_sensitive=True):
                for doc_id in self._index.get_postings(term, accent_sensitive=True):
                    if doc_id in lengths:
                        lengths[doc_id] += len(
                            self._index.get_positions(term, doc_id, accent_sensitive=True)
                        )
        self._doc_lengths = lengths
        self._active_doc_count = len(active_docs)
        self._total_active_tokens = sum(lengths.values())

    def add_document(self, text: str, title: str = "") -> int:
        add_fn = getattr(self._index, "add_document", None)
        if not callable(add_fn):
            raise AttributeError("Chỉ mục được bọc không hỗ trợ add_document().")
        doc_id = int(add_fn(text))
        if not self._use_native_stats:
            dlen = len(self.normalize(text, accent_sensitive=True))
            self._doc_lengths[doc_id] = dlen
            self._total_active_tokens += dlen
            self._active_doc_count += 1
        if self._store_docs:
            self.docs[doc_id] = text
        if title:
            self.titles[doc_id] = title
        self._ub_cache.clear()
        return doc_id

    def delete_document(self, doc_id: int) -> bool:
        del_fn = getattr(self._index, "delete_document", None)
        if not callable(del_fn):
            raise AttributeError("Chỉ mục được bọc không hỗ trợ delete_document().")
        if self._use_native_stats:
            was_active = doc_id in self._index.get_active_docs()
        else:
            was_active = doc_id in self._doc_lengths
        res = del_fn(doc_id)
        deleted = was_active if res is None else bool(res)
        if deleted:
            if not self._use_native_stats:
                old_len = self._doc_lengths.pop(doc_id, 0)
                if was_active:
                    self._total_active_tokens -= old_len
                    self._active_doc_count = max(0, self._active_doc_count - 1)
            self.docs.pop(doc_id, None)
            self.titles.pop(doc_id, None)
            self._ub_cache.clear()
        return deleted

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return self._index.normalize(text, accent_sensitive=accent_sensitive)

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        return self._index.get_df(term, accent_sensitive=accent_sensitive)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        return self._index.get_postings(term, accent_sensitive=accent_sensitive)

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        return self._index.get_positions(term, doc_id, accent_sensitive=accent_sensitive)

    def get_active_docs(self) -> list[int]:
        return self._index.get_active_docs()

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        return self._index.get_vocabulary(accent_sensitive=accent_sensitive)

    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> PostingIterator:
        raw_fn = getattr(self._index, "get_posting_iterator", None)
        if callable(raw_fn):
            raw_iter = raw_fn(term, accent_sensitive=accent_sensitive)
            return TV1PostingIteratorAdapter(
                raw_iter, self._index, term, accent_sensitive=accent_sensitive
            )
        docs = self._index.get_postings(term, accent_sensitive=accent_sensitive)
        tfs = [
            len(self._index.get_positions(term, d, accent_sensitive=accent_sensitive))
            for d in docs
        ]
        return ListPostingIterator(docs, tfs, set())

    def get_upper_bound(
        self,
        term: str,
        model: str = "bm25",
        accent_sensitive: bool = True,
        k1: float = 1.2,
        b: float = 0.75,
    ) -> float:
        if self._has_native_ub:
            return self._index.get_upper_bound(
                term, model=model, accent_sensitive=accent_sensitive, k1=k1, b=b
            )
        m = model.lower()
        if m not in _VALID_MODELS:
            raise ValueError(
                f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ 'bm25', 'tfidf'."
            )
        key = (accent_sensitive, m, k1, b, term)
        cached = self._ub_cache.get(key)
        if cached is not None:
            return cached

        df = self.get_df(term, accent_sensitive=accent_sensitive)
        n_docs = self.get_num_docs()
        if df <= 0 or n_docs <= 0:
            self._ub_cache[key] = 0.0
            return 0.0

        avgdl = self.get_avg_doc_length()
        it = self.get_posting_iterator(term, accent_sensitive=accent_sensitive)
        max_w = 0.0
        while it.doc() != NO_MORE_DOCS:
            d = it.doc()
            w = term_score(
                m, it.tf(), self.get_doc_length(d), avgdl, n_docs, df, k1=k1, b=b
            )
            if w > max_w:
                max_w = w
            it.next()

        self._ub_cache[key] = max_w
        return max_w

    def get_doc_length(self, doc_id: int) -> int:
        if self._use_native_stats:
            return int(self._index.get_doc_length(doc_id))
        return self._doc_lengths.get(doc_id, 0)

    def get_avg_doc_length(self) -> float:
        if self._use_native_stats:
            return float(self._index.get_avg_doc_length())
        if self._active_doc_count <= 0:
            return 0.0
        return self._total_active_tokens / self._active_doc_count

    def get_num_docs(self) -> int:
        if self._use_native_stats:
            return int(self._index.get_num_docs())
        return self._active_doc_count
