# Kiểm thử thu hồi nguồn FAQ, 19/12/2026

Tiếp nối thread Codex “Kiểm tra tiến trình và dự án”, trên nhánh
`fix/library-stability-20261219`. Mốc trước tối ưu là `7c43115`; ảnh chụp đo
cũ đối chiếu trùng mã định tuyến FAQ, corpus và fixture của mốc này. Kết quả
sau tối ưu là của working tree trên cùng mốc, chưa triển khai.

## Kết quả

Đo qua `/api/chat/stream`, đọc nguồn ở sự kiện `done`. Mỗi câu được tính
số URL kỳ vọng tìm thấy / số URL kỳ vọng; lấy trung bình theo nhóm.
Không đổi câu hỏi, nhãn hay tài liệu. SQLite tạm và PostgreSQL 16 cô lập
cho các kết quả trùng nhau:

| Chế độ | Câu dùng để tinh chỉnh (24) | Câu đối chứng (48) |
| --- | ---: | ---: |
| Bản gốc, cấu hình vector và Ollama cục bộ | 39,58% | 94,10% |
| Phần sửa từ thread cũ, đo lại trước khi vá thêm | 100% | 94,10% |
| Bản cuối, cấu hình vector và Ollama cục bộ | 100% | 96,18% |
| Bản cuối, tắt vector và mô hình sinh | 100% | 94,10% |

Trên nhóm 24, số URL trả thêm so với nhãn giảm từ 8 xuống 2; URL thêm
không mặc nhiên là sai. Nhóm 24 đã được xem khi sửa nên không phải bài
đánh giá độc lập. Trong 48 câu đối chứng đã xem kết quả, `ind-lib-08` được
dùng để chẩn đoán và vá thêm, không còn độc lập với bản cuối. Con số
96,18% không phải ước lượng khả năng tổng quát. Hai hệ quản trị cho cùng
kết quả; mức tăng đến từ định tuyến FAQ/chọn nguồn, không phải bằng chứng
PostgreSQL tự cho chất lượng cao hơn SQLite.

## Ca hồi quy phát hiện và sửa thêm

Trước vá, câu vừa hỏi phí trả trễ vừa hỏi hạn mượn lần sau chuyển sang
hướng dẫn OPAC hoặc chỉ nêu một nguồn. Sau vá, khi corpus có đúng hai
hướng dẫn tương ứng ở trạng thái chưa xác nhận, chatbot trích cả hai và
trả `needs_confirmation`. Không tự chọn phí, tính tiền phải trả hay
khẳng định hạn mượn. Hai ca mới thất bại trước vá và đạt sau vá.

Còn thiếu nguồn kỳ vọng ở `ind-lib-01` (phòng đọc + mượn mang về),
`ind-lib-04` (tập huấn + tài nguyên), `ind-lib-05` (OPAC AND/OR + lọc năm)
và `ind-lib-09` (đối chiếu lịch mở cửa). Chế độ offline còn thiếu
`ind-lib-11` (truy cập ProQuest ngoài trường). Không thay đổi nhãn để
xóa các ca còn trượt.

## Kiểm thử và giới hạn

- 266/266 ca frontend-independent/backend về FAQ, chính sách, chat
  stream, ngày giờ, dữ liệu thư viện, tra cứu mượn và hội thoại đạt.
- Hồ sơ `public-faqs` đạt 92/92 trên mỗi hệ CSDL, gồm 55/55 kiểm trích dẫn
  và 36/36 kiểm không khẳng định khi thiếu căn cứ; các nhóm có thể giao nhau.
- Lượt full suite cũ bị dừng trước phần tổng kết và log có hai dấu F
  nhưng không có tên ca, nên không gọi full suite đã xanh. Lượt này chỉ
  chạy các nhóm chức năng nêu trên; không thử trên production.
- Benchmark nhóm 24/48 dùng corpus công khai đã seed và app TestClient;
  PostgreSQL là database tạo riêng trên Docker loopback. Cấu hình
  vector dùng ONNX INT8, Ollama loopback `qwen3:1.7b`. Hồ sơ 92 ca tách
  biệt với hai nhóm 24/48. Không suy ra thời gian hoặc chất lượng production.

## Kiểm tra tích hợp trực tiếp trên main

Các số phía trên mô tả nhánh làm việc. Để kiểm tra bản có thể nhập vào
main, tách hai worktree cùng từ `267035f`. Bản ứng viên chỉ áp phần FAQ,
kiểm thử và fixture 24 câu, không gộp các commit khác của nhánh làm việc.
Cùng bộ câu hỏi, corpus và cấu hình chạy tuần tự trên từng worktree:

| Chế độ | 24 câu: main → ứng viên | 48 câu: main → ứng viên |
| --- | ---: | ---: |
| Tắt vector và mô hình | 47,92% → 100% | 94,10% → 96,18% |
| Vector và Ollama cục bộ | 43,75% → 100% | 94,10% → 96,18% |

Trên cả SQLite và PostgreSQL, không câu nào trong 72 câu có recall thấp
hơn main. Số URL ngoài nhãn giảm 9 → 2 ở nhóm 24; ở nhóm 48 không đổi
(3 offline, 4 ở cấu hình vector/Ollama). Cả hai cấu hình trên main ứng
viên còn thiếu một phần nguồn ở `ind-lib-01`, `ind-lib-04`, `ind-lib-05`
và `ind-lib-09`. Phần đánh giá độc lập vẫn cần tập câu hỏi mới.

Kiểm thử rộng trước phát hành bắt được 3 ca hỏi dạng tài liệu của một
biểu ghi riêng bị đẩy nhầm sang FAQ chung. Đã giữ các truy vấn tra sách
có trường thư mục ở luồng tra cứu và xác nhận lại cả ba ca. Thay đổi
này không làm giảm thu hồi nguồn ở bất kỳ câu nào.

Bản main đối chứng đạt 1.867 ca backend. Bản ứng viên cuối đạt 1.878 ca
backend trong cùng phạm vi chức năng, chạy theo 5 nhóm tệp, có
PostgreSQL và OCR tiếng Việt. Phạm vi loại các ca mô phỏng khai thác và
có 1 ca deselected; các số không đại diện cho kiểm thử bảo mật. Kiểm
thử giao diện đạt 297/297 và build production thành công. Hồ sơ 92 ca
FAQ vẫn đạt 92/92 cho mỗi CSDL.
