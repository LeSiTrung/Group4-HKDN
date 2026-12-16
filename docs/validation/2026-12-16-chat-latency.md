# Đo thời gian trả lời của trợ lý thư viện ngày 16/12/2026

## Trải nghiệm qua API

Đo từ lúc gửi POST đến sự kiện SSE đầu tiên có nội dung trả lời, bỏ qua trạng thái đang tìm kiếm. Dùng phiên khách, cùng máy đo, mỗi địa chỉ ba lần với câu “Hướng dẫn tra cứu OPAC”. Máy đo đã gọi `/ready` trước mỗi nhóm. Số đo không bao gồm thời gian trình duyệt vẽ nội dung.

| Điểm truy cập | Trước, ms | Sau, ms | Trung vị trước → sau, ms |
| --- | --- | --- | --- |
| Laptop qua localhost | 208,6 / 159,4 / 159,1 | 105,7 / 85,6 / 107,5 | 159,4 → 105,7 |
| uth.junndung.tech | 307,2 / 503,2 / 701,6 | 297,3 / 400,3 / 644,6 | 503,2 → 400,3 |
| junndung.tech qua laptop | 534,2 / 675,3 / 733,4 | 377,9 / 579,1 / 595,7 | 675,3 → 579,1 |

Mẫu nhỏ và độ trễ mạng biến động. Chưa đo tải đồng thời. Hai lượt truy cập trực tiếp Instabox sau cập nhật mất 561,1 và 1.143,1 ms. Không có số liệu trước cập nhật vì ứng dụng cũ không phản hồi.

Câu “Thư viện tổ chức lớp hướng dẫn khai thác cơ sở dữ liệu thế nào?” trên laptop trước đây cần gọi mô hình, mất 13.377,2 ms lần đầu và 226,8 ms khi lặp lại. Sau cập nhật, FAQ trả lời trong 398,6 và 91,0 ms. Kết quả này phản ánh việc chọn được hướng dẫn có sẵn, không đo tốc độ sinh văn bản của mô hình.

Câu hỏi gồm quên mật khẩu OPAC và tải ebook trên tên miền chính trả về hai nguồn sau 2.950,5 ms. Khi khởi động lại laptop, `/ready` trên tên miền chính chuyển sang Instabox rồi trở lại laptop. Hai máy báo cùng mã cụm. Chưa kiểm tra ghi dữ liệu tài khoản thật trong lúc chuyển máy.

## Kiểm tra độc lập

- 33 câu cố định, 231 lượt sau khi làm nóng, không gọi mô hình từ xa. Trung vị và p95 lần lượt là 0,430 và 1,594 ms cho truy xuất, 8,828 và 13,463 ms cho trả lời cục bộ. Mã băm kết quả giữ nguyên so với trước tối ưu.
- 15 cặp truy vấn MiniLM ONNX giữ nguyên nguồn và đoạn văn. Trung vị lần đầu 7,001 ms, lặp lại 1,244 ms.
- Trên cùng kết nối Supabase, trung vị của bảy lượt kiểm tra rồi đọc phiên bản là 82,5 ms, chỉ đọc phiên bản là 40,2 ms.
- Bộ đánh giá truy xuất đạt 20/20 ở vị trí đầu và 20/20 về trích nguồn khi chat. Kết quả chỉ áp dụng cho bộ câu hỏi đã thử.
- 1.847 kiểm thử backend, 272 frontend và 12 Worker đạt. Vite build thành công. Kiểm tra giao diện chat bằng Chrome và WebKit ở chiều rộng 320, 390 và 1.440 px.

## Chạy lại từ thư mục gốc với môi trường Python của backend

```powershell
python scripts/benchmark_faq.py
python scripts/benchmark_faq.py --embedding-export training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json
python scripts/evaluate_retrieval.py --chat
python scripts/benchmark_chat_stream.py http://127.0.0.1:18092 https://uth.junndung.tech https://junndung.tech --repeat 3
```
