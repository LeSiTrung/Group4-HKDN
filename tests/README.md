# Kiểm thử kỹ thuật

## Chạy nhanh kiểm thử và đánh giá

Chạy từ thư mục gốc dự án trên Windows (trên Linux thay `backend/.venv/Scripts/python.exe` bằng `backend/.venv/bin/python`). Quy trình CI đầy đủ nằm tại [Verify](../.github/workflows/verify.yml) và hướng dẫn phát triển nằm tại [Cài đặt và chạy dự án](../docs/getting-started.md#phát-triển-và-kiểm-thử).

```powershell
# Kiểm thử đơn vị & tích hợp backend (dùng SQLite tạm, không gọi dịch vụ AI trả phí)
backend/.venv/Scripts/python.exe -m pytest -q

# Kiểm thử và dựng giao diện frontend
Push-Location frontend; npm.cmd test; npm.cmd run build; Pop-Location

# Kiểm tra lint lõi, khôi phục sao lưu và quy ước đóng góp
backend/.venv/Scripts/python.exe -m ruff check --select E9,F63,F7,F82 backend tests scripts
backend/.venv/Scripts/python.exe scripts/restore.py --self-test
backend/.venv/Scripts/python.exe scripts/check_contributions.py

# Đánh giá hội thoại ngoại tuyến (49 ca) và qua API cục bộ
backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --output tmp/evaluation-api.json
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/semantic.json --output tmp/evaluation-semantic.json

# Bảng điểm định lượng chất lượng RAG & độ bám nguồn (59 ca starter hoặc 84 ca public-faqs)
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile starter --output tmp/rag-scorecard-starter.json --markdown tmp/rag-scorecard-starter.md
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-scorecard-public.json --markdown tmp/rag-scorecard-public.md --latex-table tmp/rag-scorecard-public.tex
```

Kiểm thử tự động dùng cơ sở dữ liệu tạm và tài khoản/giao dịch giả lập; không dùng mật khẩu thư viện, không gửi tin thật hay phát sinh phí. Lệnh `evaluate.py` và `evaluate_rag_quality.py` ngoại tuyến tắt LLM và tìm vectơ; chế độ trực tiếp (`--base-url`) chỉ chấp nhận API loopback với nhà cung cấp `none` hoặc `ollama`. Đúng `status`, `source` hoặc `source_ids` không chứng minh mọi nội dung LLM luôn đúng; xem [docs/validation.md](../docs/validation.md) để đối chiếu phạm vi và giới hạn đã đo.

## Các nhóm kiểm thử mới bổ sung (tháng 12/2026)

- **Mượn trả tích hợp và đồng bộ bản rỗi OPAC**: `test_circulation.py`, `test_circulation_opac_sync.py` và `frontend/tests/circulation.test.jsx`, `frontend/tests/chatbotUiPolish.test.jsx` kiểm trọn vòng đời sách giấy (`reserved` → `checked_out` → `renew`/`return` hoặc `cancel`), chặn tự xóa tài khoản (`409`) khi còn sách giấy `checked_out` chưa trả, từ chối mượn tài liệu số kèm liên kết đọc trực tuyến, chatbot mượn giúp, đồng bộ bản rỗi OPAC trước lần mượn/chỉnh kho đầu tiên và quản trị tại `#admin/circulation`.
- **Giám sát quản trị và vòng xử lý khoảng trống tri thức**: `test_admin_analytics_and_gaps.py` và `frontend/tests/adminAnalytics.test.jsx` kiểm thống kê tổng quan không lộ PII (`p50`/`p95`, xu hướng 7 ngày, tỷ lệ giải đáp/dự phòng), lọc và đánh dấu `resolved`/`dismissed`/`reopen` trên bảng `gap_resolutions` kèm nhật ký `audit`.
- **Phạm vi 3 cơ sở và làm sạch tóm tắt**: `test_campus_hours_scope.py` kiểm lịch phục vụ từng cơ sở và từ chối suy đoán cơ sở ngoài UTH; `test_qa_bugfixes.py` và `frontend/tests/readerCopy.test.jsx` kiểm việc loại bỏ câu ghi chú bản chụp nội bộ và chuẩn hóa phần tóm tắt sách.
- **Đánh giá định lượng RAG và hợp đồng CI**: `test_rag_quality_eval.py` kiểm `scripts/evaluate_rag_quality.py` (cả preset `public-faqs` 84 ca và xuất bảng LaTeX); `test_documented_contracts.py` duyệt toàn bộ OpenAPI `/api/admin/*` để xác nhận khách (401) và bạn đọc (403) bị từ chối; `test_contribution_policy.py` kiểm `scripts/check_contributions.py`.

## Tập câu hỏi đánh giá trong `tests/evaluation/`

- `evaluation/questions.json`: bộ kịch bản phát triển gồm câu hỏi trùng FAQ, cách hỏi tự nhiên, tiếp nối/đổi chủ đề, thiếu siêu dữ liệu, ngày/cơ sở mơ hồ và yêu cầu nhiều ý (hiện có 49 ca ngoại tuyến mặc định). Đây không phải tập kiểm tra giữ riêng hay bộ nghiệm thu của thư viện.
- `evaluation/library-conversation.json`: bổ sung 10 ca về chào/cảm ơn, câu ngắn, điều hướng ngoài phạm vi, tin nhắn dài và kế thừa ngữ cảnh. Chạy bằng `scripts/evaluate.py --cases tests/evaluation/library-conversation.json --output tmp/library-conversation.json` (thêm `--base-url` để kiểm API trực tiếp).
- `evaluation/public-library.json`: 10 ca dữ liệu/lịch thường lệ; chạy trực tiếp sau khi CLI `import-knowledge` nhập gói `data/faq/public-library-2026-10-31.json` (hoặc ngoại tuyến qua `evaluate_rag_quality.py --profile public-faqs`). `test_public_library_data.py` kiểm nhập toàn bộ trước khi ghi, nhập lại giữ chỉnh sửa/rút công bố, nguồn lịch/nghỉ trưa/Chủ nhật, ưu tiên lịch ngày và giới hạn ngày/cơ sở.
- `evaluation/semantic.json` cần API cục bộ với các gói `data/faq/public-library-*.json` đã nhập, chỉ mục tri thức sẵn sàng và Ollama đang chạy (đã thử với `qwen3:1.7b`). Dùng `--base-url` như trên. Chế độ ngoại tuyến chỉ nạp dữ liệu mặc định và tắt mô hình nên không thể kiểm tra câu trả lời RAG về lớp hướng dẫn thư viện.
- `test_real_vietnamese_scan_preview` gửi PDF ảnh qua cả hai API nhập liệu và kiểm tra kết quả Tesseract. Chạy với `REQUIRE_VIE_OCR=1` để báo lỗi nếu thiếu dữ liệu tiếng Việt như trên CI. Khi biến này chưa đặt, máy thiếu Tesseract tiếng Việt sẽ bỏ qua ca này. Đo tỷ lệ lỗi ký tự bằng `backend/.venv/Scripts/python.exe scripts/evaluate_ocr.py`.
- `evaluation/live-opac-smoke.json`: 5 ca kiểm tra nhanh trên API cục bộ sau khi nhập siêu dữ liệu và MARC UTH (ca tóm tắt yêu cầu biểu ghi OPAC ID 100 có nội dung nguồn; không ghi dữ liệu tài khoản):

```powershell
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/live-opac-smoke.json --output tmp/live-opac-smoke.json
```

- `evaluation/edge-library-2026-11-03.json`: 31 tình huống biên trực tiếp từ lỗi thật trước sửa, yêu cầu danh mục UTH và FAQ đã nhập (chỉ chạy với API cục bộ `none`/`ollama`):

```powershell
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/edge-library-2026-11-03.json --output tmp/edge-library-live.json
```

- `evaluation/dspace.json`: yêu cầu đã nhập siêu dữ liệu DSpace công khai, dùng kiểm hồi quy qua API.

## Các nhóm kiểm thử hồi quy và mốc đối chiếu lịch sử

### Tải đồng thời, Qwen và hợp đồng giao dịch (07/11/2026)

Xem [quy trình và giới hạn](../docs/performance-quality-validation.md) và [báo cáo tổng hợp](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-load-quality-summary.json). `scripts/benchmark_load.py` chỉ cho phép `localhost`, tối đa 100 lượt, giữ giới hạn tần suất và ghi cả lỗi HTTP, p50/p95, thông lượng, chế độ trả lời và phương án dự phòng. Không gọi OPAC, đăng ký tài khoản hay giao dịch thật. `test_multi_reader_concurrency.py` kiểm 5 tài khoản giả lập lưu hội thoại đồng thời và chống đọc chéo trên CSDL tạm. `test_transaction_contract.py` bổ sung 11 ca hợp đồng; 49 bài kiểm thử giao dịch chọn lọc đạt.

Bộ 20 câu độc lập được đóng băng bởi tác nhân riêng trước khi xem mã/đầu ra; kết quả ban đầu và 7 biên nhận Ollama thật được giữ nguyên. Sau khi sửa, các lượt chạy lại là hồi quy trên bộ đã biết: 13 đạt đầy đủ / 5 một phần / 2 không đạt; Qwen với nguồn đúng đạt 5/2/0. Không lấy HTTP 200 hoặc chế độ trả lời làm độ chính xác hay thay nhãn AI bằng nghiệm thu thủ thư. `test_grounded_sentence_selection.py` kiểm tra chỉ số chọn câu, nguồn, phủ định, số cực dài và không báo giao dịch thành công; các dữ liệu kiểm thử mô hình dùng định dạng chọn câu hiện tại và không nới kỳ vọng nguồn.

### Ngữ cảnh và nhan đề cụ thể (07/11/2026)

`test_conversation_memory.py` bổ sung 14 ca: nhan đề mới trong ngoặc kép phải thay ngữ cảnh cũ khi hỏi tác giả/tóm tắt/ISBN/nhà xuất bản/kệ; thiếu dữ liệu phải nói chưa xác nhận. Hai nhan đề chưa rõ phải hỏi lại, kể cả câu hỏi tiếp theo, không dùng lại sách cũ. Kiểm cả khách/tài khoản và URL kiểm tra số bản bằng dữ liệu giả lập; không gửi giao dịch thật hoặc giả kết quả OPAC. Xem [bằng chứng và kỳ vọng đã rà lại](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-conversation-regressions.json). Tại mốc đó: 1.097 bài kiểm thử máy chủ, 144 bài kiểm thử giao diện và bản dựng, 49 ca ngoại tuyến, 12 ca API mới và 21 ca bạn đọc đạt; đây không phải phép đo độ chính xác tổng quát hay kiểm thử tải sản xuất.

### Kiểm thử web và câu trả lời (06/11/2026)

`test_conversation_memory.py` bổ sung 9 ca cách hỏi lịch sự/thiếu ngữ cảnh; `test_hybrid_answer_routing.py` kiểm tra riêng độ tin cậy từ khóa và điểm vectơ, gồm cả ý định thực sự mơ hồ. `frontend/tests/guideImages.test.jsx` kiểm tra trả focus sau đóng ảnh bằng nút, Escape và nền hộp thoại. Đã xác nhận 13 lỗi đỏ trước sửa và giữ một ca mơ hồ làm đối chứng. Xem [bằng chứng kiểm thử web](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-06-web-quality.json) cho 1.083 bài kiểm thử máy chủ, 144 bài kiểm thử giao diện và bản dựng, 49 ca ngoại tuyến, 8 câu hỏi mở rộng qua API và kiểm thử Edge thực tế ở desktop/390px. Đây là kiểm thử có giới hạn; không phải điểm chính xác tổng quát của LLM, chấp nhận của thư viện hay kiểm thử tải.

### Định tuyến hướng dẫn tra cứu (03/11/2026)

`test_search_guidance.py` kiểm tra câu thật trên màn hình mở đầu và các cách hỏi cùng ý, lịch sử, nhan đề chứa từ hướng dẫn/ngoặc kép, hỏi nhiều ý và rút công bố nguồn. Bộ trực tiếp riêng `evaluation/search-guidance-2026-11-03.json` kiểm cả bốn nút gợi ý với FAQ/danh mục hiện hành. Cần kiểm nội dung, nguồn và không trả sách sai, không chỉ HTTP 200. Xem [bộ ca tra cứu qua API](evaluation/search-guidance-2026-11-03.json).

Công cụ đánh giá ngoại tuyến không truy cập OPAC để lấy tình trạng sách; các ca đó phải giữ `needs_confirmation`. Chỉ chế độ trực tiếp mới dùng quan sát thực tế. Không thay đổi kỳ vọng của bộ câu hỏi đã đóng băng.

### Bộ kiểm thử biên (03/11/2026)

`test_assistant_edge_matrix.py`, `test_catalog_edge_matrix.py`, `test_auth_security_matrix.py` và `test_opac_transport_retry.py` tái hiện các lỗi định tuyến/thủ tục, mất từ trong nhan đề, chuyển chủ đề, số lượng, ID vượt giới hạn SQLite, Unicode không hợp lệ, phiên hết hạn, phân tách dữ liệu và phục hồi mạng tạm thời. Giao diện `failureFlows.test.jsx` kiểm tra gửi lại, kết quả trễ, đổi tài khoản/hội thoại, xuất dữ liệu, đổi/xóa tài khoản và đóng hộp đăng nhập khi yêu cầu đang chạy. Đây là ca hồi quy phát triển với dữ liệu tạm; không phải bằng chứng mọi câu tiếng Việt hoặc mọi tình huống truy cập đồng thời đều được bao phủ.

Kiểm tra tải nhỏ được thực hiện trên container riêng: 16 lượt chào/FAQ, 4 luồng; chỉ đo luồng không sinh LLM. Các phép thử burst/rate-limit dùng dữ liệu và container riêng, không chạy trên bản triển khai đang phục vụ bạn đọc. Kết quả và giới hạn tại [bằng chứng](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-03-edge-cases.json).

### Kiểm thử hồi quy tích hợp LLM, RAG và danh mục

- `test_llm_capacity.py`: kiểm tra lời nhắc toàn văn, Unicode, giới hạn lịch sử, sức chứa đồng thời và giới hạn nhà cung cấp qua dữ liệu giả lập; không tự gọi API tính phí.
- `test_programming_topic_precision.py`: 16 ca bổ sung từ phản hồi người dùng để phân biệt lập trình C/C++/C# với chữ C trong điểm tuyến đường, mã thiết bị, Vitamin C, tên tác giả hay nhãn MARC. Kết quả tại [2026-11-05-programming-topic-precision.json](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-05-programming-topic-precision.json).
- `test_reader_question_matrix.py`: 40 ca kiểm tra C/C++/C#, nhiều thuộc tính trong một câu, thông tin thiếu, ngày nguồn listing/MARC, đổi nhan đề, sửa yêu cầu, phủ định và “không tìm thấy” bằng biểu ghi và tập ứng viên kiểm soát.
- `test_conversation_memory.py`: 40+ ca API kiểm chuỗi hỏi chọn cuốn thứ hai rồi hỏi tác giả, năm, tóm tắt, đối tượng đọc và ISBN qua cửa sổ 6 tin nhắn, đại từ “nó/cuốn ấy”, đổi nhan đề, ưu tiên hướng dẫn, sách bị rút, đăng nhập lại và quyền sở hữu hội thoại.
- `test_catalog.py`: kiểm câu tóm tắt ghi rõ nhan đề, nhan đề trùng, thiếu tóm tắt, biểu ghi bị rút, phân trang khi rút biểu ghi giữa hai lượt và nhánh tìm ngữ nghĩa chưa sẵn sàng trả `needs_confirmation`.
- `test_dspace_collection.py`, `test_dspace_catalog.py`, `test_dspace_chat.py`, `test_training_data.py`: kiểm giới hạn thu thập nguồn công khai, tính toàn vẹn bản chụp, chia tập cố định theo nhóm và hỏi tiếp tài liệu số theo nhan đề.
- `test_reader_quality_gaps.py`: kiểm ngữ cảnh sách chỉ gồm văn bản công khai, các ấn bản dễ nhầm, khớp đủ chủ đề/tác giả/ngôn ngữ, hướng dẫn dùng máy tính, liên hệ hỗ trợ, bảo mật và gộp trích dẫn trùng. Xem [kết quả và phạm vi](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-reader-quality-summary.json).
- `test_rag_index.py`, `test_retrieval_pipeline.py`, `test_rag_operations.py`, `frontend/tests/rag.test.jsx`: dùng Qdrant cục bộ thật với vectơ giả lập cố định để kiểm Unicode, tái sử dụng dữ liệu sau khởi động lại, cập nhật gia tăng, phục hồi ghi dở dang, chọn nguồn lai, dự phòng và giao diện quản trị RAG.
- `test_book_answer_style.py`: kiểm tác giả và năm xuất hiện tự nhiên, nhan đề không lặp, gom lưu ý trường còn thiếu và giữ ngày đối chiếu danh mục/MARC. Xem [bằng chứng trên trình duyệt máy tính](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-answer-fluency-summary.json).
