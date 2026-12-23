# Nhập siêu dữ liệu DSpace công khai

Trình thu thập lưu bản chụp biểu ghi công khai tại `backend/runtime/uth-dspace/records/<uuid>.json`. Bước nhập đọc các bản chụp cục bộ và cập nhật danh mục trong cơ sở dữ liệu ở `UTH_POSTGRES_URL`.

Mỗi bản chụp chứa `source_url`, thời điểm `fetched_at` theo ISO có múi giờ, đối tượng DSpace `record` và `sha256`. Mã SHA-256 tính từ JSON UTF-8 chuẩn hóa của biểu ghi với `ensure_ascii=False`, `sort_keys=True` và `separators=(',', ':')`.

Chạy từ thư mục gốc của dự án.

```powershell
# Thu thập danh sách công khai và dùng lại bản chụp hợp lệ khi tiếp tục.
backend/.venv/Scripts/python.exe scripts/collect_dspace.py --output backend/runtime/uth-dspace
# Chuẩn bị và rà soát bản chụp trước khi ghi cơ sở dữ liệu.
backend/.venv/Scripts/python.exe scripts/import_dspace.py backend/runtime/uth-dspace/records --publish
# Sao lưu cơ sở dữ liệu bằng pg_dump, sau đó áp dụng thay đổi.
backend/.venv/Scripts/python.exe scripts/import_dspace.py backend/runtime/uth-dspace/records --publish --apply
# Dừng API trước khi mở Qdrant cục bộ từ dòng lệnh.
Push-Location backend
./.venv/Scripts/python.exe -m app.cli index --namespace books
Pop-Location
```

Trình thu thập chỉ đọc kho số công khai của UTH. Công cụ kiểm tra lại robots, dùng tối đa hai luồng xử lý với khoảng cách giữa các thời điểm bắt đầu yêu cầu ít nhất 0,25 giây hoặc lâu hơn theo robots, tôn trọng `Retry-After` và ghi điểm tiếp tục kèm mã băm chuẩn hóa. Các mã 401, 404 và 410 được ghi riêng cho từng mục. Công cụ không đăng nhập. Nếu gặp 403 trên toàn nguồn, robots từ chối hoặc nguồn liên tục báo bận, công cụ sẽ dừng. `--limit N` chỉ chạy thử một phần. Xem `manifest.json` để đối chiếu mục tiêu, số mục đã lấy, bị hạn chế, thất bại và còn lại. Trạng thái hoàn tất xác nhận toàn bộ mục trong danh sách đã được đối soát. Mỗi lần chỉ chạy một trình thu thập và một tiến trình giữ Qdrant cục bộ. Khi tiếp tục, công cụ giữ bản chụp thành công đầu tiên. Với mục có thay đổi hoặc bị rút, dùng quy trình đối soát bên dưới.

Ngày 31/10/2026, nhóm đối soát 5.578 mục, gồm 5.569 bản chụp công khai, 9 mục trả 401, 0 lỗi kỹ thuật và 0 mục còn chờ. Bước nhập chấp nhận 5.568 biểu ghi và cách ly một mục thiếu nhan đề. Tại mốc đó, danh mục chính có 5.569 biểu ghi, gồm dữ liệu OPAC khởi tạo. Áp dụng lần nữa nhập thêm 0 và bỏ qua 5.568 biểu ghi. Bản sao lưu ban đầu, dữ liệu lúc chạy, vectơ và trọng số được giữ cục bộ. Khi mới tải dự án về, thu thập và nhập dữ liệu hoặc phục hồi gói được phép sử dụng.

Nếu bỏ `--publish`, biểu ghi mới vẫn ở trạng thái nháp. Chỉ ghi danh mục khi có `--apply`. Báo cáo mặc định là `dspace-import-report.json` nằm cạnh thư mục chứa biểu ghi. Dùng `--report PATH` để đặt đường dẫn khác ngoài thư mục bản chụp. Nếu có mục bị loại, lệnh trả mã thoát 1 và ghi tên tệp kèm lý do. Khi dùng `--apply`, các mục hợp lệ vẫn được ghi trong một giao dịch dù một số mục khác bị loại. Đối chiếu báo cáo trước khi kết luận về độ bao phủ.

