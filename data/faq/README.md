# FAQ thư viện

`library.json` là bộ dữ liệu khởi đầu. `public-library-2026-10-31.json` bổ sung 10 mục `KnowledgeInput` có URL và ngày đối chiếu. `reviewed_public` đánh dấu nguồn công khai đã được đọc. `needs_confirmation` đánh dấu nội dung cần thư viện xác nhận trước khi áp dụng. Chỉ điền người xác nhận và ngày hiệu lực khi có bằng chứng.

Nhập rõ ràng bằng `python -m app.cli import-knowledge ../data/faq/public-library-2026-10-31.json` từ backend. Lệnh không ghi đè câu hỏi/nguồn đã có hoặc tự công bố lại nội dung quản trị đã rút. Kho cũ không tự thay đổi khi chuyển sang phiên bản khác hoặc khởi động lại.
Không đưa dữ liệu cá nhân hoặc tài liệu chưa được phép sử dụng vào repository.

## Nội dung bổ sung đã rà soát ngày 01/11/2026

`public-library-2026-11-01.json` bổ sung bốn mục được rà soát thủ công. Các mục gồm hỗ trợ xuất bản, hướng dẫn sử dụng thư viện, thông báo đồng phục có ghi ngày và lịch phục vụ được diễn đạt khác trong hướng dẫn 33 trang tại thư mục `2024/11` của LIC. Ở mốc này, lịch và quy định đồng phục mang trạng thái `needs_confirmation`. Các nguồn giờ phục vụ được hiển thị cùng nhau cho đến khi có lịch xác nhận theo ngày và cơ sở. Trang có URL `photo-scan` được diễn giải theo nội dung hướng dẫn sử dụng thư viện trên trang.

Sao lưu dữ liệu cục bộ trước khi chạy `app.cli import-knowledge`. Khi nhập lại, lệnh bỏ qua bốn mục đã có và giữ nguyên chỉnh sửa hoặc trạng thái rút công bố. Gói chỉ chứa bản tóm tắt đã duyệt. [Bằng chứng nguồn và mã băm](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-01-data-container.json)

## Đối chiếu LIC ngày 12/11/2026

Gói `public-library-2026-11-12.json` bổ sung đầu mối xác nhận giờ phục vụ, địa chỉ từ mục Thư viện các cơ sở trên trang chủ và bản tóm tắt chính sách mượn liên thư viện UTH–Đại học Bách khoa. Các trang địa chỉ và liên hệ được xem trực tiếp. Nội dung PDF được đối chiếu từ bản lưu có SHA-256 khớp. [Trang chủ LIC](https://lic.ut.edu.vn/), [trang liên hệ](https://lic.ut.edu.vn/lien-he/), [chính sách mượn liên thư viện](https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf).

Trang đào tạo vẫn liên kết hướng dẫn trong thư mục `2024/11`. Trang 12 của bản lưu ghi lịch chung, trong khi bản `2022/10` tách giờ theo cơ sở. Mục Tin tức và các trang cơ sở được rà chưa cung cấp lịch mới hơn kèm hiệu lực. Chatbot hiển thị lịch tham khảo cùng kênh liên hệ và ưu tiên lịch đã xác nhận trong bảng `schedules` khi có bản ghi phù hợp. [Trang đào tạo LIC](https://lic.ut.edu.vn/dich-vu-thu-vien/photo-scan-tai-lieu/), [Tin tức LIC](https://lic.ut.edu.vn/category/tin-tuc/).

Từ thư mục `backend`, nhập gói bằng `python -m app.cli import-knowledge ../data/faq/public-library-2026-11-12.json` sau khi sao lưu. Có thể chạy lại lệnh để kiểm tra các mục đã nhập.

Sau khi khung giờ chung được xác nhận cho chatbot, câu hỏi giờ phục vụ dùng trang 12 của bản 2024/11. Lịch đã nhập trong Quản trị → Lịch phục vụ được ưu tiên theo cơ sở và ngày được hỏi. Bản 2022/10 vẫn nằm trong kho nguồn tham khảo.

## Câu hỏi thực tế ngày 16/12/2026

[Gói 10 câu hỏi](public-library-2026-12-16.json) gồm bảy tình huống sử dụng thư viện và ba thao tác trên DSpace. Mỗi mục có cách hỏi thay thế, từ khóa và nguồn. Các mục này dựa trên nội dung công khai được lập chỉ mục, chưa được thủ thư xác nhận trực tiếp.

- [Nội quy thư viện](https://lic.ut.edu.vn/noi-quy-thu-vien/) quy định thẻ sử dụng, vật dụng trong phòng đọc, cách trả sách tại chỗ, kiểm tra sách và báo sự cố máy tính.
- [Quy định mượn trả](https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/) nêu yêu cầu dùng thẻ của mình. Nội dung bồi thường giữ trạng thái `needs_confirmation` vì các trang nêu cách tính khác nhau.
- [Hướng dẫn DSpace](https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf) mô tả đăng ký ở trang 1–2, bộ sưu tập ở trang 3 và đăng nhập để xem tài liệu ở trang 7.

Với SQLite độc lập, sao lưu và chạy `python -m app.cli import-knowledge ../data/faq/public-library-2026-12-16.json` từ backend. Với hai máy dùng chung PostgreSQL, chỉ nhập một lần qua kho chung. Không chạy CLI SQLite trên bản sao cục bộ của kho chung.
