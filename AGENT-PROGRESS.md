# Kế hoạch ghé thư viện, nguồn của câu trả lời, tìm nhiều điều kiện · 27/12/2026

Nhánh `feat/final-submission` từ `2f8afef` (`main`). Không đổi lược đồ, không đổi dữ liệu.

- **Trả lời theo phiếu của người hỏi (`visit_plan.py`):** “mai em ghé lấy sách được không”, “hôm nay em cần làm gì”. Câu trả lời ghép phiếu, hạn giữ, hạn trả và lịch phục vụ của ngày đó, không gọi mô hình.
- **“Câu trả lời này được tạo thế nào?” (`AnswerOrigin.jsx`):** từng bước, có dùng AI không, trang nguồn, ngày đối chiếu. Đoạn trích là nội dung nhóm soạn trong kho kiến thức nên giao diện ghi “Biên soạn từ”, không ghi là nguyên văn của trang nguồn.
- **Tìm nhiều điều kiện (`followup.py`, `listing_replies.py`):** ngôn ngữ, năm, bản in, loại tài liệu, còn bản, mới nhất trong một câu hoặc qua nhiều lượt.
- **So ba cách trả lời trên cùng mô hình:** [kết quả](docs/validation/2026-12-27-answer-styles.md).
- **Tài liệu bảo vệ:** `Bao-ve-HKDN-Nhom4-UTH.pptx` thay cho slide LaTeX. Kịch bản có phần “khác gì chatbot khác”.
- **Kiểm thử:** 3.957 ca máy chủ đạt, 3 ca bỏ qua. 467/467 ca giao diện. 92/92 kịch bản RAG, 56/56 trích dẫn. So 402 câu trả lời với bản trước: không câu nào tệ đi.
- **Bài học:** 12.334 trên 27.969 biểu ghi không có nhãn ngôn ngữ, và nhãn chuyên ngành như “TV Logistics” gồm cả sách thống kê. Bộ lọc chỉ dựa vào nhãn sẽ bỏ sót hoặc nhận nhầm.

# Sách gần nhất khi danh mục không có chủ đề · 24/12/2026

Nhánh `fix/words-from-different-parts` từ `9c661e0` (`main`). Không đổi lược đồ, không đổi dữ liệu.

- **Nhãn và tóm tắt không cộng dồn (`topic_request.py`):** “máy tính lượng tử” từng nhận Giáo trình toán rời rạc và Xử lý số tín hiệu, vì nhãn ghi “TV Mạng máy tính…” còn tóm tắt ghi “lượng tử hóa”. Nay câu trả lời nói rõ là chưa có sách đúng chủ đề.
- **Sách gần nhất theo phần hiếm nhất (`closest_books`):** câu trên nhận sách vật lý lượng tử và cơ học lượng tử. Mỗi nhan đề hiện một lần.
- **Kiểm thử:** 3.852 ca máy chủ đạt, 3 ca bỏ qua. So 5.084 lượt trả lời với bản trước trên danh mục đầy đủ: 1 câu đổi kết luận, 16 lượt đổi sách trong nhóm gần nhất hoặc bỏ nhan đề lặp.
- **Bài học:** `catalog-demo.jsonl.gz` không có tóm tắt MARC, nên cơ sở dữ liệu thử dựng từ tệp này không lộ lỗi trên. So câu trả lời cần dùng bản sao có cả bảng `book_marc`.

# Chủ đề bị hiểu nhầm thành dịch vụ · 23/12/2026

Nhánh `fix/topics-read-as-services` từ `2876058` (`main`). Không đổi lược đồ, không đổi dữ liệu.

- **Chủ đề có chữ của dịch vụ (`field_of_study.py`):** “máy tính lượng tử”, “gia hạn hợp đồng”, “mở cửa nền kinh tế” trước đây nhận hướng dẫn phòng máy, gia hạn sách, giờ mở cửa. Nay được tìm thành sách. Danh mục không có sách thì câu trả lời nói rõ điều đó.
- **Hỏi trần cả 2.483 tiêu đề chủ đề trong danh mục:** trước khi sửa 98 tiêu đề không ra sách, gồm “xây dựng”, “điện tử”, “lịch sử”, “khoa học dữ liệu”. Nay còn 59, đọc lại từng tiêu đề không thấy cái nào bị hiểu nhầm: 37 là mã nội bộ như “TV Kỹ thuật điện”, 22 là loại tài liệu hoặc từ chung (“luận văn”, “nâng cao”).
- **Bước sửa lỗi gõ giữ nguyên tiêu đề chủ đề (`spelling.py`):** “phương pháp bottom-up”, “chỉ số cii”, “co2” từng bị sửa thành chữ khác. Tin nhắn trùng một tiêu đề chỉ được sửa khi chữ sửa ra cũng là tiêu đề, như “khoa luận” thành “khóa luận”.
- **Chữ chỉ giống nhau khi bỏ dấu:** “đê chắn sóng” từng nhận lời an ủi (chán sống), “chất dẻo” và “đèo Cả” bị coi là lời chửi, “truyền thông” thành truyện, “bản đồ” thành “bản đó”, “cửa” thành “của”, “vay” thành “vậy”.
- **“X của Y” là một chủ đề khi Y không phải tác giả:** “sự hài lòng của khách hàng” từng được trả lời là không có.
- **Thứ tự sách cố định (`catalog.py`):** truy vấn không giới hạn thiếu `ORDER BY`, nên hai người hỏi cùng lúc có thể nhận thứ tự khác nhau.
- **Kiểm thử:** 3.848 ca máy chủ đạt, 3 ca bỏ qua. 449/449 ca giao diện không đổi. 92/92 kịch bản RAG, 49/49 hội thoại, 62/62 ca OWASP. So 4.100 câu trả lời với bản trước: 5 câu đổi cách trả lời, cả 5 là chủ đề bị hiểu nhầm.
- **Bài học:** quy tắc so trên chữ bỏ dấu phải có bước kiểm tra lại chữ gốc. Hỏi trần toàn bộ tiêu đề chủ đề là cách tìm lỗi này nhanh nhất.

# Dọn mã nguồn và sửa câu trả lời yếu · 23/12/2026

Nhánh `chore/remove-unused-code` từ `548cab5`. Không đổi lược đồ, không đổi dữ liệu.

