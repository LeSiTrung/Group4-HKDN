"""Distinguish verified UTH e-card use from unverified substitute credentials."""
import re

from .rag_service import normalize

_CARD_GUIDE = (
    'Phòng Đào tạo UTH — Hướng dẫn sử dụng thẻ sinh viên điện tử',
    'https://daotao.ut.edu.vn/huong-dan-su-dung-the-sinh-vien-dien-tu-uth/',
)
_LOAN_RULE = (
    'LIC UTH — Quy định mượn – trả tài liệu',
    'https://lic.ut.edu.vn/quy-dinh-muon-tra-tai-lieu/',
)
_HELP = (
    'LIC UTH — Hỗ trợ nhanh',
    'https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/',
)
_SUPPORT_LINK = '[Cổng hỗ trợ trực tuyến UTH](https://support.ut.edu.vn/)'

_VNEID = re.compile(r'\b(?:vneid|vn eid|vn e id|vne id)\b')
_UTH_APP = re.compile(r'\b(?:ung dung|app) uth\b')
_E_CARD = re.compile(r'\b(?:the (?:sinh vien|sv) (?:dien tu|so)|the (?:tren|trong) (?:app|ung dung) uth)\b')
_LIBRARY_USE = re.compile(r'\b(?:thu vien|phong doc|quay (?:thu thu|muon|tra)|(?:muon|tra) (?:sach|tai lieu))\b')
_SHOW_CARD = re.compile(r'\b(?:xuat trinh|trinh|quet|xac nhan tu cach)\b')
_ACCEPTS_CARD = re.compile(r'\b(?:dung|xuat trinh|trinh|chap nhan|nhan|thay|su dung|quet|duoc khong)\b')
_UNRELATED = re.compile(
    r'\b(?:bach khoa|hcmut|lien thu vien|thu vien mau|sach mau|'
    r'(?:tim|tra cuu|goi y) (?:(?:giup|ho) )?(?:(?:cho )?(?:em|minh|toi) )?'
    r'(?:(?:mot|[1-9][0-9]*) )?(?:(?:cuon|quyen) )?(?:sach|tai lieu|giao trinh|theo nhan de)|'
    r'sach ve|tac gia|isbn|ddc|'
    r'(?:dang nhap|dang ky|xac thuc) (?:(?:vao|tren|tai) )?'
    r'(?:thu vien (?:so|dien tu)|tai khoan (?:thu vien|ban doc))|'
    r'opac|dspace|mo cua|dong cua|gio phuc vu|gia han|qua han|tien phat|wifi|dat phong)\b'
)
_OTHER_AUDIENCE = re.compile(
    r'\b(?:hoc vien(?: cao hoc| sau dai hoc)?|cao hoc|sau dai hoc|nghien cuu sinh|vua lam vua hoc|tai chuc|'
    r'cuu sinh vien|khong (?:phai )?(?:sinh vien )?(?:dai hoc )?chinh quy|nguoi ngoai truong)\b'
)
_CARD_IMAGE = re.compile(r'\b(?:(?:anh|hinh) chup(?: man hinh)?|chup man hinh|anh man hinh|screenshot|ban in)\b')
_CONTACT = re.compile(r'\b(?:hoi|lien he|gui yeu cau|kiem tra|xac nhan|xin xac nhan)\b')
_CONTACT_WHERE = re.compile(r'\b(?:o dau|cho nao|ben nao|kenh nao|trang nao|hoi ai|lien he ai|link nao|lam the nao)\b')
_VNEID_FOLLOWUP = re.compile(r'^(?:con|vay|the) (?:vneid|vn eid|vn e id|vne id)(?: thi (?:sao|duoc khong))?(?: a)?$')


# Only a short elliptical question about a limitation can inherit the card subject.
_APP_LIMITATION_FOLLOWUP = re.compile(
    r'(?:(?:con|vay|the) )?(?:neu )?(?:(?:em|minh|toi) )?'
    r'(?:(?:chi )?co |la )?'
    rf'(?:{_CARD_IMAGE.pattern}(?: the)?|{_OTHER_AUDIENCE.pattern})'
    r'(?: thi)?(?: sao| (?:co )?(?:duoc|dung duoc|su dung duoc) khong)?(?: a)?'
)


def mentioned_reader_credentials(q):
    kinds = {name for name, marker in (('vneid', _VNEID), ('app', _E_CARD)) if marker.search(q)}
    if not kinds and (q == 'the' or re.search(r'\b(?:the (?:sinh vien|sv|thu vien)|giay to)\b', q)):
        kinds.add('card')
    return kinds


