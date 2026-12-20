# Trung tâm tài liệu Trợ lý Thư viện UTH

Tài liệu dự án được phân loại theo bốn nhóm của khung **Diátaxis** để người đọc tìm đúng nội dung theo mục tiêu mà không cần đọc lặp lại đặc tả OpenAPI (`/docs` và `/openapi.json` chỉ bật trong chế độ kiểm thử) hoặc lược đồ SQL ([PostgreSQL](../backend/app/database/migrations/) và [SQLite](../backend/app/database/connection.py)).

**Bàn giao HKDN:** [Báo cáo, slide và kịch bản](thesis/bao-cao-hkdn/README.md) · [Ma trận nghiệm thu](validation/hkdn-release.md) · [Diễn tập vận hành và khôi phục](validation/hkdn-operations.md).

## Đọc theo vai trò

| Bạn là... | Bắt đầu từ | Tiếp theo |
| --- | --- | --- |
| Thành viên mới cần chạy ứng dụng | [Cài đặt và chạy dự án](getting-started.md) | [Kiến trúc hệ thống](architecture.md) · [Quy ước đóng góp](../CONTRIBUTING.md) |
| Người vận hành / triển khai máy chủ | [Vận hành, triển khai và sao lưu](operations.md) | [Tích hợp hệ thống ngoài](integrations.md) · [Điều kiện nghiệm thu LIC](requirements.md) |
| Kỹ sư dữ liệu / mô hình truy xuất | [Quy trình LLM / RAG](rag-pipeline.md) | [Nhập OPAC và MARC](opac-import.md) · [Nhập DSpace](dspace-import.md) · [Mô hình nhúng thử nghiệm](candidate-runtime.md) |
| Người kiểm thử / đánh giá chất lượng | [Ma trận kiểm thử](test-cases.md) | [Đánh giá hiệu năng & chất lượng](performance-quality-validation.md) · [Kiểm thử dự án](validation.md) · [Kiểm thử kỹ thuật](../tests/README.md) |

## Phân loại theo Diátaxis

### 1. Bắt đầu nhanh (Tutorials)
Hướng dẫn từng bước để dựng và kiểm chứng bản chạy đầu tiên từ kho mã nguồn:
- [Cài đặt và chạy dự án](getting-started.md) — thiết lập trên Windows, Linux, Docker cục bộ, nạp FAQ công khai, bật Ollama/Qdrant và tạo tài khoản quản trị.

### 2. Hướng dẫn tác vụ (How-to Guides)
Quy trình cụ thể cho vận hành, thu thập, nhập dữ liệu và huấn luyện mô hình:
- [Vận hành, triển khai và sao lưu](operations.md) — cài trên Linux, Docker Compose + HTTPS, bảng biến môi trường, giọng đọc Piper TTS, giám sát quản trị, lịch DSpace, sao lưu và khôi phục.
- [Thu thập nguồn công khai LIC](lic-collection.md) — thu thập HTML và tệp đính kèm PDF/DOCX từ LIC để đưa vào hàng đợi duyệt.
- [Thu thập biên mục OPAC](opac-collection.md) — thu thập danh sách và trường MARC công khai, cơ chế tiếp tục và đối soát `manifest.json`.
- [Nhập siêu dữ liệu OPAC và MARC](opac-import.md) — kiểm tra checksum, nhập và làm giàu biểu ghi MARC vào SQLite.
- [Nhập siêu dữ liệu DSpace công khai](dspace-import.md) — thu thập, chuẩn hóa, đối soát gia tăng theo `<lastmod>` và lập lịch tự động trên Windows/Linux.
- [Huấn luyện mô hình nhúng](embedding-training.md) — chuẩn bị tập giám sát yếu và tinh chỉnh MiniLM đa ngôn ngữ.
- [Xuất mô hình nhúng ONNX](embedding-export.md) — xuất mô hình sang ONNX và kiểm chứng tương đương số học với PyTorch/FastEmbed.
- [Kiểm chứng mô hình nhúng thử nghiệm](candidate-runtime.md) — cấu hình `EMBEDDING_EXPORT` (FP32 / INT8), dựng chỉ mục `books_chunks_v2_*` và tái hiện phép đo truy xuất.

### 3. Kiến trúc và giải thích (Explanation)
Giải thích cấu trúc hệ thống, luồng xử lý và lý do đằng sau các lựa chọn kỹ thuật:
- [Kiến trúc hệ thống](architecture.md) — sơ đồ thành phần, luồng định tuyến câu hỏi, vòng đời mượn trả, quyền sở hữu dữ liệu và mô hình bảo mật.
- [Quy trình LLM / RAG thư viện](rag-pipeline.md) — truy xuất lai (từ khóa + vectơ RRF), chia đoạn UTF-8, kiểm tra bằng chứng và dự phòng an toàn.
- [Các quyết định kiến trúc (ADR)](decisions/README.md) — bối cảnh, phương án đã cân nhắc và hệ quả của các lựa chọn cốt lõi.

### 4. Tài liệu tham chiếu và kiểm chứng (Reference)
Hợp đồng tích hợp, nguồn dữ liệu, ma trận kiểm thử và báo cáo đo đạc:
- [Tích hợp hệ thống bên ngoài](integrations.md) — hợp đồng Python, quy tắc chống SSRF khi thu thập, phân tích OPAC, cầu nối thư viện và webhook Messenger/Zalo OA.
- [Điều kiện nghiệm thu với Thư viện UTH](requirements.md) — ranh giới chấp thuận nghiệp vụ cần thống nhất với LIC trước khi mở công khai.
- [Ma trận ca kiểm thử](test-cases.md) — các ca kiểm thử thủ công đầu-cuối ánh xạ trực tiếp tới bộ kiểm thử tự động.
- [Kiểm thử dự án](validation.md) — tổng hợp các mốc kiểm chứng có bằng chứng JSON trong `docs/validation/`.
- [Đánh giá hiệu năng và chất lượng cục bộ](performance-quality-validation.md) — kiểm thử tải đồng thời, bảng điểm định lượng RAG (`evaluate_rag_quality.py`) và bộ câu hỏi độc lập.
- [Hướng dẫn kiểm thử kỹ thuật](../tests/README.md) — lệnh chạy kiểm thử, tập đánh giá và phạm vi bao phủ từng tệp test.
- [Nguồn FAQ đã rà soát](../data/faq/README.md) · [Nguồn tài liệu LIC](../data/documents/README.md) · [Quy ước đóng góp](../CONTRIBUTING.md)

## Nguyên tắc bảo trì tài liệu

- **Nguồn sự thật duy nhất**: không sao chép danh sách endpoint (xem `/docs` hoặc `/openapi.json`) hay danh sách cột SQL (xem [connection.py](../backend/app/database/connection.py)) vào tài liệu văn bản.
- **Tài liệu cập nhật cùng mã nguồn**: khi đổi biến môi trường, lệnh CLI, luồng mượn trả hoặc hợp đồng API, cập nhật tài liệu tương ứng trong cùng đợt thay đổi và giữ rõ giới hạn nghiệm thu.
