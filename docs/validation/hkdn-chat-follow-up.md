# Hồi quy chatbot · tiếp nối PR #6

Đối chứng Git `01225e9d9af76a6369265e35a4d532bce69a3ba1`; phần mã tích hợp `26d07ec035860355d55ab024cffbc9cbc755bb2d`. Mọi test dùng dữ liệu tổng hợp hoặc FAQ công khai trong máy thử riêng; không sửa production, đo staging, chạy soak hay chấm tập giữ kín.

## Thay đổi giữ lại

1. Câu ngắn hỏi về ảnh chụp/bản in thẻ hoặc học viên cao học chỉ kế thừa chủ đề khi câu hỏi vừa trước đó nói rõ thẻ điện tử trên app UTH. [Hướng dẫn Phòng Đào tạo](https://daotao.ut.edu.vn/huong-dan-su-dung-the-sinh-vien-dien-tu-uth/) nêu diện áp dụng và cách xuất trình trực tiếp, không xác nhận ảnh chụp hoặc tất cả nhóm người học. Chatbot hướng dẫn hỏi [LIC](https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/) thay vì khẳng định.
2. Khi bạn đọc sửa ngày lễ dương lịch bằng ngày có đủ năm trong lượt tiếp theo, giữ đúng cơ sở và giờ liên quan; không áp giờ thường hay suy đoán lịch riêng. Chỉ dùng lại ý định giờ phục vụ vừa được bạn đọc nêu, không nhập nhằng với ngày trong câu hỏi về tài liệu hoặc thư viện số.
3. HTTP 503 có mã tạm nghỉ/máy chủ chưa sẵn sàng và thời gian chờ hợp lệ dùng cùng một mốc chờ cho thông báo và nút gửi. Vẫn soạn được, không tự gửi lại, không tự gửi lời nhắc từ biểu ghi, không biến lỗi HTTP khác thành thời gian chờ. Không thay cách xử lý hoặc đăng nhập phía máy chủ.
4. Hai nhánh phát hiện câu hỏi phí quá hạn/phòng học nhóm chỉ đọc kho tri thức khi nhận diện đúng ý định. Một câu ngoài phạm vi đã xác minh qua cả JSON và SSE giảm từ một lần đọc kho FAQ mỗi request xuống không lần nào, giữ câu trả lời và nguồn. Không thêm cache, không bỏ đọc dữ liệu hiện hành khi cần trả lời.

## Bằng chứng và giới hạn

- 104 ca backend chức năng chọn lọc, 367/367 Vitest và kiểm tra mã nguồn đạt; Vite build đạt. Smoke Chromium dùng API mock đạt cả 1440 px bàn phím và 390 px cảm ứng: không có POST trong thời gian chờ hay tự động khi hết hạn, gửi lại bằng tay giữ nội dung gốc đã sửa.
- Ma trận độc lập ở đúng `26d07ec`: 8/12 kỳ vọng ở baseline, 12/12 trên candidate (ảnh/bản in, nhóm cao học và sửa ngày); 14/14 payload JSON giống hoàn chỉnh sự kiện SSE `done` ở mỗi bản. Hai tài khoản giả cho thấy hội thoại và nguồn lưu đúng giữa JSON/SSE sau khi loại ID sinh tự động. Đây là ca chọn lọc, không phải độ chính xác chung hoặc chất lượng LLM.
- Hai thử nghiệm **không đưa vào mã cuối**:
  - Bỏ xếp hạng từ khóa lần hai: 5 cặp xen kẽ, TestClient/SQLite với 128 mục mẫu, 400 HTTP 200 đo và 80 khởi động, nguồn và toàn bộ JSON khớp. Trung vị p95 giữa các lượt JSON **19,29 → 24,92 ms**, SSE **23,44 → 26,85 ms**. Có giảm một lần xếp hạng ở ca đích nhưng không chứng minh giảm độ trễ; đã hoàn nguyên.
  - Gộp revision và FAQ PostgreSQL khi lạnh: PG 16.16 tạm, 576 HTTP loopback và payload khớp. Dù bớt một query khi lạnh, p95 khi đã nóng tăng ở cả 4 cặp, trung vị **8,89 → 11,17 ms**; không hợp nhất. Không coi các kết quả là SLA hay tốc độ của Ollama/production.
- Còn thiếu: câu gộp ngày lễ và VNeID có thể chỉ trả lời phần đầu; ngày âm lịch chưa có lịch theo ngày/cơ sở đã xác minh. Không tuyên bố hết lỗi, không thay nhãn bộ câu hỏi, không cập nhật kết luận production.

[Verify push #95](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50601272052) và [Verify PR #96](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50601274555) đều xanh 3/3 job ở `01225e9`. Với commit mới phải xem [Checks của PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) theo đúng SHA.

## Tiếp nối: hỏi giờ ngày lễ và giấy tờ trong cùng tin nhắn

So với `4536bdcae4da10371e525a2ac8aad6835870dc8a`, mã `e78c582b056d657baa8b8c25eb785ec25c8c5e44` sửa trường hợp câu hai ý rõ ràng bị trả lời thiếu:

- Tách một câu về **giờ phục vụ ngày lễ dương lịch** ở cơ sở UTH đã nhận diện và một câu về **VNeID hoặc thẻ trên app UTH**. Dùng lại các quy tắc hiện hành của từng mục, trả theo thứ tự hỏi, giữ nguồn riêng. Lịch đặc biệt cần thông báo riêng theo đúng cơ sở và ngày; không dùng giờ ngày thường để suy ra.
- VNeID vẫn cần xác nhận. [Hướng dẫn của Phòng Đào tạo UTH](https://daotao.ut.edu.vn/huong-dan-su-dung-the-sinh-vien-dien-tu-uth/) nói về thẻ mở trực tiếp trên app, còn [quy định của LIC](https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/) không thêm xác nhận thay thẻ bằng VNeID. Nếu ngày/thứ mâu thuẫn, chatbot hỏi lại ở mục giờ và vẫn giữ lời hướng dẫn có nguồn ở mục thẻ.
- 116 ca backend chức năng đạt. Hai test frontend chọn lọc về nhãn chưa xác nhận và hiển thị nguồn đạt; frontend không đổi. Kiểm độc lập các câu mẫu JSON/SSE, thứ tự/nguồn, đối chứng và lưu cuộc trò chuyện của tài khoản giả.
- Ca ghép đã kiểm giữ 1 truy vấn lịch và giảm truy vấn FAQ 1→0; không gọi mô hình hay vector ở nhánh mới. Đây là số lượt đọc trên fixture, không phải p95 hoặc tốc độ production. Không có cache mới.
- Không áp bộ tách khi người dùng đang sửa/phủ định chủ đề hoặc hỏi thư viện khác. Không tuyên bố đã xử lý mọi câu ghép: “không hỏi giờ, chỉ hỏi VNeID” và ghép lịch ngày thường–thẻ vẫn cần cải thiện theo đúng ngữ cảnh.

[Verify push #97](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50602650950) và [Verify PR #98](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50602653083) đều đạt 3/3 ở `4536bdc`. Xem [Checks của PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) cho từng SHA mới; không có thay đổi trạng thái production.
