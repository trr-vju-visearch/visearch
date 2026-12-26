# Báo cáo Tổng hợp & Hướng dẫn Tích hợp Thành viên 3 (ViSearch)

Tài liệu tổng hợp toàn bộ thành phần đã hoàn thiện và hướng dẫn tích hợp dành cho **TV1 (`core_index/`)**, **TV2 (`query_engine/`)** và **TV4 (`web_app/`)**. Cập nhật ngày **2026-12-27**.

> Tài liệu kỹ thuật kèm theo:
> - Chứng minh toán học & kiểm chứng hình thức Lean 4 cho T5 (WAND): [`docs/proof_T5_wand.md`](proof_T5_wand.md), [`proofs/ViSearchT5Wand.lean`](../proofs/ViSearchT5Wand.lean)
> - Bảng số liệu thực nghiệm & mã LaTeX: [`docs/report_tv3_experiments.md`](report_tv3_experiments.md)

---

## 1. Tổng hợp sản phẩm TV3 & số liệu kiểm chứng

| Hạng mục | Tệp chính | Trạng thái & Số liệu thực tế đã kiểm chứng |
| :--- | :--- | :--- |
| Chuẩn hóa tiếng Việt (F1) | `vn_ranker/normalizer.py` | **Xong.** NFC → chữ thường → dấu thanh **kiểu mới** (`hoà→hòa`, `uỷ→ủy`, `thuý→thúy`, giữ ngoại lệ `qu-`/`gi-`) → bóc dấu nhanh (`str.maketrans`) → tách âm tiết (không lọc stopword) + `tokenize_with_spans()`. |
| Đọc đa định dạng (F1) | `vn_ranker/readers.py` | **Xong.** `.txt` (`utf-8-sig`/`cp1258`/`latin-1`), `.pdf` (`pymupdf`), `.docx` (`python-docx`, cả bảng và ô gộp ngang). |
| Hợp đồng WAND / BM25 | `vn_ranker/interfaces.py` | **Xong.** `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` kế thừa `shared.interfaces.SearchIndexInterface`. |
| Xếp hạng & WAND (F3, T5) | `vn_ranker/scoring.py`, `wand.py`, `_wand_cpp.cpp`, `build_cpp.py`, `tests/test_build_cpp.py` | **Xong.** BM25 chuẩn Lucene (`k1=1.2, b=0.75`, IDF > 0), TF-IDF log-scaled, WAND + `rank_candidates` Python & C++17 zero-copy (`-ffp-contract=off`, Shewchuk `fsum`, guard `NOMINMAX`). `build_cpp.py` hỗ trợ POSIX (`clang++`/`g++`) và Windows (`cl.exe` MSVC / MinGW `g++`), tự fallback Python thuần nếu chưa biên dịch. |
| Dữ liệu 100.000 văn bản (N1) | `vn_ranker/corpus.py`, `compact_index.py` | **Xong.** `data/` (đã `.gitignore`): `corpus_1k.jsonl` (`8.3 MB`), `corpus_10k.jsonl` (`77 MB`), `corpus_100k.jsonl.gz` (`95 MB`: `1.944` `viwikisource_legal` + `98.056` `viwiki`), `index_100k.pkl` (`339 MB`, `avgdl=529.0`). |
| Độ chính xác N2 & T5 | `tests/test_wand_1000.py`, `test_compact_index.py`, `test_integration_tv2_tv3.py` | **PASS.** `test_wand_1000`: **1.000/1.000** (`2.203,1 ms`, cắt tỉa `79.5%`); `test_compact_index`: **1.000/1.000** cả C++17 & Python có tombstone; `bench_wand_100k`: **30/30 bit-for-bit**; `test_bruteforce_2000` (TV2): **2.000/2.000** (`759.3 ms`). |
| Hiệu năng top-10 (N3 < 30 ms) | `tests/bench_wand_100k.py` | **ĐẠT.** C++17 WAND (100 truy vấn, 100k docs): **`p50=2.69 ms`**, **`p95=6.07 ms`**, `p99=7.73 ms`, `mean=2.89 ms`, cắt tỉa **`96.56%`** (nhanh hơn Python `24.8x` ở `p50`). |
| Snippet tô sáng an toàn XSS (F3) | `vn_ranker/snippet.py` | **Xong.** Cửa sổ trượt 200–300 ký tự, hỗ trợ có dấu / không dấu / dấu cũ-mới / `fuzzy_terms`, escape HTML chống XSS. |
| Dịch vụ HTTP nội bộ cho TV4 | `vn_ranker/service.py`, `tests/test_service.py` | **Xong.** Stdlib `ThreadingHTTPServer` (`127.0.0.1:8001`), hỗ trợ nạp cả `CompactRankedIndex` (`--cache`) lẫn `core_index.ViSearchIndex` (`--tv1-index`), nạp cache `1.59 s` + `gc.freeze()`, trả trường `error_pos` khớp TV2 khi lỗi cú pháp, tích hợp lazy `BooleanQueryService` + `BK-Tree` (`fuzzy_terms`, `GET fuzzy=1\|0`, `POST enable_fuzzy`, `--no-fuzzy`, `--bktree-min-df`, `GET /health` trả `fuzzy_enabled`), chấm ứng viên Boolean qua C++17 `_wand_cpp.rank_candidates`. **WAND (20 truy vấn):** `p50=3.69 ms`, `p95=10.45 ms`, `mean=4.02 ms`, `max=11.12 ms`. **Boolean (5 truy vấn):** `p50=6.76 ms`, `p95=7.64 ms`, `mean=5.43 ms`, `max=7.64 ms` (truy vấn cực rộng `của OR và OR là` `99.780` hits: `20.10 ms`). Hỗ trợ `titles` dạng `dict` lẫn `list`. |
| Tích hợp trực tiếp TV1 + TV2 + TV3 & tương thích TV4 | `tests/test_integration_tv1_tv2_tv3.py`, `vn_ranker/tv1_adapter.py`, `tests/test_tv1_adapter.py` | **PASS.** Sau PR #15 (`011f441`), `core_index.ViSearchIndex` kết nối **trực tiếp** vào `wand_search()`, `hybrid_search()`, `BooleanQueryService`, `load_service_index()` và `create_http_server()` (không cần bọc adapter); sau PR #18 (`3c92ebe`) và PR #22 (`fd2c5a6`), đã kiểm chứng tương thích thực tế với `ExternalEngineRuntime` của TV4 (`web_app/backend/src/backend/adapters/engine_loader.py`, gồm `get_health_counts()`, lazy `BKTree`, cache `live_codecs` và vòng đời persistence): **`tests/test_integration_tv1_tv2_tv3.py` 5/5 PASS** (`1.469 s`, đủ 3 codec `elias_fano`/`vbyte`/`roaring`, trước & sau `merge_segments()`, `PhraseNode`, `BK-Tree`, `error_pos`, `JsonlDocStore`, 100 doc thật từ `corpus_1k.jsonl` + 5 tombstone, vòng đời `.txt`/`.docx`/`.pdf`). `TV1RankedAdapter` vẫn giữ để tương thích ngược (**9/9 PASS**, 0 skipped). |
| Harness đối chiếu N4 | `tests/eval_n4_ndcg.py`, `tests/test_n4_eval.py` | **ĐẠT (PASS).** 50 truy vấn `Q01..Q50` (100k docs, ViSearch `p50=2.68 ms` / `p95=5.09 ms` vs Pyserini 2.5.0 / Anserini 2.4.0 Lucene BM25): **`\|Δ nDCG@10\| = 0.0022`** (ngưỡng `≤ 0.01`; `ViSearch=0.9413`, `Pyserini=0.9391` trên `524` pooled silver qrels), `Proxy nDCG@10=0.9875`, `Top-10 Recall=0.9520`, `Top-10 Jaccard=0.9145`, `Mean Score Ratio=2.1884` (kỳ vọng `≈ 2.20`). |
| Chứng minh hình thức Lean 4 (M6, T5) | `proofs/ViSearchT5Wand.lean`, `.github/workflows/lean-ci.yml` | **PASS (CI xanh, 0 `sorry`, 0 cảnh báo).** Kiểm chứng trên Lean 4.37.1 (GitHub Actions): chứng minh đầy đủ T5.1–T5.5 (`wand_pruning_safe`, `wand_early_stop_safe`, `evalAtPivot_score_eq`, `skip_any_prefix_cursor_safe`, `wandSearch_eq_exhaustive`) bảo toàn top-k chính xác và thứ tự phá hòa cố định. |
| Tự động hóa CI Python & C++17 | `.github/workflows/python-ci.yml` | **PASS (CI xanh).** Tự động cài `requirements.txt`, biên dịch `_wand_cpp`, chạy `unittest discover` và `tests.test_bruteforce_2000` (2.000/2.000) trên mỗi push/PR vào `dev`, `main`. |
| Tổng kiểm thử tự động | `unittest discover` + `test_bruteforce_2000` | **87/87 unittest PASS, 0 skipped** (`10.705 s`, 0 fail, 0 error; gồm `tests/test_member1.py` 11/11, `tests/test_tv1_adapter.py` 9/9 và `tests/test_integration_tv1_tv2_tv3.py` 5/5) + **2.000/2.000 PASS** (`820.6 ms`). |

