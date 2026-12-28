# Hồ sơ bảo vệ HKDN: Trợ lý Thư viện UTH (Nhóm 4, cập nhật 28/12/2026)

| Tài liệu | Bản trình bày | Nguồn chỉnh sửa |
|---|---|---|
| **Báo cáo hiện hành** | [Word khổ A4](Bao-cao-HKDN-Nhom4-UTH.docx) | Chính tệp Word |
| Slide | [PDF 16:9, 41 slide theo mẫu của trường](bao-ve.pdf) | [PowerPoint](Bao-ve-HKDN-Nhom4-UTH.pptx), có lời nói trong phần ghi chú |
| Kịch bản | [Lời dẫn 10 phút, sự cố, 28 câu hỏi phản biện](kich-ban.md) | Markdown |
| Trình diễn trực tiếp | [Kịch bản từng bước cho mọi tính năng, bản ngắn và bản đầy đủ](demo-truc-tiep.md) | Markdown |
| Dữ liệu và video trình diễn | `./scripts/defense.ps1 -Demo`, `output/bao-ve/video-demo.mp4` (không đưa vào Git) | [Hướng dẫn](../../getting-started.md#bộ-trình-diễn-có-sẵn-dữ-liệu) |
| Ảnh giao diện | [Bạn đọc](images/ui-reader-workspace.png), [Mượn trả và phí trễ hạn](images/ui-loans-late-fees.png), [Quản trị](images/ui-admin-portal.png), [Nhập tệp và di động](images/ui-admin-import-mobile.png), [Mã QR](images/qr-junndung-tech.png) | |
| Sơ đồ | [Kiến trúc](images/09-architecture.png), [Tìm kiếm và đồng bộ](images/10-search-sync.png), [Hội thoại và đăng ký mượn](images/11-chat-loan-sequence.png), [Đường ghi PostgreSQL](images/08-postgres.png) | [Mermaid](diagrams/) |

## Bản nào là bản hiện hành

- Báo cáo Word, slide và kịch bản mô tả hệ thống ở lược đồ `0010_fee_payments`: giao nhận tại quầy, giữ sách ba ngày, phí trễ hạn, đóng phí qua VNPAY thử nghiệm, đặt lại mật khẩu và kiểm tra nội dung trước khi xuất bản.
- Bản LaTeX ngày 21/12/2026 đã gỡ khỏi kho vì không có các phần mới ở trên. Cần đối chiếu thì xem [bản lưu trong lịch sử Git](https://github.com/LeSiTrung/Group4-HKDN/tree/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/thesis/bao-cao-hkdn). Nộp bản Word.
- Bản LaTeX cũ ghi mô hình nhúng tăng Hit@5 "gấp 2,53 lần". Con số này cao hơn thực tế vì khi đó mô hình gốc bị chấm bằng vectơ chưa chuẩn hóa. Báo cáo Word và slide dùng số đo lại: từ 40,45% lên 87,45% với mô hình E5-small. Xem [ADR-0005](../../decisions/0005-e5-small-embedding-base.md).
- Kết quả truy xuất (Bảng 5.7, slide 32) đo bằng mô hình E5 đang dùng trên 64 mục FAQ, trước khi kho có thêm 10 mục ngày 28/12/2026, gồm 72 câu đã dùng khi phát triển và 200 câu mới, chia hai đợt, không dùng để chỉnh cách tìm kiếm. Trên 200 câu mới, tìm kết hợp hơn từ khóa nâng cao 69 câu, kém 2, hơn tìm theo nghĩa 63 câu, kém 1. Chức năng theo vai trò nằm ở Bảng 4.4, slide 14 và các slide 16, 17, 23 đến 28. Số cũ đo bằng MiniLM không còn dùng. Xem [biên bản đo](../../validation/2026-12-28-retrieval-current.md).
- Hạn chế và phương án đánh giá với người dùng nằm ở một chỗ, mục 5.6 của báo cáo.

## Dựng lại

Sửa slide trong PowerPoint rồi xuất lại `bao-ve.pdf`.

Khi cập nhật sơ đồ `diagrams/08-postgres.mmd`, dựng lại PNG:

```powershell
node "$HOME/.agents/skills/pretty-mermaid/scripts/render.mjs" --input diagrams/08-postgres.mmd --output images/08-postgres.png --format png --theme zinc-light --width 2000 --font Arial
```
