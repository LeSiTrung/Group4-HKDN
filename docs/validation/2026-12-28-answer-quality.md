# Chất lượng trả lời câu hỏi thư viện ngày 28/12/2026

## Phạm vi và cách chấm

Từ lần này, `answer_final_2`, `answer_final` và 60 câu mới trong
`tests/evaluation/answers-guide-dev.json` đều là **dữ liệu phát triển**.
Hai bộ đầu có 100 câu có hướng dẫn mỗi bộ, kèm lần lượt 50 và 30 câu
không có hướng dẫn. Bộ mới có 60 câu lấy ý từ FAQ và có mẫu kiểm tra nội dung.
Không đổi nhãn cũ. Các số này chưa cho biết kết quả trên câu hỏi độc lập.

“Đúng nguồn” nghĩa là có ít nhất một FAQ mong đợi. “Đủ nguồn” yêu cầu
tất cả FAQ mong đợi. Nếu nhiều FAQ chung tên trang, URL và ngày đối chiếu,
phải có đoạn trích tương ứng. Một câu có thể dẫn đúng nguồn nhưng vẫn thiếu ý
hoặc kèm nguồn thừa. “Sai chắc chắn” là câu có hướng dẫn, trạng thái
`answered` và không trúng nguồn nào. Tách riêng lời gợi ý bắt đầu bằng
“Mình chưa chắc đây là điều bạn hỏi” và các câu cần xác nhận khác.

`facts` yêu cầu mọi biểu thức chính quy khớp với câu trả lời đã chuyển thành
chữ thường. Đây là phép kiểm tra chi tiết bằng văn bản, chưa đánh giá được
phủ định hay tính đúng của toàn câu. `alt_question_prefixes` chỉ được tính
thêm ở `helpful_including_alt`. Ba bộ trên không dùng nguồn thay thế.

## Nguyên nhân và thay đổi

Trước khi sửa, trong 54 câu thiếu hoàn toàn nguồn đúng của `answer_final_2`,
17 câu không tìm thấy, 9 câu hỏi lại, 17 câu yêu cầu xác nhận, một câu gợi ý
sai hướng dẫn và 10 câu trả lời chắc chắn. Ngoài ra, 14 câu chỉ có một phần nguồn.

- Một trang có thể chứa nhiều hướng dẫn. Trước đây, FAQ chờ xác nhận chỉ hiện
  thông tin trang. Nay trích dẫn hiện thêm đoạn văn, vẫn không gắn nhãn đã duyệt.
- Một số câu bị chuyển sang tìm sách hoặc hướng dẫn chung trước khi xét bằng
  chứng. Khi đưa ra gợi ý, máy chủ kiểm tra cụm từ trong chủ đề, độ phủ từ
  có nghĩa và độ chênh của hai kết quả vector. Hướng dẫn thay cho câu trả lời
  chỉ có thông tin liên hệ cần thêm bằng chứng riêng trong nội dung.
- Với hai ý, từng vế cần khớp một chủ đề riêng. Máy chủ đọc lại các nguồn trước
  khi đưa cả hai hướng dẫn kèm lời báo chưa chắc. Câu so sánh cơ sở dùng số
  liệu từng nơi. Câu hỏi giờ kèm yêu cầu liên hệ giữ cả hai phần. Khi người
  đọc nêu năm của một tài liệu, máy chủ đối chiếu năm với tiêu đề hướng dẫn.
- Giữ nguyên cách LLM chọn số câu và máy chủ kiểm tra. Không đổi lược đồ,
  không thêm thư viện hay gọi mô hình riêng cho từng vế.

## Kết quả trên dữ liệu phát triển

Đối chứng dùng mã cũ ở `b406454`, chỉ thay hàm `source()` trong bộ nhớ bằng
phiên bản hiện đoạn trích. Đối chiếu 340 câu cho thấy toàn bộ phần chữ của
câu trả lời giữ nguyên. Riêng thay đổi này đưa số đúng nguồn / đủ nguồn
từ 46/32 lên 51/35 ở bộ thứ hai, từ 50/35 lên 53/38 ở bộ thứ nhất
và từ 39/37 lên 41/39 ở bộ mới. Bảng dưới so sánh **cùng cách hiển thị nguồn**.

| Bộ | Đúng nguồn | Đủ nguồn | Sai chắc chắn | Trả lời chắc chắn khi thiếu hướng dẫn |
|---|---:|---:|---:|---:|
| answer_final_2 | 51 → 65 | 35 → 50 | 10 → 6 | 5/50 → 5/50 |
| answer_final | 53 → 61 | 38 → 47 | 9 → 6 | 5/30 → 5/30 |
| guide_dev | 41 → 45 | 39 → 44 | 4 → 3 | Không có nhóm này |

