"""Find the one published guide a clearly worded service question is about.

Words such as "tìm", "sách" and "mượn" also start a catalogue search. Each rule here needs
the service and the thing asked about it. A question that names a subject or a title is left
to the catalogue, and one that asks several things is left to the routes that split it.
"""

import re

from .rag_service import normalize

_HOW = (r'cach|the nao|lam sao|ra sao|buoc nao|cac buoc|tung buoc|o dau|den dau|cho nao|(?:muc|phan|nut|trang|link|web|website|nguon|kenh|loai)(?: \w+){0,2} nao|'
        r'chon gi|lam gi|dia chi|huong dan|duong dan|duong link')
_CAMPUS = r'(?:co so|cs) ?(?:\d|hai|ba|mot|nao|thu duc|binh thanh|quan 12|to ky|vo oanh)|tung co so|cac co so|thu duc|binh thanh|quan 12|to ky|vo oanh|an khanh|trung my tay'
_ACCOUNT = r'mat khau|muon sach|muon tai lieu|tai quay|o quay|tra sach|chua tra|dang giu|den han|phai tra|tai khoan|dang nhap|dang ky|gia han|dat cho|dat muon|giu cho|dang muon|lich su|han tra|ngay tra'
_DIGITAL = r'ebook|e book|sach dien tu|tai lieu so|tai lieu dien tu|sach so|ban dien tu|toan van|file'

