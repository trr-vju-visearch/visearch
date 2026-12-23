import argparse
import gc
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tracemalloc

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core_index import NO_MORE_DOCS, ViSearchIndex


def _get_rss_mb() -> tuple[float, float]:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        c = PROCESS_MEMORY_COUNTERS()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = k32.GetCurrentProcess()
        psapi = ctypes.windll.psapi
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(c), c.cb):
            return (0.0, 0.0)
        return (
            c.WorkingSetSize / (1024 * 1024),
            c.PeakWorkingSetSize / (1024 * 1024),
        )
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    scale = (1024 * 1024) if sys.platform == "darwin" else 1024
    return (rss / scale, rss / scale)


def _iter_texts(path: Path, limit: int = 0):
    opener = gzip.open if path.suffix == ".gz" else open
    count = 0
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            text = rec.get("text") or rec.get("content") or rec.get("body") or ""
            if count == 0 and not text:
                raise ValueError(
                    f"Không tìm thấy trường văn bản trong bản ghi đầu: keys={list(rec.keys())}"
                )
            yield text
            count += 1
            if limit > 0 and count >= limit:
                break


def _dir_size_bytes(directory: str) -> int:
    total = 0
    for root, _, files in os.walk(directory):
        for fn in files:
            total += os.path.getsize(os.path.join(root, fn))
    return total


def _percentile_ms(samples: list[float], p: float) -> float:
    if not samples:
        return 0.0
    s = sorted(samples)
    k = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[k], 4)


def run_one_codec(corpus_path: Path, codec: str, limit: int, delta_threshold: int) -> dict:
    gc.collect()
    rss_before, _ = _get_rss_mb()
    tracemalloc.start()

    idx = ViSearchIndex(codec=codec, delta_threshold=delta_threshold)
    t0 = time.perf_counter()
    n_docs = 0
    for text in _iter_texts(corpus_path, limit=limit):
        idx.add_document(text)
        n_docs += 1
        if n_docs % 10000 == 0:
            cur_rss, peak_rss = _get_rss_mb()
            print(
                f"  [{codec}] Đã nạp {n_docs:,} văn bản | RSS hiện tại={cur_rss:.1f} MB | đỉnh={peak_rss:.1f} MB",
                flush=True,
            )
    idx.merge_segments()
    build_s = time.perf_counter() - t0

    heap_cur, heap_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after, rss_peak = _get_rss_mb()

    stats = idx.get_stats()
    vocab = idx.get_vocabulary(accent_sensitive=True)
    sample_terms = sorted(vocab, key=lambda t: idx.get_df(t, True), reverse=True)[:50]
    post_ms, ub_ms, skip_ms = [], [], []
    for t in sample_terms:
        t1 = time.perf_counter()
        docs = idx.get_postings(t, True)
        post_ms.append((time.perf_counter() - t1) * 1000.0)

        t2 = time.perf_counter()
        idx.get_upper_bound(t, model="bm25", accent_sensitive=True)
        ub_ms.append((time.perf_counter() - t2) * 1000.0)

        if docs:
            targets = docs[:: max(1, len(docs) // 10)][:10]
            t3 = time.perf_counter()
            it = idx.get_posting_iterator(t, True)
            for tgt in targets:
                if it.skip_to(tgt) == NO_MORE_DOCS:
                    break
            skip_ms.append((time.perf_counter() - t3) * 1000.0)

    with tempfile.TemporaryDirectory() as tmpdir:
        idx.save_to_disk(tmpdir, compact=True)
        disk_mb = _dir_size_bytes(tmpdir) / (1024 * 1024)

    return {
        "codec": codec,
        "docs": n_docs,
        "avg_doc_length": stats["avg_doc_length"],
        "build_sec_with_tracemalloc": round(build_s, 2),
        "rss_before_mb": round(rss_before, 2),
        "rss_after_mb": round(rss_after, 2),
        "rss_peak_mb": round(rss_peak, 2),
        "heap_cur_mb": round(heap_cur / (1024 * 1024), 2),
        "heap_peak_mb": round(heap_peak / (1024 * 1024), 2),
        "doc_lengths_mb": round(stats["doc_lengths_bytes"] / (1024 * 1024), 3),
        "disk_mb": round(disk_mb, 2),
        "accent_vocab": stats["accent"]["vocab"],
        "accent_postings": stats["accent"]["total_postings"],
        "accent_posting_mb": round(stats["accent"]["posting_bytes"] / (1024 * 1024), 2),
        "accent_bpp": stats["accent"]["bits_per_posting"],
        "no_accent_bpp": stats["no_accent"]["bits_per_posting"],
        "postings_p50_ms": _percentile_ms(post_ms, 50),
        "postings_p95_ms": _percentile_ms(post_ms, 95),
        "ub_p50_ms": _percentile_ms(ub_ms, 50),
        "ub_p95_ms": _percentile_ms(ub_ms, 95),
        "skip_p50_ms": _percentile_ms(skip_ms, 50),
        "skip_p95_ms": _percentile_ms(skip_ms, 95),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", default="data/corpus_100k.jsonl.gz")
    p.add_argument("--codec", default="elias_fano", choices=("vbyte", "elias_fano", "roaring", "all"))
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--delta-threshold", type=int, default=5000)
    p.add_argument("--json-out", default="")
    args = p.parse_args()

    corpus_path = Path(args.corpus)
    if not corpus_path.exists():
        print(f"Chưa tìm thấy file dữ liệu: {corpus_path}")
        print("Xin file corpus_100k.jsonl.gz từ nhóm hoặc tải bằng:")
        print("  python -m vn_ranker.corpus --output-dir data --target 100000")
        sys.exit(1)

    if args.codec == "all":
        results = []
        for c in ("vbyte", "elias_fano", "roaring"):
            print(f"\n=== Đang đo codec: {c} ===", flush=True)
            with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
                tmp_json = tf.name
            try:
                subprocess.run(
                    [
                        sys.executable, "-X", "utf8", __file__,
                        "--corpus", str(corpus_path),
                        "--codec", c,
                        "--limit", str(args.limit),
                        "--delta-threshold", str(args.delta_threshold),
                        "--json-out", tmp_json,
                    ],
                    check=True,
                )
                with open(tmp_json, "r", encoding="utf-8") as f:
                    results.append(json.load(f))
            finally:
                if os.path.exists(tmp_json):
                    os.remove(tmp_json)
        print("\n=== TỔNG HỢP (JSON) ===")
        print(json.dumps(results, ensure_ascii=False, indent=2))
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    res = run_one_codec(corpus_path, args.codec, args.limit, args.delta_threshold)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()