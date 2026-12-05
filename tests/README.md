# Kiểm thử kỹ thuật

## Tải đồng thời, Qwen và hợp đồng giao dịch07/11/2026

Xem [quy trình và giới hạn](../docs/performance-quality-validation.md) và
[báo cáo tổng hợp](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-load-quality-summary.json).
`scripts/benchmark_load.py` chỉ cho phép localhost, tối đa100 lượt, giữ rate
giới hạn và ghi cả lỗi HTTP, p50/p95, thông lượng, chế độ trả lời và phương án dự phòng. Không gọi OPAC,
đăng ký tài khoản hay giao dịch thật. `test_multi_reader_concurrency.py` kiểm
5 tài khoản giả lập lưu hội thoại đồng thời và chống đọc chéo trên DB tạm.
`test_transaction_contract.py` bổ sung11 ca hợp đồng;49 test giao dịch chọn lọc đạt.

Bộ20 câu được đóng băng bởi agent riêng, trước khi xem code/đầu ra; kết quả
ban đầu và7 biên nhận Ollama thật được giữ nguyên. Sau sửa chỉ gọi là hồi quy
trên bộ đã biết:13đạt đầy đủ/5một phần/2không đạt; Qwen với nguồn đúng5/2/0.
Không lấy HTTP200 hoặc chế độ làm độ chính xác hay thay nhãn AI bằng nghiệm thu
thủ thư. `test_grounded_sentence_selection.py` kiểm tra chỉ số chọn câu, nguồn,
phủ định, số cực dài và không báo giao dịch thành công; các dữ liệu kiểm thử mô hình trong
capacity/retrieval tests dùng định dạng chọn câu hiện tại, không nới kỳ vọng nguồn.

## Ngữ cảnh và nhan đề cụ thể07/11/2026

`test_conversation_memory.py` bổ sung14 ca: nhan đề mới trong ngoặc kép phải
thay ngữ cảnh cũ khi hỏi tác giả/tóm tắt/ISBN/nhà xuất bản/kệ; thiếu dữ liệu
phải nói chưa xác nhận. Hai nhan đề chưa rõ phải hỏi lại, kể cả câu hỏi tiếp
theo, không dùng lại sách cũ. Kiểm cả khách/tài khoản và URL kiểm tra số bản
bằng dữ liệu giả lập; không gửi giao dịch thật hoặc giả kết quả OPAC.
Xem [bằng chứng và kỳ vọng đã rà lại](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-conversation-regressions.json).
1.097 bài kiểm thử máy chủ, 144 bài kiểm thử giao diện và bản dựng,49 ca ngoại tuyến,12 ca API mới và21 ca bạn đọc đạt;
đây không phải phép đo độ chính xác tổng quát hay kiểm thử tải production.

## Kiểm thử web và câu trả lời06/11/2026

`test_conversation_memory.py` bổ sung9 ca cách hỏi lịch sự/thiếu ngữ cảnh;
`test_hybrid_answer_routing.py` kiểm tra riêng độ tin cậy từ khóa và điểm
vectơ, gồm cả ý định thực sự mơ hồ. `frontend/src/guideImages.test.jsx`
kiểm tra trả focus sau đóng ảnh bằng nút, Escape và nền hộp thoại.
Đã xác nhận13 lỗi đỏ trước sửa và giữ một ca mơ hồ làm đối chứng.
Xem [bằng chứng kiểm thử web](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-06-web-quality.json)
cho 1.083 bài kiểm thử máy chủ, 144 bài kiểm thử giao diện và bản dựng,49 ca ngoại tuyến,8 câu hỏi mở rộng qua API và
kiểm thử Edge thực tế ở desktop/390px. Đây là kiểm thử có giới hạn; không phải
điểm chính xác tổng quát của LLM, chấp nhận của thư viện hay kiểm thử tải.

## Định tuyến hướng dẫn tra cứu03/11/2026

`test_search_guidance.py` kiểm tra câu thật trên màn hình mở đầu và các cách hỏi cùng ý, lịch sử, nhan đề chứa từ hướng dẫn/ngoặc kép, hỏi nhiều ý và rút công bố nguồn. Bộ trực tiếp riêng `evaluation/search-guidance-2026-11-03.json` kiểm cả bốn nút gợi ý với FAQ/danh mục hiện hành. Cần kiểm nội dung + nguồn + không có sách sai, không chỉ HTTP200. Xem [bộ ca tra cứu qua API](evaluation/search-guidance-2026-11-03.json).

