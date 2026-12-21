"""N4 Evaluation Harness: Compare ViSearch BM25/WAND top-10 against Pyserini/Lucene.

Zero external dependencies beyond stdlib + vn_ranker when running locally on Mac.
Pyserini is only imported lazily inside run_pyserini_queries() (recommended on
Google Colab Free or a Windows PC with JDK 21).
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vn_ranker.compact_index import CompactRankedIndex
from vn_ranker.corpus import iter_corpus
from vn_ranker.normalizer import normalize
from vn_ranker.wand import wand_search

# 50 fixed queries drawn consistently from tests/bench_wand_100k.py BENCHMARK_QUERIES:
# Q01..Q20: legal domain (accented)
# Q21..Q40: Wikipedia/general domain (accented)
# Q41..Q50: accent-insensitive queries
N4_QUERIES: list[tuple[str, str, bool]] = [
    # Q01..Q20: Legal domain (first 20 of BENCHMARK_QUERIES)
    ("Q01", "luật doanh nghiệp nhà nước", True),
    ("Q02", "bộ luật dân sự việt nam", True),
    ("Q03", "nghị định chính phủ thuế thu nhập", True),
    ("Q04", "hiến pháp cộng hòa xã hội chủ nghĩa", True),
    ("Q05", "quyền và nghĩa vụ công dân", True),
    ("Q06", "pháp luật về đất đai", True),
    ("Q07", "thông tư hướng dẫn thực hiện", True),
    ("Q08", "nghị quyết quốc hội khóa", True),
    ("Q09", "xử lý vi phạm hành chính", True),
    ("Q10", "bộ luật hình sự điều khoản", True),
    ("Q11", "quyết định thủ tướng chính phủ", True),
    ("Q12", "tòa án nhân dân tối cao", True),
    ("Q13", "viện kiểm sát nhân dân", True),
    ("Q14", "hợp đồng mua bán tài sản", True),
    ("Q15", "trách nhiệm bồi thường thiệt hại", True),
    ("Q16", "luật lao động tiền lương", True),
    ("Q17", "luật giáo dục đại học", True),
    ("Q18", "luật bảo vệ môi trường", True),
    ("Q19", "luật giao thông đường bộ", True),
    ("Q20", "bầu cử đại biểu quốc hội", True),
    # Q21..Q40: Wikipedia / general Vietnamese domain (first 20 of Wikipedia section)
    ("Q21", "lịch sử việt nam thế kỷ", True),
    ("Q22", "biến đổi khí hậu toàn cầu", True),
    ("Q23", "đại học quốc gia hà nội", True),
    ("Q24", "nguyễn trãi bình ngô đại cáo", True),
    ("Q25", "thủ đô hà nội sông hồng", True),
    ("Q26", "thành phố hồ chí minh kinh tế", True),
    ("Q27", "chiến tranh thế giới thứ hai", True),
    ("Q28", "khoa học máy tính trí tuệ nhân tạo", True),
    ("Q29", "thuật toán tìm kiếm văn bản", True),
    ("Q30", "hệ điều hành linux mã nguồn mở", True),
    ("Q31", "mạng nơ ron học sâu", True),
    ("Q32", "ngôn ngữ lập trình python", True),
    ("Q33", "cơ sở dữ liệu quan hệ", True),
    ("Q34", "kiến trúc phần mềm phân tán", True),
    ("Q35", "năng lượng tái tạo điện mặt trời", True),
    ("Q36", "hệ mặt trời hành tinh trái đất", True),
    ("Q37", "vật lý lượng tử thuyết tương đối", True),
    ("Q38", "hóa học hữu cơ phản ứng", True),
    ("Q39", "sinh học phân tử di truyền", True),
    ("Q40", "y học cổ truyền đông y", True),
    # Q41..Q50: Accent-insensitive queries (first 10 of accent-insensitive section)
    ("Q41", "luat doanh nghiep nha nuoc", False),
    ("Q42", "bo luat dan su viet nam", False),
    ("Q43", "nghi dinh chinh phu thue", False),
    ("Q44", "hien phap cong hoa xa hoi", False),
    ("Q45", "lich su viet nam the ky", False),
    ("Q46", "bien doi khi hau toan cau", False),
    ("Q47", "dai hoc quoc gia ha noi", False),
    ("Q48", "thanh pho ho chi minh", False),
    ("Q49", "thu do ha noi song hong", False),
    ("Q50", "cong nghe thong tin mang", False),
]


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = math.ceil((pct / 100.0) * len(sorted_vals)) - 1
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return sorted_vals[idx]


def dcg_at_k(relevances: list[float], k: int = 10) -> float:
    """Compute TREC/Pyserini DCG@k: sum((2^rel_i - 1) / log2(i + 2))."""
    if k <= 0:
        return 0.0
    total = 0.0
    for i, rel in enumerate(relevances[:k]):
        if rel > 0.0:
            total += (2.0**rel - 1.0) / math.log2(i + 2.0)
    return total


def ndcg_at_k(ranked_doc_ids: list[int], qrels: dict[int, int], k: int = 10) -> float:
    """Compute nDCG@k against graded qrels.

    Returns 0.0 when qrels contains no positive relevance label (max(rel) <= 0).
    For run-to-run comparisons where both rankings are empty, compare_rankings()
    explicitly assigns 1.0.
    """
    if k <= 0:
        return 0.0
    ideal_rels = sorted((float(r) for r in qrels.values() if r > 0), reverse=True)
    if not ideal_rels:
        return 0.0
    ideal_dcg = dcg_at_k(ideal_rels, k=k)
    if ideal_dcg <= 0.0:
        return 0.0
    actual_rels = [float(max(0, qrels.get(doc_id, 0))) for doc_id in ranked_doc_ids[:k]]
    return dcg_at_k(actual_rels, k=k) / ideal_dcg


def write_trec_run(
    path: str | Path,
    runs: dict[str, list[tuple[int, float]]],
    run_tag: str = "visearch",
) -> None:
    """Write 6-column TREC run file: `qid Q0 doc_id rank score tag`."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for qid in sorted(runs.keys()):
            ordered = sorted(runs[qid], key=lambda item: (-item[1], item[0]))
            for rank, (doc_id, score) in enumerate(ordered, start=1):
                f.write(f"{qid} Q0 {doc_id} {rank} {score:.8f} {run_tag}\n")


