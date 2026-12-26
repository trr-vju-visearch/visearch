# Báo cáo Tổng hợp & Hướng dẫn Tích hợp Thành viên 4 (ViSearch Web Application)

Tài liệu đặc tả kiến trúc, hợp đồng giao tiếp và hướng dẫn vận hành phân hệ ứng dụng Web Full-Stack (`web_app/`) dành cho **Đề tài 04 – ViSearch (Máy tìm kiếm văn bản tiếng Việt với Chỉ mục Ngược nén)**. Cập nhật ngày **2026-12-24**.

> Tài liệu kỹ thuật kèm theo:
> - Số liệu đánh giá IR, hệ số đồng thuận Cohen's Kappa & đối chiếu Lucene (Pyserini): [`docs/report_tv4_experiments.md`](report_tv4_experiments.md)
> - Bộ tài liệu minh họa kiểm thử giao diện (`seed_demo.py`): [`docs/report_tv4_demo_data.md`](report_tv4_demo_data.md)

---

## 1. Tổng hợp sản phẩm hoàn thiện của Thành viên 4

| Hạng mục | Thư mục / Tệp chính | Trạng thái & Đặc điểm kỹ thuật |
| :--- | :--- | :--- |
| **Frontend UI (F2 UI, F6 UI)** | `web_app/frontend/src/routes/`, `src/lib/i18n/`, `src/lib/theme/` | **Xong.** SvelteKit 3 + Svelte 5 Runes (`$state`, `$state.raw`, `$derived`) + `shadcn-svelte` + Tailwind CSS v4. Gồm đủ 3 màn hình (`/`, `/query-tree`, `/admin`), giao diện **tương thích thiết bị di động (Mobile-Responsive `360px+` với menu ngăn kéo di động, danh sách thẻ tài liệu trên điện thoại, chế độ cây AST đơn khung mặc định `< 768px` và chống tràn ngang `overflow-x: clip`)**, hỗ trợ chuyển đổi song ngữ **Tiếng Việt / Tiếng Anh (`VI` / `EN`)** và giao diện **Sáng / Tối (Dark Mode)** chống nháy SSR (đồng bộ trực tiếp với canvas Svelte Flow). |
| **Trực quan hóa AST (Svelte Flow)** | `web_app/frontend/src/lib/components/query-tree/` | **Xong.** Xây dựng trên `@xyflow/svelte` v2, bố cục cây phân cấp tự động từ JSON `ast_raw` và `ast_optimized`, hỗ trợ chế độ xem **Song song (Side-by-side)**, **Trước tối ưu (Before)** và **Sau tối ưu (After)** minh họa đẩy `NOT` theo De Morgan về NNF, phép hiệu `A \ B` và sắp xếp giao theo `df` tăng dần. |
| **Xác thực GitHub Org Owner** | `web_app/frontend/src/lib/server/auth.ts`, `hooks.server.ts`, `web_app/backend/src/backend/auth.py` | **Xong.** BetterAuth + GitHub OAuth (`read:org` scope) kiểm tra tư cách **Owner (`role == "admin"`, `state == "active"`)** của tổ chức **`trr-vju-visearch`** *ngay trong callback OAuth trước khi lưu user/session hay phát hành cookie*. Người dùng không phải owner không bao giờ nhận token lưu trữ và được chuyển hướng tới `/unauthorized`. Backend FastAPI xác thực kép qua chữ ký HMAC-SHA256 và bảng `session` + `user` trong SQLite. |
| **Chống tấn công XSS (`<mark>`)** | `web_app/frontend/src/lib/utils/sanitize.ts` | **Xong.** Bộ lọc danh sách trắng nghiêm ngặt (`sanitizeSnippetHtml`) loại bỏ toàn bộ thẻ và thuộc tính HTML ngoại trừ cặp `<mark>` / `</mark>` nguyên bản trước khi kết xuất bằng `{@html ...}` (phòng thủ kép cùng bộ tạo trích đoạn của TV3). |
| **Backend API & Thin Adapters (R1, R2, R6)** | `web_app/backend/src/backend/` | **Xong.** FastAPI đóng vai trò tầng dịch vụ trung gian tách biệt hoàn toàn với lõi tìm kiếm (`core_index`, `query_engine`, `vn_ranker`, `shared`) và đã kiểm chứng tích hợp in-process TV1+TV2+TV3+TV4 (`tests/test_integration_tv1_tv2_tv3.py` **5/5 PASS**). Trang bị `GET /api/health` gọn nhẹ (`get_health_counts()`), bộ nhớ đệm `live_codecs` tự động làm mới khi thêm/xóa tài liệu, dựng lười `BKTree` chỉ khi truy vấn chứa từ OOV (`df == 0`) kèm `bktree_min_df` co giãn theo quy mô kho, và gộp nén phân đoạn định kỳ (`compact=True` khi vượt ngưỡng `COMPACT_SEGMENT_THRESHOLD = 16` hoặc tỉ lệ tombstone cao). |
| **Lưu trữ SQLite (Không FTS5)** | `web_app/backend/src/backend/db.py` | **Xong.** SQLite chế độ `WAL` (`busy_timeout = 5000`), kiểm tra tự động đảm bảo **0 bảng FTS3/FTS4/FTS5** (`assert_no_fts`). Chỉ lưu metadata tài liệu (`documents`), nhật ký độ trễ truy vấn (`query_logs`), phiên xác thực BetterAuth và dữ liệu đánh giá IR (`eval_queries`, `eval_judgments`, `eval_runs`). |
| **Pipeline Đánh giá IR & Lucene (N3, N4)** | `web_app/backend/src/backend/eval/`, `scripts/`, `tests/` | **Xong.** Tính toán trực tiếp `Precision@k`, `MAP`, `nDCG@k` và hệ số **Cohen's Kappa** ($\kappa$) trên 52 truy vấn kiểm thử; toàn bộ 3 script CLI (`visearch-eval-lucene`, `visearch-eval-pool`, `visearch-eval-verify`), script nạp dữ liệu demo (`seed_demo.py`) và bộ kiểm thử `tests/test_api_and_eval.py` đều được quản lý trong Git. Phân tách minh bạch nguồn gốc dữ liệu (`data_origin` / `metric_provenance`) giữa bộ nhãn seed kiểm chứng pipeline và dữ liệu gán nhãn/đo thực tế 100k văn bản. |
| **Đóng gói Docker Compose (R4, R7)** | `web_app/docker-compose.yml`, `frontend/Dockerfile`, `backend/Dockerfile` | **Xong.** Khởi chạy toàn bộ hệ thống bằng 1 lệnh `docker compose up --build` trên mạng nội bộ `visearch-net`. Bind mount SQLite vào thư mục con chuyên biệt `shared/sqlite:/app/data` để bảo toàn các tệp đồng hành `-wal`, `-shm`. |

