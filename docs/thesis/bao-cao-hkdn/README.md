# Hồ sơ bảo vệ HKDN: Trợ lý Thư viện UTH (Nhóm 4, cập nhật 22/12/2026)

| Tài liệu | Bản trình bày | Nguồn chỉnh sửa |
|---|---|---|
| **Báo cáo hiện hành** | [Word khổ A4](Bao-cao-HKDN-Nhom4-UTH.docx) | Chính tệp Word |
| Slide | [PDF 16:9, 12 slide chính và 4 slide phụ](bao-ve.pdf) | [LaTeX](bao-ve.tex) |
| Kịch bản | [Lời dẫn 10 phút, sự cố, 22 câu hỏi phản biện](kich-ban.md) | Markdown |
| Trình diễn trực tiếp | [Kịch bản từng bước cho mọi tính năng, bản ngắn và bản đầy đủ](demo-truc-tiep.md) | Markdown |
| Dữ liệu và video trình diễn | `./scripts/defense.ps1 -Demo`, `output/bao-ve/video-demo.mp4` (không đưa vào Git) | [Hướng dẫn](../../getting-started.md#bộ-trình-diễn-có-sẵn-dữ-liệu) |
| Ảnh giao diện | [Bạn đọc](images/ui-reader-workspace.png), [Mượn trả và phí trễ hạn](images/ui-loans-late-fees.png), [Quản trị](images/ui-admin-portal.png), [Nhập tệp và di động](images/ui-admin-import-mobile.png), [Mã QR](images/qr-junndung-tech.png) | |
| Sơ đồ | [Đường ghi PostgreSQL](images/08-postgres.png) | [Mermaid](diagrams/): `04` và `08` là bản hiện hành, các tệp còn lại đi cùng bản LaTeX |
| Bản LaTeX lưu trữ | [PDF](main.pdf) | [Tệp chính](main.tex), [các chương](chapters/) |

## Bản nào là bản hiện hành

- Báo cáo Word, slide và kịch bản mô tả hệ thống ở lược đồ `0010_fee_payments`: giao nhận tại quầy, giữ sách ba ngày, phí trễ hạn, đóng phí qua VNPAY thử nghiệm, đặt lại mật khẩu và kiểm tra nội dung trước khi xuất bản.
- `main.tex`, `chapters/` và `main.pdf` là bản LaTeX ngày 21/12/2026, giữ lại để tra cứu nguồn biểu đồ và phụ lục. Bản này không có các phần mới ở trên. Nộp bản Word.
- Bản LaTeX ghi mô hình nhúng tăng Hit@5 "gấp 2,53 lần". Con số này cao hơn thực tế vì khi đó mô hình gốc bị chấm bằng vectơ chưa chuẩn hóa. Báo cáo Word và slide dùng số đo lại: từ 40,45% lên 87,45% với mô hình E5-small. Xem [ADR-0005](../../decisions/0005-e5-small-embedding-base.md).
- Kết quả 72 câu truy xuất được trình bày kèm p sau hiệu chỉnh Holm. Tìm kết hợp hơn hẳn tìm theo nghĩa. So với từ khóa nâng cao, mức tăng 6,02 điểm Recall@5 mới là xu hướng (p từ 0,034 thành khoảng 0,15).
- Chưa thực hiện: thủ thư thẩm định 21 mục chờ xác nhận, khảo sát sinh viên và thử tải 24 đến 72 giờ.

## Dựng lại

Từ thư mục `docs/thesis/bao-cao-hkdn`, biên dịch bằng Tectonic (khuyến nghị trên Windows có phông Times New Roman, Consolas và Arial):

```powershell
tectonic -X compile bao-ve.tex --keep-logs
```

Khi cập nhật sơ đồ `diagrams/08-postgres.mmd`, dựng lại PNG:

```powershell
node "$HOME/.agents/skills/pretty-mermaid/scripts/render.mjs" --input diagrams/08-postgres.mmd --output images/08-postgres.png --format png --theme zinc-light --width 2000 --font Arial
```
