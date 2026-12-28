# Kịch bản bảo vệ HKDN trong 10 phút (41 slide theo mẫu của trường)

## 1. Chuẩn bị

Mở sẵn [slide PowerPoint](Bao-ve-HKDN-Nhom4-UTH.pptx) (dự phòng: [PDF](bao-ve.pdf)), [báo cáo Word](Bao-cao-HKDN-Nhom4-UTH.docx) và trang `https://junndung.tech`. Tắt thông báo, kiểm tra tỷ lệ chiếu 16:9 và mạng của phòng.

Muốn tự tay trình diễn từng tính năng trên web, dùng [kịch bản trình diễn trực tiếp](demo-truc-tiep.md): bản ngắn khoảng 8 phút, bản đầy đủ khoảng 25 đến 30 phút.

Chuẩn bị ba phần trình diễn:

1. **Trên trang web thật**, hỏi, tra cứu và đóng phí. Slide 29 có mã QR để Hội đồng tự hỏi trên điện thoại. Ba tài khoản bạn đọc đã có sẵn phiếu mượn, phí trễ hạn, tủ sách và lịch sử trò chuyện. Địa chỉ và mật khẩu nằm trong `output/bao-ve/tai-khoan-demo-live.txt`.
2. **Trên bản chạy ở máy trình chiếu** `http://127.0.0.1:18091`, dùng cho thao tác của thủ thư, quản trị và khi mất mạng.
   - Mở Docker Desktop trước, vì bản này dùng PostgreSQL trong một container riêng. Chạy `./scripts/defense.ps1 -Build -Demo`. Lần đầu mất hơn một phút để nạp danh mục. Lệnh này đặt lại năm tài khoản mẫu rồi mở trang. Mật khẩu và mã phiếu nằm trong `output/bao-ve/tai-khoan-demo.txt`.
   - Mở ba cửa sổ trình duyệt tách biệt và đăng nhập sẵn: Nguyễn Minh An (bạn đọc), Phạm Thu Hà (thủ thư), Võ Hoàng Nam (quản trị).
   - Tập xong, chạy `./scripts/defense.ps1 -Reset` để đưa dữ liệu về trạng thái đầu rồi đăng nhập lại.
   - Tệp cho phần nhập liệu là `output/real-import-test/uth-sample-new-and-existing.csv`.
   - Bản này dùng dữ liệu riêng, tắt mô hình AI và tìm theo nghĩa để thao tác ổn định. Nói rõ điều này với Hội đồng.
3. **Video dự phòng** `output/bao-ve/video-demo.mp4`, dài khoảng hai phút, quay đúng các thao tác ở slide 26, 27 và 29. Mở thử trên máy trình chiếu trước giờ bảo vệ. Muốn quay lại, xem dòng đầu của `scripts/record_demo.mjs`.

Các tài khoản trên trang thật là dữ liệu nhóm tạo để trình diễn. Không cộng các phiếu mượn, câu hỏi và lượt đánh giá này vào số người dùng thật khi trả lời Hội đồng.

## 2. Lời dẫn