`normalize_snapshot(snapshot, published=False)` trả `BookInput`. Hàm yêu cầu URL và UUID chuẩn của cùng một mục UTH, mã băm nội dung khớp, thời điểm có múi giờ, kiểu biểu ghi hợp lệ và các cờ xác định rõ mục đã lưu trữ, có thể tìm thấy và chưa bị rút. Các trường tóm tắt, năm và tình trạng còn sách giữ trống nếu nguồn thiếu dữ liệu. Nếu năm xuất bản không rõ hoặc có nhiều giá trị, trường năm được để trống. Những mục ghi rõ vai trò hướng dẫn như `GVHD`, `CBHD` hoặc người hướng dẫn được bỏ khỏi tên tác giả hiển thị. Biểu ghi có trường quá dài được đưa ra xem xét. Các tệp JSON lỗi hoặc có tên tệp lệch định danh nguồn đều được báo cáo.

Quy trình nhập ghi trong một giao dịch và nhận diện tài liệu theo URL nguồn. Biểu ghi đã tồn tại được bỏ qua để giữ sửa đổi của người vận hành, trạng thái nháp và trạng thái đã rút. Biểu ghi mất nguồn được xử lý qua bước đối soát.

## Làm mới gia tăng và đối soát

Dùng `scripts/reconcile_dspace.py` để làm mới có kiểm duyệt dựa trên sơ đồ trang DSpace và danh mục đang dùng.

```powershell
# 1. Làm mới theo <lastmod> và ghi báo cáo xem trước ở chế độ chỉ đọc.
backend/.venv/Scripts/python.exe scripts/reconcile_dspace.py --output backend/runtime/uth-dspace --refresh lastmod --publish --report backend/runtime/uth-dspace/dspace-reconcile-report.json
# 2. Rà soát mục bị rút, có thay đổi, mới và bị loại.
# 3. Sao lưu cơ sở dữ liệu, sau đó áp dụng đúng thư mục đã rà trong một giao dịch.
backend/.venv/Scripts/python.exe scripts/reconcile_dspace.py --skip-collect --output backend/runtime/uth-dspace --apply --publish --report backend/runtime/uth-dspace/dspace-reconcile-report.json
# 4. Dừng API để mở Qdrant cục bộ, rồi dựng lại chỉ mục sách.
Push-Location backend
./.venv/Scripts/python.exe -m app.cli index --namespace books
Pop-Location
```

- **Khóa độc quyền.** `scripts/collect_dspace.py` lấy `collector.lock` không chờ trong từng thư mục đầu ra. Lượt thu thập thiếu mục hoặc dùng `--limit` sẽ từ chối phân loại mục cần rút và áp dụng `--apply`.
- **Làm mới theo `<lastmod>`.** `--refresh lastmod` mặc định dùng lại bản chụp hợp lệ nếu `<lastmod>` cũ hơn `fetched_at - 24h` hoặc khớp `sitemap_lastmod` đã ghi. Công cụ tải lại mục mới, mục đổi gần đây, mục trước đó không truy cập được và kiểm tra các URL trong danh mục nhưng vắng trong sơ đồ trang mới. Dùng `--refresh all` để tải lại toàn bộ.
- **Xem trước theo mặc định.** Khi chưa có `--apply`, công cụ chỉ đọc cơ sở dữ liệu trong một giao dịch chỉ đọc. Báo cáo JSON ghi từng quyết định và được đặt ngoài `records/`.
- **Áp dụng bằng `--apply`.** Ghi trong một giao dịch và tạo nhật ký `book.dspace_reconcile`.
  - Nguồn DSpace đã công bố nhưng mất hoặc bị từ chối ở hệ thống nguồn được chuyển về `published = 0`. Giữ biểu ghi, lịch sử và sách đến từ OPAC hoặc được nhập tay.
  - Cùng URL chuẩn nhưng đổi SHA-256 thì cập nhật trường biên mục, giữ trạng thái công bố hoặc nháp và bảo toàn sửa đổi của người vận hành. Việc đối chiếu dùng `book_dspace_sync.synced_fields_sha256`, nhật ký `audit`, `--baseline-records` nếu có và một lần kiểm tra trong giao dịch.
  - Mục mới vào dạng nháp. Chỉ dùng `--publish` khi muốn công bố. Mục từng bị rút rồi xuất hiện lại vẫn ở trạng thái nháp cho đến khi được duyệt.

## Lập lịch làm mới gia tăng

`scripts/scheduled_dspace_refresh.py` điều phối các bước khóa, làm mới `lastmod`, chạy xem trước, giữ sửa đổi của người vận hành và áp dụng trong một giao dịch.

