"""Explains the subject behind a shelf number, such as "658.4" or "kệ 658 ở đâu".

The library shelves by the Dewey Decimal Classification: the first digits name the subject.
"""
import re

from .reader_help import Help

_CLASSES = {
    '0': 'thông tin, tin học và tác phẩm tổng quát', '1': 'triết học và tâm lý học', '2': 'tôn giáo', '3': 'khoa học xã hội', '4': 'ngôn ngữ',
    '5': 'khoa học tự nhiên và toán học', '6': 'công nghệ và khoa học ứng dụng', '7': 'nghệ thuật và giải trí', '8': 'văn học', '9': 'lịch sử và địa lý',
}
_DIVISIONS = {
    '004': 'tin học', '005': 'lập trình và phần mềm', '006': 'trí tuệ nhân tạo và đồ họa máy tính', '320': 'chính trị', '330': 'kinh tế', '332': 'tài chính, ngân hàng', '335': 'chủ nghĩa xã hội',
    '340': 'luật', '343': 'luật thương mại, thuế và vận tải', '370': 'giáo dục', '380': 'thương mại, truyền thông và vận tải', '387': 'vận tải đường thủy', '388': 'vận tải đường bộ',
    '420': 'tiếng Anh', '510': 'toán học', '515': 'giải tích', '519': 'xác suất và thống kê', '530': 'vật lý', '540': 'hóa học', '620': 'kỹ thuật', '621': 'kỹ thuật cơ khí, điện và điện tử',
    '623': 'kỹ thuật hàng hải và quân sự', '624': 'xây dựng công trình', '625': 'đường sắt và đường bộ', '627': 'công trình thủy', '628': 'kỹ thuật môi trường', '629': 'phương tiện giao thông và tự động hóa',
    '650': 'quản trị kinh doanh', '657': 'kế toán', '658': 'quản trị', '690': 'xây dựng nhà cửa',
}
_ASKS = re.compile(
    r'^(?:(?:toi|minh|em|cho|hoi|sach|cuon|co|thay|ghi|tren gay|cac|nhung) )*(?:ky hieu|ma so|ma|so|ky hieu xep gia|so phan loai|ma phan loai|ddc|dewey|ke sach|ke|day ke)(?: (?:xep gia|phan loai|ddc|dewey|sach|tren gay|ghi|la))* '
    r'(?P<number>\d{3})(?: \d{1,6})?(?: [a-z]{1,3}\d{0,4}[a-z]?)?(?: (?:thi|la|nghia|co nghia|thuoc|nam|o|cua|ve))* (?:sach gi|gi|loai (?:gi|nao)|sach nao|sach ve gi|nganh (?:gi|nao)|nhom nao|chu de (?:gi|nao)|dau|ke nao|cho nao|mon (?:gi|nao))(?: (?:vay|a|the|nhi))*$')


def shelf_number_reply(q, question):
    """The subject of the shelf number asked about, or None."""
    asked = _ASKS.match(q)
    if not asked:
        return None
    number = asked['number']
    typed = re.search(rf'{number}(?:[.,]\d+)?', question)
    topic = _DIVISIONS.get(number) or _DIVISIONS.get(f'{number[:2]}0')
    group = _CLASSES[number[0]]
    return Help(
        f'**Ký hiệu {typed[0] if typed else number} thuộc nhóm {topic or group}.** Thư viện xếp sách theo khung phân loại Dewey: các số bắt đầu bằng {number[0]} là {group}.\n\n'
        '- Các số sau dấu chấm chia nhỏ chủ đề. Chữ cái phía sau thường lấy từ tên tác giả hoặc tên sách.\n'
        '- Đến kệ có dãy số chứa ký hiệu này, hoặc đưa ký hiệu cho thủ thư.',
        'answered', suggestions=[f'Tìm sách {topic.split(",")[0] if topic else group.split(" và ")[0]}', 'Tìm sách trên kệ thế nào?', 'Ký hiệu xếp giá là gì?'])
