# Tổng hợp Số liệu Thực nghiệm Thành viên 3 (ViSearch)

Tài liệu tổng hợp toàn bộ số liệu thực nghiệm **đã kiểm chứng** (kèm bảng LaTeX sẵn dùng) cho phần việc Thành viên 3 trên nhánh `feat/tv3-vn-ranker` (cập nhật ngày **2026-12-21**, Phiên 4). Báo cáo bàn giao cho TV1/TV2/TV4 xem tại [`docs/report_handoff_tv3.md`](report_handoff_tv3.md).

---

## 1. Bảng 1 — Kho dữ liệu tiếng Việt (N1)

Thu thập bằng `vn_ranker/corpus.py` theo cơ chế streaming trực tiếp `.xml.bz2` từ mirror Wikimedia `dumps.wikimedia.your.org` (không bung XML/bz2 thô ra đĩa). Các bộ 1k, 10k, 100k dùng chung tiền tố `doc_id` liên tiếp `0..N-1` (trộn xen kẽ `viwikisource_legal` và `viwiki` tỉ lệ `1:9` khi còn pool pháp luật).

| Tệp (`data/`, đã `.gitignore`) | Số tài liệu | `viwikisource_legal` | `viwiki` | Dung lượng | Ghi chú (đo ở Phiên 2) |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `corpus_1k.jsonl` | 1.000 | 100 | 900 | `8.3 MB` | Tiền tố dùng cho unit test thực tế |
| `corpus_10k.jsonl` | 10.000 | 1.000 | 9.000 | `77 MB` | Tiền tố kiểm thử mở rộng |
| `corpus_100k.jsonl.gz` | 100.000 | 1.944 | 98.056 | `95 MB` | Stream hết `138.6 s`, 0 trường rỗng |
| `index_100k.pkl` | 100.000 | — | — | `339 MB` | Lập chỉ mục `41.57 s`, load `1.48–1.54 s`, `avgdl=529.0`, `vocab_acc=553,793`, `vocab_noacc=530,853`, RSS `1.06 GB` |

*(Tổng dung lượng `data/` trước khi chạy N4: ~519 MiB; tệp đầu ra N4 cục bộ `data/n4_eval/` chỉ thêm ~30.6 KB.)*

---

## 2. Bảng 2 — Kiểm chứng độ chính xác (N2 & Định lý T5)

| Bài kiểm thử | Bộ dữ liệu / Phạm vi | Kết quả | Thời gian / Ghi chú |
| :--- | :--- | :--- | :--- |
| `tests/test_wand_1000.py` (N2) | `MockRankedIndex` (1.000 doc, 30 tombstone, BM25/TF-IDF, `df > N/2`) | **1.000/1.000 PASS** | `2.216,8 ms` (cắt tỉa **79.5%**, chấm `239,514/1,166,116` postings) |
| `tests/test_compact_index.py` (N2) | `CompactRankedIndex` (Python & C++17 `_wand_cpp`, có tombstone) | **1.000/1.000 PASS** | Khớp 100% với `exhaustive_search` cả 2 engine |
| `tests/bench_wand_100k.py` | 100.000 doc thật (`corpus_100k.jsonl.gz`), 30 truy vấn đầu | **30/30 PASS** | Khớp tuyệt đối **bit-for-bit** (`-ffp-contract=off` + Shewchuk `fsum`) |
| `tests/test_bruteforce_2000.py` (TV2) | Boolean & Phrase AST vs vét cạn | **2.000/2.000 PASS** | `759.3 ms` (chạy kiểm chứng lại Phiên 4) |
| `tests/test_integration_tv2_tv3.py` | Tích hợp TV2 `query_engine` ↔ TV3 `vn_ranker` + snippet XSS | **4/4 PASS** | Phiên 3 — dấu cũ/mới, không dấu, De Morgan, tombstone, fuzzy |
| `tests/test_n4_eval.py` | Unit test harness N4 (`dcg/ndcg`, TREC I/O, export, compare, silver qrels, `--mode compare --build-qrels`) | **7/7 PASS** | Phiên 4 |
| `tests/test_service.py` | Unit test `hybrid_search`, `JsonlDocStore`, HTTP server (`/health`, `/search`, `400`/`404`) | **4/4 PASS** | Phiên 4 |
| Tổng `unittest discover` | Toàn bộ repo (`tests/test_*.py`) | **46/46 PASS** | `7.010 s` (0 failures, 0 errors, Phiên 4) |

