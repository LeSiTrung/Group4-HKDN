# Hồ sơ nghiệm thu HKDN: Trợ lý Thư viện UTH

**Phạm vi:** Tiếp tục công việc bàn giao đang dở tại Windows. Mốc đầu vào `dad6f36efb7241547450911f1428348226558b5e` (đúng `main` khi chốt). Bản tiếp nối ở nhánh riêng; không thay tệp trong worktree Windows, không dùng dữ liệu thật, không merge/deploy, không gọi production. Benchmark staging và soak 24–72 giờ **OUT OF SCOPE** theo yêu cầu của đợt này.

## Chốt trạng thái

- **SOFTWARE READY: NOT VERIFIED** tổng thể. Cổng p95 PASS trong bộ cloud loopback mới, nhưng các bộ đo cũ không đạt và vẫn phải được giữ. Chưa xác minh độ chính xác trên toàn hệ thống hoặc mức không suy giảm từ baseline sang ứng viên. Verify đã đạt trên mốc `44c7e86`; các commit mới cần kết quả riêng.
- **DEFENSE READY: NOT VERIFIED** theo toàn bộ tiêu chí hội đồng. Báo cáo/slide đã dựng lại và kiểm bố cục theo bản nguồn tác giả mới nhất; cần gắn kết quả đúng phiên bản khi chốt bảo vệ. Biểu đồ lịch sử phải ghi đúng mốc, không thay bằng kết luận release mới.
- **PRODUCTION READINESS: NOT VERIFIED / NO-GO** cho bản này. Hai môi trường diễn tập riêng hỗ trợ khôi phục, không xác nhận failover thật của hai origin, Qdrant/Ollama thật, quyền hạn hoặc quy trình phát hành thực tế.

`PASS` dưới đây chỉ công nhận đúng giao kèo, dữ liệu và môi trường của bằng chứng đó.

