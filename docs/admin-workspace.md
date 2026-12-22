# Sổ tay vận hành cổng quản trị UTH

Mở `#admin` sau khi đăng nhập. Dùng Ctrl+K hoặc ⌘K, gõ từ khóa có dấu hoặc không dấu, di chuyển bằng ↑ ↓ rồi nhấn Enter. Esc đóng hộp thoại. Trên điện thoại dùng danh sách phân hệ ngay dưới thanh trên cùng. Bảng chọn chỉ liệt kê chức năng được cấp cho phiên hiện tại.

## Dùng trên điện thoại

- Chọn phân hệ ở đầu trang. Nút mũi tên vòng tròn bên cạnh tải lại dữ liệu của phân hệ hiện tại.
- Trong **Danh mục tài liệu**, chạm **Nhập tài liệu** để mở lịch sử, nhập tệp hoặc JSON. Tìm theo nhan đề bằng phím tìm kiếm trên bàn phím hoặc nút kính lúp. Bộ lọc có hai hàng theo trạng thái và loại tài liệu.
- Trong **Kho tri thức**, chạm **Công cụ** để mở nhập, xuất, đối chiếu câu trùng và danh sách chờ duyệt. Khi chuyển trang bằng các nút cuối danh sách, màn hình trở về đầu kết quả. Kiểm tra tổng số mục đang chọn trước khi thao tác hàng loạt.
- Ở **Tài khoản người dùng**, xem vai trò, trạng thái và ngày tạo trên cùng thẻ. Các thao tác đổi vai trò và khóa nằm bên dưới thông tin của đúng tài khoản. Ở **Nhật ký kiểm duyệt**, mỗi sự kiện hiển thị thành một thẻ.

## Đầu ca

1. Quản trị viên xem **Tổng quan & Hệ thống**. Từ **Việc cần theo dõi**, mở từng hàng để xử lý. Dải bảy ngày có bảng số liệu đọc được bằng bàn phím. Khi xuất hiện cảnh báo về mẫu cũ, kiểm tra kết nối và làm mới trước khi báo cáo.
2. Thủ thư mở **Công việc & đối chiếu**, rà soát nội dung chờ duyệt và nguồn cần xác nhận. Kiểm tra **Lịch phục vụ** trước khi thay đổi giờ mở cửa.
3. Trong **Quản lý mượn trả**, đối chiếu bạn đọc, tài liệu, hạn trả và số bản. Tổng toàn kho vẫn giữ nguyên khi lọc danh sách. Khi bạn đọc đến quầy, nhập mã phiếu (ví dụ `#12`) để tìm, kiểm tra bản sách rồi xác nhận giao hoặc nhận lại. Sách trả trễ sẽ hiện số ngày và số tiền: thu tại quầy rồi ghi nhận, hoặc miễn phí kèm lý do. Khi bạn đọc đóng phí qua VNPAY, phiếu tự chuyển sang **Đã đóng phí**. Bảng **Giao dịch VNPAY thử nghiệm** tự mở nếu có giao dịch cần đối soát. Phiếu đăng ký quá hạn nhận sách sẽ tự hủy và trả lại số bản. Xử lý **Yêu cầu gia hạn** theo từng phiếu. Nếu thư viện tắt nghiệp vụ mượn trả, liên hệ quản trị viên để xác nhận cấu hình.

## Bổ sung và kiểm duyệt

- **Danh mục tài liệu** cho tìm theo nhan đề, tác giả hoặc chủ đề, kết hợp loại và trạng thái rồi nhập số trang. Đối chiếu tồn kho trước khi xác nhận thay đổi nhiều bản ghi.
- **Kho tri thức** cho tìm trong câu hỏi, nội dung và nguồn. Sắp theo tiêu đề hoặc hạn hiệu lực. Chọn tất cả chỉ áp dụng trang hiện tại. Các trang khác vẫn giữ lựa chọn. Đổi điều kiện tìm hoặc thứ tự sẽ bỏ chọn. Kiểm tra số mục trước khi xác nhận. Khi gặp phiên bản mới trên máy chủ, giữ lại phần đang soạn và mở lại mục để đối chiếu.
- **Nhập từ tệp** cho xem trước và lọc lỗi. Đối chiếu từng dòng OCR với bản gốc. Sửa nội dung mâu thuẫn, bỏ chọn dòng không dùng và chỉ đồng ý ghi đè sau khi kiểm tra nguồn. Xem lịch sử nhập trước khi thử lại nếu kết nối gián đoạn.
- Mở **Phản hồi chatbot** và **Khoảng trống tri thức** để xác định câu hỏi thiếu căn cứ. Loại bỏ dữ liệu cá nhân trước khi soạn bản nháp. Xác nhận nguồn, ngày kiểm tra và hiệu lực trước khi xuất bản. Nếu hệ thống báo mục có câu ra lệnh cho AI, mở mục đó, viết lại đoạn được nêu rồi xuất bản.

## Nhập tài liệu và kho tri thức từ Excel hoặc CSV

