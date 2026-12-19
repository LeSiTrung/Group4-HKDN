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


## Tiếp tục: cho tải lớn, tồn kho và OCR

HEAD mã đã kiểm `53e0e2494d451c790d18c7aeae95e7ab8414eecc`; commit tài liệu chỉ thêm chứng cứ. Không sửa máy phục vụ hoặc bản Codex. [Báo cáo](docs/validation/2026-12-20-stability-round.md), [A/B](docs/validation/UTH-Do-HTTP-AB-391c74a-ae737ee.md), [ma trận](docs/validation/api-route-matrix.csv).

| Mã | Tiêu chí | Trạng thái |
| --- | --- | --- |
| API-P0-1 / API-P0-2 | Từng API có quan sát thành công và migration hồi quy | **Đạt fixture**: 116/116; 478 chức năng + 27 PostgreSQL/Shared; 0 skip, 3 ngoài phạm vi. PostgreSQL 16.16 loopback dừng. |
| API-P0-3 | Hai ca OCR vie bỏ qua trước được thực thi với ngôn ngữ thật | **Đạt fixture** 2/2 trong 478 test, `REQUIRE_VIE_OCR=1`; còn kiểm tài liệu được phép ở staging. |
| API-P1-4 | Cổng tra cứu mặc định mọi lượt p95 ≤500 ms, 50 khách | **Chưa đạt trên cloud**: bản `ae737ee` 2/4 lượt; 1.600/1.600 HTTP 200, SHA giống. Chưa phải phép đo staging và không dùng tải hỗn hợp thay cổng. |
| API-P1-5 | Tránh đọc lặp dữ liệu tồn kho, không làm sai lượng có sẵn | **Đạt cục bộ** `43bbda4`: PostgreSQL 8→1 câu SQL tồn kho/2→1 giao dịch lọc + trang; SQLite 8→3 và chi tiết 4→2. Không thay độ mới, quyền hay bài tra cứu mặc định. |
| API-P2-2 | Đổi trang đúng focus và giữ kết quả khi lỗi | **Đạt cục bộ** `53e0e24`: 338/338 Vitest, build 104 module, Edge 390/1366 qua fixture. |

Lệnh cuối: `scripts/audit_api_fixture_routes.py` với whitelist kiểm chức năng, `REQUIRE_VIE_OCR=1`; nhóm mô phỏng PostgreSQL + migration/Shared; full frontend Vitest, Vite build, Edge loopback của đúng mã. Ruff/Git diff sạch. Không còn tiến trình test hoặc PostgreSQL đang chạy trong cửa sổ này. Tiếp: tách máy phát tải và staging, đo giới hạn p95 và soak theo API-P1-4; không tự giảm ngưỡng hoặc phát hành.


## Chuẩn bị nhánh kiểm thử trước phát hành

Windows clone trực tiếp team remote cho thấy `origin/main` là `391c74a`, không lệch lịch sử so với ứng viên đã kiểm `a3b3eb1`. Bản gốc phục vụ không thay đổi. Nhánh `uth-release-candidate-20261220` chỉ dành cho CI và review; không phải phê duyệt merge hoặc deploy.

Lượt Windows cô lập: 46 smoke backend đạt (1 ngoài phạm vi), 25/25 frontend, Vite production 104 module, kiểm danh sách publish/diff chính sách đóng góp đều đạt. Cây mã runtime, tests và scripts không đổi từ `a3b3eb1`; commit này chỉ lưu đánh giá. Xem [biên bản release candidate](docs/validation/2026-12-20-release-candidate.md). Sau push, tra workflow Verify theo đúng SHA. Production vẫn chưa đạt: cổng p95 từng lượt, staging 24–72 giờ, diễn tập restore/rollback, Qdrant/AI tích hợp chưa xác minh.
