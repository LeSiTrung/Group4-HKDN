# ADR-0002: RAG cục bộ với Qwen3-1.7B, kiểm tra trích dẫn và dự phòng an toàn

## Trạng thái

Đã chấp nhận

## Ngày

2026-11-07 (cập nhật mặc định mô hình `qwen3:1.7b` và cấu hình bộ đệm/làm ấm đến 2026-12-03)

## Bối cảnh

Chatbot trả lời câu hỏi nghiệp vụ thư viện (giờ mở cửa 3 cơ sở, quy định mượn trả, tra cứu tài liệu, tóm tắt sách) nơi sai lệch về con số, URL, tên sách hoặc bịa giao dịch gây rủi ro trực tiếp cho bạn đọc và đơn vị quản lý (LIC). Hệ thống phải chạy được trên phần cứng nhóm (CPU hoặc GPU 6 GiB VRAM như RTX 3060) mà không phụ thuộc API trả phí.

## Quyết định

- **Định tuyến ưu tiên dữ liệu có cấu trúc trước LLM**: câu hỏi lịch phục vụ 3 cơ sở, tra cứu/tóm tắt danh mục, FAQ khớp mạnh và thao tác mượn trả được xử lý xác định từ cơ sở dữ liệu và MARC; chỉ gọi LLM khi cần tổng hợp từ trích đoạn đã duyệt (`reviewed_public` / `verified`).
- **Dùng Ollama cục bộ với `qwen3:1.7b` mặc định** (`LLM_PROVIDER=ollama`, không lộ tool calling cho LLM, giới hạn đồng thời `BoundedSemaphore(2)`, lời nhắc tối đa `6.144` byte UTF-8, `LLM_NUM_CTX` cấu hình được từ `1024–16384`).
- **Kiểm chứng đầu ra nghiêm ngặt theo bằng chứng**: chỉ chấp nhận JSON hợp lệ, đối chiếu toàn bộ số liệu và URL xuất hiện trọn vẹn trong bằng chứng đã chọn và bản ghi nguồn gốc, chặn phát ngôn bịa giao dịch thành công (`_TRANSACTION_CLAIM`), và đọc lại cơ sở dữ liệu sau khi LLM trả lời để phát hiện nguồn bị sửa/thu hồi giữa chừng.
- **Dự phòng an toàn**: mọi lỗi mô hình, hết thời gian chờ, đầu ra không qua kiểm tra hoặc mục `needs_confirmation` đều chuyển về trả lời trực tiếp từ nguồn có trích dẫn hoặc báo rõ `needs_confirmation` / `not_found`.

## Các phương án đã cân nhắc

### Gọi trực tiếp LLM thương mại (OpenAI / cloud API)
- **Ưu điểm**: Năng lực diễn đạt tự nhiên cao và độ trễ ổn định.
- **Nhược điểm**: Phát sinh chi phí định kỳ, yêu cầu duyệt bảo mật dữ liệu đầu ra ngoài trường và không đáp ứng tiêu chí tự chủ hạ tầng.
- **Lý do chưa chọn làm mặc định**: Giữ nhánh `LLM_PROVIDER=openai` chỉ như tùy chọn khi được đơn vị cấp phép; mặc định chạy cục bộ với Ollama.

### Sinh văn bản tự do không qua kiểm tra số/URL và chọn câu
- **Ưu điểm**: Câu trả lời mượt hơn với câu hỏi mở rộng.
- **Nhược điểm**: Dễ bịa phí phạt, giờ mở cửa cơ sở khác, URL sai hoặc xác nhận mượn/gia hạn ảo; khó kiểm chứng trong đánh giá tự động.
- **Lý do loại**: Vi phạm yêu cầu nghiệp vụ cốt lõi là mọi câu trả lời thư viện phải có căn cứ đối chiếu được.

### Giữ `qwen3:4b` làm mặc định
- **Ưu điểm**: Khả năng tổng hợp nhỉnh hơn nhẹ trên câu dài.
- **Nhược điểm**: Tốn RAM/VRAM hơn và độ trễ CPU cao hơn rõ rệt trong Docker cục bộ so với `qwen3:1.7b`.
- **Lý do thay đổi**: Chọn `qwen3:1.7b` làm mặc định để cân bằng độ trễ trên cả CPU và RTX 3060, vẫn cho phép đổi qua `LLM_MODEL`.

## Hệ quả

- **Tích cực**: Không tốn phí API ngoài; hệ thống vẫn trả lời có dẫn nguồn kể cả khi Ollama tắt (`LLM_PROVIDER=none`) hoặc gặp sự cố; đánh giá định lượng qua `scripts/evaluate_rag_quality.py` đo được độ chính xác trích dẫn và tỷ lệ từ chối an toàn.
- **Đánh đổi**: Kiểm tra số/URL là chốt an toàn kỹ thuật chứ chưa phải kiểm chứng ngữ nghĩa hình thức; câu trả lời diễn giải vẫn cần cán bộ thư viện rà soát và theo dõi qua hàng đợi **Khoảng trống tri thức** (`#admin/gaps`).
