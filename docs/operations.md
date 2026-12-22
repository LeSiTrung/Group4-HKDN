# Vận hành Chatbot thư viện

Lịch chung của ba cơ sở dùng hướng dẫn LIC 2024/11, trang 12. Thứ Hai đến thứ Sáu phục vụ 07:30–18:30, thứ Bảy 08:30–16:30, Chủ nhật và Lễ, Tết nghỉ. Dùng Quản trị → Lịch phục vụ để nhập ngoại lệ có ngày hiệu lực và nguồn. Khi bạn đọc hỏi hôm nay hoặc ngày mai, chatbot ưu tiên ngoại lệ của cơ sở vào ngày đó. [Hướng dẫn LIC, trang 12](https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf#page=12).

Kiểm tra DNS, HTTPS, sức tải và quy trình khôi phục trên máy đích trước khi triển khai. Xem [các kết quả kiểm thử](validation.md) và [cách chuẩn bị nguồn LIC](lic-collection.md).

Quy trình LLM/RAG và cách xem nguồn/kiểm tra mô hình: [rag-pipeline.md](rag-pipeline.md). CLI `ai-check` và `model-status` có thể chạy khi API phục vụ vì chỉ đọc trạng thái và thông tin mô hình mà không khóa Qdrant cục bộ hay ghi cơ sở dữ liệu; CLI `index` cần dừng API cục bộ. Dùng `python -m app.cli index --namespace all --prune-legacy` để dựng lại đồng thời `knowledge` + `books`, lưu dấu vân tay dữ liệu đồng bộ vào SQLite `meta` (bỏ qua quét toàn bộ Qdrant khi khởi động lại) và dọn các bộ sưu tập cũ không còn hoạt động; dùng `python -m app.cli model-status` để kiểm tra JSON trạng thái mô hình nhúng (tên, kiểu lượng tử hóa và chế độ đoạn gọn), số điểm từng bộ sưu tập, `user_version`/số bản ghi SQLite và kết nối LLM. Khi API đang chạy, dùng quản trị để đồng bộ. Không xóa ổ dữ liệu Docker hoặc thư mục dữ liệu lúc chạy khi đổi phiên bản.

Gói nguồn công khai: sao lưu SQLite bằng CLI `backup`, rồi từ thư mục `backend` chạy `python -m app.cli import-knowledge ../data/faq/public-library-2026-10-31.json`. Lệnh kiểm tra toàn bộ gói trước khi ghi. Cặp câu hỏi và URL đã có được bỏ qua để bảo toàn chỉnh sửa hoặc rút công bố. Các mục mới dùng trạng thái trong tệp đã rà soát. API đang chạy sẽ đồng bộ vectơ theo nội dung mới khi truy xuất. Dừng API trước khi chạy lệnh dựng chỉ mục. Các mục `hours_reference` lưu tài liệu lịch cũ để đối chiếu.

Chat chỉ phục vụ thư viện. Cổng trung gian (`RequestGate`) cho phép tin nhắn tại `/api/chat` và `/api/chat/stream` dài tối đa 1 MiB, webhook kênh và `/api/admin/books/import` tối đa 256 KiB, còn các thao tác ghi khác giới hạn 64 KiB. Giữ giới hạn tần suất, xác thực và kiểm tra nguồn yêu cầu. Ngữ cảnh Ollama cấu hình qua `LLM_NUM_CTX` (mặc định `3072` trong mã, `4096` trong `.env.example`, phạm vi `1024–16384`), lời nhắc tối đa 6.144 byte UTF-8 và tối đa hai lượt gọi mô hình đồng thời. Lời nhắc quá lớn không gọi mô hình mà dùng FAQ có nguồn; đầu vào hoặc ngữ cảnh vượt 16.000 ký tự yêu cầu chia phần. Tin nhắn hiện tại trong SQLite không bị cắt; lịch sử đưa vào mô hình là trích đoạn rõ ràng. Không coi khả năng nhập dài là suy luận vô hạn hoặc tăng số người dùng đồng thời đã nghiệm thu.

Tên triển khai hiện tại là `uth-library`, ảnh Docker chọn bằng `LIBRARY_IMAGE`, dữ liệu container nằm tại `/var/lib/library`. Nếu đã triển khai một bản cũ với tên dự án khác, hãy sao lưu và giữ volume cũ trước khi chuyển tên; Compose mặc định đặt tên volume theo project. Dữ liệu Windows vẫn ở `backend/runtime`. Đổi tên cookie phiên yêu cầu đăng nhập lại, không xóa tài khoản/lịch sử.

Một tiến trình Uvicorn + SQLite WAL + Qdrant cục bộ là cấu hình hiện tại. Không thêm `--reload`, `--workers >1`, nhiều bản sao dịch vụ hoặc cùng gắn volume Qdrant vào các API. lệnh dựng chỉ mục chạy khi API đã dừng; khi đang phục vụ, dùng quản trị → tạo lại chỉ mục. Qdrant từ xa có thể cấu hình nhưng chưa biến SQLite, giới hạn tần suất và tác vụ hiện tại thành hệ thống phân tán.

## Cài trên Linux

Cần Python 3.11, Node.js 22/npm và tùy chọn Ollama. Từ kho mã nguồn, dùng tài khoản ứng dụng riêng và quyền đọc `.env` giới hạn:

```bash
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
# Chỉ sao chép lần đầu, giữ cấu hình đang dùng.
cp -n backend/.env.example backend/.env
chmod 600 backend/.env
cd frontend
npm ci
npm run build
cd ../backend
.venv/bin/python -m app.cli create-admin --email admin@example.org --name 'Quản trị viên'
.venv/bin/python -m app.cli index
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
```

Lệnh dựng chỉ mục chủ động tải mô hình nhúng lần đầu. `DATA_DIR` tương đối được neo vào `backend`; nếu phát hiện cơ sở dữ liệu theo đường dẫn làm việc cũ khác vị trí này, ứng dụng dừng để tránh mở nhầm. Đặt đường dẫn tuyệt đối tới cơ sở dữ liệu đang dùng trước khi tiếp tục; không xóa kho cũ để vượt lỗi. Cấu hình trình quản lý dịch vụ giữ thư mục làm việc `backend`, chạy dưới người dùng ứng dụng, khởi động lại khi lỗi và dừng có thời gian để hoàn tất SQLite. Không cài gói Python vào hệ thống/root. Linux trực tiếp trên máy, systemd và GPU cần kiểm tra trên máy đích; không coi kiểm tra Windows là nghiệm thu Linux.

## Cấu hình

`backend/.env.example` liệt kê các biến được mã sử dụng. `.env` được nạp ở máy chủ ứng dụng, còn biến môi trường có sẵn ưu tiên cao hơn. Không dùng biến `VITE_*` cho bí mật: gói giao diện công khai.

| Nhóm | Biến và ý nghĩa |
| --- | --- |
| Dữ liệu | `DATA_DIR`: SQLite, chỉ mục vectơ và bộ nhớ đệm mô hình. Mặc định `backend/runtime` khi không cấu hình; `TTS_MODEL_DIR`: thư mục mô hình Piper dự phòng (mặc định `/opt/piper-voices` trong Docker, bỏ trống để tắt mô hình đóng gói) |
| PostgreSQL 16 (tùy chọn) | `UTH_POSTGRES_URL` (schema `uth_library` ở phiên bản `0010_fee_payments`, để trống `UTH_DATABASE_URL`), `UTH_POSTGRES_POOL_MIN`/`UTH_POSTGRES_POOL_MAX` (`2`/`10`), `UTH_POSTGRES_PREPARE=false` (chỉ bật `true` ngoài transaction pooler), `UTH_NODE` (`laptop` \| `instabox` trong chế độ 2 máy); `UTH_DATABASE_URL` chỉ dùng cho chế độ HA `uth_sync` cũ |
| Tìm kiếm lai & Outbox | `ENABLE_HYBRID_SEARCH=true` (đặt `false` để quay lui tức thời về tìm kiếm từ khóa), `ENABLE_OUTBOX_WORKER=true`, `QDRANT_USE_ALIASES=true`, `RAG_VECTOR_TOP_K=6`, `RRF_K=60`, `RRF_WEIGHT_LEXICAL`/`SEMANTIC`/`SYNONYM`/`FUZZY` |
| Trình duyệt | `COOKIE_SECURE=true` trên HTTPS; `ALLOWED_ORIGINS=https://hostname-thuc-te`, không ký tự đại diện, không đường dẫn |
| Mượn trả | `ENABLE_CIRCULATION=true` (mặc định bật mượn sách giấy trên toàn danh mục), `CIRCULATION_DEFAULT_COPIES=3`, `CIRCULATION_MAX_ACTIVE_LOANS=5`, `CIRCULATION_LOAN_DAYS=14`, `CIRCULATION_RENEW_DAYS=7`, `CIRCULATION_LATE_FEE_PER_DAY=1000` (đồng mỗi cuốn mỗi ngày quá hạn, `0` để tắt), `CIRCULATION_LATE_FEE_MAX=0` (mức phí tối đa cho một cuốn, `0` là không giới hạn), `CIRCULATION_HOLD_DAYS=3` (số ngày giữ sách cho phiếu đăng ký, từ 0 đến 30, `0` để tắt tự hủy), `CIRCULATION_SELF_SERVICE=false` (`true` cho bạn đọc tự xác nhận nhận/trả, chỉ dùng khi trình diễn); `ENABLE_DEMO_RESERVATIONS=false` (chỉ bật nếu cần màn hình thư viện mẫu cũ) |
| Đóng phí trực tuyến | `VNPAY_TMN_CODE`, `VNPAY_HASH_SECRET` của tài khoản sandbox; để trống thì chỉ thu tại quầy. Xem [Đóng phí qua VNPAY](#đóng-phí-qua-vnpay-sandbox) |
| Gửi thư | `SMTP_HOST`, `SMTP_PORT=465`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`; để trống thì không gửi thư. Xem [Gửi thư miễn phí](#gửi-thư-miễn-phí) |
| Truy xuất | `ENABLE_VECTORS`, `EMBEDDING_MODEL`, `EMBEDDING_EXPORT` (tùy chọn `onnx-parity.json` FP32 hoặc `onnx-int8-parity.json` INT8, hỗ trợ đường dẫn tương đối từ gốc dự án), `COMPACT_BOOK_CHUNKS` (`true` dùng `books_chunks_v2_*` gọn hơn), `RAG_FASTEMBED_THREADS`; `QDRANT_URL`/`QDRANT_API_KEY` trống dùng cục bộ |
| LLM cục bộ | `LLM_PROVIDER=ollama`, `OLLAMA_URL`, `LLM_MODEL=qwen3:1.7b`, `LLM_NUM_GPU=0` (`-1` tự chọn lớp GPU), `LLM_TIMEOUT=60`, `LLM_KEEP_ALIVE` (`15m` trong `.env.example`, mặc định mã `30m`), `LLM_NUM_CTX` (`4096` trong `.env.example`, mặc định mã `3072`), `LLM_NUM_THREAD`, `LLM_CACHE_TTL` (`300` trong `.env.example`, `0` để tắt bộ đệm), `LLM_WARMUP=false`, `LLM_WARMUP_TIMEOUT=180` |
| LLM được phép | `LLM_PROVIDER=openai`, `LLM_BASE_URL` HTTPS gồm `/v1`, `LLM_API_KEY`, `LLM_MODEL` đúng nhà cung cấp; chỉ bật sau khi được phép sử dụng và tính phí |
| Thu thập | `CRAWL_ALLOWED_HOSTS` tên máy chủ chính xác; `CRAWL_SEEDS` URL phân cách dấu phẩy; `CRAWL_INTERVAL_HOURS=0` tắt, >=1 mới chạy định kỳ |
| Library/channels | Các URL/token/secret trong [integrations.md](integrations.md); bỏ trống giữ unavailable |

Trên máy cục bộ `ollama serve` khởi động dịch vụ nếu chưa có; `ollama pull qwen3:1.7b` tải mô hình mặc định chủ động (có thể chạy `python -m app.cli ai-warmup` để làm ấm trước). `ollama list` chỉ xác nhận tệp hiện diện; phải gửi câu hỏi có nguồn qua ứng dụng để nghiệm thu sinh câu trả lời. CPU là mặc định đã chọn để tránh tranh GPU; thời gian phụ thuộc máy và khởi động lạnh. Giao diện chờ tối đa 90 giây; mẫu cấu hình đặt thời gian chờ LLM 60 giây để còn thời gian trả câu dự phòng. File `.env` cũ không được tự ghi đè: kiểm tra và điều chỉnh giá trị 120 nếu đang dùng. Đây là thời gian chờ HTTP, không phải cam kết tổng độ trễ khi tải mô hình hoặc tạo vectơ lần đầu. Nhà cung cấp lỗi/JSON không hợp lệ dùng phương án dự phòng, không bịa giao dịch.

## Docker Compose + HTTPS

Khi chuyển sang Qwen3-1.7B, cập nhật `LLM_MODEL=qwen3:1.7b` trong `.env` hiện có rồi khởi động lại API. Có thể đặt `LLM_NUM_GPU=-1` để Ollama tự chọn số lớp GPU khi có bộ nhớ phù hợp; `0` tiếp tục chạy CPU. Không cần xóa hay tạo lại Qdrant khi chỉ đổi LLM. Giữ thời gian chờ và phương án dự phòng hiện có; lượt khởi động lạnh có thể vượt thời gian chờ dù mô hình đã được cài. API danh sách mô hình chỉ xác nhận mô hình hiện diện, cần kiểm tra thêm phản hồi có nguồn qua chat.

Sau một câu hỏi dùng Qwen, chạy `ollama ps` và xem cột `PROCESSOR`. Trên Windows có GPU AMD tích hợp và RTX 3060 rời, nếu Ollama vẫn chọn CPU, đặt `CUDA_VISIBLE_DEVICES` bằng UUID của RTX từ `nvidia-smi -L` và `OLLAMA_VULKAN=false` trong terminal chạy `ollama serve`. Cách này đã được kiểm chứng với Ollama 0.40.16. Khởi động API với `OLLAMA_URL` trỏ tới tiến trình Ollama đang dùng CUDA.

Nhóm tự chuẩn bị Docker Engine/Compose v2, DNS tên máy chủ về máy, và quyền cổng 80/443 TCP; 443 UDP tùy mạng cho HTTP/3. Chỉ chạy công khai khi có quyền triển khai. Không cần đăng ký dịch vụ AI trả phí cho cấu hình Ollama.

1. Sao chép `.env.example` nếu chưa có, thay `SITE_DOMAIN` bằng tên máy chủ thực của nhóm (không `https://`, đường dẫn hoặc port). Giữ thông tin bí mật thật trong tệp riêng của máy chủ. `SITE_DOMAIN` trống khiến Compose dừng rõ ràng. Chọn `LIBRARY_IMAGE` là tag duy nhất cho từng bản, ví dụ `uth-library:2026-10-29`.
2. Chạy các lệnh sau từ thư mục gốc dự án. `config --quiet` kiểm tra cấu trúc mà không in thông tin bí mật. Không gửi đầu ra đầy đủ của `docker compose config`, `docker inspect` hoặc `.env` cho người khác.

```bash
docker compose --env-file backend/.env config --quiet
docker compose --env-file backend/.env build app
docker compose --env-file backend/.env up -d ollama
docker compose --env-file backend/.env exec ollama ollama pull qwen3:1.7b
docker compose --env-file backend/.env run --rm --no-deps app python -m app.cli create-admin --email admin@example.org
# API chưa chạy nên CLI có thể giữ Qdrant local.
docker compose --env-file backend/.env run --rm --no-deps app python -m app.cli index
docker compose --env-file backend/.env up -d
docker compose --env-file backend/.env ps
```

Ảnh Docker của `app` chứa bản dựng giao diện cùng nguồn web, chạy UID 10001, một tiến trình xử lý. Compose ép Secure cookie, nguồn gốc HTTPS chính xác, đường dẫn dữ liệu `/var/lib/library`, và URL Ollama nội bộ; không mở cổng 8000/11434. Chỉ Caddy mở cổng web. Caddy dùng tên máy chủ cụ thể, tự cấp/gia hạn TLS nếu DNS/cổng/CA hoạt động. Chứng chỉ và cấu hình Caddy có volume riêng. Ảnh Docker Ollama ghim ở phiên bản `0.40.13`, khớp phiên bản cục bộ đã chạy Qwen; manifest Linux amd64/arm64 đã xác minh. Caddy dùng tag `2-alpine`, Node/Python dùng tag dòng tương ứng trong Dockerfile: lưu ID hoặc mã băm của ảnh Docker đã nghiệm thu trước mỗi phát hành vì các tag dòng có thể đổi.

Mạng proxy dùng `172.30.47.0/29`, IP Caddy là `172.30.47.2` và IP app là `172.30.47.3`. Hai địa chỉ cố định để app khởi động trước vẫn dành đúng IP cho Caddy. Uvicorn chỉ tin header chuyển tiếp từ IP của Caddy. Caddy lấy IP của máy khách và giao thức từ kết nối thực. Chỉ mở cổng của Caddy và giữ danh sách IP tin cậy cụ thể. Nếu subnet trùng mạng có sẵn, sửa đồng thời subnet, hai IP và `--forwarded-allow-ips` trong Compose. Khi đặt CDN hoặc proxy trước Caddy, kiểm tra địa chỉ máy khách và giới hạn tần suất trên máy đích.

Volume `runtime` giữ SQLite, Qdrant cục bộ và bộ nhớ đệm mô hình nhúng; `ollama` giữ LLM; `qdrant_data` giữ chỉ mục Qdrant độc lập khi bật nhóm cấu hình `qdrant`; `caddy_data`/`caddy_config` giữ TLS. `docker compose down` giữ volume. Không dùng `down -v`, `volume prune` hoặc xóa dữ liệu lúc chạy để cập nhật. Dữ liệu lúc chạy cục bộ trên Windows và volume Docker là hai kho độc lập; chuyển dữ liệu bằng quy trình sao lưu và khôi phục đã kiểm tra.

Khi danh mục vượt 100.000 đoạn vectơ, có thể bật dịch vụ Qdrant độc lập trên mạng nội bộ `model` (không mở cổng công khai) bằng cách đặt `QDRANT_URL=http://qdrant:6333` trong `backend/.env` và chạy `docker compose --env-file backend/.env --profile qdrant up -d`. Cấu hình mặc định dùng Qdrant 1.20.0 cùng phiên bản với thư viện Python. Khi tạo bộ sưu tập mới trên Qdrant máy chủ, ứng dụng tự lập chỉ mục cho trường `source_id`. Nếu đang có volume từ phiên bản Qdrant cũ hơn, sao lưu và áp dụng lộ trình nâng cấp của Qdrant cho volume đó hoặc dựng lại chỉ mục trong volume mới từ SQLite.

### Chế độ PostgreSQL 16 trực tiếp (`compose.postgres.yaml`)

SQLite vẫn là mặc định cho máy đơn và phát triển cục bộ. Khi triển khai trực tiếp với PostgreSQL 16 (`uth_library`, đã nâng lên `0010_fee_payments`) cùng Qdrant độc lập, dùng tệp ghi đè `compose.postgres.yaml`:

```bash
docker compose --env-file backend/.env --profile qdrant -f compose.yaml -f compose.postgres.yaml up -d --build
```

- Nút sao lưu SQLite trong giao diện quản trị không áp dụng cho PostgreSQL; sao lưu bằng `pg_dump -Fc -n uth_library` và kiểm tra khôi phục bằng `pg_restore --exit-on-error --single-transaction` vào CSDL mới có `pg_trgm` cùng schema. [Diễn tập và thu hồi phiên](validation/hkdn-operations.md#trình-tự-vận-hành).
- Để xuất ngược bản chụp SQLite v4 (đã loại bỏ `sessions`, `channel_tokens`, `password_resets` và OTP `study_mail`), chạy `python /app/scripts/export_postgres_snapshot.py --output ...` trong container `app` hoặc từ máy chủ ứng dụng sau khi chặn ghi.
- Chi tiết quy trình chuyển đổi từ `uth_sync`/SQLite, xác minh `verify_postgres_migration.py`, phân quyền vai trò và cấu hình HA hai máy nằm tại [deploy/cloudflare/HA.md](../deploy/cloudflare/HA.md#chế-độ-postgresql-trực-tiếp-uth_library-từ-19122026).

## Kiểm tra sau khởi động

```bash
curl --fail https://HOSTNAME-THUC-TE/health
docker compose --env-file backend/.env exec ollama ollama list
docker compose --env-file backend/.env logs --tail 50 app proxy
```

Thay tên máy chủ trước khi chạy. Trạng thái dịch vụ 200 xác nhận API/SQLite khởi động, không phải LLM hay mọi tích hợp đã được chấp nhận. Đăng nhập, gửi một FAQ, câu hỏi ngữ nghĩa, kiểm tra nguồn/cảnh báo, lịch sử; dùng tài khoản khác kiểm tra không xem được hội thoại; kiểm tra cookie Secure/HttpOnly/SameSite, 403 khi header `Origin` không được phép, 413 thân yêu cầu quá hạn và 429 khi vượt hạn trong môi trường thử. Không chạy kiểm thử dồn tải trên hệ thống đang phục vụ.

Không bật nhật ký truy cập chứa URL nhạy cảm: Uvicorn tắt nhật ký truy cập trong cấu hình bàn giao; Caddy tắt nhật ký truy cập. Nhật ký lỗi vẫn cần quyền truy cập, luân chuyển và kiểm tra trước khi chia sẻ. Ổ dữ liệu và bản sao lưu chứa thông tin người dùng và chat; dùng phân quyền hệ điều hành, mã hóa đĩa và bản sao lưu và thời hạn lưu của đơn vị. Không có cơ chế mã hóa cơ sở dữ liệu ở cấp ứng dụng.

## Giọng đọc tiếng Việt

Ứng dụng ưu tiên giọng tiếng Việt cài sẵn trên thiết bị khi có; khi trình duyệt không có giọng Việt cục bộ, giao diện tự gọi `POST /api/speech`.

- **Đóng gói sẵn trong Docker mặc định (`INSTALL_TTS=true`)**: ảnh Docker `app` cài sẵn `piper-tts==1.8.0` và tải hai tệp mô hình `vi_VN-vais1000-medium.onnx` + `vi_VN-vais1000-medium.onnx.json` từ phiên bản cố định của `rhasspy/piper-voices` kèm kiểm tra SHA-256 qua `scripts/download_tts_model.py`, đặt chỉ đọc tại `/opt/piper-voices` (`ENV TTS_MODEL_DIR=/opt/piper-voices`). Vì mô hình nằm ngoài volume `/var/lib/library`, giọng đọc vẫn sẵn sàng sau khi nâng cấp ảnh Docker, gắn volume cũ hoặc khôi phục sang `DATA_DIR` mới. Nếu đặt bộ mô hình riêng trong `DATA_DIR/tts/`, máy chủ ứng dụng ưu tiên `DATA_DIR/tts/` trước `TTS_MODEL_DIR`.
- **Kiểm tra hoạt động**: `GET /health` trả `"capabilities": { "speech_configured": true }`. Kiểm tra nhanh API bằng yêu cầu có header `X-Requested-With: LibraryAssistant`:

```bash
curl --fail https://HOSTNAME-THUC-TE/health
curl --fail -X POST https://HOSTNAME-THUC-TE/api/speech \
  -H 'Content-Type: application/json' \
  -H 'X-Requested-With: LibraryAssistant' \
  -d '{"text":"Xin chào bạn đọc Thư viện UTH."}' \
  --output /tmp/uth-tts-check.wav
```

- **Giới hạn và bộ nhớ đệm**: máy chủ ứng dụng nhận tối đa 4.000 ký tự mỗi lượt, xử lý một yêu cầu tổng hợp mới tại một thời điểm (trả `429` nếu đang bận), giữ mô hình Piper trong tiến trình sau lần gọi đầu tiên và dùng bộ đệm LRU giới hạn (tối đa 16 mục / 8 MiB) cho các đoạn văn bản lặp lại.
- **Ý nghĩa mã `503`**: `POST /api/speech` trả `503` (và `/health` báo `speech_configured: false`) khi chạy ảnh Docker tối giản không cài TTS (`INSTALL_TTS=false`), khi tắt dự phòng lúc chạy (`TTS_MODEL_DIR=` bỏ trống mà `DATA_DIR/tts/` không có mô hình), khi cài trực tiếp trên máy chưa tải mô hình, hoặc khi tiến trình tổng hợp Piper gặp lỗi cục bộ.
- **Chạy không cần TTS (tùy chọn)**: để giảm ~205 MB dung lượng ảnh Docker, dựng biến thể tối giản không có `piper-tts` và mô hình:

```bash
INSTALL_TTS=false docker compose --env-file backend/.env build app
# hoặc: docker build --build-arg INSTALL_TTS=false -t uth-library:minimal .
```

  Hoặc tắt ngay trên ảnh Docker mặc định mà không cần dựng lại bằng cách đặt `TTS_MODEL_DIR=` (để trống) trong `backend/.env` rồi khởi động lại dịch vụ `app`.
- **Cài thủ công ngoài Docker (Linux/Windows)**: kích hoạt `backend/.venv`, cài `piper-tts==1.8.0` và tải mô hình có kiểm tra SHA-256 vào `DATA_DIR/tts`:

```sh
python -m pip install piper-tts==1.8.0
python scripts/download_tts_model.py --dest backend/runtime/tts
```

Xem [tài liệu Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md)
và [thẻ mô hình VAIS1000](https://huggingface.co/rhasspy/piper-voices/blob/main/vi/vi_VN/vais1000/medium/MODEL_CARD).

## Trí nhớ hội thoại và hồ sơ bạn đọc

Trong **Tài khoản → Trí nhớ cá nhân**, bạn đọc có thể lưu thêm mục tiêu học tập, tối đa 6 đề tài bổ sung, 10 dòng ghi chú và 20 sách. Mỗi dòng tối đa 120 ký tự. Thử “Xem trí nhớ cá nhân”, “Tìm sách cho đề tài số 2” hoặc “Xem sách đã ghim”. Số thứ tự đề tài tính từ 1 theo danh sách đề tài bổ sung. Nút **Ghim vào trí nhớ** cần bật hồ sơ trước. Bỏ chọn sách và lưu để gỡ ghim.

Ngày hết hạn tính đến hết ngày đã chọn theo giờ Việt Nam. Hệ thống xóa hồ sơ khi truy cập lại sau hạn. Lịch sử và tóm tắt hội thoại có vòng đời riêng. Ô tìm hội thoại tìm cả tiêu đề và nội dung của tài khoản đang đăng nhập, có thể nhập không dấu.

### Tìm sách và kiểm tra nguồn

- Trong **Danh mục**, mở **Bộ lọc nâng cao** để kết hợp tác giả, nhà xuất bản, chuyên ngành, cơ sở, ngôn ngữ, loại tài liệu và số bản còn mượn được với khoảng năm. Bộ lọc áp dụng cho danh mục nội bộ đã đối chiếu. Nếu một trường thiếu dữ liệu, sách sẽ bị loại khi lọc theo trường đó. Số bản mặc định không được coi là bằng chứng có sách.
- Bật xếp hạng lại khi sắp xếp theo mức độ phù hợp để chấm lại tối đa 40 kết quả đầu bằng TF-IDF. Không cần tải mô hình hoặc tạo lại chỉ mục. Trong chat, thử “Tìm 3 cuốn sách tiếng Anh về Logistics” rồi “So sánh cuốn thứ nhất và cuốn thứ ba cho người mới học”. Nếu chỉ ưu tiên một mốc năm, chatbot có thể đề xuất bản cũ hơn và giải thích lý do.
- Mở phần nguồn dưới câu trả lời để xem liên kết, ngày đối chiếu và trích đoạn nếu có. Khi nhập tri thức, kiểm tra trang hoặc khoảng trang PDF, mục DOCX và vùng ô Excel trong tên nguồn ở bước xem trước. Với PDF, liên kết đến trang đầu dùng URL tài liệu do người nhập cung cấp. Dữ liệu cũ không tự có vị trí trích dẫn. Chỉ nhập lại và duyệt các mục cần bổ sung vị trí, tránh tạo bản trùng.
- Kiểu trình bày được chọn cho từng câu trả lời. Bản ngắn giữ các lưu ý được nhận diện. Mở **Chi tiết** để đọc đầy đủ điều kiện áp dụng. Chế độ học thuật mở danh sách nguồn và hiển thị trích dẫn APA khi đối chiếu được biểu ghi sách.

### Phạm vi ghi nhớ

Mỗi cuộc trò chuyện mới có một tóm tắt cập nhật tự động theo từng lượt. Dùng câu “Tóm tắt cuộc trò chuyện này” để xem các sách, dịch vụ, cơ sở và đề tài còn ghi nhận. Ví dụ sau khi tìm sách Python, chọn cuốn thứ hai và chuyển sang Java, có thể hỏi “Quay lại cuốn Python thứ hai, tác giả là ai?”. Nên nêu rõ chủ đề khi chuyển qua lại.

- Tóm tắt giữ tối đa 8 danh sách gần nhất, mỗi danh sách tối đa 5 mã sách. Khi tra lại, hệ thống đọc các biểu ghi đang công bố. Không dùng tóm tắt để tự động đăng ký mượn hoặc gia hạn.
- Với khách, giao diện gửi 6 tin nhắn gần nhất và tóm tắt của lượt cuối. Khách dùng API trực tiếp cần chuyển trường `summary` của phản hồi vào tin nhắn trợ lý cuối cùng trong `history`. Bộ nhớ khách chỉ thuộc phiên trình duyệt.
- Khi đăng nhập, máy chủ dùng 20 tin nhắn mới nhất và tóm tắt riêng của hội thoại. Các cuộc trò chuyện cũ bắt đầu tích lũy tóm tắt từ khi có lượt mới. Xóa hội thoại cũng xóa tóm tắt. Câu “Hãy nhớ mã đề tài của tôi là QK4827” chỉ có hiệu lực trong cuộc trò chuyện hiện tại. “Quên đề tài” bỏ thông tin khỏi tóm tắt nhưng không xóa tin nhắn cũ.
- Vào **Tài khoản → Trí nhớ cá nhân → Quản lý trí nhớ** để chủ động lưu ngành học, chủ đề quan tâm, đề tài và mã đề tài. Mặc định tắt. Thử hỏi “Tìm sách theo ngành của tôi” trong cuộc trò chuyện mới. Để trống một trường rồi lưu để xóa riêng trường đó. Khi tắt và xóa, bản ghi hồ sơ bị xóa. Các câu trả lời cũ có thể vẫn chứa thông tin đã cung cấp. Xóa cuộc hội thoại tương ứng nếu cần.
- `GET /api/memory` và `PUT /api/memory` dùng tài khoản hiện tại. Gửi `{"enabled":false}` để xóa hồ sơ. Xuất dữ liệu tài khoản bao gồm hồ sơ và lịch sử hội thoại. Khi khởi động, SQLite tạo thêm hai bảng `conversation_summaries` và `reader_memory` nếu chưa tồn tại, không cần tạo lại chỉ mục sách.

## Giám sát quản trị và vòng xử lý khoảng trống tri thức

### Đánh giá tự động

Chạy `python scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/quality.json --markdown tmp/quality.md` từ thư mục gốc. Quy trình Verify trên GitHub cũng chạy lệnh này và đưa kết quả vào phần tổng kết. Bộ kiểm thử dùng cơ sở dữ liệu tạm với các FAQ công khai, tắt LLM và tìm kiếm vector. Điểm số chỉ phản ánh các ca đã định nghĩa. Một số ca dùng lại câu hỏi với tiêu chí chặt hơn.

Khi thêm câu hỏi vào `tests/evaluation/vietnamese-regression.json`, khai báo `id`, `topic`, `message` và `status`. Dùng `required_facts` cho các cụm từ bắt buộc và `forbidden_claims` cho phát biểu phải tránh. Hai danh sách này được đối chiếu theo chuỗi không phân biệt chữ hoa và chữ thường. Dùng `source_url` để yêu cầu đúng địa chỉ hoặc `source` cho phần URL cần khớp. Xem `suites[].failures` trong báo cáo JSON để tra mã ca và lý do chưa đạt.

### Phân tích phản hồi

Trong **Phản hồi chatbot**, mở một chủ đề để xem các dấu hiệu và gợi ý kiểm tra. Tham số `insights=true` của `GET /api/admin/feedback` tổng hợp tối đa 500 lượt gần nhất bị đánh giá chưa hữu ích hoặc còn mở. Mỗi lượt chỉ được tính một lần trong tổng số, nhưng có thể xuất hiện ở nhiều cột. Lượt đã xử lý vẫn được tính nếu còn đánh giá tiêu cực. Thống kê độc lập với phân trang và bộ lọc đánh giá.

Chủ đề được suy đoán theo nhóm từ khóa đầu tiên trùng với câu hỏi. Ví dụ, câu hỏi về phí gia hạn được xếp vào nhóm phí. Thiếu nguồn, cần làm rõ hoặc dùng câu trả lời dự phòng là dấu hiệu để rà soát. Cần kiểm tra nội dung thực tế trước khi kết luận sai hoặc sửa FAQ.

### Đối chiếu và xử lý

Quản trị viên và thủ thư có thể xem phản hồi và khoảng trống tri thức. Danh sách ẩn tài khoản bạn đọc nhưng câu hỏi và nhận xét có thể chứa thông tin cá nhân. Hãy bỏ các chi tiết này khỏi tiêu đề và câu hỏi trước khi lưu FAQ.

Trong **Phản hồi chatbot** hoặc **Khoảng trống tri thức**, chọn **Đối chiếu kho tri thức** để xem tối đa ba FAQ đã duyệt, đã xuất bản và còn hiệu lực. Thao tác này dùng câu hỏi gốc, không chạy lại hội thoại hoặc tạo tin nhắn. Gợi ý cùng URL vẫn cần kiểm tra nội dung và ngày đối chiếu.

Nếu chưa có nguồn phù hợp, tạo bản nháp và viết câu trả lời mới. Nhận xét và câu trả lời cũ chỉ hiển thị để tham khảo. Lưu FAQ vẫn giữ câu hỏi mở. Sau khi xuất bản, đối chiếu lại và chọn **Liên kết** ở mục phù hợp. Nếu FAQ đã thay đổi, đối chiếu lại để xem phiên bản mới. Nếu người khác đã xử lý câu hỏi, tải lại danh sách.

- **Tổng quan & Hệ thống (`#admin/status`, `GET /api/admin/status`)**: theo dõi số lượng bản ghi danh mục/tri thức, tỷ lệ trả lời đạt vs dự phòng, xu hướng 7 ngày (`daily_trend`), độ trễ runtime (`avg`, `p50`, `p95`, `max` trên cửa sổ 512 yêu cầu gần nhất), trạng thái FTS5/Qdrant/Ollama/Piper TTS và cảnh báo cần chú ý (khoảng trống đang mở, tác vụ thu thập lỗi, gia hạn chờ đối soát).
- **Khoảng trống tri thức (`#admin/gaps`, `GET /api/admin/gaps`)**: liệt kê các lượt chatbot trả `not_found`, `needs_confirmation`, `clarify` hoặc `mode=fallback` cùng nhóm 5 câu hỏi chưa giải đáp lặp lại nhiều nhất. Quản trị viên có thể lọc theo loại và trạng thái (`open`/`resolved`/`all`), tạo mục FAQ mới rồi đóng khoảng trống bằng `POST /api/admin/gaps/{message_id}/resolve` (`resolved` kèm `knowledge_id` tùy chọn hoặc `dismissed`, ghi vào bảng `gap_resolutions` và nhật ký `audit`), hoặc mở lại bằng `DELETE /api/admin/gaps/{message_id}/resolve`.
- **Quản lý mượn trả (`#admin/circulation`)**: tìm theo mã phiếu, bạn đọc hoặc nhan đề, lọc khoản mượn sách giấy theo trạng thái (`reserved`, `checked_out`, `overdue`, `returned`, `cancelled`) và phí chưa đóng, xác nhận giao sách/nhận lại sách/gia hạn/hủy và điều chỉnh số bản kho (`PUT /api/admin/circulation/books/{book_id}/stock`). Website quản lý kho độc lập. Hãy chỉnh số bản theo kiểm kê trước khi nhận đăng ký thực tế. Khi nhận lại sách quá hạn, hệ thống chốt phí theo `CIRCULATION_LATE_FEE_PER_DAY`. Hộp **Thu phí trễ hạn** tự mở để ghi nhận khoản vừa thu (**Xác nhận đã thu**). Bấm **Để sau** nếu bạn đọc chưa đóng, rồi thu bằng nút **Thu …đ** trên phiếu, hoặc chọn **Miễn phí** kèm lý do. Đổi mức phí không làm thay đổi khoản đã chốt. Phiếu đăng ký quá `CIRCULATION_HOLD_DAYS` ngày chưa nhận được hủy tự động, số bản và lượt mượn trở lại như cũ. Nhật ký ghi thao tác này không kèm người thực hiện. Tài khoản bạn đọc đang giữ sách giấy chưa trả (`checked_out`) bị chặn tự xóa (`409`) cho tới khi hoàn tất trả sách.
- **Giao dịch VNPAY (`GET /api/admin/circulation/payments`)**: bảng **Giao dịch VNPAY thử nghiệm** nằm dưới danh sách phiếu trong **Quản lý mượn trả**, tự mở khi có giao dịch cần đối soát. Đối chiếu mã giao dịch bạn đọc đưa với số VNPAY, số tiền và các phiếu kèm theo.
- **Đặt lại mật khẩu**: bạn đọc quên mật khẩu tới quầy hoặc liên hệ quản trị viên. Sau khi xác minh danh tính, quản trị viên mở **Tài khoản người dùng** và bấm **Cấp mã đặt lại**. Mã 8 số chỉ hiện một lần, có hiệu lực 30 phút và bị hủy sau 5 lần nhập sai. Bạn đọc nhập mã ở **Đăng nhập → Quên mật khẩu**. Khi đổi xong, mọi phiên cũ đều hết hiệu lực. Hệ thống chỉ lưu mã đã băm và ghi `user.reset_code`, `password.reset` vào `audit`. Khi đã cấu hình SMTP (`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`), tài khoản bạn đọc tự nhận mã qua email, cách nhau ít nhất 2 phút và tối đa 5 lần mỗi ngày. Tài khoản thủ thư và quản trị viên luôn cần mã từ quản trị viên khác.

## Đóng phí qua VNPAY (sandbox)

Sandbox dùng để trình diễn luồng thanh toán, không trừ tiền thật. Ai có thẻ thử nghiệm công khai của VNPAY đều hoàn tất được giao dịch, vì vậy khoản đóng qua sandbox không phải doanh thu. Trước khi thu tiền thật, trường cần hợp đồng với VNPAY và địa chỉ cổng chính thức trong mã nguồn.

1. Đăng ký tài khoản kiểm thử tại [trang dành cho nhà phát triển](https://pay.vnpaytest.vn/dev-registration). VNPAY gửi `vnp_TmnCode` và `vnp_HashSecret` qua email.
2. Khai báo IPN URL là `https://<tên miền>/api/payments/vnpay/ipn` trong trang quản trị kiểm thử. Địa chỉ này phải là HTTPS công khai. Không cần khai báo địa chỉ quay về.
3. Đặt `VNPAY_TMN_CODE` và `VNPAY_HASH_SECRET` trong tệp môi trường chỉ chủ dịch vụ đọc được, rồi tạo lại dịch vụ ứng dụng.
4. Tạo một khoản phí từ 10.000 đồng, bấm **Đóng … qua VNPAY**, chọn **Thẻ nội địa**, ngân hàng NCB, thanh toán bằng [thẻ thử nghiệm](https://sandbox.vnpayment.vn/apis/vnpay-demo/) và kiểm tra phiếu chuyển sang **Đã đóng phí**.

Ngân hàng thử nghiệm NCB từ chối số tiền dưới 10.000 đồng (đo ngày 22/12/2026), nên website hướng dẫn đóng khoản nhỏ hơn tại quầy. Mã QR của sandbox không thanh toán được bằng ứng dụng ngân hàng thật; khi trình diễn hãy dùng thẻ thử nghiệm.

Nếu website báo **VNPAY chưa gửi xác nhận**, IPN chưa tới máy chủ: kiểm tra IPN URL, chứng chỉ HTTPS và tường lửa. Ứng dụng không gọi ra VNPAY nên máy chủ không cần mở kết nối đi. Muốn tắt, xóa hai biến và tạo lại dịch vụ. Lịch sử giao dịch vẫn còn trong trang quản trị.

## Gửi thư miễn phí

Ứng dụng gửi mã đặt lại mật khẩu và bản tin sách mới qua SMTP với TLS trực tiếp. Gói miễn phí của [Resend](https://resend.com/pricing) cho 3.000 thư mỗi tháng, tối đa 100 thư mỗi ngày.

1. Tạo tài khoản, thêm tên miền của website rồi khai báo các bản ghi DNS mà Resend yêu cầu.
2. Tạo khóa API chỉ có quyền gửi.
3. Đặt `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=465`, `SMTP_USER=resend`, `SMTP_PASSWORD` là khóa API và `SMTP_FROM=Thư viện UTH <no-reply@<tên miền>>`. Nhiều máy chủ thuê chặn cổng 465, khi đó dùng `SMTP_PORT=2465`.
4. Tạo lại dịch vụ, mở **Quên mật khẩu?** và gửi mã tới một tài khoản bạn đọc của nhóm.

## Kho tri thức và thu thập nguồn

Nội dung thu thập là bản nháp, không tự trở thành bằng chứng đã được thư viện duyệt. Quản trị kiểm tra trang gốc, quyền sử dụng, đoạn văn đã trích, ngày kiểm tra, trạng thái và hiệu lực trước xuất bản. Quy định/phí/giờ cần người xác nhận nghiệp vụ và khoảng ngày hiệu lực. Không diễn giải mã 403, trang xác minh hoặc robots từ chối thành kết quả trống thành công; không vượt chặn của nguồn. Sau thay đổi nguồn dùng dựng lại chỉ mục trên giao diện; khi lỗi vectơ, kiểm tra bộ nhớ đệm và kết nối từ trạng thái quản trị. Dữ liệu thu hồi/hết hạn được lọc lại từ SQLite ngay cả khi vectơ còn cũ.

Tác vụ thu thập bị ngắt được đánh dấu `failed` khi khởi động lại; quản trị quyết định chạy lại. Gia hạn và gửi tin có trạng thái `pending` hoặc `uncertain` cần đối soát hệ thống nguồn trước thử lại; không xóa sổ giao dịch để ép gửi. Xem [integrations.md](integrations.md) về giới hạn gửi tin và cơ chế chống gửi lặp.

## Danh mục và đối soát gia hạn

Quản trị → Danh mục cho phép tạo/sửa/xóa và nhập mảng JSON siêu dữ liệu. Mỗi mục phải có nhan đề, URL HTTPS của biểu ghi/nguồn và ngày đối chiếu không ở tương lai; kiểm tra `published` trước nhập. Mặc định bản mới là nháp. URL đã có sẽ được cập nhật toàn bộ trường trong một giao dịch, không tự ghép giữ trường cũ. Tối đa 200 mục mỗi yêu cầu, nhưng tổng thân yêu cầu tại `/api/admin/books/import` giới hạn 256 KiB: mô tả dài cần chia lô nhỏ hơn. Không dùng chức năng nhập để đưa dữ liệu chưa được phép hoặc số lượng lưu thông suy đoán. Dữ liệu khởi tạo ban đầu và nhập OPAC chạy thủ công có đối soát; danh mục DSpace công khai hỗ trợ lịch làm mới gia tăng tự động kèm chốt an toàn bên dưới.

### Lịch làm mới DSpace tự động và quy trình xử lý sự cố

Tác vụ làm mới danh mục DSpace chạy bằng lịch của hệ điều hành bằng `scripts/scheduled_dspace_refresh.py` (mặc định hằng ngày lúc `03:15` giờ địa phương, cấu hình tại `scripts/schedule/dspace-refresh.config.example.json`; bản tùy chỉnh cục bộ đặt ở `backend/runtime/dspace-refresh.config.json` được Git bỏ qua). Chi tiết cờ dòng lệnh và định nghĩa lịch nằm trong [docs/dspace-import.md](dspace-import.md#lập-lịch-làm-mới-gia-tăng):

- **Trình tự an toàn**: kiểm tra khóa độc quyền (`scheduled-refresh.lock` và `collector.lock`) → thu thập gia tăng `collect --refresh lastmod` → chạy xem trước chỉ đọc (`?mode=ro`) → kiểm tra chốt an toàn (thu thập đầy đủ, tỷ lệ tồn kho sitemap `>= 85%`, số bản ghi rút về nháp `<= 10` và `<= 2%`, số bản ghi cách ly trong ngưỡng) → bỏ qua ghi và sao lưu nếu không có biến động (`noop_up_to_date`) → sao lưu SQLite trước khi ghi bằng `python -m app.cli backup` kèm kiểm tra `PRAGMA quick_check` (giữ mặc định 14 bản sao lưu định kỳ gần nhất, không đụng bản sao lưu thủ công) → áp dụng nguyên tử trong một giao dịch `BEGIN IMMEDIATE` → cập nhật chỉ mục sách (`--reindex auto` tự hoãn an toàn nếu Qdrant cục bộ đang được API giữ khóa).
- **Lịch Windows Task Scheduler**: đăng ký bằng `scripts/schedule/windows/register-task.ps1 -Time 03:15` (dùng mẫu `scripts/schedule/windows/dspace-refresh-task.xml` và launcher `scripts/schedule/windows/run-dspace-refresh.ps1`, chính sách `IgnoreNew` tránh chồng chéo).
- **Lịch Linux (máy chủ đích)**: dùng cặp systemd `scripts/schedule/linux/uth-dspace-refresh.service` + `scripts/schedule/linux/uth-dspace-refresh.timer`, hoặc cron `scripts/schedule/linux/dspace-refresh.cron` (bọc `flock -n`).
- **Kiểm tra trạng thái & xử lý mã thoát**: chạy `backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --status` hoặc xem `<output>/runs/latest.json` và nhật ký JSONL `<output>/runs/scheduled-refresh.log.jsonl`:
  - `0`: thành công (`applied`, `noop_up_to_date`, hoặc `dry_run_clean`).
  - `3` (`held_for_review`): chốt an toàn đã giữ lại để cán bộ duyệt, chưa có thay đổi nào trên SQLite (ví dụ rút hàng loạt bất thường). Mở `dspace-reconcile-report.json`; nếu xác nhận đúng nghiệp vụ mới chạy lại thủ công với `--skip-collect --approve-withdrawals`. Không bao giờ đặt `--approve-withdrawals` trong lịch tự động.
  - `4` (`aborted_lock_held`): đã có tiến trình thu thập/làm mới khác giữ khóa; không ghi dữ liệu.
  - `5` (`aborted_collection_failed` / `aborted_collection_incomplete`): nguồn DSpace lỗi hoặc thu thập chưa đủ; không ghi dữ liệu, lần chạy kế tiếp tự thử lại.
  - `6` (`aborted_backup_failed`): sao lưu SQLite hoặc `PRAGMA quick_check` thất bại; dừng trước khi ghi.
  - `7`: lỗi khi áp dụng hoặc dựng lại chỉ mục chế độ bắt buộc (`--reindex cli`). Nếu cần quay lui, khôi phục bản sao lưu trong `<db_dir>/backups/dspace-refresh/` bằng `scripts/restore.py`.

Tìm cục bộ dùng siêu dữ liệu đã xuất bản, phân trang và cảnh báo không phải tồn kho. OPAC chỉ đọc trang đầu; lỗi hệ thống nguồn hoặc gặp trang xác minh cần mở nguồn gốc, không diễn giải là thư viện không có sách. Dựng lại chỉ mục UI/CLI tạo FAQ; chỉ mục ngữ nghĩa sách xây khi cần tìm ngữ nghĩa. Thay đổi sách/nội dung làm mất hiệu lực dấu vân tay dữ liệu; khi cập nhật nhiều siêu dữ liệu, lần truy xuất vectơ tiếp theo có thể chậm do phải dựng lại chỉ mục.

### Nhập biểu ghi MARC đã thu thập

Chạy từ thư mục gốc trên Windows với dữ liệu cục bộ mặc định. Trước khi áp
dụng, thử trên bản sao nội dung và kiểm tra số liệu nhập. Dừng API dùng chỉ
mục Qdrant cục bộ trước khi chạy lệnh dựng chỉ mục thủ công.

```powershell
$python = './backend/.venv/Scripts/python.exe'
$collection = 'backend/runtime/opac-public-20261101'
& $python scripts/import_opac.py "$collection/catalog-listings.jsonl"
& $python -m scripts.enrich_opac_marc $collection
```

Đối chiếu số biểu ghi thiếu với manifest. Sao lưu SQLite theo hướng dẫn bên
dưới, rồi chạy hai bước nhập theo thứ tự. Chọn thư mục sao lưu mới cho mỗi
lần cập nhật.

```powershell
& $python scripts/import_opac.py "$collection/catalog-listings.jsonl" --apply --publish
if ($LASTEXITCODE -ne 0) { throw 'Kiểm tra báo cáo nhập OPAC trước khi tiếp tục.' }
& $python -m scripts.enrich_opac_marc $collection --apply backend/runtime/library.sqlite3
```

Lệnh nhập giữ các nhan đề đã có. Khi từ khóa OPAC vượt giới hạn 1.000 ký tự,
danh mục lấy phần đầu đến hết từ khóa hoàn chỉnh. Tệp nguồn giữ chuỗi đầy đủ.
Lệnh làm giàu chỉ lấy chủ đề, tóm tắt và đối tượng đọc từ các trường MARC
được hỗ trợ. Biểu ghi thiếu MARC vẫn tra cứu được theo danh mục đã thu thập.
Khởi động API để đồng bộ chỉ mục sách và kiểm tra trạng thái
`capabilities.vectors.namespaces.books` tại `/health`.

Quản trị → Gia hạn hiển thị tối đa 100 yêu cầu mới nhất. Chỉ đánh succeeded/failed sau kiểm tra hệ thống nguồn hoặc đầu mối thư viện; nhập tham chiếu rõ ràng và hạn trả chính thức nếu thành công, xác nhận trách nhiệm. Thao tác chỉ ghi sổ giao dịch và nhật ký, không gọi gia hạn lần nữa. Chỉ yêu cầu `pending` hoặc `uncertain` được đối soát; trạng thái đã kết thúc không được ghi đè. Người dùng còn yêu cầu `pending` hoặc `uncertain` nhận 409 khi xóa tài khoản, nhưng vẫn có thể xóa hội thoại. Không sửa SQL/xóa sổ giao dịch để vượt khóa này. Webhook chưa có giao diện đối soát/gửi lại tương tự; liên hệ vận hành kiểm tra kết quả gửi theo hợp đồng tích hợp.

## Sao lưu

Bản sao lưu chứa dữ liệu bạn đọc và giao dịch. Đơn vị vận hành quyết định quyền truy cập và thời hạn lưu. Kiểm tra phục hồi trên một thư mục riêng trước khi đổi dữ liệu đang phục vụ.

CLI dùng API sao lưu của SQLite để có bản nhất quán khi API đang chạy. Không sao chép riêng `library.sqlite3` trong khi còn WAL đang ghi. Chọn thư mục mới mỗi lần; CLI từ chối ghi đè tệp sao lưu đã có.

Windows, từ `backend`:

```powershell
./.venv/Scripts/python.exe -m app.cli backup ../backups/2026-10-29-before-update
```

Docker:

```bash
docker compose --env-file backend/.env exec app python -m app.cli backup /var/lib/library/backups/2026-10-29-before-update
mkdir -p backups/2026-10-29-before-update
docker compose --env-file backend/.env cp app:/var/lib/library/backups/2026-10-29-before-update/library.sqlite3 backups/2026-10-29-before-update/library.sqlite3
```

Giữ bản thứ hai ngoài máy/volume nguồn với quyền giới hạn; lưu riêng `.env` bằng kho bí mật được phép và thẻ phiên bản ảnh Docker. Cơ sở dữ liệu chứa sổ giao dịch gia hạn/webhook, kiến thức và người dùng; phải sao lưu tất cả cùng nhau. Vectơ là dữ liệu tái tạo, không phải bản sao duy nhất. Bộ nhớ đệm mô hình có thể giữ riêng để tránh tải lại nhưng không thay thế sao lưu cơ sở dữ liệu.

### Sao lưu PostgreSQL tự động hằng ngày

`deploy/backup/` có tập lệnh và hai đơn vị systemd. Mỗi lần chạy, tập lệnh kiểm tra dung lượng trống, xuất lược đồ `uth_library`, đọc lại toàn bộ bảng từ tệp vừa tạo rồi mới xóa bản cũ. Lỗi ở bất kỳ bước nào làm dịch vụ báo thất bại và giữ nguyên các bản trước.

```bash
sudo install -m 700 -o <tài khoản> deploy/backup/uth-backup.sh /srv/uth-library/uth-backup.sh
sudo install -m 644 deploy/backup/uth-backup.service deploy/backup/uth-backup.timer /etc/systemd/system/
# Sửa User, UTH_BACKUP_DIR và ExecStart trong uth-backup.service cho đúng máy chủ.
sudo systemctl daemon-reload && sudo systemctl enable --now uth-backup.timer
sudo systemctl start uth-backup.service && systemctl status uth-backup.service uth-backup.timer
```

Lịch mặc định là 02:00 giờ Việt Nam, giữ 14 bản gần nhất. Nếu máy chủ tắt vào giờ đó, bản sao lưu chạy ngay khi máy bật lại. Xem kết quả bằng `journalctl -u uth-backup.service`. Các bản này nằm cùng ổ đĩa với dữ liệu, vì vậy cần chép định kỳ một bản sang nơi khác.

## Khôi phục và quay lui

Chỉ khôi phục ngoại tuyến sau khi dừng API/proxy và có sao lưu hiện trạng. Tập lệnh `scripts/restore.py` mở nguồn ở chế độ chỉ đọc, kiểm tra SQLite + bảng cần thiết, chỉ ghi tệp đích mới và thu hồi phiên cũ, xóa token kênh và thử thách OTP. Cấu hình lại kênh trước khi nhận webhook. Người dùng phải đăng nhập lại. Tập lệnh không thay đổi bản gốc hoặc ghi đè dữ liệu đang có.

Windows, từ kho mã nguồn:

```powershell
# Dừng run.ps1 bằng Ctrl+C trước khi khôi phục.
backend/.venv/Scripts/python.exe scripts/restore.py backups/2026-10-29-before-update/library.sqlite3 backend/runtime-recovered-2026-10-29/library.sqlite3
```

Sau đó đặt `DATA_DIR` trong `backend/.env` thành đường dẫn tuyệt đối của `backend/runtime-recovered-2026-10-29`, chạy lệnh dựng chỉ mục từ máy chủ ứng dụng rồi chạy API. Giữ nguyên dữ liệu lúc chạy cũ để quay lại. Linux dùng cùng tập lệnh với `backend/.venv/bin/python` và đường dẫn máy đích.

Docker, sao lưu đã nằm trên máy chủ trong `backups/`:

```bash
docker compose --env-file backend/.env stop proxy app
docker compose --env-file backend/.env run --rm --no-deps -v "${PWD}/backups:/restore:ro" app python /app/scripts/restore.py /restore/2026-10-29-before-update/library.sqlite3 /var/lib/library/recovered-2026-10-29/library.sqlite3
```

Sửa `environment.DATA_DIR` của dịch vụ `app` trong Compose thành `/var/lib/library/recovered-2026-10-29` (chỉ đổi `.env` không đủ vì Compose ghi đè giá trị này), chạy `run --rm --no-deps app python -m app.cli index`, rồi `up -d`. Thư mục mới vẫn nằm trong volume bền vững. Xác nhận số lượng dữ liệu, đăng nhập mới, nguồn và lịch sử thử trước khi tiếp tục phục vụ. Giữ bản dữ liệu lúc chạy cũ và tệp cấu hình trước khi khôi phục.

Trước nâng cấp, đặt thẻ để giữ ảnh Docker hiện tại, ví dụ `docker image tag uth-library:local uth-library:before-update-2026-10-29`, rồi sao lưu dữ liệu. Quay lui phần mềm bằng đặt `LIBRARY_IMAGE` về thẻ đã giữ và chạy `docker compose --env-file backend/.env up -d --no-build app proxy`. Cơ sở dữ liệu mới không được mặc định coi là tương thích phiên bản cũ: nếu lược đồ đã đổi, khôi phục sao lưu trước nâng cấp vào thư mục mới và trỏ DATA_DIR tương ứng. Sao lưu trước khi mở kho bằng bản mới. Xem [lược đồ SQLite](../backend/app/database/connection.py). Không hạ phiên bản lược đồ bằng cách xóa bảng/cột.

## Nguồn cấu hình

Nếu Docker Desktop trên Windows đã chạy nhưng dựng bản chạy báo không tìm thấy
`docker-credential-desktop`, kiểm tra thư mục chứa `docker.exe`. Trong phiên
PowerShell hiện tại có thể bổ sung thư mục đó vào Đường dẫn rồi thử lại; không cần
xóa cấu hình hoặc kho thông tin đăng nhập:

```powershell
$dockerBin = Split-Path -Parent (Get-Command docker.exe).Source
$env:PATH = "$dockerBin;$env:PATH"
docker version
docker build --pull=false -t uth-library:local .
```

`docker compose config --quiet` cần `SITE_DOMAIN` qua `--env-file backend/.env`
hoặc biến môi trường của shell. Giá trị `localhost` chỉ dùng để kiểm tra cấu hình
cục bộ; trước khi chạy công khai phải dùng tên miền và môi trường được phê duyệt.
Dựng ảnh Docker và thử nhanh với dữ liệu khởi tạo khi tắt mô hình không xác minh toàn bộ Compose,
HTTPS, dữ liệu đã nhập hoặc mô hình trong container.

Đối chiếu ngày 29/10/2026: [Proxy ngược của Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [Giới hạn thân yêu cầu](https://caddyserver.com/docs/caddyfile/directives/request_body), [Nội suy biến trong Compose](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/). Lệnh manifest chỉ xác nhận thẻ ảnh Docker tồn tại; kiểm tra quá trình dựng, vận hành và HTTPS thực tế vẫn phải có kết quả riêng trong [validation.md](validation.md).
