# Chạy Trợ lý Thư viện UTH

Cài Git, Python 3.11, Node.js 22, npm và PostgreSQL 16 (hoặc Docker để chạy PostgreSQL). Chạy các lệnh dưới đây từ thư mục gốc của bản clone, trừ khi lệnh chuyển thư mục. Không nạp địa chỉ hoặc dữ liệu của máy chủ thật khi làm theo hướng dẫn này.

```sh
git clone https://github.com/LeSiTrung/Group4-HKDN.git
cd Group4-HKDN
```

## Cơ sở dữ liệu

Ứng dụng chỉ dùng PostgreSQL 16. Cách nhanh nhất là chạy bằng Docker, chỉ mở cho máy này:

```sh
docker run -d --name uth-library-db -e POSTGRES_PASSWORD=uthlocal -p 127.0.0.1:5432:5432 -v uth-library-db:/var/lib/postgresql/data postgres:16-alpine
```

Sau khi tạo `backend/.env` ở bước dưới, đặt dòng sau trong tệp đó. Nếu dùng PostgreSQL cài sẵn, thay bằng địa chỉ tương ứng.

```sh
UTH_POSTGRES_URL=postgresql://postgres:uthlocal@127.0.0.1:5432/postgres
```

Lệnh `python -m app.cli init-db` tạo schema `uth_library`, nạp FAQ và sách mẫu, hoặc nâng cấp schema có sẵn. Chạy lại không làm mất dữ liệu. `run.ps1` tự gọi lệnh này trước khi mở ứng dụng.

## Windows

Mở PowerShell tại thư mục dự án.

```powershell
py -3.11 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }

Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location

$env:LLM_PROVIDER = 'none'
$env:ENABLE_VECTORS = 'false'
./run.ps1 -Check
./run.ps1
```

Nếu `py -3.11` không tìm thấy Python và bạn dùng uv, thay hai lệnh đầu bằng
`uv venv --python 3.11 backend/.venv` và
`uv pip install --python backend/.venv/Scripts/python.exe -r backend/requirements-dev.txt`.
Nếu cổng 8000 đang được dùng, dừng bản chạy cũ trước khi mở bản mới.

## Linux

```bash
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
test -f backend/.env || cp backend/.env.example backend/.env

(cd frontend && npm ci && npm run build)
(cd backend && .venv/bin/python -m app.cli init-db)
(cd backend && LLM_PROVIDER=none ENABLE_VECTORS=false .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log)
```

