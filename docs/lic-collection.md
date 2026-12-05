# Thu thập nguồn công khai LIC

Từ thư mục gốc, dùng các lệnh sau cho nguồn được thư viện cho phép. Trình thu thập HTML lưu bản chụp và tệp kiểm kê dưới `backend/runtime/lic-public`. Chạy lại với cùng đầu ra để tiếp tục, hoặc dùng `--output` mới khi cần một bản chụp riêng.

```powershell
backend/.venv/Scripts/python scripts/collect_lic.py
backend/.venv/Scripts/python scripts/collect_lic_attachments.py
```

Trình thu thập tệp đính kèm lấy PDF và DOCX cùng nguồn từ các bản chụp HTML đã chấp nhận và lưu trong `backend/runtime/lic-attachments`. Nếu HTML nằm ở thư mục khác, chỉ định thư mục `pages` bằng `--pages`. Sau khi tải, chạy công cụ với `--extract-only` trong môi trường có `pypdf` để trích lớp chữ PDF ngoại tuyến. Việc đưa nội dung vào FAQ cần bước nhập riêng.

Rà nguồn, phạm vi áp dụng và ngày hiệu lực trước khi công bố. Trích xuất bỏ trang có ví dụ đăng nhập và lọc email, nhưng cần kiểm tra thủ công trước khi dùng văn bản hoặc hình ảnh. Chính sách mượn liên thư viện áp dụng theo thỏa thuận giữa các đơn vị. Luồng mượn nội bộ dùng nguồn nghiệp vụ tương ứng.

Xem [tệp kiểm kê nguồn](../data/documents/lic-source-manifest-2026-10-31.json), [kiểm thử HTML](../tests/test_lic_collection.py) và [kiểm thử tệp đính kèm](../tests/test_lic_attachments.py).
