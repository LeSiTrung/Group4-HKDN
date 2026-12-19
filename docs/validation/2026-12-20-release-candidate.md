# Đánh giá trước khi đưa UTH lên production

Ngày 20/12/2026. Máy Windows chỉ dùng bản clone riêng, không ghi checkout phục vụ. GitHub `LeSiTrung/Group4-HKDN`: HEAD main đã đối chiếu trực tiếp là `391c74acb108298daa519d5a9e56638e13d0b94a` trước khi tạo ứng viên. Cây mã ứng viên từ `a3b3eb1999febc6df880a7259296163f2cfe635d`; không cần rebase, không tiếp nhận file chưa commit. Commit biên bản chỉ đổi tài liệu.

**GO cho nhánh CI `uth-release-candidate-20261220`. NO-GO cho production ở thời điểm đánh giá.** Không push main, không bấm Release, không đổi Cloudflare, app serving hai node, Supabase hoặc Instabox. Workflow Verify chạy tự động trên push nhánh; Release chính thức chỉ chạy thủ công trên main và yêu cầu Verify thành công trên đúng commit push. Smoke container của Release mặc định SQLite và tắt AI/vector, không phải staging tương đương production.

## Chứng cứ

- ZIP nguồn khớp SHA-256 và Git bundle verify. `git diff --check`, `scripts/check_contributions.py` và rà pattern secret/artefact dữ liệu trên diff đạt trong phạm vi; không thấy thay đổi migration, Docker/compose, production Worker hay workflow. Không dùng đợt này để thay schema. Không coi rà pattern là rà toàn bộ bí mật.
- Windows clone tại đúng cây đã duyệt: **46** test chức năng đạt, 1 ca ngoài phạm vi không chọn; 52 route quan sát thành công trong lượt smoke chọn lọc; **25/25 test frontend ở ba file và Vite build production 104 module đạt**.
- Bản cùng cây mã trước commit tài liệu: **505** backend PostgreSQL/SQLite/OCR, **338** frontend, và **116/116** phương thức + template có phản hồi thành công từ test. Các lượt dùng fixture, không khẳng định mọi tình huống hay tích hợp thật. Không cộng thêm Windows smoke vào số tổng cũ.
- Tải so `391c74a` với `ae737ee` trên cloud: 1.600 phản hồi tra cứu giống nhau, nhưng chỉ 2/4 lượt tại 50 khách có p95 ≤500 ms. Đây **không phải** số hiệu năng ứng viên `a3b3eb1`/commit biên bản trên staging. Chưa chứng minh độ trễ AI/TTFT thực hoặc sức bền 24–72 giờ.

## Điều kiện còn thiếu trước khi phát hành

1. Verify GitHub cho đúng SHA ứng viên phải xanh; khi chuẩn bị main, xác nhận lại workflow chạy từ sự kiện push trên đúng SHA dự định phát hành. Không lấy kết quả một SHA khác hoặc CI nhánh làm giấy phép tự deploy.
2. Chạy staging được chủ dự án cấp quyền, tách tải khỏi máy ứng dụng, PostgreSQL/Qdrant tương đương hai origin, seed được phép/đã khử định danh và AI bật; kiểm p95 từng lượt ở 50 khách, lỗi/timeout, SSE TTFT/done, sức bền 24–72 giờ và failover.
3. Diễn tập sao lưu–khôi phục và quay lui trong môi trường cô lập: cùng version/extension/role, kiểm dữ liệu phát sinh sau lúc đổi, `verify_postgres_migration.py`, tránh để hai cụm ghi sai lệch. Khi được phê duyệt, xác nhận image digest/commit **từng origin** và phiên bản Worker riêng, không coi `/health` hoặc `/ready` là dấu xác minh SHA. Chuẩn bị quay về app image trước và kế hoạch khóa/đối soát ghi nếu đổi datastore.