def read_trec_run(path: str | Path) -> dict[str, list[tuple[int, float]]]:
    """Read 6-column TREC run file sorted by (rank, -score, doc_id)."""
    raw: dict[str, list[tuple[int, float, int]]] = {}
    with Path(path).open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 5:
                raise ValueError(f"Dòng TREC run không hợp lệ: {line!r}")
            qid = parts[0]
            doc_id = int(parts[2])
            rank = int(parts[3])
            score = float(parts[4])
            raw.setdefault(qid, []).append((rank, -score, doc_id))

    result: dict[str, list[tuple[int, float]]] = {}
    for qid, entries in raw.items():
        entries.sort()
        result[qid] = [(doc_id, -neg_score) for _, neg_score, doc_id in entries]
    return result


def write_qrels(path: str | Path, qrels: dict[str, dict[int, int]]) -> None:
    """Write 4-column TREC qrels file: `qid 0 doc_id rel`."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for qid in sorted(qrels.keys()):
            for doc_id in sorted(qrels[qid].keys()):
                f.write(f"{qid} 0 {doc_id} {int(qrels[qid][doc_id])}\n")


def read_qrels(path: str | Path) -> dict[str, dict[int, int]]:
    """Read 4-column TREC qrels file into `{qid: {doc_id: rel}}`."""
    qrels: dict[str, dict[int, int]] = {}
    with Path(path).open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 4:
                raise ValueError(f"Dòng qrels không hợp lệ: {line!r}")
            qid = parts[0]
            doc_id = int(parts[2])
            rel = int(parts[3])
            qrels.setdefault(qid, {})[doc_id] = rel
    return qrels


def export_pyserini_collection(
    corpus_path: str | Path,
    out_dir: str | Path,
    accent_sensitive: bool = True,
) -> int:
    """Export normalized corpus to Pyserini JsonCollection (`out_dir/docs.jsonl`)."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    docs_path = dest / "docs.jsonl"
    count = 0
    with docs_path.open("w", encoding="utf-8") as f:
        for rec in iter_corpus(corpus_path):
            tokens = normalize(rec["text"], accent_sensitive=accent_sensitive)
            payload = {"id": str(rec["doc_id"]), "contents": " ".join(tokens)}
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
            count += 1
    return count


