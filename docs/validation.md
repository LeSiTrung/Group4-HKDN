# Kiểm thử dự án

Chạy bộ kiểm thử như trong [hướng dẫn cài đặt](getting-started.md#phát-triển-và-kiểm-thử). Workflow Verify chạy kiểm thử backend, kiểm tra phục hồi, đánh giá hội thoại offline và build frontend. Các bài kiểm thử offline dùng SQLite tạm và không yêu cầu dịch vụ AI.

[Ma trận 14 ca kiểm thử](test-cases.md) mô tả bước thực hiện, kết quả mong đợi và kiểm thử tự động tương ứng cho từng luồng chính.

- [Đối soát và làm mới trực tiếp danh mục DSpace ngày 03/12/2026](validation/2026-12-03-dspace-reconcile.json) ghi kết quả xây dựng bước đối soát gia tăng (`scripts/reconcile_dspace.py`, khóa collector, làm mới theo `<lastmod>` giảm 23,4 lần số yêu cầu HTTP, theo dõi SHA-256 trong `book_dspace_sync`, bảo toàn biên tập quản trị và trạng thái nháp, rút bản ghi mất nguồn về nháp không xóa lịch sử), sửa lỗi hồi quy `network._client()` trong `scripts/collect_dspace.py`, kiểm thử trực tiếp trên bản sao cô lập (5.764 mục: 1 rút về nháp 404, 28 thay đổi, 187 mới, 5.539 giữ nguyên, 1 cách ly thiếu nhan đề), lập chỉ mục lại Qdrant (28.155 nguồn / 74.565 đoạn) và smoke-test Docker `compose.local.yaml`.
- [Kiểm thử trực tiếp Docker Compose đầy đủ với chế độ AI ngày 03/12/2026](validation/2026-12-03-docker-live.json) ghi kết quả chạy thực tế các biến thể `compose.yaml` (Caddy HTTPS), `compose.local.yaml`, `compose.gpu.yaml` (RTX 3060) và profile `--profile qdrant` (`qdrant/qdrant:v1.20.0`), xác minh `LLM_WARMUP=true` khi khởi động container, sửa lỗi timeout 90s lúc làm ấm GPU lạnh trong Docker, lưu cache CUDA PTX vào volume `ollama` (`CUDA_CACHE_PATH`), làm ấm trước KV prefix system prompt và kiểm thử toàn luồng trên giao diện trình duyệt.
- [Đo độ trễ RAG ấm, tra cứu danh mục quy mô đầy đủ và kiểm duyệt quản trị ngày 03/12/2026](validation/2026-12-03-rag-latency.json) ghi phép đo `mode=rag` trên `qwen3:1.7b` ấm (CPU và GPU RTX 3060), độ trễ tra cứu từ khóa/ngữ nghĩa trên 27.969 biểu ghi (74.378 đoạn vector), sửa lỗi nghẽn `MatchAny` trên Qdrant cục bộ, cơ chế làm ấm 1 token và kiểm thử trực tiếp 35/35 luồng kiểm duyệt quản trị.
- [Ổn định, cập nhật gói và kiểm thử ngày 03/12/2026](validation/2026-12-03-stabilize-update.json) ghi kết quả nâng cấp dependency, cơ chế dự phòng khi thiếu Ollama/Qdrant, ma trận 14 ca kiểm thử, hồi quy 03/11 và chạy thử Docker/AI cục bộ.
- [Tích hợp MARC ngày 15/11/2026](validation/2026-11-15-marc-integration.json) ghi kết quả nhập, kiểm thử trình duyệt, Docker, Qdrant và hội thoại khi dùng dữ liệu cục bộ.
- [Đánh giá truy xuất embedding](validation/2026-10-31-candidate-integration.json) ghi kết quả so sánh trên tập truy vấn tổng hợp cố định. Quy trình chạy lại có tại [hướng dẫn embedding thử nghiệm](candidate-runtime.md).
- [Kiểm thử truy xuất theo nhan đề và tác giả](validation/2026-10-31-retrieval-quality.json) ghi phép đo trên ảnh chụp danh mục cố định.
- [Kiểm thử biên](validation/2026-11-03-edge-cases.json) và [hồi quy phiên, gia hạn, Unicode](validation/2026-11-03-tdd-bugfixes.json) lưu kết quả và phạm vi của đợt kiểm thử ngày 03/11/2026.
- [Các bộ testcase và lệnh đánh giá](../tests/README.md) mô tả phần bao phủ, tập dữ liệu và giới hạn khi diễn giải kết quả.

Đánh giá trên máy phát triển và Docker cục bộ chưa thay thế nghiệm thu bởi thư viện hoặc kiểm thử giao dịch thật, kênh nhắn tin và triển khai trên máy chủ đích.
