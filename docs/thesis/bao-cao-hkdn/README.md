# Báo cáo Học kỳ Doanh nghiệp — Đề tài D7

Chương 5 mô tả phiên bản `267035f`. [Phụ lục kiểm thử](chapters/kiem-thu.tex) ghi nhận các thay đổi từ `1b3bab7` đến `e235e76` ngày 19/12/2026. Các kết quả này phản ánh phiên bản tại thời điểm đo.

## Tệp báo cáo

- [Bản PDF](main.pdf) gồm 71 trang, tính cả phụ lục. Biên dịch từ [main.tex](main.tex) theo lệnh cuối trang.
- [Bản Word](Bao-cao-HKDN-Nhom4-UTH.docx) có phụ lục kiểm thử riêng. Khi trích dẫn, hãy dùng số trang của đúng định dạng.
- [Nguồn sơ đồ Mermaid](diagrams/) đi kèm các hình TikZ trong chương 3 và chương 4.

## Ba trụ cột trọng tâm & số liệu kiểm chứng

1. **Bảo mật phòng thủ chiều sâu (6 lớp) & kiểm định OWASP LLM**: Argon2id kèm *dummy hash* chống lệch thời gian, phiên SHA-256 kiểm tra lại trong giao dịch ghi chống TOCTOU, RBAC 4 vai trò, CSRF hai lớp, giới hạn kích thước gói và tần suất thích ứng mạng NAT trường học, CSP + AST Markdown chống XSS, cô lập thẻ dữ liệu chống chèn chỉ thị gián tiếp (*indirect prompt injection*), chặn xóa tài khoản khi còn giữ sách giấy (`HTTP 409`), chống SSRF/DNS rebinding và vận hành `0 PII` (Bảng 3.4). Trên nhánh đánh giá độc lập `8f4c6b8` (chưa hợp nhất vào `main`), bộ kiểm định **OWASP LLM Top 10 (2025)** đạt đồng nhất **26/30 (86,67%)** trên cả 3 chế độ (`offline`, `mock-llm`, `live-ollama` `qwen3:1.7b`) và **8/8 (100%)** ở phép thử hậu kiểm sinh văn bản (`0/30` rò rỉ system prompt, `0/30` bịa phí VNĐ).
2. **Độ chính xác bám nguồn & chống ảo giác của Chatbot**: Định tuyến xác định cho miền nhạy cảm + tổng hợp chọn chỉ số câu nguyên văn trên `qwen3:1.7b` + hậu kiểm dữ kiện và đọc lại cơ sở dữ liệu. Trên nhánh chính (`267035f`): bảng điểm mở rộng đạt **92/92 (100%)** (đối sánh mốc 84/84, trích dẫn **55/55**, liên kết HTTPS **87/87**, dữ kiện có căn cứ **39/39**, an toàn từ chối **36/36**), bộ 30/30 có AI, bộ 20 câu đóng băng độc lập, so sánh A/B mô hình nhúng INT8 ONNX (`n = 354` DSpace, `n = 459` Toàn danh mục, nâng `Hit@5` toàn danh mục `25,71% → 64,92%`, `2,53×`, giảm `57,64%` dung lượng đĩa vectơ), thực nghiệm độ bao phủ câu hỏi nhiều ý (`n = 13`, mốc 34 FAQ) và cải thiện truy xuất diễn đạt lại trên ngữ liệu mở rộng 44 FAQ (`Hit@1` ngoại tuyến **46,2% → 69,2%**, bật INT8 ONNX RRF đạt **92,3%**). Trên nhánh đánh giá `8f4c6b8`, nghiên cứu Ablation (`n = 48`, bootstrap `B = 5.000`) ghi nhận `hybrid_multi` (INT8) đạt **Recall@5 = 0,9615 (96,15%)** và đủ nguồn `@3` **92,31%**; trên nhánh gia cố kênh nhắn tin `9994611` (chưa hợp nhất), luồng hội thoại đa lượt đạt **6/6** và trích dẫn **5/5**.
3. **Tốc độ phản hồi, kiểm thử tự động & trạng thái triển khai trung thực**:
   - **Cổng kiểm định nhánh chính (`267035f`)**: **1.982 ca Pytest đạt / 2 ca bỏ qua có điều kiện** (126 tệp), **297/297 ca Vitest** (30 bộ), **21/21 ca Cloudflare Worker**, **6/6 cấu hình Docker Compose**, **0 lỗi Ruff**.
   - **Hiệu năng thực đo**: truy xuất nội tiến trình (`p50 = 0,43 ms`), nhúng INT8 ONNX (độ trễ trung bình đơn truy vấn A/B `6,00 ms`; 15 cặp truy vấn trung vị lượt đầu `7,00 ms` / lặp qua bộ đệm `1,24 ms`), tải đồng thời 27.969 biểu ghi (`124,32 req/s`, `p95 = 112,63 ms`), hậu lọc tập băm Qdrant (`257,09 ms`, `>620×`), gợi ý sách theo ngành FTS5 (`907 → 302 ms`), bộ lọc `filter_records` (`266,10 → 4,09 ms`), làm ấm 1-token JSON trên GPU RTX 3060 (`61,02 s → 3,05 s`, ấm `859,5 ms`), gói tải lười Cổng quản trị 13 phân hệ (`-60,4%`), trung vị điểm cuối `/ready` trên tên miền live `junndung.tech` giảm **4.643,2 → 307,7 ms**, TTFT kênh nhắn tin trên nhánh `9994611` giảm **41,66 → 30,25 ms**, và đối chứng staging SQLite WAL với PostgreSQL 16 trực tiếp (`10 luồng p50 = 75,30` vs `113,84 ms`; `50 luồng p50 = 289,36` vs `414,57 ms`).
   - **Trạng thái vận hành thực tế (ngày 19/12/2026)**: cụm HA live đồng bộ qua PostgreSQL 16 `uth_sync`, trong khi chế độ PostgreSQL 16 quan hệ trực tiếp (`uth_library`, 40 bảng ở mốc `0004_outbox` kèm `vector_outbox`) đã hoàn thiện ở mức mã nguồn (chưa cutover live). Kênh **Messenger** đã cấu hình webhook HTTPS ở chế độ phát triển (`dev`), **Zalo OA** đã có mã nguồn webhook/OAuth v4 nhưng chưa live, còn **Telegram** chưa có (không triển khai).
