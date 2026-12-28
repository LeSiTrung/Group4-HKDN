"""Shape of every answer: sources, links, courtesy and the final reply dictionary."""

import re
from datetime import date

from . import llm_service
from .rag_service import tokens

SUGGESTIONS = ['Hướng dẫn tra cứu OPAC','Thư viện mở cửa lúc mấy giờ hôm nay?','Tôi muốn gia hạn sách']
COURTESY = ('cam on','cam on ban','thank you','thanks','ok')
COURTESY_PATTERN = re.compile(
    r'^(?:(?:da|vang|ok|oke|okay|uk|u) )?(?:(?:em|minh|toi) )?'
    r'(?:cam on(?: (?:ban|tro ly|chatbot|thu vien|ad|admin))?(?: (?:rat nhieu|nhieu))?'
    r'|thank(?:s| you)(?: (?:ban|so much|very much|nhieu))?|tks|ok(?:e|ay)?)'
    r'(?: (?:nhieu|nhe|nha|a)){0,2}$'
)
_COURTESY_LEAD = (
    r'(?:(?:da|vang|thoi|ok|oke|okay|uk|u) )?(?:(?:em|minh|toi) )?'
    r'(?:cam on(?: (?:ban|tro ly|chatbot|thu vien|ad|admin))?(?: (?:rat nhieu|nhieu))?'
    r'|thank(?:s| you)(?: (?:ban|so much|very much|nhieu))?|tks)'
    r'(?: (?:nhieu|nhe|nha|a)){0,2}'
)
_GOODBYE_CORE = r'(?:tam biet|bye(?: bye)?|goodbye)(?: (?:ban|tro ly|chatbot))?(?: (?:nhe|nha|a)){0,2}'
GOODBYE_PATTERN = re.compile(
    r'^(?:(?:' + _COURTESY_LEAD + r'|da|thoi) )?' + _GOODBYE_CORE + r'(?: ' + _COURTESY_LEAD + r')?$'
)
# "Mình tìm được rồi, cảm ơn bạn", "thôi không cần đâu, cảm ơn", "cảm ơn bạn đã giúp mình".
_WHO_THANKED = r'(?:ban|tro ly|chatbot|bot|thu vien|ad|admin|anh|chi|moi nguoi)'
_CLOSED_WITH_THANKS = re.compile(
    rf'^(?:(?:thoi|khong|ko|ok|oke|okay|okie|vang|da|duoc|tot|tuyet|hay|a|u|uh)\b(?: \w+){{0,8}}|(?:\w+ ){{0,8}}(?:roi|du|hieu|xong))'
    rf' (?:(?:em|minh|toi|e) )?(?:xin )?(?:rat )?(?:cam on|thanks?|thank you|tks)(?: {_WHO_THANKED})*(?: (?:rat|nhieu|nhe|nha|a|truoc))*$'
    rf'|^(?:(?:em|minh|toi|e) )?(?:xin )?(?:rat |chan thanh )?cam on (?:{_WHO_THANKED} )*(?:da|vi|rat nhieu vi)(?: \w+){{1,10}}$')
_ASKS = re.compile(r'\b(?:gi|nao|sao|bao nhieu|may|bao gio|o dau|the nao|hoi|cho (?:em|minh|toi) xin)\b')


def is_courtesy(norm):
    return (norm in COURTESY or bool(COURTESY_PATTERN.fullmatch(norm))
            or bool(_CLOSED_WITH_THANKS.fullmatch(norm) and not _ASKS.search(norm)))


# Imported FAQ text can predate the current presentation of citations.
FAQ_OPENINGS = (
    ('Theo trang Phục vụ mượn–trả tài liệu, bạn đọc xuất trình thẻ, tra tìm tài liệu bằng máy tính hoặc trong kho, dùng sơ đồ và bảng chỉ dẫn kệ để xác định tài liệu, rồi mang sách ra quầy thủ thư làm thủ tục ghi mượn.',
     'Mang thẻ bạn đọc và xuất trình khi làm thủ tục mượn. Tìm sách bằng máy tính hoặc trong kho. Dùng sơ đồ kho và bảng chỉ dẫn kệ để tìm đúng cuốn, rồi mang sách đến quầy thủ thư để ghi mượn.'),
    ('Theo trang Phục vụ phòng đọc của LIC, bạn đọc xuất trình', 'Xuất trình'),
    ('Trang Sử dụng máy tính & Internet hướng dẫn xuất trình', 'Xuất trình'),
    ('Trang Hỗ trợ nhanh của LIC công bố email', 'Bạn có thể liên hệ qua email'),
    ('Trang Hướng dẫn sử dụng tài nguyên thư viện tập hợp các hướng dẫn cho', 'Bạn có thể xem hướng dẫn sử dụng'),
    ('Trang Xuất bản, phát hành tài liệu của LIC giới thiệu việc', 'Thư viện hỗ trợ'),
    ('Trang Học tập cá nhân, học nhóm của LIC hiện chỉ có nội dung chờ cập nhật, chưa cung cấp quy trình đặt phòng hoặc lịch trống.',
     'Thư viện có phòng học nhóm, sinh viên ra vào tự do (nhóm phát triển website ghi nhận, tháng 12/2026). Mình chưa có quy trình đặt phòng hoặc lịch phòng trống.'),
    ('Theo mục Thư viện các cơ sở và phần địa chỉ trên trang chủ LIC:', 'Bạn có thể đến thư viện tại ba cơ sở sau.'),
)
OPAC_HOME_URL = 'https://opacthuvien.ut.edu.vn/opac/'
_OPAC_SKIP_PREFIXES = (
    'Chào bạn!',
    'Chào tạm biệt',
    'Rất vui được hỗ trợ',
    'Mình là trợ lý thư viện UTH.',
    'Mình là chatbot dành riêng',
)


