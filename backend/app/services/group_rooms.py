"""Questions about the group study rooms."""

import re
import unicodedata

from .rag_service import normalize
from .replies import is_courtesy, markdown_link, result, source

GROUP_ROOM = re.compile(r'\b(?:phong hoc nhom|phong doc nhom|hoc nhom)\b')


def rejects_room_booking(intent_q):
    return bool(
        re.search(
            r'\b(?:khong|khong phai|khong muon|khong can|khong dinh|chua|khong he) '
            r'(?:hoi |muon |can |dinh )?(?:ve )?(?:dat|dang ky|giu) (?:phong|cho)\b',
            intent_q,
        )
        or re.search(
            r'\bchi hoi (?:ve )?(?:quy dinh|thong tin|duoc mang|mang|laptop|may tinh|the|so nguoi|thoi luong|nguon)\b',
            intent_q,
        )
    )


def _recent_group_room_context(history):
    for turn in reversed((history or [])[-4:]):
        norm = normalize(turn.get('content') or '')
        if not norm or is_courtesy(norm):
            continue
        if GROUP_ROOM.search(norm) or re.search(r'\b(?:dat phong|giu phong|hoc tap ca nhan hoc nhom)\b', norm):
            return True
    return False


_GROUP_ROOM_CARD_RE = re.compile(
    r'\b(?:the (?:gi|nao|sinh vien|ban doc|thu vien|can bo|giang vien)|'
    r'(?:can|mang|xuat trinh|dung|loai) the|xuat trinh|giay to)\b'
    r'|(?<!\bco )(?<!\bnhu )(?<!\bcu )(?<!\bse )\bthe\b(?! (?:nao|nay|do|ay|thi|ma|la|dat|muon|giu|dang|vao|di|ra|hoc|doc|duoc|khong|tim|xem|gui|hoi|tra)\b)'
)


def is_group_room_info_query(intent_q, history):
    mentions_room = bool(GROUP_ROOM.search(intent_q) or re.search(r'\bphong hoc\b', intent_q))
    rejects_booking = rejects_room_booking(intent_q)
    in_context = _recent_group_room_context(history) if not mentions_room else False
    if not (mentions_room or in_context):
        return False
    if not mentions_room and in_context and not (
        rejects_booking
        or _GROUP_ROOM_CARD_RE.search(intent_q)
        or re.search(r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang gi|so nguoi|thoi luong|quy dinh|noi quy|nguon)\b', intent_q)
    ):
        return False
    asks_info = bool(
        _GROUP_ROOM_CARD_RE.search(intent_q)
        or re.search(
            r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang (?:gi|vao|do)|vat dung|do dung|'
            r'quy dinh|noi quy|dieu kien|quy tac|luu y|'
            r'so nguoi|bao nhieu nguoi|may nguoi|toi thieu|toi da|si so|suc chua|quy mo nhom|'
            r'thoi luong|bao lau|may tieng|may gio|bao nhieu gio|gioi han thoi gian|thoi gian su dung)\b',
            intent_q,
        )
    )
    return asks_info or rejects_booking


