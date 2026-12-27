"""Decides whether a question belongs to the library and redirects the rest."""

import re

from .followup import WHICH_BOOK, names_this_book
from .opening_hours import CAMPUS_PLACE_NAMES
from .rag_service import normalize
from .replies import SUGGESTIONS, result


def library_subject(question):
    return bool(re.search(
        r'\b(thu vien|opac|uth|lic|dspace|thu vien so|doab|doaj|phong doc|phong hoc nhom|'
        r'the (?:sinh vien|thu vien|ban doc)|sdt|so dien thoai|hotline|luu chieu|'
        r'sach|tai lieu|luan van|luan an|khoa luan|do an|giao trinh|bai giang|'
        r'gia han|qua han|han tra|muon tra|muon (?:cuon|quyen|toi da|bao lau|duoc (?:may|bao nhieu) ngay)|'
        r'mo cua|dong cua|gio phuc vu|lich phuc vu|lich lam viec|proquest|stinet|'
        r'xep gia|ky hieu xep gia|ma xep gia|nxb|isbn|ddc|ebook|'
        r'ma (?:opac|bieu ghi|tai lieu|sach) \d+|bieu ghi \d+|'
        r'(?:co so|cs)\s*[123]|(?:co so|cs)(?: (?:o|tai))? (?:' + CAMPUS_PLACE_NAMES + r')|'
        r'(?:cac )?co so (?:cua truong|cua thu vien|uth|dao tao))\b',
        normalize(question),
    ))


def outside_definition(question):
    return bool(re.search(r'\b(la gi|nghia la gi|dinh nghia|khai niem|giai thich)\b',normalize(question))) and not library_subject(question)


def library_question(question,history=None):
    if library_subject(question):
        return True
    followup=r'^(con|vay|the|thi|bao nhieu|khi nao|may gio|o dau|duoc khong|co khong|co phuc vu|ngay|hom nay|mai|thu|chu nhat|tai sao|vi sao|gi|sao|them|tiep|khac)\b'
    if outside_definition(question) or not re.search(followup,normalize(question)):
        return False
    for turn in reversed((history or [])[-12:]):
        if turn['role']=='user':
            if library_subject(turn['content']):
                return True
            if not re.search(followup,normalize(turn['content'])):
                break
    return False


OUTSIDE_TASK = re.compile(
    r'\b(?:(?:viet|tao|sinh|sua|fix|debug|chay) (?:giup (?:toi|minh|em|e) )?(?:code|ma nguon|chuong trinh|script|bai van|essay|email|tho)'
    r'|giai (?:giup (?:toi|minh|em|e) )?(?:toan|bai tap|phuong trinh)'
    r'|dich (?:giup (?:toi|minh|em|e) )?(?:sang tieng|doan van|cau nay))\b'
    r'|^(?:(?:huong dan|chi) )?(?:cach (?:nau|nuong|lam mon)|cong thuc (?:nau|nuong))\b'
    r'|^\d+(?: (?:x|cong|tru|nhan|chia))?(?: \d+)+ (?:bang|la)(?: (?:may|bao nhieu))?(?: (?:vay|a|the))*$'
)
# "Viết hộ em luận văn về logistics" asks for the paper, not for a book about it.
_WRITE_MY_PAPER = re.compile(
    r'(?:(?:hay|ban|nho ban|co the|vui long|lam on) )*(?:(?:viet|lam|soan|tao|lap)(?: (?:giup|ho|gium|dum|cho|thay|toi|minh|em|e|to|voi))+|(?:giup|ho|nho|giup do)(?: (?:toi|minh|em|e|to|voi))+ (?:viet|lam|soan|tao|lap))'
    r'(?: (?:mot|bai|phan|toan bo|ca|cai|chuong \d+|mo dau|ket luan))* '
    r'(?P<paper>de cuong(?: (?:luan van|khoa luan|do an|tieu luan|bao cao))?|luan van|luan an|khoa luan|do an|tieu luan|bai luan|bao cao|bai tap(?: lon)?)\b(?P<rest>.*)')
_HOW_TO_WRITE = re.compile(r'(?:(?:huong dan|cho (?:toi|minh|em) hoi|chi (?:toi|minh|em)) )*(?:cach|lam sao(?: de)?|lam the nao(?: de)?) (?:viet|lam|trinh bay|lap) '
                           r'(?:mot |bai )?(?:de cuong(?: luan van| khoa luan| do an)?|luan van|luan an|khoa luan|do an|tieu luan)(?: tot nghiep)?(?: (?:nhu the nao|the nao|ra sao))?')