def run_visearch_queries(
    index: CompactRankedIndex,
    queries: list[tuple[str, str, bool]],
    k: int = 10,
    k1: float = 1.2,
    b: float = 0.75,
    use_cpp: bool = True,
) -> tuple[dict[str, list[tuple[int, float]]], list[float]]:
    """Run ViSearch BM25 WAND on queries, returning `(runs, latencies_ms)`."""
    runs: dict[str, list[tuple[int, float]]] = {}
    latencies_ms: list[float] = []
    if queries:
        # Warm-up query to avoid cold-cache latency skew.
        w_terms = normalize(queries[0][1], accent_sensitive=queries[0][2])
        wand_search(
            w_terms,
            index,
            k=k,
            model="bm25",
            accent_sensitive=queries[0][2],
            k1=k1,
            b=b,
            use_cpp=use_cpp,
        )

    for qid, q_text, acc in queries:
        terms = normalize(q_text, accent_sensitive=acc)
        t0 = time.perf_counter()
        scored = wand_search(
            terms,
            index,
            k=k,
            model="bm25",
            accent_sensitive=acc,
            k1=k1,
            b=b,
            use_cpp=use_cpp,
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        runs[qid] = [(sd.doc_id, sd.score) for sd in scored]
    return runs, latencies_ms


def build_silver_qrels(
    corpus_path: str | Path,
    runs: dict[str, list[tuple[int, float]]],
    queries: list[tuple[str, str, bool]],
) -> dict[str, dict[int, int]]:
    """Build transparent 0-3 silver qrels by streaming only pooled doc_ids once."""
    pooled_ids: set[int] = set()
    for qid, _, _ in queries:
        for doc_id, _ in runs.get(qid, []):
            pooled_ids.add(doc_id)

    doc_store: dict[int, tuple[str, str]] = {}
    if pooled_ids:
        for rec in iter_corpus(corpus_path):
            doc_id = rec["doc_id"]
            if doc_id in pooled_ids:
                doc_store[doc_id] = (rec.get("title", ""), rec.get("text", ""))
                if len(doc_store) == len(pooled_ids):
                    break

    norm_cache: dict[tuple[int, bool], tuple[set[str], str, set[str], str]] = {}
    qrels: dict[str, dict[int, int]] = {}
    for qid, q_text, acc in queries:
        q_terms = normalize(q_text, accent_sensitive=acc)
        q_unique = set(q_terms)
        q_phrase = " ".join(q_terms)
        q_labels: dict[int, int] = {}
        for doc_id, _ in runs.get(qid, []):
            if not q_unique or doc_id not in doc_store:
                q_labels[doc_id] = 0
                continue
            key = (doc_id, acc)
            cached = norm_cache.get(key)
            if cached is None:
                title, text = doc_store[doc_id]
                title_toks = normalize(title, accent_sensitive=acc)
                text_toks = normalize(text, accent_sensitive=acc)
                cached = (
                    set(title_toks),
                    f" {' '.join(title_toks)} ",
                    set(text_toks),
                    f" {' '.join(text_toks)} ",
                )
                norm_cache[key] = cached
            title_set, title_padded, text_set, text_padded = cached
            title_cov = len(q_unique & title_set) / len(q_unique)
            text_cov = len(q_unique & text_set) / len(q_unique)
            phrase_padded = f" {q_phrase} "
            phrase_in_title = bool(q_phrase) and phrase_padded in title_padded
            phrase_in_text = bool(q_phrase) and phrase_padded in text_padded

            if title_cov == 1.0 or phrase_in_title:
                rel = 3
            elif phrase_in_text or title_cov >= 0.75:
                rel = 2
            elif text_cov >= 0.60:
                rel = 1
            else:
                rel = 0
            q_labels[doc_id] = rel
        qrels[qid] = q_labels
    return qrels


def _build_and_open_pyserini_searcher(
    corpus_path: Path,
    col_dir: Path,
    idx_dir: Path,
    accent_sensitive: bool,
    k1: float,
    b: float,
    threads: int,
    j_whitespace_cls: object,
    lucene_searcher_cls: object,
):
    docs_file = col_dir / "docs.jsonl"
    if not docs_file.exists():
        n_exported = export_pyserini_collection(corpus_path, col_dir, accent_sensitive=accent_sensitive)
        print(
            f"[pyserini] exported {n_exported:,} docs (accent={accent_sensitive}) -> {docs_file}",
            flush=True,
        )
    if not idx_dir.exists() or not any(idx_dir.iterdir()):
        cmd = [
            sys.executable,
            "-m",
            "pyserini.index.lucene",
            "--collection",
            "JsonCollection",
            "--input",
            str(col_dir),
            "--index",
            str(idx_dir),
            "--generator",
            "DefaultLuceneDocumentGenerator",
            "--threads",
            str(threads),
            "--pretokenized",
        ]
        print("[pyserini] indexing:", " ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)

    searcher = lucene_searcher_cls(str(idx_dir))  # type: ignore[operator]
    searcher.set_analyzer(j_whitespace_cls())  # type: ignore[operator]
    searcher.set_bm25(k1=k1, b=b)
    return searcher


def run_pyserini_queries(
    corpus_path: str | Path,
    work_dir: str | Path,
    queries: list[tuple[str, str, bool]],
    k: int = 10,
    k1: float = 1.2,
    b: float = 0.75,
    threads: int = 4,
) -> dict[str, list[tuple[int, float]]]:
    """Index pretokenized corpus with Pyserini/Lucene and run queries with BM25."""
    try:
        from pyserini.analysis import JWhiteSpaceAnalyzer  # type: ignore[import-not-found]
        from pyserini.search.lucene import LuceneSearcher  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Không tìm thấy Pyserini trong môi trường hiện tại.\n"
            "Khuyến nghị chạy 0 đồng trên Google Colab Free hoặc PC Windows (JDK 21):\n"
            "  pip install -q pyserini faiss-cpu\n"
            "  python tests/eval_n4_ndcg.py --mode all --corpus data/corpus_100k.jsonl.gz "
            "--cache data/index_100k.pkl --out-dir data/n4_eval --build-qrels"
        ) from exc

    base = Path(work_dir)
    c_path = Path(corpus_path)
    need_acc = any(acc for _, _, acc in queries)
    need_noacc = any(not acc for _, _, acc in queries)

    searchers: dict[bool, object] = {}
    if need_acc:
        searchers[True] = _build_and_open_pyserini_searcher(
            c_path,
            base / "collection_acc",
            base / "pyserini_index_acc",
            True,
            k1,
            b,
            threads,
            JWhiteSpaceAnalyzer,
            LuceneSearcher,
        )
    if need_noacc:
        searchers[False] = _build_and_open_pyserini_searcher(
            c_path,
            base / "collection_noacc",
            base / "pyserini_index_noacc",
            False,
            k1,
            b,
            threads,
            JWhiteSpaceAnalyzer,
            LuceneSearcher,
        )

    runs: dict[str, list[tuple[int, float]]] = {}
    for qid, q_text, acc in queries:
        q_norm = " ".join(normalize(q_text, accent_sensitive=acc))
        if not q_norm:
            runs[qid] = []
            continue
        hits = searchers[acc].search(q_norm, k=k)  # type: ignore[attr-defined]
        runs[qid] = [(int(h.docid), float(h.score)) for h in hits]
    return runs


def _pyserini_rank_to_rel(rank_idx: int) -> int:
    """Map 0-based Pyserini rank to graded TREC relevance (0-3)."""
    if rank_idx < 2:
        return 3
    if rank_idx < 5:
        return 2
    if rank_idx < 10:
        return 1
    return 0


def compare_rankings(
    visearch_runs: dict[str, list[tuple[int, float]]],
    pyserini_runs: dict[str, list[tuple[int, float]]],
    qrels: dict[str, dict[int, int]] | None = None,
    k: int = 10,
    k1: float = 1.2,
) -> dict[str, float]:
    """Compare ViSearch runs against Pyserini/Lucene runs using nDCG@k and rank metrics."""
    qids = sorted(set(visearch_runs.keys()) | set(pyserini_runs.keys()))
    if not qids:
        return {
            "num_queries": 0.0,
            "proxy_ndcg_vs_pyserini": 0.0,
            "top_k_jaccard": 0.0,
            "top_k_recall": 0.0,
            "exact_rank_match_rate": 0.0,
            "mean_score_ratio": 0.0,
            "expected_score_ratio": k1 + 1.0,
        }

    proxy_ndcgs: list[float] = []
    jaccards: list[float] = []
    recalls: list[float] = []
    exact_matches = 0
    score_ratios: list[float] = []

    vi_qrel_ndcgs: list[float] = []
    py_qrel_ndcgs: list[float] = []
    per_query_deltas: list[float] = []

    for qid in qids:
        vi_list = visearch_runs.get(qid, [])[:k]
        py_list = pyserini_runs.get(qid, [])[:k]
        vi_ids = [d for d, _ in vi_list]
        py_ids = [d for d, _ in py_list]
        vi_set = set(vi_ids)
        py_set = set(py_ids)

        if not vi_ids and not py_ids:
            proxy_ndcgs.append(1.0)
            jaccards.append(1.0)
            recalls.append(1.0)
            exact_matches += 1
        else:
            proxy_qrels = {doc_id: _pyserini_rank_to_rel(i) for i, doc_id in enumerate(py_ids)}
            proxy_ndcgs.append(ndcg_at_k(vi_ids, proxy_qrels, k=k))
            union_sz = len(vi_set | py_set)
            inter_sz = len(vi_set & py_set)
            jaccards.append(inter_sz / max(union_sz, 1))
            recalls.append(inter_sz / max(len(py_set), 1))
            if vi_ids == py_ids:
                exact_matches += 1

        py_scores = {d: s for d, s in py_list if s > 0.0}
        for d, vs in vi_list:
            ps = py_scores.get(d)
            if ps is not None:
                score_ratios.append(vs / ps)

        if qrels is not None and qid in qrels:
            vn = ndcg_at_k(vi_ids, qrels[qid], k=k)
            pn = ndcg_at_k(py_ids, qrels[qid], k=k)
            vi_qrel_ndcgs.append(vn)
            py_qrel_ndcgs.append(pn)
            per_query_deltas.append(abs(vn - pn))

    metrics: dict[str, float] = {
        "num_queries": float(len(qids)),
        "proxy_ndcg_vs_pyserini": statistics.fmean(proxy_ndcgs),
        "top_k_jaccard": statistics.fmean(jaccards),
        "top_k_recall": statistics.fmean(recalls),
        "exact_rank_match_rate": exact_matches / len(qids),
        "mean_score_ratio": statistics.fmean(score_ratios) if score_ratios else 0.0,
        "expected_score_ratio": k1 + 1.0,
    }
    if vi_qrel_ndcgs:
        ndcg_vi = statistics.fmean(vi_qrel_ndcgs)
        ndcg_py = statistics.fmean(py_qrel_ndcgs)
        metrics["ndcg_visearch"] = ndcg_vi
        metrics["ndcg_pyserini"] = ndcg_py
        metrics["abs_delta_ndcg"] = abs(ndcg_vi - ndcg_py)
        metrics["max_query_delta_ndcg"] = max(per_query_deltas)
    return metrics


def _load_or_build_index(corpus_path: Path, cache_path: Path) -> CompactRankedIndex:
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
    print(f"[build] done {idx.get_num_docs():,} docs in {time.perf_counter() - t0:.2f}s", flush=True)
    idx.save(cache_path)
    return idx


def _merge_runs(
    vi_runs: dict[str, list[tuple[int, float]]],
    py_runs: dict[str, list[tuple[int, float]]],
    queries: list[tuple[str, str, bool]],
) -> dict[str, list[tuple[int, float]]]:
    """Merge unique candidate doc_ids from both ViSearch and Pyserini runs."""
    merged: dict[str, list[tuple[int, float]]] = {}
    for qid, _, _ in queries:
        combined: dict[int, float] = {}
        for doc_id, score in vi_runs.get(qid, []) + py_runs.get(qid, []):
            combined.setdefault(doc_id, score)
        merged[qid] = list(combined.items())
    return merged


def _select_queries(accent_only: bool) -> list[tuple[str, str, bool]]:
    if accent_only:
        return [q for q in N4_QUERIES if q[2]]
    return list(N4_QUERIES)


def _print_latency_summary(latencies_ms: list[float], label: str) -> None:
    if not latencies_ms:
        return
    s = sorted(latencies_ms)
    print(
        f"[{label}] queries={len(s)} | p50={_percentile(s, 50):.2f} ms | "
        f"p95={_percentile(s, 95):.2f} ms | mean={statistics.fmean(s):.2f} ms | "
        f"max={s[-1]:.2f} ms",
        flush=True,
    )


def _print_comparison(metrics: dict[str, float], k: int) -> None:
    print(
        f"\n=== KẾT QUẢ ĐỐI CHIẾU N4 (k={k}, queries={int(metrics['num_queries'])}) ===\n"
        f"  Proxy nDCG@{k} (Pyserini ideal) : {metrics['proxy_ndcg_vs_pyserini']:.4f}\n"
        f"  Top-{k} Jaccard                 : {metrics['top_k_jaccard']:.4f}\n"
        f"  Top-{k} Recall                  : {metrics['top_k_recall']:.4f}\n"
        f"  Exact Rank@{k} Match            : {metrics['exact_rank_match_rate'] * 100:.1f}%\n"
        f"  Mean Score Ratio (vi/py)       : {metrics['mean_score_ratio']:.4f} "
        f"(kỳ vọng ≈ {metrics['expected_score_ratio']:.2f})",
        flush=True,
    )
    if "abs_delta_ndcg" in metrics:
        passed = metrics["abs_delta_ndcg"] <= 0.01
        print(
            f"  nDCG@{k} (ViSearch / qrels)    : {metrics['ndcg_visearch']:.4f}\n"
            f"  nDCG@{k} (Pyserini / qrels)    : {metrics['ndcg_pyserini']:.4f}\n"
            f"  |Δ nDCG@{k}|                   : {metrics['abs_delta_ndcg']:.4f} "
            f"(max_q={metrics['max_query_delta_ndcg']:.4f})\n"
            f"  Ngưỡng N4 (|Δ| <= 0.01)        : {'PASS' if passed else 'CHECK'}",
            flush=True,
        )
    else:
        passed = metrics["proxy_ndcg_vs_pyserini"] >= 0.99
        print(
            f"  Ngưỡng N4 (proxy >= 0.99)      : {'PASS' if passed else 'CHECK'}",
            flush=True,
        )


def _iter_queries_tsv(queries: Iterable[tuple[str, str, bool]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for qid, q_text, acc in queries:
            f.write(f"{qid}\t{int(acc)}\t{q_text}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="N4 evaluation: ViSearch vs Pyserini/Lucene BM25.")
    parser.add_argument(
        "--mode",
        choices=("export-pyserini", "visearch", "pyserini", "compare", "all"),
        default="visearch",
    )
    parser.add_argument("--corpus", default="data/corpus_100k.jsonl.gz")
    parser.add_argument("--cache", default="data/index_100k.pkl")
    parser.add_argument("--out-dir", default="data/n4_eval")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--k1", type=float, default=1.2)
    parser.add_argument("--b", type=float, default=0.75)
    parser.add_argument("--accent-only", action="store_true")
    parser.add_argument("--build-qrels", action="store_true")
    parser.add_argument("--visearch-run", default=None)
    parser.add_argument("--pyserini-run", default=None)
    parser.add_argument("--qrels", default=None)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--engine", choices=("auto", "cpp", "python"), default="auto")
    args = parser.parse_args()

    corpus_path = Path(args.corpus)
    cache_path = Path(args.cache)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    queries = _select_queries(args.accent_only)
    use_cpp = args.engine != "python"

    queries_path = out_dir / "queries_n4.tsv"
    vi_run_path = Path(args.visearch_run) if args.visearch_run else out_dir / "visearch_run.trec"
    py_run_path = Path(args.pyserini_run) if args.pyserini_run else out_dir / "pyserini_run.trec"
    qrels_path = Path(args.qrels) if args.qrels else out_dir / "qrels_silver.txt"

    if args.mode == "export-pyserini":
        _iter_queries_tsv(queries, queries_path)
        n_acc = export_pyserini_collection(corpus_path, out_dir / "collection_acc", True)
        print(f"[export] collection_acc: {n_acc:,} docs -> {out_dir / 'collection_acc' / 'docs.jsonl'}")
        if any(not acc for _, _, acc in queries):
            n_noacc = export_pyserini_collection(corpus_path, out_dir / "collection_noacc", False)
            print(
                f"[export] collection_noacc: {n_noacc:,} docs -> "
                f"{out_dir / 'collection_noacc' / 'docs.jsonl'}"
            )
        return

    if args.mode == "visearch":
        _iter_queries_tsv(queries, queries_path)
        index = _load_or_build_index(corpus_path, cache_path)
        vi_runs, latencies = run_visearch_queries(
            index, queries, k=args.k, k1=args.k1, b=args.b, use_cpp=use_cpp
        )
        write_trec_run(vi_run_path, vi_runs, run_tag="visearch_bm25_wand")
        _print_latency_summary(latencies, "visearch")
        print(f"[write] ViSearch run -> {vi_run_path}", flush=True)
        if args.build_qrels:
            qrels = build_silver_qrels(corpus_path, vi_runs, queries)
            write_qrels(qrels_path, qrels)
            scores = [
                ndcg_at_k([d for d, _ in vi_runs[qid]], qrels[qid], k=args.k)
                for qid, _, _ in queries
            ]
            label_counts = {lvl: 0 for lvl in (0, 1, 2, 3)}
            for qmap in qrels.values():
                for rel in qmap.values():
                    label_counts[rel] = label_counts.get(rel, 0) + 1
            print(
                f"[qrels] wrote silver qrels -> {qrels_path} | labels={label_counts} | "
                f"self nDCG@{args.k}={statistics.fmean(scores):.4f}",
                flush=True,
            )
        return

    if args.mode == "pyserini":
        _iter_queries_tsv(queries, queries_path)
        py_runs = run_pyserini_queries(
            corpus_path,
            out_dir,
            queries,
            k=args.k,
            k1=args.k1,
            b=args.b,
            threads=args.threads,
        )
        write_trec_run(py_run_path, py_runs, run_tag="pyserini_lucene_bm25")
        print(f"[write] Pyserini run -> {py_run_path}", flush=True)
        return

    if args.mode == "compare":
        vi_runs = read_trec_run(vi_run_path)
        py_runs = read_trec_run(py_run_path)
        qrels: dict[str, dict[int, int]] | None = None
        if args.build_qrels:
            merged_runs = _merge_runs(vi_runs, py_runs, queries)
            qrels = build_silver_qrels(corpus_path, merged_runs, queries)
            write_qrels(qrels_path, qrels)
            print(f"[qrels] wrote pooled silver qrels -> {qrels_path}", flush=True)
        elif qrels_path.exists():
            qrels = read_qrels(qrels_path)
        metrics = compare_rankings(vi_runs, py_runs, qrels=qrels, k=args.k, k1=args.k1)
        _print_comparison(metrics, k=args.k)
        return

    if args.mode == "all":
        _iter_queries_tsv(queries, queries_path)
        index = _load_or_build_index(corpus_path, cache_path)
        vi_runs, latencies = run_visearch_queries(
            index, queries, k=args.k, k1=args.k1, b=args.b, use_cpp=use_cpp
        )
        write_trec_run(vi_run_path, vi_runs, run_tag="visearch_bm25_wand")
        _print_latency_summary(latencies, "visearch")

        py_runs = run_pyserini_queries(
            corpus_path,
            out_dir,
            queries,
            k=args.k,
            k1=args.k1,
            b=args.b,
            threads=args.threads,
        )
        write_trec_run(py_run_path, py_runs, run_tag="pyserini_lucene_bm25")

        qrels = None
        if args.build_qrels:
            merged_runs = _merge_runs(vi_runs, py_runs, queries)
            qrels = build_silver_qrels(corpus_path, merged_runs, queries)
            write_qrels(qrels_path, qrels)
        elif qrels_path.exists():
            qrels = read_qrels(qrels_path)

        metrics = compare_rankings(vi_runs, py_runs, qrels=qrels, k=args.k, k1=args.k1)
        _print_comparison(metrics, k=args.k)


if __name__ == "__main__":
    main()
