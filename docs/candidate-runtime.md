# Kiểm chứng mô hình nhúng thử nghiệm trong ứng dụng

Điểm lưu đã huấn luyện từ siêu dữ liệu chạy qua FastEmbed và Qdrant của ứng dụng. Để dùng mô hình này, đặt `EMBEDDING_EXPORT`. Giá trị rỗng chọn mô hình mặc định từ danh mục FastEmbed. Mốc kiểm thử này dùng mô hình mặc định cho môi trường chính.

## Tệp mô hình và chỉ mục

Đặt `EMBEDDING_EXPORT` trỏ đến một trong hai bản xác minh sau:

- **FP32** dùng `onnx-parity.json` với thư mục `onnx/model/` bên cạnh. Thư mục chứa đúng `model.onnx`, `config.json`, `tokenizer.json` và `tokenizer_config.json`. Kiểm tra kết quả ONNX và FastEmbed hữu hạn với `max_abs_error < 1e-3` và `min_cosine > 0.999`.
- **INT8** dùng `onnx-int8-parity.json` với thư mục `export-int8/model/` bên cạnh. Thư mục chứa đúng `model_quantized.onnx`, `config.json`, `tokenizer.json` và `tokenizer_config.json`. Kiểm tra `ort_parity` và `fastembed.parity_vs_fp32_fastembed` hữu hạn, với `N >= 10`, `mean_cosine >= 0.985`, `min_cosine >= 0.95` và `top5_overlap >= 0.85`.

Đường dẫn tương đối, chẳng hạn `training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json`, được tìm từ thư mục làm việc trước, rồi từ thư mục gốc của dự án. Vì vậy có thể chạy lệnh tại `backend/` hoặc thư mục gốc. Cả hai chế độ đều kiểm tra 384 chiều, tổng hợp trung bình, chuẩn hóa, giới hạn 128 đơn vị tách từ và SHA-256 của từng tệp. Thiếu tệp, tệp đổi nội dung hoặc có tệp ngoài danh sách, kể cả `special_tokens_map.json` chưa kiểm chứng, đều khiến trình nạp từ chối dùng vectơ lưu sẵn. Trình nạp chạy ngoại tuyến. Tệp xác minh do người vận hành quản lý và ghi kết quả kỹ thuật cục bộ.

Tên mô hình và định danh bộ sưu tập phụ thuộc vào mã băm của **mô hình, bộ tách từ và cấu hình**. Hai vùng `books` và `knowledge` đều có bộ sưu tập riêng cho mô hình thử nghiệm. Bộ sưu tập của mô hình gốc được giữ đến khi người vận hành dọn. `COMPACT_BOOK_CHUNKS=true` gộp nhan đề, chủ đề và tóm tắt vào đoạn `books_chunks_v2_*`, bỏ vectơ riêng chỉ chứa tác giả. Dấu vân tay tập dữ liệu được lưu trong `meta` của SQLite để tránh quét toàn bộ Qdrant khi khởi động lại. Nếu tệp mô hình thay đổi, cần xác minh bản xuất mới và khởi động lại. Mỗi lô xử lý tối đa 64 đoạn văn bản hoặc điểm vectơ. Khi có lỗi, các điểm cũ được giữ và các lô đã xong có thể tái sử dụng. Chỉ xóa đoạn cũ sau khi toàn bộ cập nhật thành công.

## Dựng lại chỉ mục và xem trạng thái

Dừng API trước khi dựng lại bộ sưu tập Qdrant cục bộ. Chạy từ `backend/`.

```powershell
# Dựng lại bộ sưu tập tri thức và sách, rồi dọn bộ sưu tập cũ.
./.venv/Scripts/python.exe -m app.cli index --namespace all --prune-legacy

# Xem trạng thái chỉ đọc khi API đang chạy. Lệnh không khóa Qdrant cục bộ hoặc ghi SQLite.
./.venv/Scripts/python.exe -m app.cli model-status
```

