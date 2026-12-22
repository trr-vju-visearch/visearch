# Báo cáo Tổng hợp & Hướng dẫn Tích hợp Thành viên 3 (ViSearch)

Tài liệu tổng hợp toàn bộ thành phần đã hoàn thiện và hướng dẫn tích hợp dành cho **TV1 (`core_index/`)**, **TV2 (`query_engine/`)** và **TV4 (`web_app/`)**. Cập nhật ngày **2026-12-22**.

> Tài liệu kỹ thuật kèm theo:
> - Chứng minh toán học T5 (WAND): [`docs/proof_T5_wand.md`](proof_T5_wand.md)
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
| Dịch vụ HTTP nội bộ cho TV4 | `vn_ranker/service.py`, `tests/test_service.py` | **Xong.** Stdlib `ThreadingHTTPServer` (`127.0.0.1:8001`), nạp cache `1.59 s` + `gc.freeze()`, tích hợp lazy `BooleanQueryService` + `BK-Tree` (`fuzzy_terms`, `GET fuzzy=1|0`, `POST enable_fuzzy`, `--no-fuzzy`, `--bktree-min-df`, `GET /health` trả `fuzzy_enabled`), chấm ứng viên Boolean qua C++17 `_wand_cpp.rank_candidates`. **WAND (20 truy vấn):** `p50=3.69 ms`, `p95=10.45 ms`, `mean=4.02 ms`, `max=11.12 ms`. **Boolean (5 truy vấn):** `p50=6.76 ms`, `p95=7.64 ms`, `mean=5.43 ms`, `max=7.64 ms` (truy vấn cực rộng `của OR và OR là` `99.780` hits: `20.10 ms`). Hỗ trợ `titles` dạng `dict` lẫn `list`. |
| Adapter nối tạm TV1 (`core_index/`) | `vn_ranker/tv1_adapter.py`, `tests/test_tv1_adapter.py` | **Xong.** `TV1RankedAdapter` + `TV1PostingIteratorAdapter` không import cứng `core_index/`, tự ủy quyền khi TV1 bổ sung API gốc. Đã kiểm chứng với `ViSearchIndex` thật (`eb831a0`): **9/9 PASS** (`1.204 s`, đủ 3 codec `elias_fano`/`vbyte`/`roaring`, flush/merge, `save_to_disk`/`load_from_disk`, 100 doc từ `corpus_1k.jsonl` + tombstone + `PhraseNode`). |
| Harness đối chiếu N4 | `tests/eval_n4_ndcg.py`, `tests/test_n4_eval.py` | **ĐẠT (PASS).** 50 truy vấn `Q01..Q50` (100k docs, ViSearch `p50=2.68 ms` / `p95=5.09 ms` vs Pyserini 2.5.0 / Anserini 2.4.0 Lucene BM25): **`\|Δ nDCG@10\| = 0.0022`** (ngưỡng `≤ 0.01`; `ViSearch=0.9413`, `Pyserini=0.9391` trên `524` pooled silver qrels), `Proxy nDCG@10=0.9875`, `Top-10 Recall=0.9520`, `Top-10 Jaccard=0.9145`, `Mean Score Ratio=2.1884` (kỳ vọng `≈ 2.20`). |
| Tổng kiểm thử tự động | `unittest discover` + `test_bruteforce_2000` | **68/68 unittest PASS** (`3 skipped` do `core_index/` chưa merge vào `dev`; `71 tests ran` trong `7.904 s`, 0 fail, 0 error; khi nạp `core_index/` từ `eb831a0`: `tests/test_tv1_adapter.py` **9/9 PASS** trong `1.204 s`) + **2.000/2.000 PASS** (`671.1 ms`). |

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
5. **Đối chiếu trực tiếp nhánh `feat/tv1-index` (`eb831a0`):**
   - *Đã sẵn sàng:* `ViSearchIndex(normalizer=vn_ranker.normalizer.normalize)`, 6 hàm `SearchIndexInterface`, `get_positions()` cho `PhraseNode`, `Bitset64` tombstone, `save_to_disk()` / `load_from_disk()`.
   - *Cần bổ sung trước khi ghép WAND/BM25:*
     1. Lưu `doc_lengths` (`array('I')`, ghi nhận `len(toks_acc)` trong `add_document()`, cập nhật tổng token khi `delete_document()`, serialize vào `meta.json`) và cài `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()`.
     2. Thống nhất `PostingIterator` dùng `NO_MORE_DOCS` thay vì `None` và bổ sung `tf()` (lưu `tf` song song hoặc đọc từ độ dài `positions`).
     3. Cài `get_upper_bound(term, model, accent_sensitive, k1, b)` (cache và xóa cache khi `add_document()` / `delete_document()`).
     4. *Tùy chọn tăng tốc N3 (`< 30 ms`):* expose `get_flat_posting_arrays()`, `doc_lengths`, `get_tombstones_sorted()` để kích hoạt `_wand_cpp`; lưu ý `seg.positions` dạng `dict[tuple[str, int], list[int]]` sẽ tiêu tốn nhiều RAM ở quy mô 100.000 văn bản.
     5. Bổ sung unit test vào `tests/test_member1.py` (hiện đang rỗng) và mở PR từ `feat/tv1-index` vào `dev`.
