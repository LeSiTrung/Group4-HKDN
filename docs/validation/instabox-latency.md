# Độ trễ PostgreSQL trên Instabox, 21/12/2026

So sánh bản `6e7da2f` với bản tối ưu trên cùng máy. [Từng mẫu và trung vị](instabox-latency.json) tính bằng ms. Đo bản cũ trước rồi tới bản mới. Cỡ mẫu nhỏ, không dùng để kết luận p95 khi đồng tải, thời gian sinh câu trả lời hay mức Disk IO Balance.

| Phép đo | Cũ | Mới |
|---|---:|---:|
| Instabox · query_one SELECT 1 | 174,55 | 174,93 |
| Instabox · giao dịch đọc SELECT 1 | 869,48 | 349,32 |
| Instabox · hàm xử lý /health | 1.044,50 | 175,42 |
| Instabox · ba lần đọc trong giao dịch | 1.219,81 | 699,62 |
| Local · /api/admin/runtime | 1.552,23 | 818,60 |
| Local · /health | 1.181,31 | 201,70 |
| Local · /ready | 186,84 | 185,94 |
| Local · /api/catalog?q=python | 201,28 | 200,79 |

Trên Instabox, tiến trình Python riêng gọi từng hàm 7 lần với PostgreSQL thật, pool một kết nối. Ba lần đọc gồm SELECT 1, trạng thái hai máy và thống kê outbox. Kiểm tra health trực tiếp, bỏ qua HTTP và khởi động dịch vụ, dùng trạng thái vector giả và bỏ ZALO_APP_ID trong tiến trình đo. Cả hai bản đều trả đúng 44 mục tri thức. Giữ các mẫu có kiểm tra kết nối định kỳ.

Một lượt đi về đã mất khoảng 175 ms. Gửi BEGIN và các SET LOCAL cùng câu lệnh đầu tiên trong pipeline tránh đồng bộ nhiều lần. COMMIT chỉ được xếp hàng khi khối xử lý kết thúc bình thường. Thử lỗi SQL, ràng buộc hoãn đến commit, ngoại lệ trước và sau fetch, chế độ chỉ đọc và tái sử dụng kết nối trong `tests/test_postgres_migration.py`. Health dùng truy vấn đếm một lượt và chỉ xét token lưu trong DB khi webhook có đủ cấu hình. Không lưu đệm tồn kho hoặc bỏ kiểm tra quyền.

## Tái lập thử nghiệm local

Dùng Python 3.11, dependency phát triển của backend và PostgreSQL 16 riêng trên loopback, tài khoản thử có quyền tạo DB. Đặt UTH_TEST_PG trỏ tới máy thử, tuyệt đối không dùng đường hầm tới hệ thống thật. Script tạo và bỏ một database tên ngẫu nhiên. Chép cùng script vào thư mục scripts của bản giải nén từ git archive 6e7da2f để đo đối chứng. Chạy trong từng thư mục với tên đầu ra mới.

```powershell
$env:UTH_BENCHMARK_DISPOSABLE_PG = '1'
python scripts/benchmark_pg_latency.py --delay-ms 174 --output latency.json
```

Proxy trì hoãn phản hồi PostgreSQL 174 ms. TestClient dùng một đầu sách, một mục tri thức, phiên quản trị giả và kiểm tra khách nhận 401. Mỗi đường dẫn khởi động một lần rồi đo 5 yêu cầu nối tiếp. Tắt vector, LLM và nạp trước danh mục. Không có Cloudflare, trình duyệt hoặc chi phí hiển thị trang. Đây là phép đo bổ sung độc lập với cổng nghiệm thu 50 người.
