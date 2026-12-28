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

## Đo một lần trên bộ niêm phong thứ ba

Sau khi chốt `31a783e`, bộ `answer_final_3` được mở và đo một lần. Bộ gồm 200 câu
có hướng dẫn và 50 câu không có, soạn chỉ từ FAQ. Cùng cách hiển thị nguồn:

| Chỉ số | Trước | Sau vòng 1 |
|---|---:|---:|
| Đúng nguồn | 86/200 | 92/200 |
| Đủ nguồn | 71/200 | 76/200 |
| Sai chắc chắn | 25/200 | 24/200 |
| Trả lời chắc chắn khi thiếu hướng dẫn | 7/50 | 7/50 |
| Khớp đủ mẫu nội dung | 77/200 | 82/200 |

Mức tăng 14 câu trên 100 ở bộ phát triển chỉ còn 3 điểm phần trăm ở bộ này.
**Vòng 1 khái quát kém.** Khi bật Qwen3 1.7B, số câu đúng nguồn là 89/200, tức mô hình
không phải điểm nghẽn. Recall@5 của bước tìm kiếm là 95,0% và Hit@1 là 70,5%.
Trong 108 câu trượt, 64 câu có FAQ đúng đứng đầu kết quả truy xuất.

## Vòng 2: chỗ bế tắc

Từ đây `answer_final_3` là dữ liệu phát triển. Thay đổi chung cho mọi câu trả lời
dạng hỏi lại, không tìm thấy sách hoặc chưa có thông tin:

- Đưa hướng dẫn gần nhất kèm lời báo chưa chắc, thay cho danh sách từ được phép.
- Khi câu hỏi có thể là tên sách, hoặc chạm tới phí, thời hạn và giờ mở cửa, hướng dẫn
  chỉ được đưa ra khi tìm theo nghĩa và tìm toàn văn cùng xếp nó đứng đầu và
  câu hỏi chứa cụm từ thuộc chủ đề của nó.
- Từ nhạy cảm trong câu hỏi, như phí hoặc gia hạn, phải có trong chính hướng dẫn.
- Câu ghi rõ việc tìm sách, tác giả hoặc nhan đề giữ nguyên kết quả danh mục.

| Bộ (đều là dữ liệu phát triển) | Đúng nguồn, vòng 1 → 2 | Đủ nguồn | Sai chắc chắn |
|---|---:|---:|---:|
| answer_final_3 | 92 → 110 trên 200 | 76 → 89 | 24 → 20 |
| answer_final_2 | 65 → 68 trên 100 | 50 → 53 | 6 → 6 |
| answer_final | 61 → 63 trên 100 | 47 → 50 | 6 → 6 |
| guide_dev | 45 → 47 trên 60 | 44 → 46 | 3 → 3 |

Các số này không phải kết quả độc lập. Cần đo một lần trên bộ niêm phong thứ tư.
Số gợi ý sai cho câu không có hướng dẫn tăng từ 1 lên 4 trên 50 câu của bộ thứ ba,
đều kèm lời báo chưa chắc. Số câu trả lời chắc chắn trong nhóm này không đổi.

## Lỗi của chương trình đo

Các bảng phía trên gọi thẳng `answer_question`. Chatbot thật còn đọc lại câu hỏi qua `reply_as_meant`
để sửa lỗi gõ và tìm câu gần nghĩa. Chương trình đo bỏ sót bước này nên cho số thấp hơn hệ thống đang chạy.
Đã sửa `evaluate_answer_coverage.py`. Từ đây trở xuống dùng chương trình đo đã sửa.

## Bộ niêm phong thứ tư và 10 FAQ mới

`answer_final_4` gồm 200 câu có hướng dẫn và 50 câu không có, do một tác tử khác soạn chỉ từ 64 FAQ.
Bộ được mở và đo một lần sau khi chốt `fb7d575`. Lần đo đó dùng chương trình cũ và cho 61 → 84 câu đúng nguồn.
Sau đó nhóm sửa chương trình đo và thêm 10 FAQ từ dữ liệu LIC ngày 28/12/2026. Thuật toán giữ nguyên.

