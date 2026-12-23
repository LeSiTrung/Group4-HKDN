# ADR-0004: Xuất mô hình nhúng MiniLM tinh chỉnh dạng ONNX INT8 cục bộ

## Trạng thái

Đã chấp nhận. Mô hình gốc được thay ở [ADR-0005](0005-e5-small-embedding-base.md); cách xuất, lượng tử hóa và nạp vẫn giữ nguyên.

## Ngày

2026-11-26

## Bối cảnh

Mô hình nhúng gốc `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` đạt `Hit@5 = 0.2571` trên 459 truy vấn toàn danh mục UTH. Sau khi tinh chỉnh trên dữ liệu siêu dữ liệu công khai của thư viện, mô hình FP32 (`model.onnx`) tăng `Hit@5` lên `0.6645`, nhưng dung lượng tệp nặng `448,45 MB` và tốn thời gian suy luận CPU (`8,31 ms/truy vấn`). Đồng thời, ứng dụng sản xuất không muốn cài PyTorch nặng trong ảnh Docker `backend`.

> **Đính chính:** Ngày 23/12/2026 nhóm phát hiện phép đo này so mô hình gốc bằng tích vô hướng, trong khi gói FastEmbed của mô hình gốc trả vectơ chưa chuẩn hóa. Vì vậy số `0.2571` thấp hơn thực tế. Đo lại bằng cosine trên tập kiểm tra đầy đủ (5.698 câu), mô hình gốc đạt `0.4045` và bản MiniLM INT8 đạt `0.6264`. Các bản tinh chỉnh luôn trả vectơ đã chuẩn hóa nên không bị ảnh hưởng. Xem [ADR-0005](0005-e5-small-embedding-base.md).

## Quyết định

- **Tách môi trường huấn luyện/xuất khỏi runtime ứng dụng**: huấn luyện và xuất ONNX trong môi trường riêng (`training/.venv` và `training/export/.venv`); backend chỉ dùng **FastEmbed + ONNX Runtime trên CPU** (`local_files_only=True`).
- **Hỗ trợ nạp bản xuất cục bộ qua `EMBEDDING_EXPORT`** cho cả FP32 (`onnx-parity.json`) và **lượng tử hóa động QUInt8 / INT8** (`onnx-int8-parity.json`), hỗ trợ đường dẫn tuyệt đối hoặc tương đối từ thư mục gốc dự án.
- **Ràng buộc toàn vẹn chặt chẽ bằng SHA-256 và bộ sưu tập riêng theo mã băm**:
  - Trình nạp xác minh SHA-256 của từng tệp mô hình, cấu hình, tokenizer và ngưỡng tương đương (`mean_cosine >= 0.985`, `min_cosine >= 0.95`, `top5_overlap >= 0.85` với INT8) trước khi dùng; mọi sai lệch đều bị từ chối.
  - Định danh bộ sưu tập Qdrant gắn với mã băm của mô hình + tokenizer + cấu hình, tránh trộn vectơ giữa các phiên bản.
- **Tùy chọn đoạn sách gọn (`COMPACT_BOOK_CHUNKS=true`)**: gộp nhan đề, chủ đề và tóm tắt vào bộ sưu tập `books_chunks_v2_*` (loại bỏ vectơ chỉ chứa tác giả) và lưu dấu vân tay đồng bộ trong bảng `meta` để bỏ qua quét toàn bộ Qdrant khi khởi động lại.

## Các phương án đã cân nhắc

### Chỉ dùng mô hình mặc định từ danh mục FastEmbed
- **Ưu điểm**: Không cần quy trình huấn luyện/xuất riêng.
- **Nhược điểm**: Chất lượng truy xuất trên thuật ngữ học thuật tiếng Việt của danh mục UTH thấp (`Hit@5 = 0.2571`).
- **Lý do giữ làm dự phòng**: Vẫn để trống `EMBEDDING_EXPORT` làm mặc định an toàn khi chưa có tệp xuất cục bộ, nhưng khuyến nghị bật bản INT8 trên môi trường có tệp đã kiểm chứng.

### Chạy trực tiếp bản xuất ONNX FP32 trong phục vụ
- **Ưu điểm**: Nhỉnh hơn ~0,015 điểm Hit@5 so với INT8 (`0.6645` so với `0.6492`).
- **Nhược điểm**: Dung lượng tệp lớn gấp 4 lần (`448,45 MB` so với `112,83 MB`) và chậm hơn ~28% trên CPU (`8,31 ms` so với `6,00 ms`).
- **Lý do ưu tiên INT8**: Giảm 74,84% dung lượng và tăng tốc truy vấn CPU trong khi giữ `mean_cosine = 0.991553` so với FP32.

## Hệ quả

- **Tích cực**: Nâng cấp đáng kể chất lượng truy xuất ngữ nghĩa mà không kéo PyTorch vào runtime; dễ chuyển qua lại giữa mô hình gốc, FP32 và INT8 nhờ bộ sưu tập Qdrant tách biệt theo mã băm; có thể dọn bộ sưu tập cũ bằng `app.cli index --namespace all --prune-legacy`.
- **Ràng buộc**: Tệp trọng số ONNX nằm ngoài Git (`training/runtime/`), cần phân phối riêng cho môi trường triển khai và chạy `app.cli model-status` để kiểm tra sau khi đổi `EMBEDDING_EXPORT`. Xem chi tiết tại [Kiểm chứng mô hình nhúng thử nghiệm](../candidate-runtime.md) và [Xuất mô hình nhúng](../embedding-export.md).
