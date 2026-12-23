# ADR-0003: Mượn trả sách giấy tích hợp kèm đồng bộ bản rỗi OPAC tới lần mượn đầu

## Trạng thái

Phần đồng bộ trực tiếp đã được thay thế bằng [quản lý kho trên website](../architecture.md). Từ 22/12/2026, việc giao và nhận lại sách do thủ thư xác nhận, khoản mượn quá hạn có phí trễ hạn ([quy tắc hiện hành](../architecture.md#3-vòng-đời-mượn-trả-tài-liệu-giấy-trên-website)). Ngày 23/12/2026, mã nguồn của phần đồng bộ bản rỗi OPAC và màn hình Thư viện mẫu đã được gỡ bỏ. Phần còn lại ghi nhận quyết định ban đầu.

## Ngày

2026-12-07

## Bối cảnh

Danh mục đã thu thập của ứng dụng gồm cả **tài liệu giấy** (`kind='books'`, ~14.912 biểu ghi OPAC) và **tài liệu số** (`kind='digital'`, ~13.057 biểu ghi DSpace/số hóa). Trước đây ứng dụng chỉ có luồng `Thư viện mẫu` (`ENABLE_DEMO_RESERVATIONS`) tách biệt trên vài cuốn cố định, trong khi chưa có API giao dịch thật được LIC cấp phép cho toàn bộ danh mục.

Người dùng và quản trị viên cần trải nghiệm mượn trả nhất quán trên toàn danh mục sách giấy (đăng ký, nhận sách, gia hạn, hủy, trả, nhờ chatbot hỗ trợ) mà vẫn phản ánh đúng số bản rỗi thực tế trên OPAC khi sách chưa phát sinh giao dịch tại ứng dụng, đồng thời không cho đặt mượn nhầm tài liệu số.

## Quyết định

- **Bật luồng mượn trả tích hợp theo mặc định** (`ENABLE_CIRCULATION=true`) trên bảng `catalog_stock` và `catalog_loans`, áp dụng **chỉ cho tài liệu giấy** (`kind='books'`):
  - Quy tắc mặc định cấu hình qua biến môi trường: `CIRCULATION_DEFAULT_COPIES=3`, tối đa `CIRCULATION_MAX_ACTIVE_LOANS=5` khoản đang mở mỗi bạn đọc, hạn mượn `CIRCULATION_LOAN_DAYS=14` ngày, gia hạn tối đa 1 lần thêm `CIRCULATION_RENEW_DAYS=7` ngày (chặn gia hạn nếu đã quá hạn).
  - Giao diện bạn đọc tại `#loans`, trên thẻ sách trong `#catalog`/`#chat` và qua trợ lý trò chuyện; giao diện quản trị tại `#admin/circulation` để lọc quá hạn, chuyển trạng thái và điều chỉnh tồn kho `total_copies`.
  - Bảo toàn dữ liệu mượn đang lưu hành: `DELETE /api/auth/me` chặn tự xóa tài khoản (`409`) khi bạn đọc còn sách giấy ở trạng thái `checked_out` chưa trả (chỉ cho phép xóa khi đã trả sách hoặc chỉ còn đặt trước chưa nhận).
- **Tài liệu số (`kind='digital'`)**: không tạo khoản mượn (`borrowable=false`), từ chối yêu cầu đặt mượn và trả kèm liên kết đọc trực tuyến (`read_online_url`).
- **Đồng bộ bản rỗi OPAC theo nhu cầu tới khi phát sinh quản lý cục bộ** (`ENABLE_CIRCULATION_OPAC_SYNC`, mặc định bật ngoài chế độ `testing`, bộ đệm `CIRCULATION_OPAC_TTL=180` giây):
  - Trước khi một cuốn sách giấy có bản ghi trong `catalog_stock` hoặc `catalog_loans`, ứng dụng đọc bản chụp số bản rỗi OPAC (có giới hạn tốc độ và nằm ngoài giao dịch ghi) để hiển thị và khởi tạo tồn kho sát thực tế.
  - Ngay khi sách có lượt đăng ký mượn hoặc được quản trị viên chỉnh kho, cuốn đó chuyển sang quản lý tồn kho cục bộ (`locally_managed_book_ids`) để tránh ghi đè trạng thái mượn trả đang diễn ra trong ứng dụng.
- **Giữ tương thích ngược**: vẫn giữ `ENABLE_DEMO_RESERVATIONS=false` và cầu nối `LIBRARY_LOANS_URL`/`LIBRARY_RENEW_URL` cho kịch bản tích hợp hệ thống lưu thông chính thức của LIC sau này.

## Các phương án đã cân nhắc

### Giữ nguyên chế độ Thư viện mẫu tách rời danh mục thật
- **Ưu điểm**: Đơn giản, không cần quản lý tồn kho cho toàn danh mục.
- **Nhược điểm**: Bạn đọc không thể mượn sách tìm thấy trong `#catalog` hoặc từ câu trả lời chatbot; giao diện mang nhãn giả lập gây đứt mạch trải nghiệm.
- **Lý do loại**: Không đáp ứng nhu cầu sử dụng thống nhất trên toàn danh mục đã thu thập.

### Đồng bộ trước toàn bộ số bản rỗi OPAC cho ~14.912 sách giấy bằng tác vụ nền
- **Ưu điểm**: Có sẵn số bản rỗi cho mọi sách ngay khi tìm kiếm.
- **Nhược điểm**: Gửi hàng chục nghìn yêu cầu liên tục tới OPAC, dễ vi phạm giới hạn tần suất/robots của hệ thống nguồn và dữ liệu nhanh cũ.
- **Lý do loại**: Đồng bộ lười có bộ đệm TTL 180 giây và giới hạn số lượt đọc trực tiếp trên mỗi trang an toàn và tôn trọng máy chủ nguồn hơn.

## Hệ quả

- **Tích cực**: Bạn đọc thao tác trọn vòng đời mượn trả trên toàn danh mục sách giấy; tài liệu số đi thẳng tới trang đọc online; tránh giữ khóa trong lúc chờ mạng vì mọi lệnh đọc OPAC đều thực hiện trước giao dịch ghi.
- **Ràng buộc**: Tồn kho cục bộ sau lần mượn đầu độc lập với hệ thống lưu thông thật của thư viện cho đến khi có cầu nối chính thức được LIC nghiệm thu (xem [Điều kiện nghiệm thu](../requirements.md) và [Tích hợp](../integrations.md)).
