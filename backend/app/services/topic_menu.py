"""Asks what a reader wants to know when only a topic is named.

"Em muốn hỏi về thẻ" and "cho hỏi vụ mượn sách với phí" name a service and no question. The reply offers the questions readers ask most
about it, so the next tap gets the exact answer.
"""
import re

from .reader_help import Help

_WHO = r'(?:toi|minh|em|e|to|tui|tao)'
_CARD = ('thẻ thư viện', ('Làm thẻ thư viện thế nào?', 'Mất thẻ thư viện thì làm sao?', 'Thẻ thư viện hết hạn thì sao?', 'Vào thư viện UTH cần thẻ gì?'))
_FEE = ('phí trễ hạn', ('Phí trễ hạn là bao nhiêu?', 'Tôi đang nợ bao nhiêu phí?', 'Đóng phí trễ hạn ở đâu?', 'Thấy phí phạt chưa đúng thì khiếu nại ở đâu?'))
_BORROW = ('mượn sách', ('Mượn sách trên website thế nào?', 'Mượn sách được bao lâu?', 'Mượn tối đa mấy cuốn?', 'Mượn sách cần mang gì?'))
_LOANS = ('mượn trả sách', ('Mượn sách trên website thế nào?', 'Trả sách ở đâu?', 'Mượn sách được bao lâu?', 'Gia hạn sách thế nào?'))
_RETURN = ('trả sách', ('Trả sách ở đâu?', 'Trả sách trễ thì sao?', 'Nhờ bạn trả sách hộ được không?', 'Trả sách ở cơ sở khác được không?'))
_RENEW = ('gia hạn', ('Gia hạn sách thế nào?', 'Gia hạn được mấy lần?', 'Sách quá hạn có gia hạn được không?', 'Gia hạn có mất phí không?'))
_ACCOUNT = ('tài khoản', ('Đăng ký tài khoản thế nào?', 'Quên mật khẩu tài khoản web thì làm sao?', 'Không đăng nhập được thì làm sao?', 'Đổi thông tin tài khoản ở đâu?'))
_THESIS = ('luận văn, đồ án', ('Bạn đọc luận văn, khóa luận ở đâu?', 'Luận văn có mượn về nhà được không?', 'Nộp khóa luận cho thư viện thế nào?', 'Tìm luận văn về logistics'))
_DIGITAL = ('tài liệu số', ('Tìm tài liệu số và tải ebook thế nào?', 'Tra cứu thư viện số UTH ở đâu?', 'Đăng ký tài khoản thư viện số UTH thế nào?',
                            'Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'))
_BOOKS = ('sách', ('Cách tìm sách thế nào?', 'Mượn sách trên website thế nào?', 'Sách mới nhất trong thư viện', 'Không tìm thấy sách cần thì làm sao?'))
_ROOM = ('phòng đọc', ('Thư viện còn chỗ ngồi trống không?', 'Có được mang laptop vào phòng đọc không?', 'Mang đồ ăn vào thư viện được không?',
                       'Có thể đặt phòng học nhóm trong thư viện qua chatbot không?'))
_SERVICES = ('dịch vụ của thư viện', ('Mượn sách trên website thế nào?', 'Thư viện mở cửa mấy giờ?', 'Làm thẻ thư viện thế nào?', 'Thư viện có máy in, photocopy không?'))
_HOURS = ('giờ mở cửa', ('Thư viện mở cửa mấy giờ?', 'Thứ Bảy thư viện mở cửa mấy giờ?'))
_PLACE = ('địa chỉ', ('Thư viện UTH ở đâu?', 'Thư viện có chỗ gửi xe không?'))
_LOST = ('mất hoặc hỏng sách', ('Làm mất sách thư viện thì phải làm sao?', 'Làm hỏng sách thì đền thế nào?'))
_PRINT = ('in và photocopy', ('Thư viện có máy in, photocopy không?', 'Có được chụp ảnh tài liệu không?'))
_RULES = ('nội quy', ('Nội quy thư viện là gì?', 'Quy định mượn trả thế nào?'))
_WIFI = ('wifi và máy tính', ('Thư viện có wifi không?', 'Tôi có thể sử dụng máy tính và Internet tại thư viện thế nào?'))
_CITE = ('trích dẫn', ('Trích dẫn tài liệu theo APA thế nào?', 'Kiểm tra đạo văn ở đâu?'))

