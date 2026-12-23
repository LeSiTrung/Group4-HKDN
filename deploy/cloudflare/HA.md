# Dự phòng khi máy chủ chính ngừng hoạt động

Website chạy trên **một máy chủ chính** với PostgreSQL và Qdrant ngay trên máy đó. Tài liệu này mô tả cách thêm một máy dự phòng dùng chung cơ sở dữ liệu. Không bắt buộc thực hiện khi chỉ có một máy.

## Nguyên tắc

- **Một cơ sở dữ liệu PostgreSQL dùng chung.** Cả hai máy đặt `UTH_POSTGRES_URL` tới cùng một máy chủ, qua TLS với `sslmode=verify-full`. Máy dự phòng không giữ bản sao dữ liệu riêng. Khi PostgreSQL ngừng, cả hai máy trả 503 thay vì ghi riêng.
- **Mỗi máy một tiến trình ứng dụng, một thư mục `DATA_DIR` và một chỉ mục Qdrant riêng.** Đặt `UTH_NODE=instabox` hoặc `UTH_NODE=laptop`, cùng `COOKIE_SECURE=true` và `ALLOWED_ORIGINS` đúng tên miền HTTPS.
- **Chỉ một máy rút hàng đợi vectơ.** Đặt `ENABLE_OUTBOX_WORKER=true` trên máy chủ chính và `false` trên máy dự phòng. Chỉ bật ở cả hai khi chúng trỏ tới cùng một máy chủ Qdrant.
- **Chỉ máy chủ chính** gửi thư nhắc và thu thập định kỳ.
- **Tài khoản chạy ứng dụng** chỉ cần quyền trên bảng, sequence và hàm trong schema `uth_library`, cùng quyền dùng schema chứa `pg_trgm`. Việc nâng schema dùng tài khoản riêng có quyền cao hơn.

Không đưa chuỗi kết nối vào Git, dòng lệnh hay Worker.

## Thêm máy dự phòng Windows

1. Sao lưu theo [hướng dẫn vận hành](../../docs/operations.md#sao-lưu). Dùng cùng phiên bản mã nguồn trên hai máy.
2. Tạo hoặc nâng schema một lần bằng `python -m app.cli init-db` từ thư mục `backend`.
3. Trên máy dự phòng, build giao diện rồi đặt `UTH_POSTGRES_URL` và chạy `./scripts/ha-laptop.ps1`. Để chạy bằng tác vụ Windows, lưu chuỗi kết nối đã mã hóa DPAPI tại `%LOCALAPPDATA%\uth-library-ha\postgres.dpapi` và dùng `./scripts/ha-laptop.ps1 -Managed`.
4. Kiểm tra `/ready` của hai máy cùng trả `status=ready`, cùng `cluster` và đúng `node`. Hai máy gửi tín hiệu mỗi 10 giây, quá 35 giây sẽ bị đánh dấu mất tín hiệu trong trang quản trị.
5. Đặt `UTH_CLUSTER` bằng mã `cluster` ở bước trên, `UTH_PRIMARY_ORIGIN` là máy được ưu tiên, cùng `CLOUDFLARE_ACCOUNT_ID` và `CLOUDFLARE_API_TOKEN` có quyền sửa Worker. Chạy `node deploy/cloudflare/release.mjs --auto`. Công cụ kiểm tra cả hai nguồn trước khi chuyển và khôi phục phiên bản trước nếu kiểm tra thất bại.

## Cách Worker chuyển hướng

- Worker gửi yêu cầu tới máy ưu tiên. Khi máy đó không sẵn sàng, Worker dùng máy còn lại và chờ tăng dần 30, 120, 300 rồi 600 giây trước khi thử lại máy ưu tiên. Trạng thái sẵn sàng của yêu cầu đọc được nhớ 10 giây (`UTH_READY_CACHE_MS`).
- Header `X-UTH-Cluster` ngăn Worker gửi yêu cầu tới máy nối nhầm cơ sở dữ liệu.
- Worker chỉ thử lại yêu cầu đọc. Khi mất phản hồi của một thao tác ghi, kiểm tra trạng thái trước khi gửi lại.
- Để chỉ dùng máy chủ chính, chạy `node deploy/cloudflare/release.mjs --instabox`.

## Diễn tập

- Đăng nhập bằng tài khoản thử, xem header `X-UTH-Origin`, tắt ứng dụng ở máy ưu tiên, tải lại trang và tìm một cuốn sách, rồi bật lại.
- `python scripts/rehearse_failover.py` mô phỏng hai máy và Worker trong các container riêng.
- `node --test deploy/cloudflare/worker.test.mjs` và `python -m pytest tests/test_postgres_search_and_outbox.py` với `UTH_TEST_PG` trỏ vào máy chủ PostgreSQL thử. Không dùng cơ sở dữ liệu đang phục vụ để kiểm thử.

## Bảo trì

- `python scripts/pg_ops_maintenance.py prune` liệt kê phiên hết hạn, sự kiện kênh cũ, lô nhập cũ và hàng đợi đã xong. Thêm `--apply` để dọn.
- `python scripts/pg_ops_maintenance.py health-check --url https://junndung.tech --disk-path /` kiểm tra dịch vụ và dung lượng đĩa.
- `bash scripts/cleanup_instabox_docker.sh` liệt kê ảnh Docker cũ, luôn giữ ảnh đang chạy và hai ảnh gần nhất. Thêm `--apply` để xóa.
- Khi Qdrant lệch hoặc lỗi, hệ thống tự dùng tìm kiếm từ khóa. Dùng **Thử lại lỗi** hoặc **Đối soát Qdrant** trong trang quản trị sau khi Qdrant hoạt động lại. Đặt `ENABLE_HYBRID_SEARCH=false` nếu cần tắt hẳn phần vectơ.

Quy trình khôi phục và quay lui nằm trong [hướng dẫn vận hành](../../docs/operations.md#khôi-phục-và-quay-lui).
