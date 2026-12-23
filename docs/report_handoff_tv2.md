# Báo cáo Tổng hợp & Hướng dẫn Tích hợp Thành viên 2 (ViSearch)

Tài liệu tổng hợp toàn bộ sản phẩm của phân hệ `query_engine/` và hướng dẫn tích hợp dành cho **TV1 (`core_index/`)**, **TV3 (`vn_ranker/`)** và **TV4 (`web_app/`)**.

> Tài liệu kỹ thuật kèm theo:
> - Chứng minh toán học T3 & BK-Tree: [`docs/proof_T3_boolean_bktree.md`](proof_T3_boolean_bktree.md)
> - Bảng số liệu thực nghiệm & mã LaTeX: [`docs/report_tv2_experiments.md`](report_tv2_experiments.md)

---

## 1. Danh mục sản phẩm hoàn thiện của TV2

| Hạng mục | Tệp chính | Trạng thái |
| :--- | :--- | :--- |
| Hợp đồng dùng chung | `shared/interfaces.py`, `shared/ast_schema_sample.json` | **Xong** (đã mở rộng schema tương thích `vn_ranker/service.py`). |
| Tách từ & Bắt lỗi cú pháp (F2) | `query_engine/lexer.py` | **Xong** (toán tử `AND`/`OR`/`NOT` viết hoa để không nhận nhầm `"not nhạc"`, báo lỗi kèm `error_pos`). |
| Bộ phân tích AST (F2) | `query_engine/parser.py` | **Xong** (ưu tiên `NOT > AND > OR`, hỗ trợ `AND` ngầm định, cụm từ `"..."`, xuất `to_dict()`). |
| Tối ưu truy vấn (T3) | `query_engine/optimizer.py` | **Xong** (De Morgan NNF, làm phẳng, sắp `df` tăng dần, tách nhánh `NOT` cho phép hiệu). |
| Thực thi & Cụm từ vị trí (F2) | `query_engine/evaluator.py` | **Xong** (giao/hợp/hiệu 2 con trỏ $O(\vert{}A\vert{}+\vert{}B\vert{})$, khớp cụm từ bằng `bisect_left`). |
| Sửa lỗi chính tả BK-Tree | `query_engine/bk_tree.py` | **Xong** (Levenshtein chuẩn, lặp không đệ quy, lọc `min_df`, gợi ý thích ứng `d=1 -> d=2`). |
| Dịch vụ đóng gói API | `query_engine/service.py` | **Xong** (`BooleanQueryService.search()` + `suggest_for_free_query()`). |
| Kiểm thử & Benchmark (N2) | `tests/test_parser.py`, `tests/test_bruteforce_2000.py`, `tests/test_bktree_and_service.py`, `tests/bench_tv2.py` | **PASS 100%** (2.000/2.000 đối chiếu vét cạn + 16/16 unit & integration tests). |

---

## 2. Hướng dẫn tích hợp cho từng thành viên

### 2.1. Dành cho TV1 (`core_index/`)
- `query_engine` chỉ phụ thuộc duy nhất vào 6 hàm trong `shared/interfaces.py`.
- Điều kiện bắt buộc để `evaluator.py` chạy đúng: `get_postings()` và `get_positions()` phải trả về danh sách **sắp xếp tăng dần chặt** và **đã loại bỏ tài liệu bị xóa (tombstone)**; `get_df()` nên đạt $O(1)$.
- Để chạy cụm từ `"..."` trên 100.000 văn bản, cần đảm bảo `get_positions()` hoạt động ổn định trong giới hạn RAM.

### 2.2. Dành cho TV3 (`vn_ranker/`)
- **Đồng bộ đã xử lý phía TV2:** `lexer.py` chỉ nhận toán tử `AND`/`OR`/`NOT` viết hoa; `MockIndex.normalize()` tự dùng `vn_ranker.normalizer.normalize()` (dấu kiểu mới); `shared/ast_schema_sample.json` đã cập nhật thêm `mode_used`, `fuzzy_terms`, `results[]`, `metrics.snippet_ms`.
- **Cách nối `BKTree` vào `vn_ranker/service.py` (chỉ cần 3 dòng):**
  ```python
  from query_engine.service import BooleanQueryService

  # Khởi tạo 1 lần khi nạp index_100k.pkl (khuyến nghị min_df=5 hoặc 10 cho tập 553k từ)
  tv2_service = BooleanQueryService(index, bktree_min_df=5, eager_build_bktree=True)

  # Với truy vấn tự do (WAND), lấy gợi ý sửa lỗi để truyền vào hybrid_search / highlight:
  spell_corrections, fuzzy_terms, fuzzy_ms = tv2_service.suggest_for_free_query(
      raw_query, accent_sensitive=accent_sensitive
  )
  ```
- **Lưu ý khi thêm/xóa tài liệu (F5):** Gọi `tv2_service.invalidate_bktree()` sau khi từ điển thay đổi.

### 2.3. Dành cho TV4 (`web_app/`)
- **Cấu trúc hiển thị cây AST (`ast_raw` và `ast_optimized`):** Mỗi nút có đúng 4 khóa cố định `{ "type", "label", "df", "children" }`.
  - Hiển thị song song 2 cây để minh họa bước tối ưu T3: nhãn `label` trên `ast_optimized` tự gắn chú thích như `"AND (De Morgan + sorted df + diff)"` và `df` trên lá `TERM`/`PHRASE`.
- **Hiển thị gợi ý sửa lỗi chính tả:** Khi `spell_corrections` không rỗng (ví dụ `{"thuếe": ["thuế"]}`), hiển thị dòng gợi ý *"Đã tự động mở rộng cho từ gõ nhầm: thuếe → thuế"*.
- **Xử lý lỗi cú pháp (`status == "error"`):** Hiển thị trực tiếp chuỗi `error` và dùng `error_pos` (chỉ số ký tự bắt đầu lỗi) để đánh dấu vị trí sai ngay trên ô nhập truy vấn.