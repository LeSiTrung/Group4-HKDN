# Triển khai junndung.tech

Worker chuyển tiếp yêu cầu đến cổng HTTPS của Instabox. Khi đổi máy ảo, kiểm tra lại giá trị `instabox` trong `worker.mjs` bằng URL công khai của cổng 8000. Giữ nguyên header Origin của trình duyệt và cho phép `https://junndung.tech` trong ALLOWED_ORIGINS của ứng dụng.

## Cập nhật Worker

1. Từ thư mục gốc, chạy `node --test deploy/cloudflare/worker.test.mjs` với Node 22 trở lên. Bộ kiểm thử này chạy cục bộ và không gửi yêu cầu tới máy chủ.
2. Trong Workers & Pages → junndung-library → Domains, giữ Custom Domain `junndung.tech` trỏ đến Worker production. Trong DNS → Records của Cloudflare, giữ bản ghi A `www` trỏ đến `192.0.2.1` với Proxied bật. Trong Rules → Redirect Rules, chuyển `https://www.junndung.tech/*` về `https://junndung.tech/${1}` bằng mã 301 và bật Preserve query string. Không cần thêm `www` vào Worker.
3. Lưu mã đang chạy để có thể khôi phục nếu cần. Trong Edit code, thay nội dung worker.js bằng toàn bộ `worker.mjs`, rồi chọn Deploy. Địa chỉ workers.dev sẽ chuyển về tên miền chính. Kiểm tra qua tên miền chính sau khi triển khai.
4. Giữ Always Use HTTPS bật ở cấp zone. Khi truy cập qua HTTP, `www` có thể chuyển qua HTTPS trên cùng tên miền trước khi chuyển về tên miền chính.
5. Chạy `node deploy/cloudflare/check.mjs`. Lệnh kiểm tra chuyển hướng, giao diện, trạng thái sẵn sàng, bộ lọc và gửi hai câu hỏi khách. Lệnh trả mã 1 nếu bất kỳ kiểm tra nào thất bại. Khi có lỗi sau khi thay Worker, dùng Deployments để quay lại phiên bản đã lưu và kiểm tra lại.

## Nạp trước AI trên Instabox

Trong `services.app.environment` của cấu hình ghi đè Compose riêng trên máy chủ, dùng `LLM_WARMUP: "true"`, `LLM_WARMUP_TIMEOUT: "180"`, `LLM_KEEP_ALIVE: "30m"` và `COOKIE_SECURE: "true"`. Giữ nguyên các biến kết nối hiện có. Sau khi tạo lại riêng dịch vụ app, kiểm tra `/health` ở trường `capabilities.llm_warmup.status`. Giá trị `warmed` cho biết lần nạp khi khởi động đã thành công. Mô hình vẫn có thể bị giải phóng khi không hoạt động hoặc khi máy ảo tạm dừng.

## Phát hành có kiểm soát

Workflow Verify dựng thêm một container riêng dùng dữ liệu tạm, tắt TTS, kiểm tra giao diện Chrome 390 và 1440 px. Chạy `node frontend/study-smoke.mjs` khi dịch vụ thử đã chạy trên 127.0.0.1:18091. Trình duyệt cần có Google Chrome và thư mục frontend đã chạy npm ci.

Workflow Release chạy thủ công trên main sau Verify thành công của cùng commit. Ảnh production được kiểm tra trong container rồi đẩy lên GHCR với thẻ SHA. Việc thay ảnh ứng dụng trên máy chủ là thao tác riêng. Tùy chọn publish_worker mặc định tắt. Nếu bật, cấu hình môi trường production cùng quy trình phê duyệt của kho, biến CLOUDFLARE_ACCOUNT_ID và secret CLOUDFLARE_API_TOKEN có quyền chỉnh Workers Scripts.

Lệnh `node deploy/cloudflare/release.mjs` kiểm tra dịch vụ trước khi phát hành, giữ ngày tương thích và chỉ thay phiên bản mã Worker. Chạy lại kiểm tra sau khi chuyển lưu lượng và tự quay lại phiên bản cũ nếu kiểm tra lỗi và phiên bản vẫn đang hoạt động. Khi có triển khai đồng thời hoặc nhiều phiên bản chia lưu lượng, kiểm tra và xử lý thủ công.

Nếu Instabox báo machine_cooldown, Worker trả 503 kèm Retry-After. Trang chờ chỉ kiểm tra GET /ready khi hết hạn. Ứng dụng giữ nội dung người dùng đang soạn trong phiên và không tự phát lại thao tác ghi.

## Dự phòng tự động

Xem [hướng dẫn chuyển đổi, kiểm thử và khôi phục](HA.md) trước khi dùng `--auto` với dữ liệu chung.
