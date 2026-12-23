from .posting_iterator import NO_MORE_DOCS, PostingIterator


def _validate_strict_nonneg(docs: list[int]) -> None:
    prev = -1
    for d in docs:
        if d < 0:
            raise ValueError("doc_id phải >= 0")
        if d <= prev:
            raise ValueError("docs phải tăng dần nghiêm ngặt")
        prev = d


def vbyte_encode_int(val: int, out: bytearray) -> None:
    if val < 0:
        raise ValueError("val phải >= 0")
    while val >= 0x80:
        out.append((val & 0x7F) | 0x80)
        val >>= 7
    out.append(val)


def vbyte_decode_int(data: bytes | bytearray, pos: int) -> tuple[int, int]:
    val = shift = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


class VByteList:
    BLOCK_SIZE = 128

    def __init__(self, docs: list[int]) -> None:
        _validate_strict_nonneg(docs)
        self._count = len(docs)
        self._data = bytearray()
        self._skip_docs: list[int] = []
        self._skip_offsets: list[int] = []
        prev = 0
        for i, d in enumerate(docs):
            if i % self.BLOCK_SIZE == 0:
                self._skip_docs.append(d)
                self._skip_offsets.append(len(self._data))
                vbyte_encode_int(d, self._data)
            else:
                vbyte_encode_int(d - prev, self._data)
            prev = d

    def __len__(self) -> int:
        return self._count

    def raw_nbytes(self) -> int:
        return len(self._data)

    def nbytes(self) -> int:
        # 8 byte / skip entry: uint32 doc_id + uint32 byte offset
        return len(self._data) + len(self._skip_docs) * 8

    def bits_per_element(self) -> float:
        return (self.nbytes() * 8.0 / self._count) if self._count else 0.0

    def to_list(self) -> list[int]:
        res: list[int] = []
        pos = prev = 0
        for i in range(self._count):
            val, pos = vbyte_decode_int(self._data, pos)
            doc = val if (i % self.BLOCK_SIZE == 0) else (prev + val)
            res.append(doc)
            prev = doc
        return res

    def iterator(self) -> "VBytePostingIterator":
        return VBytePostingIterator(self)


class VBytePostingIterator(PostingIterator):
    def __init__(self, vb: VByteList, tfs: list[int] | None = None) -> None:
        if tfs is not None and len(tfs) != vb._count:
            raise ValueError("tfs phải có cùng độ dài với posting list.")
        self._vb = vb
        self._tfs = tfs
        self._idx = 0
        self._pos = 0
        self._cur: int = NO_MORE_DOCS
        if vb._count > 0:
            self._cur, self._pos = vbyte_decode_int(vb._data, 0)

    def doc(self) -> int:
        return self._cur

    def tf(self) -> int:
        if self._cur == NO_MORE_DOCS:
            raise IndexError("PostingIterator đã kết thúc.")
        if self._tfs is not None:
            return int(self._tfs[self._idx])
        return 1

    def next(self) -> int:
        if self._cur == NO_MORE_DOCS:
            return NO_MORE_DOCS
        self._idx += 1
        if self._idx >= self._vb._count:
            self._cur = NO_MORE_DOCS
            return NO_MORE_DOCS
        val, self._pos = vbyte_decode_int(self._vb._data, self._pos)
        if self._idx % self._vb.BLOCK_SIZE == 0:
            self._cur = val
        else:
            self._cur += val
        return self._cur

    def skip_to(self, target: int) -> int:
        if self._cur == NO_MORE_DOCS or self._cur >= target:
            return self._cur

        skips = self._vb._skip_docs
        lo, hi = 0, len(skips)
        while lo < hi:
            mid = (lo + hi) >> 1
            if skips[mid] <= target:
                lo = mid + 1
            else:
                hi = mid
        blk = lo - 1
        if blk > self._idx // self._vb.BLOCK_SIZE:
            self._idx = blk * self._vb.BLOCK_SIZE
            self._pos = self._vb._skip_offsets[blk]
            self._cur, self._pos = vbyte_decode_int(self._vb._data, self._pos)

        while self._cur != NO_MORE_DOCS and self._cur < target:
            self.next()
        return self._cur
