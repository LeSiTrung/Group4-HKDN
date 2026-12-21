# Bảo vệ D7 trong 10 phút

## Chuẩn bị trước buổi trình bày

Mở [slide](bao-ve.pdf), [báo cáo](main.pdf), [bảng đánh giá](../../validation/2026-12-19-evaluation-ablation.md) và [bảng tải](../../validation/2026-12-20-production-readiness.md) trên máy. Mở sẵn ảnh [bạn đọc](images/ui-reader-workspace.png) và [quản trị](images/ui-admin-portal.png). Tắt thông báo, ẩn bảng điều khiển có đường dẫn hoặc thông tin tài khoản, kiểm tra phông chữ và tỷ lệ chiếu 16∶9.

Từ thư mục gốc trên máy Windows đã cài phụ thuộc theo [README](../../../README.md), chạy `./scripts/defense.ps1 -Build`. Khi cần nạp danh mục, dùng thêm `-Catalog` với đường dẫn đến bản SQLite thử đã duyệt. [Trình chạy](../../../scripts/defense.py) dùng thư mục riêng `tmp/defense-local`, giữ trạng thái qua các lần mở và chỉ nhập danh mục một lần. Chỉ dùng dữ liệu thử. Không bật đường hầm, dùng tài khoản thật hoặc mở thiết lập sản xuất.

Kiểm tra `http://127.0.0.1:18091/health`, `/ready` và trang chủ. Chuẩn bị hai cửa sổ tách phiên cho bạn đọc và quản trị thử đã có sẵn. Chọn trước một cuốn in còn bản, ghi lại nhan đề, mã và số bản rỗi. Chuẩn bị một ảnh chữ tiếng Việt tự tạo để thử OCR. Nếu thiếu dữ liệu hoặc tài khoản, dùng phần dự phòng tương ứng. Bản demo mặc định **tắt mô hình sinh, vectơ và đồng bộ OPAC**, dùng SQLite. Phép thử PostgreSQL, Qdrant và mô hình được trình bày bằng hồ sơ riêng.

## Lời dẫn và trình tự

| Thời gian | Trang chiếu | Thao tác và điều cần chứng minh |
|---|---|---|
| 0–1 phút | 1–2 | “Khi em hỏi về sách Python, số bản và phí trễ hạn, mỗi ý cần một loại bằng chứng.” Nêu giới hạn dữ liệu công khai và tồn kho cục bộ. |
| 1–2 phút | 3–4 | Chỉ vào hai nhánh sau PostgreSQL. Giải thích ghi giao dịch và cập nhật vectơ bất đồng bộ. Với câu nhiều ý, minh họa cách ghép nguồn theo từng phần. |
| 2–4 phút | 5–6 | So sánh dòng từ khóa và dòng lai. Trên cả bộ, Hit@1 bằng nhau. Riêng 24 câu bổ sung, Hit@1 giảm dù Recall@5 tăng. Giải thích 72/72 là độ phủ URL hồi quy. |
| 4–5 phút | 7 | Đọc đường ngưỡng 500 ms và điểm chậm nhất bản sau (451,34 ms) trên đối chứng 50 users; bổ sung kết quả triển khai thật PR #7 (pipeline PostgreSQL giảm 869 → 349 ms trên Instabox) và PR #8 (nạp ấm giảm truy vấn đầu 1.219 → 323 ms, thực tế 60,8 ms laptop / 219 ms Instabox). |
| 5–6 phút | 8 | Hỏi “Làm sao tra cứu sách trên OPAC?” rồi “Làm sao biết sách còn trên giá?”. Chỉ liên kết trong câu trả lời. Hỏi “Phí quá hạn là bao nhiêu?” và đối chiếu cảnh báo cần xác nhận. Nếu thiếu nguồn hoặc có số tiền vô căn cứ, ghi nhận lỗi ngay. |
| 6–7 phút | 8 | Tìm đúng nhan đề đã chuẩn bị. Mở bản in, ghi nhận tồn, đặt mượn một lần, đối chiếu mã phiếu và tồn. Hủy đặt để hoàn nguyên (nhấn mạnh bước xác nhận chống bấm nhầm). Mở tài liệu số và phân biệt liên kết đọc với quyền mượn sách in. |
| 7–8 phút | 8–9 | Trong Góc học tập, thử OCR với ảnh mẫu và thẻ ôn tập chọn từ khóa. Chuyển sang phiên quản trị thử: bấm `Ctrl+K` tìm nhanh phân hệ, mở màn hình nhập tài liệu từ tệp minh họa bảng ánh xạ cột OPAC (đạt 98/98 dòng mẫu thật) và mở bản nháp đối chiếu nguồn. Không xuất bản. |
| 8–10 phút | 10 | Nêu hai rủi ro còn lại là thẩm định chính sách và đối soát với hệ thống thật. Đọc ba kết luận nghiệm thu theo đúng phiên bản. Mời hội đồng chọn một câu hỏi ngoài bộ mẫu. |

