# Quy trình LLM / RAG thư viện

Hệ thống dùng React/FastAPI/SQLite, MiniLM đa ngôn ngữ qua FastEmbed, Qdrant và Ollama `qwen3:1.7b` làm mặc định. Có thể đổi `LLM_MODEL` để so sánh với mô hình đã cài khác; kết quả kiểm chứng cũ của `qwen3:4b` không đại diện cho mô hình mới. Không huấn luyện lại mô hình nền, không cần dịch vụ LLM trả phí, không trả lời kiến thức chung ngoài thư viện.

## Luồng xử lý

1. Quản trị nhập nội dung, URL HTTPS và ngày đối chiếu trong **Kho tri thức**. Công cụ thu thập chỉ tạo bản nháp; người quản trị đối chiếu và xuất bản. Nguồn hết hiệu lực hoặc bị thu hồi bị loại. Các mục `needs_confirmation` chỉ được trả với cảnh báo phù hợp, không được đưa vào phần sinh câu trả lời bằng model.
2. FAQ khớp mạnh giữ nguyên hướng dẫn đã duyệt. Sách đi qua truy vấn siêu dữ liệu (SQLite FTS5 + chuẩn hóa tiếng Việt) và làm sạch nội dung tóm tắt/chủ đề (loại câu ghi chú bản chụp nội bộ, tiền tố lặp `Nội dung:`/`Tóm tắt:` và mã kho nội bộ mà không làm đổi mã băm chỉ mục vectơ). Giờ mở cửa 3 cơ sở (ưu tiên ngoại lệ theo ngày trong `schedules`), phí và thời hạn giữ nguyên các điều kiện xác minh nghiệp vụ. Không thấy sách trong bản chụp không có nghĩa thư viện không có sách.
3. Các câu khác dùng câu hỏi/từ khóa đã duyệt, tìm nội dung theo đoạn và vectơ. Khớp câu hỏi đã duyệt được ưu tiên hơn từ xuất hiện tình cờ trong phần thân. Khi có cả tìm theo từ khóa và ngữ nghĩa, gộp bằng phương pháp hợp nhất thứ hạng nghịch đảo, với mẫu số bằng 60 cộng thứ hạng. Nếu khớp rõ, dùng trực tiếp kết quả mà không gọi mô hình nhúng hoặc LLM.
4. Đoạn tối đa 384 byte UTF-8, chồng lấn tối đa 48 byte, không cắt giữa byte của ký tự. Siêu dữ liệu được nhúng riêng. Mỗi đoạn có ID nguồn, mã băm toàn bộ hàng và thứ tự trong dữ liệu kèm theo của điểm Qdrant.
5. Cấp tối đa 2 đoạn mỗi nguồn trong 3 nguồn đứng đầu cho LLM. Chỉ chuỗi con của câu trả lời gốc làm bằng chứng; siêu dữ liệu có thể hỗ trợ xếp hạng. Mô hình được thông báo đây là trích đoạn và không được suy đoán phần chưa thấy.
6. Chỉ nhận JSON có answer/source_ids hợp lệ. Số và URL phải xuất hiện trọn vẹn trong cả bằng chứng đã chọn và câu trả lời gốc được trích dẫn, tránh công nhận phần bị cắt ở biên đoạn. Sau khi mô hình trả lời, đọc lại nguồn SQLite để phát hiện thay đổi/thu hồi trong lúc xử lý.
7. Khi mô hình nhúng hoặc LLM gặp lỗi, lời nhắc quá lớn hoặc đầu ra không hợp lệ dùng hướng dẫn có nguồn phù hợp hoặc nói rõ chưa đủ căn cứ. Không tạo sách, số bản rỗi, giao dịch hay chính sách mới.

Các kiểm tra nguồn/số/URL không phải kiểm chứng ngữ nghĩa hình thức: diễn giải vẫn cần đánh giá nghiệp vụ. Tập phát triển không đo đầy đủ hallucination rate, không thay thế nghiệm thu cán bộ thư viện.

## Chỉ mục và vận hành

Bộ sưu tập mới: `knowledge_chunks_v1_<model hash>`, `books_chunks_v1_<model hash>`. Bộ sưu tập cũ được giữ; không tự xóa bộ sưu tập hay dữ liệu nghiệp vụ. ID điểm ổn định theo nguồn, mã băm và thứ tự. Đồng bộ đọc dữ liệu kèm theo đã lưu, tạo vectơ và ghi phần mới trước, chờ hoàn tất rồi xóa điểm lỗi thời trong bộ sưu tập đang quản lý. Khởi động lại với nguồn không đổi không nhúng lại. Lỗi ghi không được đánh dấu sẵn sàng; lượt sau có thể tiếp tục.

