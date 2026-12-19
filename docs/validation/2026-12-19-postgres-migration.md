# Diễn tập nhập dữ liệu vào PostgreSQL 16

Ngày 19/12/2026, thử trên PostgreSQL 16 Alpine cục bộ, dữ liệu tạm. FastAPI có thể đọc và ghi trực tiếp PostgreSQL khi bật cấu hình thử nghiệm. SQLite vẫn là mặc định.

## Mốc SQLite trước chuyển đổi

Chạy `scripts/benchmark_isolated.py` với 2.500 sách mô phỏng và ba yêu cầu làm nóng. Mỗi mức tải có 50 yêu cầu khách qua loopback, tắt vector và LLM. Số luồng là giới hạn đồng thời.

| Luồng | Thành công | p50 (ms) | p95 (ms) |
|---:|---:|---:|---:|
| 10 | 50/50 | 72,34 | 125,34 |
| 50 | 50/50 | 264,29 | 336,54 |

Đây là mốc SQLite trước khi thêm chế độ PostgreSQL trực tiếp. Kết quả đo lại nằm ở cuối tài liệu.

## Diễn tập trên môi trường riêng

Dùng môi trường Python đã cài `backend/requirements-dev.txt`. Đặt `UTH_MIGRATION_TARGET` thành DSN PostgreSQL thử nghiệm có quyền tạo schema. Dùng kết nối trực tiếp. Schema `uth_library` phải chưa tồn tại. Chọn một trong hai nguồn sau.

- Với SQLite v4 độc lập, chạy `python scripts/migrate_to_postgres.py --sqlite <đường-dẫn-bản-sao> --dry-run`.
- Với HA, đặt `UTH_DATABASE_URL` thành DSN của kho nguồn rồi chạy `python scripts/migrate_to_postgres.py --shared --dry-run`. Công cụ đọc một snapshot nhất quán từ `uth_sync` và từ chối bản SQLite projection.

Bỏ `--dry-run` để lưu kết quả vào đích thử nghiệm. Cả hai chế độ đều đối chiếu từng bảng sau chuyển kiểu, bao gồm số lần xuất hiện của các hàng trùng nhau. Lỗi sẽ rollback cả schema mới. Thời gian thiếu thông tin múi giờ được hiểu là UTC. Dữ liệu nguồn bao gồm phiên đăng nhập và token nếu có, nên chỉ dùng nguồn giả lập hoặc đã ẩn danh khi thử nghiệm.

Công cụ bỏ qua cache `vector_sync:*`, chỉ mục FTS5 và bộ đếm `catalog_revision`. Hàng đợi preview tạm, heartbeat và trạng thái điều phối HA nằm ngoài 30 bảng được nhập. Khi chuyển thật cần xử lý các tác vụ đang chạy, đồng bộ thay đổi phát sinh sau snapshot và dựng lại chỉ mục.

## Kết quả

- Đã nhập 2.500 sách mô phỏng, 17 mục FAQ và 1 bản ghi metadata bằng CLI.
- Đã dùng `pg_dump -Fc -n uth_library` và `pg_restore --exit-on-error` vào database trống khác. Nội dung 30 bảng ứng dụng cùng bảng phiên bản Alembic khớp sau khôi phục.
- Kiểm thử `tests/test_postgres_migration.py` dùng `UTH_TEST_PG` có quyền tạo database tạm. Bao gồm hai nguồn, ID sau xóa, dữ liệu liên kết, từ chối ghi đè, rollback và chạy thử.


## Giai đoạn 3 — FastAPI dùng PostgreSQL trực tiếp

1. Dùng môi trường staging riêng. Nếu đã nhập ở phiên bản `0001_library` hoặc `0002_runtime`, sao lưu bằng `pg_dump -Fc -n uth_library` và thử khôi phục vào database trống. Đặt `UTH_MIGRATION_TARGET`, chạy `python scripts/migrate_to_postgres.py --upgrade --dry-run`, rồi chạy lại với `--upgrade`. Với đích mới, lệnh nhập ở trên đã nâng thẳng lên `head` (`0004_outbox`, bao gồm `0002_runtime`, `0003_search` và `0004_outbox`).
2. Dùng tài khoản riêng cho FastAPI có quyền `USAGE` trên schema `uth_library` (và schema chứa extension `pg_trgm`), quyền dùng các sequence, đọc toàn bộ bảng và ghi các bảng nghiệp vụ, `previews`, `catalog_revision`, `book_search`, `knowledge_search`, `runtime_nodes`, `vector_outbox`, `vector_sync_state`. Đặt `UTH_POSTGRES_URL` trỏ đến đích. Bỏ `UTH_DATABASE_URL` của HA cũ và tắt `UTH_DEFENSE_DEMO`. Chọn thư mục `DATA_DIR` riêng. Mỗi tiến trình mở mặc định 2–10 kết nối (tùy chỉnh qua `UTH_POSTGRES_POOL_MIN`/`UTH_POSTGRES_POOL_MAX`, `compose.postgres.yaml` đặt `4–10`). Ứng dụng từ chối schema sai phiên bản (`EXPECTED_REVISION = "0004_outbox"`).
3. Để trống `UTH_NODE` khi chạy một máy. Với hai máy, đặt lần lượt `instabox` và `laptop`, cấu hình cookie bảo mật và origin HTTPS của hệ thống. Chỉ instabox chạy lịch crawl và gửi thư. Kiểm tra `/health` và đối chiếu trường `cluster` trên `/ready` của hai máy.
4. Thử tạo tài khoản, tra cứu, lưu hội thoại, đặt bản sách cuối cùng từ hai máy và đọc lại preview. Không dùng nút sao lưu SQLite cho PostgreSQL. Sao lưu ngoài ứng dụng bằng `pg_dump` và kiểm tra khôi phục với `pg_restore --exit-on-error`.
5. Muốn quay lại nguồn cũ sau diễn tập, dừng các tiến trình thử nghiệm và khôi phục cấu hình ban đầu. Hai kho không đồng bộ hai chiều. Nếu đã nhận ghi thật, cần chặn ghi và đối soát các thay đổi mới trước khi chuyển ngược.

