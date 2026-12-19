# Kiểm toán chất lượng dữ liệu danh mục và phân tích tác động tới chatbot (19/12/2026)

> **Cảnh báo phạm vi dữ liệu:** Báo cáo này ghi nhận kết quả kiểm toán **chỉ đọc (read-only, 0 lời gọi mạng)** trên **dữ liệu mẫu được theo dõi trong kho mã nguồn (`data/**`)** — chỉ gồm **1 biểu ghi sách mẫu** tại `data/faq/catalog.json` (cùng các tệp phi danh mục sách như 5 gói FAQ và 1 bảng kiểm kê nguồn LIC) — và các bộ dữ liệu kiểm thử tổng hợp (synthetic fixtures). Kết quả này **KHÔNG đại diện cho kho ~27.969 đầu sách production SQLite cục bộ** (`22.401` OPAC + `5.568` DSpace, `docs/validation/2026-11-15-marc-integration.json` và `docs/dspace-import.md`). Không chỉnh sửa dữ liệu thật, không chạy trình thu thập, không gửi yêu cầu tới OPAC/DSpace/LIC và không thêm tính năng người dùng mới.

- **Ngày ghi nhận:** 19/12/2026
- **Nhánh / Mốc nền:** `feat/catalog-quality-defense-20261219` (từ commit `04a9969`)
- **Trọng tâm kỹ thuật theo thứ tự ưu tiên bắt buộc:**
  1. **Bảo mật (Security)** — bảo đảm kiểm toán chỉ đọc tuyệt đối, không mở kết nối mạng, phát hiện URL độc hại/SSRF và thực thể HTML chưa giải mã.
  2. **Độ chính xác & bám nguồn trích dẫn của chatbot (Accuracy & Citation Grounding)** — phát hiện trùng biểu ghi, thiếu/sai trường trọng yếu, URL hỏng định dạng, phân loại sai sách giấy vs tài liệu số và lỗi bảng mã/mojibake gây trả lời sai hoặc rớt trích dẫn.
  3. **Tốc độ phản hồi (Speed — TTFT & tổng độ trễ)** — phát hiện phình bản ghi trùng lặp, thiếu trường lọc, trường vượt giới hạn `BookInput` và văn bản rác buộc làm sạch lúc truy vấn.

---

## 1. Kiểm toán chất lượng dữ liệu danh mục (chỉ đọc)

### 1.1 Kiểm kê đầy đủ `data/**` và đối chiếu lược đồ

Kiểm tra toàn bộ tệp dữ liệu được theo dõi dưới `data/**` trong kho mã nguồn cho thấy chỉ có **duy nhất 1 tệp danh mục thư mục mẫu** (`data/faq/catalog.json`, 1 bản ghi); các tệp còn lại là gói tri thức FAQ (`KnowledgeInput`) hoặc bảng kiểm kê trang web LIC:

| Đường dẫn trong repo | Loại lược đồ | Số bản ghi | Thuộc danh mục sách? | Ghi chú kiểm kê |
|---|---|---:|---|---|
| `data/faq/catalog.json` | `catalog_json` (`BookInput`) | 1 | **Có (mẫu khởi đầu)** | 1 biểu ghi OPAC mẫu: *“10 năm Olympic cơ học toàn quốc 1989 - 1998”*, `kind="books"`, `intItemId=1967`, `checked_at="2026-10-28"`, `published=true`. |
| `data/faq/library.json` | `faq_json` (`KnowledgeInput`) | 17 | Không (FAQ khởi đầu) | Hỏi đáp dịch vụ thư viện; công cụ kiểm toán bỏ qua khi quét thư mục danh mục. |
| `data/faq/public-library-2026-10-31.json` | `faq_json` (`KnowledgeInput`) | 10 | Không (FAQ công khai) | 10 mục rà soát ngày 31/10/2026. |
| `data/faq/public-library-2026-11-01.json` | `faq_json` (`KnowledgeInput`) | 4 | Không (FAQ công khai) | 4 mục rà soát ngày 01/11/2026. |
| `data/faq/public-library-2026-11-12.json` | `faq_json` (`KnowledgeInput`) | 3 | Không (FAQ công khai) | 3 mục đối chiếu LIC ngày 12/11/2026. |
| `data/faq/public-library-2026-12-16.json` | `faq_json` (`KnowledgeInput`) | 10 | Không (FAQ công khai) | 10 câu hỏi thực tế ngày 16/12/2026 (tổng 5 tệp FAQ = **44 mục**). |
| `data/documents/lic-source-manifest-2026-10-31.json` | `lic_manifest` | 32 | Không (bảng kiểm kê LIC) | 32 URL ứng viên LIC (`30` `collected`, `2` `failed`), kèm 1 khối siêu dữ liệu PDF 33 trang. Chỉ kiểm toán khi truyền tường minh qua `--input`. |

Công cụ kiểm toán nội bộ `scripts/audit_catalog_quality.py` (chỉ dùng thư viện chuẩn Python, 0 phụ thuộc ngoài, 0 lời gọi mạng) hỗ trợ 6 lược đồ dữ liệu hiện hành của hệ thống:

| Lược đồ | Định dạng đầu vào trong hệ thống | Quy tắc chuẩn hóa đối chiếu mã nguồn |
|---|---|---|
| `catalog_json` | Mảng JSON hoặc đối tượng bọc `{books\|records\|items\|catalog\|data}` (`data/faq/catalog.json`) | Đối chiếu giới hạn `BookInput` trong `backend/app/services/catalog.py`. |
| `opac_listing` | `catalog-listings.jsonl` (`scripts/import_opac.py`) | Nhóm `32`, `11-7` → `digital`; nhóm `1, 3, 9, 10, 23, 36` → `books` (`backend/app/services/opac_catalog.py`). |
| `opac_marc` | `records/<id>.json` (`scripts/enrich_opac_marc.py`) | Đọc các trường MARC `020, 050, 082, 090, 100, 110, 245, 260, 264, 300, 520, 650, 653, 700, 856`. |
| `dspace_snapshot` | `records/<uuid>.json` (`scripts/import_dspace.py`, `scripts/reconcile_dspace.py`) | Đọc `dc.*`, `creativework.keywords`, loại tiền tố hướng dẫn `GVHD`/`CBHD`/`Người hướng dẫn` (`backend/app/services/dspace_catalog.py`). |
| `sqlite_catalog` | `library.sqlite3` (`books_discovery` / `books`) | Mở bắt buộc bằng URI `?mode=ro` + `PRAGMA query_only = ON`, không ghi WAL/SHM. |
| `lic_manifest` | `data/documents/lic-source-manifest-*.json` | Kiểm toán URL, bảng mã và trạng thái thu thập khi chỉ định trực tiếp qua `--input`. |

### 1.2 Kết quả kiểm toán thực đo trên dữ liệu mẫu trong repo

Chạy trực tiếp `scripts/audit_catalog_quality.py` bằng trình thông dịch `D:/Github/Group4-HKDN/backend/.venv/Scripts/python.exe` trên kho mã nguồn hiện tại (chỉ xuất ra `stdout`, không ghi tệp tạm vào repo):

| Lệnh chạy thực tế | Phạm vi (`dataset_scope`) | Tệp kiểm toán / Bỏ qua | Tổng bản ghi | Bản ghi sạch | Bị ảnh hưởng | Tỷ lệ sạch | Số phát hiện (Sec / Acc / Spd) | Thời gian chạy | SHA-256 đầu vào |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| `--input data/faq/catalog.json --format json` | `repo_sample_data` | 1 / 0 | 1 | 1 | 0 | 100,00% | `0` (`0 / 0 / 0`) | 2,049 ms | `caa0f4a1d9f8f1df...` |
| `--input data/faq/catalog.json --format markdown` | `repo_sample_data` | 1 / 0 | 1 | 1 | 0 | 100,00% | `0` (`0 / 0 / 0`) | 2,203 ms | `caa0f4a1d9f8f1df...` |
| `--input data --format json` | `repo_sample_data` | 1 / 6 | 1 | 1 | 0 | 100,00% | `0` (`0 / 0 / 0`) | 11,422 ms | `caa0f4a1d9f8f1df...` |
| `--input data/documents/lic-source-manifest-2026-10-31.json --format json` | `repo_sample_data` | 1 / 0 | 32 | 30 | 2 | 93,75% | `2` (`0 / 2 / 0`) | 3,432 ms | `cdd19487d699f0b4...` |

Chi tiết 2 phát hiện khi kiểm toán tường minh `data/documents/lic-source-manifest-2026-10-31.json`:
- `source-17` (`https://lic.ut.edu.vn/nghiep-vu-thu-vien/`): `rule="missing_title"`, `subrule="manifest_failed_source"`, `priority="accuracy"`, `severity="medium"` (thu thập thất bại, `status="failed"`, không có tiêu đề).
- `source-20` (`https://lic.ut.edu.vn/phat-trien-tai-nguyen-thong-tin/`): `rule="missing_title"`, `subrule="manifest_failed_source"`, `priority="accuracy"`, `severity="medium"` (thu thập thất bại, `status="failed"`, không có tiêu đề).
- Không có lỗi bảng mã (`encoding=0`): mục `#31` chứa tiếng Việt tổ hợp NFD (`vận`) được chấp nhận đúng với **0 báo động giả**.

### 1.3 Danh mục quy tắc kiểm toán và phạm vi bao phủ kiểm thử tổng hợp

| Nhóm kiểm tra (`category`) | Quy tắc (`rule`) | Ưu tiên | Độ nghiêm trọng | Nội dung phát hiện |
|---|---|---|---|---|
| `urls` (Bảo mật & định dạng) | `unsafe_url`, `malformed_url` | Security / Accuracy | `high` | Chặn lược đồ `javascript:`, `data:`, `file:`, `ftp:`, thông tin đăng nhập nhúng, `localhost`/IP nội bộ/link-local SSRF, ký tự điều khiển/`<>\`, khoảng trắng, URL giữ chỗ (`placeholder`, `n/a`), URL tương đối, thiếu host, cổng sai. Kiểm tra cả `source_url` lẫn MARC `856 $u`. |
| `duplicates` | `duplicate_isbn`, `duplicate_title_author`, `duplicate_source_url` | Accuracy | `high` / `medium` | Chuẩn hóa ISBN-10/ISBN-13 (quy đổi tương đương ISBN-10 ↔ ISBN-13, cắt hậu tố ISBD); chuẩn hóa nhan đề + tác giả tiếng Việt NFC/NFD, `đ`/`Đ`, bỏ dấu thanh, giữ `C++`/`C#`; trùng `source_url` chuẩn hóa. |
| `missing_fields` | `missing_title`, `missing_author`, `missing_year`, `invalid_year`, `missing_source_url`, `missing_kind` | Accuracy | `high` / `medium` | Kiểm tra đủ 5 trường trọng yếu (`title`, `author`, `year`, `source_url`, `kind`); kiểm tra năm không hợp lệ (`< 1450`, `> current_year + 1`, không phải số ASCII); phát hiện DSpace chỉ có tên GVHD/CBHD bị rỗng `author`. |
| `kind_classification` | `kind_mismatch`, `invalid_kind` | Accuracy | `high` | Phát hiện hai chiều: `books` nhưng có tín hiệu số (DSpace URL, `.pdf`/`.epub`, `ebook`, `tài liệu số`, `đọc trực tuyến`, MARC `856` toàn văn) và `digital` nhưng có tín hiệu sách giấy (`sách giấy`, `bản in`, `print only`, ký hiệu xếp giá, `holdings`, MARC `300` số trang/kích thước). Không báo nhầm sách giấy viết về chủ đề “thư viện số”. |
| `encoding` | `encoding_error`, `parse_error` | Security / Accuracy | `high` / `medium` | Ký tự thay thế `U+FFFD`, lone surrogate, ký tự điều khiển, mojibake UTF-8/Latin-1/CP1252, thực thể HTML chưa giải mã (`priority="security"`), byte UTF-8 hỏng và dòng JSONL lỗi cú pháp. 0 lỗi giả trên tiếng Việt NFC/NFD và ngoặc kép `«...»`. |
| `speed_hygiene` | `speed_oversized_field`, `speed_dirty_text` | Speed | `low` | Trường vượt giới hạn `BookInput` (`title > 500`, `author > 300`, `subjects > 1000`, `description > 8000`, `source_url > 1000`); câu tuyên bố bản chụp OPAC (`Metadata được đọc trực tiếp từ bản ghi...`) và thẻ HTML thô gây tốn CPU lọc lúc truy vấn. |

