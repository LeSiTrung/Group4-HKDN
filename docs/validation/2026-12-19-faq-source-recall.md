# Thu hồi nguồn FAQ ngày 19–20/12/2026

So với bản SQLite tại `7c43115`, bản mới dùng PostgreSQL 16 tăng tỷ lệ
thu hồi nguồn trung bình trên 24 câu diễn đạt mới từ **39,58% lên 100%**.
Chạy bản mới trên SQLite cũng đạt 100%. Cải thiện đến từ cách chọn FAQ
và ghép nguồn cho từng ý. Đổi hệ quản trị riêng lẻ không làm tăng điểm.

## Kết quả trên dữ liệu thử nghiệm

| Cấu hình | 24 câu mới | 48 câu còn lại | Cả 72 câu | Số câu đủ nguồn |
| --- | ---: | ---: | ---: | ---: |
| Bản gốc, vector và Ollama | 39,58% | 94,10% | 75,93% | 52/72 |
| Bản mới, vector và Ollama | 100% | 96,18% | 97,45% | 68/72 |
| Bản mới, tắt vector và mô hình sinh | 100% | 94,10% | 96,06% | 67/72 |

Trong từng cấu hình, SQLite và PostgreSQL cho cùng điểm. Trên nhóm 24,
số câu đủ nguồn tăng từ 9 lên 24. Số URL ngoài nhãn giảm từ 8 xuống 2
(`hv2-10` và `hv2-20`). URL ngoài nhãn có thể vẫn liên quan.
Khi bật vector và Ollama, không câu nào giảm tỷ lệ thu hồi so với bản gốc.

Điểm này đo độ phủ URL, không đánh giá toàn bộ nội dung. Hai hướng dẫn
có thể dùng chung một URL. Vì vậy kiểm thử API còn kiểm tra nội dung
từng ý và trạng thái cần xác nhận đối với quy định chưa được duyệt.
Nhóm 24 và câu `ind-lib-08` đã được dùng để tinh chỉnh. Từ lần đo này,
coi các câu đó là ca hồi quy, không dùng để ước lượng độc lập chất lượng
trên câu hỏi chưa gặp. Câu hỏi và nhãn gốc được giữ nguyên.

## Các ca cần lưu ý

- Khi hỏi cả phí trả trễ và hạn mượn, chatbot dẫn hai quy định và yêu cầu
  xác nhận, không tự chọn mức phí khi dữ liệu chưa thống nhất.
- Khi hỏi định dạng một cuốn sách cụ thể, chatbot tra bản ghi sách.
  Hướng dẫn lọc bản in và bản số chỉ áp dụng khi có ý định lọc hoặc chọn.
- Còn thiếu nguồn ở `ind-lib-01` (phòng đọc và mượn về), `ind-lib-04`
  (tập huấn và tài nguyên), `ind-lib-05` (OPAC AND/OR và lọc năm),
  `ind-lib-09` (đối chiếu giờ mở cửa). Khi tắt vector và mô hình sinh,
  `ind-lib-11` (ProQuest ngoài trường) cũng thiếu nguồn.

## Cách đo và kiểm thử

Dùng TestClient với 44 FAQ công khai, SQLite tạm và PostgreSQL 16 riêng
trên Docker loopback. Đo một lượt mỗi cấu hình với nhóm
`all_pooled_with_v2` trong `scripts/evaluate_ablation.py`. Lấy tập URL
từ sự kiện `done` của `/api/chat/stream`. Với mỗi câu, chia số URL kỳ vọng
tìm thấy cho số URL kỳ vọng phân biệt, rồi lấy trung bình các câu.
Cấu hình có vector dùng Qdrant cục bộ, ONNX INT8 và Ollama `qwen3:1.7b`.
Không dùng dữ liệu sản xuất.

Hồ sơ `public-faqs` đạt 92/92 trên mỗi hệ, gồm 55/55 kiểm tra trích dẫn
và 36/36 kiểm tra tránh khẳng định khi thiếu căn cứ. Để chạy lại,
dùng môi trường Python của backend và đặt `UTH_TEST_PG` trỏ đến
PostgreSQL thử nghiệm có quyền tạo cơ sở dữ liệu.

~~~sh
python -m pytest -q tests/test_multi_source_faq.py tests/test_reader_quality_gaps.py
python scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/quality-sqlite.json
python scripts/evaluate_rag_quality.py --postgres --profile public-faqs --output tmp/quality-postgres.json
~~~

Lượt pytest toàn dự án nạp mã trước khi sửa bộ lọc OPAC và số dòng tham
chiếu trong báo cáo kiểm thử. Kết quả là 2.278 ca đạt và 4 ca lỗi.
Chạy lại bốn tệp chứa các ca lỗi trên bản cuối đạt 162/162, gồm cả bốn
ca trên. Đây là kết quả của hai lượt chạy.

## Cập nhật ngày 20/12 sau mốc `0d82393`

Đo lại cùng 72 câu trên SQLite và PostgreSQL 16. Cả hai đạt **72/72
câu đủ nguồn, tỷ lệ thu hồi 100%** khi bật vector và Ollama cũng như
khi tắt cả hai. Tổng số URL ngoài nhãn là 6 khi bật và 5 khi tắt.
Bốn câu `ind-lib-01`, `04`, `05`, `09` và câu `ind-lib-11` đã được dùng để
tinh chỉnh, nên kết quả này chỉ dùng để kiểm tra hồi quy.

Chatbot ghép nguồn về sử dụng phòng đọc với mượn tại quầy, lớp tập huấn
với hướng dẫn từng cơ sở dữ liệu, trường tra cứu với toán tử và bộ lọc OPAC.
Khi đối chiếu giờ hiện hành, chatbot dẫn cả hai tài liệu lịch cũ và thông
báo ngoài giờ. Với ProQuest tại nhà, chatbot dẫn cả hướng dẫn sử dụng và
điều kiện mạng. Hai trường hợp cuối vẫn yêu cầu xác nhận.
