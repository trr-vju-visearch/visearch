import argparse
import json
import os
import platform
import random
import sys
import tempfile
import time
from datetime import datetime, timezone

from core_index.bitset_ops import Bitset64
from core_index.elias_fano import EliasFanoList
from core_index.index_core import ViSearchIndex
from core_index.posting_iterator import ListPostingIterator
from core_index.roaring_ops import SimpleRoaringBitmap
from core_index.set_ops import (
    diff_sorted,
    intersect_galloping,
    intersect_sorted,
    union_sorted,
)
from core_index.vbyte import VByteList


from core_index import NO_MORE_DOCS


def _time_ms(fn, repeats: int = 10):
    """Chạy 1 lượt warmup để kiểm chứng kết quả rồi đo trung bình theo ms."""
    result = fn()
    start = time.perf_counter()
    for _ in range(repeats):
        fn()
    elapsed_ms = (time.perf_counter() - start) * 1000.0 / repeats
    return result, elapsed_ms


def _skip_ground_truth(docs: list[int], targets: list[int]) -> list[int | None]:
    res: list[int | None] = []
    idx, n = 0, len(docs)
    for t in targets:
        while idx < n and docs[idx] < t:
            idx += 1
        res.append(docs[idx] if idx < n else None)
    return res


def _dir_size_bytes(directory: str) -> int:
    total = 0
    for root, _, files in os.walk(directory):
        for name in files:
            total += os.path.getsize(os.path.join(root, name))
    return total


def _make_vietnamese_corpus(
    num_docs: int, doc_len: int, seed: int
) -> list[str]:
    rng = random.Random(seed)
    vocab = [
        "toán", "toàn", "rời", "rạc", "việt", "nam", "máy", "tìm", "kiếm", "chỉ",
        "mục", "ngược", "đường", "đi", "dương", "bàn", "bạn", "bán", "học", "thuật",
        "cơ", "sở", "dữ", "liệu", "nén", "mã", "hóa", "bộ", "nhớ", "truy",
        "vấn", "tài", "chính", "đánh", "dấu", "từ", "vựng", "tần", "suất", "vị",
        "trí", "cụm", "đoạn", "phân", "tích", "hiệu", "năng", "thời", "gian", "chạy",
        "tốc", "độ", "chuẩn", "tách", "ký", "tự", "chuỗi", "mảng", "tập", "hợp",
        "giao", "phép", "toán", "cấu", "trúc", "cây", "đồ", "thị", "lưu", "trữ",
        "đĩa", "tệp", "hệ", "thống", "mạng", "giao", "diện", "kiểm", "thử", "so",
        "sánh", "báo", "cáo", "kết", "quả", "mô", "hình", "chính", "xác", "độ",
        "phủ", "xử", "lý", "nhanh", "chậm", "bền", "vững", "mở", "rộng", "gộp",
    ]
    # Phân phối giống Zipf để tạo cả từ rất phổ biến lẫn từ hiếm
    weights = [1.0 / ((i + 1) ** 1.05) for i in range(len(vocab))]
    return [" ".join(rng.choices(vocab, weights=weights, k=doc_len)) for _ in range(num_docs)]


