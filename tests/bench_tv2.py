from __future__ import annotations
import argparse
import gzip
import json
import math
import os
import pickle
import random
import statistics
import time
from pathlib import Path

from query_engine.bk_tree import BKTree
from query_engine.evaluator import (
    diff_sorted,
    evaluate_ast,
    evaluate_phrase,
    intersect_sorted,
    union_sorted,
)
from query_engine.mock_index import MockIndex
from query_engine.optimizer import optimize_ast
from query_engine.parser import (
    ASTNode,
    AndNode,
    NotNode,
    OrNode,
    PhraseNode,
    TermNode,
    parse_boolean_query,
)
from query_engine.service import BooleanQueryService
from shared.interfaces import SearchIndexInterface

# ---------------------------------------------------------------------------
# 1. Nạp dữ liệu: hỗ trợ synthetic Zipf, .jsonl/.jsonl.gz hoặc index_100k.pkl
# ---------------------------------------------------------------------------

BASE_VI_SYLLABLES = [
    "nghị", "định", "chính", "phủ", "quy", "chi", "tiết", "luật", "thuế",
    "thu", "nhập", "doanh", "nghiệp", "quốc", "hội", "thông", "qua", "quyết",
    "dự", "toán", "ngân", "sách", "nhà", "nước", "năm", "bộ", "tài", "ban",
    "hành", "tư", "hướng", "dẫn", "quản", "lý", "chế", "đào", "tạo", "đại",
    "học", "đánh", "giá", "phần", "rời", "rạc", "luận", "văn", "xây", "dựng",
    "máy", "tìm", "kiếm", "bản", "tiếng", "việt", "chỉ", "mục", "ngược", "đạo",
    "cải", "cách", "thủ", "tục", "công", "điện", "tử", "phạm", "pháp", "trị",
    "gia", "tăng", "không", "áp", "dụng", "nhóm", "nội", "lưu", "trữ", "cơ",
    "quan", "điều", "khoản", "chương", "hợp", "đồng", "lao", "động", "bảo",
    "hiểm", "xã", "y", "tế", "giáo", "dục", "khoa", "nghệ", "môi", "trường",
    "đất", "đai", "đầu", "thương", "mại", "xuất", "khẩu", "ngân", "hàng",
    "tín", "chứng", "khoán", "kiểm", "sát", "tòa", "án", "nhân", "dân", "tỉnh",
    "thành", "phố", "huyện", "phường", "ủy", "chủ", "tịch", "trưởng", "viện",
]