| Thời gian | Slide | Nội dung cần nói |
|---|---|---|
| 0:00–0:40 | 1–4 | Chào Hội đồng, tên đề tài, thành viên, phân công. Đọc nhanh năm phần của bài. |
| 0:40–1:00 | 5–6 | Đơn vị thực hiện là LIC. Bạn đọc đang tra ở ba nguồn: OPAC, DSpace và cổng thông tin. |
| 1:00–1:40 | 7–9 | Kể chuyện Minh An cần sách logistics: một câu hỏi, ba nơi phải tìm. Hỏi thẳng AI thì có thể sai mức phí. |
| 1:40–2:30 | 10–12 | Bốn vai trò, yêu cầu và công nghệ. Slide 12 chỉ lướt qua. |
| 2:30–3:10 | 13–15 | Sơ đồ chức năng và kiến trúc. AI ngừng thì trợ lý vẫn tìm bằng từ khóa. Câu hỏi không gửi ra dịch vụ AI bên ngoài. |
| 3:10–3:50 | 16–19 | Lướt hai slide use case và dữ liệu. Dừng ở slide 19 để nói quy trình mượn trả. |
| 3:50–4:40 | 20–21 | **Slide 20 quan trọng nhất.** Ví AI như người làm bài trắc nghiệm mở sách: chỉ khoanh câu có sẵn, không viết thêm. Máy chủ so lại rồi mới gửi. |
| 4:40–6:00 | 22–28 | Giao diện theo từng vai trò, mỗi slide một câu. Slide 24: “Mai em ghé lấy sách được không?”. Slide 26: 17.000 đồng gồm 12.000 đồng đã chốt và 5.000 đồng tạm tính. |
| 6:00–7:00 | 29 | Mời Hội đồng quét mã. Hỏi “Sách logistics tiếng Việt sau 2020”, “17h còn mở không?”, “Mượn luận văn về nhà được không?”. Mở nguồn của một câu trả lời. |
| 7:00–7:40 | 30–31 | Kiểm thử đạt hết, khi tắt mô hình ngôn ngữ, bộ 100 câu thường gặp tăng từ 72 lên 84 câu dẫn đúng nguồn sau khi sửa. Với 100 câu khác chưa dùng khi sửa, được 69 câu. |
| 7:40–8:50 | 32–35 | Tìm kết hợp được 91% nguồn cần thiết, từ khóa nâng cao 64%, tìm theo nghĩa 67%. Ba cách trả lời: đúng 1, 10 và 17 câu trên 24, bịa 12, 1 và 0 câu. Slide 33 và 35 chỉ lướt qua. |
| 8:50–9:20 | 36 | Nêu ưu điểm và nói thẳng hạn chế. |
| 9:20–10:00 | 37–41 | Bài học, hướng phát triển. Trở lại câu hỏi của Minh An. Chốt một câu: **AI chọn câu, máy chủ kiểm tra.** |

Nếu Hội đồng cho thêm thời gian, thao tác trực tiếp trên bản ở máy trình chiếu sau slide 29: Minh An đăng ký mượn, Thu Hà tìm mã phiếu và xác nhận giao, nhận lại cuốn quá hạn rồi thu phí, Hoàng Nam soạn, hỏi thử và xuất bản một câu trả lời mới. Khi thủ thư gửi bài, một quản trị viên khác phải duyệt.

**Cách nói cho dễ theo dõi**

- Kể theo một nhân vật là Minh An từ slide 8 đến slide 40.
- Mỗi slide chỉ nói một ý, đúng nội dung ở tiêu đề. Không đọc lại chữ trên slide.
- Dừng khoảng hai giây sau slide 20 và sau con số “12 câu bịa, 0 câu bịa” ở slide 34.
- Nói “trong 200 câu mới, 69 câu tốt hơn” thay cho tên chỉ số. Chỉ nói thuật ngữ khi được hỏi.

Khi thiếu thời gian, bỏ qua slide 12, 16, 17, 18, 33 và 35, chỉ mở lại khi được hỏi.

Lời nói đầy đủ của từng slide nằm trong phần ghi chú của tệp PowerPoint, mở bằng **Presenter View**.

Sau buổi trình bày, đăng xuất các phiên và dừng bản ở máy trình chiếu bằng `Ctrl+C`.

## 3. Khi có sự cố

- **Mất mạng**: bỏ phần quét mã, chuyển sang `http://127.0.0.1:18091`. Danh mục và câu hỏi dịch vụ vẫn hoạt động.
- **Bản ở máy trình chiếu không mở được sau 30 giây**: mở `video-demo.mp4`. Nếu máy không phát được video thì dùng ảnh ở slide 23 đến 28.
- **Mất kết nối ngay sau khi bấm đăng ký mượn**: tải lại **Sách đang mượn** để xem phiếu đã có chưa, rồi mới bấm lại.
- **Câu trả lời chậm**: mô hình AI chạy trên CPU nên câu cần tổng hợp có thể mất vài giây. Hỏi câu về giờ mở cửa hoặc tra sách trong lúc chờ.

