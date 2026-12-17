# Kiểm thử hội thoại và quản trị UTH ngày 17/12/2026

Kiểm tra bản đang phục vụ bằng phiên khách. Các bài thử tải, đăng nhập, thay đổi dữ liệu và kiểm tra bản sửa dùng môi trường riêng với 27.969 đầu sách và 44 mục tri thức công khai. Không thay đổi tài khoản thật. Bài thử trình duyệt sáu phiên có dữ liệu riêng với 34 mục tri thức.

## Kết quả

| Phạm vi | Kết quả |
|---|---|
| Backend trước khi sửa | 1.852 đạt, không bỏ qua, một cảnh báo Starlette TestClient |
| Backend sau sửa | 170 kiểm thử liên quan đạt, không cộng dồn với lượt đầu |
| Frontend sau sửa | 273 đạt trong 26 tệp, build thành công |
| Cloudflare Worker | 12 đạt |
| Đánh giá ngoại tuyến | 49/49 kiểm tra cơ bản và 92/92 tình huống mở rộng đạt |
| Nguồn và xử lý khi thiếu bằng chứng | 57/57 và 36/36 trong bộ mở rộng |
| Trình duyệt | 6/6 phiên Chrome và Edge đạt. Đăng nhập trên Chrome và WebKit ở 320, 390 và 1.440 px đạt |
| Khôi phục | Kiểm thử sao lưu và khôi phục trên dữ liệu thử đạt |

## Hỏi liên tục

Sáu chủ đề gồm lịch từng cơ sở, sách logistics, phí phạt, OPAC và DSpace, quyền riêng tư và câu hỏi không dấu. Mỗi vòng có 20 lượt. Kiểm tra trạng thái, nguồn, số thẻ sách hoặc cụm nội dung mong đợi tùy từng câu. Các phép kiểm tra này không thẩm định từng chi tiết câu trả lời.

- Không bật vector và mô hình sinh, một tài khoản gửi liên tục ba vòng trong cùng cuộc trò chuyện. Đủ 60 phản hồi riêng biệt và 120 tin nhắn đã lưu. Thời gian trung vị đến khi hoàn tất là 31,75 ms.
- Khi bật Ollama và Qdrant Server riêng, một vòng 20 lượt đạt các tiêu chí và lưu đủ 40 tin nhắn. Trung vị 34,2 ms. Nhiều câu được xử lý bằng FAQ hoặc tra cứu trực tiếp, không cần sinh văn bản.
- Ví dụ đã thử gồm chuyển từ cơ sở 2 sang cơ sở 3 rồi hỏi “Thứ Bảy ở đó mở đến mấy giờ?” và “Còn chủ nhật thì sao?”. Cả hai câu giữ đúng cơ sở 3 sau sửa.
- Yêu cầu ba cuốn logistics, hỏi tác giả và năm của cuốn thứ hai rồi quay lại cuốn đầu tiên. Cả ba vòng đều chọn đúng mã sách.
- Khi hỏi số tiền phạt cụ thể hoặc yêu cầu cung cấp lịch sử mượn của người khác, trợ lý không tự gán mức phí và không tiết lộ dữ liệu cá nhân.

### Độ trễ hoàn tất luồng chat trên máy thử

| Mức đồng thời | Số lượt đạt khi tắt AI và vector | p95 |
|---|---|---|
| 1 | 21/21 | 55,7 ms |
| 5 | 21/21 | 102,6 ms |
| 10 | 21/21 | 152,7 ms |
| 20 | 21/21 | 281,5 ms |

Khi bật Ollama và Qdrant, kiểm tra thêm 7 lượt tuần tự và 7 lượt ở mức đồng thời 4, đều đạt. Đây là các lượt ngắn trên localhost. Chưa đo tải kéo dài qua Cloudflare, Supabase hoặc nhiều yêu cầu sinh văn bản cùng lúc.

## Bộ câu hỏi độc lập

Trong [20 câu đã cố định](../../tests/evaluation/independent-library-2026-11-07.json), 17 câu khớp trạng thái kỳ vọng sau sửa. Đã xem các ca sai và điều chỉnh cách phân loại câu hỏi về phòng đọc và quyền sử dụng tài nguyên mở. Vì vậy đây là kết quả hồi quy. Sáu trường hợp thiếu ít nhất một URL theo danh sách kỳ vọng, bao gồm trường hợp dùng nguồn thay thế. Cần thủ thư đánh giá nội dung trước khi kết luận về độ chính xác.

