"""Questions readers ask often that no published library page answers word for word.

Each entry says what this website does, or says plainly that the rule is not confirmed and who to ask.
"""
import re

from .reader_help import CONTACT_LINES, Help

_CONTACT = ('LIC UTH — Liên hệ', 'https://lic.ut.edu.vn/lien-he/')
_LOAN_RULES = ('LIC UTH — Quy định mượn – trả tài liệu', 'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/')
_INTERLIBRARY = ('LIC UTH — Chính sách mượn liên thư viện', 'https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf')
_OPAC_MANUAL = ('LIC UTH — Hướng dẫn khai thác tài liệu trên OPAC', 'https://lic.ut.edu.vn/wp-content/uploads/2024/10/2024.10.16_HD-khai-thac-tai-lieu-tren-OPAC.pdf')
_PUBLISHING = ('LIC UTH — Xuất bản, phát hành tài liệu', 'https://lic.ut.edu.vn/dich-vu-thu-vien/xuat-ban-phat-hanh-tai-lieu/')
_DOWNLOADS = ('LIC UTH — Tài nguyên', 'https://lic.ut.edu.vn/tai-nguyen/')
_HISTORY = ('LIC UTH — Lịch sử hình thành', 'https://lic.ut.edu.vn/lich-su-hinh-thanh/')
_CAMPUSES = (('LIC UTH — Cơ sở 1', 'https://lic.ut.edu.vn/co-so-binh-thanh/'), ('LIC UTH — Cơ sở 2', 'https://lic.ut.edu.vn/co-so-tp-thu-duc/'),
             ('LIC UTH — Cơ sở 3', 'https://lic.ut.edu.vn/co-so-quan-12/'))
_GUIDE_2024 = ('LIC UTH — Hướng dẫn sử dụng thư viện và khai thác CSDL, 11/2024',
               'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf')
_OPAC_HOME = ('Mở OPAC thư viện', 'https://opacthuvien.ut.edu.vn/opac/')
_DIGITAL = ('Thư viện số UTH', 'https://thuvienso.ut.edu.vn/home')
_CARD_BANK = ('LIC UTH — Hỗ trợ kích hoạt thẻ', 'https://lic.ut.edu.vn/ho-tro-kich-hoat-the/')
_SUPPORT = ('Cổng hỗ trợ UTH', 'https://support.ut.edu.vn/')
_TRAINING = ('Phòng Đào tạo UTH', 'https://daotao.ut.edu.vn/')
_HOURS = ('hours_contact',)
_WHO = r'(?:toi|minh|em|e|ban|sinh vien|sv)'
_NO = r'(?:khong|ko|k|chua)'
_HOW = r'(?:sao|lam sao|lam gi|the nao|nhu the nao|kieu gi|phai lam sao|o dau|ra sao)'
_BORROW = 'Mượn sách trên website thế nào?'
_LOANS = 'Tôi đang mượn những sách nào?'
_STAFF = 'Tôi muốn gặp thủ thư'
_ASK = f'Bạn hỏi thư viện để chắc chắn:\n{CONTACT_LINES}'


def _entry(pattern, answer, suggestions, status='answered', topics=_HOURS, pages=(_CONTACT,)):
    return re.compile(pattern), Help(answer, status, pages, topics, suggestions)


_REPORT = f'Muốn góp ý thêm, bạn gửi qua:\n{CONTACT_LINES}'