```powershell
# Chạy một lần theo cấu hình mẫu cho lịch ngoài giờ.
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --config scripts/schedule/dspace-refresh.config.example.json

# Chỉ thu thập, xem trước và kiểm tra ngưỡng. Bỏ qua bước sao lưu và ghi cơ sở dữ liệu.
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --config scripts/schedule/dspace-refresh.config.example.json --dry-run-only

# Xem trạng thái, thời gian kể từ lượt cuối và số lần lỗi liên tiếp.
backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --status
```

### Các bước kiểm tra trước khi ghi

1. **Khóa độc quyền.** Lấy `scheduled-refresh.lock` và kiểm tra `collector.lock` trong thư mục đầu ra. Nếu một trong hai đang được giữ, lệnh trả mã 4, `decision="aborted_lock_held"` trước khi ghi dữ liệu.
2. **Thu thập gia tăng.** Dùng `--refresh lastmod` để tận dụng bản chụp hợp lệ. Tải các mục mới, mục thay đổi và mục đã công bố nhưng vừa biến mất. Nếu `failed > 0`, `stopped = true`, `complete = false` hoặc hệ thống nguồn gặp sự cố, lệnh trả mã 5 trước khi ghi dữ liệu.
3. **Xem trước chỉ đọc và kiểm tra ngưỡng.** Chạy `plan_reconciliation()` trong một giao dịch chỉ đọc. Các ngưỡng mặc định nằm trong `scripts/schedule/dspace-refresh.config.example.json`.
   - `max_withdrawals = 10` giới hạn tuyệt đối số mục rút.
   - `max_withdrawal_ratio = 0.02` giới hạn 2% khi danh mục DSpace đã công bố có ít nhất 100 mục.
   - `min_inventory_ratio = 0.85` đặt mức tối thiểu so với danh mục đã công bố khi có ít nhất 100 mục.
   - `max_rejected = 25` và `max_rejected_in_catalog = 10` giới hạn số mục bị loại.

   Nếu vượt ngưỡng, lệnh trả mã 3 với `decision="held_for_review"` trước bước sao lưu và ghi cơ sở dữ liệu. `dspace-reconcile-report.json` ghi chính xác các thay đổi đề xuất. Báo cáo của lượt chạy ghi các bước để người vận hành xử lý.
4. **Danh mục đã cập nhật.** Nếu không có thay đổi, lệnh bỏ qua sao lưu, `--apply` và dựng lại chỉ mục. Lượt chạy trả mã 0, `decision="noop_up_to_date"`.
5. **Sao lưu và kiểm tra bản sao.** Gọi `pg_dump` và lưu tại `<DATA_DIR>/backups/dspace-refresh/dspace-refresh-<UTC>-<run_id>/library.dump`. Đọc lại mục lục bằng `pg_restore --list` và yêu cầu có bảng sách trước khi áp dụng. Máy chạy lệnh cần `pg_dump` và `pg_restore` cùng phiên bản chính với máy chủ. Sao lưu lỗi trả mã 6 trước khi ghi cơ sở dữ liệu. Sau khi áp dụng thành công, giữ số thư mục `dspace-refresh-*` mới nhất theo `keep_backups`, mặc định là `14`. Bản sao lưu thủ công được quản lý riêng.
6. **Ghi giao dịch và tùy chọn dựng chỉ mục sách.** Áp dụng trong một giao dịch, ghi nhật ký `book.dspace_reconcile`. Nếu sách đã công bố thay đổi, `--reindex auto` mặc định gọi `python -m app.cli index --namespace books`. Khi API giữ khóa Qdrant cục bộ, bước dựng chỉ mục được hoãn với `status="deferred_qdrant_locked"` và mã 0. `--reindex cli` yêu cầu quyền truy cập độc quyền vào Qdrant và trả mã 7 nếu bị khóa. `--reindex off` bỏ qua bước dựng chỉ mục.
7. **Nhật ký và báo cáo.** Ghi nhật ký JSONL luân phiên tại `<output>/runs/scheduled-refresh.log.jsonl`. Báo cáo từng lượt nằm tại `<output>/runs/<UTC>-<run_id>.json`, tệp chỉ mục cập nhật nguyên tử tại `<output>/runs/latest.json` và lịch sử rút gọn tại `<output>/runs/history.jsonl`.

### Windows Task Scheduler, mặc định 03:15 giờ địa phương mỗi ngày

