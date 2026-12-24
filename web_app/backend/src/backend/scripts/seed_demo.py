"""Nạp tài liệu minh họa qua API đang chạy; cần phiên chủ sở hữu còn hiệu lực."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

import pymupdf
from docx import Document

from backend.auth import _is_not_expired
from backend.config import get_settings


DOCUMENTS = [
    ("Du lịch Hà Nội", "Hà Nội có hồ Hoàn Kiếm, phố cổ và nhiều công trình lịch sử. Du khách có thể đi bộ quanh hồ, thưởng thức phở và tìm hiểu văn hóa địa phương. Du lịch bền vững khuyến khích sử dụng phương tiện công cộng và giữ gìn di sản."),
    ("Khám phá Đà Nẵng", "Đà Nẵng nổi tiếng với bãi biển Mỹ Khê và bán đảo Sơn Trà. Hoạt động du lịch biển cần gắn với bảo vệ môi trường, giảm rác thải nhựa và tiết kiệm năng lượng. Các tuyến xe buýt giúp kết nối sân bay với trung tâm thành phố."),
    ("Di sản Hội An", "Phố cổ Hội An lưu giữ kiến trúc nhà gỗ và nét văn hóa giao thương. Du khách tham gia lớp nấu ăn, ngắm đèn lồng và trải nghiệm làng nghề truyền thống. Bảo tồn di sản cần sự tham gia của cộng đồng và ngành du lịch."),
    ("Ẩm thực Việt Nam", "Ẩm thực Việt Nam phong phú với phở Hà Nội, bún bò Huế và bánh mì. Nguyên liệu tươi, rau thơm và cách chế biến tạo nên bản sắc từng vùng. Du lịch ẩm thực giúp quảng bá văn hóa và hỗ trợ các hộ kinh doanh địa phương."),
    ("Trí tuệ nhân tạo trong giáo dục", "Trí tuệ nhân tạo hỗ trợ giáo viên xây dựng bài tập và cá nhân hóa việc học. Sinh viên có thể sử dụng công nghệ để ôn tập nhưng cần kiểm chứng thông tin. Giáo dục đại học chú trọng tư duy phản biện, bảo vệ dữ liệu và đạo đức nghiên cứu."),
    ("Học máy và dữ liệu", "Học máy sử dụng dữ liệu để nhận diện mẫu và đưa ra dự đoán. Chất lượng dữ liệu ảnh hưởng trực tiếp đến kết quả của mô hình trí tuệ nhân tạo. Nhóm nghiên cứu đánh giá độ chính xác trên tập kiểm thử độc lập và ghi lại giới hạn của phương pháp."),
    ("Thư viện số đại học", "Thư viện số cho phép sinh viên tìm kiếm tài liệu học tập, luận văn và bài báo. Công cụ tìm kiếm hỗ trợ từ khóa tiếng Việt, cụm từ chính xác và phép toán Boolean. Giáo dục mở tạo điều kiện chia sẻ tri thức giữa các trường đại học."),
    ("Kỹ năng học tập của sinh viên", "Sinh viên đại học cần quản lý thời gian, đọc tài liệu và làm việc nhóm. Phương pháp học tập chủ động kết hợp thực hành với phản hồi từ giảng viên. Hoạt động nghiên cứu khoa học giúp phát triển tư duy độc lập và kỹ năng trình bày."),
    ("Năng lượng tái tạo", "Năng lượng tái tạo bao gồm điện mặt trời, điện gió và thủy điện. Chuyển đổi năng lượng giúp giảm phát thải và bảo vệ môi trường. Hệ thống lưu trữ điện hỗ trợ vận hành ổn định khi nguồn cung thay đổi theo thời tiết."),
    ("Bảo vệ môi trường biển", "Môi trường biển chịu áp lực từ rác thải nhựa và nước thải. Cộng đồng ven biển tổ chức thu gom rác, phân loại chất thải và phục hồi hệ sinh thái. Giáo dục môi trường giúp học sinh hiểu mối liên hệ giữa sinh vật biển và đời sống con người."),
    ("Biến đổi khí hậu", "Biến đổi khí hậu làm gia tăng nắng nóng, ngập lụt và thời tiết cực đoan. Các đô thị cần tăng diện tích cây xanh và cải thiện hệ thống thoát nước. Giảm phát thải giao thông và sử dụng năng lượng tái tạo là những hướng hành động quan trọng."),
    ("Nông nghiệp thông minh", "Nông nghiệp thông minh sử dụng cảm biến để theo dõi độ ẩm đất và lượng nước tưới. Dữ liệu giúp nông dân lựa chọn thời điểm chăm sóc cây trồng. Công nghệ số kết hợp kinh nghiệm địa phương có thể tiết kiệm tài nguyên và tăng chất lượng nông sản."),
    ("Sức khỏe cộng đồng", "Sức khỏe cộng đồng được cải thiện nhờ tiêm chủng, vệ sinh nguồn nước và khám định kỳ. Người dân nên tìm thông tin y tế từ cơ sở chuyên môn. Tài liệu minh họa này phục vụ kiểm thử tìm kiếm, không thay thế tư vấn của nhân viên y tế."),
    ("Thể thao học đường", "Thể thao học đường tạo cơ hội cho học sinh vận động và rèn luyện tinh thần đồng đội. Bóng đá, cầu lông và bơi lội là những hoạt động phổ biến. Nhà trường cần bố trí sân tập an toàn và cân bằng giữa học tập với nghỉ ngơi."),
    ("Giao thông công cộng Hà Nội", "Giao thông công cộng tại Hà Nội bao gồm xe buýt và đường sắt đô thị. Hành khách có thể kết hợp đi bộ để giảm thời gian chờ và tiết kiệm chi phí. Mạng lưới giao thông thuận tiện hỗ trợ sinh viên, người lao động và khách du lịch."),
    ("Văn hóa đọc", "Văn hóa đọc khuyến khích tiếp cận sách và trao đổi kiến thức trong cộng đồng. Thư viện tổ chức câu lạc bộ đọc sách cho học sinh và sinh viên. Tài liệu điện tử bổ sung cho sách giấy, giúp việc học tập diễn ra linh hoạt hơn."),
    ("Chuyển đổi số doanh nghiệp", "Chuyển đổi số giúp doanh nghiệp quản lý tài liệu, đơn hàng và hoạt động chăm sóc khách hàng. Công nghệ điện toán đám mây hỗ trợ chia sẻ dữ liệu giữa các bộ phận. Doanh nghiệp cần đào tạo nhân viên và đánh giá hiệu quả trước khi mở rộng hệ thống."),
    ("Bảo vệ dữ liệu cá nhân", "Bảo vệ dữ liệu cá nhân bắt đầu từ việc thu thập thông tin đúng mục đích. Người sử dụng nên kiểm tra quyền truy cập và sử dụng xác thực nhiều yếu tố. Nhà trường và doanh nghiệp cần hướng dẫn nhân viên xử lý tài liệu có thông tin riêng tư."),
    ("Kinh tế tuần hoàn", "Kinh tế tuần hoàn hướng đến tái sử dụng vật liệu và kéo dài vòng đời sản phẩm. Phân loại rác tại nguồn giúp giảm chi phí xử lý chất thải. Doanh nghiệp sản xuất có thể tiết kiệm năng lượng và bảo vệ môi trường bằng việc cải tiến quy trình."),
    ("Khởi nghiệp của sinh viên", "Sinh viên khởi nghiệp thường bắt đầu từ một vấn đề trong học tập hoặc đời sống. Nhóm dự án cần khảo sát nhu cầu, xây dựng sản phẩm thử nghiệm và quản lý tài chính. Đại học hỗ trợ kết nối cố vấn, doanh nghiệp và nguồn lực nghiên cứu."),
    ("Hệ thống tìm kiếm tiếng Việt", "Hệ thống tìm kiếm tiếng Việt sử dụng chỉ mục đảo để truy xuất tài liệu nhanh. BM25 và TF-IDF hỗ trợ xếp hạng kết quả theo mức độ liên quan. Người dùng có thể kết hợp từ khóa với AND, OR, NOT và tìm cụm từ chính xác."),
    ("Lập trình ứng dụng web", "Lập trình ứng dụng web kết hợp giao diện người dùng với dịch vụ xử lý phía máy chủ. Sinh viên thực hành xây dựng biểu mẫu, tải tài liệu và kiểm thử chức năng tìm kiếm. Quy trình phát triển phần mềm cần theo dõi lỗi và phản hồi của người sử dụng."),
    ("Nghiên cứu khoa học mở", "Khoa học mở khuyến khích công bố phương pháp, dữ liệu và tài liệu nghiên cứu có thể tái lập. Các nhóm đại học sử dụng kho lưu trữ để chia sẻ kết quả. Công cụ tìm kiếm tài liệu hỗ trợ phát hiện những nghiên cứu liên quan và xây dựng tổng quan."),
    ("Du lịch sinh thái miền Tây", "Du lịch sinh thái tại đồng bằng sông Cửu Long gắn với vườn cây, sông nước và đời sống địa phương. Hoạt động trải nghiệm cần tôn trọng môi trường và văn hóa cộng đồng. Biến đổi khí hậu đặt ra yêu cầu thích ứng cho cả nông nghiệp và ngành du lịch."),
]


def make_file(title: str, content: str, extension: str) -> bytes:
    text = f"{title}\n\n{content}\n\nDữ liệu minh họa do ViSearch tạo để kiểm thử chức năng."
    if extension == "txt":
        return text.encode("utf-8")
    if extension == "docx":
        document = Document()
        document.add_heading(title, 0)
        for paragraph in text.split("\n\n")[1:]:
            document.add_paragraph(paragraph)
        output = io.BytesIO()
        document.save(output)
        return output.getvalue()
    with pymupdf.open() as document:
        page = document.new_page()
        candidates = [
            Path(os.environ.get("VISEARCH_DEMO_FONT", "/tmp/visearch-demo-font.ttf")),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("C:/Windows/Fonts/arial.ttf"),
        ]
        font_path = next((path for path in candidates if path.is_file()), None)
        if font_path is None:
            raise RuntimeError("Cần đặt VISEARCH_DEMO_FONT tới tệp TTF hỗ trợ tiếng Việt.")
        page.insert_font(fontname="demo", fontfile=str(font_path))
        remaining = page.insert_textbox(
            pymupdf.Rect(45, 45, 550, 790), text, fontname="demo", fontsize=12
        )
        if remaining < 0:
            raise RuntimeError("Nội dung PDF vượt quá kích thước trang")
        extracted = page.get_text()
        if "\x00" in extracted or " ".join(title.split()) not in " ".join(extracted.split()):
            raise RuntimeError("Phông PDF không bảo toàn nội dung tiếng Việt.")
        return document.tobytes(deflate=True)


def main() -> None:
    settings = get_settings()
    with sqlite3.connect(settings.db_path) as connection:
        sessions = connection.execute(
            'SELECT s.token, s.expires_at FROM session s JOIN user u ON u.id=s.user_id '
            'WHERE u.org_role=? AND u.github_org=? ORDER BY s.created_at DESC',
            ("owner", settings.github_org_name),
        ).fetchall()
        token = next((row[0] for row in sessions if _is_not_expired(row[1])), None)
        existing = dict(connection.execute(
            "SELECT filename, doc_id FROM documents WHERE status='active' OR filename=?",
            ("visearch-demo-v1-25.txt",),
        ))
    if not token:
        raise RuntimeError("Cần đăng nhập bằng tài khoản chủ sở hữu trước khi nạp dữ liệu mẫu.")

    def call(path: str, data: bytes | None = None, content_type: str = "application/json", method: str | None = None):
        request = Request(
            f"http://127.0.0.1:8000/api/{path}", data=data, method=method,
            headers={"Authorization": f"Bearer {token}", "Content-Type": content_type},
        )
        with urlopen(request, timeout=120) as response:
            return json.load(response)

    added = skipped = 0
    samples = [*DOCUMENTS, ("Tài liệu thử xóa", "Tài liệu dùng riêng để kiểm tra trạng thái đã xóa và bộ lọc quản lý tài liệu.")]
    for number, (title, content) in enumerate(samples, 1):
        extension = "txt" if number <= 16 or number == 25 else "docx" if number <= 20 else "pdf"
        filename = f"visearch-demo-v1-{number:02d}.{extension}"
        if filename in existing:
            skipped += 1
            continue
        boundary = f"visearch-demo-{uuid.uuid4().hex}"
        data = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="title"\r\n\r\n[DEMO] {title}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'
        ).encode("utf-8") + make_file(title, content, extension) + f"\r\n--{boundary}--\r\n".encode()
        result = call("documents/upload", data, f"multipart/form-data; boundary={boundary}")
        doc_id = result["document"]["doc_id"]
        if number == 25:
            call(f"documents/{doc_id}", method="DELETE")
        added += 1
        print(f"Đã nạp {filename}: doc_id={doc_id}", flush=True)

    # Chạy tìm kiếm thật để biểu đồ hiển thị thời gian đo được, không tạo số liệu giả.
    queries = ["du lịch", "Hà Nội", "giáo dục", "trí tuệ nhân tạo", "môi trường", "sinh viên", "năng lượng", "tìm kiếm"]
    searches = 0
    for _ in range(2):
        for mode in ("boolean", "bm25", "tfidf"):
            for query in queries:
                result = call("search", json.dumps({"query": query, "mode": mode, "fuzzy": False}).encode())
                if result["status"] != "ok":
                    raise RuntimeError(f"Tìm kiếm thất bại: {query}: {result.get('error')}")
                searches += 1
    documents = call("documents?page_size=100")
    print(json.dumps({"added": added, "skipped": skipped, "searches_executed": searches,
                      "active_documents": documents["active_count"], "deleted_documents": documents["deleted_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