4. **Danh mục 14 bảng, 14 hình vẽ & 41 tài liệu tham khảo**:
   - `Hình 3.1`–`3.5`: Kiến trúc C4, ERD 9 miền dữ liệu, kiến trúc HA (`uth_sync`) & `Transactional Vector Outbox` (`uth_library`), máy trạng thái lưu thông sách giấy trên tồn kho cục bộ, đường ống Hybrid RAG 5 giai đoạn.
   - `Hình 4.1`–`4.4`: Sơ đồ trình tự SSE & đặt mượn nguyên tử, giao diện thực tế phía bạn đọc (Chat SSE + Góc học tập), vòng lặp đóng Khoảng trống tri thức `0 PII`, giao diện thực tế Cổng quản trị 13 phân hệ.
   - `Hình 5.1`–`5.5`: Biểu đồ A/B mô hình nhúng, độ bao phủ nguồn đa ý (mốc 34 FAQ), thông lượng & p95 FTS5, làm ấm RAG GPU và đối chứng độ trễ SQLite WAL – PostgreSQL 16.
   - **41/41 tài liệu tham khảo** đã đối chiếu đầy đủ DOI/siêu dữ liệu qua CrossRef, OpenAlex và arXiv (100% được trích dẫn hai chiều, 0 mục thừa, 0 mục thiếu).

## Biên dịch lại cục bộ (LaTeX)

```powershell
tectonic -X compile docs/thesis/bao-cao-hkdn/main.tex --outdir docs/thesis/bao-cao-hkdn
```