Để đổi ngưỡng hoặc đường dẫn, sao chép `scripts/schedule/dspace-refresh.config.example.json` vào `backend/runtime/dspace-refresh.config.json`, rồi đăng ký lịch từ thư mục gốc.

```powershell
# Xem trước XML được tạo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -RenderOnly -Time 03:15

# Đăng ký lịch 03:15 giờ địa phương, trễ ngẫu nhiên tối đa 10 phút, dùng IgnoreNew khi trùng lượt.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Time 03:15

# Xác minh hoặc hủy đăng ký.
schtasks.exe /Query /TN UTH-Library-DSpace-Refresh /FO LIST
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/schedule/windows/register-task.ps1 -Unregister
```

Tác vụ gọi `scripts/schedule/windows/run-dspace-refresh.ps1` theo cấu hình `scripts/schedule/windows/dspace-refresh-task.xml`.

### Lịch trên máy chủ Linux

- **Timer systemd.** Sao chép `scripts/schedule/linux/uth-dspace-refresh.service` và `scripts/schedule/linux/uth-dspace-refresh.timer` vào `/etc/systemd/system/`. Điều chỉnh đường dẫn, người dùng (`/opt/uth-library`, `uth-library`) và `OnCalendar=*-*-* 03:15:00` nếu cần. Chạy `sudo systemctl daemon-reload && sudo systemctl enable --now uth-dspace-refresh.timer`.
- **Cron.** Sau khi chỉnh đường dẫn, cài `scripts/schedule/linux/dspace-refresh.cron` vào `/etc/cron.d/uth-dspace-refresh`. Lịch hằng ngày là `15 3 * * *` và dùng `flock -n`.

### Xử lý lượt chạy bị giữ hoặc thất bại

- **Mã 3 (`held_for_review`).** Xem `<output>/runs/latest.json` và `<output>/dspace-reconcile-report.json`. Nếu đã xác nhận việc rút hoặc loại mục là đúng, áp dụng chính thư mục đã xem xét bằng lệnh dưới đây.

  ```powershell
  backend/.venv/Scripts/python.exe scripts/scheduled_dspace_refresh.py --skip-collect --config scripts/schedule/dspace-refresh.config.example.json --approve-withdrawals
  ```

  Nếu sơ đồ trang DSpace tạm thiếu dữ liệu, để lượt kế tiếp thu thập lại. Chỉ dùng `--approve-withdrawals` khi người vận hành đã kiểm tra và chạy thủ công.
- **Mã 4 (`aborted_lock_held`).** Đợi tiến trình thu thập hoặc làm mới đang giữ khóa kết thúc. Lượt bị giữ chưa ghi cơ sở dữ liệu.
- **Mã 5 (`aborted_collection_failed` hoặc `aborted_collection_incomplete`).** Xem `<output>/manifest.json` và `<output>/runs/scheduled-refresh.log.jsonl`. Lượt tiếp theo sẽ thử lại với `--refresh lastmod`.
- **Mã 6 (`aborted_backup_failed`).** Kiểm tra dung lượng đĩa, quyền thư mục sao lưu và việc máy đã cài `pg_dump`, `pg_restore` đúng phiên bản trước khi chạy lại.
- **Khôi phục.** Dừng API và khôi phục bản sao lưu trước khi ghi, tại `<DATA_DIR>/backups/dspace-refresh/dspace-refresh-<UTC>-<run_id>/library.dump`, vào một cơ sở dữ liệu mới. [Hướng dẫn khôi phục](operations.md#khôi-phục-và-quay-lui)

Danh mục chuẩn hóa, quét biểu ghi và so khớp gần đúng bằng Python. Khi có hàng nghìn biểu ghi, đo độ trễ tra cứu trong môi trường cần phục vụ. Bước nhập chỉ thay đổi dữ liệu danh mục.

Dựng chỉ mục sách trước buổi trình diễn sau khi nhập một lô lớn. Ở mốc 5.569 biểu ghi đã công bố, chỉ mục tạo 18.441 đoạn. Lần dựng CPU đầu tiên mất nhiều phút và giữ Qdrant cục bộ độc quyền. Lần dựng sau có thể tái sử dụng mã băm và vectơ đã lưu nếu dữ liệu giữ nguyên. Năm phép thử từ khóa trên danh mục cục bộ mất từ 680 đến 1.044 ms mỗi truy vấn. Tải đồng thời cần được đo riêng.
