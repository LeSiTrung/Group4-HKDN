# Hồ sơ bảo vệ đề tài D7 của nhóm 4

| Tài liệu | Bản trình bày | Nguồn chỉnh sửa |
|---|---|---|
| Báo cáo HKDN | [PDF khổ A4](main.pdf) | [Tệp chính](main.tex), [các chương](chapters/), [tài liệu tham khảo](references.tex) |
| Slide trình chiếu ngoại tuyến | [PDF 16∶9](bao-ve.pdf) | [LaTeX](bao-ve.tex) |
| Trình diễn và phản biện | [Kịch bản 10 phút, dự phòng, 12 câu hỏi và tự đánh giá](kich-ban.md) | Markdown |
| Kiến trúc | [Đường ghi PostgreSQL](images/08-postgres.png) | [Mermaid](diagrams/08-postgres.mmd), [hình trong chương 3](chapters/chuong-3.tex) |
| Độ trễ | [Phụ lục cuối](chapters/doi-chieu.tex) | [Dữ liệu điểm và biểu đồ PGFPlots](chapters/p95.tex) |

**Bản dùng để nộp và chiếu là hai PDF ở trên.** [Bản Word ngày 19/12](Bao-cao-HKDN-Nhom4-UTH.docx) được bảo tồn để tra cứu. Bản này dừng ở phụ lục cũ. Không dùng số trang hay kết luận của Word thay cho bản LaTeX mới.

## Cách đọc kết quả

- Các chương 1–5 dùng mốc `267035f` cùng các thí nghiệm được ghi rõ phiên bản. Tra cứu [đánh giá thành phần](../../validation/2026-12-19-evaluation-ablation.md), [chất lượng danh mục](../../validation/2026-12-19-catalog-quality-defense.md) và [kết quả ổn định](../../validation/2026-12-19-stability.md). Các mô tả vận hành tại thời điểm khảo sát không chứng minh trạng thái máy chủ hôm nay.
- Phụ lục ngày 20/12 đối chiếu PostgreSQL `0005_isbn`, [thu hồi URL](../../validation/2026-12-19-faq-source-recall.md), [truy xuất và kiểm tra câu trả lời](../../validation/hkdn-ai.json) và [đối chứng tải lịch sử](../../validation/2026-12-20-production-readiness.md). Biểu đồ dùng năm cặp thứ hai trong hồ sơ tải, đúng hai mốc `6742458` và `be638ed`.
- Khi báo cáo **kết quả bản bàn giao**, mở [hồ sơ nghiệm thu](../../validation/hkdn-release.md) và đối chiếu SHA. Tải staging và thử bền 24–72 giờ ngoài phạm vi đợt này. Kế hoạch [thử nghiệm bạn đọc](../thu-nghiem-ban-doc.md) chưa đại diện cho khảo sát hoàn tất.

## Dựng lại

Từ thư mục này, dùng Tectonic với Times New Roman, Consolas và Arial để tái hiện bản Windows. Tectonic cần bộ gói TeX đã lưu cục bộ hoặc kết nối để tải gói khi chạy lần đầu. Phông thay thế có thể làm thay đổi ngắt trang.

```powershell
tectonic -X compile main.tex --keep-logs
tectonic -X compile bao-ve.tex --keep-logs
```

Khi thay đổi sơ đồ PostgreSQL, dựng lại PNG từ nguồn Mermaid bằng CLI của pretty-mermaid trước khi biên dịch hai PDF.

```powershell
node "$HOME/.agents/skills/pretty-mermaid/scripts/render.mjs" --input diagrams/08-postgres.mmd --output images/08-postgres.png --format png --theme zinc-light --width 2000 --font Arial
```

Kiểm tra lại trích dẫn, liên kết, mục lục, ký tự tiếng Việt, nhãn biểu đồ và ngắt trang. Khi sửa số liệu, đồng thời đối chiếu phiên bản, nhóm mẫu và cấu hình ở báo cáo, slide và kịch bản.