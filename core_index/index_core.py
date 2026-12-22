from array import array
from collections.abc import Callable
import json
import math
import os
import struct
import threading
import unicodedata

from shared.interfaces import SearchIndexInterface

from .bitset_ops import Bitset64
from .elias_fano import EliasFanoList
from .posting_iterator import NO_MORE_DOCS, ListPostingIterator, PostingIterator
from .roaring_ops import SimpleRoaringBitmap
from .set_ops import union_sorted
from .vbyte import VByteList

VALID_CODECS = ("vbyte", "elias_fano", "roaring")
_VALID_MODELS = ("bm25", "tfidf")


def _strip_vi_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _term_score(
    model: str,
    tf: int,
    doc_len: int,
    avgdl: float,
    n_docs: int,
    df: int,
    k1: float = 1.2,
    b: float = 0.75,
) -> float:
    """Khớp công thức Lucene BM25 và log TF-IDF trong vn_ranker/scoring.py."""
    if tf <= 0 or df <= 0 or n_docs <= 0:
        return 0.0
    if model == "bm25":
        safe_avgdl = avgdl if avgdl > 0.0 else 1.0
        idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
        denom = tf + k1 * (1.0 - b + b * (doc_len / safe_avgdl))
        return idf * (tf * (k1 + 1.0)) / denom
    if model == "tfidf":
        return (1.0 + math.log(tf)) * math.log(1.0 + n_docs / df)
    raise ValueError(
        f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ 'bm25', 'tfidf'."
    )


def _encode_postings(docs: list[int], codec: str):
    if codec == "elias_fano":
        return EliasFanoList(docs)
    if codec == "vbyte":
        return VByteList(docs)
    if codec == "roaring":
        return SimpleRoaringBitmap.from_sorted(docs)
    raise ValueError(f"codec không hợp lệ: {codec}")


def _posting_to_list(obj) -> list[int]:
    return obj.to_sorted() if isinstance(obj, SimpleRoaringBitmap) else obj.to_list()


def _write_codec(f, obj, codec: str) -> None:
    if codec == "vbyte":
        f.write(struct.pack("<II", obj._count, len(obj._data)))
        f.write(obj._data)
        k = len(obj._skip_docs)
        f.write(struct.pack("<I", k))
        if k:
            f.write(struct.pack(f"<{k}I", *obj._skip_docs))
            f.write(struct.pack(f"<{k}I", *obj._skip_offsets))
    elif codec == "elias_fano":
        f.write(
            struct.pack(
                "<IIIqIII",
                obj._n,
                obj._u,
                obj._l,
                obj._last,
                obj._high_nbits,
                len(obj._low_bytes),
                len(obj._high_bytes),
            )
        )
        f.write(obj._low_bytes)
        f.write(obj._high_bytes)
        k = len(obj._select0_samples)
        f.write(struct.pack("<I", k))
        if k:
            f.write(struct.pack(f"<{k}I", *obj._select0_samples))
    else:
        f.write(struct.pack("<II", obj._count, len(obj._chunks)))
        for key, c in obj._chunks.items():
            if isinstance(c, list):
                f.write(struct.pack("<IBI", key, 0, len(c)))
                if c:
                    f.write(struct.pack(f"<{len(c)}H", *c))
            else:
                wlen = len(c._words)
                f.write(struct.pack("<IBI", key, 1, wlen))
                if wlen:
                    f.write(struct.pack(f"<{wlen}Q", *c._words))


