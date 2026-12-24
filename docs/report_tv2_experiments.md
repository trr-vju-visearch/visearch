# Tổng hợp Số liệu Thực nghiệm Thành viên 2 (ViSearch)

Tài liệu tổng hợp kết quả kiểm chứng độ chính xác (N2) và hiệu năng tối ưu hóa truy vấn Boole (T3) cùng cây BK sửa lỗi chính tả cho phân hệ `query_engine/`.
*(Tạo tự động bởi `tests/bench_tv2.py` trên tập dữ liệu: **Cache thực tế `data/index_100k.pkl`** — `100,000` tài liệu hoạt động, `553,793` từ vựng có dấu.)*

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
| Chưa tối ưu (`ast_raw`) | 0.024 | 14.288 | 6.177 | 10,140,366 | Baseline |
| **Đã tối ưu T3 (`ast_optimized`)** | **0.008** | **0.060** | **0.041** | **91,252** | **Giảm 99.1%** (150.76x) |

*(Chi phí trung bình bước phân tích cú pháp `parse_boolean_query`: `0.145 ms`; bước tối ưu cây `optimize_ast`: `0.021 ms`. 100% kết quả giữa bản chưa tối ưu và đã tối ưu khớp tuyệt đối.)*

### Bảng LaTeX sẵn dùng cho báo cáo (T3)

```latex
\begin{table}[htbp]
\centering
\caption{Hiệu quả tối ưu hóa cây truy vấn Boole T3 (100 truy vấn, 100,000 tài liệu)}
\label{tab:tv2-t3-boolean}
\begin{tabular}{lrrrr}
\toprule
Cấu hình & $p_{50}$ (ms) & $p_{95}$ (ms) & Mean (ms) & Phần tử duyệt \\
\midrule
Chưa tối ưu (\texttt{ast\_raw}) & 0.024 & 14.288 & 6.177 & 10,140,366 \\
\textbf{Tối ưu T3 (\texttt{ast\_optimized})} & \textbf{0.008} & \textbf{0.060} & \textbf{0.041} & \textbf{91,252} \\
\bottomrule
\end{tabular}
\end{table}
```

---

## 3. Bảng 3 — Hiệu năng & tỉ lệ cắt tỉa BK-Tree sửa lỗi chính tả

| Ngưỡng từ điển | Số nút cây | Dựng cây (ms) | Chế độ | `p50` (ms) | `p95` (ms) | `mean` (ms) | Tỉ lệ cắt tỉa |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| `min_df >= 5` | 74,972 | 5169.1 | `d=1` | **18.946** | 32.318 | 19.151 | 96.8% |
| `min_df >= 5` | 74,972 | 5169.1 | `d=2` | **135.018** | 200.978 | 130.825 | 81.1% |
| `min_df >= 5` | 74,972 | 5169.1 | `suggest (adapt)` | **35.044** | 210.135 | 70.701 | — |
| `min_df >= 10` | 40,835 | 3618.0 | `d=1` | **11.681** | 19.219 | 12.152 | 95.6% |
| `min_df >= 10` | 40,835 | 3618.0 | `d=2` | **63.784** | 80.486 | 60.484 | 78.6% |
| `min_df >= 10` | 40,835 | 3618.0 | `suggest (adapt)` | **13.149** | 90.718 | 28.237 | — |
| `min_df >= 20` | 24,261 | 1854.6 | `d=1` | **7.093** | 11.589 | 7.301 | 95.2% |
| `min_df >= 20` | 24,261 | 1854.6 | `d=2` | **43.522** | 64.586 | 44.347 | 76.0% |
| `min_df >= 20` | 24,261 | 1854.6 | `suggest (adapt)` | **11.350** | 63.440 | 23.447 | — |

### Bảng LaTeX sẵn dùng cho báo cáo (BK-Tree)

```latex
\begin{table}[htbp]
\centering
\caption{Hiệu năng tra cứu và tỉ lệ cắt tỉa của BK-Tree (100,000 tài liệu)}
\label{tab:tv2-bktree}
\begin{tabular}{lrlrrr}
\toprule
Ngưỡng $df$ & Số nút & Chế độ & $p_{50}$ (ms) & $p_{95}$ (ms) & Cắt tỉa \\
\midrule
$\ge 5$ & 74,972 & d=1 & 18.946 & 32.318 & 96.8\% \\
$\ge 5$ & 74,972 & d=2 & 135.018 & 200.978 & 81.1\% \\
$\ge 5$ & 74,972 & suggest (adapt) & 35.044 & 210.135 & --- \\
$\ge 10$ & 40,835 & d=1 & 11.681 & 19.219 & 95.6\% \\
$\ge 10$ & 40,835 & d=2 & 63.784 & 80.486 & 78.6\% \\
$\ge 10$ & 40,835 & suggest (adapt) & 13.149 & 90.718 & --- \\
$\ge 20$ & 24,261 & d=1 & 7.093 & 11.589 & 95.2\% \\
$\ge 20$ & 24,261 & d=2 & 43.522 & 64.586 & 76.0\% \\
$\ge 20$ & 24,261 & suggest (adapt) & 11.350 & 63.440 & --- \\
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
