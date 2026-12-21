from .bitset_ops import Bitset64
from .posting_iterator import ListPostingIterator
from .set_ops import diff_sorted, intersect_sorted, union_sorted


def _bisect_u16(arr: list[int], target: int) -> int:
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = (lo + hi) >> 1
        if arr[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    return lo


class SimpleRoaringBitmap:
    """Roaring Bitmap tự cài: array container (<=4096) & bitmap container 64-bit (>4096)."""

    ARRAY_LIMIT = 4096
    CONTAINER_BITS = 65536

    def __init__(self, chunks=None, count: int = 0) -> None:
        self._chunks: dict[int, list[int] | Bitset64] = chunks if chunks is not None else {}
        self._count = count

    @classmethod
    def from_sorted(cls, docs: list[int]) -> "SimpleRoaringBitmap":
        chunks: dict[int, list[int] | Bitset64] = {}
        cur_key: int | None = None
        buf: list[int] = []
        prev = -1

        def flush_buf(key: int, vals: list[int]) -> None:
            chunks[key] = (
                vals if len(vals) <= cls.ARRAY_LIMIT else Bitset64.from_sorted(vals, cls.CONTAINER_BITS)
            )

        for d in docs:
            if d < 0:
                raise ValueError("doc_id phải >= 0")
            if d <= prev:
                raise ValueError("docs phải tăng dần nghiêm ngặt")
            prev = d
            key, low = d >> 16, d & 0xFFFF
            if key != cur_key:
                if cur_key is not None:
                    flush_buf(cur_key, buf)
                cur_key, buf = key, [low]
            else:
                buf.append(low)
        if cur_key is not None:
            flush_buf(cur_key, buf)
        return cls(chunks, len(docs))

    @classmethod
    def _pack_bitmap(cls, bm: Bitset64) -> tuple[int, list[int] | Bitset64]:
        cnt = bm.count()
        return (cnt, bm.to_sorted()) if cnt <= cls.ARRAY_LIMIT else (cnt, bm)

    @staticmethod
    def _clone_bitmap(bm: Bitset64) -> Bitset64:
        out = Bitset64(bm._num_bits)
        out._words = list(bm._words)
        return out

    def __len__(self) -> int:
        return self._count

    def contains(self, doc_id: int) -> bool:
        if doc_id < 0:
            return False
        c = self._chunks.get(doc_id >> 16)
        if c is None:
            return False
        low = doc_id & 0xFFFF
        if isinstance(c, Bitset64):
            return c.contains(low)
        idx = _bisect_u16(c, low)
        return idx < len(c) and c[idx] == low

    def to_sorted(self) -> list[int]:
        res: list[int] = []
        for key in sorted(self._chunks):
            base = key << 16
            c = self._chunks[key]
            vals = c if isinstance(c, list) else c.to_sorted()
            res.extend(base | v for v in vals)
        return res

    def iterator(self) -> ListPostingIterator:
        return ListPostingIterator(self.to_sorted())

    def nbytes(self) -> int:
        # 8 byte header + offset mỗi container
        total = len(self._chunks) * 8
        for c in self._chunks.values():
            total += (len(c) * 2) if isinstance(c, list) else c.nbytes()
        return total

    def bits_per_element(self) -> float:
        return (self.nbytes() * 8.0 / self._count) if self._count else 0.0

    def __and__(self, other: "SimpleRoaringBitmap") -> "SimpleRoaringBitmap":
        out: dict[int, list[int] | Bitset64] = {}
        total = 0
        for key in self._chunks.keys() & other._chunks.keys():
            a, b = self._chunks[key], other._chunks[key]
            if isinstance(a, list) and isinstance(b, list):
                res = intersect_sorted(a, b)
                if res:
                    out[key] = res
                    total += len(res)
            elif isinstance(a, Bitset64) and isinstance(b, Bitset64):
                cnt, cont = self._pack_bitmap(a & b)
                if cnt:
                    out[key] = cont
                    total += cnt
            else:
                arr, bm = (a, b) if isinstance(a, list) else (b, a)
                res = [v for v in arr if bm.contains(v)]
                if res:
                    out[key] = res
                    total += len(res)
        return SimpleRoaringBitmap(out, total)

    def __or__(self, other: "SimpleRoaringBitmap") -> "SimpleRoaringBitmap":
        out: dict[int, list[int] | Bitset64] = {}
        total = 0
        for key in self._chunks.keys() | other._chunks.keys():
            a, b = self._chunks.get(key), other._chunks.get(key)
            if a is None or b is None:
                c = a if a is not None else b
                assert c is not None
                if isinstance(c, list):
                    out[key] = list(c)
                    total += len(c)
                else:
                    out[key] = self._clone_bitmap(c)
                    total += c.count()
            elif isinstance(a, list) and isinstance(b, list):
                res = union_sorted(a, b)
                out[key] = (
                    Bitset64.from_sorted(res, self.CONTAINER_BITS)
                    if len(res) > self.ARRAY_LIMIT
                    else res
                )
                total += len(res)
            elif isinstance(a, Bitset64) and isinstance(b, Bitset64):
                bm = a | b
                out[key] = bm
                total += bm.count()
            else:
                arr, bm_src = (a, b) if isinstance(a, list) else (b, a)
                bm = self._clone_bitmap(bm_src)
                for v in arr:
                    bm.set(v)
                out[key] = bm
                total += bm.count()
        return SimpleRoaringBitmap(out, total)

    def __sub__(self, other: "SimpleRoaringBitmap") -> "SimpleRoaringBitmap":
        out: dict[int, list[int] | Bitset64] = {}
        total = 0
        for key, a in self._chunks.items():
            b = other._chunks.get(key)
            if b is None:
                if isinstance(a, list):
                    out[key] = list(a)
                    total += len(a)
                else:
                    out[key] = self._clone_bitmap(a)
                    total += a.count()
            elif isinstance(a, list) and isinstance(b, list):
                res = diff_sorted(a, b)
                if res:
                    out[key] = res
                    total += len(res)
            elif isinstance(a, list) and isinstance(b, Bitset64):
                res = [v for v in a if not b.contains(v)]
                if res:
                    out[key] = res
                    total += len(res)
            elif isinstance(a, Bitset64) and isinstance(b, list):
                bm = self._clone_bitmap(a)
                for v in b:
                    bm.clear(v)
                cnt, cont = self._pack_bitmap(bm)
                if cnt:
                    out[key] = cont
                    total += cnt
            else:
                cnt, cont = self._pack_bitmap(a - b)
                if cnt:
                    out[key] = cont
                    total += cnt
        return SimpleRoaringBitmap(out, total)