1. Mở **Danh mục tài liệu → Nhập từ tệp** hoặc **Kho tri thức → Nhập từ tệp**. Trên điện thoại mở **Nhập tài liệu** / **Công cụ** trước. Tải mẫu Excel nếu chưa có tệp và xóa hai dòng ví dụ trước khi dùng. Mỗi dòng là một bản ghi kèm URL HTTPS riêng (hoặc điền URL nguồn mặc định trong hộp thoại), dòng tiêu đề nằm trong 10 dòng đầu. Tối đa 10 tệp, tổng 10 MiB và 200 bản ghi mỗi lô.
2. Chọn tệp, giữ tắt **Cho phép xuất bản khi nhập** để lưu nháp. Khi tắt tùy chọn này, toàn bộ bản ghi từ tệp đều được lưu nháp kể cả khi cột xuất bản trong bảng tính ghi “Có”. Kiểm tra ngày đối chiếu rồi chọn **Phân tích & Xem trước**. CSV hỗ trợ dấu phẩy, chấm phẩy, tab hoặc gạch đứng, ưu tiên UTF-8 hoặc UTF-16 có BOM; đặt nội dung chứa dấu phân cách trong ngoặc kép.
3. Mở **Đối chiếu cột Excel / CSV**. Xem tên trang tính, dòng tiêu đề, ký hiệu cột và giá trị mẫu (`VD: ...`) lấy từ dòng dữ liệu đầu tiên. Hệ thống tự bỏ qua dòng tiêu đề bảng đơn ô phía trên, cảnh báo ngay khi thiếu cột bắt buộc (`Nhan đề` hoặc `Câu hỏi` & `Nội dung trả lời`) hoặc khi hai cột cùng chọn một trường. Chọn **Bỏ qua** cho các cột không cần lưu (như “Mã sách”, “Mã câu hỏi”). Đổi tên hai cột trùng tên trong tệp trước khi ghép riêng.
4. Bấm **Áp dụng và phân tích lại** trước khi sửa từng dòng. Quy tắc cùng tên áp dụng cho cả lô; nếu các tệp có cách hiểu khác nhau, tách thành từng lô. Phân tích lại đọc từ tệp gốc và thay thế chỉnh sửa/lựa chọn trước đó. Kết quả phân tích nền chỉ cho xem cách ghép cột; muốn đổi cột, chọn lại tệp ở chế độ trực tiếp.
5. Dùng **Đến dòng lỗi đầu tiên** hoặc tải Excel các dòng lỗi. Hệ thống giữ nguyên giá trị lỗi để cán bộ đối chiếu thay vì tự sửa ngầm (năm 4 chữ số, loại tài liệu, trạng thái kiểm duyệt, ngày đối chiếu/hiệu lực hợp lệ không ở tương lai, nhan đề/câu hỏi và URL). Tìm không dấu theo nhan đề, câu hỏi, tác giả, danh mục, chủ đề hoặc dòng; tìm kiếm không bỏ chọn các dòng đang bị ẩn. Soát danh sách **Đã chọn** trước khi nhập.
6. Kiểm tra tổng bản nháp và số mục xuất bản ở chân hộp thoại. Nếu bật cho phép xuất bản, ô trống dùng mặc định xuất bản, ô “Không” giữ nháp. Khi cập nhật đè ở danh mục tài liệu, trạng thái trong bản nhập thay thế trạng thái hiện có; chỉ các biểu ghi đã tồn tại trong CSDL mới yêu cầu xác nhận ghi đè. Đối chiếu số được thêm, cập nhật và bỏ qua với lịch sử nhập.

## Tác vụ chỉ dành cho quản trị viên

- **Tài khoản người dùng** dùng để tra cứu tài khoản và kiểm tra vai trò. Xác minh danh tính và thẩm quyền trước khi thay đổi. Khi người dùng quên mật khẩu, bấm **Cấp mã đặt lại** rồi đưa mã 8 số cho đúng người. Mã chỉ hiện một lần và hết hạn sau 30 phút.
- **Thu thập dữ liệu** cho theo dõi tiến độ và lỗi. Tại **Đồng bộ OPAC / DSpace**, chạy kiểm tra thử, đối chiếu số bản ghi và xác nhận riêng phần thu hồi. Nếu nguồn đổi, chạy kiểm tra lại. Giao diện phát hiện thay đổi theo thông tin nguồn nhận được. Chưa có cơ chế khóa phiên bản nguồn xuyên suốt lúc ghi.
- Trong **Nhật ký kiểm duyệt**, lọc theo thời gian, tác nhân và loại sự kiện. Đặt lại bộ lọc nếu thiếu kết quả. Khi phát hiện sai lệch, dừng thao tác hàng loạt, ghi nhận mã bản ghi và thời gian, kiểm tra lịch sử phiên bản trước khi sửa. Không giả định có thể hoàn tác mọi thay đổi.

Xem [hồ sơ kiểm thử](validation/admin-workspace/README.md) để phân biệt các luồng đã chạy trên trình duyệt và các tình huống kiểm thử thành phần.