| Mã | Tiêu chí | Trạng thái | Bằng chứng và giới hạn |
| --- | --- | --- | --- |
| S1 | Frontend; truy cập từ desktop/tablet/mobile | PASS (cô lập) | Vitest **354/354**, 36 tệp; Vite 104 module. Chromium 158: 15/15 trạng thái (5 × 390/768/1440 px), Study 390/1440 và xác thực 320/390/1440, FastAPI/SQLite dữ liệu giả, tắt vector/LLM. Không phải thiết bị thật hoặc production. |
| S2 | Hồi quy tuyển chọn | PASS (cô lập) | **19** ca backend chọn lọc: trọng số kênh semantic tắt/subnormal; lexical giảm cấp; trích đoạn; cổng đo/payload; chỉ số retrieval và chế độ đánh giá. Không chấm lại heldout hay chạy harness tấn công. Kiểm lint và diff sạch. Sau guard: 14/14 test benchmark/parser. PostgreSQL 16.16 disposable: 8/8 migration/rollback, bản sách cuối, GIN, xuất snapshot, tồn kho; đã dừng cụm. |
| S3 | Full backend / GitHub Verify | PASS (`44c7e86`); lần cập nhật cần Verify riêng | [Verify push #93](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50599614993) và [Verify PR #94](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50599670736) đều 3/3 job ở đúng `44c7e86`. Với commit mới, đối chiếu [Checks của PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) theo SHA. Log Windows “2.368 pass” không gắn với một tree cuối bất biến. |
| S4 | Độ chính xác, giữ bằng chứng và bộ nhớ | PASS (fixture) / NOT VERIFIED (toàn phần) | [Kết quả AI đã lưu từ lượt Codex](hkdn-ai.json): 92/92 chương trình hỏi đáp công khai cho cấu hình được ghi, không suy 100% chất lượng chung hay LLM thực. Không coi số này là chứng minh no-regression từ baseline sang ứng viên. |
| S5 | Catalog local 10/25/50, mặc định 20, 5/5 p95 ≤500 ms | PASS (cloud loopback mới); FAIL ở các bộ lưu trước | Cả A/B mới 5/5 với 6.000 HTTP 200 cùng digest theo tuyến. Các phép đo cũ vẫn giữ và trang 5 không thay mặc định. Xem bảng bên dưới. |
| S6 | Thư viện phụ thuộc | PASS (npm audit) / NOT VERIFIED (toàn chuỗi) | `fflate` 0.8.4, `pdfjs-dist` 6.5.438. `npm audit --json` ghi **0** cảnh báo ở lockfile ứng viên khi truy vấn; không tuyên bố không có lỗ hổng ở backend, OS, dịch vụ hoặc runtime. |
| O1 | Backup, restore, không ghi đè, giữ ledger | PASS (fixture) | SQLite tự kiểm vừa chạy: giữ ledger, thu hồi phiên/token/OTP cũ, từ chối bản hỏng/ghi đè. [PG16.16 synthetic Codex](hkdn-restore.json) khôi phục/diff thành công, không áp cho dữ liệu thật hay phiên bản 17.12. Script tiếp nối kiểm engine/readiness và từ chối ghi đè báo cáo đầu ra. |
| O2 | Điều hướng/failover đúng origin, rollback có kiểm soát | NOT VERIFIED (live) | [Runbook và biên bản](hkdn-operations.md). Rollback ứng dụng/Worker khác restore database; restore snapshot không mặc định giữ ghi sau snapshot. |
| O3 | Benchmark staging và soak | OUT OF SCOPE | Không khởi động lại hoặc đo gộp lượt ngâm của thread khác. |
| D1 | Bản in, slide, nguồn sửa được, kịch bản và câu hỏi | PASS (bản dựng) / NOT VERIFIED (duyệt cuối) | Nguồn LaTeX bản tác giả trên Windows; bản Word ngày 19/12 là mốc cũ. Dựng lại 71 trang báo cáo và 10 slide, kiểm hình 81/81 trang; đính kèm riêng, không đăng PDF có thông tin bìa cá nhân vào nhánh công khai. Phụ lục trình bày/demo dự phòng và phản biện tách riêng. |

## Hiệu năng: giữ từng lượt, không dùng trung vị làm PASS

Tổng hợp lại từ 9.000 mẫu HTTP+120 warmup qua các bộ ghi Windows/Linux. Mỗi pha tải dùng 100 yêu cầu (10/25/50 concurrent), trả đúng digest theo đường dẫn. Shared-client và mỗi người một client là hai trình điều phối khác nhau; đây không phải ba phiên của một thí nghiệm ghép cặp.

| Bộ đã lưu ở mốc dad6f36 | Mặc định 20 công bố danh mục: từng p95 @50 (ms) | Số lượt đạt ≤500 | Trang 5 lịch sử: từng p95 @50 (ms) |
| --- | --- | --- | --- |
| Windows, shared-client | 1.453,48 / 1.763,29 / 1.809,36 / 4.958,97 / 2.018,23 | 0/5 | 1.490,17 / 1.588,62 / 1.627,20 / 4.707,99 / 1.622,24 |
| Windows, một client mỗi người | 623,86 / 455,74 / 470,57 / 739,14 / 650,67 | 2/5 | 466,72 / 210,99 / 447,62 / 340,28 / 273,25 |
| Linux, native fixture | 867,85 / 475,81 / 849,38 / 613,26 / 588,07 | 1/5 | 1.059,48 / 625,03 / 720,50 / 634,13 / 497,92 |

### Đối chứng mới, cùng máy cloud và cùng harness

PostgreSQL 16.16 tạm, API và máy phát tải cùng runner, fixture công khai tổng hợp, tắt AI/vector, thứ tự BA/AB/BA/AB/BA. A `dad6f36`, B `fbaa49c`; cùng script theo SHA, app và DB fixture mới mỗi lượt. 6.000/6.000 HTTP 200 + 80 warmup đúng digest. Cả A/B đạt 5/5; B không nhanh hơn tại trung vị p95 @50 mặc định (214,58 → 242,27 ms). Không gộp kết quả FAIL ở các môi trường trước.

| Nhánh | p95 mặc định 20 @50 (ms) | Số lượt ≤500 |
| --- | --- | ---: |
| A | 207,21 / 214,58 / 309,30 / 223,76 / 163,11 | 5/5 |
| B | 208,46 / 242,27 / 245,32 / 291,86 / 224,03 | 5/5 |

Xem [JSON 10/25/50, cả hai trang](hkdn-perf-paired.json). P99 tính từ mẫu của mỗi pha theo nội suy như P95. Tệp số thô bàn giao riêng. Đã dừng cụm fixture.

Kết quả `6742458` → `be638ed` trong [báo cáo lịch sử](2026-12-20-production-readiness.md) là tham chiếu riêng đã lưu, không phải mã ứng viên này. Sức chứa catalog thực, đường mạng giữa máy phát tải và origin, dữ liệu tồn kho thật và p95 production vẫn chưa được đánh giá ở đây.

## Chất lượng AI: báo hiệu quả và đánh đổi riêng

Trong [artifact AI](hkdn-ai.json), nhóm holdout 24 câu so các cách xếp hạng **trên cùng một fixture**, không phải A/B giữa hai phiên bản ứng dụng. Hybrid tăng Recall@5 **0,8333 → 0,8958** so lexical, nhưng MRR **0,8889 → 0,8403** và hit@1 **83,33% → 75%**. Không đổi câu, nhãn, ngưỡng hoặc trọng số để làm xanh tập giữ riêng. Nếu cần tune, chỉ dùng tập phát triển; chốt cấu hình rồi xác minh trên tập đánh giá được phép mới. Không nên gọi 92/92 trên tập hỏi đáp quen thuộc là độ chính xác của model/production.

## Tái lập an toàn

- Frontend: cài đúng lockfile, chạy Vitest/build. Smoke thật ở localhost với SQLite tổng hợp qua `scripts/check_responsive.py`; có thể chỉ định Chromium độc lập đã kiểm bằng `UI_SMOKE_CHROMIUM`. Không chạy wrapper cũ kế thừa biến môi trường deployment.
- SQLite: `python scripts/restore.py --self-test`. PostgreSQL: chỉ `--output` mới trong diễn tập liên kết, dùng cụm/rỗng dùng một lần và ảnh sẵn có, không dùng DSN hay Docker context production.
- Load: chuẩn bị một PostgreSQL mới dùng một lần và đầy đủ quyền trên cụm thử; chỉ nghe loopback; phải đặt `UTH_BENCHMARK_DISPOSABLE_PG=1` và truyền rõ DSN fixture. Bộ đo từ chối biến `PG*`, đích không rõ. Không dùng tunnel trỏ DB thật. Giữ mặc định trang 20 và đủ 5 lượt ở 10/25/50; ghi JSON đường dẫn, độ trễ, lỗi và digest. Môi trường chạy phải được phân biệt rõ với mốc đưa vào report.
- Trước khi phát hành: Verify đúng SHA/branch và điều kiện QA, không phép đo hụt/ngưỡng chưa đủ. Hạ tầng staging, backup vừa kiểm, rollout/rollback, dữ liệu thật, tài khoản và cấu hình ngoài phạm vi lượt này phải do chủ dự án xác nhận theo runbook.

Phạm vi chuyển tiếp: chỉ WIP đã chọn, test chức năng an toàn và bằng chứng đã làm sạch. Giữ nguyên trên Windows mọi phần chưa lấy, tài liệu nhạy cảm, binary, test bảo mật chuyên biệt và dữ liệu ngoài Git. Xem [checkpoint](../../AGENT-PROGRESS.md).
