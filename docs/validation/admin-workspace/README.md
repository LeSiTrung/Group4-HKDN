# Nghiệm thu cổng quản trị UTH · 21/12/2026

So sánh giao diện tại `2763a9b` với nhánh `feat/admin-workspace`. Hai bản Vite chạy lần lượt trên cùng API thử nghiệm của nhánh mới. SQLite tạm với 28.000 sách được sinh thêm, 3 tài khoản và dữ liệu khởi tạo của ứng dụng. Ảnh có 28.001 tài liệu và 18 mục tri thức sau một lượt tạo bản nháp. Đây là số liệu thử nghiệm. Không thay đổi production.

| Hạng mục | Trạng thái | Bằng chứng và giới hạn |
|---|---|---|
| 13 phân hệ × 390, 768, 1366, 1920 px | PASS | 52 ảnh mỗi bản. Không tràn ngang toàn trang, không có lỗi console hoặc HTTP ≥400 trong phiên Chrome đã đăng nhập. Không khẳng định mọi thành phần con đều đạt WCAG. |
| Nghiệp vụ qua Chrome | PASS | Ctrl+K → “qua han” → mượn trả, tìm Logistics, chuyển trang và đối chiếu nhan đề, tạo và tìm lại FAQ nháp. |
| Giao diện và trạng thái lỗi | PASS | Vitest 379/379 trong 43 tệp. Có kiểm tra chọn nhiều trang, quyền hiển thị, lỗi tải phiếu, kết quả cũ, nhập liệu, xác nhận, đồng bộ và nhật ký. |
| Backend theo phạm vi thay đổi | PASS | 85 ca về migration, tìm kiếm/outbox, chia sẻ, tổng quan, nhật ký và lưu thông. Thử PostgreSQL riêng. Tổng phiếu trên toàn bộ dữ liệu được kiểm tra khi lọc và phân trang. |
| Build và hồ sơ | PASS | Vite build, kiểm tra bằng chứng HKDN, Tectonic 71 trang báo cáo và 10 slide. |
| Mọi nút và mọi vai trò trên trình duyệt, OCR từ máy quét, dịch vụ đồng bộ và RAG thật | NOT VERIFIED | Ma trận kiểm tra khả năng mở từng phân hệ. Các kiểm thử thành phần sử dụng phản hồi mô phỏng. Không ghi vào hệ thống ngoài. |
| Cải thiện tốc độ nhất quán | NOT VERIFIED | Trung vị giảm nhẹ. Có mẫu chậm hơn bản gốc. |
| Production, benchmark staging, soak 24–72 giờ | OUT OF SCOPE | Không phát hành hoặc thay đổi dữ liệu thật. |

## Kiểm tra nâng cấp nhập tài liệu & kho tri thức từ tệp sau 370d0a5

Chạy `node frontend/scripts/book-import.mjs output/admin8/import-final` trên cùng máy chủ fixture loopback `127.0.0.1:18137` (tắt ngay sau khi kiểm tra).

