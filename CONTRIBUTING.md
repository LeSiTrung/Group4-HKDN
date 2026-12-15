# Đóng góp

Mỗi commit nên giúp người duyệt hiểu một thay đổi độc lập. Dùng động từ tiếng Anh trong tiêu đề. Với `perf`, nêu phép đo. Với `refactor`, kiểm tra hành vi mà thành phần gọi đang dựa vào. CI kiểm tra cú pháp tiêu đề và phát hiện tệp cục bộ bị đưa vào Git.

Tiêu đề có dạng `type(scope): description`, tối đa 72 ký tự tính cả tiền tố. Kiểm tra tiêu đề dự kiến trước khi commit và kiểm tra các commit sắp đẩy lên `main` bằng hai lệnh sau (thay `origin/main` bằng nhánh cơ sở phù hợp nếu cần).

```sh
python scripts/check_contributions.py --subject "fix(deploy): preserve query strings"
python scripts/check_contributions.py --base origin/main --head HEAD
```

Đọc phần thay đổi đã đưa vào vùng chuẩn bị commit trước khi gửi. Bỏ mã truy cập và dữ liệu bạn đọc khỏi dữ liệu kiểm thử, nhật ký và minh chứng. Ghi rõ nguồn, điều kiện đo và phạm vi nghiệm thu khi công bố kết quả.

Đẩy thay đổi lên nhánh đang làm việc. Việc đẩy ghi đè lịch sử hoặc gộp vào `main` cần có sự đồng ý của người phụ trách.

Có thể bật kiểm tra tiêu đề ngay khi commit bằng `git config --local core.hooksPath .githooks` nếu kho làm việc chưa dùng bộ hook riêng. Hook ưu tiên môi trường ảo backend rồi tìm Python trong PATH. Bước Verify vẫn kiểm tra cả dải commit mới trên GitHub.
