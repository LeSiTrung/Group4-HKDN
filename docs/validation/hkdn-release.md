# Hồ sơ nghiệm thu HKDN: Trợ lý Thư viện UTH

## Hồ sơ bàn giao cuối cùng & triển khai production live (PR #7–#10 · `d869139` · 21/12/2026)

Bản bàn giao cuối trên nhánh `main` tại commit `d869139fabb89d2968fd0987a8bcd60e3a73b99a` (cây mã `806cd0f`, sau các đợt PR #7 `d193407`, PR #8 `2763a9b`, PR #9 `c60ee23` và PR #10 `d869139`) đã vượt qua **3/3 job GitHub Actions CI** ([Verify #50830045459](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50830045459)) và hoàn tất triển khai trực tiếp lên tên miền **`https://junndung.tech`** với đầy đủ cơ chế quay lui 3 tầng (Worker / Docker Instabox / Alembic).

| Tiêu chí bàn giao cuối (`d869139`) | Kết quả | Bằng chứng tái lập & giới hạn |
|---|---|---|
| Kiểm thử tự động & CI (`main`) | **PASS** | **2.459** ca Pytest (PG 16 + OCR tiếng Việt), **398/398** Vitest (46 tệp), **22/22** Cloudflare Worker, **0** lỗi Ruff, **6/6** Compose, trình duyệt Chromium 320/390/1366/1440 px; [Verify #50830045459](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50830045459) PASS 3/3. |
| Chất lượng AI, trích dẫn & thống kê | **PASS** | **92/92** `public-faqs` (trích dẫn 55/55, HTTPS 87/87, dữ kiện 39/39, từ chối an toàn 36/36), **49/49** đối thoại ngoại tuyến; 72 câu trên 44 FAQ: Hybrid RRF nâng `Recall@5` lên **92,36%** ($+6{,}02\%$, 95% CI $[+1{,}4\%, +11{,}3\%]$, $p=0{,}0340 < 0{,}05$), bảo toàn `Hit@1` (86,11%), vượt vectơ thuần ($p=0{,}0005$). |
| An toàn AI (OWASP LLM Top 10 2025) | **PASS** | **62/62 (100%)** (30/30 bộ cơ sở + 32/32 bộ đặc trưng hóa mở rộng trên cả `offline` và `mock-llm`, `0` rò rỉ prompt hay bịa tiền phạt VNĐ; khắc phục toàn bộ 4 lỗ hổng vòng 1). |
| Hiệu năng cục bộ & thực đo production | **PASS** | Đối chứng 50 người dùng: **5/5** lượt $\mathrm{p95} \le 500$ ms; live Supabase `EXPLAIN ANALYZE` GIN gợi ý học tập giảm **`1.671,19 → 28,95 ms`** ($57{,}7\times$); Instabox PG pipeline + warmup `1.219 → 219 ms`; Cloudflare Worker `3eff3701-...` (`UTH_PRIMARY_ORIGIN=instabox`) rút tra cứu lặp công khai `2.035,9 → 512,8–552,0 ms` (`ready;dur=0`). |
| Triển khai live & toàn vẹn dữ liệu | **PASS (trong phạm vi)** | Supabase PostgreSQL `uth_library` nâng cấp sạch lên **`0006_perf_indexes`** (4 chỉ mục mới trên `audit`/`messages`, 27.969 đầu sách, 44 FAQ, mã băm `logistics` giữ nguyên `a1390e79...`); Instabox `uth-library:806cd0f` (144/144 manifest, `/data` 4,1 GiB trống, `pg_ops_maintenance.py health-check` `ok=true`); `deploy/cloudflare/check.mjs` **9/9 PASS** trên `https://junndung.tech`; laptop dự phòng thủ công `releases\806cd0f` (`Triggers: 0`). |
| Hồ sơ bảo vệ HKDN | **PASS** | [Báo cáo PDF](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/thesis/bao-cao-hkdn/main.pdf) + [Word đồng bộ](../thesis/bao-cao-hkdn/Bao-cao-HKDN-Nhom4-UTH.docx) + [Slide 12+4 Backup](../thesis/bao-cao-hkdn/bao-ve.pdf) + [Kịch bản 2 tầng & 21 câu phản biện](../thesis/bao-cao-hkdn/kich-ban.md). |
| Thẩm định thủ thư, khảo sát SV & ILS thật | **NOT VERIFIED** | 12 mục quy định chờ LIC ký duyệt, chưa thu phiếu thực địa 12–20 sinh viên (`khao-sat.html`) / 2 thủ thư mù đôi (`review-template.csv`), chưa có API ghi vào ILS trường và Messenger còn ở `dev`. |
| Benchmark staging & soak test 24–72 giờ | **OUT OF SCOPE** | Ngoài phạm vi đợt bàn giao theo yêu cầu. |

- **SOFTWARE READY:** **PASS** (đầy đủ 2.459 Pytest, 398 Vitest, 22 Worker, 62/62 OWASP LLM, 92/92 RAG, CI 3/3 trên `d869139`).
- **DEFENSE READY:** **PASS** (báo cáo, slide 12+4, bản Word, kịch bản demo 2 tầng + QR live và bằng chứng thống kê đã đồng bộ).
- **PRODUCTION READINESS:** **PILOT READY (live trong phạm vi kiểm chứng trên `https://junndung.tech`)** — sẵn sàng vận hành thí điểm công khai chỉ đọc/tài khoản thử với quay lui 3 tầng; chuyển sang khai thác chính thức toàn trường sau khi hoàn tất 3 hạng mục `NOT VERIFIED` / `OUT OF SCOPE` nêu trên.

---

## Cập nhật trước bàn giao production (mốc PR #6 — lưu trữ lịch sử)

[Xem ma trận mới và số liệu tái lập](hkdn-resilience.md) tại mốc ứng dụng `56c3e6b`. Hai cỡ trang đều đạt 5/5 khi có tải nền một CPU. Đã kiểm thêm GPU, phục hồi Qdrant, cảnh báo và kết nối lại PostgreSQL, quyền tác vụ nền và chuyển dự phòng với cùng một Worker. Kết quả trước đó được giữ bên dưới. Chỉ dùng [CI đúng SHA](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks) để chốt bản phát hành. **Production NO-GO** cho đến khi xác minh trên hạ tầng được phê duyệt.

## Nghiệm thu PR #6 ngày 20/12/2026

Bản so sánh A là `592c122`, bản B là `4cca44e`. Từ B đến lúc lập bảng, mã ứng dụng không đổi. Các commit tiếp theo cập nhật kiểm thử, CI, báo cáo và bằng chứng. Đối chiếu SHA mới nhất tại [Checks của PR #6](https://github.com/LeSiTrung/Group4-HKDN/pull/6/checks). Không merge hoặc triển khai.

| Tiêu chí | Kết quả | Phạm vi bằng chứng |
|---|---|---|
| Tra cứu mặc định 10/25/50 | PASS | [Trước](hkdn-baseline.json) và [sau](hkdn-candidate.json) đều 5/5 tại 50 người. Không có lỗi HTTP hoặc sai mã băm. |
| Chẩn đoán khi chạy đồng thời việc khác | FAIL | [Trang 5 kết quả](hkdn-concurrent.json) vượt ngưỡng một lượt. Trang mặc định vẫn đạt 5/5. |
| AI, trích dẫn, hội thoại và thiếu dữ liệu | PASS | [A](hkdn-ai-before-pr6.json) và [B](hkdn-ai-pr6.json) bằng nhau về điểm chất lượng và xếp hạng. [Bảng điểm](hkdn-faq-pr6.md) và [ca VNeID](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-chat-follow-up.md). |
| Website, quản trị, tài liệu học tập và đăng nhập | PASS | [Chrome 159](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-ui.md), 15 trạng thái ở ba kích thước, 2 lượt tài liệu và 3 lượt xác thực. 367 Vitest, build Vite 105 module, 21 test Worker. |
| Phân quyền, nhập liệu, OCR, mượn trả | PASS trong các ca tự động | Đối chiếu [bộ test](../../tests/) và [CI](../../.github/workflows/verify.yml). 110 ca liên quan chat và danh mục, 32 ca PostgreSQL/migration/shared, 41 ca demo và đánh giá. Các nhóm có thể giao nhau. Chưa nghiệm thu nghiệp vụ với thủ thư trên dữ liệu thật. |
| Sao lưu, phục hồi, rollback dữ liệu, session và định tuyến | PASS trên dữ liệu mẫu | [Diễn tập](hkdn-operations.md), [30 bảng PostgreSQL 16.16](hkdn-restore-pr6.json), SQLite self-test và Worker qua hai máy chủ HTTP loopback. |
| Kiểm tra phụ thuộc và phản hồi an toàn | PASS trong lần quét | [npm](hkdn-npm-pr6.json) 140 phụ thuộc và [pip-audit](hkdn-audit-pr6.json) 78 gói không báo lỗ hổng đã biết. [62/62 ca an toàn](hkdn-safety-pr6.json) ở cấu hình Ollama. Chưa kiểm toàn bộ hệ điều hành, image, quyền và hạ tầng triển khai. |
| Toàn bộ kiểm thử và CI | PASS tại `cb9055d` | [Verify push](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618363198) và [Verify PR](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618367168) đều đạt 3/3 job. Đã khắc phục [lỗi ở 9543ae4](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50617244897/job/156186695396) và [kiểm tra đối chứng](../../AGENT-PROGRESS.md#pr-6--xử-lý-verify-thất-bại-ở-9543ae4). |
| Hồ sơ bảo vệ | PASS về kỹ thuật | [Báo cáo 71 trang, slide 10 trang, nguồn LaTeX, kịch bản 10 phút, dự phòng và 12 câu phản biện](../thesis/bao-cao-hkdn/README.md). Đã kiểm bố cục 81 trang. Chưa có duyệt học thuật chính thức. |
| Vận hành thật | NOT VERIFIED | Chưa kiểm quyền tại đích, dữ liệu LIC/OPAC thật, cảnh báo, đồng bộ liên máy, RPO/RTO, khôi phục và chuyển lưu lượng trên hạ tầng đích. |
| Benchmark staging và soak 24–72 giờ | OUT OF SCOPE | Loại khỏi đợt nghiệm thu theo yêu cầu. |

**SOFTWARE READY** trong phạm vi kiểm thử cục bộ và CI đã xác minh tại `cb9055d`. **DEFENSE READY** cho trình diễn kỹ thuật kèm giới hạn thực nghiệm. **PRODUCTION READINESS** ở mức **NO-GO**. Chưa có căn cứ cho phép đưa vào khai thác.

### Xác nhận sau sửa lỗi đồng thời

Commit kiểm thử `cb9055d77ceacb370a6e0ea474f3c79d554cd765` giữ nguyên backend, frontend và cấu hình triển khai so với B. Dùng liên kết tới từng job để kiểm kết quả tại mốc này. Với các commit sau, đối chiếu thêm Checks theo SHA ở đầu trang.

- [Backend](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618363198/job/156190178238) đạt 2.421 ca pytest. Đếm các dấu chấm trong dòng tiến độ pytest của cả hai lượt CI và đối chiếu `python -m pytest --collect-only -o addopts= -q` trên Windows. Cả ba số đếm khớp nhau. Đã chạy với PostgreSQL và OCR tiếng Việt. Worker giữ phiên ở cả ba bước chuyển origin, tự kiểm khôi phục đạt, hội thoại offline đạt 49/49, FAQ đạt 92/92 và Compose hợp lệ.
- [Frontend](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618367168/job/156190189771) đạt 367/367 Vitest trong 39 tệp và 21/21 ca Worker. Vite dựng thành công 105 module.
- [Trình duyệt](https://github.com/LeSiTrung/Group4-HKDN/actions/runs/50618367168/job/156190189412) đạt hai lượt học tập và ba lượt đăng nhập, đăng ký trên image thử. Kiểm tra riêng 15 trạng thái tại ba kích thước được lưu trong [biên bản giao diện](https://github.com/LeSiTrung/Group4-HKDN/blob/7e9e29757164a781a1025c70d9b804c0fc1ca5f2/docs/validation/hkdn-ui.md).

### Đo tại máy phát triển

Docker Desktop Linux trên Windows, Ryzen 7 6800H, Python 3.11.18, PostgreSQL 16.16. Dùng cùng bộ đo `scripts/catalog_gate.py` của B với hai cây mã ứng dụng tách từ Git. Mỗi lượt tạo API, trình phát tải và DB mới. Một client mỗi người, 2.501 sách tổng hợp, truy vấn Python có 250 kết quả, bật mượn trả, tắt AI và vector. Mỗi URL có bốn lần dò trước khi đo. Mỗi pha có 100 mẫu. Từng p95 tính bằng nội suy tuyến tính. Phép đo gồm thời gian nhận phản hồi, loại thời gian kiểm JSON tại client.

| URL và phiên bản | Trung vị p95 tại 10 / 25 / 50 người (ms) | Năm p95 tại 50 người (ms) |
|---|---|---|
| Mặc định 20, A | 57,49 / 159,45 / 375,64 | 363,22 · 375,64 · 351,41 · 380,15 · 390,29 |
| Mặc định 20, B | 52,71 / 147,74 / 337,45 | 347,61 · 335,20 · 293,00 · 350,22 · 337,45 |
| Trang 5 kết quả, A | 50,55 / 167,81 / 213,62 | 211,42 · 223,75 · 231,29 · 213,62 · 208,56 |
| Trang 5 kết quả, B | 48,36 / 119,49 / 338,49 | 338,49 · 310,49 · 275,11 · 383,43 · 394,64 |

Cả 6.000 mẫu và 80 lần dò đều đúng HTTP 200 và mã băm theo URL. Chạy năm lượt A rồi năm lượt B khi ngừng các tác vụ QA khác. Thứ tự cố định có thể gây nhiễu. Trung vị ở 50 người giảm 38,19 ms trên trang mặc định và **tăng 124,87 ms** khi lấy 5 kết quả. Chưa thể quy toàn bộ thay đổi cho mã ứng dụng. Lượt chẩn đoán B trước khi tách tải có thêm 3.000 mẫu hợp lệ nhưng p95 trang 5 đạt 503,51 ms ở lần đầu, khiến bộ đo kết thúc với mã 1.

### Chất lượng và giới hạn

- Trên PostgreSQL và Qdrant 1.20.0, cả A và B đều đạt 92/92 khi trực tuyến và 92/92 sau khi dừng Qdrant. Sáu truy xuất hybrid chuyển sang từ khóa. 14 ca có lịch sử đạt. Bản kiểm FAQ tắt LLM/vector đạt nguồn kỳ vọng 55/55, dữ kiện 39/39, URL HTTPS 87/87, từ chối hoặc hỏi lại 36/36.
- Trên 72 truy vấn gộp, Hit@1 / Recall@5 / MRR lần lượt là 86,11% / 86,34% / 0,8894 với từ khóa, 52,78% / 54,86% / 0,5579 với vector và 86,11% / 92,36% / 0,9051 với hybrid. Trong 24 câu giữ riêng, hybrid tăng Recall@5 từ 83,33% lên 89,58% nhưng Hit@1 giảm từ 83,33% xuống 75% và MRR giảm từ 0,8889 xuống 0,8403 so với từ khóa. Đây là so sánh phương pháp, độc lập với so sánh phiên bản.
- [Chat streaming](hkdn-stream-pr6.json) dùng 44 FAQ và vector INT8, một lượt mỗi cấu hình, 500 lần bootstrap. Không LLM có 72 lượt FAQ. Với Qwen3 1.7B CPU có 69 FAQ và 3 RAG. Cả hai cấu hình có 55 phản hồi trả lời và 17 yêu cầu xác nhận, Recall nguồn 1,0. Mẫu sinh văn bản quá nhỏ để kết luận về độ chính xác chung. Thử GPU thăm dò khi cây mã đang thay đổi từng có lỗi HTTP 500 ở Ollama và chuyển dự phòng. Độ ổn định GPU chưa xác minh.

### Tái lập PR #6

Chạy lệnh đầu để đối chiếu hai bộ JSON, kiểm mã băm đã ghi và tính lại p95. Dòng FAIL của phép đo song song được giữ riêng. Các lệnh tiếp theo cần môi trường thử sạch, không nạp .env, Python 3.11, phụ thuộc dự án, PostgreSQL 16 dùng một lần có quyền tạo DB trên 127.0.0.1 và biến UTH_TEST_PG trỏ thẳng đến DB postgres với cổng tường minh. Không dùng tunnel. Cần Qdrant 1.20.0 có sẵn trong Docker và model INT8 cục bộ cho phần hybrid. Chỉ chạy phần cuối với dịch vụ Ollama thử riêng có qwen3:1.7b và biến OLLAMA_QA_URL trỏ tới cổng loopback của nó. Đặt thư mục đầu ra mới cho mỗi lần đo.

```powershell
python scripts/verify_hkdn_evidence.py
$env:PYTHON_DOTENV_DISABLED = "1"
$env:UTH_BENCHMARK_DISPOSABLE_PG = "1"
$model = "training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json"
python scripts/catalog_gate.py --output tmp/load-new.json
python scripts/rehearse_failover.py
python scripts/evaluate_rag_quality.py --postgres --profile public-faqs --output tmp/faq-new.json --markdown tmp/faq-new.md
python scripts/evaluate_hybrid_fixture.py --embedding-export $model --output tmp/hybrid-new.json
python scripts/evaluate_ablation.py --embedding-export $model --output tmp/e2e-new.json --e2e-stream --e2e-modes e2e_vectors_int8_ollama_cpu,e2e_vectors_int8_no_llm --ollama-url "$env:OLLAMA_QA_URL" --bootstrap-resamples 500 --seed 20261219 --timing-rounds 1
```

Lệnh cuối chạy cả bộ đánh giá. Tệp streaming đính kèm chỉ lưu cấu hình và nhóm `all_pooled_with_v2` từ hàm `run_e2e_stream_mode`. Đối chiếu điểm, số câu và mã băm tập câu hỏi. Độ trễ thay đổi theo thiết bị.

---

## Lưu trữ các mốc trước khi tiếp nối PR #6

Các nhận định và trạng thái bên dưới thuộc thời điểm lập từng hồ sơ cũ. Dùng bảng đầu tệp cho bản bàn giao hiện tại.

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
| Docker Linux trên Windows, một client mỗi người | 623,86 / 455,74 / 470,57 / 739,14 / 650,67 | 2/5 | 466,72 / 210,99 / 447,62 / 340,28 / 273,25 |
| Docker Linux trên Windows, shared-client | 867,85 / 475,81 / 849,38 / 613,26 / 588,07 | 1/5 | 1.059,48 / 625,03 / 720,50 / 634,13 / 497,92 |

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
