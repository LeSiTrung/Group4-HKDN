# Đánh giá hiệu năng và chất lượng câu trả lời cục bộ

Các phép thử này có thể chạy lại trên máy Windows dùng để phát triển. Kết quả chỉ phản ánh môi trường đã thử. Chạy với API cục bộ, tránh dùng OPAC của trường hoặc dịch vụ đang phục vụ công khai.

## Truy vấn chỉ đọc đồng thời

```powershell
backend/.venv/Scripts/python.exe scripts/benchmark_load.py --concurrency 1 5 10 20 --requests 20 --output tmp/load.json
backend/.venv/Scripts/python.exe scripts/benchmark_load.py --profile llm --concurrency 1 2 4 --requests 4 --output tmp/llm-load.json
```

Công cụ giới hạn số truy vấn đồng thời và tổng số yêu cầu. Nó dùng chung nhóm kết nối HTTP và tính câu trả lời sai, lỗi truyền tải và yêu cầu bị giới hạn tần suất là lỗi. Các yêu cầu dùng danh mục cục bộ và câu hỏi của khách. Công cụ không đọc số bản rỗi từ OPAC, tạo tài khoản hay thay đổi khoản mượn. Báo cáo p50, p95, giá trị lớn nhất, tổng thời gian, thông lượng, mã HTTP và chế độ trả lời. Tách các lượt dùng FAQ dự phòng khỏi các lượt gọi mô hình. Mô hình tiếp nhận tối đa hai lượt gọi đồng thời. Khi đo tải, kiểm tra tỷ lệ chuyển sang phương án dự phòng.

Mọi yêu cầu đến từ một IP và ứng dụng vẫn giới hạn tần suất. Mỗi máy khách giả lập đợi phản hồi rồi mới gửi yêu cầu tiếp theo. Tránh công việc tiêu tốn CPU khi so sánh các lần đo. Ghi riêng lần làm nóng mô hình. Muốn đo lúc khởi động lạnh, cần kiểm soát trạng thái dịch vụ trước khi thử.

`tests/test_multi_reader_concurrency.py` kiểm tra năm phiên tài khoản giả lập lưu tin nhắn đồng thời trong SQLite tạm và từ chối truy cập lịch sử chéo tài khoản. Kiểm thử dùng kết nối trong cùng tiến trình và tắt mô hình để kiểm tra tính đúng đắn của dữ liệu.

Danh mục lưu tối đa bốn bản chiếu siêu dữ liệu công khai trong bộ nhớ đệm. Khóa bộ nhớ đệm dựa trên phiên bản cơ sở dữ liệu, được tăng bằng trigger khi ghi sách hoặc MARC. Sau khi ghi thành công, các thao tác sửa, xóa, rút công bố và cập nhật MARC làm mất hiệu lực bản chiếu. Dữ liệu người dùng, phiên và lịch sử nằm ngoài bộ nhớ đệm này. Dữ liệu SQLite hiện có được bảo toàn. Bản chụp cục bộ dùng để hoàn tác nằm ngoài Git. Quy trình sao lưu khi triển khai được mô tả trong [hướng dẫn vận hành](operations.md).

## Bảng điểm định lượng chất lượng RAG và độ bám nguồn

`scripts/evaluate_rag_quality.py` chấm tự động trên các bộ ca phát triển đã đóng băng (chế độ ngoại tuyến mặc định dùng `TestClient` cô lập, hoặc qua `--base-url http://127.0.0.1:8000` với `none`/`ollama` để tránh phát sinh phí):

```powershell
# Bộ khởi đầu (59 ca: questions.json + library-conversation.json)
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile starter --output tmp/rag-scorecard-starter.json --markdown tmp/rag-scorecard-starter.md

# Bộ đầy đủ FAQ công khai (84 ca: tự nạp 3 gói public-library-*.json trong DB tạm) + xuất bảng LaTeX
backend/.venv/Scripts/python.exe scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/rag-scorecard-public.json --markdown tmp/rag-scorecard-public.md --latex-table tmp/rag-scorecard-public.tex
```