def _card_intent(q, *, library_entry=False):
    if _UNRELATED.search(q):
        return None
    library_use = library_entry or _LIBRARY_USE.search(q)
    if _VNEID.search(q):
        if library_use and _ACCEPTS_CARD.search(q):
            return 'vneid'
        return None
    if library_use and (_E_CARD.search(q) or (_UTH_APP.search(q) and _SHOW_CARD.search(q))):
        return 'app'
    if _UTH_APP.search(q) and _E_CARD.search(q) and _ACCEPTS_CARD.search(q):
        return 'app'
    return None


def _recent_card_intent(history, is_courtesy, selection_for):
    # Carry the subject through a short clarification, never across a new topic.
    for turn in reversed((history or [])[-8:]):
        if turn['role'] != 'user':
            continue
        q = normalize(turn['content'])
        if is_courtesy(q):
            continue
        # History retains the original utterance, including any excluded topic.
        selection = selection_for(turn['content'], q) if selection_for else None
        if selection:
            text, topic = selection
            return _card_intent(normalize(text)) if topic == 'card' else None
        return _card_intent(q)
    return None


def _sources(*refs):
    return [{'title': title, 'url': url, 'checked_at': '2026-12-20'} for title, url in refs]


def reader_card_guidance(question, history, *, is_courtesy, library_entry=False, selection_for=None):
    if len(question) > 600 or '://' in question:
        return None
    q = normalize(question)
    intent = _card_intent(q, library_entry=library_entry)
    support = (
        f'Hỏi quầy thư viện của cơ sở bạn định đến qua {_SUPPORT_LINK}. '
        'Ghi rõ bạn cần vào phòng đọc hay làm thủ tục mượn–trả và loại giấy tờ muốn xuất trình.'
    )
    if not intent and len(q) <= 150 and not _UNRELATED.search(q):
        if _CONTACT.search(q) and _CONTACT_WHERE.search(q):
            previous = _recent_card_intent(history, is_courtesy, selection_for)
            if previous == 'vneid':
                return (
                    'Để biết quầy có nhận VNeID thay thẻ hay không, bạn cần hỏi trực tiếp. ' + support,
                    'needs_confirmation',
                    _sources(_LOAN_RULE, _HELP),
                )
            if previous == 'app':
                help_text = (
                    support + ' Nếu thẻ sinh viên điện tử không hiển thị hoặc sai thông tin, '
                    'chọn mục Công tác Thông tin – Thư viện, rồi chọn Trang cá nhân GV/Sinh viên trên cổng.'
                )
                return help_text, 'answered', _sources(_CARD_GUIDE, _HELP)
        if _VNEID_FOLLOWUP.fullmatch(q) and _recent_card_intent(history, is_courtesy, selection_for):
            intent = 'vneid'
        elif (_APP_LIMITATION_FOLLOWUP.fullmatch(q)
              and _recent_card_intent(history, is_courtesy, selection_for) == 'app'):
            intent = 'app'

    app_card = (
        '**Thẻ sinh viên điện tử trên app UTH:** Hướng dẫn của Phòng Đào tạo áp dụng cho sinh viên đại học chính quy '
        'đang học tại UTH. Để xác nhận tư cách sinh viên ở thư viện, hãy mở mục Thẻ sinh viên điện tử và '
        'xuất trình trực tiếp trong ứng dụng.'
    )
    if intent == 'vneid':
        return (
            '**VNeID:** Mình chưa tìm thấy nguồn công khai xác nhận thư viện UTH chấp nhận VNeID thay thẻ. '
            'Trang Quy định mượn–trả có nêu một số giấy tờ nhưng không đề cập VNeID; không thể suy ra '
            'quầy sẽ chấp nhận hay từ chối.\n\n' + app_card + '\n\n' + support,
            'needs_confirmation',
            _sources(_CARD_GUIDE, _LOAN_RULE, _HELP),
        )
    if intent == 'app':
        limitations = []
        if _OTHER_AUDIENCE.search(q):
            limitations.append('Hướng dẫn này không nêu áp dụng cho nhóm bạn hỏi.')
        if _CARD_IMAGE.search(q):
            limitations.append('Hướng dẫn không xác nhận ảnh chụp hoặc bản in thay cho thẻ mở trực tiếp trong app.')
        if limitations:
            return (
                app_card + '\n\n' + ' '.join(limitations) + ' ' + support,
                'needs_confirmation',
                _sources(_CARD_GUIDE, _HELP),
            )
        return (
            app_card + '\n\nThẻ dùng để xác nhận tư cách, không thay các điều kiện mượn–trả của thư viện.',
            'answered',
            _sources(_CARD_GUIDE),
        )
    return None