Công cụ đánh giá ngoại tuyến không truy cập OPAC để lấy tình trạng sách; các ca đó phải giữ `needs_confirmation`. Chỉ chế độ trực tiếp mới dùng quan sát thực tế. Không thay đổi kỳ vọng của bộ câu hỏi đã đóng băng.

## Bộ kiểm thử biên03/11/2026

`test_assistant_edge_matrix.py`, `test_catalog_edge_matrix.py`, `test_auth_security_matrix.py` và `test_opac_transport_retry.py` tái hiện các lỗi định tuyến/thủ tục, mất từ trong nhan đề, chuyển chủ đề, số lượng, ID vượt giới hạn SQLite, Unicode không hợp lệ, phiên hết hạn, phân tách dữ liệu và phục hồi mạng tạm thời. Giao diện `failureFlows.test.jsx` kiểm tra gửi lại, kết quả trễ, đổi tài khoản/hội thoại, xuất dữ liệu, đổi/xóa tài khoản và đóng hộp đăng nhập khi yêu cầu đang chạy. Đây là ca hồi quy phát triển với dữ liệu tạm; không phải bằng chứng mọi câu tiếng Việt hoặc mọi tình huống truy cập đồng thời đều được bao phủ.

Bộ trực tiếp `evaluation/edge-library-2026-11-03.json` có 31 tình huống, yêu cầu danh mục UTH và FAQ đã nhập. Chạy với API cục bộ bằng Ollama hoặc không mô hình; không bật nhà cung cấp có phí để thử. Bộ này được viết từ lỗi thật trước sửa, không chỉnh các bộ đánh giá đã đóng băng:

```powershell
backend/.venv/Scripts/python.exe -m pytest -q tests
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/edge-library-2026-11-03.json --output tmp/edge-library-live.json
```

Kiểm tra tải nhỏ được thực hiện trên container riêng:16lượt chào/FAQ,4luồng; chỉ đo luồng không sinhLLM. Các phép thử burst/rate-limit dùng dữ liệu và container riêng, không chạy trên deployment đang phục vụ bạn đọc. Kết quả và giới hạn tại [bằng chứng](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-03-edge-cases.json).

Tại thư mục gốc: `backend/.venv/Scripts/python.exe -m pytest -q`. Giao diện: `cd frontend`, `npm test`, `npm run build`.

Kiểm thử dùng cơ sở dữ liệu tạm, tài khoản/giao dịch giả lập; không dùng mật khẩu thư viện, gửi tin thật hay phát sinh phí. Bao gồm quyền sở hữu dữ liệu, CSRF, giới hạn tần suất và kích thước yêu cầu, nguồn/LLM lỗi, nâng cấp lược đồ, thu thập và phân tích OPAC, chữ ký webhook, chống phát lại và đối soát gia hạn.

`evaluation/questions.json` có 45 kịch bản phát triển, gồm câu hỏi trùng FAQ, cách hỏi tự nhiên, tiếp nối/đổi chủ đề, thiếu siêu dữ liệu, ngày/cơ sở mơ hồ và yêu cầu nhiều ý. Đây không phải tập kiểm tra giữ riêng hay bộ nghiệm thu của thư viện. `evaluation/semantic.json` cần nhúng thật.

`evaluation/public-library.json` có 10 ca dữ liệu/lịch thường lệ; chạy trực tiếp sau khi CLI import-knowledge nhập gói `data/faq/public-library-2026-10-31.json`. Ngoại tuyến mặc định không tự nhập gói bổ sung. `test_public_library_data.py` dùng cơ sở dữ liệu tạm để kiểm nhập toàn bộ trước khi ghi, nhập lại giữ chỉnh sửa/rút công bố, nguồn lịch/nghỉ trưa/Chủ nhật, ưu tiên lịch ngày và giới hạn ngày/cơ sở. Đây chưa phải bộ nghiệm thu độc lập.

```powershell
backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --output tmp/evaluation-api.json
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/semantic.json --output tmp/evaluation-semantic.json
```

