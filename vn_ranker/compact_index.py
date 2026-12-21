"""Compact flat-array RankedIndexInterface for large Vietnamese corpora (100k+ docs, N3)."""

from __future__ import annotations

import pickle
from array import array
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from typing import Iterable

from .corpus import iter_corpus
from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .normalizer import normalize, strip_vietnamese_accents
from .scoring import bm25_term_score, term_score

_UINT32_EMPTY: array[int] = array("I")


class CompactPostingIterator(PostingIterator):
    """Fast ascending posting iterator over parallel uint32 array('I') buffers."""

    __slots__ = ("_doc_ids", "_tfs", "_tombstones", "_len", "_idx")

    def __init__(
        self,
        doc_ids: array[int],
        tfs: array[int],
        tombstones: set[int] | None = None,
    ) -> None:
        self._doc_ids = doc_ids
        self._tfs = tfs
        self._tombstones = tombstones
        self._len = len(doc_ids)
        self._idx = 0
        if tombstones:
            self._skip_deleted()

    def _skip_deleted(self) -> None:
        ts = self._tombstones
        if not ts:
            return
        d_arr = self._doc_ids
        n = self._len
        i = self._idx
        while i < n and d_arr[i] in ts:
            i += 1
        self._idx = i

    def doc(self) -> int:
        if self._idx >= self._len:
            return NO_MORE_DOCS
        return self._doc_ids[self._idx]

    def tf(self) -> int:
        return self._tfs[self._idx]

    def next(self) -> int:
        i = self._idx + 1
        if i >= self._len:
            self._idx = self._len
            return NO_MORE_DOCS
        self._idx = i
        if self._tombstones:
            self._skip_deleted()
        if self._idx >= self._len:
            return NO_MORE_DOCS
        return self._doc_ids[self._idx]

    def skip_to(self, target: int) -> int:
        i = self._idx
        n = self._len
        if i >= n:
            return NO_MORE_DOCS
        d_arr = self._doc_ids
        if d_arr[i] >= target:
            return d_arr[i]
        i = bisect_left(d_arr, target, lo=i, hi=n)
        self._idx = i
        if self._tombstones:
            self._skip_deleted()
        if self._idx >= n:
            return NO_MORE_DOCS
        return d_arr[self._idx]


