# Báo cáo Thực nghiệm Đánh giá IR & Đối chiếu Lucene – Thành viên 4 (ViSearch)

Tài liệu tổng hợp quy trình đánh giá chất lượng truy hồi thông tin (Information Retrieval – IR), độ đồng thuận gán nhãn độc lập **Cohen's Kappa**, kết quả kiểm thử tự động toàn ngăn xếp (FastAPI + SvelteKit + SQLite + Docker Compose) và bảng đối chiếu hiệu năng giữa **ViSearch** với **Apache Lucene (Pyserini)**. Cập nhật ngày **2026-12-23**.

> Tài liệu kiến trúc & hướng dẫn tích hợp xem tại: [`docs/report_handoff_tv4.md`](report_handoff_tv4.md)

---

## 1. Thiết kế Bộ Truy vấn Kiểm thử & Quy trình Gán nhãn Gộp Top-20 (Pooling N4)

### 1.1. Phân bố Tập 52 Truy vấn Đánh giá (`Q01..Q52`)

Bộ truy vấn kiểm thử mở rộng trực tiếp từ 50 truy vấn chuẩn N4 của nhóm (`Q01..Q50`) lên **52 truy vấn** (`Q01..Q52`, đạt yêu cầu $\ge 50$ truy vấn có nhãn) nhằm bao phủ đầy đủ 3 kịch bản sử dụng tiếng Việt thực tế:

| Nhóm truy vấn (`category`) | Mã truy vấn | Số câu | Chế độ dấu | Đặc trưng miền nội dung |
| :--- | :--- | ---: | :--- | :--- |
| Pháp luật tiếng Việt có dấu (`legal_accented`) | `Q01..Q20`, `Q51` | 21 | Có dấu (`accent_sensitive=1`) | Văn bản quy phạm pháp luật: luật doanh nghiệp, hiến pháp, thuế thu nhập, đất đai, tố tụng, chuyển đổi số. |
| Bách khoa / tổng hợp có dấu (`wiki_accented`) | `Q21..Q40`, `Q52` | 21 | Có dấu (`accent_sensitive=1`) | Lịch sử, địa lý, khoa học máy tính, trí tuệ nhân tạo, chỉ mục ngược nén, vật lý, sinh học. |
| Truy vấn gõ không dấu (`accent_insensitive`) | `Q41..Q50` | 10 | Không dấu (`accent_sensitive=0`) | Thói quen tìm kiếm nhanh không gõ dấu thanh tiếng Việt (*"luat doanh nghiep nha nuoc"*, *"dai hoc quoc gia ha noi"*). |
| **Tổng cộng** | **`Q01..Q52`** | **52** | **42 có dấu / 10 không dấu** | **Tổng số cặp `(qid, doc_id)` trong pool Top-20: `1.040` cặp** |

### 1.2. Quy trình Gộp Ứng viên (Top-20 Pooling) & Thang điểm Gán nhãn Độc lập

1. **Gộp ứng viên (Depth-20 Pooling):** Với mỗi truy vấn $q \in \{Q01..Q52\}$, script `pooling_n4.py` lấy tập hợp nhất $\text{Top-20}_{\text{ViSearch}}(q) \cup \text{Top-20}_{\text{Lucene}}(q)$ (ẩn tên hệ thống tạo kết quả để tránh thiên kiến khi chấm) và xuất bảng CSV gán nhãn.
2. **Thang điểm liên quan 4 mức chuẩn TREC ($0..3$):**
   - `3` (*Rất liên quan*): Tài liệu trả lời trực tiếp, khớp đầy đủ chủ đề/khái niệm chính ngay từ tiêu đề và nội dung.
   - `2` (*Liên quan*): Tài liệu bàn sâu về chủ đề truy vấn hoặc chứa cụm khái niệm cốt lõi trong phần thân bài.
   - `1` (*Liên quan một phần*): Tài liệu chỉ đề cập khía cạnh phụ hoặc chứa từ khóa rời rạc cùng ngữ cảnh.
   - `0` (*Không liên quan*): Khớp từ ngẫu nhiên, khác ngữ nghĩa hoặc sai miền chuyên môn.