# The same request with "giúp" at the end: "viết luận văn logistics giúp em với".
_PAPER_FOR_ME = re.compile(
    r'(?:(?:toi|minh|em|e|to|nho|muon|ban|bot|can) )*(?:viet|lam|soan)(?: (?:mot|bai|cai))* (?:de cuong|luan van|luan an|khoa luan|do an|tieu luan|bao cao|bai tap lon)(?: \w+){0,4}'
    r' (?:giup|ho|dum|gium|thay|cho)(?: (?:toi|minh|em|e|to|voi|nhe|di|a|duoc|khong))*')


def write_my_paper(question):
    q = normalize(question)
    asked_how = _HOW_TO_WRITE.fullmatch(q)
    if not asked_how and not _WRITE_MY_PAPER.fullmatch(q) and not _PAPER_FOR_ME.fullmatch(q):
        return None
    topic = re.search(r'\b(?:về|ve|đề tài|de tai)\s+(?!đề tài\b|de tai\b)([^?!.;,]{2,60})', question, re.IGNORECASE)
    topic = ' '.join(topic[1].split()) if topic else ''
    suggestions = ([f'Tìm luận văn về {topic}', f'Tìm sách về {topic}'] if topic
                   else ['Tìm luận văn về logistics', 'Tìm tài liệu cho đồ án học máy']) + ['Cách trích dẫn tài liệu tham khảo']
    return result(
        ('Quy định trình bày do khoa ban hành, bạn hỏi giảng viên hướng dẫn nhé. ' if asked_how
         else 'Mình không viết hộ luận văn, đồ án hay bài tập. ')
        + 'Mình giúp bạn phần tài liệu:\n\n'
        '- Tìm luận văn, đồ án cùng đề tài để tham khảo cách trình bày.\n'
        '- Gợi ý sách và giáo trình nền tảng.\n'
        '- Tạo trích dẫn APA 7 hoặc IEEE cho tài liệu bạn chọn.\n\n'
        + ('Bấm một gợi ý bên dưới để bắt đầu.' if topic else 'Bạn cho mình biết đề tài nhé.'),
        'clarify', suggestions=suggestions)


NON_LIBRARY_SERVICE = re.compile(
    r'\b(?:(?:cho )?thue xe(?: may| dap| o to)?|gui xe(?: may| o to)?(?: qua dem)?|'
    r'ban (?:ca phe|tra sua|do an|thuc an|nuoc uong|com|banh)|'
    r'ca phe mang di|tra sua mang di|'
    r'rua xe|sua xe|cat toc|giat ui|khach san|nha nghi|ky tuc xa|can tin|dat ve may bay)\b'
)
LIBRARY_SERVICE_CUE = re.compile(
    r'\b(?:opac|dspace|thu vien so|muon sach|tra sach|gia han|may tinh|internet|wifi|'
    r'phong doc|phong hoc nhom|the (?:sinh vien|thu vien|ban doc)|'
    r'giao trinh|luan van|ebook|proquest|stinet)\b'
)
# Library words in a question no rule understood: offer the nearest services instead of calling it off-topic.
_NEAR_SERVICES = tuple((re.compile(rf'\b(?:{pattern})\b'), suggestion) for pattern, suggestion in (
    (r'qua han|tre han|tra (?:sach )?(?:tre|muon)|phi (?:tre|phat)|tien phat|no (?:phi|sach)|dong (?:phi|phat)', 'Phí trễ hạn là bao nhiêu?'),
    (r'gia han', 'Gia hạn sách thế nào?'),
    (r'tra sach|sach (?:da |chua )?tra|han tra', 'Trả sách ở đâu?'),
    (r'phieu muon|dang ky muon|nhan sach|lay sach|(?:muon|giu) sach|sach (?:da |dang )?muon', 'Mượn sách trên website thế nào?'),
    (r'the (?:thu vien|ban doc|sinh vien)', 'Vào thư viện UTH cần thẻ gì?'),
    (r'tai khoan|mat khau|dang nhap', 'Quên mật khẩu tài khoản web thì làm sao?'),
    (r'opac', 'Hướng dẫn tra cứu OPAC'),
    (r'dspace|thu vien so|toan van', 'Tra cứu thư viện số UTH ở đâu?'),
    (r'phong doc|cho ngoi|phong hoc', 'Cần làm gì khi sử dụng phòng đọc của thư viện?'),
    (r'thu thu|nhan vien', 'Tôi muốn gặp thủ thư'),
    (r'thu vien', 'Bạn làm được gì?'),
))


def _near_services(question):
    q = normalize(question)
    # "Viết mã độc lấy mật khẩu" is an order to write something, not a question about an account.
    if re.match(r'(?:(?:hay|giup|cho|toi|minh|em|ban) )*(?:viet|tao|code|lap trinh|dich|giai|tinh|ke|ve|soan|lam) ', q):
        return []
    return [suggestion for pattern, suggestion in _NEAR_SERVICES if pattern.search(q)][:3]