Tra cứu ngữ nghĩa cho danh mục lấy tối đa 18 đoạn từ Qdrant, giữ đoạn có điểm cao nhất cho mỗi biểu ghi và trả tối đa sáu biểu ghi vượt ngưỡng 0,45. Nếu cả 18 đoạn chỉ đến từ dưới sáu biểu ghi, hệ thống truy vấn lại theo nhóm `source_id` để tìm thêm tài liệu. Truy xuất kho tri thức vẫn có thể dùng nhiều đoạn từ cùng một nguồn để trả lời.

Tìm kiếm đối chiếu mã băm trong dữ liệu điểm với nguồn hiện tại. Chỉ mục sách chứa toàn bộ sách đã xuất bản, lọc loại bằng ID nguồn trước giới hạn kết quả. Tra cứu sách một từ/mã dùng từ khóa và so khớp gần đúng; chỉ chuyển sang vectơ cho mô tả có ít nhất 2 từ có nghĩa để tránh mã không tồn tại trở thành đề xuất không liên quan. Qdrant cục bộ dùng một tiến trình ứng dụng. Chỉ mục tái tạo được; SQLite vẫn là nguồn nghiệp vụ.

Mỗi tiến trình ứng dụng cho tối đa bốn lượt đọc chỉ mục đã sẵn sàng khi kết nối Qdrant độc lập và một lượt khi dùng Qdrant local. Khi dựng lại hoặc đóng chỉ mục, hệ thống ngừng nhận lượt đọc mới rồi chờ các lượt đang chạy hoàn tất. Lượt tra cứu vượt giới hạn nhận trạng thái `busy` để có thể thử lại.

Ứng dụng tính mã băm của tài liệu vectơ một lần cho mỗi phiên bản danh mục SQLite. Trước khi trả kết quả ngữ nghĩa, ứng dụng đọc lại biểu ghi công khai và loại kết quả nếu nhan đề, tác giả, chủ đề hoặc nội dung dùng để tạo vectơ đã thay đổi trong lúc tra cứu.

Vào **Quản trị → Hệ thống**:

- **Kiểm tra mô hình** hỏi danh mục Ollama cục bộ, không tải mô hình hoặc sinh câu trả lời; không chứng minh chất lượng suy luận.
- **Kiểm tra truy xuất** hiển thị phương thức, điểm xếp hạng, trích đoạn, URL và ngày kiểm tra. Không gửi lịch sử riêng của bạn đọc vào phép thử. Điểm xếp hạng không phải xác suất đúng.
- **Cập nhật chỉ mục** đồng bộ FAQ; xem `vectors.namespaces.knowledge` để biết số nguồn/đoạn. Chỉ mục sách cập nhật khi cần tìm ngữ nghĩa.

CLI từ kho mã nguồn:

```powershell
Push-Location backend
./.venv/Scripts/python.exe -m app.cli ai-check
# Mã 0 khi Ollama có mô hình. Mã 1 khi chưa xác minh được.
./.venv/Scripts/python.exe -m app.cli ai-warmup
# Làm ấm trước mô hình Ollama (1 token) để giảm độ trễ lượt đầu.
./.venv/Scripts/python.exe -m app.cli model-status
# Kiểm tra chỉ đọc trạng thái embedding, Qdrant, SQLite và LLM ngay khi API đang chạy.
# Dừng API trước khi dựng chỉ mục để tránh tranh chấp khóa Qdrant cục bộ.
./.venv/Scripts/python.exe -m app.cli index --namespace all --prune-legacy
Pop-Location
```

`ai-check` không mở/tạo cơ sở dữ liệu, không gọi nhà cung cấp trả phí. Nếu mô hình chưa có, chuẩn bị chủ động theo README; ứng dụng không tự tải mô hình. Lần tạo vectơ đầu tiên có thể tải mô hình nhúng nếu chưa có trong bộ nhớ đệm.

Giới hạn: thân yêu cầu hội thoại tối đa 1 MiB. Câu hỏi và ngữ cảnh truy xuất tối đa 16.000 ký tự. Khi truy vấn nhúng vượt 384 byte UTF-8, hệ thống dùng nguyên câu hỏi để tìm theo từ khóa. Lời nhắc có tối đa 6.144 byte UTF-8 và phần lịch sử có tối đa 6 lượt hoặc 4.000 ký tự kèm dấu nhận biết. Ollama dùng ngữ cảnh cấu hình qua `LLM_NUM_CTX` (mặc định mã `3072`, `.env.example` đặt `4096`, phạm vi `1024–16384`), sinh tối đa `LLM_NUM_PREDICT` đơn vị tách từ (mặc định `800`; nhánh chọn câu dùng `128`), bộ đệm câu trả lời trong bộ nhớ theo `LLM_CACHE_TTL` (tối đa 128 mục, `0` để tắt) và tối đa hai lượt gọi mô hình đồng thời trong mỗi tiến trình.

API tham chiếu: [Qdrant Python client](https://github.com/qdrant/qdrant-client), [Ollama API](https://github.com/ollama/ollama/blob/main/docs/api.md). Đã đối chiếu Context7 và kiểm thử trên phiên bản cài trong dự án.