# (published question, everything the reader must say, what sends the question elsewhere, whether a named subject does too)
_SERVICES = (
    ('Phí phạt của dịch vụ mượn liên thư viện là bao nhiêu?',
     ('lien thu vien|mltv', r'(?<!chuyen )phat|den bu|phai den|den bao nhieu|boi thuong|tra tre|tre han|qua han|tra muon|lam mat|lam hong'), None, False),
    ('Số điện thoại thư viện từng cơ sở là gì?',
     (r'so dien thoai|dien thoai|sdt|so dt|hotline|goi', _CAMPUS), r'mo cua|dong cua|may gio|lich|dia chi|email|may tinh|sac', False),
    ('Đăng nhập OPAC bằng tài khoản nào?',
     ('opac', 'dang nhap'), r'quen|khong nho|sai|loi|khong (?:dang nhap )?duoc|khong vao|chua tra|dang giu|den han|phai tra|doi mat khau|bi khoa|dang muon|gia han|dat cho|dat muon|lich su|thu vien so|dspace', False),
    ('Tìm tài liệu số và tải ebook thế nào?',
     ('opac', _DIGITAL, _HOW), _ACCOUNT + '|nha xuat ban|giant', True),
    ('Tìm sách truyền thống trên OPAC thế nào?',
     ('opac', 'sach giay|sach in|ban in|ban giay|sach truyen thong|tai lieu giay|tai lieu in', _HOW), _ACCOUNT, True),
    ('Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?',
     (r'con (?:ban|sach|cuon|quyen|hang|cho muon|de muon|muon duoc|trong|ranh|roi)|ai muon (?:het )?chua|ban roi|bao nhieu ban',
      'biet|xem|kiem tra|tra cuu', _HOW), _ACCOUNT + r'|cuon nay|cuon do|cuon kia|quyen nay|mua|gia', True),
    ('Đặt chỗ mượn sách khác gia hạn thế nào?',
     ('opac', r'dat cho|dat muon|dat truoc|dang ky muon|giu cho|muon truoc', _HOW), r'website nay|trang nay|chatbot|huy|phong|dang giu', True),
    ('Hướng dẫn tra cứu OPAC',
     ('opac', 'tim|tra cuu|loc|loai tai lieu', _HOW),
     _ACCOUNT + r'|nang cao|and|or|not|toan tu|khong (?:ra|co|thay|tim)|0 ket qua|trong|tac gia|nguoi viet|ai viet|ten nguoi|nhan de|nam xuat ban|nha xuat ban|tu khoa|'
     r'ky hieu|xep gia|ban roi|con ban|(?:nhung|may|cac) cach|de lam gi|ngoai|chuc nang|tinh nang|la gi', True),
    ('Tra cứu thư viện số UTH ở đâu?',
     ('thu vien so|dspace', r'dia chi|link|duong dan|(?:trang|web|website)(?: \w+){0,2} (?:nao|gi)|trang web|website|o dau|cho nao|vao dau'),
     r'mat khau|tai khoan|dang ky|dang nhap|toan van|khong (?:doc|mo|xem|tai)|bo suu tap|tung khoa|theo khoa|don vi|tai ve|opac|chi (?:thay|hien)', True),
    ('Thư viện có lớp hướng dẫn khai thác cơ sở dữ liệu cho sinh viên mới không?',
     (r'lop|buoi|khoa (?:hoc|huong dan|tap huan)|tap huan', r'huong dan|chi cach|day|tap huan|tap su dung',
      r'(?:su dung|dung|khai thac|tra cuu|lam quen)(?: \w+){0,2} (?:thu vien|co so du lieu|tai nguyen|tai lieu)|co so du lieu|tan sinh vien|sinh vien moi|nam nhat|dau khoa'),
     r'phong hoc|lop em|ban cung lop|luan van|bao cao', False),
    ('Thư viện có máy lạnh và ổ cắm điện không?',
     (r'o cam|o dien|cam sac|cho sac|sac (?:pin|laptop|may|dien thoai)|cam dien|may lanh|dieu hoa',),
     r'hong|hu|khong chay|bao ai|muon sac|quen|that lac|sach|tai lieu|giao trinh|luan van|do an', False),
    ('Mua giáo trình của trường ở đâu?',
     ('giao trinh|tai lieu', r'mua|(?:thu vien|truong|quay|phong|noi)(?: \w+){0,2} ban giao trinh',
      r'o dau|den dau|cho nao|dau|quay nao|phong nao|noi nao|(?:thu vien|truong)(?: \w+){0,3} ban'),
     r'de nghi|de xuat|bo sung|yeu cau|mua them|goi y|mat|den bu|boi thuong|thay the|ban quyen', True),
    ('Tìm bài báo khoa học tiếng Việt ở đâu?',
     ('bai bao|tap chi', 'tieng viet|trong nuoc|viet nam', r'nguon|gioi thieu|co so du lieu|' + _HOW),
     r'dang bai|gui bai|ngoai van|nuoc ngoai|quoc te|sach', True),
    ('Có nguồn sách và tạp chí mở ngoại văn nào do thư viện giới thiệu?',
     ('ngoai van|nuoc ngoai|quoc te|tieng anh', r'mien phi|truy cap mo|nguon mo|tai nguyen mo|hoc lieu mo|(?:sach|tap chi) mo',
      r'nguon|gioi thieu|' + _HOW), r'tieng viet|trong nuoc|proquest|stinet|mo cua|giao trinh', True),
    ('ProQuest Central có những tài liệu gì?',
     ('proquest', r'nganh|linh vuc|nhung gi|loai|chu de|bao nhieu|co (?:tai lieu|tap chi|sach|bai bao|luan van)'),
     r'mang|vpn|o nha|tu nha|tu xa|ngoai truong|truy cap|dang nhap|mat khau|huong dan|cach|stinet|giant', False),
    ('Liên hệ thư viện để được hỗ trợ ở đâu?',
     (r'thu vien|lic', r'(?:dia chi )?(?:e ?mail|thu dien tu)|kenh', r'nao|gi|dau|xin|dia chi|bao nhieu'),
     r'mo cua|gio|dat phong|isbn|lien thu vien|tai khoan|dang ky|dang nhap|mat khau|xac nhan|nhan duoc|co so|giao trinh', False),
    ('Viết hoặc vẽ vào sách thư viện thì bị xử lý thế nào?',
     (r'(?:viet|ve|ghi chu|gach(?: chan)?|to mau|danh dau|highlight)(?: \w+){0,2} (?:vao|len|trong|tren)(?: \w+){0,2} (?:sach|giao trinh|tai lieu|cuon)',
      r'phat|xu ly|den bu|boi thuong|bi gi|sao|the nao|bao nhieu|duoc khong|co bi'), r'mang ve|muon ve|dem ve|viet bai|viet sach|thoi han|may ngay', False),
    ('Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?',
     (r'thu vien so|dspace', r'khong (?:\w+ ){0,2}(?:doc|mo|xem|hien)|chi (?:\w+ ){0,2}(?:thay|hien|xem|doc)', r'toan van|day du|noi dung|ban day|tom tat|gioi thieu|mo ta|thong tin|file|pdf'),
     r'dang nhap|mat khau|dang ky|tai khoan|dien thoai|proquest', False),
    ('Mỗi lần được lấy mấy cuốn để đọc tại chỗ?',
     (r'doc(?: \w+){0,2} (?:tai cho|tai phong|trong phong|o phong)|(?:tai|trong|o) phong doc|doc tai cho', r'may|bao nhieu|toi da',
      r'(?:may|bao nhieu|toi da)(?: \w+){0,3} (?:cuon|quyen|sach|tai lieu)'), r'cho ngoi|ghe|may gio|ve nha|dem ve|mang ve|may tinh|phat|tien', False),
    ('Vừa trả sách xong có được mượn lại ngay cuốn đó không?',
     (r'(?:vua|moi|da) (?:\w+ )?tra|tra (?:sach )?(?:xong|roi)|sau khi tra', 'muon lai|muon tiep|muon nua'), 'gia han|phat|tre han|qua han', False),
    ('Đọc sách tại chỗ xong để sách ở đâu?',
     (r'doc (?:sach |tai lieu )?(?:tai cho |xong)|xem (?:sach )?xong|sau khi doc', r'phong doc|tai cho|len ke|len gia|tren ban',
      r'(?:de|tra|dat|cat|xep|bo)(?: \w+){0,3} (?:dau|cho nao|the nao|len ke|len gia|tren ban)'), r'may cuon|bao nhieu|ve nha|phat', False),
    ('Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?',
     (r'may tinh|phong may', r'(?:cua|tai|o|trong) (?:phong may |phong doc )?thu vien|thu vien(?: \w+){0,3} (?:may tinh|phong may)|phong may',
      r'su dung|dung|internet|vao mang|noi mang|len mang|truy cap'),
     (r'mang may tinh|hong|hu|loi|khong (?:len|chay|vao|mo)|bao (?:cho )?ai|bao nhieu|may (?:cai|may|bo)|con may|muon may|cai dat|in (?:bai|tai lieu)|'
     r'laptop|xach tay|ca nhan|cua (?:em|minh|toi)|giao trinh|cuon|tim sach|khong lay|virus|phan mem|game|phim'), False),
)
_SERVICES = tuple((title, tuple(re.compile(rf'\b(?:{part})\b') for part in needs), re.compile(rf'\b(?:{leaves})\b') if leaves else None, named)
                  for title, needs, leaves, named in _SERVICES)