- **Đã xóa:** script, bằng chứng kiểm thử và báo cáo LaTeX cũ không còn dùng (90 tệp), phần “Thư viện mẫu”, phần tra OPAC trực tiếp chưa bao giờ được gọi, nhánh RapidOCR và các tham số thừa. Bằng chứng có số liệu được báo cáo trích dẫn vẫn giữ. Liên kết tới tệp đã xóa trỏ về bản cũ trên GitHub tại `7e9e297`.
- **Bảng `demo_reservations` còn trong cơ sở dữ liệu** để quay lui về ảnh `d2d3ee1` vẫn chạy. Có thể xóa bảng ở một lần nâng cấp lược đồ sau.
- **`assistant.py` từ 5.061 dòng còn khoảng 2.300**, tách thành chín mô-đun theo chủ đề và các bước có tên. Bảng mô-đun nằm ở [kiến trúc, mục 2](docs/architecture.md#2-luồng-định-tuyến-câu-hỏi-và-rag-có-căn-cứ). So 4.100 câu trả lời trước và sau khi tách: giống nhau hoàn toàn.
- **Sửa câu trả lời yếu:** ba bộ câu hỏi mới (230 cuộc hội thoại) có tỉ lệ yếu ở lần hỏi đầu là 33%, 18% và 19%. Đã sửa nguyên nhân chung và thêm kiểm thử. Các bộ này do nhóm tự soạn và tự chấm.
- **Kiểm thử:** 3.801 ca máy chủ đạt, 3 ca bỏ qua vì máy thiếu Tesseract hoặc công cụ `pg_dump`. 449/449 ca giao diện. 92/92 kịch bản RAG, 49/49 hội thoại ngoại tuyến, 62/62 ca OWASP. 9.760 yêu cầu sai định dạng không gây lỗi 500.
- **Bài học:** đổi một mẫu câu dễ làm hỏng nhan đề thật (“Lập trình hướng đối tượng với Java” từng bị tách thành hai chủ đề). So câu trả lời cũ và mới trên toàn bộ nhan đề trước khi gộp.

# Bộ trình diễn, hỏi còn sách và tài liệu đọc tại chỗ · 22/12/2026

Nhánh `feat/defense-kit` từ `bdbcd6e` (`main`). Không đổi lược đồ.

- **Hỏi còn sách hay không (`topic_request.py`):** Câu “sách X còn không”, “còn mấy bản X” được trả lời thẳng từ danh mục và kho của website: số bản còn, trạng thái, bản số nếu có. Câu “luận văn về X”, “sách về X” chỉ nêu tài liệu khớp chủ đề. Không gọi mô hình AI.
- **Đọc tại chỗ:** Luận văn, luận án, khóa luận, tạp chí và CD-ROM hiện **Đọc tại thư viện**, không có nút mượn. API đăng ký trả `422 read_on_site`. Loại tài liệu lấy từ dòng “Dạng tài liệu” của OPAC.
- **Giờ mở cửa:** Hiểu câu ngắn như “17h còn mở không?”, “chủ nhật mở không”. Khi ba cơ sở có cùng giờ thì chỉ nói một lần.
- **`reader_help.py`:** Thêm nhiều cách hỏi thường ngày về mượn, trả, cơ sở vật chất và sách đã đặt.
- **Tổng quan quản trị:** Biểu đồ bảy ngày tách ba nhóm: trả lời trọn vẹn, kèm lưu ý hỏi lại thủ thư, chưa trả lời được. Hàng đợi câu hỏi cần bổ sung không còn nhận câu hỏi về sách.
- **Trang HTML gửi `no-transform`:** Cloudflare không còn chèn script bị chính sách nội dung chặn, nên hết lỗi trong console.
- **Bộ trình diễn:** `scripts/defense.ps1 -Demo` và `-Reset`, `scripts/demo_data.py` (năm tài khoản ở máy trình chiếu, ba tài khoản bạn đọc trên trang thật, xóa bằng một lệnh), `scripts/record_demo.mjs` quay video. Các tài khoản trong `ACCOUNTS` là dữ liệu mẫu, không tính vào số liệu sử dụng.
- **Kịch bản tự trình diễn (`docs/thesis/bao-cao-hkdn/demo-truc-tiep.md`):** đi qua mọi tính năng theo vai trò, có câu gõ, kết quả phải thấy và lời nói. Các lỗi gặp khi tập đã sửa:
  - “Gia hạn sách giúp mình” liệt kê phiếu gia hạn được, không còn trả lời quy định chung.
  - Mọi cách hỏi theo tác giả đều tìm trong trường tác giả. “Sách cùng tác giả” dùng cuốn đang hiển thị. “Sách của ngành X” được hiểu là chủ đề.
  - “Trích dẫn cuốn số 1” trả APA 7 và IEEE. “Còn không?” nói rõ sách chưa kiểm kê vẫn đăng ký được.
  - Trích dẫn chỉ ghi người viết: bỏ học vị, “(Chủ biên)”, người dịch và giảng viên hướng dẫn. Trang web và máy chủ cho kết quả giống nhau trên cả 27.969 biểu ghi.
  - Bảng so sánh tài liệu bỏ nhãn kỹ thuật “Thesis”, “Article” và không hiện dòng kệ với tài liệu số.
  - Kho tri thức hiện tên danh mục bằng tiếng Việt thay cho mã như `general`, `desk_rules`. Mã lưu trong cơ sở dữ liệu giữ nguyên.
  - Yêu cầu viết hộ luận văn, bài tập được từ chối kèm gợi ý tài liệu.
  - Trang **Sách đang mượn** chờ phản hồi `/health` đầu tiên rồi mới gọi API, nên không còn báo mất kết nối lúc mới mở.
  - Đọc tệp riêng không còn tách rời chữ tiếng Việt trong PDF. Thẻ ôn tập ưu tiên che số tiền, mốc thời gian.
  - Lỗi nhập tệp hiện bằng tiếng Việt. Nhật ký có nhãn cho việc giao và hoàn tất công việc.
  - Gỡ dữ liệu mẫu trả lại đúng số dòng tồn kho ban đầu.
- **Mô hình nhúng mới (`uth-e5small-2026-12-22-faq`, ADR-0005):** đổi mô hình gốc sang `multilingual-e5-small`, trộn cách hỏi FAQ vào 30% mỗi lô. Trên 5.698 truy vấn và 28.003 biểu ghi, Hit@5 của bản INT8 tăng từ 62,64% lên 87,45%, nDCG@5 từ 0,547 lên 0,794. Tệp vẫn 112,83 MB, nhúng một câu khoảng 8 ms. Truy vấn sách sinh theo quy tắc từ biểu ghi, chưa phải câu của bạn đọc. Phần câu hỏi thủ tục (72 câu) chỉ kết luận không kém bản cũ.
- **Sửa phép đo cũ:** lần đo trước xếp hạng bằng tích vô hướng trong khi FastEmbed trả vectơ chưa chuẩn hóa của mô hình gốc, nên chấm thấp mô hình gốc. Số “gấp 2,53 lần” không còn đúng. Đo lại bằng cosine: so với mô hình gốc, Hit@5 toàn danh mục tăng 2,16 lần (40,45% lên 87,45%).
- **Đọc câu hỏi tìm sách (`asked_subject.py`, `book_wording.py`, `reading_need.py`, `named_title.py`, `followup.py`):**
  - Mọi cách nói của “sách về X” được đưa về một dạng, gồm viết tắt, sai chính tả, câu tiếng Anh, “mất gốc X”, “đề ôn thi X”, “muốn cải thiện kỹ năng X”.
  - Lọc theo năm, nhà xuất bản và loại cần bỏ (“không lấy luận văn”, “ngoài tiếng Anh”). Danh mục không có số trang, giá hay quốc gia của tác phẩm thì chatbot nói rõ.
  - Sách có nhan đề đúng chủ đề đứng trước, luận văn đứng sau, bản thứ ba trở đi của cùng nhan đề không chiếm chỗ. Từ chỉ giống khi bỏ dấu bị loại (“cắm hoa” và “cảm biến”).
  - Không có sách nào nêu đúng chủ đề thì câu trả lời nói trước điều đó rồi mới đưa sách gần nhất.
  - “Nguyên lý máy” là tên môn, không phải yêu cầu sách nhập môn. Danh sách mượn mở đầu bằng sách đúng chủ đề thay vì xếp theo bảng chữ cái.
  - Trang tra cứu đưa nhan đề đúng dấu lên trước nhan đề chỉ trùng chữ.
- **Đoán ý và hỏi lại (chi tiết ở `docs/rag-pipeline.md`):**
  - `spelling.py` sửa lỗi gõ bằng từ và cặp từ có trong danh mục, chỉ đổi khi từ đứng cạnh chứng minh. Trên 14.944 lỗi gõ sinh ngẫu nhiên: 64% khôi phục đúng, 33% giữ nguyên, 2% sửa sai.
  - `service_questions.py` (1.348 cách nói, 192 câu hỏi mẫu) và `core_requests.py` (việc thường ngày ghép với mọi cách hỏi).
  - `nearest_question.py` tìm câu hỏi gần nhất. Rõ thì trả lời kèm “Mình hiểu bạn muốn hỏi: …”, chưa rõ thì đưa lựa chọn. Bỏ từng cách nói ra rồi hỏi lại: đúng ngay câu đầu 53,3%, trong ba câu đầu 77,1%.
  - `topic_menu.py` hỏi lại khi tin nhắn chỉ nêu chủ đề (“em muốn hỏi về thẻ với phí”). `shelf_number.py` giải thích nhóm Dewey của ký hiệu xếp giá.
  - `meant.py` giữ ý qua các lượt (“ý mình là…”, “không phải, …”) và không trả lời câu hỏi dịch vụ bằng sách chỉ trùng vài từ.
  - Số cuốn trong yêu cầu là số thẻ cần hiện. Bản đang chạy trước đó đem số 2 trong “giúp em 2 cuốn sách về logistics” đi tìm trong nhan đề.
  - Viết tắt kiểu tin nhắn (“đc k”, “sv nn mượn đc k ạ”) và câu không dấu được khôi phục trước khi đọc. Trên 1.240 cách nói bỏ hết dấu, 93,8% số từ được khôi phục đúng.
  - Tám bộ câu hỏi thư viện viết mới, mỗi bộ hơn 100 câu, có 28%, 28%, 23%, 14%, 25%, 21%, 27% và 21% câu trả lời chưa tốt ở lần hỏi đầu. Hai bộ ngắn hỏi thêm ngày 23/12 (60 và 50 câu) đều khoảng 28%. Cả mười bộ đã dùng để sửa nên không còn là bộ kiểm tra độc lập.
  - `compared_topics.py` đưa sách của từng chủ đề khi bạn đọc so sánh hai chủ đề. `core_subject.py` tách chủ đề ra khỏi câu nói vòng khi câu gốc không ra kết quả.
  - Gợi ý cho người mới không còn lẫn “kinh tế vi mô” với “kinh tế vĩ mô”, và ưu tiên sách có nhan đề đúng chủ đề. “Nên tới cơ sở nào” không còn bị hiểu là “nền tối”.
- **Công cụ cho người quản trị (chi tiết ở `docs/admin-workspace.md`):**
  - Trang đầu của thủ thư là **Công việc hôm nay**: việc đang chờ có số đếm, lối tắt viết câu trả lời, đăng nội dung, mượn trả, giờ mở cửa. Trang tổng quan của quản trị viên có cùng lối tắt.
  - Biểu mẫu viết câu trả lời chỉ còn phần cần thiết, chọn lại nguồn đã dùng, báo câu hỏi trùng, **Hỏi thử** xem chatbot sẽ trả lời gì trước khi lưu. Lưu và gửi duyệt hoặc xuất bản trong một bước.
  - Mục đã xuất bản được sửa bằng bản đề xuất, người duyệt xem hai bản cạnh nhau. Người gửi tự rút lại được. Gửi và duyệt nhiều mục cùng lúc.
  - Dán nội dung hoặc tải tệp Excel, CSV, Word, PDF, đặt một nguồn chung cho cả lô.
  - Xuất bản một câu trả lời thì các câu bạn đọc từng hỏi giống vậy trong **Khoảng trống tri thức** tự đóng.
  - Nút xem trước, sửa, xóa, gửi duyệt đều theo quyền. Thủ thư không xuất bản, người gửi không tự duyệt bài của mình.
- **Câu trả lời do thủ thư viết được ưu tiên (`written_answer.py`):** trước đây câu dựng sẵn che mất mục mới. Trên 72 cách hỏi của 16 mục thử, mục đã duyệt nguồn công khai được dùng 68/72 (trước là 40/72, bốn câu còn lại đều hỏi giờ dịp Tết), mục đã xác minh 72/72. Hỏi bằng câu khác hẳn câu mẫu thì tới được mục mới trong 78/98 lần. Mục đúng nguyên văn câu hỏi thắng cả sách chỉ trùng chữ. Phí, thời hạn mượn và giờ mở cửa chưa xác nhận vẫn nêu là chưa xác nhận.
- **Hỏi lại cả 201 câu mẫu và cách nói khác của 64 mục FAQ:** câu nào cũng có câu trả lời. Đã sửa ba nhóm trước đó không ra kết quả: ProQuest và mạng của trường, mượn sách Bách khoa, “lịch thư viện”.
- **Lỗi 500 đã sửa:** “in một trang bao nhiêu tiền” làm bản đang chạy trả lỗi 500 (`reader_help.py`).
- **Biểu thức chính quy:** viết lại các biểu thức có thể chạy rất lâu với tin nhắn dài lặp lại. Ký tự NUL trả 422 thay vì lỗi 500 trên PostgreSQL.
- **Chỉ mục vectơ:** bí danh `books_v2`, `knowledge_v2` nay đi theo cả bộ sưu tập đã dựng sẵn trước khi đổi mô hình.
- **Chữ viết sai trong danh mục:** 73 biểu ghi có ký tự tổ hợp hỏng được sửa. Danh sách trước khi sửa được giữ lại.
- **Kiểm chứng:** 3.807 Pytest đạt trong 168 tệp, 3 ca bỏ qua (hai ca cần Tesseract tiếng Việt, một ca cần bộ lệnh `pg_dump` cài trên máy), tất cả chạy trên PostgreSQL 16; 454/454 Vitest (52 bộ); 92/92 RAG (trích dẫn 56/56, từ chối 35/35); mọi thao tác quản trị thử với từng vai trò; 18.593 yêu cầu sai định dạng không gây lỗi 500; 2.256 tin nhắn dài lặp lại, chậm nhất 0,37 giây; 6/6 luồng Chrome và Edge; Ruff sạch. Ngoài ra hỏi lại 4.900 câu tự nhiên với tìm kiếm theo nghĩa bật.
- **Diễn tập trên bản sao cơ sở dữ liệu thật:** mượn, trả, phí, xác nhận VNPAY giả lập đều đạt. Tạo dữ liệu mẫu hai lần liên tiếp rồi gỡ, số tài khoản, phiếu mượn, hội thoại, kho và danh mục của người khác giữ nguyên. Ảnh container trước đó vẫn chạy được trên cùng lược đồ. Lần đầu lộ lỗi không gửi lại cookie `Secure`, đã sửa và thêm test.
- **PostgreSQL là cơ sở dữ liệu duy nhất (ADR-0006, 23/12/2026):**
  - Bỏ lớp SQLite và FTS5, kho đồng bộ hai máy `uth_sync`, bảy công cụ chuyển đổi, hai tệp Compose riêng và nút sao lưu tệp SQLite trong trang quản trị.
  - `python -m app.cli init-db` tạo hoặc nâng schema. `compose.yaml` có sẵn dịch vụ `postgres` và chạy bước này trước ứng dụng. Đã dựng thử từ máy trống tới khi `/ready` báo sẵn sàng, sao lưu, khôi phục vào cơ sở dữ liệu mới, dừng rồi mở lại PostgreSQL.
  - Mỗi ca kiểm thử có cơ sở dữ liệu riêng nhân bản từ một mẫu. Số ca giảm từ 4.100 xuống 3.745 vì nhiều ca trước đây chạy hai lần trên hai hệ, cộng với các ca chỉ dành cho SQLite đã bỏ. Sau đó thêm 65 ca cho cách hỏi mới.
  - Bản trình diễn dùng container `uth-demo-db`. Nạp 27.969 biểu ghi mất khoảng 50 giây ở lần đầu, các lần sau dùng lại.
  - Lỗi chỉ có ở PostgreSQL tìm thấy khi chuyển kiểm thử: tra một từ gõ sai (`olimpic`) không ra sách; ô tìm kiếm của cán bộ phân biệt chữ hoa và chữ thường; hai lượt nhập cùng lúc lưu trùng một trang; cấu hình Compose dùng máy chủ `postgres` nội bộ bị từ chối vì không có TLS. Tất cả đã sửa.
  - Lỗi giao diện tìm thấy khi chạy sáu trình duyệt dưới tải: chữ vừa gõ ở mười ô nhập có thể bị mất khi trang bận. Trước khi sửa lỗi 5/16 lượt, sau khi sửa 0/24 lượt.
- **Kỳ vọng kiểm thử đã đổi:** một ca trong `frontend/tests/upgrades.test.jsx`, vì mẫu IEEE nay có dấu phẩy sau tên tác giả, đúng quy cách IEEE. Ba ca trước đây chờ câu hỏi lại nay chờ câu trả lời: “Cơ sở 1 14/02…” (`test_audit_backend_services.py`), Python kèm giờ đóng cửa (`test_qa_hardening_regressions.py`) và `mixed-book-hours` (`tests/evaluation/questions.json`). Khi làm lại biểu mẫu và trang đầu cho người quản trị, các ca giao diện `adminAnalytics`, `platform`, `adminDocumentImport` (nút “Lưu bản nháp”), `adminRbacAndAudit`, `package1UxPolish`, `adminOcrAndSync` (thủ thư vào trang Công việc hôm nay) đổi theo.

# Đóng phí VNPAY sandbox, FAQ từ LIC và sao lưu tự động · 22/12/2026

Nhánh `feat/vnpay-email-lic-faq` từ `93f53df` (`main`).

- **Đóng phí VNPAY (sandbox):** Bạn đọc đóng phí trễ hạn đã chốt từ trang Sách đang mượn, chọn QR hoặc thẻ ở trang VNPAY. Chỉ IPN có chữ ký hợp lệ mới ghi nhận khoản thu; trang quay về chỉ hiển thị kết quả. Khoản thu bị trùng với quầy được đưa vào danh sách cần đối soát. Địa chỉ cổng cố định là sandbox, chưa có cấu hình thu tiền thật. PostgreSQL thêm bản di trú `0010_fee_payments`; SQLite tự thêm bảng khi khởi động. Thiếu `VNPAY_TMN_CODE` hoặc `VNPAY_HASH_SECRET` thì tính năng tắt và chatbot hướng dẫn đóng tại quầy.
- **Đã chạy trên sandbox thật (22/12/2026):** thẻ NCB thử nghiệm đóng 12.000đ thành công, IPN đến trước trang quay về; lượt hủy trả mã 24 và giữ nguyên phí; mã QR hiển thị đúng. NCB từ chối 5.000đ và 9.999đ, nhận 10.000đ, nên mức tối thiểu (`MIN_AMOUNT`) đổi từ 5.000đ thành 10.000đ.
- **FAQ từ LIC:** Thêm 20 mục trong `data/faq/public-library-2026-12-22.json` (11 `reviewed_public`, 9 `needs_confirmation`), lấy bằng bộ thu thập của dự án, tóm tắt ngắn và có liên kết nguồn. Tổng cộng 64 mục, 340 đoạn vectơ. Nội dung các trang LIC đã dùng trước đó không đổi so với 01/11/2026.
- **Chọn mục dịch vụ:** Các mục về nội quy tại chỗ, cơ sở vật chất, nguồn trực tuyến và giới thiệu chỉ được chọn khi câu hỏi trùng câu mẫu hoặc chứa cụm từ khóa. Dấu tiếng Việt được so khi bạn đọc có gõ dấu, nên “xuất bản giáo trình” không nhầm với “bán giáo trình”. Câu hỏi chung cho nhiều cơ sở trả về đủ từng cơ sở.
- **Email:** Mã nguồn dùng được với Resend gói miễn phí (3.000 thư mỗi tháng, 100 thư mỗi ngày) qua cổng 2465. Cần xác minh tên miền gửi trước khi bật.
- **Sao lưu:** `deploy/backup` có script, service và timer của systemd: 02:00 hằng ngày, kiểm tra tệp dump, giữ 14 bản. Bản sao nằm cùng máy với cơ sở dữ liệu.
- **Nghiên cứu ablation:** `scripts/evaluate_ablation.py` cố định bộ 44 mục đã công bố (`c0ec2811…`). Chạy thử trên 64 mục: `hybrid_rrf_rerank` Hit@1 86,1%, Recall@5 92,4% trên 72 câu, bằng kết quả với 44 mục.
- **Kiểm chứng:** 2.646 Pytest đạt, 2 ca bỏ qua (cần Tesseract tiếng Việt), gồm nhóm chạy trên PostgreSQL 16 riêng cho kiểm thử; 433/433 Vitest (51 bộ); 92/92 RAG (`public-faqs`, trích dẫn 55/55, p50 34,97 ms, p95 56,3 ms); 49/49 hội thoại; OWASP 62/62 ở `offline`, `mock-llm`, `live-ollama`; 6/6 luồng Chrome và Edge; Ruff sạch. Toàn bộ câu mẫu và cách nói khác của gói FAQ mới (92 câu) trả đúng mục, đúng nguồn.
- **Cần thư viện xác nhận:** 21 mục FAQ đang chờ, mức phí và thời gian giữ sách.
- **Khi triển khai:** Chạy `alembic upgrade head` rồi nhập gói FAQ bằng `python -m app.cli import-knowledge`. Quay lại bản cũ thì hạ di trú về `0009_holds_and_password_reset`, thao tác này xóa lịch sử giao dịch VNPAY.

# Mượn trả tại quầy, giữ sách, phí trễ hạn, đặt lại mật khẩu và câu trả lời chatbot · 22/12/2026

Nhánh `feat/loan-fees-chat-ux` từ `ba3610a` (`main`).

- **Mượn trả:** Thủ thư xác nhận giao và nhận lại sách theo mã phiếu. Bạn đọc đăng ký, hủy và gia hạn trên web. `CIRCULATION_SELF_SERVICE=true` bật lại luồng một tài khoản cho buổi demo.
- **Phí trễ hạn:** `CIRCULATION_LATE_FEE_PER_DAY` (mặc định 1.000đ, `0` là tắt). Phí tạm tính khi sách chưa về, chốt khi nhận lại, thu hoặc miễn tại quầy và ghi nhật ký. Còn sách quá hạn hoặc nợ phí thì tạm dừng mượn và gia hạn. PostgreSQL thêm bản di trú `0008_late_fees`; SQLite tự thêm cột khi khởi động.
- **Giữ sách:** `CIRCULATION_HOLD_DAYS` (mặc định 3, `0` là tắt). Tác vụ nền mỗi giờ hủy phiếu quá hạn nhận, trả lại số bản và ghi nhật ký. Phiếu có từ trước được tính đủ một thời gian giữ mới.
- **Mức phí tối đa:** `CIRCULATION_LATE_FEE_MAX` cho một cuốn (mặc định `0` là không giới hạn).
- **Đặt lại mật khẩu:** Quản trị viên cấp mã 8 số dùng một lần, hiệu lực 30 phút, hủy sau 5 lần sai. Bạn đọc tự nhận mã qua email khi đã cấu hình SMTP. PostgreSQL thêm bản di trú `0009_holds_and_password_reset`.
- **Chatbot (`reader_help.py`):** Trả lời trực tiếp các câu về mượn, trả, gia hạn, phí, thẻ và mã phiếu theo cấu hình đang chạy. Câu có hai hoặc ba ý được trả lời đủ từng ý. Các câu trả lời mở đầu bằng kết luận, sau đó là các bước.
- **Kiểm tra nội dung (`content_guard.py`):** Từ chối xuất bản mục có câu ra lệnh cho AI, nêu đúng câu cần sửa. Không báo nhầm trên 34 mục tri thức và 27.969 sách hiện có.
- **Hiệu năng:** Nạp sẵn chủ đề gợi ý khi khởi động. Lần tìm đầu “Hàng hải” trên bản sao PostgreSQL giảm từ 1.379 ms xuống 138 ms.
- **Giao diện:** Trang Sách đang mượn, quầy mượn trả, thẻ sách trong chat, tra cứu và Góc học tập hiển thị hạn trả, phí và việc cần làm.
- **Kiểm chứng:** 2.601 Pytest đạt, 2 ca bỏ qua (cần Tesseract tiếng Việt); 424/424 Vitest (50 bộ); 92/92 RAG (`public-faqs`, trích dẫn 55/55); 49/49 hội thoại; OWASP 62/62 ở `offline`, `mock-llm`, `live-ollama`; 6/6 luồng Chrome và Edge; axe 0 lỗi, 0 tràn ngang trên các trang đã quét ở 320–1.440 px; Ruff sạch.
- **Kỳ vọng kiểm thử đã đổi theo hành vi mới:** câu chữ về thời hạn mượn và gia hạn, nhãn tình trạng sách, thao tác giao nhận do thủ thư thực hiện, vị trí ô sắp xếp và hộp thoại bỏ thay đổi trong `multi_browser_e2e.mjs`.
- **Tài liệu bảo vệ:** Slide (12 + 4) và `kich-ban.md` viết lại theo hệ thống hiện tại. Báo cáo Word nêu p sau hiệu chỉnh Holm, nguồn gốc bộ 20 câu hỏi và số đoạn vectơ hiện tại. Bản LaTeX dài được ghi rõ là bản lưu trữ.
- **Cần thư viện xác nhận:** Thời gian giữ sách và mức phí áp dụng. Các trang LIC đang ghi 500đ và 1.000đ.
- **Khi triển khai:** Chạy `alembic upgrade head` trước khi mở bản mới. Muốn quay lại bản cũ thì hạ di trú về `0007_pg_perf_tuning`, thao tác này xóa dữ liệu phí, hạn nhận sách và mã đặt lại.
- **Chưa làm:** Đóng phí trực tuyến. Việc này cần tài khoản nhận tiền chính thức của thư viện.

# Hoàn thiện giao diện, phông chữ tiếng Việt, giám sát máy chủ đơn và báo cáo Word · 22/12/2026

Nhánh `polish/ui-ux-server-perf` từ `472bfc9` (`main`). Đã hoàn tất gói cải thiện toàn diện không thêm tính năng mới:
- **Giám sát máy chủ đơn (`postgres.py`, `AdminOverview.jsx`):** Loại bỏ thẻ `Laptop` thừa khỏi trạng thái dịch vụ và đổi nhãn máy chủ sang `Máy chủ` (`Máy chủ · Đang phục vụ`), bổ sung thẻ `Tìm kiếm ngữ nghĩa (Qdrant)` (và `Cơ sở dữ liệu SQLite` ở chế độ SQLite) cân bằng lưới 3×3 / 4×2 không ô trống.
- **Sửa dứt điểm lỗi phông chữ tiếng Việt (`main.jsx`, `style.css`, `vite.config.js`, `main.py`):** Gỡ `@fontsource-variable/lora` (tập con tiếng Việt bị lệch nét 400 trong chữ đậm), thống nhất `Be Vietnam Pro` (400–700) trên toàn ứng dụng (`-67 kB` tệp `.woff2`) và đăng ký `font/woff2` MIME trong FastAPI `StaticFiles`.
- **Tối ưu tốc độ giao diện & bố cục bạn đọc/quản trị:** Thêm bộ nhớ đệm đọc ngắn hạn theo phiên (`WeakMap` trong `chatApi.js`, tự xóa ngay khi có thao tác ghi hoặc đổi phiên), nạp lười trước theo thời gian rảnh (`requestIdleCallback`), tiết lưu nhắc hạn mượn; tinh gọn thanh tìm kiếm danh mục một hàng kèm nút xóa nhanh, thẻ chủ đề 3×2, khung tải mềm, lưới 2 cột cân đối cho `Góc học tập`, thẻ chào hỏi nổi khối và chuyển động 180 ms tôn trọng `prefers-reduced-motion`; quản trị lược bỏ tiêu đề tầng lặp, thêm KPI + khung trống cho `Yêu cầu gia hạn`, căn chuẩn biểu mẫu `Phân công` ở `Công việc & đối chiếu`.
- **Mở rộng bộ hình minh họa FAQ chính thức (`faqGuideIndex.js`, `GuideImage.jsx`, `ChatMessage.jsx`, `Admin.jsx`, `style.css`):** Trích xuất bổ sung **21 trang WebP tải lười** (cùng 3 trang OPAC hiện có thành **24 hình minh họa** kèm `frontend/src/assets/faq-guides/provenance.json` ghi rõ `source_url` & mã băm SHA-256, loại trừ tuyệt đối các trang ví dụ đăng nhập) từ các tài liệu PDF chính thức của LIC UTH (OPAC tìm nâng cao AND/OR/NOT, tình trạng RỖI/BẬN, ký hiệu kho xếp giá `KS1V/KS2V/KS3V`, đăng ký mượn, xem sách đang mượn, tải ebook; Thư viện số DSpace đăng ký, tìm kiếm, bộ sưu tập, xem toàn văn; tổng quan 3 cơ sở, phòng đọc, quầy mượn trả, phòng máy tính, CSDL điện tử, STINET, học liệu mở). Nâng cấp `GuideImage` thành lưới nhiều bước cân đối + hộp xem phóng to hỗ trợ chuyển bước bằng nút và phím mũi tên, giữ nguyên chốt an toàn chỉ hiển thị trên FAQ đã rà soát (`answered`/`reviewed_public`, không gắn ảnh vào mục `needs_confirmation`) và hiển thị nhãn `Có N hình minh họa` trong `Kho tri thức` quản trị.
- **Rà soát toàn bộ và đồng bộ báo cáo Word:** Đọc kiểm tra trọn bộ 375 khối văn bản, 45 từ viết tắt, 43 tài liệu tham khảo và toàn bộ sơ đồ của [Bao-cao-HKDN-Nhom4-UTH.docx](docs/thesis/bao-cao-hkdn/Bao-cao-HKDN-Nhom4-UTH.docx): loại bỏ hoàn toàn các mục lạc hậu (`PostgreSQL 16/17`, `0006_perf_indexes`, `kiểm thử sáu tầng`, `đồng bộ đa nút`, `ở mốc khảo sát`, câu dẫn phụ lục cũ, từ viết tắt thừa `CNTT`/`HKDN`/`STT`/`Continuous Integration`, lỗi dấu nháy LaTeX trong `[31]`, và sơ đồ `08-postgres.png` `rev 0006` cũ ở Phụ lục A); cập nhật đồng bộ sang `0007_pg_perf_tuning`, `2.468 Pytest`, `405/405 Vitest (47 bộ)`, tối ưu Ollama/Qdrant in-RAM, bộ 24 hình minh họa FAQ và 4 sơ đồ TikZ vẽ lại sắc nét (`Hình 3.1`, `Hình 3.3`, `Hình 4.1`, `Phụ lục A`); cập nhật Mục lục/Danh sách bảng/Danh sách hình qua Microsoft Word (`0` chuỗi cấm/lạc hậu, `0` lỗi XML/LaTeX).
- **Kiểm chứng:** `405/405` Vitest (`47/47` bộ), Vite 8 build sạch (`675 ms`), `92/92` RAG `public-faqs` (`55/55` trích dẫn, `36/36` từ chối, p50 `26,31 ms`, p95 `41,89 ms`), `0` lỗi Ruff, `verify_hkdn_evidence.py` PASS, `check_contributions.py` PASS, Playwright Edge kiểm tra trực quan giao diện sáng/tối, lightbox và di động `390 px` (`0` lỗi trang, `0` tràn ngang). Không tự ý merge `main` hoặc triển khai production.

# Nâng cấp nhập tài liệu và kho tri thức từ tệp · PR #9

Tiếp nối `370d0a5` trên nhánh `feat/admin-workspace`. Đã nâng cấp bộ đọc tệp Excel/CSV và giao diện xem trước cho cả **Danh mục tài liệu** và **Kho tri thức**: tránh nhận nhầm tên cột (`Mã sách`, `Mã câu hỏi`, `Nhà xuất bản`), bỏ qua dòng tiêu đề bảng đơn ô, hiển thị dữ liệu mẫu (`VD: ...`) ngay dưới từng cột, cảnh báo trực tiếp trùng trường/thiếu cột bắt buộc, nhận diện đầy đủ nhãn `Dạng tài liệu` thật của OPAC UTH (`Sách truyền thống`, `Tài liệu số (Toàn văn)`, `Luận án, luận văn`, `Báo tạp chí`, `CD-ROM`), bảo toàn giá trị sai định dạng thay vì tự mặc định ngầm, khóa an toàn chế độ bản nháp khi tắt xuất bản, xóa lỗi trùng URL nội lô khi sửa dòng đầu và chỉ tính bản ghi đã có trong CSDL cho xác nhận ghi đè.

Kiểm chứng cục bộ đạt: **98/98** pytest liên quan gồm 2 ca OCR tiếng Việt (`REQUIRE_VIE_OCR=1`, 0 skip), **382/382** Vitest (43 tệp), Vite build, Ruff, `verify_hkdn_evidence.py`, Chrome E2E 390/1366 px cho cả danh mục lẫn kho tri thức, và diễn tập dữ liệu thật thư viện UTH (98 sách thật qua XLSX/CSV/JSON/DOCX, 34 FAQ thật, 9 PDF chính thức của LIC, và Chrome E2E trên fixture cô lập 500 sách thật đối chiếu hiển thị trên trang tra cứu công khai; mọi server tạm đã tắt). Xem [sổ tay](docs/admin-workspace.md) và [hồ sơ + 6 ảnh kiểm chứng](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/admin-workspace/README.md). Kiểm tra CI theo SHA mới trên PR #9. Không merge `main`, không triển khai production, không bật tác vụ PowerShell tự động.

# Tối ưu quản trị di động · PR #9

Tiếp nối `99ffcdd`. Đã kiểm tra 13 phân hệ ở bốn chiều rộng điện thoại, bộ hồi quy 390/768/1366/1920, 379 Vitest và build Vite. Xem [ảnh và dữ liệu](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/admin-workspace/README.md). Bộ ảnh đầy đủ ở `output/admin8/mobile-ux.zip`. Kiểm tra CI theo SHA mới. Chưa thử điện thoại vật lý. Không merge, triển khai hoặc bật tác vụ tự động.

# Cổng quản trị UTH · 21/12/2026

Nhánh `feat/admin-workspace`, nền `2763a9b`. Đã cập nhật 13 phân hệ, [sổ tay](docs/admin-workspace.md), [ma trận, ảnh và phép đo](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/admin-workspace/README.md), chương 4 và slide 9. Vite build, 379 Vitest, 85 pytest theo phạm vi, Ruff và kiểm tra bằng chứng HKDN đạt. Đã kiểm tra bằng Chrome trên SQLite tạm. Bộ 104 ảnh ở `output/admin8/admin-104.zip` trên máy thực hiện. CI kiểm tra theo SHA của PR. Không merge hoặc triển khai.

Còn cần kiểm chứng độ trễ đuôi khi mở tổng quan, các thao tác ghi theo từng vai trò và OCR, đồng bộ, RAG với dịch vụ tích hợp. Không bật tác vụ PowerShell tự động. Giữ nguyên các mốc lịch sử bên dưới.

# Checkpoint tối ưu API UTH

Đầu vào sạch: `391c74acb108298daa519d5a9e56638e13d0b94a`, từ native Codex **Kiểm tra tiến trình và dự án**. Nhánh cục bộ cloud `uth-api-perf-20261220`, không có remote. Không nhập đè bản tích hợp trước; không thay checkout Windows, không push hay deploy. Xem [báo cáo](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/2026-12-20-api-performance-review.md).

| Mã | Tiêu chí | Tình trạng / bước tới |
| --- | --- | --- |
| API-P0-1 | Kiểm kê METHOD+route thực, đánh dấu test thành công có bằng chứng | **Đạt fixture**: 116/116 có 2xx/3xx trong test pass; 467 + 1 + 26 = 494 ca đạt, 2 skip OCR vie và 3 ngoài phạm vi. Ma trận chỉ có metadata đã làm sạch. |
| API-P0-2 | Giữ hợp đồng và PostgreSQL rollback | **Đạt cục bộ**: 26 test PostgreSQL/Shared, migrations/rollback, Qdrant local và các nhóm API thay đổi. Chưa mở staging. |
| API-P1-1 | Loại truy vấn đếm admin trùng mà không cache hay đổi quyền | **Đạt** `e508f4d`: 3→2 / 4→3 câu đọc, parity JSON 15 fixture. |
| API-P1-2 | Gộp kiểm quota, giữ tiền kiểm và kiểm giao dịch | **Đạt** `f9ab727`: 4→2 / 7→2, JSON/SSE. Tiếp đo TTFT với AI thật. |
| API-P1-3 | Lấy tin theo 10 chủ đề qua ít lượt DB, giữ thứ tự và dữ liệu mới | **Đạt cục bộ** `d798a27`: 20→2 SQL; 721,86→130,66 ms qua proxy ~30 ms cho bước tin, không đổi SQLite. |
| API-P1-4 | p95 ≤500 ms khi 50 khách trên staging, kiểm bao phủ dữ liệu thật được phép | **Chưa xác minh**, không lấy p50 hoặc fixture để thay cổng. Chạy sau khi có staging riêng. |
| API-P2-1 | Checkpoint lệnh chạy, dữ liệu, SHA hoặc giới hạn | **Đạt**: báo cáo, ma trận và gói Git. Không chứa DSN hoặc tài khoản thật. |

Phiên cuối chạy `scripts/audit_api_fixture_routes.py` với bộ ca chức năng cho phép; PostgreSQL 16.16 TCP loopback đã dừng. Lệnh Git kiểm `git diff --check` và `git status --short --branch`. Không có công việc nền hay benchmark đang chạy. Tiếp từ API-P1-4 và thử OCR `vie` tại môi trường riêng khi điều kiện đủ. Không chạy Codex CLI.


## Tiếp tục: cho tải lớn, tồn kho và OCR

HEAD mã đã kiểm `53e0e2494d451c790d18c7aeae95e7ab8414eecc`; commit tài liệu chỉ thêm chứng cứ. Không sửa máy phục vụ hoặc bản Codex. [Báo cáo](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/2026-12-20-stability-round.md), [A/B](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/UTH-Do-HTTP-AB-391c74a-ae737ee.md), [ma trận](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/api-route-matrix.csv).

| Mã | Tiêu chí | Trạng thái |
| --- | --- | --- |
| API-P0-1 / API-P0-2 | Từng API có quan sát thành công và migration hồi quy | **Đạt fixture**: 116/116; 478 chức năng + 27 PostgreSQL/Shared; 0 skip, 3 ngoài phạm vi. PostgreSQL 16.16 loopback dừng. |
| API-P0-3 | Hai ca OCR vie bỏ qua trước được thực thi với ngôn ngữ thật | **Đạt fixture** 2/2 trong 478 test, `REQUIRE_VIE_OCR=1`; còn kiểm tài liệu được phép ở staging. |
| API-P1-4 | Cổng tra cứu mặc định mọi lượt p95 ≤500 ms, 50 khách | **Chưa đạt trên cloud**: bản `ae737ee` 2/4 lượt; 1.600/1.600 HTTP 200, SHA giống. Chưa phải phép đo staging và không dùng tải hỗn hợp thay cổng. |
| API-P1-5 | Tránh đọc lặp dữ liệu tồn kho, không làm sai lượng có sẵn | **Đạt cục bộ** `43bbda4`: PostgreSQL 8→1 câu SQL tồn kho/2→1 giao dịch lọc + trang; SQLite 8→3 và chi tiết 4→2. Không thay độ mới, quyền hay bài tra cứu mặc định. |
| API-P2-2 | Đổi trang đúng focus và giữ kết quả khi lỗi | **Đạt cục bộ** `53e0e24`: 338/338 Vitest, build 104 module, Edge 390/1366 qua fixture. |

Lệnh cuối: `scripts/audit_api_fixture_routes.py` với whitelist kiểm chức năng, `REQUIRE_VIE_OCR=1`; nhóm mô phỏng PostgreSQL + migration/Shared; full frontend Vitest, Vite build, Edge loopback của đúng mã. Ruff/Git diff sạch. Không còn tiến trình test hoặc PostgreSQL đang chạy trong cửa sổ này. Tiếp: tách máy phát tải và staging, đo giới hạn p95 và soak theo API-P1-4; không tự giảm ngưỡng hoặc phát hành.


## Chuẩn bị nhánh kiểm thử trước phát hành

Windows clone trực tiếp team remote cho thấy `origin/main` là `391c74a`, không lệch lịch sử so với ứng viên đã kiểm `a3b3eb1`. Bản gốc phục vụ không thay đổi. Nhánh `uth-release-candidate-20261220` chỉ dành cho CI và review; không phải phê duyệt merge hoặc deploy.

Lượt Windows cô lập: 46 smoke backend đạt (1 ngoài phạm vi), 25/25 frontend, Vite production 104 module, kiểm danh sách publish/diff chính sách đóng góp đều đạt. Cây mã runtime, tests và scripts không đổi từ `a3b3eb1`; commit này chỉ lưu đánh giá. Xem [biên bản release candidate](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/2026-12-20-release-candidate.md). Sau push, tra workflow Verify theo đúng SHA. Production vẫn chưa đạt: cổng p95 từng lượt, staging 24–72 giờ, diễn tập restore/rollback, Qdrant/AI tích hợp chưa xác minh.


## Đợt Production Readiness tiếp nối 6742458

Khôi phục cloud cấp mới từ GitHub + bundle runner Library xác minh; không ghi Windows checkout đang phục vụ, production, main, staging chưa xác minh, quyền/chi phí. App giữ mã đo `be638ed` và UI `de2001a` ở cây mã `4f02b0c1029da360678e33aac24efd308bdf89e1`.

- Baseline 10/25/50, 5 cặp: 6742458 chỉ 1/5 ≤500, toàn bộ 3.000 HTTP thành công, không lệch JSON. Profile chạy riêng: 200 checkout/100 request; CPU handler p95 7,82 ms, checkout p95 129,59 ms, thời gian trong PG (trừ checkout) p95 108,02 ms; không coi p95 hiệu là phép đo khác.
- Candidate measured `be638ed` 5/5 ở mức 50, p95 544,98→436,92 ms trung vị theo lượt; 3.000/3.000 cùng SHA JSON; 200→100 checkout/100. Giữ dữ liệu mới khi tồn kho và biểu ghi đổi; no TTL, có fallback.
- Functional 478 fixture (OCR vie+eng thật, không skip) + 29 PostgreSQL tạm: **507** đạt, 3 ca ngoài phạm vi không chọn. Hợp nhất 116/116 route HTTP có test thành công. DB thử đã dừng. UI Edge build 104 module, fixture 9/9 trên 390/768/1440, 29 test nhắm đích; hai blob UI tương đương Windows. Restore/rollback synthetic PostgreSQL 16.16 đã chạy.
- Tiếp: trên commit tài liệu thực hiện gate local lần cuối đúng SHA; Verify push đúng SHA và draft PR. Không đánh đồng local với staging hoặc soak 24h. Staging/PG/Qdrant/AI tương đương chưa xác minh; **NO-GO production**.

## 20/12/2026 · Bàn giao từ dad6f36

Nhánh `release/hkdn-evidence-20261220` kế thừa origin/main. Không merge hoặc phát hành. Benchmark staging và soak 24–72 giờ ngoài phạm vi.
Đang chạy pytest, kiểm tra giao diện và RAG trên fixture. Đo hai URL với trang mặc định 20 và trang 5 mục lịch sử. Giữ số liệu trượt của driver dùng chung kết nối, kiểm tra độc lập từng người dùng. DB riêng `hkdn-gate-pg-2012` (ID a127582dcb52) dùng UTH_TEST_PG. SQLite restore self-test đạt sau sửa thu hồi token/OTP. Kiểm tra kết quả cuối tại docs/validation/hkdn-release.md và Verify theo SHA.

### Tiếp nối sau khi phiên Codex hết lượt

Bảo toàn Windows `release/hkdn-evidence-20261220` và WIP chưa đưa sang; clone cloud riêng, đầu vào `dad6f36`. Commit mã `4f34f50`, guard `fbaa49c`; xem [ma trận](docs/validation/hkdn-release.md).
- Frontend 354/354, build 104 module, Chromium 15/15 + Study & auth, npm audit 0. Backend 19 ca chọn lọc; sau guard 14 ca benchmark/parser; 8 ca PostgreSQL 16.16. SQLite restore và từ chối ghi đè PASS. Không dùng dữ liệu thật, không chấm holdout.
- Gate local mới A/B 5/5, 6.000 HTTP đúng digest; B @50 208,46/242,27/245,32/291,86/224,03 ms. Giữ các lần FAIL trước. Chưa xác minh no-regression giữa hai phiên bản. Mốc `44c7e86` đạt [Verify push #93](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50599614993) và [Verify PR #94](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50599670736), mỗi lượt 3/3 job.
- Report/slide nguồn Windows dựng lại 71/10 trang để giao riêng. Không đưa bản có thông tin bìa cá nhân lên PR. Không staging/soak (ngoài phạm vi), không merge/deploy. Mọi fixture đã dừng. Kiểm Verify theo từng SHA mới và các cổng còn thiếu trên môi trường được duyệt.

### Cải thiện tiếp trên PR #6

- Luồng đăng nhập: giữ trang và bản nháp khi mô-đun chưa tải được; thử tay một lần, hoặc đóng để tiếp tục; nếu vẫn lỗi, cho chọn tải lại trang. Không phát lại yêu cầu đăng nhập.
- Quản trị: chỉ hiện tải bản sao lưu SQLite khi nhận đúng loại cơ sở dữ liệu; PostgreSQL giữ hướng dẫn riêng, trạng thái chưa xác định không đoán là SQLite.
- Chat: hỏi lại nếu người đọc nhập thứ mâu thuẫn với ngày dương lịch có đủ năm thuộc nhóm ngày lễ được hỗ trợ, không tự chọn thông báo lịch.
- README và hướng dẫn phân biệt PostgreSQL trực tiếp với SQLite local; Swagger/OpenAPI chỉ ở chế độ test. Không thay migration, hạ ngưỡng đo, chạy tải hoặc gọi production.

### Chất lượng và tốc độ chatbot: tiếp sau 01225e9

- Câu hỏi ngắn về thẻ UTH và sửa ngày lễ giữ ngữ cảnh đúng; không xác nhận ảnh thẻ hoặc lịch chưa có nguồn. UI tạm nghỉ giữ bản nháp, theo một mốc chờ và không tự gửi.
- Chỉ đọc FAQ khi ý định cần bằng chứng: 1→0 ở câu từ chối ngoài phạm vi, JSON/SSE giữ nội dung. Prototype xếp hạng và snapshot PG không đạt kỳ vọng độ trễ ở mẫu nóng, không tích hợp. Số đo giữ nguyên cả các lượt bất lợi.
- 104 ca backend, 367/367 Vitest, Vite build, hai viewport Chromium fixture; [ma trận và giới hạn](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-chat-follow-up.md). CI cũ 01225e9 đạt cả push và PR; bản mới cần Verify riêng. Không merge/deploy/soak.

### Giờ phục vụ ngày lễ và giấy tờ: tiếp sau 4536bdc

- `e78c582`: trả đủ hai ý rõ ràng ở đúng phạm vi UTH, giữ thứ tự/trích nguồn và phân biệt chưa có lịch riêng hoặc VNeID chưa được xác nhận. Không thay quy tắc câu đơn.
- 116 backend chức năng đạt, 2 test giao diện nguồn chọn lọc đạt. Câu ghép kiểm thử đọc lịch 1 lần và giảm FAQ 1→0, không đo p95 hay dùng production/soak. Lưu [bằng chứng và giới hạn](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-chat-follow-up.md#tiếp-nối-hỏi-giờ-ngày-lễ-và-giấy-tờ-trong-cùng-tin-nhắn).
- `4536bdc` Verify push #97 và PR #98 xanh 3/3. Chờ CI đúng SHA mới; không merge/deploy. Câu chỉ hỏi một ý sau khi phủ định ý kia và ghép lịch ngày thường vẫn là phần tiếp theo.

### Chọn chủ đề rõ ràng: tiếp sau 69c4258

- `cd1f936`: sửa “không hỏi giờ … chỉ hỏi VNeID/thẻ”, giữ nội dung và nguồn của chủ đề đã chọn. Tin nhắn gốc được lưu, tóm tắt không coi chủ đề đã loại là ý định mới. Các câu có hai ý thật và câu có/không vẫn theo quy tắc cũ.
- 121 backend chức năng đạt. Ca chọn VNeID giảm lịch + FAQ 2→0; ca chọn lịch có nguồn giữ lượt lịch, bỏ FAQ. [Phạm vi và kiểm chứng](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-chat-follow-up.md#tiếp-nối-chỉ-trả-lời-chủ-đề-bạn-đọc-chọn). Chưa có p95; giữ câu nối ngắn làm rõ và thẻ trường ngoài làm hạng mục tiếp theo. Verify #99/#100 của 69c4258 xanh, SHA mới cần Verify riêng. Không merge/deploy.
### PR #6 · tiếp nối tại Windows

Đã rà `592c122` (Verify 3/3, không có luồng review chưa giải quyết). Giữ nguyên các sửa lỗi của PR và tiếp tục trên `release/hkdn-evidence-followup-20261220`. Nhánh cục bộ ban đầu lưu tại `77fc327`, không dùng làm nhánh phát hành. Không merge, không triển khai. Staging benchmark và soak 24–72 giờ ngoài phạm vi.

- `ac59fa4` sửa câu nối xác nhận VNeID sau khi loại chủ đề giờ mở cửa. Hai ca SSE lỗi trước sửa đã đạt cho khách và phiên đăng nhập. Kiểm soát ngược không nhắc lại thẻ đã bị loại. Tách UTH_POSTGRES_URL khỏi hai trình đánh giá.
- `4cca44e` giữ hợp đồng trang tra cứu, xác thực và mã hóa phản hồi trong cùng lượt chạy đồng bộ. 110 ca liên quan đạt. `c39c518` sửa phát hiện Chrome. Vite 105 module, 367 Vitest, 21 Worker, Chrome 15+2+3. Khôi phục DB thử qua 32 test và đối chiếu 30 bảng. Qdrant hoạt động và gián đoạn đều 92/92; so lại 72 câu cùng nhãn.
- Đã dựng lại báo cáo 71 trang và slide 10 trang. Cần chốt tải độc lập, chuyển dự phòng và xem Verify theo SHA cuối. Chi tiết trong [hồ sơ](docs/validation/hkdn-release.md).

### Chốt kiểm thử tại máy phát triển · PR #6

- Đã kiểm lại A `592c122` và B `4cca44e` bằng mã lấy từ Git. 92/92 cả khi bật và ngắt Qdrant. 72 truy vấn không đổi điểm. Ollama CPU có 3 RAG và 69 FAQ, 62/62 ca an toàn ở lần chạy riêng. Chưa xác minh GPU ổn định.
- Tra cứu mặc định 50 người đạt 5/5 trước và sau. Trung vị p95 375,64 → 337,45 ms. Giữ cả hồi quy trang 5 kết quả và một lần 503,51 ms khi đồng tải. Chạy `python scripts/verify_hkdn_evidence.py` để tính lại.
- `2ed01a9` thêm diễn tập Worker vào CI. Laptop → Instabox → laptop giữ phiên và cùng mã băm danh mục trên PostgreSQL 16 thử nghiệm. Chưa kiểm hạ tầng thật. Báo cáo, slide và kịch bản trong [hồ sơ bảo vệ](docs/thesis/bao-cao-hkdn/README.md).
- [Ma trận và bằng chứng](docs/validation/hkdn-release.md). Mốc mới nhất cần xem [Verify đúng SHA của PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) trước khi kết luận phần mềm. Không merge, không triển khai. Production NO-GO.

### PR #6 · xử lý Verify thất bại ở 9543ae4

[Job backend](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50617244897/job/156186695396) chỉ báo một ca lỗi, `test_channel_concurrent_multi_sender_bursts_parallel_and_race_free`. Hai job còn lại đạt. Log cho thấy ba người gửi không gặp nhau tại điểm đồng bộ. Log không ghi thứ tự thực thi từng yêu cầu trên runner.

- Tái hiện cùng lỗi bằng cách trì hoãn 2,2 giây tại hàm gửi giả lập cho msgr-2 và msgr-3 trong tiến trình thử. Tám luồng phát tải có thể cùng chờ phản hồi hoặc chờ khóa theo người gửi trước khi tới yêu cầu Zalo thứ 13. Khi tái hiện, Zalo bắt đầu ở 2,215 giây, sau hạn 2 giây. Cả 18 HTTP 200 và 12 gửi thành công vẫn không đủ để chứng minh có xử lý song song.
- Dùng một TestClient chung trong context, cấp đủ luồng để phát đồng thời cả 18 yêu cầu. Giữ điểm đồng bộ ba người và hạn 2 giây, sáu lần gửi trùng, kiểm khóa, lịch sử và 12 bản ghi. Kiểm thêm từng người phải có đủ lượt 1 và 2. Không sửa ứng dụng.
- Sau sửa, cùng phép trì hoãn đạt. Đối chứng âm đặt MAX_CONCURRENT_ANSWERS=1 riêng trong tiến trình thử làm ca này thất bại đúng ở kiểm tra song song. Chạy lặp với fixture mới đạt 80/80 trên Windows và 30/30 trên Linux Docker giới hạn hai CPU. `python -m pytest -ra tests/test_integrations.py` đạt 75/75. Ruff và diff sạch. Đối chiếu lại Verify ở commit thay thế trước khi chốt.

### PR #6 · xác minh sau khắc phục

Mốc mã và kiểm thử `cb9055d77ceacb370a6e0ea474f3c79d554cd765` đạt 3/3 job trên cả [Verify push](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618363198) và [Verify PR](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618367168). Không còn luồng review chưa giải quyết ở thời điểm kiểm. Đã đối chiếu 2.421 ca pytest, 367 Vitest, 21 Worker, trình duyệt, failover và dữ liệu trong [ma trận](docs/validation/hkdn-release.md). Bản ghi này chỉ cập nhật tài liệu. Khi bàn giao, kiểm tra [Checks](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) của commit tài liệu cuối, không cần tạo thêm commit chỉ để ghi SHA của chính nó.

Phần mềm và hồ sơ bảo vệ sẵn sàng trong phạm vi đã thử. Production NO-GO. Giữ kết quả bất lợi ở trang 5 kết quả khi đồng tải, hạn chế GPU và kiểm chứng hạ tầng thật trong hồ sơ. Không merge, không triển khai.

### PR #6 · tăng khả năng phục hồi sau 2af093b

- `0df3da5` ngắt tạm 15 giây khi Ollama timeout đọc hoặc trả 5xx. `86edbd5` tránh sao chép toàn bộ kết quả tra cứu trên trang đã có gợi ý và giữ kiểm tra tồn kho. `56c3e6b` bổ sung kiểm tra origin, diễn tập mất PostgreSQL, Qdrant và chuyển máy với cùng Worker.
- [Biên bản và số đo](docs/validation/hkdn-resilience.md). Cả hai cỡ trang đều đạt 5/5 khi đồng tải một CPU ở bản chốt. Trung vị p95 mặc định 50 người tăng từ 333,78 lên 362,78 ms, trang 5 giảm từ 309,36 xuống 276,21 ms. Đã giữ phép đo cũ vượt 500 ms.
- 189 ca liên quan đạt, kiểm riêng ba bộ PostgreSQL trên DB tạm và 36 ca giám sát, Docker, suy giảm và benchmark. Các nhóm có giao nhau. GPU 216 lượt có 9 RAG. FAQ và Qdrant 92/92. Không còn sai lệch ID sau khôi phục và thu hồi. Cảnh báo mất DB, quyền thử, kiểm tra heartbeat và phục hồi hàng đợi đạt.
- Xác minh [Verify của commit cuối](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) trước bàn giao. Staging benchmark và soak ngoài phạm vi. Chưa merge/deploy, không thay đổi quyền thật. Chưa có nghiệm thu hạ tầng đích, quyền và dữ liệu thật của đơn vị.

### Production 20/12/2026 · phát hành 96882a5 sau khi được phê duyệt

- [PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6) vẫn là draft, CI 3/3 ở `96882a5cbd4005b660e4260b62e2957ea42649dc`. Đã cập nhật Instabox trước, laptop sau. Không merge main, không đổi schema, quyền hay Worker. Task Windows chạy từ thư mục phát hành độc lập trong %LOCALAPPDATA%/uth-library-ha/releases. Đổi nhánh Git không còn tự cập nhật ứng dụng.
- Đã phục hồi thử bản dump mã hóa của schema uth_library trên PostgreSQL 17 tạm, pg_trgm ở public. Sau triển khai có đủ 27.969 đầu sách, 17 sequence hợp lệ, không đặt vượt tồn, hàng đợi trống. 9/9 mẫu Cloudflare chuyển sang Instabox rồi về laptop, 6/6 kiểm tra Instabox và 9/9 kiểm tra công khai đạt. Đã thử thêm hội thoại thẻ điện tử hai lượt và chặn khách vào quản trị.
- Hồ sơ cục bộ ở `output/hkdn-96882a5/NGHIEM-THU.md`. Đã chuẩn bị bản quay lui dab19b0 trên hai máy. Chưa xác minh cảnh báo ngoài, RPO/RTO, lịch sao lưu hay toàn bộ luồng ghi nghiệp vụ thật. Instabox có thể tự tạm dừng và còn khoảng 2,7 GiB trên /data lúc kiểm tra. Không suy ra SLA dài hạn.

### Khắc phục tải nền sau cảnh báo Disk IO

- Trong 95,84 giây trước thay đổi, hai origin online. Ba bảng danh mục có 24 lần quét tuần tự với 637.446 lượt dòng. PostgreSQL ghi nhận 110.899 lượt trúng bộ đệm và không tăng blks_read. Không thể suy ra mức Disk IO Balance từ các bộ đếm này.
- Đã tái hiện bằng ca thử PostgreSQL riêng và bỏ dựng báo cáo định kỳ trên cả hai origin. [Cách đo](docs/validation/hkdn-operations.md#giảm-tải-nền-khi-supabase-báo-disk-io). Đã dọn 567,2 MB cache build cũ trên Instabox, giữ nguyên volume, image và bản quay lui.

### 21/12/2026 · Giảm số lượt trao đổi PostgreSQL trên Instabox

- PR #6 đã merge và hai máy chạy `6e7da2f` trước đợt này. [Số đo và cách tái lập](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/instabox-latency.md). Trung vị giao dịch đọc trên Instabox giảm từ 869 xuống 349 ms. API quản trị local với độ trễ mô phỏng giảm từ 1.552 xuống 819 ms.
- Đạt 93 ca PostgreSQL, giao dịch, quản trị và suy giảm, thêm 109 ca tích hợp, webhook và bảo mật. Diễn tập PostgreSQL 16 cục bộ đạt cả khôi phục, thu hồi phiên, sự cố và quay lui. Không thay schema, quyền hay dữ liệu thực.
- Đã được phép merge khi CI đạt và triển khai lần lượt Instabox, laptop. Kiểm tra đúng commit, hai origin, cụm DB, tìm kiếm và chuyển tuyến. Giữ bản 6e7da2f để quay lui. Hồ sơ cục bộ tại `output/instabox-perf/`.

### 21/12/2026 · Nạp trang tra cứu khi khởi động

- PR #7 đã merge tại d193407, CI 3/3 cả trước và sau merge. Hai máy đã chạy 933a5c5, giữ làm bản quay lui. Hồ sơ cục bộ trong output/instabox-perf/NGHIEM-THU-7.md. Từng gặp 429 khi đo dồn hai đường dẫn sức khỏe.
- PostgreSQL nạp đúng đường tìm mặc định và gợi ý ID trang đầu, vẫn đọc lại phiên bản và tồn kho. [Phương pháp và kết quả](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/instabox-latency.md#khởi-động-postgresql-và-lần-tra-cứu-đầu). Trung vị lần tra cứu đầu sau nạp giảm từ 1.219 xuống 323 ms trên cơ sở dữ liệu thử. Đã kiểm tra thay đổi tồn kho và ẩn sách sau nạp.
- Người dùng cho phép merge và triển khai lần lượt cả hai máy khi CI đạt. Xác minh thêm --require-catalog, giữ nguyên hạn mức, dừng khi 429. Chưa dùng số đo giả lập thay cho kết quả máy thật.
