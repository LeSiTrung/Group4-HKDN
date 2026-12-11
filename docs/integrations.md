# Tích hợp hệ thống bên ngoài

Dự án kiểm thử hợp đồng của các bộ kết nối. Phạm vi nghiệm thu riêng cho tra cứu OPAC công khai, quyền nhà cung cấp, gửi tin thật và giao dịch thư viện được ghi bên dưới. Mốc đối chiếu ban đầu là ngày 28/10/2026.

## API ứng dụng

Mở `/docs` hoặc `/openapi.json` trên ứng dụng đang chạy để xem các thao tác được bật. Ví dụ yêu cầu và phản hồi có trong kiểm thử. [Kiểm thử danh mục](../tests/test_catalog.py) · [Kiểm thử giao dịch](../tests/test_transaction_contract.py)

## Hợp đồng Python

`app.services.integrations` cung cấp các hàm đồng bộ.

- `crawl_pages(url, max_pages=3)` trả `[{title, url, text}]`. Thành phần gọi lưu kết quả dưới dạng nháp và yêu cầu duyệt trước khi công bố.
- `search_catalog(query, kind='all')` trả `{items: [{title, author, year, url}], search_url, warning}`, giới hạn 20 biểu ghi nhận diện được đầu tiên. Tình trạng còn sách cần đọc riêng tại nguồn.
- `library_loans(token)` trả đối tượng từ cầu nối có `loans: [object]`.
- `library_renew(token, loan_id, idempotency_key)` trả xác nhận từ cầu nối.

`IntegrationError` kế thừa `HTTPException` của FastAPI và trả `detail` tiếng Việt, `status_code` cùng cờ `uncertain`. Nội dung phản hồi gốc, mã truy cập và chuỗi ngoại lệ HTTP chỉ dùng nội bộ. Nếu gia hạn có `uncertain=True`, giữ chặn giao dịch trong sổ chống gửi lặp để đối soát. Cầu nối chuyển tiếp khóa chống lặp. Thành phần gọi quản lý định danh tài khoản và lưu sổ giao dịch.

## Thu thập trang web

`CRAWL_ALLOWED_HOSTS` nhận danh sách tên miền chính xác, phân cách bằng dấu phẩy. Mặc định là `lic.ut.edu.vn,opacthuvien.ut.edu.vn`. Thành phần quản trị kiểm tra quyền và mỗi lượt thu thập chỉ ở trong tên miền ban đầu. Chỉ cấu hình nguồn được phép thu thập.

- Dùng HTTPS cổng 443 và xác minh chứng thư. Từ chối URL có thông tin đăng nhập, ký tự điều khiển hoặc dấu gạch chéo ngược.
- Mọi kết quả DNS phải là địa chỉ unicast công khai. Kết nối dùng IP đã kiểm tra và giữ Host cùng TLS SNI gốc để tránh lần phân giải DNS thứ hai trỏ vào địa chỉ riêng. Proxy HTTP từ môi trường bị tắt.
- Kiểm tra từng bước chuyển hướng trước khi gửi yêu cầu, kể cả quyền trong robots. Tối đa bốn bước.
- Đọc `robots.txt` trước. Mã 404 cho phép đọc. Phản hồi từ chối hoặc không khả dụng khác khiến trình thu thập dừng. Công cụ tôn trọng đường dẫn cấm, khoảng chờ và tần suất yêu cầu. Khoảng chờ lớn hơn năm giây cần kế hoạch thu thập riêng.
- Thử từ 1 đến 10 trang, đưa tối đa 100 liên kết vào hàng đợi, giới hạn 1 MiB sau giải nén cho mỗi phản hồi. Hạn kết nối năm giây, hạn đọc mười giây và ngân sách kiểm tra phản hồi 30 giây. Trích tối đa 40.000 ký tự mỗi trang. Phạm vi chỉ gồm HTML công khai.
- Loại tập lệnh, kiểu trình bày, điều hướng, đầu trang, cuối trang và biểu mẫu. Xử lý nội dung còn lại như dữ liệu nguồn không đáng tin.

## Tra cứu OPAC công khai

Tại lần rà ngày 31/10/2026, LIC trả nội dung qua HTTP và robots cho phép các trang đã chọn. Robots của OPAC trả `Disallow: /` và `Crawl-delay: 10`. Xử lý từ chối trước khi xét khoảng chờ. Để lấy toàn bộ biểu ghi, cần bản xuất hoặc API được cấp phép. Quyền đọc trang công khai tách biệt với quyền dùng toàn văn và dữ liệu bạn đọc. [Danh mục nguồn LIC](../data/documents/lic-source-manifest-2026-10-31.json)

