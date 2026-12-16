# Chạy junndung.tech trên laptop và Instabox

Worker ở chế độ `auto` ưu tiên `uth.junndung.tech` (Tunnel → `http://127.0.0.1:18092`). Máy thứ hai là Instabox. Chế độ `--laptop` cũ chỉ dành cho demo riêng, dùng cookie khác.

## Vận hành sau khi chuyển đổi ngày 16/12/2026

- Mở [trạng thái website](https://junndung.tech/ready) để xem trường `node`. Hai giá trị hợp lệ là `laptop` và `instabox`. Kiểm tra thêm tín hiệu và phiên bản dữ liệu của cả hai máy trong trang quản trị. Không chạy lại lệnh `init`.
- Windows chạy tác vụ `UTH Library HA Laptop` khi tài khoản triển khai đăng nhập. Cloudflared khởi động tự động. Nếu cần bật lại ứng dụng đã dừng, chạy `Start-ScheduledTask -TaskName 'UTH Library HA Laptop'`. Tránh mở thêm demo trên cổng 18092. Khi Windows ngủ hoặc mất Internet, laptop ngừng nhận yêu cầu.
- Tác vụ gọi `scripts/ha-laptop.ps1 -Managed` từ thư mục dự án. Không di chuyển thư mục khi chưa cập nhật tác vụ. Mật khẩu vai trò ứng dụng được mã hóa bằng Windows DPAPI trong thư mục riêng của tài khoản. Tác vụ dùng Ollama tại máy nếu có Qwen3 1.7B, chỉ mục MiniLM rút gọn, mô hình giọng đọc trong backend/runtime/tts và OCR trong tmp/ocr-local/tess. Khi không tìm thấy Ollama lúc khởi động, ứng dụng vẫn hỗ trợ FAQ và tra cứu.
- Instabox sử dụng ba tệp Compose theo thứ tự `compose.yaml`, `compose.local.yaml`, `compose.instabox.yaml`. Tệp cuối là cấu hình riêng trên máy chủ. Giữ cấu hình này khi nâng cấp, bao gồm đường dẫn tệp môi trường riêng, thư mục ha-instabox và biến SITE_DOMAIN=junndung.tech. Máy dùng chỉ mục MiniLM đầy đủ nên thứ tự gợi ý có thể khác laptop. Gói hiện tại giới hạn 120 phút mỗi lượt chạy. Kiểm tra máy còn hoạt động trước khi diễn tập.
- Trên cả hai máy, vai trò `uth_runtime` chỉ có quyền cần cho ứng dụng trong schema `uth_sync`. PostgreSQL kiểm tra chứng chỉ và tên máy chủ với `verify-full`. Hãy thay chứng chỉ khi Supabase luân chuyển CA.
- Bản sao trước chuyển đổi nằm trong volume Instabox tại `/var/lib/library/pre-ha-1216-final/production.sqlite3`. Bản này chứa dữ liệu riêng tư và không có các thay đổi sau thời điểm chuyển đổi. Không dùng nó để thay thế dữ liệu đang hoạt động. Đây là bản chụp một lần, cần có lịch sao lưu riêng cho PostgreSQL.

## Phạm vi dữ liệu

PostgreSQL độc lập giữ bản chính trong schema `uth_sync`. Dữ liệu gồm các hàng JSON theo bảng và rowid, phiên bản, bản ghi xóa và bộ đếm khóa. Mỗi máy dựng lại SQLite và chỉ mục FTS từ kho này. Mỗi lần mở kết nối ứng dụng đều kiểm tra phiên bản. Giao dịch ghi kiểm tra phiên bản toàn kho trước khi xác nhận. Nếu hai máy cùng ghi, một giao dịch có thể nhận 409 ngay cả khi sửa hai mục khác nhau. Tải lại và kiểm tra kết quả trước khi gửi lại.

Hai máy chia sẻ tài khoản, phiên, hội thoại, mượn trả, danh mục và tri thức. Bản xem trước nhập liệu được giữ tạm trong PostgreSQL theo chủ sở hữu, hết hạn sau một giờ. Máy khác có thể nhận lại tác vụ phân tích sau khi hết hạn giữ việc 90 giây. Tệp gốc ngoài hàng đợi, mô hình AI, thư mục thu thập và Qdrant không được sao chép. Mỗi máy dùng chỉ mục riêng và vô hiệu hóa bộ nhớ đệm khi nhận thay đổi. Chỉ Instabox chạy lịch gửi thư và thu thập tự động. Thu thập và đối soát DSpace trực tiếp qua SQLite bị chặn trong chế độ chung.

## Chuyển đổi lần đầu

1. Dùng PostgreSQL riêng có sao lưu tự động, độc lập với cả hai máy. Cấu hình bí mật `UTH_DATABASE_URL` trên hai máy, ưu tiên TLS với `sslmode=verify-full`. Không đưa URL vào Git, dòng lệnh hay Worker. Dùng một tiến trình ứng dụng trên mỗi máy và hai thư mục dữ liệu riêng.
2. Trước khi chuyển, dừng ghi trên Instabox, chờ tác vụ nền kết thúc. Tạo bản sao nhất quán mới từ SQLite sản xuất bằng SQLite backup. Không dùng file demo, file phát triển hay chỉ chép file chính lúc WAL đang mở. Giữ nguyên bản cũ. Dùng cùng phiên bản mã nguồn cho cả hai máy.
3. Từ thư mục gốc, dùng Python đã cài `backend/requirements.txt` để chạy `python scripts/ha.py init --source SNAPSHOT.sqlite3` đúng một lần. Lệnh từ chối schema đã tồn tại, dựng lại một bản trống và so sánh mọi hàng được sao chép. Có thể đối chiếu lại bằng `python scripts/ha.py verify --source SNAPSHOT.sqlite3` trước khi mở ghi. Dừng chuyển đổi nếu có sai khác. Ghi nhận mã `cluster`.
4. Trên Instabox dùng `docker compose --env-file backend/.env -f compose.yaml -f compose.ha.yaml up -d --build app` nếu sử dụng Compose của dự án, giữ các tùy chọn mạng hiện hành của máy. Trên laptop build frontend, dừng demo đang chiếm cổng 18092, chạy `./scripts/ha-laptop.ps1` và giữ Tunnel hoạt động. Script mặc định dùng FAQ và tìm kiếm, có thể cấu hình AI riêng qua biến môi trường.
5. Kiểm tra `/ready` của hai máy cùng trả `status=ready`, cùng `cluster`, đúng `node`. Xem `python scripts/ha.py status` và trang quản trị. Hai máy gửi tín hiệu mỗi 10 giây, quá 35 giây sẽ bị đánh dấu mất tín hiệu.
6. Trong môi trường phát hành, đặt `UTH_CLUSTER` theo bước 3, `CLOUDFLARE_ACCOUNT_ID` và `CLOUDFLARE_API_TOKEN` có quyền Workers Scripts Edit. Chạy `node deploy/cloudflare/release.mjs --auto`. Công cụ kiểm tra cả hai nguồn trước khi chuyển, kiểm tra lại tên miền sau khi chuyển và khôi phục phiên bản trước nếu kiểm tra thất bại.

## Diễn tập và phục hồi

- Đăng nhập bằng tài khoản thử, kiểm tra `X-UTH-Origin`, tắt ứng dụng laptop, thử đọc lại tài khoản và tìm sách. Bật lại laptop. Mỗi phiên bản Worker đang chạy có thời gian chờ riêng 30 giây trước khi ưu tiên lại laptop. Máy dự phòng không sẵn sàng thì Worker vẫn thử laptop.
- Worker chỉ thử lại GET/HEAD khi nguồn lỗi. Nếu mất phản hồi của thao tác ghi, kiểm tra trạng thái trước khi gửi lại. Kết nối đang truyền dữ liệu có thể bị ngắt. Nếu PostgreSQL hoặc cả hai máy ngừng hoạt động, hệ thống từ chối phục vụ thay vì ghi riêng trên hai máy. Chạy demo ngoại tuyến bằng dữ liệu tách biệt.
- Khi cần giữ riêng Instabox, dùng `node deploy/cloudflare/release.mjs --instabox` với Instabox vẫn kết nối cùng PostgreSQL. Không đưa SQLite cũ trở lại sau khi đã có giao dịch mới.
- Dùng sao lưu định kỳ của PostgreSQL để khôi phục đầy đủ. Để xuất bản SQLite dự phòng chạy `python scripts/ha.py snapshot --output backups/ha-YYYYMMDD-HHMM.sqlite3` với tên mới. Bản xuất loại bỏ phiên và hàng đợi tạm, có dữ liệu riêng tư nên phải bảo vệ. Nếu cần quay lại SQLite, dừng ghi cả hai máy, xuất bản mới nhất, kiểm tra bản phục hồi ở thư mục mới, rồi chỉ mở một máy. Khi khôi phục PostgreSQL từ bản cũ, dùng thư mục mới trên cả hai máy để dựng lại chỉ mục.
- Chạy kiểm thử bằng `python -m pytest tests/test_shared.py` với `UTH_TEST_PG` trỏ vào PostgreSQL thử nghiệm có quyền tạo cơ sở dữ liệu tạm, và `node --test deploy/cloudflare/worker.test.mjs`. Tuyệt đối không dùng kho sản xuất cho kiểm thử.
