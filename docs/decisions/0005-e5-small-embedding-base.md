# ADR-0005: Đổi mô hình nhúng gốc từ MiniLM sang multilingual-e5-small

## Trạng thái

Đã chấp nhận

## Ngày

2026-12-22

## Bối cảnh

Bản MiniLM tinh chỉnh ở [ADR-0004](0004-local-int8-onnx-embedding-export.md) đặt tài liệu đúng vào năm kết quả đầu ở 62,64% truy vấn trong tập kiểm tra đầy đủ gồm 5.698 câu trên 28.003 biểu ghi. Bản đó chỉ học 500 bước. Nhóm cần biết giới hạn nằm ở số bước học hay ở chính mô hình gốc.

## Quyết định

- **Dùng `intfloat/multilingual-e5-small` làm mô hình gốc**, học 2.000 bước với cỡ lô 32 trên cùng tập huấn luyện. Mô hình có cùng 384 chiều và cùng 12 lớp nên tệp INT8 vẫn là 112,83 MB và thời gian nhúng không đổi.
- **Trộn cách hỏi trong kho FAQ vào 30% mỗi lô.** Nếu chỉ học từ siêu dữ liệu sách, mô hình mới giỏi tìm sách hơn nhưng lại kém đi ở câu hỏi thủ tục. Câu dùng để chấm trong `tests/evaluation/` bị loại khỏi phần học.
- **Không dùng tiền tố `query:` và `passage:`** khi học lẫn khi phục vụ, vì ứng dụng nhúng thẳng nội dung và hai phía phải giống nhau.
- **Ghi `base_model` vào báo cáo xuất.** Trình nạp đặt tên `local/uth-e5small-<mã băm>` cho bản mới và giữ nguyên `local/uth-minilm-<mã băm>` cho bản cũ, nhờ đó chỉ mục cũ vẫn dùng được khi cần quay lại.

## Kết quả đo

Cả bốn dòng dùng CPU, cùng tập kiểm tra và xếp hạng bằng cosine trên toàn bộ biểu ghi. Lần đo đầu dùng tích vô hướng nên chấm thấp mô hình gốc, vì gói FastEmbed của nó trả vectơ chưa chuẩn hóa. Số của mô hình gốc dưới đây đã được đo lại. Tệp đo: [2026-12-22-embedding-e5.json](../validation/2026-12-22-embedding-e5.json).

| Mô hình | Kích thước (MB) | DSpace, 354 câu: Hit@1 / Hit@5 (%) | Toàn bộ, 5.698 câu: Hit@1 / Hit@5 (%) | Toàn bộ: nDCG@5 |
| --- | ---: | ---: | ---: | ---: |
| MiniLM gốc, chưa huấn luyện | 224,16 | 41,81 / 46,61 | 27,50 / 40,45 | 0,345 |
| MiniLM tinh chỉnh, INT8 (bản cũ) | 112,83 | 59,60 / 70,90 | 45,65 / 62,64 | 0,547 |
| E5-small tinh chỉnh, FP32 | 448,45 | 92,94 / 97,74 | 70,18 / 87,71 | 0,796 |
| **E5-small tinh chỉnh, INT8 (bản chọn)** | 112,83 | 89,55 / 97,74 | 70,24 / 87,45 | 0,794 |

Nhúng một câu hỏi mất trung vị khoảng 8 ms ở cả hai bản INT8 (300 câu, 4 luồng CPU). So với bản FP32 cùng mô hình, bản INT8 có cosine trung bình 0,987 và gần như không đổi thứ hạng trên tập đầy đủ.

Trên 72 câu hỏi thủ tục, cấu hình truy xuất kết hợp có sắp xếp lại đạt Hit@1 90,3% và nDCG@5 0,901, so với 86,1% và 0,885 của bản MiniLM. Khoảng tin cậy của hai bên còn chồng nhau, nên nhóm chỉ kết luận rằng bản mới **không kém** ở phần này.

## Các phương án đã cân nhắc

| Phương án | nDCG@5 trên tập kiểm tra (FP32, GPU) | Lý do |
| --- | ---: | --- |
| Giữ MiniLM, học thêm tới 2.000 bước | 0,680 | Tăng rõ so với 0,564 nhưng vẫn thua E5 ở cùng số bước. |
| E5-small, chưa huấn luyện | 0,532 | Dùng ngay được nhưng thấp hơn bản MiniLM đang có. |
| E5-small, 2.000 bước, chỉ dữ liệu sách | 0,801 | Cao nhất về sách, nhưng Hit@1 ở câu hỏi thủ tục giảm còn 77,8%. |
| **E5-small, 2.000 bước, trộn FAQ** | **0,796** | Giữ gần trọn mức tăng về sách và không giảm ở câu hỏi thủ tục. |
| Mô hình lớn hơn (E5-base, BGE-M3) | chưa đo | Tệp lớn hơn từ 2 đến 5 lần và số chiều khác, trong khi máy chủ chỉ có 4 nhân CPU dùng chung với mô hình sinh. |

## Hệ quả

- **Tích cực**: tìm sách theo ý và theo một phần nhan đề chính xác hơn hẳn mà không tốn thêm bộ nhớ hay thời gian phản hồi.
- **Ràng buộc**: mỗi lần đổi mô hình phải dựng lại toàn bộ chỉ mục (74.378 đoạn sách). Nên dựng trước khi chuyển phiên bản. Bộ sưu tập cũ được giữ lại để quay lui.
- **Giới hạn**: truy vấn kiểm tra được tạo theo quy tắc từ siêu dữ liệu, chưa phải câu hỏi do bạn đọc hay cán bộ thư viện viết. FAQ có mặt trong phần học, nên phép đo thủ tục cho biết mô hình hiểu **cách hỏi mới** của chủ đề đã có, không cho biết về chủ đề chưa từng thấy.