`model-status` in JSON với thông tin mô hình nhúng đang dùng (`model`, `local_export`, `quantization`, `model_file`, `compact_book_chunks`), số điểm trong mỗi bộ sưu tập Qdrant, phiên bản `user_version` của SQLite, số dòng `books`, `book_marc`, `books_fts` và `knowledge` cùng trạng thái `llm_service.check_model()`.

## Kết quả xuất INT8 ngày 26/11/2026

`training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json` ghi bản ONNX lượng tử hóa động QUInt8 của mô hình tinh chỉnh trên toàn bộ danh mục. `model_quantized.onnx` có 112,83 MB so với 448,45 MB của FP32, giảm 74,84%. Trên 50 truy vấn thư viện tiếng Việt và tiếng Anh, ONNX Runtime và FastEmbed cho `mean_cosine = 0.991553`, `min_cosine = 0.967905` và `top5_overlap = 0.936`. Trên 459 truy vấn toàn danh mục, Hit@5 lần lượt là 0.6492 với INT8, 0.6645 với FP32 và 0.2571 với mô hình gốc. Thời gian trung bình mỗi truy vấn CPU là 6,00 ms với INT8 và 8,31 ms với FP32. [Báo cáo nâng cấp ngày 26/11/2026](validation/2026-11-26-production-upgrade-summary.json)

## Tái hiện trên Windows

Tạo thư mục thử mới. Lệnh tạo bản chụp mở cơ sở dữ liệu nguồn ở chế độ chỉ đọc. Nó sao chép sách và nội dung tri thức đã công bố, lịch phục vụ công khai, và MARC còn khớp nguồn của sách đã công bố. Lệnh giữ ID gốc và dấu mốc dữ liệu khởi tạo, chỉ sao chép dữ liệu công khai và từ chối thư mục đích đã tồn tại. Dùng bản chụp công khai cho môi trường trình diễn.

```powershell
$ErrorActionPreference = 'Stop'
backend/.venv/Scripts/python.exe scripts/prepare_candidate.py --source backend/runtime/library.sqlite3 --output backend/runtime/trial-01
if ($LASTEXITCODE -ne 0) { throw 'Tạo bản chụp công khai thất bại.' }
$trialData = (Resolve-Path backend/runtime/trial-01).Path
$trialExport = (Resolve-Path training/runtime/uth-minilm-2026-10-31/onnx-parity.json).Path
$oldData = $env:DATA_DIR
$oldExport = $env:EMBEDDING_EXPORT
$oldOrigins = $env:ALLOWED_ORIGINS
$oldCrawl = $env:CRAWL_INTERVAL_HOURS
try {
    $env:DATA_DIR = $trialData
    $env:EMBEDDING_EXPORT = $trialExport
    $env:ALLOWED_ORIGINS = 'http://localhost:8001,http://127.0.0.1:8001'
    $env:CRAWL_INTERVAL_HOURS = '0'
    Push-Location backend
    try {
        ./.venv/Scripts/python.exe -m app.cli index --namespace books
        if ($LASTEXITCODE -ne 0) { throw 'Dựng chỉ mục sách thất bại.' }
        ./.venv/Scripts/python.exe -m app.cli index
        if ($LASTEXITCODE -ne 0) { throw 'Dựng chỉ mục tri thức thất bại.' }
    } finally { Pop-Location }
    backend/.venv/Scripts/python.exe scripts/evaluate_vector_index.py --data-dir $trialData --dataset training/runtime/dataset-2026-10-31 --output tmp/trial-vector.json
    if ($LASTEXITCODE -ne 0) { throw 'Đánh giá chỉ mục vectơ thất bại.' }
    Push-Location backend
    try {
        ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --workers 1 --no-proxy-headers --no-access-log
    } finally { Pop-Location }
} finally {
    $env:DATA_DIR = $oldData
    $env:EMBEDDING_EXPORT = $oldExport
    $env:ALLOWED_ORIGINS = $oldOrigins
    $env:CRAWL_INTERVAL_HOURS = $oldCrawl
}
```