---

## 2. Kiến trúc Phân hệ & Ranh giới Dịch vụ

Hệ thống tuân thủ nguyên tắc tách biệt nghiêm ngặt 3 tầng:

1. **Tầng Giao diện & Phiên người dùng (`web_app/frontend` – SvelteKit 3, cổng `3000`):**
   - Chỉ gọi REST API tới FastAPI và hiển thị kết quả (trích đoạn `<mark>` đã qua kiểm duyệt XSS, cây JSON AST, biểu đồ phân phối độ trễ `p50`/`p95`, bảng nén chỉ mục và bảng đối chiếu Lucene).
   - Tuyệt đối không cài đặt thuật toán phân tích cú pháp, lập chỉ mục hay xếp hạng trên trình duyệt.
   - Tuyến proxy phía server (`src/routes/api/[...path]/+server.ts`) chuyển tiếp yêu cầu từ trình duyệt sang FastAPI (`http://backend:8000` trong mạng Docker) kèm `Authorization: Bearer <session.token>`, giúp cookie `better-auth.session_token` luôn giữ cờ `httpOnly: true` chống đánh cắp qua JavaScript.

2. **Tầng Dịch vụ Trung gian & Lưu trữ Metadata (`web_app/backend` – FastAPI, cổng `8000`):**
   - Đảm nhiệm kiểm tra đầu vào, bảo vệ quyền `owner` phía server, đo thời gian thực thi từng chặng bằng `time.perf_counter()` (`parse_ms`, `core_ms`, `snippet_ms`, `total_ms`), ghi nhật ký SQLite và tổng hợp chỉ số đánh giá IR.
   - Tích hợp trực tiếp **in-process** các module `core_index`, `query_engine`, `vn_ranker` thông qua `ExternalEngineRuntime` (thư mục gốc engine được gắn kết ở chế độ **chỉ đọc (`:ro`)** tại `/opt/visearch-engine` và tự động nhận diện qua `VISEARCH_ENGINE_PATH`), không sao chép hay viết lại bất kỳ thuật toán nào của TV1, TV2, TV3. Trong khi đó, dịch vụ HTTP nội bộ độc lập của TV3 (`python -m vn_ranker.service`, cổng `127.0.0.1:8001`) vẫn hoạt động song song cho các kịch bản nạp trực tiếp `index_100k.pkl` / `corpus_100k.jsonl.gz` độc lập.

