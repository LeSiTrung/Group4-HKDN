# Trợ lý Thư viện UTH

Ứng dụng hỏi đáp dịch vụ thư viện có dẫn nguồn, tra cứu danh mục tài liệu (OPAC, MARC và DSpace), mượn trả tài liệu giấy tích hợp và theo dõi chất lượng câu trả lời cho Trung tâm Thông tin – Thư viện (LIC), Trường Đại học Giao thông Vận tải TP.HCM (UTH).

Hệ thống ưu tiên câu trả lời có căn cứ từ dữ liệu đã rà soát, tách biệt tài liệu giấy (cho phép đăng ký, nhận, gia hạn, trả) với tài liệu số (dẫn trực tiếp đến trang đọc trực tuyến), và tự dự phòng an toàn khi Ollama hoặc Qdrant chưa sẵn sàng.

**Dành cho buổi bảo vệ** · [Phương pháp, giới hạn và kịch bản trình diễn](docs/thesis/thu-nghiem-truy-xuat.md) · [Kết quả so sánh FAQ](docs/validation/faq-2026-12-15/summary.md)

**Bàn giao HKDN** · [Ma trận nghiệm thu](docs/validation/hkdn-release.md) · [Diễn tập vận hành và khôi phục](docs/validation/hkdn-operations.md)

**Chạy trên laptop Windows** · Mở [demo-uth.cmd](demo-uth.cmd) rồi vào http://127.0.0.1:18091. Xem [hướng dẫn chọn máy chủ, cấu hình Tunnel và chuyển lại Instabox](deploy/cloudflare/README.md#dùng-laptop-khi-bảo-vệ). Hai bản demo dùng dữ liệu riêng.

## Tính năng chính

- **Hỏi nhiều ý trong cùng một tin nhắn**. Ví dụ “Quên mật khẩu OPAC thì làm sao? Tìm tài liệu số và tải ebook thế nào?” Trợ lý tra riêng từng ý, trình bày theo thứ tự câu hỏi và đặt liên kết nguồn dưới từng phần. Để dễ nhận diện, hãy dùng dấu hỏi giữa các ý. Tính năng ghép tối đa ba hướng dẫn khi các mục khớp rõ ràng. Nếu một ý khớp chính xác với quy định hoặc mức phí đang chờ xác nhận, trợ lý nhắc hỏi thủ thư và không trích số liệu chưa duyệt.
- **Hỏi đáp dịch vụ thư viện có dẫn nguồn**: trả lời theo kho tri thức đã duyệt và lịch phục vụ 3 cơ sở (ưu tiên ngoại lệ theo ngày), giữ ngữ cảnh hội thoại nhiều lượt và không bịa chính sách hay giao dịch.
- **Tra cứu danh mục đa nguồn (OPAC, MARC, DSpace)**: tìm theo từ khóa và so khớp gần đúng (PostgreSQL FTS và pg_trgm ở chế độ trực tiếp; SQLite FTS5 ở chế độ local/demo), hoặc tìm ngữ nghĩa (FastEmbed + Qdrant), hiển thị tóm tắt đã làm sạch và trích dẫn URL biểu ghi nguồn.
- **Mượn trả tài liệu giấy tích hợp**: bạn đọc đăng nhập có thể đăng ký, gia hạn hoặc hủy phiếu mượn sách giấy trên giao diện `#loans`, thẻ tài liệu hoặc nhờ chatbot hỗ trợ; thủ thư giao và nhận lại sách theo mã phiếu, ghi nhận phí trễ hạn. Phiếu chưa nhận sau 3 ngày tự hủy để trả lại bản sách. Website tính số bản còn từ kho và phiếu mượn của chính ứng dụng. Hạn mức mặc định được ghi nhãn riêng. Tài liệu số luôn hiển thị nút **Đọc trực tuyến**.
- **Giọng đọc tiếng Việt ngoại tuyến**: ưu tiên giọng hệ thống của trình duyệt và dự phòng bằng Piper TTS (`vi_VN-vais1000-medium`) đóng gói sẵn trong Docker.
- **Quản trị và giám sát không lộ PII**: bảng tổng quan p50/p95 độ trễ, xu hướng 7 ngày, hàng đợi **Khoảng trống tri thức** (`#admin/gaps`) có vòng đời xử lý (`resolved`/`dismissed`), duyệt kho tri thức, danh mục, lịch phục vụ, phản hồi và quản lý mượn trả (`#admin/circulation`).

## Góc học tập và hỗ trợ thủ thư