Dựng chỉ mục bằng CPU dùng được trên nhiều máy nhưng có thể mất thời gian. Dừng API đang giữ chỉ mục Qdrant cục bộ trước khi mở chỉ mục từ dòng lệnh. Khởi động Ollama riêng rồi chạy `app.cli ai-check`. Sau đó chạy `scripts/evaluate.py --base-url http://localhost:8001` với các bộ ca có sẵn để xác minh hội thoại và lượt sinh thực tế. Trên Linux, dùng đường dẫn `bin/python` tương ứng trong môi trường ảo.

## Kết quả thử nghiệm ngày 31/10/2026

Môi trường riêng có 5.569 biểu ghi sách công khai và 27 mục tri thức, tạo 18.441 đoạn sách và 126 đoạn tri thức. GPU cục bộ mã hóa 13.684 đoạn văn bản duy nhất ở FP32 trong 23,27 giây, với mức cấp phát bộ nhớ cao nhất 516.385.792 byte. Mẫu 32 vectơ lệch tối đa 1,44e-7 so với FastEmbed trên CPU. Chuẩn bị Qdrant mất 161,01 giây. Phần phục vụ truy vấn nạp FastEmbed thật trên CPU. Quy trình dòng lệnh bằng CPU ở trên chạy trong môi trường backend mà không cần PyTorch.

Phép so sánh dùng cùng 354 truy vấn tổng hợp đã chốt, cùng 5.569 biểu ghi, ngưỡng 384 byte, tối đa sáu đoạn kết quả và ngưỡng điểm 0,45.

| Chỉ số | Mô hình gốc | Mô hình thử nghiệm |
|---|---:|---:|
| Hit@1 | 0.432203 | 0.576271 |
| Hit@5 | 0.485876 | 0.661017 |
| MRR@5 | 0.456309 | 0.610829 |
| nDCG@5 | 0.463898 | 0.623509 |

Có 81 truy vấn tăng nDCG, 7 giảm và 266 giữ nguyên. Phép đo giữ cả truy vấn vượt ngân sách. Hệ thống tra cứu không nhận câu trả lời chuẩn, dữ liệu huấn luyện mới hay điều chỉnh tham số trong phép thử. Các số liệu ở đây đo truy xuất theo đoạn. Độ phù hợp cần thêm đánh giá của cán bộ thư viện. Độ trễ trung bình trong một lần chạy là 244,85 và 222,59 ms, gồm thời gian nạp mô hình khi cần. Để đánh giá tải đồng thời, cần phép thử riêng.

Cả mô hình gốc và mô hình thử đều vượt qua 80 ca hỏi đáp trực tiếp khi Ollama hoạt động. Ở lần đầu, kiểm tra ngữ nghĩa dùng câu trả lời dự phòng có nguồn vì Ollama đang tắt. Nhóm khởi động Ollama rồi chạy lại đầy đủ với các điều kiện kiểm tra cũ. Tài khoản quản trị tạm đã kiểm tra phân trang 20 dòng, trang 2, đặt lại trang về 1/1 sau khi lọc và liên kết nguồn. Nhóm xóa tài khoản và phiên tạm sau khi thử.

## Điều kiện đưa vào phục vụ

Báo cáo lưu mã băm danh mục và bộ câu hỏi, bảng chỉ số của hai mô hình, nguồn truy xuất, kết quả dựng và kiểm tra tương đương, cùng việc dọn dữ liệu thử. Người đánh giá nên gắn nhãn độ phù hợp độc lập và giữ nguyên bộ câu hỏi này khi huấn luyện hoặc điều chỉnh mô hình. [Bằng chứng tích hợp và bảy truy vấn cần rà soát](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-10-31-candidate-integration.json)

Trước khi thay mô hình đang phục vụ, cần thử với cán bộ và bạn đọc, rà bảy ca giảm điểm, đo bộ nhớ và tải đồng thời trên máy đích, rồi kiểm tra triển khai. Ở thời điểm thử, máy Windows này chưa truy cập được Docker Engine Linux. Dữ liệu tồn kho sách in, giao dịch gia hạn thật và chính sách hiện hành vẫn cần nguồn được thư viện chấp thuận.
