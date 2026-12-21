# Báo cáo Tổng hợp & Bàn giao Thành viên 3 (ViSearch)

Tài liệu bàn giao cho **TV1 (`core_index/`)**, **TV2 (`query_engine/`)** và **TV4 (`web_app/`)** trên nhánh `feat/tv3-vn-ranker` (**PR #2 → `dev`**). Cập nhật ngày **2026-12-21** (sau khi hoàn tất toàn bộ phần việc độc lập của TV3 ở Phiên 1–4).

> Tài liệu chi tiết kèm theo:
> - Chứng minh toán học T5 (WAND): [`docs/proof_T5_wand.md`](proof_T5_wand.md)
> - Kế hoạch đồng bộ 4 điểm & phân tích 2 mặt: [`docs/integration_plan_tv3.md`](integration_plan_tv3.md)
> - Bảng số liệu thực nghiệm & LaTeX: [`docs/report_tv3_experiments.md`](report_tv3_experiments.md)
> - Danh sách điểm đang chờ chốt: [`docs/team_sync_tv3.md`](team_sync_tv3.md)

---

## 1. Tổng hợp sản phẩm TV3 đã hoàn tất & số liệu kiểm chứng

| Hạng mục | Tệp chính | Trạng thái & Số liệu thực tế đã kiểm chứng |
| :--- | :--- | :--- |
| Chuẩn hóa tiếng Việt (F1) | `vn_ranker/normalizer.py` | **Xong.** NFC → chữ thường → dấu thanh **kiểu mới** (`hoà→hòa`, `uỷ→ủy`, `thuý→thúy`, xử lý `qu-`/`gi-`) → bóc dấu nhanh (`str.maketrans`) → tách âm tiết (không lọc stopword) + `tokenize_with_spans()`. |
| Đọc đa định dạng (F1) | `vn_ranker/readers.py` | **Xong.** `.txt` (`utf-8-sig`/`cp1258`/`latin-1`), `.pdf` (`pymupdf`), `.docx` (`python-docx`, cả bảng và ô gộp ngang). |
| Hợp đồng WAND / BM25 | `vn_ranker/interfaces.py` | **Xong.** `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` kế thừa `shared.interfaces.SearchIndexInterface` (không sửa file của TV2). |
| Xếp hạng & WAND (F3, T5) | `vn_ranker/scoring.py`, `wand.py`, `_wand_cpp.cpp`, `build_cpp.py` | **Xong.** BM25 chuẩn Lucene (`k1=1.2, b=0.75`, IDF > 0), TF-IDF log-scaled, WAND Python + C++17 zero-copy (`-ffp-contract=off`, Shewchuk `fsum`). `build_cpp.py` tự nhận diện `CXX` / `clang++` / `g++`. |
| Dữ liệu 100.000 văn bản (N1) | `vn_ranker/corpus.py`, `compact_index.py` | **Xong.** `data/` (đã `.gitignore`): `corpus_1k.jsonl` (`8.3 MB`), `corpus_10k.jsonl` (`77 MB`), `corpus_100k.jsonl.gz` (`95 MB`: `1.944` `viwikisource_legal` + `98.056` `viwiki`), `index_100k.pkl` (`339 MB`, `avgdl=529.0`). |
| Độ chính xác N2 & T5 | `tests/test_wand_1000.py`, `test_compact_index.py`, `test_integration_tv2_tv3.py` | **PASS.** `test_wand_1000`: **1.000/1.000** (`2.203,1 ms`, cắt tỉa `79.5%`); `test_compact_index`: **1.000/1.000** cả C++17 & Python có tombstone; `bench_wand_100k`: **30/30 bit-for-bit**; `test_bruteforce_2000` (TV2): **2.000/2.000** (`759.3 ms`). |
| Hiệu năng top-10 (N3 < 30 ms) | `tests/bench_wand_100k.py` | **ĐẠT.** C++17 WAND (100 truy vấn, 100k docs): **`p50=2.69 ms`**, **`p95=6.07 ms`**, `p99=7.73 ms`, `mean=2.89 ms`, cắt tỉa **`96.56%`** (nhanh hơn Python `24.8x` ở `p50`). |
| Snippet tô sáng an toàn XSS (F3) | `vn_ranker/snippet.py` | **Xong.** Cửa sổ trượt 200–300 ký tự, hỗ trợ có dấu / không dấu / dấu cũ-mới / `fuzzy_terms`, escape HTML chống XSS. |
| Dịch vụ HTTP nội bộ cho TV4 | `vn_ranker/service.py`, `tests/test_service.py` | **Xong & Đã đo thật trên 100k docs.** Stdlib `ThreadingHTTPServer` (`127.0.0.1:8001`), nạp cache `1.65 s`. **WAND (20 truy vấn):** `p50=5.08 ms`, `p95=7.31 ms`, `mean=4.77 ms`, `max=8.49 ms`. **Boolean (5 truy vấn):** `p50=10.66 ms`, `mean=115.0 ms`, `max=528.03 ms` (`doanh nghiệp AND NOT thuế` trả `3.397` hits). |
| Harness đối chiếu N4 | `tests/eval_n4_ndcg.py`, `tests/test_n4_eval.py` | **Xong phần ViSearch.** 50 truy vấn `Q01..Q50` (`p50=2.50 ms`, `p95=5.21 ms`, `self nDCG@10=0.9431`). Đã hỗ trợ `--mode compare --build-qrels` gộp pool 2 run. Chưa chạy Pyserini trên Mac (chỉ có Java 8). |
| Tổng kiểm thử tự động | `unittest discover` + `test_bruteforce_2000` | **46/46 unittest PASS** (`7.010 s`, 0 fail, 0 error) + **2.000/2.000 PASS** (`759.3 ms`). |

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
3. **Đường tăng tốc zero-copy (C++17 WAND — đạt N3 `< 30 ms`):** Nếu `core_index/` cung cấp thêm 3 thuộc tính sau thì `wand_search()` tự kích hoạt `_wand_cpp` không cần sửa lõi:
   - `get_flat_posting_arrays(term, accent_sensitive) -> tuple[array('I'), array('I')]` (`doc_ids` tăng dần, `tfs` tương ứng)
   - `doc_lengths: array('I')`
   - `get_tombstones_sorted() -> array('I') | None`
4. **Hỗ trợ `PhraseNode` (`"..."`):** `CompactRankedIndex` hiện là **non-positional** (`get_positions()` trả `[]`) để giữ RAM 100k docs ở mức `~1.06 GB`. Khi ghép thật, TV1 cần cung cấp chỉ mục vị trí trong `get_positions(term, doc_id, accent_sensitive)` (hoặc thống nhất fallback quét văn bản gốc cho tập ứng viên sau phép giao `AND`).

### 2.2. Dành cho TV2 (`query_engine/`)
1. **Tích hợp đã kiểm chứng xanh:** `tests/test_integration_tv2_tv3.py` (4/4) và `vn_ranker/service.py` (`hybrid_search`) đã gọi trực tiếp `parse_boolean_query → optimize_ast → evaluate_ast` (không sửa file nào trong `query_engine/`).
2. **Định tuyến lai (Hybrid) đang chạy:**
   - Truy vấn tự do (không có `"`, `(`, `)`, hoặc toán tử viết hoa đứng độc lập `AND`/`OR`/`NOT`) → gọi thẳng `wand_search()` (nhờ vậy `"not nhac viet nam"` không bị nhận nhầm là toán tử `NOT`).
   - Truy vấn Boolean/Phrase → `evaluate_ast()` lọc tập `doc_id`, bỏ qua nhánh `NotNode` khi lấy từ chấm điểm/highlight, sau đó chấm điểm BM25/TF-IDF bằng `math.fsum` và tạo `snippet_html`.
   - *Lưu ý hiệu năng thực tế:* Truy vấn Boolean diện rộng (`doanh nghiệp AND NOT thuế` → `3.397` hits) đang tốn `526.97 ms` do vòng chấm điểm lại chạy bằng Python (`_rank_boolean_candidates`); hướng tối ưu sau tích hợp là đẩy bước chấm lại tập ứng viên sang C++ hoặc giữ nguyên cho tài liệu học thuật nếu tập Boolean hẹp (`p50=10.66 ms`).
3. **Nối BK-Tree khi xong:** Truyền `fuzzy_terms: list[str]` và `spell_corrections: dict[str, list[str]]` vào `hybrid_search(...)` (hoặc `POST /search`) để tô sáng `<mark>` an toàn XSS.
4. **Đề xuất nhỏ khi review PR #2:**
   - Thay `MockIndex.normalize()` (chưa chuẩn hóa dấu kiểu mới) bằng `vn_ranker.normalizer.normalize()`.
   - Sau khi PR #2 merge vào `dev`, chuyển `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` vào `shared/interfaces.py` và đổi `vn_ranker/interfaces.py` thành re-export.

### 2.3. Dành cho TV4 (`web_app/` — NestJS + SvelteKit)
1. **Nhánh Git:** `origin/feat/tv4-web` đang tách từ `main` (`3bac7e1`), cần **merge/rebase `dev`** trước khi nối API thật.
2. **Khởi chạy ngay dịch vụ HTTP nội bộ (0 gói cài thêm, nạp cache 1 lần `~1.65 s`):**
   ```bash
   # Khởi chạy trên 100k docs (không nén .jsonl.gz nên snippet tạm fallback về title)
   .venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl --host 127.0.0.1 --port 8001

   # Kèm corpus_10k.jsonl không nén nếu muốn hiển thị snippet toàn văn
   .venv/bin/python -m vn_ranker.service --cache data/index_10k.pkl --corpus data/corpus_10k.jsonl --host 127.0.0.1 --port 8001
   ```
   *(Khuyến nghị NestJS gọi qua HTTP `127.0.0.1:8001` với timeout ngắn, **không** spawn subprocess Python mỗi request vì sẽ tốn `~1.65 s` nạp cache → vỡ chỉ tiêu N3 `< 30 ms`.)*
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
     { "status": "ok", "num_docs": 100000, "avg_doc_length": 528.98635, "cpp_wand_enabled": true }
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

---

## 3. Hai việc duy nhất còn lại (phụ thuộc ngoài TV3)

1. **Chốt con số N4 thật với Pyserini/Lucene (Colab Free hoặc PC Windows JDK 21 — không cài lên Mac):**
   - *Đường nhanh (khuyến nghị, giữ đúng 100k `doc_id` và kết quả ViSearch đã đo trên Mac):* Upload `data/corpus_100k.jsonl.gz` (95 MB) + `data/n4_eval/visearch_run.trec` (22 KB), rồi chạy:
     ```bash
     git clone -b feat/tv3-vn-ranker https://github.com/trr-vju-visearch/visearch.git
     cd visearch
     pip install -q pyserini faiss-cpu
     python tests/eval_n4_ndcg.py --mode pyserini --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --threads 4
     python tests/eval_n4_ndcg.py --mode compare --corpus data/corpus_100k.jsonl.gz --out-dir data/n4_eval --build-qrels
     ```
   - Hoặc chạy trọn gói `--mode all --build-qrels` (xem [`docs/report_tv3_experiments.md`](report_tv3_experiments.md#43-hướng-dẫn-chạy-đối-chiếu-pyserini-0-đồng-google-colab-free-hoặc-pc-windows)).
2. **Tích hợp thật toàn nhóm sau khi PR #2 merge:** Ghép `core_index/` (TV1 + `get_positions()`), BK-Tree (TV2) và route NestJS (TV4).

---

## 4. Tin nhắn mẫu gửi nhóm chat

```text
Mình (TV3) đã push đủ Phiên 1–4 lên PR #2 (feat/tv3-vn-ranker -> dev), hoàn tất toàn bộ phần độc lập (46/46 unittest PASS, 2.000/2.000 test_bruteforce_2000 PASS, N3 C++17 WAND p50=2.69 ms, HTTP nội bộ 127.0.0.1:8001 WAND p50=5.08 ms trên 100k docs). Báo cáo bàn giao riêng cho từng bạn ở docs/report_handoff_tv3.md:
- @TV1: Khi đẩy core_index/, bám 6 hàm TV2 + 5 hàm RankedIndexInterface (hoặc thêm 3 thuộc tính array('I') để tự chạy C++17 WAND) và hỗ trợ get_positions() cho PhraseNode.
- @TV2: Review giúp PR #2; hybrid_search đã nối trực tiếp query_engine (chưa đụng file của bạn). Khi xong BK-Tree truyền fuzzy_terms/spell_corrections vào là highlight ngay.
- @TV4: Merge dev vào feat/tv4-web giúp nhé; chạy `.venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl` là có ngay GET/POST /search & /health theo JSON mẫu trong docs/report_handoff_tv3.md.
Còn duy nhất đối chiếu N4 với Pyserini (JDK 21) sẽ chạy trên Colab Free/Windows để điền con số cuối cùng vào report_tv3_experiments.md.
```
