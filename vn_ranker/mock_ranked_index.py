"""In-memory RankedIndexInterface implementation for standalone testing & integration."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict

from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .normalizer import normalize
from .scoring import term_score


class ListPostingIterator(PostingIterator):
    """Ascending posting list iterator skipping tombstones with bisect_left skip_to."""

    def __init__(
        self, doc_ids: list[int], tfs: list[int], tombstones: set[int]
    ) -> None:
        self._doc_ids = doc_ids
        self._tfs = tfs
        self._tombstones = tombstones
        self._len = len(doc_ids)
        self._idx = 0
        self._skip_deleted()

    def _skip_deleted(self) -> None:
        if not self._tombstones:
            return
        while self._idx < self._len and self._doc_ids[self._idx] in self._tombstones:
            self._idx += 1

    def doc(self) -> int:
        if self._idx >= self._len:
            return NO_MORE_DOCS
        return self._doc_ids[self._idx]

    def tf(self) -> int:
        if self._idx >= self._len:
            raise IndexError("PostingIterator đã kết thúc.")
        return self._tfs[self._idx]

    def next(self) -> int:
        if self._idx >= self._len:
            return NO_MORE_DOCS
        self._idx += 1
        self._skip_deleted()
        return self.doc()

    def skip_to(self, target: int) -> int:
        if self._idx >= self._len:
            return NO_MORE_DOCS
        if self._doc_ids[self._idx] >= target:
            return self._doc_ids[self._idx]
        self._idx = bisect_left(self._doc_ids, target, lo=self._idx)
        self._skip_deleted()
        return self.doc()


class MockRankedIndex(RankedIndexInterface):
    """Full in-memory index supporting both TV2 Boolean/Phrase and TV3 BM25/TF-IDF/WAND."""

    def __init__(self, docs: dict[int, str] | None = None) -> None:
        self.docs: dict[int, str] = {}
        self.doc_lengths: dict[int, int] = {}
        self.tombstones: set[int] = set()
        self._total_active_tokens: int = 0
        self._active_doc_count: int = 0

        self._postings_acc: dict[str, list[int]] = defaultdict(list)
        self._tfs_acc: dict[str, list[int]] = defaultdict(list)
        self._pos_acc: dict[tuple[str, int], list[int]] = {}

        self._postings_noacc: dict[str, list[int]] = defaultdict(list)
        self._tfs_noacc: dict[str, list[int]] = defaultdict(list)
        self._pos_noacc: dict[tuple[str, int], list[int]] = {}

        self._ub_cache: dict[tuple[bool, str, float, float, str], float] = {}

        if docs:
            for doc_id in sorted(docs.keys()):
                self.add_document(doc_id, docs[doc_id])

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return normalize(text, accent_sensitive=accent_sensitive)

    def _insert_posting(
        self,
        post_map: dict[str, list[int]],
        tf_map: dict[str, list[int]],
        term: str,
        doc_id: int,
        tf: int,
    ) -> None:
        p_list = post_map[term]
        t_list = tf_map[term]
        if not p_list or doc_id > p_list[-1]:
            p_list.append(doc_id)
            t_list.append(tf)
            return
        pos = bisect_left(p_list, doc_id)
        if pos < len(p_list) and p_list[pos] == doc_id:
            t_list[pos] = tf
        else:
            p_list.insert(pos, doc_id)
            t_list.insert(pos, tf)

    def add_document(self, doc_id: int, content: str) -> None:
        if doc_id < 0:
            raise ValueError(f"doc_id phải là số nguyên không âm, nhận {doc_id}.")
        if doc_id in self.docs:
            self.delete_document(doc_id)
            self._remove_doc_terms(doc_id)

        self.docs[doc_id] = content
        self.tombstones.discard(doc_id)

        tokens_acc = self.normalize(content, accent_sensitive=True)
        tokens_noacc = self.normalize(content, accent_sensitive=False)

        doc_len = len(tokens_acc)
        self.doc_lengths[doc_id] = doc_len
        self._total_active_tokens += doc_len
        self._active_doc_count += 1

        for tokens, post_map, tf_map, pos_map in (
            (tokens_acc, self._postings_acc, self._tfs_acc, self._pos_acc),
            (tokens_noacc, self._postings_noacc, self._tfs_noacc, self._pos_noacc),
        ):
            term_positions: dict[str, list[int]] = defaultdict(list)
            for idx, tok in enumerate(tokens):
                term_positions[tok].append(idx)
            counts = Counter(tokens)
            for tok, tf in counts.items():
                pos_map[(tok, doc_id)] = term_positions[tok]
                self._insert_posting(post_map, tf_map, tok, doc_id, tf)

        self._ub_cache.clear()

    def _remove_doc_terms(self, doc_id: int) -> None:
        old_content = self.docs.pop(doc_id, None)
        if old_content is None:
            return
        self.doc_lengths.pop(doc_id, None)
        for accent_sensitive, post_map, tf_map, pos_map in (
            (True, self._postings_acc, self._tfs_acc, self._pos_acc),
            (False, self._postings_noacc, self._tfs_noacc, self._pos_noacc),
        ):
            for tok in set(self.normalize(old_content, accent_sensitive=accent_sensitive)):
                pos_map.pop((tok, doc_id), None)
                p_list = post_map.get(tok)
                if not p_list:
                    continue
                pos = bisect_left(p_list, doc_id)
                if pos < len(p_list) and p_list[pos] == doc_id:
                    p_list.pop(pos)
                    tf_map[tok].pop(pos)

    def delete_document(self, doc_id: int) -> None:
        """Soft-delete document via tombstone (F5)."""
        if doc_id in self.docs and doc_id not in self.tombstones:
            self.tombstones.add(doc_id)
            self._total_active_tokens -= self.doc_lengths[doc_id]
            self._active_doc_count -= 1
            self._ub_cache.clear()

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        p_list = post_map.get(term)
        if not p_list:
            return 0
        if not self.tombstones:
            return len(p_list)
        return sum(1 for d in p_list if d not in self.tombstones)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        p_list = post_map.get(term, [])
        if not self.tombstones:
            return list(p_list)
        return [d for d in p_list if d not in self.tombstones]

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        if doc_id in self.tombstones:
            return []
        pos_map = self._pos_acc if accent_sensitive else self._pos_noacc
        return list(pos_map.get((term, doc_id), []))

    def get_active_docs(self) -> list[int]:
        return sorted(d for d in self.docs if d not in self.tombstones)

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        if not self.tombstones:
            return sorted(t for t, p in post_map.items() if p)
        return sorted(
            t for t, p in post_map.items() if any(d not in self.tombstones for d in p)
        )

    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> PostingIterator:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        tf_map = self._tfs_acc if accent_sensitive else self._tfs_noacc
        return ListPostingIterator(
            post_map.get(term, []), tf_map.get(term, []), self.tombstones
        )

    def get_upper_bound(
        self,
        term: str,
        model: str = "bm25",
        accent_sensitive: bool = True,
        k1: float = 1.2,
        b: float = 0.75,
    ) -> float:
        key = (accent_sensitive, model.lower(), k1, b, term)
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
                model, it.tf(), self.doc_lengths[d], avgdl, n_docs, df, k1=k1, b=b
            )
            if w > max_w:
                max_w = w
            it.next()

        self._ub_cache[key] = max_w
        return max_w

    def get_doc_length(self, doc_id: int) -> int:
        return self.doc_lengths.get(doc_id, 0)

    def get_avg_doc_length(self) -> float:
        if self._active_doc_count <= 0:
            return 0.0
        return self._total_active_tokens / self._active_doc_count

    def get_num_docs(self) -> int:
        return self._active_doc_count
