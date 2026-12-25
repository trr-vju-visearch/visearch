# Dữ liệu minh họa để kiểm thử giao diện ViSearch (TV4)

Cập nhật ngày **2026-12-24**. Bộ tài liệu này do ứng dụng tạo để kiểm thử chức năng; không phải bộ dữ liệu đánh giá chất lượng truy hồi hay số liệu benchmark.

## 1. Thành phần

| Thành phần | Số lượng | Mục đích |
| :--- | ---: | :--- |
| TXT đang hoạt động | 16 | Tìm kiếm tiếng Việt, phân trang, bộ lọc |
| DOCX đang hoạt động | 4 | Kiểm tra trích xuất tài liệu Word |
| PDF đang hoạt động | 4 | Kiểm tra trích xuất PDF có dấu tiếng Việt |
| TXT đã xóa | 1 | Kiểm tra trạng thái đã xóa và tombstone |
| PDF đã thay thế | 4 | Bản thử nghiệm phông chữ đã xóa khỏi kết quả tìm kiếm |

Tất cả tiêu đề có tiền tố `[DEMO]`; tên tệp theo mẫu `visearch-demo-v1-01.txt`. Nội dung gồm du lịch, giáo dục, công nghệ, môi trường, năng lượng, văn hóa và đời sống. Những tài liệu có chủ đề giao nhau giúp kiểm tra truy vấn kết hợp và xếp hạng.

## 2. Cách nạp

Mã nguồn: `web_app/backend/src/backend/scripts/seed_demo.py`.

1. Khởi động Docker Compose và đăng nhập ứng dụng bằng tài khoản chủ sở hữu GitHub.
2. Tại thư mục `web_app`, chạy:

```powershell
docker compose cp C:/Windows/Fonts/arial.ttf backend:/tmp/visearch-demo-font.ttf
docker compose cp backend/src/backend/scripts/seed_demo.py backend:/tmp/visearch_seed_demo.py
docker compose exec -T backend /app/.venv/bin/python /tmp/visearch_seed_demo.py
```

Script dùng một phiên chủ sở hữu còn hiệu lực trong cơ sở dữ liệu để gọi API nội bộ. Token chỉ được sử dụng trong bộ nhớ, không ghi ra màn hình. Các tài liệu đi qua API tải lên và bộ trích xuất/chỉ mục thật của ứng dụng; script không tự triển khai thuật toán tìm kiếm và không thay đổi quyền người dùng.

PDF cần phông TTF hỗ trợ tiếng Việt. Lệnh trên dùng Arial có sẵn trên Windows; trên Linux có thể dùng DejaVu Sans hoặc đặt biến `VISEARCH_DEMO_FONT` trong container tới một tệp TTF phù hợp. PDF đã nhúng phông, nên đọc và tìm kiếm không phụ thuộc tệp phông tạm sau khi nạp.

Khi chạy lại, script bỏ qua các tên tệp đang hoạt động và giữ nguyên tài liệu TXT thử xóa. Tài liệu mẫu khác đã bị xóa sẽ được nạp lại. Mỗi lần chạy thực hiện thêm **48 truy vấn tìm kiếm thật**, chia đều cho Boolean, BM25 và TF-IDF, để tạo mẫu độ trễ cho dashboard. Không tạo số liệu hiệu năng giả và không sửa các bảng đánh giá tham chiếu hiện có.

Tệp tải lên, SQLite và chỉ mục nằm trên các bind mount đã cấu hình trong Docker Compose, nên dữ liệu vẫn còn sau khi khởi động lại container.

## 3. Gợi ý kiểm thử

| Truy vấn | Chế độ / tùy chọn | Kết quả mong đợi |
| :--- | :--- | :--- |
| `du lịch` | BM25 | Có tài liệu du lịch Hà Nội, Đà Nẵng, Hội An, miền Tây |
| `"trí tuệ nhân tạo"` | Boolean | Có tài liệu giáo dục và học máy |
| `(du AND lịch) OR (sinh AND viên)` | Boolean | Có kết quả từ nhiều nhóm chủ đề |
| `ha noi` | BM25, bật không phân biệt dấu | Có tài liệu Hà Nội |
| `"chuyển đổi số"` | Boolean | Có tài liệu DOCX về doanh nghiệp |
| `"lập trình ứng dụng web"` | Boolean | Có tài liệu PDF về ứng dụng web |

Vào `/admin` để kiểm tra phân trang, định dạng tệp và trạng thái đã xóa. Có thể tải lên hoặc xóa thêm tài liệu minh họa để thử thao tác quản lý. Các số đo từ tập nhỏ này chỉ dùng kiểm tra giao diện, không dùng so sánh với kết quả benchmark 100.000 tài liệu.