Lệnh đầu dùng cơ sở dữ liệu tạm, tắt LLM và tìm vectơ; trực tiếp chỉ nhận API cục bộ có nhà cung cấp `none` hoặc `ollama` để tránh phí. Đúng `status`, `source` hoặc `source_ids` không chứng minh mọi nội dung LLM luôn đúng. Xem docs/validation.md cho kết quả và giới hạn đã đo.

`evaluation/library-conversation.json` bổ sung 10 ca về chào/cảm ơn, câu ngắn, điều hướng ngoài phạm vi, tin nhắn dài và kế thừa ngữ cảnh. Chạy bằng `scripts/evaluate.py --cases tests/evaluation/library-conversation.json --output tmp/library-conversation.json` (thêm `--base-url` để kiểm API trực tiếp). Không có tập hội thoại kiến thức chung; các kiểm thử mở rộng đó đã được thay thế theo chỉ đạo chỉ hỗ trợ thư viện. `test_llm_capacity.py` kiểm tra lời nhắc toàn văn, Unicode và giới hạn lịch sử, sức chứa đồng thời và giới hạn nhà cung cấp qua dữ liệu giả lập; không tự gọi API tính phí.

## Chạy kiểm thử

[Quy trình Verify](../.github/workflows/verify.yml) chứa các lệnh CI. [Hướng dẫn phát triển](../docs/getting-started.md) có lệnh chạy trên Windows.

## Kiểm thử hồi quy tích hợp LLM và RAG

`test_programming_topic_precision.py` có 16 ca bổ sung từ phản hồi người dùng:
chữ C trong điểm tuyến đường, mã thiết bị, vitamin, tên tác giả hay nhãn MARC
không chứng minh nội dung lập trình. Kiểm tra từ khóa/nhan đề/smart/chat và
candidate ngữ nghĩa, đồng thời giữ tra cứu Vitamin C, nhan đề đầy đủ và tác giả
tên C. Báo cáo reader-questions cũ chỉ kiểm tra ký hiệu đã được ghi chú giới hạn;
kết quả mới ở [2026-11-05-programming-topic-precision.json](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-05-programming-topic-precision.json).

`test_reader_question_matrix.py` bổ sung 40 ca kiểm tra C/C++/C# qua từ khóa,
nhan đề, chat, tóm tắt, đề xuất và kiểm chứng chủ đề từ mô hình; thiếu ngôn ngữ
không được trả ngôn ngữ khác vì cùng có từ “lập trình”. Các ca khác kiểm tra
nhiều thuộc tính trong một câu, thông tin thiếu, ngày nguồn listing/MARC, đổi
nhan đề, lời sửa lại yêu cầu, phần lịch sự, phủ định và “không tìm thấy”.
Bộ dữ liệu dùng biểu ghi thử nghiệm, mô hình và tập ứng viên ngữ nghĩa được kiểm soát;
không phải điểm chất lượng trên người dùng độc lập. Chạy riêng bằng
`backend/.venv/Scripts/python.exe -m pytest tests/test_reader_question_matrix.py -q`.

`test_conversation_memory.py` có 40 ca API dùng tài khoản và biểu ghi giả lập
trong cơ sở dữ liệu tạm. Các chuỗi hỏi chọn cuốn thứ hai rồi hỏi tác giả, năm, tóm
tắt, đối tượng đọc và ISBN qua cửa sổ 6 tin nhắn; kiểm tra cả lời cảm ơn, đại từ
“nó/cuốn ấy”, đổi nhan đề, ưu tiên hướng dẫn, sách bị rút, đăng nhập lại và
quyền sở hữu hội thoại. Thiếu dữ liệu phải giữ trạng thái chưa xác nhận; không
được chọn một cuốn khác để thay thế. Chạy bằng
`backend/.venv/Scripts/python.exe -m pytest tests/test_conversation_memory.py -q`.
Kiểm thử này không gọi mô hình hoặc thư viện thật, không đo khả năng nhớ vô hạn.