3. **Tầng Lõi Tìm kiếm (`visearch-dev` – TV1, TV2, TV3):**
   - **TV1 (`core_index`):** `ViSearchIndex`, nén `EliasFanoList` / `VByteList` / `SimpleRoaringBitmap`, chèn phân đoạn delta tăng dần (`add_document`) và đánh dấu xóa qua bitset `Bitset64` (`delete_document`).
   - **TV2 (`query_engine`):** `parse_boolean_query`, tối ưu T3 `optimize_ast` (De Morgan NNF + làm phẳng + sắp xếp `df` tăng dần + phép hiệu `diff`), và mở rộng từ gõ sai qua `BKTree` (`BooleanQueryService`).
   - **TV3 (`vn_ranker`):** Bộ đọc tệp đa định dạng `read_document` (`.pdf`, `.docx`, `.txt`), chuẩn hóa dấu thanh kiểu mới `normalize`, cầu nối `TV1RankedAdapter`, chấm điểm top-$k$ `hybrid_search` (WAND BM25 / TF-IDF) và sinh trích đoạn `generate_snippet`.

---

## 3. Phân hệ Frontend (`web_app/frontend`)

### 3.1. Cấu hình Biến môi trường (`frontend/.env.example`)

| Biến môi trường | Giá trị mẫu (Docker Compose) | Ý nghĩa |
| :--- | :--- | :--- |
| `DATABASE_URL` | `/app/data/visearch.db` | Đường dẫn tệp SQLite dùng chung trong thư mục bind mount `shared/sqlite`. |
| `ORIGIN` | `http://localhost:3000` | Địa chỉ gốc công khai của ứng dụng SvelteKit (dùng cho callback OAuth). |
| `FASTAPI_URL` | `http://backend:8000` | Địa chỉ nội bộ của dịch vụ FastAPI trên mạng `visearch-net`. |
| `BETTER_AUTH_SECRET` | *(chuỗi ngẫu nhiên $\ge 32$ ký tự)* | Khóa bí mật ký HMAC-SHA256 cho cookie phiên BetterAuth (dùng chung với Backend). |
| `GITHUB_CLIENT_ID` | *(GitHub OAuth App Client ID)* | Định danh ứng dụng GitHub OAuth (Callback URL: `http://localhost:3000/api/auth/callback/github`). |
| `GITHUB_CLIENT_SECRET` | *(GitHub OAuth App Secret)* | Khóa bí mật ứng dụng GitHub OAuth. |
| `GITHUB_ORG_NAME` | `trr-vju-visearch` | Tên tổ chức GitHub bắt buộc người đăng nhập phải giữ vai trò **Owner (`admin`)**. |
| `PROTOCOL_HEADER` / `HOST_HEADER` / `ALLOWED_HOSTS` | `x-forwarded-proto` / `x-forwarded-host` / `localhost:*,127.0.0.1:*,[::1]:*,*.trycloudflare.com,*.*` | Trình khởi chạy sản xuất `frontend/server.mjs` chuẩn hóa `CF-Connecting-IP`, `CF-Visitor` và `X-Forwarded-Proto` theo từng yêu cầu, giúp **cùng một container** vận hành đồng thời trên `http://localhost:3000` (cục bộ) và sau **Cloudflare Tunnel (`cloudflared`) / Reverse Proxy (`https://...`)** mà không phát sinh lỗi CSRF `403` hay cảnh báo IP giới hạn tần suất của BetterAuth. |