---

## 2. Hướng dẫn tích hợp cho từng thành viên

### 2.1. Dành cho TV1 (`core_index/`)
1. **Quy ước chuẩn hóa bắt buộc:** Gọi `vn_ranker.normalizer.normalize(text, accent_sensitive=...)` (tách theo âm tiết, NFC → chữ thường → dấu kiểu mới, không lọc stopword).
2. **Hợp đồng tối thiểu (Python WAND fallback):** Triển khai 6 hàm của `shared.interfaces.SearchIndexInterface` **và** 5 hàm của `vn_ranker.interfaces.RankedIndexInterface`:
   - `get_posting_iterator(term, accent_sensitive=True) -> PostingIterator` (`doc()`, `tf()`, `next()`, `skip_to()`)
   - `get_upper_bound(term, model="bm25", accent_sensitive=True, k1=1.2, b=0.75) -> float`
   - `get_doc_length(doc_id) -> int`
   - `get_avg_doc_length() -> float`
   - `get_num_docs() -> int`
3. **Đường tăng tốc zero-copy (C++17 WAND — đạt N3 `< 30 ms`):** Nếu `core_index/` cung cấp thêm 3 thuộc tính sau thì `wand_search()` tự kích hoạt `_wand_cpp`:
   - `get_flat_posting_arrays(term, accent_sensitive) -> tuple[array('I'), array('I')]` (`doc_ids` tăng dần, `tfs` tương ứng)
   - `doc_lengths: array('I')`
   - `get_tombstones_sorted() -> array('I') | None`