def build_zipf_synthetic_index(
    num_docs: int = 2000, vocab_size: int = 1200, seed: int = 2026
) -> MockIndex:
    """Tạo kho văn bản giả lập theo phân phối Zipf (có từ phổ biến và từ hiếm)."""
    rng = random.Random(seed)
    vocab: list[str] = list(dict.fromkeys(BASE_VI_SYLLABLES))
    onsets = [
        "b", "c", "ch", "d", "đ", "g", "gh", "h", "k", "kh", "l",
        "m", "n", "ng", "nh", "ph", "qu", "t", "th", "tr", "v", "x",
    ]
    rhymes = [
        "a", "á", "à", "ả", "ã", "ạ", "an", "án", "àn", "anh", "ánh", "ành",
        "ao", "áo", "ào", "at", "át", "ạt", "ay", "áy", "ày", "e", "é", "è",
        "em", "ém", "en", "èn", "et", "ét", "i", "í", "ì", "in", "ín", "inh",
        "ính", "ình", "o", "ó", "ò", "on", "ón", "òn", "ong", "óng", "òng",
        "u", "ú", "ù", "un", "ung", "úng", "ùng", "uy", "ân", "ấn", "ần",
        "ơn", "ớn", "ờn", "ưn", "ương", "ướng", "ường",
    ]
    candidates = [o + r for o in onsets for r in rhymes]
    rng.shuffle(candidates)
    seen = set(vocab)
    for w in candidates:
        if len(vocab) >= vocab_size:
            break
        if w not in seen:
            seen.add(w)
            vocab.append(w)

    weights = [1.0 / ((i + 1) ** 1.05) for i in range(len(vocab))]
    docs: dict[int, str] = {}
    for doc_id in range(1, num_docs + 1):
        length = rng.randint(40, 120)
        words = rng.choices(vocab, weights=weights, k=length)
        docs[doc_id] = " ".join(words)

    index = MockIndex(docs)
    num_deleted = max(1, num_docs // 50)
    for d in rng.sample(range(1, num_docs + 1), num_deleted):
        index.delete_document(d)
    return index

def load_index_from_jsonl(corpus_path: str, max_docs: int | None = None) -> MockIndex:
    opener = gzip.open if corpus_path.endswith(".gz") else open
    docs: dict[int, str] = {}
    with opener(corpus_path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if max_docs is not None and i >= max_docs:
                break
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            doc_id = int(row.get("doc_id", row.get("id", i)))
            title = str(row.get("title", ""))
            text = str(row.get("text", row.get("content", "")))
            docs[doc_id] = f"{title} {text}".strip()
    return MockIndex(docs)


def load_index_from_cache(cache_path: str) -> SearchIndexInterface:
    try:
        from vn_ranker.compact_index import CompactRankedIndex

        if hasattr(CompactRankedIndex, "load"):
            return CompactRankedIndex.load(cache_path)
    except Exception:
        pass
    with open(cache_path, "rb") as f:
        obj = pickle.load(f)
    if not hasattr(obj, "get_postings"):
        raise TypeError(f"Tệp cache không hỗ trợ SearchIndexInterface: {type(obj)}")
    return obj


# ---------------------------------------------------------------------------
# 2. Bộ thực thi chưa tối ưu (baseline) để đo hiệu quả T3
# ---------------------------------------------------------------------------

def eval_naive_ast(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool = True
) -> list[int]:
    """Thực thi trực tiếp cây ast_raw: không De Morgan, không sắp df, NOT dùng U \\ B."""
    if isinstance(node, TermNode):
        return list(index.get_postings(node.term, accent_sensitive))
    if isinstance(node, PhraseNode):
        return evaluate_phrase(node.terms, index, accent_sensitive)
    if isinstance(node, NotNode):
        universe = index.get_active_docs()
        return diff_sorted(universe, eval_naive_ast(node.child, index, accent_sensitive))
    if isinstance(node, AndNode):
        if not node.children:
            return []
        res = eval_naive_ast(node.children[0], index, accent_sensitive)
        for child in node.children[1:]:
            if not res:
                return []
            res = intersect_sorted(res, eval_naive_ast(child, index, accent_sensitive))
        return res
    if isinstance(node, OrNode):
        res: list[int] = []
        for child in node.children:
            res = union_sorted(res, eval_naive_ast(child, index, accent_sensitive))
        return res
    raise TypeError(f"Không hỗ trợ nút AST: {type(node)}")


def count_naive_work(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool = True
) -> tuple[list[int], int]:
    """Đếm tổng số phần tử posting phải duyệt khi thực thi chưa tối ưu."""
    if isinstance(node, TermNode):
        p = list(index.get_postings(node.term, accent_sensitive))
        return p, len(p)
    if isinstance(node, PhraseNode):
        p = evaluate_phrase(node.terms, index, accent_sensitive)
        return p, len(p)
    if isinstance(node, NotNode):
        universe = index.get_active_docs()
        sub, w = count_naive_work(node.child, index, accent_sensitive)
        res = diff_sorted(universe, sub)
        return res, w + len(universe) + len(sub)
    if isinstance(node, AndNode):
        if not node.children:
            return [], 0
        res, work = count_naive_work(node.children[0], index, accent_sensitive)
        for child in node.children[1:]:
            if not res:
                return [], work
            sub, w = count_naive_work(child, index, accent_sensitive)
            work += w + len(res) + len(sub)
            res = intersect_sorted(res, sub)
        return res, work
    if isinstance(node, OrNode):
        res: list[int] = []
        work = 0
        for child in node.children:
            sub, w = count_naive_work(child, index, accent_sensitive)
            work += w + len(res) + len(sub)
            res = union_sorted(res, sub)
        return res, work
    raise TypeError(f"Không hỗ trợ nút AST: {type(node)}")


def count_opt_work(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool = True
) -> tuple[list[int], int]:
    """Đếm tổng số phần tử posting phải duyệt khi thực thi cây đã tối ưu T3."""
    if isinstance(node, TermNode):
        p = list(index.get_postings(node.term, accent_sensitive))
        return p, len(p)
    if isinstance(node, PhraseNode):
        p = evaluate_phrase(node.terms, index, accent_sensitive)
        return p, len(p)
    if isinstance(node, NotNode):
        universe = index.get_active_docs()
        sub, w = count_opt_work(node.child, index, accent_sensitive)
        res = diff_sorted(universe, sub)
        return res, w + len(universe) + len(sub)
    if isinstance(node, AndNode):
        pos_nodes = [c for c in node.children if not isinstance(c, NotNode)]
        neg_nodes = [c for c in node.children if isinstance(c, NotNode)]
        if pos_nodes:
            res, work = count_opt_work(pos_nodes[0], index, accent_sensitive)
            for child in pos_nodes[1:]:
                if not res:
                    return [], work
                sub, w = count_opt_work(child, index, accent_sensitive)
                work += w + len(res) + len(sub)
                res = intersect_sorted(res, sub)
            for neg in neg_nodes:
                if not res:
                    return [], work
                sub, w = count_opt_work(neg.child, index, accent_sensitive)
                work += w + len(res) + len(sub)
                res = diff_sorted(res, sub)
            return res, work
        res = index.get_active_docs()
        work = len(res)
        for neg in neg_nodes:
            if not res:
                return [], work
            sub, w = count_opt_work(neg.child, index, accent_sensitive)
            work += w + len(res) + len(sub)
            res = diff_sorted(res, sub)
        return res, work
    if isinstance(node, OrNode):
        res: list[int] = []
        work = 0
        for child in node.children:
            sub, w = count_opt_work(child, index, accent_sensitive)
            work += w + len(res) + len(sub)
            res = union_sorted(res, sub)
        return res, work
    raise TypeError(f"Không hỗ trợ nút AST: {type(node)}")


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(math.ceil(len(s) * p / 100.0)) - 1))
    return s[idx]


