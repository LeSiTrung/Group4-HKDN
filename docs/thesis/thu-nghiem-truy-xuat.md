# Trợ lý Thư viện UTH tìm đủ nguồn cho câu hỏi nhiều ý đến đâu?

## Đối chiếu phiếu của thủ thư

Tạo hai bản sao riêng của `review-template.csv`. Mỗi người chỉ sửa cột điểm và ghi chú, lưu CSV UTF-8. Chấm 0 khi không liên quan, 1 khi bổ sung bối cảnh, 2 khi có căn cứ trực tiếp cho ít nhất một ý. Sau khi cả hai hoàn tất độc lập, chạy `python scripts/review_faq.py A.csv B.csv` tại thư mục gốc dự án hoặc `python review_faq.py A.csv B.csv` trong thư mục kiem-chung đã giải nén. Giữ nguyên hai bản chấm ban đầu ngoài Git.

Công cụ ghép theo mã, kiểm tra nội dung với mẫu và báo các cặp bất đồng. Ma trận có hàng là điểm người A và cột là điểm người B. Tỷ lệ đồng thuận là phần cặp trùng điểm. Kappa Cohen không trọng số hiệu chỉnh theo đồng thuận kỳ vọng từ tỷ lệ từng mức của mỗi người. Nếu cả hai cùng chỉ dùng một mức giống nhau, hệ số không xác định. Đây là mức nhất quán của người chấm, không đo độ chính xác của chatbot.

## Kết luận để trình bày

Trên 20 câu phát triển, bộ truy xuất cơ sở xếp đúng FAQ đầu tiên ở 20 câu. Với 13 câu chọn theo loại nhiệm vụ từ bộ đóng băng, nó tìm đủ nguồn trong ba vị trí đầu ở 5 câu. BM25 toàn văn đạt 10 câu trên cùng tập. Cả hai đều tìm đủ nguồn cho 4 câu chỉ cần một nguồn. Chênh lệch nằm ở **9 câu cần nhiều nguồn**, nơi cấu hình cơ sở đạt **1/9** và BM25 đạt **6/9**.

Kết quả này gợi ý rằng tìm cả trong nội dung trả lời có thể bổ sung nguồn cho câu hỏi nhiều ý. Hai thuật toán còn khác nhau về ngưỡng chọn, chuẩn hóa và xếp hạng, nên chưa thể quy toàn bộ chênh lệch cho một yếu tố. Mẫu nhỏ, chưa có nhãn do thủ thư xác nhận. Chưa có cơ sở để khẳng định BM25 tốt hơn cho mọi câu hỏi hoặc thay thế hệ thống đang phục vụ.

## Phạm vi và cách đọc

