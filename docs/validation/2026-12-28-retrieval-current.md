# Truy xuất FAQ ngày 28/12/2026

**Trên 200 câu mới, bản hiện tại đạt Recall@5 90,83%, so với 63,58% của từ khóa nâng cao và 66,83% của
tìm theo nghĩa.** Nguồn đúng đứng đầu ở 151 câu. Khi chưa chắc, trợ lý đưa hướng dẫn gần nhất kèm nguồn
thay cho lời hỏi lại chung.

## Thay đổi

- Mục được cả vector và BM25 toàn văn xếp đầu thì đứng đầu danh sách nguồn. Tập nguồn trong top 3 và top 5 không đổi.
- Khi sắp trả lời "chưa hiểu" hoặc "chưa tìm thấy", trợ lý đưa một hướng dẫn nếu vector (từ 0,5) và BM25 cùng
  chọn nó, hoặc vector từ 0,65 và hơn mục thứ hai 0,1. Câu trả lời ghi rõ "Mình chưa chắc đây là điều bạn hỏi"
  và giữ trạng thái `needs_confirmation`. Câu hỏi về phí, giờ, gia hạn, đặt chỗ và dữ liệu cá nhân không dùng cách này.

## Truy xuất trên câu mới

E5-small INT8, 64 FAQ. Các cột so sánh ghi số câu tốt hơn/kém hơn/như nhau theo Recall@5.

| Bộ | Số câu | Recall@3 (%) | Recall@5 (%) | Hit@1 (%) | Từ khóa nâng cao | Vector | Từ khóa cơ bản |
|---|---:|---:|---:|---:|---:|---:|---:|
| final | 100 | 85,17 | 89,00 | 71,00 | 34/1/65 | 30/0/70 | 77/0/23 |
| answer_final_2 | 100 | 88,33 | 92,67 | 80,00 | 35/1/64 | 33/1/66 | 74/0/26 |
| **Gộp** | 200 | 86,75 | 90,83 | 75,50 | 69/2/129 | 63/1/136 | 151/0/49 |

Hit@1 gộp của từ khóa nâng cao là 63,00%, của vector là 67,00%. Theo Recall@5,
`final-067` và `answer2-037` kém từ khóa nâng cao, `answer2-015` kém vector. Theo Recall@3, so với từ khóa
nâng cao là 64/7/129, so với vector là 55/2/143.

## Câu trả lời trên bộ answer_final_2

Bật E5, tắt LLM. 100 câu có FAQ trả lời, 50 câu không có. "Trước" là bản phủ từng ý.

| | Trước | Sau |
|---|---:|---:|
| Câu có trích đúng nguồn | 37 | 46 |
| Câu đủ mọi nguồn | 25 | 32 |
| Trả lời chắc chắn nhưng sai nguồn | 10 | 10 |
| Câu không có FAQ nhưng vẫn trả lời chắc chắn | 7 | 6 |

Không câu nào mất nguồn đúng, 12 câu có nguồn đúng lên vị trí đầu và không câu nào tụt. Trong 14 câu trả lời
thay đổi, một câu tệ hơn: `answer2-111` hỏi tặng sách cũ nhưng được gợi ý hướng dẫn xuất bản giáo trình,
có ghi chưa chắc.

Đo lại trên mã `6a69ba8`, sau khi trợ lý chỉ xác nhận “có” khi nguồn nêu đúng thứ được hỏi: 46 câu đúng
nguồn, 32 câu đủ nguồn và 10 câu sai nguồn giữ nguyên. Câu không có FAQ nhưng vẫn trả lời chắc chắn giảm
từ 6 còn 5.

- **Cách kiểm tra:** mã chốt ở `67f871c`. Bộ answer_final_2 được viết ở một phiên riêng chỉ đọc 64 FAQ và đo một lần
  sau khi chốt mã. Bộ final chưa từng được dùng để chỉnh, đây là lần đo thứ hai của nó, sau khi mã đổi.
- **Còn yếu:** khi tắt LLM, hơn một nửa câu có FAQ vẫn chưa nhận được nguồn đúng trong câu trả lời, dù nguồn đã
  nằm trong năm kết quả đầu ở phần lớn trường hợp.
- Tất cả câu mới do nhóm soạn với AI hỗ trợ, không phải câu hỏi thực của bạn đọc.

## Bản trước: phủ từng ý của câu hỏi

