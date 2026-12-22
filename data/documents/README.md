# Tài liệu thư viện

Đặt bản sao tài liệu được phép dùng để thử nghiệm RAG tại đây. Ghi rõ nguồn và phiên bản trong tài liệu dự án.

`lic-source-manifest-2026-10-31.json` ghi 32 trang ứng viên, gồm 30 trang có văn bản và 2 trang rỗng, kèm URL, mã băm và các loại nội dung bị loại. Với hướng dẫn LIC 33 trang, nhóm đã đọc trang 12 và đối chiếu ảnh lịch phục vụ. Git lưu mã băm của PDF. Bản chụp gốc và nội dung trích xuất nằm tại `tmp/library-sources-2026-10-31` trên máy thu thập. Nhập phần FAQ đã tuyển chọn từ `data/faq/public-library-2026-10-31.json`.

## Đợt rà soát nguồn công khai ngày 01/11/2026

`scripts/collect_lic.py` đã xử lý 100 địa chỉ trang trong sơ đồ trang web và ghi 141 kết quả sau khi xét liên kết điều hướng. Con số 349 phần tử trước đó gồm 249 địa chỉ ảnh. Văn bản, đường dẫn và mã băm được giữ cục bộ tại `backend/runtime/lic-public`. Có 30 trang liên quan và không trùng cần duyệt thủ công trước khi công bố. [Hướng dẫn thu thập LIC](../../docs/lic-collection.md)

Nhóm tải riêng tài liệu hướng dẫn từ trang đào tạo của LIC, trong giới hạn 16 MiB dành cho công cụ vận hành. Tệp `wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf` có 7.486.705 byte, 33 trang, mã SHA-256 `a2e1bfcb91744de396dbcc65e954583b6e684e5209d9853b73a0c0bfed89a6cc`. Nhóm dựng ảnh và trích chữ từ trang 12. Lịch trong hai bản 2024 và 2022 khác nhau. Ở thời điểm rà soát, cả hai được lưu làm tài liệu tham khảo. Trình thu thập trong ứng dụng dùng giới hạn 1 MiB. PDF gốc và văn bản trích xuất được lưu cục bộ và xử lý như dữ liệu nguồn.

Xem phạm vi thu thập, điểm tiếp tục và quy trình đối soát danh mục. [Hướng dẫn biên mục OPAC](../../docs/opac-collection.md)

## Đợt đối chiếu LIC ngày 22/12/2026

`scripts/collect_lic.py` rà 141 địa chỉ của `lic.ut.edu.vn`, tải lại 60 trang và giãn cách ít nhất một giây giữa hai lượt. Có 30 trang liên quan được nhận. Phần còn lại bị loại vì trùng, rỗng, là tệp ảnh hoặc không thuộc nội dung thư viện. So với bản ngày 01/11/2026, chỉ số lượt tải trên trang Tài nguyên thay đổi. Nhóm tóm tắt 20 nội dung thành [gói câu hỏi mới](../faq/README.md#quy-định-và-tiện-ích-từ-lic-ngày-22122026).

`robots.txt` của LIC cho phép tìm kiếm và tham khảo, không cho dùng nội dung để huấn luyện AI và chặn một số bot AI. Dự án chỉ lưu bản tóm tắt có dẫn nguồn. Trước khi dùng chính thức, nhóm cần xin LIC đồng ý bằng văn bản.