- **Cổng VNPAY thử nghiệm không phản hồi**: bấm hủy để về lại trang **Sách đang mượn**, khoản phí vẫn còn nguyên. Nói phần này bằng câu trả lời số 5 bên dưới.

## 4. Câu hỏi phản biện thường gặp

**Về mượn trả**

1. **Hai sinh viên cùng đăng ký cuốn cuối cùng thì sao?** Máy chủ kiểm tra số bản và ghi phiếu trong một giao dịch, nên chỉ một phiếu thành công. Nhóm có kiểm thử nhiều người cùng đăng ký cuốn cuối cùng trên PostgreSQL.
2. **Sinh viên đăng ký rồi không đến lấy?** Phiếu giữ sách ba ngày. Quá hạn thì hệ thống tự hủy, trả bản sách về kho và ghi nhật ký. Số ngày là tham số cấu hình.
3. **Phí trễ hạn tính thế nào?** Số ngày quá hạn nhân mức phí, mặc định 1.000 đồng mỗi cuốn mỗi ngày. Khi thủ thư nhận lại sách, số tiền được chốt. Đổi mức phí về sau không làm đổi khoản cũ. Có thể đặt mức tối đa.
4. **Vì sao là 1.000 đồng?** Nội quy thư viện ngày 01/11/2022 ghi 1.000 đồng mỗi cuốn mỗi ngày, cùng hạn mức 8 cuốn và 45 ngày. Website đang đặt theo nội quy này. Một trang khác của thư viện, không ghi ngày, có mức 500 đồng và cho mượn một học kỳ, nên thủ thư cần xác nhận mức đang áp dụng. Người vận hành đổi mức phí trong cấu hình, không phải sửa mã. Thủ thư ghi nhận đã thu hoặc miễn phí trên từng phiếu.
5. **Có đóng phí trực tuyến không?** Có luồng qua VNPAY ở môi trường thử nghiệm, không trừ tiền thật. Máy chủ chỉ ghi nhận khi VNPAY gửi xác nhận có chữ ký hợp lệ, nên sửa địa chỉ trên trình duyệt không xóa được phí. Nhóm đã chạy giao dịch 12.000 đồng và một lượt hủy trên cổng thử nghiệm. Khi trình diễn, chọn **Thẻ nội địa**, ngân hàng NCB và dùng thẻ mẫu của VNPAY, vì mã QR thử nghiệm không quét được bằng ứng dụng ngân hàng thật. Khoản dưới 10.000 đồng đóng tại quầy. Muốn thu thật, trường cần hợp đồng với VNPAY và tài khoản nhận tiền.
6. **Bạn đọc có thể tự bấm đã trả không?** Không. Chỉ thủ thư hoặc quản trị viên xác nhận giao và nhận lại.
7. **Có ghi sang hệ thống mượn trả đang dùng của trường không?** Chưa. Website quản lý kho riêng và dẫn liên kết OPAC để đối chiếu. Muốn nối cần thư viện cấp quyền API và thống nhất cách đối soát.

**Về AI và số liệu**

