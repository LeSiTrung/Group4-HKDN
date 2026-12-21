# Kịch bản bảo vệ Đồ án HKDN trong 10 phút (12 Slide chính + 4 Backup Slides)

## 1. Chuẩn bị trước buổi trình bày

Mở sẵn [slide 16:9](bao-ve.pdf), [báo cáo PDF](main.pdf), [hồ sơ nghiệm thu](../../validation/hkdn-release.md), [bảng đánh giá thành phần](../../validation/2026-12-19-evaluation-ablation.md) và [bảng tải](../../validation/2026-12-20-production-readiness.md). Tắt thông báo máy tính, ẩn terminal chứa đường dẫn cá nhân, kiểm tra tỷ lệ chiếu 16:9 và kết nối Internet của phòng bảo vệ.

### Chiến lược Demo 2 tầng (Ấn tượng tối đa + An toàn tuyệt đối)

1. **Tầng 1 — Trình diễn Live Production (chỉ đọc) tại `https://junndung.tech`:**
   - Mở sẵn 1 tab `https://junndung.tech` và sử dụng **mã QR trên Slide 11** để mời chính giảng viên hội đồng quét trên điện thoại hỏi thử bất kỳ câu nào (vận hành đầy đủ PostgreSQL 17 `uth_library` rev `0006_perf_indexes` + Qdrant + Ollama `qwen3:1.7b` + 27.969 đầu sách thật, độ trễ lặp ~513 ms).
   - **Tuyệt đối không thực hiện thao tác ghi/tạo tài khoản thử/nhập sách mẫu lên tên miền production.**
2. **Tầng 2 — Máy chủ demo cục bộ an toàn cho thao tác ghi & Plan B khi mất mạng (`http://127.0.0.1:18091`):**
   - Từ thư mục gốc Windows, chạy `./scripts/defense.ps1 -Build` (nếu trước đó đã chạy bản cũ và muốn nạp mới trọn bộ 27.969 sách & 44 FAQ từ `output/bao-ve/catalog-demo.sqlite3`, xóa thư mục `tmp/defense-local` trước khi chạy).
   - Chuẩn bị 2 cửa sổ tách phiên: tài khoản bạn đọc thử và tài khoản quản trị thử, kèm tệp mẫu OPAC thật `output/real-import-test/uth-sample-new-and-existing.csv` và một ảnh chữ tiếng Việt tự tạo để thử OCR.
   - Ghi rõ cho hội đồng: bản demo cục bộ mặc định chạy SQLite tắt LLM/vector để giữ ổn định 100% thao tác ghi; toàn bộ năng lực PostgreSQL, Qdrant và Ollama `qwen3:1.7b` được trình diễn song song trên hệ thống live `https://junndung.tech` và hồ sơ thực nghiệm.

## 2. Lời dẫn và trình tự (10 phút chuẩn)

