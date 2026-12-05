# Kiểm chứng xuất mô hình nhúng cục bộ ngày 31/10/2026

Lượt `EXPORT-01` xuất mô hình đã huấn luyện tại `training/runtime/uth-minilm-2026-10-31/final`. Phiên chạy dùng điểm lưu có sẵn và môi trường riêng. Tệp xuất và trọng số nằm trong thư mục cục bộ được Git bỏ qua.

## Tái hiện trong môi trường CPU riêng

Chạy từ thư mục gốc của dự án trên Windows amd64 với CPython 3.11.17.

```powershell
training\.venv\Scripts\python.exe -m venv training\export\.venv
training\export\.venv\Scripts\python.exe -m pip install --require-hashes -r training\requirements-export-lock.txt
training\export\.venv\Scripts\python.exe -m pip check
training\export\.venv\Scripts\python.exe training\export_onnx.py --run training\runtime\uth-minilm-2026-10-31 --dataset training\runtime\dataset-2026-10-31 --reference-python training\.venv\Scripts\python.exe --fastembed-python backend\.venv\Scripts\python.exe
```

Lệnh cuối từ chối ghi đè khi đã có thư mục `onnx/` hoặc tệp `onnx-parity.json`. Hãy giữ lại bản xuất đã được đánh giá. Trình thông dịch tham chiếu phải dùng đúng phiên bản torch, SentenceTransformers và Transformers ghi trong kết quả huấn luyện. Nếu chỉ định trình thông dịch FastEmbed, nó sẽ nạp mô hình đã xuất ngoại tuyến trong tiến trình riêng. Nền tảng khác cần khóa lại các gói phù hợp.

Môi trường xuất dùng PyTorch **2.11.0+cpu**, SentenceTransformers **6.2.0**, Transformers **5.22.1**, ONNX **1.23.2**, ONNX Runtime **1.31.1** và NumPy **2.4.6**. Môi trường huấn luyện gốc dùng torch **2.11.0+cu128**, SentenceTransformers **6.2.0** và Transformers **5.22.1**. Mỗi bộ mã hóa chạy trên CPU với tối đa bốn luồng nội bộ hoặc BLAS. `requirements-export-lock.txt` ghim 47 gói theo SHA-256 của gói cài đặt Windows, gồm cả phiên bản setuptools của môi trường ảo.

