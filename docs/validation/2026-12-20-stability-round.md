# UTH: đợt xác minh vận hành và cải thiện danh mục

Tiếp từ `ae737ee68c0f02fb88833d01c271a0571e9d4e88` trên nhánh cloud `uth-api-perf-20261220`; một checkout cô lập, không chạy Codex CLI, không thay Windows/production/Supabase/Instabox/Cloudflare, không push hoặc deploy. Mã ứng dụng dừng tại `53e0e24` trước commit tài liệu.

## Danh mục: tránh đọc lặp, vẫn kiểm đúng tồn kho

`43bbda4`: khi lọc **Còn để mượn** vừa dùng số liệu để lọc vừa dùng lại đúng số đó cho trang đang trả, không lưu sang request sau. Truy vấn công khai chỉ lấy ghi nhận quản lý tồn kho, số bản và số lượt mượn/giữ đang hoạt động; không lấy thông tin cá nhân và không đổi quyền, hiển thị trạng thái hoặc nghiệp vụ mượn trả. Nếu quy cách mặc định không có dấu quản lý, bộ lọc vẫn không phỏng đoán là có sẵn; 0 bản không thành số mặc định. Đường mặc định không bật bộ lọc vẫn giữ cách cũ. SQLite đọc các nhóm tối đa 200 ID trong một lần lấy kết nối; không hứa các nhóm đọc là ảnh chụp giao dịch duy nhất.

| Phần đo riêng tồn kho | Trước → sau | Kiểm tính đúng |
| --- | --- | --- |
| HTTP lọc + trang 2, PostgreSQL 16.16, 404 sách in và một tài liệu số | **8→1 SQL**, **2→1 giao dịch đọc** | Toàn bộ mục trang 2 và tổng giống serializer cũ; kiểm ID trên 32 bit, trang vượt phạm vi, tồn kho thay đổi ở lượt sau. |
| HTTP lọc + trang 2, SQLite cùng quy mô | **8→3 SQL**, **2→1 lượt lấy kết nối** | Kiểm thứ tự/trùng ID cho phân nhánh chatbot, không đột biến input, không lộ user_loan. Chỉ có tài liệu số hoặc circulation tắt thì không đọc tồn kho. |
| HTTP chi tiết sách giấy, SQLite | **4→2 SQL tồn kho** | Toàn bộ trường tồn kho bằng cách dựng cũ, gồm số 0, mặc định, chỉ từng mượn, đang giữ và ID lớn. Giữ nguyên kết quả liên quan. |
| HTTP chi tiết tài liệu số | **1→0 lượt lấy kết nối tồn kho** | Giữ URL đọc online và payload công khai. |

Tám test SQLite và một test PostgreSQL đỏ trên bản trước ở tiêu chí lượng công việc, xanh sau sửa. Các số trên đếm riêng nhánh tồn kho (tìm kiếm/mock để cô lập phép đọc), không phải tổng SQL hoặc thời gian HTTP. Không nói đã tăng p95 chung từ số SQL.

## Dùng bàn phím và phục hồi khi phân trang

`53e0e24`: khi nhấn Trang trước/Trang sau, chỉ chuyển focus/cuộn lên tiêu đề kết quả **sau khi trang mới đã tải** và focus vẫn ở nút chuyển trang hoặc body; không giật focus khi người dùng đã chọn một mục khác. Nếu API lỗi, giữ nguyên trang/các mục/URL đang đọc và hiện lỗi riêng để người dùng có thể thử lại thủ công. Phản hồi cũ không được đưa kết quả trở lại sau khi xóa tra cứu.

Ba trường hợp đỏ, một đối chứng giữ focus trước sửa, bốn xanh sau sửa. 69 test Vitest nhắm đích; bộ đầy đủ **338/338 trên 34 file, không có skip, 96,36 giây**. Build Vite production 104 module. Kiểm Edge headless trên fixture loopback ở 390 và 1366 px: cuộn đúng dưới thanh đầu trang, giữ trang/URL khi 503, chỉ 4 requests như dự kiến mỗi viewport, không lỗi JS hoặc request ngoài. Không dùng web live.

## Chạy OCR tiếng Việt thật ở máy thử

Tesseract 5.5.0, mô hình `vie+eng` đã xác minh nguồn Debian và giải nén riêng, không đổi hệ thống phục vụ. Bật `REQUIRE_VIE_OCR=1`: hai ca lần trước skip đều đạt — preview scan tiếng Việt, và khôi phục phần ảnh của PDF lai có lớp chữ chỉ “1”, tải được PDF đúng byte. Tệp fixture tự tạo. Thử thêm 7 biến thể một mẫu 244 ký tự: 5 biến thể đầu không sai ký tự; xoay 180° sai 1/244, 50 DPI sai 3/244; 0,91–1,12 giây/mẫu CPU tuần tự (không phải p95). Chưa đánh giá trên hồ sơ thật hoặc cảnh nhiều trang tải đồng thời.

## Đo tải HTTP trên cloud, không thay cổng

Độc lập với thay đổi tồn kho: so `391c74a` với `ae737ee` (lúc chưa tích hợp hai bản vá trên), cùng script tra cứu mặc định và dữ liệu 2.501 tài liệu, 4 cặp xen kẽ, 100 request ở từng mức 10/50 client. **1.600/1.600** HTTP 200, SHA JSON toàn phần không đổi. Trung vị p95 50 client **513,14 → 499,72 ms**, nhưng ứng viên chỉ đạt **2/4** lượt ≤500 ms (trước 0/4), do đó **chưa qua cổng**. Không dùng trung vị thay điều kiện từng lượt.

Phiên tải hỗn hợp tách riêng: PostgreSQL 16.16, 2.551 sách và tài khoản thử theo dõi 10 chủ đề, một nửa request tra cứu khách, một nửa lấy bảng tin. **1.600/1.600** HTTP 200, cùng SHA JSON theo endpoint. Bảng tin nhanh hơn 4/4 cặp; trung vị p95 theo lượt ở 50 client **673,76 → 586,09 ms**. Không tính phép đo này vào ngưỡng tra cứu. Xem báo cáo A/B và JSON kèm theo. Không có LLM, Qdrant thật, nguồn OPAC thật, staging hay kiểm tra tải 24–72 giờ.

## Xác minh cuối

- **478** test pytest thuộc nhóm chức năng chọn lọc (có hai ca OCR thật) + **27** test PostgreSQL/Shared/migration/rollback = **505 đạt**, không skip trong phạm vi đã chạy, 3 ca khác ngoài phạm vi không được chọn. Bài chạy 132 test nhắm đích nằm trong nhóm lớn, không cộng lại.
- **116/116** phương thức + template có phản hồi thành công từ bài test đạt, hợp nhất SQLite/fixture và PostgreSQL. Ma trận ghi loại HTTP, fixture test và feature chứ không ghi body, session hay tham số. Đây không phải mọi nhánh trạng thái hoặc tích hợp thật.
- Ruff và diff check sạch, PostgreSQL thử đã dừng. Chưa có ngưỡng p95 đạt ổn định, chưa đo tải/AI trên staging. Tiếp: tách máy tạo tải, đo queue/DB/pool trên staging được phép với phân bố truy vấn thật đã khử định danh và soak 24–72 giờ. Không tự push/deploy.
