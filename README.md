# Trợ lý Thư viện UTH

Ứng dụng hỏi đáp dịch vụ thư viện có dẫn nguồn, tra cứu danh mục tài liệu (OPAC, MARC và DSpace), mượn trả tài liệu giấy tích hợp và theo dõi chất lượng câu trả lời cho Trung tâm Thông tin – Thư viện (LIC), Trường Đại học Giao thông Vận tải TP.HCM (UTH).

Hệ thống ưu tiên câu trả lời có căn cứ từ dữ liệu đã rà soát, tách biệt tài liệu giấy (cho phép đăng ký, nhận, gia hạn, trả) với tài liệu số (dẫn trực tiếp đến trang đọc trực tuyến), và tự dự phòng an toàn khi Ollama hoặc Qdrant chưa sẵn sàng.

## Tính năng chính

- **Hỏi đáp dịch vụ thư viện có dẫn nguồn**: trả lời theo kho tri thức đã duyệt và lịch phục vụ 3 cơ sở (ưu tiên ngoại lệ theo ngày), giữ ngữ cảnh hội thoại nhiều lượt và không bịa chính sách hay giao dịch.
- **Tra cứu danh mục đa nguồn (OPAC, MARC, DSpace)**: tìm theo từ khóa (SQLite FTS5), so khớp gần đúng và tìm ngữ nghĩa (FastEmbed + Qdrant), hiển thị tóm tắt đã làm sạch và trích dẫn URL biểu ghi nguồn.
- **Mượn trả tài liệu giấy tích hợp**: bạn đọc đăng nhập có thể đăng ký, nhận, gia hạn, hủy hoặc trả sách giấy ngay trên giao diện `#loans`, thẻ tài liệu hoặc nhờ chatbot hỗ trợ; đồng bộ số bản rỗi từ OPAC cho tới lần mượn hoặc chỉnh kho đầu tiên tại ứng dụng. Tài liệu số luôn hiển thị nút **Đọc trực tuyến**.
- **Giọng đọc tiếng Việt ngoại tuyến**: ưu tiên giọng hệ thống của trình duyệt và dự phòng bằng Piper TTS (`vi_VN-vais1000-medium`) đóng gói sẵn trong Docker.
- **Quản trị và giám sát không lộ PII**: bảng tổng quan p50/p95 độ trễ, xu hướng 7 ngày, hàng đợi **Khoảng trống tri thức** (`#admin/gaps`) có vòng đời xử lý (`resolved`/`dismissed`), duyệt kho tri thức, danh mục, lịch phục vụ, phản hồi và quản lý mượn trả (`#admin/circulation`).

## Bắt đầu nhanh

Yêu cầu: **Git**, **Python 3.11**, **Node.js 22** và **npm**. Xem chi tiết cho Linux, Docker Compose, nạp dữ liệu OPAC/DSpace và bật Ollama tại [Hướng dẫn cài đặt](docs/getting-started.md).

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

Mở ứng dụng tại `http://127.0.0.1:8000`, kiểm tra sức khỏe tại `/health`, trạng thái sẵn sàng tại `/ready` và đặc tả OpenAPI tại `/docs`.

## Lệnh thường dùng

| Tác vụ | Lệnh (chạy từ thư mục gốc) |
| --- | --- |
| Kiểm tra môi trường & chạy ứng dụng (Windows) | `./run.ps1 -Check` · `./run.ps1` |
| Chạy Docker Compose cục bộ (`app` + `ollama`) | `SITE_DOMAIN=localhost docker compose -f compose.yaml -f compose.local.yaml --env-file backend/.env up -d --build` |
| Chạy kiểm thử backend | `backend/.venv/Scripts/python.exe -m pytest -q` |
| Chạy kiểm thử & dựng frontend | `Push-Location frontend; npm.cmd test; npm.cmd run build; Pop-Location` |
| Đánh giá hội thoại ngoại tuyến (49 ca) | `backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json` |
| Chấm bảng điểm chất lượng RAG (84 ca FAQ công khai) | `backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-scorecard.json` |
| Kiểm tra quy ước commit và tệp theo dõi | `backend/.venv/Scripts/python.exe scripts/check_contributions.py` |
| Kiểm tra trạng thái mô hình & chỉ mục (từ `backend/`) | `./.venv/Scripts/python.exe -m app.cli model-status` |

## Kiến trúc tổng quan

```mermaid
flowchart LR
    U[Trình duyệt / React SPA] -->|HTTP/JSON + Cookie phiên| API[FastAPI — 1 tiến trình Uvicorn]
    C[Messenger / Zalo OA] -->|Webhook đã ký HMAC/SHA256| API
    API --> DB[(SQLite WAL + FTS5)]
    API --> V[(Qdrant + FastEmbed ONNX)]
    API --> LLM[Ollama — qwen3:1.7b]
    API --> TTS[Piper TTS — tiếng Việt]
    API -.->|Đọc công khai có giới hạn| OPAC[OPAC / LIC / DSpace UTH]
```

Xem phân tích luồng dữ liệu, ranh giới bảo mật và các quyết định kiến trúc tại [Kiến trúc hệ thống](docs/architecture.md) và [Các quyết định kiến trúc (ADR)](docs/decisions/README.md). Lược đồ CSDL thực thi nằm tại [connection.py](backend/app/database/connection.py).

## Bản đồ tài liệu

Toàn bộ tài liệu được tổ chức theo khung Diátaxis tại [Trung tâm tài liệu](docs/README.md):

- **Bắt đầu nhanh**: [Cài đặt và chạy dự án](docs/getting-started.md)
- **Hướng dẫn tác vụ**: [Vận hành, triển khai và sao lưu](docs/operations.md) · [Nhập OPAC và MARC](docs/opac-import.md) · [Nhập DSpace và lịch làm mới](docs/dspace-import.md) · [Thu thập LIC](docs/lic-collection.md) · [Thu thập OPAC](docs/opac-collection.md)
- **Kiến trúc & giải thích**: [Kiến trúc hệ thống](docs/architecture.md) · [Quy trình LLM / RAG](docs/rag-pipeline.md) · [Quyết định kiến trúc (ADR)](docs/decisions/README.md)
- **Tài liệu tham chiếu & kiểm chứng**: [Tích hợp hệ thống ngoài](docs/integrations.md) · [Điều kiện nghiệm thu LIC](docs/requirements.md) · [Ma trận ca kiểm thử](docs/test-cases.md) · [Tổng hợp kiểm thử](docs/validation.md) · [Đánh giá hiệu năng & chất lượng](docs/performance-quality-validation.md) · [Hướng dẫn kiểm thử kỹ thuật](tests/README.md) · [Quy ước đóng góp](CONTRIBUTING.md)
