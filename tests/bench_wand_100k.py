"""N3 Benchmark: Top-10 BM25/WAND latency, pruning ratio, and exactness on 100,000+ docs."""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path

import psutil

from vn_ranker.compact_index import CompactRankedIndex
from vn_ranker.normalizer import normalize
from vn_ranker.wand import WandStats, exhaustive_search, wand_search

BENCHMARK_QUERIES: list[tuple[str, bool]] = [
    # Legal domain (accented)
    ("luật doanh nghiệp nhà nước", True),
    ("bộ luật dân sự việt nam", True),
    ("nghị định chính phủ thuế thu nhập", True),
    ("hiến pháp cộng hòa xã hội chủ nghĩa", True),
    ("quyền và nghĩa vụ công dân", True),
    ("pháp luật về đất đai", True),
    ("thông tư hướng dẫn thực hiện", True),
    ("nghị quyết quốc hội khóa", True),
    ("xử lý vi phạm hành chính", True),
    ("bộ luật hình sự điều khoản", True),
    ("quyết định thủ tướng chính phủ", True),
    ("tòa án nhân dân tối cao", True),
    ("viện kiểm sát nhân dân", True),
    ("hợp đồng mua bán tài sản", True),
    ("trách nhiệm bồi thường thiệt hại", True),
    ("luật lao động tiền lương", True),
    ("luật giáo dục đại học", True),
    ("luật bảo vệ môi trường", True),
    ("luật giao thông đường bộ", True),
    ("bầu cử đại biểu quốc hội", True),
    ("chủ tịch nước cộng hòa", True),
    ("ngân sách nhà nước trung ương", True),
    ("thuế giá trị gia tăng", True),
    ("cơ quan quản lý nhà nước", True),
    ("thủ tục hành chính công chứng", True),
    # Wikipedia / general Vietnamese domain (accented)
    ("lịch sử việt nam thế kỷ", True),
    ("biến đổi khí hậu toàn cầu", True),
    ("đại học quốc gia hà nội", True),
    ("nguyễn trãi bình ngô đại cáo", True),
    ("thủ đô hà nội sông hồng", True),
    ("thành phố hồ chí minh kinh tế", True),
    ("chiến tranh thế giới thứ hai", True),
    ("khoa học máy tính trí tuệ nhân tạo", True),
    ("thuật toán tìm kiếm văn bản", True),
    ("hệ điều hành linux mã nguồn mở", True),
    ("mạng nơ ron học sâu", True),
    ("ngôn ngữ lập trình python", True),
    ("cơ sở dữ liệu quan hệ", True),
    ("kiến trúc phần mềm phân tán", True),
    ("năng lượng tái tạo điện mặt trời", True),
    ("hệ mặt trời hành tinh trái đất", True),
    ("vật lý lượng tử thuyết tương đối", True),
    ("hóa học hữu cơ phản ứng", True),
    ("sinh học phân tử di truyền", True),
    ("y học cổ truyền đông y", True),
    ("kinh tế thị trường định hướng", True),
    ("thương mại điện tử ngân hàng số", True),
    ("công nghệ thông tin truyền thông", True),
    ("giáo dục phổ thông chương trình mới", True),
    ("văn học việt nam trung đại", True),
    ("truyện kiều nguyễn du chữ nôm", True),
    ("nhà trần chiến thắng nguyên mông", True),
    ("nhà lý dời đô thăng long", True),
    ("văn miếu quốc tử giám", True),
    ("vịnh hạ long di sản thế giới", True),
    ("sông mê kông đồng bằng cửu long", True),
    ("đà nẵng cầu rồng du lịch", True),
    ("huế kinh thành triều nguyễn", True),
    ("bóng đá đội tuyển quốc gia", True),
    ("âm nhạc dân gian quan họ", True),
    # Common high-df Vietnamese terms (hardest pruning stress tests)
    ("là một trong những quốc gia", True),
    ("của nước cộng hòa xã hội", True),
    ("có thể được sử dụng trong", True),
    ("vào năm nghìn chín trăm", True),
    ("người dân việt nam và thế giới", True),
    ("phát triển kinh tế xã hội địa phương", True),
    ("hệ thống giao thông vận tải", True),
    ("trung tâm văn hóa nghệ thuật", True),
    ("tổ chức quốc tế liên hợp quốc", True),
    ("hội đồng nhân dân tỉnh thành phố", True),
    ("quân đội nhân dân việt nam", True),
    ("nền văn minh phương đông cổ đại", True),
    ("khu vực đông nam á thái bình dương", True),
    ("thế kỷ hai mươi mốt hiện đại", True),
    ("nghiên cứu khoa học ứng dụng thực tiễn", True),
    # Short 2-3 term queries
    ("việt nam", True),
    ("thuế thu nhập", True),
    ("hà nội", True),
    ("luật sư", True),
    ("chính phủ", True),
    ("điện ảnh", True),
    ("tiếng việt", True),
    ("bảo tàng", True),
    ("ngân hàng", True),
    ("biển đông", True),
    # Accent-insensitive queries (15 queries)
    ("luat doanh nghiep nha nuoc", False),
    ("bo luat dan su viet nam", False),
    ("nghi dinh chinh phu thue", False),
    ("hien phap cong hoa xa hoi", False),
    ("lich su viet nam the ky", False),
    ("bien doi khi hau toan cau", False),
    ("dai hoc quoc gia ha noi", False),
    ("thanh pho ho chi minh", False),
    ("thu do ha noi song hong", False),
    ("cong nghe thong tin mang", False),
    ("kinh te thi truong tai chinh", False),
    ("giao duc dai hoc dao tao", False),
    ("chien tranh the gioi thu hai", False),
    ("van hoc viet nam truyen kieu", False),
    ("nang luong tai tao dien gio", False),
]


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = math.ceil((pct / 100.0) * len(sorted_vals)) - 1
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return sorted_vals[idx]


