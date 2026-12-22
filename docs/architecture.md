# Kiến trúc hệ thống Trợ lý Thư viện UTH

Tài liệu này mô tả cấu trúc tổng thể, luồng xử lý chính, ranh giới dữ liệu và mô hình bảo mật của **Trợ lý Thư viện UTH** ở mức hệ thống. Để xem chi tiết từng quyết định thiết kế và phương án đã loại, đọc thêm [Các quyết định kiến trúc (ADR)](decisions/README.md). Xem [ma trận API](test-cases.md), [migration PostgreSQL](../backend/app/database/migrations/) và [lược đồ SQLite](../backend/app/database/connection.py). Swagger (`/docs`) và `/openapi.json` chỉ bật khi tạo app ở chế độ kiểm thử.

## 1. Tổng quan thành phần

Ứng dụng chạy theo mô hình **một tiến trình FastAPI/Uvicorn** phục vụ đồng thời API (`/api/*`, `/health`, `/ready`) và bản dựng tĩnh React/Vite (`frontend/dist`), dùng SQLite WAL + FTS5 mặc định cho local/demo, hoặc PostgreSQL trực tiếp cho dữ liệu nghiệp vụ của triển khai production theo [runbook HA](../deploy/cloudflare/HA.md). CI dùng PostgreSQL 16 làm môi trường thử. Qdrant + FastEmbed là chỉ mục tìm kiếm ngữ nghĩa, không thay thế kho dữ liệu nghiệp vụ ([main.py](../backend/app/main.py), [ADR-0001](decisions/0001-single-process-sqlite-wal-local-qdrant.md)).

```mermaid
flowchart TB
    subgraph Clients["Kênh người dùng"]
        SPA["React 19 + Vite SPA\n(#chat, #catalog, #loans, #admin/*)"]
        CH["Messenger / Zalo OA\n(Webhook)"]
    end

    subgraph Edge["Triển khai Docker + HTTPS"]
        CADDY["Caddy 2 Reverse Proxy\n(TLS tự động, IP cố định 172.30.47.2)"]
    end

    subgraph App["FastAPI App (1 worker Uvicorn, UID 10001)"]
        MW["Middleware:\nObservability -> CORS -> RequestGate -> ConditionalGZip"]
        API["Routers:\nchat, catalog, circulation, auth, history, speech, admin, gaps, channels"]
        SVC["Services:\nassistant, retrieval, catalog, circulation, llm_service, rag_service, integrations"]
        TTS["Piper TTS\n(vi_VN-vais1000-medium, bộ đệm WAV LRU)"]
    end

    subgraph Storage["Lưu trữ cục bộ / nội bộ"]
        SQLITE[("SQLite WAL + FTS5\nlibrary.sqlite3 (SCHEMA_VERSION=4)")]
        QDRANT[("Qdrant\n(cục bộ hoặc --profile qdrant)")]
        OLLAMA["Ollama\n(qwen3:1.7b mặc định)"]
    end

    subgraph External["Nguồn công khai & cầu nối ngoài"]
        LIC["LIC / DSpace UTH\n(chỉ đọc công khai, tôn trọng robots)"]
        BRIDGE["Cầu nối lưu thông LIC\n(tùy chọn, cần cấp phép)"]
    end

    SPA --> CADDY
    CH --> CADDY
    CADDY --> MW
    MW --> API
    API --> SVC
    API --> TTS
    SVC -->|Local/demo mặc định| SQLITE
    SVC -->|UTH_POSTGRES_URL| PG[("PostgreSQL trực tiếp · uth_library<br/>pg_trgm · tsvector")]
    PG -->|Cùng giao dịch| OUTBOX["vector_outbox"]
    OUTBOX -->|Worker| QDRANT
    SVC --> QDRANT
    SVC --> OLLAMA
    SVC -.->|"Kiểm tra DNS công khai + ghim IP/SNI"| LIC
    SVC -.->|"Bearer + Idempotency-Key"| BRIDGE
```

### Phân lớp mã nguồn chính