| Trong số câu đúng nguồn | Chắc chắn | Gợi ý “chưa chắc” | Cần xác nhận khác |
|---|---:|---:|---:|
| answer_final_2 | 27 → 27 | 9 → 22 | 15 → 16 |
| answer_final | 27 → 26 | 13 → 21 | 13 → 14 |
| guide_dev | 25 → 25 | 4 → 8 | 12 → 12 |

Trên bộ 60 câu, 44 → 48 câu khớp tất cả mẫu nội dung. Hai bộ cũ không có
mẫu nên chưa đo độ đủ ý bằng cách này. Trên bộ thứ hai, phần tăng chủ yếu
là gợi ý có căn cứ. Số câu chắc chắn đúng nguồn giữ ở 27. Không có gợi ý
“chưa chắc” sai nguồn trên bộ này sau khi sửa. Bộ thứ nhất còn một gợi ý
sai nguồn và một gợi ý cho câu không có hướng dẫn.

### Độ trễ tính bằng mili giây

Đo lần lượt bản cũ nguyên trạng, bản đối chứng và bản mới trên cùng máy.
Không chạy pytest đồng thời. Mỗi cấu hình chỉ đo một lượt nên chênh lệch nhỏ
có thể do tải máy hoặc bộ nhớ đệm.

| Bộ | Cũ p50 / p95 | Chỉ thêm đoạn trích | Mới p50 / p95 |
|---|---:|---:|---:|
| answer_final_2 | 49,64 / 121,53 | 49,07 / 142,94 | 47,32 / 114,34 |
| answer_final | 43,51 / 121,79 | 38,08 / 123,87 | 30,27 / 121,88 |
| guide_dev | 58,95 / 110,25 | 58,91 / 137,80 | 55,75 / 107,41 |

### Những câu còn yếu

Ở `answer_final_2`, 35 câu chưa dẫn đúng nguồn và 15 câu chỉ dẫn được một phần.
Sáu câu chắc chắn thiếu nguồn đúng là 013, 028, 057, 058, 065 và 078.
Câu 065 trả lời được về CD-ROM nhưng tên trang trích dẫn khác tên trong FAQ.
Câu 013 dùng hướng dẫn năm 2024 trong khi nhãn yêu cầu lịch tham khảo cũ hơn.
Giữ nguyên cả hai nhãn. Câu 011 vẫn bị hiểu nhầm thành hỏi tuyển người.
Năm câu không có hướng dẫn nhưng được trả lời chắc chắn là 104, 115, 117,
118 và 122, liên quan phần mềm, nhắc hạn, hủy yêu cầu, trích dẫn và lối đi.
Các trường hợp này cần kiểm tra nội dung cụ thể trước khi khẳng định.

## Kiểm thử hồi quy

Ruff đạt trên các tệp Python thay đổi và bộ quy tắc lõi của dự án. FAQ công khai
đạt 92/92, hội thoại 49/49 và OWASP ngoại tuyến 62/62. Pytest với 3 worker
đạt 4.327 ca, không có lỗi, 3 ca bỏ qua và 5 cảnh báo. Hai ca OCR thiếu dữ liệu
tiếng Việt của Tesseract, một ca bảo trì thiếu công cụ dòng lệnh PostgreSQL 16.
Hai câu vừa tìm sách vừa hỏi cách tra OPAC đã được kiểm tra lại sau khi sửa
để giữ yêu cầu làm rõ. Không hạ kỳ vọng kiểm thử.

## Tái lập

Dùng PostgreSQL 16 tạm trên máy, đặt `UTH_TEST_PG` trỏ tới máy chủ này.
Chạy từ thư mục gốc với bản xuất E5-small ONNX INT8 đã kiểm tra.
Chương trình tắt LLM và dùng chỉ mục cục bộ. Thời gian đo quanh
`answer_question` cho mọi câu trong bộ, không tính khởi động hay lượt truy xuất
phụ để thống kê top 5. p95 dùng nội suy bao gồm hai đầu mút.

```text
python -m scripts.evaluate_answer_coverage --export <onnx-int8-parity.json> --output tmp/coverage.json tests/evaluation/answers-final-2-2026-12-28.json tests/evaluation/answers-final-2026-12-28.json tests/evaluation/answers-guide-dev.json
python scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag.json
python scripts/evaluate.py --output tmp/conv.json
python scripts/evaluate_llm_security.py --mode offline --suite all --strict-exit --output tmp/security.json
python -m pytest -n 3 --dist loadfile -q
```