def load_or_build_index(corpus_path: Path, cache_path: Path) -> CompactRankedIndex:
    if cache_path.exists():
        t0 = time.perf_counter()
        idx = CompactRankedIndex.load(cache_path)
        print(
            f"[cache] loaded {cache_path} ({idx.get_num_docs():,} docs) "
            f"in {time.perf_counter() - t0:.2f}s",
            flush=True,
        )
        return idx

    print(f"[build] indexing {corpus_path} ...", flush=True)
    t0 = time.perf_counter()
    idx = CompactRankedIndex.from_jsonl(corpus_path, build_noacc=True, progress_every=20000)
    print(
        f"[build] done {idx.get_num_docs():,} docs in {time.perf_counter() - t0:.2f}s; "
        f"saving cache to {cache_path}",
        flush=True,
    )
    idx.save(cache_path)
    return idx


def run_benchmark(
    corpus_path: Path,
    cache_path: Path,
    engine: str = "auto",
    k: int = 10,
    exhaustive_count: int = 30,
) -> dict[str, float]:
    index = load_or_build_index(corpus_path, cache_path)
    rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    print(
        f"[index] docs={index.get_num_docs():,} avgdl={index.get_avg_doc_length():.1f} "
        f"vocab_acc={len(index.get_vocabulary(True)):,} "
        f"vocab_noacc={len(index.get_vocabulary(False)):,} RSS={rss_mb:.1f} MB",
        flush=True,
    )

    if engine == "python":
        use_cpp = False
    elif engine == "cpp":
        use_cpp = True
    else:
        use_cpp = True

    # Warm-up query to avoid cold-cache outliers.
    warm_terms = normalize(BENCHMARK_QUERIES[0][0], accent_sensitive=True)
    wand_search(warm_terms, index, k=k, model="bm25", accent_sensitive=True, use_cpp=use_cpp)

    wand_times_ms: list[float] = []
    total_scored = 0
    total_cand = 0
    total_skips = 0
    total_pivots = 0
    wand_results: list[list] = []

    for q_text, acc in BENCHMARK_QUERIES:
        terms = normalize(q_text, accent_sensitive=acc)
        stats = WandStats()
        t0 = time.perf_counter()
        res = wand_search(
            terms,
            index,
            k=k,
            model="bm25",
            accent_sensitive=acc,
            stats=stats,
            use_cpp=use_cpp,
        )
        wand_times_ms.append((time.perf_counter() - t0) * 1000.0)
        total_scored += stats.docs_scored
        total_cand += stats.candidate_postings_total
        total_skips += stats.skip_calls
        total_pivots += stats.pivot_iterations
        wand_results.append(res)

    ex_times_ms: list[float] = []
    n_ex = min(exhaustive_count, len(BENCHMARK_QUERIES))
    for i in range(n_ex):
        q_text, acc = BENCHMARK_QUERIES[i]
        terms = normalize(q_text, accent_sensitive=acc)
        t0 = time.perf_counter()
        exp = exhaustive_search(terms, index, k=k, model="bm25", accent_sensitive=acc)
        ex_times_ms.append((time.perf_counter() - t0) * 1000.0)
        assert wand_results[i] == exp, (
            f"SAI KHỚP tại truy vấn #{i} '{q_text}' (accent={acc}):\n"
            f"  wand={wand_results[i]}\n  exp ={exp}"
        )

    ws = sorted(wand_times_ms)
    es = sorted(ex_times_ms)
    pruned_pct = (1.0 - total_scored / total_cand) * 100.0 if total_cand > 0 else 0.0
    w_mean = sum(ws) / len(ws)
    e_mean = sum(es) / len(es) if es else 0.0
    w_p50 = _percentile(ws, 50)
    w_p95 = _percentile(ws, 95)
    w_p99 = _percentile(ws, 99)
    e_p50 = _percentile(es, 50)
    e_p95 = _percentile(es, 95)
    speedup = e_mean / w_mean if w_mean > 0 else 0.0

    print(
        f"\n=== KẾT QUẢ BENCHMARK WAND 100K (engine={engine}, k={k}, queries={len(ws)}) ===\n"
        f"  WAND       : p50={w_p50:.2f} ms | p95={w_p95:.2f} ms | p99={w_p99:.2f} ms "
        f"| mean={w_mean:.2f} ms | max={ws[-1]:.2f} ms\n"
        f"  Exhaustive : p50={e_p50:.2f} ms | p95={e_p95:.2f} ms | mean={e_mean:.2f} ms "
        f"(first {n_ex} queries, speedup={speedup:.2f}x)\n"
        f"  Pruning    : scored {total_scored:,}/{total_cand:,} postings "
        f"({pruned_pct:.2f}% pruned) | skips={total_skips:,} | pivots={total_pivots:,}\n"
        f"  Exactness  : [PASS] {n_ex}/{n_ex} khớp 100% với exhaustive!\n"
        f"  Target N3  : {'PASS (< 30 ms)' if w_p50 < 30.0 else 'OVER (> 30 ms -> cần tối ưu)'}",
        flush=True,
    )
    return {
        "p50_ms": w_p50,
        "p95_ms": w_p95,
        "p99_ms": w_p99,
        "mean_ms": w_mean,
        "max_ms": ws[-1],
        "ex_p50_ms": e_p50,
        "ex_p95_ms": e_p95,
        "pruned_pct": pruned_pct,
        "speedup": speedup,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark top-10 BM25 WAND on 100k corpus.")
    parser.add_argument("--corpus", default="data/corpus_100k.jsonl.gz")
    parser.add_argument("--cache", default="data/index_100k.pkl")
    parser.add_argument("--engine", choices=("auto", "python", "cpp"), default="auto")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--exhaustive-count", type=int, default=30)
    args = parser.parse_args()
    run_benchmark(
        Path(args.corpus),
        Path(args.cache),
        engine=args.engine,
        k=args.k,
        exhaustive_count=args.exhaustive_count,
    )


if __name__ == "__main__":
    main()
