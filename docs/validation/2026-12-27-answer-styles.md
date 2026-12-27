# Ba cách trả lời trên cùng một mô hình · 27/12/2026

Câu hỏi: chọn câu rồi để máy chủ kiểm tra có khác gì so với để AI tự viết?

- **Mô hình:** `qwen3:1.7b` chạy trên Ollama, nhiệt độ 0, cùng một máy.
- **Câu hỏi:** 36 câu soạn trước khi chạy ([tệp câu hỏi](../../tests/evaluation/answer-styles-2026-12-27.json)). 24 câu có câu trả lời trong kho tri thức, 12 câu kho không có.
- **Lệnh:** `python scripts/compare_answer_styles.py <PostgreSQL demo> <tệp kết quả>`. [Toàn bộ câu trả lời](2026-12-27-answer-styles.json).

| Cách trả lời | Đúng, trên 24 câu | Câu có thông tin tự bịa hoặc sai, trên 36 câu |
|---|---:|---:|
| Mô hình trả lời theo trí nhớ | 1 | 12 |
| Mô hình đọc ba đoạn tìm được rồi tự viết | 10 | 1 |
| Trợ lý Thư viện UTH, lượt hỏi đầu | 17 | 0 |

Ví dụ mô hình trả lời theo trí nhớ: thư viện ra đời năm 1968 (nguồn ghi 1991), email có đuôi `@uth.edu.vn` (nguồn ghi `@ut.edu.vn`), thứ Bảy mở từ 8h đến 22h (nguồn ghi 08:30–16:30).

## Phần trợ lý chưa làm được ở lượt đầu

Tám câu chưa đạt: năm câu không nhận ra ý hỏi hoặc báo chưa có thông tin dù kho có (a01, a03, a05, a08 và a24 dẫn nhầm nguồn), ba câu trả lời lạc đề (a02, a06, n02). Nhóm sửa nguyên nhân rồi đưa cả tám câu vào `tests/test_core_requests.py`. Con số 17/24 được giữ nguyên, không thay bằng kết quả sau khi sửa.

## Giới hạn

- Bộ câu hỏi soạn từ chính kho tri thức của trợ lý, có AI hỗ trợ, và chỉ được đọc chấm một lần. Thủ thư chưa thẩm định.
- Hai cách đối chứng dùng mô hình nhỏ 1,7 tỷ tham số, không tra web. Kết quả không áp dụng cho ChatGPT, Gemini hay chatbot của trường khác.
- Cả ba cách đều tắt tìm theo nghĩa, nên phần tìm đoạn chỉ dựa vào từ khóa.