4. **Hỗ trợ `PhraseNode` (`"..."`):** `CompactRankedIndex` hiện là **non-positional** (`get_positions()` trả `[]`) để giữ RAM ở mức `~1.06 GB` / 100k docs (`index_100k.pkl` `339 MB`). Khi tích hợp thật, TV1 cần cung cấp chỉ mục vị trí trong `get_positions(term, doc_id, accent_sensitive)` (hoặc thống nhất fallback quét văn bản gốc cho tập ứng viên sau phép giao `AND`).
5. **Đối chiếu sau PR #15 (`011f441` — `core_index/`, `benchmarks/`, `docs/report_tv1_experiments.md`):**
   - *Đã hoàn tất & kiểm chứng trực tiếp:* `ViSearchIndex` đã cài đầy đủ `doc_lengths` (`array('I')`), `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()`, `get_upper_bound()` khớp công thức `vn_ranker/scoring.py`, `PostingIterator` dùng `NO_MORE_DOCS` + `tf()`, `tests/test_member1.py` (**11/11 PASS**), và khớp 100% khi truyền thẳng vào `wand_search()`, `hybrid_search()`, `BooleanQueryService` và `vn_ranker/service.py` (`tests/test_integration_tv1_tv2_tv3.py`: **4/4 PASS**).
   - *4 điểm còn lại cần TV1 xử lý:*
     1. **Dọn lỗi dán lặp trong `docs/report_tv1_experiments.md`:** nội dung bị lặp và dính đoạn lệnh shell thô từ dòng 73 trở đi.
     2. **Nén/tối ưu RAM cho bảng vị trí `seg.positions` (`dict[tuple[str, int], list[int]]`) trước khi lập chỉ mục 100.000 văn bản:** đo thực tế trên `1.000` văn bản đầu (`data/corpus_1k.jsonl`, `avgdl=1432.9`, `normalizer=vn_ranker.normalizer.normalize`, `delta_threshold=500`, sau `merge_segments()`):
        - `vbyte`: build `9.27 s`, heap `298.1 MB` (đỉnh `371.0 MB`), đĩa `24.46 MB`, posting có dấu `0.68 MB` (`13.67 bpp`), Python WAND `mean=2.33 ms` / `max=3.15 ms`.
        - `elias_fano`: build `16.09 s`, heap `295.8 MB` (đỉnh `369.7 MB`), đĩa `25.23 MB`, posting có dấu `0.41 MB` (`8.21 bpp`), Python WAND `mean=3.31 ms` / `max=4.65 ms`.
        - `roaring`: build `10.31 s`, heap `315.9 MB` (đỉnh `403.4 MB`), đĩa `24.89 MB`, posting có dấu `1.03 MB` (`20.75 bpp`), Python WAND `mean=2.71 ms` / `max=5.87 ms`.
        - Nội suy tuyến tính sang 100.000 văn bản (`avgdl=529.0`, ~37x tổng token) có nguy cơ chạm ~`11–14 GB` RAM nếu giữ nguyên `dict[tuple[str, int], list[int]]`.
     3. **Cập nhật `benchmarks/bench_tv1_100k.py`:** truyền `normalizer=vn_ranker.normalizer.normalize` khi khởi tạo `ViSearchIndex` để đồng nhất bộ tách từ với TV2/TV3, và tách tùy chọn `--tracemalloc` khỏi lượt đo RSS mặc định để tránh đội bộ nhớ khi chạy 100k docs.
     4. *Tùy chọn tăng tốc N3 (`< 30 ms` trên 100k docs):* bổ sung `get_flat_posting_arrays(term, accent_sensitive)` và `get_tombstones_sorted()` (`doc_lengths: array('I')` đã có sẵn) để tự kích hoạt đường zero-copy `_wand_cpp` (hiện `ViSearchIndex` chạy Python WAND).
