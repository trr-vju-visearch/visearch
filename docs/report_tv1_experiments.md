# Báo cáo Thực nghiệm TV1 (`core_index` — ViSearch)

> Lưu ý: Các số liệu dưới đây được đo trực tiếp từ `benchmarks/benchmark_member1.py` (`benchmarks/results_member1.json`). Phần đo RAM trên corpus 100.000 văn bản (`data/corpus_100k.jsonl.gz`) **chưa chạy** do dữ liệu chưa có trên máy cục bộ và được đánh dấu `Chờ dữ liệu`.

## 1. Môi trường & trạng thái kiểm thử

| Thông số | Giá trị |
| --- | --- |
| Thời điểm đo (UTC) | `2026-12-22T16:37:05.127784+00:00` |
| Hệ điều hành | `Windows-11-10.0.22621-SP0` |
| CPU | `13th Gen Intel(R) Core(TM) i5-1334U` |
| RAM vật lý | `15.69 GB` |
| Python | `3.14.3` |
| Tham số benchmark | `seed=2026`, `repeats=10`, `docs=2000`, `doc_len=20`, `delta_threshold=500` |
| Unit test TV1 (`tests/test_member1.py`) | **11/11 pass** (`0.567s`) |
| Unit test adapter (`tests/test_tv1_adapter.py`) | **8/8 pass**, 1 skipped (`data/corpus_1k.jsonl` chưa có cục bộ, `0.873s`) |

Các API kết nối trực tiếp với WAND/BM25 đã hoàn thiện và pass toàn bộ test: `PostingIterator` dùng `NO_MORE_DOCS = 1 << 62` và `tf()`; `ViSearchIndex` hỗ trợ `doc_lengths` (`array('I')`, 4 byte/doc), `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()` và `get_upper_bound()` khớp công thức `vn_ranker/scoring.py`.

## 2. Tỉ lệ nén & tốc độ 3 codec (tập tổng hợp, $U = 131{,}072$)

Tất cả số bit/phần tử (`bpe`) đã tính kèm metadata, bảng skip và mẫu `select0`. So với mảng số nguyên thô `uint32` (`32.00 bpe`):

| Kịch bản ($n$) | Raw u32 | Bitset64 | Roaring | VByte | Elias-Fano | EF: thực tế / cận lý thuyết (bit) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` (131) | 32.00 bpe (524 B) | 1000.55 bpe (16,384 B) | 16.98 bpe (278 B, **1.88x**) | 16.06 bpe (263 B, **1.99x**) | **13.01 bpe** (213 B, **2.46x**) | 1,565 / 1,572 |
| `low_1pct` (1,311) | 32.00 bpe (5,244 B) | 99.98 bpe (16,384 B) | 16.10 bpe (2,638 B, **1.99x**) | 10.92 bpe (1,789 B, **2.93x**) | **9.35 bpe** (1,532 B, **3.42x**) | 11,223 / 11,799 |
| `mid_5pct` (6,554) | 32.00 bpe (26,216 B) | 20.00 bpe (16,384 B) | 16.02 bpe (13,124 B, **2.00x**) | 8.63 bpe (7,072 B, **3.71x**) | **6.88 bpe** (5,633 B, **4.65x**) | 40,962 / 45,878 |
| `dense_10pct` (13,107) | 32.00 bpe (52,428 B) | 10.00 bpe (16,384 B) | 10.01 bpe (16,400 B, **3.20x**) | 8.62 bpe (14,123 B, **3.71x**) | **5.88 bpe** (9,627 B, **5.44x**) | 68,812 / 78,642 |
| `very_dense_50pct` (65,536) | 32.00 bpe (262,144 B) | **2.00 bpe** (16,384 B, **16.00x**) | **2.00 bpe** (16,400 B, **16.00x**) | 8.62 bpe (70,591 B, **3.71x**) | 3.50 bpe (28,672 B, **9.14x**) | 196,608 / 196,608 |
| `clustered_mixed` (5,064) | 32.00 bpe (20,256 B) | 25.88 bpe (16,384 B) | 13.17 bpe (8,336 B, **2.43x**) | 8.66 bpe (5,479 B, **3.70x**) | **7.42 bpe** (4,700 B, **4.31x**) | 33,503 / 35,448 |

**Độ trễ giải mã & nhảy `skip_to` (ms, 200 truy vấn bỏ qua/kiểm tra phần tử):**

| Kịch bản | Decode Bitset | Decode Roaring | Decode VByte | Decode EF | Skip List+Gallop | Skip VByte | Skip EF | Contains Bitset | Contains Roaring |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` | 0.2354 | 0.0148 | 0.0741 | 0.3468 | 0.0987 | 0.1806 | 1.2251 | 0.0503 | 0.2395 |
| `low_1pct` | 0.6004 | 0.1160 | 0.6042 | 2.9283 | 0.2531 | 1.1487 | 2.8329 | 0.0651 | 0.3467 |
| `mid_5pct` | 2.0121 | 0.6358 | 2.4168 | 12.1672 | 0.3966 | 3.2021 | 2.9761 | 0.0584 | 0.4044 |
| `dense_10pct` | 3.6105 | 4.5075 | 4.2372 | 17.4282 | 0.3592 | 4.3962 | 2.9551 | 0.0552 | 0.0926 |
| `very_dense_50pct` | 14.6482 | 19.0855 | 20.0655 | 76.3786 | 0.5887 | 7.2457 | 3.1353 | 0.0613 | 0.1029 |
| `clustered_mixed` | 1.4935 | 1.7065 | 1.6684 | 7.9410 | 0.0803 | 0.3627 | 2.1869 | 0.0464 | 0.1361 |