Các ca `test_catalog.py` kiểm tra câu tóm tắt ghi rõ nhan đề, nhan đề trùng,
thiếu tóm tắt và biểu ghi bị rút. Nhánh tìm ngữ nghĩa chưa sẵn sàng phải trả
`needs_confirmation` và cho phép thử lại. Bộ đánh giá hỗ trợ `source_url`
để so sánh đúng toàn bộ URL, gồm ID biểu ghi và trang PDF. Trường `source`
cũ tiếp tục dùng cho những ca chỉ yêu cầu nguồn theo miền hoặc loại trang.
Ca khách hỏi tiếp sau câu tóm tắt kiểm tra đúng nhan đề mới thay vì cuốn trong
lượt tra cứu cũ. Các ca phân trang rút biểu ghi giữa hai lượt rồi kiểm tra
trang thực tế và kết quả rỗng. Bộ hội thoại ngoại tuyến hiện có 49 ca và kiểm tra nhanh
trên danh mục UTH có 5 ca.

Sau khi nhập siêu dữ liệu và MARC UTH, có thể chạy bộ kiểm tra nhanh sau trên API cục bộ.
Ca tóm tắt yêu cầu biểu ghi OPAC ID 100 có nội dung nguồn. Chạy bộ này không
ghi dữ liệu tài khoản. Kết quả dùng để phát hiện hồi quy theo nguồn, còn đánh
giá mức phù hợp của đề xuất sách cần người đọc và cán bộ gắn nhãn độc lập.

```powershell
backend/.venv/Scripts/python.exe scripts/evaluate.py --base-url http://127.0.0.1:8000 --cases tests/evaluation/live-opac-smoke.json --output tmp/live-opac-smoke.json
```

`test_dspace_collection.py`, `test_dspace_catalog.py` và `test_training_data.py` kiểm giới hạn thu thập nguồn công khai, tính toàn vẹn của bản chụp, dữ liệu được bảo toàn khi nhập và cách chia bộ dữ liệu cố định theo nhóm. `test_dspace_chat.py` kiểm tra tìm tài liệu số và hỏi tiếp theo nhan đề đầy đủ. Khi trùng nhan đề hoặc nhan đề chỉ khớp một phần, chatbot hỏi để xác định cuốn sách. Bộ `evaluation/dspace.json` yêu cầu đã nhập siêu dữ liệu công khai và dùng để kiểm hồi quy qua API. Cài các gói huấn luyện và xuất mô hình trong môi trường riêng.

`test_reader_quality_gaps.py` kiểm ngữ cảnh sách chỉ gồm văn bản công khai mà không có ID đã lưu, các ấn bản dễ nhầm, yêu cầu khớp đủ chủ đề, tác giả và ngôn ngữ, hướng dẫn dùng máy tính khi mô hình chỉ chọn một phần quy trình, thông tin liên hệ hỗ trợ, hướng dẫn bảo mật và tóm tắt chỉ dựa trên mô tả. Thiếu MARC thì giữ `needs_confirmation`. Trích dẫn giống nhau được gộp, còn nguồn có ngày đối chiếu khác nhau được giữ riêng. Đây là các ca hồi quy đã biết. [Kết quả và phạm vi kiểm thử](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-reader-quality-summary.json)

`test_rag_index.py` dùng Qdrant cục bộ thật và vectơ nhúng giả lập có kết quả cố định để kiểm Unicode, tái sử dụng dữ liệu sau khởi động lại, cập nhật gia tăng, phục hồi khi ghi hoặc xóa dở dang, mã băm cũ và bộ lọc vùng dữ liệu hoặc danh mục. `test_retrieval_pipeline.py` kiểm chọn nguồn theo từ khóa và kết hợp, phương án dự phòng khi dịch vụ gián đoạn, bằng chứng nằm ngoài phần mô hình đã thấy và xác minh đầy đủ số liệu cùng URL. `test_rag_operations.py` kiểm chẩn đoán quản trị và dòng lệnh với mô hình giả lập. `frontend/src/rag.test.jsx` kiểm giao diện quản trị. [Kết quả chạy mô hình cục bộ và kiểm thử trình duyệt](../docs/validation.md)

`test_book_answer_style.py` kiểm tác giả và năm cùng xuất hiện trong câu trả lời dễ đọc, nhan đề chỉ xuất hiện một lần, các trường còn thiếu dùng chung một lưu ý và ngày đối chiếu của danh mục cùng MARC được giữ. Ca nhiều nguồn trong `test_grounded_sentence_selection.py` hiển thị câu giống nhau một lần và giữ nguyên văn cùng cả hai trích dẫn. [Bằng chứng trên trình duyệt máy tính và phạm vi kiểm chứng](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-answer-fluency-summary.json)
