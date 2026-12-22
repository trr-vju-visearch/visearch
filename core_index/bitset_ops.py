class Bitset64:
    def __init__(self, num_bits: int = 0) -> None:
        self._num_bits = num_bits
        self._words: list[int] = [0] * ((num_bits + 63) >> 6)

    def _ensure(self, idx: int) -> None:
        if idx >= self._num_bits:
            self._num_bits = idx + 1
            need = (self._num_bits + 63) >> 6
            if need > len(self._words):
                self._words.extend([0] * (need - len(self._words)))

    def set(self, idx: int) -> None:
        if idx < 0:
            raise ValueError("idx phải >= 0")
        self._ensure(idx)
        self._words[idx >> 6] |= 1 << (idx & 63)

    def clear(self, idx: int) -> None:
        if idx < 0:
            raise ValueError("idx phải >= 0")
        if idx < self._num_bits:
            self._words[idx >> 6] &= ~(1 << (idx & 63))

    def clear_all(self) -> None:
        self._words = []
        self._num_bits = 0

    def contains(self, idx: int) -> bool:
        if idx < 0 or idx >= self._num_bits:
            return False
        return bool((self._words[idx >> 6] >> (idx & 63)) & 1)

    def count(self) -> int:
        return sum(w.bit_count() for w in self._words)

    @classmethod
    def from_sorted(cls, docs: list[int], universe_size: int = 0) -> "Bitset64":
        if docs and docs[0] < 0:
            raise ValueError("doc_id phải >= 0")
        bs = cls(max(universe_size, (docs[-1] + 1) if docs else 0))
        for d in docs:
            bs.set(d)
        return bs

    def to_sorted(self) -> list[int]:
        res: list[int] = []
        for wi, word in enumerate(self._words):
            base = wi << 6
            while word:
                lsb = word & -word
                res.append(base + (lsb.bit_length() - 1))
                word ^= lsb
        return res

    def __and__(self, other: "Bitset64") -> "Bitset64":
        n = min(len(self._words), len(other._words))
        out = Bitset64(0)
        out._words = [self._words[i] & other._words[i] for i in range(n)]
        out._num_bits = min(self._num_bits, other._num_bits)
        return out

    def __or__(self, other: "Bitset64") -> "Bitset64":
        n = max(len(self._words), len(other._words))
        out = Bitset64(0)
        out._words = [
            (self._words[i] if i < len(self._words) else 0)
            | (other._words[i] if i < len(other._words) else 0)
            for i in range(n)
        ]
        out._num_bits = max(self._num_bits, other._num_bits)
        return out

    def __sub__(self, other: "Bitset64") -> "Bitset64":
        out = Bitset64(0)
        out._words = [
            self._words[i] & ~(other._words[i] if i < len(other._words) else 0)
            for i in range(len(self._words))
        ]
        out._num_bits = self._num_bits
        return out

    def nbytes(self) -> int:
        return len(self._words) * 8