### 3.1b. Đa ngôn ngữ (`EN` / `VI`) & Chế độ Sáng / Tối (Dark Mode)

- **Chuyển đổi ngôn ngữ hiển thị (`src/lib/i18n/`):** Thanh điều hướng cung cấp nút chuyển nhanh **`EN` | `VI`**, dịch toàn bộ nhãn giao diện, thông báo lỗi, biểu đồ độ trễ và bảng đánh giá IR sang **Tiếng Việt** hoặc **Tiếng Anh**. Lựa chọn được lưu đồng thời vào `localStorage` và cookie `visearch-lang` để SSR kết xuất đúng ngôn ngữ ngay từ lần tải trang đầu tiên.
- **Chế độ Sáng / Tối (`src/lib/theme/theme.svelte.ts`, `src/app.html`):** Nút chuyển đổi giao diện Sáng / Tối trên thanh điều hướng cập nhật tức thời bảng màu OKLCH của Tailwind v4, thông báo `Toaster` và thuộc tính `forceColorMode` của đồ thị **Svelte Flow**, kèm đoạn mã khởi tạo trước khi vẽ khung hình đầu tiên (`app.html`) giúp triệt tiêu hiện tượng chớp sáng khi tải lại trang.

### 3.2. Luồng Xác thực GitHub OAuth & Chống Rò rỉ Token (`/login`, `/unauthorized`, `/admin`)

1. Tại `/login`, người dùng nhấn **Sign in with GitHub** (biểu mẫu HTML `POST ?/signInGithub` điều hướng cấp cao nhất với danh sách trắng `redirect(302, result.url, { external: ['https://github.com'] })` chuẩn bảo mật SvelteKit 3); BetterAuth khởi tạo luồng OAuth với tập quyền `['read:user', 'user:email', 'read:org']`, `callbackURL: '/admin'` và `errorCallbackURL: '/unauthorized'`.
   - *Lưu ý cấu hình GitHub OAuth App:* Không bắt buộc triển khai trên tên miền thật qua Reverse Proxy; khi chạy bằng Docker Compose tại cổng `3000`, chỉ cần đặt **Authorization callback URL** trên GitHub Developer Settings là `http://localhost:3000/api/auth/callback/github` (hoặc `https://<ten-mien-cua-ban>/api/auth/callback/github` kèm `DOCKER_ORIGIN=https://<ten-mien-cua-ban>` nếu triển khai sau Reverse Proxy).
2. Trong callback `/api/auth/callback/github`, hàm `getAccountFields` (chạy **trước** bước tạo bản ghi `user`/`account`/`session` và **trước** `setSessionCookie`) gọi trực tiếp GitHub REST API:
   ```text
   GET https://api.github.com/user/memberships/orgs/trr-vju-visearch
   Authorization: Bearer <github_oauth_access_token>
   ```
3. **Phân nhánh xử lý theo vai trò:**
   - **Chủ sở hữu tổ chức (`state == "active"` và `role == "admin"`):** Phiên BetterAuth được khởi tạo bình thường, lưu `org_role = 'owner'` và `github_org = 'trr-vju-visearch'` vào SQLite, cấp cookie `httpOnly` và chuyển hướng sang `/admin`.
   - **Thành viên thường (`role == "member"`) hoặc người ngoài tổ chức (`403`/`404`):** Ném ngoại lệ `APIError('FORBIDDEN', { code: 'NOT_ORG_OWNER' })` hủy bỏ ngay quá trình tạo phiên (đồng thời xóa mọi phiên cũ nếu tài khoản từng là owner nhưng vừa bị hạ quyền), chuyển hướng sang `/unauthorized` và hiển thị đúng thông báo:
     > `You are not an owner of the organization. You can only search documents.`
