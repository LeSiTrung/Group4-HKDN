"""How readers word the questions this library answers.

Each line opens with a question the assistant answers and lists other ways to ask it. `nearest_question` answers a message that is worded like
one of them, and offers the closest ones as a choice when it is unsure. To teach the assistant a new wording, add it to its line. The
remarks under `OFF_TOPIC` belong to no service.
"""
from functools import lru_cache

_ASKED = '''
Thư viện mở cửa mấy giờ? | thư viện đóng cửa lúc mấy giờ | giờ làm việc của thư viện | mấy giờ thư viện bắt đầu phục vụ | thư viện nghỉ lúc mấy giờ | lịch phục vụ trong tuần | sáng mấy giờ vào được | mấy giờ là hết giờ phục vụ | giờ giấc thư viện sao | thư viện làm tới mấy giờ | sớm nhất mấy giờ vô được | trả sách mấy giờ | mấy giờ thì mượn được sách | trưa nay tầm 12h em ghé thư viện có ai trực không | thư viện nghỉ thứ mấy | mấy giờ có thủ thư trực | liên hệ thư viện giờ nào | gọi thư viện lúc mấy giờ có người nghe
Thư viện có nghỉ trưa không? | trưa thư viện có nghỉ không | buổi trưa có mở cửa không | giờ nghỉ trưa của thư viện | trưa có ai ở quầy không
Buổi tối thư viện có mở cửa không? | ở lại học tới khuya được không | tối thư viện còn phục vụ không | sau 7 giờ tối còn vào được không | học ca tối xong ghé thư viện được không | có mở xuyên đêm không | thư viện có mở 24/7 không
Bây giờ thư viện có mở cửa không? | giờ này qua thư viện được không | giờ này còn mở không | thư viện đang mở hay đóng | đang mở cửa không | giờ em chạy qua còn kịp không | giờ này có ai ở quầy không | quầy còn ai trực không | giờ em tới còn gặp thủ thư không
Hôm nay thư viện mở cửa không? | hôm nay thư viện có làm việc không | lát nữa em ghé còn mở không | hôm nay thư viện có nghỉ không | chiều nay thư viện có mở không
Thứ Bảy thư viện mở cửa mấy giờ? | thứ bảy có làm việc không | sáng thứ bảy đến được không | thứ 7 mấy giờ đóng cửa | thủ thư làm việc tới mấy giờ thứ 7 | thứ 7 thư viện làm tới mấy giờ
Chủ nhật thư viện có mở cửa không? | chủ nhật có phục vụ không | chủ nhật em ra học được không | chủ nhật có mượn sách được không | chủ nhật được vào không | chủ nhật vô được không
Cuối tuần thư viện có mở cửa không? | cuối tuần thư viện có mở không | cuối tuần có vào học được không
Tết thư viện nghỉ mấy ngày? | nghỉ tết mấy ngày | lịch nghỉ tết của thư viện | mùng mấy thì thư viện mở lại | khi nào thư viện mở cửa lại sau tết | tết có mở cửa không | mùng 4 tết thư viện làm lại chưa | qua tết ngày nào mở cửa
Ngày lễ thư viện có mở cửa không? | ngày lễ thư viện có nghỉ không | lễ có làm việc không
Thư viện UTH ở đâu? | địa chỉ thư viện | chỉ đường tới thư viện | thư viện nằm ở tầng mấy | trường có mấy cơ sở thư viện | nhà em ở quận 7 thì đi cơ sở nào gần | em ở Gò Vấp nên đến cơ sở nào | đi xe buýt nào tới thư viện | thư viện ở khu nào | phòng nào là thư viện | cơ sở nào gần em nhất | cho xin vị trí thư viện | thư viện nằm ở đâu trong trường | đi từ thủ đức tới thư viện đường nào | đi từ cổng vào thư viện hướng nào | vào cổng rồi đi đường nào tới thư viện | em không biết đường tới thư viện | số 70 tô ký có phải thư viện không | số 2 võ oanh có thư viện không | thư viện ở tòa nhà nào
Thư viện có chỗ gửi xe không? | gửi xe máy ở đâu | xe đạp điện để chỗ nào | bãi giữ xe có mất tiền không | có hầm xe không | để xe ở đâu | đi xe tới thì đậu chỗ nào
Mượn sách trên website thế nào? | cách mượn sách | thủ tục mượn sách | em muốn mượn một cuốn thì làm sao | đăng ký mượn online ra sao | các bước mượn sách về nhà | bấm vào đâu để mượn | lần đầu mượn sách thì cần làm gì | muốn mượn sách phải làm gì | quy trình mượn sách | hướng dẫn mượn sách | mượn sách qua web kiểu gì | mượn sách làm sao | mượn | mượn sách mà không cần tới quầy | ngồi ở nhà đăng ký mượn sách được không
Mượn sách có cần tài khoản không? | có cần tài khoản để mượn không | không đăng nhập có mượn được không | mượn sách phải đăng ký tài khoản à | em chưa có tài khoản thì hỏi được không | hỏi chatbot có cần đăng nhập không
Mượn sách cần mang gì? | đi mượn sách cần giấy tờ gì | đến lấy sách có cần thẻ không | mang theo cái gì khi nhận sách | mượn sách có cần thẻ không | cần xuất trình gì khi mượn sách | mượn sách thì mang gì | đi mượn sách cần đem gì
Đăng ký mượn xong thì nhận sách ở đâu? | nhận sách mấy giờ | lấy sách đã đăng ký ở chỗ nào | đăng ký rồi thì tới quầy nào | bao giờ em tới lấy sách được | đăng ký mượn rồi giờ làm gì tiếp | em đặt mượn rồi thì ra đâu lấy | bấm mượn xong rồi sao nữa | khi nào em lấy sách được | lấy sách ở quầy nào | đăng ký mượn hôm nay thì mai lấy được không | đăng ký xong lấy liền được không | bấm mượn xong bao lâu có sách | em đăng ký thứ 6 thì thứ 2 lấy được không | quầy mượn trả nằm chỗ nào trong thư viện | em lấy sách ở cơ sở mấy
Thư viện có giao sách tận nơi không? | có ai giao sách tận nơi không | ship sách về nhà được không | gửi sách qua bưu điện cho em được không | có giao sách tận nhà không
Đăng ký mượn rồi không đến lấy thì sao? | lỡ hẹn lấy sách | quên tới lấy sách | phiếu của em bị hủy sao vậy | thư viện giữ sách cho em mấy ngày | để tuần sau em qua lấy được không | trễ hẹn nhận sách có bị phạt không | phiếu mượn khi nào hết hiệu lực | không kịp tới nhận sách | giữ sách cho em tới thứ sáu được không | phiếu tự hủy có mất tiền không | được giữ phiếu bao nhiêu ngày trước khi hủy | phiếu giữ được mấy ngày | phiếu hết hạn rồi đăng ký lại được không | sách đặt trước giữ được bao lâu | giữ sách đặt trước được mấy ngày | đặt trước rồi thư viện giữ bao lâu | đăng ký trên web xong giữ sách được mấy ngày | sách đã đăng ký được giữ tới khi nào
Hủy đăng ký mượn thế nào? | em không muốn mượn cuốn đó nữa | lỡ bấm nhầm đăng ký mượn | bỏ phiếu mượn đi được không | đổi ý không mượn nữa | hủy phiếu mượn | bấm nhầm nút mượn rồi sao hủy | xóa đăng ký mượn | hủy rồi đăng ký lại cuốn đó được không
Mượn tối đa mấy cuốn? | một lần mượn được bao nhiêu quyển | giới hạn số sách được mượn | mượn thêm cuốn nữa được không | em mượn mười cuốn một lúc được không | được mượn nhiều nhất bao nhiêu cuốn | mượn cùng lúc mấy cuốn | em đang mượn hai cuốn thì mượn thêm được mấy cuốn | một tháng được mượn mấy lần | em đang mượn 5 cuốn muốn mượn thêm thì sao | mượn nhiều lần được không | đăng ký mượn 1 lúc 6 cuốn không được | một người giữ được bao nhiêu sách | mỗi sinh viên cầm được mấy cuốn | đang mượn 5 cuốn có đặt trước thêm được không | mượn đủ 5 cuốn rồi có đăng ký thêm được không
Mượn sách cho cả nhóm được không? | nhóm em năm người muốn mượn chung | mượn sách cho cả lớp | mượn nhiều bản để cả nhóm học | cả nhóm mượn chung một thẻ được không | lớp trưởng mượn sách cho lớp được không | mượn một cuốn nhiều bản được không
Đọc sách tại chỗ được mấy cuốn? | ngồi đọc tại thư viện lấy được mấy quyển | đọc tại chỗ có giới hạn số sách không
Mượn sách được bao lâu? | được giữ sách mấy ngày | thời hạn mượn là bao nhiêu | hạn trả tính từ ngày nào | mượn được mấy tuần | bao lâu thì phải trả sách | mượn sách trong bao nhiêu ngày | sách em mượn hôm bữa thì bao giờ phải trả | mượn hôm nay thì ngày nào trả | bao giờ em phải trả sách
Mượn sách cả học kỳ được không? | mượn cả học kỳ được không | mượn giáo trình tới hết kỳ | mượn sách mấy tháng được không | mượn dài hạn được không
Mượn sách về nhà được không? | có được đem sách về phòng trọ không | có cho mang sách về không | sách có cho mượn về không
Gia hạn sách thế nào? | muốn giữ sách thêm vài ngày | đọc chưa xong muốn mượn tiếp | xin thêm thời gian trả sách | kéo dài hạn trả | gia hạn ở đâu | gia hạn online được không | em chưa đọc xong mà tới hạn rồi | còn mấy ngày nữa tới hạn mà em chưa đọc xong | cho em mượn thêm mấy bữa nữa | dời ngày trả sách được không | bận thi chưa trả kịp có xin thêm ngày được không | mượn 2 tuần rồi có được giữ thêm không | hết hạn mà chưa đọc xong thì sao | muốn mượn tiếp cuốn đang mượn | sách em mượn giờ muốn giữ thêm mấy bữa nữa | muốn giữ thêm mấy bữa
Gia hạn được mấy lần? | gia hạn rồi có gia hạn nữa được không | gia hạn thêm được mấy ngày | gia hạn lần hai được không | mỗi lần gia hạn bao nhiêu ngày
Sách quá hạn có gia hạn được không? | trễ hạn rồi còn gia hạn được không | hết hạn hôm qua giờ gia hạn kịp không | lố ngày trả rồi còn xin thêm được không
Trả sách ở đâu? | cách trả sách | mang sách tới trả thì làm gì | trả sách như thế nào | trả sách cho ai | đem sách tới quầy nào để trả | thủ tục trả sách | trả sách kiểu gì
Trả sách có cần mang thẻ không? | trả sách có cần thẻ không | không có thẻ có trả sách được không | trả sách cần mang theo gì
Trả sách sớm được không? | trả sách trước hạn được không | chưa tới hạn trả luôn được không | trả sớm có sao không
Trả sách ở cơ sở khác được không? | mượn bên này trả bên kia được không | mượn ở Bình Thạnh trả ở Thủ Đức được không | mượn cơ sở 1 trả cơ sở 2 được không | trả sách khác chi nhánh được không
Nhờ bạn trả sách hộ được không? | em về quê nhờ bạn đem trả giúp | người khác trả thay được không | nhờ người khác mang sách đi trả | ba mẹ em trả sách giùm được không
Trả sách qua bưu điện được không? | gửi trả sách bằng đường bưu điện | ship sách lên trả được không | em ở quê gửi sách về trả được không
Trả sách trễ thì sao? | em quên trả sách | trễ mấy tiếng có bị tính không | lố hạn một ngày có sao không | sách quá hạn giờ làm sao | trả muộn bị gì | trả sách muộn có bị phạt không | em trả trễ có sao không | quá hạn trả sách rồi | trễ hạn trả sách mấy ngày rồi giờ tính sao | mượn sách mà quên trả hai tuần rồi
Phí trễ hạn là bao nhiêu? | mức phạt mỗi ngày | tiền phạt tính thế nào | một ngày trễ đóng bao nhiêu tiền | trả trễ bị phạt bao nhiêu | phạt mấy đồng một ngày | quá hạn mất bao nhiêu tiền | phạt tính cả thứ bảy chủ nhật luôn hả
Tôi đang nợ bao nhiêu phí? | em có bị phạt tiền không | xem tiền phạt của em | em còn thiếu thư viện bao nhiêu | sao em bị trừ tiền | em nợ thư viện bao nhiêu tiền | kiểm tra tiền phạt | em có đang nợ gì không
Đóng phí trễ hạn ở đâu? | nộp phạt chỗ nào | trả tiền phạt cho ai | có đóng bằng tiền mặt được không | đóng tiền phạt kiểu gì | muốn đóng phạt thì làm sao | nộp tiền phạt | nộp tiền mặt tại quầy được không
Đóng phí trễ hạn online được không? | thanh toán phí bằng vnpay | chuyển khoản tiền phạt được không | quét mã trả tiền phạt | đóng phạt qua momo được không | thanh toán bằng thẻ ngân hàng được không | trả phí qua mạng | nộp phạt bằng vnpay sao | trả phí bằng chuyển khoản được không | quét mã đóng phạt được không | dùng app ngân hàng đóng phí thư viện được không
Nợ phí thì có được mượn sách không? | còn nợ tiền có mượn thêm được không | đóng phạt xong có mượn lại được liền không | đang quá hạn một cuốn có mượn cuốn khác được không | đóng phạt xong bao lâu mượn lại được | chưa đóng phạt có mượn được không | không đóng phạt thì có bị cấm thi không
Thấy phí phạt chưa đúng thì khiếu nại ở đâu? | bị tính phí oan | em trả đúng hạn mà vẫn bị phạt | xin miễn tiền phạt | sao phạt em nhiều vậy | phí phạt tính sai rồi | em không trễ mà bị tính tiền | bị bệnh nên trả trễ có được miễn phạt không | hệ thống báo em nợ phí dù đã đóng | đóng phí rồi mà web vẫn báo nợ
Trả sách rồi sao web vẫn báo nợ? | trả rồi mà web vẫn báo nợ | em trả sách rồi mà vẫn hiện đang mượn | trả rồi mà chưa cập nhật | em đóng phạt rồi mà vẫn không mượn được | đóng phí xong web vẫn ghi nợ
Tôi đang mượn những sách nào? | xem sách em đang giữ | em mượn rồi mà web không hiện | hạn trả sách của em là ngày nào | kiểm tra phiếu mượn của em | khi nào em phải trả sách | em đang giữ mấy cuốn | lịch sử mượn của em | coi lại sách đã mượn | em mượn cuốn gì quên rồi | bao giờ em tới hạn trả | bot có biết em đang mượn gì không | cái phiếu của em | phiếu của em đâu rồi | quên ngày trả sách | em mượn mà quên ngày trả rồi | không nhớ hạn trả là hôm nào
Sao em không mượn được sách? | nút đăng ký mượn bị mờ | bấm mượn không được | web báo không cho mượn | tại sao em không đăng ký mượn được | không bấm được nút mượn | sao không cho em mượn | em bấm đăng ký mượn mà nút bị mờ | nút đăng ký mượn không hiện ra
Làm mất sách thư viện thì phải làm sao? | mất sách đền bao nhiêu | sách mượn bị thất lạc | để quên sách trên xe rồi mất luôn | em lỡ làm mất cuốn sách rồi | mất sách thì đền sao | sách mượn bị trộm mất | tìm không ra cuốn sách đã mượn | mua cuốn khác đền được không | sách đền photo được không | em mất sách rồi mà không tìm được cuốn y chang để đền | đền sách cũ được không | mất sách mua cuốn khác đền được không | giá đền sách tính theo giá bìa hả | tìm lại được sách đã báo mất | đền sách bao nhiêu tiền | mua sách mới đền thay tiền được không | sách kèm đĩa mà em làm mất đĩa
Làm hỏng sách thì đền thế nào? | sách bị rách | làm đổ cà phê lên sách | sách ướt mưa | chó cắn nát sách | em làm rách một trang | sách bung gáy | sách bị dính nước | làm bẩn sách có sao không | sách mượn về bị hư sẵn | mất trang trong sách thì đền bao nhiêu | sách bị rơi mất mấy trang | bìa sách bị bung ra | mượn sách xong làm mất bìa thì sao | sách bị mất bìa
Viết hoặc vẽ vào sách thư viện thì bị xử lý thế nào? | tô bút dạ vào sách | gạch chân trong sách mượn được không | lỡ ghi chú vào sách | em highlight vào sách được không | viết bút chì vào sách được không | sách thư viện em lỡ viết tên vào | em lỡ ghi chú vào sách | gạch chân bút chì vào sách có sao không
Mất thẻ thư viện thì làm sao? | thẻ bị gãy | thẻ hỏng quét không được | đổi thẻ mới | làm lại thẻ | xin cấp lại thẻ | rớt mất thẻ sinh viên rồi | thẻ bị mờ mã vạch | mất thẻ có mượn sách được không | thẻ sinh viên của em rớt mất rồi | rơi thẻ sinh viên giờ vào thư viện sao | thẻ sinh viên bị mờ mã vạch thì sao | em làm lại thẻ mới thì sách mượn bằng thẻ cũ có sao không | thẻ bị gãy đổi ở đâu | em mất thẻ mà đang giữ sách của thư viện | mất thẻ mà còn sách chưa trả
Làm thẻ thư viện thế nào? | đăng ký thẻ bạn đọc | thẻ thư viện làm ở đâu | làm thẻ có mất tiền không | sinh viên liên thông làm thẻ thế nào | muốn có thẻ thư viện thì làm gì | cấp thẻ thư viện mất bao lâu | sinh viên liên thông có thẻ không
Chưa có thẻ sinh viên có mượn sách được không? | tân sinh viên chưa nhận thẻ | thẻ chưa làm xong có vào được không | em mới nhập học chưa có thẻ | chưa kịp làm thẻ mà cần mượn gấp
Thẻ thư viện hết hạn thì sao? | thẻ dùng được đến bao giờ | gia hạn thẻ | thẻ của em hết hiệu lực | thẻ sinh viên hết hạn có dùng được không
Quên mang thẻ thì có mượn sách được không? | để quên thẻ ở nhà | không đem thẻ có vào được không | hôm nay em không mang thẻ | không có thẻ có vào thư viện được không
Dùng VNeID thay thẻ để vào thư viện UTH được không? | vneid thay thẻ thư viện được không | quên thẻ thì đưa vneid được không
Dùng thẻ sinh viên điện tử trên app UTH thay thẻ cứng được không? | thẻ điện tử trên điện thoại dùng được không | mở thẻ trong app uth cho thủ thư xem được không
Dùng căn cước hay ảnh chụp thẻ để mượn sách được không? | đưa căn cước thay thẻ được không | dùng ảnh chụp thẻ được không | cầm căn cước đi mượn sách được không
Vào thư viện UTH cần thẻ gì? | vô thư viện có cần quẹt thẻ không | giảng viên vào thư viện bằng gì | vào cửa cần xuất trình gì | vào thư viện cần mang theo gì | vào đọc sách có cần đăng ký không
Có được dùng thẻ của bạn để mượn sách không? | cho bạn mượn thẻ của em | lấy thẻ người khác đi mượn sách | mượn thẻ của bạn cùng phòng được không | mượn giùm bạn bằng thẻ của em được không | mượn sách rồi cho bạn khác mượn lại | cho người khác mượn lại sách thư viện được không | đưa sách đang mượn cho bạn đọc có sao không
Sang tên phiếu mượn được không? | đưa cuốn đang mượn cho bạn em đọc | bạn em muốn mượn tiếp cuốn em đang giữ
Khi nào thẻ thư viện bị khóa? | thẻ của em bị khóa | mở khóa thẻ | vi phạm nội quy bị gì | sao thẻ em bị khóa
Người ngoài trường có dùng dịch vụ của thư viện được không? | dẫn bạn trường khác vào học chung | phụ huynh vào tham quan được không | sinh viên trường khác vào đọc sách | người ngoài vào được không | cho người yêu vào chung được không | em không học uth có vào được không | bạn em học trường khác có mượn được không | dắt em nhỏ vào thư viện được không | sinh viên trường khác muốn mượn sách uth | bạn em trường khác vào học được không | sinh viên trường khác có vô thư viện được không | em học cấp 3 vào thư viện được không | dẫn em trai vô thư viện được không | mang trẻ em vào thư viện được không | mượn sách cho em trai học cấp 3 được không | học viên lớp ngắn hạn có vào được không | em học khóa ngắn hạn
Cựu sinh viên có vào thư viện được không? | em tốt nghiệp rồi còn mượn được không | ra trường rồi có dùng thư viện được không | em đã tốt nghiệp rồi còn vào được không | sinh viên cũ có được vào không
Sinh viên có được mượn sách không? | sinh viên năm nhất mượn được chưa | học viên cao học có được mượn sách không | giảng viên mượn thế nào | em học hệ vừa học vừa làm có mượn được không | ai được mượn sách ở thư viện | sinh viên từ xa có mượn được không
Thư viện có wifi không? | mật khẩu wifi thư viện | mạng trong thư viện | bắt wifi thế nào | pass wifi là gì | vô mạng trường sao
Wifi thư viện yếu quá | wifi yếu quá | mạng thư viện chậm quá | wifi không kết nối được | wifi bắt không được
Thư viện có máy in, photocopy không? | in tài liệu ở đâu | photo một chương sách | in một trang bao nhiêu tiền | có chỗ in bài không | photo sách ở đâu | muốn in slide thì tới đâu | scan ở thư viện được không | in luận văn ở đâu | in khóa luận ở thư viện được không
Có được chụp ảnh tài liệu không? | lấy điện thoại chụp trang sách được không | chụp lại vài trang luận văn được không | scan nguyên cuốn được không | muốn photo luận văn thì sao | photo một chương sách được không | scan sách được không
Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không? | có chỗ sạc laptop không | phòng tự học có mát không | tìm chỗ yên tĩnh ôn thi | có ổ điện không | chỗ nào ngồi học yên tĩnh | tới thư viện chỉ để ngồi học được không | phòng đọc có máy lạnh không
Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào? | dùng máy tính của thư viện | phòng máy tính ở đâu | máy tính thư viện có cài phần mềm gì | máy ở đó có autocad không | có máy tính cho sinh viên dùng không | em không có laptop thì dùng máy ở đâu | có máy để làm bài không
Máy tính thư viện bị hỏng thì báo ai? | máy bị treo | bàn phím hư | máy số 5 không lên | máy trong thư viện không vô mạng được | chuột bị liệt | chuột máy tính thư viện bị liệt
Thư viện có nhà vệ sinh không? | toilet ở đâu | chỗ rửa tay | nhà vệ sinh gần nhất
Thư viện có căng tin không? | mua nước ở đâu | gần đó có gì ăn không | căn tin ở đâu | có gì ăn ở thư viện không | thư viện có bán đồ ăn không | thư viện có bán nước không
Thư viện có tủ gửi đồ không? | để ba lô ở đâu | cất đồ cá nhân chỗ nào | có tủ khóa không | mang cặp vào được không | gửi balo ở đâu | để cặp ở đâu khi vào phòng đọc | để cặp ở đâu | vào phòng đọc có được mang túi xách không | mang ba lô vô phòng đọc được không
Thư viện có camera không? | phòng đọc có bảo vệ không | để đồ lại có bị mất không
Mang đồ ăn vào thư viện được không? | ăn bánh trong phòng đọc | mang trà sữa vào được không | uống cà phê trong thư viện được không | đem cơm vào ăn được không | uống nước trong phòng đọc có sao không | mang nước vào được không
Có được mang laptop vào phòng đọc không? | đem máy tính bảng vào học | xài laptop trong phòng đọc | mang sách riêng vào học được không | đem tài liệu của mình vào được không
Nội quy thư viện là gì? | những điều không được làm trong thư viện | quy định của thư viện | vào thư viện cần lưu ý gì | thư viện cấm những gì
Có được nói chuyện, gọi điện thoại trong phòng đọc không? | có được thảo luận trong phòng đọc không | nghe điện thoại trong thư viện | nói chuyện điện thoại được không | học nhóm nói chuyện nhỏ được không | nghe nhạc bằng tai nghe được không | đeo tai nghe trong phòng đọc | học online bật mic trong thư viện được không
Phòng đọc ồn quá | có người nói chuyện to trong phòng đọc | phòng đọc nóng quá | ngồi học mà ồn không chịu được | thư viện ồn quá báo ai | mấy bạn bên cạnh nói chuyện to quá
Sinh viên đến thư viện có cần mặc đồng phục không? | mặc quần đùi vào được không | mang dép lê vào thư viện | mặc áo thun được không | vào thư viện mặc gì
Có thể đặt phòng học nhóm trong thư viện qua chatbot không? | phòng thảo luận nhóm | chỗ làm việc nhóm | đặt phòng họp | nhóm em cần chỗ ngồi thảo luận | mượn phòng học nhóm | có phòng họp nhóm không | có chỗ nào để nói chuyện nhóm không | thuyết trình nhóm thử ở đâu | có chỗ nào ngồi làm nhóm nói chuyện được không | nhóm em cần chỗ bàn bài | chỗ nào cho học nhóm | em muốn họp nhóm 6 người | nhóm em cần phòng để họp
Phòng đọc có bao nhiêu chỗ ngồi? | phòng đọc rộng không | sức chứa phòng đọc | chỗ ngồi tự học
Thư viện còn chỗ ngồi trống không? | thư viện có đông không | còn chỗ trống không | giờ này có đông người không | mùa thi có hết chỗ không | đặt chỗ ngồi trước được không
Để quên đồ trong thư viện thì tìm ở đâu? | mất điện thoại trong phòng đọc | nhặt được ví ai làm rơi | em bỏ quên bình nước | mất tai nghe ở thư viện | để quên sạc laptop hôm qua | có ai nhặt được chìa khóa không
Người khuyết tật vào thư viện có được hỗ trợ không? | em đi xe lăn vào được không | có thang máy cho người khuyết tật không
Cách tìm sách thế nào? | tìm sách trên web này ra sao | tra cứu tài liệu | làm sao biết thư viện có cuốn đó | hướng dẫn tìm sách | tìm sách theo tác giả thế nào | tìm sách theo nhà xuất bản được không | tìm tài liệu theo năm | lọc sách theo năm xuất bản kiểu gì
Không tìm thấy sách cần thì làm sao? | tìm hoài không ra | thư viện không có cuốn em cần | gõ tên sách mà không thấy | tìm không có sách | tìm cuốn sách theo tên mà không ra | sách em cần không có trên web
Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu? | kiểm tra sách còn hay hết | làm sao biết sách còn trên kệ | sách nào còn sẵn để mượn | sách có mấy bản thì xem ở đâu
Ký hiệu xếp giá là gì? | dãy số trên gáy sách là gì | mã trên gáy sách nghĩa là gì | sách trong thư viện sắp xếp thế nào | sách xếp theo thứ tự gì | số 658 trên gáy sách là gì | dãy số dán trên gáy sách
Tìm sách trên kệ thế nào? | sách nằm ở kệ nào | tới thư viện tìm sách ở đâu | tìm hoài không thấy sách trên kệ | web báo còn mà ra kệ không thấy | kệ sách kinh tế ở đâu | sách ngành em nằm kệ nào | vô kho tìm sách kiểu gì
Sách hết bản thì làm sao? | sách có người mượn hết rồi | sách em cần bị mượn hết | cuốn em cần đang có người giữ | sách ghi 0 bản rỗi nghĩa là sao | 0 bản rỗi là gì | web ghi hết bản giấy
Đặt trước sách đã hết bản được không? | đặt trước sách đang được mượn | chờ tới lượt mượn | giữ chỗ cuốn đang có người mượn | có danh sách chờ không
Khi nào sách có lại? | bao giờ có sách lại | chừng nào người ta trả | báo em khi có sách
Có được tự vào kho sách để tìm sách không? | tự lấy sách trên kệ | vào kho lựa sách | em tự lấy sách hay nhờ thủ thư | em ghi lại mã rồi giờ xuống kho lấy hả | tự lên kệ lấy sách hay nhờ thủ thư lấy
Sách nào được mượn nhiều nhất? | sách nhiều người đọc | sách hot nhất thư viện | sách nào hay nhất | top sách đáng đọc | sách bán chạy nhất thư viện | top sách nhiều người đọc
Sách mới nhất trong thư viện | thư viện mới nhập sách gì | sách mới về | có sách gì mới không | bao lâu thì có sách mới | khi nào thư viện nhập sách mới
Bạn đọc luận văn, khóa luận ở đâu? | luận văn khóa trước xem ở đâu | xem đồ án tốt nghiệp của anh chị | tìm khóa luận mẫu | xem báo cáo tốt nghiệp các khóa trước | có luận văn mẫu không | đồ án của khóa trước nộp ở đâu xem | coi đồ án mấy anh chị khóa trước | file word luận văn mẫu | báo cáo thực tập của khóa trước
Tài liệu nào của thư viện chỉ được đọc tại chỗ? | sách nào chỉ đọc tại chỗ | tài liệu nào không cho mượn về | loại nào không được mang về | sách đọc tại chỗ có cần đăng ký không | báo tạp chí đọc ở đâu | tạp chí giấy đọc ở đâu | đọc luận văn phải xin phép ai | tài liệu nào không được mang về | loại nào không cho mượn về
Luận văn có mượn về nhà được không? | luận văn có mượn về được không | mượn khóa luận về được không | tạp chí có cho mượn không
Tìm tài liệu số và tải ebook thế nào? | xem ebook ở đâu | ebook miễn phí | tìm sách điện tử | có ebook không | bài giảng của thầy cô có trên thư viện số không | slide bài giảng có trên thư viện số không
Đọc sách online ở đâu? | tải sách pdf | đọc sách online | có bản mềm không | tải file sách về máy | xin file pdf | có đọc được trên điện thoại không | sách điện tử đọc trên điện thoại được không | đọc tài liệu số bằng điện thoại được không
Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn? | không mở được file luận văn | tải về không được | sao chỉ thấy tóm tắt | tài liệu bị khóa không xem được | bấm đọc trực tuyến mà không ra | link tài liệu bị lỗi | tải luận văn về bị lỗi | muốn đọc full luận văn thạc sĩ | không mở được file trên thư viện số | sao em chỉ xem được mấy trang đầu | tài liệu chỉ cho xem trước vài trang
Đăng ký tài khoản thư viện số UTH thế nào? | đăng nhập thư viện số bằng gì | tạo tài khoản dspace | đăng nhập thư viện số bằng tài khoản nào
Tra cứu thư viện số UTH ở đâu? | thư viện số không vào được | thư viện điện tử ở đâu | cách vào thư viện điện tử | link thư viện số | trang thư viện số của trường
DSpace là gì? | thư viện số là gì | trang dspace
OPAC là gì? | trang opac dùng để làm gì | opac khác gì web này | opac là cái gì vậy
Quên mật khẩu OPAC thì làm sao? | không đăng nhập được opac | mật khẩu mặc định của opac | đăng nhập opac bằng gì | xin tài khoản opac ở đâu
Quên mật khẩu tài khoản web thì làm sao? | không nhớ mật khẩu | đăng nhập báo sai mật khẩu | lấy lại mật khẩu | em nhập sai mật khẩu nhiều lần | quên pass rồi
Không đăng nhập được thì làm sao? | không đăng nhập được | đăng nhập hoài không được | tài khoản web của em không vào được | web không cho em đăng nhập | tài khoản thư viện số bị khóa | quên mật khẩu mà không vào được email | em gõ đúng mật khẩu mà nó cứ báo sai
Không nhận được email đặt lại mật khẩu | không thấy mail đặt lại mật khẩu | chờ mã mà không thấy gửi | không nhận được mã xác nhận | mã xác nhận gửi về mail mà không thấy | chờ hoài không thấy mã gửi về
Đổi mật khẩu thế nào? | đổi pass ở đâu | muốn thay mật khẩu
Đăng ký tài khoản thế nào? | tạo tài khoản trên web | chưa có tài khoản | lập tài khoản mới | đăng ký thành viên | tạo tài khoản mất tiền không | xin tài khoản ở đâu | sao phải tạo tài khoản mới dùng được | đăng ký web xong có dùng được liền không
Đổi thông tin tài khoản ở đâu? | đổi email tài khoản | sai tên trong tài khoản | cập nhật số điện thoại | đổi tên hiển thị trong tài khoản
Muốn xóa tài khoản thì làm sao? | không dùng nữa muốn xóa tài khoản | bỏ tài khoản web | hủy tài khoản
Thông tin cá nhân của tôi có an toàn không? | dữ liệu của em ai xem được | web có lưu thông tin của em không | sợ lộ thông tin | có ai đọc được đoạn chat của em không | web này có an toàn không
Thư viện có những cơ sở dữ liệu điện tử nào? | thư viện có cơ sở dữ liệu nào không | thư viện có những cơ sở dữ liệu nào | cơ sở dữ liệu khoa học của trường | trường có mua tài khoản tạp chí nào không | nguồn tài liệu điện tử của trường | có dùng được ieee không | trường có mua sciencedirect không | có springer không
Dùng ProQuest thế nào? | proquest dùng thế nào | tài khoản proquest | vào proquest bằng gì
Có nguồn sách và tạp chí mở ngoại văn nào do thư viện giới thiệu? | bài báo quốc tế đọc ở đâu | tạp chí nước ngoài miễn phí | sách tiếng anh miễn phí trên mạng | tìm bài báo tiếng anh ở đâu | tìm paper ở đâu
Tìm bài báo khoa học tiếng Việt ở đâu? | tìm bài báo trong nước | tạp chí khoa học của trường | bài báo khoa học tìm ở đâu
Ở nhà truy cập cơ sở dữ liệu của thư viện được không? | ở nhà có vào proquest được không | dùng ngoài mạng trường | truy cập từ xa được không | có cần vpn không
Trích dẫn tài liệu theo APA thế nào? | ghi tài liệu tham khảo sao cho đúng | cách ghi nguồn sách trong luận văn | xuất trích dẫn bibtex | copy trích dẫn ieee | trích nguồn kiểu gì | viết tài liệu tham khảo thế nào | lấy trích dẫn của cuốn sách ở đâu
Kiểm tra đạo văn ở đâu? | check turnitin | phần trăm trùng lặp cho phép | quét đạo văn luận văn | kiểm tra trùng lặp đồ án
Nộp khóa luận cho thư viện thế nào? | nộp lưu chiểu luận văn | nộp luận văn bản cứng bản mềm | thủ tục nộp đồ án tốt nghiệp | nộp đồ án cho thư viện | em muốn đăng luận văn lên thư viện số | gửi khóa luận lên thư viện ở đâu
Tải mẫu bìa báo cáo thực tập tốt nghiệp ở đâu? | mẫu báo cáo thực tập | mẫu bìa khóa luận | file word mẫu báo cáo | cho xin mẫu bìa đồ án
Mua giáo trình của trường ở đâu? | thư viện có bán sách không | chỗ bán giáo trình | mua sách ở đâu
Tặng sách cho thư viện thế nào? | em có sách cũ muốn cho thư viện | quyên góp sách | bán lại sách cũ cho thư viện | thư viện có nhận sách cũ quyên góp không | tặng sách cũ cho thư viện có nhận không | góp sách giáo trình cũ cho mấy em khóa sau
Đề nghị thư viện mua sách thế nào? | xin thư viện bổ sung sách | thư viện mua thêm cuốn này đi | đề xuất mua sách mới | giáo viên muốn thư viện nhập sách | đề xuất sách mới bao lâu có | em muốn đặt mua sách qua thư viện | bao lâu thì sách bổ sung về
UTH có thông tin về dịch vụ mượn liên thư viện với Đại học Bách khoa không? | mượn sách của trường khác | mượn sách bên bách khoa | mượn sách thư viện đại học quốc gia
Góp ý cho thư viện ở đâu? | em muốn góp ý | phản ánh thái độ nhân viên | gửi ý kiến cho thư viện | khiếu nại dịch vụ | góp ý | chị thủ thư khó chịu quá | em muốn góp ý về thái độ phục vụ | khiếu nại nhân viên thư viện | góp ý về website thì gửi đâu | báo lỗi chatbot trả lời sai
Tôi muốn gặp thủ thư | nói chuyện với người thật | gặp nhân viên thư viện | cho em gặp người hỗ trợ | có ai trực không | kết nối với thủ thư | chat với nhân viên | gặp trực tiếp ai để hỏi về sách | hỏi trực tiếp nhân viên được không | em cần hỏi gấp mà không ai bắt máy | gọi thư viện không ai nghe máy | hỏi thủ thư thế nào | hỏi lại thủ thư ở đâu | liên hệ thủ thư kiểu gì
Số điện thoại thư viện là gì? | gọi cho thư viện số mấy | hotline | liên lạc với thư viện | thư viện có zalo không | thư viện có facebook không | liên hệ ai để hỏi | gọi điện hỏi thư viện | số máy lẻ của thư viện | hotline thư viện | nhắn tin facebook cho thư viện ở đâu | xem số điện thoại từng cơ sở | số điện thoại cơ sở 2 | xin số đt thư viện cơ sở 2 | số đt của thư viện | số điện thoại cơ sở 3
Email thư viện là gì? | email của thư viện | gửi mail cho thư viện địa chỉ nào
Thư viện có lớp hướng dẫn khai thác cơ sở dữ liệu cho sinh viên mới không? | lớp tập huấn dùng thư viện | có ai hướng dẫn em dùng thư viện không | buổi hướng dẫn cho tân sinh viên | thư viện có dạy cách tìm tài liệu không | lớp tập huấn tra cứu | muốn đăng ký lớp hướng dẫn tìm tài liệu | có buổi nào dạy tra cứu không
Tân sinh viên cần làm gì khi đến thư viện? | lần đầu đến thư viện cần làm gì | em là sinh viên năm nhất chưa biết gì về thư viện | mới vào trường dùng thư viện sao | em mới vào trường thì dùng thư viện sao | em là k25 mới vào muốn dùng thư viện | lần đầu em tới thư viện
Thư viện có tuyển cộng tác viên không? | làm thêm ở thư viện | xin làm tình nguyện viên thư viện | thư viện có tuyển người không | muốn thực tập ở thư viện
Thư viện có bao nhiêu sách? | tổng số đầu sách | thư viện nhiều sách không | kho sách có bao nhiêu cuốn
Thư viện UTH thành lập năm nào? | lịch sử thư viện trường | thư viện có từ bao giờ
Có app điện thoại không? | tải ứng dụng thư viện | dùng trên điện thoại được không | opac có dùng trên điện thoại được không | web có dùng trên điện thoại được không | xem trên điện thoại được không | cài app ở đâu
Đổi giao diện tối ở đâu? | bật chế độ tối | màn hình sáng quá đổi sang nền đen | dark mode
Bạn làm được gì? | chatbot này giúp được gì | hướng dẫn em dùng chatbot | em cần giúp đỡ | hỏi gì được ở đây | bạn biết những gì | em cần gấp | giúp em với | dùng web này sao
Bạn là người hay máy? | ai đang trả lời em vậy | đang chat với người hay bot
Ai làm ra chatbot này? | web này ai làm | nhóm nào xây dựng trang này | ai quản lý trang web này | trang web này của ai
Lưu sách để xem sau thế nào? | làm sao lưu sách lại để xem sau | bấm lưu sách ở đâu | muốn đánh dấu cuốn này để coi sau | thêm sách vào tủ sách | lưu cuốn này vô danh sách yêu thích | tủ sách dùng để làm gì
Danh sách sách đã lưu ở đâu? | xem danh sách sách đã lưu ở đâu | sách em lưu nằm ở đâu | mở tủ sách của em | mấy cuốn em đã lưu | xem lại sách yêu thích | tủ sách của em ở chỗ nào
Đánh giá sách ở đâu? | có chấm sao cho sách được không | viết nhận xét về cuốn sách | xem review sách của người khác | bình luận sách chỗ nào
Có nhắc khi sách sắp đến hạn không? | có thông báo khi sắp tới hạn trả không | web có báo gần tới hạn trả không | sắp hết hạn có ai nhắc không | làm sao biết sắp tới ngày trả | thông báo sách quá hạn hiện ở đâu
Thư viện có gửi email nhắc trả sách không? | em muốn nhận email nhắc trả sách | tắt email nhắc hạn được không | nhắc trả sách qua zalo được không | có nhắn tin sms nhắc hạn trả không | bật thông báo hạn trả qua mail | bản tin sách mới là gì
Phiếu mượn có những trạng thái nào? | làm sao biết phiếu của em được duyệt chưa | phiếu của em ghi chờ nhận là sao | phiếu ghi đã đăng ký nghĩa là gì | đăng ký xong có phải chờ duyệt không | bao lâu thì phiếu được duyệt | thư viện xác nhận phiếu mượn chưa | trạng thái phiếu mượn là gì | đăng ký mượn sách xong có ai gọi không | đăng ký mượn xong có thông báo gì không | trạng thái chờ nhận là sao | đã đăng ký nghĩa là gì | sao phiếu ghi đã hủy
Đăng ký báo email đã tồn tại thì làm sao? | sao em đăng ký mà báo email đã tồn tại | email này đã được sử dụng | web nói không thể đăng ký email này | email của em có người đăng ký rồi
Mật khẩu phải bao nhiêu ký tự? | đặt mật khẩu mấy chữ | mật khẩu tối thiểu mấy ký tự | mật khẩu có cần chữ hoa không | sao web không nhận mật khẩu ngắn | yêu cầu đặt mật khẩu
Đổi mật khẩu xong có bị đăng xuất không? | đổi mật khẩu xong có bị thoát ra không | đổi mật khẩu thì máy khác còn đăng nhập không
Đăng ký tài khoản có cần email trường không? | đăng ký tài khoản bằng email cá nhân được không | dùng gmail đăng ký được không | có cần mail sinh viên để tạo tài khoản không | em chưa có email trường thì đăng ký sao | em chưa có mã sinh viên thì đăng ký tài khoản được không
Dữ liệu sách trên web cập nhật khi nào? | danh mục sách bao lâu cập nhật một lần | sách mới bao giờ lên web | web lấy dữ liệu sách từ đâu | opac có mà web này chưa có | opac báo không tìm thấy mà web này lại có
Bạn trả lời có chính xác không? | bot lấy thông tin ở đâu ra | câu trả lời có đáng tin không | bot có trả lời sai không | nguồn thông tin của chatbot | sao em tin được bạn | em hỏi câu trước bot trả lời sai rồi | câu trả lời lúc nãy sai rồi
Chatbot đăng ký mượn giúp được không? | chatbot có đăng ký mượn giùm em được không | bot mượn sách hộ em được không | nhắn tin để mượn sách được không | đăng ký mượn ngay trong khung chat được không
Sách bị rách từ trước khi mượn thì sao? | cuốn em mượn bị rách từ trước giờ trả có bị bắt đền không | nhận sách thấy thiếu trang | sách cũ sẵn rồi có tính lỗi em không | lúc lấy sách đã bị hư | sách bẩn từ trước chứ không phải em làm | sách hư do cũ quá em có bị phạt không
Tìm sách theo mã ISBN được không? | tra sách bằng isbn | có mã isbn thì tìm ở đâu
Dùng máy tính thư viện có mất tiền không? | máy tính ở thư viện dùng miễn phí hả | dùng máy tính được bao lâu một lần | máy tính thư viện tính tiền theo giờ không | được dùng máy tính mấy tiếng
Vào thư viện ngồi học có cần mượn sách không? | ngồi học ở thư viện có cần mượn sách không | em chỉ vào ngồi học thôi được không | không mượn sách có vào thư viện được không | mang sách của mình vào học được không
Hủy một cuốn trong các phiếu đã đăng ký được không? | em đăng ký mượn 2 cuốn mà chỉ muốn lấy 1 | bỏ bớt một cuốn đã đăng ký | đăng ký ba cuốn giờ lấy hai thôi | em đăng ký dư một cuốn
Đổi sách đang mượn sang cuốn khác được không? | mượn nhầm cuốn muốn đổi | đổi sách đã mượn lấy cuốn khác | lấy nhầm sách giờ đổi được không
Xem thông báo của thư viện ở đâu? | tin tức thư viện xem ở đâu | thông báo mới của thư viện | trang tin của thư viện
Phí trễ hạn có mức tối đa không? | phí phạt có tối đa không hay cứ cộng hoài | trễ lâu quá phạt có bị giới hạn không | phạt tối đa bao nhiêu tiền | phí phạt cao nhất là bao nhiêu
CD-ROM có mượn về nhà được không? | đĩa cd có mượn được không | mượn đĩa kèm sách được không
Khi nhận sách cần kiểm tra gì? | lúc lấy sách nên xem gì | nhận sách xong phải coi lại gì không
Muốn mượn sách ở cơ sở khác thì làm sao? | em ở cơ sở 2 thì mượn sách ở cơ sở 1 được không | sách ở cơ sở khác có chuyển về được không | mượn sách bên cơ sở kia được không | sách ở cơ sở 2 mà em học cơ sở 1 | sách ở vũng tàu có mượn được không | sách ở cơ sở 3 em học cơ sở 1 mượn được không
Sách nằm ở cơ sở nào? | sách này nằm ở cơ sở nào làm sao biết | cuốn này để ở cơ sở mấy | xem sách ở cơ sở nào
Bảo lưu hoặc nghỉ học thì sách đang mượn thế nào? | bảo lưu thì sách đang mượn tính sao | em nghỉ học thì trả sách sao | thôi học có phải trả sách không
Xác nhận không nợ sách thư viện ở đâu? | xác nhận không nợ sách để làm thủ tục tốt nghiệp | giấy xác nhận không nợ thư viện lấy ở đâu | ra trường cần thư viện xác nhận gì | sinh viên năm cuối trước khi ra trường cần trả sách gì không
Đặt cọc khi mượn sách là gì? | mượn sách có phải đặt cọc không | học viên cao học mượn về có phải đặt cọc không | tiền cọc mượn sách bao nhiêu
Nhờ bạn nhận sách hộ được không? | nhờ bạn lấy sách hộ được không | người khác lấy sách giùm em được không | nhờ người nhà tới nhận sách
Có cần in phiếu mượn không? | có cần in phiếu mượn ra không | đến quầy đọc mã phiếu là được hả | mã phiếu để làm gì | chỉ cần nhớ mã phiếu thôi hả
Xem lịch sử mượn sách ở đâu? | muốn xem lại những cuốn em từng mượn | mấy cuốn em trả rồi xem ở đâu | lịch sử mượn trả của em
Xóa lịch sử chat ở đâu? | xóa mấy câu em hỏi rồi | xóa cuộc trò chuyện | dữ liệu chat của em có bị lưu không | chat này có lưu lại không
Tài liệu số có tải về được không? | tài liệu số tải về được không hay chỉ đọc online | tải pdf về máy được không | luận văn của khóa trước có file mềm không | tải luận văn có mất tiền không | ebook tải về đọc trên kindle được không
Đọc ebook có cần đăng nhập không? | không cần đăng nhập có đọc ebook được không | đọc ebook mà không cần tài khoản được không | ebook thì có phải đăng nhập không | ebook của trường đăng nhập sao | đọc ebook đăng nhập bằng tài khoản nào | không đăng nhập có đọc sách điện tử được không | xem sách điện tử có cần tài khoản không | có đọc ebook mà khỏi tạo tài khoản được không
Website có tiếng Anh không? | web có bản tiếng anh không | đổi ngôn ngữ ở đâu
Từ điển có mượn về nhà được không? | từ điển có cho mượn không
Mã đặt lại mật khẩu dùng được bao lâu? | mã đặt lại mật khẩu bao lâu hết hạn | mã xác nhận hết hiệu lực khi nào | mã quên mật khẩu mấy phút thì hết hạn
Nhập sai mật khẩu nhiều lần có bị khóa không? | nhập sai mật khẩu mấy lần thì bị chặn | gõ sai mật khẩu có bị khóa tài khoản không
Quên email đã đăng ký thì làm sao? | quên email đã đăng ký thì sao | em không nhớ email đăng nhập | không nhớ dùng mail nào để tạo tài khoản
Tài khoản web này khác gì tài khoản OPAC? | tài khoản web với opac có chung không | có mấy loại tài khoản | tài khoản này đăng nhập opac được không | có tài khoản opac rồi có cần tạo tài khoản mới không | em dùng tài khoản opac để đăng nhập đây được không
Gia hạn có mất phí không? | gia hạn có tốn tiền không | gia hạn sách miễn phí hả | gia hạn phải đóng bao nhiêu tiền
Không kịp trả sách đúng hạn thì làm sao? | em bị ốm không trả sách đúng hạn được | em đi thực tập xa chưa về trả sách được | đang ở quê không tới trả sách được | tới hạn mà em không đi trả được | bận quá chưa kịp trả sách | ngày mai tới hạn mà em bận | hết lượt gia hạn thì làm sao để giữ sách tiếp | lỡ quá ngày trả mà em đang ở quê | tới hạn mà em đang ở xa | em ở quê chưa lên trả sách được
Làm sao biết sách đã được ghi trả? | trả sách xong có giấy xác nhận không | làm sao biết sách đã được ghi nhận trả rồi | trả sách xong kiểm tra ở đâu | có biên nhận khi trả sách không
Tìm sách không dấu được không? | tìm sách không dấu có ra không | gõ sai chính tả có tìm được không | viết tắt bot có hiểu không | hỏi không dấu được không
Đọc thử sách trước khi mượn được không? | muốn coi thử sách trước rồi mới mượn | xem thử nội dung sách ở đâu | xem trước mục lục sách được không
Hỏi chatbot bằng giọng nói được không? | hỏi bot bằng giọng nói được không | nói chuyện bằng micro được không | nhập bằng giọng nói ở đâu
Gửi tệp cho chatbot đọc được không? | gửi file cho bot đọc được không | tải tài liệu của em lên được không | chatbot đọc file pdf được không | đọc tệp riêng là gì | gửi hình bìa sách cho bot được không
Chatbot tóm tắt sách được không? | bot tóm tắt sách giúp em được không | xem tóm tắt sách ở đâu | muốn biết sách nói về gì trước khi mượn
Gợi ý sách theo ngành học được không? | bot gợi ý sách theo ngành em được không | gợi ý sách cho em | giới thiệu vài cuốn hay hay | em không biết nên đọc sách gì | tư vấn giúp em chọn sách
Tài khoản bị người khác dùng thì làm sao? | em bị người khác dùng tài khoản | tài khoản em bị hack | có người đăng nhập tài khoản của em | em bị lộ mật khẩu
Website này có phải của trường không? | website này có phải của trường không | web này với web lic khác gì nhau | đây có phải trang chính thức không | web này có đáng tin không
'''