6. **Gọi trực tiếp `ViSearchIndex` và vai trò `TV1RankedAdapter`:**
   - Sau PR #15, có thể truyền **trực tiếp** `ViSearchIndex` vào `wand_search()`, `hybrid_search()`, `create_http_server()` và cờ CLI `--tv1-index` của `vn_ranker/service.py`:
     ```python
     from core_index import ViSearchIndex
     from vn_ranker import hybrid_search, normalize

     tv1 = ViSearchIndex(normalizer=normalize, codec="elias_fano")
     tv1.add_document("Luật doanh nghiệp nhà nước.")
     res = hybrid_search('"doanh nghiệp" AND nhà', tv1, k=10)
     ```
   - Lưu ý **luôn** truyền `normalizer=vn_ranker.normalizer.normalize` cho cả `ViSearchIndex(...)` lẫn `ViSearchIndex.load_from_disk(path, normalizer=normalize)` để giữ đồng bộ dấu thanh kiểu mới.
   - `vn_ranker.tv1_adapter.TV1RankedAdapter` vẫn được giữ để tương thích ngược với chỉ mục chỉ cài 6 hàm `SearchIndexInterface` hoặc cần gắn `docs`/`titles` trong RAM (**9/9 PASS**, 0 skipped).

### 2.2. Dành cho TV2 (`query_engine/`)
1. **Đã hợp nhất PR #7 (`e760214`) & nối trực tiếp `BK-Tree`:**
   - `vn_ranker/service.py` đã tích hợp lazy `BooleanQueryService` (`expand_ast_fuzzy` cho nhánh Boolean/Phrase và `suggest_for_free_query` cho nhánh WAND tự do), chỉ dựng `BK-Tree` khi truy vấn có từ `df == 0`, có `threading.Lock` bảo vệ khởi tạo đồng thời trên `ThreadingHTTPServer`, và trả `fuzzy_terms` + `spell_corrections` + `results[]` + `metrics.snippet_ms` khớp `shared/ast_schema_sample.json`.
   - `query_engine/mock_index.py` đã chuyển sang gọi `vn_ranker.normalizer.normalize()`, `query_engine/lexer.py` đã đồng bộ chỉ nhận `AND`/`OR`/`NOT` viết hoa.
