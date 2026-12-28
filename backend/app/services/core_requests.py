"""The everyday requests at the library, however the question around them is put.

"Mượn sách về nhà kiểu gì", "hủy phiếu mượn thì ở đâu", "lập tài khoản cần gì": the request comes first, then how, where, when, what it costs or
whether it can be done. Each request is written once here and works with every such ending.
"""
import re

_WHO = r'(?:toi|minh|em|e|to|tui|tao|ban|anh|chi|sinh vien|sv)'
_BEFORE = rf'(?:(?:{_WHO}|muon|can|dinh|tinh|gio|bay gio|lan dau|lo|xin|neu|khi|de|cach|lam sao|huong dan|di|den|(?:khong|chua|ko|k) (?:biet|ro)) )*?'
_LINK = r'(?:(?:thi|o|tai|cho|co|nen|se|duoc|lam|nhu|la|theo|bang|qua|phai|can|nam|vay|minh|em|toi|di|den) )*'
_HOW = rf'{_LINK}(?:the nao|ra sao|sao|kieu gi|cach nao|cach gi|(?:nhung |cac )?(?:buoc|thu tuc|giay to|dieu kien) (?:nao|gi)|(?:lam|can|phai|can co|can nhung)(?: nhung)? gi)'
_WHERE = rf'{_LINK}(?:dau|cho nao|quay nao|noi nao|muc nao|trang nao|web nao)'
_IF = r'(?:(?:thi|co|van|con|online|tren web|qua web|gio) )*(?:duoc|dc|co)(?: (?:khong|ko|k|hong|hok|chua|kg))'
_COST = r'(?:(?:thi|co|phai|het|ton|mat|bi|dong) )*(?:tien|phi|bao nhieu tien|bao nhieu|nhieu tien)(?: (?:khong|ko|k|hong))?'
_TIME = r'(?:(?:thi|mat|trong|duoc|them|giu|toi da|khoang|den|toi) )*(?:bao lau|(?:may|bao nhieu) (?:ngay|tuan|lan|hom)|khi nao|bao gio)(?: (?:thi|xong|co|duoc))*'
_ANY = rf'(?:{_HOW}|{_WHERE}|{_IF}|{_COST}|{_TIME})'
_BRING = (r'(?:(?:thi|o|tai|thu vien|phai|can|co|se|nen|minh|em) )*(?:(?:mang|dem|chuan bi|dua|cam|xuat trinh|co)(?: (?:theo|di|den|san))* (?:gi|cai gi|nhung gi|the gi|giay to gi|giay to nao)'
          r'|giay to (?:gi|nao)|(?:mang |dem |dua |xuat trinh )?the(?: (?:thu vien|sinh vien|ban doc))?(?: (?:khong|ko|k|hong)))')
_THESIS = r'(?:(?:luan van|do an|khoa luan|luan an)(?: (?:tot nghiep|thac si|tien si))?|bao cao (?:tot nghiep|thuc tap))'
_PASSWORD = r'(?:mat khau|mk|pass|password)'
_CARD = r'the(?: (?:thu vien|ban doc|muon sach))'
_NO = r'(?:khong|ko|k|hong|hok|chua)'
_BOOK = r'(?:sach|giao trinh|tai lieu|(?:cuon|quyen)(?: sach)?(?: (?:do|nay|kia|ay))?)'
# "Cuốn đó ở kệ nào" is about one book: its own record answers.
_ANY_BOOK = r'(?:sach|giao trinh|tai lieu|(?:mot )?(?:cuon|quyen) sach)'
_AFTER_FINE = (rf'(?:(?:thi|co|con|van|{_WHO}) )*(?:bi (?:gi|sao|phat gi|khoa)(?: {_NO})?|sao(?: {_NO})?|anh huong gi(?: {_NO})?|(?:cho )?(?:muon|gia han|dang ky)(?: (?:sach|tiep|them|muon|nua))*(?: (?:duoc|dc))? {_NO}'
               rf'|(?:duoc|dc) (?:muon|gia han|dang ky)(?: (?:sach|tiep|them|muon|nua))* {_NO})')
_RESERVED = rf'(?:da )?(?:dang k[iy](?: muon)?|dat(?: muon)?)(?: {_BOOK})?(?: online| tren web)? (?:roi|xong)(?: (?:thi|{_WHO}|ma))*'
_GONE = rf'{_BOOK}(?: (?:da|bi|deu))* (?:het(?: (?:sach|ban|ban in|ban giay|ban muon|hang))?(?: roi)?|(?:dang )?co (?:nguoi|ban)(?: khac)? muon(?: (?:mat|het|roi))*|(?:bi |duoc |cho )?muon het(?: roi)?|bi (?:nguoi|ban) (?:khac|ta) (?:lay|muon|dang ky)(?: (?:mat|truoc|het|roi))*)(?: thi)?'
_PATRON = (r'(?:sinh vien|sv|giang vien|giao vien|gv|thay co|can bo|nhan vien|vien chuc|hoc vien|nghien cuu sinh|thinh giang|nguoi hoc|sinh vien he|he)'
           r'(?: (?:truong|uth|minh|cua truong|cao hoc|thinh giang|nam (?:nhat|hai|ba|cuoi|[1-5])|(?:he |lop )?(?:tu xa|vua (?:hoc|lam) vua (?:hoc|lam)|tai chuc|lien thong|van bang (?:2|hai)|chat luong cao|quoc te|cao dang|dai hoc|chinh quy|ngan han|buoi toi)))*')
_FRIEND = r'(?:ban|ban be|ban cung lop|dua ban|nguoi khac|nguoi nha|nguoi quen|bo me|anh chi|em gai|em trai)'

_DAMAGED = (rf'(?:{_ANY}|(?:(?:thi|co|phai|bi|se|can|{_WHO}) )*(?:(?:den|phat|boi thuong|bi gi|den tien|tru tien)(?: (?:tien|bao nhieu|the nao|sao|ra sao))*(?: {_NO})?|sao {_NO}))')
_NO_CARD = 'Quên mang thẻ thì có mượn sách được không?'
_RETURN_SOME = 'Trả từng cuốn được không?'
_RETURN_BY_FRIEND, _RETURN_ELSEWHERE = 'Nhờ bạn trả sách hộ được không?', 'Trả sách ở cơ sở khác được không?'