### Đánh giá ngoại tuyến

Đã khởi động FastAPI bằng biến môi trường trên dữ liệu tạm. Cả `/health` và `/ready` trả HTTP 200, không tạo `library.sqlite3` trong thư mục chạy. Sau khi khôi phục schema `0002_runtime` vào database trống, nội dung 34 bảng khớp hoàn toàn (30 bảng nghiệp vụ, 3 bảng phục vụ vận hành và 1 bảng Alembic). Trigger cập nhật phiên bản danh mục hoạt động sau khôi phục.

Đặt `UTH_TEST_PG` trỏ đến PostgreSQL thử nghiệm có quyền tạo database. Chạy `python scripts/evaluate_rag_quality.py --profile public-faqs --postgres` và `python scripts/benchmark_isolated.py --postgres`. Bỏ `--postgres` để đo SQLite. Mỗi lệnh PostgreSQL tạo rồi xóa database tạm. Đều tắt LLM và vector.

Cả hai hệ đạt 92/92 ca FAQ, gồm 55/55 ca kiểm tra trích dẫn và 36/36 ca cần từ chối hoặc hỏi lại.

| Hệ lưu trữ | Luồng | Thành công | p50 (ms) | p95 (ms) |
|---|---:|---:|---:|---:|
| SQLite | 10 | 50/50 | 75,30 | 116,15 |
| PostgreSQL 16 | 10 | 50/50 | 113,84 | 175,08 |
| SQLite | 50 | 50/50 | 289,36 | 376,72 |
| PostgreSQL 16 | 50 | 50/50 | 414,57 | 481,70 |

Nguồn là một lượt chạy nối tiếp trên máy phát triển ở mốc `0002_runtime` với cùng cấu hình tải như mốc SQLite, trong lúc pytest chạy nền. PostgreSQL chạy trong Docker qua TCP. Chưa thể suy ra năng lực phục vụ thực tế.

## Giai đoạn 4 — Tìm kiếm `0003_search`, Outbox `0004_outbox` và triển khai `compose.postgres.yaml`

- **Di trú `0003_search`:** Bật `pg_trgm`, tạo bảng đồng bộ `book_search` và `knowledge_search` cùng chỉ mục GIN (`tsvector`, `isbns`, `gin_trgm_ops`) và trigger giữ đồng bộ khi `books`, `book_marc`, `knowledge` thay đổi; bổ sung tìm kiếm lai Weighted RRF (`ENABLE_HYBRID_SEARCH`, `RRF_*`).
- **Di trú `0004_outbox`:** Bổ sung `runtime_nodes` (heartbeat hai máy), `vector_outbox` (`FOR UPDATE SKIP LOCKED`, backoff và API quản trị `/api/admin/outbox/process|retry|reconcile`), và `vector_sync_state` (dấu vân tay + alias Qdrant `QDRANT_USE_ALIASES`).
- **Công cụ xác minh & quay lui:** `scripts/verify_postgres_migration.py` kiểm tra revision `0004_outbox`, `pg_trgm`, 9 chỉ mục bắt buộc, `search_drift == 0`, tồn kho không quá hạn mức và đồng nhất sequence/dữ liệu với nguồn `--shared` hoặc `--sqlite`. `scripts/export_postgres_snapshot.py` xuất ngược schema `uth_library` thành bản chụp SQLite v4 (đã loại bỏ `sessions`, `channel_tokens`, OTP `study_mail` và dựng lại `books_fts`).
- **Đóng gói & kiểm thử:** Bổ sung `compose.postgres.yaml`, kiểm tra hợp lệ hóa trong `.github/workflows/verify.yml`, cập nhật `scripts/ha-laptop.ps1` hỗ trợ `UTH_POSTGRES_URL` / `-Managed -DirectPostgres`, và mở rộng bộ kiểm thử PostgreSQL (`tests/test_postgres_search_and_outbox.py`). Xem quy trình chuyển đổi chi tiết tại [deploy/cloudflare/HA.md](../../deploy/cloudflare/HA.md).