Bộ phân tích đọc trang tìm kiếm `https://opacthuvien.ut.edu.vn/opac/Oshow.aspx?rdSearchOption=0&txtSearch=...`. [Hướng dẫn thu thập OPAC](opac-collection.md)

Bộ lọc `all`, `books` và `digital` tương ứng với `0`, `1` và `-4`. Các giá trị được đối chiếu trong danh sách chọn `#UHeader1_rdSearchOption` trên trang công khai ngày 28/10/2026. Nhãn lần lượt là Toàn bộ, Sách truyền thống và Tài liệu số (Toàn văn). Lượt đối chiếu chỉ dùng thao tác tra cứu công khai.

Với truy vấn `tàu` trên Edge, mỗi kết quả dùng `li > div.item-box`. Nhan đề có thẻ liên kết dưới `h2` với `onclick="parent.showPopupDetail(itemId)"` và thiếu `href`. Siêu dữ liệu ở các đoạn trong `.item-info .item-intro`. Bộ phân tích chấp nhận cả dạng hiển thị cũ và liên kết chi tiết cùng tên miền. Nó bỏ số thứ tự và dựng URL chi tiết từ ID dạng số. Tác giả lấy từ đoạn mang nhãn `Tác giả` và năm lấy từ mục xuất bản của chính thẻ đó. Nếu thiếu trường, giữ trống. Chuỗi `2007 ABS Annual review` chỉ là ví dụ nhan đề. Kiểm thử nhiều thẻ xác nhận tác giả và năm không bị lấy nhầm sang thẻ khác.

Mã 403, hết thời gian chờ, trang xác minh hoặc cấu trúc HTML không nhận diện được trả lỗi 502. Chỉ nội dung tiếng Việt xác nhận không có kết quả mới cho danh sách rỗng hợp lệ.

Ngày 28/10/2026, yêu cầu ẩn danh trực tiếp đến trang chủ OPAC gặp 403 với trang xác minh Cloudflare. Để nghiệm thu, dùng đường truy cập được cho phép và thử lại kết quả có dữ liệu, kết quả rỗng, ký tự đặc biệt và từng bộ lọc.

Với sách in, số bản rỗi từ OPAC có thời điểm ghi nhận. Phân biệt số 0 với lỗi nguồn hoặc trang không hợp lệ. Trong luồng mượn trả tích hợp (`ENABLE_CIRCULATION_OPAC_SYNC`), ứng dụng chỉ dùng bản chụp này để hiển thị/khởi tạo tồn kho trước lần mượn hoặc chỉnh kho đầu tiên tại ứng dụng ([ADR-0003](decisions/0003-integrated-circulation-with-lazy-opac-sync.md)). Khi kết nối lưu thông thật, hệ thống thư viện xác nhận quyền mượn và kết quả đặt mượn.

## Cầu nối được thư viện chấp thuận

Chỉ cấu hình `LIBRARY_LOANS_URL` và `LIBRARY_RENEW_URL` sau khi thư viện cấp URL HTTPS đầy đủ. Đây là các điểm kết nối của từng bản triển khai. Bộ kết nối yêu cầu URL rõ ràng và không dò địa chỉ EMICLIB/UTH, tự đăng nhập hay làm mới mã truy cập. DNS phải trỏ đến địa chỉ unicast công khai. Cầu nối mạng riêng cần triển khai mạng đã được xem xét riêng để bảo đảm các giới hạn SSRF.

| Thao tác | Yêu cầu | Phản hồi bắt buộc |
| --- | --- | --- |
| Xem khoản mượn | GET URL đã cấu hình, `Authorization: Bearer <reader token>` | HTTP 200 với đối tượng JSON có `loans: [object]`, tối đa 500 dòng |
| Gia hạn | POST URL đã cấu hình, cùng thông tin xác thực, header `Idempotency-Key` và JSON `{ "loan_id": "..." }` | HTTP 200 với JSON `{ "status": "renewed", "loan_id": "same ID", "due_date": "YYYY-MM-DD" }` |

