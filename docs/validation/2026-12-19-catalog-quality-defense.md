# Kiểm toán chất lượng dữ liệu danh mục và phân tích tác động tới chatbot (19/12/2026)

> **Tài liệu lịch sử.** Số liệu và lệnh dưới đây thuộc phiên bản đo ngày 19/12/2026. Xem [bản gốc](https://github.com/LeSiTrung/Group4-HKDN/tree/62daa39663536c5aed2183024dd448f737351d98) để đối chiếu. Cấu hình production hiện tại dùng PostgreSQL.

> **Tóm tắt điều hành & Phân biệt phạm vi 3 nguồn số liệu (Vòng 1 vs Vòng 2):**
> Báo cáo này ghi nhận kết quả kiểm toán **tuyệt đối chỉ đọc (read-only, 0 lời gọi mạng, 0 sửa đổi dữ liệu gốc, 0 tính năng người dùng mới)** qua 2 vòng đánh giá trên **3 nguồn số liệu tách biệt hoàn toàn**:
> 1. **Dữ liệu mẫu theo dõi trong kho mã nguồn (`data/**` — Vòng 1, hậu kiểm Vòng 2):** chỉ gồm **1 biểu ghi sách mẫu** tại `data/faq/catalog.json` (`1/1` sạch), 5 gói FAQ (`44` mục phi danh mục, tự bỏ qua) và 1 manifest LIC `data/documents/lic-source-manifest-2026-10-31.json` (`32` URL, `30` sạch / `2` `missing_title` do `status="failed"`).
> 2. **Kho SQLite production cục bộ mở chỉ đọc (Vòng 2 — Mục 5):** tệp `backend/runtime/library.sqlite3` (**27.969 biểu ghi** `published=1`: `22.401` OPAC + `5.568` DSpace, `22.334` dòng `book_marc`; `68.239.360` byte), mở bắt buộc bằng URI `?mode=ro` (`?mode=ro&immutable=1` khi không có `-wal` khác rỗng) + `PRAGMA query_only = ON`, **không tạo mới/không sửa tệp `-wal`/`-shm`**, **SHA-256 trước == sau bất biến** (`b81d7dd238639181731e3470e3f0e837f8e90164115ffe7bdebb6ab83ead259f`, `0` byte thay đổi). **Chỉ báo cáo số đếm tổng hợp, tỷ lệ %, checksum SHA-256, thời gian và bộ nhớ — 0 PII, 0 trích xuất bản ghi hay nhan đề sách thật.**
> 3. **Fixture tổng hợp (synthetic fixtures — Vòng 1 & Vòng 2):** ma trận bảo mật **45 URL nguy hiểm / 10 tiểu loại** + **21 URL HTTPS hợp lệ** (`0` dương tính giả) + **5 ca IPv6 ngoặc vuông hỏng** (`0` lỗi sập `ValueError`) + **25 ca URL tĩnh**, bộ đo độ nhạy/đặc hiệu (`17/17` lỗi cấy sẵn đạt độ nhạy `100%`, `0/100` bản ghi sạch báo nhầm đạt độ đặc hiệu `100%`), fixture `books`+`book_marc` SQLite chỉ đọc, kiểm thử WAL không tạo sidecar và cặp kiểm thử trước/sau làm sạch.
>
> Không chỉnh sửa dữ liệu thật, không sao chép CSDL production vào kho Git, không chạy trình thu thập và không gửi yêu cầu mạng tới OPAC/DSpace/LIC. **Delta độ trễ phản hồi TTFT / p95 của chatbot sau làm sạch trên kho 27.969 đầu sách hiện vẫn là `chưa đo`.**

- **Ngày ghi nhận:** 19/12/2026 (Vòng 1 nền `04a9969` → `de7ec2e`; Vòng 2 hợp nhất `origin/main` `267035f` tại `e327b92` trên nền `de7ec2e`)
- **Nhánh / Mốc nền:** `feat/catalog-quality-defense-20261219` (Vòng 1: từ `04a9969` đến `de7ec2e`; Vòng 2: hợp nhất `origin/main` `267035f6fdd1f5255f09a5d1930d1a31d9ea8dbd` [`267035f`] tại `e327b921a71cb37b6343c1031daa1b3d2805b5c8` [`e327b92`])
- **Trọng tâm kỹ thuật theo thứ tự ưu tiên bắt buộc:**
  1. **Bảo mật (Security)** — bảo đảm kiểm toán chỉ đọc tuyệt đối (`?mode=ro` / `?mode=ro&immutable=1` + `PRAGMA query_only = ON`, 0 lời gọi mạng/socket), phát hiện 10/10 tiểu loại URL độc hại (credentials, `javascript:`/`data:`/`vbscript:`/`file:`/`ftp:` kể cả che giấu khoảng trắng/tab/xuống dòng/NBSP/ZWSP, `//` protocol-relative, hạ cấp `http://`, punycode `xn--`, homograph phi-ASCII, giả mạo tên miền UTH/LIC, SSRF nội bộ/loopback và IPv4 công cộng che giấu thập phân/hex) cùng thực thể HTML chưa giải mã.
  2. **Độ chính xác & bám nguồn trích dẫn của chatbot (Accuracy & Citation Grounding)** — phát hiện trùng biểu ghi, thiếu/sai trường trọng yếu, URL hỏng định dạng, phân loại sai sách giấy vs tài liệu số, khai thác `LEFT JOIN book_marc` và lỗi bảng mã/ký tự điều khiển gây trả lời sai hoặc rớt trích dẫn.
  3. **Tốc độ phản hồi & hiệu năng kiểm toán (Speed — TTFT, độ trễ & thông lượng 27.969 bản ghi)** — phát hiện phình bản ghi trùng lặp, thiếu trường lọc, trường vượt giới hạn `BookInput`, văn bản rác buộc làm sạch lúc truy vấn, và tối ưu trực tiếp tốc độ/bộ nhớ kiểm toán trên quy mô 27.969 bản ghi.

---

## 1. Kiểm toán chất lượng dữ liệu danh mục mẫu trong repo — Vòng 1 (chỉ đọc)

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

Chạy trực tiếp `scripts/audit_catalog_quality.py` bằng trình thông dịch `backend/.venv/Scripts/python.exe` trên kho mã nguồn hiện tại (chỉ xuất ra `stdout`, không ghi tệp tạm vào repo):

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
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/faq/catalog.json --format json
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/faq/catalog.json --format markdown

# Quét thư mục data/ (tự bỏ qua các tệp FAQ / manifest không phải danh mục sách)
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data --format json

# Kiểm toán tường minh manifest LIC hoặc gói dữ liệu cục bộ, trả mã thoát 1 nếu có lỗi mức high
backend/.venv/Scripts/python.exe scripts/audit_catalog_quality.py --input data/documents/lic-source-manifest-2026-10-31.json --format json --fail-on high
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

> **Giới hạn đo đạc tốc độ:** Delta độ trễ TTFT / p95 của chatbot **trước và sau khi làm sạch trên đúng kho 27.969 đầu sách production** hiện **chưa đo**, vì cả Vòng 1 lẫn Vòng 2 đều không sửa đổi dữ liệu thật (Vòng 2 chỉ đo tốc độ và bộ nhớ của chính bộ kiểm toán chỉ đọc trên 27.969 bản ghi, xem Mục 5.4).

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

## 4. Chỉ số đo lường Trước / Sau Vòng 1 (`04a9969` → `de7ec2e`) & Trạng thái chỉ đọc của `scripts/defense.py`

### 4.1 Bảng đo lường Trước / Sau thực đo ở Vòng 1

| Hạng mục đo | Trước (Baseline `04a9969`) | Sau Vòng 1 (`de7ec2e`) | Nguồn xác minh |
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
| Kiểm toán trên kho **27.969 đầu sách production SQLite** | **Chưa đo** | **Chưa đo ở Vòng 1** → **Đã đo chỉ đọc ở Vòng 2 (Mục 5.3)** | Quy định không sửa dữ liệu thật; Vòng 2 mở `?mode=ro` |
| Delta TTFT / p95 chatbot sau làm sạch trên **27.969 đầu sách production** | Mốc nền tại `docs/validation/2026-12-03-rag-latency.json`, `2026-12-17-chat-admin.md`, `2026-12-18-catalog-latency.md` | **Chưa đo** (cả Vòng 1 & Vòng 2) | Cần chạy lại sau khi áp dụng quy trình Mục 3 trên bản sao cô lập |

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

## 5. Kiểm chứng Vòng 2 (19/12/2026) — Bảo mật URL, Kiểm toán chỉ đọc kho Production 27.969 biểu ghi & Tối ưu tốc độ/bộ nhớ

Vòng 2 xuất phát từ mốc nền Vòng 1 (`de7ec2e`), hợp nhất đầy đủ `origin/main` (`267035f6fdd1f5255f09a5d1930d1a31d9ea8dbd` / `267035f`) tại commit `e327b921a71cb37b6343c1031daa1b3d2805b5c8` (`e327b92`, chỉ sửa đúng 3 tệp trong phạm vi kiểm toán: `scripts/audit_catalog_quality.py`, `tests/test_catalog_quality_audit.py`, `docs/validation/2026-12-19-catalog-quality-defense.md`), nhằm xử lý dứt điểm 3 khoảng trống kiểm chứng theo đúng thứ tự ưu tiên: **(1) Bảo mật URL**, **(2) Độ chính xác thực đo trên kho SQLite production thật 27.969 biểu ghi kèm `LEFT JOIN book_marc`**, và **(3) Tốc độ + bộ nhớ ở quy mô 27.969 biểu ghi**.

### 5.1 Phân biệt 3 nguồn số liệu và cam kết toàn vẹn chỉ đọc

| Nguồn số liệu | Đối tượng & quy mô | Chế độ truy cập & toàn vẹn | Kết quả tóm tắt Vòng 2 (hậu hợp nhất `e327b92`) |
|---|---|---|---|
| **Nguồn 1 — Dữ liệu mẫu trong repo (Vòng 1, hậu kiểm Vòng 2)** | `data/faq/catalog.json` (`1` bản ghi); `data/documents/lic-source-manifest-2026-10-31.json` (`32` URL); thư mục `data/` (`1` tệp danh mục + `6` tệp phi danh mục tự bỏ qua) | Chỉ đọc, 0 lời gọi mạng, SHA-256 đầu vào bất biến | `catalog.json`: `1/1` sạch (`100,00%`, `0` lỗi, `1,547 ms`); LIC manifest: `30/32` sạch (`93,75%`, `2` `missing_title:manifest_failed_source`, `0` lỗi URL/encoding, `2,415 ms`). |
| **Nguồn 2 — Kho SQLite production thật mở chỉ đọc (Vòng 2)** | `backend/runtime/library.sqlite3` (`68.239.360` byte; `27.969` biểu ghi `books`, `22.334` dòng `book_marc`) | Mở tuyệt đối `?mode=ro` (`?mode=ro&immutable=1` khi không có `-wal` khác rỗng) + `PRAGMA query_only = ON`, **không tạo/không sửa tệp `-wal`/`-shm`**. **SHA-256 trước == sau mọi lượt chạy:** `b81d7dd238639181731e3470e3f0e837f8e90164115ffe7bdebb6ab83ead259f` (`0` byte thay đổi). **0 PII, 0 dump bản ghi/nhan đề thật.** | **`21.659` sạch (`77,44%`)**, **`6.310` có phát hiện (`22,56%`)**, **`6.940` phát hiện** (`security=0`, `accuracy=6.836`, `speed=104`; `high=4`, `medium=6.832`, `low=104`). |
| **Nguồn 3 — Fixture tổng hợp kiểm thử bảo mật, độ nhạy & độ đặc hiệu (Vòng 2)** | Ma trận **45 URL nguy hiểm / 10 tiểu loại** + **21 URL HTTPS hợp lệ** + **5 ca IPv6 ngoặc vuông hỏng** + **25 ca URL tĩnh**; bộ ground-truth **17 lỗi cấy sẵn + 100 bản ghi sạch**; fixture SQLite `books`+`book_marc` & WAL | Sinh trong bộ nhớ / `tmp_path` của `pytest`, 0 socket/network (`monkeypatch` + AST check) | Bảo mật URL: **`45/45` (`100%` `priority="security"`)**, **`0/21` dương tính giả**, **`5/5` IPv6 ngoặc vuông hỏng xử lý sạch (`0` lỗi sập)**; độ nhạy **`17/17` (`100%`)**, độ đặc hiệu **`100/100` (`0%` FP)**. |

### 5.2 Ưu tiên 1 — Gia cố Bảo mật URL (Trước `de7ec2e` vs Sau Vòng 2)

Ở mốc Vòng 1 (`de7ec2e`), bộ kiểm tra URL còn bỏ lọt hoàn toàn 3 tiểu loại rủi ro quan trọng (`http://` downgrade, punycode `xn--`, giả mạo tên miền UTH/LIC) cộng thêm 1 ca IP riêng tư (CGNAT `100.64.0.1`), phân loại nhầm 14 URL độc hại (lược đồ che giấu khoảng trắng/Unicode, protocol-relative `//`, homograph Cyrillic, IPv4 che giấu thập phân/hex/bát phân) sang `priority="accuracy"` thay vì `priority="security"`, và bị sập `ValueError` trên 5/5 ca IPv6 ngoặc vuông hỏng.

**Tổng hợp Trước / Sau trên các bộ kiểm thử bảo mật & độ bền URL:**
- **Ma trận bảo mật 45 ca / 10 tiểu loại (`test_round2_dangerous_url_security_matrix_all_detected`):** Trước (`de7ec2e`) bắt đúng `priority="security"` **`20/45`** (`34/45` ở mức bất kỳ, **`11/45` lọt hoàn toàn**, `14/45` xếp nhầm sang `accuracy`) → Sau Vòng 2: **`45/45` (`100%` `priority="security"`, `0` lọt)**.
- **Độ bền phân tích IPv6 ngoặc vuông hỏng (`test_malformed_ipv6_bracket_urls_do_not_crash_audit`, 5 ca):** Trước (`de7ec2e`) **`5/5` sập (`ValueError`)** → Sau Vòng 2: **`5/5` xử lý an toàn (`0` lỗi sập, `malformed_url:invalid_hostname`)**.
- **Kiểm tra URL tĩnh & ca biên (`test_static_url_security_and_format_validation`, 25 ca):** bổ sung chặn TLD toàn chữ số / địa chỉ IPv4 bốn đoạn sai biên (`999.999.999.999`, `1.2.3.456`, `08.08.08.08` theo RFC 3696 §2 → `malformed_url:invalid_hostname`), cổng rỗng trên IPv6 (`https://[2001:4860:4860::8888]:/book` → `malformed_url:empty_port`) và ký tự trắng Unicode / zero-width che giấu lược đồ (`\u00a0javascript:`, `java\u200bscript:` → `unsafe_url:unsafe_scheme`).
- **Bổ sung trường thống kê máy đọc:** `summary.by_subrule` (dạng `rule:subrule`) giúp lọc chính xác từng tiểu loại rủi ro URL mà không phá vỡ tương thích báo cáo Vòng 1.

| STT | Tiểu loại URL nguy hiểm thử nghiệm (fixture tổng hợp) | Mẫu kiểm thử đại diện | Trước (`de7ec2e`) | Sau Vòng 2 | Quy tắc & tiểu loại (`rule:subrule`) |
|---:|---|---|---:|---:|---|
| 1 | Thông tin đăng nhập nhúng (`user:pass@`, `user@`, `@`) | `https://user:pass@opac.ut.edu.vn/book/1`, `https://user@opac.ut.edu.vn/book/1`, `https://@opac.ut.edu.vn/book/1` | `3/3` security | **`3/3` security** | `unsafe_url:embedded_credentials` |
| 2 | Lược đồ nguy hiểm & che giấu (`javascript:`, `data:`, `vbscript:`, `file:`, `ftp:`, khoảng trắng/tab/xuống dòng/NBSP/ZWSP) | `javascript:alert(1)`, `JaVaScRiPt:...`, ` javascript:...`, `java\tscript:...`, `java\nscript:...`, `\u00a0javascript:...`, `java\u200bscript:...`, `data:text/html,...`, `vbscript:...`, `file:///...`, `ftp://...` | `9/13` security (`4/13` `accuracy`) | **`13/13` security** | `unsafe_url:unsafe_scheme` |
| 3 | URL protocol-relative (`//...`) | `//evil.example/book/1`, `//opac.ut.edu.vn/book/1` | `0/2` security (`2/2` `accuracy`) | **`2/2` security** | `unsafe_url:protocol_relative` |
| 4 | Hạ cấp giao thức `http://` (HTTP downgrade) | `http://opac.ut.edu.vn/book/1`, `http://dspace.ut.edu.vn/handle/123/456` | **`0/2` (2/2 LỌT)** | **`2/2` security** | `unsafe_url:insecure_http` |
| 5 | Tên miền IDN Punycode (`xn--` / `XN--`) | `https://xn--opac-ut-99a.edu.vn/book/1`, `https://xn--80ak6aa92e.com/book/1`, `https://XN--80AK6AA92E.COM/book/1` | **`0/3` (3/3 LỌT)** | **`3/3` security** | `unsafe_url:punycode_host` |
| 6 | Homograph ký tự Cyrillic / phi-ASCII | `https://op\u0430c.ut.edu.vn/book/1`, `https://dspac\u0435.ut.edu.vn/handle/1/2` | `0/2` security (`2/2` `accuracy`) | **`2/2` security** | `unsafe_url:homograph_host` |
| 7 | Giả mạo tên miền thư viện UTH/LIC (lookalike / subdomain spoof) | `https://opac.ut.edu.vn.evil.com/...`, `https://ut-edu-vn.com/...`, `https://dspace-ut.edu.vn.attacker.org/...`, `https://opac-ut.edu.vn/...`, `https://uth.edu.vn.evil.org/...` | **`0/5` (5/5 LỌT)** | **`5/5` security** | `unsafe_url:spoofed_library_domain` |
| 8 | Tên miền nội bộ / cục bộ (`localhost`, `.local`, `.internal`) | `https://localhost/book/1`, `https://opac.local/book/1`, `https://catalog.internal/book/1` | `3/3` security | **`3/3` security** | `unsafe_url:private_or_local_host` |
| 9 | Địa chỉ IP nội bộ / loopback / link-local / CGNAT (kể cả IPv6 & IPv4 thập phân/hex/bát phân) | `127.0.0.1`, `169.254.169.254`, `10.0.0.1`, `100.64.0.1`, `[::1]`, `[::ffff:127.0.0.1]`, `2130706433`, `0x7f000001`, `0177.0.0.1` | `5/9` security (`3/9` `accuracy`, **`1/9` LỌT**) | **`9/9` security** | `unsafe_url:private_or_local_ip` |
| 10 | IPv4 công cộng che giấu dạng thập phân / hex | `https://134744072/book/1`, `https://16777216/book/1`, `https://0x08080808/book/1` | `0/3` security (`3/3` `accuracy`) | **`3/3` security** | `unsafe_url:obfuscated_ip` |
| — | **Tổng cộng (ma trận 45 ca / 10 tiểu loại)** | **45 URL nguy hiểm** | **`20/45` security (`34/45` bất kỳ, `11/45` lọt, `14/45` `accuracy`)** | **`45/45` security (`100%`, `0` lọt)** | **`10/10` tiểu loại đạt 100%** |

**Xác nhận 0 dương tính giả (False Positives = 0%):**
- **`0/21`** URL `https://` hợp lệ trong bộ kiểm thử âm tính (`test_round2_valid_library_https_urls_zero_false_positives`, gồm **11 URL thư viện UTH chính thức** trên `opac.ut.edu.vn`, `opacthuvien.ut.edu.vn`, `lib.ut.edu.vn`, `dspace.ut.edu.vn`, `thuvienso.ut.edu.vn`, `lic.ut.edu.vn`, `ut.edu.vn`, `uth.edu.vn` có tham số truy vấn, fragment, cổng `:443`, đường dẫn tiếng Việt percent-encoded + **10 URL học thuật / đại học ngoài hợp lệ**).
- **`0/27.969`** `source_url` trên kho SQLite production thật.
- **`0/32`** URL trong `data/documents/lic-source-manifest-2026-10-31.json` và **`0/1`** trong `data/faq/catalog.json`.

**Ý nghĩa thực tế đối với lớp bảo mật chatbot (đối chiếu mã nguồn sau hợp nhất `origin/main` `267035f`):**
- Tại backend, `KnowledgeInput.safe_url` (`backend/app/services/knowledge.py`, được `BookInput.source_value` trong `backend/app/services/catalog.py` dùng lại) chặn `http://`, thông tin đăng nhập và cổng ngoài `443`, nhưng **không kiểm tra** punycode `xn--`, homograph phi-ASCII, giả mạo tên miền UTH/LIC hay IP nội bộ/SSRF; tương tự `_valid_https_url()` trong `backend/app/api/channels.py` chỉ khớp biểu thức `https://[^\s]{1,380}`.
- Tại frontend, `safeUrl()` trong `frontend/src/services/chatApi.js` (dùng bởi `SafeMarkdown` ở `frontend/src/utils/safeMarkdown.jsx` và `ExternalLink` ở `frontend/src/components/UI.jsx`) lại chấp nhận cả `http:` lẫn `https:` và cũng không lọc punycode/homograph/spoofing/SSRF. Do đó, nếu một bản ghi mang URL `http://` hoặc URL `https://` giả mạo tên miền UTH lọt vào CSDL: (a) liên kết `http://` sẽ hiển thị bấm được không mã hóa trên web chat nhưng bị âm thầm cắt mất trên Messenger/Zalo; (b) liên kết punycode/homograph/lookalike sẽ đi xuyên qua cả backend lẫn frontend để thành liên kết trích dẫn lừa đảo mang uy tín chatbot. Việc chặn triệt để 10/10 tiểu loại ở bước kiểm toán tiền nhập liệu đóng vai trò chốt chặn an toàn bắt buộc trước khi nạp dữ liệu.

### 5.3 Ưu tiên 2 — Kiểm toán chỉ đọc kho SQLite Production (27.969 biểu ghi) & Ước lượng tác động trích dẫn chatbot

**Cải tiến đọc lược đồ SQLite ở Vòng 2:** `_build_sqlite_catalog_query()` trong `scripts/audit_catalog_quality.py` được nâng cấp để chủ động `LEFT JOIN book_marc m ON m.book_id = b.id` (ngay cả khi CSDL không có view `books_discovery`), trích xuất `marc_subjects`, `marc_summary`, `marc_audience`, `marc_source_url` và hỗ trợ tùy chọn các cột `isbn` / `call_number` / `marc_json` (`020`/`856`/`050`/`090`/`300`, cả dạng danh sách lẫn đối tượng) khi tồn tại — giữ nguyên tuyệt đối chế độ chỉ đọc `?mode=ro` (`?mode=ro&immutable=1` khi không có `-wal` khác rỗng) + `PRAGMA query_only = ON` (đã xác minh bằng kiểm thử fixture SQLite `books`+`book_marc` và WAL không tạo sidecar).

#### A. Số đếm tổng hợp đo trực tiếp trên `library.sqlite3` (chỉ đọc, 0 PII / 0 bản ghi thô)

- **Thông số tệp & toàn vẹn:** `68.239.360` byte; mở chỉ đọc với `?mode=ro&immutable=1` (khi không có `-wal` khác rỗng) + `PRAGMA query_only = ON`, **không tạo mới và giữ nguyên vẹn các tệp đồng hành `-wal`/`-shm` rỗng sẵn có trên đĩa** (`test_sqlite_wal_mode_read_only_creates_zero_wal_or_shm_sidecars` xác nhận tạo `0` tệp `-wal`/`-shm` trên CSDL WAL ở trạng thái tĩnh); SHA-256 trước == sau = `b81d7dd238639181731e3470e3f0e837f8e90164115ffe7bdebb6ab83ead259f` (`0` byte thay đổi).
- **Cấu trúc phân bố kho (`27.969` biểu ghi, `100,00%` `published=1`, `0` bản nháp):**
  - Theo dạng tài liệu (`kind`): sách giấy (`books`) = **`14.912`** (`53,32%`), tài liệu số (`digital`) = **`13.057`** (`46,68%`).
  - Theo nguồn hệ thống (`source_url` host): OPAC (`opacthuvien.ut.edu.vn`) = **`22.401`** (`80,09%`: `14.912` sách giấy + `7.489` tài liệu số); DSpace (`thuvienso.ut.edu.vn`) = **`5.568`** (`19,91%`: `100%` tài liệu số).
  - Độ phủ bảng `book_marc`: **`22.334`** dòng (`79,85%` tổng kho; `99,70%` toàn OPAC — gồm `14.845/14.912` [`99,55%`] sách giấy OPAC, `7.489/7.489` [`100%`] tài liệu số OPAC, `0/5.568` DSpace). Trong `book_marc`: `22.334` có `subjects`, `11.725` có `summary` (`41,92%` tổng kho / `52,50%` `book_marc`), `0` có `audience`, `0` lệch `source_url`.
- **Tổng quan kiểm toán:** **`21.659` biểu ghi sạch (`77,44%`)**, **`6.310` biểu ghi có ít nhất 1 phát hiện (`22,56%`)**, tổng cộng **`6.940` phát hiện** (theo ưu tiên: `security = 0`, `accuracy = 6.836`, `speed = 104`; theo độ nghiêm trọng: `high = 4`, `medium = 6.832`, `low = 104`; theo nhóm: `duplicates = 2.610`, `missing_fields = 4.222`, `urls = 0`, `kind_classification = 2`, `encoding = 2`, `speed_hygiene = 104`).

| Nhóm kiểm tra | Quy tắc / Tiểu loại (`rule:subrule`) | Ưu tiên / Mức độ | Số phát hiện đo trực tiếp | Tỷ lệ trên 27.969 | Phân rã tổng hợp đo trực tiếp |
|---|---|---|---:|---:|---|
| Bảo mật URL | `unsafe_url:*` & `malformed_url:*` | Security / Accuracy (`high`) | **0** | `0,00%` | `27.969/27.969` dùng `https://` trên tên miền chính thức UTH (`opacthuvien.ut.edu.vn`, `thuvienso.ut.edu.vn`); `0` `http://`, `0` credentials/scheme/punycode/homograph/spoof/SSRF/malformed. |
| Trùng lặp | `duplicate_isbn` | Accuracy (`high`) | **0** | `0,00%` *(lược đồ chưa lưu)* | Cột `isbn` chưa tồn tại trong `books`/`book_marc` và `books_fts.isbn` luôn rỗng (`''`) trên toàn bộ `27.969` dòng; logic dedup ISBN đã xác minh trên fixture tổng hợp. |
| Trùng lặp | `duplicate_source_url` | Accuracy (`high`) | **0** | `0,00%` | Ràng buộc `books.source_url UNIQUE` bảo đảm `27.969/27.969` URL duy nhất. |
| Trùng lặp | `duplicate_title_author:normalized_title_author_collision` | Accuracy (`medium`) | **2.610** | **`9,33%`** | Theo cặp dạng: `1.433` `books↔books` (`5,12%`), `125` `digital↔digital` (`0,45%`), `1.052` `books↔digital` (`3,76%`). Theo cặp nguồn: `2.545` OPAC↔OPAC (`9,10%`), `57` DSpace↔DSpace (`0,20%`), `8` DSpace↔OPAC (`0,03%`). |
| Trường trọng yếu | `missing_source_url`, `missing_title`, `missing_kind`, `invalid_kind`, `invalid_year` | Accuracy (`high`/`medium`) | **0** | `0,00%` | `26.988` biểu ghi có năm 4 chữ số hợp lệ nằm trong `[1847..2027]`; `0` năm sai định dạng hoặc ngoài biên. |
| Trường trọng yếu | `missing_author:blank_or_null` | Accuracy (`medium`) | **3.241** | **`11,59%`** | Tập trung ở OPAC: `1.865` sách giấy OPAC + `1.374` tài liệu số OPAC (`14,46%` tổng OPAC); DSpace chỉ có `2` bản ghi thiếu tác giả. |
| Trường trọng yếu | `missing_year:blank_or_null` | Accuracy (`medium`) | **981** | **`3,51%`** | `186` sách giấy OPAC + `794` tài liệu số OPAC (`4,37%` tổng OPAC); DSpace chỉ có `1` bản ghi thiếu năm. |
| Trường lọc hợp nhất | `missing_filter_field_records` *(chỉ số tổng hợp bản ghi duy nhất)* | Accuracy / Speed | **3.667** | **`13,11%`** | Hợp duy nhất của `missing_author` và `missing_year` (gồm **`555` biểu ghi [`1,98%`] thiếu đồng thời cả `author` lẫn `year`**). |
| Phân loại giấy/số | `kind_mismatch:books_with_digital_signals` | Accuracy (`high`) | **2** | `0,01%` | `2` bản ghi gán `kind="books"` nhưng mang tín hiệu tài liệu số; `0` bản ghi ngược chiều (`digital_with_physical_signals = 0`). |
| Bảng mã | `encoding_error:control_char` | Accuracy (`high`) | **2** | `0,01%` | `2` ký tự điều khiển trong `book_marc.summary` (`U+0080` ×1, `U+0014` ×1); `0` mojibake, `0` `U+FFFD`, `0` lone surrogate, `0` thực thể HTML chưa giải mã. |
| Vệ sinh tốc độ | `speed_dirty_text:snapshot_boilerplate` | Speed (`low`) | **1** | `0,004%` | `1` biểu ghi chứa câu tuyên bố bản chụp OPAC trong `description`; `0` thẻ HTML thô. |
| Vệ sinh tốc độ | `speed_oversized_field:exceeds_book_input_limit` | Speed (`low`) | **103** | `0,37%` | Do gộp `books.subjects + book_marc.subjects > 1.000` ký tự; từng cột gốc đều trong giới hạn (`books.subjects` max `987`, `book_marc.subjects` max `331`, `description` max `1.960`, `title` max `399`, `author` max `215`, `source_url` max `70`). Tổng bản ghi `speed_hygiene` (`dirty_text_records`) = **`104`** (`0,37%`). |

**Kiểm chứng độ nhạy & độ đặc hiệu trên fixture ground-truth tổng hợp (`test_ground_truth_synthetic_sensitivity_and_specificity`):**
- **Độ nhạy (Sensitivity):** **`17/17` (`100,00%`)** lỗi cấy sẵn thuộc tất cả nhóm quy tắc đều bị phát hiện đúng.
- **Độ đặc hiệu (Specificity):** **`100/100` (`100,00%`, `0%` báo động giả)** trên 100 bản ghi sạch tiếng Việt.

#### B. Ước lượng định lượng tác động lên trích dẫn & định tuyến của chatbot

Bảng dưới đây tách bạch rõ **số đo trực tiếp từ kiểm toán** với **ước lượng tác động suy ra** khi đối chiếu các nhánh mã đang chạy trong `backend/app/services/catalog.py`, `assistant.py`, `circulation.py`, `api/channels.py` và `frontend/src/*`:

| Hạng mục lỗi trên kho 27.969 | Số đo trực tiếp | Nhánh mã chatbot chịu tác động | Ước lượng định lượng tác động *(suy ra từ số đếm lỗi, chưa chạy tập câu hỏi thực nghiệm sau làm sạch)* |
|---|---:|---|---|
| URL không an toàn / hỏng / thiếu `source_url` | **`0`** (`0,00%`) | `_format_opac_link()`, `_valid_https_url()` (`channels.py`), `safeUrl()` (`chatApi.js`), `ExternalLink` (`UI.jsx`) | **Ước lượng `0%` rớt liên kết trích dẫn do lỗi URL** trên cả giao diện web lẫn Messenger/Zalo; `100%` biểu ghi có đường dẫn gốc HTTPS duy nhất. |
| Thiếu tác giả (`missing_author`) | **`3.241`** (`11,59%` kho; `14,46%` OPAC) | `book_metadata(book, ['author'])` (`assistant.py`), `search_local(..., field='author')`, `search_books_by_criteria()` (`_author_matches_all`), `find_related_books()` (`catalog.py`) | **Ước lượng cận trên `11,59%`** biểu ghi sẽ hạ trạng thái từ `answered` xuống `needs_confirmation` khi bạn đọc hỏi tác giả, không thể tìm ra qua truy vấn theo tên tác giả và mất điểm cộng cùng tác giả khi gợi ý sách liên quan. |
| Thiếu năm xuất bản (`missing_year`) | **`981`** (`3,51%` kho; `794` ở OPAC số) | `filter_and_sort_books(year_from/year_to)`, `extract_edition_year_followup()`, `find_sibling_editions()` (`catalog.py`), `book_metadata(book, ['year'])` (`assistant.py`) | **Ước lượng cận trên `3,51%`** biểu ghi bị loại thẳng khỏi mọi truy vấn lọc khoảng năm, hạ xuống `needs_confirmation` khi hỏi năm xuất bản và không thể chọn nhanh bằng câu nối tiếp theo năm (ví dụ `"bản 2008"`). Hợp nhất với thiếu tác giả tạo ra **`13,11%` (`3.667` biểu ghi)** bị khuyết trường lọc/đối chiếu (trong đó `555` bản ghi = `1,98%` thiếu cả hai). |
| Va chạm `title+author` chuẩn hóa (`duplicate_title_author`) | **`2.610`** (`9,33%` tổng kho: `1.558` cùng loại + `1.052` chéo giấy/số) | `_try_circulation_assist()` (nhánh `len(matches) == 1`), `search_books_by_criteria()` → `_format_edition_choices()` (`assistant.py`), `unique_topic_match()` (`advanced_search.py`), `_fuse_hybrid_results()` (`catalog.py`) | **Ước lượng cận trên `5,57%` (`1.558` bản ghi cùng loại: `1.433` giấy↔giấy + `125` số↔số)** có rủi ro trùng biểu ghi hoặc đa ấn bản chưa tách rõ năm, dễ đẩy chatbot từ trả lời/thẻ mượn trực tiếp sang nhánh `clarify` và chiếm chỗ trong Top-5. Nhóm **`3,76%` (`1.052` giấy↔số)** phần lớn là cặp bản in + bản số song song của cùng nhan đề (hợp lệ khi lọc theo định dạng nhưng góp phần vào độ phình `9,33%` của chỉ mục tìm kiếm). |
| Phân loại sai giấy/số (`kind_mismatch`) | **`2`** (`0,01%`, `books` mang tín hiệu số) | `build_book_circulation()`, `reserve_book()` (`circulation.py`), `_try_circulation_assist()`, `_fts_fetch(..., kind='digital')` | **Ước lượng đúng `2` tài liệu số** bị sót khỏi truy vấn lọc `kind='digital'` và bị điều hướng nhầm sang thẻ đặt mượn sách giấy thay vì `read_online`. |
| Ký tự điều khiển (`encoding_error`) & vệ sinh tốc độ (`speed_hygiene`) | **`2`** `control_char` (`0,01%`) + **`104`** `speed_hygiene` (`0,37%`) | `book_metadata(..., ['summary'])`, `clean_summary_text()`, `SafeMarkdown`, `sentence_aware_chunks()` (`rag_service.py`) | Tác động lỗi bảng mã/ký tự điều khiển rất hẹp (**`0,01%`**, chỉ 2 tóm tắt MARC chứa `U+0080`/`U+0014`, `0` mojibake làm gãy khớp từ khóa tiếng Việt). Riêng độ phủ tóm tắt: chỉ **`41,92%`** (`11.725/27.969`) có `book_marc.summary`, nên câu hỏi tóm tắt trên `58,08%` còn lại phụ thuộc `description_content()` (đánh dấu `unconfirmed_summary` → `needs_confirmation`) hoặc báo chưa xác nhận. |

### 5.4 Ưu tiên 3 — Benchmark Tốc độ & Bộ nhớ trên quy mô 27.969 biểu ghi (`de7ec2e` vs Vòng 2 hậu hợp nhất)

Đo độc lập lặp **3 lượt mỗi mốc (lạnh cache giữa các lượt)** trên cùng tệp `backend/runtime/library.sqlite3` (`27.969` bản ghi, chế độ chỉ đọc, rút mốc nền `de7ec2e:scripts/audit_catalog_quality.py` ra thư mục tạm ngoài repo rồi dọn sạch). Xác minh tự động sau tối ưu: **100% cùng `6.940` phát hiện**, và **SHA-256 trước == sau bất biến** (`b81d7dd238639181731e3470e3f0e837f8e90164115ffe7bdebb6ab83ead259f`).

#### A. Bảng so sánh hiệu năng tổng thể Trước (`de7ec2e`) / Sau (Vòng 2 hậu hợp nhất `e327b92`)

| Mốc đo trên 27.969 biểu ghi thật | 3 lượt đo thuần (`s`) | Trung vị thời gian tường (`ms`) | Trung bình (`ms` / `rec/s`) | Thông lượng theo trung vị (`rec/s`) | Bộ nhớ đỉnh `tracemalloc` (`MiB`) | So sánh với mốc nền `de7ec2e` |
|---|---|---:|---:|---:|---:|---|
| **Vòng 1 nền (`de7ec2e`)** *(chưa có 10 tiểu loại bảo mật URL R2 & chưa chủ động `LEFT JOIN book_marc` khi thiếu view)* | `8,579`; `9,450`; `8,792` | **`8.792,247 ms`** (`8,792 s`) | `8.940,375 ms` (`3.128,4 rec/s`) | **`3.181,1`** | **`102,96 MiB`** | Mốc gốc (`1,00×`) |
| **Vòng 2 hiện tại (hậu hợp nhất `e327b92`)** *(đủ 10 tiểu loại bảo mật URL R2 + `LEFT JOIN book_marc` + 100% cùng 6.940 phát hiện)* | `4,003`; `4,262`; `3,941` | **`4.002,916 ms`** (`4,003 s`) | `4.068,581 ms` (`6.874,4 rec/s`) | **`6.987,2`** | **`28,85 MiB`** | **Nhanh gấp `2,20×` (`-54,5%` thời gian tường)**; **giảm đỉnh RAM `3,57×` (`-72,0%`)**. |

#### B. Các kỹ thuật tối ưu đã giữ lại trong `scripts/audit_catalog_quality.py`

| Công đoạn kiểm toán | Kỹ thuật tối ưu đã kiểm chứng trong `scripts/audit_catalog_quality.py` |
|---|---|
| Băm kiểm chứng toàn vẹn `sha256` | Chuyển sang `hashlib.file_digest(..., "sha256")` đọc luồng ở tầng C. |
| Nạp SQLite (`_iter_sqlite_catalog`) | Chuyển từ tải toàn bộ danh sách dict trung gian sang con trỏ tuple luồng (cắt giảm mạnh đỉnh RAM từ `102,96 MiB` xuống `28,85 MiB`). |
| Kiểm tra từng bản ghi (`per_record`) | Biểu thức phân loại giấy/số dạng chữ thường (bỏ cờ `re.IGNORECASE`) kèm bộ lọc chuỗi con tầng C và kiểm tra sách giấy lười (lazy); đường nhanh cho URL `https://` sạch + `@lru_cache` trên `_classify_hostname`; gộp `_BAD_CODEPOINT_RE` cùng điều kiện chắn `"&" in text` và tiền tố mojibake trước khi chạy regex. |
| Kiểm tra trùng lặp (`duplicates`) | Bộ theo dõi `_DuplicateTracker` gọn nhẹ chạy luồng một lượt + `@lru_cache` trên chuẩn hóa tiếng Việt (`_normalize_vietnamese_cached`). |
| Cấp phát & tuần tự hóa kết quả | `@dataclass(slots=True)` cho `NormalizedRecord`/`Finding` và đường nhanh không cấp phát lại trong `_safe_display()`. |

> **Nhắc lại giới hạn đo tốc độ chatbot:** Bảng trên đo tốc độ và bộ nhớ của **công cụ kiểm toán chỉ đọc `scripts/audit_catalog_quality.py`** trên 27.969 biểu ghi thật. **Delta TTFT / p95 phản hồi của chatbot trước và sau làm sạch dữ liệu production vẫn là `chưa đo`** do chưa chỉnh sửa dữ liệu thật.

### 5.5 Cổng chất lượng kiểm thử & kiểm tra tĩnh Vòng 2 (hậu hợp nhất `e327b92`)

| Hạng mục cổng kiểm thử | Vòng 1 (`de7ec2e`) | Vòng 2 (hậu hợp nhất `e327b92`) | Ghi chú xác minh |
|---|---:|---:|---|
| Hợp nhất nhánh chính (`origin/main` `267035f`) | Nền `04a9969` | **Đạt (`e327b92`, `is-ancestor` hợp lệ)** | Chỉ thay đổi đúng 3 tệp trong phạm vi kiểm toán (`scripts/audit_catalog_quality.py`, `tests/test_catalog_quality_audit.py`, `docs/validation/2026-12-19-catalog-quality-defense.md`). |
| `pytest -ra tests/test_catalog_quality_audit.py` | `76` đạt (`2,24 s`) | **`156` đạt (`3,21 s`)** | **`+80`** ca kiểm thử mới (ma trận 45 URL nguy hiểm / 10 tiểu loại + 21 URL HTTPS hợp lệ + 5 ca IPv6 ngoặc vuông hỏng + 25 ca URL tĩnh gồm TLD toàn số & IPv6 cổng rỗng, `books`+`book_marc` SQLite, ground-truth 17/17 & 0/100, tương đương luồng streaming, WAL không tạo sidecar). |
| Bộ hồi quy 6 tệp (`audit` + `defense` + `contribution_policy` + `catalog` + `catalog_fields` + `dspace_catalog`) | `206` đạt, `0` lỗi | **`286` đạt, `0` lỗi (`39,0 s`)** | **`+80`** ca (`156 + 2 + 6 + 67 + 26 + 29`; 1 cảnh báo Starlette `httpx` có sẵn), không phát sinh hồi quy. |
| `ruff check` & `ruff format --check` trên 2 tệp kiểm toán | Đạt (`0` lỗi) | **Đạt (`All checks passed!`, `2 files already formatted`)** | Không cảnh báo lint/format. |
| `scripts/check_contributions.py` | Mã thoát `0` | **Mã thoát `0`** | Tuân thủ chính sách đóng góp kho mã nguồn. |
| Smoke CLI (`data/faq/catalog.json` & `lic-source-manifest-2026-10-31.json`) | `1/1` sạch; `30/32` sạch | **`1/1` sạch (`1,547 ms`); `30/32` sạch (`2,415 ms`)** | `0` lỗi bảo mật, SHA-256 đầu vào bất biến (`caa0f4a1d9f8f1df...`, `cdd19487d699f0b4...`). |
| `scripts/defense.py` | Giữ nguyên (`2/2` đạt) | **Giữ nguyên không chỉnh sửa (`2/2` đạt)** | Không thêm tính năng người dùng hay script demo mới. |

---

## 6. Ghi nhận ngoài phạm vi (không tự sửa) & Giới hạn

Các điểm thực tế sau được phát hiện trong quá trình kiểm tra chỉ đọc qua Vòng 1 và Vòng 2 nhưng nằm ngoài phạm vi sửa mã của đợt này nên **giữ nguyên không chỉnh sửa**:

1. **Chưa lưu MARC `020` ISBN trong SQLite production và cột `isbn` trong `books_fts` luôn rỗng (`backend/app/database/connection.py`):** Bảng ảo `books_fts` khai báo cột `isbn`, nhưng bảng `books` và `book_marc` trong kho production hiện không lưu trường ISBN (`0/27.969` dòng có ISBN) và `_BOOKS_FTS_SELECT` luôn chèn chuỗi rỗng `''`. Do đó cả tra cứu trực tiếp theo ISBN trên FTS5 lẫn kiểm toán `duplicate_isbn` trên SQLite production đều trả `0` cho tới khi đường ống nạp lưu MARC `020` ISBN vào CSDL.
2. **Khoảng trống phòng thủ URL nâng cao giữa kiểm toán và lớp ứng dụng (`backend/app/services/knowledge.py`, `backend/app/api/channels.py`, `frontend/src/services/chatApi.js`):**
   - `KnowledgeInput.safe_url` (dùng cho cả `BookInput.source_value`) bắt buộc `https`, chặn thông tin đăng nhập và cổng ngoài `443`, nhưng **chưa chặn** tên miền punycode `xn--`, homograph ký tự phi-ASCII, giả mạo tên miền UTH/LIC (`opac.ut.edu.vn.evil.com`), và địa chỉ nội bộ/loopback SSRF.
   - `_valid_https_url()` trong `backend/app/api/channels.py` chỉ kiểm tra regex `https://[^\s]{1,380}`, nên cũng chưa chặn các dạng HTTPS độc hại nêu trên.
   - `safeUrl()` trong `frontend/src/services/chatApi.js` chấp nhận cả `http:` lẫn `https:`, rộng hơn quy tắc chỉ `https:` của backend.
3. **Làm sạch câu tuyên bố bản chụp lúc truy vấn (`backend/app/services/catalog.py`) và độ dài `subjects` khi gộp `book_marc`:** `_SNAPSHOT_DISCLAIMER` hiện được lọc bởi `clean_summary_text()` ở thời điểm đọc/trả lời thay vì làm sạch trước khi lưu (`1` bản ghi thật bị gắn cờ `speed_dirty_text`); ngoài ra có **`103`** bản ghi production mà tổng độ dài gộp `books.subjects + book_marc.subjects` vượt giới hạn `1.000` ký tự của `BookInput` (dù từng cột riêng lẻ đều `<= 1.000`), và `67/14.912` sách giấy OPAC (`0,45%`) chưa có dòng `book_marc`.
4. **Dữ liệu nguồn gốc trong `data/documents/lic-source-manifest-2026-10-31.json`:** Mục `#31` chứa tiếng Việt tổ hợp NFD (`vận`) và khoảng trắng kép; mục `#19` và `#28` giữ lỗi chính tả từ trang nguồn LIC (`"Nội quy thư viên"`, `"Thư viên điện tử"`); mục `#17` và `#20` thu thập thất bại (`status="failed"`, không có `title`).
5. **Cảnh báo kiểm thử có sẵn:** Một số bộ kiểm thử backend vẫn ghi nhận 1 cảnh báo `StarletteDeprecationWarning` liên quan đến `httpx` trong `TestClient`.
6. **Giới hạn nghiệm thu:** Dù Vòng 2 đã hoàn tất kiểm toán chỉ đọc toàn bộ kho **27.969 biểu ghi production** (`0` byte thay đổi) và tối ưu tốc độ/bộ nhớ của bộ kiểm toán, báo cáo vẫn **chưa đo delta TTFT/p95 phản hồi chatbot trước vs sau khi làm sạch dữ liệu production**, chưa thực hiện phân tách thủ công giữa bản trùng thực sự và ấn bản tái bản trong nhóm `duplicate_title_author` (`2.610` va chạm), và chưa thay thế nghiệm thu nghiệp vụ từ Trung tâm Thông tin – Thư viện UTH (`docs/requirements.md`).