def _read_codec(f, codec: str):
    if codec == "vbyte":
        count, dlen = struct.unpack("<II", f.read(8))
        data = bytearray(f.read(dlen))
        (k,) = struct.unpack("<I", f.read(4))
        skip_docs = list(struct.unpack(f"<{k}I", f.read(4 * k))) if k else []
        skip_offs = list(struct.unpack(f"<{k}I", f.read(4 * k))) if k else []
        vb = VByteList.__new__(VByteList)
        vb._count, vb._data, vb._skip_docs, vb._skip_offsets = count, data, skip_docs, skip_offs
        return vb
    if codec == "elias_fano":
        n, u, l_bits, last, h_nbits, low_len, high_len = struct.unpack("<IIIqIII", f.read(32))
        low_b = bytearray(f.read(low_len))
        high_b = bytearray(f.read(high_len))
        (k,) = struct.unpack("<I", f.read(4))
        s0 = list(struct.unpack(f"<{k}I", f.read(4 * k))) if k else []
        ef = EliasFanoList.__new__(EliasFanoList)
        ef._n, ef._u, ef._l, ef._last = n, u, l_bits, last
        ef._high_nbits, ef._low_bytes, ef._high_bytes, ef._select0_samples = h_nbits, low_b, high_b, s0
        return ef
    count, n_chunks = struct.unpack("<II", f.read(8))
    chunks: dict[int, list[int] | Bitset64] = {}
    for _ in range(n_chunks):
        key, is_bm, length = struct.unpack("<IBI", f.read(9))
        if is_bm == 0:
            chunks[key] = list(struct.unpack(f"<{length}H", f.read(2 * length))) if length else []
        else:
            bm = Bitset64(SimpleRoaringBitmap.CONTAINER_BITS)
            bm._words = list(struct.unpack(f"<{length}Q", f.read(8 * length))) if length else []
            chunks[key] = bm
    return SimpleRoaringBitmap(chunks, count)


class _KWayMergePostingIterator(PostingIterator):
    """Hợp nhất lazy nhiều iterator nén + lọc tombstone trực tiếp, hỗ trợ skip_to() và tf()."""

    def __init__(
        self,
        sources: list[tuple[PostingIterator, Callable[[int], int]]],
        tombstones: Bitset64,
    ) -> None:
        self._sources = [(it, fn) for it, fn in sources if it.doc() != NO_MORE_DOCS]
        self._tombstones = tombstones
        self._cur: int = NO_MORE_DOCS
        self._cur_tf: int = 0
        self._advance_min()

    def _advance_min(self) -> int:
        while True:
            min_doc: int = NO_MORE_DOCS
            for it, _ in self._sources:
                d = it.doc()
                if d < min_doc:
                    min_doc = d
            if min_doc == NO_MORE_DOCS:
                self._cur = NO_MORE_DOCS
                self._cur_tf = 0
                return NO_MORE_DOCS
            is_live = not self._tombstones.contains(min_doc)
            total_tf = 0
            kept: list[tuple[PostingIterator, Callable[[int], int]]] = []
            for it, fn in self._sources:
                if it.doc() == min_doc:
                    if is_live:
                        total_tf += fn(min_doc)
                    it.next()
                if it.doc() != NO_MORE_DOCS:
                    kept.append((it, fn))
            self._sources = kept
            if is_live:
                self._cur = min_doc
                self._cur_tf = total_tf
                return min_doc

    def doc(self) -> int:
        return self._cur

    def tf(self) -> int:
        if self._cur == NO_MORE_DOCS:
            raise IndexError("PostingIterator đã kết thúc.")
        return self._cur_tf

    def next(self) -> int:
        return self._advance_min() if self._cur != NO_MORE_DOCS else NO_MORE_DOCS

    def skip_to(self, target: int) -> int:
        if self._cur == NO_MORE_DOCS or self._cur >= target:
            return self._cur
        self._sources = [
            (it, fn) for it, fn in self._sources if it.skip_to(target) != NO_MORE_DOCS
        ]
        return self._advance_min()