- **Góc học tập** tại `#study` có tủ sách theo tài khoản, ghi chú, chủ đề theo dõi và xuất nhiều trích dẫn. Dùng Ctrl + K hoặc Cmd + K để tra cứu nhanh. Thử hỏi “Lộ trình học Python 8 tuần” hoặc “Tìm tài liệu cho đồ án học máy”.
- **Đọc tệp riêng** xử lý một hoặc hai tệp PDF có lớp chữ, DOCX, PPTX, TXT hoặc MD trong bộ nhớ trình duyệt. Bấm Xóa tài liệu hoặc rời Góc học tập để bỏ tệp. Tìm đoạn và tạo thẻ ôn tập dựa vào văn bản trích xuất, có thể bỏ sót bảng và hình.
- **Công việc & đối chiếu** giúp thủ thư giao việc, ghi kết luận và xem các câu hỏi đang công bố có cùng nội dung sau chuẩn hóa nhưng khác câu trả lời. Đây là gợi ý để người phụ trách xem xét. Công việc đã đóng không tự thay đổi tri thức.
- **Nhập từ tệp** hỗ trợ ánh xạ cột theo dạng `Nhan đề riêng=title`, sửa nhiều dòng, xuất các dòng lỗi thành XLSX để chỉnh rồi nhập lại. Với Ollama, thủ thư có thể đề xuất câu hỏi từ tối đa 4.000 ký tự đầu của câu trả lời. Mục được chuyển về nháp, giữ nguyên nội dung nguồn.

## Bắt đầu nhanh

Yêu cầu: **Git**, **Python 3.11**, **Node.js 22** và **npm**. Xem chi tiết cho Linux, Docker Compose, nạp dữ liệu OPAC/DSpace và bật Ollama tại [Hướng dẫn cài đặt](docs/getting-started.md). Các bước dưới đây dành cho bản local có dữ liệu mẫu. Dùng cấu hình và dữ liệu riêng; không chạy từ shell đã nạp kết nối production.

```powershell
# 1. Cài đặt môi trường backend và dựng frontend (Windows PowerShell)
py -3.11 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }

Push-Location frontend; npm.cmd ci; npm.cmd run build; Pop-Location

# 2. Chạy nhanh ở chế độ FAQ + tra cứu mẫu (chưa cần Ollama/Qdrant)
$env:LLM_PROVIDER = 'none'
$env:ENABLE_VECTORS = 'false'
./run.ps1 -Check
./run.ps1
```

Mở ứng dụng tại `http://127.0.0.1:8000`, kiểm tra sức khỏe tại `/health` và trạng thái sẵn sàng tại `/ready`. Swagger (`/docs`) và OpenAPI (`/openapi.json`) chỉ bật trong chế độ kiểm thử, không bật khi chạy bằng `run.ps1` hoặc trên production. Xem [ma trận API](docs/test-cases.md) để tra hợp đồng.

## Lệnh thường dùng

| Tác vụ | Lệnh (chạy từ thư mục gốc) |
| --- | --- |
| Kiểm tra môi trường & chạy ứng dụng (Windows) | `./run.ps1 -Check` · `./run.ps1` |
| Chạy Docker Compose cục bộ (`app` + `ollama`) | `SITE_DOMAIN=localhost docker compose -f compose.yaml -f compose.local.yaml --env-file backend/.env up -d --build` |
| Chạy kiểm thử backend | `backend/.venv/Scripts/python.exe -m pytest -q` |
| Đo xếp hạng FAQ trên 20 câu phát triển (Top 1, Recall@5, MRR) và kiểm tra nguồn qua API chat cục bộ | `backend/.venv/Scripts/python.exe scripts/evaluate_retrieval.py --chat` |
| Kiểm tra nội dung, thứ tự và nguồn cho từng ý trong câu hỏi ghép | `backend/.venv/Scripts/python.exe -m pytest -q tests/test_multi_source_faq.py` |
| Đo tỷ lệ lỗi ký tự OCR trên PDF tiếng Việt tự tạo | `backend/.venv/Scripts/python.exe scripts/evaluate_ocr.py` |
| Chạy kiểm thử & dựng frontend | `Push-Location frontend; npm.cmd test; npm.cmd run build; Pop-Location` |
| Đánh giá hội thoại ngoại tuyến (49 ca) | `backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json` |
| Chấm bảng điểm chất lượng RAG (92 ca FAQ công khai) | `backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-scorecard.json` |
| Kiểm tra quy ước commit và tệp theo dõi | `backend/.venv/Scripts/python.exe scripts/check_contributions.py` |
| Kiểm tra trạng thái mô hình & chỉ mục (từ `backend/`) | `./.venv/Scripts/python.exe -m app.cli model-status` |