4. **Bảo vệ tuyến đường (Route Guards):**
   - `/` và `/query-tree` mở công khai cho mọi người dùng.
   - `/admin` được kiểm tra hai lớp ở phía server (`src/hooks.server.ts` và `src/routes/admin/+layout.server.ts`).

### 3.3. Đặc tả 3 Màn hình Giao diện

1. **Màn hình 1 – Trang Tìm kiếm Công khai (`/`):**
   - Thanh nhập truy vấn hỗ trợ từ khóa tự do, cụm từ chính xác trong ngoặc kép (`"..."`), ngoặc đơn `(...)` và toán tử Boole viết hoa (`AND`, `OR`, `NOT`).
   - Bộ chọn chế độ (`ToggleGroup`): **BM25**, **TF-IDF**, **Boolean**.
   - Công tắc tùy chọn: **Typo tolerance (BK-tree)** và **Accent-insensitive (*không dấu*)**.
   - Thanh chỉ số thời gian thực thi gọn (`parse_ms`, `core_ms`, `snippet_ms`, `total_ms`), thông báo tự động mở rộng lỗi chính tả (`spell_corrections`), chỉ báo dấu mũ `^` đúng vị trí `error_pos` khi sai cú pháp Boole, và danh sách kết quả kèm điểm xếp hạng + đoạn trích 200–300 ký tự tô sáng `<mark>`.
   - Panel **Query Tree Visualizer** thu gọn ngay dưới thanh tìm kiếm, kèm nút mở toàn màn hình `/query-tree` đồng bộ qua tham số URL.

2. **Màn hình 2 – Trình Trực quan hóa Cây Truy vấn (`/query-tree`):**
   - Biểu đồ nút-cạnh tương tác xây dựng bằng **Svelte Flow (`@xyflow/svelte` v2)** (kéo thả, thu phóng, căn khung tự động `fitView`).
   - Cho phép chuyển đổi giữa **Side-by-side**, **Before (Raw AST)** và **After (Optimized AST)**, gắn nhãn trực tiếp thứ tự giao `#1, #2...` theo `df` tăng dần, tần số `df` trên từng nút lá `TERM`/`PHRASE`, nhánh loại trừ `EXCLUDE (\ B)` nét đứt và huy hiệu tối ưu T3 (`De Morgan NNF`, `Sorted by df ↑`, `A \ B Diff`).

3. **Màn hình 3 – Bảng điều khiển Quản trị & Đánh giá IR (`/admin`, chỉ Owner):**
   - **Quản lý Tài liệu:** Biểu mẫu tải lên tệp `PDF`, `DOCX`, `TXT` hiển thị thanh tiến trình thực theo phần trăm byte (`XMLHttpRequest.upload.onprogress`), kiểm tra định dạng tệp, bảng phân trang danh sách tài liệu (`doc_id`, tiêu đề, loại tệp, số token, ngày tải lên, trạng thái `Active`/`Deleted`) và hộp thoại xác nhận **Delete** gọi `DELETE /api/documents/{doc_id}`.
   - **Biểu đồ Phân phối Độ trễ & Bảng Nén Chỉ mục:** Biểu đồ so sánh `p50` (trung vị) và `p95` theo từng chế độ truy vấn đặt cạnh 3 đường ngưỡng mục tiêu N3 (**10 ms** Boolean trung vị, **30 ms** Top-10 trung vị, **200 ms** p95), biểu đồ tần suất theo khoảng độ trễ, và bảng đối chiếu kích thước nén / số bit trên mỗi phần tử (`bpe`) giữa **Elias-Fano**, **VByte**, **Roaring Bitmap** và **Apache Lucene**.
   - **Bảng Đánh giá IR & Đối chiếu Lucene:** Hiển thị **Precision@10**, **MAP**, **nDCG@10** trên 52 truy vấn kiểm thử theo từng nhóm miền, điểm đồng thuận **Cohen's Kappa** ($\kappa$) giữa 2 người gán nhãn độc lập, và bảng benchmark **ViSearch vs. Apache Lucene (Pyserini)** kèm trạng thái kiểm tra ngưỡng N3/N4.