# Everyday remarks and tasks outside the library. A message closest to one of these gets no service answer.
OFF_TOPIC = '''
thời tiết hôm nay thế nào | hôm nay trời có mưa không | giá vàng hôm nay | giá xăng bao nhiêu | ai thắng bầu cử | bầu cử mỹ ai thắng | tổng thống mỹ là ai | kết quả bóng đá tối qua | đội nào vô địch | giải bài tập giúp em | giải phương trình bậc hai | tính tích phân giúp em
dịch câu này sang tiếng anh | dịch giúp em đoạn này | viết code giúp em | viết bài văn cho em | làm bài tập hộ em | kể chuyện cười | hát cho em nghe | người yêu giận em rồi | em thất tình | em buồn quá | làm sao để giảm cân | đau đầu uống thuốc gì | mua điện thoại nào tốt | mua laptop nào học thiết kế | quán ăn ngon gần đây | tối nay ăn gì
đặt vé xem phim | đặt vé máy bay | điểm chuẩn năm nay | lịch thi của em | lịch thi khi nào có | xem điểm thi ở đâu | học phí bao nhiêu | đóng học phí ở đâu | đăng ký môn học | thời khóa biểu tuần này | xin giấy xác nhận sinh viên | điểm rèn luyện xem ở đâu | ký túc xá còn chỗ không | học bổng xin ở đâu | xin nghỉ học thế nào | học lại môn đăng ký ở đâu
thủ đô của pháp là gì | ai phát minh ra bóng đèn | một cộng một bằng mấy | hạnh phúc là gì | số may mắn hôm nay | xem bói cho em | bạn có người yêu chưa | em yêu bạn | chơi game gì vui | tin tức hôm nay | cách nấu phở | sửa máy tính ở đâu | sửa xe ở đâu | thuê trọ gần trường | mấy giờ rồi | chúc ngủ ngon | đồ ngu | bot dở quá
'''


@lru_cache(maxsize=1)
def phrases():
    """(wording, the question it asks) for every line, and None for the ones no service answers."""
    found = []
    for line in _ASKED.strip().splitlines():
        question, *others = (part.strip() for part in line.split('|'))
        found += [(text, question) for text in (question, *others)]
    return (*found, *((text.strip(), None) for line in OFF_TOPIC.strip().splitlines() for text in line.split('|')))