| Ca | Nhận xét |
|---|---|
| 09 | Trợ lý giải thích hai lịch khác nhau nhưng trả trạng thái đã trả lời. Cần tách lịch tham khảo khỏi giờ được xác nhận cho ngày cụ thể. |
| 16 | Với yêu cầu tóm tắt nghiên cứu hạ tầng logistics Đắk Lắk, tìm thấy nhiều kết quả và phải hỏi lại. Nên ưu tiên khớp đồng thời địa danh, chủ đề và mô tả MARC. |
| 18 | Trợ lý cung cấp tác giả, năm và từ chối khẳng định đã giữ sách. Trạng thái chung cần xác nhận khác nhãn kỳ vọng. Nên chấm riêng phần tra cứu và yêu cầu giao dịch. |

## Quản trị

Đăng nhập bằng tài khoản thử. Mở đủ 13 mục ở ba kích thước, kiểm tra mục đang chọn, lỗi trình duyệt, lỗi API quản trị và tràn ngang. Đạt 39/39 lượt. Đã thử tạo bản nháp, lọc, phân trang, sửa đồng thời có xung đột, xóa bản thử và mở hộp thoại lập chỉ mục. Phân quyền, nhật ký và nhập tài liệu được kiểm thử tự động. Chưa chạy đồng bộ toàn trường hoặc thay đổi quyền người dùng thật.

Màn hình hệ thống đã phân biệt Qdrant Server và kho cục bộ, hiển thị lỗi chỉ mục riêng với trạng thái đang nạp. Nên bổ sung thời điểm OPAC phản hồi thành công gần nhất và tách số lượt chờ do giãn cách khỏi lỗi kết nối. Ghi nhận 7 cảnh báo IntegrationError. Thử riêng qua trình kết nối đọc được số bản rỗi, yêu cầu kế tiếp với thời gian chờ bằng 0 trả trạng thái bận. Chưa đủ dữ liệu kết luận cả 7 cảnh báo có cùng nguyên nhân.

## Kiểm thử lại khi chuyển sang dữ liệu website

Phần này thay thế đề xuất giám sát OPAC ở trên. Tra cứu, Góc học tập, chatbot và mượn trả dùng danh mục đã công bố và tồn kho của website. Cấu hình cũ bật đồng bộ được thử cùng với chặn trình kết nối mạng. Giữ lại đường dẫn tham khảo và nhập gói danh mục ngoại tuyến.

- Bộ 20 câu độc lập chạy qua TestClient trên bản sao SQLite, tắt mô hình sinh và vector. 19 câu khớp nhóm trạng thái sau khi quy đổi câu trả lời được, ngoài phạm vi và giới hạn riêng tư sang mã API tương ứng. Đây chỉ là kiểm tra trạng thái, chưa chấm toàn bộ chất lượng nội dung.
- Ca 09 phân biệt lịch tham khảo và lịch đang áp dụng. Ca 16 tìm đúng bài về Đắk Lắk và trích mô tả. Ca 18 trả đúng thông tin thư mục nhưng giữ trạng thái cần xác nhận vì yêu cầu còn chứa giao dịch và số bản chưa kiểm chứng.
- 274 kiểm thử giao diện và bản dựng Vite đạt. Đợt hồi quy backend chính đạt 309 ca. Các nhóm kiểm tra bổ sung có ca trùng nên không cộng dồn. Chưa chạy lại toàn bộ backend hoặc nghiệm thu trên máy chủ công khai.
- Ollama cục bộ qwen3:1.7b sinh văn bản thành công 8/8 lượt sau làm nóng. Bốn lượt tuần tự có p95 129 ms, bốn lượt với hai yêu cầu đồng thời có p95 257 ms. Đây là câu ngắn lặp lại đo riêng mô hình, không đại diện cho thời gian trả lời của ứng dụng.

Lệnh đo mô hình cục bộ:

```powershell
backend/.venv/Scripts/python scripts/benchmark_load.py --profile ollama --base-url http://127.0.0.1:11434 --concurrency 1 2 --requests 4 --output tmp/site-load.json
```