---

## 4. Phân hệ Backend (`web_app/backend`)

### 4.1. Đặc tả các Tuyến REST API

| Phương thức & Đường dẫn | Quyền truy cập | Mô tả & Tích hợp Module `visearch-dev` |
| :--- | :--- | :--- |
| `GET /api/health` | Công khai | Kiểm tra trạng thái dịch vụ gọn nhẹ qua `get_health_counts()` (`ViSearchIndex.get_stats()`, không mã hóa lại từ vựng qua 3 codec), chế độ kết nối engine (`visearch_dev_external`), số lượng tài liệu hiệu lực/đã xóa và đường dẫn SQLite. |
| `GET /api/search`<br>`POST /api/search` | Công khai | Nhận `query`, `mode` (`boolean` \| `bm25` \| `tfidf`), `top_k`, `fuzzy`, `fuzzy_max_dist` ($\delta \in \{1, 2\}$), `accent_insensitive`. Gọi `hybrid_search` + `BooleanQueryService` + `parse_boolean_query`/`optimize_ast`, làm giàu metadata từ bảng `documents`, ghi `query_logs` và trả kết quả khớp schema `shared/ast_schema_sample.json`. |
| `GET /api/documents` | **Owner (`trr-vju-visearch`)** | Trả danh sách tài liệu phân trang (`page`, `page_size`, lọc `status`) cùng tổng số bản ghi `active` / `deleted` từ SQLite. |
| `POST /api/documents/upload` | **Owner (`trr-vju-visearch`)** | Nhận tệp `PDF` / `DOCX` / `TXT` qua `multipart/form-data`; gọi `vn_ranker.readers.read_document` bóc tách văn bản chuẩn NFC, đưa qua `TV1RankedAdapter.add_document` (chèn phân đoạn delta của `ViSearchIndex`), làm mới `BKTree`, lưu phân đoạn xuống đĩa và ghi metadata vào SQLite `documents`. |
| `DELETE /api/documents/{doc_id}` | **Owner (`trr-vju-visearch`)** | Gọi `TV1RankedAdapter.delete_document(doc_id)` bật bit xóa trong `Bitset64` tombstone của TV1, làm mới `BKTree`, lưu trạng thái chỉ mục và cập nhật `status = 'deleted'` trong SQLite. |
| `GET /api/admin/stats` | **Owner (`trr-vju-visearch`)** | Lấy thống kê `ViSearchIndex.get_stats()`, đo trực tiếp dung lượng nén trên tập posting hiện hành qua cả 3 codec của TV1 (`EliasFanoList`, `VByteList`, `SimpleRoaringBitmap`) đặt cạnh mốc tham chiếu Lucene, và tổng hợp `p50`/`p95` từ `query_logs`. |
| `GET /api/eval/metrics` | **Owner (`trr-vju-visearch`)** | Tính và trả `Precision@k`, `MAP`, `nDCG@k` theo từng nhóm truy vấn cùng hệ số đồng thuận **Cohen's Kappa** (đa mức `0..3` và nhị phân) từ `eval_queries` & `eval_judgments`. |
| `GET /api/eval/benchmark` | **Owner (`trr-vju-visearch`)** | Trả bảng đối chiếu **ViSearch vs. Apache Lucene (Pyserini)** từ `eval_runs` kèm kết quả kiểm chứng 3 chỉ tiêu tương đối ($\le 5\text{x}$ độ trễ trung vị, $\le 1.5\text{x}$ kích thước chỉ mục, $\Delta\text{nDCG@10} \ge -0.02$). |

### 4.2. Lược đồ Cơ sở dữ liệu SQLite (`shared/sqlite/visearch.db`)

SQLite được cấu hình `PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000; PRAGMA foreign_keys = ON;` và kiểm chứng tự động bằng `assert_no_fts()` để đảm bảo **tuyệt đối không bật FTS5**:

- **Nhóm bảng xác thực BetterAuth dùng chung:** `"user"` (mở rộng cột `org_role`, `github_org`), `"session"`, `"account"`, `"verification"`.
- **`documents`:** `doc_id` (`INTEGER PRIMARY KEY`, khớp 1-1 với chỉ số liên tiếp không âm của `ViSearchIndex`), `title`, `filename`, `storage_path`, `file_type` (`PDF` | `DOCX` | `TXT`), `file_size_bytes`, `token_count`, `uploaded_at`, `deleted_at`, `status` (`active` | `deleted`).
- **`query_logs`:** `id`, `query_text`, `mode`, `top_k`, `fuzzy`, `fuzzy_max_dist`, `accent_insensitive`, `total_hits`, `status`, `parse_ms`, `core_ms`, `snippet_ms`, `total_ms`, `created_at`.
- **`eval_queries`:** `qid` (`Q01..Q52`), `query_text`, `category` (`legal_accented`, `wiki_accented`, `accent_insensitive`), `accent_sensitive`.
- **`eval_judgments`:** `(qid, doc_id)` làm khóa chính, `rank_visearch`, `rank_lucene`, `source_pool` (`both` | `visearch_only` | `lucene_only`), `annotator_1` (`0..3`), `annotator_2` (`0..3`), `consensus_rel` (`0..3`).
- **`eval_runs`:** `run_id`, `system_name`, `corpus_size`, `median_latency_ms`, `p95_latency_ms`, `compressed_index_mb`, `ndcg_at_10`, `precision_at_10`, `map_score`, `extra_json`, `created_at`.

---

## 5. Đóng gói Docker & Triển khai Docker Compose

### 5.1. Tên Ảnh (Docker Images) & Tên Container Chuẩn hóa

| Dịch vụ | Dockerfile | Tên Ảnh (Image Tag) | Tên Container | Cổng ánh xạ |
| :--- | :--- | :--- | :--- | :--- |
| **Backend (FastAPI)** | `web_app/backend/Dockerfile` | `visearch-backend:latest` | `visearch-backend` | `8000:8000` |
| **Frontend (SvelteKit)** | `web_app/frontend/Dockerfile` | `visearch-frontend:latest` | `visearch-frontend` | `3000:3000` |

### 5.2. Tổ chức Bind Mount & Chia sẻ SQLite Bền vững

Trong `web_app/docker-compose.yml`, cơ sở dữ liệu SQLite được gắn kết thông qua **thư mục con chuyên biệt** bên trong `shared/`:

```yaml
volumes:
  - ../shared/sqlite:/app/data
  - ../shared/uploads:/app/storage/uploads
  - ../shared/index_state:/app/storage/index
  - ${VISEARCH_ENGINE_PATH:-..}:/opt/visearch-engine:ro
```

*(Mặc định `${VISEARCH_ENGINE_PATH:-..}` trỏ thẳng về gốc kho mã hợp nhất; nếu chạy trên nhánh tách rời đặt cạnh thư mục `visearch-dev`, chỉ cần đặt `VISEARCH_ENGINE_PATH=../../visearch-dev` trong `web_app/.env`.)*

Cách gắn kết thư mục con `shared/sqlite:/app/data` (thay vì mount lẻ một tệp `.db` hay đặt ngay tại gốc `shared/`) giúp:
1. Giữ thư mục `shared/` gọn gàng, không xung đột với các tệp hợp đồng mã nguồn (`shared/interfaces.py`, `shared/ast_schema_sample.json`).
2. Đảm bảo SQLite chế độ `WAL` tạo và đồng bộ an toàn các tệp đồng hành `visearch.db-wal` và `visearch.db-shm` giữa cả hai container `visearch-frontend` và `visearch-backend`.
3. Lưu bền vững toàn bộ tệp gốc tải lên (`shared/uploads`) và các phân đoạn chỉ mục nén (`shared/index_state`) qua mọi lần khởi động lại container.

### 5.3. Lệnh Khởi chạy & Kiểm tra Nhanh

```bash
cd web_app
cp .env.example .env   # Cập nhật BETTER_AUTH_SECRET, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET
docker compose up --build -d
docker compose ps
```