_REQUESTS = tuple((re.compile(rf'^{_BEFORE}(?:{pattern})(?: (?:a|ad|vay|the|nhi|nhe|ha|day))*$'), question) for pattern, question in (
    # "Sách điện tử" is an e-book, "điện tử công suất" is a subject.
    (r'(?:(?:tim|co|goi y|cho|can) )*(?:sach|tai lieu|giao trinh) dien tu cong suat(?: (?:khong|nao))*', 'Tìm sách về điện tử công suất'),
    (r'(?:(?:tim|co|goi y|cho|can) )*(?:sach|tai lieu|giao trinh) dien tu vien thong(?: (?:khong|nao))*', 'Tìm sách về điện tử viễn thông'),
    (rf'(?:muon|lay|nhan|dang ky muon) (?:sach|giao trinh|tai lieu)(?: (?:da dang ky|dang ky|da dat|da dang ky muon|ve nha|ve|tai quay))* {_BRING}', 'Mượn sách cần mang gì?'),
    (rf'(?:dang ky )?muon (?:sach|giao trinh|tai lieu|mot cuon sach|cuon sach)(?: (?:ve nha|ve|tren web|tren website|qua web|online|tren mang|o thu vien|cua thu vien|o truong))* (?:{_HOW}|{_WHERE})',
     'Mượn sách trên website thế nào?'),
    (rf'(?:dang ky )?muon (?:sach|giao trinh|tai lieu)(?: (?:ma|nhung|thi|lan dau|o thu vien|cua thu vien|{_WHO}))* (?:khong|chua|ko|k) (?:biet|ro)(?: (?:la|phai|nen|can|minh|em))* (?:cach|bat dau|lam|the nao|sao|dau)(?: \w+){{0,5}}', 'Mượn sách trên website thế nào?'),
    (rf'(?:(?:da|dang|moi) )*(?:muon|giu|co) (?:\d{{1,2}}|mot|hai|ba|bon|may) (?:cuon|quyen)(?: sach)?(?: (?:roi|thi|gio|ma|dang muon|chua tra|co|con|duoc|{_WHO}))* (?:muon|dang ky|lay)(?: (?:them|tiep|nua|sach|cuon|quyen|khac|moi|\d))+(?: (?:duoc|dc))?(?: nua)?(?: {_NO})', 'Mượn tối đa mấy cuốn?'),
    (rf'muon (?:sach|giao trinh|tai lieu)(?: (?:de|ma|cho))* (?:lam|viet|phuc vu)(?: (?:bai|cai|mot))* (?:{_THESIS}|tieu luan|bao cao|bai tap lon|de tai|nghien cuu)(?: (?:thi|co|the|duoc|muon|toi da|nhieu nhat|{_WHO}))* (?:may|bao nhieu) (?:cuon|quyen)(?: sach)?', 'Mượn tối đa mấy cuốn?'),
    (rf'muon(?: (?:sach|tai lieu|giao trinh))? (?:tham khao|ngoai van|nuoc ngoai|tieng anh|giao trinh|chuyen nganh)(?: (?:thi|co|duoc|dc|mang|dem))* ve(?: nha)?(?: (?:duoc|dc))? {_NO}', 'Mượn sách về nhà được không?'),
    (r'(?:sach|tai lieu|giao trinh) (?:ky thuat|kinh te|van hoc|ngoai ngu|luat|tham khao|giao trinh|ngoai van|tieng anh|tieng viet|cong nghe|toan|tin hoc|chinh tri|chuyen nganh|co khi|xay dung)(?: (?:thi|duoc|thuong))* (?:nam|de|xep|dat|o)(?: (?:o|tai|tren))* (?:ke|day|tang|khu|phong) (?:nao|may)', 'Tìm sách trên kệ thế nào?'),
    (rf'(?:doi|thay|sua|cap nhat|chinh)(?: (?:lai|moi))? (?:so dien thoai|sdt|so dt|dien thoai|email|mail|gmail|ho ten|ten|thong tin|mssv|ma so sinh vien|dia chi)(?: (?:da|dang ky|cua|tren|trong|o|tai khoan|acc|web|website|ca nhan|minh|em|nhan vien))*(?: {_ANY})?', 'Đổi thông tin tài khoản ở đâu?'),
    (rf'(?:sach|cuon(?: sach)?|quyen(?: sach)?|tai lieu) {_WHO} (?:da |dang |moi |co )?muon(?: (?:hom|ngay|tuan|bua|luc|ve|truoc|nay|qua|kia|thu|roi|\d+))*(?: (?:thi|den|la))* (?:khi nao|bao gio|hom nao|ngay nao|luc nao)(?: (?:thi|la|moi|den))* (?:phai tra|tra|den han|het han|toi han)(?: (?:lai|sach))*', 'Tôi đang mượn những sách nào?'),
    (rf'(?:hom nay |luc nay )?muon (?:sach|tai lieu)(?: (?:o|tai) (?:thu vien|quay))? (?:duoc|dc) (?:chua|{_NO})', 'Mượn sách trên website thế nào?'),
    (rf'(?:tim|kiem|tra cuu|tim kiem) (?:sach|tai lieu|giao trinh|cuon sach)(?: (?:trong|o|tren|cua|tai|thu vien|web|website|truong|kho|nay))* (?:{_HOW}|{_WHERE})', 'Cách tìm sách thế nào?'),
    (rf'(?:huy|bo)(?: (?:dang ky|phieu|viec|yeu cau|lenh|dat))* (?:muon|dat|phieu)(?: sach)?(?: tren web| online)?(?: {_ANY})|(?:huy|bo)(?: (?:giup|gium|ho|dum|{_WHO}|dang ky|cai|muon))* phieu(?: (?:hoi nay|vua roi|nay|do|luc nay|moi dang ky|moi dat|muon|cua|{_WHO}|giup|gium|ho|di))+|(?:khong|ko|k) muon muon(?: (?:sach|cuon do|cuon nay|nua))+(?: {_ANY})?', 'Hủy đăng ký mượn thế nào?'),
    (rf'(?:quen|khong nho|mat|lay lai|dat lai|cap lai) {_PASSWORD}(?: (?:tai khoan|web|website|dang nhap|cu|roi|thu vien(?! so)))*(?: {_ANY})?', 'Quên mật khẩu thì làm sao?'),
    (rf'(?:doi|thay|sua) (?:lai )?{_PASSWORD}(?: (?:tai khoan|ban doc|web|website|moi))* (?:{_HOW}|{_WHERE}|{_IF})', 'Đổi mật khẩu thế nào?'),
    (rf'(?:dang ky|tao|lap|mo) (?:tai khoan|acc|account)(?: (?:moi|web|tren web|tren website|o day|website|nay))* {_ANY}', 'Đăng ký tài khoản thế nào?'),
    (rf'(?:xem|kiem tra|coi|check)(?: lai)? (?:(?:sach|cuon|phieu|nhung sach|danh sach)(?: (?:{_WHO}|da|dang))* muon|phieu muon|(?:han|ngay)(?: phai)? tra(?: sach)?)(?: cua {_WHO})?(?: (?:{_HOW}|{_WHERE}))',
     'Tôi đang mượn những sách nào?'),
    ((rf'(?:gia han(?: (?:them|sach|muon|cuon sach|sach dang muon|thoi gian muon))*|(?:keo dai|tang)(?: them)? (?:thoi gian|thoi han|han|ngay) (?:muon|tra)(?: sach)?|muon them (?:ngay|thoi gian)|(?<=xin )muon them'
     rf'|giu sach (?:them|lau hon)(?: (?:ngay|vai ngay|may ngay))?|giu them sach) (?:{_HOW}|{_WHERE}|{_IF}|{_TIME}|online {_IF})'), 'Gia hạn sách thế nào?'),
    (rf'(?:dat |dang ky |muon |thue |xin )?(?:phong (?:tu hoc|hoc nhom|hoc|nhom|thao luan)|cho hoc nhom)(?: (?:cua|o|tai|thu vien|truong))* {_ANY}', 'Có thể đặt phòng học nhóm trong thư viện qua chatbot không?'),
    (rf'(?:muon )?{_THESIS}(?: (?:thi|co|duoc|cho|muon|mang|dem|ve|nha|k[yi] tuc xa|cua thu vien|o thu vien))* (?:duoc|dc|ve|muon) (?:khong|ko|k|hong)', 'Luận văn có mượn về nhà được không?'),
    (rf'(?:tai|down|download) (?:sach|tai lieu|ebook|giao trinh|file sach|file)(?: (?:ve|mien phi|pdf|online|ve may|tren web))* {_ANY}|(?:xem|doc) (?:tai lieu so|ebook|sach dien tu) {_ANY}', 'Tìm tài liệu số và tải ebook thế nào?'),
    (rf'(?:(?:muon|can|de|cho|xin) )*in(?: (?:an|ra|giay|cuon|quyen|bai|file))* (?:{_THESIS}|bao cao|tieu luan|slide|bai tap lon)(?: (?:thi|o|tai|cua|{_WHO}|thu vien))* (?:{_WHERE}|{_HOW}|{_IF})', 'Thư viện có máy in, photocopy không?'),
    (rf'(?:(?:muon|can|de|cho|xin) )*(?:in|photo|photocopy)(?: (?:an|ra|mau|den trang|tai lieu|bai|giay))* (?:\d{{1,4}}|mot|may|vai|muoi) (?:trang|to|ban|mat)(?: (?:giay|mau|den trang|a[34]|thi|o|tai|trong|thu vien|truong|gia|tinh|la))* (?:{_COST}|(?:het |ton |mat )?nhieu)', 'Thư viện có máy in, photocopy không?'),
    (rf'(?:(?:nha|{_WHO}|dang|song|tro) )*(?:o|gan|tu|tai) (?:\w+ ){{1,5}}(?:thi )?(?:(?:nen|phai|can|co the|di|se) )*(?:toi|den|qua|ghe|ra|len|chon) (?:thu vien |thu vien o )?(?:co so|cs|cho|thu vien) nao(?: (?:cho gan|gan hon|gan nhat|tien|tien hon|thi tien|la gan nhat))*', 'Thư viện UTH ở đâu?'),
    (r'(?=.*\b(?:da |moi |vua )?tra(?: lai)?(?: (?:sach|cuon|xong|roi))+)(?:\w+ ){2,12}(?:web|website|he thong|tai khoan|app|trang|no) (?:\w+ )?(?:van|cu|con) (?:\w+ ){0,2}(?:hien|bao|ghi|de|thay|tinh)(?: (?:la|em|minh|toi|sach|con))* (?:dang muon|chua tra|qua han|tre han|muon)(?: \w+){0,4}', 'Em trả sách rồi mà vẫn báo quá hạn'),
    ((r'(?=.*\b(?:dat truoc|dat cho|giu cho|dang ky|dat|phieu)\b)(?=.*\bgiu\b)(?!.*\b(?:ngoi|phong|ban|tai khoan|the)\b)(?:(?:em|minh|toi|thu vien|website|web|sach|cuon|cuon sach|phieu|dat truoc|dat cho|dat|giu cho|dang ky|tren web|xong|roi|da|duoc|dc|thi|se|cho|giu|muon|truoc|den lay|lay) )+(?:trong )?(?:bao lau|(?:may|bao nhieu) (?:ngay|hom)|(?:toi|den) (?:khi nao|bao gio|ngay nao))'), 'Đăng ký mượn rồi không đến lấy thì sao?'),
    (r'(?:(?:moi|mot|1) )?(?:cuon|quyen|sach|cuon sach|quyen sach)(?: (?:muon|cho muon|giu|duoc|thi|trong|toi da))* (?:bao lau|(?:may|bao nhieu) (?:ngay|tuan))', 'Mượn sách được bao lâu?'),
    (rf'(?:muon|giu)(?: (?:sach|mot cuon|1 cuon|cuon sach))+ (?:(?:trong|duoc|khoang|hon|toi) )*(?:\d{{1,2}}|mot|hai|ba|bon|may|nua) (?:ngay|tuan|thang)(?: (?:{_IF}|(?:thi )?(?:co sao|bi gi|sao) {_NO}))', 'Mượn sách được bao lâu?'),
    ((rf'(?:(?:cho|xem|coi|hoi|gui|biet|ve|{_WHO}) )*(?:lich|thoi gian bieu)(?: (?:hoat dong|mo cua|lam viec|phuc vu|cua|tai|o|trong huong dan(?: su dung)?))* (?:thu vien|phong doc)(?: (?:truong|uth|minh))?'
     r'(?: (?:hom nay|ngay mai|tuan (?:nay|sau|toi)|(?:trong )?(?:thang|nam) (?:nay|sau|\d{1,4})|the nao|ra sao))*'), 'Thư viện mở cửa mấy giờ?'),
    (r'(?:thu vien|phong doc)(?: (?:truong|uth|minh))? (?:lam viec|phuc vu|hoat dong)(?: (?:tu|den|trong))* (?:gio nao|may gio|luc nao|khi nao|ngay nao|gio giac the nao|gio giac ra sao)', 'Thư viện mở cửa mấy giờ?'),
    (rf'tra(?: lai)? sach(?: (?:da muon|cho thu vien|cua thu vien|thu vien))*(?: (?:thi|phai))? (?:{_HOW}|{_WHERE})', 'Trả sách ở đâu?'),
    (rf'(?:(?:lam|lo|lo tay|bi|da|vua) )*(?:mat|danh roi|roi|that lac)(?: mat)? (?:(?:\d{{1,2}}|mot|hai|ba|bon|may) )?(?:cuon|quyen)(?: sach)?(?: (?:cua|thu vien|dang muon|roi|muon))*(?: (?:{_DAMAGED}|{_ANY}))?', 'Làm mất sách thì đền thế nào?'),
    (r'(?:co|dang co|dang giu|dang muon) (?:\d{1,2}|mot|hai|ba|bon|may) (?:cuon|quyen)(?: sach)?(?: (?:dang|da))*(?: muon)?(?: (?:cua|o|thu vien|roi))*', 'Tôi đang mượn những sách nào?'),
    (rf'(?:(?:muon|sach|cuon nay|cuon sach|roi|ma|thi|{_WHO}|van|con|sap het han|toi han) )*(?:doc|xem|hoc) {_NO} (?:kip|xong|het)(?: (?:sach|cuon nay))?(?: (?:thi|phai|nen))*(?: (?:{_HOW}|sao))?', 'Không kịp trả sách đúng hạn thì làm sao?'),
    (rf'(?:doc|xem|tai) (?:{_THESIS}|bai giang|giao trinh)(?: (?:online|truc tuyen|tren mang|tren web|dien tu))+(?: (?:thi|co))* (?:can|phai)(?: \w+){{0,3}} (?:tai khoan|dang nhap|dang ky)(?: rieng)?(?: {_NO})?', 'Đăng ký tài khoản thư viện số UTH thế nào?'),
    (rf'(?:tim |xem |doc |tra cuu )?{_THESIS}(?: (?:cua|cac|nhung|khoa|nam|anh chi|truoc|cu|truong|uth|minh|tham khao|mau|sinh vien|thu vien|tim|xem|doc|tren))* {_WHERE}', 'Bạn đọc luận văn, khóa luận ở đâu?'),
    (r'(?:sach|giao trinh|cuon sach|cuon)(?: \w+){0,6} (?:nha sach|hieu sach|tiem sach|ngoai tiem|ngoai hang)(?: \w+){0,3} (?:het|khong co|khong ban|chua co)(?: \w+){0,4} thu vien (?:co|con)(?: (?:sach|cuon do|khong|ko|k|hong|vay))*', 'Cách tìm sách thế nào?'),
    (r'(?:tu|o) (?:\w+ ){1,6}(?:qua|den|toi|ra|len|sang) (?:thu vien|co so \d)(?: (?:thi|co|la))* (?:xa|gan|bao xa|mat bao lau|di the nao|di sao|bao nhieu (?:km|cay))(?: (?:khong|ko|k|lam|vay))*', 'Thư viện UTH ở đâu?'),
    (rf'(?:cap lai|lam lai|xin lai|mat|lam mat|roi) {_CARD} {_ANY}', 'Mất thẻ thư viện thì làm sao?'),
    (rf'(?:{_PATRON} )?(?:lam|dang ky|xin|cap|mo) (?:{_CARD}|the)(?: moi)? {_ANY}', 'Làm thẻ thư viện thế nào?'),
    (rf'{_CARD} (?:(?:moi|thi|cho|minh|em) )*lam(?: moi)? {_ANY}', 'Làm thẻ thư viện thế nào?'),
    (r'(?:(?:tien |phi )?(?:phat|tre han|qua han)|phi tre(?: han)?)(?: (?:la|het|mat))* (?:bao nhieu|nhieu)(?: tien)? (?:1|mot|moi) (?:ngay|hom)|(?:1|mot|moi) (?:ngay|hom)(?: (?:tre|tre han|qua han|bi|la|thi))* phat (?:bao nhieu|nhieu)(?: tien)?', 'Phí trễ hạn là bao nhiêu?'),
    (rf'{_NO} (?:nhan|thay|co|nhan duoc)(?: (?:duoc|dc|thay))*(?: (?:cai|cac))? (?:mail|email|gmail|thu|ma|otp|link)(?: (?:reset|dat lai|doi|khoi phuc|lay lai|quen|xac nhan|de|gui|ve))+(?: {_PASSWORD})?(?: {_ANY})?', 'Không nhận được email đặt lại mật khẩu'),
    (rf'(?:tra|gui|nop)(?: lai)? sach (?:ngoai gio|sau gio|ngoai gio lam viec|ngoai gio hanh chinh|(?:khi|luc) thu vien (?:dong cua|nghi|het gio))(?: (?:lam viec|hanh chinh|mo cua))? {_ANY}', 'Trả sách ngoài giờ được không?'),
    (rf'(?:(?:thu vien|truong|uth) )*co (?:them )?(?:chi nhanh|co so)(?: (?:nao|khac|thu vien))* (?:o|tai|ben) (?:\w+ ){{1,4}}{_NO}|(?:thu vien|truong|uth) co (?:may|bao nhieu) (?:chi nhanh|co so)', 'Thư viện UTH ở đâu?'),
    (rf'(?:doc|xem|muon) bao (?!cao\b|gio\b|nhieu\b|lau\b|chi\b)(?:\w+ ){{1,3}}(?:o|tai|trong) (?:thu vien|phong doc)(?: {_IF})?', 'Đọc báo và tạp chí giấy ở đâu?'),
    (rf'(?:(?:dang|con|van|bi|lo) )*(?:no|{_NO} (?:dong|nop|tra|thanh toan))(?: (?:tien|phi|phat|tre han|\d+(?:k|d)?|k|d|dong|nghin|ngan))+ {_AFTER_FINE}', 'Nợ phí thì có được mượn sách không?'),
    ((rf'{_RESERVED} (?:may gio|khi nao|bao gio|luc nao|bao lau|hom nao|ngay nao)(?: (?:thi|la|moi|co the|{_WHO}|den|qua|ra|se))* (?:(?:lay|nhan) (?:duoc|dc)(?: sach)?|(?:lay|nhan) sach (?:duoc|dc)|(?:duoc|dc) (?:lay|nhan)(?: sach)?|co sach)'
     rf'|(?:(?:hom nay|mai|ngay mai|chieu nay|chieu mai|sang mai|lat nua|gio) )?(?:{_WHO} )?(?:(?:len|den|toi|ghe|qua|ra) )*(?:lay|nhan) sach(?: (?:da dang ky|da dat))? (?:duoc|dc) {_NO}'), 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    ((rf'{_RESERVED} (?:(?:thu vien |website |web )?(?:(?:giu|duoc giu|duoc)(?: (?:sach|cho|duoc|dc|trong|toi da))* (?:bao lau|(?:may|bao nhieu) (?:ngay|hom))|(?:khi nao|bao lau|bao gio|may ngay|luc nao)(?: (?:thi|phai|den|toi|qua|moi|nua))* (?:lay|nhan)(?: sach)?)'
     rf'|{_NO} (?:(?:den|toi|ra|qua|kip|di) )*(?:lay|nhan)(?: sach)?(?: (?:thi|co|bi))* (?:sao|gi|phat|lam sao|the nao)(?: {_NO})?)'), 'Đăng ký mượn rồi không đến lấy thì sao?'),
    (rf'{_RESERVED} (?:(?:(?:den|toi|ra|qua|di) )*(?:lay|nhan)(?: sach)? (?:{_WHERE}|{_HOW})|(?:(?:van|ma|sao) )*{_NO} (?:thay|co|nhan duoc|thay co)(?: (?:sach|cuon nao|gi|dau|het))*)', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (rf'{_GONE} (?:khi nao|bao gio|luc nao|bao lau)(?: (?:thi|moi|nua|se))* (?:co|co lai|ve|tra|tra lai|co ban|ranh)(?: lai)?', 'Khi nào sách có lại?'),
    (rf'{_GONE} (?:(?:co|duoc|co the|cho) )*(?:dat|dang ky|giu|xep hang)(?: (?:truoc|cho|lich|muon))*(?: (?:duoc|dc))? {_NO}', 'Đặt trước sách đã hết bản được không?'),
    (rf'{_GONE}(?: (?:roi|mat|a))*|{_GONE} (?:{_HOW}|(?:(?:{_WHO}|thi|co the|duoc) )*(?:lay|muon|doi|chon)(?: sang)? (?:cuon|sach|quyen|ban) khac(?: (?:duoc|dc))?(?: {_NO})?)', 'Sách hết bản thì làm sao?'),
    (rf'(?:de nghi|de xuat|yeu cau|kien nghi|goi y|xin)(?: (?:cho|voi|thu vien|truong))* (?:mua|nhap|bo sung|dat mua)(?: (?:them|moi|sach|giao trinh|tai lieu|mot cuon|cuon sach|cho thu vien))+ {_ANY}', 'Đề nghị thư viện mua sách thế nào?'),
    (rf'(?:de nghi|de xuat|yeu cau|kien nghi)(?: (?:cho|voi|thu vien|truong))* mua (?:them )?(?:sach|giao trinh|tai lieu)(?: \w+){{1,6}} (?:duoc|dc) {_NO}', 'Đề nghị thư viện mua sách thế nào?'),
    (rf'(?:can|muon|lay|can muon|muon muon) (?:gap )?(?:sach|giao trinh|mot cuon) (?:gap|lien|ngay|trong ngay|(?:ngay |trong |lien )?hom nay)(?: (?:thi|ma))*(?: {_ANY})?', 'Mượn sách trên website thế nào?'),
    (rf'(?:{_NO} |cach )?(?:go|nhap|danh)(?: (?:dung|lai|chinh xac))* {_PASSWORD}(?: (?:dung|chinh xac|roi|ma|nhung|thi|van|no|cu|web|website|he thong))* (?:bao )?(?:sai|loi|khong duoc|khong dung|khong vao duoc)(?: (?:hoai|mai|hoi|{_HOW}))*', 'Không đăng nhập được thì làm sao?'),
    (rf'quen (?:ca |luon )?(?:email|mail|gmail|tai khoan) (?:lan|va|voi|ca|cung)(?: (?:ca|voi))? {_PASSWORD}(?: (?:thi|luon|roi))*(?: {_ANY})?', 'Quên email đã đăng ký thì làm sao?'),
    (rf'(?:(?:tien |phi |muc )?(?:phat|tre)|phi)(?: (?:la|tre han|mot|1|moi))*(?: (?:ngay|hom))(?: (?:la|co|het|bi|phat|tre|mat))* (?:\d[\d ]*(?:k|d|dong|nghin|ngan|tram)?)(?: (?:dung|phai|co phai|dung la))* {_NO}', 'Phí trễ hạn là bao nhiêu?'),
    (rf'(?:tim|tra|tra cuu|kiem|doc|tai|xem)(?: (?:cac|nhung|duoc|mot))* (?:bai bao|tap chi|bai bao khoa hoc|bao khoa hoc|paper|article)(?: (?:khoa hoc|nghien cuu))* (?:quoc te|nuoc ngoai|tieng anh|scopus|isi|q1|ngoai van)(?: {_ANY})?', 'Thư viện có những cơ sở dữ liệu điện tử nào?'),
    (rf'(?:(?:thu vien|minh|truong|uth) )*(?:co )?cho muon(?: (?:sach|tai lieu))? (?:tham khao|ngoai van|nuoc ngoai|giao trinh|sach giao trinh)(?: (?:ngoai van|nuoc ngoai|ve nha))* {_NO}', 'Mượn sách về nhà được không?'),
    (rf'(?:xin |lay |gui |co |tim )*(?:link|duong dan|duong link)(?: (?:de|xem|doc|tai))* (?:sach|giao trinh|tai lieu|ebook)(?: {_ANY})?', 'Tìm tài liệu số và tải ebook thế nào?'),
    (rf'(?:sach|ban|cuon) (?:photo|photocopy|pho to)(?: (?:thi|co|duoc|cho))* muon(?: (?:ve|ve nha))?(?: (?:duoc|dc))? {_NO}', 'Mượn sách về nhà được không?'),
    (r'(?:trang thai|phieu ghi|phieu de|web ghi|web de)(?: phieu)? (?:cho nhan|cho lay|da dang ky|da huy|qua han|dang muon|cho duyet)(?: (?:thi|nghia))* (?:la gi|la sao|sao|the nao|gi)', 'Phiếu mượn có những trạng thái nào?'),
    (rf'(?:dang ky |tao |lay |xin |lam |lap |mo )?(?:tai khoan|acc|account) (?:cua )?(?:thu vien so|dspace)(?: (?:uth|lay|xin|dang ky|tao))* {_ANY}', 'Đăng ký tài khoản thư viện số UTH thế nào?'),
    (r'(?:lam |ghi |viet |tao |trinh bay |soan )?(?:danh muc )?tai lieu tham khao(?: (?:theo|kieu|chuan|dang|dinh dang))* (?:apa|ieee|mla|harvard|vancouver)', 'Trích dẫn tài liệu thế nào?'),
    (rf'{_PATRON}(?: (?:thi|co|duoc|dc|co the))* muon(?: (?:sach|tai lieu|duoc))* (?:lau hon|{_TIME})(?: {_WHO})?(?: {_NO})?', 'Mượn sách được bao lâu?'),
    (rf'{_PATRON}(?: (?:thi|co|duoc|dc|co the))* muon(?: (?:sach|tai lieu|duoc))* nhieu(?: (?:sach|tai lieu|cuon))? hon(?: (?:{_WHO}|{_PATRON}))?(?: {_NO})?|(?:mot|moi|1) nguoi(?: (?:thi|co|duoc|co the))* (?:giu|cam|muon|lay)(?: (?:duoc|toi da|nhieu nhat|cung luc))* (?:may|bao nhieu)(?: (?:cuon|quyen|sach))+', 'Mượn tối đa mấy cuốn?'),
    ((rf'(?:(?:dang ky )?muon|dat|tim|tra cuu|hoi|hoi dap|xem|doc)(?: (?:sach|giao trinh|tai lieu|chatbot|online|tren web))*(?: (?:thi|co|bat buoc))* (?:can|phai)(?: (?:co|phai|tao|dang ky))* (?:dang nhap|dang ky|tai khoan|acc|account)(?: moi duoc)?(?: {_NO})'
      rf'|(?:khong|ko|k|chua)(?: co)? (?:tai khoan|dang nhap|acc|account)(?: (?:thi|co|van|{_WHO}))* (?:hoi|tim|muon|xem|tra cuu|dung|doc)(?: (?:sach|tai lieu|chatbot|web|duoc|dc))*(?: {_NO})'), 'Mượn sách có cần tài khoản không?'),
    (rf'tra (?:truoc |tung )?(?:(?:1|2|3|4|mot|hai|ba|vai|may|tung|bot) )?(?:cuon|quyen)(?: (?:truoc|roi|con|may|cuon|quyen|kia|tra|sau|giu|lai|thi|co|mot|cac|muon|tiep|sach|1|2|3|4|hai|ba))* (?:duoc|dc) {_NO}', _RETURN_SOME),
    (rf'{_PATRON}(?: (?:thi|co|con|van|duoc|dc|co the))* muon(?: (?:sach|tai lieu|ve nha|cua thu vien|o thu vien))*(?: (?:duoc|dc|nua))* {_NO}', 'Sinh viên có được mượn sách không?'),
    (rf'{_PATRON}(?: (?:thi|co|duoc|dc|co the))* (?:vao|den|toi)(?: (?:thu vien|phong doc|doc sach|doc|hoc|ngoi hoc))+(?: (?:duoc|dc))? {_NO}', 'Vào thư viện UTH cần thẻ gì?'),
    (rf'(?:bi )?(?:quen|de quen|{_NO} (?:mang|dem|cam|co))(?: (?:mang|dem|cam|theo))* the(?: (?:thu vien|sinh vien|ban doc|sv))?(?: (?:o nha|theo))? (?:{_HOW}|{_IF}|(?:(?:thi|co|van|{_WHO}|duoc|dc|bi) )*(?:sao {_NO}|(?:vao|muon|tra|nhan|lay)(?: (?:thu vien|sach|cua))*(?: (?:duoc|dc))? {_NO}))',
     _NO_CARD),
    (rf'(?:doc|ngoi doc)(?: sach)? tai cho(?: (?:thi|moi|mot|lan|luot|toi da|{_WHO}|duoc|cam|lay|muon|giu))* (?:may|bao nhieu) (?:cuon|quyen|sach)(?: (?:tieng viet|tieng anh|ngoai van|va|voi|hay|mot luc|mot lan))*',
     'Mỗi lần được lấy mấy cuốn để đọc tại chỗ?'),
    (r'(?:(?:thu vien|phong doc|o|tai) )*(?:co so 1|cs ?1|binh thanh|vo oanh)(?: (?:co|thi|duoc|la|tong cong|phong doc|ngoi))* (?:bao nhieu|may) (?:cho ngoi|cho|ghe|may tinh)(?: (?:va|voi|bao nhieu|may|cho ngoi|may tinh|vay))*',
     'Phòng đọc cơ sở 1 Bình Thạnh có bao nhiêu chỗ ngồi?'),
    (r'(?:(?:thu vien|phong doc|o|tai) )*(?:co so 2|cs ?2|thu duc|an khanh)(?: (?:co|thi|duoc|la|tong cong|phong doc|ngoi))* (?:bao nhieu|may) (?:cho ngoi|cho|ghe|may tinh)(?: (?:va|voi|bao nhieu|may|cho ngoi|may tinh|vay))*',
     'Phòng đọc cơ sở 2 Thủ Đức có bao nhiêu chỗ ngồi?'),
    (r'(?:(?:thu vien|phong doc|o|tai) )*(?:co so 3|cs ?3|quan 12|to ky)(?: (?:co|thi|duoc|la|tong cong|phong doc|ngoi))* (?:bao nhieu|may) (?:cho ngoi|cho|ghe|may tinh)(?: (?:va|voi|bao nhieu|may|cho ngoi|may tinh|vay))*',
     'Phòng đọc cơ sở 3 Quận 12 có bao nhiêu chỗ ngồi?'),
    (rf'thu vien(?: (?:uth|truong|{_WHO}|nay|cua))* (?:(?:duoc|co|bat dau) )*(?:ra doi|thanh lap|xay dung|co tu)(?: (?:tu|vao|hoi|luc))* (?:nam nao|khi nao|bao gio|bao lau)(?: (?:roi|vay))*', 'Thư viện UTH thành lập năm nào?'),
    (r'(?:(?:viet|ve|to|to mau|ghi|gach|danh dau|lo tay) )+(?:(?:bay|len|vao|trong|tren) )*(?:trang )?sach(?: (?:thu vien|cua thu vien))?(?: (?:thi|noi quy|bi|co|bao nhieu|mot|moi|trang))* (?:phat|den|xu ly|sao)(?: \w+){0,5}',
     'Viết hoặc vẽ vào sách thư viện thì bị xử lý thế nào?'),
    (rf'(?:vua )?tra(?: {_BOOK})?(?: (?:roi|xong))+(?: (?:thi|{_WHO}|phai|cho|doi))*(?: (?:bao lau|may ngay)(?: (?:sau|nua))?(?: (?:moi|thi))*)?(?: duoc)? muon lai(?: (?:ngay|dung|chinh|lien))*(?: {_BOOK})?(?: (?:{_IF}|{_TIME}))?',
     'Vừa trả sách xong có được mượn lại ngay cuốn đó không?'),
    (r'stinet (?!co tai lieu)(?:\w+ ){0,9}(?:bao nhieu don vi|may don vi|thu phi|mat phi|mien phi|ton phi|mat tien)(?: \w+){0,6}', 'STINET là gì và dùng có mất phí không?'),
    (r'(?:tim|kiem|doc) (?:cac )?(?:bai bao|tap chi) (?:khoa hoc )?tieng viet(?: (?:thi|thu vien|gioi thieu|co|nen|dung|vao))* (?:nguon|trang|web|cho|o)(?: (?:nao|dau|gi))', 'Tìm bài báo khoa học tiếng Việt ở đâu?'),
    (rf'muon(?: sach)? (?:ho|giup|dum|gium|thay) {_FRIEND} (?:{_IF}|(?:co )?ok {_NO})', 'Mượn hộ bạn được không?'),
    (rf'(?:sach )?muon (?:o |tai )?co so [123] (?:mang |dem )?(?:qua|sang|ve) co so [123] tra {_IF}', _RETURN_ELSEWHERE),
    (rf'(?:chua|khong) co the(?: cung| sinh vien)? (?:thi )?muon sach (?:{_HOW}|kieu j)', _NO_CARD),
    (rf'han tra (?:may |cac |nhung )?{_BOOK}(?: cua {_WHO})? (?:xem |kiem tra )?{_WHERE}', 'Tôi đang mượn những sách nào?'),
    (rf'(?:(?:kiem tra|xem|check|giup|ho|{_WHO}) )*con no (?:quyen|cuon|sach) nao(?: {_NO})?', 'Tôi đang mượn những sách nào?'),
    (rf'(?:check|xem|kiem tra) (?:danh sach )?sach (?:da |dang )?(?:dat|dat truoc|dang ky)(?: {_WHERE})?', 'Tôi đang mượn những sách nào?'),
    (rf'(?:co )?(?:xem|kiem tra)(?: duoc)? (?:thu tu |vi tri )?(?:hang|danh sach) cho (?:muon|dat)(?: sach)?(?: {_NO})?', 'Đặt trước sách đã hết bản được không?'),
    (rf'(?:xin |cho xin )?link (?:xem |doc |tra cuu )?{_THESIS}(?: (?:may|cac|anh chi|khoa|truoc|cu|cua|truong))*', 'Bạn đọc luận văn, khóa luận ở đâu?'),
    (rf'(?:doc|xem|tai) (?:full text|toan van) {_THESIS} (?:thi )?(?:xin|hoi) (?:quyen )?(?:ai|o dau)', 'Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'),
    (rf'(?:la )?(?:tan sinh vien |sinh vien )?dang k[iy] tai khoan (?:thu vien|ban doc) (?:{_HOW}|kieu j)', 'Đăng ký tài khoản thế nào?'),
    (rf'(?:tai khoan|tk)(?: thu vien| ban doc| web)? bi (?:lock|khoa)(?: roi)? {_HOW}', 'Không đăng nhập được thì làm sao?'),
    (rf'(?:mssv|ma sinh vien) (?:dang nhap|login)(?: thu vien| web)? {_NO} (?:duoc|dc)', 'Không đăng nhập được thì làm sao?'),
    (rf'may tinh (?:phong doc|thu vien) (?:dung|xai|su dung) {_IF}', 'Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?'),
    (rf'{_PASSWORD} (?:wifi|wi fi)(?: (?:o|cua|tai|phong doc|thu vien|truong))*(?: (?:co so|cs) ?[123])?(?: la gi)?', 'Thư viện có wifi không?'),
    (r'(?:mat|roi|that lac) the (?:sinh vien|thu vien|ban doc) (?:thi )?(?:bao|lien he|nho) (?:ai|o dau)(?: (?:de|khoa|the|lai))*', 'Mất thẻ thư viện thì làm sao?'),
    (rf'giu sach (?:giup|gium|ho|cho|dum) {_WHO} {_TIME}', 'Đăng ký mượn rồi không đến lấy thì sao?'),
    (rf'(?:con |chi con )?(?:\d+|mot|hai|ba|vai) (?:ngay|hom|tuan)(?: nua)? (?:phai tra sach|den han tra|het han)(?: ma| nhung)?(?: {_WHO})? chua doc xong(?: {_HOW})?', 'Gia hạn sách thế nào?'),
    (rf'(?:sach|cuon|quyen)(?: dang muon)? sap (?:den|toi|het) han(?: tra)?(?: ma)?(?: {_WHO})? chua doc xong(?: {_HOW})?', 'Gia hạn sách thế nào?'),
    (rf'nop (?:ban mem |ban cung |file )?{_THESIS}(?: cho thu vien)? (?:{_WHERE}|{_HOW})', 'Nộp khóa luận cho thư viện thế nào?'),
    (rf'(?:file |ban mem ){_THESIS} (?:phai |can )?(?:la |dinh dang )?(?:pdf hay word|word hay pdf|gi)', 'Nộp khóa luận cho thư viện thế nào?'),
    (rf'nho {_FRIEND} (?:(?:den|di|toi|qua|ra|mang|dem) )*tra(?: sach)?(?: (?:ho|giup|gium|dum|thay))*(?: sach)? (?:{_ANY}|(?:co|thi) sao {_NO})', _RETURN_BY_FRIEND),
    (rf'tra(?: lai)? sach(?: (?:da muon|cho thu vien|cua thu vien|thu vien))*(?: thi)? (?:o|tai|qua|sang) (?:(?:mot )?co so (?:khac|nao cung|[1-3])|noi khac|cho khac) {_IF}', _RETURN_ELSEWHERE),
    (rf'nho {_FRIEND} (?:(?:den|di|toi|qua|ra) )*(?:lay|nhan)(?: sach)?(?: (?:ho|giup|gium|dum|thay))*(?: sach)? {_ANY}', 'Nhờ bạn nhận sách hộ được không?'),
    (rf'(?:lam |ghi |viet |tao |cach ghi )?(?:(?:trich dan|cite)(?: (?:sach|tai lieu|nguon|apa|ieee|mla|harvard|vancouver|chicago|theo|kieu|chuan|bai bao|luan van|website|trang web))*|(?:danh muc )?tai lieu tham khao(?: (?:apa|theo|kieu|chuan))*) (?:{_HOW}|{_WHERE})', 'Trích dẫn tài liệu thế nào?'),
    (r'(?:trich dan|cite|(?:ghi |lam |viet )?tai lieu tham khao)(?: (?:sach|nguon|tai lieu|tham khao|bai bao|luan van|website))* (?:(?:theo|kieu|chuan) )+(?:apa|ieee|mla|harvard|vancouver|chicago)(?: \d)?', 'Trích dẫn tài liệu thế nào?'),
    (rf'(?:bao gio|khi nao|luc nao)(?: (?:thi|co the|duoc|{_WHO}))* (?:den|toi|qua|ra)(?: thu vien)? (?:lay|nhan)(?: (?:sach|duoc|dc))*(?: (?:sau khi|khi|tu luc)(?: da)? (?:dang ky|dat)(?: (?:muon|xong|truoc))*)?', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (rf'(?:lam sao|sao|cach nao)(?: de)? biet(?: (?:la|duoc))*(?: {_BOOK})?(?: (?:{_WHO}|da|dang ky|dat|truoc|muon|cua))+ (?:da |co )*(?:san sang|san|lay duoc|nhan duoc|co roi|duoc duyet)(?: chua)?', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (rf'(?:da |moi )?(?:dang ky|dat)(?: (?:muon|truoc|sach|online|tren web|cuon sach|roi|xong))*(?: (?:ma|nhung|thi|{_WHO}))* (?:chua|khong)(?: (?:thay|duoc|co|ai))* (?:duyet|xac nhan|phan hoi|tra loi|goi|bao|thong bao)(?: (?:gi|lai|het))*', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (r'(?:dat truoc|dat|dang ky)(?: (?:muon|sach|truoc))*(?: (?:roi|xong))? (?:thi )?(?:bao lau|may ngay|khi nao|bao gio)(?: (?:thi|moi|se))* (?:co|duoc|nhan|lay)(?: (?:sach|duoc|lay))*', 'Đăng ký mượn xong thì nhận sách ở đâu?'),
    (rf'(?:muon|dang ky)(?: (?:sach|nhieu))* (?:cho|dum|ho|giup)(?: (?:ca|mot))* (?:lop|nhom|to)(?: (?:em|minh|hoc))*(?: {_IF})?', 'Mượn sách cho cả nhóm được không?'),
    (rf'(?:(?:thu vien|truong|o day|minh) )*co ban {_BOOK}(?: (?:cua|nxb|nha xuat ban)(?: \w+){{1,8}}?)? {_NO}', 'Mua giáo trình của trường ở đâu?'),
    (rf'{_BOOK}(?: (?:giao trinh|cua truong|o day|o thu vien|thu vien))*(?: thi)? (?:co ban|(?:co )?mua(?: lai)?(?: (?:duoc|dc))?) (?:{_NO}|o dau)', 'Mua giáo trình của trường ở đâu?'),
    (rf'(?:(?:lam|lo|bi|vo tinh) )*(?:mat|rach|roi|rung)(?: (?:\d{{1,2}}|mot|vai|may))? (?:trang|to)(?: (?:sach|giay|trong|cua))*(?: {_DAMAGED})?', 'Làm hỏng sách thì đền thế nào?'),
    (r'(?:tien )?(?:phat|phi phat|phi tre han|tre han)(?: (?:moi|mot|1))? ngay(?: (?:la|thi|het|bi|phat))* (?:bao nhieu|nhieu)(?: tien)?', 'Phí trễ hạn là bao nhiêu?'),
    (rf'(?:(?:thu vien|co so|cs|cac|ba|va|voi|hay|\d) )+(?:co )?(?:(?:mo cua )?(?:khac|cung|giong|chung) gio|gio(?: (?:mo cua|phuc vu|lam viec))? (?:khac|giong))(?: (?:nhau|mo cua|phuc vu|lam viec))*(?: {_NO})?', 'Thư viện mở cửa mấy giờ?'),
    (rf'(?:(?:cuon|quyen)(?: sach)?|sach|tai lieu)(?: \w+){{0,4}} {_WHO} (?:(?:da|tung|co) )*muon (?:\w+ )?(?:lan truoc|(?:hom|bua|ky|hoc ky|thang|dot|hoi) truoc|truoc day|nam ngoai)(?: \w+){{0,4}}', 'Xem lịch sử mượn sách ở đâu?'),
    (rf'muon (?:sach|tai lieu|giao trinh) cho {_PATRON}(?: {_IF})?', 'Sinh viên có được mượn sách không?'),
    (rf'(?:gui |dong |cho )?(?:gop y|phan anh|y kien|phan hoi)(?: (?:kien|cho|den|ve|toi|voi|thu vien|truong))* (?:{_HOW}|{_WHERE}|(?:cho|voi|den|gap) ai)', 'Góp ý cho thư viện ở đâu?'),
    ((rf'(?:bao (?:loi|hong|su co)|(?:gui|gop y) loi)(?: (?:cua|o|ve|trang|web|website|he thong|chatbot|app|nay))+ (?:{_HOW}|{_WHERE}|(?:cho|voi|den|gap) ai)'
     rf'|(?:trang web|web|website|he thong|chatbot)(?: nay)? bi (?:loi|hong|treo|su co)(?: thi)? (?:bao|lien he|goi|gap) (?:ai|cho ai|voi ai|o dau|dau|the nao)'), 'Website bị lỗi thì báo ai?'),
    (rf'(?:dang ky|tham gia|xin hoc|hoc|co|mo)(?: (?:mot|cac|may|vao|duoc))* (?:lop|buoi|khoa|chuong trinh)(?: (?:hoc|tap huan|huong dan|dao tao))+(?: (?:tim|tra cuu|su dung|khai thac|cach|tai lieu|sach|thu vien|co so du lieu|cua|o|cho|sinh vien|moi|tan))*(?: {_ANY}| {_NO})?', 'Thư viện có lớp hướng dẫn khai thác cơ sở dữ liệu cho sinh viên mới không?'),
    (rf'(?:khi nao|bao gio|luc nao|truoc may ngay|web|website|he thong|thu vien|ben minh)(?: (?:thi|moi|se|co|thu vien|web|website|ben minh|he thong|gui))* (?:nhac|thong bao|bao)(?: (?:han|den|sap|toi|ngay|tra|sach|minh|em|cho|email|mail|tin nhan))+(?: {_NO})?', 'Có nhắc khi sách sắp đến hạn không?'),
    (rf'(?:noi quy|quy dinh)(?: (?:cua|o|tai|thu vien|phong doc|truong|uth|minh))+ (?:la gi|co gi|co nhung gi|gom(?: nhung)? gi|{_HOW}|(?:xem |doc |coi )?{_WHERE})', 'Nội quy thư viện là gì?'),
    (rf'(?:(?:giua|buoi|luc|vao) )*trua(?: (?:nay|mai))?(?: (?:thi|thu vien|phong doc|o|co|uth))* (?:(?:nghi|dong cua|mo cua|mo|lam viec|phuc vu)(?: (?:trua|cua))?|(?:den|toi|vao|ghe)(?: (?:thu vien|doc|sach|hoc|ngoi|muon))* (?:duoc|dc)) {_NO}', 'Thư viện có nghỉ trưa không?'),
    (rf'(?:quy dinh|chinh sach|the le|quy che)(?: (?:ve|cua|viec|thu vien|cho))* (?:muon tra|muon va tra|muon)(?: (?:sach|tai lieu|thu vien|cua|o))* (?:la gi|co gi|gom(?: nhung)? gi|{_HOW}|(?:xem |doc |coi )?{_WHERE})', 'Quy định mượn trả thế nào?'),
    (rf'(?:biet|xem|kiem tra|check|coi)(?: (?:xem|duoc|coi))* {_ANY_BOOK} con(?: (?:ban|hang|trong|sach|roi))*(?: (?:hay|het|la|da|khong|ko|k|nua))*(?: (?:{_HOW}|{_WHERE}))?', 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?'),
    (rf'{_ANY_BOOK} (?:(?:nam|de|xep|dat|duoc|o|tren) )+(?:ke|cho|day|hang) (?:nao|may)(?: (?:{_HOW}|{_WHERE}|la gi))?|(?:tim|lay|kiem)(?: (?:vi tri|{_ANY_BOOK}|cho|cua))*(?: (?:tren|o|trong))* (?:ke|ke sach|gia sach|vi tri {_ANY_BOOK}) (?:{_HOW}|{_WHERE}|la gi)', 'Tìm sách trên kệ thế nào?'),
    (rf'(?:ma|ky hieu|so)(?: sach)? xep gia(?: (?:cua|sach|tren gay|nay))* (?:la gi|de lam gi|nghia la gi|{_HOW}|(?:xem |tim |ghi )?{_WHERE})', 'Ký hiệu xếp giá là gì?'),
    (rf'{_NO} (?:dang nhap|log in|login|vao)(?: (?:tai khoan|acc|web|website|trang web|duoc|dc|he thong|noi|vao))+ {_HOW}', 'Không đăng nhập được thì làm sao?'),
    (rf'(?:tim|xem|doc|tra)(?: (?:cac|nhung|duoc))? (?:tap chi|bao|bai bao)(?: (?:khoa hoc|tieng viet|chuyen nganh|nghien cuu))+ {_ANY}', 'Tìm bài báo khoa học tiếng Việt ở đâu?'),
    (rf'(?:(?:thu vien|truong|uth|minh) )+co thu vien (?:so|dien tu)(?: (?:uth|rieng))* {_NO}', 'Tra cứu thư viện số UTH ở đâu?'),
    (rf'(?:(?:thu vien|truong|uth|minh) )+(?:co )?cho (?:{_WHO} )?(?:muon|mang|dem)(?: (?:sach|giao trinh))?(?: (?:mang|dem))? ve(?: nha)?(?: (?:duoc|dc))? {_NO}', 'Mượn sách về nhà được không?'),
    (rf'(?:(?:thu vien|truong|uth|minh) )+co (?:nhung |cac )?(?:co so du lieu|csdl)(?: (?:nao|gi|dien tu|truc tuyen))*(?: {_NO})?', 'Thư viện có những cơ sở dữ liệu điện tử nào?'),
    (rf'(?:vao|dung|su dung|truy cap|mo|tra cuu|tim tai lieu|tra cuu tai lieu)(?: (?:tren|o|trong))? thu vien so(?: (?:uth|cua truong|cua uth|truong))* (?:{_HOW}|{_WHERE})', 'Tra cứu thư viện số UTH ở đâu?'),
    ((rf'(?:(?:thu vien|phong doc|trong|o|tai) )*co (?:cho )?(?:dung )?may tinh(?: (?:cho|de|sinh vien|muon|dung|tra cuu|cong cong|hoc|ban))* {_NO}'
      rf'|(?:dung|su dung|muon|xai) may tinh(?: (?:cua|o|tai|trong|thu vien|phong doc))+ (?:{_HOW}|{_WHERE}|{_IF})'), 'Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?'),
    ((rf'(?:(?:lam|lo|lo tay|bi|vo tinh) )*(?:(?:rach|uot|hong|hu|gay|do nuoc|(?<=lam )ban|(?<=lam )bung)(?: (?:mat|mot|vao|len|trang|bia|cua))*) {_BOOK}(?: (?:cua|thu vien|muon))* {_DAMAGED}'
      rf'|{_BOOK}(?: (?:thu vien|muon|cua))* (?:(?:bi|lo|lam|da) )+(?:rach|uot|hong|hu|gay|ban|bung|do nuoc)(?: (?:trang|bia|gay|mat|nuoc))* {_DAMAGED}'), 'Làm hỏng sách thì đền thế nào?'),
    (rf'(?:doc|xem|muon) (?:bao|tap chi|bao chi|bao va tap chi|bao giay|tap chi giay)(?: (?:o|tai|thu vien|cua thu vien))* {_ANY}', 'Đọc báo và tạp chí giấy ở đâu?'),
))
# "Muộn" and "mượn" fold to the same letters.
_LATE = re.compile(rf'^{_BEFORE}(?:tra(?: sach)? (?:tre|cham|muon|qua han)(?: han)?|(?:(?:giu |cam )?sach (?:bi )?)?(?:tre han|qua han)(?: tra sach)?)(?: (?:\d{{1,3}}|mot|vai|may) (?:ngay|hom|bua|tuan|thang))? (?:thi )?(?:(?:co )?bi (?:gi|sao|phat the nao|phat ra sao)(?: {_NO})?|co sao {_NO}|{_HOW}|tinh phi (?:the nao|ra sao|sao))$')
_SOME_LATE = re.compile(
    rf'^{_BEFORE}(?:(?:tra(?: sach)? |(?:muon|giu) sach bi )?(?:tre|cham|muon|qua han|tre han)(?: han)? (?:(?P<books>\d{{1,2}}|mot|hai|ba|bon) (?:cuon|quyen)(?: sach)? )?(?P<days>\d{{1,3}}) (?:ngay|hom|bua)|(?P<days2>\d{{1,3}}) (?:ngay|hom|bua) tre(?: han)?(?: (?P<books2>\d{{1,2}}) (?:cuon|quyen))?)'
    r'(?:(?: (?:thi|la|het|bi|phai|mat|phat|dong|tra|tien|phi|tong))* (?:bao nhieu|nhieu|bn)(?: (?:tien|vay|a|the|do))*)?$')
_NUMBER = r'\d{1,2}|mot|hai|ba|bon'
_COPIES_LATE = re.compile(rf'^{_BEFORE}(?:(?:co|con|dang|giu|muon|no) )*(?P<books>{_NUMBER}) (?:cuon|quyen)(?: sach)?(?: in| giay)? (?:(?:bi|da|dang|tra) )*(?:tre|cham|qua han|tre han)(?: han)?(?: (?P<days>{_NUMBER}|\d{{3}}) (?P<unit>ngay|hom|bua|tuan))?'
                          r'(?: (?:thi|la|het|bi|phai|mat|phat|dong|nop|tra|tien|phi|tong|sao|the nao|roi|bao nhieu|nhieu|vay|a|the))*$')
_SOME_HOME = re.compile(rf'^{_BEFORE}(?:dang ky )?(?:muon|lay|dem|mang) (?P<books>\d{{1,2}}|hai|ba|bon) (?:cuon|quyen)(?: sach)?(?P<home>(?: (?:mang|dem))? ve(?: nha)?)?(?: (?:cung luc|mot lan|1 lan|mot luc|thi|co|doc|hoc))*'
                        rf'(?: (?:(?P<days>(?:duoc |dc )?{_TIME}(?: (?:phai )?tra)?)|(?P<may>(?:duoc|dc)(?: {_NO})?)))?(?: (?:a|ad|vay|the|nhi|nhe|ha))*$')
_COUNT = {'mot': 1, 'hai': 2, 'ba': 3, 'bon': 4}
_UNITS = {'ngay': 'ngày', 'tuan': 'tuần', 'thang': 'tháng'}
_LATE_FEE = re.compile(rf'^{_BEFORE}(?:tra(?: sach)? (?:tre|cham|muon|qua han)(?: han)?|tre han(?: tra sach)?|qua han(?: tra sach)?) (?:(?:thi|bi|phai|co|se|tinh|dong|nop|mat) )*'
                       rf'(?:phat|phi|tien phat|tien)(?: (?:phat|tien|the nao|sao|ra sao))*(?: bao nhieu(?: tien)?)?(?: {_NO})?$')


def _means_late(q, question):
    """"Trả muộn", and not "trả, mượn". Without accents, a fine settles it."""
    return 'muon' not in q or bool(re.search(r'\b(?:qua han|(?:tre|cham) han|bi (?:tre|cham)|tra (?:sach )?(?:tre|cham))\b', q)) or bool(re.search(r'(?i)muộn|mụôn', question)) or question.isascii() and bool(re.search(r'\b(?:phat|phi)\b', q))


def core_request(q, question):
    """The guide question that answers this request, or None. `q` is the folded text of `question`."""
    if len(q) > 110:
        return None
    some = _SOME_LATE.match(q)
    if some and _means_late(q, question):
        copies = some['books'] or some['books2']
        copies = str(_COUNT.get(copies, copies)) if copies else ''
        return f"Trả sách trễ {copies + ' cuốn ' if copies else ''}{some['days'] or some['days2']} ngày phạt bao nhiêu?"
    late = _COPIES_LATE.match(q)
    if late:
        if not late['days']:
            return 'Trả sách trễ thì sao?'
        days = int(_COUNT.get(late['days'], late['days'])) * (7 if late['unit'] == 'tuan' else 1)
        return f"Trả sách trễ {_COUNT.get(late['books'], late['books'])} cuốn {days} ngày phạt bao nhiêu?"
    home = _SOME_HOME.match(q)
    if home and 'muộn' not in question.lower():
        if home['days']:
            return 'Mượn sách được bao lâu?'
        if home['home'] or home['may']:
            return f"Mượn {_COUNT.get(home['books'], home['books'])} cuốn một lần được không?"
    days = re.search(r'\b(?:tre|cham|muon|qua han|tre han)(?: tra sach)? (\d{1,3}) (ngay|tuan|thang)\b', q)
    if days and question.isascii() and _LATE_FEE.match(q.replace(f' {days[1]} {days[2]}', '')):
        return f'Trả sách trễ {days[1]} {_UNITS[days[2]]} phạt bao nhiêu?'
    late = 'Trả sách trễ thì sao?' if _LATE.match(q) else None
    if not late and 'muon' in q and question.isascii() and _LATE_FEE.match(q):
        late = 'Trả sách trễ có bị phạt không?' if 'bao nhieu' not in q else 'Phí trễ hạn là bao nhiêu?'
    if late and _means_late(q, question):
        return late
    plain = next((plain for pattern, plain in _REQUESTS if pattern.match(q)), None)
    if plain == _NO_CARD and re.search(r'\bquen the sinh vien\b', q) and not re.search(r'\b(?:vao|muon|tra|nhan|lay|sao (?:khong|ko|k))\b', q):
        return None  # "Quên thẻ sinh viên thì làm sao" is about the card itself.
    if plain in (_RETURN_BY_FRIEND, _RETURN_ELSEWHERE, _RETURN_SOME) and not question.isascii() and 'trả' not in question.lower():
        return None  # "Tra sách giúp" looks a book up.
    return plain
