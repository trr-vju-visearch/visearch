# Tổng hợp Số liệu Thực nghiệm Thành viên 3 (ViSearch)

Tài liệu tổng hợp toàn bộ số liệu thực nghiệm **đã kiểm chứng** (kèm bảng LaTeX sẵn dùng) cho phần việc Thành viên 3 (cập nhật ngày **2026-12-27**). Hướng dẫn tích hợp cho TV1/TV2/TV4 xem tại [`docs/report_handoff_tv3.md`](report_handoff_tv3.md).

---

## 1. Bảng 1 — Kho dữ liệu tiếng Việt (N1)

Thu thập bằng `vn_ranker/corpus.py` theo cơ chế streaming trực tiếp `.xml.bz2` từ mirror Wikimedia `dumps.wikimedia.your.org` (không bung XML/bz2 thô ra đĩa). Các bộ 1k, 10k, 100k dùng chung tiền tố `doc_id` liên tiếp `0..N-1` (trộn xen kẽ `viwikisource_legal` và `viwiki` tỉ lệ `1:9` khi còn pool pháp luật).

| Tệp (`data/`, đã `.gitignore`) | Số tài liệu | `viwikisource_legal` | `viwiki` | Dung lượng | Ghi chú |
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
| `tests/test_bruteforce_2000.py` (TV2) | Boolean & Phrase AST vs vét cạn | **2.000/2.000 PASS** | `670.4 ms` |
| `tests/test_integration_tv2_tv3.py` | Tích hợp TV2 `query_engine` ↔ TV3 `vn_ranker` + snippet XSS | **4/4 PASS** | Dấu cũ/mới, không dấu, De Morgan, tombstone, fuzzy |
| `tests/test_integration_tv1_tv2_tv3.py` | Tích hợp trực tiếp TV1 `core_index.ViSearchIndex` + TV2 + TV3 + HTTP `--tv1-index` + TV4 `ExternalEngineRuntime` (PR #22) | **5/5 PASS** | 3 codec (`elias_fano`/`vbyte`/`roaring`), trước/sau `merge_segments()`, `PhraseNode`, `BK-Tree` lazy, `error_pos`, `JsonlDocStore`, 100 doc thật, `get_health_counts()`, cache `live_codecs`, vòng đời `.txt`/`.docx`/`.pdf` và persistence TV4 |
| `tests/test_n4_eval.py` | Unit test harness N4 (`dcg/ndcg`, TREC I/O, export, compare, silver qrels, `--mode compare --build-qrels`) | **7/7 PASS** | Đủ 7 kịch bản kiểm thử |
| `tests/test_service.py` | Unit test `hybrid_search`, `BK-Tree`, `JsonlDocStore`, `load_service_index`, `error_pos`, C++17 `rank_candidates` bit-for-bit vs Python, HTTP server (`/health`, `/search`, `400`/`404`) | **7/7 PASS** | Đủ 7 kịch bản kiểm thử |
| `tests/test_build_cpp.py` | Unit test nhận diện trình biên dịch POSIX/Windows cho `build_cpp.py` | **6/6 PASS** | Đủ 6 kịch bản kiểm thử |
| `tests/test_tv1_adapter.py` | Unit test `TV1RankedAdapter` & kiểm chứng `ViSearchIndex` | **9/9 PASS** | 0 skipped (cả 3 test `ViSearchIndex` thật đều PASS) |
| `proofs/ViSearchT5Wand.lean` (M6, T5) | Chứng minh hình thức bằng Lean 4.37.1 cho thuật toán WAND (`wand_pruning_safe`, `wand_early_stop_safe`, `skip_any_prefix_cursor_safe`, `wandSearch_eq_exhaustive`) | **PASS (0 `sorry`, 0 cảnh báo)** | Kiểm chứng tự động trên GitHub Actions (`.github/workflows/lean-ci.yml`) |
| Tổng `unittest discover` | Toàn bộ repo (`tests/test_*.py`, gồm `tests/test_member1.py` 11/11) | **87/87 PASS** (`0 skipped`) | `10.705 s` (0 failures, 0 errors; `test_wand_1000` `2.240,4 ms`, cắt tỉa `79.5%`; tự động hóa CI qua `.github/workflows/python-ci.yml`) |

---

## 3. Bảng 3 — Hiệu năng top-10 BM25 trên 100.000 văn bản (N3)

Đo bằng `tests/bench_wand_100k.py` (`k=10`, BM25 $k_1=1.2, b=0.75$, 100 truy vấn thực tế: pháp luật + Wikipedia + có dấu/không dấu; Exhaustive đo trên 30 truy vấn đầu):

| Engine | `p50` (ms) | `p95` (ms) | `p99` (ms) | `mean` (ms) | `max` (ms) | Cắt tỉa | Mục tiêu N3 (`p50 < 30 ms`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Exhaustive (Python, 30 câu đầu) | — | — | — | `182.52` | — | `0.00%` | Baseline |
| Exhaustive (C++17, 30 câu đầu) | `156.90` | — | — | `220.27` | — | `0.00%` | Baseline |
| WAND (Python thuần) | `66.81` | `149.99` | `180.48` | `74.06` | `211.24` | `96.56%` | Chưa đạt (`2.46x` so với Exhaustive) |
| **WAND (C++17 `_wand_cpp`)** | **`2.69`** | **`6.07`** | **`7.73`** | **`2.89`** | **`7.91`** | **`96.56%`** | **ĐẠT** (`24.8x` nhanh hơn Python ở `p50`; `76.2x` nhanh hơn Exhaustive ở `mean`) |

*(Cả 2 bản WAND chấm đúng `434,098 / 12,608,772` postings; bản C++17 thực hiện `skips=3,268,249`, `pivots=3,702,446`. Kết quả đo N4 cục bộ trên 50 truy vấn con cũng nhất quán: `p50=2.50 ms`, `p95=5.21 ms`, `mean=2.90 ms`, `max=9.33 ms`.)*

### Bảng 3b — Độ trễ dịch vụ HTTP nội bộ (`vn_ranker/service.py`) trên 100.000 văn bản

Đo qua loopback `127.0.0.1` (`ThreadingHTTPServer` stdlib, nạp `data/index_100k.pkl` trong **`1.59 s`**, bao gồm chi phí HTTP, parse JSON và trích đoạn `snippet_html` fallback `title`). Sau khi chuyển `_rank_boolean_candidates()` sang C++17 zero-copy (`_wand_cpp.rank_candidates`, exact Shewchuk `fsum`) và gọi `gc.collect(); gc.freeze()` trong `main()` để triệt tiêu đợt quét GC Gen-1/Gen-2:

| Nhóm truy vấn | Số truy vấn | `p50` (ms) | `p95` (ms) | `mean` (ms) | `max` (ms) | Ghi chú |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| WAND tự do (`GET /search`) | 20 | **`3.69`** | **`10.45`** | **`4.02`** | `11.12` | Đạt xa N3 (`< 30 ms`) |
| Boolean AST trước tối ưu (Python) | 5 | `10.66` | `528.03` | `115.00` | `528.03` | Spike GC + chấm lại BM25 bằng Python |
| **Boolean AST sau tối ưu (C++17 + `gc.freeze`)** | 5 | **`6.76`** | **`7.64`** | **`5.43`** | **`7.64`** | Nhanh hơn `21.2x` ở `mean`, `69.1x` ở `max`; khớp bit-for-bit |

So sánh trực tiếp `_rank_boolean_candidates()` C++17 vs Python thuần (đã `gc.freeze()`, `k=10`, BM25, khớp **7/7 bit-for-bit**):

| Truy vấn Boolean | Số ứng viên (`hits`) | C++17 (ms) | Python (ms) | Tăng tốc | Tổng HTTP (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `doanh nghiệp AND NOT thuế` | `3.397` | **`0.32`** | `7.38` | `22.9x` | `2.37` |
| `luật AND thuế AND thu nhập` | `500` | **`0.11`** | `1.89` | `16.7x` | `2.83` |
| `(hà nội OR hồ chí minh) AND giáo dục` | `1.946` | **`0.49`** | `11.80` | `23.9x` | `7.64` |
| `việt nam AND NOT mỹ` | `11.007` | **`0.52`** | `29.46` | `56.9x` | `6.76` |
| `NOT thuế` | `98.056` | **`0.01`** | `0.01` | — | `7.58` |
| `việt OR nam` (rất rộng) | `43.651` | **`0.97`** | `91.85` | `94.7x` | `5.68` |
| `của OR và OR là` (cực rộng) | `99.780` | **`3.60`** | `310.02` | `86.0x` | `20.10` |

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

### 4.2. Kết quả đối chiếu thực tế trên 100.000 văn bản (N4 — ĐẠT)

Đối chiếu bằng `tests/eval_n4_ndcg.py` trên **50 truy vấn cố định** (`Q01..Q20` pháp luật có dấu, `Q21..Q40` Wikipedia có dấu, `Q41..Q50` không dấu; `k=10`, BM25 $k_1=1.2, b=0.75$) giữa ViSearch C++17 WAND và **Pyserini 2.5.0 / Anserini 2.4.0 (Lucene 104 `BM25Similarity`, pretokenized, `JWhiteSpaceAnalyzer`)**:

- **ViSearch:** nạp `data/index_100k.pkl` trong `1.52 s`; độ trễ **`p50=2.68 ms`** | **`p95=5.09 ms`** | **`mean=2.81 ms`** | `max=6.48 ms` (`500` dòng kết quả tại `data/n4_eval/visearch_run.trec`).
- **Pyserini / Anserini:** lập chỉ mục `100.000` tài liệu không lỗi cho cả 2 bộ sưu tập có dấu (`8 s`) & không dấu (`6 s`, `unindexable=0`, `errors=0`), xuất `500` dòng kết quả tại `data/n4_eval/pyserini_run.trec`.
- **Pooled silver qrels (`data/n4_eval/qrels_silver.txt`):** gộp cả 2 run được `524` cặp `(qid, doc_id)` (`labels={1: 340, 2: 108, 3: 76}`).

#### Bảng 4 — Kết quả đối chiếu N4 ViSearch vs Pyserini/Lucene BM25 (`k=10`)

| Nhóm truy vấn | Số câu | `Proxy nDCG@10` | `Top-10 Jaccard` | `Top-10 Recall` | `Exact Rank@10` | `Mean Score Ratio` | `nDCG@10` ViSearch | `nDCG@10` Pyserini | `\|Δ nDCG@10\|` | `max_q` | Kết quả |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Pháp luật có dấu (`Q01..Q20`) | 20 | `0.9882` | `0.9364` | `0.9650` | `20.0%` | `2.1899` | `0.9391` | `0.9355` | `0.0036` | `0.0325` | ĐẠT |
| Wikipedia có dấu (`Q21..Q40`) | 20 | `0.9898` | `0.9212` | `0.9550` | `5.0%` | `2.1864` | `0.9542` | `0.9506` | `0.0036` | `0.0428` | ĐẠT |
| Có dấu (`Q01..Q40`) | 40 | `0.9890` | `0.9288` | `0.9600` | `12.5%` | `2.1882` | `0.9467` | `0.9431` | `0.0036` | `0.0428` | ĐẠT |
| Không dấu (`Q41..Q50`) | 10 | `0.9813` | `0.8576` | `0.9200` | `0.0%` | `2.1894` | `0.9198` | `0.9231` | `0.0033` | `0.0272` | ĐẠT |
| **Toàn bộ (`Q01..Q50`)** | **50** | **`0.9875`** | **`0.9145`** | **`0.9520`** | **`10.0%`** | **`2.1884`** | **`0.9413`** | **`0.9391`** | **`0.0022`** | **`0.0428`** | **PASS (`≤ 0.01`)** |

*Nhận xét:*
- **`|Δ nDCG@10| = 0.0022`** đạt rất xa ngưỡng N4 (`<= 0.01`); `Top-10 Recall = 0.9520` (`476/500` tài liệu trùng khớp).
- **`Mean Score Ratio (vi/py) = 2.1884`** khớp sát kỳ vọng lý thuyết $k_1 + 1 = 2.20$ (chênh `0.53%`), xác nhận công thức BM25 và IDF chuẩn hóa của ViSearch đồng nhất với Lucene.
- Chênh lệch nhỏ ở thứ hạng (`Exact Rank@10 = 10.0%`, nhưng nhiều câu có Top-5 trùng khít như `Q32`, `Q27`, `Q47`) bắt nguồn đúng từ lượng tử hóa độ dài 1-byte (`SmallFloat`) và phép tính `float32` của Lucene.

#### Bảng LaTeX sẵn dùng cho báo cáo (N4)

```latex
\begin{table}[htbp]
\centering
\caption{Đối chiếu chất lượng xếp hạng BM25 Top-10 giữa ViSearch và Pyserini/Lucene (N4, 100.000 văn bản, $k_1=1.2, b=0.75$)}
\label{tab:n4-ndcg-pyserini}
\begin{tabular}{lrrrrrr}
\toprule
Nhóm truy vấn & Số câu & Recall@10 & Jaccard@10 & Score Ratio & nDCG@10 (Vi / Py) & $|\Delta\text{nDCG@10}|$ \\
\midrule
Pháp luật có dấu (Q01..Q20) & 20 & 0.9650 & 0.9364 & 2.1899 & 0.9391 / 0.9355 & 0.0036 \\
Wikipedia có dấu (Q21..Q40) & 20 & 0.9550 & 0.9212 & 2.1864 & 0.9542 / 0.9506 & 0.0036 \\
Không dấu (Q41..Q50)        & 10 & 0.9200 & 0.8576 & 2.1894 & 0.9198 / 0.9231 & 0.0033 \\
\midrule
\textbf{Toàn bộ (Q01..Q50)} & \textbf{50} & \textbf{0.9520} & \textbf{0.9145} & \textbf{2.1884} & \textbf{0.9413 / 0.9391} & \textbf{0.0022} \\
\bottomrule
\end{tabular}
\end{table}
```

### 4.3. Hướng dẫn tái lập đối chiếu Pyserini/Lucene

> **Yêu cầu:** Môi trường chạy bước Pyserini cần cài **JDK 21** và gói `pyserini` (`pip install pyserini faiss-cpu`).

```bash
# Bước 1: Chuẩn bị repo và dữ liệu data/corpus_100k.jsonl.gz
git clone https://github.com/trr-vju-visearch/visearch.git
cd visearch

# Bước 2: Cài Pyserini (cần JDK 21; trên Debian/Ubuntu có thể cài bằng: apt-get install -y openjdk-21-jdk)
pip install pyserini faiss-cpu

# Cách 1 (chạy riêng Pyserini rồi gộp pool qrels với visearch_run.trec sẵn có)
python tests/eval_n4_ndcg.py --mode pyserini --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --threads 4
python tests/eval_n4_ndcg.py --mode compare --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --build-qrels

# Cách 2 (chạy trọn gói cả ViSearch + Pyserini trên cùng một môi trường)
python tests/eval_n4_ndcg.py \
  --mode all \
  --corpus data/corpus_100k.jsonl.gz \
  --cache data/index_100k.pkl \
  --out-dir data/n4_eval \
  --build-qrels \
  --threads 4
```

*(Nếu chỉ muốn đo nhanh 1 chỉ mục có dấu 40 truy vấn `Q01..Q40`, thêm cờ `--accent-only`.)*