- Mốc mã nguồn trước thí nghiệm là `9eafbe1`. Bộ so sánh nằm trong [compare_faq.py](../../scripts/compare_faq.py). [Bảng kết quả](../validation/faq-2026-12-15/summary.md) ghi mã băm. [Dữ liệu từng câu](../validation/faq-2026-12-15/results.json) lưu danh mục, thứ hạng, nhãn và mã các câu bị loại. Mã FAQ ở đây là số thứ tự trong thí nghiệm, không phải khóa cơ sở dữ liệu trên máy chủ.
- Ngữ liệu chung gồm 34 FAQ từ `library.json` và các gói `public-library-*.json`. Có 23 mục đã rà soát công khai, 11 mục cần xác nhận. Giữ nhóm sau để kiểm tra khả năng tìm thấy căn cứ về những điểm chưa rõ. Giao diện quản trị chỉ đối chiếu các mục đã duyệt, công khai và còn hiệu lực nên thứ hạng có thể khác thí nghiệm.
- Nhóm phát triển gồm 20 câu từ [bộ kiểm tra truy xuất](../../scripts/evaluate_retrieval.py). Nhóm đóng băng lấy 13/20 câu từ [bộ ngày 07/11](../../tests/evaluation/independent-library-2026-11-07.json), gồm 7 câu có thể trả lời và 6 câu cần xác nhận. Loại 4 câu về sách, 1 câu hỗn hợp, 1 ngoài phạm vi và 1 riêng tư vì thí nghiệm chỉ chấm nguồn FAQ. Khớp duy nhất theo câu hỏi, nội dung và URL. Bộ câu hỏi do tác nhân AI tạo, đã được xem trong quá trình phân tích. Cần thu bộ mới trước khi chốt kết luận sau tinh chỉnh.
- `keyword` áp dụng chức năng tìm từ khóa FAQ với ngưỡng sẵn có. `bm25` xếp hạng câu hỏi, tên khác, từ khóa và đáp án với k1 = 1,2 và b = 0,75, giữ điểm dương. `pipeline` gọi bộ truy xuất cơ sở không bật vector. Đây là thử nghiệm riêng tầng truy xuất. Không gọi mô hình sinh, không đo độ chính xác của chatbot đang chạy.
- Hit@1 tính tỷ lệ câu có nguồn đúng đầu tiên. MRR@3 lấy trung bình nghịch đảo vị trí nguồn đúng đầu tiên, bằng 0 nếu không có. Recall@3 lấy trung bình phần nguồn đúng tìm thấy trên mỗi câu. Đủ nguồn @3 chỉ tính đạt khi có toàn bộ nguồn gắn nhãn trong ba vị trí đầu. Một nguồn lặp chỉ tính một lần.
- 92/92 là số ca đạt [kiểm thử hồi quy ngoại tuyến](../validation/faq-2026-12-15/regression.md). Các phép kiểm tra URL và cụm từ không chứng minh mọi phát biểu đều đúng. Độ trễ trong TestClient không đại diện cho Instabox, mạng hay Ollama.

## Thử nghiệm kết hợp ngày 16/12/2026

Trong bảng ngoại tuyến, `fusion` kết hợp thứ hạng truy xuất cơ sở và BM25 cho câu dài từ 8 từ sau chuẩn hóa. `multi` còn kích hoạt kết hợp với câu có nhiều ý và cộng điểm cho tối đa 4 ý. Mỗi kênh bỏ phiếu cho tối đa 10 ứng viên theo trọng số chia cho (vị trí + 2). Trọng số của kênh cơ sở là 1, BM25 toàn câu là 2, mỗi phần nhận 1 chia cho số ý. Cả hai biến thể đạt 10/13 câu đủ nguồn và 19/20 câu phát triển đúng ở vị trí đầu. Bộ cơ sở đạt 20/20 ở nhóm phát triển, nên giữ cách xử lý câu đơn đang dùng.

Trên Instabox, nhóm chạy [phép đo với vector](../../scripts/compare_faq_vectors.py) bằng chỉ mục Qdrant tạm trong môi trường cô lập, bản MiniLM INT8 dùng tại thời điểm đó và cùng tập nhãn. Trong 13 câu, bộ truy xuất dùng cả từ khóa và vector cho 10 câu, chỉ vector cho 2 câu, chỉ từ khóa cho 1 câu. Phương án cho phép vector đạt 8/13 câu đủ nguồn, kết hợp thêm BM25 và tách ý đạt 10/13. Xem [thứ hạng từng câu](../validation/faq-2026-12-15/vector.json). Để tái lập, đặt biến môi trường `EMBEDDING_EXPORT` trỏ tới bản xuất đã xác minh, bỏ `QDRANT_URL`, rồi chạy `python scripts/compare_faq_vectors.py`.

Phiếu 43 cặp chỉ tổng hợp các biến thể trong bảng ngoại tuyến và nhãn đích. Phép đo vector là lượt riêng. Không dùng kết quả đó thay thế đánh giá của [người tham gia thí điểm](thu-nghiem-ban-doc.md).

## Ba ca nên trình diễn

| Ca | Nhiệm vụ | Kết quả quan sát | Điều cần giải thích |
|---|---|---|---|
| ind-lib-05 | Tìm tác giả, nhan đề và năm, đổi AND thành OR | Hệ thống tìm 1/2 nguồn, BM25 tìm 2/2 | Một nguồn đúng vẫn có thể bỏ sót một ý |
| ind-lib-06 | OPAC không có kết quả thì có thể kết luận sách không tồn tại không? | Hệ thống tìm 0/2, BM25 tìm 1/2 | Cả hai cách đều còn thiếu nguồn. Cần thử tách câu hỏi và bổ sung hướng dẫn |
| ind-lib-09 | Hai tài liệu nêu giờ đóng cửa khác nhau | Hệ thống tìm 2/3, BM25 tìm 3/3 | Tìm đủ tài liệu vẫn phải xác minh lịch hiện hành và cơ sở áp dụng |