Sau buổi diễn, kiểm tra không có phiếu thử mới ở trạng thái mở, đăng xuất hai phiên và dùng Ctrl+C ở cửa sổ đã chạy máy chủ.

## Nếu có sự cố

- **Không có mạng**. Chỉ URL đã lưu, không tuyên bố trang nguồn đang truy cập được. Trình bày một tình huống cần xác nhận từ [nhãn câu hỏi](../../../tests/evaluation/independent-library-2026-11-07.json).
- **Không có Qdrant hoặc Ollama**. Tiếp tục demo ngoại tuyến, nêu rõ cấu hình. Mở [thực nghiệm FAQ](../../validation/2026-12-19-faq-source-recall.md) cho phần đối chiếu. Không quy điểm của luồng xác định cho mô hình sinh.
- **Mất kết nối sau khi bấm đặt**. Dừng thao tác ghi, kiểm tra lại danh sách phiếu, mã sách và tồn kho. Không gửi lại yêu cầu khi chưa xác định giao dịch cũ.
- **Không có tài khoản, danh mục hoặc OCR**. Chuyển sang ảnh lưu và sơ đồ trạng thái ở chương 3. Ghi rõ thao tác chưa được thực hiện trực tiếp. Không cấp quyền tạm thời.
- **Không khởi động được máy chủ**. Sau 30 giây chuyển sang bản PDF và minh chứng đã mở. Không chạy thử trên tên miền thật. Nếu máy chiếu lỗi, dùng bản in trang 5–7 và hai trang cuối báo cáo.

## Phản biện dự kiến