Mở [ứng dụng](http://127.0.0.1:8000) và [trạng thái sẵn sàng](http://127.0.0.1:8000/ready). Swagger (`/docs`) và `/openapi.json` chỉ bật khi tạo app ở chế độ kiểm thử, không có trong bản chạy thông thường. Xem [ma trận API](test-cases.md) để tra hợp đồng. Thử hỏi “Làm thế nào để tra cứu sách tại thư viện?” hoặc tìm “10 năm Olympic cơ học” trong danh mục. Bạn có thể đăng ký tài khoản bạn đọc trên giao diện. Dừng dịch vụ bằng Ctrl+C.

## Docker cục bộ

Cần Docker Engine hoặc Docker Desktop đã khởi động. Trong `backend/.env`, để trống `UTH_POSTGRES_URL` và đặt `POSTGRES_PASSWORD` (chỉ dùng chữ và số). Lệnh sau chạy PostgreSQL, tạo schema cùng dữ liệu mẫu, rồi mở ứng dụng và Ollama trên HTTP cục bộ, không cần tên miền hay cổng 80/443:

```sh
SITE_DOMAIN=localhost docker compose -f compose.yaml -f compose.local.yaml --env-file backend/.env up -d --build
```

Dữ liệu nằm trong volume `postgres_data`. Ứng dụng phục vụ tại `http://127.0.0.1:8000` (hoặc đặt `LOCAL_PORT` nếu cổng 8000 bận) và tự dự phòng về FAQ/tra cứu danh mục khi Ollama chưa tải xong mô hình.

Dừng ứng dụng trực tiếp trên máy trước khi chạy Docker trên cùng cổng. Xem [vận hành](operations.md) để cấu hình Compose, tên miền và HTTPS.

## Cập nhật dữ liệu và bật AI

**FAQ công khai.** Để bổ sung các gói đã rà soát trong Git, dừng API và chạy các lệnh PowerShell bên dưới. Chạy lại sẽ bỏ qua các mục đã nhập. Trên Linux dùng `.venv/bin/python`.

```powershell
Push-Location backend
./.venv/Scripts/python.exe -m app.cli import-knowledge ../data/faq/public-library-2026-10-31.json
./.venv/Scripts/python.exe -m app.cli import-knowledge ../data/faq/public-library-2026-11-01.json
./.venv/Scripts/python.exe -m app.cli import-knowledge ../data/faq/public-library-2026-11-12.json
Pop-Location
```

**Danh mục đầy đủ.** Xin nhóm cấp bộ JSONL, manifest và thư mục `records/` đã xác minh để [nhập OPAC và MARC](opac-import.md). Không chia sẻ bản sao lưu có tài khoản hoặc lịch sử của bạn đọc.

**Ollama và Qdrant.** Cài Ollama, khởi động bằng `ollama serve` nếu dịch vụ chưa chạy và tải mô hình bằng `ollama pull qwen3:1.7b`. Đặt `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:1.7b` và `ENABLE_VECTORS=true` trong `backend/.env`. Khởi động từ cửa sổ dòng lệnh mới để các biến dành cho chế độ FAQ ở trên không ghi đè tệp cấu hình. API xây chỉ mục ở nền. Lần đầu cần tải mô hình embedding. Xem `capabilities.vectors.namespaces` trong [trạng thái dịch vụ](http://127.0.0.1:8000/health) để biết khi nào nạp xong. Với Qdrant cục bộ, dùng một tiến trình máy chủ ứng dụng cho mỗi `DATA_DIR`.

**Tài khoản quản trị.** Từ thư mục `backend`, chạy lệnh dưới đây, thay email bằng email của bạn và nhập mật khẩu ít nhất 12 ký tự khi được hỏi.

```powershell
./.venv/Scripts/python.exe -m app.cli create-admin --email admin@example.org --name "Quản trị viên"
```

**Mượn trả tài liệu tích hợp.** Luồng mượn trả tài liệu giấy được bật mặc định (`ENABLE_CIRCULATION=true`). Sau khi đăng nhập, bạn đọc có thể đăng ký, hủy hoặc gia hạn sách giấy từ `#catalog`, `#loans` hoặc nhờ chatbot mượn giúp trong `#chat`; tài liệu số hiển thị nút **Đọc trực tuyến**. Thủ thư hoặc quản trị viên tìm theo mã phiếu, xác nhận giao và nhận lại sách, thu hoặc miễn phí trễ hạn và chỉnh số bản kho tại `#admin/circulation`. Muốn thử toàn bộ vòng đời bằng một tài khoản, đặt `CIRCULATION_SELF_SERVICE=true`. Mức phí đặt bằng `CIRCULATION_LATE_FEE_PER_DAY` (đồng mỗi cuốn mỗi ngày, `0` để tắt). Quản trị viên xem độ trễ và xử lý câu hỏi chưa trả lời được tại `#admin/status` và `#admin/gaps`. Nếu cần thử riêng chế độ cũ tách biệt khỏi danh mục, đặt `ENABLE_DEMO_RESERVATIONS=true` với một cơ sở dữ liệu riêng.

## Bộ trình diễn có sẵn dữ liệu

`./scripts/defense.ps1 -Build -Demo` mở bản riêng tại `http://127.0.0.1:18091` với năm tài khoản mẫu, phiếu mượn, phí trễ hạn và lịch sử trò chuyện. Lệnh cần Docker Desktop: dữ liệu nằm trong container PostgreSQL riêng `uth-demo-db`, chỉ mở cho máy này. Có thể trỏ `UTH_DEMO_PG` tới một PostgreSQL 16 khác. Mật khẩu và mã phiếu nằm trong `output/bao-ve/tai-khoan-demo.txt` (không đưa vào Git). `./scripts/defense.ps1 -Reset` đưa các tài khoản này về trạng thái đầu và giữ nguyên dữ liệu khác. `node scripts/record_demo.mjs --ffmpeg <đường dẫn ffmpeg>` quay lại video trình diễn từ bản này.

Trên máy chủ, `python scripts/demo_data.py --public` tạo ba tài khoản bạn đọc trong danh sách `ACCOUNTS`, còn `--public --remove` xóa chúng cùng mọi dữ liệu đi kèm. Khi thống kê người dùng thật, bỏ các tài khoản trong danh sách này.

## Phát triển và kiểm thử

API chính chạy cổng 8000. Để có chế độ tự tải lại cho React, chạy `npm run dev` từ `frontend` và mở [Vite](http://localhost:5173). Vite chuyển yêu cầu API đến backend.

Kiểm thử và các lệnh đánh giá cần một PostgreSQL 16 dùng tạm. Mỗi bài kiểm thử tạo cơ sở dữ liệu riêng rồi xóa. Không trỏ `UTH_TEST_PG` tới máy chủ có dữ liệu thật.

```powershell
docker run -d --rm --name uth-test-db -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data postgres:16-alpine postgres -c fsync=off -c max_connections=300
$env:UTH_TEST_PG = 'postgresql://postgres:test@127.0.0.1:55432/postgres'
backend/.venv/Scripts/python.exe -m ruff check backend tests scripts
backend/.venv/Scripts/python.exe -m pytest -q -n 4 --dist loadfile
backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-scorecard.json
backend/.venv/Scripts/python.exe scripts/check_contributions.py
Push-Location frontend
npm.cmd test
npm.cmd run build
Pop-Location
```

`backend/.env`, cơ sở dữ liệu, chỉ mục Qdrant, mô hình và sao lưu thuộc máy chạy. Giữ các tệp này ngoài Git. Xem [quy ước commit](../CONTRIBUTING.md), [kiến trúc hệ thống](architecture.md) và [kết quả kiểm thử](validation.md).