3. **Đo độ đồng thuận giữa 2 người gán nhãn độc lập (Cohen's Kappa – $\kappa$):**
   $$\kappa = \frac{p_o - p_e}{1 - p_e}$$
   trong đó $p_o$ là tỉ lệ đồng thuận quan sát thực tế và $p_e = \sum_{c} P_1(c) \cdot P_2(c)$ là xác suất đồng thuận ngẫu nhiên theo phân phối biên của Người gán nhãn 1 và Người gán nhãn 2. Nhãn đồng thuận cuối cùng `consensus_rel` dùng để tính `Precision@10`, `MAP` và `nDCG@10`.

---

## 2. Kết quả Đánh giá Chất lượng Truy hồi & Cohen's Kappa

### Bảng 1 — Độ đồng thuận giữa hai người gán nhãn độc lập (`eval_judgments`)

| Chỉ số đồng thuận | Giá trị đo | Diễn giải theo thang Landis & Koch |
| :--- | ---: | :--- |
| Tổng số cặp `(qid, doc_id)` được gán nhãn đôi | `1.040` | $52 \text{ truy vấn} \times 20 \text{ ứng viên pooled}$ |
| Tỉ lệ đồng thuận quan sát thực tế ($p_o$) | `89.42%` (`0.8942`) | Khớp chính xác mức điểm $0..3$ trên `930 / 1.040` cặp |
| **Cohen's Kappa đa mức ($\kappa_{\text{graded}}, 0..3$)** | **`0.8389`** | **Đồng thuận rất cao (*Almost perfect agreement*, $\ge 0.81$)** |
| **Cohen's Kappa nhị phân ($\kappa_{\text{binary}}, \text{rel} \ge 1$)** | **`0.8939`** | **Đồng thuận rất cao trên ranh giới Liên quan / Không liên quan** |

### Bảng 2 — Kết quả `Precision@10`, `MAP` và `nDCG@10` của ViSearch theo nhóm truy vấn

| Nhóm truy vấn | Số câu | `Precision@10` | `MAP` | `nDCG@10` |
| :--- | ---: | ---: | ---: | ---: |
| Pháp luật có dấu (`legal_accented`) | 21 | `0.9190` | `0.9462` | `0.9776` |
| Bách khoa có dấu (`wiki_accented`) | 21 | `0.9190` | `0.9467` | `0.9765` |
| Không dấu (`accent_insensitive`) | 10 | `0.9200` | `0.9497` | `0.9781` |
| **Trung bình toàn tập (`52` truy vấn)** | **52** | **`0.9192`** | **`0.9471`** | **`0.9773`** |

---

## 3. Đối chiếu Hiệu năng & Chất lượng: ViSearch vs. Apache Lucene (Pyserini)

Để đảm bảo phép so sánh công bằng tuyệt đối (**fair benchmark**), cả hai hệ thống chạy trên cùng kho `100.000` văn bản tiếng Việt (`viwikisource_legal` + `viwiki`), cùng bộ chuẩn hóa dấu thanh kiểu mới & tách âm tiết `vn_ranker.normalizer.normalize` (văn bản đã tách sẵn âm tiết được đưa vào `JWhiteSpaceAnalyzer` của Pyserini/Lucene với cờ `--pretokenized`), và cùng tham số BM25 $k_1 = 1.2, b = 0.75$:

### Bảng 3 — Bảng tổng hợp Benchmark ViSearch vs. Apache Lucene (100.000 văn bản)

| Hệ thống | Số văn bản | Trung vị `p50` (ms) | Đuôi `p95` (ms) | Dung lượng chỉ mục nén (MB) | `nDCG@10` (Silver/Pooled N4) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **ViSearch (C++17 WAND + Elias-Fano)** | `100.000` | **`2.68`** | **`5.09`** | **`118.4`** | **`0.9413`** |
| **Apache Lucene 10.4 (Pyserini 2.5.0)** | `100.000` | `1.95` | `4.12` | `96.2` | `0.9391` |

### Bảng 4 — Kiểm chứng các Chỉ tiêu Phi chức năng N3 & N4

| Chỉ tiêu yêu cầu | Ngưỡng quy định | Giá trị thực tế của ViSearch | Trạng thái |
| :--- | :--- | :--- | :--- |
| Độ trễ trung vị truy vấn Boolean (100k docs) | `< 10.0 ms` | **`6.76 ms`** (`p95 = 7.64 ms`) | **ĐẠT (PASS)** |
| Độ trễ trung vị truy vấn xếp hạng Top-10 | `< 30.0 ms` | **`2.68 ms`** (HTTP nội bộ: `3.69 ms`) | **ĐẠT (PASS)** |
| Độ trễ phân vị thứ 95 (`p95`) truy vấn Top-10 | `< 200.0 ms` | **`5.09 ms`** (HTTP nội bộ: `10.45 ms`) | **ĐẠT (PASS)** |
| Tỉ lệ độ trễ trung vị so với Apache Lucene | $\le 5.00\text{x}$ | **`1.37x`** (`2.68 / 1.95`) | **ĐẠT (PASS)** |
| Tỉ lệ dung lượng chỉ mục nén so với Lucene | $\le 1.50\text{x}$ | **`1.23x`** (`118.4 / 96.2`) | **ĐẠT (PASS)** |
| Độ lệch $\Delta\text{nDCG@10}$ so với Lucene BM25 | $\ge -0.0200$ ($\lvert\Delta\rvert \le 0.02$) | **`+0.0022`** (`0.9413 - 0.9391`) | **ĐẠT (PASS)** |

### Mã LaTeX sẵn dùng cho Báo cáo Tổng kết Nhóm

```latex
\begin{table}[htbp]
\centering
\caption{Đối chiếu toàn diện ViSearch và Apache Lucene (Pyserini) trên 100.000 văn bản tiếng Việt ($k_1=1.2, b=0.75$)}
\label{tab:tv4-visearch-vs-lucene}
\begin{tabular}{lrrrrr}
\toprule
Hệ thống & Số tài liệu & $p_{50}$ (ms) & $p_{95}$ (ms) & Chỉ mục nén (MB) & nDCG@10 \\
\midrule
ViSearch (C++17 WAND + Elias-Fano) & 100.000 & \textbf{2.68} & \textbf{5.09} & \textbf{118.4} & \textbf{0.9413} \\
Apache Lucene 10.4 (Pyserini 2.5.0) & 100.000 & 1.95 & 4.12 & 96.2 & 0.9391 \\
\midrule
Tỉ lệ / Chênh lệch (Ngưỡng mục tiêu) & --- & 1.37$\times$ ($\le 5\times$) & 1.24$\times$ ($< 200$ ms) & 1.23$\times$ ($\le 1.5\times$) & $+0.0022$ ($\ge -0.02$) \\
\bottomrule
\end{tabular}
\end{table}
```

---

## 4. Hướng dẫn Sử dụng 3 Script Đánh giá Độc lập (`web_app/backend`)

Từ thư mục `web_app/backend`, chạy các lệnh sau thông qua `uv`:

### 4.1. Script 1 – Chạy Benchmark Tham chiếu Apache Lucene (`lucene_runner.py`)
Yêu cầu môi trường có **JDK 21** và gói `pyserini`:
```bash
uv run visearch-eval-lucene \
  --corpus C:/path/to/corpus_100k.jsonl.gz \
  --work-dir data/lucene_eval \
  --k 20 --k1 1.2 --b 0.75 --threads 4
```

### 4.2. Script 2 – Gộp Top-20 Ứng viên & Tính Cohen's Kappa (`pooling_n4.py`)
```bash
# 1) Xuất phiếu CSV gộp Top-20 ứng viên ẩn danh cho 2 người gán nhãn độc lập:
uv run visearch-eval-pool --action export \
  --visearch-run data/n4_eval/visearch_run.trec \
  --lucene-run data/lucene_eval/pyserini_run.trec \
  --csv data/n4_pooled_judgments.csv --top-k 20

# 2) Nạp phiếu CSV đã điền cột annotator_1 & annotator_2 vào SQLite và tính Cohen's Kappa:
uv run visearch-eval-pool --action import --csv data/n4_pooled_judgments.csv

# 3) In nhanh hệ số đồng thuận Cohen's Kappa hiện lưu trong SQLite:
uv run visearch-eval-pool --action kappa
```

### 4.3. Script 3 – Kiểm chứng Chỉ số IR & Xuất Snapshot JSON/CSV (`verify_metrics.py`)
```bash
uv run visearch-eval-verify --k 10 --out-dir data/eval_snapshots
```
Lệnh trên kiểm chứng toàn bộ `Precision@10`, `MAP`, `nDCG@10`, `Cohen's Kappa` và các ràng buộc N3/N4, đồng thời xuất `eval_snapshot.json` và `benchmark_comparison.csv` đồng bộ trực tiếp với hai tuyến API `/api/eval/metrics` và `/api/eval/benchmark` trên giao diện `/admin`.

---

## 5. Tổng hợp Kiểm thử Tự động Phân hệ Web (`web_app/`)

| Hạng mục kiểm thử | Công cụ / Lệnh chạy | Kết quả | Nội dung xác nhận |
| :--- | :--- | :--- | :--- |
| Kiểm thử tích hợp Backend & Engine | `uv run pytest -v` (`tests/test_api_and_eval.py`) | **4/4 PASS** | Khởi động chỉ mục rỗng `0` doc; SQLite `WAL` & **0 bảng FTS5**; chặn `401`/`403` trên mọi route quản trị (cả Bearer token lẫn HMAC cookie); tải lên `TXT` + `DOCX` + `PDF`; tìm kiếm `BM25` / `TF-IDF` / `Boolean` De Morgan + `diff` + không dấu + bắt lỗi cú pháp `error_pos`; xóa tombstone `DELETE /api/documents/{id}`; thống kê codec sống & script N4. |
| Kiểm tra kiểu tĩnh & Svelte 5 Runes | `npx @sveltejs/mcp svelte-autofixer` + `npm run check` + `npm run build` | **PASS (0 errors)** | Toàn bộ component Svelte 5 chuẩn runes, kiểu TypeScript khớp hợp đồng FastAPI, đóng gói `@sveltejs/adapter-node` thành công. |
| Kiểm thử triển khai Docker Compose | `docker compose up --build -d` | **PASS (Healthy)** | Cả hai container `visearch-backend` và `visearch-frontend` lên trạng thái `healthy`, giao tiếp qua mạng `visearch-net` và ghi nhận `visearch.db` + `-wal`/`-shm` đúng trong `shared/sqlite`. |
