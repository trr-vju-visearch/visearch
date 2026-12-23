# `vn_ranker/` — Thành viên 3 (ViSearch)

Package xử lý tiếng Việt, đọc đa định dạng tài liệu, xếp hạng BM25/TF-IDF, cắt tỉa động WAND (Python + C++17), trích đoạn tô sáng an toàn XSS và dịch vụ HTTP nội bộ cho toàn nhóm ViSearch.

## 1. Cấu trúc module

| Tệp | Vai trò |
| :--- | :--- |
| `interfaces.py` | Hợp đồng mở rộng `NO_MORE_DOCS`, `PostingIterator`, `RankedIndexInterface` (kế thừa `shared.interfaces.SearchIndexInterface`, chưa sửa file của TV2). |
| `normalizer.py` | Chuẩn hóa Unicode NFC → chữ thường → dấu thanh **kiểu mới** (`hoà→hòa`, `uỷ→ủy`, `thuý→thúy`, giữ ngoại lệ `qu-`/`gi-`) → bóc dấu nhanh (`str.maketrans`) → tách theo âm tiết (không lọc stopword); kèm `tokenize_with_spans()`. |
| `readers.py` | Đọc `.txt` (`utf-8-sig`/`cp1258`/`latin-1`), `.pdf` (`pymupdf`), `.docx` (`python-docx`, cả bảng và ô gộp ngang). |
| `scoring.py` | BM25 chuẩn Lucene (`k1=1.2, b=0.75`, IDF luôn dương) và TF-IDF log-scaled. |
| `wand.py` | WAND dynamic pruning (`math.fsum`, phá hòa cố định `(-score, doc_id)`, cắt tỉa an toàn `eps=1e-12`) + `exhaustive_search`. Tự gọi đường tăng tốc C++17 khi khả dụng. |
| `_wand_cpp.cpp`, `build_cpp.py` | Extension CPython C++17 zero-copy (`Py_buffer` trên `array('I')`, `-ffp-contract=off`, Shewchuk ExactSum khớp bit-for-bit với `math.fsum`) tăng tốc cả WAND top-k (`wand_search`) lẫn chấm điểm ứng viên Boolean (`rank_candidates`); hỗ trợ biên dịch POSIX (`clang++`/`g++`) và Windows (`cl.exe` MSVC / MinGW `g++`), bảo vệ `NOMINMAX`. |
| `compact_index.py` | Chỉ mục mảng phẳng `CompactRankedIndex` (non-positional, 100k docs lưu cache `index_100k.pkl` ~339 MB, load ~1.5 s). |
| `tv1_adapter.py` | Adapter mỏng `TV1RankedAdapter` & `TV1PostingIteratorAdapter` nối `core_index.ViSearchIndex` vào `RankedIndexInterface` (không import cứng `core_index/`, tự ủy quyền khi TV1 bổ sung API gốc). |
| `mock_ranked_index.py` | Mock index in-memory hỗ trợ cả 6 hàm TV2 (`get_positions()` đầy đủ) lẫn 5 hàm WAND TV3 + tombstone. |
| `corpus.py` | CLI streaming trực tiếp `.xml.bz2` từ `dumps.wikimedia.your.org` (không bung XML/bz2 thô ra đĩa). |
| `snippet.py` | Cửa sổ trượt 200–300 ký tự, hỗ trợ có dấu / không dấu / dấu cũ-mới / `fuzzy_terms`, escape HTML chống XSS. |
| `service.py` | Định tuyến lai `hybrid_search` (WAND tự do + AST Boolean TV2 + sửa lỗi chính tả lazy `BK-Tree`, `error_pos`) & dịch vụ HTTP nội bộ stdlib (`127.0.0.1:8001`), hỗ trợ nạp cả `CompactRankedIndex` (`--cache`) lẫn `core_index.ViSearchIndex` (`--tv1-index`). |

## 2. Thiết lập & biên dịch C++17 WAND

```bash
# Cài phụ thuộc tối thiểu từ requirements.txt ở thư mục gốc
pip install -r requirements.txt

# Biên dịch C++17 WAND (tùy chọn tăng tốc N3; tự nhận diện CXX / cl / clang++ / g++ trên POSIX & Windows)
# Nếu không biên dịch, wand_search tự động fallback sang Python thuần.
.venv/bin/python -m vn_ranker.build_cpp
```

## 3. Lệnh kiểm thử, benchmark & đánh giá

```bash
# Toàn bộ unit test
.venv/bin/python -m unittest discover -s tests -p "test_*.py" -v

# Kiểm thử 2.000 truy vấn Boolean AST của TV2
.venv/bin/python -m tests.test_bruteforce_2000

# Benchmark N3 (100.000 docs, 100 truy vấn, top-10 BM25)
.venv/bin/python tests/bench_wand_100k.py

# Đánh giá N4 đối chiếu Pyserini/Lucene (yêu cầu JDK 21 & pyserini)
python tests/eval_n4_ndcg.py --mode all --corpus data/corpus_100k.jsonl.gz --cache data/index_100k.pkl --out-dir data/n4_eval --build-qrels --threads 4
```

## 4. Chạy dịch vụ HTTP nội bộ cho TV4 (`web_app/`)

```bash
# Chỉ dùng index cache (fallback snippet về title nếu dùng .jsonl.gz)
.venv/bin/python -m vn_ranker.service --cache data/index_100k.pkl --host 127.0.0.1 --port 8001

# Kèm file .jsonl không nén để trích đoạn snippet từ toàn văn (vd: corpus_10k.jsonl)
.venv/bin/python -m vn_ranker.service --cache data/index_10k.pkl --corpus data/corpus_10k.jsonl --host 127.0.0.1 --port 8001

# Nạp trực tiếp thư mục chỉ mục của TV1 (hỗ trợ đầy đủ truy vấn cụm từ "...")
.venv/bin/python -m vn_ranker.service --tv1-index <thư_mục_vi_search_index> --corpus data/corpus_1k.jsonl --host 127.0.0.1 --port 8001
```

Endpoint:
- `GET /health` → trạng thái nạp chỉ mục, `num_docs`, `avg_doc_length`, `cpp_wand_enabled`, `fuzzy_enabled`.
- `GET /search?q=...&k=10&mode=auto&model=bm25&accent=1&fuzzy=1` → trả JSON xếp hạng + `fuzzy_terms` + `spell_corrections` + `snippet_html` + `metrics`.
- `POST /search` → JSON `{query, k, mode, model, accent_sensitive, enable_fuzzy, fuzzy_terms, spell_corrections}`.

Chi tiết tích hợp cho TV1/TV2/TV4 xem tại [`docs/report_handoff_tv3.md`](../docs/report_handoff_tv3.md).
