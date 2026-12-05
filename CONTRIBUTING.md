# Quy ước đóng góp

## Commit

Dùng Conventional Commits: `type(scope): mô tả ngắn`. Viết tiêu đề bằng tiếng Anh với động từ chỉ hành động và tối đa 72 ký tự. Phạm vi chỉ thành phần thay đổi như `llm`, `catalog`, `crawler`, `rag`, `training`, `eval`, `docs`.

Ví dụ:

```text
feat(catalog): add title and author filters
fix(crawler): honor robots exclusions before crawl delays
test(rag): cover interrupted index rebuild recovery
docs(ops): record local Docker acceptance checks
```

Mỗi commit giải quyết một thay đổi có ý nghĩa, kèm thành phần gọi, cấu hình và kiểm thử cần thiết. Tách các chức năng độc lập; giữ cùng nhau những phần không thể hoạt động riêng. Không tạo commit rỗng hoặc đổi định dạng vô nghĩa để tăng số lượng. `feat` cho tính năng, `fix` cho sửa lỗi, `docs` cho tài liệu, `test` cho kiểm thử, `perf` cho cải thiện hiệu năng đã đo; chỉ dùng `refactor` khi hành vi được giữ nguyên.

## Kiểm tra trước khi đẩy lên GitHub

```powershell
backend/.venv/Scripts/python.exe -m pytest
backend/.venv/Scripts/python.exe scripts/restore.py --self-test
backend/.venv/Scripts/python.exe scripts/evaluate.py --output tmp/evaluation-offline.json
Push-Location frontend
npm ci
npm test -- --run
npm run build
Pop-Location
git diff --check
git diff --cached --stat
```

Chạy kiểm tra phù hợp với thành phần thay đổi; chạy bộ hồi quy đầy đủ trước khi đẩy một đợt tích hợp. Dùng `git add -- đường-dẫn-cụ-thể` và đọc phần thay đổi đã đưa vào vùng chuẩn bị trước khi commit. Không đưa `.env`, mã truy cập, tài khoản và lịch sử bạn đọc, SQLite, bản sao lưu, dữ liệu lúc chạy, mô hình và điểm lưu, môi trường ảo hoặc tệp tạm vào Git. Chỉ đưa mã huấn luyện, tệp khai báo gói phụ thuộc và bằng chứng kỹ thuật đã loại thông tin nhạy cảm.

Đẩy thay đổi lên nhánh làm việc hiện tại bằng lệnh thông thường. Giữ lịch sử Git và chờ người phụ trách duyệt việc gộp vào `main`. Khi công bố kết quả, ghi rõ nguồn, điều kiện đo và giới hạn kiểm thử. Nghiệm thu cần thư viện và bạn đọc đánh giá riêng.