### Kiểm tra OCR khi nhập PDF

Docker cài Tesseract cùng dữ liệu `vie` và `eng` theo mặc định. Nếu chạy trực tiếp, cài Tesseract và kiểm tra `tesseract --list-langs`. Trên Windows có thể đặt `TESSERACT_CMD` trong môi trường chạy ứng dụng nếu tệp thực thi nằm ngoài PATH. Khởi động lại ứng dụng sau khi bổ sung ngôn ngữ.

Trong **Nhập từ tệp**, bật OCR và kiểm tra nhãn `Tesseract (vie+eng)`. Hệ thống thử OCR trên trang không có chữ và trang có ảnh lớn nhưng chỉ trích xuất được ít chữ, chẳng hạn số trang. Mặc định mỗi tệp được xử lý tối đa 20 trang quét. Nếu OCR không lấy thêm được từ nào trên trang có lớp chữ thưa, hệ thống giữ phần chữ gốc. Hãy đối chiếu ngày tháng và số liệu với bản gốc trước khi xuất bản.

Kịch bản `scripts/evaluate_ocr.py` dùng phông DejaVu Sans hoặc Arial. Tỷ lệ lỗi ký tự (CER) là số lần thêm, xóa hoặc thay ký tự chia cho số ký tự văn bản gốc sau khi chuẩn hóa khoảng trắng. Mẫu tự tạo giúp phát hiện thay đổi chất lượng giữa các lần chạy. Cần thử thêm bản quét thực tế của thư viện để đánh giá khi triển khai.

### Quy trình nhập và kiểm duyệt

1. Mở **Kho tri thức** hoặc **Danh mục tài liệu**, chọn **Nhập từ tệp**. Mỗi lô tối đa 10 tệp, tổng cộng 10 MiB và 200 mục. Khi phân tích trực tiếp, giữ hộp thoại mở. Với **Phân tích nền**, chờ máy chủ nhận lô rồi có thể đóng trình duyệt. Đăng nhập lại bằng cùng tài khoản, vào đúng mục nhập và chọn **Mở kết quả**. Máy chủ chỉ ghi dữ liệu vào kho khi bạn xác nhận lưu.

   Hàng đợi xử lý đồng thời hai lô, giữ tối đa 5 lô mỗi tài khoản và 24 lô tổng cộng. Khi dùng SQLite local, máy chủ lưu lô tạm trong `import-previews/` của thư mục dữ liệu. Khi dùng PostgreSQL trực tiếp, máy chủ dùng hàng đợi chia sẻ trong bảng `uth_library.previews`. Bản xem trước có thể chứa nội dung tài liệu; giới hạn quyền đối với thư mục, bảng và bản sao lưu liên quan.

   Nếu backend khởi động lại trong vòng một giờ từ lúc nhận lô, hệ thống đọc lại lô bị gián đoạn từ đầu. Sau khi đọc xong, bản xem trước và PDF đối chiếu có hạn một giờ, kể cả khi khởi động lại. Lúc máy chủ dừng, các bản hết hạn được dọn ở lần khởi động tiếp theo. Hủy tác vụ sẽ xóa bản lưu và dừng xử lý ở lần kiểm tra tiếp theo giữa các tệp hoặc trang OCR. Giao diện tự kết nối lại khi máy chủ hoạt động trở lại.
2. Chọn **Đối chiếu PDF** để xem bản gốc bên cạnh nội dung trích xuất. Nếu trình duyệt không hỗ trợ xem PDF nhúng, dùng liên kết mở tệp gốc. Tesseract dùng dữ liệu `osd` để phát hiện ảnh xoay, tự cân độ tương phản và chỉnh nghiêng nhẹ. Trang quá ít chữ có thể không xác định được hướng.
3. Thủ thư lưu tri thức dưới dạng bản nháp và **Gửi duyệt**. Quản trị viên lọc **Chờ duyệt**, kiểm tra nguồn và chọn **Duyệt và xuất bản** hoặc **Trả lại để sửa** kèm lý do. Mục đang chờ duyệt bị khóa chỉnh sửa. Người gửi không tự duyệt được mục đã gửi. Quản trị viên vẫn có thể xuất bản trực tiếp bản nháp chưa gửi.
4. **Phiên bản** hiển thị nội dung trước các lần sửa. Khôi phục thay thế nội dung hiện tại bằng bản nháp, tạm ngừng xuất bản cho đến khi duyệt lại. Nếu người khác đã sửa mục đang mở, giao diện giữ nội dung bạn đang soạn để đối chiếu. Sao chép phần cần giữ rồi mở lại bản mới nhất trước khi lưu. **Tìm câu hỏi trùng** đối chiếu toàn bộ kho tri thức, hiển thị 50 cặp tương đồng nhất đạt ngưỡng. Khi mô hình chưa nạp, hệ thống so khớp từ và ký tự. Cán bộ tự quyết định cách xử lý.
5. **Lịch sử nhập liệu** cho phép quản trị viên hoàn tác lô nhập từ giao diện. Thủ thư chỉ thấy lô của mình. Hệ thống kiểm tra cả lô trong một giao dịch và từ chối hoàn tác nếu dữ liệu đã thay đổi hoặc có liên kết như tồn kho, mượn trả, kiểm duyệt. Lịch sử và phiên bản chỉ ghi nhận thao tác từ khi cập nhật ứng dụng.

