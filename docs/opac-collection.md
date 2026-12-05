# Thu thập biên mục OPAC

Dùng dữ liệu do thư viện cung cấp hoặc nguồn được phép thu thập. Trình thu thập mặc định tôn trọng robots và dừng khi nguồn từ chối. [Bộ nhập OPAC và MARC](opac-import.md) xử lý dữ liệu staging sau khi kiểm tra.

## Tiếp tục một bộ dữ liệu

Lấy thư mục staging từ cấu hình của lần thu thập trước. Chỉ chạy một worker cho thư mục đó, giữ nguyên khóa và checkpoint. Khi đã có gói danh mục cố định, dùng lệnh dưới để tiếp tục phần MARC còn thiếu. Thay đường dẫn bằng thư mục thực tế.

```powershell
$opacStage = 'backend/runtime/opac-public'
backend/.venv/Scripts/python scripts/collect_opac.py --output $opacStage --details-from-pack "$opacStage/catalog-listings.jsonl"
Get-Content "$opacStage/manifest.json"
```

Dùng `--defer-missing-marc` nếu cần ghi riêng các trang đã xác định đúng ID nhưng thiếu MARC. Manifest vẫn báo chưa hoàn tất cho đến khi xử lý các mục còn thiếu. Nếu cần làm mới danh mục và nguồn đã thay đổi, tạo thư mục staging mới để giữ hai lần thu thập tách biệt.

## Đối soát

- `pages/` chứa metadata danh mục theo nhóm. Các nhóm có thể trùng ID. Đếm ID duy nhất khi tổng hợp.
- `records/` chứa trường MARC công khai đến 8xx, với URL, thời điểm và checksum của snapshot. Số bản tài liệu rỗi cần kiểm tra tại nguồn vào lúc tra cứu.
- Đọc `phase`, `listing_records`, `detail_records`, `deferred_details` và `complete` trong manifest. `complete` chỉ xác nhận phạm vi inventory, nhóm và bước chi tiết đã chọn.
- API và collector chia sẻ giới hạn truy cập khi dùng cùng `DATA_DIR` trên cùng filesystem. Với nhiều máy hoặc volume, cần phối hợp lịch đọc nguồn.

Xem [kết quả nhập MARC](validation/2026-11-15-marc-integration.json) và [kiểm thử collector](../tests/test_opac_collection.py).
