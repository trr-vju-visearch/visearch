# Danh sách Cần Trao đổi, Chốt & Đang đợi Nhóm (TV3)

Cập nhật ngày **2026-12-21** (Phiên 4) từ nhánh `feat/tv3-vn-ranker` (PR #2 đang mở vào `dev`).
Báo cáo tổng hợp bàn giao đầy đủ cho TV1/TV2/TV4 xem tại:
- [`docs/report_handoff_tv3.md`](report_handoff_tv3.md)
- [`docs/integration_plan_tv3.md`](integration_plan_tv3.md)
- [`docs/report_tv3_experiments.md`](report_tv3_experiments.md)

---

## 1. Đang đợi thành viên khác (Blockers / Waiting)

### TV1 (`core_index/`)
- [ ] **Đẩy nhánh & mã nguồn `core_index/`** (hiện `core_index/README.md` đang trống, chưa có nhánh remote).
- [ ] **Xác nhận ngôn ngữ cài đặt** (Python / Cython / C++ / Rust) và cấu trúc lưu posting list để TV3 nối đúng đường: Python WAND fallback hoặc zero-copy `array('I')` vào C++17 `_wand_cpp` (`p50=2.69 ms`).

### TV2 (`query_engine/`)
- [ ] **Đẩy module BK-Tree (fuzzy search)** để nối thật `spell_corrections` vào `generate_snippet(..., fuzzy_terms=...)`.
- [ ] **Review PR #2** (`feat/tv3-vn-ranker -> dev`) sau khi TV3 push đủ commit Phiên 2 & 3.

### TV4 (`web_app/`)
- [ ] **Rebase / merge `dev` vào `feat/tv4-web`** (hiện đang tách từ `main` `3bac7e1`, chưa nhận `shared/` và `query_engine/` từ `dev`).
- [ ] **Dựng route search phía NestJS** (`web_app/backend/`) để kết nối engine Python và trả JSON cho SvelteKit frontend.

---

## 2. 6 điểm cần trao đổi & chốt sớm

| # | Liên quan | Nội dung cần chốt | Đề xuất của TV3 | Trạng thái |
| :--- | :--- | :--- | :--- | :--- |
| 1 | TV1, TV2, TV3 | **Quy ước `normalize()` duy nhất** | Dùng `vn_ranker.normalizer.normalize()` (tách theo âm tiết, NFC → chữ thường → dấu thanh kiểu mới `hoà→hòa`, không lọc stopword). TV2 thay `MockIndex.normalize()` để tránh lệch khi test chung. | Chờ chốt |
| 2 | TV1, TV2, TV3 | **Đồng bộ `shared/interfaces.py`** | Sau khi PR #2 merge vào `dev`, chuyển `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` từ `vn_ranker/interfaces.py` vào `shared/interfaces.py` (giữ nguyên 6 hàm gốc của `SearchIndexInterface`). | Chờ PR #2 merge |
| 3 | TV1, TV2 | **Nguồn `get_positions()` cho `PhraseNode`** | `CompactRankedIndex` là chỉ mục non-positional (để giữ RAM ~`1.06 GB` / 100k docs), nên `get_positions()` trả `[]`. Chốt: TV1 lưu vị trí trong `core_index/` hoặc fallback quét văn bản gốc trên tập ứng viên sau phép giao `AND`. | Chờ chốt |
| 4 | TV2, TV3 | **Định tuyến truy vấn lai (Hybrid)** | Truy vấn tự do (không có `AND`/`OR`/`NOT`/`"`) → gọi thẳng `wand_search()`; truy vấn Boolean/Phrase → `evaluate_ast()` lọc trước rồi chấm điểm BM25 + `generate_snippet()`. | Chờ chốt |
| 5 | TV4, TV2, TV3 | **Cầu nối NestJS ↔ Python & JSON schema** | **TV3 đã dựng sẵn `vn_ranker/service.py` (`127.0.0.1:8001`, nạp cache `1.65 s`, WAND HTTP `p50=5.08 ms`).** Chốt dùng HTTP nội bộ — **không** spawn subprocess mỗi request (vỡ N3 `< 30 ms`) — và đồng bộ JSON schema (`results[]`, `snippet_html`, `mode_used`, `metrics.snippet_ms`) vào `shared/ast_schema_sample.json`. | Đã sẵn sàng phía TV3 |
| 6 | TV3, TV4 | **Nghiệm thu đối chiếu Pyserini/Lucene (N4)** | Chốt bộ 50 truy vấn cố định `Q01..Q50` và ngưỡng N4 (`\|Δ nDCG@10\| <= 0.01` hoặc `Proxy nDCG@10 >= 0.99`), chạy `tests/eval_n4_ndcg.py --mode all` trên Colab Free / PC Windows (JDK 21). | Chờ chạy & chốt |

---

## 3. Tin nhắn mẫu gửi nhóm chat

```text
Mình (TV3) đã push đủ Phiên 1–4 lên PR #2 (feat/tv3-vn-ranker -> dev): lõi vn_ranker/, corpus 100k (N1), chứng minh T5, N2 (1.000/1.000), C++17 WAND N3 (p50=2.69 ms), HTTP nội bộ 127.0.0.1:8001 (WAND p50=5.08 ms), 46/46 unittest PASS và 2.000/2.000 test_bruteforce_2000 PASS. Xem báo cáo bàn giao chi tiết ở docs/report_handoff_tv3.md:
- @TV1: Khi đẩy core_index/, bám 6 hàm TV2 + 5 hàm RankedIndexInterface (hoặc thêm 3 thuộc tính array('I') để chạy C++17 WAND) và hỗ trợ get_positions() cho PhraseNode.
- @TV2: Review giúp PR #2 + xác nhận dùng chung vn_ranker.normalizer.normalize() (dấu kiểu mới) và gửi tiến độ BK-Tree để nối fuzzy_terms vào snippet/hybrid_search.
- @TV4: Merge dev vào feat/tv4-web giúp nhé; có thể chạy ngay `.venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl` để nối NestJS với /health và /search.
```
