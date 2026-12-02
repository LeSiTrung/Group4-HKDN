# Kiểm thử dự án

Chạy bộ kiểm thử như trong [hướng dẫn cài đặt](getting-started.md#phát-triển-và-kiểm-thử). Workflow Verify chạy kiểm thử backend, kiểm tra phục hồi, đánh giá hội thoại offline và build frontend. Các bài kiểm thử offline dùng SQLite tạm và không yêu cầu dịch vụ AI.

[Ma trận 14 ca kiểm thử](test-cases.md) mô tả bước thực hiện, kết quả mong đợi và kiểm thử tự động tương ứng cho từng luồng chính.

- [Ổn định, cập nhật gói và kiểm thử ngày 03/12/2026](validation/2026-12-03-stabilize-update.json) ghi kết quả nâng cấp dependency, cơ chế dự phòng khi thiếu Ollama/Qdrant, ma trận 14 ca kiểm thử, hồi quy 03/11 và chạy thử Docker/AI cục bộ.
- [Tích hợp MARC ngày 15/11/2026](validation/2026-11-15-marc-integration.json) ghi kết quả nhập, kiểm thử trình duyệt, Docker, Qdrant và hội thoại khi dùng dữ liệu cục bộ.
- [Đánh giá truy xuất embedding](validation/2026-10-31-candidate-integration.json) ghi kết quả so sánh trên tập truy vấn tổng hợp cố định. Quy trình chạy lại có tại [hướng dẫn embedding thử nghiệm](candidate-runtime.md).
- [Kiểm thử truy xuất theo nhan đề và tác giả](validation/2026-10-31-retrieval-quality.json) ghi phép đo trên ảnh chụp danh mục cố định.
- [Kiểm thử biên](validation/2026-11-03-edge-cases.json) và [hồi quy phiên, gia hạn, Unicode](validation/2026-11-03-tdd-bugfixes.json) lưu kết quả và phạm vi của đợt kiểm thử ngày 03/11/2026.
- [Các bộ testcase và lệnh đánh giá](../tests/README.md) mô tả phần bao phủ, tập dữ liệu và giới hạn khi diễn giải kết quả.

Đánh giá trên máy phát triển và Docker cục bộ chưa thay thế nghiệm thu bởi thư viện hoặc kiểm thử giao dịch thật, kênh nhắn tin và triển khai trên máy chủ đích.