def attach_opac_link(answer, references, mode):
    if not answer or not answer.strip() or 'opacthuvien.ut.edu.vn/opac' in answer:
        return answer
    if answer.startswith(_OPAC_SKIP_PREFIXES) or 'ngoài phạm vi' in answer.lower():
        return answer
    if mode not in ('faq', 'rag', 'fallback'):
        return answer
    urls = [ref.get('url', '') for ref in references if isinstance(ref, dict)]
    if any(u.startswith('https://opacthuvien.ut.edu.vn/opac/ODetail.aspx') for u in urls):
        return answer
    has_opac_source = any(u.startswith(OPAC_HOME_URL) for u in urls)
    if not has_opac_source and not re.search(r'\bOPAC\b', answer):
        return answer
    adv_url = next((u for u in urls if u.startswith('https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx')), '')
    if adv_url:
        label, url = 'Tìm kiếm nâng cao trên OPAC UTH', adv_url
    else:
        label, url = 'OPAC Thư viện UTH', OPAC_HOME_URL
    safe_url = url.replace('(', '%28').replace(')', '%29')
    return f'{answer}\n\nTruy cập trực tiếp: [{label}]({safe_url})'


def grounded_answer(answer, selected, question=''):
    """Check complete excerpts and numeric tokens against each cited record."""
    texts = {sentence for row in selected for sentence in llm_service._sentences(row['answer'])}
    parts = [' '.join(p.split()) for p in answer.split('\n\n') if p.strip()]
    # Exact sentence membership preserves figures, units, negations and conditions together.
    if not parts or not all(part in texts for part in parts):
        return False
    # A literal quote from an unrelated FAQ can still mislead the reader.
    terms = tokens(question) - {'em','giup','nhe','voi','xin','o','gi','sao','hay','vay','xem','tim','biet'}
    if not terms:
        return True
    for row in selected:
        sentences = llm_service._sentences(row['answer'])
        context = [part for part in parts if part in sentences]
        if not context:
            return False
        context.extend([row.get('question') or '', row.get('title') or ''])
        context.extend(row.get('aliases') or [])
        context.extend(row.get('keywords') or [])
        if not terms.intersection(tokens(' '.join(context))):
            return False
    return True


def source(row):
    row = dict(row)
    ref = {'title':row['source_title'], 'url':row['source_url'], 'checked_at':row['checked_at']}
    # Several guides share a page. Only reviewed sources get an endorsement.
    if row.get('published') and row.get('status') in ('verified','reviewed_public','needs_confirmation') and row.get('answer'):
        ref['excerpt'] = row['answer'][:420]+('…' if len(row['answer'])>420 else '')
        if row['status'] != 'needs_confirmation':
            ref['review'] = row['status']
            if row.get('valid_until'):
                ref['valid_until'] = row['valid_until']
    return ref


def result(answer,status='answered',sources=None,suggestions=None,mode='faq'):
    references=[]
    for citation in sources or []:
        existing = next((ref for ref in references if all(
            ref.get(key) == citation.get(key) for key in ('title','url','checked_at','review','valid_until')
        )), None)
        if existing is None:
            references.append(dict(citation))
        elif citation.get('excerpt') and citation['excerpt'] not in existing.get('excerpt',''):
            existing['excerpt'] = (existing.get('excerpt','') + '\n' + citation['excerpt']).strip()[:1000]
    if references and mode in ('faq','rag','fallback'):
        paragraphs = answer.split('\n\n')
        for index, paragraph in enumerate(paragraphs):
            for prefix, replacement in FAQ_OPENINGS:
                if paragraph.startswith(prefix):
                    paragraphs[index] = replacement + paragraph[len(prefix):]
                    break
        answer = '\n\n'.join(paragraphs)
    answer = attach_opac_link(answer, references, mode)
    return {'answer':answer,'status':status,'sources':references,'suggestions':suggestions or [],'mode':mode}


def markdown_link(label, url):
    clean_url = (url or '').strip()
    if not clean_url:
        return ''
    safe_label = ' '.join((label or 'Xem nguồn').replace('[', '(').replace(']', ')').split())
    safe_url = clean_url.replace('(', '%28').replace(')', '%29')
    return f'[{safe_label}]({safe_url})'


def format_iso_vn(value: str | None) -> str:
    if not value:
        return ''
    try:
        parsed = date.fromisoformat(value)
        return parsed.strftime('%d/%m/%Y')
    except ValueError:
        return value