8. **Chatbot có bao giờ trả lời sai không?** Có thể. Hệ thống giảm rủi ro bằng cách chỉ dùng câu có trong nguồn, kiểm tra con số và liên kết, từ chối khi thiếu căn cứ. Trên 100 câu thường gặp của đợt mới nhất, khi tắt mô hình ngôn ngữ, 69 câu dẫn đúng trang nguồn. Chấm nội dung thì 59 câu đúng, 9 câu đúng một phần, 24 câu sai và 8 câu chưa trả lời được. Nhóm sửa theo nguyên nhân chung, thêm vào kiểm thử rồi đo lại bằng bộ khác.
9. **Chèn lệnh vào câu hỏi để lừa chatbot thì sao?** Câu hỏi và nguồn được tách khỏi chỉ thị, mô hình chỉ trả về số thứ tự câu. Bộ OWASP có 62 ca, đều đạt. Mục tri thức có câu ra lệnh cho AI cũng bị từ chối xuất bản.
10. **Vì sao từng đạt 26/30 rồi mới lên 62/62?** Vòng đầu lộ bốn lỗi định tuyến. Nhóm giữ nguyên đề, sửa hệ thống và thêm 32 ca mới.
11. **Tìm kết hợp có thật sự hơn từ khóa không?** Có. Trên 200 câu mới, 69 câu tốt hơn, 2 câu kém hơn, 129 câu như nhau. So với chỉ tìm theo nghĩa: 63 câu tốt hơn, 1 câu kém hơn *(slide 32)*. Các câu này được viết riêng thành hai đợt. Đợt đầu được đo lại một lần khi thuật toán đổi, đợt sau được đo khi chốt thuật toán và đo lại sau lần sửa cuối. Nhóm không chỉnh cách tìm kiếm theo kết quả của cả hai đợt. Nếu hỏi về thống kê: theo kiểm định dấu, p nhỏ hơn 0,001 ở cả hai phép so sánh. Câu do nhóm soạn, chưa phải câu của bạn đọc thật.
12. **Có chỗ nào kết hợp lại kém đi không?** Có ba câu trong 200 câu mới: xem trên mạng còn bao nhiêu bản sách, tự mua sách khác để đền, và chơi trò chơi trên máy tính thư viện. Nhóm giữ nguyên kết quả này, không sửa riêng cho khớp bài kiểm tra. Điểm yếu lớn hơn nằm ở câu trả lời: khi tắt mô hình ngôn ngữ, trợ lý dẫn đúng trang nguồn ở 72 câu của bộ thường gặp đợt một, 84 câu sau khi sửa, 69 câu của đợt hai chưa dùng khi sửa, và ở 116 trên 200 câu khó. Tìm được nguồn trong năm kết quả đầu chưa có nghĩa là trả lời đúng. Nhóm ghi rõ ở mục 5.3.5.
13. **Ai soạn bộ câu hỏi kiểm chứng?** Nhóm soạn với sự hỗ trợ của AI từ tài liệu công khai của thư viện và chốt đáp án trước khi xem câu trả lời của hệ thống. Giai đoạn sau sẽ dùng câu hỏi thực tế của sinh viên.
14. **Vì sao chọn mô hình 1,7B chạy tại chỗ?** Không tốn phí theo lượt, câu hỏi của sinh viên không gửi ra ngoài. Mô hình chỉ chọn câu nên không cần quá lớn *(slide 15 và 20)*.

**Về hệ thống**

15. **Vì sao chọn PostgreSQL?** PostgreSQL khóa theo từng dòng, phù hợp khi nhiều bạn đọc cùng đăng ký mượn. Dữ liệu, tìm toàn văn và bảng chờ đồng bộ nằm trong cùng một hệ quản trị nên một giao dịch ghi đủ hoặc không ghi gì. Ở mức 50 luồng, p95 của tra cứu là 481,70 ms (Bảng 5.8).
16. **Qdrant hỏng thì sao?** Dữ liệu gốc vẫn ở PostgreSQL. Hệ thống tìm theo từ khóa và đồng bộ lại khi Qdrant hoạt động.
17. **Vì sao yêu cầu cả 5 lượt dưới 500 ms, không dùng trung vị?** Trung vị che mất lượt chậm. Nhóm đo 100 yêu cầu mỗi lượt với 50 người dùng, trên 2.501 biểu ghi mẫu.
18. **Quên mật khẩu thì làm thế nào?** Quản trị viên xác minh người yêu cầu rồi cấp mã 8 số, dùng một lần trong 30 phút. Khi cấu hình máy chủ thư, bạn đọc tự nhận mã qua email.
19. **Dữ liệu cá nhân được bảo vệ ra sao?** Mật khẩu và mã đặt lại đều lưu dạng băm. Hàng đợi câu hỏi chưa trả lời được không kèm tên người hỏi. Tệp đọc riêng chỉ xử lý trong trình duyệt.
20. **Sao lưu và khôi phục thế nào?** Cơ sở dữ liệu tự sao lưu lúc 02:00 mỗi ngày, đọc lại để kiểm tra và giữ 14 bản. Khi cần, khôi phục vào cơ sở dữ liệu riêng rồi đối soát phiếu mới phát sinh trước khi thay.
21. **Còn thiếu gì để dùng chính thức?** Các việc này nằm ngoài phạm vi đồ án: kết nối với hệ thống lưu thông của thư viện, thử nghiệm với 12 đến 20 sinh viên và đo tải kéo dài 24 đến 72 giờ. Báo cáo trình bày các việc này ở mục 5.6 và phần kết luận.
22. **Mỗi người làm phần nào?** Trả lời theo bảng phân công ở đầu báo cáo. Mỗi thành viên nên mở được một tệp mã hoặc một ca kiểm thử thuộc phần mình.