2. **Định tuyến lai (Hybrid):**
   - Truy vấn tự do (không có `"`, `(`, `)`, hoặc toán tử viết hoa đứng độc lập `AND`/`OR`/`NOT`) → gọi thẳng `wand_search()` (nhờ vậy `"not nhac viet nam"` không bị nhận nhầm là toán tử `NOT`).
   - Truy vấn Boolean/Phrase → `evaluate_ast()` lọc tập `doc_id`, bỏ qua nhánh `NotNode` khi lấy từ chấm điểm/highlight, sau đó chấm điểm BM25/TF-IDF bằng `math.fsum` và tạo `snippet_html`.
   - *Hiệu năng:* `_rank_boolean_candidates()` đã được tăng tốc qua C++17 zero-copy (`_wand_cpp.rank_candidates`, exact Shewchuk `fsum`, khớp bit-for-bit với Python fallback) kết hợp `gc.collect(); gc.freeze()` trong `main()` của `vn_ranker/service.py`. Truy vấn Boolean 100k docs giảm từ `max=528.03 ms` xuống `p50=6.76 ms` / `max=7.64 ms` (truy vấn cực rộng `của OR và OR là` `99.780` hits chỉ mất `20.10 ms`).
3. **Phản hồi môi trường (`requirements.txt` & `build_cpp.py`):**
   - Đã thêm `requirements.txt` ở thư mục gốc (`pymupdf>=1.24.0`, `python-docx>=1.1.0`).
   - `vn_ranker/build_cpp.py` đã hỗ trợ biên dịch cả POSIX (`clang++`/`g++`) lẫn Windows (`cl.exe` MSVC / MinGW `g++`), thêm `#ifndef NOMINMAX` trong `_wand_cpp.cpp`. **Không bắt buộc biên dịch C++** để chạy test/dịch vụ vì `wand_search()` tự fallback sang Python thuần.