def bench_set_ops(seed: int, repeats: int) -> list[dict]:
    rng = random.Random(seed)
    universe = 200_000
    cases = [
        ("balanced_10k_10k", 10_000, 10_000),
        ("skew_1k_10k", 1_000, 10_000),
        ("skew_100_10k", 100, 10_000),
        ("skew_50_50k", 50, 50_000),
    ]
    rows: list[dict] = []
    for name, na, nb in cases:
        a = sorted(rng.sample(range(universe), na))
        b = sorted(rng.sample(range(universe), nb))
        bs_a, bs_b = Bitset64.from_sorted(a, universe), Bitset64.from_sorted(b, universe)
        rb_a, rb_b = SimpleRoaringBitmap.from_sorted(a), SimpleRoaringBitmap.from_sorted(b)

        r_lin, ms_lin = _time_ms(lambda: intersect_sorted(a, b), repeats)
        r_gal, ms_gal = _time_ms(lambda: intersect_galloping(a, b), repeats)
        r_bs_and, ms_bs_and = _time_ms(lambda: bs_a & bs_b, repeats)
        r_rb_and, ms_rb_and = _time_ms(lambda: rb_a & rb_b, repeats)

        r_u_lin, ms_u_lin = _time_ms(lambda: union_sorted(a, b), repeats)
        r_u_bs, ms_u_bs = _time_ms(lambda: bs_a | bs_b, repeats)
        r_u_rb, ms_u_rb = _time_ms(lambda: rb_a | rb_b, repeats)
        r_d_lin, ms_d_lin = _time_ms(lambda: diff_sorted(a, b), repeats)

        assert r_lin == r_gal == r_bs_and.to_sorted() == r_rb_and.to_sorted()
        assert len(r_u_lin) == r_u_bs.count() == len(r_u_rb)
        assert r_d_lin == (bs_a - bs_b).to_sorted() == (rb_a - rb_b).to_sorted()

        rows.append(
            {
                "case": name,
                "universe": universe,
                "len_a": na,
                "len_b": nb,
                "intersect_size": len(r_lin),
                "intersect_sorted_ms": round(ms_lin, 4),
                "intersect_galloping_ms": round(ms_gal, 4),
                "galloping_speedup_vs_linear": round(ms_lin / ms_gal, 2) if ms_gal > 0 else 0.0,
                "bitset_and_ms": round(ms_bs_and, 4),
                "roaring_and_ms": round(ms_rb_and, 4),
                "union_sorted_ms": round(ms_u_lin, 4),
                "bitset_or_ms": round(ms_u_bs, 4),
                "roaring_or_ms": round(ms_u_rb, 4),
                "diff_sorted_ms": round(ms_d_lin, 4),
            }
        )
    return rows


