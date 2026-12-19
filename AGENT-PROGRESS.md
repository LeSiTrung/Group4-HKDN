# Checkpoint tối ưu API UTH

Đầu vào sạch: `391c74acb108298daa519d5a9e56638e13d0b94a`, từ native Codex **Kiểm tra tiến trình và dự án**. Nhánh cục bộ cloud `uth-api-perf-20261220`, không có remote. Không nhập đè bản tích hợp trước; không thay checkout Windows, không push hay deploy. Xem [báo cáo](docs/validation/2026-12-20-api-performance-review.md).

| Mã | Tiêu chí | Tình trạng / bước tới |
| --- | --- | --- |
| API-P0-1 | Kiểm kê METHOD+route thực, đánh dấu test thành công có bằng chứng | **Đạt fixture**: 116/116 có 2xx/3xx trong test pass; 467 + 1 + 26 = 494 ca đạt, 2 skip OCR vie và 3 ngoài phạm vi. Ma trận chỉ có metadata đã làm sạch. |
| API-P0-2 | Giữ hợp đồng và PostgreSQL rollback | **Đạt cục bộ**: 26 test PostgreSQL/Shared, migrations/rollback, Qdrant local và các nhóm API thay đổi. Chưa mở staging. |
| API-P1-1 | Loại truy vấn đếm admin trùng mà không cache hay đổi quyền | **Đạt** `e508f4d`: 3→2 / 4→3 câu đọc, parity JSON 15 fixture. |
| API-P1-2 | Gộp kiểm quota, giữ tiền kiểm và kiểm giao dịch | **Đạt** `f9ab727`: 4→2 / 7→2, JSON/SSE. Tiếp đo TTFT với AI thật. |
| API-P1-3 | Lấy tin theo 10 chủ đề qua ít lượt DB, giữ thứ tự và dữ liệu mới | **Đạt cục bộ** `d798a27`: 20→2 SQL; 721,86→130,66 ms qua proxy ~30 ms cho bước tin, không đổi SQLite. |
| API-P1-4 | p95 ≤500 ms khi 50 khách trên staging, kiểm bao phủ dữ liệu thật được phép | **Chưa xác minh**, không lấy p50 hoặc fixture để thay cổng. Chạy sau khi có staging riêng. |
| API-P2-1 | Checkpoint lệnh chạy, dữ liệu, SHA hoặc giới hạn | **Đạt**: báo cáo, ma trận và gói Git. Không chứa DSN hoặc tài khoản thật. |

Phiên cuối chạy `scripts/audit_api_fixture_routes.py` với bộ ca chức năng cho phép; PostgreSQL 16.16 TCP loopback đã dừng. Lệnh Git kiểm `git diff --check` và `git status --short --branch`. Không có công việc nền hay benchmark đang chạy. Tiếp từ API-P1-4 và thử OCR `vie` tại môi trường riêng khi điều kiện đủ. Không chạy Codex CLI.
