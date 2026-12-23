# ADR-0001: Một tiến trình Uvicorn, SQLite WAL + FTS5 và Qdrant cục bộ

## Trạng thái

Phần cơ sở dữ liệu (SQLite, FTS5) thay thế bởi [ADR-0006](0006-postgresql-only.md) từ ngày 23/12/2026. Quyết định chạy một tiến trình và dùng Qdrant cục bộ vẫn còn hiệu lực.

Nội dung dưới đây giữ nguyên như lúc quyết định. Các tệp và công cụ SQLite được nhắc tới không còn trong kho mã.

## Ngày

2026-10-29 (cập nhật bổ sung cấu hình Qdrant độc lập và FTS5 đến 2026-12-03)

## Bối cảnh

Hệ thống phục vụ tra cứu danh mục (~28.000 biểu ghi OPAC/DSpace), kho tri thức FAQ, lịch sử hội thoại theo tài khoản, mượn trả nội bộ và quản trị trên một máy chủ đơn hoặc Docker Compose cục bộ với chi phí vận hành tối thiểu và không phụ thuộc dịch vụ đám mây trả phí.

Các yêu cầu bắt buộc:
- Giao dịch ACID nguyên tử cho phiên đăng nhập, lịch sử hội thoại, sổ chống gửi lặp (`renewals`, `channel_events`) và tồn kho mượn trả (`catalog_loans`, `catalog_stock`).
- Tìm kiếm toàn văn tiếng Việt không dấu/có dấu nhanh trên toàn bộ danh mục sách (`books` + `book_marc`).
- Quy trình sao lưu nhất quán khi ứng dụng đang chạy (`app.cli backup`) và khôi phục ngoại tuyến an toàn (`scripts/restore.py`).
- Chỉ mục vectơ có thể tái tạo hoàn toàn từ dữ liệu gốc mà không mất dữ liệu nghiệp vụ.

## Quyết định

Chạy ứng dụng dưới dạng **một tiến trình Uvicorn** (`--workers 1`) kết hợp:
- **SQLite ở chế độ WAL** (`PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`) làm nguồn sự thật duy nhất (schema hiện tại `SCHEMA_VERSION = 4` tại `connection.py`).
- **SQLite FTS5** (`books_fts` với tokenizer `unicode61 remove_diacritics 2 tokenchars '+#_'` và bộ trigger tự đồng bộ) cho tìm từ khóa nhanh và giữ chính xác các chủ đề như `C`, `C++`, `C#`.
- **Qdrant cục bộ** lưu trong `DATA_DIR/vectors` theo mặc định, có đường nâng cấp sang dịch vụ **Qdrant độc lập** (`--profile qdrant`, `QDRANT_URL=http://qdrant:6333`) khi vượt 100.000 đoạn vectơ.

## Các phương án đã cân nhắc

### PostgreSQL + pgvector
- **Ưu điểm**: Hỗ trợ nhiều worker ghi đồng thời và mở rộng ngang tốt hơn.
- **Nhược điểm**: Tăng độ phức tạp cài đặt trên máy Windows phát triển, thêm dịch vụ phải sao lưu/nâng cấp riêng và làm phức tạp kịch bản phân phối ảnh chụp danh mục công khai (`prepare_candidate.py`).
- **Lý do chưa chọn**: Quy mô đồ án và triển khai đơn máy chủ chưa cần cụm phân tán; chi phí vận hành vượt lợi ích hiện tại.

### Nhiều worker Uvicorn dùng chung Qdrant cục bộ
- **Ưu điểm**: Tận dụng nhiều nhân CPU cho luồng HTTP Python.
- **Nhược điểm**: Qdrant local khóa tệp theo tiến trình; nhiều worker hoặc chạy CLI `app.cli index` song song sẽ gây tranh chấp khóa hoặc hỏng chỉ mục. Giới hạn tần suất và bộ đệm trong bộ nhớ cũng không đồng bộ giữa các tiến trình.
- **Lý do loại**: Không an toàn với Qdrant cục bộ và trạng thái trong tiến trình hiện tại.

## Hệ quả

- **Tích cực**: Cài đặt và chạy thử cực gọn trên Windows, Linux và Docker; sao lưu nhất quán qua SQLite Backup API mà không cần dừng API; chỉ mục vectơ hỏng có thể dựng lại từ SQLite.
- **Ràng buộc vận hành**:
  - Tuyệt đối không bật `--workers > 1`, `--reload` trên môi trường phục vụ, hoặc gắn chung volume Qdrant cục bộ cho nhiều tiến trình API.
  - Phải dừng API trước khi chạy `python -m app.cli index` ở chế độ Qdrant cục bộ; khi API đang chạy, dựng lại chỉ mục qua quản trị hoặc chuyển sang `--profile qdrant`.
  - Mở rộng đa máy chủ trong tương lai sẽ cần ADR mới để tách CSDL, bộ giới hạn tần suất và hàng đợi nền ra khỏi tiến trình ứng dụng.