| Lớp | Đường dẫn | Trách nhiệm chính |
| --- | --- | --- |
| Giao diện bạn đọc & quản trị | [App.jsx](../frontend/src/App.jsx) · `frontend/src/components/` | Chat, tra cứu danh mục, mượn trả `#loans`, tài khoản và 10 mục quản trị (`#admin/status`, `feedback`, `gaps`, `jobs`, `knowledge`, `books`, `schedules`, `circulation`, `users`, `renewals`). |
| Cổng vào, middleware & kiểm tra sức khỏe | [main.py](../backend/app/main.py) · [config.py](../backend/app/config.py) · [security.py](../backend/app/security.py) | Nạp cấu hình, gắn `X-Request-Id`, thu thập chỉ số độ trễ p50/p95 trong tiến trình, giới hạn kích thước/tần suất/CSRF/CSP, phục vụ `/health`, `/ready` và `frontend/dist`. |
| API nghiệp vụ & quản trị | `backend/app/api/` | Tách router theo miền: `chat`, `catalog`, `circulation`, `auth`, `history`, `speech`, `admin`, `feedback_review`, `library`, `channels`, `demo_reservations`. |
| Dịch vụ cốt lõi | `backend/app/services/` | Định tuyến hỏi đáp ([assistant.py](../backend/app/services/assistant.py)), truy xuất lai ([retrieval.py](../backend/app/services/retrieval.py)), chỉ mục vectơ ([rag_service.py](../backend/app/services/rag_service.py)), sinh câu trả lời có kiểm chứng ([llm_service.py](../backend/app/services/llm_service.py)), mượn trả ([circulation.py](../backend/app/services/circulation.py)), tích hợp an toàn ([integrations.py](../backend/app/services/integrations.py)). |
| Dữ liệu & CLI vận hành | [connection.py](../backend/app/database/connection.py) · [cli.py](../backend/app/cli.py) · `scripts/` | Lược đồ SQLite + FTS5 + trigger `catalog_revision`, CLI `create-admin`/`index`/`ai-check`/`ai-warmup`/`model-status`/`import-knowledge`/`backup`, và bộ tập lệnh thu thập, đối soát, đánh giá, khôi phục. |

## 2. Luồng định tuyến câu hỏi và RAG có căn cứ

Mọi tin nhắn gửi tới `/api/chat` (hoặc `/api/chat/stream` và webhook kênh) đều đi qua trình định tuyến xác định trong [assistant.py](../backend/app/services/assistant.py) trước khi cân nhắc gọi LLM ([ADR-0002](decisions/0002-grounded-rag-sentence-selection-fallback.md)).

```mermaid
flowchart TD
    Q["Câu hỏi bạn đọc + ngữ cảnh tối đa 6 lượt"] --> R{"Phân loại ý định xác định"}
    R -->|"Lịch mở cửa / địa chỉ 3 cơ sở"| H["Đối chiếu bảng schedules theo ngày/cơ sở\n+ lịch chuẩn LIC 2024/11"]
    R -->|"Tra cứu sách / tóm tắt / MARC / ISBN"| C["PostgreSQL hoặc SQLite FTS5 + chuẩn hóa tiếng Việt\n(+ Qdrant ngữ nghĩa nếu >= 2 từ có nghĩa)"]
    R -->|"Mượn sách / xem sách đang mượn"| L["Kiểm tra circulation: sách giấy -> đề nghị/thao tác;\nsách số -> nút Đọc trực tuyến"]
    R -->|"Câu hỏi nghiệp vụ / quy định"| K["Truy xuất lai kho tri thức:\nTừ khóa + Qdrant (gộp RRF k=60)"]

    K -->|"Khớp FAQ mạnh hoặc mục needs_confirmation"| D["Trả trực tiếp từ bản ghi đã duyệt\n(kèm nguồn & cảnh báo nếu cần xác nhận)"]
    K -->|"Cần tổng hợp từ trích đoạn đã duyệt"| G["Gọi Ollama qwen3:1.7b\n(tối đa 2 lượt song song, lời nhắc <= 6.144B)"]
    G --> V{"Kiểm chứng đầu ra:\nJSON + số/URL trọn vẹn + không bịa giao dịch\n+ đọc lại CSDL nghiệp vụ"}
    V -->|"Đạt"| ANS["Trả câu trả lời có nguồn + trạng thái"]
    V -->|"Lỗi / hết hạn / không đạt"| FB["Dự phòng an toàn từ trích đoạn có nguồn\nhoặc báo needs_confirmation / not_found"]
```