| Chỉ số, chương trình đo đã sửa | `main` 02e3faf | `fb7d575` | Thêm 10 FAQ |
|---|---:|---:|---:|
| Đúng nguồn | 68/200 | 88/200 | 88/200 |
| Đủ nguồn | 52/200 | 73/200 | 72/200 |
| Sai chắc chắn | 33/200 | 28/200 | 30/200 |
| Khớp đủ mẫu nội dung | 75/200 | 92/200 | 90/200 |
| Trả lời chắc chắn khi thiếu hướng dẫn | 9/50 | 9/50 | 10/50 |

So với `main`, 20 câu tốt hơn và không câu nào kém đi về nguồn trích dẫn. Trong 20 câu này, 5 câu
nhờ hiện đoạn trích của FAQ chờ xác nhận. Recall@5 là 83,5% và Hit@1 là 58,0%.
Nhãn của bộ này chỉ biết 64 FAQ cũ, nên câu trả lời dùng FAQ mới bị tính là sai nguồn hoặc thiếu hướng dẫn.
Ví dụ, câu hỏi về cuộc thi giới thiệu sách nằm trong nhóm “không có hướng dẫn” nhưng nay đã có FAQ.
Khi thử FAQ mới, một câu về làm mất sách bị hỏi lại do tiêu đề của FAQ phí liên thư viện quá gần. Nhóm đã đổi tiêu đề đó.
Vì vậy cột cuối không còn là phép đo hoàn toàn độc lập.

### Chấm nội dung

Hai tác tử chấm 250 cặp câu trả lời của lần đo tại `fb7d575` mà không biết bản nào cũ, bản nào mới. Bản cũ đã được
thêm cách hiển thị nguồn. Trong 200 câu có hướng dẫn, câu đúng tăng từ 71 lên 88, đúng một phần từ 28 thành 27,
không trả lời giảm từ 79 xuống 63 và sai giữ ở 22. Trong 50 câu không có hướng dẫn, cả hai bản đúng 35,
đúng một phần 5 và sai 10. Đây là kết quả chấm bằng mô hình, chưa có thủ thư hay người dùng chấm lại.

### Cách đã thử và bỏ

Thêm 356 câu của bốn bộ phát triển vào danh sách cách hỏi cho 86 câu đúng nguồn, so với 87 câu khi không thêm. Không áp dụng.

## Bộ 100 câu hỏi phổ biến

Bốn bộ trên cố ý dùng câu khó: viết tắt, không dấu, hỏi hai ý, diễn đạt vòng. Để biết trợ lý làm được gì với
câu hỏi thông thường, nhóm soạn thêm hai bộ, mỗi bộ 100 câu rõ ràng, có dấu và hỏi một ý. Mỗi bộ phủ đủ 74 FAQ.
Người soạn là một tác tử chỉ đọc FAQ. `common_dev` dùng để tìm lỗi. `common_final` được niêm phong,
SHA-256 `dae8c48215eef623e30ea554869db4eb54c24e5929b3f58c460a463fc94aa259`.

Đây là **bộ câu dễ hơn** bốn bộ trên. Không so sánh trực tiếp số của nó với 88/200 của bộ thứ tư.

### Cách chấm, ghi trước khi mở `common_final`

- **Dẫn đúng mục**: trích đúng FAQ mong đợi hoặc FAQ thay thế ghi sẵn trong nhãn.
- **Dẫn đúng trang chính thức**: đạt điều kiện trên, hoặc trích đúng trang LIC mà FAQ đó lấy nội dung. Nhiều câu trả lời
  viết sẵn dẫn thẳng trang của thư viện, không dẫn mục FAQ. Ba FAQ về giờ phục vụ lấy từ hai bản của cùng một
  tài liệu hướng dẫn, nên câu hỏi về giờ chấp nhận cả hai bản.
- **Nội dung**: một tác tử khác chấm đúng, đúng một phần, sai hoặc không trả lời, đối chiếu với FAQ.

Cả ba số đều được công bố, kể cả khi thấp.

### Thay đổi từ `common_dev`

Lượt đầu, 62/100 câu dẫn đúng mục. Lỗi chính là câu hỏi cách dùng OPAC, thư viện số, ổ cắm, mua giáo trình hoặc số
điện thoại cơ sở bị hiểu thành tìm sách hay hỏi chung. `asked_service.py` nhận 18 loại câu hỏi dịch vụ. Mỗi loại cần
cả tên dịch vụ lẫn điều được hỏi, bỏ qua câu có tên sách, chủ đề hoặc ý thứ hai. Sau khi sửa,
`common_dev` đạt 84/100 câu đúng mục và 99/100 câu đúng trang chính thức.