---

## 3. Bảng 3 — Hiệu năng top-10 BM25 trên 100.000 văn bản (N3)

Đo ở **Phiên 2** bằng `tests/bench_wand_100k.py` (`k=10`, BM25 $k_1=1.2, b=0.75$, 100 truy vấn thực tế: pháp luật + Wikipedia + có dấu/không dấu; Exhaustive đo trên 30 truy vấn đầu):

| Engine | `p50` (ms) | `p95` (ms) | `p99` (ms) | `mean` (ms) | `max` (ms) | Cắt tỉa | Mục tiêu N3 (`p50 < 30 ms`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Exhaustive (Python, 30 câu đầu) | — | — | — | `182.52` | — | `0.00%` | Baseline |
| Exhaustive (C++17, 30 câu đầu) | `156.90` | — | — | `220.27` | — | `0.00%` | Baseline |
| WAND (Python thuần) | `66.81` | `149.99` | `180.48` | `74.06` | `211.24` | `96.56%` | Chưa đạt (`2.46x` so với Exhaustive) |
| **WAND (C++17 `_wand_cpp`)** | **`2.69`** | **`6.07`** | **`7.73`** | **`2.89`** | **`7.91`** | **`96.56%`** | **ĐẠT** (`24.8x` nhanh hơn Python ở `p50`; `76.2x` nhanh hơn Exhaustive ở `mean`) |

*(Cả 2 bản WAND chấm đúng `434,098 / 12,608,772` postings; bản C++17 thực hiện `skips=3,268,249`, `pivots=3,702,446`. Lưu ý: kết quả đo N4 cục bộ Phiên 3 trên 50 truy vấn con cũng nhất quán hoàn toàn: `p50=2.50 ms`, `p95=5.21 ms`, `mean=2.90 ms`, `max=9.33 ms`.)*

### Bảng 3b — Độ trễ dịch vụ HTTP nội bộ (`vn_ranker/service.py`) trên 100.000 văn bản

Đo ở **Phiên 4** qua loopback `127.0.0.1` (`ThreadingHTTPServer` stdlib, nạp `data/index_100k.pkl` trong **`1.65 s`**, bao gồm cả chi phí HTTP, parse JSON và trích đoạn `snippet_html` fallback `title`):

| Nhóm truy vấn | Số truy vấn | `p50` (ms) | `p95` (ms) | `mean` (ms) | `max` (ms) | Ghi chú |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| WAND tự do (`GET /search`) | 20 | **`5.08`** | **`7.31`** | **`4.77`** | `8.49` | Đạt xa N3 (`< 30 ms`) |
| Boolean AST (`GET /search`) | 5 | `10.66` | `528.03` | `115.00` | `528.03` | `doanh nghiệp AND NOT thuế` (`3.397` hits) bị chậm do chấm lại BM25 bằng Python |

### Bảng LaTeX sẵn dùng cho báo cáo

```latex
\begin{table}[htbp]
\centering
\caption{Hiệu năng truy vấn Top-10 BM25 trên tập 100.000 văn bản tiếng Việt (N3, 100 truy vấn)}
\label{tab:n3-wand-100k}
\begin{tabular}{lrrrrr}
\toprule
Thuật toán / Engine & $p_{50}$ (ms) & $p_{95}$ (ms) & $p_{99}$ (ms) & Mean (ms) & Tỉ lệ cắt tỉa \\
\midrule
Exhaustive (Python, 30 câu đầu) & --- & --- & --- & 182.52 & 0.00\% \\
Exhaustive (C++17, 30 câu đầu)  & 156.90 & --- & --- & 220.27 & 0.00\% \\
WAND (Python thuần)             & 66.81 & 149.99 & 180.48 & 74.06 & 96.56\% \\
\textbf{WAND (C++17 \texttt{\_wand\_cpp})} & \textbf{2.69} & \textbf{6.07} & \textbf{7.73} & \textbf{2.89} & \textbf{96.56\%} \\
\bottomrule
\end{tabular}
\end{table}
```

---

## 4. Đối chiếu `nDCG@10` với Pyserini/Lucene (N4)

### 4.1. Hai khác biệt kỹ thuật đã biết ở Lucene 9 `BM25Similarity`
1. **Bỏ hằng số $(k_1 + 1)$ trong công thức điểm:** Với $k_1 = 1.2$, điểm thô ViSearch gấp điểm Lucene khoảng `2.20x` nhưng **thứ tự xếp hạng không đổi**. Harness `tests/eval_n4_ndcg.py` tự động báo cáo `Mean Score Ratio (vi/py)` để kiểm chứng đặc tính này.
2. **Lượng tử hóa độ dài tài liệu 1 byte (`SmallFloat`) và tính toán `float32`:** Có thể gây sai khác nhỏ ở các tài liệu gần hòa điểm, nên tiêu chí N4 đo bằng `|Δ nDCG@10| <= 0.01` (hoặc `Proxy nDCG@10 vs Pyserini-as-ideal >= 0.99`).

### 4.2. Kết quả đã chạy cục bộ trên Mac (phần ViSearch)
Máy Mac hiện chỉ có Java 8 (`1.8.0_513`), chưa cài JDK 21/`pyserini` và còn `33 GiB` trống → **chưa chạy Pyserini trên Mac** để giữ gọn máy. Đã chạy xong phần ViSearch cục bộ trên 100.000 văn bản bằng `tests/eval_n4_ndcg.py` (`Q01..Q50`: 20 pháp luật có dấu + 20 Wikipedia có dấu + 10 không dấu):

- Nạp `data/index_100k.pkl`: **`1.48 s`**
- Độ trễ C++17 WAND (50 truy vấn): **`p50=2.50 ms`** | **`p95=5.21 ms`** | **`mean=2.90 ms`** | `max=9.33 ms`
- Tệp xuất tại `data/n4_eval/` (đã `.gitignore`):
  - `queries_n4.tsv` (`2.0 KB`, 50 truy vấn)
  - `visearch_run.trec` (`22 KB`, 50 × top-10 theo chuẩn TREC 6 cột)
  - `qrels_silver.txt` (`6.6 KB`, nhãn 0–3 tự động theo `title`/`text` coverage: `labels={0: 0, 1: 320, 2: 105, 3: 75}`, tự kiểm chứng `nDCG@10 = 0.9431`)
- Smoke-test chế độ `--mode compare` (tự đối chiếu `visearch_run.trec` với chính nó): `Proxy nDCG@10 = 1.0000`, `Top-10 Jaccard = 1.0000`, `Top-10 Recall = 1.0000`, `Exact Rank@10 = 100.0%`, `|Δ nDCG@10| = 0.0000`.

### 4.3. Hướng dẫn chạy đối chiếu Pyserini 0 đồng (Google Colab Free hoặc PC Windows)

> **Lưu ý:** Chạy trên Google Colab Free (có sẵn RAM/disk rộng) hoặc PC Windows dự phòng có cài JDK 21 để không cài thêm JDK nặng lên Mac.

```bash
# Bước 1: Lấy repo & nhánh feat/tv3-vn-ranker, tải data/corpus_100k.jsonl.gz (hoặc upload lên Colab)
git clone -b feat/tv3-vn-ranker https://github.com/trr-vju-visearch/visearch.git
cd visearch

# Bước 2: Cài Pyserini (trên Colab Free thường có sẵn Java 11/21; nếu cần JDK 21: apt-get install -y openjdk-21-jdk)
pip install -q pyserini faiss-cpu

# Cách 1 (đường nhanh — dùng lại data/n4_eval/visearch_run.trec đã đo trên Mac, chỉ upload corpus_100k.jsonl.gz + visearch_run.trec)
python tests/eval_n4_ndcg.py --mode pyserini --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --threads 4
python tests/eval_n4_ndcg.py --mode compare --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --build-qrels

# Cách 2 (chạy trọn gói cả ViSearch + Pyserini trên cùng máy Colab/Windows)
python tests/eval_n4_ndcg.py \
  --mode all \
  --corpus data/corpus_100k.jsonl.gz \
  --cache data/index_100k.pkl \
  --out-dir data/n4_eval \
  --build-qrels \
  --threads 4
```

*(Nếu chỉ muốn đo nhanh 1 chỉ mục có dấu 40 truy vấn `Q01..Q40`, thêm cờ `--accent-only`.)*