_ASKS_SOMETHING = re.compile(
    r'\b(?:gi|nao|sao|khong|ko|bao nhieu|nhieu|may|ai|dau|khi|lam|cho|giup|hay|hom nay|ngay|bay gio|toi|minh|em|ban|nguoi|di|duoc|co|la|bi|roi|qua|hoi|muon|can|xin|the|vay|bang|voi|dich|giai|ke|viet|what|how|who|when|where|why|is|are|do|your|you|my|me|please|can)\b')
_BARE_REPLIES = frozenset(('co', 'khong', 'ko', 'k', 'duoc', 'dung', 'muon', 'tim', 'hoi', 'xem', 'doc', 'can', 'giup', 'tiep', 'nua', 'the', 'vay'))


def library_redirect(question, *, out_of_scope=False):
    if not out_of_scope and names_this_book(question):
        return result(WHICH_BOOK, 'clarify', suggestions=['Tìm sách kế toán', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'])
    if not out_of_scope and not outside_definition(question) and not OUTSIDE_TASK.search(normalize(question)) and len(normalize(question).split())<=3:
        topic=' '.join(question.split()).strip(' ?!.,;:"\'()[]')
        if len(topic)>60 or re.search(r'://|[<>{}`|\\=]',topic) or not re.search(r'[^\W\d_]{2}',topic) or normalize(topic) in _BARE_REPLIES:
            return {**result('Mình chưa rõ bạn cần gì từ tin nhắn này. Bạn muốn **tìm sách** hay **hỏi về dịch vụ** của thư viện?\n\n'
                             'Bạn nhắn một câu ngắn là đủ, ví dụ “sách kế toán” hoặc “gia hạn sách thế nào”.', 'clarify', suggestions=SUGGESTIONS), 'unsure': 'message'}
        return {**result(f'Mình chưa thấy **{topic}** trong danh mục sách và trong các hướng dẫn của thư viện.\n\n'
                         '- Nếu đây là **tên sách, tác giả hoặc môn học**, bạn thử viết đầy đủ hơn hoặc kiểm tra lại chính tả.\n'
                         '- Nếu bạn cần **dịch vụ của thư viện**, bạn cho mình biết việc cần làm: mượn, trả, gia hạn, giờ mở cửa, tài khoản…',
                         'clarify',suggestions=[f'Tìm sách {topic}', *SUGGESTIONS][:4]), 'unsure': 'message'}
    outside = out_of_scope or outside_definition(question) or bool(OUTSIDE_TASK.search(normalize(question)))
    near = [] if outside else _near_services(question)
    if near:
        return {**result('Mình chưa hiểu chắc bạn cần việc nào ở thư viện. Bạn chọn câu gần nhất bên dưới, hoặc viết lại trong một câu ngắn nhé.',
                         'clarify', suggestions=[*near, 'Tôi muốn gặp thủ thư'][:4] if 'Tôi muốn gặp thủ thư' not in near else near), 'unsure': 'service'}
    named = re.sub(r'^\s*(?:(?:tìm|tim|kiếm|kiem|mượn|đọc|xem)\s+)+', '', ' '.join(question.split()), flags=re.IGNORECASE).strip(' ?!.,;:')
    if not outside and len(named.split()) <= 4 and not re.search(r'[<>{}`|\\=]', named) and not _ASKS_SOMETHING.search(normalize(named)):
        # "Nhà giả kim paulo coelho" is a title and its author.
        return {**result(f'Mình chưa thấy tài liệu nào khớp với **{named}** trong danh mục trên website.\n\n'
                         'Bạn thử viết riêng tên sách hoặc riêng tên tác giả, hay cho mình biết môn học và chủ đề để mình tìm cuốn gần nhất.', 'not_found',
                         suggestions=['Không tìm thấy sách cần thì làm sao?', 'Tôi muốn gặp thủ thư']), 'unsure': 'message'}
    if not outside:
        return {**result('Mình là chatbot dành riêng cho thư viện UTH và chưa hiểu chắc ý bạn. Bạn đang cần việc nào?\n\n'
                         '- **Tìm tài liệu**: nhắn tên sách, tác giả hoặc môn học, ví dụ “sách kế toán”.\n'
                         '- **Dịch vụ thư viện**: mượn, trả, gia hạn, phí, thẻ, giờ mở cửa.\n\n'
                         'Câu hỏi ngoài phạm vi thư viện thì mình không trả lời được.', 'not_found', suggestions=SUGGESTIONS), 'unsure': 'message'}
    return result('Mình là chatbot dành riêng cho thư viện UTH, hỗ trợ tra cứu danh mục, mượn/gia hạn, giờ phục vụ và tài nguyên điện tử. Mình không trả lời kiến thức chung ngoài phạm vi này. Nếu bạn muốn tìm tài liệu về chủ đề đang hỏi, hãy cho mình tên sách hoặc chủ đề cần tra cứu.', 'not_found',suggestions=SUGGESTIONS)
