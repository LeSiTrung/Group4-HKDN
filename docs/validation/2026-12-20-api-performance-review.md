# UTH: kết quả kiểm và tối ưu API sau bản Codex

Ngày 20/12/2026. Điểm vào `391c74acb108298daa519d5a9e56638e13d0b94a`. Thread Codex **Kiểm tra tiến trình và dự án** cho biết ba lượt gần nhất chuyển production sang PostgreSQL trực tiếp, gộp đọc dashboard, rồi chuẩn bị số liệu `/api/admin/status` mỗi 30 giây với xác thực/nhật ký trực tiếp. Đối chiếu Windows: checkout sạch, HEAD trùng `origin/main` theo ref hiện có. Tất cả thay đổi dưới đây nằm trên bản clone cloud mới từ đúng HEAD, không tự gộp nhánh tích hợp cũ, không chạy Codex CLI, không chạm D:, production, Supabase, Instabox hoặc Cloudflare.

## 1. Kiểm kê chức năng

`api-route-matrix.csv` có 116 dòng với method và template, mã phản hồi, file/case làm chứng. Một dòng chỉ được tính nếu instrumentation ghi nhận HTTP 2xx/3xx trong ca đã qua. Status đơn độc không nói đã kiểm mọi đầu vào, quyền, failure-mode hoặc performance. Từ FastAPI/OpenAPI với cả feature demo và circulation bật khi kiểm kê; thêm một route xác minh Zalo ngoài OpenAPI. Không tính static mount của frontend, preflight do middleware hoặc URL Cloudflare.

| Nhóm | Quan sát thành công / tổng |
| --- | ---: |
| Admin | 74/74 |
| API nghiệp vụ/tài khoản | 30/30 |
| Danh mục và health/readiness công khai | 4/4 |
| Webhook và trang xác minh | 4/4 |
| Demo bật cờ | 4/4 |
| **Tổng** | **116/116** |

- **467 ca** chức năng chọn lọc + **1 ca** PDF/đối soát gia hạn chạy riêng + **26 ca** migration/API PostgreSQL/Shared = **494** đạt, ba lệnh mã thoát 0. Hai ca OCR tiếng Việt bỏ qua vì không có Tesseract `vie`; ba ca ngoài phạm vi không chọn. Hai ca skip không tính là đạt. Ca HTTP tải PDF thành công dùng PDF tạo tại chỗ, không dựa vào OCR.
- PostgreSQL 16.16 tạo mới ở TCP loopback, SCRAM, chạy test SQL/rollback, được dừng sau từng đợt. PostgreSQL, SQLite, Qdrant local và bridge/Ollama/webhook mô phỏng, tuyệt đối không ghi vào dịch vụ thật. Tải tài liệu, biên nhận và đối soát dùng fixture.
- Kiểm tra quyền/session giữa turn, luồng mượn/gia hạn và gửi SSE có test; không chạy công cụ dò lỗ hổng. Bộ theo dõi dùng path template và status; tệp trả ra không chứa body, cookie, identifier thật, hoặc log truy cập. FastAPI 0.165 có router include trì hoãn nên ghi path template sau khi áp prefix; kiểm thử nhanh xác nhận nhìn thấy auth và route gốc. `git diff --check` và Ruff trên các file mới/sửa sạch.

## 2. API có thay đổi thực tế

| API | Mốc | Đối chứng |
| --- | --- | --- |
| GET `/api/admin/feedback` | `e508f4d` | **3→2** câu đọc sau auth; tái dùng số đánh giá trong báo cáo thay truy vấn đếm lại. |
| GET `/api/admin/gaps` | `e508f4d` | **4→3** câu đọc sau auth; tổng đã lọc lấy cùng nhóm dữ liệu. |
| POST `/api/chat`, POST `/api/chat/stream` | `f9ab727` | **4→2** câu đọc quota/trạng thái cho turn mới, **7→2** cho turn tiếp. Đọc hàng trước trả lời và đọc lại bên trong giao dịch khi ghi, không cache quota, giữ thứ tự kiểm và không đổi ngữ nghĩa JSON/SSE. |
| GET `/api/study-updates` | `d798a27` | **20→2** câu đọc tin cho 10 chủ đề trên PostgreSQL. Giữ đường SQLite vì gom query tại đó chậm hơn trong fixture. Phản hồi PostgreSQL giữ cả thứ tự, bản ghi cùng ngày, giới hạn top 3 cho từng nguồn và tình trạng xuất bản/hiệu lực. |

Feedback/gaps: 1.200 lượt giả, 960 đánh giá, 300 đối soát, toàn bộ JSON khớp ở 15 biến thể filter/page. SQLite in-process median thời gian đọc feedback 2,640→2,341 ms, gaps 3,519→2,839 ms qua 6 block xen kẽ ×8 mỗi phiên bản; không phải thời gian HTTP/PG hoặc p95. Chat đếm đúng các câu đọc quota/trạng thái, không đếm các lệnh DB khác của toàn request, không đo tốc độ mô hình.

### Đối chứng riêng bước đọc tin Study

2.501 sách + 92 hướng dẫn mô phỏng, mỗi chế độ 12 cặp A/B luân phiên, cùng kết nối PostgreSQL 16.16, ghi nhận p50 phần lấy tin sau khi vào transaction. Không gồm đăng nhập, checkout, toàn bộ HTTP, pool tải đông hoặc AI. Mọi danh sách khớp từng mục/đúng thứ tự với đối chứng, 60 mục khi theo dõi 10 chủ đề.

| Bố trí | Chủ đề | Trước → sau |
| --- | ---: | ---: |
| TCP loopback | 1 | 8,33 → 8,75 ms |
| TCP loopback | 10 | 87,44 → 81,01 ms |
| Proxy loopback thêm danh nghĩa ~30 ms/lượt | 1 | 85,44 → 45,27 ms |
| Proxy loopback thêm danh nghĩa ~30 ms/lượt | 10 | **721,86 → 130,66 ms** |

Số thô/hashes ở `api-study-paired.json`; không diễn giải thành tốc độ toàn site. Lượt native PostgreSQL riêng xác nhận thay publish có hiệu lực ngay ở yêu cầu kế tiếp.

## 3. Giới hạn và bước tiếp theo

- Không có thay đổi schema, TTL, giới hạn bảo mật, quyền hoặc logic release. Đã kiểm upgrade/downgrade theo suite PostgreSQL nhưng chưa triển khai staging, chưa chạy tải 50 người hoặc soak 24–72 giờ trên bản này. Không gộp với số liệu cũ từ `85a13c4`, từng không đạt p95 500 ms ở phép đo khác.
- Điểm cần ưu tiên tiếp: đo mặc định `/api/catalog`, trang chi tiết có gợi ý và tồn kho, và tải admin trên staging tương đương với proxy/DB riêng. Lượt này tái hiện đường lọc tồn kho `available=true` 2 lần checkout cho fixture 404 ID và lần mở DB không cần với toàn tài liệu số, chưa tích hợp patch cũ. Không đổi ngưỡng p95 hoặc cache trạng thái mượn để đo đẹp.
- Phải xác minh OCR tiếng Việt thật, LLM thật và kết nối tích hợp được phép trên staging trước khi khẳng định sẵn sàng phát hành. Không push, deploy hoặc khởi động dịch vụ thực hiện các bước này.