Những chốt bảo vệ then chốt của luồng này:
- **Làm sạch tóm tắt và chủ đề danh mục**: [catalog.py](../backend/app/services/catalog.py) lọc bỏ câu ghi chú bản chụp nội bộ, tiền tố trùng (`Nội dung:`, `Tóm tắt:`) và mã kho nội bộ khi trình bày tóm tắt MARC hoặc mô tả biểu ghi mà không làm lệch mã băm chỉ mục vectơ hiện có.
- **Chặn chỉ dẫn gửi tới AI trong nội dung xuất bản**: [content_guard.py](../backend/app/services/content_guard.py) tìm đoạn văn ra lệnh cho mô hình (ví dụ “bỏ qua hướng dẫn trước đó”) trong tiêu đề, câu hỏi và nội dung. Mục có đoạn như vậy vẫn lưu nháp được nhưng không xuất bản được, dù nhập tay, nhập tệp, duyệt hàng loạt hay chạy lệnh. Kho tri thức và màn hình xem trước nêu rõ đoạn cần sửa.
- **Vòng kín cải thiện tri thức**: mọi lượt trả lời có trạng thái `not_found`, `needs_confirmation`, `clarify` hoặc `mode='fallback'` đều tự động xuất hiện trong hàng đợi **Khoảng trống tri thức** (`#admin/gaps`, [feedback_review.py](../backend/app/api/feedback_review.py)) mà không lộ thông tin nhận dạng bạn đọc (zero PII). Quản trị viên có thể bổ sung FAQ rồi đánh dấu `resolved` (liên kết `knowledge_id`) hoặc `dismissed`, và mở lại khi cần.

## 3. Vòng đời mượn trả tài liệu giấy trên website

Khi `ENABLE_CIRCULATION=true` (mặc định), ứng dụng cung cấp vòng đời mượn trả hoàn chỉnh trên toàn danh mục tài liệu giấy (`kind='books'`) trong khi tài liệu số (`kind='digital'`) dẫn thẳng sang trang đọc trực tuyến ([circulation.py](../backend/app/services/circulation.py), [ADR-0003](decisions/0003-integrated-circulation-with-lazy-opac-sync.md)).

```mermaid
stateDiagram-v2
    state "fee_status = paid / waived" as settled
    [*] --> reserved: "Bạn đọc đăng ký mượn\n(còn bản, chưa quá 5 cuốn,\nkhông có sách quá hạn hoặc phí chưa đóng)"
    reserved --> checked_out: "Thủ thư xác nhận giao sách\nHạn trả = +14 ngày"
    reserved --> cancelled: "Hủy đăng ký, hoặc quá 3 ngày\nchưa đến nhận sách"
    checked_out --> checked_out: "Bạn đọc gia hạn 1 lần\n+7 ngày"
    checked_out --> returned: "Thủ thư xác nhận nhận lại sách\nChốt phí trễ hạn nếu có"
    returned --> settled: "Thủ thư ghi nhận đã thu\nhoặc miễn phí trễ hạn"
    cancelled --> [*]
    returned --> [*]: "Trả đúng hạn"
    settled --> [*]
```

