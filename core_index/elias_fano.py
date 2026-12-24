from .posting_iterator import NO_MORE_DOCS, PostingIterator


class EliasFanoList:
    """
    Elias-Fano cho n số tăng dần nghiêm ngặt trong [0, u):
    - Phần thấp: l = floor(log2(u / n)) bit.
    - Phần cao: bit 1 = phần tử, bit 0 = ranh giới thùng -> next_geq nhảy bằng select0(h - 1)
      (tương đương toán học với select1 khi đảo ngược 0/1).
    """

    SELECT0_SAMPLE = 64

    def __init__(self, docs: list[int]) -> None:
        prev = -1
        for d in docs:
            if d < 0:
                raise ValueError("doc_id phải >= 0")
            if d <= prev:
                raise ValueError("docs phải tăng dần nghiêm ngặt")
            prev = d

        self._n = len(docs)
        if self._n == 0:
            self._u = self._l = self._high_nbits = 0
            self._low_bytes = bytearray()
            self._high_bytes = bytearray()
            self._select0_samples: list[int] = []
            self._last = -1
            return

        self._last = docs[-1]
        self._u = self._last + 1
        ratio = self._u // self._n
        self._l = max(0, ratio.bit_length() - 1) if ratio > 0 else 0
        low_mask = (1 << self._l) - 1

        self._low_bytes = bytearray((self._n * self._l + 7) >> 3)
        if self._l > 0:
            for i, x in enumerate(docs):
                self._write_bits(self._low_bytes, i * self._l, self._l, x & low_mask)

        self._high_nbits = (self._last >> self._l) + self._n + 1
        self._high_bytes = bytearray((self._high_nbits + 7) >> 3)
        for i, x in enumerate(docs):
            pos = (x >> self._l) + i
            self._high_bytes[pos >> 3] |= 1 << (pos & 7)

        self._select0_samples = []
        zero_cnt = 0
        for pos in range(self._high_nbits):
            if not self._get_high_bit(pos):
                if zero_cnt % self.SELECT0_SAMPLE == 0:
                    self._select0_samples.append(pos)
                zero_cnt += 1

    @staticmethod
    def _write_bits(buf: bytearray, bit_offset: int, width: int, val: int) -> None:
        for b in range(width):
            if (val >> b) & 1:
                p = bit_offset + b
                buf[p >> 3] |= 1 << (p & 7)

    def _get_low(self, idx: int) -> int:
        if self._l == 0:
            return 0
        bit_offset = idx * self._l
        val = 0
        for b in range(self._l):
            p = bit_offset + b
            if (self._low_bytes[p >> 3] >> (p & 7)) & 1:
                val |= 1 << b
        return val

    def _get_high_bit(self, pos: int) -> int:
        return (self._high_bytes[pos >> 3] >> (pos & 7)) & 1

    def _select0(self, k: int) -> int:
        sample_idx = k // self.SELECT0_SAMPLE
        pos = self._select0_samples[sample_idx]
        rem = k - sample_idx * self.SELECT0_SAMPLE
        while rem > 0:
            pos += 1
            if not self._get_high_bit(pos):
                rem -= 1
        return pos

    def __len__(self) -> int:
        return self._n

    def total_bits(self) -> int:
        """Số bit lý thuyết chưa làm tròn byte (kiểm chứng <= 2n + n*ceil(log2(u/n)))."""
        return self._n * self._l + self._high_nbits

    def raw_nbytes(self) -> int:
        return len(self._low_bytes) + len(self._high_bytes)

    def nbytes(self) -> int:
        # Tính đủ cả bảng lấy mẫu select0 (uint32 offset = 4 byte/mẫu)
        return self.raw_nbytes() + len(self._select0_samples) * 4

    def bits_per_element(self) -> float:
        return (self.nbytes() * 8.0 / self._n) if self._n else 0.0

    def next_geq(self, target: int) -> tuple[int, int] | None:
        if self._n == 0 or target > self._last:
            return None
        if target <= 0:
            return self._value_at_scan_start(0, 0)

        h = target >> self._l
        if h == 0:
            bit_pos = idx = 0
        else:
            p0 = self._select0(h - 1)
            bit_pos = p0 + 1
            idx = (p0 + 1) - h

        while idx < self._n and bit_pos < self._high_nbits:
            if self._get_high_bit(bit_pos):
                doc_id = ((bit_pos - idx) << self._l) | self._get_low(idx)
                if doc_id >= target:
                    return idx, doc_id
                idx += 1
            bit_pos += 1
        return None

    def _value_at_scan_start(self, idx: int, bit_pos: int) -> tuple[int, int] | None:
        while bit_pos < self._high_nbits:
            if self._get_high_bit(bit_pos):
                return idx, ((bit_pos - idx) << self._l) | self._get_low(idx)
            bit_pos += 1
        return None

    def to_list(self) -> list[int]:
        res: list[int] = []
        idx = 0
        for pos in range(self._high_nbits):
            if self._get_high_bit(pos):
                res.append(((pos - idx) << self._l) | self._get_low(idx))
                idx += 1
                if idx == self._n:
                    break
        return res

    def iterator(self) -> "EliasFanoPostingIterator":
        return EliasFanoPostingIterator(self)


class EliasFanoPostingIterator(PostingIterator):
    def __init__(self, ef: EliasFanoList, tfs: list[int] | None = None) -> None:
        if tfs is not None and len(tfs) != ef._n:
            raise ValueError("tfs phải có cùng độ dài với posting list.")
        self._ef = ef
        self._tfs = tfs
        self._idx = self._bit_pos = 0
        self._cur: int = NO_MORE_DOCS
        if ef._n > 0:
            self._advance_to_next_one()

    def _advance_to_next_one(self) -> None:
        while self._bit_pos < self._ef._high_nbits:
            if self._ef._get_high_bit(self._bit_pos):
                self._cur = ((self._bit_pos - self._idx) << self._ef._l) | self._ef._get_low(self._idx)
                return
            self._bit_pos += 1
        self._cur = NO_MORE_DOCS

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
        self._bit_pos += 1
        if self._idx >= self._ef._n:
            self._cur = NO_MORE_DOCS
            return NO_MORE_DOCS
        self._advance_to_next_one()
        return self._cur

    def skip_to(self, target: int) -> int:
        if self._cur == NO_MORE_DOCS or self._cur >= target:
            return self._cur
        found = self._ef.next_geq(target)
        if found is None:
            self._idx = self._ef._n
            self._cur = NO_MORE_DOCS
            return NO_MORE_DOCS
        self._idx, self._cur = found
        self._bit_pos = (self._cur >> self._ef._l) + self._idx
        return self._cur