**So với chatbot khác**

23. **Dự án hơn gì chatbot khác?** Nhóm nối việc hỏi với việc làm tại thư viện. Bạn đọc tìm sách của UTH, đăng ký mượn, thủ thư giao sách, website theo dõi hạn trả và phí. Trợ lý trả lời theo phiếu của chính người hỏi, ví dụ “Mai em ghé lấy sách được không?”. Mỗi câu trả lời cho xem nó được tạo thế nào. Câu chưa trả lời được thành việc để thủ thư bổ sung *(slide 24)*.
24. **ChatGPT cũng dẫn nguồn, vậy khác gì?** ChatGPT khi tìm trên web cũng có thể kèm liên kết. Ở đây, mô hình chỉ gửi số thứ tự câu, máy chủ lấy đúng câu đó trong kho kiến thức và kiểm tra trước khi gửi. Kho này do nhóm soạn theo trang của thư viện, có liên kết và ngày đối chiếu. Chọn đúng câu vẫn có thể lệch ý hỏi, nên nhóm không nói là luôn đúng.
25. **Trường đã có chatbot chưa?** Theo tài liệu công khai, nhóm tìm thấy kho mã Bot-UTH về học vụ. Nội dung đó khác phạm vi thư viện của đề tài.
26. **Có chứng minh được là tốt hơn không?** Với chatbot khác thì chưa, nhóm chỉ đối chiếu theo tài liệu công khai. Nhóm đã so ba cách trả lời trên cùng mô hình, 36 câu hỏi. Mô hình trả lời theo trí nhớ đúng 1/24 câu có đáp án và bịa ở 12/36 câu. Ứng dụng đúng 17/24 và không ghi nhận câu nào bịa. Đây là so sánh cả ứng dụng: 31 câu trả lời thẳng từ hướng dẫn, 4 câu cần AI chọn câu, 1 câu từ danh mục, nên chưa tách riêng tác dụng của bước chọn câu. Bộ câu nhỏ, nhóm tự soạn, công cụ AI chấm một lượt theo đáp án, chưa có người chấm độc lập.
27. **Hit@5 tăng gấp 2,16 lần có phải nhờ huấn luyện không?** Không chỉ nhờ huấn luyện. MiniLM có sẵn đạt 40,45%, MiniLM dạy thêm đạt 62,64%, E5-small dạy thêm đạt 87,45%. Mức tăng gồm cả việc đổi mô hình *(slide 33)*.
28. **Có đưa vào dùng chính thức ngay được không?** Chưa. Cần kết nối hệ thống lưu thông của trường, thống nhất quy định với thư viện, thử với sinh viên và đo tải kéo dài.

## 5. Điểm dễ bị hỏi lại

| Điểm | Cách trả lời | Mở ở đâu |
|---|---|---|
| Quy mọi cải thiện cho AI | Tách riêng định tuyến, tìm kiếm, chọn câu và kiểm tra | Slide 20, 32, 34 |
| Số liệu đẹp quá mức | Nêu cỡ mẫu, số câu tốt hơn và kém hơn, nói rõ chỗ chưa đủ để kết luận | Slide 32, 34 |
| Nhầm kho của website với kho của trường | Nói rõ website quản lý kho riêng | Slide 26, 36 |
| Chưa có khảo sát sinh viên | Trình bày phiếu và cách làm đã chuẩn bị, không đưa số giả định và không lấy số từ tài khoản mẫu | [Phiếu bạn đọc](../thu-nghiem-ban-doc.md) |