**Bản này phủ từng ý của câu hỏi ngay trong ba kết quả đầu.** Trên 100 câu cuối chưa dùng khi
phát triển, Recall@3 tăng từ 73,17% lên 85,17%, Recall@5 từ 81,00% lên 89,00%. Đổi lại, 3 câu kém đi ở
ba vị trí đầu và 1 câu kém đi ở năm vị trí đầu.

### Thay đổi

Giữ nguồn đứng đầu. Các vị trí sau lấy thêm từ kết quả tìm theo nghĩa, từng vế của câu hỏi (tối đa ba vế)
và BM25 toàn văn, chỉ khi có đủ từ khớp trong tiêu đề, cách hỏi hoặc từ khóa của mục đó.
Thứ hạng và điểm dùng để quyết định trả lời, hỏi lại hay từ chối được giữ riêng, không đổi.

### Kết quả của bản phủ từng ý

E5-small INT8, 64 FAQ. Các cột so sánh ghi số câu tốt hơn/kém hơn/như nhau theo Recall@5.

| Bộ | Vai trò | Số câu | Recall@3 (%) | Recall@5 (%) | Hit@1 (%) | Từ khóa nâng cao | Vector | Từ khóa cơ bản |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| old72 | Phát triển | 72 | 93,06 | 93,75 | 88,89 | 9/0/63 | 22/0/50 | 42/0/30 |
| dev | Phát triển | 40 | 79,58 | 80,83 | 62,50 | 20/0/20 | 15/0/25 | 33/0/7 |
| blind | Phát triển | 40 | 79,17 | 81,67 | 72,50 | 18/0/22 | 22/0/18 | 36/0/4 |
| confirm | Phát triển (từ bản này) | 60 | 98,33 | 98,33 | 65,00 | 27/0/33 | 18/0/42 | 52/0/8 |
| final | **Kiểm tra cuối** | 100 | 85,17 | 89,00 | 64,00 | 34/1/65 | 30/0/70 | 77/0/23 |

Trên 100 câu cuối, từ khóa nâng cao đạt Recall@5 61,33%, vector 65,00%, từ khóa cơ bản 16,50%.
Theo Recall@3, so với từ khóa nâng cao là 31/3/66, vector 28/1/71, bản trước 16/3/81.
“Từ khóa nâng cao” là chế độ không dùng vector của bản `bffe977`, giữ cố định để so sánh công bằng.

- **Cách kiểm tra cuối:** mã chốt ở `0853fc2`. Bộ 100 câu được viết ở một phiên riêng chỉ đọc 64 FAQ,
  không đọc mã và không chạy tìm kiếm. Đo một lần, sau đó không chỉnh tiếp.
- **Câu kém hơn ở Recall@5:** `final-067` hỏi xem trên mạng còn bao nhiêu bản rảnh (kém từ khóa nâng cao).
  Ở Recall@3 còn có `final-009`, `final-066` và `final-100`.
- **Hit@1** là 64,00%, không đổi so với bản trước và thấp hơn 67,00% của vector. Nguồn đứng đầu chưa được cải thiện.
- **Mức câu trả lời:** trên 40 câu dev, bật E5 và tắt LLM, không câu nào đổi trạng thái hay nội dung trả lời,
  ba câu có gợi ý khác. Cải thiện này chủ yếu bổ sung nguồn cho bước chọn câu bằng LLM và danh sách gợi ý.
- **Độ trễ truy xuất** trên 100 câu blind và confirm × 3 lượt, không cache: p50 từ 15,8 lên 17,2 ms, p95 từ 24,1 lên 29,5 ms.
- Tất cả câu mới do nhóm soạn với AI hỗ trợ, không phải câu hỏi thực của bạn đọc.

### Kiểm tra của bản phủ từng ý

RAG public-faqs 90/92 và evaluate 48/49 khi bật vector và tắt LLM, giống hệt trước khi sửa. Khi tắt vector,
bản sau khi sửa đạt 92/92 và 49/49, bộ OWASP offline đều đạt. Pytest đầy đủ chạy trên Linux trong CI của PR.

## Bản trước: giữ vị trí thứ năm cho kết quả tìm theo nghĩa

**Bản này giữ kết quả tìm theo nghĩa tốt nhất trong năm vị trí đầu.** Trước đó, năm kết quả
từ khóa có thể đẩy nó ra ngoài. Bốn vị trí đầu không đổi. Trên 60 câu xác nhận viết sau khi chốt mã,
số câu kém tìm theo nghĩa giảm từ 3 xuống 1, Recall@5 tăng từ 83,61% lên 86,94%.