def answer_group_room(intent_q, history, index_rows):
    """Answer group-study-room info/clarification turns grounded in reading-room and group-room sources."""
    if not is_group_room_info_query(intent_q, history):
        return None
    index_rows = index_rows() if callable(index_rows) else index_rows
    rejects_booking = rejects_room_booking(intent_q)
    asks_laptop = bool(re.search(r'\b(?:laptop|may tinh ca nhan|may tinh xach tay|mang (?:gi|vao|do)|vat dung|do dung)\b', intent_q))
    asks_card = bool(_GROUP_ROOM_CARD_RE.search(intent_q))
    asks_rules = bool(re.search(r'\b(?:quy dinh|noi quy|dieu kien|quy tac|luu y)\b', intent_q))
    asks_booking_policy = (not rejects_booking) and bool(
        re.search(r'\b(?:dat truoc|co phai dat|co can dat|dang ky truoc|quy trinh dat|cach dat)\b', intent_q)
    )
    asks_capacity = bool(re.search(r'\b(?:so nguoi|bao nhieu nguoi|may nguoi|toi thieu|toi da|si so|suc chua|quy mo nhom)\b', intent_q))
    asks_duration = bool(re.search(r'\b(?:thoi luong|bao lau|may tieng|may gio|bao nhieu gio|gioi han thoi gian|thoi gian su dung)\b', intent_q))
    show_reading_details = asks_laptop or asks_card or asks_rules or rejects_booking

    reading_room = max(
        (
            r for r in index_rows
            if r['category'] == 'reading_room' and r['status'] in ('reviewed_public', 'verified')
        ),
        key=lambda r: r.get('checked_at') or '',
        default=None,
    )
    group_room = max(
        (
            r for r in index_rows
            if r['category'] == 'support'
            and re.search(r'\b(?:dat phong|hoc nhom)\b', normalize(r['question'] + ' ' + r['answer']))
        ),
        key=lambda r: r.get('checked_at') or '',
        default=None,
    )

    sections = []
    refs = []
    if show_reading_details and reading_room:
        rr_raw = unicodedata.normalize('NFC', reading_room['answer'])
        rr_norm = normalize(rr_raw)
        rr_has_card = bool(
            re.search(r'\bthẻ\b', rr_raw, re.IGNORECASE)
            if any(ord(c) > 127 and c.isalpha() for c in rr_raw)
            else re.search(r'(?<!\bco )\bthe\b', rr_norm)
        )
        bullets = []
        if (asks_card or asks_rules or rejects_booking) and rr_has_card:
            bullets.append('• **Thẻ:** Xuất trình thẻ cán bộ, giảng viên hoặc sinh viên.')
        if (asks_laptop or asks_rules or rejects_booking) and re.search(r'\b(?:may tinh ca nhan|laptop|may tinh xach tay)\b', rr_norm):
            bullets.append('• **Laptop / vật dụng:** Được mang máy tính cá nhân (laptop), sách, tập vở và dụng cụ học tập.')
        if bullets:
            rr_link = markdown_link(reading_room['source_title'], reading_room['source_url'])
            sections.append(
                '**Phần đã có căn cứ (áp dụng cho phòng đọc):**\n'
                f'Theo trang {rr_link}:\n'
                + '\n'.join(bullets)
                + '\n\nLưu ý: nội dung trên là quy định đối với **phòng đọc**; '
                'kho dữ liệu hiện chưa có xác nhận riêng rằng toàn bộ quy định này áp dụng nguyên vẹn cho **phòng học nhóm**.'
            )
            refs.append(source(reading_room))
    elif show_reading_details:
        sections.append(
            '**Phần đã có căn cứ:** Kho dữ liệu hiện chưa có hướng dẫn đã duyệt về việc mang laptop hoặc loại thẻ cho phòng đọc và phòng học nhóm.'
        )

    missing_items = []
    if asks_booking_policy:
        missing_items.append('• Có cần đặt trước hay không, quy trình đặt phòng và lịch trống.')
    if asks_capacity:
        missing_items.append('• Số lượng người (tối thiểu / tối đa).')
    if asks_duration:
        missing_items.append('• Thời lượng sử dụng mỗi lượt.')
    if asks_rules and not (asks_booking_policy or asks_capacity or asks_duration):
        missing_items.append('• Quy định riêng về đặt trước, số người và thời lượng cho phòng học nhóm.')

    if group_room:
        gr_link = markdown_link(group_room['source_title'], group_room['source_url'])
        if missing_items:
            sections.append(
                '**Phần chưa được xác nhận riêng cho phòng học nhóm:**\n'
                f'Trang {gr_link} hiện chỉ có nội dung chờ cập nhật nên chưa có thông tin xác nhận về:\n'
                + '\n'.join(missing_items)
            )
        else:
            sections.append(
                '**Phần chưa được xác nhận:**\n'
                f'Trang {gr_link} hiện chỉ có nội dung chờ cập nhật nên chưa xác nhận quy định áp dụng riêng cho phòng học nhóm.'
            )
        refs.append(source(group_room))
    elif missing_items:
        sections.append(
            '**Phần chưa được xác nhận riêng cho phòng học nhóm:**\n' + '\n'.join(missing_items)
        )
    else:
        sections.append('**Phần chưa được xác nhận:** Quy định áp dụng riêng cho phòng học nhóm hiện chưa có trong kho dữ liệu.')

    sections.append('Bạn vui lòng liên hệ thư viện để xác nhận quy định hiện hành áp dụng cho phòng học nhóm.')
    return result('\n\n'.join(sections), 'needs_confirmation', refs)