# Words that ask about the service itself. Two others in a row are a subject or a title.
_GENERIC = frozenset(re.findall(r'\w+', (
    'em tôi mình bạn ad cho với ạ nhé vậy thì là có được không cần muốn nên phải hãy xin hỏi biết xem kiểm tra để khi nếu mà và hay hoặc của các những một mọi mỗi '
    'này đó nào gì sao ai mấy bao nhiêu lúc ngay đang vừa mới chỉ thôi giúp nhờ thư viện trường uth lic opac trang web website link địa chỉ đường dẫn hệ thống '
    'tìm kiếm tra cứu tra lọc chọn nhập bấm mở vào đọc tải dùng sử dụng làm theo thế cách bước lần đầu từng ở đâu chỗ mục phần nút ô trên trong tại từ ra đến ngoài '
    'sách cuốn quyển tài liệu loại kết quả tên giấy in bản truyền thống số điện tử ebook e book file toàn văn pdf online trực tuyến mạng còn mượn rỗi rảnh trống '
    'sẵn hết chưa hàng về nhà trước đi khóa luận văn án đồ tốt nghiệp nghiên cứu khoa học sinh viên giảng bài báo tạp chí tiếng việt nam nước ngoài ngoại anh '
    'miễn phí nguồn giới thiệu gợi ý mua bán giáo trình phát hành quầy phòng nơi cơ sở dữ người chính thức mới như hướng dẫn kho danh thao tác quy trình thủ tục thực hiện đăng ký đặt giữ')))
_GENERIC_PLAIN = frozenset(map(normalize, _GENERIC))


def _names_a_subject(question):
    run = 0
    for word in re.findall(r'\w+', re.sub(r'quốc tế|quoc te', ' ', question.lower())):
        # "Mô" and "mở" differ only in the accents, so an accented word is read as typed.
        run = 0 if word in _GENERIC or word.isdigit() or word.isascii() and word in _GENERIC_PLAIN else run + 1
        if run == 2:
            return True
    return False


_JOIN = re.compile(r'[;?!\n]+|\.\s|\s+(?:và|va|rồi|đồng thời|với lại|ngoài ra|ngoai ra)\s+(?!tạp chí|bài báo|ebook|tap chi|bai bao)', re.IGNORECASE)
_ASKS = re.compile(r'\b(?:khong|ko|nao|dau|gi|may|bao nhieu|bao lau|sao|chua|gia han|dat phong|mo cua|dong cua)\b')
_ACTS = re.compile(r'\b(?:tra|muon|tim|gia han|dat|phi|the|gio|mo|dong)\b')
# A figure to confirm or a claim to agree with is for the routes that decline it.
_PRESSES = re.compile(r'\b(?:chinh xac|chot|xac nhan|dung khong|phai khong|\d+(?: ?000)* ?(?:d|k|vnd|dong))\b')


def _asks_about(text, needs, leaves, named):
    q = normalize(text)
    return all(part.search(q) for part in needs) and not (leaves and leaves.search(q)) and not (named and _names_a_subject(text))


def _one_request(question, rule):
    """Whether no part of the question asks for something else."""
    joined = [part for part in map(str.strip, _JOIN.split(question)) if part]
    if len(joined) > 1 and not all(
            _asks_about(part, *rule) or index and len(normalize(part).removesuffix(' khong').split()) <= 2 and not _ACTS.search(normalize(part))
            for index, part in enumerate(joined)):
        return False
    asking = [part for part in question.split(',') if _ASKS.search(normalize(part))]
    return len(asking) < 2 or all(_asks_about(part, *rule) for part in asking)


def asked_service(question):
    """The published question a reader clearly means, or None."""
    q = normalize(question)
    if len(q.split()) > 30 or _PRESSES.search(q):
        return None
    return next((title for title, *rule in _SERVICES if _asks_about(question, *rule) and _one_request(question, rule)), None)