def bench_compression(seed: int, repeats: int) -> list[dict]:
    rng = random.Random(seed + 1)
    universe = 131_072
    cases = [
        ("sparse_0.1pct", sorted(rng.sample(range(universe), 131))),
        ("low_1pct", sorted(rng.sample(range(universe), 1_311))),
        ("mid_5pct", sorted(rng.sample(range(universe), 6_554))),
        ("dense_10pct", sorted(rng.sample(range(universe), 13_107))),
        ("very_dense_50pct", sorted(rng.sample(range(universe), 65_536))),
        (
            "clustered_mixed",
            sorted(list(range(1_000, 6_000)) + rng.sample(range(65_536, universe), 64)),
        ),
    ]
    targets = sorted(rng.sample(range(universe + 100), 200))

    rows: list[dict] = []
    for name, docs in cases:
        n = len(docs)
        bs, _ = _time_ms(lambda: Bitset64.from_sorted(docs, universe), 3)
        rb, _ = _time_ms(lambda: SimpleRoaringBitmap.from_sorted(docs), 3)
        vb, _ = _time_ms(lambda: VByteList(docs), 3)
        ef, _ = _time_ms(lambda: EliasFanoList(docs), 3)

        ef_bound_bits = 2 * n + n * ((docs[-1] // n).bit_length())
        assert ef.total_bits() <= ef_bound_bits

        _, bs_dec_ms = _time_ms(bs.to_sorted, repeats)
        rb_dec, rb_dec_ms = _time_ms(rb.to_sorted, repeats)
        vb_dec, vb_dec_ms = _time_ms(vb.to_list, repeats)
        ef_dec, ef_dec_ms = _time_ms(ef.to_list, repeats)
        assert rb_dec == docs and vb_dec == docs and ef_dec == docs

        truth_skip = _skip_ground_truth(docs, targets)

        def run_skip(it_factory):
            it = it_factory()
            return [None if (d := it.skip_to(t)) == NO_MORE_DOCS else d for t in targets]

        s_list, list_skip_ms = _time_ms(lambda: run_skip(lambda: ListPostingIterator(docs)), repeats)
        s_vb, vb_skip_ms = _time_ms(lambda: run_skip(vb.iterator), repeats)
        s_ef, ef_skip_ms = _time_ms(lambda: run_skip(ef.iterator), repeats)
        assert s_list == truth_skip and s_vb == truth_skip and s_ef == truth_skip

        _, bs_probe_ms = _time_ms(lambda: sum(bs.contains(t) for t in targets), repeats)
        _, rb_probe_ms = _time_ms(lambda: sum(rb.contains(t) for t in targets), repeats)

        rows.append(
            {
                "case": name,
                "n": n,
                "universe": universe,
                "raw_u32_bytes": n * 4,
                "raw_u32_bpe": 32.0,
                "bitset_bytes": bs.nbytes(),
                "bitset_bpe": round(bs.nbytes() * 8.0 / n, 2),
                "roaring_bytes": rb.nbytes(),
                "roaring_bpe": round(rb.bits_per_element(), 2),
                "vbyte_raw_bytes": vb.raw_nbytes(),
                "vbyte_bytes": vb.nbytes(),
                "vbyte_bpe": round(vb.bits_per_element(), 2),
                "elias_fano_raw_bytes": ef.raw_nbytes(),
                "elias_fano_bytes": ef.nbytes(),
                "elias_fano_bpe": round(ef.bits_per_element(), 2),
                "elias_fano_total_bits": ef.total_bits(),
                "elias_fano_theory_bound_bits": ef_bound_bits,
                "decode_ms": {
                    "bitset": round(bs_dec_ms, 4),
                    "roaring": round(rb_dec_ms, 4),
                    "vbyte": round(vb_dec_ms, 4),
                    "elias_fano": round(ef_dec_ms, 4),
                },
                "skip_200_ms": {
                    "list_galloping": round(list_skip_ms, 4),
                    "vbyte": round(vb_skip_ms, 4),
                    "elias_fano": round(ef_skip_ms, 4),
                },
                "contains_200_ms": {
                    "bitset": round(bs_probe_ms, 4),
                    "roaring": round(rb_probe_ms, 4),
                },
            }
        )
    return rows


def bench_index_e2e(
    seed: int, num_docs: int, doc_len: int, delta_threshold: int
) -> list[dict]:
    corpus = _make_vietnamese_corpus(num_docs, doc_len, seed + 2)
    rng = random.Random(seed + 3)
    delete_ids = rng.sample(range(num_docs), max(1, num_docs // 10))
    skip_targets = sorted(rng.sample(range(num_docs), min(100, num_docs)))

    rows: list[dict] = []
    for codec in ("vbyte", "elias_fano", "roaring"):
        idx = ViSearchIndex(codec=codec, delta_threshold=delta_threshold)
        t0 = time.perf_counter()
        for text in corpus:
            idx.add_document(text)
        idx.flush()
        build_ms = (time.perf_counter() - t0) * 1000.0
        stats_before_merge = idx.get_stats()

        t0 = time.perf_counter()
        for d in delete_ids:
            idx.delete_document(d)
        delete_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        idx.merge_segments()
        merge_ms = (time.perf_counter() - t0) * 1000.0
        stats_after_merge = idx.get_stats()
        assert stats_after_merge["deleted_docs"] == 0

        vocab = idx.get_vocabulary(accent_sensitive=True)
        freq_term = max(vocab, key=lambda t: idx.get_df(t, True))
        rare_candidates = [t for t in vocab if idx.get_df(t, True) >= 5]
        rare_term = (
            min(rare_candidates, key=lambda t: idx.get_df(t, True))
            if rare_candidates
            else min(vocab, key=lambda t: idx.get_df(t, True))
        )

        _, freq_postings_ms = _time_ms(lambda: idx.get_postings(freq_term, True), 10)
        _, rare_postings_ms = _time_ms(lambda: idx.get_postings(rare_term, True), 10)

        def skip_freq():
            it = idx.get_posting_iterator(freq_term, True)
            return sum(1 for t in skip_targets if it.skip_to(t) != NO_MORE_DOCS)

        _, freq_skip_ms = _time_ms(skip_freq, 10)

        with tempfile.TemporaryDirectory() as tmp:
            t0 = time.perf_counter()
            idx.save_to_disk(tmp, compact=False)
            save_ms = (time.perf_counter() - t0) * 1000.0
            disk_bytes = _dir_size_bytes(tmp)

            t0 = time.perf_counter()
            reloaded = ViSearchIndex.load_from_disk(tmp)
            load_ms = (time.perf_counter() - t0) * 1000.0
            assert reloaded.get_active_docs() == idx.get_active_docs()

        rows.append(
            {
                "codec": codec,
                "num_docs": num_docs,
                "doc_len": doc_len,
                "delta_threshold": delta_threshold,
                "build_ms": round(build_ms, 2),
                "docs_per_sec": round(num_docs / (build_ms / 1000.0), 1),
                "delete_10pct_ms": round(delete_ms, 2),
                "merge_ms": round(merge_ms, 2),
                "save_ms": round(save_ms, 2),
                "load_ms": round(load_ms, 2),
                "disk_bytes": disk_bytes,
                "disk_kb": round(disk_bytes / 1024.0, 2),
                "segments_before_merge": stats_before_merge["accent"]["segments"],
                "stats_after_merge": stats_after_merge,
                "query_probes": {
                    "freq_term": freq_term,
                    "freq_df": idx.get_df(freq_term, True),
                    "freq_postings_ms": round(freq_postings_ms, 4),
                    "freq_skip_100_ms": round(freq_skip_ms, 4),
                    "rare_term": rare_term,
                    "rare_df": idx.get_df(rare_term, True),
                    "rare_postings_ms": round(rare_postings_ms, 4),
                },
            }
        )
    return rows


def _print_summary(report: dict) -> None:
    print("=== 1. Set Ops (ms) ===")
    print(f"{'case':<18} {'lin':>8} {'gallop':>8} {'speedup':>8} {'bs&':>8} {'rb&':>8}")
    for r in report["set_ops"]:
        print(
            f"{r['case']:<18} {r['intersect_sorted_ms']:>8.4f} {r['intersect_galloping_ms']:>8.4f} "
            f"{r['galloping_speedup_vs_linear']:>7.2f}x {r['bitset_and_ms']:>8.4f} {r['roaring_and_ms']:>8.4f}"
        )

    print("\n=== 2. Compression (bits/element, đã tính metadata/skip/select0) ===")
    print(f"{'case':<18} {'n':>7} {'raw':>6} {'bitset':>8} {'roaring':>8} {'vbyte':>8} {'ef':>8}")
    for r in report["compression"]:
        print(
            f"{r['case']:<18} {r['n']:>7} {r['raw_u32_bpe']:>6.1f} {r['bitset_bpe']:>8.2f} "
            f"{r['roaring_bpe']:>8.2f} {r['vbyte_bpe']:>8.2f} {r['elias_fano_bpe']:>8.2f}"
        )

    print("\n=== 3. ViSearchIndex E2E ===")
    print(f"{'codec':<12} {'build_ms':>9} {'merge_ms':>9} {'disk_kb':>9} {'bpp(acc)':>9} {'freq_ms':>9} {'skip_ms':>9}")
    for r in report["index_e2e"]:
        bpp = r["stats_after_merge"]["accent"]["bits_per_posting"]
        qp = r["query_probes"]
        print(
            f"{r['codec']:<12} {r['build_ms']:>9.2f} {r['merge_ms']:>9.2f} {r['disk_kb']:>9.2f} "
            f"{bpp:>9.2f} {qp['freq_postings_ms']:>9.4f} {qp['freq_skip_100_ms']:>9.4f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark TV1 (core_index) — xuất JSON phục vụ R4/R8.")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--docs", type=int, default=2000)
    parser.add_argument("--doc-len", type=int, default=20)
    parser.add_argument("--delta-threshold", type=int, default=500)
    parser.add_argument("--out", type=str, default="benchmarks/results_member1.json")
    args = parser.parse_args()

    report = {
        "meta": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "seed": args.seed,
            "repeats": args.repeats,
            "docs": args.docs,
            "doc_len": args.doc_len,
            "delta_threshold": args.delta_threshold,
        },
        "set_ops": bench_set_ops(args.seed, args.repeats),
        "compression": bench_compression(args.seed, args.repeats),
        "index_e2e": bench_index_e2e(args.seed, args.docs, args.doc_len, args.delta_threshold),
    }

    _print_summary(report)
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\nĐã xuất kết quả benchmark JSON tại: {args.out}")


if __name__ == "__main__":
    main()