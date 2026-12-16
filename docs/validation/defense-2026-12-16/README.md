# Kiểm thử trình diễn trên laptop ngày 16/12/2026

Chạy cục bộ trên Windows. Hai kho trình diễn tách biệt với Instabox. Đã khôi phục thử trên thư mục rỗng, kiểm tra tính toàn vẹn SQLite và đối chiếu 27.969 sách trong FTS5, 34 FAQ, 0 tài khoản và 0 phiên. Bản sao nguồn riêng chỉ chứa bảng sách công khai. Chế độ này không chạy Ollama, vector hoặc kết nối mượn trả chính thức.

## Kết quả

| Phạm vi | Kết quả |
| --- | --- |
| pytest toàn bộ tại thời điểm bắt đầu | 1.810 đạt, 2 bỏ qua do đường dẫn Tesseract, 0 lỗi |
| pytest bổ sung sau chỉnh sửa | 114 đạt, gồm hai ca OCR tiếng Việt và bảy ca thêm sau khi bắt đầu lượt toàn bộ |
| Frontend | 272/272, build thành công |
| Worker | 7/7, kiểm tra tách cookie, chuyển hướng và không gửi lại thao tác ghi |
| Hỏi đáp ngoại tuyến | 49/49 hội thoại, [92/92 kịch bản chất lượng](quality.md) |
| Chrome ở 390 và 1.440 px | Đạt luồng góc học tập, OCR, bản nháp và nhập tệp có xung đột trong môi trường quản trị tạm |
| Kiểm tra máy chủ trên laptop | 6/6 ở mỗi cổng, thử Worker bằng cách nối trực tiếp đến ứng dụng cổng 18092 |
| Khôi phục | Kiểm tra giữ sổ giao dịch, thu hồi phiên, từ chối tệp hỏng và ghi đè đều đạt |

Các lượt pytest có phần trùng nhau. Lần thu thập cuối ghi nhận 1.819 ca. Cảnh báo Starlette về thư viện HTTP dùng cho TestClient vẫn còn. Docker Desktop không chạy nên chưa tái lập bước dựng ảnh Linux trên máy này.

## Đo tải cục bộ

[Nhật ký 80 yêu cầu](load.json) gồm ba dạng truy vấn lặp lại sau khởi động. Có 20 yêu cầu ở mỗi mức. Không có lỗi. Đã chạy đồng thời với bộ kiểm thử khác, số đo phụ thuộc tải của máy.

| Đồng thời | Đạt | p50 (ms) | p95 (ms) |
| ---: | ---: | ---: | ---: |
| 1 | 20 | 19,27 | 24,47 |
| 5 | 20 | 58,73 | 99,83 |
| 10 | 20 | 85,11 | 135,28 |
| 20 | 20 | 117,36 | 161,71 |

Lệnh tái lập khi bản cục bộ đang chạy từ thư mục gốc

```powershell
backend/.venv/Scripts/python scripts/benchmark_load.py --base-url http://127.0.0.1:18091 --concurrency 1 5 10 20 --requests 20 --output tmp/load.json
```

Không dùng phép đo ngắn này để suy ra số người dùng đồng thời ngoài Internet. Chưa đo đường truyền Cloudflare Tunnel thật.

## Nguồn bổ trợ

[So sánh FAQ](faq.md) ghi nhận biến thể multi tìm đủ nguồn trong ba vị trí đầu ở 13/13 câu so với 10/13 trước đó. Ba tình huống đã được dùng để chỉnh quy tắc là tra cứu OPAC không có kết quả, quên mật khẩu và truy cập cơ sở dữ liệu ngoài trường. Đây là kiểm tra hồi quy. Chưa có tập độc lập mới để kết luận độ chính xác chung. API còn được thử bằng ba cách diễn đạt khác, gồm yêu cầu giữ trạng thái cần xác nhận về quyền truy cập ProQuest.

## Phạm vi triển khai

Xem [hướng dẫn chuyển máy chủ](../../../deploy/cloudflare/README.md). Chưa phát hành Worker mới, chưa tạo đường hầm công khai hoặc chuyển lưu lượng tên miền. Việc kiểm tra kết nối giữa Worker và ứng dụng dùng máy chủ thật trên loopback và giả lập đường truyền. Phiên thử đã được xóa.

Lúc 14 giờ 28 ngày 16/12/2026 (Việt Nam), tên miền chính trả HTTP 503 với mã machine_cooldown và Retry-After 606 giây. Sau thời hạn đó, lúc 14 giờ 38, /ready trả HTTP 200 và cả tám phép kiểm tra tên miền đều đạt trên phiên bản Instabox hiện hành.