Cầu nối giới hạn quyền của mã truy cập theo bạn đọc, kiểm tra điều kiện gia hạn, quyền sở hữu và khóa chống lặp. Thành phần gọi API phải xác thực tài khoản, yêu cầu xác nhận rõ ràng, giữ khóa gắn với tài khoản và khoản mượn. Khóa đã xác nhận trả lại kết quả lưu sẵn nếu dữ liệu yêu cầu trùng. Nếu dữ liệu khác, trả lỗi xung đột. Lưu yêu cầu đang chờ trước khi gọi cầu nối. Lỗi truyền tải, chuyển hướng, mã khác 200, JSON lỗi hoặc xác nhận thiếu hoặc sai đều khiến kết quả chưa rõ. Giữ mục chờ và đối soát với thư viện trước khi thử lại, kể cả khi tiến trình đã dừng giữa chừng.

Việc kiểm thử sử dụng dữ liệu giả. Mã truy cập chỉ đi qua header và bộ nhớ của tiến trình. Giao diện không lưu mã này.

## Messenger và Zalo OA

Gắn `app.api.channels.router` dưới `/api`. Cung cấp `app.state.answer(text) -> dict` và trình quản lý ngữ cảnh giao dịch SQLite `app.state.db()`. Các đường dẫn nhận văn bản có giới hạn và gửi vào hàm trả lời. Giao dịch thư viện nằm ngoài phạm vi tin nhắn.

| Kênh | Biến môi trường bắt buộc |
| --- | --- |
| Messenger | `MESSENGER_APP_SECRET`, `MESSENGER_VERIFY_TOKEN`, `MESSENGER_PAGE_ID`, `MESSENGER_PAGE_ACCESS_TOKEN`, `MESSENGER_GRAPH_VERSION` |
| Zalo | `ZALO_APP_ID`, `ZALO_OA_SECRET_KEY`, `ZALO_OA_ID`, `ZALO_ACCESS_TOKEN` |

Thiếu cấu hình sẽ trả 503. Đặt rõ phiên bản Graph được hỗ trợ. Ví dụ chính thức tại thời điểm kiểm tra dùng `v26.0`. Giữ thông tin bí mật ngoài Git. Cần quyền ứng dụng và OA, quyền gửi tin cùng chấp thuận chi phí nếu kênh có thu phí. Quá trình phát triển chỉ chạy kiểm thử với dữ liệu giả.

- `GET /api/webhooks/messenger` kiểm tra `hub.mode=subscribe` và mã xác minh đã cấu hình, sau đó trả `hub.challenge` dưới dạng văn bản.
- Messenger POST xác minh `X-Hub-Signature-256` bằng HMAC-SHA256 trên nguyên văn thân yêu cầu với khóa bí mật ứng dụng. Lượt gọi nhận đúng ID trang, người nhận và ID tin nhắn, bỏ qua tin phản chiếu và sự kiện ngoài văn bản. Gửi tin `RESPONSE` qua Page Send API và yêu cầu `message_id` hợp lệ từ nguồn.
- Zalo POST xác minh `X-ZEvent-Signature` bằng SHA256 của `appId + rawBody + timestamp + OAsecretKey`. Chấp nhận mã hex thuần hoặc tiền tố `mac=`. Sau khi xác minh ứng dụng và OA, chỉ xử lý `user_send_text` và gửi tin Tư vấn qua điểm kết nối OA chính thức. Thành công yêu cầu `error=0` và `data.message_id`.
- Thân yêu cầu tối đa 256 KiB, đầu vào 4.000 ký tự và đầu ra 2.000 ký tự. Dấu thời gian đã ký phải trong khoảng 48 giờ so với máy chủ. Khi nghiệm thu, kiểm tra đồng bộ thời gian NTP và thời hạn phân phối sự kiện của nhà cung cấp.
- `channel_events` lưu khóa SHA256 dựa trên kênh, người nhận và ID tin, cùng trạng thái và thời điểm tạo. Khóa chính SQLite ngăn xử lý trùng khi nhiều lượt đến đồng thời hoặc sau khi khởi động lại. Văn bản, định danh bạn đọc và mã truy cập nằm ngoài sổ này.
- Ghi nhận lượt xử lý trước khi trả lời và ghi `uncertain` trước khi gửi. Sự kiện trùng được xác nhận mà không trả lời hay gửi lần nữa. Hết thời gian, xác nhận sai hoặc tiến trình dừng có thể để lại mục `processing`, `failed` hoặc `uncertain`. Người vận hành đối soát với nhà cung cấp trước khi đổi trạng thái. Cơ chế này ưu tiên tránh gửi trùng và cần đối soát khi phản hồi bị gián đoạn.
- Zalo và Messenger xác nhận sự kiện hợp lệ bằng HTTP 200 trước bước sinh và gửi câu trả lời. Nếu máy chủ khởi động lại, tác vụ trong bộ nhớ có thể gián đoạn. Bản triển khai cần tự vận hành lâu dài nên có hàng đợi bền vững và theo dõi kết quả gửi. Đưa sổ sự kiện vào bản sao lưu cơ sở dữ liệu.

