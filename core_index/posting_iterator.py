from abc import ABC, abstractmethod


class PostingIterator(ABC):
    @abstractmethod
    def doc(self) -> int | None: ...

    @abstractmethod
    def next(self) -> int | None: ...

    @abstractmethod
    def skip_to(self, target: int) -> int | None: ...


class ListPostingIterator(PostingIterator):
    def __init__(self, docs: list[int]) -> None:
        self._docs = docs
        self._idx = 0

    def doc(self) -> int | None:
        return self._docs[self._idx] if self._idx < len(self._docs) else None

    def next(self) -> int | None:
        if self._idx < len(self._docs):
            self._idx += 1
        return self.doc()

    def skip_to(self, target: int) -> int | None:
        n = len(self._docs)
        if self._idx >= n:
            return None
        if self._docs[self._idx] >= target:
            return self._docs[self._idx]

        lo, step = self._idx, 1
        while lo + step < n and self._docs[lo + step] < target:
            lo += step
            step <<= 1
        hi = min(lo + step, n - 1)
        lo += 1
        while lo <= hi:
            mid = (lo + hi) >> 1
            if self._docs[mid] < target:
                lo = mid + 1
            else:
                hi = mid - 1
        self._idx = lo
        return self.doc()