### Kết quả của bản này

E5-small INT8, 64 FAQ. Ba cột cuối ghi số câu tốt hơn/kém hơn/như nhau theo Recall@5.

| Bộ | Vai trò | Số câu | Recall@5 (%) | Hit@1 (%) | So với từ khóa nâng cao | So với vector | So với từ khóa cơ bản |
|---|---|---:|---:|---:|---:|---:|---:|
| old72 | Đã dùng nhiều lần khi phát triển | 72 | 92,36 | 88,89 | 7/0/65 | 21/0/51 | 42/0/30 |
| dev | Dùng để chọn cách sửa | 40 | 68,33 | 62,50 | 14/0/26 | 8/0/32 | 29/0/11 |
| blind | Đã xem trước khi chọn cách sửa này | 40 | 67,92 | 72,50 | 10/0/30 | 13/0/27 | 31/0/9 |
| confirm | Chưa dùng để chỉnh | 60 | 86,94 | 65,00 | 19/0/41 | 10/1/49 | 47/0/13 |

Trước khi sửa, bộ confirm đạt Recall@5 83,61%, so với vector là 10/3/47.

- **Chỉ bộ confirm dùng để kết luận về cách sửa.** Mã được chốt ở `13ec7b9`. Bộ câu được viết ở một
  phiên riêng, chỉ đọc 64 FAQ, không đọc mã và không chạy tìm kiếm. Bản cuối và bản trước khi sửa
  mỗi bản đo một lần, sau đó không chỉnh tiếp.
- **Câu còn kém:** `confirm-07` hỏi cách tìm riêng trong mục tác giả trên OPAC. Tìm theo nghĩa đặt
  đúng nguồn ở vị trí thứ hai, còn bản kết hợp giữ bốn kết quả từ khóa ở đầu.
- **Hit@1 của confirm** là 65,00%, thấp hơn 66,67% của tìm theo nghĩa (kém một câu).
- **Tác động với bạn đọc còn nhỏ.** Trích dẫn lấy từ ba vị trí đầu, cách sửa chỉ đổi từ vị trí thứ năm.
- Tất cả câu mới do nhóm soạn với AI hỗ trợ, không phải câu hỏi thực của bạn đọc.

## Phép thử đầu tiên: đổi tham số RRF, không dùng

**Giữ RRF k=60.** Giảm k xuống 6 giúp hai câu blind và làm một câu kém đi.
Recall@5 trung bình tăng 1,25 điểm phần trăm trên blind, nhưng câu bị mất nguồn
vi phạm tiêu chí không hồi quy. Đã hoàn tác thử nghiệm, không chỉnh tiếp theo blind.

### Cách đo

Dùng E5-small INT8 `uth-e5small-2026-12-22-faq`, Qdrant cục bộ và đủ 64 FAQ công khai.
Nhãn old72 vẫn theo 44 FAQ của nghiên cứu cũ. Nhóm có AI hỗ trợ đã tự soạn
[80 câu mới](../../tests/evaluation/retrieval-blind-2026-12-28.json) từ 64 FAQ,
đóng băng ở `8dce954` trước khi đo. Đây không phải câu hỏi thực của bạn đọc.
Dev có 23/40 câu nhiều nguồn, blind có 25/40. Cùng nhóm viết hai phần nên
blind chỉ độc lập với việc chọn tham số. Chỉ dùng old72 và dev để chọn k.
Chạy blind đúng một lần mỗi phiên bản. Không sửa nhãn sau khi đo.

Recall@5 là trung bình tỷ lệ nguồn đúng tìm được trong 5 vị trí đầu mỗi câu.
Hit@1 tính câu có nguồn đầu thuộc tập nhãn. Ba cột cuối đếm số câu hybrid
thắng/thua/hòa theo Recall@5. K+ là truy xuất không truyền vector, K là từ khóa cơ bản.