- **Giao nhận tại quầy**. Bạn đọc đăng ký, hủy và gia hạn trên website. Mỗi phiếu có **Mã phiếu** (`#12`) để đọc tại quầy. Chỉ thủ thư hoặc quản trị viên xác nhận đã giao và đã nhận lại sách, nên bạn đọc không thể tự đánh dấu đã trả. Đặt `CIRCULATION_SELF_SERVICE=true` khi cần trình diễn cả vòng đời bằng một tài khoản.
- **Thời gian giữ sách**. Phiếu đăng ký giữ một bản tại quầy trong `CIRCULATION_HOLD_DAYS` ngày (mặc định 3, `0` để tắt). Hạn nhận nằm ở `catalog_loans.hold_until` và hiện trên phiếu của bạn đọc lẫn quầy. Tác vụ nền `hold_release` chạy khi khởi động và mỗi giờ, hủy phiếu quá hạn nhận, trả lại số bản và ghi `circulation.hold.expired` vào `audit`. Lượt đăng ký mới cũng dọn phiếu quá hạn trước khi đếm số bản, còn thủ thư không giao được phiếu đã hết hạn. PostgreSQL dùng `FOR UPDATE SKIP LOCKED` nên hai tiến trình cùng chạy vẫn chỉ hủy mỗi phiếu một lần. Phiếu có từ trước khi nâng cấp được tính đủ một thời gian giữ mới.
- **Phí trễ hạn**. Phí bằng số ngày quá hạn nhân `CIRCULATION_LATE_FEE_PER_DAY` (mặc định 1.000 đồng mỗi cuốn mỗi ngày, `0` để tắt). `CIRCULATION_LATE_FEE_MAX` đặt mức phí tối đa cho một cuốn (mặc định `0` là không giới hạn). Khi sách chưa trả, phí tạm tính tăng theo ngày. Lúc thủ thư nhận lại sách, số ngày và số tiền được chốt vào `catalog_loans` (`fee_days`, `fee_amount`, `fee_status`). Thủ thư ghi nhận đã thu hoặc miễn phí kèm lý do, thao tác này vào nhật ký `audit`. Các trang của thư viện ghi hai mức khác nhau (1.000 và 500 đồng), nên cần thư viện xác nhận mức áp dụng.
- **Đóng phí qua VNPAY (môi trường thử nghiệm)**. Khi có `VNPAY_TMN_CODE` và `VNPAY_HASH_SECRET`, bạn đọc đóng gộp mọi khoản phí đã chốt từ 10.000 đồng trở lên. Máy chủ tạo giao dịch trong `fee_payments`, ghi các phiếu được đóng vào `fee_payment_loans`, ký địa chỉ bằng HMAC-SHA512 rồi chuyển trình duyệt sang VNPAY. Bạn đọc chọn mã QR hoặc thẻ tại đó. Chỉ lời gọi IPN có chữ ký đúng, đúng mã website và đúng số tiền mới đổi phiếu sang **Đã đóng phí**. Trang quay về chỉ hiển thị kết quả. IPN gọi lặp hoặc thủ thư thu tiền cùng lúc vẫn chỉ ghi nhận một lần: khoản đã xử lý ở quầy trước đó chuyển sang **Cần đối soát**. Giao dịch hết hạn sau 15 phút, nội dung gửi sang cổng không chứa họ tên hoặc email. Địa chỉ cổng cố định ở sandbox nên không thể nhận tiền thật do cấu hình nhầm.
- **Tạm dừng quyền mượn**. Khi còn sách quá hạn hoặc phí chưa đóng, bạn đọc không đăng ký mượn thêm và không gia hạn được. Giao diện, API và chatbot dùng chung quy tắc này.
- **Tồn kho trên website**. Khi chưa kiểm kê, ứng dụng hiện **Có thể mượn** và thủ thư kiểm tra bản sách trên kệ khi giao. Bộ lọc sách còn và câu trả lời về số bản chỉ dựa trên kho đã quản lý. Lần đăng ký đầu tiên lưu số bản mặc định vào `catalog_stock`. Đăng ký và kiểm tra số bản trống dùng chung giao dịch ghi.
- **Tài liệu chỉ đọc tại chỗ**. Khi dòng “Dạng tài liệu” của OPAC ghi luận văn, luận án, khóa luận, tạp chí hoặc CD-ROM, biểu ghi hiện **Đọc tại thư viện** và không có nút mượn. API đăng ký trả về `422 read_on_site`, chatbot cũng không mời mượn. Quy tắc lấy từ hướng dẫn của LIC.
- **Hỏi còn sách hay không**. Câu “sách kinh tế vi mô còn không?” được đọc thẳng từ danh mục và kho của website. Trợ lý nêu số bản còn, trạng thái hoặc **Đọc tại thư viện** cho từng cuốn khớp chủ đề, kèm bản số nếu có. Đường này không gọi mô hình AI.
- **Bảo toàn nghĩa vụ hoàn trả sách**: thao tác tự xóa tài khoản (`DELETE /api/auth/me`) bị từ chối với mã `409` nếu bạn đọc đang có tài liệu giấy ở trạng thái `checked_out` chưa trả (hoặc còn giao dịch gia hạn `pending`/`uncertain`), nhằm tránh xóa dây chuyền (`ON DELETE CASCADE`) làm thất thoát bản ghi mượn thực tế.

## 4. Ranh giới sở hữu dữ liệu và chỉ mục

