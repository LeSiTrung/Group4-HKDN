# Phiếu thử nghiệm với bạn đọc UTH

## Quy trình thí điểm

Mời 12–20 sinh viên tự nguyện. Giải thích rằng người tham gia được dừng bất kỳ lúc nào, dữ liệu chỉ dùng cho đánh giá đồ án, không ảnh hưởng đến học tập. Thông báo đơn vị lưu giữ và ngày xóa trước khi xin đồng ý. Không thu tên, mã sinh viên, email, lịch sử chat hoặc mật khẩu. Chỉ ghi dòng dữ liệu sau khi đồng ý. Dùng mã P001, P002… và lưu dữ liệu thật ngoài Git.

Mỗi sinh viên thực hiện một nhiệm vụ bằng danh mục A và một nhiệm vụ khác bằng trợ lý B. Đảo thứ tự AB/BA. Đảo cả đề X/Y để cân bằng phương pháp và độ khó. Lặp bốn tổ hợp AX–BY, AY–BX, BX–AY, BY–AX. Dùng chung ảnh chụp danh mục và thiết bị. Người quan sát xác minh trước hai nhan đề có trong danh mục. Nếu OPAC yêu cầu xác minh, cả hai nhóm dùng cùng nguồn cục bộ.

- X. Tìm giáo trình Python tiếng Việt có tên tác giả Trần Đăng Hưng. Nêu năm xuất bản và mở bản ghi gốc.
- Y. Tìm một tài liệu Python về giao diện có cả tkinter và PyQt5. Nêu tác giả và mở bản ghi gốc.

Bấm giờ khi đọc xong yêu cầu, dừng khi nộp kết quả hoặc sau 180 giây. Ghi số giây kể cả lần không đạt. Đánh dấu đạt nếu đúng dữ kiện và tự hoàn thành trong thời hạn. Ghi riêng việc mở đúng bản ghi. Nếu người tham gia hỏi thêm về quy định, đánh dấu sai quy định khi có phát biểu sai đã được người quan sát đối chiếu. Giá trị 0 nghĩa là không quan sát thấy lỗi, không chứng minh quy định đúng. Tách các lần mất kết nối khỏi lần đo chính và báo số lần phải thử lại.

## Phiếu sau khi dùng trợ lý

Bản diễn đạt tiếng Việt phục vụ thử nghiệm nội bộ theo [SUS của Brooke](https://uu.diva-portal.org/smash/get/diva2%3A2074135/FULLTEXT01.pdf#page=89), chưa được thẩm định bản dịch. Chọn một mức cho từng dòng từ 1 (hoàn toàn không đồng ý) đến 5 (hoàn toàn đồng ý), 3 là trung lập.

1. Tôi muốn dùng trợ lý này thường xuyên.
2. Tôi thấy hệ thống phức tạp hơn mức cần thiết.
3. Tôi thấy hệ thống dễ dùng.
4. Tôi cần người am hiểu kỹ thuật hỗ trợ mới có thể sử dụng.
5. Các chức năng phối hợp tốt với nhau.
6. Tôi thấy nhiều điểm không nhất quán khi sử dụng.
7. Tôi nghĩ đa số người dùng sẽ học cách dùng rất nhanh.
8. Tôi thấy các thao tác khá rườm rà.
9. Tôi tự tin khi sử dụng hệ thống.
10. Tôi phải học nhiều điều trước khi bắt đầu sử dụng.

## Nhập và tính điểm

Mở [phiếu ngoại tuyến](khao-sat.html) trong Chrome trên thiết bị của người quan sát. Không tải lại trang giữa buổi. Lần lượt cấp mã P001, P002, P003, P004 rồi tiếp tục tăng để cân bằng bốn tổ hợp. Sau khi đọc đề, bắt đầu bấm giờ. Nếu mất kết nối, dùng nút làm lại để bỏ lượt lỗi và tăng bộ đếm. Khi hết 180 giây phiếu tự ghi không đạt. Người quan sát nhập kết quả từng lượt và chuyển thiết bị cho người tham gia tự chấm 10 câu. Tải CSV và chuyển tệp ra khỏi thư mục tải xuống vào nơi lưu đã thông báo. Nút xóa trên trang không xóa bản tải xuống.

Trong thư mục chứa công cụ, chạy `python pilot_study.py UTH-P001.csv UTH-P002.csv` với danh sách các tệp cần gộp. Chỉ đưa vào một bản cho mỗi người. Cột de_danh_muc nhận X hoặc Y, thu_lai là tổng số lần làm lại do mất kết nối. Phiếu cũ thiếu hai cột này vẫn được tính và báo riêng số lượng thiếu. Thời gian hợp lệ lớn hơn 0 và tối đa 180 giây. Chênh lệch dương nghĩa là dùng trợ lý mất ít thời gian hơn. Đối chiếu với tỷ lệ hoàn thành vì lượt không đạt cũng được tính thời gian.

Sao chép mẫu CSV vào thư mục riêng. Cột dong_y nhận 1 khi đồng ý. Cột thu_tu nhận AB hoặc BA. Nhập các cờ đạt, mở đúng nguồn, sai quy định theo quy ước 1 có và 0 không. Giữ nguyên thứ tự SUS1–SUS10. Chạy `python scripts/pilot_study.py duong-dan-phieu.csv`. Điểm SUS bằng tổng đóng góp của mười mục nhân 2,5. Mục lẻ lấy mức chọn trừ 1, mục chẵn lấy 5 trừ mức chọn. Điểm nằm trong khoảng 0–100 và không biểu thị phần trăm số người hài lòng.

Công bố số cặp, thứ tự, các trường hợp loại, trung vị thời gian mỗi cách và trung vị chênh lệch từng cặp. Nêu tỷ lệ thành công cạnh thời gian. Không suy rộng mẫu thuận tiện cho toàn trường. Chưa có kết quả khảo sát thật.