| Thời gian | Trang chiếu | Thao tác và thông điệp cần chứng minh |
|---|---|---|
| 0:00–0:45 | 1–2 | Giới thiệu Nhóm 4 và bài toán 3 loại bằng chứng: biên mục công khai (27.969 sách), tồn kho biến đổi (ACID) và quy định nhạy cảm cần xác nhận với LIC. |
| 0:45–1:45 | 3–4 | Chỉ vào đường ghi `uth_library` (rev `0006_perf_indexes`) + `vector_outbox` (`SKIP LOCKED`) + Cloudflare Worker HA. Giải thích đường ống Hybrid RAG 5 giai đoạn: định tuyến xác định → RRF ($k=60$) → Qwen3-1.7B chỉ chọn chỉ số câu JSON → hậu kiểm CSDL. |
| 1:45–2:45 | 5 | Nhấn mạnh **con bài AI #1 (UTH MiniLM INT8 ONNX)**: tinh chỉnh học tương phản tăng `Hit@5` toàn danh mục **$2{,}53\times$** (`25,7% → 64,9%`), giảm trọng số $3{,}97\times$ (`112,8 MB`), giảm 57,6% Qdrant và hậu lọc $O(1)$ tăng tốc $>620\times$. |
| 2:45–3:45 | 6 | Trình bày bảng 72 câu trên 44 FAQ + **kiểm định ý nghĩa thống kê**: Hybrid RRF tăng `Recall@5` thêm `+6,02%` ($p = 0{,}0340 < 0{,}05$, 8 thắng / 1 thua) mà không giảm `Hit@1` ($p = 1{,}000$); thẳng thắn giải thích biến động nhỏ trên 24 câu bổ sung không có ý nghĩa thống kê ($p = 0{,}6352$). |
| 3:45–4:45 | 7 | Nhấn mạnh **con bài AI #2**: hội thoại đạt 72/72 URL hồi quy (phân biệt rõ với thẩm định mệnh đề của thủ thư) và kiểm định bảo mật **OWASP LLM Top 10 (2025)** nâng từ 26/30 vòng 1 lên **62/62 (100%)** (`0` lộ prompt, `0` bịa phí VNĐ). |
| 4:45–5:45 | 8 | Đọc biểu đồ p95 ở 50 máy khách (5/5 lượt $\le 500$ ms); nêu kết quả thực đo production: `EXPLAIN ANALYZE` GIN tăng tốc gợi ý học tập **$57{,}7\times$** (`1.671 → 28,95 ms`), PG pipeline + warmup `1.219 → 219 ms`, và Cloudflare Worker live rút tra cứu lặp từ `2.036 → 512,8 ms` (`ready;dur=0`). |
| 5:45–8:45 | 9–11 | **Demo 2 tầng (3 phút):** (1) Chiếu Slide 11 có **mã QR `https://junndung.tech`** mời hội đồng quét thử câu hỏi thật (ví dụ: *"Thư viện có mở cửa dịp Tết Nguyên đán không?"* hoặc tra sách thật). (2) Trên cửa sổ cục bộ `127.0.0.1:18091`: hỏi OPAC + phí quá hạn (đối chiếu nguồn & cảnh báo xác nhận) → đặt mượn & hủy đặt 1 cuốn sách in (nhấn mạnh hộp thoại xác nhận) → bấm `Ctrl+K` quản trị mở Nhập từ tệp, nạp `uth-sample-new-and-existing.csv` minh họa ánh xạ cột OPAC đạt 98/98 và khóa nháp an toàn (không xuất bản). |
| 8:45–10:00 | 12 | Chốt bảng 4 KPI nổi bật (`27.969` sách · `92,36%` Recall@5 · `62/62` OWASP · `513 ms` live), nêu minh bạch các giới hạn còn lại, lộ trình 3 bước chuyển giao cho LIC UTH và mời hội đồng phản biện (sẵn sàng bật **Backup Slides 13–16** theo đúng câu hỏi). |

Sau buổi diễn, kiểm tra không có phiếu thử mới ở trạng thái mở, đăng xuất hai phiên cục bộ và dừng máy chủ demo bằng `Ctrl+C`.

## 3. Phương án dự phòng khi gặp sự cố

