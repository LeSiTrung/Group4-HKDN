# Kiểm tra độ ổn định và phục hồi · 20/12/2026

**Mốc phần mềm** `56c3e6b521c461dc7302b2e891ab047e2f5a18e5`. Nhánh tiếp nối PR #6 tại Windows. Bản đối chứng là `2af093b`. Các tệp JSON đính kèm chỉ chứa dữ liệu tổng hợp và số đo. Không thay đổi dịch vụ, quyền, kho dữ liệu hoặc lưu lượng production.

## Kết luận nghiệm thu

| Tiêu chí | Kết quả | Bằng chứng |
|---|---|---|
| Danh mục mặc định và 5 kết quả, tải nền một CPU | PASS | 5/5 lượt ở 50 người cho mỗi cỡ trang của bản chốt. [Mẫu chốt](hkdn-resilience-release.json). |
| Tình huống tải nền cũ | FAIL lịch sử | [Một lượt 503,51 ms](hkdn-concurrent.json) ở trang 5 kết quả. Không đủ dữ liệu về các tiến trình lúc đó để tái hiện đúng mức tranh chấp tài nguyên. |
| Chất lượng và phục hồi Qdrant | PASS trên dữ liệu mẫu | [Thí nghiệm](hkdn-resilience-qdrant.json) và [FAQ PostgreSQL](hkdn-resilience-faq.md). |
| PostgreSQL, giám sát, giới hạn quyền trong kịch bản khôi phục | PASS trên dữ liệu mẫu | [Kết quả](hkdn-resilience-postgres.json). 30 bảng được đối chiếu. Khách nhận HTTP 401 khi gọi /api/admin/runtime. |
| Worker và hai máy chủ API | PASS trên loopback | [Nhật ký](hkdn-resilience-worker.txt). Cùng phiên và danh mục qua cả chu kỳ chuyển dự phòng. Hai máy chủ dùng chung PostgreSQL và chạy trong hai luồng cùng tiến trình. |
| Xác nhận nghiệm thu thực tế | NOT VERIFIED | Chưa có kiểm tra tại đích về quyền tài khoản nghiệp vụ, dữ liệu do thư viện xác nhận, đứt mạng liên máy, cảnh báo đến người trực, thời gian khôi phục và mức mất dữ liệu cho phép. |
| Benchmark staging và soak 24–72 giờ | OUT OF SCOPE | Theo yêu cầu của đợt bàn giao. |

## Tra cứu khi có tải nền