class CompactRankedIndex(RankedIndexInterface):
    """Non-positional flat uint32 array index optimized for BM25/TF-IDF WAND at 100k+ scale."""

    def __init__(self) -> None:
        self.doc_lengths: array[int] = array("I")
        self.titles: list[str] = []
        self.tombstones: set[int] = set()
        self._tombstones_sorted: array[int] | None = None
        self._total_active_tokens: int = 0
        self._active_doc_count: int = 0
        self._build_noacc: bool = True

        self._postings_acc: dict[str, tuple[array[int], array[int]]] = {}
        self._postings_noacc: dict[str, tuple[array[int], array[int]]] = {}
        self._ub_bm25_acc: dict[str, float] = {}
        self._ub_bm25_noacc: dict[str, float] = {}
        self._ub_cache: dict[tuple[bool, str, float, float, str], float] = {}

    @classmethod
    def from_documents(
        cls,
        docs: Iterable[tuple[int, str, str]],
        build_noacc: bool = True,
        progress_every: int = 0,
    ) -> CompactRankedIndex:
        """Build a compact index from (doc_id, title, text) tuples with contiguous 0..N-1 ids."""
        idx = cls()
        idx._build_noacc = build_noacc

        doc_lengths = idx.doc_lengths
        titles = idx.titles
        post_acc: dict[str, tuple[array[int], array[int]]] = {}
        post_noacc: dict[str, tuple[array[int], array[int]]] = {}
        strip_cache: dict[str, str] = {}
        total_tokens = 0
        count = 0

        for doc_id, title, text in docs:
            if doc_id != count:
                raise ValueError(
                    f"CompactRankedIndex yêu cầu doc_id liên tiếp từ 0; mong đợi {count}, nhận {doc_id}."
                )
            titles.append(title)
            tokens_acc = normalize(text, accent_sensitive=True)
            dlen = len(tokens_acc)
            doc_lengths.append(dlen)
            total_tokens += dlen

            counts_acc = Counter(tokens_acc)
            for term, tf in counts_acc.items():
                pair = post_acc.get(term)
                if pair is None:
                    post_acc[term] = (array("I", (doc_id,)), array("I", (tf,)))
                else:
                    pair[0].append(doc_id)
                    pair[1].append(tf)

            if build_noacc:
                counts_noacc: dict[str, int] = {}
                for term, tf in counts_acc.items():
                    plain = strip_cache.get(term)
                    if plain is None:
                        plain = strip_vietnamese_accents(term)
                        strip_cache[term] = plain
                    counts_noacc[plain] = counts_noacc.get(plain, 0) + tf
                for term, tf in counts_noacc.items():
                    pair = post_noacc.get(term)
                    if pair is None:
                        post_noacc[term] = (array("I", (doc_id,)), array("I", (tf,)))
                    else:
                        pair[0].append(doc_id)
                        pair[1].append(tf)

            count += 1
            if progress_every > 0 and count % progress_every == 0:
                print(
                    f"[index] indexed={count:,} vocab_acc={len(post_acc):,} "
                    f"vocab_noacc={len(post_noacc):,}",
                    flush=True,
                )

        idx._postings_acc = post_acc
        idx._postings_noacc = post_noacc
        idx._total_active_tokens = total_tokens
        idx._active_doc_count = count
        idx._precompute_default_upper_bounds()
        return idx

    @classmethod
    def from_jsonl(
        cls,
        path: str | Path,
        build_noacc: bool = True,
        progress_every: int = 20000,
    ) -> CompactRankedIndex:
        """Build a compact index directly from corpus .jsonl or .jsonl.gz."""

        def _gen() -> Iterable[tuple[int, str, str]]:
            for rec in iter_corpus(path):
                yield rec["doc_id"], rec.get("title", ""), rec["text"]

        return cls.from_documents(_gen(), build_noacc=build_noacc, progress_every=progress_every)

    def _precompute_default_upper_bounds(self) -> None:
        n_docs = self._active_doc_count
        if n_docs <= 0:
            self._ub_bm25_acc.clear()
            self._ub_bm25_noacc.clear()
            return
        avgdl = self._total_active_tokens / n_docs
        dlens = self.doc_lengths
        tombstones = self.tombstones

        for post_map, ub_map in (
            (self._postings_acc, self._ub_bm25_acc),
            (self._postings_noacc, self._ub_bm25_noacc),
        ):
            ub_map.clear()
            for term, (d_arr, t_arr) in post_map.items():
                if not tombstones:
                    df = len(d_arr)
                    max_w = 0.0
                    for d, tf in zip(d_arr, t_arr):
                        w = bm25_term_score(tf, dlens[d], avgdl, n_docs, df, k1=1.2, b=0.75)
                        if w > max_w:
                            max_w = w
                    ub_map[term] = max_w
                else:
                    df = sum(1 for d in d_arr if d not in tombstones)
                    if df <= 0:
                        ub_map[term] = 0.0
                        continue
                    max_w = 0.0
                    for d, tf in zip(d_arr, t_arr):
                        if d in tombstones:
                            continue
                        w = bm25_term_score(tf, dlens[d], avgdl, n_docs, df, k1=1.2, b=0.75)
                        if w > max_w:
                            max_w = w
                    ub_map[term] = max_w

    def save(self, path: str | Path) -> None:
        """Persist compact index arrays to a binary pickle (protocol 5) cache file."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "doc_lengths": self.doc_lengths,
            "titles": self.titles,
            "tombstones": self.tombstones,
            "total_active_tokens": self._total_active_tokens,
            "active_doc_count": self._active_doc_count,
            "build_noacc": self._build_noacc,
            "postings_acc": self._postings_acc,
            "postings_noacc": self._postings_noacc,
            "ub_bm25_acc": self._ub_bm25_acc,
            "ub_bm25_noacc": self._ub_bm25_noacc,
        }
        with p.open("wb") as f:
            pickle.dump(payload, f, protocol=pickle.HIGHEST_PROTOCOL)

    @classmethod
    def load(cls, path: str | Path) -> CompactRankedIndex:
        """Load a previously saved CompactRankedIndex binary cache."""
        with Path(path).open("rb") as f:
            payload = pickle.load(f)
        idx = cls()
        idx.doc_lengths = payload["doc_lengths"]
        idx.titles = payload["titles"]
        idx.tombstones = payload["tombstones"]
        idx._total_active_tokens = payload["total_active_tokens"]
        idx._active_doc_count = payload["active_doc_count"]
        idx._build_noacc = payload["build_noacc"]
        idx._postings_acc = payload["postings_acc"]
        idx._postings_noacc = payload["postings_noacc"]
        idx._ub_bm25_acc = payload["ub_bm25_acc"]
        idx._ub_bm25_noacc = payload["ub_bm25_noacc"]
        return idx

    def delete_document(self, doc_id: int) -> None:
        """Soft-delete document via tombstone (F5)."""
        if 0 <= doc_id < len(self.doc_lengths) and doc_id not in self.tombstones:
            self.tombstones.add(doc_id)
            self._tombstones_sorted = None
            self._total_active_tokens -= self.doc_lengths[doc_id]
            self._active_doc_count -= 1
            self._ub_bm25_acc.clear()
            self._ub_bm25_noacc.clear()
            self._ub_cache.clear()

    def get_tombstones_sorted(self) -> array[int] | None:
        """Return sorted uint32 array of tombstoned doc_ids, or None when empty."""
        if not self.tombstones:
            return None
        if self._tombstones_sorted is None:
            self._tombstones_sorted = array("I", sorted(self.tombstones))
        return self._tombstones_sorted

    def get_flat_posting_arrays(
        self, term: str, accent_sensitive: bool = True
    ) -> tuple[array[int], array[int]]:
        """Return parallel (doc_ids, tfs) uint32 arrays for zero-copy C++ WAND."""
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        pair = post_map.get(term)
        if pair is None:
            return _UINT32_EMPTY, _UINT32_EMPTY
        return pair

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return normalize(text, accent_sensitive=accent_sensitive)

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        pair = post_map.get(term)
        if pair is None:
            return 0
        if not self.tombstones:
            return len(pair[0])
        ts = self.tombstones
        return sum(1 for d in pair[0] if d not in ts)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        pair = post_map.get(term)
        if pair is None:
            return []
        if not self.tombstones:
            return list(pair[0])
        ts = self.tombstones
        return [d for d in pair[0] if d not in ts]

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        # CompactRankedIndex is non-positional to keep 100k+ RAM footprint low.
        return []

    def get_active_docs(self) -> list[int]:
        if not self.tombstones:
            return list(range(len(self.doc_lengths)))
        ts = self.tombstones
        return [d for d in range(len(self.doc_lengths)) if d not in ts]

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        if not self.tombstones:
            return sorted(post_map.keys())
        ts = self.tombstones
        return sorted(t for t, (d_arr, _) in post_map.items() if any(d not in ts for d in d_arr))

    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> PostingIterator:
        d_arr, t_arr = self.get_flat_posting_arrays(term, accent_sensitive=accent_sensitive)
        return CompactPostingIterator(d_arr, t_arr, self.tombstones if self.tombstones else None)

    def get_upper_bound(
        self,
        term: str,
        model: str = "bm25",
        accent_sensitive: bool = True,
        k1: float = 1.2,
        b: float = 0.75,
    ) -> float:
        m = model.lower()
        if m == "bm25" and k1 == 1.2 and b == 0.75 and not self.tombstones:
            ub_map = self._ub_bm25_acc if accent_sensitive else self._ub_bm25_noacc
            cached = ub_map.get(term)
            if cached is not None:
                return cached

        key = (accent_sensitive, m, k1, b, term)
        cached = self._ub_cache.get(key)
        if cached is not None:
            return cached

        d_arr, t_arr = self.get_flat_posting_arrays(term, accent_sensitive=accent_sensitive)
        n_docs = self._active_doc_count
        if not d_arr or n_docs <= 0:
            self._ub_cache[key] = 0.0
            return 0.0

        ts = self.tombstones
        df = len(d_arr) if not ts else sum(1 for d in d_arr if d not in ts)
        if df <= 0:
            self._ub_cache[key] = 0.0
            return 0.0

        avgdl = self._total_active_tokens / n_docs
        dlens = self.doc_lengths
        max_w = 0.0
        if not ts:
            for d, tf in zip(d_arr, t_arr):
                w = term_score(m, tf, dlens[d], avgdl, n_docs, df, k1=k1, b=b)
                if w > max_w:
                    max_w = w
        else:
            for d, tf in zip(d_arr, t_arr):
                if d in ts:
                    continue
                w = term_score(m, tf, dlens[d], avgdl, n_docs, df, k1=k1, b=b)
                if w > max_w:
                    max_w = w

        self._ub_cache[key] = max_w
        if m == "bm25" and k1 == 1.2 and b == 0.75 and not ts:
            (self._ub_bm25_acc if accent_sensitive else self._ub_bm25_noacc)[term] = max_w
        return max_w

    def get_doc_length(self, doc_id: int) -> int:
        if 0 <= doc_id < len(self.doc_lengths):
            return self.doc_lengths[doc_id]
        return 0

    def get_avg_doc_length(self) -> float:
        if self._active_doc_count <= 0:
            return 0.0
        return self._total_active_tokens / self._active_doc_count

    def get_num_docs(self) -> int:
        return self._active_doc_count
