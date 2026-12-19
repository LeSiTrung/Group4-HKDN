# Báo cáo Học kỳ Doanh nghiệp — Đề tài D7 (LaTeX + Word — bản hoàn thiện đồng bộ 1–1)

Thư mục này được lưu cục bộ trên máy phát triển (đã cấu hình trong `.gitignore`) và chứa trọn bộ luận văn/báo cáo Học kỳ Doanh nghiệp đã cập nhật đồng bộ theo trạng thái mã nguồn và số liệu kiểm chứng thực tế đến ngày **19/12/2026**.

## Sản phẩm hoàn thiện (đồng bộ nội dung 1–1)

- **Bản LaTeX / PDF**: `main.tex` → `main.pdf` (**64 trang A4**, biên dịch bằng Tectonic/XeLaTeX với **0 lỗi**, **0 cảnh báo Overfull/Underfull**, **0 từ tràn lề**).
- **Bản Microsoft Word (.docx)**: `Bao-cao-HKDN-Nhom4-UTH.docx` (**68 trang A4** gồm 1 trang bìa + 10 trang đầu đánh số La Mã `i`–`x` + 57 trang nội dung đánh số Ả Rập `1`–`57`, Mục lục tự động `<w:sdt>` kèm số trang chính xác, 5 công thức khối + 23 biểu thức toán nội dòng chuẩn OMML gốc, 13 bảng chuẩn `booktabs`, 14 sơ đồ/biểu đồ/giao diện độ phân giải 320 DPI).
- **Nguồn sơ đồ chỉnh sửa được (Mermaid)**: `diagrams/01-*.mmd` đến `diagrams/07-*.mmd`.

## Ba trụ cột trọng tâm & quy chuẩn biên soạn

1. **Bảo mật phòng thủ chiều sâu (6 lớp)**: Argon2id kèm *dummy hash* chống lệch thời gian, phiên SHA-256 kiểm tra lại trong giao dịch ghi chống TOCTOU, RBAC 4 vai trò, CSRF hai lớp, giới hạn kích thước gói và tần suất thích ứng mạng NAT trường học, CSP + AST Markdown chống XSS, cô lập thẻ dữ liệu chống chèn chỉ thị gián tiếp (*indirect prompt injection*), chặn xóa tài khoản khi còn giữ sách giấy (`HTTP 409`), chống SSRF/DNS rebinding và vận hành `0 PII` (Bảng 3.4).
2. **Độ chính xác bám nguồn & chống ảo giác của Chatbot**: Định tuyến xác định cho miền nhạy cảm + tổng hợp chọn chỉ số câu nguyên văn trên `qwen3:1.7b` + hậu kiểm dữ kiện và đọc lại cơ sở dữ liệu; báo cáo trung thực bảng điểm mở rộng **92/92 (100%)** (đối sánh mốc 84/84, trích dẫn 55/55, an toàn từ chối 36/36), bộ 30/30 có AI, bộ 20 câu đóng băng độc lập, so sánh A/B mô hình nhúng INT8 ONNX (`n = 354` DSpace, `n = 459` Toàn danh mục) và thực nghiệm độ bao phủ câu hỏi nhiều ý (`n = 13`).
3. **Tốc độ phản hồi & hiệu năng thực đo**: Đầy đủ số liệu thực đo kèm cỡ mẫu cho truy xuất nội tiến trình (`p50 = 0,43 ms`), nhúng INT8 ONNX (`6,00 ms` / lặp `1,24 ms`), luồng SSE qua mạng và ASGI, tải đồng thời 27.969 biểu ghi (`124,32 req/s`, `p95 = 112,63 ms`), hậu lọc tập băm Qdrant (`257,09 ms`, `>620×`), gợi ý sách theo ngành FTS5 (`907 → 302 ms`), bộ lọc `filter_records` (`266,10 → 4,09 ms`), làm ấm 1-token JSON trên GPU RTX 3060 (`61,02 s → 3,05 s`, ấm `859,5 ms`), gói tải lười Cổng quản trị 13 phân hệ (`-60,4%`) và đối chứng lưu trữ SQLite WAL với chế độ tùy chọn PostgreSQL 16 trực tiếp (`uth_library` + `vector_outbox`).
4. **Danh mục 14 hình vẽ & 41 tài liệu tham khảo**:
   - `Hình 3.1`–`3.5`: Kiến trúc C4, ERD 9 miền dữ liệu (30+ bảng), kiến trúc `Transactional Vector Outbox` & HA, máy trạng thái lưu thông sách giấy, đường ống Hybrid RAG 5 giai đoạn.
   - `Hình 4.1`–`4.4`: Sơ đồ trình tự SSE & đặt mượn nguyên tử, giao diện thực tế phía bạn đọc (Chat SSE + Góc học tập), vòng lặp đóng Khoảng trống tri thức `0 PII`, giao diện thực tế Cổng quản trị 13 phân hệ.
   - `Hình 5.1`–`5.5`: Biểu đồ A/B mô hình nhúng, độ bao phủ nguồn đa ý, thông lượng & p95 FTS5, làm ấm RAG GPU và đối chứng độ trễ SQLite WAL – PostgreSQL 16.
   - **41/41 tài liệu tham khảo** đã đối chiếu đầy đủ DOI/siêu dữ liệu qua CrossRef, OpenAlex và arXiv (100% được trích dẫn hai chiều, 0 mục thừa, 0 mục thiếu).

## Biên dịch lại cục bộ (LaTeX)

```powershell
tectonic -X compile docs/thesis/bao-cao-hkdn/main.tex --outdir docs/thesis/bao-cao-hkdn
```
