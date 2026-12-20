# Diễn tập vận hành và khôi phục HKDN

Đánh giá **chỉ trên dữ liệu tổng hợp**. Bằng chứng hiện có từ nhánh `release/hkdn-evidence-20261220`; khi rà, HEAD là `dad6f36` cùng các thay đổi chưa commit. Tệp số liệu không lưu SHA của ứng dụng, vì vậy không dùng để cam kết kết quả trên commit cuối hoặc production. [Bằng chứng tổng hợp](hkdn-restore.json) · [Quy trình vận hành](../operations.md) · [Hai máy và Worker](../../deploy/cloudflare/HA.md).

| Hạng mục | Kết luận | Bằng chứng hay giới hạn |
| --- | --- | --- |
| Sao lưu và khôi phục PostgreSQL | **PASS — fixture PostgreSQL 16.16** | Dump schema `uth_library`, có mã băm. Restore thiếu `pg_trgm` bị rollback toàn giao dịch, không còn schema dở dang. Sau khi cài extension, dữ liệu từng hàng của 30 bảng khớp nguồn thử (8 bảng có một hàng; còn lại rỗng), revision `0005_isbn`. Không phát hiện sai lệch hiện diện/trạng thái hàng chỉ mục, sequence hay mượn vượt tồn. |
| Thu hồi thông tin xác thực sau khôi phục | **PASS — fixture** | Đã xóa một phiên và một token kênh, đặt lại một thử thách OTP; đối chiếu lại 30 bảng với nguồn thử đã lọc. Cookie thử chuyển từ HTTP 200 sang 401. Không dùng việc thu hồi thông tin xác thực để xóa sổ giao dịch hay tự gửi lại thao tác. |
| Quay về điểm sao lưu | **PASS — fixture** | Số bản có thể mượn: 2 trước dump, 3 sau một thay đổi, 2 khi trỏ bản đã restore. Đây là phục hồi tại thời điểm backup, không giữ thay đổi phát sinh sau đó. |
| Xuất dự phòng từ snapshot mới nhất | **PASS — fixture, không phải cắt lưu lượng** | SQLite v4 xuất từ PG thử mới nhất giữ mức tồn 3, thu hồi phiên và token/OTP. SQLite không phải mặc định để quay lui production đang chạy PostgreSQL. |
| API kiểm tra hậu phục hồi | **PASS — fixture** | `/health`, `/ready`, tra cứu đều HTTP 200. Chưa xác minh bản triển khai, quyền runtime hay PostgreSQL 17 ở lần chạy này. Cấu hình Ollama/vector bị tắt. |
| Failover và phục hồi phụ thuộc thật | **NOT VERIFIED** | Cơ chế Worker, shard và outbox đã rà source; không đổi origin hay tạo gián đoạn trên production. Không có chứng cứ chuyển tải giữa hai origin đang chạy cùng DB, hoặc phục hồi Ollama/Qdrant thật trong lượt này. |
| Benchmark staging và soak 24–72 giờ | **OUT OF SCOPE** | Theo yêu cầu của đợt bàn giao HKDN; không thay bằng smoke nội bộ. |

## Trình tự vận hành

1. **Xác nhận đích trước thao tác.** Ghi SHA và digest ảnh của từng instance, phiên bản Worker, DB/schema/revision, cửa sổ bảo trì và người phê duyệt. `/health`/ `/ready` chỉ phản ánh sức khỏe/cluster, không chứng minh SHA đang phục vụ. Tách môi trường thử, tài khoản và kết nối lưu trữ khỏi production.
2. **Sao lưu PostgreSQL theo kế hoạch được duyệt.** Ghi thời điểm và phạm vi snapshot, lưu ngoài origin với phân quyền và mã hóa phù hợp. `pg_dump -Fc -n uth_library` không đóng gói đầy đủ extension và vai trò ngoài schema. Diễn tập `pg_restore --exit-on-error --single-transaction` vào **DB trống, tách biệt**, với `pg_trgm` đặt đúng schema và quyền runtime tối thiểu. Không in kết nối, dữ liệu người dùng hoặc credential vào log.
3. **Kiểm chứng trước khi mở ghi.** Đối chiếu revision, extension, quyền, số hàng/sequence, tồn kho/sổ giao dịch và tính nhất quán của chỉ mục theo `verify_postgres_migration.py`; nếu cần parity dữ liệu, đối chiếu với nguồn tại cùng thời điểm. Xác nhận sức khỏe, đọc danh mục, câu trả lời có nguồn và luồng đăng nhập mới bằng tài khoản thử. Với cửa sổ khôi phục được duyệt, thu hồi phiên trước khi cho truy cập, xóa token kênh/thử thách OTP đã sao lưu và cấu hình lại kênh; giữ trạng thái giao dịch chưa rõ để đối soát trước khi gửi lại.
4. **Phân biệt rollback ứng dụng, Worker và DB.** Nếu schema còn tương thích, quay về ảnh app đã kiểm và giữ DB hiện tại để bảo toàn ghi mới. Worker có phiên bản riêng; chỉ rollback phiên bản edge không tự đổi app hoặc DB. Nếu cần rollback dữ liệu, đóng ghi, xác nhận RPO và đối chiếu thay đổi sau backup, phục hồi sang DB mới rồi mới xem xét chuyển lưu lượng; không dùng SQLite cũ làm nguồn phục vụ.
5. **Theo dõi khi phát hành được phép.** Kiểm `/health` báo PostgreSQL; `/ready` của từng origin kiểm DB/mô hình và cùng cluster đúng node. Kiểm lỗi/timing theo request ID, pool DB, trạng thái outbox, kết quả cuối SSE và thời gian đến token; HTTP 200 của SSE có thể kết thúc lỗi. Worker chọn lại origin trước khi gửi yêu cầu; chỉ đọc GET/HEAD được thử origin khác sau lỗi kết nối, không tự phát lại POST. Dừng mở tải nếu cluster, revision, readiness, stock, hoặc giao dịch không khớp. Qdrant là chỉ mục phụ; kiểm fallback từ kho PostgreSQL khi chỉ mục không sẵn sàng.

## Chốt dừng và quay lui

- **Dừng trước khi mở ghi** nếu có bất kỳ lệch hàng dữ liệu, sequence vượt sai, tồn kho không khớp, extension/index thiếu, hoặc kết nối dự kiến là PostgreSQL nhưng ứng dụng báo SQLite. Với hai origin, cả hai phải có `/ready` HTTP 200, `database=true`, `model=true` theo cấu hình, cùng cluster và đúng nhãn node.
- **Dừng tăng lưu lượng** nếu thử luồng chính có 5xx, stream thiếu `done`, kết quả khác dự kiến hoặc giao dịch ở trạng thái chưa rõ. Bảo toàn log đã lọc và mốc ảnh/Worker, ưu tiên quay lui ứng dụng nếu schema tương thích; không tự áp dụng restore dữ liệu chỉ vì lỗi ứng dụng.
- Cổng nghiệm thu hiệu năng trong yêu cầu HKDN: p95 tra cứu mặc định không quá 500 ms ở 50 người dùng trên cả 5 lượt local độc lập, không lỗi hoặc sai lệch dữ liệu. Báo cáo diễn tập khôi phục này không chứng minh cổng đó. RPO/RTO production do chủ hệ thống phê duyệt sau diễn tập tương đương, không suy từ fixture.

Không có phát hành hay thay đổi production trong diễn tập. Không dùng SQLite self-test, báo cáo fixture hoặc một phản hồi 200 làm bằng chứng GO production.
