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

## Dùng laptop khi bảo vệ

Bản demo dùng một container PostgreSQL riêng tên `uth-demo-db`, chỉ nghe trên 127.0.0.1. Mặc định dùng tìm kiếm cục bộ và FAQ, tắt LLM, vector, SMTP, đồng bộ mượn trả OPAC và lịch thu thập. Các liên kết ngoài vẫn cần Internet. Không nhập tài khoản thư viện thật. Dữ liệu thử không tự đồng bộ về Instabox.

### 1. Diễn tập không cần Internet

Trên máy đã có Docker Desktop, môi trường Python của dự án và frontend đã build, mở `demo-uth.cmd` ở thư mục gốc rồi truy cập http://127.0.0.1:18091 sau khi thấy Uvicorn chạy. Giữ cửa sổ lệnh mở. Nhấn Ctrl+C để dừng. Lần đầu cần Internet để tải ảnh `postgres:16-alpine` và mất khoảng một phút để nạp danh mục. Lần sau dùng lại dữ liệu trong volume `uth-demo-db` và thư mục `tmp/defense-local`. Trước ngày bảo vệ, giữ nguyên volume, thư mục đó và frontend/dist.

Để tạo lại từ một bản sao danh mục có sẵn trên máy này, chạy từ thư mục gốc trong PowerShell. Tùy chọn Catalog chỉ nhập một lần vào từng kho demo. Tệp là danh mục JSONL (có thể nén `.gz`) và công cụ chỉ đọc các cột mô tả sách công khai. Nếu bỏ Catalog, trình khởi động PowerShell tìm bản sao riêng `output/bao-ve/catalog-demo.jsonl.gz`. Khi không có tệp đó trên máy mới, ứng dụng chỉ có danh mục mẫu.

```powershell
.\scripts\defense.ps1 -Catalog .\output\bao-ve\catalog-demo.jsonl.gz -Build
```

Tạo quản trị viên riêng nếu cần trình diễn nghiệp vụ. Dừng máy chủ demo rồi chạy lệnh sau. Nhập mật khẩu thử mới trực tiếp tại terminal. Thêm -Tunnel khi tạo cho bản công khai.

```powershell
.\scripts\defense.ps1 -AdminEmail admin-demo@example.org
```

### 2. Chuẩn bị đường truyền qua Cloudflare

Chế độ Tunnel dùng cơ sở dữ liệu riêng `defense_public` và thư mục `tmp/defense-public`, cookie Secure và cho phép hai Origin https://junndung.tech và https://uth.junndung.tech. Chạy ở một cửa sổ khác. Có thể giữ bản cục bộ hoạt động cùng lúc.

```powershell
.\scripts\defense.ps1 -Tunnel -Catalog .\output\bao-ve\catalog-demo.jsonl.gz
```

Tại [Cloudflare One](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/), tạo tunnel quản lý từ dashboard, chọn Windows và làm theo lệnh cài connector do Cloudflare cấp cho máy này. Giữ kín token. Trong Routes, chọn Add route → Published application. Đặt hostname **uth.junndung.tech**, loại HTTP, đích **127.0.0.1:18092**. Không đổi bản ghi gốc và www. Không cần mở cổng router. Khi bật đường dẫn này, người biết hostname cũng có thể truy cập trực tiếp bản demo. Chỉ bật khi cần và xóa đường dẫn sau buổi trình diễn.

Kiểm tra từ terminal mới. Lệnh check-laptop tạo và xóa một người dùng giả tại bản demo cục bộ. Lệnh cuối kiểm tra đường truyền thật sau khi tunnel đã kết nối.

```powershell
node deploy/cloudflare/check.mjs --local
node deploy/cloudflare/check.mjs --local-tunnel
node deploy/cloudflare/check-laptop.mjs
node deploy/cloudflare/check.mjs --laptop
```

### 3. Chuyển tên miền và khôi phục

Chỉ thực hiện trong khung giờ đã thông báo. Mọi người dùng tên miền chính sẽ thấy bản demo. Mở cửa sổ riêng tư để tránh nhầm bản nháp của trình duyệt. Cần biến môi trường CLOUDFLARE_ACCOUNT_ID và CLOUDFLARE_API_TOKEN có quyền triển khai Worker. Không ghi token vào kho mã. Nếu PowerShell chặn tệp .ps1, có thể gọi riêng từng lệnh bằng powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\defense.ps1 với các tham số tương ứng.

- Chuyển sang laptop bằng `node deploy/cloudflare/release.mjs --laptop`.
- Xác nhận có thông báo bản trình diễn và kiểm tra bằng `node deploy/cloudflare/check.mjs`.
- Trước khi dừng laptop, chạy `node deploy/cloudflare/release.mjs --instabox`. Chỉ dừng connector và máy chủ khi website chính hoạt động trở lại.

Mỗi lệnh kiểm tra đích mới trước khi đổi, sau đó kiểm tra tên miền và khôi phục phiên bản trước nếu lỗi và không có triển khai khác xen vào. Nếu Instabox vẫn tạm nghỉ, giữ laptop chạy. Worker không phát lại giao dịch hay tự chuyển giữa hai cơ sở dữ liệu. Khi trình diễn, cắm sạc, tránh để máy ngủ. Nếu mất Internet, truy cập http://127.0.0.1:18091 trên laptop. Tên miền công khai cần đường truyền Internet.

## Dự phòng tự động

Xem [hướng dẫn chuyển đổi, kiểm thử và khôi phục](HA.md) trước khi dùng `--auto` với dữ liệu chung.
