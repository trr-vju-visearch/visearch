# Kế hoạch Đồng bộ Nhóm & Tích hợp Hệ thống (TV3 — Phiên 3)

Cập nhật sau `git fetch --all` ngày **2026-12-21** tại repo `https://github.com/trr-vju-visearch/visearch`.

---

## 1. Trạng thái các nhánh trên remote

| Thành viên | Nhánh / Thư mục | Commit mới nhất | Tình trạng thực tế |
| :--- | :--- | :--- | :--- |
| **TV1** (Chỉ mục lõi) | Chưa có nhánh remote / `core_index/` | — | `core_index/README.md` đang trống, chưa đẩy mã chỉ mục ngược. |
| **TV2** (Parser/AST/BK-Tree) | `origin/dev` (đã merge PR #1 từ `origin/feat/tv2-parser`) | `d7d65bc` (2026-12-19) | Đã có `shared/interfaces.py`, `shared/ast_schema_sample.json`, `query_engine/{lexer,parser,optimizer,evaluator,mock_index}.py`, `tests/test_parser.py`, `tests/test_bruteforce_2000.py`. **Chưa có BK-Tree.** |
| **TV3** (Tiếng Việt/BM25/WAND) | `feat/tv3-vn-ranker` (PR #2 đang mở vào `dev`) | `0949ea2` (trên remote), commit Phiên 2 `d573a25` đang ở local | Đủ lõi `vn_ranker/`, dữ liệu 100k (N1), chứng minh T5, test N2 1.000/1.000, C++17 WAND N3 (`p50=2.69 ms`). **0 xung đột** với `origin/dev`. |
| **TV4** (Web UI/Backend) | `origin/feat/tv4-web` (tách từ `main`, chưa merge `dev`) | `3bac7e1` (2026-12-18) | Khung boilerplate NestJS 12 (`web_app/backend/`) + SvelteKit 3 / Svelte 5 / Tailwind 4 / Drizzle + Better-Auth (`web_app/frontend/`). |

---

## 2. Kế hoạch đồng bộ 4 điểm (kèm phân tích 2 mặt)

### Điểm 1 — Đồng bộ `shared/interfaces.py`
- **Hiện trạng:** `vn_ranker/interfaces.py` kế thừa `shared.interfaces.SearchIndexInterface` mà **không sửa file của TV2**, tránh xung đột merge PR #2.
- **Đề xuất sau khi PR #2 được merge vào `dev`:** Chuyển `NO_MORE_DOCS`, `PostingIterator`, và `RankedIndexInterface` vào `shared/interfaces.py` (giữ nguyên 6 hàm gốc của `SearchIndexInterface`); đổi `vn_ranker/interfaces.py` thành re-export từ `shared.interfaces` để giữ tương thích ngược.
- **Mặt được:** Một hợp đồng duy nhất cho TV1/TV2/TV3, không lệch chữ ký hàm khi mở rộng BM25/WAND.
- **Đánh đổi/rủi ro:** Mọi class triển khai `RankedIndexInterface` phải cài thêm 5 phương thức mới; nếu TV1 chỉ triển khai `SearchIndexInterface` thì cần adapter tạm.

### Điểm 2 — Ghép TV1 (`core_index/`) ↔ TV3 (`vn_ranker/`)
- **Hợp đồng tối thiểu (Python WAND):** TV1 cài `get_posting_iterator()`, `get_upper_bound()`, `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()`. Khi đó `wand_search(..., use_cpp=False)` chạy ngay mà không cần sửa lõi.
- **Đường tăng tốc zero-copy (C++17 WAND — đạt N3 `< 30 ms`):** Nếu chỉ mục TV1 cung cấp `get_flat_posting_arrays(term, accent_sensitive)` trả `(doc_ids: array('I'), tfs: array('I'))`, `doc_lengths: array('I')` và `get_tombstones_sorted()`, `wand_search()` tự kích hoạt `_wand_cpp` (`p50=2.69 ms`).
- **Quy ước bắt buộc:** TV1 gọi `vn_ranker.normalizer.normalize()` (NFC → chữ thường → dấu thanh **kiểu mới** → tách âm tiết, không lọc stopword).
- **Lưu ý kiến trúc quan trọng:** `CompactRankedIndex` là chỉ mục **non-positional** để giữ RAM 100k docs ở mức `~1.06 GB` (`index_100k.pkl` `339 MB`), nên `get_positions()` trả `[]`. Chức năng `PhraseNode` (`"..."`) của TV2 khi chạy thật **cần TV1 cung cấp chỉ mục vị trí** (hoặc fallback quét văn bản gốc cho tập ứng viên đã lọc qua AND).
- **Mặt được:** Đảm bảo cả tốc độ N3 lẫn tiết kiệm RAM trên Mac 16 GB.
- **Đánh đổi/rủi ro:** Duy trì 2 đường thực thi (Python fallback & C++17 zero-copy) và phải biên dịch `_wand_cpp` trên mỗi hệ điều hành mới (`python -m vn_ranker.build_cpp`, chỉ cần `clang++` + Python headers).

### Điểm 3 — Ghép TV2 (`query_engine/`) ↔ TV3 (`vn_ranker/`)
- **Đã kiểm chứng thực tế** qua `tests/test_integration_tv2_tv3.py`:
  - `parse_boolean_query` → `optimize_ast` → `evaluate_ast` chạy trực tiếp trên `MockRankedIndex` (đủ dấu cũ/mới, không dấu, `PhraseNode`, `AND`/`OR`/`NOT`/De Morgan, tombstone).
  - Các truy vấn Boolean không chứa cụm từ trên `CompactRankedIndex` khớp **100%** với `MockRankedIndex`.
- **Định tuyến đề xuất (Hybrid):**
  1. *Truy vấn tự do (không có toán tử `AND`/`OR`/`NOT`/`"`)* → gọi thẳng `wand_search()` (C++17 WAND, `< 5 ms`).
  2. *Truy vấn Boolean / Cụm từ* → lọc tập `doc_id` bằng `evaluate_ast()`, sau đó chấm điểm BM25 các tài liệu trúng bằng `bm25_term_score` + `math.fsum` và trích đoạn qua `generate_snippet()`.
  3. *Sửa lỗi chính tả (BK-Tree TV2)* → truyền tập từ gợi ý vào `generate_snippet(..., fuzzy_terms=...)` để tô sáng `<mark>` an toàn chống XSS.
- **Khuyến nghị nhỏ cho TV2:** Thay `MockIndex.normalize()` (chưa chuẩn dấu thanh kiểu mới) bằng `vn_ranker.normalizer.normalize()` để tránh lệch khi so sánh giữa mock và index thật.
- **Mặt được:** Không phải nhồi toán tử Boolean vào vòng lặp WAND, giữ chứng minh T5 gọn và chặt chẽ.
- **Đánh đổi/rủi ro:** Truy vấn Boolean lớn (`NOT` diện rộng) phải chấm lại toàn bộ tập ứng viên khớp nếu chưa cắt top-k.

### Điểm 4 — Ghép TV4 (`web_app/` NestJS + SvelteKit) ↔ Engine Python
- **Phân tích 2 phương án kết nối NestJS (`web_app/backend/`) với lõi Python:**
  - **Phương án A — Dịch vụ HTTP nội bộ Python (Khuyến nghị, `127.0.0.1:8001`):** Dùng `http.server` hoặc FastAPI/Uvicorn mỏng, nạp `data/index_100k.pkl` **1 lần duy nhất** (~`1.54 s`), phục vụ mỗi truy vấn **`< 5 ms`**, dễ tái sử dụng giữa NestJS và test tự động.
    - *Mặt được:* Giữ trọn mục tiêu hiệu năng N3 (`< 30 ms`), không phụ thuộc thêm dịch vụ đám mây (0 đồng), tách biệt rõ tầng Web và tầng IR.
    - *Đánh đổi/rủi ro:* Cần chạy 2 tiến trình khi demo cục bộ (Python engine + NestJS/SvelteKit) và bổ sung health-check/timeout ở phía NestJS.
  - **Phương án B — NestJS spawn subprocess Python mỗi request (Không khuyến nghị):**
    - *Mặt được:* Không phải quản lý tiến trình nền.
    - *Đánh đổi/rủi ro:* Mỗi truy vấn tốn tối thiểu `~1.54 s` chỉ để nạp `index_100k.pkl` (chưa tính khởi động interpreter) → **vỡ hoàn toàn chỉ tiêu N3 (< 30 ms)**.
- **Lưu ý nhánh TV4:** `origin/feat/tv4-web` đang tách từ `main` và chưa merge `dev`; nhóm nên rebase/merge `dev` vào `feat/tv4-web` trước khi nối API thật.
- **Đề xuất mở rộng JSON schema** (bổ sung vào `shared/ast_schema_sample.json`, giữ nguyên các trường TV2 hiện có):

```json
{
  "status": "ok",
  "error": null,
  "doc_ids": [2, 3],
  "total_hits": 2,
  "results": [
    {
      "doc_id": 2,
      "title": "...",
      "score": 8.4123,
      "snippet_html": "... <mark>thuế</mark> ..."
    }
  ],
  "spell_corrections": {
    "nghi dinh": ["nghị định"]
  },
  "ast_raw": {},
  "ast_optimized": {},
  "metrics": {
    "parse_ms": 0.35,
    "fuzzy_expand_ms": 0.0,
    "optimize_ms": 0.12,
    "eval_ms": 2.69,
    "snippet_ms": 0.40,
    "total_ms": 3.56
  }
}
```