**Lệnh tái lập kiểm toán (chỉ đọc):**

```powershell
# Kiểm toán mẫu danh mục mặc định trong repo (Markdown hoặc JSON)
D:/Github/Group4-HKDN/backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/faq/catalog.json --format json
D:/Github/Group4-HKDN/backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/faq/catalog.json --format markdown

# Quét thư mục data/ (tự bỏ qua các tệp FAQ / manifest không phải danh mục sách)
D:/Github/Group4-HKDN/backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data --format json

# Kiểm toán tường minh manifest LIC hoặc gói dữ liệu cục bộ, trả mã thoát 1 nếu có lỗi mức high
D:/Github/Group4-HKDN/backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/documents/lic-source-manifest-2026-10-31.json --format json --fail-on high
```

---

## 2. Truy vết tác động của từng lỗi dữ liệu lên chatbot (Bảo mật → Độ chính xác → Tốc độ)

Mỗi nhóm lỗi dữ liệu trong danh mục được đối chiếu trực tiếp với các nhánh xử lý đang chạy trong mã nguồn (`backend/app/services/*`, `backend/app/api/*`, `frontend/src/*`).

### 2.1 Ưu tiên 1 — Bảo mật (Security)

| Lỗi dữ liệu | Nhánh mã nguồn chịu tác động | Hậu quả đối với an toàn hệ thống |
|---|---|---|
| **`unsafe_url`** (`javascript:`, `data:`, `file:`, `ftp:`, thông tin đăng nhập nhúng, `localhost`/IP nội bộ, ký tự `<>\` hoặc điều khiển) | `KnowledgeInput.safe_url` (`backend/app/services/knowledge.py`), `BookInput.source_value` (`backend/app/services/catalog.py`), `is_opac_detail_url` (`backend/app/services/opac_availability.py`), `_valid_https_url` (`backend/app/api/channels.py`), `safeUrl` + `ExternalLink` (`frontend/src/services/chatApi.js`, `frontend/src/components/UI.jsx`, `frontend/src/utils/safeMarkdown.jsx`) | Dù API nhập chính thức chặn URL ngoài `https://`, nếu dữ liệu bẩn đi vào từ bản chụp ngoài luồng hoặc bản SQLite chưa kiểm toán: (a) có thể làm lọt liên kết nội bộ/SSRF, URL mang mật khẩu nhúng hoặc liên kết `http://` không mã hóa (lưu ý `frontend/src/services/chatApi.js:safeUrl()` hiện chấp nhận cả `http:` lẫn `https:`, rộng hơn quy tắc chỉ `https:` của backend); (b) bị `_valid_https_url` hoặc `ExternalLink` âm thầm vô hiệu hóa thành văn bản thường làm mất đường dẫn đối chiếu nguồn. |
| **Thực thể HTML chưa giải mã (`html_entity`), thẻ HTML thô (`raw_html_markup`) và ký tự điều khiển / lone surrogate (`control_char`, `lone_surrogate`)** | `SafeMarkdown` (`frontend/src/utils/safeMarkdown.jsx`), `_canonical_security_text` / `_neutralize_prompt_tags` / `_has_prompt_injection` (`backend/app/services/llm_service.py`), tuần tự hóa JSON/SSE (`backend/app/api/chat.py`) | Dù giao diện không dùng `dangerouslySetInnerHTML` và `llm_service.py` có lớp trung hòa thẻ prompt, văn bản danh mục chứa thẻ HTML/ký tự điều khiển/surrogate làm bẩn đầu vào ngữ cảnh RAG (nguy cơ chèn chỉ thị gián tiếp qua trường `description` hoặc `marc_summary`) và có thể gây lỗi mã hóa UTF-8 khi phát luồng SSE hoặc xuất báo cáo. |
| **Rủi ro ghi nhầm hoặc gọi mạng khi kiểm toán** | `scripts/audit_catalog_quality.py` | Công cụ kiểm toán khóa cứng chế độ chỉ đọc: 0 import mạng/HTTP/subprocess (đã kiểm tra bằng AST), test monkeypatch `socket` xác nhận `0` lời gọi socket, SQLite mở bằng `?mode=ro` + `PRAGMA query_only = ON`, và từ chối ghi báo cáo đè lên tệp đầu vào hoặc các tệp `-wal`/`-shm`/`-journal`. |

### 2.2 Ưu tiên 2 — Độ chính xác câu trả lời & bám nguồn trích dẫn (Accuracy & Citation Grounding)

| Lỗi dữ liệu | Nhánh mã nguồn chịu tác động | Hậu quả đối với câu trả lời và trích dẫn |
|---|---|---|
| **Trùng biểu ghi** (`duplicate_isbn`, `duplicate_title_author`, `duplicate_source_url`) | `books.source_url UNIQUE` (`backend/app/database/connection.py`), `find_sibling_editions()` (`backend/app/services/catalog.py`), `_format_edition_choices()` & `_try_circulation_assist()` (`backend/app/services/assistant.py`), `unique_topic_match()` (`backend/app/services/advanced_search.py`), `_fuse_hybrid_results()` (`catalog.py`) | Ràng buộc `UNIQUE` chỉ chống trùng `source_url`; cùng 1 đầu sách vẫn trùng khi có nhiều `intItemId` OPAC hoặc xuất hiện ở cả OPAC và DSpace (bảng `books` chưa có cột `isbn`). Hậu quả: (1) `unique_topic_match()` yêu cầu `len(hits) == 1` nên chỉ cần 1 bản trùng sẽ mất câu trả lời trực tiếp; (2) `_try_circulation_assist()` nhánh `len(matches) == 1` bị đẩy sang nhánh nhiều kết quả `clarify` thay vì hiện thẻ mượn trực tiếp; (3) `_format_edition_choices()` liệt kê các mục trùng nhau và `_fuse_hybrid_results()` bị bản trùng chiếm mất suất Top-5. |
| **Thiếu / sai trường trọng yếu** (`missing_title`, `missing_author`, `missing_year`, `invalid_year`, `missing_source_url`, `missing_kind`) | `book_metadata()` & `_available_metadata_fields()` (`assistant.py`), `filter_and_sort_books()` (`catalog.py`), `filter_records()` (`advanced_search.py`), `extract_edition_year_followup()` (`catalog.py`), `normalize_snapshot()` (`dspace_catalog.py`) | Thiếu `author`/`year`/`description`/`marc_summary` khiến `book_metadata()` phải hạ trạng thái từ `answered` xuống `needs_confirmation` (giữ an toàn không bịa nhưng giảm tỷ lệ giải đáp dứt điểm). Thiếu `year` 4 chữ số khiến `filter_and_sort_books()` loại thẳng bản ghi khi lọc `year_from`/`year_to` và ngăn phân biệt ấn bản theo năm (`"bản 2008"`). Bản ghi DSpace chỉ ghi `GVHD`/`CBHD` bị `dspace_catalog.py` lọc bỏ vai trò hướng dẫn dẫn đến rỗng `author`. Thiếu trường trong `description`/`subjects` khiến `filter_records()` loại bỏ bản ghi khi người dùng lọc theo ngôn ngữ, nhà xuất bản, cơ sở hoặc loại tài liệu. |
| **URL hỏng định dạng** (`malformed_url`) | `book_opac_id()` & `lookup_book_by_opac_id()` (`catalog.py`), `_format_opac_link()` & `_markdown_link()` (`assistant.py`), `_valid_https_url()` (`channels.py`), `ExternalLink` (`UI.jsx`) | Làm hỏng nhận diện mã OPAC (`intItemId=...`), khiến tra cứu trực tiếp theo mã OPAC thất bại, làm vỡ liên kết trích dẫn Markdown trong chatbot và mất liên kết nguồn trên kênh Messenger/Zalo lẫn giao diện web. |
| **Phân loại sai tài liệu giấy vs tài liệu số** (`kind_mismatch`, `invalid_kind`) | `build_book_circulation()`, `attach_circulation()`, `reserve_book()` (`backend/app/services/circulation.py`); `_try_circulation_assist()`, `book_metadata()` (`assistant.py`); `_fts_fetch(..., kind=...)` (`catalog.py`) | `kind` (`'books'` vs `'digital'`) điều khiển trực tiếp logic nghiệp vụ: (a) **Tài liệu số bị gán `kind='books'`** → bị lọt khỏi câu hỏi tìm ebook (`search_books_with_status(..., kind='digital')`), và `reserve_book()` cho phép tạo khoản đăng ký mượn bản giấy + trừ tồn kho cho một tệp số; (b) **Sách giấy bị gán `kind='digital'`** → chatbot phát thẻ `read_online` (**Đọc trực tuyến**), trả lời sai “là tài liệu số”, còn `reserve_book()` chặn mượn giấy bằng HTTP `422` (`code='digital_read_online'`). |
| **Lỗi bảng mã / mojibake** (`encoding_error`) | `books_fts` (`unicode61 remove_diacritics 2`, `_sql_fold` trong `connection.py`), `normalize_catalog()` (`catalog.py`), `normalize()` (`rag_service.py`) | Chuỗi mojibake (ví dụ `GiÃ¡o trÃ¬nh`, `TÃ i liá»‡u`) sau `NFD` và bỏ dấu không khớp từ khóa tiếng Việt chuẩn trong cả `books_fts` lẫn `keyword_search`, gây bỏ sót kết quả (`not_found` giả), hỏng văn bản trích dẫn hiển thị cho bạn đọc và phá vỡ tách từ con (subword) của mô hình nhúng MiniLM INT8. |

### 2.3 Ưu tiên 3 — Tốc độ phản hồi (TTFT & tổng độ trễ)

Truy vết vào các đường nóng CPU/SQLite/Qdrant của hệ thống, đối chiếu **chỉ với các mốc đã đo thực tế** trong `docs/validation/**`:

| Cơ chế lỗi dữ liệu gây chậm | Đường mã nguồn nóng | Số liệu nền đã đo thực tế trong `docs/validation/**` |
|---|---|---|
| **Phình kích thước do bản ghi trùng lặp** (`duplicate_bloat_records` / `duplicate_bloat_pct`) | Tăng số dòng `books_fts`, tăng tập ứng viên duyệt qua `_rank_keyword_rows()` (`catalog.py`), `filter_records()` (`advanced_search.py`), và tăng số đoạn vectơ trong `compact_book_chunks()` (`rag_service.py`) | Trên **27.969 đầu sách** (`docs/validation/2026-11-26-wave2-model-activation.json`), tổng điểm Qdrant giảm từ `136.690` xuống `74.538` (`-45,47%` điểm, gồm `74.378` đoạn sách + `160` đoạn FAQ; riêng namespace `books` giảm từ `136.512` xuống `74.378` đoạn) và dung lượng đĩa giảm `-57,64%` (`861,68 MB` → `364,98 MB`); dựng lại toàn bộ chỉ mục (`--namespace all`, `28.003` nguồn gồm `27.969` sách + `34` FAQ) mất `1.824,678 s` (`~30,4 phút`). Sau đối soát tăng lên `28.155` sách (`docs/validation/2026-12-03-dspace-reconcile.json`), dựng gia tăng mất `65,3 s` (chạy định kỳ vòng 1 mất `31,419 s` trong `2026-12-03-dspace-scheduled-refresh.json`). Với truy vấn rộng `logistics` (`2.359` bản ghi, `docs/validation/2026-12-18-catalog-latency.md`), `filter_records()` chạy tuyến tính trên tập ứng viên (trước tối ưu `132,252–266,098 ms`, sau tối ưu `0,098–12,775 ms`). Trên giao diện chat khách (`docs/validation/2026-12-18-catalog-latency.md`), câu tra cứu `"Tìm 3 cuốn sách tiếng Anh về Logistics"` có trung vị **875 ms** nội bộ / **1.303 ms** qua `junndung.tech` (lần đầu nguội `3.992 ms`), cao hơn nhiều so với câu FAQ `"Thư viện mở cửa lúc mấy giờ?"` (**156 ms** nội bộ / **650 ms** tên miền). |
| **Mojibake / sai chính tả trong dữ liệu làm trượt khớp cụm nhanh** | `_search_phrase_fast()` (`catalog.py`) trả rỗng → rơi xuống `_fts_search_rows()` + `_fts_vocab_by_length()` + `_expand_fuzzy_word()` (`SequenceMatcher`) | Trên danh mục 27.969 sách (`docs/validation/2026-12-03-rag-latency.json`), tra cứu từ khóa đơn lẻ có `p50 = 76,28 ms`, nhưng `p95 = 1.036,07 ms` và `max = 1.158,27 ms` rơi đúng vào nhánh truy vấn rộng (`936,09 ms` với `2.364` kết quả) và nhánh fuzzy typo (`557,15 ms` khi ấm từ vựng, `1.158,27 ms` khi lạnh từ vựng). Tra cứu kết hợp ngữ nghĩa có `p50 = 190,99 ms`, `p95 = 363,12 ms`, `max = 404,42 ms` (sau khi sửa lỗi `MatchAny` trên Qdrant cục bộ giảm `kind=digital` từ `>160.000 ms` xuống `257,09 ms`). |
| **Văn bản rác, HTML thô và trường quá dài** (`speed_dirty_text`, `speed_oversized_field`) | `clean_summary_text()` / `description_content()` (`catalog.py`) chạy regex `_SNAPSHOT_DISCLAIMER` tại thời điểm truy vấn; `sentence_aware_chunks(max_bytes=384)` (`rag_service.py`) đẻ thêm đoạn vectơ; tăng lượng token đưa vào prompt LLM khi rơi vào nhánh RAG | Ở nhánh RAG ấm `qwen3:1.7b` (`docs/validation/2026-12-03-rag-latency.json`, `LLM_CACHE_TTL=0`), mỗi lượt có trung vị `549,97 ms` trên GPU RTX 3060 (`383,69–1.484,01 ms`) và `4.569,78 ms` trên CPU (`3.744,66–6.181,46 ms`); ở chế độ tắt AI/vector (môi trường riêng 27.969 sách + 44 FAQ, `docs/validation/2026-12-17-chat-admin.md`), 60 lượt liên tiếp có trung vị `31,75 ms`, p95 đồng thời tăng từ `55,7 ms` (`c=1`) lên `281,5 ms` (`c=20`). |

> **Giới hạn đo đạc tốc độ:** Delta độ trễ TTFT / p95 **trước và sau khi làm sạch trên đúng kho 27.969 đầu sách production** hiện **chưa đo**, vì đợt làm việc này không sửa đổi dữ liệu thật và không chạy trên bản SQLite production.

---

## 3. Quy trình làm sạch & chuẩn hóa dữ liệu hiện có (trước khi áp dụng lên 27.969 đầu sách production)

Quy trình dưới đây chỉ sử dụng các công cụ nhập/đối soát hiện có trong repo kết hợp với công cụ kiểm toán chỉ đọc `scripts/audit_catalog_quality.py` (không thêm tính năng người dùng mới, không gọi nguồn ngoài khi kiểm toán):

### Bước 1 — Sao lưu bắt buộc & kiểm tra toàn vẹn trước khi đụng dữ liệu

```powershell
# Dừng API nếu đang chạy, sau đó sao lưu SQLite vào thư mục riêng ngoài Git
Push-Location backend
../backend/.venv/Scripts/python.exe -m app.cli backup ../tmp/backup-pre-cleanup
Pop-Location
# Tự kiểm tra công cụ khôi phục trước khi vận hành
backend/.venv/Scripts/python.exe scripts/restore.py --self-test
```

### Bước 2 — Chạy kiểm toán chỉ đọc làm mốc nền (baseline) trên toàn bộ nguồn hiện có

```powershell
# 1. Kiểm toán gói OPAC + ảnh chụp MARC cục bộ trước khi nhập
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py `
  --input backend/runtime/opac-public-20261101/catalog-listings.jsonl backend/runtime/opac-public-20261101/records `
  --dataset-scope local_opac_staging --json-out tmp/audit-opac-before.json --md-out tmp/audit-opac-before.md

# 2. Kiểm toán bản chụp DSpace cục bộ trước khi đối soát
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py `
  --input backend/runtime/uth-dspace/records `
  --dataset-scope local_dspace_staging --json-out tmp/audit-dspace-before.json --md-out tmp/audit-dspace-before.md

# 3. Kiểm toán bản sao SQLite hiện hành ở chế độ chỉ đọc (?mode=ro + PRAGMA query_only = ON)
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py `
  --input tmp/backup-pre-cleanup/library.sqlite3 `
  --dataset-scope local_sqlite_backup --json-out tmp/audit-sqlite-before.json --md-out tmp/audit-sqlite-before.md
```

### Bước 3 — Khắc phục từng nhóm lỗi theo thứ tự Bảo mật → Độ chính xác → Tốc độ

| Nhóm lỗi từ báo cáo JSON/MD | Cách xử lý trên dữ liệu hiện có | Công cụ / Chốt chặn hiện hành |
|---|---|---|
| `unsafe_url` / `malformed_url` | Cách ly ngay bản ghi khỏi gói nhập; chuẩn hóa lại về đúng URL gốc HTTPS (`https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=<id>` hoặc `https://thuvienso.ut.edu.vn/items/<uuid>`); không chấp nhận đường dẫn tương đối, `http://`, IP nội bộ hay ký tự điều khiển. | `stage_pack()` (`scripts/import_opac.py`), `stage_snapshots_with_hashes()` (`scripts/import_dspace.py`), `BookInput.source_value` (`catalog.py`). |
| `encoding_error` (`mojibake`, `control_char`, `lone_surrogate`, `html_entity`) | Chuẩn hóa lại bản xuất nguồn về UTF-8 NFC đúng chuẩn và giải mã thực thể HTML trước khi đóng gói; không nạp chuỗi bị vỡ dấu vào `books` / `books_fts`. | Rà bằng `scripts/audit_catalog_quality.py` cho tới khi `encoding = 0`. |
| `kind_mismatch` / `invalid_kind` | Đối chiếu nhóm OPAC (`32`, `11-7` → `digital`; `1,3,9,10,23,36` → `books`) và MARC `856` / `300`. Với bản ghi đã vào SQLite, sửa cột `kind` qua luồng cập nhật quản trị (`PUT /api/admin/books/{id}`, có kiểm soát phiên bản `revision` và nhật ký `audit`) để tách đúng luồng mượn giấy vs **Đọc trực tuyến**. | `opac_catalog.py`, `dspace_catalog.py`, `PUT /api/admin/books/{id}` (`backend/app/api/catalog.py`). |
| `duplicate_isbn`, `duplicate_title_author`, `duplicate_source_url` | Phân tách rõ **trùng cùng một ấn bản** (chuyển bản kém đầy đủ hơn về nháp `published=0`, giữ bản có MARC `520`/`650` và `source_url` chuẩn; **không xóa cứng** để bảo toàn lịch sử tra cứu và khoản mượn) khỏi **nhiều ấn bản khác năm** (giữ cả hai và bảo đảm điền đủ `year` 4 chữ số để `find_sibling_editions()` phân biệt đúng). | Quy ước rút công bố (`published=0`) giống `reconcile_dspace.py`, bảo toàn khóa ngoại `study_shelf` / `catalog_loans`. |
| `missing_title`, `missing_source_url`, `missing_author`, `missing_year`, `invalid_year` | Bản ghi thiếu `title` hoặc `source_url` bắt buộc cách ly (giống `dspace_catalog.py` đã cách ly 1 bản ghi `missing_title` ngày 03/12/2026). Bổ sung `author`/`year` từ MARC `100/700/260/264` hoặc biểu ghi gốc; với DSpace kiểm tra các mục chỉ ghi `GVHD`/`CBHD`. | `scripts/enrich_opac_marc.py`, báo cáo `rejected` của `import_opac.py` & `import_dspace.py`. |
| `speed_oversized_field`, `speed_dirty_text` | Cắt gọn `subjects` tại dấu `;` trong giới hạn `1.000` ký tự (như `opac_catalog.py` đã thực hiện) và bảo đảm mọi trường nằm trong giới hạn `BookInput`; gỡ câu tuyên bố bản chụp và thẻ HTML thô trước khi lưu vào `description`. | `scripts/audit_catalog_quality.py --fail-on low` khi kiểm tra vệ sinh tốc độ. |

### Bước 4 — Chạy lại xem trước (dry-run) và áp dụng có kiểm soát

```powershell
# OPAC + MARC: xem trước trước khi --apply
backend/.venv/Scripts/python.exe scripts/import_opac.py backend/runtime/opac-public-20261101/catalog-listings.jsonl
backend/.venv/Scripts/python.exe -m scripts.enrich_opac_marc backend/runtime/opac-public-20261101

# DSpace: đối soát gia tăng chỉ đọc trước khi --apply (không chạy thu thập mới khi chỉ rà bản chụp sẵn có)
backend/.venv/Scripts/python.exe scripts/reconcile_dspace.py --skip-collect --output backend/runtime/uth-dspace --publish --report tmp/dspace-reconcile-preview.json
# Hoặc kiểm tra chốt ngưỡng an toàn qua trình điều phối định kỳ
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --config scripts/schedule/dspace-refresh.config.example.json --dry-run-only
```

Chỉ chạy `--apply` sau khi báo cáo xem trước không còn lỗi mức `high` và đã rà ngưỡng rút/loại bản ghi.

### Bước 5 — Hậu kiểm kiểm toán, dựng lại chỉ mục và đo lại Before/After

```powershell
# 1. Hậu kiểm dữ liệu SQLite sau làm sạch (kỳ vọng security=0, accuracy/speed giảm rõ rệt)
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input backend/runtime/library.sqlite3 --fail-on high --json-out tmp/audit-sqlite-after.json --md-out tmp/audit-sqlite-after.md

# 2. Dừng API, dựng lại chỉ mục sách Qdrant (books_fts tự đồng bộ qua trigger SQLite)
Push-Location backend
../backend/.venv/Scripts/python.exe -m app.cli index --namespace books
Pop-Location

# 3. Đo lại chất lượng bám nguồn & độ trễ sau làm sạch
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-after.json --markdown tmp/rag-after.md
backend/.venv/Scripts/python.exe scripts/benchmark_isolated.py --output tmp/load-after.json
```

---

## 4. Chỉ số đo lường Trước / Sau (Before / After) & Trạng thái chỉ đọc của `scripts/defense.py`

### 4.1 Bảng đo lường Trước / Sau thực đo trong đợt này

| Hạng mục đo | Trước (Baseline `04a9969`) | Sau (nhánh hiện tại) | Nguồn xác minh |
|---|---:|---:|---|
| Công cụ kiểm toán danh mục chỉ đọc (`scripts/audit_catalog_quality.py`) | 0 công cụ / 0 quy tắc | 1 công cụ stdlib-only, 6 nhóm quy tắc (Security > Accuracy > Speed), 6 lược đồ | Chạy trực tiếp `--help`, JSON, Markdown |
| Số ca kiểm thử tự động kiểm toán (`tests/test_catalog_quality_audit.py`) | 0 | **76 đạt** (`2,24 s`, gồm kiểm thử hồi quy ngoặc `«Đánh giá»`, `XÃ–PHƯỜNG`, JSON hỏng `pass_rate_pct=0,0%`, ISBN ISBD) | `pytest -ra tests/test_catalog_quality_audit.py` |
| Tổng hợp kiểm thử liên quan (`audit` + `defense` + `contribution_policy` + `catalog` + `catalog_fields` + `dspace_catalog`) | **130 đạt** trên 5 tệp sẵn có (gồm `test_defense.py`: 2, `test_contribution_policy.py`: 6; 0 lỗi, 1 cảnh báo Starlette `httpx`) | **206 đạt** (`+76` ca mới), 0 lỗi (`41,48 s`, 1 cảnh báo Starlette `httpx` có sẵn) | `pytest -q ...` |
| Kiểm tra tĩnh & định dạng (`ruff check`, `ruff format --check`, `check_contributions.py`) | Đạt nền | Đạt 100%, `0` lỗi, `check_contributions.py` thoát `0` | Chạy trực tiếp công cụ lint |
| **Bộ dữ liệu mẫu bẩn → sạch (`dirty.json` → `cleaned.json`, tổng hợp)** | `3` bản ghi, **`6` lỗi** (`accuracy=3`, `speed=3`; `high=2`, `medium=1`, `low=3`), tỷ lệ sạch **`33,33%`**, phình trùng lặp **`33,33%`** (`1` bản ghi), văn bản rác **`1`** | `2` bản ghi, **`0` lỗi** (`0 / 0 / 0`), tỷ lệ sạch **`100,00%`**, phình trùng lặp **`0,00%`**, văn bản rác **`0`** | Đo trực tiếp bằng `audit_inputs()` trên fixture trong `tests/test_catalog_quality_audit.py` |
| Tỷ lệ báo động giả trên tiếng Việt sạch (NFC & NFD) | Chưa có công cụ | **0 lỗi giả (`100,00%` sạch)** | Kiểm thử `test_clean_vietnamese_nfc_and_nfd_produce_zero_findings` |
| Thông lượng kiểm toán trên 200 bản ghi tổng hợp (`perf200.json`) | Chưa có công cụ | **`42,122 ms`** (**`4.748,1` biểu ghi/giây**, `0` lỗi) | Đo trực tiếp bằng `audit_inputs()` |
| Kiểm toán mẫu repo `data/faq/catalog.json` | Chưa đo | `1/1` sạch (`100,00%`), `0` lỗi, `2,049 ms` (JSON) / `2,203 ms` (MD), `0` lời gọi mạng | Chạy trực tiếp CLI |
| Kiểm toán thư mục `data/` | Chưa đo | `1` tệp danh mục sạch (`0` lỗi), `6` tệp phi danh mục bỏ qua an toàn, `11,422 ms` | Chạy trực tiếp CLI |
| Kiểm toán tường minh `data/documents/lic-source-manifest-2026-10-31.json` | Chưa đo | `30/32` sạch (`93,75%`), `2` lỗi `missing_title` (`source-17`, `source-20`, `status="failed"`), `0` lỗi encoding, `3,432 ms` | Chạy trực tiếp CLI |
| Kiểm toán trên kho **27.969 đầu sách production SQLite** | **Chưa đo** | **Chưa đo** (ngoài phạm vi kho mã nguồn; chạy theo Bước 2 Mục 3 trên máy có `backend/runtime/library.sqlite3`) | Quy định không đụng dữ liệu thật |
| Delta TTFT / p95 chatbot sau làm sạch trên **27.969 đầu sách production** | Mốc nền tại `docs/validation/2026-12-03-rag-latency.json`, `2026-12-17-chat-admin.md`, `2026-12-18-catalog-latency.md` | **Chưa đo** | Cần chạy lại sau khi áp dụng quy trình Mục 3 trên bản sao cô lập |

### 4.2 Trạng thái hiện tại của `scripts/defense.py` (chỉ đọc, không chỉnh sửa)

`scripts/defense.py` được **giữ nguyên hoàn toàn, không chỉnh sửa** theo đúng phạm vi yêu cầu. Kết quả kiểm tra chỉ đọc trên worktree hiện tại:

- **`pytest -q tests/test_defense.py`:** **2/2 đạt** (xác nhận chỉ sao chép sách `published=1`, cô lập hoàn toàn bảng `users`, và cờ `--tunnel --admin-email` dùng kho riêng `tmp/defense-public` với `COOKIE_SECURE=true`).
- **`scripts/defense.py --help`:** mã thoát `0`, hiển thị đúng 3 tùy chọn CLI: `--catalog CATALOG`, `--tunnel`, `--admin-email ADMIN_EMAIL`.
- **Thử nghiệm `defense.prepare(temp_dir, None)` trên thư mục tạm hệ thống (đã dọn sạch sau khi đo, không để lại `tmp/defense-local` trong worktree):**
  - Tạo SQLite vượt qua `PRAGMA quick_check = ok`.
  - Nạp sẵn **44 mục `knowledge`** (cả **44** đều `published=1`, gồm 17 mục từ `data/faq/library.json` và 27 mục từ 4 gói `data/faq/public-library-*.json`).
  - Bảng `books` có **0** bản ghi khi không truyền `--catalog` (lúc chạy ứng dụng FastAPI thực tế, vòng đời ứng dụng tự gieo 1 sách mẫu từ `data/faq/catalog.json` nếu `books_seeded` chưa có); bảng `users` có **0** bản ghi.
- **Cấu hình môi trường cô lập của `scripts/defense.py`:** khóa cứng `PYTHON_DOTENV_DISABLED=1`, `UTH_DEFENSE_DEMO=1`, `LLM_PROVIDER=none`, `ENABLE_VECTORS=false`, `ENABLE_CIRCULATION_OPAC_SYNC=false`, `CRAWL_INTERVAL_HOURS=0`, chạy loopback `127.0.0.1:18091` (hoặc `18092` khi bật `--tunnel`).
- **Điều kiện thực tế trong worktree này:**
  - `frontend/dist/index.html` **chưa tồn tại** trong worktree — nếu chạy trực tiếp `scripts/defense.py` sẽ dừng ngay với thông báo `Run npm run build in frontend first` (`scripts/defense.ps1` tự gọi `npm run build` nhưng cần môi trường `backend/.venv` cục bộ vốn không nằm trong worktree này).
  - `output/bao-ve/catalog-demo.sqlite3` **chưa tồn tại** trong worktree.

---

## 5. Ghi nhận ngoài phạm vi (không tự sửa) & Giới hạn

Các điểm thực tế sau được phát hiện trong quá trình kiểm tra chỉ đọc nhưng nằm ngoài phạm vi sửa mã của đợt này nên **giữ nguyên không chỉnh sửa**:

1. **Cột `isbn` trong `books_fts` luôn rỗng (`backend/app/database/connection.py`):** Bảng ảo `books_fts` khai báo cột `isbn`, nhưng bảng `books` không có cột `isbn` và `_BOOKS_FTS_SELECT` luôn chèn chuỗi rỗng `''`. Do đó tra cứu trực tiếp theo ISBN chưa ăn khớp qua cột `isbn` của FTS5 trừ khi ISBN nằm trong `description` hoặc `marc_summary`.
2. **Độ lệch quy tắc URL giữa frontend và backend (`frontend/src/services/chatApi.js`):** Hàm `safeUrl()` ở frontend chấp nhận cả `http:` và `https:`, trong khi `KnowledgeInput.safe_url` (`backend/app/services/knowledge.py`) và `_valid_https_url` (`backend/app/api/channels.py`) chỉ cho phép `https:`.
3. **Làm sạch câu tuyên bố bản chụp lúc truy vấn (`backend/app/services/catalog.py`):** `_SNAPSHOT_DISCLAIMER` hiện được lọc bởi `clean_summary_text()` ở thời điểm đọc/trả lời thay vì làm sạch trước khi lưu vào DB (được công cụ kiểm toán gắn cờ `speed_dirty_text`).
4. **Dữ liệu nguồn gốc trong `data/documents/lic-source-manifest-2026-10-31.json`:** Mục `#31` chứa tiếng Việt tổ hợp NFD (`vận`) và khoảng trắng kép; mục `#19` và `#28` giữ lỗi chính tả từ trang nguồn LIC (`"Nội quy thư viên"`, `"Thư viên điện tử"`); mục `#17` và `#20` thu thập thất bại (`status="failed"`, không có `title`).
5. **Cảnh báo kiểm thử có sẵn:** Một số bộ kiểm thử backend vẫn ghi nhận 1 cảnh báo `StarletteDeprecationWarning` liên quan đến `httpx` trong `TestClient`.
6. **Giới hạn nghiệm thu:** Báo cáo chưa đo lỗi thực tế trên kho 27.969 đầu sách production SQLite, chưa đo lại TTFT/p95 sau làm sạch trên bản sao production, và chưa thay thế nghiệm thu nghiệp vụ từ Trung tâm Thông tin – Thư viện UTH (`docs/requirements.md`).
