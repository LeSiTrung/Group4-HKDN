# Kiểm tra nối tiếp: chatbot và tải trang quản trị (18/12/2026)

Mốc mã nguồn trước: `04a9969`. Bản sau là working tree Windows, chưa commit hoặc triển khai.

## Phép đo ở backend

Hai bản được chạy lần lượt trên cùng laptop: PostgreSQL Docker riêng qua proxy chèn 35 ms cho mỗi đợt dữ liệu từ PostgreSQL về ứng dụng, FAQ mẫu, tắt LLM/vector, 10 lượt cho mỗi dòng. Đo tại ASGI, không phải thời gian hiển thị trên trình duyệt hoặc trên tên miền công khai.

| Luồng (trung vị) | Trước (ms) | Sau (ms) |
|---|---:|---:|
| Tổng quan quản trị `/api/admin/status` | 1.602,5 | 263,5 |
| Telemetry quản trị `/api/admin/runtime` | 297,5 | 111,5 |
| FAQ giờ mở cửa, khách, đến SSE `done` | 248,0 | 79,5 |
| FAQ giờ mở cửa, đăng nhập, đến SSE `done` | 1.492,5 | 556,5 |

Trong mẫu này không có `delta` ở cả hai bản. Sự kiện đầu tiên có câu trả lời là `done`. Hash đối chiếu của câu trả lời và nguồn trùng nhau ở cả hai bản và cả hai chế độ đăng nhập. Không ngoại suy số đo sang câu hỏi khác, sinh nội dung bằng Ollama, hoặc production.

## Trang quản trị

- Chunk JS chính của quản trị: 203,69 → 80,72 kB; gzip 51,51 → 22,21 kB. Đây chỉ là kích thước chunk, không phải tổng lưu lượng cả trang.
- Tải chunk quản trị song song với kiểm tra phiên đăng nhập ở liên kết quản trị. Các tab phụ được tải theo nhu cầu; tải hộp thoại biên tập không che bảng đang xem.
- Build Vite thành công; 294 kiểm thử Vitest ở bản sau chỉnh sửa cuối cùng. 42 kiểm thử backend mục tiêu với PostgreSQL dùng CSDL tạm thành công.
- Smoke test bản production build với API giả lập: 4/4 cấu hình Edge/WebKit ở 390 và 1366 px. Tổng quan nhận telemetry, chunk của tab phụ chưa tải lúc mở tổng quan, hộp thoại Nhập từ tệp mở và đóng được, Danh mục và Nhật ký tải khi truy cập. Không gửi yêu cầu ghi dữ liệu.
- Đo lại production sau khi có quyết định triển khai; giữ tách biệt số đo mạng thật và số đo mô phỏng.
