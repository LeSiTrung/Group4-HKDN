# Rà soát chất lượng ngày 16/12/2026

## Gợi ý sách

Trước đây mỗi lượt chọn ngành phải đọc và chuẩn hóa toàn bộ sách công khai chưa lưu. Phiên bản mới lọc trước bằng FTS5 trên nhan đề và chủ đề, sau đó kiểm tra lại từng cụm từ. Chỉ mục phụ giữ các bản ghi có dấu gạch dưới vì bộ tách từ của SQLite và ứng dụng xử lý ký tự này khác nhau. Một cụm từ không được ghép từ cuối nhan đề và đầu chủ đề.

Đo cục bộ với bản sao SQLite 27.969 sách trong bộ nhớ, một chủ đề Python và tủ trống. Chạy ba vòng qua sáu ngành, đảo thứ tự giữa quét toàn bộ và lọc bằng chỉ mục theo vòng. Hai cách dùng chung quy tắc đối sánh và tính điểm. Mỗi cách có 18 lần đo. Trung vị quét toàn bộ là 907 ms, dùng chỉ mục là 302 ms. Cả sáu danh sách, mỗi danh sách sáu cuốn, trùng cả thứ tự và nội dung với kết quả trước sửa trên bản sao này. Phép đo bỏ qua xác thực và mạng, chưa đo khi nhiều người dùng đồng thời.

Giao diện bỏ sách khỏi gợi ý sau khi lưu thành công và xóa gợi ý cũ khi đổi chủ đề. Theo dõi lại cùng từ khóa đã chuẩn hóa không tiêu tốn thêm hạn mức.

## Truy xuất và quản trị

Khi hai ứng viên dẫn đầu cho một ý bằng điểm, bộ ghép nhiều nguồn không tự chọn một trong hai. Màn hình so sánh đánh dấu ý cần đối chiếu. Chỉ mục BM25 được dựng một lần trong mỗi yêu cầu so sánh. Hàng đợi xác minh đọc các việc đang mở một lần trong giao dịch ghi và báo số việc vừa tạo.

Trên [bộ so sánh ngoại tuyến](faq-2026-12-15/summary.md), cách kết hợp tìm đủ nguồn trong ba vị trí đầu cho 10/13 câu đóng băng. Ba thiếu sót gồm hướng dẫn tìm theo tác giả hoặc nhan đề khi OPAC không trả kết quả, đầu mối hỗ trợ khi quên mật khẩu và hướng dẫn từng cơ sở dữ liệu khi truy cập ProQuest ngoài trường. Cần kiểm tra việc truy xuất nguồn bổ trợ trên tập câu hỏi mới trước khi đổi trọng số. Chỉ số này không đánh giá trực tiếp câu trả lời cuối cùng.

## Kiểm tra cục bộ

- 117 kiểm thử backend thuộc bảy tệp về FTS5, FAQ nhiều nguồn, truy xuất, quản trị và góc học tập đều đạt. Starlette cảnh báo về phiên bản thư viện kiểm thử HTTP.
- 270 kiểm thử frontend và 5 kiểm thử Worker đều đạt. Bản dựng frontend, Ruff với E9,F63,F7,F82 và git diff --check đều đạt.
- Bộ phát triển public-faqs đạt 92/92, trong đó 57/57 ca kiểm tra trích dẫn và 36/36 ca kiểm tra từ chối trả lời đều đạt. Các nhóm có thể giao nhau.
- Chưa chạy lại toàn bộ backend, chưa kiểm tra tải đồng thời và chưa phát hành các thay đổi này lên máy chủ.
