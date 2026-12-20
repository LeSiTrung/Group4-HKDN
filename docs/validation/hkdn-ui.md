# Kiểm tra giao diện UTH ngày 20/12/2026

**PASS trên Chrome 159.0.8154.108, Windows, Node 24.20.0, npm 12.1.0.** Build Vite 8.4.1 từ nhánh PR #6 với mã giao diện `592c122` và trình chạy `c39c518`. Kết quả [chạy trình duyệt](hkdn-ui/browser.txt) dùng FastAPI thật với SQLite tạm, dữ liệu mẫu trong kho, tắt LLM và vector. Các trang sử dụng cùng tài khoản quản trị thử nghiệm trong ba phiên riêng biệt. Chưa kiểm tra thiết bị vật lý, Safari, công nghệ hỗ trợ hoặc dữ liệu triển khai.

| Khung nhìn (px) | Trợ lý | Tổng quan | Số trạng thái đạt |
|---|---|---|---|
| 390 × 844 sáng, cảm ứng | [Ảnh](hkdn-ui/390-chat.png) | [Ảnh](hkdn-ui/390-admin.png) | 5/5 |
| 768 × 1024 tối, cảm ứng | [Ảnh](hkdn-ui/768-chat.png) | [Ảnh](hkdn-ui/768-admin.png) | 5/5 |
| 1440 × 900 sáng | [Ảnh](hkdn-ui/1440-chat.png) | [Ảnh](hkdn-ui/1440-admin.png) | 5/5 |

Mỗi lượt mở trợ lý, gửi câu hỏi tra cứu và đợi ảnh hướng dẫn OPAC, tìm “Olympic” trong danh mục, đăng nhập quản trị, chuyển đến quản lý tài khoản. Playwright kiểm tra lỗi JavaScript, yêu cầu ra ngoài trong kịch bản này, tràn ngang trên các vùng chính (dung sai 1 px) và nút gửi tối thiểu 44 × 44 px với cảm ứng. Đã xem trực tiếp ảnh của cả ba khung nhìn. Đây là kiểm thử giao diện. Chất lượng nội dung câu trả lời cần đối chiếu riêng.

- Trước khi sửa, ô chat trên máy tính bảng hướng dẫn dùng Enter để gửi dù phím này xuống dòng. Đã đồng bộ gợi ý với hành vi nhập và tăng vùng chạm của các nút trong ô chat.
- Tiêu đề thanh quản trị bị cắt trên màn hình hẹp. Đã tránh lặp tên mục với ô chọn trên điện thoại. Nhãn “Tổng tài khoản” khớp với `counts.users`, gồm mọi vai trò.
- `npm audit` báo [PDF.js High](https://github.com/advisories/GHSA-hq66-cqwq-w95j) và [fflate Moderate](https://github.com/advisories/GHSA-px8p-9vwx-vf98). Đã nâng 5.7.284 → 6.5.438 và 0.8.2 → 0.8.4. Cài sạch từ lockfile và kiểm lại cho kết quả 0 cảnh báo. Dùng Node 22.13+ hoặc 24 cho PDF.js mới.

| Kiểm tra bổ sung | Kết quả |
|---|---|
| Vitest | 367/367 trong 39 tệp |
| Cloudflare worker | 21/21 |
| Vite | 105 module, build thành công |
| Học tập | 390 và 1440 px, OCR tiếng Việt trên PDF ảnh, DOCX, PDF văn bản, tìm nhanh, khôi phục bản nháp |
| Xác thực | 320, 390 và 1440 px, từ chối sai mật khẩu, đăng ký, xử lý bàn phím hẹp, điều hướng di động |

## Tái lập từ thư mục gốc

Cài Chrome, môi trường Python theo hướng dẫn dự án và giữ bản build dùng API cùng nguồn (không đặt `VITE_API_BASE_URL`). Chạy từng lệnh trong PowerShell, dừng nếu lệnh lỗi.

```powershell
npm.cmd ci --prefix frontend
npm.cmd audit --prefix frontend
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
node --test deploy/cloudflare/worker.test.mjs
backend/.venv/Scripts/python.exe scripts/check_responsive.py
```

[Trình chạy](../../scripts/check_responsive.py) tạo cơ sở dữ liệu tạm và mật khẩu ngẫu nhiên, dùng cổng loopback do hệ điều hành cấp rồi tắt dịch vụ. Nó in đường dẫn 15 ảnh vào `tmp/screens-*`. Các mã 401 khi kiểm tra phiên khách và cố ý nhập sai mật khẩu là phản hồi dự kiến. Lượt chạy trên GitHub Actions của các kịch bản học tập và xác thực vẫn dùng cổng mặc định 18091.