_NAMED = (
    (r'(?:lam |cap |mat )?the(?: (?:thu vien|sinh vien|ban doc|muon sach))?', _CARD),
    (r'(?:muc |tien |dong |nop )?(?:phi|phat|le phi)(?: (?:phat|tre han|thu vien|tre|qua han|muon sach))*|tien nong|tien phat', _FEE),
    (r'(?:viec )?muon(?: (?:va|roi))? tra(?: (?:sach|tai lieu))?', _LOANS),
    (r'(?:viec |thu tuc )?(?:dang ky )?muon(?: (?:sach|tai lieu|giao trinh))?', _BORROW),
    (r'(?:viec )?tra(?: (?:sach|tai lieu))', _RETURN),
    (r'(?:viec )?gia han(?: sach)?', _RENEW),
    (r'(?:tai khoan|dang nhap|mat khau)(?: (?:web|website|thu vien))?', _ACCOUNT),
    (r'(?:luan van|do an|khoa luan|luan an)(?: tot nghiep)?', _THESIS),
    (r'(?:tai lieu so|thu vien so|ebook|sach dien tu|tai lieu dien tu)', _DIGITAL),
    (r'(?:tim |tra cuu )?(?:sach|giao trinh|tai lieu|sach vo)', _BOOKS),
    (r'(?:phong doc|phong tu hoc|cho ngoi|phong hoc|cho hoc)', _ROOM),
    (r'(?:(?:cac |nhung )?dich vu(?: (?:cua )?thu vien)?)', _SERVICES),
    (r'(?:gio giac|gio mo cua|gio lam viec|gio phuc vu|lich lam viec|lich mo cua)(?: (?:cua )?thu vien)?', _HOURS),
    (r'(?:dia chi|duong di|cho gui xe|gui xe|co so)(?: thu vien)?', _PLACE),
    (r'(?:lam )?(?:mat|hong|hu|rach) sach|den sach|boi thuong(?: sach)?', _LOST),
    (r'(?:in an|in|photo|photocopy|in tai lieu)', _PRINT),
    (r'(?:noi quy|quy dinh)(?: (?:cua )?thu vien)?', _RULES),
    (r'(?:wifi|may tinh|mang|internet)', _WIFI),
    (r'(?:trich dan|dao van|tai lieu tham khao)', _CITE),
)
_TOPICS = tuple((re.compile(pattern), topic) for pattern, topic in _NAMED)
# These have one plain answer, which says more than a list of questions.
_ONE_ANSWER = (_HOURS, _PLACE, _LOST, _PRINT, _RULES, _WIFI, _CITE, _RETURN, _RENEW, _DIGITAL)
_ASKS_ABOUT = re.compile(
    rf'^(?:(?:(?:da|alo|hello|hi|chao|ad|admin|ban|thu vien|oi|a|{_WHO}|cho|xin|muon|can|dinh|dang|co|nho|giup|gium|duoc|tim) )*'
    rf'(?:hoi|tu van|ho tro|thac mac|tim hieu|thong tin|giai dap|noi|biet|huong dan|cau hoi|van de)(?: (?:{_WHO}|them|chut|ti|xiu|giup|gium|cho|mot|vai|dieu|cau|roi|ro|hon))*'
    r'(?: (?:ve|vu|chuyen|viec|lien quan|den|toi|may|cai|phan|khoan|muc))+|(?:ve|vu|chuyen)(?: (?:vu|chuyen|viec))*) (?P<topics>\S.*)$')
_JOINED = re.compile(r' (?:va|voi|cung|hay|hoac|roi|lan|ca)(?: (?:ca|ve|voi|vu|chuyen|viec))* ')
_CLOSING = re.compile(r'(?: (?:a|ah|nhe|nha|vay|the|ban|ad|admin|nhi|voi|oi|duoc khong|dc khong|duoc ko|khong|ay|do|nua))+$')
_ALONE_TOGETHER = re.compile(rf'^(?:(?:{_WHO}|ve|vu) )*(?P<topics>\S.*)$')


def _topic(text):
    return next((topic for pattern, topic in _TOPICS if pattern.fullmatch(text)), None)


def topic_menu(q):
    """The questions to choose from when `q`, folded, only names one or more services. None for anything that asks more."""
    if len(q) > 90:
        return None
    if re.fullmatch(rf'(?:(?:{_WHO}|cho|xin|muon|can|giup) )*dang k[iy](?: voi| a)?', q):
        return Help('Bạn muốn đăng ký tài khoản web, tài khoản thư viện số hay đăng ký mượn sách?', 'clarify',
                    suggestions=[_ACCOUNT[1][0], _DIGITAL[1][2], _BORROW[1][0]])
    if (re.fullmatch(r'(?:lam sao |cach |lam the nao )?(?:doi|dat lai|quen) mat khau (?:cua )?tai khoan thu vien(?: the nao| o dau| lam sao| a)*', q)
            or re.fullmatch(rf'tai khoan thu vien(?: cua {_WHO})? bi (?:khoa|chan|vo hieu hoa)(?: roi| a| thi sao)*', q)):
        return Help('Bạn đang dùng tài khoản website này, OPAC hay Thư viện số UTH?', 'clarify',
                    suggestions=['Tài khoản website bị khóa thì sao?' if 'mat khau' not in q else 'Đổi mật khẩu tài khoản web thế nào?',
                                 'Quên mật khẩu OPAC thì làm sao?', 'Đăng nhập Thư viện số UTH thế nào?'])
    if re.fullmatch(r'may gio(?: vay| a| the)*', q):
        return Help('Bạn hỏi giờ mở cửa, giờ đóng cửa hay giờ phục vụ hôm nay?', 'clarify',
                    suggestions=['Thư viện mở cửa mấy giờ?', 'Thư viện đóng cửa mấy giờ?', 'Hôm nay thư viện có mở cửa không?'])
    asked = _ASKS_ABOUT.match(q)
    named = asked or _ALONE_TOGETHER.match(q)
    if not named:
        return None
    parts = [part for part in _JOINED.split(_CLOSING.sub('', named['topics'])) if part]
    topics = list(dict.fromkeys(_topic(part) for part in parts[:5]))
    if None in topics or len(topics) == 1 and (topics[0] in _ONE_ANSWER or not asked and len(parts) == 1 and topics[0] is not _CARD):
        return None
    if len(topics) == 1:
        label, questions = topics[0]
        more = ' Cần tìm một cuốn, bạn nhắn thẳng tên sách, tác giả hoặc môn học.' if topics[0] is _BOOKS else ''
        return Help(f'**Bạn cần biết gì về {label}?** Bạn chọn một câu bên dưới, hoặc viết rõ hơn một chút nhé.{more}', 'clarify', suggestions=list(questions))
    each = 2 if len(topics) == 2 else 1
    labels = [label for label, _ in topics]
    return Help(f'**Mình trả lời từng việc nhé: {", ".join(labels[:-1])} và {labels[-1]}.** Bạn cần câu nào trước?', 'clarify',
                suggestions=[question for _, questions in topics for question in questions[:each]][:4])
