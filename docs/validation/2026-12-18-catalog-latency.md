# Đo độ trễ tra cứu ngày 18/12/2026

## Hội thoại khách trên phiên bản đang chạy

Dùng scripts/benchmark_chat_stream.py (hàm probe), mỗi câu 3 lần liên tiếp, không chạy song song. Đo từ lúc gửi tới lúc có nội dung trả lời đầu tiên. Các lượt này trả nội dung ở sự kiện done. Máy chủ phục vụ là laptop. Hai nhóm được đo lần lượt nên có thể có ảnh hưởng của bộ nhớ đệm.

| Câu hỏi | Nội bộ trung vị (ms) | junndung.tech trung vị (ms) | Khoảng trên tên miền (ms) |
|---|---:|---:|---:|
| Thư viện mở cửa lúc mấy giờ? | 156 | 650 | 535–716 |
| Tìm 3 cuốn sách tiếng Anh về Logistics | 875 | 1.303 | 1.249–1.314 |
| Tôi có thể gia hạn sách bằng cách nào? | 273 | 909 | 799–1.008 |

Câu gia hạn trả về needs_confirmation. Lần tìm Logistics đầu trên laptop mất 3.992 ms, hai lần tiếp theo mất 875 và 705 ms. Chưa đủ mẫu để kết luận về việc khởi động nguội hoặc tải đồng thời.

## Thử riêng filter_records trên mã nguồn cục bộ

Dùng search_local với truy vấn logistics, 2.359 bản ghi công khai. Chạy 10 lượt mỗi cấu hình, tính trung vị theo perf_counter, bao gồm lấy danh sách ID. Không tính đọc cơ sở dữ liệu, FTS, xếp hạng lại, suy luận hoặc mạng. Các lượt lặp được hưởng lợi từ cache. Đối chiếu SHA-256 của danh sách ID theo thứ tự trước và sau (ghi 12 ký tự đầu).

| Điều kiện | Trước (ms) | Sau (ms) | Số kết quả | SHA-256 |
|---|---:|---:|---:|---|
| language=en | 136,958 | 10,466 | 286 | 8b47c1da8794 |
| subject=logistics | 266,098 | 4,090 | 2.178 | 512272dbac8c |
| publisher=giao thong | 152,523 | 8,578 | 582 | c3dce3c91f9f |
| campus=1 | 140,102 | 12,775 | 0 | 4f53cda18c2b |
| Không lọc | 132,252 | 0,098 | 2.359 | 1b3a1d10390b |

## Kế hoạch từ lần đo ban đầu

1. Đo riêng thời gian kiểm tra /ready trong Worker, chuyển tiếp tới máy chủ, đồng bộ PostgreSQL và xử lý câu hỏi. Trên tên miền, sự kiện retrieving đến sau khoảng 404–587 ms. Chưa thể quy toàn bộ thời gian này cho Cloudflare.
2. Thử làm nóng chỉ mục tra cứu sau khi máy chủ sẵn sàng. So sánh lần đầu và các lần lặp với nhiều chủ đề khác nhau, theo dõi RAM.
3. Sau khi triển khai, đo lại trên cùng máy chủ với ít nhất 30 lượt mỗi nhóm. Ghi p50, p95, lỗi, nguồn và thứ tự kết quả. Kiểm thử đồng thời trên môi trường thử nghiệm riêng.

## Triển khai và kiểm tra cục bộ

- Worker sử dụng lại kết quả kiểm tra thành công tối đa hai giây cho GET/HEAD ở trang chủ, tài nguyên tĩnh và danh mục trong cùng tiến trình, cùng cụm và máy chủ. Yêu cầu chat, quản trị và ghi vẫn kiểm tra mới. Không lưu nội dung trả lời ở Worker. Header Server-Timing ghi thời gian chọn máy (ready) và chờ phản hồi từ máy (upstream), tính tới lúc nhận header, không phải toàn bộ luồng chat.
- CATALOG_WARMUP=true chạy tìm kiếm Logistics trong nền. Có thể tắt bằng false. Bảng quản trị hiển thị trạng thái cùng số liệu CPU, RAM, p50/p95 của HTTP và riêng chat. Mẫu chat đo toàn bộ yêu cầu ở backend, bao gồm truyền luồng, không đo thời điểm người dùng thấy chữ đầu tiên. Các số liệu thuộc máy đang trả lời, không cộng gộp hai máy.
- Psycopg pipeline gom lệnh trong giao dịch. Kiểm tra phiên bản, thời hạn câu lệnh, kiểm soát xung đột ghi và khôi phục khi lỗi vẫn được thực hiện. Đã kiểm tra trên PostgreSQL 16 tạm, chưa đo qua pooler Supabase.
- Bộ nhớ đệm trong tiến trình giữ tối đa 256 câu trả lời công khai đủ điều kiện, khóa theo nội dung và thông tin nguồn. Dữ liệu xuất bản được đọc lại trước khi dùng. Không dùng lịch sử hoặc tài khoản làm khóa.

### Tái lập thử tải

Chạy từ thư mục gốc với môi trường Python của backend.

```sh
python scripts/benchmark_isolated.py --output tmp/load.json
```

Ứng dụng thử dùng SQLite tạm, dữ liệu khởi tạo và 2.500 sách mô phỏng. Ba yêu cầu làm nóng không tính vào kết quả. Mỗi đợt gửi 50 yêu cầu xen kẽ hỏi hướng dẫn, tra cứu Python và hỏi năm xuất bản. Số luồng là giới hạn đồng thời, không phải số phiên đăng nhập độc lập.

| Luồng | Đạt | p50 | p95 | Lâu nhất |
|---|---:|---:|---:|---:|
| 10 | 50/50 | 63,40 ms | 97,64 ms | 114,75 ms |
| 50 | 50/50 | 258,09 ms | 342,67 ms | 351,80 ms |

Đây là lần chạy cuối. Qua ba lần chạy, p95 ở 50 luồng dao động từ 343 đến 406 ms. Chưa bao gồm mạng công cộng, xác thực cá nhân, PostgreSQL từ xa, vector và Ollama. Không dùng kết quả này làm cam kết tốc độ trên junndung.tech.
