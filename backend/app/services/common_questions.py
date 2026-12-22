"""Questions readers ask often that no published library page answers word for word.

Each entry says what this website does, or says plainly that the rule is not confirmed and who to ask.
"""
import re

from .reader_help import CONTACT_LINES, Help

_CONTACT = ('LIC UTH — Liên hệ', 'https://lic.ut.edu.vn/lien-he/')
_HOURS = ('hours_contact',)
_WHO = r'(?:toi|minh|em|e|ban|sinh vien|sv)'
_NO = r'(?:khong|ko|k|chua)'
_HOW = r'(?:sao|lam sao|lam gi|the nao|nhu the nao|kieu gi|phai lam sao|o dau|ra sao)'
_BORROW = 'Mượn sách trên website thế nào?'
_LOANS = 'Tôi đang mượn những sách nào?'
_STAFF = 'Tôi muốn gặp thủ thư'
_ASK = f'Bạn hỏi thư viện để chắc chắn:\n{CONTACT_LINES}'


def _entry(pattern, answer, suggestions, status='answered', topics=_HOURS):
    return re.compile(pattern), Help(answer, status, (_CONTACT,), topics, suggestions)


# The first match decides. `^…$` patterns cover the whole question; the others look for words nothing else uses.
_ENTRIES = (
    _entry(
        rf'^(?:(?:{_WHO}|tai|vi|web|website|bi|sao) )*(?:{_NO} (?:the )?(?:dang nhap|vao|login|log in)(?: (?:duoc|dc))?(?: (?:tai khoan|vao web|web|website|acc|vao tai khoan))*'
        rf'|(?:dang nhap|login|log in)(?: (?:web|website|tai khoan|vao))* (?:{_NO}|bi loi|loi|that bai)(?: (?:duoc|dc|vao|roi))*)(?: (?:thi )?{_HOW})?$',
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
        rf'^(?:(?:{_WHO}|cuu|muon|can|co|the|lam sao|cach|de|hoi) )*(?:tang|quyen gop|hien tang|quyen tang|bieu|cho lai|ban lai|thanh ly|pass lai) (?:(?:lai|mot|it|vai|may|so) )*'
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
        r'\b(?:giay|don|phieu|xac nhan|chung nhan|thu tuc)\b.*\b(?:khong|het|chua) (?:con )?(?:no|muon) (?:sach|thu vien|tai lieu|phi)\b|\b(?:thanh toan|quyet toan) (?:thu vien|sach)\b.*\b(?:ra truong|tot nghiep)\b'
        r'|\b(?:ra truong|tot nghiep)\b.*\b(?:tra (?:het )?sach|thu tuc)\b.*\bthu vien\b',
        '**Trước hết bạn trả hết sách và đóng phí còn nợ.** Mở mục **Sách đang mượn** để kiểm tra: không còn phiếu nào và phí bằng 0 là xong phần của website.\n\n'
        f'Mình chưa có thủ tục đã xác nhận về giấy xác nhận không nợ sách khi ra trường. Bạn hỏi khoa hoặc thư viện, mang theo thẻ:\n{CONTACT_LINES}',
        [_LOANS, 'Tôi đang nợ bao nhiêu phí?', 'Thư viện mở cửa lúc mấy giờ?'], 'needs_confirmation'),
    _entry(
        r'\b(?:huy|khoa|ngung|dong|tra lai) the (?:thu vien|ban doc)\b|\bthe (?:thu vien|ban doc)\b.*\b(?:dung (?:duoc|den|toi)|co (?:thoi )?han|co (?:gia tri|hieu luc)|het han)\b.*\b(?:bao lau|may (?:nam|thang)|bao nhieu (?:nam|thang)|khi nao|bao gio)\b'
        r'|\b(?:chuyen truong|nghi hoc|bao luu|thoi hoc)\b.*\b(?:the|sach|thu vien)\b',
        f'Mình chưa có quy định đã xác nhận về thời hạn dùng thẻ, hủy thẻ hay chuyển trường. Trước khi làm thủ tục, bạn trả hết sách và đóng phí còn nợ.\n\n{_ASK}',
        ['Vào thư viện UTH cần thẻ gì?', _LOANS], 'needs_confirmation'),
    _entry(
        rf'^(?:(?:{_WHO}|lo|lam|da|vua|bi|dang ky) )*(?:muon|dang ky|dat|lay)(?: muon)? nham(?: (?:sach|cuon|quyen|cuon sach|roi|khac|quyen sach))*(?: (?:thi )?{_HOW})?$',
        '**Chưa nhận sách thì bạn tự hủy được.** Mở **Sách đang mượn**, chọn **Hủy đăng ký** ở cuốn đó, rồi đăng ký cuốn đúng.\n\n'
        'Đã nhận sách, bạn mang sách và thẻ đến quầy để trả, sau đó mượn cuốn khác. Trả trong hạn thì không mất phí.',
        ['Muốn hủy đăng ký mượn thì làm sao?', 'Trả sách ở đâu?'], topics=()),
    _entry(
        r'^(?:(?:sao|trang|cai|may) )*(?:web|website|trang web|trang nay|he thong|chatbot)(?: (?:nay|thu vien|cua|truong|dang|bi|sao|load|chay|vao|qua|lag|lai))* (?:loi|cham|lag|sap|treo|khong vao duoc|khong load(?: duoc)?|do|giat|trang)(?: (?:roi|qua|the|vay|ha|a|hoai|mai|khong|co))*$'
        r'|^(?:(?:khong|ko) (?:vao|mo) duoc (?:web|website|trang web|trang nay))(?: (?:thu vien|nua|roi))*$',
        '**Bạn thử tải lại trang trước.** Vẫn lỗi thì làm lần lượt:\n\n'
        '1. Kiểm tra mạng, hoặc đổi giữa wifi và 4G.\n2. Mở trang trong cửa sổ ẩn danh hoặc trình duyệt khác.\n3. Đăng xuất rồi đăng nhập lại.\n\n'
        f'Chưa được nữa, bạn chụp màn hình và báo thư viện:\n{CONTACT_LINES}',
        [_STAFF, 'Hướng dẫn tra cứu OPAC'], topics=()),
    _entry(
        r'^(?:(?:thu vien|truong|uth|ben|minh|web|website) )*(?:co )?(?:app|ung dung)(?: (?:nao|dien thoai|di dong|mobile|android|ios|iphone|rieng|thu vien|cua|truong|tren|cho|uth))*(?: (?:co|khong|ko|k|chua|o dau|ten gi))*$'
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
        rf'^(?:(?:{_WHO}|co the|co|muon) )*tra (?:sach |tai lieu )?(?:som|truoc(?: han| ngay)?)(?: (?:han|tra|vai|may|mot|\\d+|ngay|sach))*(?: (?:co )?(?:duoc|dc|sao|mat phi|bi phat|bi gi))*(?: (?:khong|ko|k))?$',
        '**Được, và không mất phí.** Bạn mang sách và thẻ đến quầy trong giờ phục vụ, đọc mã phiếu cho thủ thư.\n\n'
        'Trả xong, phiếu chuyển sang **Đã trả** và bạn mượn thêm được cuốn khác.',
        ['Trả sách ở đâu?', _LOANS]),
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
        r'\b(?:tuyen(?: dung)?|lam them|(?:xin|muon|dang ky|duoc) lam viec|xin viec|thuc tap|cong tac vien|tinh nguyen(?: vien)?|part ?time)\b.*\b(?:o|tai|cua|cho) ?(?:thu vien|lic)\b|\b(?:tuyen|dang ky lam) (?:cong tac vien|tinh nguyen vien|sinh vien)\b.*\bthu vien\b|\bthu vien\b.*\b(?:tuyen|can) (?:cong tac vien|sinh vien|nguoi|nhan vien|tinh nguyen vien)\b'
        r'|\b(?:su kien|workshop|hoi thao|toa dam|trien lam|cuoc thi|cau lac bo|clb)\b.*\b(?:thu vien|lic|doc sach)\b(?! so)|\bthu vien\b.*\b(?:su kien|workshop|cuoc thi|clb|cau lac bo)\b|^(?:co )?(?:cau lac bo|clb) (?:doc )?sach(?: (?:khong|nao))*$',
        'Mình chưa có thông tin đã xác nhận về tuyển người, câu lạc bộ hay sự kiện của thư viện. Bạn xem mục tin tức ở https://lic.ut.edu.vn/.\n\n'
        f'{_ASK}',
        [_STAFF, 'Thư viện mở cửa lúc mấy giờ?'], 'needs_confirmation'),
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