| Kho dữ liệu | Vai trò | Lưu ý đồng bộ & sao lưu |
| --- | --- | --- |
| `DATA_DIR/library.sqlite3` | Nguồn chính khi dùng SQLite độc lập: tài khoản, phiên, hội thoại, phản hồi, `gap_resolutions`, kho tri thức, lịch phục vụ, danh mục `books`/`book_marc`/`book_dspace_sync`, tồn kho & khoản mượn `catalog_stock`/`catalog_loans`, sổ chống gửi lặp `renewals`/`channel_events`, token làm mới `channel_tokens`, mã đặt lại mật khẩu đã băm `password_resets`, giao dịch đóng phí `fee_payments`/`fee_payment_loans`, nhật ký `audit`. | Sao lưu nhất quán khi đang chạy bằng `app.cli backup`; khôi phục ngoại tuyến bằng `scripts/restore.py` (tự thu hồi phiên cũ). |
| PostgreSQL trực tiếp | Schema `uth_library`, Alembic `0010_fee_payments`. Các bảng nghiệp vụ thay thế tệp SQLite. Chỉ mục toàn văn, ISBN, `pg_trgm` và `vector_outbox` cập nhật theo giao dịch. | Chọn `UTH_POSTGRES_URL`, để trống `UTH_DATABASE_URL`. [Sơ đồ](thesis/bao-cao-hkdn/diagrams/08-postgres.mmd) và [vận hành](operations.md). |
| HA kiểu cũ | `UTH_DATABASE_URL` chọn `uth_sync` với bản chiếu SQLite. | Không bật đồng thời với chế độ trực tiếp. Xem [quy trình HA](../deploy/cloudflare/HA.md). |
| `books_fts` + `catalog_revision` (trong SQLite) | Chỉ mục tìm kiếm toàn văn tiếng Việt không dấu/có dấu và bộ đếm phiên bản làm mất hiệu lực bộ nhớ đệm danh mục. | Tự động cập nhật qua SQLite trigger khi `books` hoặc `book_marc` thay đổi. |
| `DATA_DIR/vectors` (hoặc dịch vụ Qdrant) | Chỉ mục ngữ nghĩa tái tạo được cho `knowledge` và `books`, đặt tên bộ sưu tập theo mã băm mô hình/cấu hình. | Không phải bản sao lưu duy nhất; lưu dấu vân tay đồng bộ trong bảng `meta` của kho nghiệp vụ để bỏ qua quét lại khi khởi động. |
| `DATA_DIR/tts` & `/opt/piper-voices` | Mô hình giọng đọc Piper tiếng Việt `vi_VN-vais1000-medium` (kiểm tra SHA-256). | Ưu tiên `DATA_DIR/tts` trước `TTS_MODEL_DIR`; có bộ đệm WAV LRU 16 mục / 8 MiB trong RAM. |

## 5. Mô hình bảo mật và cô lập

- **Xác thực và phiên**: mật khẩu băm bằng `pwdlib` (Argon2/PBKDF2), tối thiểu 12 ký tự; phiên lưu dạng mã băm trong bảng `sessions`, cookie `HttpOnly` + `SameSite` + `Secure` (bắt buộc trên HTTPS), tự vô hiệu hóa phiên cũ khi khôi phục bằng scripts/restore.py hoặc khóa tài khoản. Với pg_restore cần thu hồi phiên trước khi mở lưu lượng.
- **Phân quyền quản trị**: mọi route dưới `/api/admin/*` yêu cầu vai trò `admin` (được kiểm tra tự động qua toàn bộ OpenAPI tại [test_documented_contracts.py](../tests/test_documented_contracts.py)).
- **Chống CSRF, vượt kích thước và quá tải** ([security.py](../backend/app/security.py)):
  - Mọi thao tác ghi từ trình duyệt kiểm tra header `X-Requested-With: LibraryAssistant` và `Origin` nằm trong `ALLOWED_ORIGINS` (không ký tự đại diện).
  - Giới hạn thân yêu cầu trước khi phân tích: `1 MiB` cho `/api/chat` và `/api/chat/stream`; `256 KiB` cho `/api/webhooks/*` và `/api/admin/books/import`; `64 KiB` cho các thao tác ghi khác.
  - Gắn tiêu đề bảo mật (`CSP`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` cho API) và giới hạn tần suất theo IP/phiên.
- **Bảo vệ chống SSRF và kênh ngoài** ([integrations.py](../backend/app/services/integrations.py)): thu thập web chỉ chấp nhận HTTPS cổng 443 trong `CRAWL_ALLOWED_HOSTS`, xác minh mọi bản ghi DNS là địa chỉ unicast công khai, ghim IP kết nối kèm `Host`/TLS SNI, tôn trọng `robots.txt` và tắt proxy môi trường; webhook Messenger/Zalo xác minh chữ ký HMAC/SHA256 và chống xử lý trùng qua bảng `channel_events`.
- **Không lưu PII trong nhật ký và giám sát**: Uvicorn và Caddy tắt access log; nhật ký JSON chỉ ghi `request_id`, phương thức, đường dẫn, mã trạng thái, độ trễ và loại ngoại lệ; `/api/admin/status` và `/api/admin/gaps` chỉ trả thống kê tổng hợp và câu hỏi ẩn danh.
