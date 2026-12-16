## So sánh truy xuất FAQ ngoại tuyến

34 FAQ. Không dùng vector hoặc LLM. Mỗi dòng dùng cùng tập câu hỏi trong nhóm.
Trong đó 11 FAQ còn cần xác nhận. Tìm thấy một mục không có nghĩa là được phép dùng mục đó để khẳng định chính sách.

| Nhóm | Số câu | Phương pháp | Hit@1 | MRR@3 | Recall@3 | Đủ nguồn @3 |
|---|---:|---|---:|---:|---:|---:|
| dev | 20 | keyword | 90.0% | 0.900 | 90.0% | 90.0% |
| dev | 20 | bm25 | 95.0% | 0.950 | 95.0% | 95.0% |
| dev | 20 | fusion | 95.0% | 0.967 | 100.0% | 100.0% |
| dev | 20 | multi | 95.0% | 0.967 | 100.0% | 100.0% |
| dev | 20 | pipeline | 100.0% | 1.000 | 100.0% | 100.0% |
| frozen | 13 | keyword | 0.0% | 0.000 | 0.0% | 0.0% |
| frozen | 13 | bm25 | 100.0% | 1.000 | 88.5% | 76.9% |
| frozen | 13 | fusion | 92.3% | 0.962 | 88.5% | 76.9% |
| frozen | 13 | multi | 92.3% | 0.962 | 100.0% | 100.0% |
| frozen | 13 | pipeline | 61.5% | 0.692 | 59.0% | 38.5% |

### Các ca thiếu nguồn ở ba vị trí đầu của pipeline

- **ind-lib-01** — Làm thủ tục mượn tài liệu tại quầy như thế nào?
- **ind-lib-05** — Tìm theo tác giả hoặc nhan đề như thế nào?
- **ind-lib-06** — Tìm theo tác giả hoặc nhan đề như thế nào? / OPAC không có kết quả thì làm sao?
- **ind-lib-07** — Liên hệ thư viện để được hỗ trợ ở đâu?
- **ind-lib-08** — Phí quá hạn là bao nhiêu? / Có thể mượn sách trong bao lâu?
- **ind-lib-09** — Thư viện mở cửa lúc mấy giờ hôm nay?
- **ind-lib-10** — Tôi muốn gia hạn sách
- **ind-lib-11** — Tìm hướng dẫn sử dụng từng cơ sở dữ liệu thư viện ở đâu? / Vì sao tôi có thể cần dùng mạng của trường để truy cập ProQuest?

Chỉ đo thứ hạng của FAQ. Bộ frozen do tác nhân AI soạn, chưa được thủ thư thẩm định. Những ca sách, hỗn hợp, ngoài phạm vi và riêng tư được loại khỏi phép đo này.
Biến thể multi có thêm quy tắc chọn hướng dẫn bổ trợ sau khi đã xem các ca thiếu nguồn. Kết quả trên tập này chỉ dùng để kiểm tra hồi quy, chưa đo khả năng khái quát.

SHA-256 bộ câu hỏi đóng băng `535808732cad9d415ffdcafe82552a8e59690a07ea64e15caf5b904ce1bf25a7`

SHA-256 ngữ liệu FAQ `28c83f18307c378229a1ffa0a37eadff0053d35a27adc06d381349a97303aefd`