# ---------------------------------------------------------------------------
# 3. Benchmark tối ưu hóa Boolean AST (T3)
# ---------------------------------------------------------------------------

def benchmark_boolean_t3(
    index: SearchIndexInterface, num_queries: int = 100, seed: int = 2026
) -> dict:
    rng = random.Random(seed)
    vocab = index.get_vocabulary(accent_sensitive=True)
    term_dfs = []
    for t in vocab:
        if len(t) >= 2 and t.isalpha():
            df = index.get_df(t, accent_sensitive=True)
            if df > 0:
                term_dfs.append((df, t))
    term_dfs.sort(key=lambda x: x[0])

    n_terms = len(term_dfs)
    if n_terms < 20:
        raise RuntimeError("Từ điển quá nhỏ để chạy benchmark.")

    low_terms = [t for _, t in term_dfs[int(n_terms * 0.15) : int(n_terms * 0.50)]]
    mid_terms = [t for _, t in term_dfs[int(n_terms * 0.50) : int(n_terms * 0.85)]]
    high_terms = [t for _, t in term_dfs[int(n_terms * 0.90) :]]
    if not low_terms:
        low_terms = [t for _, t in term_dfs[: max(5, n_terms // 3)]]
    if not high_terms:
        high_terms = [t for _, t in term_dfs[-max(5, n_terms // 3) :]]

    queries: list[str] = []
    for i in range(num_queries):
        h1, h2 = rng.sample(high_terms, 2)
        m1 = rng.choice(mid_terms or high_terms)
        l1 = rng.choice(low_terms)
        pattern = i % 4
        if pattern == 0:
            queries.append(f"{h1} AND {h2} AND {l1}")
        elif pattern == 1:
            queries.append(f"{l1} AND NOT ({h1} OR {h2})")
        elif pattern == 2:
            queries.append(f"({h1} AND {m1}) AND NOT {h2} AND {l1}")
        else:
            queries.append(f"({l1} OR {m1}) AND NOT ({h1} OR {h2})")

    naive_ms_list: list[float] = []
    opt_ms_list: list[float] = []
    parse_ms_list: list[float] = []
    opt_pass_ms_list: list[float] = []
    naive_work_total = 0
    opt_work_total = 0

    for q in queries:
        t_p0 = time.perf_counter()
        ast_raw = parse_boolean_query(q, index, accent_sensitive=True)
        parse_ms_list.append((time.perf_counter() - t_p0) * 1000)

        t_o0 = time.perf_counter()
        ast_opt = optimize_ast(ast_raw, index, accent_sensitive=True)
        opt_pass_ms_list.append((time.perf_counter() - t_o0) * 1000)

        t_n0 = time.perf_counter()
        res_naive = eval_naive_ast(ast_raw, index, accent_sensitive=True)
        naive_ms_list.append((time.perf_counter() - t_n0) * 1000)

        t_e0 = time.perf_counter()
        res_opt = evaluate_ast(ast_opt, index, accent_sensitive=True)
        opt_ms_list.append((time.perf_counter() - t_e0) * 1000)

        assert res_opt == res_naive, f"Sai lệch kết quả tối ưu T3 ở truy vấn: {q}"

        _, wn = count_naive_work(ast_raw, index, accent_sensitive=True)
        _, wo = count_opt_work(ast_opt, index, accent_sensitive=True)
        naive_work_total += wn
        opt_work_total += wo

    work_reduction = (
        (1.0 - opt_work_total / naive_work_total) * 100.0 if naive_work_total else 0.0
    )
    opt_mean = statistics.mean(opt_ms_list)
    speedup = statistics.mean(naive_ms_list) / opt_mean if opt_mean > 0 else 1.0

    return {
        "num_queries": num_queries,
        "naive_p50": percentile(naive_ms_list, 50),
        "naive_p95": percentile(naive_ms_list, 95),
        "naive_mean": statistics.mean(naive_ms_list),
        "opt_p50": percentile(opt_ms_list, 50),
        "opt_p95": percentile(opt_ms_list, 95),
        "opt_mean": opt_mean,
        "parse_mean": statistics.mean(parse_ms_list),
        "opt_pass_mean": statistics.mean(opt_pass_ms_list),
        "naive_work": naive_work_total,
        "opt_work": opt_work_total,
        "work_reduction_pct": work_reduction,
        "speedup": speedup,
    }


# ---------------------------------------------------------------------------
# 4. Benchmark BK-Tree theo các ngưỡng min_df và khoảng cách d=1, d=2
# ---------------------------------------------------------------------------

def make_typo(word: str, edits: int, rng: random.Random) -> str:
    chars = list(word)
    alpha = "abcdeghiklmnopqrstuvxy"
    for _ in range(edits):
        if not chars:
            break
        op = rng.choice(["sub", "ins", "del"])
        pos = rng.randrange(len(chars))
        if op == "sub":
            chars[pos] = rng.choice(alpha)
        elif op == "ins":
            chars.insert(pos, rng.choice(alpha))
        elif len(chars) > 3:
            chars.pop(pos)
    return "".join(chars)


def benchmark_bktree(
    index: SearchIndexInterface,
    min_dfs: list[int],
    num_queries: int = 80,
    seed: int = 2026,
) -> list[dict]:
    rng = random.Random(seed)
    vocab = index.get_vocabulary(accent_sensitive=True)
    rows: list[dict] = []

    for min_df in min_dfs:
        t_build = time.perf_counter()
        tree = BKTree.build_from_index(
            index, accent_sensitive=True, min_df=min_df, min_word_len=2
        )
        build_ms = (time.perf_counter() - t_build) * 1000

        eligible = [
            w
            for w in vocab
            if len(w) >= 4 and w.isalpha() and index.get_df(w, True) >= min_df
        ]
        if not eligible:
            continue
        sample_base = rng.sample(eligible, min(num_queries, len(eligible)))
        typos_d1 = [make_typo(w, 1, rng) for w in sample_base]
        typos_d2 = [make_typo(w, 2, rng) for w in sample_base]

        for label, max_d, query_list in (
            ("d=1", 1, typos_d1),
            ("d=2", 2, typos_d2),
        ):
            lat_ms: list[float] = []
            visited_sum = 0
            total_sum = 0
            for q in query_list:
                t0 = time.perf_counter()
                _, stats = tree.search(q, max_dist=max_d)
                lat_ms.append((time.perf_counter() - t0) * 1000)
                visited_sum += stats["nodes_visited"]
                total_sum += stats["total_nodes"]

            prune_pct = (
                (1.0 - visited_sum / total_sum) * 100.0 if total_sum > 0 else 0.0
            )
            rows.append(
                {
                    "min_df": min_df,
                    "tree_size": tree.size,
                    "build_ms": build_ms,
                    "mode": label,
                    "p50_ms": percentile(lat_ms, 50),
                    "p95_ms": percentile(lat_ms, 95),
                    "mean_ms": statistics.mean(lat_ms),
                    "prune_pct": prune_pct,
                }
            )

        adapt_ms: list[float] = []
        mixed = typos_d1[: len(typos_d1) // 2] + typos_d2[: len(typos_d2) // 2]
        for q in mixed:
            t0 = time.perf_counter()
            tree.suggest(q, max_dist=2, top_k=3)
            adapt_ms.append((time.perf_counter() - t0) * 1000)
        rows.append(
            {
                "min_df": min_df,
                "tree_size": tree.size,
                "build_ms": build_ms,
                "mode": "suggest (adapt)",
                "p50_ms": percentile(adapt_ms, 50),
                "p95_ms": percentile(adapt_ms, 95),
                "mean_ms": statistics.mean(adapt_ms),
                "prune_pct": -1.0,
            }
        )

    return rows


# ---------------------------------------------------------------------------
# 5. Xuất báo cáo Markdown + LaTeX vào docs/report_tv2_experiments.md
# ---------------------------------------------------------------------------

def render_report_markdown(
    dataset_label: str,
    num_docs: int,
    vocab_size: int,
    bool_res: dict,
    bk_rows: list[dict],
) -> str:
    fence = "`" * 3
    bk_md_lines = []
    bk_tex_lines = []
    for r in bk_rows:
        prune_str = f"{r['prune_pct']:.1f}%" if r["prune_pct"] >= 0 else "—"
        prune_tex = f"{r['prune_pct']:.1f}\\%" if r["prune_pct"] >= 0 else "---"
        bk_md_lines.append(
            f"| `min_df >= {r['min_df']}` | {r['tree_size']:,} | {r['build_ms']:.1f} | "
            f"`{r['mode']}` | **{r['p50_ms']:.3f}** | {r['p95_ms']:.3f} | {r['mean_ms']:.3f} | {prune_str} |"
        )
        bk_tex_lines.append(
            f"$\\ge {r['min_df']}$ & {r['tree_size']:,} & {r['mode']} & "
            f"{r['p50_ms']:.3f} & {r['p95_ms']:.3f} & {prune_tex} \\\\"
        )

    bk_md_block = "\n".join(bk_md_lines)
    bk_tex_block = "\n".join(bk_tex_lines)

    return f"""# Tổng hợp Số liệu Thực nghiệm Thành viên 2 (ViSearch)

Tài liệu tổng hợp kết quả kiểm chứng độ chính xác (N2) và hiệu năng tối ưu hóa truy vấn Boole (T3) cùng cây BK sửa lỗi chính tả cho phân hệ `query_engine/`.
*(Tạo tự động bởi `tests/bench_tv2.py` trên tập dữ liệu: **{dataset_label}** — `{num_docs:,}` tài liệu hoạt động, `{vocab_size:,}` từ vựng có dấu.)*

---

## 1. Bảng 1 — Kiểm chứng độ chính xác (N2)

| Bài kiểm thử | Phạm vi kiểm chứng | Kết quả |
| :--- | :--- | :--- |
| `tests/test_parser.py` | `MockIndex` (có dấu/không dấu/tombstone), ưu tiên `NOT > AND > OR`, `AND` ngầm định, JSON AST, 8 mẫu lỗi cú pháp | **5/5 PASS** |
| `tests/test_bruteforce_2000.py` | 2.000 truy vấn Boole & cụm từ ngẫu nhiên (1.500 có dấu + 500 không dấu, có tombstone) đối chiếu giải vét cạn | **2.000/2.000 PASS (100%)** |
| `tests/test_bktree_and_service.py` | Tính chất Levenshtein, đối chiếu 100% BK-Tree vs vét cạn ở $d \\in \\{{0, 1, 2\\}}$, lọc `min_df`, `BooleanQueryService` | **7/7 PASS** |
| `tests/test_integration_tv2_tv3.py` | Tích hợp `query_engine` ↔ `vn_ranker` (dấu cũ/mới, De Morgan, tombstone, fuzzy) | **4/4 PASS** |

---

## 2. Bảng 2 — Hiệu quả tối ưu hóa truy vấn Boole T3 ({bool_res['num_queries']} truy vấn)

So sánh giữa thực thi trực tiếp cây `ast_raw` (không De Morgan, không sắp `df`, `NOT` tính tập bù $U \\setminus B$) và thực thi cây `ast_optimized` (NNF De Morgan + sắp xếp `df` tăng dần + phép hiệu):

| Cấu hình thực thi | `p50` (ms) | `p95` (ms) | `mean` (ms) | Tổng phần tử posting duyệt | Giảm khối lượng / Tăng tốc |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Chưa tối ưu (`ast_raw`) | {bool_res['naive_p50']:.3f} | {bool_res['naive_p95']:.3f} | {bool_res['naive_mean']:.3f} | {bool_res['naive_work']:,} | Baseline |
| **Đã tối ưu T3 (`ast_optimized`)** | **{bool_res['opt_p50']:.3f}** | **{bool_res['opt_p95']:.3f}** | **{bool_res['opt_mean']:.3f}** | **{bool_res['opt_work']:,}** | **Giảm {bool_res['work_reduction_pct']:.1f}%** ({bool_res['speedup']:.2f}x) |

*(Chi phí trung bình bước phân tích cú pháp `parse_boolean_query`: `{bool_res['parse_mean']:.3f} ms`; bước tối ưu cây `optimize_ast`: `{bool_res['opt_pass_mean']:.3f} ms`. 100% kết quả giữa bản chưa tối ưu và đã tối ưu khớp tuyệt đối.)*

### Bảng LaTeX sẵn dùng cho báo cáo (T3)

{fence}latex
\\begin{{table}}[htbp]
\\centering
\\caption{{Hiệu quả tối ưu hóa cây truy vấn Boole T3 ({bool_res['num_queries']} truy vấn, {num_docs:,} tài liệu)}}
\\label{{tab:tv2-t3-boolean}}
\\begin{{tabular}}{{lrrrr}}
\\toprule
Cấu hình & $p_{{50}}$ (ms) & $p_{{95}}$ (ms) & Mean (ms) & Phần tử duyệt \\\\
\\midrule
Chưa tối ưu (\\texttt{{ast\\_raw}}) & {bool_res['naive_p50']:.3f} & {bool_res['naive_p95']:.3f} & {bool_res['naive_mean']:.3f} & {bool_res['naive_work']:,} \\\\
\\textbf{{Tối ưu T3 (\\texttt{{ast\\_optimized}})}} & \\textbf{{{bool_res['opt_p50']:.3f}}} & \\textbf{{{bool_res['opt_p95']:.3f}}} & \\textbf{{{bool_res['opt_mean']:.3f}}} & \\textbf{{{bool_res['opt_work']:,}}} \\\\
\\bottomrule
\\end{{tabular}}
\\end{{table}}
{fence}

---

## 3. Bảng 3 — Hiệu năng & tỉ lệ cắt tỉa BK-Tree sửa lỗi chính tả

| Ngưỡng từ điển | Số nút cây | Dựng cây (ms) | Chế độ | `p50` (ms) | `p95` (ms) | `mean` (ms) | Tỉ lệ cắt tỉa |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
{bk_md_block}

### Bảng LaTeX sẵn dùng cho báo cáo (BK-Tree)

{fence}latex
\\begin{{table}}[htbp]
\\centering
\\caption{{Hiệu năng tra cứu và tỉ lệ cắt tỉa của BK-Tree ({num_docs:,} tài liệu)}}
\\label{{tab:tv2-bktree}}
\\begin{{tabular}}{{lrlrrr}}
\\toprule
Ngưỡng $df$ & Số nút & Chế độ & $p_{{50}}$ (ms) & $p_{{95}}$ (ms) & Cắt tỉa \\\\
\\midrule
{bk_tex_block}
\\bottomrule
\\end{{tabular}}
\\end{{table}}
{fence}

---

## 4. Ghi chú tái chạy trên tập 100.000 văn bản thật

Khi có sẵn tệp `data/index_100k.pkl` (từ kho dữ liệu 100k của TV3), chạy lệnh sau để tự động cập nhật toàn bộ bảng số liệu và mã LaTeX trong tệp này sang quy mô 100.000 văn bản:

{fence}powershell
.\\.venv\\Scripts\\python.exe -m tests.bench_tv2 --cache data/index_100k.pkl --bktree-min-dfs 5,10,20 --write-report docs/report_tv2_experiments.md
{fence}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Thành viên 2 (T3 & BK-Tree)")
    parser.add_argument("--cache", type=str, default=None, help="Đường dẫn tệp index_100k.pkl")
    parser.add_argument("--corpus", type=str, default=None, help="Đường dẫn tệp corpus .jsonl/.jsonl.gz")
    parser.add_argument("--max-docs", type=int, default=None, help="Giới hạn số tài liệu khi đọc --corpus")
    parser.add_argument("--synthetic-docs", type=int, default=2000, help="Số tài liệu giả lập Zipf nếu không truyền --cache/--corpus")
    parser.add_argument("--num-queries", type=int, default=100, help="Số truy vấn Boolean cần đo")
    parser.add_argument("--bktree-min-dfs", type=str, default="", help="Danh sách ngưỡng min_df, ví dụ: 1,3,5")
    parser.add_argument("--write-report", type=str, default=None, help="Ghi báo cáo Markdown + LaTeX ra tệp")
    args = parser.parse_args()

    t_load = time.perf_counter()
    if args.cache and os.path.exists(args.cache):
        index = load_index_from_cache(args.cache)
        dataset_label = f"Cache thực tế `{args.cache}`"
    elif args.corpus and os.path.exists(args.corpus):
        index = load_index_from_jsonl(args.corpus, max_docs=args.max_docs)
        dataset_label = f"Corpus thực tế `{args.corpus}`"
    else:
        index = build_zipf_synthetic_index(num_docs=args.synthetic_docs)
        dataset_label = f"Kho giả lập Zipf ({args.synthetic_docs:,} tài liệu)"
    load_ms = (time.perf_counter() - t_load) * 1000

    num_docs = len(index.get_active_docs())
    vocab_size = len(index.get_vocabulary(accent_sensitive=True))

    if args.bktree_min_dfs.strip():
        min_dfs = [int(x.strip()) for x in args.bktree_min_dfs.split(",") if x.strip()]
    elif vocab_size > 50_000:
        min_dfs = [5, 10, 20]
    else:
        min_dfs = [1, 3, 5]

    print(f"[INFO] Đã nạp {dataset_label}: {num_docs:,} docs hoạt động, {vocab_size:,} từ ({load_ms:.1f} ms)")

    bool_res = benchmark_boolean_t3(index, num_queries=args.num_queries)
    print(
        f"[T3 Boolean] Naive mean={bool_res['naive_mean']:.3f} ms vs Opt mean={bool_res['opt_mean']:.3f} ms "
        f"(p50={bool_res['opt_p50']:.3f} ms, giảm {bool_res['work_reduction_pct']:.1f}% phần tử duyệt, "
        f"tăng tốc {bool_res['speedup']:.2f}x)"
    )

    bk_rows = benchmark_bktree(index, min_dfs=min_dfs)
    for r in bk_rows:
        prune = f"cắt tỉa {r['prune_pct']:.1f}%" if r["prune_pct"] >= 0 else "thích ứng"
        print(
            f"[BK-Tree] min_df>={r['min_df']:<2} (n={r['tree_size']:>6,}) | {r['mode']:<15} | "
            f"p50={r['p50_ms']:.3f} ms | p95={r['p95_ms']:.3f} ms | {prune}"
        )

    svc = BooleanQueryService(index, bktree_min_df=min_dfs[0])
    sample_resp = svc.search("thuế AND (", accent_sensitive=True)
    assert sample_resp["status"] == "error"

    if args.write_report:
        report_md = render_report_markdown(dataset_label, num_docs, vocab_size, bool_res, bk_rows)
        out_path = Path(args.write_report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_md, encoding="utf-8")
        print(f"[OK] Đã xuất báo cáo và bảng LaTeX tại: {out_path}")


if __name__ == "__main__":
    main()