class _CompressedSegment:
    def __init__(self) -> None:
        self.postings: dict[str, VByteList | EliasFanoList | SimpleRoaringBitmap] = {}
        self.positions: dict[tuple[str, int], list[int]] = {}

    def save(self, path: str, codec: str) -> None:
        with open(path, "wb") as f:
            f.write(struct.pack("<I", len(self.postings)))
            for term, comp in self.postings.items():
                tb = term.encode("utf-8")
                f.write(struct.pack("<I", len(tb)))
                f.write(tb)
                _write_codec(f, comp, codec)
            f.write(struct.pack("<I", len(self.positions)))
            for (term, doc_id), plist in self.positions.items():
                tb = term.encode("utf-8")
                f.write(struct.pack("<I", len(tb)))
                f.write(tb)
                f.write(struct.pack("<II", doc_id, len(plist)))
                if plist:
                    f.write(struct.pack(f"<{len(plist)}I", *plist))

    @classmethod
    def load(cls, path: str, codec: str) -> "_CompressedSegment":
        seg = cls()
        with open(path, "rb") as f:
            (n_post,) = struct.unpack("<I", f.read(4))
            for _ in range(n_post):
                (tlen,) = struct.unpack("<I", f.read(4))
                term = f.read(tlen).decode("utf-8")
                seg.postings[term] = _read_codec(f, codec)
            (n_pos,) = struct.unpack("<I", f.read(4))
            for _ in range(n_pos):
                (tlen,) = struct.unpack("<I", f.read(4))
                term = f.read(tlen).decode("utf-8")
                doc_id, plen = struct.unpack("<II", f.read(8))
                plist = list(struct.unpack(f"<{plen}I", f.read(4 * plen))) if plen else []
                seg.positions[(term, doc_id)] = plist
        return seg


class _SideIndex:
    def __init__(self, codec: str = "elias_fano") -> None:
        self.codec = codec
        self.delta_postings: dict[str, list[int]] = {}
        self.delta_positions: dict[tuple[str, int], list[int]] = {}
        self.segments: list[_CompressedSegment] = []
        self.df_cache: dict[str, int] = {}

    def add_doc(self, doc_id: int, tokens: list[str]) -> None:
        pos_map: dict[str, list[int]] = {}
        for pos, tok in enumerate(tokens):
            pos_map.setdefault(tok, []).append(pos)
        for tok, pos_list in pos_map.items():
            self.delta_postings.setdefault(tok, []).append(doc_id)
            self.delta_positions[(tok, doc_id)] = pos_list
            self.df_cache[tok] = self.df_cache.get(tok, 0) + 1

    def mark_deleted(self, doc_terms: set[str]) -> None:
        for tok in doc_terms:
            cnt = self.df_cache.get(tok, 0) - 1
            if cnt > 0:
                self.df_cache[tok] = cnt
            else:
                self.df_cache.pop(tok, None)

    def flush_delta(self) -> None:
        if not self.delta_postings:
            return
        seg = _CompressedSegment()
        for tok, docs in self.delta_postings.items():
            seg.postings[tok] = _encode_postings(docs, self.codec)
        seg.positions = self.delta_positions
        self.segments.append(seg)
        self.delta_postings = {}
        self.delta_positions = {}

    def compact_merge(self, tombstones: Bitset64) -> None:
        self.flush_delta()
        if not self.segments:
            return
        merged_docs: dict[str, list[int]] = {}
        merged_pos: dict[tuple[str, int], list[int]] = {}
        for seg in self.segments:
            for tok, comp in seg.postings.items():
                live = [d for d in _posting_to_list(comp) if not tombstones.contains(d)]
                if live:
                    prev = merged_docs.get(tok)
                    merged_docs[tok] = union_sorted(prev, live) if prev else live
            for (tok, d), plist in seg.positions.items():
                if not tombstones.contains(d):
                    merged_pos[(tok, d)] = plist

        new_seg = _CompressedSegment()
        self.df_cache.clear()
        for tok, docs in merged_docs.items():
            new_seg.postings[tok] = _encode_postings(docs, self.codec)
            self.df_cache[tok] = len(docs)
        new_seg.positions = merged_pos
        self.segments = [new_seg]

    def rebuild_caches(self, tombstones: Bitset64) -> dict[int, set[str]]:
        self.df_cache.clear()
        doc_terms: dict[int, set[str]] = {}
        term_docs: dict[str, set[int]] = {}
        for seg in self.segments:
            for (tok, doc_id) in seg.positions:
                if not tombstones.contains(doc_id):
                    doc_terms.setdefault(doc_id, set()).add(tok)
                    term_docs.setdefault(tok, set()).add(doc_id)
        for tok, docs in term_docs.items():
            self.df_cache[tok] = len(docs)
        return doc_terms

    def iter_postings(self, term: str, tombstones: Bitset64) -> PostingIterator:
        sources: list[tuple[PostingIterator, Callable[[int], int]]] = []
        for seg in self.segments:
            comp = seg.postings.get(term)
            if comp is not None:
                seg_pos = seg.positions
                sources.append((
                    comp.iterator(),
                    lambda d, pos=seg_pos, t=term: len(pos.get((t, d), ())),
                ))
        delta = self.delta_postings.get(term)
        if delta:
            d_pos = self.delta_positions
            sources.append((
                ListPostingIterator(list(delta)),
                lambda d, pos=d_pos, t=term: len(pos.get((t, d), ())),
            ))
        return _KWayMergePostingIterator(sources, tombstones)

    def get_positions(self, term: str, doc_id: int, tombstones: Bitset64) -> list[int]:
        if tombstones.contains(doc_id):
            return []
        key = (term, doc_id)
        if key in self.delta_positions:
            return list(self.delta_positions[key])
        for seg in reversed(self.segments):
            if key in seg.positions:
                return list(seg.positions[key])
        return []