Mỗi cỡ trang có 5 lượt. Mỗi lượt khởi tạo lại DB, máy chủ và bộ tạo tải. Mỗi pha 10/25/50 người có 100 yêu cầu. HTTP 200, nội dung, thứ tự, số lượng và tồn kho được kiểm bằng cùng mã băm như trước. Bốn lần dò mỗi URL mỗi lượt được giữ riêng. Máy Ryzen 7 6800H chạy Docker Desktop Linux, PostgreSQL 16.16, Python 3.11.18. Một container khác chạy vòng lặp CPU, Docker giới hạn bằng `--cpus 1`. Không ghim lõi. Mỗi người có một HTTP client. Cấu hình API, 2.501 sách mẫu, bật mượn trả và tắt AI/vector như [phép đo trước](hkdn-release.md#đo-tại-máy-phát-triển).

| Phiên bản | Kết quả mỗi trang | Trung vị p95 tại 10 / 25 / 50 người (ms) | Từng p95 tại 50 người (ms) |
|---|---:|---|---|
| [2af093b](hkdn-resilience-before.json) | 20 | 58,20 / 151,32 / 333,78 | 354,82 · 333,78 · 407,60 · 286,01 · 330,40 |
| [56c3e6b](hkdn-resilience-release.json) | 20 | 60,62 / 137,40 / 362,78 | 307,38 · 376,65 · 362,78 · 366,29 · 285,08 |
| [2af093b](hkdn-resilience-before.json) | 5 | 40,04 / 94,66 / 309,36 | 430,63 · 309,36 · 190,85 · 306,71 · 315,75 |
| [56c3e6b](hkdn-resilience-release.json) | 5 | 46,86 / 95,60 / 276,21 | 300,58 · 356,31 · 268,28 · 205,28 · 276,21 |

6.000/6.000 yêu cầu và 80 lần dò của hai bản khớp. Tại 50 người, trung vị p95 mặc định tăng 29,00 ms, trang 5 kết quả giảm 33,15 ms. Hai bộ trung gian cũng đạt 5/5 ở cả hai cỡ trang. [Bản thử trước commit](hkdn-resilience-pilot.json) có trung vị tương ứng 302,90 và 256,41 ms. [Lượt lặp ở 86edbd5](hkdn-resilience-repeat.json) có trung vị 397,83 và 329,96 ms, cao nhất 496,95 ms. Giữ nguyên các bộ đo. Chạy tuần tự theo phiên bản, không ngẫu nhiên hóa. Chưa chứng minh tốc độ tăng ổn định hoặc luôn có đủ dư địa dưới tải khác.

Điểm cải tiến kiểm được trực tiếp là đường tra cứu khi đã biết ID trang. Với các kết quả từ khóa và cụm từ khớp chính xác, dịch vụ chỉ sao chép bản ghi xuất hiện trên trang trả về. Tồn kho và phiên bản danh mục vẫn đọc từ PostgreSQL. Kiểm thử sửa cả MARC trên bản trả về và xác nhận dữ liệu lưu đệm không bị thay đổi.

## Mất dịch vụ phụ thuộc

- PostgreSQL thử nghiệm dùng tài khoản riêng, không được đọc hoặc ghi bảng người dùng. Khi ngắt kết nối, /health và /ready trả 503, log có hai cảnh báo và phản hồi có mã truy vết. Kiểm lại danh mục và kết nối sau khi mở lại DB mất 312 ms trong lượt đo. Đây là phép đo phục hồi kết nối cục bộ. [Quy trình và lệnh giám sát](hkdn-operations.md#kiểm-tra-sau-khôi-phục-và-cảnh-báo).
- Tắt Qdrant 1.20.0 thật trong container thử. Đăng một cuốn sách mới khi dịch vụ tắt. PostgreSQL giữ một sự kiện chờ thử lại. Sau khi khởi động Qdrant, chờ /readyz, giữ nguyên lịch thử lại trong DB. Kiểm có ID mới rồi thu hồi sách và kiểm ID biến mất. Đối chiếu chỉ đọc còn 1/1 sách và 44/44 bản ghi tri thức, không thiếu ID hoặc dư ID. Không suy ra mọi vector đều đúng chỉ từ số đếm. So sánh riêng kết quả trên 72 câu truy xuất, 92 ca hỏi đáp và mã băm model với mốc trước.
- Khi Ollama không phản hồi đúng hạn hoặc trả lỗi 5xx, ứng dụng chuyển sang dự phòng trong 15 giây. Kiểm tra danh sách model thành công không xóa trạng thái này. Kiểm tra tự động bao gồm timeout, HTTP 500, 503 và lần sinh tiếp theo sau thời gian chờ. Giám sát có thể yêu cầu kiểm tra cờ llm_degraded. Câu hỏi đầu tiên vẫn có thể phải chờ hết thời gian chờ của model.


### GPU và độ bám nguồn

[Ba lượt streaming](hkdn-resilience-gpu.json) trên Qwen3 1.7B với Ollama 0.40.24, RTX 3060 Laptop, vector INT8. Mỗi lượt chạy 72 câu, không bật cache trả lời. Tổng 216 quan sát gồm 207 FAQ và 9 RAG. Có 165 lượt trả lời và 51 lượt yêu cầu xác nhận. Recall nguồn 1,0 và không có câu đổi tập trích dẫn giữa các lượt. [Log máy chủ cục bộ](hkdn-resilience-ollama.txt) ghi nhận 29/29 lớp trên GPU. Hai yêu cầu kiểm tra danh sách model nhận 500 trong lúc khởi động rồi phục hồi. Cả 12 POST /api/chat nhận 200, gồm 3 lần làm nóng bị loại khỏi điểm. **PASS cho ba lượt này**. Độ ổn định GPU kéo dài và chất lượng sinh ngoài mẫu nhỏ này **NOT VERIFIED**. Khi khởi động, chờ model và chỉ mục sẵn sàng trước khi xét chuyển lưu lượng.

Qdrant báo sẵn sàng sau 6,03 giây và xác nhận đã có ID mới sau 15,57 giây tính từ lúc ra lệnh khởi động lại. Khi dịch vụ tắt, sáu truy xuất hybrid chuyển sang từ khóa. Cả hai chế độ đạt 92/92 và toàn bộ bảng điểm xếp hạng bằng bản trước. Không áp dụng các khoảng thời gian này cho topology khác.

## Cách tái lập

1. Từ thư mục gốc, cài Python 3.11 theo backend/requirements-dev.txt và Node 22 trở lên. Lệnh đầu đọc số liệu đã lưu, so mã băm và tính lại phân vị. Dòng `concurrent FAIL` thuộc lần đo cũ 503,51 ms. Các nhóm mới phải đạt. CI kiểm lại file lưu mỗi lần chạy.
2. Phần diễn tập cần Docker cục bộ, có sẵn postgres:16-alpine và qdrant/qdrant:v1.20.0. Dùng môi trường sạch, không có biến PG* kế thừa. Chỉ đặt UTH_TEST_PG cho một cụm PostgreSQL 16 dùng một lần trên loopback, có quyền tạo DB, chỉ định rõ cổng, user và DB postgres. Không dùng đường hầm tới kho thật. Dùng thư mục đầu ra mới. Kịch bản rehearse_postgres tự tạo cụm riêng và chỉ ngắt cơ sở dữ liệu phục hồi trong cụm đó.
3. Chỉ chạy các lệnh AI khi có bộ model INT8 đã kiểm mã băm và Ollama QA trên loopback đã nạp qwen3:1.7b. Đặt OLLAMA_QA_URL tới dịch vụ thử cô lập. Không trỏ đến dịch vụ trả phí hoặc production.

```powershell
python scripts/verify_hkdn_evidence.py
$env:PYTHON_DOTENV_DISABLED = "1"
$env:UTH_BENCHMARK_DISPOSABLE_PG = "1"
python scripts/rehearse_postgres.py --tests --output tmp/pg-drill.json
python scripts/rehearse_failover.py
python scripts/evaluate_rag_quality.py --postgres --profile public-faqs --output tmp/faq.json --markdown tmp/faq.md
$model = "training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json"
python scripts/evaluate_hybrid_fixture.py --embedding-export $model --recovery --output tmp/recovery.json
python scripts/evaluate_ablation.py --embedding-export $model --output tmp/gpu.json --e2e-stream --e2e-runs 3 --e2e-modes e2e_vectors_int8_ollama_gpu --ollama-url "$env:OLLAMA_QA_URL" --bootstrap-resamples 500 --seed 20178719 --timing-rounds 1
```

Báo cáo GPU đính kèm lưu cấu hình và nhóm all_pooled_with_v2 từ run_e2e_stream_mode, seed trực tiếp 20261219. CLI cộng 82500 cho cấu hình GPU. Có thể chạy lại phép đo tải riêng trong container Linux có cùng môi trường Python và mã tại từng commit, cùng network namespace với PostgreSQL thử (loopback). Không chạy đồng thời bộ test khác. Để tạo tải CPU, chạy một container cục bộ riêng bị giới hạn một CPU, không có mạng hay volume. Ví dụ dưới dùng image Python thử đã có sẵn trong biến QA_IMAGE, có lệnh python. Tải có giới hạn tự dừng 600 giây. Kiểm container còn chạy trong suốt phép đo. Chỉ dừng đúng ID vừa tạo.

```powershell
$load = docker run --pull=never -d --rm --network none --cpus 1 $env:QA_IMAGE python -c "import time; end=time.monotonic()+600; exec('while time.monotonic()<end: pass')"
if ($LASTEXITCODE -ne 0) { throw "Không tạo được tải nền" }
try {
    python scripts/catalog_gate.py --output tmp/catalog-with-load.json
    if ($LASTEXITCODE -ne 0) { throw "Bộ đo không đạt" }
    if ((docker inspect --format '{{.State.Running}}' $load) -ne 'true') { throw "Tải nền đã dừng sớm" }
} finally {
    docker stop -t 1 $load
}
```

## Điều kiện trước khi cho phép triển khai

- Chủ hệ thống xác nhận SHA, image, origin, cluster, người chịu trách nhiệm chuyển lưu lượng và kế hoạch quay lui. Đối chiếu tài khoản theo vai trò, quyền tối thiểu và các thao tác nhập liệu, mượn trả với thủ thư và dữ liệu được duyệt.
- Trên đích được duyệt, đối chiếu sao lưu ngoài máy với bản phục hồi, đo mất dữ liệu và thời gian gián đoạn so với mục tiêu do đơn vị chấp nhận. Xác nhận cảnh báo đến đúng người trực. Giữ nguyên trạng thái khi chưa đủ bằng chứng.
- Kiểm tra mạng, TLS, tên miền, phiên và đồng bộ khi chuyển máy thật theo [hướng dẫn HA](../../deploy/cloudflare/HA.md). Chỉ chuyển lưu lượng sau phê duyệt riêng. Trong đợt này **NO-GO cho production**.
