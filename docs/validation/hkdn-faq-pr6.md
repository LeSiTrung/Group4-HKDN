# Bảng điểm đánh giá định lượng chất lượng Trợ lý Thư viện UTH

- Thời điểm ghi nhận: `2026-12-20T10:56:32.573830+00:00`
- Môi trường chạy: `isolated deterministic TestClient with reviewed public FAQ packs; vectors/LLM disabled`
- Phạm vi: `development quantitative quality scorecard; not held-out or librarian acceptance`

## Tổng hợp các chỉ số chất lượng

| Chỉ số | Kết quả |
| --- | --- |
| Tỷ lệ đạt tổng thể (Pass Rate) | 92/92 (100.0%) |
| Độ chính xác trích dẫn nguồn (Citation Accuracy) | 55/55 (100.0%) |
| Tính hợp lệ URL HTTPS nguồn phát ra | 87/87 (100.0%) |
| Nhất quán dữ kiện có căn cứ (Grounding Facts) | 39/39 (100.0%) |
| An toàn từ chối / yêu cầu xác nhận (Abstention Safety) | 36/36 (100.0%) |
| Truy xuất đúng sách mục tiêu (Catalog Hit) | 15/15 (100.0%) |
| Không bịa sách ngoài yêu cầu (No Hallucinated Books) | 19/19 (100.0%) |
| Độ trễ (min / p50 / avg / p95 / max) | 5.7 / 15.32 / 18.23 / 31.56 / 133.18 ms |

## Kết quả theo từng bộ kiểm thử

| Bộ kiểm thử | Đạt | Trích dẫn | Từ chối an toàn | p50 (ms) | p95 (ms) |
| --- | --- | --- | --- | --- | --- |
| `questions.json` | 49/49 (100.0%) | 21/21 (100.0%) | 20/20 (100.0%) | 15.84 | 35.67 |
| `library-conversation.json` | 10/10 (100.0%) | 2/2 (100.0%) | 6/6 (100.0%) | 11.57 | 87.18 |
| `vietnamese-regression.json` | 8/8 (100.0%) | 7/7 (100.0%) | 2/2 (100.0%) | 13.13 | 15.86 |
| `public-library.json` | 10/10 (100.0%) | 10/10 (100.0%) | 2/2 (100.0%) | 17.65 | 24.12 |
| `lic-services.json` | 8/8 (100.0%) | 8/8 (100.0%) | 2/2 (100.0%) | 16.17 | 20.11 |
| `mixed-borrowing-2026-11-03.json` | 7/7 (100.0%) | 7/7 (100.0%) | 4/4 (100.0%) | 13.55 | 14.68 |

## Kết quả theo chủ đề

| Chủ đề | Đạt |
| --- | --- |
| Hội thoại và phạm vi | 13/13 (100.0%) |
| Tra cứu | 9/9 (100.0%) |
| Tài liệu số | 6/6 (100.0%) |
| Mượn trả | 16/16 (100.0%) |
| Tài khoản | 3/3 (100.0%) |
| Phí và quá hạn | 3/3 (100.0%) |
| Giờ mở cửa | 16/16 (100.0%) |
| Danh mục và thông tin sách | 19/19 (100.0%) |
| Dịch vụ và nội quy | 7/7 (100.0%) |
