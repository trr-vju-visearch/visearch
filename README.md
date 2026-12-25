# ViSearch — Hệ thống Tìm kiếm Toàn văn Tiếng Việt

**ViSearch** là hệ thống tìm kiếm toàn văn tiếng Việt xây dựng từ đầu (from scratch), bao gồm đầy đủ 4 lớp: chỉ mục đảo nén bộ nhớ, bộ phân tích và tối ưu truy vấn Boole kèm sửa lỗi chính tả, thuật toán xếp hạng BM25/TF-IDF cắt tỉa động WAND, và ứng dụng web trực quan hóa cây truy vấn AST cùng đánh giá chất lượng truy hồi (IR).

---

## 1. Kiến trúc hệ thống & Phân công

Các phân hệ tách biệt hoàn toàn và giao tiếp qua hợp đồng chuẩn tại `shared/interfaces.py`:

| Phân hệ | Thư mục | Thành phần chính |
| :--- | :--- | :--- |
| **Chỉ mục lõi & Nén** (TV1) | `core_index/` | Chỉ mục đảo hỗ trợ vị trí, nén posting list bằng **VByte**, **Elias-Fano**, **Roaring Bitmaps**, Bitset64, `PostingIterator` (`tf()`, `NO_MORE_DOCS`) và API kết nối trực tiếp BM25/WAND. |
| **Truy vấn Boole & Sửa lỗi** (TV2) | `query_engine/`, `shared/` | Hợp đồng `SearchIndexInterface`, Lexer/Parser đệ quy sinh cây AST (`AND`, `OR`, `NOT`, cụm từ `"..."`), bộ tối ưu đại số Boole **T3** (De Morgan + sắp xếp theo `df`), sửa lỗi chính tả **BK-Tree** (Levenshtein). |
| **Xử lý Tiếng Việt & Xếp hạng** (TV3) | `vn_ranker/` | Chuẩn hóa Unicode NFC và dấu tiếng Việt, đọc đa định dạng (`.txt`, `.pdf`, `.docx`), xếp hạng **BM25 / TF-IDF**, cắt tỉa động **WAND** (Python + C++17), trích đoạn tô sáng chống XSS và HTTP service. |
| **Ứng dụng Web & Đánh giá IR** (TV4) | `web_app/` | Backend **FastAPI + SQLite (WAL)** kết nối trực tiếp engine, Frontend **SvelteKit 3 + Svelte 5 + Svelte Flow** (trực quan hóa cây AST, VI/EN, Dark/Light, BetterAuth GitHub OAuth), đóng gói bằng **Docker Compose**, kèm bộ đánh giá đối chiếu Pyserini/Lucene. |

---

## 2. Cấu trúc kho mã nguồn

```text
visearch/
├── core_index/         # Chỉ mục đảo nén (VByte, Elias-Fano, Roaring, Bitset64)
├── shared/             # Hợp đồng giao diện chung & lược đồ AST JSON mẫu
├── query_engine/       # Lexer, Parser, Optimizer T3, Evaluator, BK-Tree, BooleanQueryService
├── vn_ranker/          # Normalizer, Readers, BM25/TF-IDF, WAND (Python + C++17), Snippet, Service
├── web_app/            # Ứng dụng Web (FastAPI backend + SvelteKit frontend + Docker Compose)
├── benchmarks/         # Kịch bản benchmark phân hệ TV1 (tổng hợp & 100k văn bản)
├── tests/              # Unit tests, vét cạn 2.000 truy vấn, kiểm thử liên thông & benchmark TV2/TV3
├── docs/               # Chứng minh toán học (T3, T5), báo cáo thực nghiệm & bàn giao (TV1–TV4)
├── requirements.txt
└── README.md