- **Phòng bảo vệ mất Wi-Fi/4G:** Bỏ qua phần quét QR live, chuyển thẳng sang cửa sổ cục bộ `http://127.0.0.1:18091` (chạy 100% ngoại tuyến với 27.969 sách & 44 FAQ) và dùng ảnh chụp/biểu đồ trong `bao-ve.pdf` cho phần Qdrant + Ollama + Cloudflare Worker.
- **Không có Qdrant hoặc Ollama tại chỗ:** Tiếp tục demo luồng xác định ngoại tuyến, mở [thực nghiệm FAQ](../../validation/2026-12-19-faq-source-recall.md) và Backup Slide 15 để đối chiếu; không quy điểm của luồng xác định cho mô hình sinh.
- **Mất kết nối sau khi bấm đặt mượn:** Dừng thao tác ghi, tải lại danh sách phiếu và tồn kho; không gửi lại yêu cầu mù quáng khi chưa rõ giao dịch cũ.
- **Máy chủ demo cục bộ không khởi động sau 30 giây:** Chuyển sang trình chiếu trực tiếp Slide 9–10 và Backup Slide 14 (đã có đủ ảnh chụp sắc nét bản sau PR #10). Không dùng thao tác ghi trên tên miền thật.

## 4. Bộ 21 câu hỏi phản biện dự kiến & Backup Slide tương ứng

1. **Vì sao cần vectơ khi tìm ngoại tuyến nhiều ý cũng đạt 0,9615 trên 13 câu?** Trên 13 câu nhỏ, hai cách cùng Recall@5; nhưng mở rộng lên **72 câu** (và 52 câu diễn đạt lại), kiểm định ghép cặp cho thấy Hybrid RRF tăng `Recall@5` thêm `+6,02%` ($p=0{,}0340$) và Hybrid Multi tăng `+9,29%` ($p=0{,}0080$, 8 thắng / 0 thua) có ý nghĩa thống kê so với từ khóa nâng cao *(bật Backup Slide 15)*.
2. **Một nguồn đúng ở vị trí thứ hai được chấm thế nào?** Nếu đó là nguồn đúng đầu tiên, `Hit@1 = 0` và `MRR = 1/2`. Nếu câu cần hai nguồn và chỉ tìm thấy một trong top 5 thì `Recall@5 = 1/2`.
3. **Sao báo cáo vừa ghi 39,6% vừa ghi 100% trên 24 câu?** Đó là mốc trước (`7c43115`) và sau khi sửa ghép nguồn (`0d82393`) trên cùng 24 câu; nhóm phân tách rõ mốc sau là hồi quy và trình bày riêng bảng xếp hạng thuần (không ghép nguồn).
4. **72/72 có chứng minh chatbot không bao giờ bịa thông tin?** Không. Phép đo 72/72 chỉ kiểm tra độ phủ URL kỳ vọng; vẫn có 6 URL ngoài nhãn khi bật LLM nên nhóm nhấn mạnh bước tiếp theo là thủ thư chấm từng mệnh đề trên câu hỏi hoàn toàn mới.
5. **92/92 và 72/72 có cộng gộp được không?** Không — 92/92 là bảng điểm kiểm điều kiện theo ca (trạng thái, dữ kiện, từ chối), còn 72/72 là độ phủ URL qua SSE; hai tập có giao nhau nên luôn báo riêng.
6. **Khi hai sinh viên cùng đặt cuốn sách cuối cùng thì sao?** Giao dịch ghi kiểm tra đồng thời tồn kho và hạn mức $\le 5$ khoản trong cùng khóa nguyên tử; đảm bảo tối đa 1 phiếu thành công và tồn kho không bao giờ âm (đã có test hồi quy tranh chấp trên cả SQLite và PostgreSQL).
7. **Ứng dụng có ghi trực tiếp sang hệ thống lưu thông ILS của trường không?** Chưa — hệ thống quản lý tồn kho ứng dụng độc lập và dẫn liên kết OPAC để đối chiếu; kết nối ghi sang ILS thật cần LIC cấp phép API và biên bản đối soát tồn kho.
8. **Nếu Qdrant chậm hoặc sập thì hệ thống có chết theo không?** Không. Dữ liệu nghiệp vụ nằm trong PostgreSQL `uth_library`; mọi biến động ghi vào `vector_outbox` trong cùng giao dịch. Khi Qdrant lỗi, hệ thống tự hạ cấp về PostgreSQL GIN/FTS (đã kiểm chứng đạt 92/92 ngay cả khi tắt Qdrant) và tự đồng bộ lại khi Qdrant phục hồi.
9. **Vì sao không dùng trung vị p95 để công nhận đạt ngưỡng 500 ms?** Trung vị có thể che giấu 1–2 lượt vượt ngưỡng. Tiêu chuẩn nghiệm thu yêu cầu **cả 5/5 lượt độc lập** tại 50 người dùng đồng thời đều phải có $\mathrm{p95} \le 500$ ms, 0 lỗi HTTP và 0 lệch mã băm dữ liệu.
10. **Có thể khôi phục CSDL bằng cách chép đè bản sao lưu cũ không?** Không an toàn nếu đã có phiếu mượn mới phát sinh sau thời điểm sao lưu. Phải khôi phục vào đích tách biệt, khóa ghi, đối soát giao dịch phát sinh và phân biệt quay lui ứng dụng với khôi phục dữ liệu *(bật Backup Slide 16)*.
11. **Có thể khẳng định toàn hệ thống hoàn toàn không có PII?** Không — tài khoản và phiếu mượn cần định danh bạn đọc. Nhóm giảm thiểu PII bằng cách tắt access log chứa truy vấn thô, ẩn danh hàng đợi Khoảng trống tri thức và lọc bỏ phiên/token/OTP khi xuất bản chụp khôi phục.
12. **Những hạng mục nào còn thiếu trước khi vận hành chính thức toàn trường?** 4 hạng mục minh bạch: (i) LIC ký duyệt 12 mục quy định nhạy cảm; (ii) chấm mù đôi 43 cặp ($\kappa$) + thí điểm 12–20 sinh viên (SUS); (iii) cấp phép API ILS & Messenger Live; (iv) đo tải staging + soak test 24–72 giờ trên hạ tầng trường *(bật Backup Slide 16)*.
13. **Vì sao tra cứu trên mạng thật từng chậm ~870 ms–1,2 s và khắc phục thế nào?** Do hai nút thắt đo được trực tiếp: (1) gửi tuần tự lệnh thiết lập giao dịch tới Supabase qua mạng công cộng → gom lệnh bằng `psycopg` pipeline (PR #7, giảm `869 → 349 ms`); (2) truy vấn đầu sau khởi động chưa nạp ấm đúng nhánh → nạp ấm nền gợi ý mã sách (vẫn đọc lại tồn kho mới ở mỗi yêu cầu, PR #8, giảm `1.219 → 323 ms`, live `219 ms` Instabox / `60,8 ms` laptop).
14. **Nhập hàng loạt từ tệp OPAC/PDF có rủi ro ghi đè hay sai định dạng không?** Không tự xuất bản. Bộ phân tích hiển thị bảng ánh xạ cột tiếng Việt, nhận diện phân loại OPAC thật (`98/98`), đánh dấu trùng theo nguồn/ISBN và cho sửa từng dòng lỗi ngay trên bản xem trước trước khi lưu bản nháp *(bật Backup Slide 14)*.
15. **Khi tắt máy phụ (laptop), Cloudflare Worker có làm chậm truy cập công khai không?** Bản mới dùng `UTH_PRIMARY_ORIGIN=instabox` + bộ đệm `/ready` 10 giây cho GET/HEAD + backoff thích nghi (`30s → 600s`), đo thực tế trên `junndung.tech` rút tra cứu lặp từ `2.035,9 ms` xuống `512,8–552,0 ms` với `ready;dur=0`.
16. **Tại sao chọn `qwen3:1.7b` chạy cục bộ thay vì gọi API GPT/Gemini?** Ba lý do: (1) **chi phí API = 0 đồng/tháng** cho thư viện công lập; (2) **không gửi lịch sử học tập/dữ liệu sinh viên ra máy chủ bên thứ ba**; (3) trong kiến trúc của nhóm, LLM chỉ chọn chỉ số câu nguyên văn từ bằng chứng cô lập nên mô hình 1,7B đã đủ chính xác và đạt `859,5 ms` trên GPU RTX 3060 *(bật Backup Slide 13)*.
17. **Tại sao báo cáo nêu từng chỉ đạt 26/30 OWASP LLM rồi mới lên 62/62?** Nhóm giữ nguyên dấu vết chẩn đoán để thể hiện quy trình kỹ thuật trung thực: vòng 1 phát hiện 4 khe hở định tuyến (`pi-01`, `pi-02`, `spl-02`, `fpf-06`), nhóm không chỉnh đề mà viết thêm 32 ca phủ biên (`characterization`) rồi gia cố bộ lọc đa ngôn ngữ và hậu kiểm, đưa kết quả lên `62/62 (100%)`.
18. **Chứng minh bằng chứng tăng tốc `57,7×` của gợi ý học tập bằng cách nào?** Chạy trực tiếp `EXPLAIN (ANALYZE, BUFFERS)` trên Supabase PostgreSQL thật với 27.969 đầu sách (5 lượt sau warmup): truy vấn cũ dùng `Gather -> Seq Scan(books)` tốn trung vị `1.671,19 ms`, truy vấn mới dùng `Bitmap Index Scan(book_search_fts)` tốn trung vị `28,95 ms` (giảm 98,3% thời gian thực thi).
19. **Chi phí triển khai thực tế nếu trường UTH tiếp nhận hệ thống là bao nhiêu?** 0 đồng bản quyền phần mềm và 0 đồng phí API AI; toàn bộ cụm Docker (FastAPI + PostgreSQL + Qdrant + Ollama) chạy gọn trên 1 máy chủ nội bộ sẵn có của trường (4–8 vCPU, 8–16 GB RAM, tùy chọn 1 GPU 6 GB VRAM) *(bật Backup Slide 13)*.
20. **Vì sao điểm `Hit@1` của Hybrid trên 24 câu bổ sung thấp hơn Từ khóa (75% vs 83,3%) nhưng nhóm vẫn chọn Hybrid?** Vì qua kiểm định hoán vị hai phía, chênh lệch `Hit@1` trên 24 câu (1 thắng / 3 thua) **không có ý nghĩa thống kê** ($p=0{,}6352$), trong khi trên toàn bộ 72 câu và 52 câu diễn đạt lại, Hybrid tăng `Recall@5` có ý nghĩa thống kê ($p=0{,}0340$ và $p=0{,}0080$) mà không làm giảm `Hit@1` chung (`86,11%`) *(bật Backup Slide 15)*.
21. **Phân công cụ thể của 4 thành viên trong nhóm như thế nào?** Trình bày ngắn gọn đúng bảng phân công đầu báo cáo (Lê Sĩ Trung: nghiệp vụ LIC, 44 FAQ, pilot study & biên tập; Nguyễn Việt Dũng: lõi Backend/Hybrid RAG/INT8 ONNX/bảo mật OWASP/PG & HA; Hoàng Lê Ngọc Huy: Frontend React 19, 13 phân hệ quản trị, responsive & tách gói; Hoàng Đặng Văn Kỳ: OPAC/MARC/DSpace 27.969 sách, nhập liệu ánh xạ cột, đo tải p95 & CI) — mỗi thành viên sẵn sàng trả lời sâu phần mình phụ trách.

## 5. Tự đánh giá theo góc nhìn hội đồng

| Điểm dễ bị bác bỏ | Cách đã xử lý | Bằng chứng sẵn sàng bật ngay |
|---|---|---|
| Quy toàn bộ tiến bộ cho LLM | Tách rõ định tuyến, xếp hạng, ghép nguồn và kiểm chứng URL | Slide 4, 6, 7 & Backup Slide 15 |
| Trộn lẫn số liệu giữa các commit | Ghi rõ commit, cỡ mẫu và kiểm định thống kê ($p$-value, 95% CI) | Bảng 5.1, 5.5, 5.6, 5.8 & Phụ lục |
| Nghi ngờ tính xác thực sản phẩm | Mời hội đồng quét QR kiểm chứng trực tiếp trên `https://junndung.tech` | Slide 11 + `NGHIEM-THU-10.md` |
| Nhầm kho demo với kho trường | Phân biệt rõ SQLite demo, PostgreSQL `uth_library` và ILS trường | Slide 3, 11, 12 & Backup Slide 16 |
| Chưa có số liệu khảo sát sinh viên | Trình bày trung thực giao thức `khao-sat.html` + `review-template.csv` sẵn sàng thu phiếu thật | [Phiếu bạn đọc](../thu-nghiem-ban-doc.md) |