### Kết nối Zalo OA cho buổi trình diễn

1. Dùng OA thử nghiệm mà nhóm có quyền quản trị, hoặc nhờ quản trị viên OA của trường cấp quyền. Tạo Zalo App, liên kết OA, cấp quyền gửi tin và nhận sự kiện quản lý tin nhắn. Xác nhận gói OA hỗ trợ OpenAPI trước khi mua hoặc nạp tiền. [Khởi tạo và cấp quyền](https://oa.zalo.me/home/documents/guides/Khoi-tao-ung-dung-va-cap-quyen_117071366476220195)
2. Điền App ID, OA ID, khóa bí mật OA dùng xác minh webhook và mã truy cập do OA cấp vào bốn biến `ZALO_*` trong `backend/.env` trên máy chủ. Khóa xác minh webhook của OA và khóa ứng dụng dùng cho OAuth là hai giá trị riêng. Khởi động lại máy chủ sau khi đổi mã. Bản trình diễn dùng mã truy cập tĩnh. Khi hết hạn, làm mới theo OAuth của Zalo và lưu mã làm mới mới cho lần tiếp theo. [Xác thực và ủy quyền](https://stc-developers.zdn.vn/docs/v2/official-account/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new)
3. Đặt địa chỉ webhook thành `https://<ten-mien>/api/webhooks/zalo` trên tên miền HTTPS mà Zalo truy cập được. Khi trình diễn trên máy cá nhân, dùng địa chỉ HTTPS tạm thời trỏ vào máy chủ ứng dụng. Bật sự kiện người dùng gửi tin và tắt “Lọc cú pháp” để nhận câu hỏi văn bản thông thường. [Cấu hình webhook](https://docs.zaloplatforms.com/docs/OA/webhook/tong-quan)
4. Dùng tài khoản thử nhắn “Thư viện UTH mở cửa lúc mấy giờ?” vào OA và xác nhận có câu trả lời trong Zalo. Sau đó thử một câu tìm tài liệu. Tin nhắn được xử lý độc lập với lịch sử trên web. Nếu webhook báo 200 mà OA chưa trả lời, kiểm tra hạn mã truy cập, quyền gửi và `channel_events`. [Điều kiện gửi tin Tư vấn](https://docs.zaloplatforms.com/docs/OA/tin-nhan/tin-tu-van/dieu-kien-gui-tin-tu-van)

Nguồn chính thức đã đối chiếu gồm:

- Thử thách xác minh và chữ ký SHA256 qua Context7. [Webhook Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks)
- Page Send API, `RESPONSE`, yêu cầu văn bản và `message_id` qua Context7. [Gửi tin nhắn Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/send-messages)
- Công thức chữ ký, dấu thời gian theo mili giây và cấu trúc sự kiện văn bản từ tài liệu Zalo. [Sự kiện người dùng gửi tin nhắn](https://docs.zaloplatforms.com/docs/OA/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan)
- Điểm kết nối OA, header mã truy cập, cấu trúc người nhận và văn bản, giới hạn 2.000 ký tự và trường xác nhận. [Gửi tin Tư vấn dạng văn bản](https://docs.zaloplatforms.com/docs/OA/tin-nhan/tin-tu-van/gui-tin-tu-van-dang-van-ban)

## Phạm vi kiểm chứng

Chạy `backend/.venv/Scripts/python.exe -m pytest tests/test_integrations.py -q`. Kiểm thử dùng HTTPX MockTransport và mã truy cập, sự kiện giả lập. Các ca bao phủ URL và DNS không an toàn, Host và SNI ghim đúng, robots, chuyển hướng, giới hạn kích thước, phân tích OPAC, xác nhận cầu nối, gia hạn hết thời gian chờ, chữ ký Messenger và Zalo, gửi trùng, tin cũ, tin phản chiếu, sai trang và kết quả gửi chưa rõ. Khi nghiệm thu thật, kiểm tra quyền nhà cung cấp, mã truy cập, hạn mức và chi phí, HTTPS công khai, byte chữ ký thực tế, cơ chế gửi lại và giao dịch thư viện.