| Bộ | k | Recall@5 (%) | Hit@1 (%) | So với K+ | So với vector | So với K |
|---|---:|---:|---:|---:|---:|---:|
| old72 | 60 | 91,67 | 88,89 | 6/0/66 | 20/0/52 | 42/0/30 |
| old72 | 6 | 92,36 | 88,89 | 7/0/65 | 21/0/51 | 42/0/30 |
| dev | 60 | 67,08 | 62,50 | 13/0/27 | 8/1/31 | 29/0/11 |
| dev | 6 | 68,33 | 62,50 | 14/0/26 | 8/0/32 | 29/0/11 |
| blind | 60 | 65,42 | 72,50 | 8/0/32 | 13/2/25 | 30/0/10 |
| blind | 6 | 66,67 | 72,50 | 10/1/29 | 12/0/28 | 31/0/9 |

### Các câu thua và nguồn bị bỏ sót

Ở k=60, điểm vector hạng nhất (0,85/61) thấp hơn điểm từ khóa hạng năm
(1/65) khi mỗi nguồn chỉ xuất hiện ở một kênh. Ba câu sau đều thua vector.

- **dev-10** hỏi vị trí và sức chứa CS3. Hybrid tìm được địa chỉ nhưng bỏ FAQ 56 về số chỗ.
- **blind-15** hỏi tạp chí mở quốc tế và bài khoa học tiếng Việt. Hybrid giữ FAQ 24,
  bỏ FAQ 60 về VJOL và JTST.
- **blind-35** hỏi tiền cọc hệ vừa học vừa làm và nơi mua giáo trình. Hybrid bỏ FAQ 52
  về đặt cọc. Cả bốn cách đều thiếu FAQ 57 về mua giáo trình.

Ở k=6, cả ba nguồn đứng đầu vector này đều trở lại, và `hv2-18` lấy thêm FAQ 32
về liên hệ xác nhận giờ. Nhưng **blind-30** hỏi cách chuyển giữa sách in và toàn văn
trên OPAC, thua K+ vì FAQ 4 về trường tra cứu chiếm chỗ FAQ 3 về bản số.
Recall@5 câu này giảm từ 1 xuống 0,5. Không còn câu thua nào khác.

Với k=60, hybrid thiếu ít nhất một nguồn ở 10 câu old72, 19 dev và 22 blind.
Trong 47/51 câu này, không phương pháp đối chứng nào có nguồn bị thiếu trong top 5.
Chỉ đổi thứ tự gộp khó xử lý các trường hợp như `dev-20` (cả bốn danh sách rỗng)
hay `dev-23` (tìm được thời hạn nhưng thiếu trang xem sách đang giữ).
Một số nhãn rộng có thể làm điểm thấp hơn, nhất là `blind-12` tính cả FAQ lớp
đầu khóa dù ý chính là hỏi tài liệu Giant ebook, và `dev-26` tính cả FAQ thủ tục
tại quầy vì có đề cập phí. Giữ nguyên để tránh thay đổi tiêu chuẩn sau đo.

## Tái lập

[JSON](2026-12-28-retrieval-current.json) lưu chỉ số của bốn cách, câu thua và
top 5 của mọi câu hybrid thiếu nguồn. Chạy từ gốc repo với đường dẫn tới bản
xuất ONNX đã xác minh. Mặc định chỉ đo old72 và dev. Thêm `--splits blind`
hoặc `--splits confirm` để đo hai bộ còn lại. Phép thử RRF được đo ở
`1ca10ac` (k=60) và `25f7159` (k=6). Chế độ nghiên cứu cũ vẫn dùng 44 FAQ.

```text
python -m scripts.evaluate_retrieval_current --export <onnx-int8-parity.json> --output results.json
```

## Kiểm tra sau khi hoàn tác phép thử RRF

Ruff đạt trên hai tệp Python thay đổi. Với PostgreSQL 16.6 riêng, RAG public-faqs
đạt 92/92 (trích dẫn 56/56, từ chối 35/35), evaluate đạt 49/49 và OWASP offline
đạt 62/62. Hai bộ RAG và evaluate chạy không bật vector hay LLM.

Pytest trên 29 tệp có 579 đạt, 2 lỗi, 0 bỏ qua và 3 cảnh báo. Hai lỗi trong
`tests/test_informal_chat.py` vẫn xảy ra khi chạy riêng. Với câu hỏi tiếp nối
về sách Diesel mới nhất, `test_copy_counts_follow_extrema_including_ties[mới-2]`
chỉ nhận một kết quả thay vì hai, còn `test_list_variations` nhận yêu cầu làm rõ.
Backend và tệp kiểm thử này không khác commit gốc `2d36e3c`.