Nhận xét:
- **Elias-Fano** đạt đúng/thấp hơn cận lý thuyết $n(\lceil\log_2(u/n)\rceil+2)$ trong mọi kịch bản và nén tốt nhất từ mật độ thưa đến 10%; riêng `skip_to` ổn định quanh `2.2–3.1 ms` ở mật độ vừa–dày (nhanh hơn `VByte` từ `mid_5pct` trở lên).
- **Roaring** vượt trội khi danh sách cực dày (tự chuyển bitmap container, xuống `2.00 bpe`) và giải mã nhanh nhất ở mật độ thưa–vừa.
- **VByte** cân bằng tốt giữa độ gọn (`8.62–16.06 bpe`) và tốc độ giải mã/cài đặt.

## 3. Tốc độ các phép toán tập hợp ($U = 200{,}000$)

| Kịch bản | `intersect_sorted` (ms) | `intersect_galloping` (ms) | Tăng tốc Galloping | `Bitset64 &` (ms) | `Roaring &` (ms) | `union_sorted` (ms) | `Bitset64 \|` (ms) | `Roaring \|` (ms) | `diff_sorted` (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `balanced_10k_10k` | 2.7695 | 3.5048 | 0.79x | 0.3779 | 2.7617 | 3.2949 | 0.7090 | 10.1071 | 3.3303 |
| `skew_1k_10k` | 1.5159 | 1.5939 | 0.95x | 0.3665 | 1.5338 | 2.1167 | 0.9458 | 2.0870 | 1.7331 |
| `skew_100_10k` | 1.3652 | 0.2036 | **6.71x** | 0.3219 | 1.3088 | 1.6698 | 0.7192 | 1.6726 | 1.5096 |
| `skew_50_50k` | 7.6774 | 0.1465 | **52.39x** | 0.3109 | **0.0198** | 10.0445 | 0.7204 | 0.2841 | 7.1302 |

Nhận xét: `intersect_galloping` chỉ có lợi khi hai danh sách lệch mạnh (từ ~1:100 trở lên, đạt tới **52.39x** ở 1:1000). Ở kịch bản cân bằng `10k vs 10k`, `Bitset64 &` nhanh nhất (`0.3779 ms`).

## 4. Hiệu năng toàn trình `ViSearchIndex` (2.000 văn bản mẫu)

Cấu hình: `docs=2000`, `doc_len=20`, `delta_threshold=500` (4 segment trước khi merge), xóa 10% (`active_docs=1800`, `total_active_tokens=36000`, `avg_doc_length=20.0`, `doc_lengths_bytes=8000 B`), từ điển `96` (có dấu) / `85` (không dấu), tổng posting `23,860` (có dấu) / `21,944` (không dấu). Truy vấn mẫu: từ phổ biến `"toán"` (`df=1786`), từ hiếm `"lý"` (`df=49`).

| Codec | Build (ms) | Tốc độ (docs/s) | Delete 10% (ms) | Merge (ms) | Save (ms) | Load (ms) | Disk (KB) | Posting có dấu (B / bpp) | Posting không dấu (B / bpp) | Tỉ trọng posting/disk | `freq` postings (ms) | `freq` skip100 (ms) | `rare` postings (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vbyte` | 137.10 | 14,587.4 | 2.35 | 83.29 | 63.76 | 138.99 | 1,075.32 | 25,860 B / 8.67 | 23,770 B / 8.67 | 4.51% | 3.4635 | 1.0394 | 0.1113 |
| `elias_fano` | 180.70 | 11,068.2 | 2.15 | 172.28 | 64.54 | 167.10 | **1,059.01** | **14,904 B / 5.00** | **13,671 B / 4.98** | **2.64%** | 3.9887 | 1.5057 | 0.2831 |
| `roaring` | **122.34** | **16,347.7** | 2.48 | **65.42** | 65.76 | 150.41 | 1,117.20 | 48,488 B / 16.26 | 44,568 B / 16.25 | 8.13% | **3.3295** | **0.4578** | **0.0783** |

Lưu ý kiến trúc:
- So với mảng `uint32` thô cho phần posting có dấu (`95,440 B`), `elias_fano` nén **6.40x**, `vbyte` nén **3.69x**, `roaring` nén **1.97x**.
- Mảng `doc_lengths` (`array('I')`) chỉ chiếm **8,000 B** cho 2.000 văn bản (ước tính ~**0.38 MB** cho 100.000 văn bản).
- Tổng dung lượng đĩa (`1,059–1,117 KB`) bị chi phối bởi bảng vị trí từ (`positions: dict[tuple[str, int], list[int]]`), trong khi posting chỉ chiếm `2.64%–8.13%`. Đây là điểm cần ưu tiên tối ưu nếu RAM tăng mạnh khi nạp 100.000 văn bản.

## 5. Đo RAM & độ trễ thực tế trên `data/corpus_100k.jsonl.gz` (Chờ dữ liệu)

Trạng thái hiện tại: `data/corpus_100k.jsonl.gz` chưa có trên máy cục bộ. Sau khi có file dữ liệu, chạy:

```powershell
# Chạy thử 5.000 văn bản trước để kiểm tra mức tiêu thụ RAM an toàn:
python -X utf8 benchmarks\bench_tv1_100k.py --codec all --limit 5000

# Sau đó chạy toàn bộ 100.000 văn bản:
python -X utf8 benchmarks\bench_tv1_100k.py --codec all --json-out benchmarks\results_tv1_100k.json



cd $env:USERPROFILE\Desktop\visearch
$enc = [System.Text.UTF8Encoding]::new($false)
$py = "$env:APPDATA\uv\python\cpython-3.14.3-windows-x86_64-none\python.exe"
New-Item -ItemType Directory -Force -Path docs, benchmarks | Out-Null

# 1) Tao bao cao thuc nghiem TV1 voi so lieu that tu benchmarks/results_member1.json
$reportMd = @'
# Báo cáo Thực nghiệm TV1 (`core_index` — ViSearch)

> Lưu ý: Các số liệu dưới đây được đo trực tiếp từ `benchmarks/benchmark_member1.py` (`benchmarks/results_member1.json`). Phần đo RAM trên corpus 100.000 văn bản (`data/corpus_100k.jsonl.gz`) **chưa chạy** do dữ liệu chưa có trên máy cục bộ và được đánh dấu `Chờ dữ liệu`.

## 1. Môi trường & trạng thái kiểm thử

| Thông số | Giá trị |
| --- | --- |
| Thời điểm đo (UTC) | `2026-12-22T16:37:05.127784+00:00` |
| Hệ điều hành | `Windows-11-10.0.22621-SP0` |
| CPU | `13th Gen Intel(R) Core(TM) i5-1334U` |
| RAM vật lý | `15.69 GB` |
| Python | `3.14.3` |
| Tham số benchmark | `seed=2026`, `repeats=10`, `docs=2000`, `doc_len=20`, `delta_threshold=500` |
| Unit test TV1 (`tests/test_member1.py`) | **11/11 pass** (`0.567s`) |
| Unit test adapter (`tests/test_tv1_adapter.py`) | **8/8 pass**, 1 skipped (`data/corpus_1k.jsonl` chưa có cục bộ, `0.873s`) |

Các API kết nối trực tiếp với WAND/BM25 đã hoàn thiện và pass toàn bộ test: `PostingIterator` dùng `NO_MORE_DOCS = 1 << 62` và `tf()`; `ViSearchIndex` hỗ trợ `doc_lengths` (`array('I')`, 4 byte/doc), `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()` và `get_upper_bound()` khớp công thức `vn_ranker/scoring.py`.

## 2. Tỉ lệ nén & tốc độ 3 codec (tập tổng hợp, $U = 131{,}072$)

Tất cả số bit/phần tử (`bpe`) đã tính kèm metadata, bảng skip và mẫu `select0`. So với mảng số nguyên thô `uint32` (`32.00 bpe`):

| Kịch bản ($n$) | Raw u32 | Bitset64 | Roaring | VByte | Elias-Fano | EF: thực tế / cận lý thuyết (bit) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` (131) | 32.00 bpe (524 B) | 1000.55 bpe (16,384 B) | 16.98 bpe (278 B, **1.88x**) | 16.06 bpe (263 B, **1.99x**) | **13.01 bpe** (213 B, **2.46x**) | 1,565 / 1,572 |
| `low_1pct` (1,311) | 32.00 bpe (5,244 B) | 99.98 bpe (16,384 B) | 16.10 bpe (2,638 B, **1.99x**) | 10.92 bpe (1,789 B, **2.93x**) | **9.35 bpe** (1,532 B, **3.42x**) | 11,223 / 11,799 |
| `mid_5pct` (6,554) | 32.00 bpe (26,216 B) | 20.00 bpe (16,384 B) | 16.02 bpe (13,124 B, **2.00x**) | 8.63 bpe (7,072 B, **3.71x**) | **6.88 bpe** (5,633 B, **4.65x**) | 40,962 / 45,878 |
| `dense_10pct` (13,107) | 32.00 bpe (52,428 B) | 10.00 bpe (16,384 B) | 10.01 bpe (16,400 B, **3.20x**) | 8.62 bpe (14,123 B, **3.71x**) | **5.88 bpe** (9,627 B, **5.44x**) | 68,812 / 78,642 |
| `very_dense_50pct` (65,536) | 32.00 bpe (262,144 B) | **2.00 bpe** (16,384 B, **16.00x**) | **2.00 bpe** (16,400 B, **16.00x**) | 8.62 bpe (70,591 B, **3.71x**) | 3.50 bpe (28,672 B, **9.14x**) | 196,608 / 196,608 |
| `clustered_mixed` (5,064) | 32.00 bpe (20,256 B) | 25.88 bpe (16,384 B) | 13.17 bpe (8,336 B, **2.43x**) | 8.66 bpe (5,479 B, **3.70x**) | **7.42 bpe** (4,700 B, **4.31x**) | 33,503 / 35,448 |

**Độ trễ giải mã & nhảy `skip_to` (ms, 200 truy vấn bỏ qua/kiểm tra phần tử):**

| Kịch bản | Decode Bitset | Decode Roaring | Decode VByte | Decode EF | Skip List+Gallop | Skip VByte | Skip EF | Contains Bitset | Contains Roaring |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` | 0.2354 | 0.0148 | 0.0741 | 0.3468 | 0.0987 | 0.1806 | 1.2251 | 0.0503 | 0.2395 |
| `low_1pct` | 0.6004 | 0.1160 | 0.6042 | 2.9283 | 0.2531 | 1.1487 | 2.8329 | 0.0651 | 0.3467 |
| `mid_5pct` | 2.0121 | 0.6358 | 2.4168 | 12.1672 | 0.3966 | 3.2021 | 2.9761 | 0.0584 | 0.4044 |
| `dense_10pct` | 3.6105 | 4.5075 | 4.2372 | 17.4282 | 0.3592 | 4.3962 | 2.9551 | 0.0552 | 0.0926 |
| `very_dense_50pct` | 14.6482 | 19.0855 | 20.0655 | 76.3786 | 0.5887 | 7.2457 | 3.1353 | 0.0613 | 0.1029 |
| `clustered_mixed` | 1.4935 | 1.7065 | 1.6684 | 7.9410 | 0.0803 | 0.3627 | 2.1869 | 0.0464 | 0.1361 |

Nhận xét:
- **Elias-Fano** đạt đúng/thấp hơn cận lý thuyết $n(\lceil\log_2(u/n)\rceil+2)$ trong mọi kịch bản và nén tốt nhất từ mật độ thưa đến 10%; riêng `skip_to` ổn định quanh `2.2–3.1 ms` ở mật độ vừa–dày (nhanh hơn `VByte` từ `mid_5pct` trở lên).
- **Roaring** vượt trội khi danh sách cực dày (tự chuyển bitmap container, xuống `2.00 bpe`) và giải mã nhanh nhất ở mật độ thưa–vừa.
- **VByte** cân bằng tốt giữa độ gọn (`8.62–16.06 bpe`) và tốc độ giải mã/cài đặt.

## 3. Tốc độ các phép toán tập hợp ($U = 200{,}000$)

| Kịch bản | `intersect_sorted` (ms) | `intersect_galloping` (ms) | Tăng tốc Galloping | `Bitset64 &` (ms) | `Roaring &` (ms) | `union_sorted` (ms) | `Bitset64 \|` (ms) | `Roaring \|` (ms) | `diff_sorted` (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `balanced_10k_10k` | 2.7695 | 3.5048 | 0.79x | 0.3779 | 2.7617 | 3.2949 | 0.7090 | 10.1071 | 3.3303 |
| `skew_1k_10k` | 1.5159 | 1.5939 | 0.95x | 0.3665 | 1.5338 | 2.1167 | 0.9458 | 2.0870 | 1.7331 |
| `skew_100_10k` | 1.3652 | 0.2036 | **6.71x** | 0.3219 | 1.3088 | 1.6698 | 0.7192 | 1.6726 | 1.5096 |
| `skew_50_50k` | 7.6774 | 0.1465 | **52.39x** | 0.3109 | **0.0198** | 10.0445 | 0.7204 | 0.2841 | 7.1302 |

Nhận xét: `intersect_galloping` chỉ có lợi khi hai danh sách lệch mạnh (từ ~1:100 trở lên, đạt tới **52.39x** ở 1:1000). Ở kịch bản cân bằng `10k vs 10k`, `Bitset64 &` nhanh nhất (`0.3779 ms`).

## 4. Hiệu năng toàn trình `ViSearchIndex` (2.000 văn bản mẫu)

Cấu hình: `docs=2000`, `doc_len=20`, `delta_threshold=500` (4 segment trước khi merge), xóa 10% (`active_docs=1800`, `total_active_tokens=36000`, `avg_doc_length=20.0`, `doc_lengths_bytes=8000 B`), từ điển `96` (có dấu) / `85` (không dấu), tổng posting `23,860` (có dấu) / `21,944` (không dấu). Truy vấn mẫu: từ phổ biến `"toán"` (`df=1786`), từ hiếm `"lý"` (`df=49`).

| Codec | Build (ms) | Tốc độ (docs/s) | Delete 10% (ms) | Merge (ms) | Save (ms) | Load (ms) | Disk (KB) | Posting có dấu (B / bpp) | Posting không dấu (B / bpp) | Tỉ trọng posting/disk | `freq` postings (ms) | `freq` skip100 (ms) | `rare` postings (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vbyte` | 137.10 | 14,587.4 | 2.35 | 83.29 | 63.76 | 138.99 | 1,075.32 | 25,860 B / 8.67 | 23,770 B / 8.67 | 4.51% | 3.4635 | 1.0394 | 0.1113 |
| `elias_fano` | 180.70 | 11,068.2 | 2.15 | 172.28 | 64.54 | 167.10 | **1,059.01** | **14,904 B / 5.00** | **13,671 B / 4.98** | **2.64%** | 3.9887 | 1.5057 | 0.2831 |
| `roaring` | **122.34** | **16,347.7** | 2.48 | **65.42** | 65.76 | 150.41 | 1,117.20 | 48,488 B / 16.26 | 44,568 B / 16.25 | 8.13% | **3.3295** | **0.4578** | **0.0783** |

Lưu ý kiến trúc:
- So với mảng `uint32` thô cho phần posting có dấu (`95,440 B`), `elias_fano` nén **6.40x**, `vbyte` nén **3.69x**, `roaring` nén **1.97x**.
- Mảng `doc_lengths` (`array('I')`) chỉ chiếm **8,000 B** cho 2.000 văn bản (ước tính ~**0.38 MB** cho 100.000 văn bản).
- Tổng dung lượng đĩa (`1,059–1,117 KB`) bị chi phối bởi bảng vị trí từ (`positions: dict[tuple[str, int], list[int]]`), trong khi posting chỉ chiếm `2.64%–8.13%`. Đây là điểm cần ưu tiên tối ưu nếu RAM tăng mạnh khi nạp 100.000 văn bản.

## 5. Đo RAM & độ trễ thực tế trên `data/corpus_100k.jsonl.gz` (Chờ dữ liệu)

Trạng thái hiện tại: `data/corpus_100k.jsonl.gz` chưa có trên máy cục bộ. Sau khi có file dữ liệu, chạy:

```powershell
# Chạy thử 5.000 văn bản trước để kiểm tra mức tiêu thụ RAM an toàn:
python -X utf8 benchmarks\bench_tv1_100k.py --codec all --limit 5000

# Sau đó chạy toàn bộ 100.000 văn bản:
python -X utf8 benchmarks\bench_tv1_100k.py --codec all --json-out benchmarks\results_tv1_100k.jsoncd $env:USERPROFILE\Desktop\visearch
New-Item -ItemType Directory -Force -Path docs | Out-Null
$reportMd = @'
# Báo cáo Thực nghiệm TV1 (`core_index` — ViSearch)

> Lưu ý: Các số liệu dưới đây được đo trực tiếp từ `benchmarks/benchmark_member1.py` (`benchmarks/results_member1.json`). Phần đo RAM trên corpus 100.000 văn bản (`data/corpus_100k.jsonl.gz`) **chưa chạy** do dữ liệu chưa có trên máy cục bộ và được đánh dấu `Chờ dữ liệu`.

## 1. Môi trường & trạng thái kiểm thử

| Thông số | Giá trị |
| --- | --- |
| Thời điểm đo (UTC) | `2026-12-22T16:37:05.127784+00:00` |
| Hệ điều hành | `Windows-11-10.0.22621-SP0` |
| CPU | `13th Gen Intel(R) Core(TM) i5-1334U` |
| RAM vật lý | `15.69 GB` |
| Python | `3.14.3` |
| Tham số benchmark | `seed=2026`, `repeats=10`, `docs=2000`, `doc_len=20`, `delta_threshold=500` |
| Unit test TV1 (`tests/test_member1.py`) | **11/11 pass** (`0.567s`) |
| Unit test adapter (`tests/test_tv1_adapter.py`) | **8/8 pass**, 1 skipped (`data/corpus_1k.jsonl` chưa có cục bộ, `0.873s`) |

Các API kết nối trực tiếp với WAND/BM25 đã hoàn thiện và pass toàn bộ test: `PostingIterator` dùng `NO_MORE_DOCS = 1 << 62` và `tf()`; `ViSearchIndex` hỗ trợ `doc_lengths` (`array('I')`, 4 byte/doc), `get_doc_length()`, `get_avg_doc_length()`, `get_num_docs()` và `get_upper_bound()` khớp công thức `vn_ranker/scoring.py`.

## 2. Tỉ lệ nén & tốc độ 3 codec (tập tổng hợp, $U = 131{,}072$)

Tất cả số bit/phần tử (`bpe`) đã tính kèm metadata, bảng skip và mẫu `select0`. So với mảng số nguyên thô `uint32` (`32.00 bpe`):

| Kịch bản ($n$) | Raw u32 | Bitset64 | Roaring | VByte | Elias-Fano | EF: thực tế / cận lý thuyết (bit) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` (131) | 32.00 bpe (524 B) | 1000.55 bpe (16,384 B) | 16.98 bpe (278 B, **1.88x**) | 16.06 bpe (263 B, **1.99x**) | **13.01 bpe** (213 B, **2.46x**) | 1,565 / 1,572 |
| `low_1pct` (1,311) | 32.00 bpe (5,244 B) | 99.98 bpe (16,384 B) | 16.10 bpe (2,638 B, **1.99x**) | 10.92 bpe (1,789 B, **2.93x**) | **9.35 bpe** (1,532 B, **3.42x**) | 11,223 / 11,799 |
| `mid_5pct` (6,554) | 32.00 bpe (26,216 B) | 20.00 bpe (16,384 B) | 16.02 bpe (13,124 B, **2.00x**) | 8.63 bpe (7,072 B, **3.71x**) | **6.88 bpe** (5,633 B, **4.65x**) | 40,962 / 45,878 |
| `dense_10pct` (13,107) | 32.00 bpe (52,428 B) | 10.00 bpe (16,384 B) | 10.01 bpe (16,400 B, **3.20x**) | 8.62 bpe (14,123 B, **3.71x**) | **5.88 bpe** (9,627 B, **5.45x**) | 68,812 / 78,642 |
| `very_dense_50pct` (65,536) | 32.00 bpe (262,144 B) | **2.00 bpe** (16,384 B, **16.00x**) | **2.00 bpe** (16,400 B, **15.98x**) | 8.62 bpe (70,591 B, **3.71x**) | 3.50 bpe (28,672 B, **9.14x**) | 196,608 / 196,608 |
| `clustered_mixed` (5,064) | 32.00 bpe (20,256 B) | 25.88 bpe (16,384 B) | 13.17 bpe (8,336 B, **2.43x**) | 8.66 bpe (5,479 B, **3.70x**) | **7.42 bpe** (4,700 B, **4.31x**) | 33,503 / 35,448 |

**Độ trễ giải mã & nhảy `skip_to` (ms, 200 truy vấn bỏ qua/kiểm tra phần tử):**

| Kịch bản | Decode Bitset | Decode Roaring | Decode VByte | Decode EF | Skip List+Gallop | Skip VByte | Skip EF | Contains Bitset | Contains Roaring |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse_0.1pct` | 0.2354 | 0.0148 | 0.0741 | 0.3468 | 0.0987 | 0.1806 | 1.2251 | 0.0503 | 0.2395 |
| `low_1pct` | 0.6004 | 0.1160 | 0.6042 | 2.9283 | 0.2531 | 1.1487 | 2.8329 | 0.0651 | 0.3467 |
| `mid_5pct` | 2.0121 | 0.6358 | 2.4168 | 12.1672 | 0.3966 | 3.2021 | 2.9761 | 0.0584 | 0.4044 |
| `dense_10pct` | 3.6105 | 4.5075 | 4.2372 | 17.4282 | 0.3592 | 4.3962 | 2.9551 | 0.0552 | 0.0926 |
| `very_dense_50pct` | 14.6482 | 19.0855 | 20.0655 | 76.3786 | 0.5887 | 7.2457 | 3.1353 | 0.0613 | 0.1029 |
| `clustered_mixed` | 1.4935 | 1.7065 | 1.6684 | 7.9410 | 0.0803 | 0.3627 | 2.1869 | 0.0464 | 0.1361 |

Nhận xét:
- **Elias-Fano** đạt đúng/thấp hơn cận lý thuyết $n(\lceil\log_2(u/n)\rceil+2)$ trong mọi kịch bản và nén tốt nhất từ mật độ thưa đến 10%; riêng `skip_to` ổn định quanh `2.2–3.1 ms` ở mật độ vừa–dày (nhanh hơn `VByte` từ `mid_5pct` trở lên).
- **Roaring** vượt trội khi danh sách cực dày (tự chuyển bitmap container, xuống `2.00 bpe`) và giải mã nhanh nhất ở mật độ thưa–vừa.
- **VByte** cân bằng tốt giữa độ gọn (`8.62–16.06 bpe`) và tốc độ giải mã/cài đặt.

## 3. Tốc độ các phép toán tập hợp ($U = 200{,}000$)

| Kịch bản | `intersect_sorted` (ms) | `intersect_galloping` (ms) | Tăng tốc Galloping | `Bitset64 &` (ms) | `Roaring &` (ms) | `union_sorted` (ms) | `Bitset64 \|` (ms) | `Roaring \|` (ms) | `diff_sorted` (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `balanced_10k_10k` | 2.7695 | 3.5048 | 0.79x | 0.3779 | 2.7617 | 3.2949 | 0.7090 | 10.1071 | 3.3303 |
| `skew_1k_10k` | 1.5159 | 1.5939 | 0.95x | 0.3665 | 1.5338 | 2.1167 | 0.9458 | 2.0870 | 1.7331 |
| `skew_100_10k` | 1.3652 | 0.2036 | **6.71x** | 0.3219 | 1.3088 | 1.6698 | 0.7192 | 1.6726 | 1.5096 |
| `skew_50_50k` | 7.6774 | 0.1465 | **52.39x** | 0.3109 | **0.0198** | 10.0445 | 0.7204 | 0.2841 | 7.1302 |

Nhận xét: `intersect_galloping` chỉ có lợi khi hai danh sách lệch mạnh (từ ~1:100 trở lên, đạt tới **52.39x** ở 1:1000). Ở kịch bản cân bằng `10k vs 10k`, `Bitset64 &` nhanh nhất (`0.3779 ms`).

## 4. Hiệu năng toàn trình `ViSearchIndex` (2.000 văn bản mẫu)

Cấu hình: `docs=2000`, `doc_len=20`, `delta_threshold=500` (4 segment trước khi merge), xóa 10% (`active_docs=1800`, `total_active_tokens=36000`, `avg_doc_length=20.0`, `doc_lengths_bytes=8000 B`), từ điển `96` (có dấu) / `85` (không dấu), tổng posting `23,860` (có dấu) / `21,944` (không dấu). Truy vấn mẫu: từ phổ biến `"toán"` (`df=1786`), từ hiếm `"lý"` (`df=49`).

| Codec | Build (ms) | Tốc độ (docs/s) | Delete 10% (ms) | Merge (ms) | Save (ms) | Load (ms) | Disk (KB) | Posting có dấu (B / bpp) | Posting không dấu (B / bpp) | Tỉ trọng posting/disk | `freq` postings (ms) | `freq` skip100 (ms) | `rare` postings (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vbyte` | 137.10 | 14,587.4 | 2.35 | 83.29 | 63.76 | 138.99 | 1,075.32 | 25,860 B / 8.67 | 23,770 B / 8.67 | 4.51% | 3.4635 | 1.0394 | 0.1113 |
| `elias_fano` | 180.70 | 11,068.2 | 2.15 | 172.28 | 64.54 | 167.10 | **1,059.01** | **14,904 B / 5.00** | **13,671 B / 4.98** | **2.64%** | 3.9887 | 1.5057 | 0.2831 |
| `roaring` | **122.34** | **16,347.7** | 2.48 | **65.42** | 65.76 | 150.41 | 1,117.20 | 48,488 B / 16.26 | 44,568 B / 16.25 | 8.13% | **3.3295** | **0.4578** | **0.0783** |

Lưu ý kiến trúc:
- So với mảng `uint32` thô cho phần posting có dấu (`95,440 B`), `elias_fano` nén **6.40x**, `vbyte` nén **3.69x**, `roaring` nén **1.97x**.
- Mảng `doc_lengths` (`array('I')`) chỉ chiếm **8,000 B** cho 2.000 văn bản (ước tính ~**0.38 MB** cho 100.000 văn bản).
- Tổng dung lượng đĩa (`1,059–1,117 KB`) bị chi phối bởi bảng vị trí từ (`positions: dict[tuple[str, int], list[int]]`), trong khi posting chỉ chiếm `2.64%–8.13%`. Đây là điểm cần ưu tiên tối ưu nếu RAM tăng mạnh khi nạp 100.000 văn bản.

## 5. Đo RAM & độ trễ thực tế trên `data/corpus_100k.jsonl.gz` (Chờ dữ liệu)

Trạng thái hiện tại: `data/corpus_100k.jsonl.gz` chưa có trên máy cục bộ. Sau khi có file dữ liệu, chạy lần lượt:

    # Chạy thử 5.000 văn bản trước để kiểm tra mức tiêu thụ RAM an toàn:
    python -X utf8 benchmarks\bench_tv1_100k.py --codec all --limit 5000

    # Sau đó chạy toàn bộ 100.000 văn bản:
    python -X utf8 benchmarks\bench_tv1_100k.py --codec all --json-out benchmarks\results_tv1_100k.json

| Codec | Số doc | Build (s) | RSS trước (MB) | RSS sau (MB) | RSS đỉnh (MB) | Heap đỉnh tracemalloc (MB) | Disk (MB) | `bpp` có dấu | Postings p50/p95 (ms) | `get_upper_bound` p50/p95 (ms) | `skip_to` p50/p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vbyte` | Chờ dữ liệu | - | - | - | - | - | - | - | - | - | - |
| `elias_fano` | Chờ dữ liệu | - | - | - | - | - | - | - | - | - | - |
| `roaring` | Chờ dữ liệu | - | - | - | - | - | - | - | - | - | - |