# Truy xuất FAQ ngày 28/12/2026

**Giữ RRF k=60.** Giảm k xuống 6 giúp hai câu blind và làm một câu kém đi.
Recall@5 trung bình tăng 1,25 điểm phần trăm trên blind, nhưng câu bị mất nguồn
vi phạm tiêu chí không hồi quy. Đã hoàn tác thử nghiệm, không chỉnh tiếp theo blind.

## Cách đo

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

## Các câu thua và nguồn bị bỏ sót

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
để tái lập riêng phần đã công bố. Đặt biến môi trường `RRF_K=6` để tái lập
phương án thử, bỏ biến để dùng bản bàn giao. Chế độ nghiên cứu cũ vẫn dùng 44 FAQ.

```text
python -m scripts.evaluate_retrieval_current --export <onnx-int8-parity.json> --output results.json
```

## Kiểm tra sau hoàn tác

Ruff đạt trên hai tệp Python thay đổi. Với PostgreSQL 16.6 riêng, RAG public-faqs
đạt 92/92 (trích dẫn 56/56, từ chối 35/35), evaluate đạt 49/49 và OWASP offline
đạt 62/62. Hai bộ RAG và evaluate chạy không bật vector hay LLM.

Pytest trên 29 tệp có 579 đạt, 2 lỗi, 0 bỏ qua và 3 cảnh báo. Hai lỗi trong
`tests/test_informal_chat.py` vẫn xảy ra khi chạy riêng. Với câu hỏi tiếp nối
về sách Diesel mới nhất, `test_copy_counts_follow_extrema_including_ties[mới-2]`
chỉ nhận một kết quả thay vì hai, còn `test_list_variations` nhận yêu cầu làm rõ.
Backend và tệp kiểm thử này không khác commit gốc `2d36e3c`.