Tập lệnh xuất trực tiếp bằng PyTorch, dùng trình xuất kiểu cũ và opset 17. Các cảnh báo về trình xuất và cơ chế ghi vết được lưu để đối chiếu. Phạm vi kiểm chứng gồm điểm lưu này và các dạng đầu vào đã đo. Khi có tổ hợp Optimum và Transformers tương thích, có thể đổi trình xuất rồi chạy lại phép kiểm tra tương đương. [Tài liệu trình xuất ONNX của PyTorch](https://github.com/pytorch/pytorch/blob/v2.11.0/docs/source/onnx.md)

## Kết quả đo

Các số liệu được đo ngày 31/10/2026. Tiến trình tham chiếu độc lập nạp cùng điểm lưu trong môi trường huấn luyện gốc. Tiến trình xuất kiểm tra SHA-256 của cả chín tệp nguồn trước và sau khi xuất, đối chiếu giá trị khi tách từ và xác nhận đúng cấu hình bộ biến đổi và phép tổng hợp trung bình. Các tệp cấu hình và tách từ được sao chép nguyên byte.

| Phép so sánh với bản FP32 gốc đã chuẩn hóa | Sai số tuyệt đối lớn nhất | Cosine nhỏ nhất | Kết quả |
| --- | ---: | ---: | --- |
| PyTorch trên CPU riêng, cùng phiên bản SentenceTransformers và Transformers | 0 | 0.9999998808 | Đạt |
| ONNX Runtime trên CPU, cỡ lô 1, 3 và 8 | 0.000000301749 | 0.9999999404 | Cả ba cỡ lô đều đạt |
| FastEmbed 0.9.1 trên CPU, đăng ký mô hình cục bộ, cỡ lô 8 | 0.000000309199 | 0.9999998808 | Đạt |

50 đầu vào cố định gồm 16 truy vấn phát triển, 16 đoạn siêu dữ liệu công khai, tiếng Việt có dấu và không dấu, Unicode dạng phân rã, biểu tượng cảm xúc, tiếng Trung, Nhật và Ả Rập, chuỗi rỗng hoặc khoảng trắng, chuỗi giống chỉ dẫn và từ lặp quanh ngưỡng cắt. Độ dài thực tế từ **2 đến 128 đơn vị tách từ**, gồm **126, 127 và 128**. Mỗi phép so sánh cho ma trận **float32 [50,384]** hữu hạn, đã chuẩn hóa. Tiêu chí đạt gồm sai số tuyệt đối lớn nhất `<0.001`, cosine nhỏ nhất `>0.999`, cùng kích thước, kiểu dữ liệu và chuẩn đơn vị. Bộ đầu vào này đo độ tương đương số học khi chuyển đổi.

Đồ thị ONNX trả `last_hidden_state`, với số phần tử trong lô và độ dài chuỗi có thể thay đổi. Dùng bộ tách từ đóng gói kèm mô hình, giới hạn rõ **128 đơn vị tách từ**, lấy trung bình theo mặt nạ chú ý rồi chuẩn hóa L2. Khi kiểm tra, FastEmbed nạp đúng cấu hình đó từ `specific_model_path` với `local_files_only=True`, `CPUExecutionProvider` và `cuda=False`. Việc đưa bản xuất vào ứng dụng, dựng lại chỉ mục và bật phục vụ cần kiểm chứng riêng.

Các tệp kết quả cục bộ gồm:

- `training/runtime/uth-minilm-2026-10-31/onnx-parity.json` chứa kết quả, phiên bản gói, mã băm nguồn và đầu ra, các đầu vào cùng độ dài sau khi tách từ.
- `training/runtime/uth-minilm-2026-10-31/onnx/reference.npz` lưu vectơ nhúng và dữ liệu tách từ tham chiếu. `reference.json` ghi nguồn gốc của môi trường gốc.
- `training/runtime/uth-minilm-2026-10-31/onnx/model/` chứa ONNX và các tệp cấu hình, tách từ gốc. Tệp ONNX có **470.235.032 byte**.
- `training/runtime/export-install-report.json` chứa URL và mã băm gói cài đặt. `export-lock-resolved.json` ghi kết quả phân giải thành công bằng `pip --dry-run --ignore-installed --require-hashes`, kèm `export-lock-check.log`.

| Tệp | SHA-256 |
| --- | --- |
| `final/model.safetensors` gốc | `23c1cf9e81512ae54560705410c3004bc7fe5758479856706235b2a0228e0587` |
| `onnx/model/model.onnx` sau khi xuất | `64d95cfeb94572d9a85ce68ab64b380f6aec6923cbd883a58aebeea817cd2a52` |
| Bộ tách từ giữ nguyên | `cad551d5600a84242d0973327029452a1e3672ba6313c2a3c3d69c4310e12719` |
| Danh mục tệp của bộ huấn luyện cố định | `94e5dcfc4432a7afecbb1c9352b6dba2115712c4d493aaea850e6808c089e65a` |

## Kiểm thử và phạm vi kết quả

`backend\.venv\Scripts\python.exe -m pytest tests/test_embedding_export.py tests/test_training_data.py -q` đã chạy đạt **26 bài kiểm thử**. Các phép thử từ chối bản chạy nhanh, mô hình không đạt `WIN` hoặc có giá trị không hữu hạn, dữ liệu hay điểm lưu bị sửa, và vectơ sai kích thước, sai kiểu FP32 hoặc chưa chuẩn hóa. Khi môi trường tham chiếu, bộ tách từ, ONNX hoặc FastEmbed cho kết quả lệch ngưỡng, thư mục xuất tạm được giữ ngoài `onnx/`. `pip check` và kiểm tra phân giải gói theo mã băm đều đạt.

Báo cáo huấn luyện cũ thiếu mã băm trọng số. Mã băm được ghi ở lần xuất xác định điểm lưu tại thời điểm đó và xác nhận nó ổn định trong suốt lần chạy. Cần đánh giá độ phù hợp với cán bộ thư viện và xác minh việc chuyển chỉ mục trước khi thay mô hình đang phục vụ.
