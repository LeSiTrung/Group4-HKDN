# Hồ sơ bảo vệ Đồ án HKDN — Trợ lý Thư viện UTH (Nhóm 4, Cập nhật 21/12/2026)

| Tài liệu | Bản trình bày | Nguồn chỉnh sửa |
|---|---|---|
| Báo cáo HKDN (LaTeX / PDF) | [PDF khổ A4](main.pdf) | [Tệp chính](main.tex), [các chương](chapters/), [tài liệu tham khảo](references.tex) |
| Báo cáo HKDN (Word đồng bộ) | [DOCX khổ A4](Bao-cao-HKDN-Nhom4-UTH.docx) | Sinh đồng bộ từ cùng số liệu bản bàn giao `d869139` |
| Slide trình chiếu ngoại tuyến | [PDF 16:9 (12 + 4 Backup Slides)](bao-ve.pdf) | [LaTeX](bao-ve.tex) |
| Trình diễn & phản biện | [Kịch bản 10 phút, Demo 2 tầng, 21 câu hỏi](kich-ban.md) | Markdown |
| Kiến trúc & giao diện | [Đường ghi PostgreSQL 0006](images/08-postgres.png), [Bạn đọc](images/ui-reader-workspace.png), [Mượn trả & phí trễ hạn](images/ui-loans-late-fees.png), [Quản trị](images/ui-admin-portal.png), [Nhập OPAC & Mobile](images/ui-admin-import-mobile.png), [QR Live](images/qr-junndung-tech.png) | [Mermaid](diagrams/08-postgres.mmd), TikZ Chương 3–5 |
| Độ trễ & kiểm định thống kê | [Phụ lục đối chiếu](chapters/doi-chieu.tex), [Phụ lục xếp hạng](chapters/xep-hang.tex) | [Biểu đồ p95](chapters/p95.tex), [Hồ sơ nghiệm thu](../../validation/hkdn-release.md) |

## Cách đọc kết quả

- Toàn bộ báo cáo, slide, kịch bản và bản Word đã được đồng bộ tới mốc bàn giao cuối **`d869139` (21/12/2026)** đang chạy live trên `https://junndung.tech` (PostgreSQL `uth_library` rev `0006_perf_indexes`, Qdrant 1.20, Ollama `qwen3:1.7b`, Cloudflare Worker `UTH_PRIMARY_ORIGIN=instabox`), đồng thời bảo lưu đầy đủ các mốc đối chứng lịch sử (`267035f`, `dad6f36`, `6742458` vs `be638ed`).
- Mọi kết quả kiểm định thống kê 72 câu (`p = 0,0340` trên `Recall@5`), OWASP LLM Top 10 (`62/62 = 100%`), `EXPLAIN ANALYZE` GIN (`57,7×`) và kiểm tra live (`512,8–552,0 ms`, `ready;dur=0`) đều gắn rõ câu lệnh và nguồn tái lập trong kho mã.
- Tải staging, thử bền 24–72 giờ, thẩm định 12 mục quy định bởi thủ thư và thu phiếu khảo sát sinh viên thực địa (`khao-sat.html`) được ghi nhận minh bạch ngoài phạm vi đợt bàn giao này.

## Dựng lại

Từ thư mục `docs/thesis/bao-cao-hkdn`, biên dịch bằng Tectonic (khuyến nghị trên Windows có phông Times New Roman, Consolas và Arial):

```powershell
tectonic -X compile main.tex --keep-logs
tectonic -X compile bao-ve.tex --keep-logs
```

Khi cập nhật sơ đồ `diagrams/08-postgres.mmd`, dựng lại PNG trước khi biên dịch PDF:

```powershell
node "$HOME/.agents/skills/pretty-mermaid/scripts/render.mjs" --input diagrams/08-postgres.mmd --output images/08-postgres.png --format png --theme zinc-light --width 2000 --font Arial
```
