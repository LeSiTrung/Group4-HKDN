# Các quyết định kiến trúc (ADR)

Thư mục này ghi lại **lý do**, **bối cảnh**, **các phương án đã cân nhắc** và **hệ quả** của những quyết định thiết kế cốt lõi trong dự án Trợ lý Thư viện UTH. Mã nguồn cho biết hệ thống *đang làm gì*; ADR giúp thành viên mới và người duy trì hiểu *vì sao hệ thống được thiết kế như vậy* để tránh đảo ngược quyết định khi chưa xét đủ ràng buộc.

| Mã | Quyết định | Trạng thái | Ngày |
| --- | --- | --- | --- |
| [ADR-0001](0001-single-process-sqlite-wal-local-qdrant.md) | Một tiến trình Uvicorn, SQLite WAL + FTS5 và Qdrant cục bộ | Phần SQLite thay thế bởi ADR-0006 | 2026-10-29 |
| [ADR-0002](0002-grounded-rag-sentence-selection-fallback.md) | RAG cục bộ với Qwen3-1.7B, kiểm tra trích dẫn và dự phòng an toàn | Đã chấp nhận | 2026-11-07 |
| [ADR-0003](0003-integrated-circulation-with-lazy-opac-sync.md) | Mượn trả sách giấy tích hợp kèm đồng bộ bản rỗi OPAC tới lần mượn đầu | Đã chấp nhận | 2026-12-07 |
| [ADR-0004](0004-local-int8-onnx-embedding-export.md) | Xuất mô hình nhúng MiniLM tinh chỉnh dạng ONNX INT8 cục bộ | Bổ sung bởi ADR-0005 | 2026-11-26 |
| [ADR-0005](0005-e5-small-embedding-base.md) | Đổi mô hình nhúng gốc từ MiniLM sang multilingual-e5-small | Đã chấp nhận | 2026-12-22 |
| [ADR-0006](0006-postgresql-only.md) | PostgreSQL là cơ sở dữ liệu duy nhất | Đã chấp nhận | 2026-12-23 |

## Quy ước cập nhật ADR

- Không xóa ADR cũ; khi quyết định thay đổi, tạo ADR mới đánh số tiếp theo và cập nhật trạng thái ADR cũ thành `Thay thế bởi ADR-XXXX`.
- Chỉ lập ADR cho các quyết định khó đảo ngược hoặc ảnh hưởng liên mô-đun (lưu trữ, bảo mật, luồng RAG, mượn trả, triển khai).