4. **Đối chiếu số liệu & hợp đồng còn lại:**
   - Số liệu 100k thật trong `docs/report_tv2_experiments.md` đã khớp với `data/index_100k.pkl` (`100,000` tài liệu, `553,793` từ vựng có dấu): T3 giảm `99.1%` phần tử duyệt (`p50=0.008 ms`, `p95=0.060 ms`, `mean=0.041 ms`, `150.76x`); BK-Tree `min_df >= 5/10/20` (`d=1` `p50=18.946 / 11.681 / 7.093 ms`, cắt tỉa `96.8% / 95.6% / 95.2%`).
   - `vn_ranker/service.py` đã bổ sung trường `error_pos` trong phản hồi lỗi cú pháp để khớp `query_engine/service.py` và `docs/report_handoff_tv2.md`.
   - **Kiểm chứng hình thức Lean 4 (M6):** Kết hợp `proofs/ViSearchProofs.lean` (T1 & T3 của TV2, PR #25) và `proofs/ViSearchT5Wand.lean` (T5 của TV3), `.github/workflows/lean-ci.yml` đã tự động kiểm chứng toàn bộ `proofs/*.lean` với 0 `sorry`.
   - **Còn lại cần TV2 xử lý:** Chuyển `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` vào `shared/interfaces.py` (giữ nguyên 6 hàm gốc của `SearchIndexInterface`) và đổi `vn_ranker/interfaces.py` thành re-export để thống nhất hợp đồng giữa `core_index/` và `vn_ranker/`. Ngoài ra, `README.md` ở thư mục gốc (commit `7df57fe`) vẫn bị cắt giữa chừng tại dòng 33 (`└── README.md`, chưa đóng khối code fence và còn thiếu phần kết quả thực nghiệm 4 phân hệ) — cần bổ sung cho hoàn chỉnh.

### 2.3. Dành cho TV4 (`web_app/` — FastAPI + SvelteKit)
1. **Kiến trúc tích hợp hiện tại (sau PR #18 `3c92ebe` & PR #22 `fd2c5a6`):**
   - TV4 đã chuyển backend sang Python **FastAPI** (`web_app/backend/src/backend/`) và nạp **trực tiếp in-process** các module `core_index`, `query_engine`, `vn_ranker` thông qua `ExternalEngineRuntime` (`web_app/backend/src/backend/adapters/engine_loader.py`: gọi `normalize`, `read_document`, `hybrid_search`, `TV1RankedAdapter`).
   - Dịch vụ HTTP nội bộ stdlib (`vn_ranker/service.py`, `127.0.0.1:8001`) vẫn được giữ lại làm tùy chọn chạy độc lập cho kho `100.000` văn bản (`--cache data/index_100k.pkl`: WAND **`p50=3.69 ms`**, `p95=10.45 ms`; Boolean **`p50=6.76 ms`**, `max=7.64 ms`) hoặc thư mục chỉ mục TV1 (`--tv1-index`).
2. **Kết quả kiểm thử tương thích thực tế sau PR #22 (PASS):**
   - Toàn bộ **13 đường import** trong `engine_loader.py`, chữ ký `hybrid_search(...)` (`_bktree_lock`, `enable_fuzzy`, `max_fuzzy_dist`, `doc_text_getter`, `doc_title_getter`), `TV1RankedAdapter(store_docs=True)`, phòng thủ kép XSS `<mark>` (`vn_ranker/snippet.py` ↔ `sanitize.ts`), `get_health_counts()`, lazy `BKTree` (chỉ dựng khi có từ OOV `df == 0`), cache `_live_codecs_cache`/`_live_codecs_dirty`, vòng đời nạp `.txt`/`.docx`/`.pdf` (cả bảng DOCX), `bm25`/`tfidf`/`boolean`/`PhraseNode`/`error_pos`, xóa tombstone và đọc lại từ đĩa sau khởi động lại đều **PASS** (`tests/test_integration_tv1_tv2_tv3.py`: **5/5 PASS**, `1.469 s`).
   - Đã kiểm chứng `web_app/backend/src/backend/scripts/lucene_runner.py` gọi khớp chữ ký `export_pyserini_collection()` và `write_trec_run()` của `tests/eval_n4_ndcg.py`.
3. **Trạng thái 5 điểm kỹ thuật phía TV4 sau PR #22 (`fd2c5a6`) — Đã xử lý đủ 5/5:**
   1. **[Xong] Đường dẫn tương đối đa nền tảng:** Đã đổi sang `../shared/sqlite:/app/data`, `../shared/uploads:/app/storage/uploads`, `../shared/index_state:/app/storage/index`, `${VISEARCH_ENGINE_PATH:-..}:/opt/visearch-engine:ro` trong `web_app/docker-compose.yml`, `VISEARCH_ENGINE_PATH=../..` trong `web_app/backend/.env.example`, và cập nhật `docs/report_handoff_tv4.md`.
   2. **[Xong] Đủ mã nguồn 3 CLI đánh giá & test:** Đã commit `web_app/backend/src/backend/scripts/{lucene_runner,pooling_n4,verify_metrics,seed_demo}.py`, `docs/report_tv4_demo_data.md` và `web_app/backend/tests/test_api_and_eval.py`.
   3. **[Xong] Dựng lười `BKTree` & `error_pos`:** Đã thêm `_ast_has_oov()` guard + `_bktree_lock` cho nhánh WAND tự do, co giãn `_compute_bktree_min_df()` theo quy mô kho (`1` / `2` / `5`), và chỉ parse lại `error_pos` khi `res.get("error_pos") is None`.
   4. **[Xong] Tối ưu `/api/health`, cache codec & gộp segment định kỳ:** Đã tách `get_health_counts()` gọn nhẹ cho `GET /api/health`, thêm cache `_live_codecs_cache`/`_live_codecs_dirty`, và thêm `_persist_index()` tự nén gộp (`compact=True` khi số segment `>= COMPACT_SEGMENT_THRESHOLD = 16` hoặc tỉ lệ tombstone `>= 25%`) kèm dọn file segment thừa.
   5. **[Xong] Minh bạch nguồn dữ liệu:** Đã bổ sung bảng `eval_meta` (`judgments_origin`) và `extra_json.metric_provenance` (`verified_tv3_100k` vs `reference_estimate`) trong `db.py`, kèm chú thích rõ trong `docs/report_tv4_experiments.md`.
   - *Hạng mục duy nhất còn lại (không phải lỗi tích hợp):* Khi nhóm có bộ nhãn gán tay 52 truy vấn và bản chỉ mục 100k nén từ TV1, chạy `visearch-eval-lucene` và `visearch-eval-pool --action import` để thay các cột `reference_estimate` bằng số liệu thực đo.
4. **Tùy chọn dịch vụ HTTP nội bộ độc lập (`vn_ranker/service.py` — `127.0.0.1:8001`):**
   ```bash
   # Trên 100k docs (tệp .jsonl.gz không random-seek được nên snippet fallback về title)
   .venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl --host 127.0.0.1 --port 8001

   # Kèm corpus_10k.jsonl không nén nếu cần trích đoạn snippet toàn văn
   .venv/bin/python -m vn_ranker.service --cache data/index_10k.pkl --corpus data/corpus_10k.jsonl --host 127.0.0.1 --port 8001

   # Nạp trực tiếp thư mục chỉ mục TV1 (hỗ trợ đầy đủ truy vấn cụm từ "...")
   .venv/bin/python -m vn_ranker.service --tv1-index <thư_mục_vi_search_index> --corpus data/corpus_1k.jsonl --host 127.0.0.1 --port 8001
   ```
   Mẫu JSON trả về (khớp `shared/ast_schema_sample.json`, `GET /health`, `GET/POST /search`):
   - `GET /health` (`200`):
     ```json
     { "status": "ok", "num_docs": 100000, "avg_doc_length": 528.98635, "cpp_wand_enabled": true, "fuzzy_enabled": true }
     ```
   - `GET /search?q=luật doanh nghiệp nhà nước&k=10` (`200`, rút gọn `results[0]`):
     ```json
     {
       "status": "ok",
       "mode_used": "wand",
       "total_hits": 10,
       "doc_ids": [9344, 5459, 6069],
       "results": [
         {
           "doc_id": 9344,
           "title": "Luật Doanh nghiệp 2014",
           "score": 18.829085431913782,
           "snippet_html": "<mark>Luật</mark> <mark>Doanh</mark> <mark>nghiệp</mark> 2014"
         }
       ],
       "metrics": { "parse_ms": 0.0102, "fuzzy_expand_ms": 0.0, "optimize_ms": 0.0, "eval_ms": 1.8173, "snippet_ms": 0.1785, "total_ms": 2.0174 }
     }
     ```
   - `GET /search?q=thuế AND (` (`400`):
     ```json
     {
       "status": "error",
       "error": "Lỗi cú pháp tại vị trí 10: Thiếu từ khóa hoặc biểu thức trước 'cuối chuỗi'.",
       "error_pos": 10,
       "mode_used": "boolean",
       "doc_ids": [],
       "total_hits": 0,
       "results": [],
       "ast_raw": null,
       "ast_optimized": null,
       "metrics": { "parse_ms": 0.0182, "fuzzy_expand_ms": 0.0, "optimize_ms": 0.0, "eval_ms": 0.0, "snippet_ms": 0.0, "total_ms": 0.0209 }
     }
     ```

---

## 3. Hạng mục tích hợp tiếp theo

1. **TV1 (`core_index/`):** Dọn lặp dòng trong `docs/report_tv1_experiments.md`, tối ưu RAM cho `seg.positions` trước khi chạy 100k docs, cập nhật `normalizer` & tách `--tracemalloc` trong `benchmarks/bench_tv1_100k.py`, và cân nhắc expose `get_flat_posting_arrays()` / `get_tombstones_sorted()` để kích hoạt `_wand_cpp` (đạt N3 `< 30 ms`).
2. **TV2 (`query_engine/`):** Chuyển `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` vào `shared/interfaces.py` để thống nhất hợp đồng dùng chung, và hoàn thiện nốt `README.md` ở thư mục gốc (đang bị cắt ở dòng 33 sau commit `7df57fe`).
3. **TV4 (`web_app/`):** Đã hoàn tất 5/5 điểm kỹ thuật tích hợp (PR #22, `fd2c5a6`) và giao diện di động (PR #24, `59c0016`); chỉ còn cập nhật số liệu thực đo thay cho các cột `reference_estimate` khi nhóm có bộ nhãn gán tay 52 truy vấn và bản chỉ mục 100k nén từ TV1.