Mở mục **Kiểm tra nguồn truy xuất** trong quản trị, bật **So sánh với BM25 toàn văn**, thử câu ind-lib-05 rồi xem nguồn nào xuất hiện ở cả hai danh sách. Khi trình bày các con số cố định, dùng bản kết quả ngoại tuyến cùng mã băm. Thử tiếp một câu ngoài phạm vi để minh họa vì sao khớp từ khóa đơn thuần chưa đủ để trả lời.

## Ba việc ưu tiên trước bảo vệ

1. **Xác nhận nguồn với LIC.** Đề nghị thủ thư kiểm tra 11 mục cần xác nhận, đặc biệt giờ mở cửa, phí, hạn mượn và phạm vi từng cơ sở. Lưu văn bản, ngày hiệu lực, người duyệt và lịch sử thay đổi. Chỉ trình diễn nghiệp vụ thật khi có quyền và tài khoản thử được cấp.
2. **Đánh giá độc lập.** Sao chép [phiếu chấm 43 cặp](../validation/faq-2026-12-15/review-template.csv) cho hai người chấm riêng. Mỗi cặp chỉ hiện một lần, gồm tập hợp nguồn kỳ vọng và ba kết quả đầu của từng cách tìm, không hiển thị thuật toán hoặc thứ hạng. Chấm 0 nếu không liên quan, 1 nếu chỉ bổ sung bối cảnh, 2 nếu có căn cứ trực tiếp cho ít nhất một ý. Ghi riêng nội dung hết hạn hoặc xung đột. Đối chiếu mã cặp, báo cáo tỷ lệ đồng thuận trước thảo luận, giữ nguyên hai bản gốc. Phiếu chưa được chấm. Bộ này không bao phủ các nguồn không nằm trong tập hợp trên.
3. **Thử với bạn đọc.** Đề xuất 12–20 sinh viên, mỗi người làm hai nhóm nhiệm vụ tương đương bằng giao diện tra cứu và bằng trợ lý, đảo thứ tự giữa người tham gia. Ghi tỷ lệ hoàn thành không cần trợ giúp, thời gian trung vị, tỷ lệ mở đúng nguồn và số lần khẳng định sai quy định. Xin đồng ý tham gia và dùng mã ẩn danh. Tách kết quả thực đo khỏi mục tiêu dự kiến.

Tiếp tục kiểm chứng kết hợp BM25 và vector trên câu mới, giữ quy tắc hiệu lực và từ chối. Chốt trước cách đo, kiểm tra trên câu mới do người dùng viết, so sánh cả tỷ lệ trả lời sai ngoài phạm vi và p95. Nếu độ bao phủ tăng nhưng khẳng định sai quy định cũng tăng thì chưa nên bật cho bạn đọc.

## Tái lập trên Windows

Từ thư mục gốc có môi trường Python của dự án, chạy các lệnh sau. Kết quả được ghi vào thư mục tạm. Luôn lưu phiếu đã chấm ở nơi khác vì công cụ tạo lại phiếu trống mỗi lần chạy.

```powershell
backend/.venv/Scripts/python scripts/compare_faq.py
backend/.venv/Scripts/python scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/quality.json --markdown tmp/quality.md
backend/.venv/Scripts/python -m pytest tests/test_compare_faq.py tests/test_rag_operations.py -q
```

Khi cập nhật báo cáo Word, ghi ngày và phiên bản bên cạnh từng bảng. Giữ các số liệu cũ ở đúng mốc đo. Phân biệt số bài kiểm thử phần mềm, số kịch bản hội thoại, số câu truy xuất và số người dùng thật. Không cộng các mẫu này thành một tỷ lệ chính xác chung.