- **Danh mục tài liệu (390 px và 1366 px)**: Tải CSV phân cách `;` có cột tùy chỉnh (`Mã sách`, `Tên riêng`), năm sai định dạng (`202O`) và cột xuất bản ghi `Có`. Xác nhận hiển thị dữ liệu mẫu (`VD: ...`) dưới từng cột, ghép lại `Tên riêng → Nhan đề`, phân tích lại không cần tải lại tệp, dùng **Đến dòng lỗi đầu tiên**, sửa `202O → 2020`, tìm không dấu `nguyen an`, xác nhận 0 tràn ngang hộp thoại và đọc lại từ `/api/admin/books` thấy cả hai bản ghi đều lưu ở chế độ bản nháp.
- **Kho tri thức (390 px và 1366 px)**: Tải CSV có cột `Mã câu hỏi`, `Hỏi đáp`, `Giải đáp`, trạng thái không hợp lệ (`không rõ`) và cột xuất bản ghi `Có`. Xác nhận hiển thị cảnh báo thiếu cột bắt buộc (`Câu hỏi`), ghép `Hỏi đáp → Câu hỏi`, phân tích lại, nhảy tới dòng lỗi để chọn `Đã duyệt nguồn công khai`, xác nhận 0 tràn ngang và đọc lại từ `/api/admin/knowledge` thấy cả hai bản ghi đều lưu bản nháp.
- **Kiểm thử dữ liệu thật thư viện UTH (môi trường cô lập, đọc chỉ đọc từ `library.sqlite3` và PDF LIC)**: Thử nghiệm **98 sách thật** (OPAC sách in, DSpace tài liệu số, nhan đề chứa dấu ngoặc kép/`=`/chấm phẩy, mô tả nhiều dòng, nhãn `Dạng tài liệu` thật của OPAC như `Sách truyền thống`, `Tài liệu số (Toàn văn)`, `Luận án, luận văn`, `Báo tạp chí`, `CD-ROM`) trên Excel mẫu chuẩn (`98/98`), CSV dấu phẩy/chấm phẩy (`98/98`), CSV UTF-16 `sep=;` (`30/30`), JSON (`98/98`), Word bảng (`20/20`), **34/34** mục tri thức thật và **9/9** PDF chính thức của LIC (`113` mục trích xuất, `20/20` trang ảnh quét phục hồi bằng OCR tiếng Việt). Kiểm thử Chrome trên fixture 500 sách thật xác nhận nhập 10 sách mới + lọc 5 sách trùng nguồn, hiển thị khớp 100% trên trang **Tra cứu tài liệu** công khai, cập nhật đè có xác nhận, hoàn tác lô và đối chiếu PDF gốc đều đạt (0 lỗi console/HTTP).
- **Kiểm thử tự động**: **98/98** ca pytest liên quan nhập tệp, bảo mật OOXML/PDF/CSV, hàng đợi nền và OCR tiếng Việt (`REQUIRE_VIE_OCR=1`, 0 skip), **382/382** Vitest (43 tệp), Vite build, Ruff và `scripts/verify_hkdn_evidence.py` đều đạt.

| Kịch bản kiểm chứng | 390 × 844 | 1366 × 844 |
|---|---|---|
| Đối chiếu cột Danh mục | [Ảnh](import-columns-390.png) | [Ảnh](import-columns-1366.png) |
| Kiểm duyệt & tìm không dấu Danh mục | [Ảnh](import-review-390.png) | [Ảnh](import-review-1366.png) |
| Đối chiếu cột & kiểm duyệt Kho tri thức | [Kiểm duyệt 390px](import-knowledge-review-390.png) | [Đối chiếu cột 1366px](import-knowledge-columns-1366.png) |

## Kiểm tra bổ sung cho điện thoại sau 99ffcdd

Chạy `node frontend/scripts/admin-workspace.mjs output/admin8/mobile-final --mobile` với cùng máy chủ thử nghiệm. [Dữ liệu 52 màn hình](mobile-metrics.json) gồm 13 phân hệ trên 320 × 640, 360 × 800, 390 × 844 và 430 × 932. Chỉ số firstRecordY là tọa độ mép trên của thẻ đầu tiên tính từ mép trên vùng hiển thị, đơn vị CSS px. Cả bốn kích thước đều hiển thị phần đầu thẻ ngay khi mở danh mục và kho tri thức.

| 390 × 844 | Bản 99ffcdd | Bản tối ưu di động |
|---|---|---|
| Danh mục | [Trước](current-books-390.png) | [Sau](mobile-books-390.png) |
| Kho tri thức | [Trước](current-knowledge-390.png) | [Sau](mobile-knowledge-390.png) |
| Tổng quan | [Trước](current-status-390.png) | [Sau](mobile-status-390.png) |

Bộ thử kiểm tra tràn ngang toàn trang, chiều rộng các thẻ chuyển từ bảng và một số nút. Thử mở công cụ nhập, mở biểu mẫu sách và FAQ, nhập tiêu đề khi giảm chiều cao xuống 390 px rồi đóng bằng Esc. Chuyển trang sách bằng nút cuối danh sách, xác nhận tiêu điểm và thẻ đầu trang mới trong tầm nhìn. Dữ liệu kiểm thử thay đổi khi tạo bản nháp. Mỗi màn hình danh mục có thêm một yêu cầu có chủ đích để kiểm tra trang 2. Thời gian trong tệp di động không dùng so sánh hiệu năng. Chrome mô phỏng kích thước màn hình, chưa kiểm chứng bàn phím hệ điều hành, Safari hoặc thiết bị thật.

Các số đo đối chứng ban đầu bên dưới thuộc lần kiểm tra trước tối ưu di động.

