# Huấn luyện mô hình nhúng cho danh mục UTH

Hướng dẫn huấn luyện tinh chỉnh mô hình truy xuất cục bộ 384 chiều. Bản đang dùng xuất phát từ `intfloat/multilingual-e5-small`; các bản trước ngày 22/12/2026 xuất phát từ `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. Lý do đổi nằm ở [ADR-0005](decisions/0005-e5-small-embedding-base.md).

## Môi trường

Chạy từ thư mục gốc của dự án. Chọn môi trường huấn luyện riêng để cài PyTorch.

```powershell
uv venv training/.venv --python 3.11
uv pip install --python training/.venv/Scripts/python.exe -r training/requirements.txt --torch-backend cu128
```

Môi trường đã đo dùng Python 3.11.17, PyTorch 2.11.0+cu128, SentenceTransformers 6.2.0, Transformers 5.22.1, Datasets 5.1.0 và Accelerate 1.15.0. `training/requirements-lock.txt` ghi phiên bản gói đã phân giải. Khi tái hiện, vẫn cần chọn nguồn gói CUDA. Máy thử có RTX 3060 Laptop GPU với 6 GiB VRAM. Việc huấn luyện và đo được thực hiện trên máy cục bộ.

## Dữ liệu và cách chia tập

Đầu vào là các bản chụp siêu dữ liệu DSpace công khai trong `backend/runtime/uth-dspace/records`. Chỉ nhận biểu ghi có `inArchive=True`, `withdrawn=False`, `discoverable=True`, định danh nguồn khớp và SHA-256 đúng với nội dung biểu ghi chuẩn hóa. Mảng siêu dữ liệu và giá trị phải hợp lệ. Nhan đề phải có từ 1 đến 500 ký tự. Nhan đề vượt mức được ghi vào danh sách loại. Dữ liệu đầu vào gồm nhan đề, chủ đề và tóm tắt công khai nếu có. Bản chụp gốc được lưu riêng.

Các truy vấn được tạo theo quy tắc **giám sát yếu** từ một phần nhan đề, gồm biến thể không dấu. Mỗi nhóm nhan đề sau chuẩn hóa có một cặp đại diện. Các phần trùng được gắn nhãn Thuyết minh, Bản vẽ hoặc Phụ lục dùng chung nhãn liên quan. Nhóm nhan đề và các nhóm liên kết theo tác giả được giữ trọn trong tập huấn luyện, tập phát triển hoặc tập kiểm tra. Hai tác phẩm khác nhau của cùng tác giả không mặc nhiên có chung nhãn. Cách gom nhóm dựa trên siêu dữ liệu nên vẫn có thể bỏ sót tài liệu cùng chủ đề hoặc tác phẩm trùng chưa được đánh dấu.

Tập lệnh lưu tập văn bản, cặp truy vấn, nhóm, danh sách bị loại và mã băm. Một lần dựng lại từ chối ghi đè danh mục tệp đã chốt. Quy trình huấn luyện xác minh mã băm và các nhóm tách biệt trước khi nạp mô hình. Truy vấn và cặp đúng trong tập phát triển và tập kiểm tra không tham gia huấn luyện. Các tài liệu tương ứng vẫn nằm trong danh mục công khai dùng để tra cứu khi đánh giá.

```powershell
training/.venv/Scripts/python.exe training/prepare_data.py --source backend/runtime/uth-dspace/records --output training/runtime/dataset-v1
training/.venv/Scripts/python.exe training/train_embedding.py --dataset training/runtime/dataset-v1 --output training/runtime/smoke --smoke
training/.venv/Scripts/python.exe training/train_embedding.py --dataset training/runtime/dataset-v1 --output training/runtime/run-v1
```

Chỉ chốt bộ dữ liệu sau khi thu thập và đối soát xong. Có thể dùng một phần dữ liệu để thử nhanh phần mềm và tài nguyên. Giữ kết quả lần thử đó riêng và không dùng nó để điều chỉnh tập kiểm tra cuối.

## Huấn luyện và phép đo

- Mẫu huấn luyện SentenceTransformer từ kỹ năng `train-sentence-transformers` được điều chỉnh để dùng siêu dữ liệu UTH cục bộ.
- Dùng `MultipleNegativesRankingLoss` với `BatchSamplers.NO_DUPLICATES`, cỡ lô 8, tối đa 128 đơn vị tách từ, hạt giống 31, tốc độ học 2e-5, trọng số FP32 và tự động chọn độ chính xác bf16 trên GPU.
- Mỗi lần chạy có tối đa 300 bước tối ưu hoặc ngân sách một lượt qua tập huấn luyện. Chọn điểm lưu theo nDCG@5 trên tập phát triển. Tập kiểm tra cố định chỉ dùng để đo trước và sau.
- Đo Hit/accuracy@1 và @5, Recall@5, MRR@5, nDCG@5 và MAP@5. `metrics.json` lưu điểm gốc và điểm sau huấn luyện, phiên bản dữ liệu và mô hình gốc, môi trường, thời gian và mức cấp phát bộ nhớ cao nhất.
- `VERDICT: WIN|MARGINAL|REGRESSION` ghi nhận chênh lệch nDCG@5 trên tập kiểm tra so với mô hình gốc. Nghiệm thu hệ thống cần phép đánh giá riêng.
- Nhật ký, điểm lưu và trọng số nằm trong `training/runtime/` được Git bỏ qua. Mô hình cuối nằm ở `final/` và nhật ký cục bộ ở `logs/experiments.md`.

## Kết quả và điều kiện đưa vào phục vụ

### Lần chạy ngày 31/10/2026

Tập cố định có 5.568 tài liệu từ 5.569 bản chụp. Một biểu ghi bị loại do thiếu nhan đề. Tổng cộng có 4.458 cặp huấn luyện, 402 cặp phát triển và 354 cặp kiểm tra trong 5.214 nhóm tác phẩm. Lần chạy CUDA 300 bước mất 157,58 giây, tính cả đánh giá trước và sau, với mức cấp phát GPU tối đa 2.305.350.144 byte. Tập phát triển chọn điểm lưu ở bước 300. Kết quả trên 354 truy vấn tổng hợp giữ riêng:

| Chỉ số | Mô hình gốc | Mô hình tinh chỉnh |
|---|---:|---:|
| Hit@1 | 0.4237 | 0.5734 |
| Hit@5 | 0.4689 | 0.6808 |
| Recall@5 | 0.4689 | 0.6784 |
| MRR@5 | 0.4408 | 0.6137 |
| nDCG@5 | 0.4478 | 0.6297 |

Bộ dữ liệu và kết quả nằm tại `training/runtime/dataset-2026-10-31/`, `training/runtime/uth-minilm-2026-10-31/metrics.json` và `final/`. Kết quả là `WIN` trên bộ truy vấn tổng hợp. Báo cáo lưu mã băm dữ liệu và phiên bản gói. `base_revision` có giá trị rỗng sau khi nạp lại điểm lưu, nên chưa thể tái hiện với đúng phiên bản gốc trên Hub chỉ từ báo cáo này.

Mười hai kiểm thử dữ liệu bao phủ việc gom nhóm và chia tập theo quy tắc cố định, tài liệu trùng, tách tác giả, dữ liệu lỗi hoặc bị rút, tính toàn vẹn của nguồn, cờ công bố, bảo vệ đầu ra đã ghi và dữ liệu đánh giá bị hỏng. Lần thử riêng với 209 biểu ghi đã chạy một bước CUDA thực, nạp lại điểm lưu và đo trước, sau trên hai tập. Mức cấp phát cao nhất là 1,93 GB và lần thử mất 9,06 giây sau khi nạp mô hình. Điểm giữ nguyên qua một bước làm nóng.

### Lần chạy ngày 22/12/2026

Dữ liệu là bộ đã chốt ngày 26/11/2026 với 28.003 biểu ghi, 33.138 cặp huấn luyện, 1.767 cặp phát triển và 5.698 cặp kiểm tra. Mọi lần chạy dùng cùng hạt giống 31, tối đa 128 đơn vị tách từ và RTX 3060 6 GB. Các bản 2.000 bước dùng cỡ lô 32, tốc độ học 3e-5 và mất khoảng 11 đến 12 phút.

```powershell
cd training
.venv/Scripts/python.exe train_embedding.py --dataset runtime/uth-minilm-2026-11-26/dataset --output runtime/uth-e5small-2026-12-22-faq --base-model intfloat/multilingual-e5-small --steps 2000 --batch-size 32 --lr 3e-5 --eval-batch-size 128 --faq "../data/faq/*.json" --faq-share .3 --held-out ../tests/evaluation/*.json
```

| Mô hình (FP32, đo trên GPU) | Hit@1 | Hit@5 | nDCG@5 |
|---|---:|---:|---:|
| MiniLM, chưa huấn luyện | 0,276 | 0,404 | 0,346 |
| MiniLM, 500 bước (bản cũ) | 0,472 | 0,644 | 0,564 |
| MiniLM, 2.000 bước | 0,577 | 0,774 | 0,680 |
| E5-small, chưa huấn luyện | 0,456 | 0,599 | 0,532 |
| E5-small, 2.000 bước, chỉ dữ liệu sách | 0,713 | 0,878 | 0,801 |
| **E5-small, 2.000 bước, trộn FAQ (bản dùng)** | **0,703** | **0,878** | **0,796** |

`--faq` đưa các cách hỏi trong kho FAQ vào mỗi lô theo tỷ lệ `--faq-share`. Mỗi FAQ xuất hiện tối đa một lần trong một lô, nên không tự thành mẫu sai của chính nó. Một phần câu được bỏ dấu, bỏ dấu hỏi hoặc thêm lời chào để giống cách bạn đọc gõ. `--held-out` loại mọi câu có trong các bộ chấm, không phân biệt dấu và chữ hoa. Sau khi loại còn 64 FAQ với 1.036 cặp.

Phần trộn này là cần thiết. Bản chỉ học dữ liệu sách làm Hit@1 trên 72 câu hỏi thủ tục giảm từ 86,1% xuống 77,8%, còn bản trộn FAQ đạt 90,3%.

Để chấm một bản đã xuất trên CPU bằng đúng trình nạp của ứng dụng, dùng `training/evaluate_export.py`:

```powershell
backend/.venv/Scripts/python.exe training/evaluate_export.py --dataset training/runtime/dataset-2026-10-31 training/runtime/uth-minilm-2026-11-26/dataset --export training/runtime/uth-e5small-2026-12-22-faq/onnx-int8-parity.json --output tmp/embedding.json
```

Ứng dụng dùng ONNX và FastEmbed. Trước khi thay mô hình đang phục vụ, cần xác minh bản xuất, kiểm tra vectơ tương đương, tạo chỉ mục riêng theo phiên bản, đối chiếu hồi quy và đánh giá trên truy vấn giữ riêng có cán bộ thư viện duyệt. Dùng mô hình gốc nếu bản thử bị giảm điểm hoặc chưa xác minh được bản xuất.

Lần thử xuất qua Optimum gặp ràng buộc phiên bản Transformers. Sau đó nhóm xuất trực tiếp bằng PyTorch trong môi trường CPU riêng với SentenceTransformers 6.2 và Transformers 5.22. ONNX và FastEmbed ngoại tuyến đạt tương đương với 50 vectơ từ môi trường gốc, sai số tuyệt đối lớn nhất dưới 3,1e-7. Đã kiểm tra mã băm, cấu hình tách từ và lấy trung bình, cùng đầu vào sát ngưỡng 128 đơn vị tách từ. [Bằng chứng xuất và cách tái hiện](embedding-export.md)

Tài liệu tham khảo [Huấn luyện SentenceTransformers](https://www.sbert.net/docs/sentence_transformer/training_overview.html) · [Bộ đánh giá truy xuất](https://www.sbert.net/docs/package_reference/sentence_transformer/evaluation.html) · [Hàm mất mát MNRL](https://www.sbert.net/docs/package_reference/sentence_transformer/losses.html)
