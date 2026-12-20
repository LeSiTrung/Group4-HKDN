# UTH: đo tải HTTP sau bản Codex

So sánh bản A `391c74a` với bản B `ae737ee`. Mỗi phép đo chạy 4 cặp B/A, A/B, B/A, A/B. Cả hai phiên bản dùng PostgreSQL 16.16, dữ liệu mô phỏng và cờ giống nhau (AI/vector tắt), app, trình sinh tải và DB cùng một máy cloud cô lập. Mỗi phiên khởi tạo mới DB và ứng dụng. Không đo staging/production, OPAC thật, AI hay soak.

## Tra cứu mặc định: chưa vượt gác cổng p95 500 ms

Chạy benchmark gốc `scripts/benchmark_storage_modes.py` từ commit `890cc42` không sửa, 2.501 tài liệu; mỗi lượt 100 request ở 10 worker và 100 ở 50 worker. Chỉ query Python, 5 kết quả đầu, nguồn local.

| Cặp | p95 @50 A → B (ms) | A/B đạt ≤500 ms |
|---|---:|---|
| 1 | 504,92 → 487,96 | Không/Có |
| 2 | 501,84 → 564,91 | Không/Không |
| 3 | 521,36 → 411,59 | Không/Có |
| 4 | 522,46 → 511,47 | Không/Không |

- Trung vị p95 theo lượt ở 50 worker: **513,14 → 499,72 ms**. A đạt 0/4, B đạt 2/4. Không lấy trung vị thay số lượt đạt. Ở 10 worker, trung vị p95 122,22 → 127,15 ms.
- **1.600/1.600 HTTP 200**, SHA-256 của JSON đầy đủ trùng nhau. B không sửa mã luồng catalog trực tiếp; không quy dao động cho các bản vá API.
- Đo checkout pool chỉ để chẩn đoán (200 checkout cho 100 request từng lượt; p95 ở 50 worker dao động 29,26–82,64 ms ở A và 24,91–79,95 ms ở B), gồm cả kiểm tra kết nối. Không trừ số này khỏi p95 HTTP. Probe SSE khách hoàn tất 8/8; chỉ một mẫu mỗi lượt, không có first delta; không phải benchmark LLM.

## Hỗn hợp đọc: danh mục khách và bảng tin đã đăng nhập

Phiên đo riêng có 2.551 sách, 10 chủ đề và 60 mục tin cho tài khoản mẫu. Sau warmup, mỗi lượt 2 mức tải 10/50 workers, mỗi mức gửi 50 request catalog khách + 50 request `GET /api/study-updates` đọc cùng một tài khoản mô phỏng. Không ghi dữ liệu trong lúc đo. Dùng bộ đo riêng, không dùng số ở đây để thay gác cổng phía trên.

| Cặp | p95 catalog @50 A → B (ms) | p95 bảng tin @50 A → B (ms) |
|---|---:|---:|
| 1 | 454,41 → 457,77 | 692,78 → 614,53 |
| 2 | 431,15 → 361,70 | 654,73 → 557,65 |
| 3 | 436,16 → 365,45 | 624,63 → 495,88 |
| 4 | 630,65 → 563,49 | 1.007,79 → 725,16 |

- Bảng tin nhanh hơn **4/4 cặp** ở cả 10 và 50 worker. Trung vị p95 theo lượt **225,075 → 147,125 ms @10**, **673,755 → 586,090 ms @50**. Ở 50 worker, catalog hỗn hợp có trung vị 445,285 → 411,610 ms, nhưng ở 10 worker 68,690 → 74,125 ms.
- **1.600/1.600 HTTP 200** ở bảng hỗn hợp, chính xác 800 request mỗi loại. Hash JSON đầy đủ không đổi theo từng loại, gồm thứ tự mục tin. Tệp kết quả chỉ lưu hash và thống kê, không lưu body hay thông tin phiên.

Kết luận phạm vi: lợi ích đo được với bảng tin và dữ liệu này, nhưng chưa chứng minh độ trễ ổn định của tra cứu hay tốc độ toàn dự án. Một runner dùng chung, không tách chi phí máy sinh tải/app/DB và không mô phỏng nhiều tài khoản đang hoạt động. Lần đo sau nên tách máy sinh tải, chạy staging được phép với phân phối ngành/từ khóa thực tế đã khử định danh, đo app/DB/pool riêng, rồi kiểm tải kéo dài. PostgreSQL thử đã dừng; không push, deploy, hoặc gọi dịch vụ thật.