class ViSearchIndex(SearchIndexInterface):
    def __init__(
        self,
        normalizer=None,
        codec: str = "elias_fano",
        delta_threshold: int = 1000,
    ) -> None:
        if codec not in VALID_CODECS:
            raise ValueError(f"codec phải thuộc {VALID_CODECS}, nhận: {codec}")
        self._codec = codec
        self._normalizer = normalizer or self._default_normalize
        self._delta_threshold = delta_threshold
        self._next_doc_id = 0
        self._delta_doc_count = 0

        self._lock = threading.RLock()
        self._bg_thread: threading.Thread | None = None

        self._tombstones = Bitset64()
        self._active_docs: set[int] = set()
        self._doc_lengths: array = array("I")
        self._total_active_tokens: int = 0
        self._ub_cache: dict[tuple[bool, str, float, float, str], float] = {}

        self._doc_terms_accent: dict[int, set[str]] = {}
        self._doc_terms_no_accent: dict[int, set[str]] = {}

        self._accent_idx = _SideIndex(codec=codec)
        self._no_accent_idx = _SideIndex(codec=codec)

    @property
    def doc_lengths(self) -> array:
        """Mảng gọn array('I') lưu độ dài token theo doc_id (4 byte/tài liệu)."""
        return self._doc_lengths

    @staticmethod
    def _default_normalize(text: str, accent_sensitive: bool = True) -> list[str]:
        s = unicodedata.normalize("NFC", text).lower()
        if not accent_sensitive:
            s = _strip_vi_accents(s)
        return s.split()

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        return self._normalizer(text, accent_sensitive)

    def add_document(self, text: str) -> int:
        with self._lock:
            doc_id = self._next_doc_id
            self._next_doc_id += 1
            toks_acc = self.normalize(text, accent_sensitive=True)
            toks_no = self.normalize(text, accent_sensitive=False)
            self._accent_idx.add_doc(doc_id, toks_acc)
            self._no_accent_idx.add_doc(doc_id, toks_no)
            self._doc_terms_accent[doc_id] = set(toks_acc)
            self._doc_terms_no_accent[doc_id] = set(toks_no)
            doc_len = len(toks_acc)
            self._doc_lengths.append(doc_len)
            self._total_active_tokens += doc_len
            self._active_docs.add(doc_id)
            self._ub_cache.clear()
            self._delta_doc_count += 1
            if self._delta_doc_count >= self._delta_threshold:
                self.flush()
            return doc_id

    def delete_document(self, doc_id: int) -> bool:
        with self._lock:
            if doc_id not in self._active_docs:
                return False
            self._tombstones.set(doc_id)
            self._active_docs.remove(doc_id)
            if 0 <= doc_id < len(self._doc_lengths):
                self._total_active_tokens = max(
                    0, self._total_active_tokens - int(self._doc_lengths[doc_id])
                )
                self._doc_lengths[doc_id] = 0
            self._accent_idx.mark_deleted(self._doc_terms_accent.pop(doc_id, set()))
            self._no_accent_idx.mark_deleted(self._doc_terms_no_accent.pop(doc_id, set()))
            self._ub_cache.clear()
            return True

    def flush(self) -> None:
        with self._lock:
            self._accent_idx.flush_delta()
            self._no_accent_idx.flush_delta()
            self._delta_doc_count = 0

    def merge_segments(self) -> None:
        with self._lock:
            self._accent_idx.compact_merge(self._tombstones)
            self._no_accent_idx.compact_merge(self._tombstones)
            self._tombstones.clear_all()
            self._delta_doc_count = 0
            self._ub_cache.clear()

    def merge_in_background(self) -> None:
        if self._bg_thread is not None and self._bg_thread.is_alive():
            return
        self._bg_thread = threading.Thread(target=self.merge_segments, daemon=True)
        self._bg_thread.start()

    def wait_for_merge(self) -> None:
        if self._bg_thread is not None:
            self._bg_thread.join()

    def save_to_disk(self, directory: str, compact: bool = False) -> None:
        with self._lock:
            os.makedirs(directory, exist_ok=True)
            if compact:
                self.merge_segments()
            else:
                self.flush()
            for i, seg in enumerate(self._accent_idx.segments):
                seg.save(os.path.join(directory, f"seg_accent_{i}.bin"), self._codec)
            for i, seg in enumerate(self._no_accent_idx.segments):
                seg.save(os.path.join(directory, f"seg_noaccent_{i}.bin"), self._codec)
            with open(os.path.join(directory, "doc_lengths.bin"), "wb") as f:
                f.write(self._doc_lengths.tobytes())
            meta = {
                "codec": self._codec,
                "delta_threshold": self._delta_threshold,
                "next_doc_id": self._next_doc_id,
                "active_docs": sorted(self._active_docs),
                "tombstones": self._tombstones.to_sorted(),
                "n_seg_accent": len(self._accent_idx.segments),
                "n_seg_no_accent": len(self._no_accent_idx.segments),
                "doc_lengths_file": "doc_lengths.bin",
                "total_active_tokens": self._total_active_tokens,
            }
            with open(os.path.join(directory, "meta.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f)

    @classmethod
    def load_from_disk(cls, directory: str, normalizer=None) -> "ViSearchIndex":
        with open(os.path.join(directory, "meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        idx = cls(
            normalizer=normalizer,
            codec=meta["codec"],
            delta_threshold=meta["delta_threshold"],
        )
        idx._next_doc_id = meta["next_doc_id"]
        idx._active_docs = set(meta["active_docs"])
        idx._tombstones = Bitset64.from_sorted(meta["tombstones"])
        idx._accent_idx.segments = [
            _CompressedSegment.load(os.path.join(directory, f"seg_accent_{i}.bin"), idx._codec)
            for i in range(meta["n_seg_accent"])
        ]
        idx._no_accent_idx.segments = [
            _CompressedSegment.load(os.path.join(directory, f"seg_noaccent_{i}.bin"), idx._codec)
            for i in range(meta["n_seg_no_accent"])
        ]
        idx._doc_terms_accent = idx._accent_idx.rebuild_caches(idx._tombstones)
        idx._doc_terms_no_accent = idx._no_accent_idx.rebuild_caches(idx._tombstones)

        dl_path = os.path.join(directory, meta.get("doc_lengths_file", "doc_lengths.bin"))
        if os.path.exists(dl_path):
            dl = array("I")
            with open(dl_path, "rb") as f:
                dl.frombytes(f.read())
            idx._doc_lengths = dl
        else:
            dl = array("I", [0]) * idx._next_doc_id
            pos_lens: dict[tuple[str, int], int] = {}
            for seg in idx._accent_idx.segments:
                for (tok, doc_id), plist in seg.positions.items():
                    if not idx._tombstones.contains(doc_id) and doc_id < idx._next_doc_id:
                        pos_lens[(tok, doc_id)] = len(plist)
            for (_tok, doc_id), plen in pos_lens.items():
                dl[doc_id] += plen
            idx._doc_lengths = dl
        idx._total_active_tokens = sum(
            int(idx._doc_lengths[d]) for d in idx._active_docs if d < len(idx._doc_lengths)
        )
        return idx

    def _side(self, accent_sensitive: bool) -> _SideIndex:
        return self._accent_idx if accent_sensitive else self._no_accent_idx

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        with self._lock:
            return self._side(accent_sensitive).df_cache.get(term, 0)

    def get_doc_length(self, doc_id: int) -> int:
        with self._lock:
            if 0 <= doc_id < len(self._doc_lengths) and not self._tombstones.contains(doc_id):
                return int(self._doc_lengths[doc_id])
            return 0

    def get_avg_doc_length(self) -> float:
        with self._lock:
            if not self._active_docs:
                return 0.0
            return self._total_active_tokens / len(self._active_docs)

    def get_num_docs(self) -> int:
        with self._lock:
            return len(self._active_docs)

    def get_upper_bound(
        self,
        term: str,
        model: str = "bm25",
        accent_sensitive: bool = True,
        k1: float = 1.2,
        b: float = 0.75,
    ) -> float:
        m = model.lower()
        if m not in _VALID_MODELS:
            raise ValueError(
                f"Mô hình xếp hạng không hợp lệ: '{model}'. Chỉ hỗ trợ 'bm25', 'tfidf'."
            )
        with self._lock:
            key = (accent_sensitive, m, float(k1), float(b), term)
            cached = self._ub_cache.get(key)
            if cached is not None:
                return cached
            df = self._side(accent_sensitive).df_cache.get(term, 0)
            n_docs = len(self._active_docs)
            if df <= 0 or n_docs <= 0:
                self._ub_cache[key] = 0.0
                return 0.0
            avgdl = self._total_active_tokens / n_docs
            it = self._side(accent_sensitive).iter_postings(term, self._tombstones)
            max_w = 0.0
            while (d := it.doc()) != NO_MORE_DOCS:
                w = _term_score(
                    m, it.tf(), int(self._doc_lengths[d]), avgdl, n_docs, df, k1=k1, b=b
                )
                if w > max_w:
                    max_w = w
                it.next()
            self._ub_cache[key] = max_w
            return max_w

    def get_posting_iterator(
        self, term: str, accent_sensitive: bool = True
    ) -> PostingIterator:
        with self._lock:
            return self._side(accent_sensitive).iter_postings(term, self._tombstones)

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        with self._lock:
            it = self._side(accent_sensitive).iter_postings(term, self._tombstones)
            out: list[int] = []
            while (d := it.doc()) != NO_MORE_DOCS:
                out.append(d)
                it.next()
            return out

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        with self._lock:
            return self._side(accent_sensitive).get_positions(term, doc_id, self._tombstones)

    def get_active_docs(self) -> list[int]:
        with self._lock:
            return sorted(self._active_docs)

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        with self._lock:
            return sorted(self._side(accent_sensitive).df_cache.keys())

    def get_stats(self) -> dict:
        with self._lock:
            def side_stats(side: _SideIndex) -> dict:
                postings = comp_bytes = 0
                for seg in side.segments:
                    for comp in seg.postings.values():
                        postings += len(comp)
                        comp_bytes += comp.nbytes()
                for docs in side.delta_postings.values():
                    postings += len(docs)
                    comp_bytes += len(docs) * 4
                return {
                    "segments": len(side.segments),
                    "vocab": len(side.df_cache),
                    "total_postings": postings,
                    "posting_bytes": comp_bytes,
                    "bits_per_posting": round(comp_bytes * 8.0 / postings, 2) if postings else 0.0,
                }

            return {
                "codec": self._codec,
                "active_docs": len(self._active_docs),
                "deleted_docs": self._tombstones.count(),
                "total_active_tokens": self._total_active_tokens,
                "avg_doc_length": round(
                    self._total_active_tokens / len(self._active_docs), 4
                )
                if self._active_docs
                else 0.0,
                "doc_lengths_bytes": len(self._doc_lengths) * self._doc_lengths.itemsize,
                "accent": side_stats(self._accent_idx),
                "no_accent": side_stats(self._no_accent_idx),
            }