### `common_final`, mở một lần

Đo một lần tại `c773e61`: 59/100 câu dẫn đúng mục, **72/100 câu dẫn đúng trang chính thức**, 7 câu trả lời chắc chắn
nhưng dẫn sai trang. Recall@5 đạt 98%. Sau lần đo này, bộ chuyển thành dữ liệu phát triển.

Vòng sửa tiếp theo thêm bước đối chiếu cuối. Khi tìm theo nghĩa, tìm toàn văn và thứ hạng kết hợp cùng chọn một
hướng dẫn mà câu trả lời đang bế tắc hoặc dẫn trang khác, trợ lý đưa hướng dẫn đó kèm lời báo chưa chắc.
Đo lại trên dữ liệu phát triển, tính số câu dẫn đúng trang: `common_final` 84/100, `common_dev` 100/100,
`answer_final_3` 145/200, `answer_final_4` 126/200. Đây là các câu đã xem khi sửa, không dùng để ước lượng chất lượng.

### `common_final_2`, mở một lần

Một tác tử khác soạn bộ 100 câu thứ hai chỉ từ FAQ, SHA-256
`484069f4b3789b5e98e17c576bb73ae4ce9177af1495445d6e08b804bcf664e0`. Code khóa tại `b36eaf2`, CI đạt, rồi mới mở bộ này.

| Chỉ số | Kết quả |
| --- | ---: |
| Dẫn đúng mục, tính cả mục thay thế | 56/100 |
| Dẫn đúng trang chính thức | **69/100** |
| Trả lời chắc chắn nhưng dẫn sai trang | 13/100 |
| Recall@5 của bước tìm kiếm | 90% |
| Nội dung: đúng / một phần / sai / không trả lời | **59 / 9 / 24 / 8** |

Nội dung do một tác tử khác chấm theo đáp án, không biết kết quả đo nguồn. Chưa có người chấm độc lập. Điểm từng câu ở
`tests/evaluation/common-final-2-grades-2026-12-28.json`.

Kết quả hai đợt gần nhau (72 và 69). Vòng sửa nâng số trên dữ liệu phát triển nhưng chưa cho thấy cải thiện trên câu mới.
Lỗi còn lại chủ yếu do quy tắc viết sẵn nhận nhầm chủ đề trước khi tìm kiếm, dù bước tìm kiếm có nguồn đúng trong năm kết quả đầu.
Theo cùng cách chấm trang, lần đo đầu của `answer_final_4` là 116/200.

## Kiểm thử hồi quy

Ruff đạt trên các tệp Python thay đổi và bộ quy tắc lõi của dự án. FAQ công khai
đạt 92/92, hội thoại 49/49 và OWASP ngoại tuyến 62/62. Pytest sau vòng 2
đạt 4.328 ca, không có lỗi, 3 ca bỏ qua và 6 cảnh báo. Hai ca OCR thiếu dữ liệu
tiếng Việt của Tesseract, một ca bảo trì thiếu công cụ dòng lệnh PostgreSQL 16.
Hai câu vừa tìm sách vừa hỏi cách tra OPAC đã được kiểm tra lại sau khi sửa
để giữ yêu cầu làm rõ. Không hạ kỳ vọng kiểm thử.

Sau khi thêm 10 FAQ, pytest đạt 4.329 ca và 3 ca bỏ qua. Một ca đo thời gian vượt ngưỡng 1,5 giây
(1,69 giây) khi máy chạy song song việc khác, chạy lại riêng thì đạt. Ba bộ còn lại giữ 92/92, 49/49 và 62/62.

Tại `b36eaf2`, sau khi thêm bước nhận câu hỏi dịch vụ và bước đối chiếu cuối, pytest đạt 4.360 ca, 3 ca bỏ qua,
không có lỗi. Ba bộ còn lại giữ 92/92, 49/49 và 62/62.

Sau đó, 10 FAQ thuộc hai gói 22/12 và 28/12 chuyển từ `needs_confirmation` sang `reviewed_public`. Nhóm quyết định dùng nội dung
LIC công bố làm căn cứ trong phạm vi đồ án, đây không phải xác nhận của thư viện. Đo lại số câu dẫn đúng trang trên dữ liệu phát triển:
`common_final` 85/100, `common_dev` 100/100, `answer_final_3` 145/200, `answer_final_4` 126/200. Báo cáo giữ số 84 của lần đo trước.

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