# The first match decides. `^…$` patterns cover the whole question; the others look for words nothing else uses.
_ENTRIES = (
    # Facts from the library's own pages and its OPAC manual of 16/10/2024.
    _entry(
        rf'^(?:(?:{_WHO}|can|dung|phai|muon|co) )*(?:the|giay to)(?: (?:gi|nao|loai|loai nao))+(?: (?:de|khi|thi|duoc))* (?:muon|tra)(?: (?:tra|sach|tai lieu|va))*$',
        '**Bạn dùng thẻ thư viện, thẻ sinh viên hoặc thẻ học viên của chính mình.** Trang Quy định mượn – trả cũng chấp nhận CMND. '
        'Dùng thẻ của người khác để mượn sẽ bị khóa thẻ.\n\nSinh viên mặc đồng phục của trường khi đến thư viện.',
        ['Quên mang thẻ thì có mượn sách được không?', _BORROW], topics=(), pages=(_LOAN_RULES,)),
    _entry(
        r'^thu vien(?: (?:truong|uth|minh))*(?: (?:co|dang))? (?:hop tac|lien ket|ky ket)(?: \w+){0,3} (?:truong|thu vien|dai hoc)(?: (?:khac|nao|bach khoa))*(?: khong)?$',
        '**Có. Thư viện UTH hợp tác với Thư viện Trường Đại học Bách khoa, ĐHQG-HCM.** Hai bên triển khai dịch vụ mượn liên thư viện, áp dụng từ 01/07/2025.',
        ['Mượn liên thư viện giữa UTH và Đại học Bách khoa được thực hiện thế nào?'], topics=('interlibrary',), pages=(_INTERLIBRARY,)),
    _entry(
        rf'^(?:(?:{_WHO}|muon|cach) )*(?:tra cuu|tim|tim kiem)(?: (?:sach|tai lieu))*(?: (?:tren|o|bang|trong))* opac(?: (?:co|bang|theo))*(?: (?:nhung|may|cac))? cach(?: nao)?$',
        '**OPAC có ba cách tìm:**\n\n1. **Tìm toàn bộ:** chọn loại như sách truyền thống, tài liệu số, luận văn rồi nhập từ khóa.\n'
        '2. **Tìm theo trường:** nhan đề, tác giả, năm, nhà xuất bản hoặc từ khóa.\n'
        '3. **Tìm nâng cao:** kết hợp nhiều điều kiện bằng AND, OR, NOT.',
        ['Hướng dẫn tra cứu OPAC', 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'], topics=(), pages=(_OPAC_MANUAL,)),
    _entry(
        r'^(?:(?:ky hieu|ma|kho|chu|y nghia|cac|tren opac|trong opac) )*(?:ks[123][vn]|k[123]cd|nckh)(?: (?:la|nghia|co|gi|kho|nao|o|dau|tren|trong|opac))*$|^(?:(?:cac|y nghia|giai thich) )*ky hieu (?:kho|ten kho)(?: (?:sach|trong|tren|opac|co|nghia|la|gi|the|nao))*$',
        '**Ký hiệu kho trên OPAC cho biết loại tài liệu và cơ sở giữ sách.** Số 1, 2, 3 là cơ sở 1, 2, 3.\n\n'
        '- **KS1V, KS2V, KS3V:** kho sách tiếng Việt.\n- **KS1N, KS2N, KS3N:** kho sách ngoại văn.\n'
        '- **K1CD, K2CD, K3CD:** kho đĩa CD.\n- **LV, KL, NCKH:** luận văn, khóa luận, đề tài nghiên cứu khoa học.\n\n'
        'Tình trạng **Rỗi** là chưa có người mượn, **Bận** là đã có người mượn.',
        ['Ký hiệu xếp giá là gì?', 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'], topics=(), pages=(_OPAC_MANUAL,)),
    _entry(
        rf'^(?:(?:{_WHO}|lam sao|sao|cach|the nao|muon|de|xem) )*biet(?: (?:duoc|mot))* (?:sach|cuon sach|tai lieu)(?: (?:nao|do|minh can))? (?:con|het|da)(?: (?:hay|da|het|chua|con|muon|bi|khong|ban|ai|o|thu vien|co|nguoi))*$',
        '**Bạn nhắn tên sách cho mình, hoặc mở trang chi tiết của sách trên website để xem số bản còn.**\n\n'
        'Trên OPAC, mục Thông tin xếp giá ghi **Rỗi** nếu chưa có người mượn và **Bận** nếu đã có người mượn, theo từng kho.',
        ['Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?', 'Cách tìm sách thế nào?'], topics=(), pages=(_OPAC_MANUAL,)),
    _entry(
        r'^thu vien(?: (?:truong|uth|minh))*(?: (?:co|nhan))*(?: (?:ho tro|dich vu|nhan))*(?: xin)?(?: (?:xuat ban|giay phep xuat ban))+(?: (?:giao trinh|ky yeu|sach|hoi thao|bai giang))*(?: (?:khong|the nao))?$',
        '**Có. Trung tâm Thông tin – Thư viện liên kết và xin giấy phép xuất bản kỷ yếu hội thảo và giáo trình đã nghiệm thu**, theo yêu cầu của tác giả và quy trình của Nhà xuất bản.\n\n'
        f'Bạn hỏi thư viện về hồ sơ và thời gian:\n{CONTACT_LINES}',
        [_STAFF], topics=(), pages=(_PUBLISHING,)),
    _entry(
        r'^(?:trang )?tai nguyen(?: (?:cua|tren|trang))*(?: (?:lic|thu vien|web|website))* co (?:gi|nhung gi)(?: (?:de|tai|ve|download))*$',
        '**Trang Tài nguyên của LIC có hướng dẫn viết báo cáo thực tập tốt nghiệp, mẫu bìa báo cáo và phần mềm quản lý đào tạo.** Bạn tải tại https://lic.ut.edu.vn/tai-nguyen/.',
        ['Tải mẫu bìa báo cáo thực tập tốt nghiệp ở đâu?'], topics=(), pages=(_DOWNLOADS,)),
    _entry(
        r'^trung tam thong tin(?: va)? thu vien(?: (?:truong|uth))* la (?:gi|don vi nao|don vi gi|dau)$',
        '**Đây là đơn vị phụ trách thư viện và công nghệ thông tin của Trường Đại học Giao thông vận tải TP. Hồ Chí Minh**, gọi tắt là LIC. '
        'Trung tâm thành lập ngày 09/12/2021, sáp nhập từ Thư viện và Trung tâm Dữ liệu và Công nghệ thông tin.',
        ['Thư viện UTH ở đâu?', _STAFF], topics=(), pages=(_HISTORY,)),
    _entry(
        r'\b(?:trang thiet bi|co so vat chat)\b(?!.*\b(?:sach|giao trinh|tai lieu|nganh|quan ly)\b).*\b(?:thu vien|phong doc|co so [123])\b|^(?:thu vien|phong doc)(?: \w+){0,2} (?:co )?(?:quy mo|trang thiet bi|co so vat chat)(?: (?:the nao|ra sao|gi|nhu the nao|va|hoat dong))*$',
        '**Các trang giới thiệu cơ sở của LIC ghi:**\n\n- Cơ sở 1: 261 chỗ đọc, 40 máy tính nối mạng.\n- Cơ sở 2: 84 chỗ đọc, 22 máy tính nối mạng.\n'
        f'- Cơ sở 3: 322 chỗ đọc, 27 máy tính nối mạng.\n\n[Tài liệu giới thiệu tháng 11/2024]({_GUIDE_2024[1]}) ghi tổng cộng khoảng 700 chỗ ngồi và hơn 100 máy tính. Số liệu này không cho biết số chỗ hay số máy đang trống.',
        ['Thư viện UTH ở đâu?', 'Thư viện có máy lạnh, ổ cắm và bàn ghế tự học không?'], topics=(), pages=_CAMPUSES),
    _entry(
        r'^(?:(?:tren|trong|trang) )*opac(?: (?:uth|thu vien|truong|hien))* (?:co|gom) (?:bao nhieu|may|tong cong bao nhieu)(?: (?:tai lieu|cuon|dau|sach|bieu ghi|luan van))+$',
        '**Trang chủ OPAC ngày 28/12/2026 ghi:** 10.491 sách truyền thống, 7.509 tài liệu số toàn văn, 3.046 luận văn, 823 báo và tạp chí, 371 CD-ROM.\n\n'
        'Con số thay đổi khi thư viện cập nhật. Danh mục trên website này được đếm riêng.',
        ['Danh mục có bao nhiêu tài liệu?', 'Hướng dẫn tra cứu OPAC'], topics=(), pages=(_OPAC_HOME,)),
    _entry(
        r'^(?!.*\b(?:mat khau|tai khoan|dang nhap|proquest|stinet)\b)(?:(?:csdl|co so du lieu|bo|nguon) )*(?:ebook ut xd|giant ebook|ebook ut xd va giant ebook)(?: (?:la|co|gom|nhung))*(?: (?:gi|sach gi|nhung gi))(?: .*)?$',
        '**EBOOK UT–XD có hơn 2.600 đầu sách của Nhà xuất bản Xây dựng.** Giant ebook có hơn 100.000 đầu sách điện tử tiếng nước ngoài.\n\n'
        'Đây là số liệu trong hướng dẫn tháng 11/2024. Tài khoản do thư viện cấp, bạn xem hướng dẫn của LIC hoặc hỏi thủ thư.',
        ['Thư viện có những cơ sở dữ liệu điện tử nào?', _STAFF], topics=(), pages=(_GUIDE_2024,)),
    _entry(
        r'^(?:(?:trang|trong|tren) )*(?:thu vien so|dspace)(?: (?:uth|cua truong|truong))* (?:co|gom)(?: (?:nhung|cac))* (?:gi|bo suu tap nao|tai lieu gi|loai tai lieu nao|bo suu tap gi)$',
        '**Thư viện số có chín bộ sưu tập:** báo và tạp chí, báo cáo thực tập, giáo trình và bài giảng, khóa luận và đồ án, luận văn, luận án tiến sĩ, '
        'thiết kế môn học, tài liệu hội thảo và đề tài nghiên cứu khoa học.\n\n'
        'Bạn mở https://thuvienso.ut.edu.vn/home để tìm. Quyền đọc toàn văn tùy từng tài liệu.',
        ['Đăng ký tài khoản thư viện số UTH thế nào?', 'Tìm luận văn về logistics'], topics=(), pages=(_DIGITAL,)),
    _entry(
        r'\bkich hoat (?:the|the (?:sinh vien|ngan hang|thu vien))\b',
        '**Thư viện có trang hỗ trợ kích hoạt thẻ sinh viên tích hợp ngân hàng**, đăng tháng 12/2024: https://lic.ut.edu.vn/ho-tro-kich-hoat-the/.\n\n'
        f'Đợt kích hoạt đó kết thúc ngày 11/01/2025. Mình chưa có thông tin về đợt mới, bạn hỏi thư viện:\n{CONTACT_LINES}',
        [_STAFF], 'needs_confirmation', (), (_CARD_BANK,)),
    _entry(
        rf'^(?:(?:{_WHO}|muon|can|cach|lam sao|de) )*(?:gui|tao)(?: (?:yeu cau|phieu|ticket))*(?: ho tro)(?: (?:ky thuat|cho|truong|thu vien|uth|online|truc tuyen))*(?: {_HOW})?$|^(?:cong )?support(?: ut edu vn)?(?: (?:la gi|dung the nao))$',
        '**Bạn mở https://support.ut.edu.vn/ và chọn Tạo hỗ trợ mới.** Mô tả càng rõ càng dễ xử lý, đừng gửi mật khẩu.\n\n'
        'Để xem trả lời, chọn **Kiểm tra tình trạng Yêu cầu** trên cùng trang.',
        [_STAFF], topics=(), pages=(_SUPPORT,)),
    _entry(
        rf'^(?!.*\b(?:thu vien|sach)\b)(?:(?:{_WHO}|xem|tra|muon|cach) )*(?:lich hoc ky|lich hoc|dang ky hoc phan|dang ky mon hoc|tien do hoc tap)(?: .*)?$',
        '**Bạn xem lịch học kỳ và thông báo đăng ký học phần trên trang Phòng Đào tạo:** https://daotao.ut.edu.vn/. Sinh viên đăng nhập trang cá nhân tại sv.ut.edu.vn.\n\n'
        'Việc này do Phòng Đào tạo phụ trách, thư viện không xử lý.',
        ['Thư viện mở cửa mấy giờ?', _BORROW], topics=(), pages=(_TRAINING,)),
    _entry(
        r'^(?=.*\b(?:dat truoc|giu cho|dat cho)\b)(?=.*\bgia han\b)(?=.*\b(?:ban|nguoi|ai|sinh vien)\b)',
        '**Trên website này, người khác đặt một bản cùng đầu sách không chặn bạn gia hạn.** '
        'Bạn có thể gia hạn một lần nếu đang mượn, chưa quá hạn và không còn sách quá hạn hay phí chưa thanh toán. '
        'Mở **Sách đang mượn** để kiểm tra nút **Gia hạn** trên phiếu của bạn.',
        [_LOANS, _STAFF], topics=()),
    _entry(
        r'^(?=.*\b(?:dat truoc|dat cho|giu cho|sach ve|den luot|co lai sach)\b)(?=.*\b(?:mail|email|thong bao|bao qua|nhan tin)\b)(?!.*\b(?:phong|cho ngoi)\b)',
        '**Website chưa gửi email báo sách có lại.** Khi hết bản, website chưa có danh sách chờ. '
        'Bạn có thể **Lưu** sách rồi mở lại để kiểm tra. Nếu đã đăng ký mượn thành công, xem phiếu trong **Sách đang mượn**.',
        [_LOANS, _BORROW], topics=()),
    _entry(
        r'^(?=.*\b(?:dat truoc|dat cho|giu cho|dang ky muon)\b)(?=.*\b(?:khong|ko|k|chua) (?:bam|nhan|an|thay|chon)\b)(?!.*\b(?:phong|cho ngoi)\b)',
        'Bạn đăng nhập rồi tìm nút **Đăng ký mượn** trên thẻ sách. Website chỉ nhận đăng ký khi còn bản giấy cho mượn về nhà. '
        'Tài liệu số, sách chỉ đọc tại chỗ và sách hết bản không đăng ký được.\n\n'
        'Nếu vẫn bị chặn, kiểm tra **Sách đang mượn** xem bạn đã giữ cuốn này, đạt hạn mức, có sách quá hạn hay còn nợ phí không.',
        [_LOANS, _STAFF], topics=()),
    # What the website itself does. Describe permissions without looking up an account.
    _entry(
        r'^(?:(?:admin|quan tri vien|thu thu|toi|em|minh|muon|can|cach) )*(?:them|tao) (?:tai khoan )?(?:ban doc|nguoi dung)(?: moi)?(?: (?:o dau|the nao|lam sao|tren web))*$',
        '**Chỉ quản trị viên mới thêm được người dùng trong trang quản trị.** Mở phần quản lý người dùng, tạo tài khoản và chọn vai trò bạn đọc. '
        'Bạn đọc cũng có thể tự đăng ký trên website. Đừng gửi mật khẩu qua chat.',
        ['Đăng ký tài khoản thế nào?', _STAFF], topics=()),
    _entry(
        r'^(?:(?:toi|minh|em|la|thu thu|admin|can|muon|cach|huong dan) )*(?:import|nhap) (?:file |tep )?(?:excel |xlsx )?(?:danh sach |danh muc )?(?:sach|tai lieu)(?: (?:tu|file|excel|xlsx|the nao|o dau))*$',
        '**Thủ thư và quản trị viên có thể nhập danh mục từ Excel.** Trong phần quản lý tài liệu, tải tệp mẫu, điền dữ liệu theo các cột mẫu rồi tải tệp lên. '
        'Kiểm tra bản xem trước và các dòng báo lỗi trước khi xác nhận nhập.',
        [_STAFF], topics=()),
    _entry(
        r'^(?:ban doc|sinh vien|sv|nguoi dung)(?: co)?(?: quyen| duoc| the)? (?:sua|cap nhat|chinh sua) (?:thong tin |bieu ghi )?(?:sach|tai lieu)(?: (?:duoc|dc|khong|ko|k))*$',
        '**Bạn đọc không thể sửa danh mục.** Nếu thấy sai nhan đề, tác giả hoặc năm xuất bản, bạn gửi đường dẫn biểu ghi và nội dung cần sửa cho thủ thư kiểm tra.',
        ['Góp ý cho thư viện ở đâu?', _STAFF]),
    _entry(
        r'^(?:(?:toi|minh|em|la|thu thu|admin|can|muon|cach) )*(?:xem|loc|tim) (?:danh sach |cac )?(?:phieu muon |phieu |sach )?qua han (?:o dau|cho nao|the nao|trong trang quan tri)$',
        '**Thủ thư hoặc quản trị viên** mở phần quản lý mượn trả và lọc trạng thái **Quá hạn**. Mình không hiển thị danh sách bạn đọc trong chat. '
        'Nếu bạn muốn kiểm tra phiếu của mình, hãy đăng nhập và mở **Sách đang mượn**.',
        [_LOANS, _STAFF], topics=()),
    _entry(
        r'\b(?:khong|ko|k|chua) (?:thay|vao duoc|mo duoc|truy cap duoc) (?:trang|muc|khu vuc) (?:quan tri|admin)\b',
        '**Khu vực quản trị dành cho thủ thư và quản trị viên.** Tài khoản bạn đọc chỉ dùng các chức năng dành cho bạn đọc. '
        'Nếu được phân công quản lý, bạn kiểm tra lại tài khoản đăng nhập và nhờ quản trị viên xác nhận vai trò.',
        ['Không đăng nhập được thì làm sao?', _STAFF], topics=()),
    _entry(
        r'^(?:(?:toi|minh|em|muon|can|cach) )*(?:doi|sua|cap nhat) (?:dia chi )?(?:mail|email)(?: (?:ca nhan|trong|ho so|tai khoan|dang nhap|ban doc|tren web|o dau|the nao|lam sao|sao))*$',
        f'Website chưa có chức năng tự đổi email đăng nhập. Nếu bạn không còn dùng được email cũ, hãy nhờ thư viện kiểm tra tài khoản trước khi đăng ký lại.\n\n{CONTACT_LINES}',
        [_STAFF], 'needs_confirmation'),
    _entry(
        r'^(?=.*\b(?:dspace|thu vien so)\b)(?=.*\b(?:o nha|tai nha|tu nha|tu xa|ngoai truong|wifi truong|mang truong)\b)(?=.*\b(?:vao|truy cap|dung|doc|dang nhap)\b)(?!.*\b(?:proquest|ebook|opac|csdl|sach ve)\b)',
        '**Mình chưa có xác nhận Wi-Fi trường là bắt buộc cho mọi tài liệu.** Bạn thử mở https://thuvienso.ut.edu.vn/home bằng mạng đang dùng và đăng nhập bằng tài khoản thư viện số. '
        'Nếu chỉ thấy tóm tắt hoặc không mở được toàn văn, gửi đường dẫn tài liệu cho thủ thư kiểm tra quyền truy cập.\n\n'
        + CONTACT_LINES, ['Đăng ký tài khoản thư viện số UTH thế nào?', _STAFF], 'needs_confirmation'),
    _entry(
        r'\b(?:coi|cot|thao|mang|di|xo|de)(?: \w+){0,2} (?:giay|giay dep|dep)\b.*\b(?:thu vien|phong doc|ben ngoai|vao|khong|dau)\b(?<!an toan)',
        'Mình chưa thấy quy định về cởi giày hay mang dép ở thư viện. Thông báo của LIC từ 10/06/2024 chỉ nêu đồng phục: sinh viên mặc áo của trường khi đến thư viện.\n\n'
        'Bạn làm theo bảng hướng dẫn ở cửa phòng đọc hoặc hỏi thủ thư đang trực.',
        ['Sinh viên đến thư viện có cần mặc đồng phục không?', 'Nội quy thư viện là gì?'], 'needs_confirmation', ()),
    _entry(
        r'\b(?:thanh ly|xa kho|ban(?: lai| bot)?)(?: (?:cac|nhung))* (?:sach|giao trinh)(?: \w+){0,2} (?:khong|ko|k|o dau|khi nao|bao gio)\b|^(?:(?:em|minh|toi|muon|can|co|duoc|the) )*mua(?: duoc)? (?:lai|dut) (?:sach|cuon|quyen|giao trinh)(?: \w+){0,3} (?:cua|tu|tai|o) thu vien\b',
        f'**Mình chưa có thông tin thư viện bán hoặc thanh lý sách.** Sách trên website chỉ để mượn hoặc đọc tại chỗ. Trang giới thiệu của LIC ghi thư viện có phòng phát hành giáo trình và tài liệu chuyên ngành. Bạn hỏi thêm:\n{CONTACT_LINES}',
        ['Mượn sách trên website thế nào?', 'Tặng sách cho thư viện thế nào?'], 'needs_confirmation', ()),
    _entry(
        r'\b(?:vao|trong|xem|mo|co) gio (?:sach|muon|hang)\b|^gio (?:sach|muon|hang)(?: (?:cua (?:em|toi|minh)|(?:nam |xem )?o dau|dau|la gi))+$|\bgio hang\b|\bvao gio(?: sach| muon)? (?:the nao|lam sao|bang cach nao|kieu gi)\b|\b(?:sach|cuon|quyen)(?: \w+){0,3} trong gio\b(?! (?:hanh chinh|lam|phuc vu|mo))',
        '**Website không có giỏ sách.** Sách của bạn nằm ở một trong hai chỗ:\n\n- Đã bấm **Đăng ký mượn**: mở mục **Sách đang mượn**.\n- Đã bấm **Lưu sách**: mở **Góc học tập**, mục **Tủ sách**.\n\n'
        'Bạn cần đăng nhập để thấy cả hai.',
        [_LOANS, 'Danh sách sách đã lưu ở đâu?'], topics=('circulation',)),
    _entry(
        r'^(?=.*\b(?:dang ky|dat|muon)\b).*\b(?:nua dem|khuya|ngoai gio(?: hanh chinh)?|24 ?7|24 24|luc nao cung|gio nao cung|bat cu luc nao|bat ky luc nao)\b(?!.*\b(?:thu vien mo|mo cua|doc sach)\b)',
        '**Được. Bạn đăng ký mượn trên website vào bất cứ lúc nào.** Nhận và trả sách thì cần đến quầy trong giờ phục vụ: thứ Hai đến thứ Sáu 07:30–18:30, thứ Bảy 08:30–16:30.',
        ['Đăng ký mượn xong thì nhận sách ở đâu?', 'Mượn sách trên website thế nào?'], 'needs_confirmation', ('circulation',)),
    _entry(
        r'\b(?:nhan|tem|mieng dan|dan)(?: \w+){0,2} (?:mau )?(?:do|xanh|vang|trang|den|cam)\b.*\b(?:muon|la gi|nghia|sao|ve nha|khong|ko)\b',
        'Mình chưa có thông tin đã xác nhận về ý nghĩa màu nhãn trên gáy sách.\n\n'
        'Trên website, tài liệu không cho mượn về có nhãn **Đọc tại thư viện**. Bạn tìm tên sách để xem nhãn này, hoặc đưa cuốn sách cho thủ thư ở quầy kiểm tra.',
        ['Tài liệu nào của thư viện chỉ được đọc tại chỗ?', 'Ký hiệu xếp giá là gì?'], 'needs_confirmation', ('circulation',)),
    _entry(
        r'\b(?:mail|email|thu|tin nhan|cau hoi|gop y)\b.*\b(?:bao lau|may ngay|may tieng|khi nao|bao gio|chua|khong)\b.*\b(?:tra loi|phan hoi|rep|hoi am)\b|\b(?:tra loi|phan hoi|rep) (?:mail|email|thu|tin nhan|cau hoi)\b.*\b(?:bao lau|may ngay|khi nao|bao gio|chua|khong)\b'
        r'|\b(?:gui|hoi) (?:cau hoi |mail |email )?(?:cho |den )?thu thu\b.*\b(?:chua|khong|ko|sao)\b.*\btra loi\b|\b(?:cau tra loi|phan hoi|tra loi) cua (?:thu thu|thu vien)\b|\bcau hoi (?:da |em |minh |toi )*gui (?:cho |den )?(?:thu thu|thu vien)\b',
        '**Website chưa có hộp thư với thủ thư.** Bạn gửi qua email hoặc cổng hỗ trợ thì câu trả lời đến đúng kênh đó, nên bạn xem lại hộp thư đến và thư rác.\n\n'
        f'Mình chưa có thông tin về thời gian trả lời. Cần gấp, bạn gọi điện hoặc đến quầy:\n{CONTACT_LINES}',
        ['Tôi muốn gặp thủ thư', 'Thư viện mở cửa mấy giờ?'], 'needs_confirmation', ()),
    _entry(
        r'\b(?:mang|dan|dat|dem|dua|cho|di cung|di voi)(?: \w+){0,2} (?:con nho|con em|em be|tre em|tre nho|chau nho|con trai|con gai|be)\b.*\b(?:vao|den|theo|toi|len|thu vien|phong doc)\b',
        f'Mình chưa thấy quy định về trẻ em đi cùng bạn đọc. Phòng đọc cần yên lặng, nên bạn hỏi thư viện trước khi đến:\n{CONTACT_LINES}',
        ['Người ngoài trường có vào thư viện được không?', 'Nội quy thư viện là gì?'], 'needs_confirmation', ()),
    _entry(
        r'\b(?:nguoi khac|ai do|nguoi la|ban khac)(?: (?:da|dang|co|dung|vao|lay|chiem|dang nhap|hack|biet|duoc))+ (?:tai khoan|mat khau|acc|account)\b|\btai khoan(?: (?:cua|em|minh|toi))* bi (?:hack|lo|chiem|lay|dung trom|nguoi khac)\b|\blo mat khau\b',
        '**Bạn đổi mật khẩu ngay trong mục Tài khoản.** Đổi xong, mọi thiết bị khác bị đăng xuất.\n\n'
        '1. Không đăng nhập được nữa thì chọn **Quên mật khẩu** để đặt lại qua email.\n2. Mở **Sách đang mượn**, hủy phiếu bạn không đăng ký.\n'
        f'3. Thấy phiếu mượn lạ đã giao sách, bạn báo thư viện ngay:\n{CONTACT_LINES}',
        ['Đổi mật khẩu thế nào?', _LOANS], topics=()),
    _entry(
        r'\b(?:trang|web|website|app)(?: (?:web|nay|day|nha))* (?:la )?cua (?:ai|truong hay|thu vien hay)\b|\b(?:trang|web|website)(?: (?:web|nay|day))* (?:co phai |la )?(?:cua )?(?:truong|uth|thu vien|chinh thuc|lic)\b.*\b(?:khong|a|ha|phai khong)\b|\b(?:web|website|trang) nay\b.*\b(?:khac|giong)\b.*\b(?:lic|web truong|trang truong|web thu vien)\b',
        '**Đây là website trợ lý do nhóm sinh viên UTH làm trong học kỳ doanh nghiệp, không phải trang chính thức của thư viện.** Trang chính thức là https://lic.ut.edu.vn/.\n\n'
        'Danh mục sách và quy định ở đây lấy từ nội dung thư viện công bố, có ghi nguồn. Việc cần chắc chắn, bạn hỏi thư viện.',
        ['Bạn trả lời có chính xác không?', _STAFF], topics=()),
    _entry(
        r'\bma (?:dat lai|khoi phuc|quen|xac nhan)(?: mat khau)?\b.*\b(?:bao lau|may phut|het han|het hieu luc|con dung)\b',
        '**Mã đặt lại mật khẩu dùng được trong 30 phút, một lần.** Nhập sai quá 5 lần thì mã cũng hết hiệu lực. Bạn yêu cầu mã mới ở **Quên mật khẩu**, mã cũ tự bị hủy.',
        ['Không nhận được email đặt lại mật khẩu', 'Quên mật khẩu tài khoản web thì làm sao?'], topics=()),
    _entry(
        r'\b(?:nhap|go|danh) (?:sai|nham) mat khau\b.*\b(?:khoa|sao|chan|may lan|gi)\b|\bsai mat khau (?:nhieu|may|bao nhieu) lan\b',
        '**Tài khoản không bị khóa vì nhập sai.** Thử quá nhiều lần liên tiếp thì website tạm chặn đăng nhập khoảng một phút, rồi bạn thử lại được.\n\nKhông chắc mật khẩu, bạn chọn **Quên mật khẩu** để đặt lại.',
        ['Quên mật khẩu tài khoản web thì làm sao?', 'Không đăng nhập được thì làm sao?'], topics=()),
    _entry(
        r'\bquen (?:email|mail)\b|\b(?:khong|ko) nho (?:email|mail)\b(?!.*\bmat khau\b.*\bopac\b)',
        '**Bạn thử lần lượt các email mình hay dùng ở ô Đăng nhập.** Email trường và Gmail là hai lựa chọn thường gặp nhất. Hộp thư có thư của Thư viện UTH cũng cho biết email đã dùng.\n\n'
        f'Vẫn không nhớ, bạn mang thẻ đến quầy hoặc liên hệ:\n{CONTACT_LINES}',
        ['Quên mật khẩu tài khoản web thì làm sao?', 'Đăng ký báo email đã tồn tại thì làm sao?'], 'needs_confirmation'),
    _entry(
        r'\btai khoan\b.*\b(?:web|website|trang)\b.*\b(?:khac|giong|chung|la mot)\b.*\bopac\b|\bopac\b.*\b(?:khac|giong|chung)\b.*\b(?:web|website|trang nay)\b|\bco may (?:loai )?tai khoan\b',
        '**Đây là ba tài khoản riêng:**\n\n'
        '- **Tài khoản website này**: bạn tự đăng ký bằng email, dùng để đăng ký mượn, gia hạn và xem hạn trả ở đây.\n- **Tài khoản OPAC**: thư viện cấp, dùng trên trang OPAC.\n- **Tài khoản Thư viện số**: đăng ký tại thuvienso.ut.edu.vn để đọc tài liệu số.\n\nMật khẩu của trang này không dùng cho trang kia.',
        ['Đăng ký tài khoản thế nào?', 'Quên mật khẩu OPAC thì làm sao?', 'Đăng ký tài khoản thư viện số UTH thế nào?'], topics=()),
    _entry(
        r'\bgia han\b.*\b(?:mat phi|mat tien|ton tien|ton phi|dong tien|dong phi|mien phi|tinh phi|bao nhieu tien)\b',
        '**Không. Website không tính phí gia hạn.** Chỉ trả sách trễ mới có phí, nên bạn gia hạn trước ngày đến hạn.',
        ['Gia hạn sách thế nào?', 'Phí trễ hạn là bao nhiêu?'], 'needs_confirmation', ('renewal',)),
    _entry(
        r'\b(?:khong|ko|chua|chang)(?: (?:kip|the|den|toi|ve|di|mang|dem|co|ai|sach|dung han))* tra(?: (?:sach|kip|dung|cuon|nay))* (?:dung han|kip|duoc)\b|\b(?:khong|ko|chua|chang) (?:kip|the) (?:di |den |toi |mang |dem |ve )?tra (?:sach|dung han)\b|\bkhong kip (?:han )?tra\b',
        '**Bạn gia hạn ngay trước ngày đến hạn là gọn nhất.** Mở **Sách đang mượn**, bấm **Gia hạn**. Mỗi cuốn gia hạn được 1 lần.\n\n'
        '- Đã gia hạn rồi hoặc đã quá hạn: bạn trả sớm nhất có thể, vì phí tính theo từng ngày trễ.\n'
        f'- Đang ốm hoặc ở xa: bạn báo thư viện trước để được hướng dẫn:\n{CONTACT_LINES}',
        ['Nhờ bạn trả sách hộ được không?', 'Trả sách qua bưu điện được không?', 'Phí trễ hạn là bao nhiêu?'], 'needs_confirmation'),
    _entry(
        r'\b(?:lam sao|sao) (?:de )?(?:biet|kiem tra)\b.*\b(?:ghi (?:nhan )?tra|da tra|tra xong|tra thanh cong)\b|\btra (?:sach )?xong\b.*\b(?:giay|xac nhan|bien nhan|hoa don|bien lai)\b',
        '**Bạn mở Sách đang mượn, chọn Lịch sử mượn trả.** Phiếu ghi **Đã trả ngày …** là thư viện đã nhận sách. Bạn kiểm tra ngay tại quầy trước khi về.\n\nWebsite không phát giấy xác nhận riêng cho từng lần trả.',
        ['Trả sách rồi sao web vẫn báo nợ?', 'Trả sách ở đâu?'], topics=()),
    _entry(
        r'\b(?:tim|go|viet|nhap|hoi)(?: (?:sach|tieng|viet|chu|cau|hoi|ten))* (?:khong dau|sai chinh ta|viet tat|thieu dau)\b(?: \w+)*$',
        '**Được. Bạn gõ không dấu, viết tắt hoặc sai vài chữ mình vẫn đoán.** Ví dụ “giao trinh kinh te vi mo” hoặc “sách lậptrình”. Đoán chưa chắc, mình hỏi lại hoặc đưa vài lựa chọn để bạn bấm.',
        ['Cách tìm sách thế nào?', 'Không tìm thấy sách cần thì làm sao?'], topics=()),
    _entry(
        r'\b(?:doc|xem) thu\b(?!.*\b(?:ve|noi ve)\b).*\b(?:sach|cuon|quyen|truoc|muon)\b|\b(?:sach|cuon|quyen)\b.*\b(?:doc|xem) thu\b',
        '**Bạn đến phòng đọc xem sách tại chỗ trước, rồi mới quyết định mượn.** Trên website, bấm **Xem chi tiết** để đọc phần mô tả và bấm **Tóm tắt nội dung** trên thẻ sách.\n\nCó nhãn **Tài liệu số** thì bạn mở **Đọc trực tuyến** để xem, tùy quyền của từng tài liệu.',
        ['Đọc sách tại chỗ được mấy cuốn?', _BORROW], topics=()),
    _entry(
        r'\b(?:giong noi|ghi am|noi bang mieng|micro|voice)\b(?!.*\b(?:sach|do an|luan van|nhan dang)\b)',
        '**Được. Bạn bấm biểu tượng micro cạnh ô nhập rồi nói tiếng Việt.** Chữ hiện ra trong ô, bạn xem lại rồi gửi. Nút này chỉ dùng được trên trình duyệt có hỗ trợ, ví dụ Chrome.',
        ['Bạn làm được gì?', 'Cách tìm sách thế nào?'], topics=()),
    _entry(
        r'\b(?:gui|tai len|upload|dinh kem|dua)(?: (?:file|tep|anh|hinh|pdf|word|tai lieu|len|cho))* (?:file|tep|anh|hinh|pdf|word)(?: \w+){0,6}$|\bdoc (?:file|tep)(?: (?:pdf|word|rieng|cua|em|minh|toi))+\b',
        '**Khung chat chưa nhận tệp.** Bạn mở **Góc học tập**, chọn **Đọc tệp riêng** để tải lên PDF, DOCX, PPTX, TXT hoặc MD, tối đa 10 MB mỗi tệp. Website tìm đoạn theo từ khóa và tạo thẻ ôn tập.\n\nTệp chỉ nằm trong trình duyệt của bạn, không gửi lên thư viện.',
        ['Bạn làm được gì?', 'Thông tin cá nhân của tôi có an toàn không?'], topics=()),
    _entry(
        r'^(?:(?:ban|bot|chatbot|chat bot|co|the|nho|giup|em|minh|toi) )*tom tat(?: (?:noi dung|sach|cuon|quyen|tai lieu|mot|giup|gium|ho|cho|em|minh|toi))*(?: (?:duoc|dc|khong|ko|the nao))+$',
        '**Được. Bạn tìm cuốn sách trước, rồi bấm Tóm tắt nội dung trên thẻ sách.** Hoặc nhắn “Tóm tắt cuốn …” kèm tên sách.\n\nMình tóm tắt từ phần mô tả trong danh mục, không đọc toàn văn cuốn sách.',
        ['Cách tìm sách thế nào?', 'Bạn làm được gì?'], topics=()),
    _entry(
        r'^(?:(?:ban|bot|chatbot|chat bot|co|the|nho|giup|em|minh|toi|hay|cho|muon|xin) )*(?:goi y|gioi thieu|de xuat|tu van|chon)(?: (?:giup|cho|gium|ho|em|minh|toi|vai|mot|may|sach|cuon|quyen|giao trinh|tai lieu|theo|nganh|mon|chuyen nganh|hay|phu hop|voi|hoc|cua))*(?: (?:duoc|dc|khong|ko|di|voi|nhe|a))*$',
        '**Bạn học ngành hoặc môn nào?** Nhắn tên ngành, môn học hoặc chủ đề, mình gợi ý sách kèm số bản còn. Ví dụ “sách cho sinh viên ngành logistics” hoặc “giáo trình kết cấu thép”.',
        ['Tìm sách logistics', 'Tìm sách lập trình', 'Tìm sách kinh tế vận tải', 'Tìm sách cầu đường'], 'clarify', topics=()),
    _entry(
        r'\bluu (?:lai )?(?:mot |cuon )?(?:sach|cuon|quyen|tai lieu)(?: (?:lai|nay|do|yeu thich|vao tu sach))*(?: de)? (?:xem sau|doc sau|xem lai|the nao|lam sao|kieu gi)\b|\b(?:tu sach|sach yeu thich) (?:la gi|dung the nao|dung lam gi)\b',
        '**Bấm Lưu sách ngay trên thẻ sách.** Trong trang chi tiết, nút này tên là **Lưu vào tủ sách**.\n\n'
        'Bạn cần đăng nhập. Xem lại sách đã lưu ở **Góc học tập**, mục **Tủ sách**. Lưu sách chưa phải là đăng ký mượn, thư viện không giữ bản cho bạn.',
        ['Danh sách sách đã lưu ở đâu?', _BORROW], topics=()),
    _entry(
        r'\b(?:danh gia|cham diem|binh luan|nhan xet|review)(?: (?:sach|cuon|quyen|sao|mot|cho|nay))+(?: (?:o dau|the nao|lam sao|duoc|khong|ko))+$|^(?:xem )?(?:danh gia|review|binh luan) (?:cua )?(?:sach|ban doc|nguoi doc)(?: (?:o dau|khong))?$',
        '**Website chưa có mục đánh giá hay bình luận sách.**\n\nBạn đánh giá được câu trả lời của mình bằng nút **Câu trả lời hữu ích** hoặc **Câu trả lời chưa hữu ích** bên dưới mỗi câu. '
        f'{_REPORT}',
        ['Sách nào được mượn nhiều nhất?', 'Góp ý cho thư viện ở đâu?'], topics=()),
    _entry(
        r'\b(?:email|mail|gmail|tin nhan|sms|zalo)\b.*\bnhac\b|\bnhac\b.*\b(?:qua|bang) (?:email|mail|gmail|tin nhan|sms|zalo)\b|\btat (?:email|mail|thong bao|nhac)\b',
        '**Website chưa gửi email hay tin nhắn nhắc hạn trả.** Bạn mở **Sách đang mượn** để xem hạn. Website nhắc ngay trên trang các cuốn đến hạn trong 3 ngày tới và các cuốn quá hạn.\n\n'
        'Email duy nhất bạn đăng ký được là **bản tin sách mới theo chủ đề**, bật hoặc tắt trong **Góc học tập**.',
        [_LOANS, 'Gia hạn sách thế nào?'], topics=()),
    _entry(
        r'^(?!.*\bthe\b)(?=.*\b(?:phieu|don muon|dang ky muon|phieu muon)\b).*\b(?:mat tieu|bien mat|mat dau|mat roi|bi mat|khong thay (?:dau|nua)|khong con thay|het thay)\b',
        '**Phiếu rời khỏi danh sách đang mượn khi đã tự hủy, bạn đã hủy hoặc thư viện đã ghi trả.**\n\n'
        '1. Mở **Sách đang mượn**, chọn **Lịch sử mượn trả** để xem phiếu cũ.\n2. Phiếu đăng ký quá ngày nhận thì tự hủy, không mất phí. Vẫn cần sách, bạn đăng ký lại.\n'
        f'3. Không thấy cả trong lịch sử: bạn xem lại đã đăng nhập đúng email chưa, rồi hỏi thư viện:\n{CONTACT_LINES}',
        ['Đăng ký mượn rồi không đến lấy thì sao?', _LOANS]),
    _entry(
        r'^(?!.*\b(?:sach|tim|luan van)\b).*\b(?:dong|nop|tra)(?: (?:tien|phi|phat))+.*\b(?:bien lai|bien nhan|hoa don|giay xac nhan|phieu thu)\b|\b(?:bien lai|hoa don|phieu thu)\b.*\b(?:phi|phat)\b',
        '**Bạn xem khoản đã đóng ngay trên phiếu.** Mở **Sách đang mượn**, chọn **Lịch sử mượn trả**: dòng phí ghi rõ số tiền và đã đóng hay chưa.\n\n'
        f'Mình chưa có thông tin đã xác nhận về biên lai giấy tại quầy. Cần biên lai, bạn hỏi thủ thư khi đóng phí hoặc liên hệ:\n{CONTACT_LINES}',
        ['Đóng phí trễ hạn ở đâu?', 'Tôi đang nợ bao nhiêu phí?'], 'needs_confirmation', ('fees',)),
    _entry(
        r'\b(?:dong|nop|tra)(?: (?:tien|phi|phat))+ (?:tre|muon|cham|sau|lau)\b.*\b(?:tang|them|cong don|lai|nhieu hon)\b|\b(?:phi|tien phat)\b.*\b(?:tang (?:them|tiep|mai|hoai|nua)|cong don|cong them|chay tiep)\b',
        '**Trả sách rồi thì phí ngừng tăng.** Phí chỉ tính theo số ngày sách trễ, đến hôm thư viện nhận lại sách. Đóng tiền muộn hơn không bị cộng thêm.\n\n'
        'Còn nợ phí thì bạn chưa mượn thêm hay gia hạn được, nên đóng sớm vẫn tiện hơn. Xem số tiền trong mục **Sách đang mượn**.',
        ['Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?'], 'needs_confirmation', ('fees',)),
    _entry(
        r'^(?!.*\b(?:sach|tai lieu|luan van|de thi|muon|tra|gia han|mon|vi mo)\b).*\b(?:nghi he|mua he|dip he|ky nghi he|hoc ky he|ky thi|mua thi|mua on thi|tuan thi|on thi|cuoi ky|thi cu)\b.*\b(?:mo|dong cua|lam viec|phuc vu|gio)\b'
        r'|\b(?:mo|lam viec|phuc vu)\b.*\b(?:nghi he|mua he|dip he|ky thi|mua thi)\b',
        'Mình chưa có lịch riêng đã xác nhận cho kỳ hè hoặc mùa thi. **Giờ phục vụ chung hiện nay:** thứ Hai đến thứ Sáu 07:30–18:30, thứ Bảy 08:30–16:30. Chủ nhật và ngày lễ thư viện nghỉ.\n\n'
        f'Trước khi đến trong dịp này, bạn xem thông báo ở https://lic.ut.edu.vn/ hoặc hỏi:\n{CONTACT_LINES}',
        ['Hôm nay thư viện mở cửa không?', 'Thư viện UTH ở đâu?'], 'needs_confirmation', ('hours',)),
    _entry(
        r'^(?!.*\bmat\b)(?:.*\b(?:em|minh|toi|tui|ban|ai|nguoi|moi|vua|lo|co|hoi nay|hom qua|sang nay|neu|khi) )?nhat (?:duoc|thay)\b(?!.*\b(?:sach ve|giao trinh ve)\b)',
        '**Bạn giao món đồ cho thủ thư ở quầy gần nhất** và cho biết bạn nhặt ở đâu, lúc mấy giờ, để người mất đến nhận.\n\n'
        f'Đã rời thư viện, bạn gọi trước để được hướng dẫn:\n{CONTACT_LINES}',
        ['Thư viện mở cửa lúc mấy giờ hôm nay?', 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        r'^(?=.*\b(?:cuon|sach|quyen)\b).*\b(?:chi )?con (?:lai )?(?:1|mot|duy nhat)(?: (?:mot|1))? (?:ban|cuon|quyen)\b.*\b(?:muon|dang ky)\b.*\b(?:khong|ko|k)\b',
        '**Được, nếu trang của cuốn đó còn nút Đăng ký mượn.** Website cho đăng ký đến bản cuối cùng, ai đăng ký trước được giữ trước.\n\n'
        'Tài liệu có nhãn **Đọc tại thư viện** thì chỉ đọc tại chỗ, dù còn nhiều bản. Bạn nhắn tên sách, mình kiểm tra giúp.',
        [_BORROW, 'Sách hết bản thì làm sao?'], topics=()),
    _entry(
        r'^(?!.*\b(?:mon|sach|ve)\b)(?:\w+ ){0,4}(?:de thi|de cuong|de kiem tra)(?: (?:cac|nhung|cu|nam|truoc|hoc ky|cua truong|truong|uth|cuoi ky|giua ky|mau))*(?: (?:co|o|trong|tai|thu vien|dau|khong|ko|k|a|nao|tim|xem|duoc))*$',
        '**Mình chưa thấy kho đề thi của trường trong danh mục.** Thư viện có sách bài tập và tuyển tập đề thi theo môn, bạn nhắn tên môn để mình tìm, ví dụ “đề thi toán cao cấp”.\n\n'
        'Đề thi các năm trước của môn đang học, bạn hỏi giảng viên hoặc khoa.',
        ['Đề thi toán cao cấp', 'Tìm sách bài tập xác suất thống kê'], topics=()),
    _entry(
        r'^(?:(?:thu vien|co|tim|xem|xin|muon|can|cho|em|minh|toi|cac|nhung|file) )*(?:slide|bai giang|(?:powerpoint|ppt)(?= (?:bai giang|cua|mon hoc|tren lop|giang vien)))(?: (?:bai giang|cua|thay|co|giang vien|truong|tren lop|mon hoc|trong|o|thu vien))*(?: (?:khong|ko|k|o dau|dau|a))*$',
        '**Thư viện có bài giảng đã biên soạn thành tài liệu, cả bản giấy và bản số.** Bạn nhắn “bài giảng” kèm tên môn, ví dụ “bài giảng kinh tế vĩ mô”.\n\n'
        'Slide dùng trên lớp thì bạn xin trực tiếp giảng viên môn đó.',
        ['Bài giảng kinh tế vĩ mô', 'Bài giảng cơ học đất'], topics=()),
    _entry(
        r'\b(?:thu vien so|tai lieu so|ebook|sach dien tu|dspace)\b.*\b(?:mat phi|mat tien|ton tien|ton phi|thu phi|tinh phi|mien phi|free|dong tien|tra tien)\b',
        '**Tìm kiếm và mở tài liệu số từ website này không mất phí.** Quyền xem toàn văn do Thư viện số của trường quy định, thường cần tài khoản email trường.\n\n'
        f'Mình chưa thấy thông báo thu phí đọc tài liệu số. {_ASK}',
        ['Đăng ký tài khoản thư viện số UTH thế nào?', 'Tìm tài liệu số và tải ebook thế nào?'], 'needs_confirmation'),
    _entry(
        r'^tra tung cuon duoc khong$',
        '**Được. Mỗi cuốn là một phiếu riêng, có hạn trả riêng.** Bạn trả trước cuốn nào đọc xong, các cuốn còn lại giữ đến hạn của chúng.\n\n'
        'Mở **Sách đang mượn** để xem hạn từng cuốn. Trả bớt sách cũng giúp bạn mượn thêm được khi đã đủ số cuốn tối đa.',
        [_LOANS, 'Trả sách ở đâu?'], topics=()),
    _entry(
        r'\b(?:huy|bo|bot|lay|nhan) (?:1|mot) (?:cuon|quyen|phieu)(?: (?:trong|thoi|con lai|giu lai|kia|do|so))*\b(?=.*\b(?:cac|may|hai|2|3|ba|nhieu|con lai|thoi|phieu|dang ky|khong)\b)|\b(?:2|hai|3|ba|may|nhieu) (?:cuon|quyen)\b.*\bchi (?:muon )?(?:lay|muon|nhan) (?:1|mot)\b',
        '**Được. Mỗi cuốn là một phiếu riêng.** Bạn mở **Sách đang mượn**, bấm **Hủy đăng ký** ở cuốn không cần. Các cuốn còn lại giữ nguyên.',
        ['Hủy đăng ký mượn thế nào?', 'Đăng ký mượn xong thì nhận sách ở đâu?'], topics=()),
    _entry(
        r'\b(?:phieu|don)(?: (?:muon|cua|em|minh|toi|sach|dang ky))*(?: (?:ghi|bao|hien|de|trang thai|la|o))* (?:cho nhan(?: sach)?|da dang ky|duoc duyet|duyet|cho duyet)\b|\btrang thai(?: (?:cua|cac))? phieu\b|\bphieu(?: muon)? co (?:nhung )?trang thai\b|\b(?:co|phai|can) (?:cho |doi )?(?:duyet|phe duyet) (?:phieu|don|khong)\b',
        '**Phiếu không phải chờ duyệt.** Bạn xem trạng thái ở **Sách đang mượn**:\n\n'
        '- **Đã đăng ký**: sách chờ bạn đến quầy nhận. Mang thẻ và đọc mã phiếu cho thủ thư.\n- **Đang mượn**: thủ thư đã giao sách, hạn trả ghi bên cạnh.\n- **Quá hạn**: đã qua hạn trả, bạn mang sách trả sớm.\n'
        '- **Đã hủy**: bạn đã hủy, hoặc phiếu tự hủy vì quá ngày nhận sách.',
        ['Đăng ký mượn xong thì nhận sách ở đâu?', 'Hủy đăng ký mượn thế nào?'], topics=()),
    _entry(
        r'\bemail\b.*\b(?:da ton tai|da duoc (?:dung|su dung|dang ky)|bi trung|da co nguoi dung|da dang ky roi)\b|\bkhong the dang ky email\b',
        '**Email đó đã có tài khoản trên website.** Bạn không cần đăng ký lại:\n\n'
        '1. Bấm **Đăng nhập** và dùng email đó.\n2. Không nhớ mật khẩu thì chọn **Quên mật khẩu** để nhận mã đặt lại.\n3. Muốn tài khoản riêng khác thì đăng ký bằng email khác.',
        ['Quên mật khẩu tài khoản web thì làm sao?', 'Không nhận được email đặt lại mật khẩu'], topics=()),
    _entry(
        r'\bmat khau\b(?!.*\b(?:wifi|wi fi|file|tep|pdf|opac|thu vien so|dspace)\b).*\b(?:bao nhieu|may|toi thieu|it nhat|dai) (?:ky tu|ki tu|chu|so)\b|\b(?:quy dinh|yeu cau)(?: (?:ve|cua|dat))* mat khau\b|\bdat mat khau (?:the nao|sao|ra sao)\b',
        '**Mật khẩu tài khoản web dài từ 12 đến 128 ký tự.** Không bắt buộc có chữ hoa, số hay ký tự đặc biệt.\n\nBạn nên dùng một cụm từ dễ nhớ và không dùng lại mật khẩu của trang khác.',
        ['Đổi mật khẩu thế nào?', 'Quên mật khẩu tài khoản web thì làm sao?'], topics=()),
    _entry(
        r'\bdoi mat khau\b.*\b(?:thoat|dang xuat|dang nhap lai|van dang nhap|thiet bi khac|may khac)\b',
        '**Có. Đổi mật khẩu xong, các thiết bị khác phải đăng nhập lại bằng mật khẩu mới.** Sách đang mượn, sách đã lưu và phiếu của bạn vẫn giữ nguyên.',
        ['Đổi mật khẩu thế nào?', _LOANS], topics=()),
    _entry(
        r'\b(?:dang ky|tao)(?: (?:tai khoan|acc|account|web|bang|voi|can|phai|co|dung))* (?:email|mail|gmail)(?: (?:ca nhan|truong|sinh vien|rieng|cua truong|uth|ngoai))*(?: (?:duoc|dc|co|khong|ko|hay|a))*$|\bco (?:can|phai) (?:dung )?(?:email|mail) (?:truong|sinh vien|cua truong)\b',
        '**Email nào bạn đang dùng được cũng đăng ký được**, kể cả Gmail. Website không bắt buộc email trường.\n\n'
        'Bạn nhập đúng email của mình, vì mã đặt lại mật khẩu được gửi về đó. Tài khoản này khác tài khoản của OPAC và Thư viện số.',
        ['Đăng ký tài khoản thế nào?', 'Đăng ký tài khoản thư viện số UTH thế nào?'], topics=()),
    _entry(
        r'\b(?:du lieu|danh muc|thong tin)(?: (?:ve|cua|cac|sach|tai lieu|tren|web|website|trang|nay|thu vien))* (?:co )?(?:duoc )?(?:cap nhat|moi)(?: (?:sach|tu|luc|vao|hang ngay|thuong xuyen))* ?(?:khi nao|bao gio|luc nao|chua|khong|the nao|bao lau)\b',
        '**Mỗi thẻ sách ghi sẵn ngày đối chiếu gần nhất.** Danh mục lấy từ OPAC và Thư viện số của trường. Dữ liệu được cập nhật theo từng đợt, nên sách mới về có thể hiện muộn hơn OPAC.\n\n'
        'Cần chắc chắn còn bản, bạn xem trang chi tiết của sách hoặc hỏi quầy trước khi đến.',
        ['Sách mới nhất trong thư viện', 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'], topics=()),
    _entry(
        r'\b(?:ban|bot|chatbot|chat bot|may)(?: (?:tra loi|noi|chi|tim|dua thong tin))+(?: (?:co|la))* (?:(?:chinh xac|dung|tin duoc|dang tin)\b(?: \w+){0,3} (?:khong|ko|k|a|chu|chua|ha|hong|hok)\b|(?:sai|nham) (?:khong|ko|k|a)\b)|\b(?:tin|tin tuong)(?: (?:duoc|vao))* (?:cau tra loi|chatbot|bot)\b|^(?:bot|chatbot|ban) co (?:hay )?(?:tra loi )?(?:sai|nham|dang tin)(?: \w+)?$',
        '**Mình trả lời theo nội dung thư viện đã công bố và danh mục sách, kèm nguồn để bạn mở kiểm tra.** Mình vẫn có thể hiểu nhầm câu hỏi.\n\n'
        '- Chưa có thông tin xác nhận, mình nói rõ và chỉ chỗ hỏi.\n- Hạn trả và phí, bạn xem số liệu ở **Sách đang mượn**.\n- Thấy chưa đúng, bạn bấm **Câu trả lời chưa hữu ích** ở dưới để thư viện xem lại.',
        ['Bạn làm được gì?', _STAFF], topics=()),
    _entry(
        r'\b(?:chatbot|bot)(?: (?:co|the|biet))*(?: (?:dang ky|muon|dat))+ (?:sach )?(?:giup|gium|ho|dum|thay)(?: (?:em|minh|toi))?(?: (?:sach|duoc|dc|khong|ko))+$|\bdang ky muon (?:sach )?(?:qua|bang|ngay tren|trong) (?:chatbot|chat|bot|khung chat)\b',
        '**Được. Bạn nhắn “Mượn giúp tôi cuốn …” kèm tên sách.** Mình đưa ra thẻ sách, bạn bấm **Xác nhận đăng ký mượn** là xong.\n\n'
        'Bạn cần đăng nhập trước. Gia hạn và hủy phiếu cũng nhắn được, ví dụ “gia hạn cuốn đang mượn”.',
        [_BORROW, 'Gia hạn sách thế nào?'], topics=()),
    _entry(
        r'\b(?:ve bay|viet bay|gach|ghi chu|viet day)\b.*\b(?:san|tu truoc|nguoi truoc)\b|\b(?:rach|hong|hu|uot|moc|o vang|bung|cu nat|mat trang|thieu trang)(?: (?:san|tu))+(?: (?:truoc|dau|luc|khi|trong|muon|nhan))*\b|\b(?:luc|khi|vua) (?:nhan|muon|lay)(?: (?:sach|ve|da|thi|thay|cuon|bi))* (?:rach|hong|hu|mat trang|thieu trang)\b',
        '**Bạn báo thủ thư ngay khi thấy, tốt nhất là lúc nhận sách ở quầy.** Thủ thư kiểm tra và ghi nhận tình trạng trước khi giao.\n\n'
        f'Đã mang về rồi mới thấy, bạn chụp lại chỗ hỏng và báo sớm:\n{CONTACT_LINES}\n\nMình chưa có quy định đã xác nhận cho trường hợp này, nên thủ thư quyết định khi trả.',
        ['Làm hỏng sách thì đền thế nào?', 'Trả sách ở đâu?'], 'needs_confirmation'),
    _entry(
        r'\b(?:tim|tra|tra cuu|kiem)(?: (?:sach|cuon|theo|bang|ma|so))* isbn (?:duoc|dc|khong|ko|the nao|o dau|lam sao)\b',
        '**Danh mục trên website chưa lưu mã ISBN**, nên mình không tìm theo mã này được.\n\nBạn gửi mình tên sách hoặc tác giả, hoặc nhập mã ISBN vào mục Tra cứu nâng cao của OPAC: https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx',
        ['Cách tìm sách thế nào?', 'OPAC là gì?'], topics=()),
    _entry(
        r'\bmay tinh\b(?!.*\b(?:sach|giao trinh|hong|hu|muon ve)\b).*\b(?:mien phi|mat tien|mat phi|ton tien|tinh tien|thu phi|bao lau|may tieng|may gio mot)\b',
        '**Bạn mang thẻ sinh viên và báo thủ thư để dùng máy tính tra cứu, học tập.** Mình chưa có thông tin đã xác nhận về phí hay thời gian tối đa mỗi lượt.\n\n'
        f'{_ASK}',
        ['Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?', 'Thư viện có wifi không?'], 'needs_confirmation'),
    _entry(
        r'\b(?:ngoi hoc|tu hoc|vao hoc|ngoi doc|vao thu vien|vao phong doc|den thu vien|ngoi)\b.*\b(?:co can|phai|bat buoc|ma khong|khong can|khong) (?:phai )?muon (?:sach|gi|tai lieu)\b',
        '**Bạn vào ngồi học mà không mượn sách cũng được.** Nội quy đã công bố không yêu cầu phải mượn sách. Bạn mang thẻ và giữ yên lặng.',
        ['Vào thư viện UTH cần thẻ gì?', 'Nội quy thư viện là gì?', 'Thư viện mở cửa lúc mấy giờ?']),
    _entry(
        r'\bdoi (?:sach|cuon|quyen)(?: (?:nay|do|dang|da|muon|em|minh))* (?:sang|lay|qua|thanh) (?:sach|cuon|quyen|ban) (?:khac|moi)\b|\bdoi (?:sach|cuon) (?:dang|da) muon\b',
        '**Bạn trả cuốn đang giữ tại quầy, rồi đăng ký mượn cuốn khác.** Website không có nút đổi sách.\n\nSách chưa nhận thì bạn hủy phiếu cũ trong **Sách đang mượn** và đăng ký cuốn mới.',
        ['Trả sách ở đâu?', _BORROW], topics=()),
    _entry(
        r'\b(?:thong bao|tin tuc|tin moi)(?: (?:moi|cua|tu|ve|cac))* (?:thu vien|lic)(?: (?:o dau|xem o dau|the nao))*$|\bxem (?:thong bao|tin tuc)(?: (?:cua|moi|thu vien|lic))* o dau\b',
        '**Bạn xem thông báo mới ở trang của thư viện: https://lic.ut.edu.vn/**, mục tin tức. Lịch phục vụ và ngày nghỉ, bạn hỏi thẳng mình, ví dụ “hôm nay thư viện mở cửa không”.',
        ['Hôm nay thư viện mở cửa không?', 'Sách mới nhất trong thư viện']),
    _entry(
        r'^so sanh (?:(?:sach giay|sach in) (?:va|voi) (?:tai lieu so|ebook)|(?:tai lieu so|ebook) (?:va|voi) (?:sach giay|sach in)) ve (?:cach|viec) (?:muon|doc|su dung)$|'
        rf'^(?:(?:{_WHO}|muon|can|co the|co|cach|lam sao|de|xin|cho|huong dan|website|web|thu vien) )*(?:doc|xem|tai|down|download|mo|lay|luu)(?: (?:ve|xuong|duoc|file|ban|cac|tai lieu|sach|giao trinh|dang|cuon|ebook|e book|so|dien tu|toan van|full))*'
        rf' (?:online|truc tuyen|tren web|tren mang|pdf|file|ban mem|ebook|e book|ban so|tai lieu so|ve may|ve)(?: (?:cua|giao trinh|sach|tai lieu|co|thi|ve|tren|dien thoai|may tinh|laptop|may|de doc|offline))*(?: (?:co )?(?:duoc|dc))?(?: (?:{_NO}|{_HOW}|a))*$',
        '**Tài liệu số đọc được trên mạng, còn sách in thì bạn đăng ký mượn.**\n\n'
        '1. Nhắn chủ đề kèm chữ “tài liệu số”, ví dụ “tài liệu số về logistics”.\n2. Trên thẻ có nhãn **Tài liệu số**, bấm **Đọc trực tuyến** để mở trang gốc.\n3. Trang gốc hỏi tài khoản thì bạn đăng nhập tại đó.\n\n'
        'Quyền xem và tải về do từng tài liệu quy định. Website này không giữ tệp PDF.',
        ['Tìm tài liệu số về logistics', 'Tìm luận văn ở đâu?'], topics=('resources:tim tai lieu so', 'digital_library:toan van')),
    _entry(
        rf'^(?:(?:{_WHO}|xem|tim|doc|muon|can|cac|nhung|tham khao|co|cho) )*(?:do an|luan van|khoa luan|luan an|de tai)(?: (?:tot nghiep|thac si|tien si|cua|cac|nhung|khoa|nam|anh chi|sinh vien|truoc|cu|di truoc|mau))*(?: (?:xem|tim|doc|nam|luu|de|tren dspace|tren thu vien so))* (?:o dau|cho nao|the nao|lam sao|kieu gi)(?: a)?$',
        '**Bạn hỏi ngay tại đây hoặc mở Thư viện số của trường.**\n\n'
        '- Nhắn loại tài liệu kèm chủ đề, ví dụ “luận văn về logistics” hoặc “đồ án cầu đường”.\n- Trên https://thuvienso.ut.edu.vn/home, bạn chọn bộ sưu tập khóa luận, luận văn hoặc đồ án rồi tìm theo từ khóa.\n\n'
        'Mỗi tài liệu có quyền xem riêng, nên có bản chỉ xem được thông tin mô tả.',
        ['Tìm luận văn về logistics', 'Tìm đồ án về cầu đường'], topics=('resources:tra cuu thu vien so',)),
    _entry(
        rf'^(?:(?:{_WHO}|thu vien|co|doc|xem|muon|dat) )*(?:bao|nhat bao)(?: (?:giay|in|ngay|hom nay|moi|hang ngay|tuoi tre|thanh nien))*(?: (?:o dau|trong thu vien|tai thu vien|o thu vien))?(?: (?:{_NO}|a))*$',
        'Mình chưa có thông tin đã xác nhận về **báo giấy hằng ngày** ở phòng đọc.\n\n'
        f'Cần bài báo hoặc tạp chí khoa học, bạn nhắn chủ đề, ví dụ “tạp chí giao thông vận tải”. Cần báo giấy, bạn hỏi trước:\n{CONTACT_LINES}',
        ['Tạp chí giao thông vận tải', 'Tìm bài báo khoa học ở đâu?'], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|muon|cach|lam sao|de|nut) )*(?:dang xuat|thoat tai khoan|log ?out|sign ?out)(?: (?:tai khoan|khoi web|website|web|{_HOW}|a))*$',
        '**Bạn mở Tài khoản rồi bấm Đăng xuất.** Dùng máy chung ở phòng đọc thì bạn nên đăng xuất trước khi rời máy.',
        ['Đổi mật khẩu ở đâu?', 'Quên mật khẩu thì làm sao?'], topics=()),
    _entry(
        r'^(?:(?:co|doi|chuyen|chuyen sang|muon|web|website|trang|nay|giao dien) )+(?:ngon ngu|tieng anh|english|tieng (?:nhat|trung|han|hoa))(?: (?:khong|ko|k|the nao|sao|lam sao|duoc|a))*$|^(?:is|do) (?:there|you have) an? english (?:version|site|website)$',
        '**Website hiện chỉ có giao diện tiếng Việt.** Bạn vẫn hỏi mình bằng tiếng Anh được, ví dụ “books about logistics”.',
        ['Books about logistics', 'Tìm sách tiếng Anh về logistics'], topics=()),
    _entry(
        r'\b(?:han tra|den han|het han|tra tre|tre han|qua han|tra sach|(?:bi |tra )?tre (?:\d+|mot|hai|may|vai) (?:ngay|hom))\b.*\b(?:(?:trung|roi|dung|nham|vao|gap|do|vi|tai|ma)(?: \w+){0,3} (?:nghi|le|tet|chu nhat|dong cua)|(?:thu vien|phong doc) (?:dong cua|nghi))\b(?!.*\bmay gio\b)|\b(?:den|toi|qua) (?:de )?tra sach\b.*\b(?:dong cua|nghi)(?: (?:roi|mat|a|thi sao))*$',
        '**Website đếm phí theo ngày lịch kể từ sau hạn trả, chưa trừ ngày thư viện nghỉ.** Mình chưa thấy quy định riêng cho hạn trả trùng ngày nghỉ, nên bạn làm như sau:\n\n'
        '1. Trả hoặc gia hạn trước ngày nghỉ, nếu còn kịp.\n2. Đến nơi mà quầy đã đóng thì báo thư viện ngay trong ngày, kèm mã phiếu, để có căn cứ xin xem lại phí.\n'
        f'3. Trả sách vào ngày phục vụ gần nhất.\n\n{CONTACT_LINES}',
        ['Thư viện mở cửa mấy giờ?', 'Gia hạn sách thế nào?', 'Phí trễ hạn là bao nhiêu?'], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|dang ky|dat|muon|sach|online|tren web|xong|roi|thi|khi|den|di|lay|nhan) )*(?:co )?(?:can|phai|can phai) (?:in|mang|dem|cam|chup)(?: (?:theo|ra|lai|man hinh|ma|giay))* (?:phieu|ma phieu|giay|man hinh)(?: \w+){{0,3}}$',
        '**Không cần in.** Bạn mở mục **Sách đang mượn**, đọc mã phiếu cho thủ thư và mang theo thẻ thư viện.',
        ['Đăng ký xong thì đến lấy sách thế nào?', _LOANS], topics=()),
    _entry(
        r'^(?!.*\bvn ?e ?id\b)(?!.*\b(?:sach|giao trinh|tai lieu|on thi|thi bang)\b.*\bbang lai\b).*\b(?:cccd|cmnd|can cuoc(?: cong dan)?|chung minh(?: thu| nhan dan)?|bang lai|ho chieu)\b',
        '**Bạn hỏi thủ thư trước khi đến.** Quy định của thư viện yêu cầu xuất trình thẻ khi mượn và trả sách, và mình chưa thấy quy định nào cho dùng căn cước thay thẻ.\n\n'
        f'Sinh viên đại học chính quy có thể mở **Thẻ sinh viên điện tử** trong app UTH để xác nhận tư cách sinh viên.\n\n{CONTACT_LINES}',
        ['Quên mang thẻ thì có vào được không?', 'Mất thẻ thư viện thì làm sao?'], 'needs_confirmation'),
    _entry(
        r'^(?:(?:thu vien|phong doc|trong|o|co|gan|lap|noi) )*(?:camera|cam giam sat|may quay|bao ve)(?: (?:giam sat|an ninh|trong|o|thu vien|phong doc|khong|ko|k|a|truc))*$|\b(?:xem|trich xuat|coi)(?: lai)? camera\b',
        f'Mình chưa có thông tin đã xác nhận về camera hay bảo vệ ở phòng đọc. Bạn giữ đồ có giá trị bên mình. Nếu bị mất đồ, bạn báo ngay thủ thư đang trực hoặc gọi:\n{CONTACT_LINES}',
        ['Mất đồ trong thư viện thì làm sao?', 'Thư viện có tủ gửi đồ không?'], 'needs_confirmation'),
    _entry(
        r'^(?!.*\b(?:sach|tai lieu|giao trinh|luan van|de tai|xe|thiet ke|cuon)\b).*\b(?:khuyet tat|xe lan|khiem thi|khiem thinh)\b.*\b(?:vao|len|den|di|loi|ho tro|thu vien|phong|duoc|co)\b|^(?:co )?(?:loi di|duong|thang may) (?:cho |danh cho )(?:xe lan|nguoi khuyet tat)\b',
        f'**Bạn gọi thư viện trước khi đến để được sắp xếp hỗ trợ.** Mình chưa có thông tin đã xác nhận về lối đi, thang máy hay chỗ ngồi riêng cho người khuyết tật ở từng cơ sở.\n\n{CONTACT_LINES}',
        ['Thư viện UTH ở đâu?', 'Bạn được mượn hộ sách không?'], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|lo|da|vua|bi) )*mua (?:nham|sai|lon|du|thua)\b.*\b(?:sach|cuon|quyen|giao trinh)\b|\bban lai sach(?!.*\bthu vien ban\b)\b',
        f'**Bạn liên hệ nơi đã mua để đổi trả.** Mình chưa thấy thư viện có dịch vụ bán hay đổi sách. Muốn tặng cuốn đó cho thư viện, bạn hỏi trước:\n{CONTACT_LINES}',
        ['Tặng sách cho thư viện thế nào?', _BORROW], topics=()),
    _entry(
        rf'^(?:(?:ban|bot|chatbot|may|ad) )(?:co )?(?:con )?(?:nho|luu|ghi nho|nhan ra|biet)(?: (?:duoc|lai|ten|cau|tin nhan|nhung gi))* (?:{_WHO}|minh la ai|em la ai)(?: (?:khong|ko|k|la ai|chu|noi gi|hoi gi|a|vay|vua|da|hoi|noi|truoc do|hom truoc|lan truoc))*$',
        '**Trong một cuộc trò chuyện, mình nhớ các tin nhắn gần nhất** để hiểu câu hỏi nối tiếp như “cuốn đó còn không”.\n\n'
        'Bạn đã đăng nhập thì lịch sử được lưu trong tài khoản và xóa được bất cứ lúc nào. Muốn mình nhớ ngành học và sở thích đọc cho lần sau, bạn bật **Trí nhớ cá nhân**.',
        ['Xóa lịch sử chat thế nào?', 'Bạn làm được gì?'], topics=()),
    _entry(
        r'^(?:(?:ban|bot|lam on|co the) )?(?:noi|nhac|giai thich|tra loi|viet)(?: (?:lai|ro|ky|them|hon|cau tra loi|giup|ho|em|minh|cho))+(?: (?:di|voi|nhe|nha|a|xem|duoc khong|coi|cai|mot lan nua|lan nua))*$|^(?:ua|ha|gi co|gi vay|cai gi|cai gi vay|gi the|la sao|sao co|ua alo|ua la sao|nghia la sao|y la sao)(?: (?:a|vay|troi|ta|nhi))*$',
        'Mình nói chưa rõ phần nào? Câu trả lời trước vẫn nằm ngay phía trên. Bạn chép lại chỗ khó hiểu, hoặc hỏi lại bằng một câu ngắn, ví dụ “gia hạn sách thế nào”.',
        ['Bạn làm được gì?', _STAFF], 'clarify', topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|neu|lo) )*(?:di|den|toi|vao) (?:tre|muon)(?: (?:\w+ )?(?:phut|tieng|gio))?(?: (?:thi|co|con|van|duoc|cho|bi))*(?: (?:vao|sao|khong cho vao|phat))*(?: (?:{_NO}|a))*$',
        'Mình chưa thấy quy định về việc đến trễ. Thư viện phục vụ thứ Hai đến thứ Sáu 07:30–18:30 và thứ Bảy 08:30–16:30, nên bạn đến trong khung giờ đó và chừa thời gian làm thủ tục trước giờ đóng cửa.',
        ['Hôm nay thư viện mở cửa không?', 'Trả sách trễ thì sao?'], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|co the|co|muon) )*(?:dang nhap|dang ky|login|vao web|dung)(?: (?:tai khoan|web|website))? (?:bang|voi|qua) (?:(?:tai khoan|mail|email|gmail|google|microsoft|mssv|ma so|sinh vien|truong|uth|cua) ?)+(?:duoc|dc)?(?: (?:{_NO}|a|sao))*$',
        '**Bạn đăng nhập bằng email đã dùng khi đăng ký tài khoản trên website này**, kể cả email trường.\n\n'
        'Website chưa nối với tài khoản chung của trường, Google hay Microsoft. Chưa có tài khoản thì bạn bấm **Đăng nhập**, chọn **Đăng ký** rồi nhập email và mật khẩu mới.\n\n'
        'OPAC và Thư viện số dùng tài khoản riêng.',
        ['Quên mật khẩu thì làm sao?', 'Đăng ký tài khoản thế nào?'], topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|lo|da|vua|bi) )*(?:tra|cam|lay|dua|nhan) (?:(?:nham|lon|thieu)|(?:sach|cuon|cua) (?:\w+ ){{0,3}}(?:nham|lon))\b',
        '**Bạn báo quầy mượn–trả càng sớm càng tốt**, kèm tên sách và mã phiếu trong mục **Sách đang mượn**, để thủ thư đối chiếu với phiếu mượn.\n\n'
        f'Chưa đến ngay được thì bạn gọi trước:\n{CONTACT_LINES}',
        [_LOANS, 'Trả sách ở đâu?'], 'needs_confirmation'),
    _entry(
        r'\b(?:khong|ko|k|chua) (?:tim )?(?:thay|ra|co)\b.*\b(?:tren|o|trong) (?:ke|gia sach|ke sach)\b|^(?:(?:cach|lam sao|de|muon|can|huong dan) )*(?:tim|lay) (?:sach|cuon sach|tai lieu) (?:tren|o|trong) (?:ke|gia)(?: \w+){0,3}$'
        r'|^(?:cac |may )?ke sach (?:nam |de |dat )?(?:o )?(?:dau|cho nao|tang may)(?: a)?$|^sach (?:nam |de |dat |xep )?(?:o )?(?:dau|cho nao) trong thu vien$',
        '**Bạn tìm theo ký hiệu xếp giá trên gáy sách.**\n\n'
        '1. Mở biểu ghi OPAC của cuốn sách để ghi lại ký hiệu xếp giá.\n2. Tìm kệ có dãy số chứa ký hiệu đó.\n'
        '3. Vẫn chưa thấy thì hỏi thủ thư tại quầy. Sách có thể đang được mượn, hoặc chưa xếp lại lên kệ.\n\n'
        'Website chưa ghi vị trí kệ cụ thể của từng cuốn.',
        ['Ký hiệu xếp giá là gì?', _STAFF], topics=()),
    _entry(
        r'^(?:ai|nguoi nao) (?:la |dang )?(?:nguoi )?(?:quan ly|giam doc|phu trach|truong|dung dau|lanh dao)(?: \w+){0,3} (?:thu vien|lic)\b|^(?:giam doc|truong|quan ly|thu thu|nhan vien)(?: (?:thu vien|lic))? (?:la ai|ten gi)(?: a)?$',
        'Mình chưa có thông tin đã xác nhận về nhân sự của thư viện. Bạn xem trang giới thiệu của LIC ở https://lic.ut.edu.vn/, hoặc hỏi trực tiếp:\n'
        f'{CONTACT_LINES}',
        [_STAFF, 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|thi|that ra|cung|van|dang|da) )*(?:khong|ko|k|chua|chang|cha) (?:biet|ro|nghi ra)(?: (?:nua|dau|a|luon|gi|chon|doc|muon|tim|hoc|nen|can|sach|cuon|quyen|nao|the nao|ca|het|phai|bat dau|tu dau|ngay ro))*$|^(?:chiu|bo tay|tuy ban|tuy|sao cung duoc|gi cung duoc)(?: (?:thoi|luon|a|roi|chon|goi y))*$',
        '**Không sao, mình gợi ý từng bước nhé.** Bạn cho mình biết một trong các điều sau:\n\n'
        '- Bạn học **ngành nào**, hoặc sắp thi **môn gì**?\n- Bạn thích đọc loại sách nào: kỹ năng, truyện, lịch sử, kinh doanh?\n\n'
        'Bạn nhắn một từ là đủ, ví dụ “logistics” hoặc “truyện”.',
        ['Sách kỹ năng mềm', 'Tìm sách truyện', 'Tìm sách lịch sử'], 'clarify', topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|la|dang|hoc|hien|tan|moi vao|moi) )*(?:nam|khoa|k) ?(?:\d\d?|nhat|hai|ba|tu|cuoi|dau)(?: (?:a|nhe|ne|roi|thoi|dai hoc|cao dang))*$|^(?:{_WHO} )?(?:la )?(?:tan sinh vien|sinh vien moi)(?: (?:a|nhe|ne))*$',
        '**Bạn học ngành nào?** Bạn nhắn tên ngành hoặc môn đang học, mình tìm sách phù hợp ngay.\n\n'
        'Các môn chung thường cần giáo trình là toán cao cấp, triết học và tiếng Anh.',
        ['Tìm giáo trình toán cao cấp', 'Tìm giáo trình triết học', 'Sách học tiếng Anh'], 'clarify', topics=()),
    _entry(
        r'\b(?:de|bo) quen\b(?!.*\b(?:mat (?:luon )?the|mat khau|tra sach|tra tai lieu|gia han)\b)(?=.*\b(?:thu vien|phong doc|phong tu hoc|quay|truong|do|ao|dien thoai|vi|laptop|may tinh|tai nghe|balo|ba lo|tui|chia khoa|binh nuoc|sac|kinh|non|mu|o|du|sach|vo|the)\b)'
        r'|\bquen (?:(?:mot|cai|cuon|chiec) )?(?:do|ao|dien thoai|vi|laptop|may tinh|tai nghe|balo|ba lo|tui|chia khoa|binh nuoc|sac|kinh|non|mu|du|sach|vo|the)(?: \w+)? (?:o|tai|trong|tren) (?:thu vien|phong|quay|truong|ban|ghe|lop)\b'
        r'|\b(?:mat|roi|that lac|lam roi|danh roi) (?:do|dien thoai|vi|laptop|tai nghe|balo|ba lo|tui|chia khoa|ao khoac|binh nuoc|cuc sac|kinh)\b|^(?:nhat duoc|do that lac|tim do that lac)\b',
        '**Bạn báo thủ thư ở đúng phòng bạn đã ngồi, càng sớm càng tốt.** Cho biết món đồ, chỗ ngồi và khoảng giờ để quên.\n\n'
        f'Mình chưa có thông tin đã xác nhận về nơi giữ đồ thất lạc. Không đến ngay được thì bạn gọi trước:\n{CONTACT_LINES}',
        ['Thư viện mở cửa lúc mấy giờ hôm nay?', 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        r'\b(?:che do|giao dien|nen|mau nen|theme) (?:toi|sang|den|trang|ban dem)\b(?! (?:co so|cs|thu vien|quay|dau|cho nao|noi nao|luc|may|gio|khi|khu|phong|truoc|som|do|day|gap|ngay|buoi|thang|tuan|truong|mot|vao))|\b(?:dark|light) ?(?:mode|theme)\b',
        '**Có. Bạn bấm biểu tượng mặt trời, mặt trăng hoặc màn hình ở góc trên bên phải.** Mỗi lần bấm, trang chuyển lần lượt: theo thiết bị, sáng, tối.',
        ['Bạn làm được gì?', _BORROW], topics=()),
    _entry(
        r'^(?:(?:co|chu|web|website|trang|nay|tren|phong|cua|bi) )*(?:co chu|font chu|font|chu)(?: (?:tren|web|website|trang|nay|bi|hoi|thi))* (?:nho|be|kho doc|to|lon)(?: (?:qua|the|vay|thi|lam sao|a|nhi))*$|\b(?:phong to|tang|chinh|doi|thu nho)(?: (?:kich|co|to|kich thuoc))* (?:co chu|font chu|chu|font|man hinh|trang web|kich thuoc chu)\b',
        '**Bạn phóng to bằng trình duyệt.** Trên máy tính, giữ **Ctrl** rồi bấm **+** (máy Mac dùng **Command**). Trên điện thoại, chụm hai ngón tay để phóng to, hoặc tăng cỡ chữ trong phần cài đặt máy.',
        ['Web có chế độ tối không?', 'Bạn làm được gì?'], topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|muon|can|cach|lam sao|de|co the) )*(?:doi|sua|cap nhat|thay|thay doi)(?: (?:lai|email|mail|va|hoac|hay|ten|ho ten))* (?:email|mail|gmail|so dien thoai|sdt|ten|ho ten|thong tin(?: ca nhan| tai khoan)?)(?: (?:cua|tai khoan|web|website|{_WHO}|da dang k[iy]|dang k[iy]|tren))*(?: (?:thi )?(?:{_HOW}|duoc khong|dc ko|duoc ko|cho nao))?$',
        '**Website chưa cho tự đổi họ tên hay email, và không lưu số điện thoại.** Trong mục **Tài khoản**, bạn đổi được mật khẩu.\n\n'
        f'Cần sửa thông tin trên thẻ hoặc tài khoản OPAC, bạn mang thẻ đến quầy hoặc báo thư viện:\n{CONTACT_LINES}',
        ['Quên mật khẩu tài khoản web thì làm sao?', _STAFF], 'needs_confirmation'),
    _entry(
        r'^(?:nong|lanh|on|on ao|toi|chat|bui|hoi)(?: (?:qua|ghe|lam|the))+(?: (?:khong|ko|k) (?:hoc|doc|tap trung|ngoi|chiu)(?: (?:duoc|noi|sach))*)?$'
        r'|^(?!.*\b(?:dep|tuyet|tot|xin|sach se|thich|de thuong|rong|yen tinh|tien|tuyet voi)\b)(?:(?:phong doc|phong tu hoc|thu vien|ghe|ban|ghe ngoi|cho ngoi|den|quat|may lanh|o day|o|trong|phong|bat|sao|may|nha ve sinh|noi) )+(?:\w+ ){0,3}(?:qua|lam|ghe|the)(?: (?:nong|lanh|on|on ao|toi|cung|dau lung|ban|hoi|chat|bui))?(?: (?:di|bat|mo|tat|giam|tang|quat|may lanh|den|giup|dum|ho|gium|em|minh|toi|a|the|vay))*$',
        f'Cảm ơn bạn đã nói. **Việc cần xử lý ngay ở phòng đọc, bạn báo thủ thư đang trực** để được chỉnh hoặc đổi chỗ.\n\n{_REPORT}',
        ['Tôi muốn gặp thủ thư', 'Thư viện mở cửa lúc mấy giờ hôm nay?']),
    _entry(
        rf'^(?:(?:{_WHO}|muon|can|xin|cho|gui loi|loi) )*(?:khen|cam on|cam kich)(?: (?:ve|cho|toi|den|voi|co|chu|thay|anh|chi|cac))* (?:thu vien|thu thu|nhan vien|phong doc|dich vu)(?: \w+){{0,3}}$'
        r'|^(?:(?:thu vien|phong doc|phong tu hoc|truong|minh|uth|cho ngoi|o day) )+(?:dep|tuyet|tot|xin|sach se|thich|de thuong|rong|yen tinh|tien|tuyet voi)(?: (?:qua|ghe|lam|that|the|vay|a|nhi))*$',
        f'Cảm ơn bạn, nghe vậy vui quá! Bạn gửi lời này tới thư viện qua:\n{CONTACT_LINES}',
        ['Tìm sách lập trình mới nhất', _BORROW]),
    _entry(
        rf'^(?:(?:sao|tai sao|vi sao|{_WHO}|web|website|no|khi|luc|nut) )*(?:(?:bam|nhan|an|click|chon)(?: vao| nut)? )?(?:dang ky(?: muon)?|muon)(?: (?:sach|cuon nay|cuon do|tai lieu|ma|thi|no|lai|web|tren web|hoai))* (?:(?:bi |bao )+(?:loi|do)|loi|{_NO} (?:duoc|dc|bam duoc|an duoc|cho))(?: (?:gi|vay|the|nua|roi|a|hoai))*(?: (?:thi )?{_HOW})?$',
        '**Nút đăng ký báo lỗi thường vì một trong các lý do sau:**\n\n'
        '- Bạn chưa đăng nhập, hoặc đang có phiếu cho chính cuốn đó.\n- Bạn đã đủ số cuốn được mượn cùng lúc, tính cả sách chờ nhận.\n- Bạn còn sách quá hạn hoặc còn nợ phí.\n- Cuốn đó hết bản giấy, hoặc chỉ đọc tại thư viện.\n\n'
        'Dòng báo lỗi trên thẻ sách ghi rõ lý do. Bạn chép dòng đó cho mình, mình chỉ cách xử lý.',
        [_LOANS, 'Tôi đang nợ bao nhiêu phí?', 'Sách hết bản thì làm sao?'], topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|muon|can|co the|co|xin) )*(?:doi|thay)(?: (?:sang|qua|lay))? (?:cuon|sach|quyen)(?: (?:khac|sang|cuon|khac nhau))*(?: (?:co )?(?:duoc|dc))?(?: (?:khong|ko|k|{_HOW}))?$',
        '**Được, bằng cách bỏ cuốn cũ rồi chọn cuốn mới.** Chưa nhận sách, bạn mở **Sách đang mượn**, chọn **Hủy đăng ký** rồi đăng ký cuốn khác.\n\n'
        'Đã nhận sách, bạn trả cuốn cũ tại quầy trước.',
        ['Muốn hủy đăng ký mượn thì làm sao?', 'Trả sách ở đâu?'], topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|bi|lo|cach|lam sao|de) )*(?:quen|mat|khong nho|dat lai|lay lai|khoi phuc) (?:mat khau|pass|password)(?: (?:tai khoan|cua|dang nhap|tren))* (?:thu vien so|dspace)(?: (?:roi|thi|gio|a|{_HOW}))*$',
        'Bạn mở https://thuvienso.ut.edu.vn/home và chọn **Quên mật khẩu** trên trang Thư viện số. '
        f'Tài khoản này riêng với website này và OPAC. Nếu không đặt lại được, bạn liên hệ:\n{CONTACT_LINES}',
        [_STAFF], topics=('digital_library:dang ky',)),
    _entry(
        r'^(?:thu tuc |dang ky )?muon sach (?:mat|ton|cho) (?:bao lau|may phut|lau khong)$',
        f'Mình chưa có thông tin xác nhận về thời gian chờ làm thủ tục mượn sách. Bạn mang thẻ bạn đọc đến quầy. {_ASK}',
        [_BORROW, _STAFF], 'needs_confirmation'),
    _entry(
        r'\bdang nhap (?:vao )?(?:opac|thu vien so) (?:bang|voi) tai khoan (?:web|website|trang nay)\b',
        '**Không.** Website này, OPAC và Thư viện số dùng ba tài khoản riêng. Với OPAC, bạn dùng tài khoản thư viện cấp. '
        f'Với Thư viện số, bạn đăng nhập bằng email đã đăng ký tại đó.\n{CONTACT_LINES}',
        [_STAFF], topics=('support:quen mat khau opac', 'digital_library:dang ky')),
    _entry(
        rf'^(?:(?:{_WHO}|tai|vi|web|website|bi|sao|tai khoan|cua) )*(?:{_NO} (?:the )?(?:dang nhap|vao|vo|login|log in)(?: (?:duoc|dc))?(?: (?:tai khoan|vao web|web|website|acc|vao tai khoan))*'
        rf'|(?:dang nhap|login|log in|(?:vao|vo) tai khoan|tai khoan (?:cua )?(?:{_WHO} )?(?:vo|vao))(?: (?:web|website|tai khoan|vao|hoai|mai))* (?:{_NO}|bi loi|loi|that bai)(?: (?:duoc|dc|vao|roi))*)(?: (?:thi )?{_HOW})?$',
        '**Bạn kiểm tra xem mình đang đăng nhập ở đâu.** Website này, OPAC và Thư viện số dùng ba tài khoản riêng.\n\n'
        '- **Website này**: nhập đúng email đã đăng ký và kiểm tra phím Caps Lock. Vẫn không được thì chọn **Quên mật khẩu?** để đặt lại. Nhập sai nhiều lần, bạn đợi một phút rồi thử tiếp.\n'
        '- **OPAC**: dùng tài khoản thư viện cấp. Quên thì hỏi thủ thư.\n'
        '- **Thư viện số**: bấm đăng ký hoặc quên mật khẩu ngay trên trang đó.\n\n'
        f'Tài khoản báo đã khóa, bạn liên hệ:\n{CONTACT_LINES}',
        ['Quên mật khẩu tài khoản web thì làm sao?', 'Quên mật khẩu OPAC thì làm sao?']),
    _entry(
        rf'^(?:(?:{_WHO}|sao|tai|vi|web|website|mai) )*{_NO} (?:nhan (?:duoc )?|thay |co )(?:email|mail|thu|ma|ma otp|otp)'
        rf'(?: (?:dat lai|doi|quen|khoi phuc|xac nhan|mat khau|tu|cua|thu vien|website|web|ma|nao|ca|gui|ve))*(?: (?:thi )?{_HOW})?$',
        '**Bạn xem mục Thư rác trước, rồi thử gửi lại sau vài phút.**\n\n'
        '1. Kiểm tra bạn đã nhập đúng email dùng để đăng ký.\n2. Bấm **Quên mật khẩu?** và gửi lại yêu cầu. Chỉ mã mới nhất dùng được.\n'
        '3. Vẫn chưa có thư, bạn mang thẻ bạn đọc đến quầy để thư viện cấp mã đặt lại mật khẩu.\n\n'
        f'Liên hệ thư viện:\n{CONTACT_LINES}',
        ['Quên mật khẩu tài khoản web thì làm sao?']),
    _entry(
        rf'^(?:(?:{_WHO}|cuu|muon|can|co|the|lam sao|cach|de|hoi) )*(?:tang|quyen gop|hien tang|quyen tang|bieu|cho lai|ban lai|thanh ly|pass lai) (?:(?:lai|mot|it|vai|may|so|cuon|quyen) )*'
        rf'(?:sach|giao trinh|tai lieu)(?: (?:cu|cho|thu vien|truong|cua|{_WHO}|o dau|duoc|the nao|khong|thi|lam sao|da|qua|su dung|dung|roi))*$',
        'Cảm ơn bạn đã nghĩ đến thư viện. Mình chưa có quy định đã xác nhận về việc nhận sách tặng hoặc mua lại sách cũ.\n\n'
        f'Bạn hỏi thư viện trước khi mang sách đến, kèm tên sách, năm xuất bản và tình trạng:\n{CONTACT_LINES}',
        ['Thư viện UTH ở đâu?', 'Đề nghị thư viện mua sách thế nào?'], 'needs_confirmation'),
    _entry(
        r'(?<!trinh )(?<!kiem )(?<!phe )\b(?:duyet|phe duyet) (?:\w+ ){0,2}(?:phieu|muon sach|don|yeu cau|dang ky|gia han)\b|\bxac nhan (?:giup |cho |ho )(?:em|minh|toi) (?:da )?(?:tra|muon|phieu|dong)\b'
        r'|\b(?:mien|xoa|bo|giam) (?:(?:giup|cho|ho) (?:em|minh|toi) )(?:phi|tien phat|no|phat)\b|\b(?:mien|xoa|bo|giam) (?:phi|tien phat|no|phat)(?: \w+){0,3} (?:cho|giup|ho|di)\b(?! (?:sinh vien|truong hop))',
        '**Mình không duyệt phiếu, xác nhận mượn trả hay miễn phí được.** Chỉ thủ thư làm việc này tại quầy.\n\n'
        'Bạn đăng ký mượn trên website, rồi mang thẻ và mã phiếu đến quầy. Muốn xin miễn phí trễ hạn, bạn trình bày lý do với thủ thư.',
        [_BORROW, _LOANS, _STAFF], topics=()),
    _entry(
        r'^(?:(?:thu vien|truong|o day|ben minh|minh|uth) )*(?:co|cung cap|ho tro|gom)(?: (?:nhung|cac|duoc))* (?:dich vu|tien ich)(?: (?:gi|nao|la gi|cho sinh vien|a|vay|the|ad))+$',
        '**Ở thư viện UTH bạn có thể:**\n\n'
        '- **Mượn sách về nhà**: đăng ký trên website, nhận tại quầy.\n- **Đọc tại chỗ** sách, báo, tạp chí, luận văn.\n- **Tự học và dùng máy tính** nối mạng ở phòng đọc.\n'
        '- **Đọc tài liệu số** trên Thư viện số và các cơ sở dữ liệu điện tử.\n- **Mượn liên thư viện** với Đại học Bách khoa.\n\n'
        'Bạn nhắn tên dịch vụ, mình chỉ cách làm.',
        [_BORROW, 'Thư viện có những cơ sở dữ liệu điện tử nào?', 'Thư viện mở cửa mấy giờ?', _STAFF], topics=()),
    _entry(
        r'\b(?:dang ky|tao|lap) (?:tai khoan|acc|account)\b.*\b(?:khong|chua|ko|k) (?:nhan|thay|co|duoc|gui)(?: \w+){0,2} (?:mail|email|gmail|ma)\b',
        '**Website này không gửi thư xác nhận khi đăng ký.** Tạo tài khoản xong là bạn đăng nhập được ngay bằng email và mật khẩu vừa nhập.\n\n'
        '**Thư viện số thì có gửi thư.** Bạn xem cả mục thư rác, và kiểm tra lại đã nhập đúng email trường đuôi @ut.edu.vn chưa. Vẫn không có thư, bạn hỏi thư viện:\n' + CONTACT_LINES,
        ['Đăng ký tài khoản thế nào?', 'Đăng ký tài khoản thư viện số UTH thế nào?'], topics=()),
    _entry(
        r'\b(?:giay|don|phieu|xac nhan|chung nhan|thu tuc)\b.*\b(?:khong|het|chua) (?:con )?(?:no|muon) (?:sach|thu vien|tai lieu|phi)\b|\b(?:thanh toan|quyet toan) (?:thu vien|sach)\b.*\b(?:ra truong|tot nghiep)\b'
        r'|\b(?:ra truong|tot nghiep)\b.*\b(?:tra (?:het )?sach|thu tuc|can lam gi|phai lam gi|lam nhung gi)\b.*\bthu vien\b'
        r'|\b(?:giay (?:xac nhan|chung nhan|to|cua thu vien)|chung nhan)\b.*\btra (?:het |du |xong |lai )?(?:sach|tai lieu)\b|\b(?:xin|can|lam|cap|lay) giay (?:xac nhan|chung nhan) (?:cua |o |tai )?thu vien\b'
        r'|(?<!an )(?<!luan )(?<!van )(?<!cao )\b(?:ra truong|tot nghiep)\b.*\b(?:xac nhan (?:cua |o |voi |tu )?thu vien|thu vien xac nhan|(?:tra|no|con|giu|muon) (?:het |du |xong )?sach(?! (?:ve|gi|nao)\b))\b',
        '**Trước hết bạn trả hết sách và đóng phí còn nợ.** Mở mục **Sách đang mượn** để kiểm tra: không còn phiếu nào và phí bằng 0 là xong phần của website.\n\n'
        f'Mình chưa có thủ tục đã xác nhận về giấy xác nhận không nợ sách khi ra trường. Bạn hỏi khoa hoặc thư viện, mang theo thẻ:\n{CONTACT_LINES}',
        [_LOANS, 'Tôi đang nợ bao nhiêu phí?', 'Thư viện mở cửa lúc mấy giờ?'], 'needs_confirmation'),
    _entry(
        r'\b(?:huy|khoa|ngung|dong|tra lai) the (?:thu vien|ban doc)\b|\bthe (?:thu vien|ban doc)\b.*\b(?:dung (?:duoc|den|toi)|co (?:thoi )?han|co (?:gia tri|hieu luc)|het han)\b.*\b(?:bao lau|may (?:nam|thang)|bao nhieu (?:nam|thang)|khi nao|bao gio)\b'
        r'|\b(?:chuyen truong|nghi hoc|bao luu|thoi hoc)\b.*\b(?:the|sach|thu vien)\b',
        f'Mình chưa có quy định đã xác nhận về thời hạn dùng thẻ, hủy thẻ hoặc quyền mượn khi bảo lưu, nghỉ học hay chuyển trường. Trước khi làm thủ tục, bạn trả hết sách và đóng phí còn nợ.\n\n{_ASK}',
        ['Vào thư viện UTH cần thẻ gì?', _LOANS], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|lo|lam|da|vua|bi|dang ky) )*(?:muon|dang ky|dat|lay)(?: muon)? nham(?: (?:\d|hai|sach|cuon|quyen|roi|khac|giong nhau|trung nhau))*(?: (?:thi )?{_HOW})?$',
        '**Chưa nhận sách thì bạn tự hủy được.** Mở **Sách đang mượn**, chọn **Hủy đăng ký** ở cuốn đó, rồi đăng ký cuốn đúng.\n\n'
        'Đã nhận sách, bạn mang sách và thẻ đến quầy để trả, sau đó mượn cuốn khác. Trả trong hạn thì không mất phí.',
        ['Muốn hủy đăng ký mượn thì làm sao?', 'Trả sách ở đâu?'], topics=()),
    _entry(
        r'^(?:(?:sao|trang|cai|may|hom nay|nay|dao nay|bua nay|luc nay|sang nay|toi qua|tu sang|em|minh|toi|thay|vao) )*(?:web|website|trang web|trang nay|he thong|chatbot)(?: (?:nay|thu vien|cua|truong|dang|bi|sao|load|chay|vao|qua|lag|lai))* (?:loi|cham|lag|sap|treo|khong vao duoc|khong load(?: duoc)?|do|giat|trang)(?: (?:roi|qua|the|vay|ha|a|hoai|mai|khong|co|thi|lam sao|lam gi|phai|the nao))*$'
        r'|^(?:(?:khong|ko) (?:vao|mo) duoc (?:web|website|trang web|trang nay))(?: (?:thu vien|nua|roi))*$',
        '**Bạn thử tải lại trang trước.** Vẫn lỗi thì làm lần lượt:\n\n'
        '1. Kiểm tra mạng, hoặc đổi giữa wifi và 4G.\n2. Mở trang trong cửa sổ ẩn danh hoặc trình duyệt khác.\n3. Đăng xuất rồi đăng nhập lại.\n\n'
        f'Chưa được nữa, bạn chụp màn hình và báo thư viện:\n{CONTACT_LINES}',
        [_STAFF, 'Hướng dẫn tra cứu OPAC'], topics=()),
    _entry(
        r'^(?:(?:thu vien|truong|uth|ben|minh|web|website) )*(?:co )?(?:app|ung dung)(?: (?:nao|dien thoai|di dong|mobile|android|ios|iphone|rieng|thu vien|cua|truong|tren|cho|uth))*(?: (?:co|khong|ko|k|chua|tai|cai|o dau|ten gi))*$'
        r'|^(?:(?:tai|cai|down|download) )+(?:app|ung dung)(?: (?:thu vien|nay|cua|truong|uth|dien thoai|o dau|the nao))*$'
        r'|^(?:dung |xem |vao )?(?:web|website|trang nay)? ?(?:tren |bang )?dien thoai (?:duoc |dc )?(?:khong|ko|k)$',
        '**Không có ứng dụng riêng, bạn dùng thẳng website này trên điện thoại.** Mọi chức năng đều có: tìm sách, hỏi đáp, đăng ký mượn, xem hạn trả.\n\n'
        'Muốn mở nhanh, bạn chọn **Thêm vào màn hình chính** trong menu của trình duyệt.',
        ['Bạn làm được gì?', _BORROW], topics=()),
    _entry(
        r'^(?!.*\b(?:tra|muon|nhan|lay)\b).*\b(?:sach|cuon|quyen|tai lieu)\b.* (?:nam |co |con )?(?:o|tai) co so (?:\d|nao|khac)(?: (?:co|con|khong|ko|k|vay|a))*$',
        '**Website chưa ghi sách nằm ở cơ sở nào.** Số bản trên thẻ sách là tổng của cả thư viện.\n\n'
        f'Bạn xem ký hiệu xếp giá trên OPAC, hoặc hỏi trước khi đến:\n{CONTACT_LINES}',
        ['Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?', 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        r'\b(?:muon|lay|nhan|chuyen)\b.*\b(?:sach|cuon|tai lieu)\b.*\b(?:co so khac|giua cac co so|lien co so|tu co so \d)\b|^(?!.*\btra\b).*\b(?:nhan|lay|muon) (?:sach )?(?:o|tai) co so \d (?:co )?(?:duoc|dc) (?:khong|ko|k)$|\bco so \d\b.*\bmuon\b.*\bco so \d\b',
        '**Mình chưa xác nhận được việc mượn hoặc chuyển sách giữa các cơ sở.** Mã phiếu không ghi cơ sở giữ sách, nên bạn hỏi trước để khỏi đi nhầm.\n\n'
        f'{_ASK}\n\nKhi hỏi, bạn cho biết tên sách và cơ sở muốn nhận.',
        ['Thư viện UTH ở đâu?', 'Trả sách ở cơ sở khác được không?'], 'needs_confirmation'),
    _entry(
        r'^(?:(?:ban|bot|chatbot|thong tin|cau tra loi|noi dung|cua|nay|do) )*(?:tra loi |lay (?:thong tin )?|noi |biet )*(?:dua vao|dua tren|lay tu|tu|o) (?:dau|nguon nao|nhung gi|cai gi)(?: (?:ra|vay|the|co dung khong))*$'
        r'|^(?:(?:thong tin|cau tra loi|nhung gi|loi)(?: (?:cua|ma))? ?(?:ban|bot|chatbot|nay)?(?: (?:noi|dua ra|cung cap))?|ban|chatbot) (?:co )?(?:dung|chinh xac|tin duoc|dang tin|tin cay|chinh thuc)(?: (?:khong|ko|k|chua|khong vay))*$'
        r'|^(?:co )?(?:nen )?tin (?:ban|chatbot|bot)(?: (?:duoc|dc))? (?:khong|ko|k)$',
        '**Mình trả lời từ hướng dẫn thư viện đã duyệt và danh mục sách.** Dưới mỗi câu trả lời có nguồn và ngày kiểm tra để bạn mở đối chiếu.\n\n'
        f'Mình vẫn có thể nhầm. Với phí, hạn trả hay thẻ, bạn hỏi thêm thủ thư:\n{CONTACT_LINES}',
        ['Bạn làm được gì?', _STAFF], topics=()),
    _entry(
        r'^(?:(?:toi|minh|em|muon|cach|lam sao|de|co the|cho) )*(?:xoa|dep|huy) (?:het |toan bo |tat ca )?(?:lich su |doan |cuoc |noi dung )?(?:chat|tro chuyen|hoi thoai|tin nhan|hoi dap|lich su)(?: (?:nay|cu|cua|toi|minh|em|voi|ban|chatbot|chat|o dau|the nao|lam sao|duoc|khong|di))*$',
        '**Đã đăng nhập**, bạn xem mục **Trò chuyện gần đây** ở cột bên trái và bấm biểu tượng thùng rác cạnh cuộc trò chuyện cần xóa.\n\n'
        'Chưa đăng nhập thì website không lưu lịch sử vào tài khoản nào. Bạn bấm **Cuộc trò chuyện mới** để bắt đầu lại.',
        ['Muốn xóa tài khoản thì làm sao?', 'Bạn làm được gì?'], topics=()),
    _entry(
        rf'^(?:(?:{_WHO}|co the|co|muon) )*tra (?:sach |tai lieu )?(?:som|truoc(?: han| ngay)?)(?: (?:han|tra|vai|may|mot|\d+|ngay|sach))*(?: (?:co )?(?:duoc|dc|sao|mat phi|bi phat|bi gi))*(?: (?:khong|ko|k))?$',
        '**Được, và không mất phí.** Bạn mang sách và thẻ đến quầy trong giờ phục vụ, đọc mã phiếu cho thủ thư.\n\n'
        'Trả xong, phiếu chuyển sang **Đã trả** và bạn mượn thêm được cuốn khác.',
        ['Trả sách ở đâu?', _LOANS]),
    _entry(
        r'^muon sach cho (?:ca )?(?:nhom|lop)(?: \w+)? duoc khong$',
        '**Được, nhưng mỗi phiếu mượn đứng tên một tài khoản.** Người đứng tên giữ tối đa 5 cuốn, chịu hạn trả và phí trễ hạn nếu có.\n\n'
        '- **Nhóm cần nhiều bản:** mỗi bạn đăng ký một bản bằng tài khoản của mình.\n- **Nhóm học chung một bản:** một bạn đăng ký, cả nhóm cùng đọc.\n\n'
        f'Cần số lượng lớn cho cả lớp, bạn hỏi thư viện trước:\n{CONTACT_LINES}',
        ['Mượn tối đa mấy cuốn?', _BORROW, 'Có thể đặt phòng học nhóm trong thư viện qua chatbot không?'], 'needs_confirmation'),
    _entry(
        r'^cuu sinh vien\b.*\b(?:thu vien|muon|doc)\b.*\b(?:khong|ko|chu|duoc khong)$',
        '**Bạn hỏi thư viện trước khi đến.** Nội quy ghi thư viện phục vụ người đang học tập, làm việc tại trường. Trang Thư viện điện tử ghi thư viện phục vụ cả cá nhân ngoài trường có nhu cầu.\n\n'
        f'Mình chưa có quy định riêng cho cựu sinh viên về việc vào đọc hay mượn về.\n{CONTACT_LINES}',
        ['Người ngoài trường có dùng dịch vụ của thư viện được không?', 'Đọc sách online ở đâu?'], 'needs_confirmation'),
    _entry(
        r'^tra sach qua buu dien\b',
        '**Mình chưa có thông tin đã xác nhận về trả sách qua bưu điện.** Thư viện ghi nhận trả tại quầy mượn–trả, nên bạn hỏi trước khi gửi:\n'
        f'{CONTACT_LINES}\n\nSách chưa quá hạn thì bạn gia hạn được 1 lần trong mục **Sách đang mượn**.',
        ['Gia hạn sách thế nào?', 'Nhờ bạn trả sách hộ được không?'], 'needs_confirmation'),
    _entry(
        r'^sang ten phieu muon\b',
        '**Website chưa có cách sang tên phiếu mượn.** Phiếu đứng tên bạn, nên hạn trả và phí trễ hạn vẫn tính cho bạn.\n\n'
        '1. Bạn trả sách tại quầy.\n2. Khi thẻ sách hiện còn bản, bạn của bạn đăng ký mượn bằng tài khoản riêng.',
        ['Trả sách ở đâu?', _BORROW], topics=()),
    _entry(
        r'^muon sach co can tai khoan khong$',
        '**Có, nếu bạn đăng ký mượn trên website.** Tìm sách và hỏi đáp thì không cần đăng nhập.\n\n'
        '1. Bấm **Đăng nhập** ở góc trên, rồi chọn **Đăng ký** để tạo tài khoản.\n2. Mở thẻ sách và bấm **Đăng ký mượn**.\n3. Mang thẻ bạn đọc đến quầy để nhận sách.',
        ['Đăng ký tài khoản thế nào?', _BORROW], topics=()),
    _entry(
        r'\b(?:thung|hop|tu) (?:tra|nhan|bo) sach\b|\btra sach (?:ngoai gio|buoi toi|ban dem|sau gio|tu dong)\b',
        '**Bạn trả sách tại quầy trong giờ phục vụ**, để thủ thư ghi nhận ngay. Mình chưa có thông tin đã xác nhận về hộp trả sách ngoài giờ.\n\n'
        f'Không kịp trước hạn, bạn gọi thư viện:\n{CONTACT_LINES}',
        ['Thư viện mở cửa lúc mấy giờ?', 'Gia hạn sách thế nào?'], 'needs_confirmation'),
    _entry(
        r'\btra (?:truoc )?(?:1|mot|2|hai|tung|bot|vai|may) (?:cuon|quyen|phan)(?: (?:truoc|mot|thoi|le))*(?: (?:co )?(?:duoc|dc))? (?:khong|ko|k)$|^(?:co )?phai tra (?:het )?(?:cung luc|mot luc|mot lan)\b',
        '**Được. Mỗi cuốn có mã phiếu và hạn trả riêng.** Bạn trả cuốn nào trước cũng được, các cuốn còn lại giữ nguyên hạn.',
        [_LOANS, 'Trả sách ở đâu?'], topics=()),
    _entry(
        rf'^(?:(?:neu|khi|ma|{_WHO}|can|tim|thay|cuon|quyen|sach|nay|do|muon|dinh|tai lieu|giao trinh) )*(?:dang |da |bi |deu |duoc )*(?:(?:co )?(?:nguoi|ban|sinh vien|ai)(?: (?:khac|ta|do))? (?:dang |da |lay |dang ky )*muon|(?:duoc |bi )?muon (?:het|mat)|het (?:ban|sach|hang|cuon|sach giay|ban giay)|khong con (?:ban|cuon|sach)(?: nao)?)'
        rf'(?: (?:giay|roi|mat|het|truoc|nua|de muon))*(?: (?:thi )?(?:{_HOW}|(?:co )?(?:dat|giu|dat giu|dat truoc|giu cho|dat cho|cho|doi)(?: (?:truoc|cho|giu|sach|den luot))*(?: (?:co )?(?:duoc|dc))? {_NO}|bao gio (?:co|tra)|khi nao (?:co|tra)))?$'
        rf'|^(?:(?:{_WHO}|co|the|muon|cho|duoc) )*(?:dat truoc|dat giu|giu cho|giu truoc|dat cho|xep hang|cho)(?: (?:cho|cuon|quyen|truoc))* (?:sach|cuon sach)(?: (?:dang|da|co|nguoi|khac|bi|duoc|muon|het|ban|roi))+(?: (?:co )?(?:duoc|dc))?(?: (?:{_NO}|{_HOW}))?$',
        '**Hết bản giấy thì website chưa cho đăng ký, và chưa có danh sách chờ.** Bạn có ba cách:\n\n'
        '1. Mở lại thẻ sách sau vài ngày. Có người trả là nút **Đăng ký mượn** dùng lại được.\n'
        '2. Tìm ấn bản khác hoặc tài liệu số cùng chủ đề. Nhắn tên môn học, mình tìm giúp.\n'
        f'3. Hỏi thủ thư ngày sách dự kiến về:\n{CONTACT_LINES}',
        [_BORROW, 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'], topics=()),
    _entry(
        r'\b(?:chup(?: hinh| anh| lai)?|scan|sao chep|copy|chep)\b.*\b(?:luan van|khoa luan|sach|tai lieu|giao trinh|do an|pdf)\b',
        'Mình chưa có quy định đã xác nhận về chụp ảnh hay sao chép tài liệu của thư viện. Tài liệu có bản quyền, nên bạn hỏi thủ thư trước khi chụp hoặc sao chép.\n\n'
        f'Dùng ý trong bài viết, bạn nhớ ghi trích dẫn. {_ASK}',
        ['Trích dẫn tài liệu theo APA thế nào?', 'Luận văn mượn về nhà được không?'], 'needs_confirmation'),
    _entry(
        r'\b(?:mat khau|password|pass) (?:cua |mo |de mo )?(?:file|tep|pdf|tai lieu|ebook)\b',
        '**Mình không có mật khẩu của tệp tài liệu.** Tệp ở Thư viện số cần đăng nhập và mỗi tài liệu có quyền xem riêng.\n\n'
        f'Bạn gửi tên hoặc liên kết tài liệu cho thư viện để được kiểm tra quyền:\n{CONTACT_LINES}',
        ['Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'], 'needs_confirmation'),
    _entry(
        r'\b(?:giam doc|truong phong|pho giam doc|quan ly|phu trach|nguoi dung dau)\b.*\b(?:thu vien|lic)\b.*\b(?:la ai|ten gi|ai)\b|\bai (?:la )?(?:giam doc|quan ly|phu trach|dung dau) (?:thu vien|lic)\b|\bbao nhieu (?:nhan vien|thu thu|can bo)\b|\bten (?:cac |cua )?(?:thu thu|nhan vien)\b',
        f'Mình chưa có thông tin đã xác nhận về nhân sự của thư viện.\n\n{_ASK}',
        ['Tôi muốn gặp thủ thư', 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        r'\bthu vien\b.*\b(?:nhan|can|co) (?:cong tac vien|tinh nguyen vien|nhan vien moi|thuc tap sinh)\b|\b(?:tuyen(?: dung)?|lam them|(?:xin|muon|dang ky|duoc) lam viec|xin viec|thuc tap|cong tac vien|tinh nguyen(?: vien)?|part ?time)\b.*\b(?:o|tai|cua|cho) ?(?:thu vien|lic)\b|\b(?:tuyen|dang ky lam) (?:cong tac vien|tinh nguyen vien|sinh vien)\b.*\bthu vien\b|\bthu vien\b.*\b(?:tuyen|can) (?:cong tac vien|sinh vien|nguoi|nhan vien|tinh nguyen vien)\b'
        r'|\b(?:su kien|workshop|hoi thao|toa dam|trien lam|cuoc thi|cau lac bo|clb)\b.*\b(?:thu vien|lic|doc sach)\b(?! so)|\bthu vien\b.*\b(?:su kien|workshop|cuoc thi|clb|cau lac bo)\b'
        r'|^(?!.*\b(?:tim|cuon|quyen|sach (?:ve|ten)|giao trinh)\b).*(?:\b(?:cau lac bo|clb) (?:(?:ban )?doc |yeu )?sach\b|\b(?:tuan le|ngay hoi|hoi cho|phien cho) (?:doc )?sach\b|(?<!xa )\bhoi sach\b|\bngay (?:doc )?sach (?:viet nam|the gioi|va van hoa)\b)',
        'Mình chưa có thông tin đã xác nhận về tuyển người, câu lạc bộ hay sự kiện của thư viện. Bạn xem mục tin tức ở https://lic.ut.edu.vn/.\n\n'
        f'{_ASK}',
        [_STAFF, 'Thư viện mở cửa lúc mấy giờ?'], 'needs_confirmation'),
    _entry(
        r'^(?!.*\b(?:thanh toan|phi|phat|vnpay|dong|nop|momo|ngan hang|chuyen khoan|sach ve|tai lieu ve)\b).*\b(?:ma qr|qr code|quet qr|qr)\b',
        'Mình chưa có thông tin đã xác nhận về mã QR dán trên sách hoặc ở thư viện.\n\n'
        'Để xem thông tin một cuốn, bạn nhắn tên sách cho mình. Để mượn, bạn bấm **Đăng ký mượn** trên thẻ sách, không cần quét mã.',
        ['Cách tìm sách thế nào?', _BORROW, _STAFF], 'needs_confirmation'),
    _entry(
        r'\b(?:may gio|khi nao|luc nao|gio nao|ngay nao|thoi gian nao|buoi nao)\b.*\b(?:vang|vang nguoi|vang nhat|it nguoi|dong nguoi|dong nhat|dong sinh vien)$|\b(?:thu vien|phong doc)\b.*\b(?:vang|it nguoi|dong nguoi|dong nhat)(?: nhat)? (?:vao )?(?:luc nao|may gio|khi nao|gio nao|buoi nao|ngay nao)\b',
        'Mình chưa có số liệu về lượng người ở thư viện theo giờ, nên không đoán giờ vắng cho bạn.\n\n'
        f'Bạn gọi trước khi đến để hỏi tình hình chỗ ngồi:\n{CONTACT_LINES}',
        ['Thư viện mở cửa lúc mấy giờ?', 'Thư viện UTH ở đâu?'], 'needs_confirmation'),
    _entry(
        r'^(?!.*\b(?:tim|goi y|muon)\b).*\bsach tham khao\b.*\bgiao trinh\b.*\b(?:khac|giong|phan biet)\b|^(?!.*\b(?:tim|goi y|muon)\b).*\bgiao trinh\b.*\bsach tham khao\b.*\b(?:khac|giong)\b'
        r'|\bphan biet (?:giao trinh|sach tham khao)\b.*\b(?:giao trinh|sach tham khao)\b|^(?:giao trinh|sach tham khao) (?:khac|giong) (?:gi |voi |the nao )*(?:giao trinh|sach tham khao)\b',
        '**Giáo trình là sách chính của môn học, sách tham khảo dùng để đọc thêm.**\n\n'
        '- **Giáo trình:** soạn theo chương trình của môn, học theo từng chương.\n'
        '- **Sách tham khảo:** đào sâu hoặc mở rộng một phần, dùng khi làm bài tập, tiểu luận, đồ án.\n\n'
        'Bạn nhắn tên môn, mình tìm cả hai loại cho bạn.',
        ['Tìm giáo trình kinh tế vi mô', 'Tìm sách tham khảo kinh tế vi mô'], topics=()),
    _entry(
        r'^(?:(?:huong dan|cam nang|la|em|minh|toi|danh cho|cho|ban) )*tan sinh vien(?: (?:k\d+|khoa \d+|uth|moi|nam nhat))*(?: (?:thi |can |nen |phai )*(?:lam gi|biet gi|bat dau tu dau|chuan bi gi)(?: (?:o|voi|khi den|de dung) (?:thu vien|truong))?)?$'
        r'|^(?:(?:em|minh|toi) )?(?:lan dau|chua bao gio|moi)(?: tien)? (?:den|toi|vao|di|dung|su dung) thu vien(?: (?:thi |can |nen |phai )*(?:lam gi|the nao|biet gi|chuan bi gi|lam sao|mang gi))?$',
        '**Chào mừng bạn đến thư viện!** Bạn làm bốn việc sau:\n\n'
        '1. Mang **thẻ sinh viên** khi đến phòng đọc hoặc quầy mượn–trả.\n'
        '2. Tạo tài khoản trên website: bấm **Đăng nhập**, chọn **Đăng ký**.\n'
        '3. Tìm sách ở **Tra cứu tài liệu** hoặc nhắn tên môn học cho mình, rồi bấm **Đăng ký mượn**.\n'
        '4. Đến quầy nhận sách và trả đúng hạn ghi trong **Sách đang mượn**.',
        ['Thư viện UTH ở đâu?', 'Được mượn tối đa mấy cuốn?', 'Thư viện mở cửa lúc mấy giờ?']),
)


_FINDS_BOOKS = re.compile(r'(?:(?:tim|kiem|goi y|cho|co|xin|can|muon|thu vien|toi|minh|em|nhung|cac|vai|may) )*(?:sach|giao trinh|tai lieu|cuon|quyen|luan van|khoa luan|do an) (?:ve|noi ve|viet ve|day|mon|hoc|lien quan)\b')


def common_reply(q):
    """The answer for a normalized question, or None."""
    if len(q) > 160 or _FINDS_BOOKS.match(q):
        return None
    return next((answer for pattern, answer in _ENTRIES if pattern.search(q)), None)
