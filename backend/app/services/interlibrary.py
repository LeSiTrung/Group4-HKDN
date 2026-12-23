"""Questions about borrowing through the linked libraries (MLTV)."""

import re

from .rag_service import normalize
from .replies import markdown_link, result, source

_INTERLIBRARY_PDF_URL_FRAGMENT = '2025.07.08_chinhsachmuonlienthuvien.pdf'
_INTERLIBRARY_TAKE_HOME_NOTE = (
    'Về điều kiện mang sách về (theo chính sách MLTV UTH–Đại học Bách khoa): '
    'quyền mang sách về phụ thuộc từng tài liệu và quy định của thư viện giữ sách. '
    'Chính sách cho mượn những tài liệu có từ 02 bản trở lên hoặc tài liệu được mượn về theo quy định của từng đơn vị; '
    'không cho mượn tài liệu chỉ có 01 bản (bản duy nhất), tài liệu quý hiếm và tài liệu chỉ được đọc tại chỗ. '
    'Lưu ý: việc chỉ tìm thấy một cuốn trong kết quả tra cứu không chứng minh thư viện chỉ có một bản.'
)


def answer_interlibrary(intent_q, index_rows):
    asks_take_home = bool(
        re.search(
            r'\b(?:(?:mang|dem|muon)(?: sach| tai lieu)? ve|doc tai cho|duoc muon (?:khong|ve)|'
            r'tai lieu nao|loai tai lieu|ban duy nhat|0?1 ban|quy hiem)\b',
            intent_q,
        )
    )
    policies = [row for row in index_rows if row['category'] == 'interlibrary']
    if not policies:
        announcements = [
            row for row in index_rows
            if row['category'] == 'support'
            and re.search(
                r'\b(?:lien thu vien|mltv)\b',
                normalize(' '.join([row['title'], row['question'], *row.get('keywords', [])])),
            )
        ]
        if announcements:
            parts = [row['answer'].strip() for row in announcements]
            if asks_take_home:
                parts.append(
                    'Lưu ý: kho hiện chỉ có thông báo triển khai dịch vụ, chưa đủ nội dung chính sách chi tiết '
                    'để xác minh quyền mang sách về cho từng tài liệu. Việc có hợp tác không đồng nghĩa mọi cuốn sách đều được mang về.'
                )
            links = [markdown_link(row['source_title'], row['source_url']) for row in announcements if row.get('source_url')]
            if links:
                parts.append('Nguồn: ' + ' · '.join(dict.fromkeys(links)))
            return result('\n\n'.join(parts), 'needs_confirmation', [source(row) for row in announcements])
        return result('Mình chưa có thông tin về dịch vụ mượn liên thư viện. Bạn có thể hỏi thư viện đã cấp tài khoản cho mình.', 'not_found')

    parts = []
    has_official_pdf = False
    for row in policies:
        parts.append(row['answer'].strip())
        if _INTERLIBRARY_PDF_URL_FRAGMENT in (row.get('source_url') or '').lower():
            has_official_pdf = True
    combined_norm = normalize('\n\n'.join(parts))
    has_eligibility_detail = any(
        marker in combined_norm for marker in ('doc tai cho', 'ban duy nhat', '02 ban', '2 ban tro len')
    )
    if has_official_pdf and not has_eligibility_detail:
        paragraphs = [p for block in parts for p in block.split('\n\n') if p.strip()]
        insert_at = len(paragraphs) - 1 if len(paragraphs) >= 2 and normalize(paragraphs[-1]).startswith('hay xac nhan') else len(paragraphs)
        paragraphs.insert(insert_at, _INTERLIBRARY_TAKE_HOME_NOTE)
        parts = paragraphs
    elif asks_take_home and not has_eligibility_detail:
        parts.append(
            'Lưu ý: nguồn hiện có chưa xác minh cụ thể quyền mang sách về cho từng tài liệu. '
            'Việc hai thư viện có hợp tác không đồng nghĩa mọi tài liệu đều được mang về; '
            'bạn hãy xác nhận trực tiếp với thư viện giữ sách hoặc thư viện cấp tài khoản.'
        )
    if asks_take_home and 'khong chung minh' not in normalize('\n\n'.join(parts)) and has_official_pdf:
        parts.append('Lưu ý: việc chỉ tìm thấy một cuốn trong kết quả tra cứu không chứng minh thư viện chỉ có một bản.')
    links = [
        markdown_link(row['source_title'], row['source_url'])
        for row in policies
        if row.get('source_url') and row['source_url'] not in '\n'.join(parts)
    ]
    if links:
        parts.append('Nguồn: ' + ' · '.join(dict.fromkeys(links)))
    return result('\n\n'.join(parts), 'needs_confirmation', [source(row) for row in policies])
