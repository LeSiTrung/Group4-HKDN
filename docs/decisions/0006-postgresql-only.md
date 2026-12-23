# ADR-0006: PostgreSQL là cơ sở dữ liệu duy nhất

## Trạng thái

Đã chấp nhận, thay thế phần cơ sở dữ liệu của [ADR-0001](0001-single-process-sqlite-wal-local-qdrant.md)

## Ngày

2026-12-23

## Bối cảnh

Từ ngày 19/12/2026 hệ thống đang phục vụ dùng PostgreSQL trực tiếp, nhưng mã nguồn vẫn giữ SQLite làm mặc định cho máy phát triển, bản trình diễn và kiểm thử. Hai cơ sở dữ liệu trong một ứng dụng gây ra ba vấn đề đo được:

- **Lỗi chỉ có ở PostgreSQL lọt qua kiểm thử.** Phần lớn kiểm thử chạy trên SQLite nên không thấy các lỗi sau: tra cứu một từ gõ sai như `olimpic` không ra sách nào, ô tìm kiếm của cán bộ phân biệt chữ hoa và chữ thường, hai lượt nhập cùng lúc lưu trùng một trang.
- **Mỗi tính năng phải viết hai lần.** Tìm kiếm toàn văn, khóa ghi, nâng lược đồ, sao lưu và thống kê đều có hai nhánh riêng.
- **Công cụ và tài liệu mô tả hai hệ thống khác nhau.** Người vận hành phải biết đang đứng ở nhánh nào trước khi làm theo hướng dẫn.

## Quyết định

- **Chỉ dùng PostgreSQL 16 trở lên**, schema `uth_library`, cho máy chủ, máy phát triển, bản trình diễn, kiểm thử và CI. Ứng dụng từ chối khởi động khi thiếu `UTH_POSTGRES_URL`.
- **`python -m app.cli init-db`** tạo schema hoặc nâng lên bản mới nhất bằng Alembic. Ứng dụng chỉ kiểm tra phiên bản khi khởi động, không tự thay đổi lược đồ.
- **`compose.yaml` có sẵn dịch vụ `postgres`** và bước `init-db`, nên cài mới bằng Docker không cần thêm thao tác.
- **Sao lưu bằng `pg_dump`, khôi phục vào một cơ sở dữ liệu mới.** `scripts/rehearse_postgres.py` diễn tập toàn bộ quy trình và chạy trong CI.
- **Mỗi ca kiểm thử có cơ sở dữ liệu riêng**, nhân bản từ một mẫu đã dựng sẵn trên máy chủ thử `UTH_TEST_PG`.
- **Bỏ hẳn** lớp SQLite và FTS5, kho đồng bộ hai máy `uth_sync` (`UTH_DATABASE_URL`), các công cụ chuyển đổi giữa hai kho và nút sao lưu tệp SQLite trong trang quản trị.

Hai phần còn lại của ADR-0001 vẫn giữ nguyên: một tiến trình Uvicorn, và Qdrant cục bộ làm mặc định với đường nâng cấp sang dịch vụ riêng.

## Các phương án đã cân nhắc

| Phương án | Ưu điểm | Lý do không chọn |
| --- | --- | --- |
| Giữ cả hai, chạy toàn bộ kiểm thử trên cả hai | Máy phát triển không cần Docker | Gấp đôi thời gian kiểm thử và vẫn phải viết hai nhánh cho mỗi tính năng. |
| Chỉ dùng SQLite | Cài đặt gọn nhất, nhanh khi ít người dùng | Mỗi lúc chỉ có một tiến trình ghi. Tìm gần đúng không có chỉ mục `pg_trgm`. |
| **Chỉ dùng PostgreSQL** | Thử đúng thứ đang phục vụ, một bộ công cụ, một bộ tài liệu | Phương án được chọn. |

## Hệ quả

- **Tích cực**: kiểm thử chạy trên đúng loại cơ sở dữ liệu đang phục vụ, mã nguồn và tài liệu chỉ còn một đường.
- **Ràng buộc**: máy phát triển, bản trình diễn trên laptop và CI cần một máy chủ PostgreSQL, thường là một container Docker. Lần đầu nạp 27.969 biểu ghi của bản trình diễn mất khoảng một phút, các lần sau dùng lại dữ liệu.
- **Không có đường quay về SQLite.** Muốn quay lui thì khôi phục bản `pg_dump` trước khi nâng cấp.
