# Truy xuất FAQ ngày 28/12/2026

**Bản hiện tại giữ kết quả tìm theo nghĩa tốt nhất trong năm vị trí đầu.** Trước đó, năm kết quả
từ khóa có thể đẩy nó ra ngoài. Bốn vị trí đầu không đổi. Trên 60 câu xác nhận viết sau khi chốt mã,
số câu kém tìm theo nghĩa giảm từ 3 xuống 1, Recall@5 tăng từ 83,61% lên 86,94%.

## Kết quả của bản hiện tại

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

## Phép thử trước: đổi tham số RRF, không dùng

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
