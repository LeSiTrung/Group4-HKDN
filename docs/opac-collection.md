# Thu thập biên mục OPAC

Dùng dữ liệu do thư viện cung cấp hoặc nguồn được phép thu thập. Trình thu thập mặc định tôn trọng robots và dừng khi nguồn từ chối. Kiểm tra dữ liệu tạm trước khi nhập. [Bộ nhập OPAC và MARC](opac-import.md)

## Tiếp tục một bộ dữ liệu

Lấy thư mục dữ liệu tạm từ cấu hình của lần thu thập trước. Chỉ chạy một tiến trình cho thư mục đó và giữ khóa cùng điểm lưu tiến độ. Khi đã có gói danh mục cố định, dùng lệnh dưới để tiếp tục phần MARC còn thiếu. Thay đường dẫn bằng thư mục thực tế.

```powershell
$opacStage = 'backend/runtime/opac-public'
backend/.venv/Scripts/python scripts/collect_opac.py --output $opacStage --details-from-pack "$opacStage/catalog-listings.jsonl"
Get-Content "$opacStage/manifest.json"
```

Dùng `--defer-missing-marc` nếu cần ghi riêng các trang đã xác định đúng ID nhưng thiếu MARC. Tệp kiểm kê vẫn báo chưa hoàn tất cho đến khi xử lý các mục còn thiếu. Nếu cần làm mới danh mục và nguồn đã thay đổi, dùng thư mục mới để tách hai lần thu thập.

## Đối soát

- `pages/` chứa siêu dữ liệu danh mục theo nhóm. Các nhóm có thể trùng ID. Đếm ID duy nhất khi tổng hợp.
- `records/` chứa các trường MARC công khai đến 8xx, với URL, thời điểm và mã kiểm tra toàn vẹn của bản chụp. Số bản rỗi cần kiểm tra tại nguồn vào lúc tra cứu.
- Đọc `phase`, `listing_records`, `detail_records`, `deferred_details` và `complete` trong `manifest.json`. `complete` chỉ xác nhận phạm vi danh mục, nhóm và bước chi tiết đã chọn.
- API và trình thu thập chia sẻ giới hạn truy cập khi dùng cùng `DATA_DIR` trên cùng hệ thống tệp. Với nhiều máy hoặc ổ dữ liệu, cần phối hợp lịch đọc nguồn.

Xem [kết quả nhập MARC](validation/2026-11-15-marc-integration.json) và [kiểm thử trình thu thập](../tests/test_opac_collection.py).