1. **Vì sao cần vectơ khi tìm ngoại tuyến nhiều ý cũng đạt 0,9615?** Trên 13 câu, hai cách cùng Recall@5. Mô hình lai theo thứ hạng có MRR cao hơn, nhưng cần thêm câu mới, độ trễ và chi phí tài nguyên trước khi chọn mặc định.
2. **Một nguồn đúng ở vị trí thứ hai được chấm thế nào?** Nếu đó là nguồn đúng đầu tiên, Hit@1 bằng 0 và điểm nghịch đảo thứ hạng bằng 1/2. Nếu câu cần hai nguồn và chỉ tìm thấy một trong năm kết quả thì Recall@5 bằng 1/2.
3. **Sao báo cáo vừa ghi 39,6% vừa ghi 100%?** Đó là hai phiên bản trên cùng 24 câu. Sau khi chỉnh ghép nguồn, tập này là hồi quy. Mốc trước và sau được tách ở hai phụ lục.
4. **72/72 có chứng minh không bịa thông tin?** Phép đo chỉ xét đủ URL kỳ vọng. Sáu URL ngoài nhãn vẫn cần xét thủ công. Cần chấm từng mệnh đề, mức hỗ trợ của nguồn và việc từ chối sai.
5. **92/92 và 72/72 có cộng được không?** Không. Một bộ chấm điều kiện theo ca, bộ còn lại chấm tập URL qua SSE. Có thể trùng câu và khác đơn vị đo.
6. **Khi hai sinh viên cùng đặt bản cuối thì sao?** Kiểm tra tồn tại thời điểm ghi trong giao dịch. Chứng cứ cần có là tối đa một phiếu mở cho bản cuối và tồn không âm. Không suy từ ảnh hiển thị.
7. **Ứng dụng có cập nhật hệ thống lưu thông của trường không?** Demo chỉ quản lý kho của ứng dụng. Liên kết OPAC dùng để đối chiếu. Muốn ghi sang hệ thống trường phải có thẩm quyền và cơ chế đối soát.
8. **Điều gì xảy ra nếu Qdrant chậm?** Kho quan hệ vẫn giữ dữ kiện nghiệp vụ. Hàng đợi lưu thay đổi cần đồng bộ. Kiểm tra số sự kiện chờ, lỗi và độ mới trước khi kết luận chỉ mục đã bắt kịp.
9. **Tại sao không dùng trung vị p95 để nghiệm thu?** Trung vị có thể che lượt vượt ngưỡng. Mỗi lượt ở 50 máy khách phải có p95 không quá 500 ms, không lỗi và không lệch dữ liệu.
10. **Có thể khôi phục bằng cách chép đè bản sao lưu không?** Bản sao cũ có thể thiếu phiếu tạo sau thời điểm sao lưu. Phải phục hồi vào đích tách biệt, khóa hoặc đối soát phần phát sinh và phân biệt quay lui ứng dụng với khôi phục dữ liệu.
11. **Có thể khẳng định toàn hệ thống không có dữ liệu cá nhân?** Không. Tài khoản và phiếu mượn cần định danh. Cần hạn chế ghi truy vấn thô, kiểm soát quyền đọc và rà soát văn bản người dùng tự nhập.
12. **Kết quả nào còn thiếu trước triển khai?** Theo ma trận của commit bàn giao, đọc từng mục FAIL và NOT VERIFIED. Đo tải staging và thử bền 24–72 giờ nằm ngoài đợt này. Không suy ra phê duyệt triển khai từ bài bảo vệ.
13. **Vì sao tra cứu trên mạng thật từng chậm ~870 ms–1,2 giây và nhóm đã xử lý thế nào?** Do hai nguyên nhân đo được trực tiếp: (1) gửi tuần tự lệnh thiết lập giao dịch tới Supabase qua mạng công cộng — khắc phục bằng `psycopg` pipeline (PR #7, giảm 869 → 349 ms); (2) truy vấn đầu tiên sau khởi động chưa được nạp ấm theo đúng nhánh chính xác + từ đồng nghĩa — khắc phục bằng nạp ấm gợi ý ID nhưng vẫn kiểm tra tồn kho theo từng yêu cầu (PR #8, giảm 1.219 → 323 ms).
14. **Nhập hàng loạt từ tệp OPAC/PDF có rủi ro ghi đè hay sai định dạng không?** Không tự xuất bản. Bộ đọc phân tích ánh xạ từng cột tiếng Việt, nhận diện phân loại OPAC thực tế (98/98 dòng hợp lệ), đánh dấu trùng lặp theo nguồn/ISBN và cho phép cán bộ sửa trực tiếp từng dòng lỗi ngay trên bản xem trước trước khi lưu bản nháp.
15. **Khi tắt máy phụ (laptop), Cloudflare Worker có làm chậm truy cập công khai không?** Worker sử dụng cache trạng thái `/ready` cho truy vấn đọc an toàn (tự failover nếu máy gặp lỗi), áp dụng cơ chế tạm nghỉ thích nghi (30s → 2p → 5p → 10p khi máy chính tắt kéo dài) và hỗ trợ cấu hình `UTH_PRIMARY_ORIGIN=instabox` để không tốn vòng chờ thăm dò máy đã tắt.

## Tự đánh giá theo góc nhìn hội đồng

| Điểm dễ bị bác bỏ | Cách đã xử lý | Bằng chứng còn cần |
|---|---|---|
| Quy toàn bộ tiến bộ cho mô hình | Tách xếp hạng, ghép nguồn, kiểm tra URL và giao dịch | Nhãn mới do thủ thư chấm độc lập |
| Lấy điểm tốt nhất từ nhiều mốc | Nêu commit, cấu hình và cỡ mẫu tại từng bảng chính | Kết quả mốc cuối trong hồ sơ nghiệm thu |
| Nhầm kho demo với kho trường | Phân biệt SQLite, PostgreSQL trực tiếp và kho đồng bộ cũ | Biên bản tích hợp có thẩm quyền |
| Suy ra trải nghiệm từ độ trễ | Ghi riêng số đo HTTP và giới hạn thử nghiệm | [Phiếu sinh viên và quy trình đánh giá](../thu-nghiem-ban-doc.md) |

Trước khi nộp, đối chiếu quy định học phần về mẫu bìa, phân công, trình bày việc dùng AI và chữ ký. Kho mã chưa cung cấp xác nhận chính thức cho các nội dung này.