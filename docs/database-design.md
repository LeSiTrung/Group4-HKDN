# Dữ liệu và khôi phục

Tra cứu bảng, khóa và bước nâng cấp trong [mã khởi tạo SQLite](../backend/app/database/connection.py). [Các ca kiểm thử lưu trữ](../tests/test_storage.py) kiểm tra việc mở kho cũ và từ chối bản sao lưu không tương thích.

Khi chuyển máy hoặc nâng cấp, chọn đúng kho SQLite của đơn vị, sao lưu trước và thử phục hồi sang thư mục riêng. Bản sao lưu chứa email, lịch sử hội thoại và giao dịch. Đơn vị vận hành quyết định ai được đọc và lưu trong bao lâu. Xem [hướng dẫn vận hành](operations.md) để sao lưu và phục hồi, [hướng dẫn RAG](rag-pipeline.md) để dựng lại chỉ mục tìm kiếm.
