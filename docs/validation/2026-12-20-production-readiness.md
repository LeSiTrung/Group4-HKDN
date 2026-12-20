# UTH — Hồ sơ sẵn sàng vận hành (đợt đầu)

Ngày 20/12/2026. Phạm vi: nhánh ứng viên `uth-release-candidate-20261220`, bắt đầu từ `6742458`, main đối chiếu `391c74a`. Không chạm production, main, Instabox/Windows đang phục vụ, quyền hay chi phí. Bản Windows dùng clone QA riêng; tải PostgreSQL 16.16 dùng cloud loopback và fixture tự tạo. Quyết định hiện tại: **NO-GO production**, chưa có staging/soak tương đương được xác minh.

## Tải HTTP và điều tra

Cùng fixture 2.501 tài liệu, query `Python`, nguồn local, trang đầu 5 mục, 100 request/mức 10/25/50, 5 lượt độc lập mỗi arm. Mỗi lượt tạo app/client/DB thử mới (cold app, không tuyên bố cache kernel/host bị xóa), một cold request và 3 lượt làm nóng riêng, giữ thứ tự A/B xen kẽ. AI/vector tắt, 50 workers = người dùng mô phỏng, các tiến trình dùng chung host cloud. Không đổi ngưỡng, size payload, dữ liệu, thứ tự view hay bỏ lượt chậm. Raw giữ thời gian từng request, HTTP status/hash, p50/95/99, thông lượng, lỗi, CPU/RSS mẫu app+client, số kết nối pool. RSS/CPU tiến trình PostgreSQL riêng không quan sát được từ môi trường này.

### Baseline mới: 391c74a → 6742458

| Lượt | p95 @50 391c74a (ms) | p95 @50 6742458 (ms) |
| --- | ---: | ---: |
| 1 | 592,97 | 582,27 |
| 2 | 650,97 | 465,81 |
| 3 | 556,33 | 552,49 |
| 4 | 558,97 | 584,61 |
| 5 | 600,88 | 673,79 |

**3.000/3.000** HTTP 200 và cùng SHA JSON chuẩn hóa ở hai phiên bản. Trung vị p95 theo lượt 10/25/50 lần lượt: 121,28 → 121,10 / 215,00 → 246,77 / 592,97 → 582,27 ms. Bản 6742458 chỉ đạt 1/5 ở 50; không dùng trung vị thay điều kiện từng lượt. Peak app+client khoảng 131% của một core, RSS 157,1 MiB, tối đa 25 lượt đợi kết nối quan sát được và pool 10.

### Hồ sơ chẩn đoán riêng, không dùng nghiệm thu

50 client ×100 request, 200 lượt checkout, không thiếu/lỗi mẫu; p95 HTTP 608,91 ms, ASGI 253,12 ms, thân handler 197,34 ms, CPU thân handler 7,82 ms. Checkout tổng từng request p95 129,59 ms; thời gian ở transaction trừ checkout p95 108,02 ms. Không suy p95 bằng lấy hiệu các phân vị. Một lượt baseline chậm dù thời gian checkout gần 0; không quy độc nhất cho pool/DB và chưa tách phần hàng chờ phía tạo tải. Hook chẩn đoán ban đầu vào app trước startup thất bại (không tạo số gate); đã sửa runner scratch rồi chạy phiên riêng.

### Tối ưu candidate be638ed, cùng tải so với 6742458

Nguyên nhân có bằng chứng trong fixture: tra cứu lặp lại đọc revision danh mục và tồn kho ở hai lần lấy kết nối, đóng góp vào việc chờ tại handler. Đã dùng một nhóm truy vấn read-only khi có gợi ý ID sách in cho cùng trang. Bộ nhớ nhỏ giữ **chỉ ID công khai**, không giữ số bản, JSON, nội dung tìm kiếm hay thông tin cá nhân. Đọc revision và tồn kho mới cho từng request; vẫn chạy đầy đủ xếp hạng/tra cứu; dùng tồn kho đọc sớm chỉ khi các ID in thực tế khớp, nếu đổi trang/đổi danh mục thì đọc theo đường cũ. Không nới TTL hoặc đổi điểm xếp hạng, kết quả, quyền. Đây không phải cam kết hai câu SELECT dưới READ COMMITTED cùng ảnh chụp. Đường cold, tra cứu nâng cao, SQLite và kho có danh tính người mượn không đổi mục đích.

Test tái hiện trước: **2** lượt lấy kết nối cho yêu cầu lặp; sau: **1**, cập nhật tồn kho trên request sau ngay cả khi revision danh mục giữ nguyên; bỏ xuất bản/tái xếp trang không làm lẫn số tồn kho của ID cũ. Đối chiếu JSON đầy đủ 3.000/3.000 HTTP 200 cùng hash. Kết quả tại 50:

| Lượt | p95 6742458 (ms) | p95 be638ed (ms) |
| --- | ---: | ---: |
| 1 | 485,87 | 448,27 |
| 2 | 544,98 | 451,34 |
| 3 | 684,04 | 393,36 |
| 4 | 508,78 | 436,92 |
| 5 | 807,51 | 367,13 |

Đạt local 5/5 ≤500, 2/5 ≤400. Median các phân vị theo lượt, để mô tả chứ không thay cổng:

| Client | p50 A→B ms | p95 A→B ms | p99 A→B ms | Thông lượng A→B (rps) | Lỗi A/B |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 64,34→50,13 | 107,90→89,80 | 139,36→112,68 | 136,71→170,39 | 0/0 |
| 25 | 165,62→116,25 | 215,83→179,88 | 232,68→214,20 | 141,12→185,64 | 0/0 |
| 50 | 354,89→208,26 | 544,98→436,92 | 682,63→499,94 | 117,23→175,10 | 0/0 |

Ở mức 50, pool max 10 giữ nguyên, 200→100 checkout mỗi 100 request, đợi pool cực đại lấy mẫu 29→0. App + client peak RSS 157,62→153,90 MiB, CPU đỉnh 117,04%→113,22% của một core. Median cold app 140,11→135,53 ms; sau đó 3 probe warm riêng 5,72→4,26 ms. Bộ số này đo commit prototype backend; bản RC giữ cây backend/test tương đương, ngoài patch UI và tài liệu. Lượt xác nhận theo SHA cuối được ghi riêng cùng PR/gói bàn giao; không dùng đây như thay cho staging.

## Kiểm giao diện

9/9 pha guest/reader/admin thực phát trên Edge headless bằng production build ở 390×844, 768×900, 1440×900. API fixture có kiểm thử tình huống đăng nhập chưa có phiên, SSE→JSON, lỗi phân trang và Admin Books 503, modal nhập, Audit, bàn phím và responsive. Không overflow, lỗi JS, warning console hoặc HTTP ra ngoài trong phiên thử. Bằng chứng ảnh chỉ có dữ liệu tổng hợp.

Đã sửa lỗi nhãn điều khiển cỡ chữ trong Study tại `de2001a`: màn hình đọc lớn nhưng nút aria-pressed đổi tên thành “Chữ chuẩn”. Nút giữ tên “Chữ lớn” ở cả hai trạng thái, dấu active và hành vi 16↔19px giữ nguyên. Test mới đỏ trước sửa, 29/29 ca giao diện nhắm đích sau sửa. Edge sau patch xác nhận tên và trạng thái pressed cùng hành vi ở cả ba kích thước. Không redesign.

## Backup, restore, rollback (synthetic)

PostgreSQL và client công cụ 16.16. Dump `uth_library` ở custom/archive; thử restore khi thiếu `pg_trgm` trong đúng schema thất bại nguyên tử, không sót schema đích. Cài đúng extension/schema và quyền role thường tối thiểu rồi restore thành công. Verifier: revision `0005_isbn`, 0 drift dữ liệu sách/tri thức, index/sequence/tồn kho hợp lệ, HTTP /health, /ready, /api/catalog 200. So app `6742458` với rollback app `391c74a` trên PostgreSQL khôi phục, cùng thứ tự danh mục. Một sách ghi sau snapshot vẫn còn khi **chỉ** rollback app; snapshot không có sách này, nên không được thay DB đang ghi bằng snapshot cũ mà không khóa và đối soát. Thời gian fixture 0,149 giây dump, 0,329 giây restore; không phải RTO thật.

Không tìm thấy bằng chứng đủ về staging với app/DB/domain/tài khoản độc lập và không tạo phí. Workflow Release “staging” chỉ smoke container SQLite ngắn hạn, tắt AI/vector, không thay được topology mục tiêu; GitHub connector không xác nhận environments/deployments. Không triển khai, không thử host production hoặc thay Worker.

## Phiếu nghiệm thu

| Tiêu chí | Trạng thái / bằng chứng |
| --- | --- |
| Kiểm thử chức năng rộng, build và CI theo SHA | PASS fixture trên cây mã `4f02b0c`: 478 backend (có OCR thật, không skip) + 29 PostgreSQL/Shared/migration = **507**; 3 ca không chọn ngoài phạm vi. Hợp nhất 116/116 route dương tính. Build 104 modules và 29/29 ca UI nhắm đích. Verify trên `6742458` 3/3; xem kết quả đúng SHA mới trong PR. |
| UX ba viewport, luồng an toàn trên fixture | PASS fixture: 9/9; nhóm nghiệp vụ/AI/tích hợp trên staging chưa được xác minh. |
| Hiệu năng 50 người dùng 5/5 ≤500 ms trên staging | PASS bước cloud cô lập trên prototype `be638ed` (5/5); NOT VERIFIED trên staging đại diện. Xem lần chốt exact SHA mới riêng theo PR/gói bàn giao; không thay điều kiện staging. |
| Tương đương production, soak ≥24h, AI/Qdrant thật | NOT VERIFIED: chưa có môi trường được xác minh; không tiêu tài nguyên hay gọi production để thay thế. |
| Backup/restore và rollback | PASS cô lập: rehearsal PostgreSQL 16.16 ở trên. NOT VERIFIED bản staging/đang vận hành và RTO/RPO thực. |
| Không còn lỗi Critical/High | Các luồng đã chọn không tái hiện lỗi Critical/High mới; NOT VERIFIED trên staging và phạm vi bên ngoài các ca thử. |
| Phát hành production | NO-GO; không merge hoặc triển khai. |

Tiếp theo: có bằng chứng staging tách app, DB, domain/tài khoản, cấu hình và không phí; đặt máy sinh tải riêng, chạy workload giữ nguyên cùng cold/warm, đo queue/DB/pool riêng, rồi soak 24–72 giờ. Chạy lại diễn tập khôi phục và kiểm digest cả hai origin/Worker trước khi đề xuất phê duyệt. Cổng không được suy ra từ CI, smoke hoặc median.