6. **Cầu nối tạm thời `vn_ranker.tv1_adapter.TV1RankedAdapter`:**
   - Trong lúc `core_index/` chưa hoàn tất các mục 1–3 ở trên, có thể bọc trực tiếp `ViSearchIndex` để chạy ngay `wand_search()`, `hybrid_search()` (kể cả `PhraseNode`) và `vn_ranker/service.py`:
     ```python
     from core_index import ViSearchIndex
     from vn_ranker import TV1RankedAdapter, hybrid_search, normalize

     tv1 = ViSearchIndex(normalizer=normalize, codec="elias_fano")
     adapter = TV1RankedAdapter(tv1, store_docs=True)
     adapter.add_document("Luật doanh nghiệp nhà nước.", title="Văn bản 0")
     res = hybrid_search('"doanh nghiệp" AND nhà', adapter, k=10)
     ```
   - Lưu ý **luôn** truyền `normalizer=vn_ranker.normalizer.normalize` cho cả `ViSearchIndex(...)` lẫn `ViSearchIndex.load_from_disk(path, normalizer=normalize)` để giữ đồng bộ dấu thanh kiểu mới; sau khi gọi trực tiếp `tv1.merge_segments()` hoặc sửa đổi trên `tv1` ngoài adapter thì gọi `adapter.sync()` để xóa cache upper bound.
   - *Phân tích 2 mặt:* **Ưu điểm** là ghép ngay được `ViSearchIndex` mà không phải sửa `core_index/`, giữ nguyên nén Elias-Fano/VByte/Roaring và `get_positions()`, đồng thời tự động ủy quyền khi TV1 bổ sung API gốc. **Đánh đổi** là vẫn chạy Python WAND và suy `tf()` từ `get_positions()` nên chậm hơn C++17 zero-copy; ở quy mô 100.000 văn bản vẫn cần TV1 hoàn thiện các mục 1–4 ở trên để đạt N3 (`< 30 ms`).
   - *Kết quả kiểm chứng với `eb831a0`:* `tests/test_tv1_adapter.py` đạt **9/9 PASS** (`1.204 s`), khớp tuyệt đối `exhaustive_search` và `MockRankedIndex` trên cả 3 codec (`elias_fano`, `vbyte`, `roaring`), `delta_threshold=3` + `merge_segments()`, `save_to_disk`/`load_from_disk`, và 100 văn bản thật đầu tiên từ `data/corpus_1k.jsonl` (kèm 5 tombstone, 15 truy vấn BM25 WAND và 5 truy vấn Boolean/Phrase).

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
4. **Còn lại cần chốt hợp đồng:** Chuyển `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` vào `shared/interfaces.py` (giữ nguyên 6 hàm gốc của `SearchIndexInterface`) và đổi `vn_ranker/interfaces.py` thành re-export để giữ tương thích ngược.