SQLite local tạo hoặc nâng lược đồ khi khởi động. PostgreSQL trực tiếp yêu cầu schema `uth_library` ở revision Alembic `0009_holds_and_password_reset`; ứng dụng kiểm tra revision khi khởi động, không tự chạy migration. [Sao lưu và khôi phục](docs/operations.md) trước khi cập nhật. Để dùng OCR trên máy chủ Linux cần có `tesseract-ocr-osd`, `tesseract-ocr-vie`, `tesseract-ocr-eng` và các gói Python trong `backend/requirements.txt`. Với Docker, dựng lại ảnh ứng dụng để nhận các gói mới.

Bạn đọc đăng nhập sẽ thấy số sách sắp đến hạn trong ba ngày tới trên thanh điều hướng và danh sách cụ thể tại **Sách đang mượn** khi dùng phân hệ mượn trả nội bộ. Thông báo chỉ xuất hiện trong ứng dụng. Trang **Tổng quan** so sánh tỷ lệ tự giải quyết của hai khoảng bảy ngày theo UTC, bao gồm ngày hiện tại.

## Kiến trúc tổng quan

```mermaid
flowchart LR
    U[Trình duyệt / React SPA] -->|HTTP/JSON + Cookie phiên| API[FastAPI — 1 tiến trình Uvicorn]
    C[Messenger / Zalo OA] -->|Webhook đã ký HMAC/SHA256| API
    API -->|Production trực tiếp| PG[(PostgreSQL · uth_library)]
    API -->|Local/demo mặc định| SQLITE[(SQLite WAL + FTS5)]
    API --> V[(Qdrant + FastEmbed ONNX)]
    API --> LLM[Ollama — qwen3:1.7b]
    API --> TTS[Piper TTS — tiếng Việt]
    API -.->|Đọc công khai có giới hạn| LIC[LIC / DSpace UTH]
```

Xem phân tích luồng dữ liệu, ranh giới bảo mật và các quyết định kiến trúc tại [Kiến trúc hệ thống](docs/architecture.md) và [Các quyết định kiến trúc (ADR)](docs/decisions/README.md). Xem [migration PostgreSQL](backend/app/database/migrations/) hoặc [lược đồ SQLite](backend/app/database/connection.py).

## Bản đồ tài liệu

Toàn bộ tài liệu được tổ chức theo khung Diátaxis tại [Trung tâm tài liệu](docs/README.md):

- **Bắt đầu nhanh**: [Cài đặt và chạy dự án](docs/getting-started.md)
- **Hướng dẫn tác vụ**: [Vận hành, triển khai và sao lưu](docs/operations.md) · [Nhập OPAC và MARC](docs/opac-import.md) · [Nhập DSpace và lịch làm mới](docs/dspace-import.md) · [Thu thập LIC](docs/lic-collection.md) · [Thu thập OPAC](docs/opac-collection.md)
- **Kiến trúc & giải thích**: [Kiến trúc hệ thống](docs/architecture.md) · [Quy trình LLM / RAG](docs/rag-pipeline.md) · [Quyết định kiến trúc (ADR)](docs/decisions/README.md)
- **Tài liệu tham chiếu & kiểm chứng**: [Tích hợp hệ thống ngoài](docs/integrations.md) · [Điều kiện nghiệm thu LIC](docs/requirements.md) · [Ma trận ca kiểm thử](docs/test-cases.md) · [Tổng hợp kiểm thử](docs/validation.md) · [Đánh giá hiệu năng & chất lượng](docs/performance-quality-validation.md) · [Hướng dẫn kiểm thử kỹ thuật](tests/README.md) · [Quy ước đóng góp](CONTRIBUTING.md)
