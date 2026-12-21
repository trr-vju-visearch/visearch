"""Extended ranking interfaces (PostingIterator & RankedIndexInterface) for TV3 WAND/BM25.

Inherits from shared.interfaces.SearchIndexInterface without modifying TV2's contract.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from shared.interfaces import SearchIndexInterface

NO_MORE_DOCS: int = 1 << 62


class PostingIterator(ABC):
    """Cursor over an ascending posting list (with tombstones already filtered out)."""

    @abstractmethod
    def doc(self) -> int:
        """Return current doc_id, or NO_MORE_DOCS when exhausted."""
        raise NotImplementedError

    @abstractmethod
    def tf(self) -> int:
        """Return term frequency inside current doc(); undefined if exhausted."""
        raise NotImplementedError

    @abstractmethod
    def next(self) -> int:
        """Advance to the next active doc_id and return it (or NO_MORE_DOCS)."""
        raise NotImplementedError

    @abstractmethod
    def skip_to(self, target: int) -> int:
        """Advance to the smallest active doc_id >= target and return it (or NO_MORE_DOCS)."""
        raise NotImplementedError


class RankedIndexInterface(SearchIndexInterface, ABC):
    """Search index contract extended with statistics & upper bounds required by WAND (F3, T5)."""

    @abstractmethod
    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> PostingIterator:
        """Return a PostingIterator positioned at the first active doc containing term."""
        raise NotImplementedError

    @abstractmethod
    def get_upper_bound(
        self,
        term: str,
        model: str = "bm25",
        accent_sensitive: bool = True,
        k1: float = 1.2,
        b: float = 0.75,
    ) -> float:
        """Return precomputed max_{d in I(t)} w(t, d) >= 0 for the active index."""
        raise NotImplementedError

    @abstractmethod
    def get_doc_length(self, doc_id: int) -> int:
        """Return token length |d| for doc_id."""
        raise NotImplementedError

    @abstractmethod
    def get_avg_doc_length(self) -> float:
        """Return average document length avgdl across active documents."""
        raise NotImplementedError

    @abstractmethod
    def get_num_docs(self) -> int:
        """Return number of active (non-deleted) documents N."""
        raise NotImplementedError