### 2.3. Dành cho TV4 (`web_app/` — NestJS + SvelteKit)
1. **Phương án kết nối NestJS ↔ Python:**
   - **HTTP nội bộ (`127.0.0.1:8001`, khuyến nghị):** Nạp `data/index_100k.pkl` **1 lần** (`~1.65 s`), phục vụ mỗi truy vấn WAND `< 6 ms` (`p50=5.08 ms`), giữ trọn mục tiêu N3 (`< 30 ms`). Đánh đổi: cần chạy 2 tiến trình khi demo và cấu hình health-check/timeout phía NestJS.
   - **Spawn subprocess Python mỗi request (không khuyến nghị):** Mỗi truy vấn tốn tối thiểu `~1.65 s` chỉ để nạp cache → vỡ chỉ tiêu N3 (`< 30 ms`).
2. **Khởi chạy dịch vụ HTTP nội bộ:**
   ```bash
   # Trên 100k docs (tệp .jsonl.gz không random-seek được nên snippet fallback về title)
   .venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl --host 127.0.0.1 --port 8001

   # Kèm corpus_10k.jsonl không nén nếu cần trích đoạn snippet toàn văn
   .venv/bin/python -m vn_ranker.service --cache data/index_10k.pkl --corpus data/corpus_10k.jsonl --host 127.0.0.1 --port 8001
   ```
3. **Ví dụ `curl`:**
   ```bash
   curl -s "http://127.0.0.1:8001/health"
   curl -sG "http://127.0.0.1:8001/search" --data-urlencode "q=luật doanh nghiệp nhà nước" --data-urlencode "k=10"
   curl -s -X POST "http://127.0.0.1:8001/search" \
     -H "Content-Type: application/json" \
     -d '{"query":"doanh nghiệp AND NOT thuế","k":10,"mode":"auto","model":"bm25","accent_sensitive":true}'
   ```
4. **Mẫu JSON response thực tế đo trên `data/index_100k.pkl`:**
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
       "mode_used": "boolean",
       "doc_ids": [],
       "total_hits": 0,
       "results": [],
       "ast_raw": null,
       "ast_optimized": null,
       "metrics": { "parse_ms": 0.0182, "fuzzy_expand_ms": 0.0, "optimize_ms": 0.0, "eval_ms": 0.0, "snippet_ms": 0.0, "total_ms": 0.0209 }
     }
     ```
   *(Lưu ý an toàn UI: `snippet_html` đã escape toàn bộ HTML nguồn và chỉ bọc `<mark>...</mark>` cho từ khớp; vẫn nên sanitize trước khi render bằng `{@html ...}` ở SvelteKit như lớp phòng thủ kép.)*
5. **Đề xuất mở rộng JSON schema:** Bổ sung mảng `results[]` (`doc_id`, `title`, `score`, `snippet_html`), `mode_used` và `metrics.snippet_ms` vào `shared/ast_schema_sample.json` (giữ nguyên toàn bộ trường hiện có của TV2).

---

## 3. Hạng mục tích hợp tiếp theo

1. **Đối chiếu N4 với Pyserini/Lucene:** **Đã hoàn tất & ĐẠT (`|Δ nDCG@10| = 0.0022 ≤ 0.01`)** — xem bảng số liệu đầy đủ và LaTeX tại [`docs/report_tv3_experiments.md`](report_tv3_experiments.md). Lệnh tái lập:
   ```bash
   pip install pyserini faiss-cpu
   python tests/eval_n4_ndcg.py --mode pyserini --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --threads 4
   python tests/eval_n4_ndcg.py --mode compare --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --build-qrels
   ```
2. **Ghép toàn hệ thống:** Kết nối `core_index/` (TV1 + `get_positions()` / checklist mục 2.1), chốt chuyển hợp đồng vào `shared/interfaces.py` (TV2) và route search phía NestJS (TV4). Phần `BK-Tree` + `BooleanQueryService` của TV2 đã được nối vào `vn_ranker/service.py`.
