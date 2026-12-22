# Tổng hợp Số liệu Thực nghiệm Thành viên 2 (ViSearch)

Tài liệu tổng hợp kết quả kiểm chứng độ chính xác (N2) và hiệu năng tối ưu hóa truy vấn Boole (T3) cùng cây BK sửa lỗi chính tả cho phân hệ `query_engine/`.
*(Tạo tự động bởi `tests/bench_tv2.py` trên tập dữ liệu: **Kho giả lập Zipf (2,000 tài liệu)** — `1,960` tài liệu hoạt động, `1,200` từ vựng có dấu.)*

---

## 1. Bảng 1 — Kiểm chứng độ chính xác (N2)

| Bài kiểm thử | Phạm vi kiểm chứng | Kết quả |
| :--- | :--- | :--- |
| `tests/test_parser.py` | `MockIndex` (có dấu/không dấu/tombstone), ưu tiên `NOT > AND > OR`, `AND` ngầm định, JSON AST, 8 mẫu lỗi cú pháp | **5/5 PASS** |
| `tests/test_bruteforce_2000.py` | 2.000 truy vấn Boole & cụm từ ngẫu nhiên (1.500 có dấu + 500 không dấu, có tombstone) đối chiếu giải vét cạn | **2.000/2.000 PASS (100%)** |
| `tests/test_bktree_and_service.py` | Tính chất Levenshtein, đối chiếu 100% BK-Tree vs vét cạn ở $d \in \{0, 1, 2\}$, lọc `min_df`, `BooleanQueryService` | **7/7 PASS** |
| `tests/test_integration_tv2_tv3.py` | Tích hợp `query_engine` ↔ `vn_ranker` (dấu cũ/mới, De Morgan, tombstone, fuzzy) | **4/4 PASS** |

---

## 2. Bảng 2 — Hiệu quả tối ưu hóa truy vấn Boole T3 (100 truy vấn)

So sánh giữa thực thi trực tiếp cây `ast_raw` (không De Morgan, không sắp `df`, `NOT` tính tập bù $U \setminus B$) và thực thi cây `ast_optimized` (NNF De Morgan + sắp xếp `df` tăng dần + phép hiệu):

| Cấu hình thực thi | `p50` (ms) | `p95` (ms) | `mean` (ms) | Tổng phần tử posting duyệt | Giảm khối lượng / Tăng tốc |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Chưa tối ưu (`ast_raw`) | 0.315 | 0.386 | 0.268 | 541,838 | Baseline |
| **Đã tối ưu T3 (`ast_optimized`)** | **0.059** | **0.141** | **0.067** | **200,290** | **Giảm 63.0%** (4.02x) |

*(Chi phí trung bình bước phân tích cú pháp `parse_boolean_query`: `0.019 ms`; bước tối ưu cây `optimize_ast`: `0.082 ms`. 100% kết quả giữa bản chưa tối ưu và đã tối ưu khớp tuyệt đối.)*

### Bảng LaTeX sẵn dùng cho báo cáo (T3)

```latex
\begin{table}[htbp]
\centering
\caption{Hiệu quả tối ưu hóa cây truy vấn Boole T3 (100 truy vấn, 1,960 tài liệu)}
\label{tab:tv2-t3-boolean}
\begin{tabular}{lrrrr}
\toprule
Cấu hình & $p_{50}$ (ms) & $p_{95}$ (ms) & Mean (ms) & Phần tử duyệt \\
\midrule
Chưa tối ưu (\texttt{ast\_raw}) & 0.315 & 0.386 & 0.268 & 541,838 \\
\textbf{Tối ưu T3 (\texttt{ast\_optimized})} & \textbf{0.059} & \textbf{0.141} & \textbf{0.067} & \textbf{200,290} \\
\bottomrule
\end{tabular}
\end{table}
```

---

## 3. Bảng 3 — Hiệu năng & tỉ lệ cắt tỉa BK-Tree sửa lỗi chính tả

| Ngưỡng từ điển | Số nút cây | Dựng cây (ms) | Chế độ | `p50` (ms) | `p95` (ms) | `mean` (ms) | Tỉ lệ cắt tỉa |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| `min_df >= 1` | 1,199 | 32.0 | `d=1` | **0.372** | 1.013 | 0.400 | 89.0% |
| `min_df >= 1` | 1,199 | 32.0 | `d=2` | **1.284** | 4.553 | 1.771 | 67.0% |
| `min_df >= 1` | 1,199 | 32.0 | `suggest (adapt)` | **0.428** | 1.792 | 0.600 | — |
| `min_df >= 3` | 1,199 | 42.5 | `d=1` | **0.466** | 1.281 | 0.580 | 88.7% |
| `min_df >= 3` | 1,199 | 42.5 | `d=2` | **1.494** | 3.418 | 1.648 | 60.5% |
| `min_df >= 3` | 1,199 | 42.5 | `suggest (adapt)` | **0.640** | 1.634 | 0.772 | — |
| `min_df >= 5` | 1,199 | 49.7 | `d=1` | **0.379** | 1.030 | 0.437 | 90.2% |
| `min_df >= 5` | 1,199 | 49.7 | `d=2` | **1.290** | 3.047 | 1.521 | 61.0% |
| `min_df >= 5` | 1,199 | 49.7 | `suggest (adapt)` | **0.451** | 1.130 | 0.558 | — |

### Bảng LaTeX sẵn dùng cho báo cáo (BK-Tree)

```latex
\begin{table}[htbp]
\centering
\caption{Hiệu năng tra cứu và tỉ lệ cắt tỉa của BK-Tree (1,960 tài liệu)}
\label{tab:tv2-bktree}
\begin{tabular}{lrlrrr}
\toprule
Ngưỡng $df$ & Số nút & Chế độ & $p_{50}$ (ms) & $p_{95}$ (ms) & Cắt tỉa \\
\midrule
$\ge 1$ & 1,199 & d=1 & 0.372 & 1.013 & 89.0\% \\
$\ge 1$ & 1,199 & d=2 & 1.284 & 4.553 & 67.0\% \\
$\ge 1$ & 1,199 & suggest (adapt) & 0.428 & 1.792 & --- \\
$\ge 3$ & 1,199 & d=1 & 0.466 & 1.281 & 88.7\% \\
$\ge 3$ & 1,199 & d=2 & 1.494 & 3.418 & 60.5\% \\
$\ge 3$ & 1,199 & suggest (adapt) & 0.640 & 1.634 & --- \\
$\ge 5$ & 1,199 & d=1 & 0.379 & 1.030 & 90.2\% \\
$\ge 5$ & 1,199 & d=2 & 1.290 & 3.047 & 61.0\% \\
$\ge 5$ & 1,199 & suggest (adapt) & 0.451 & 1.130 & --- \\
\bottomrule
\end{tabular}
\end{table}
```

---

## 4. Ghi chú tái chạy trên tập 100.000 văn bản thật

Khi có sẵn tệp `data/index_100k.pkl` (từ kho dữ liệu 100k của TV3), chạy lệnh sau để tự động cập nhật toàn bộ bảng số liệu và mã LaTeX trong tệp này sang quy mô 100.000 văn bản:

```powershell
.\.venv\Scripts\python.exe -m tests.bench_tv2 --cache data/index_100k.pkl --bktree-min-dfs 5,10,20 --write-report docs/report_tv2_experiments.md
```