## Bằng chứng giao diện

| Màn hình | Trước | Sau |
|---|---|---|
| Tổng quan 1366 px | [Ảnh](baseline-status-1366.png) | [Ảnh](current-status-1366.png) |
| Kho tri thức 390 px | [Ảnh](baseline-knowledge-390.png) | [Ảnh](current-knowledge-390.png) |
| Danh mục 768 px | [Ảnh](baseline-books-768.png) | [Ảnh](current-books-768.png) |

Ở 390 px các nút kho tri thức được ngắt theo nhóm. Ở 768 px các trường thông tin sách và nút thao tác được xếp theo chiều dọc. Trên desktop, thanh bên phân nhóm theo công việc, tổng quan có lối vào danh sách cần xử lý. Lấy cảm hứng từ điều hướng và thao tác theo ngữ cảnh của Shopify Polaris. Xem [sổ tay](../../admin-workspace.md).

## Cách đo

- [Trước](baseline-metrics.json) và [sau](current-metrics.json) gồm 48 lần chuyển phân hệ mỗi bản. Trung vị từ 72 xuống 71,5 ms. Tính từ thao tác điều hướng tới khi panel xuất hiện, qua điều kiện tải của bộ thử, phông chữ sẵn sàng và hai khung hình. Không đại diện cho thời gian mọi tác vụ nền kết thúc. Mỗi bản có 52 yêu cầu tới đường dẫn /api/admin/ trong ma trận. Lần mở đầu 1366 px trong ma trận tăng từ 1.382 lên 1.618 ms.
- Đo riêng bằng năm ngữ cảnh trình duyệt mới cho mỗi bản tại 1366 × 768, cùng cookie thử nghiệm, chờ tiêu đề tài nguyên máy chủ, phông và hai khung hình. [Trước](baseline-cold.json) có trung vị 592 ms, tối đa 1.287 ms. [Sau](current-cold.json) có trung vị 583 ms, tối đa 1.413 ms. Trường start và duration là mốc bắt đầu và thời lượng API trạng thái tính bằng ms theo Resource Timing. Máy chủ không khởi động lại giữa các lượt.
- Không suy ra hiệu năng production hoặc benchmark tra cứu 50 người dùng từ các phép đo này. Danh sách tài khoản và FAQ vẫn tải toàn bộ trước khi phân trang ở trình duyệt. Lưu thông đã chuyển tổng hợp trạng thái và ngày đến hạn sang SQL. Kiểm tra riêng với dữ liệu có nhiều ngày đến hạn khác nhau trước khi ước lượng mức tiết kiệm.

## Tái lập trên máy phát triển

Dùng môi trường Python theo CI, Node theo dự án và Chrome. Từ thư mục gốc chạy `npm --prefix frontend ci`, `npm --prefix frontend run build`, sau đó `python scripts/admin_workspace_fixture.py`. Chỉ khởi động thủ công trên loopback. Tắt bằng Ctrl+C sau khi đo. Không dùng thư mục build đang phục vụ người dùng thật.

Trong cửa sổ khác chạy lần lượt các lệnh sau.

```sh
node frontend/scripts/admin-workspace.mjs output/admin8/current
node frontend/scripts/admin-workspace.mjs output/admin8/current --cold
node frontend/scripts/book-import.mjs output/admin8/import-final
npm --prefix frontend test -- --maxWorkers=3
python -m pytest -q tests/test_postgres_migration.py tests/test_postgres_search_and_outbox.py tests/test_shared.py tests/test_admin_analytics_and_gaps.py tests/test_audit_backend_api.py tests/test_circulation.py tests/test_book_file_review.py tests/test_admin_document_import_and_enhancements.py tests/test_admin_ocr_and_catalog_sync.py
```

Đặt UTH_TEST_PG trỏ đến PostgreSQL thử nghiệm riêng cho pytest. Để đối chứng, dùng git archive lấy frontend tại 2763a9b vào thư mục tạm, cài theo lockfile và build vào frontend/dist của bản thử. Chạy cùng bộ đo với thư mục đích baseline và tùy chọn --baseline để bỏ bước tạo dữ liệu. Dùng --cold cho phép đo riêng. Build lại nhánh hiện tại trước khi đo bản mới. Không chạy Vitest đồng thời khi so sánh.
