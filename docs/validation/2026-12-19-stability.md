# Kiểm chứng bản sửa và kịch bản bảo vệ ngày 19/12/2026

Bản sửa phát triển từ `267035f`. Xem [số liệu đo](2026-12-19-stability.json). Các nhóm kiểm thử có giao nhau, không cộng tổng số ca.

## Kết quả

- Ở `1b3bab7`, 2.270 ca backend, 334 ca frontend và 21 ca Cloudflare Worker đều đạt. Sau khi sửa lỗi ghi tên nút rỗng ở `e235e76`, nhóm PostgreSQL 16 chạy riêng đạt 23/23. Đích nâng cấp cho PostgreSQL trực tiếp là `0005_isbn`. Môi trường đang phục vụ trên laptop vẫn dùng cơ chế đồng bộ hiện tại.
- Với 92 ca kiểm thử hồi quy trên từng hệ SQLite và PostgreSQL, cả hai đạt 92/92, trích dẫn 55/55 và xử lý câu hỏi thiếu căn cứ 36/36. Bộ này tắt vector và mô hình sinh.
- Khi bật MiniLM INT8, bộ 72 câu có tỷ lệ thu hồi nguồn trung bình 75,9% ở cả hai chế độ có và không có Ollama. Với Qwen3 1.7B, 67 lượt dùng FAQ, 4 lượt dùng RAG và 1 lượt dùng danh mục. Riêng 24 câu diễn đạt mới chỉ đạt 39,6%. Cần thẩm định độc lập với thủ thư trước khi suy rộng.
- Phép đo HTTP trực tiếp trên máy thử dùng PostgreSQL 16, Qdrant Server riêng, 44 FAQ và Ollama. Sau một câu làm ấm, chạy 5 câu hai lượt, thu được 8 phản hồi FAQ và 2 phản hồi RAG. Câu hỏi về lớp hướng dẫn khai thác cơ sở dữ liệu nhận nội dung đầu sau 1.346 ms và 171 ms. Hai mẫu chưa đủ để ước lượng độ trễ điển hình. Không dùng thời gian do TestClient ghi nhận để suy ra độ trễ mạng.
- Khi kiểm tra website, Qdrant có 74.378 điểm sách và 216 điểm tri thức. Dữ liệu mẫu cho phép đo HTTP là bộ riêng, không có cùng quy mô với website.

## Tải tra cứu trên máy thử

Mỗi dòng là một lượt gồm 50 yêu cầu, dùng 2.500 sách giả lập bổ sung. Không gọi OPAC, không bật vector hoặc LLM. Phép đo diễn ra cùng đợt đánh giá mô hình trên máy, nên có thể chịu ảnh hưởng của tải nền.

| Kho dữ liệu | Máy khách đồng thời | Thành công | p50 (ms) | p95 (ms) |
|---|---:|---:|---:|---:|
| SQLite | 10 | 50/50 | 175,33 | 270,36 |
| SQLite | 50 | 50/50 | 1.183,88 | 1.446,43 |
| PostgreSQL | 10 | 50/50 | 76,05 | 121,85 |
| PostgreSQL | 50 | 50/50 | 214,06 | 319,63 |

## Trình diễn trong 5 phút

1. **Phút 1.** Mở Tổng quan và Hệ thống. Kiểm tra trạng thái hai chỉ mục và phiên bản cơ sở dữ liệu. Phân biệt số biểu ghi với số đoạn văn bản đã nhúng.
2. **Phút 2.** Hỏi “Hướng dẫn tra cứu OPAC”. Mở liên kết và chỉ ra phần nội dung làm căn cứ.
3. **Phút 3.** Hỏi “Thư viện tổ chức lớp hướng dẫn sử dụng và khai thác cơ sở dữ liệu cho bạn đọc như thế nào?”. Đối chiếu câu trả lời với nguồn. Chỉ gọi đây là phản hồi RAG nếu hệ thống thực sự ghi nhận chế độ đó.
4. **Phút 4.** Hỏi “Mức phạt quá hạn tài liệu bao nhiêu?”. Kiểm tra yêu cầu xác nhận và nguồn tham khảo. Không suy đoán phí hoặc thực hiện giao dịch thật.
5. **Phút 5.** Trình bày kết quả 92 ca hồi quy và 24 câu diễn đạt mới. Giải thích sự khác nhau giữa kiểm tra đúng điều kiện đã định trước và thu hồi đủ nguồn cho cách hỏi mới.

Nếu dịch vụ AI không sẵn sàng, trình diễn tra cứu từ khóa và FAQ, sau đó mở số liệu đã lưu. Nêu rõ kết quả nào được đo trước buổi bảo vệ.

## Chạy lại

Dùng môi trường Python của backend và đặt `UTH_TEST_PG` trỏ đến PostgreSQL thử nghiệm cục bộ có quyền tạo cơ sở dữ liệu. Không dùng chuỗi kết nối sản xuất. Cần có mô hình ONNX đã xác minh và Ollama cục bộ cho phép đo cuối.

~~~sh
python scripts/evaluate_rag_quality.py --profile public-faqs --output tmp/quality-sqlite.json
python scripts/evaluate_rag_quality.py --postgres --profile public-faqs --output tmp/quality-postgres.json
python scripts/benchmark_isolated.py --output tmp/load-sqlite.json
python scripts/benchmark_isolated.py --postgres --output tmp/load-postgres.json
python scripts/evaluate_ablation.py --embedding-export training/runtime/uth-minilm-2026-11-26/onnx-int8-parity.json --e2e-stream --e2e-modes e2e_vectors_int8_no_llm,e2e_vectors_int8_ollama_gpu --output tmp/ablation.json
~~~

Để đo SSE qua HTTP, dùng `scripts/benchmark_chat_stream.py` với địa chỉ máy thử cục bộ, lần lượt lấy câu hỏi trong `http.samples` của tệp số liệu. Chạy câu làm ấm trước và loại lượt này khỏi thống kê. Dùng cơ sở dữ liệu và máy chủ Qdrant riêng cho thử nghiệm.
