from abc import ABC, abstractmethod

NO_MORE_DOCS: int = 1 << 62


class PostingIterator(ABC):
    @abstractmethod
    def doc(self) -> int:
        """Trả về doc_id hiện tại, hoặc NO_MORE_DOCS nếu đã kết thúc."""
        ...

    @abstractmethod
    def tf(self) -> int:
        """Trả về tần suất term trong doc() hiện tại; ném IndexError nếu đã kết thúc."""
        ...

    @abstractmethod
    def next(self) -> int:
        """Chuyển sang doc_id tiếp theo, hoặc NO_MORE_DOCS nếu hết."""
        ...

    @abstractmethod
    def skip_to(self, target: int) -> int:
        """Nhảy tới doc_id nhỏ nhất >= target, hoặc NO_MORE_DOCS nếu hết."""
        ...


class ListPostingIterator(PostingIterator):
    def __init__(self, docs: list[int], tfs: list[int] | None = None) -> None:
        if tfs is not None and len(tfs) != len(docs):
            raise ValueError("tfs phải có cùng độ dài với docs.")
        self._docs = docs
        self._tfs = tfs
        self._idx = 0

    def doc(self) -> int:
        return self._docs[self._idx] if self._idx < len(self._docs) else NO_MORE_DOCS

    def tf(self) -> int:
        if self._idx >= len(self._docs):
            raise IndexError("PostingIterator đã kết thúc.")
        if self._tfs is not None:
            return int(self._tfs[self._idx])
        return 1

    def next(self) -> int:
        if self._idx < len(self._docs):
            self._idx += 1
        return self.doc()

    def skip_to(self, target: int) -> int:
        n = len(self._docs)
        if self._idx >= n:
            return NO_MORE_DOCS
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