Các chỉ số được tính trong báo cáo gồm: tỷ lệ đạt tổng thể (`overall`), độ chính xác trích dẫn nguồn (`citation_accuracy`), tỷ lệ URL nguồn HTTPS hợp lệ (`https_source_validity`), tính nhất quán dữ kiện (`fact_consistency`), độ an toàn khi từ chối/yêu cầu xác nhận (`abstention_safety` cho `not_found`/`needs_confirmation`/`clarify`), kiểm tra không bịa sách (`catalog_recall` và `no_books`), cùng phân vị độ trễ `p50`/`p95`. Đây là bảng điểm hồi quy phát triển, không thay thế tập kiểm tra giữ riêng hoặc nghiệm thu của cán bộ thư viện. Xem kiểm thử tập lệnh tại [test_rag_quality_eval.py](../tests/test_rag_quality_eval.py).

## Đánh giá trên bộ câu hỏi cố định có nguồn

Một tác nhân độc lập soạn `tests/evaluation/independent-library-2026-11-07.json` mà chưa xem mã chatbot hoặc câu trả lời. Bộ câu hỏi chỉ chứa bằng chứng công khai đã công bố và được chọn để đánh giá. [Kết quả lần đầu](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-independent-results.json) · [Nhận xét độc lập](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-independent-review.json)

```powershell
backend/.venv/Scripts/python.exe scripts/evaluate_independent.py
```

Công cụ ghi vào `tmp/independent-library-results.json`, từ chối ghi đè kết quả và kiểm tra mã băm của bộ câu hỏi. Kết quả gồm 20 trường hợp khách gọi API và 7 lượt Qwen cục bộ được cung cấp sẵn bằng chứng đúng. Phản hồi HTTP của Ollama, đầu ra gốc, kết quả qua kiểm tra và độ trễ được lưu riêng với phần chấm nội dung. Công cụ thu kết quả để chấm sau. Thống kê riêng ca đúng đầy đủ, đúng một phần, sai, bị từ chối và lỗi nghiêm trọng.

Sau khi dùng kết quả để sửa hệ thống, các lần chạy lại là kiểm thử hồi quy trên bộ câu hỏi đã biết. Đánh giá độc lập bằng AI bổ sung cho nhận xét của bạn đọc và cán bộ thư viện. Qwen chọn câu được đánh số từ nguồn. Máy chủ lấy nguyên câu và gắn trích dẫn tương ứng. Khi chấm, cần xem mức liên quan, điều kiện bị bỏ sót, độ mới và độ bao phủ của nguồn.

## Giao dịch thật

Ngày 07/11/2026, nhóm xác nhận chưa có quyền hoặc API từ thư viện để nghiệm thu giao dịch thật. Kiểm thử cầu nối cục bộ bao phủ xác thực, xác nhận thao tác, khóa chống lặp, kết quả chưa rõ khi hết thời gian chờ, quyền xem biên nhận và đối soát có nhật ký. [Kết quả thử hợp đồng tích hợp](https://github.com/LeSiTrung/Group4-HKDN/blob/c70df9f13f28d3745452233402659aaa5206fd75/docs/validation/2026-11-07-transaction-readiness.json)

Để nghiệm thu, cần môi trường và hợp đồng tích hợp được thư viện duyệt, mã truy cập của bạn đọc thử, khoản mượn đủ điều kiện, quy tắc chống lặp và kiểm tra quyền sở hữu từ hệ thống nguồn. Cần cách đối chiếu độc lập biên nhận và ngày đến hạn chính thức. Giữ thông tin đăng nhập ngoài hội thoại, báo cáo, mã giao diện và tệp kiểm thử tải. Chỉ gửi lại yêu cầu gia hạn sau khi đã đối soát kết quả của lượt trước.
