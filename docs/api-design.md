# Tra cứu hợp đồng API

Mở `/docs` trên bản ứng dụng đang chạy để xem các thao tác đã bật. Dùng `/openapi.json` từ cùng bản chạy khi viết client. Các trường trả về động của danh mục và các ví dụ giao dịch được kiểm tra trong [test danh mục](../tests/test_catalog.py) và [test giao dịch](../tests/test_transaction_contract.py).

Khi yêu cầu gia hạn qua cầu nối bị ngắt sau khi gửi, thủ thư cần đối chiếu kết quả bên hệ thống thư viện trước khi ghi nhận kết quả hoặc hướng dẫn bạn đọc thử lại. Xem [quy trình tích hợp](integrations.md).
