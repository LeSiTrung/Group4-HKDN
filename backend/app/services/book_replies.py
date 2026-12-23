"""Replies about one book: its metadata, editions and what the conversation already named."""

import re

from .catalog import (
    book_citations,
    book_followup,
    book_format_filter,
    book_opac_id,
    book_position,
    citation_authors,
    clean_subjects,
    clean_summary_text,
    description_content,
    direct_document_question,
    is_book_request,
    normalize_catalog,
    public_book,
    public_books_by_ids,
    search_books,
)
from .opening_hours import requested_campuses
from .rag_service import normalize
from .replies import is_courtesy, markdown_link, result

_PUBLISHER_LINE = re.compile(r'(?im)^\s*Thông tin xuất bản\s*:\s*(.+?)\s*$')
_DDC_LINE = re.compile(r'(?im)^\s*(?:Chỉ số Phân loại thập phân Dewey|DDC)\s*:\s*(.+?)\s*$')


def _extract_publisher(book):
    match = _PUBLISHER_LINE.search(book.get('description') or '')
    if not match:
        return ''
    return ' '.join(match[1].split()).strip(' ;,.')


def _extract_ddc(book):
    match = _DDC_LINE.search(book.get('description') or '')
    if not match:
        return ''
    return ' '.join(match[1].split()).strip()


def extract_conversation_slots(history):
    """Scan continuous follow-up turns beyond the 6-message LLM window without crossing topic boundaries."""
    active_book_ids = []
    active_list_book_ids = []
    active_topic = ''
    active_branch = None
    stopped_books = False
    stopped_list = False
    for turn in reversed(history or []):
        if turn['role'] == 'assistant':
            if not stopped_books:
                turn_ids = turn.get('book_ids') or []
                remembered_list = turn.get('list_book_ids') or []
                if turn_ids and not active_book_ids:
                    active_book_ids = list(turn_ids)
                    if len(turn_ids) > 1:
                        active_list_book_ids = list(turn_ids)
                        stopped_list = True
                    elif turn_ids[0] in remembered_list:
                        active_list_book_ids = list(remembered_list)
                        stopped_list = True
                    stopped_books = True
                if not active_topic and turn.get('context_query'):
                    active_topic = turn['context_query']
            elif not stopped_list:
                turn_ids = turn.get('book_ids') or []
                if len(turn_ids) > 1 and not active_list_book_ids:
                    active_list_book_ids = list(turn_ids)
                    stopped_list = True
                if not active_topic and turn.get('context_query'):
                    active_topic = turn['context_query']
            if active_branch is None:
                found_branches = requested_campuses(normalize(turn.get('content') or ''))
                if found_branches and len(found_branches) == 1:
                    active_branch = next(iter(found_branches))
            continue
        content = turn.get('content') or ''
        norm = normalize(content)
        if active_branch is None:
            found_branches = requested_campuses(norm)
            if found_branches and len(found_branches) == 1:
                active_branch = next(iter(found_branches))
        if not is_courtesy(norm):
            if not stopped_books:
                if (is_book_request(content) or direct_document_question(content)
                        or book_position(content) is not None or not book_followup(content)):
                    if not active_topic and is_book_request(content):
                        active_topic = content
                    stopped_books = True
                    stopped_list = True
            elif not stopped_list and (is_book_request(content) or book_format_filter(content) or not book_followup(content)):
                if not active_topic and is_book_request(content):
                    active_topic = content
                stopped_list = True
    return {
        'active_book_ids': active_book_ids,
        'active_list_book_ids': active_list_book_ids,
        'active_topic': active_topic,
        'active_branch': active_branch,
    }


_BOOK_NOUN = r'(?:cuon|quyen|sach|tai lieu|giao trinh)(?: sach)?'
_SAME_AUTHOR = re.compile(
    r'(?:(?:thu vien|co|con|tim|goi y|cho (?:em|toi|minh)|xem|nhung|cac) )*(?:' + _BOOK_NOUN + r' )?(?:(?:nao|gi|khac) )*'
    r'(?:cung|cua|do)(?: cung)? tac gia(?: (?:nay|do|ay))?(?: (?:voi |cua )?' + _BOOK_NOUN + r' (?:nay|do|ay|(?:so |thu )?(?:nhat|hai|ba|tu|nam|[1-5])))?'
    r'(?: (?:viet|khong|nua|nhe|a|khac))*'
    r'|tac gia (?:nay|do|ay)(?: (?:con|co|da|viet|nhung|cac))+ ' + _BOOK_NOUN + r'(?: (?:nao|gi|khac|nua|khong|a))*')


def same_author_reply(state, question, history, book_id=None):
    """Other works by the author of the book the reader is looking at."""
    if not _SAME_AUTHOR.fullmatch(normalize(question)):
        return None
    slots = extract_conversation_slots(history)
    number, ids = book_position(question), slots['active_book_ids']
    choices = (slots['active_list_book_ids'] or ids) if number else ids
    key = book_id or (choices[number - 1] if number and 1 <= number <= len(choices) else
                      choices[0] if not number and len(choices) == 1 else None)
    origin = public_book(state.db, key) if key else None
    if not origin:
        # Show the list again so the number the reader gives next still points at it.
        found = public_books_by_ids(state.db, choices)
        shown = [found[key] for key in choices if key in found]
        return {**result('Bạn muốn xem sách cùng tác giả với cuốn nào? ' + (
                             'Hãy ghi số thứ tự trong danh sách.' if shown else 'Hãy tìm một cuốn trước, hoặc ghi tên tác giả.'),
                         'clarify', suggestions=[f'Sách cùng tác giả cuốn số {n}' for n in range(1, min(len(shown), 3) + 1)]),
                **({'books': shown, 'list_book_ids': [book['id'] for book in shown]} if shown else {})}
    author = next(iter(citation_authors(origin['author'])), '')
    context = {'context_query': f'Tìm sách của tác giả {author}'}
    if not author:
        return {**result(f'Biểu ghi **{origin["title"]}** chưa ghi tên tác giả.', 'needs_confirmation', mode='catalog'), 'books': [origin]}
    name = f' {normalize_catalog(author)} '
    others = [book for book in search_books(state, author, field='author')
              if name in f" {normalize_catalog(book['author'])} "
              and normalize_catalog(book['title']) != normalize_catalog(origin['title'])]
    if not others:
        return {**result(f'Danh mục của website chỉ có **{origin["title"]}** của tác giả {author}.', mode='catalog',
                         suggestions=['Sách tương tự cuốn này']), 'books': [origin], **context}
    total, others = len(others), others[:5]
    more = ' Đây là 5 tài liệu đầu, bạn xem đủ ở **Tra cứu tài liệu** với tên tác giả này.' if total > 5 else ''
    return {**result(f'Ngoài **{origin["title"]}**, danh mục còn {total} tài liệu có tên {author}.{more}',
                     sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in others], mode='catalog'),
            'books': others, 'list_book_ids': [book['id'] for book in others], **context}


def available_metadata_fields(book):
    fields = []
    if (book.get('author') or '').strip():
        fields.append('author')
    if (book.get('year') or '').strip():
        fields.append('year')
    if _extract_publisher(book):
        fields.append('publisher')
    if book.get('kind') == 'digital' or 'dang tai lieu sach truyen thong' in normalize(book.get('description') or ''):
        fields.append('format')
    if _extract_ddc(book):
        fields.append('shelf')
    return fields


def format_opac_link(book):
    url = (book.get('url') or book.get('source_url') or '').strip()
    if not url:
        return ''
    opac_id = book_opac_id(book)
    label = f'OPAC {opac_id}' if opac_id else 'Mở biểu ghi gốc'
    return markdown_link(label, url)


def book_metadata(book,attributes):
    labels={'isbn':'ISBN','shelf':'vị trí kệ / ký hiệu xếp giá','publisher':'nhà xuất bản',
            'author':'tác giả','year':'năm xuất bản','summary':'tóm tắt nội dung',
            'audience':'đối tượng đọc','format':'dạng tài liệu','link':'liên kết biểu ghi','citation':'trích dẫn',
            'availability':'tình trạng còn sách'}
    requested=list(dict.fromkeys(attributes))
    lines=[]
    facts=[]
    missing=[]
    sources=[]
    unconfirmed_summary=False
    for field in requested:
        label=labels.get(field)
        if label is None:
            continue
        checked_at=book['checked_at']
        if field in ('author','year') and book[field].strip():
            facts.append(('có tác giả là ' if field=='author' else 'xuất bản năm ')+book[field])
        elif field=='publisher' and (pub:=_extract_publisher(book)):
            facts.append('có thông tin xuất bản là '+pub)
        elif field=='shelf' and (ddc:=_extract_ddc(book)):
            lines.append(f'Chỉ số phân loại DDC / ký hiệu xếp giá tham khảo: {ddc}.\nChỉ số này chưa xác nhận vị trí kệ cụ thể. Bạn có thể xem tình trạng mượn trên website hoặc hỏi thủ thư về vị trí sách.')
        elif field=='format' and book['kind']=='digital':
            facts.append('là tài liệu số')
        elif field=='format' and 'dang tai lieu sach truyen thong' in normalize(book['description']):
            facts.append('là sách giấy')
        elif field=='citation':
            apa,ieee=book_citations(book)
            lines.append(f'**APA 7**\n{apa}\n\n**IEEE**\n{ieee}\n\n'
                         'Bạn đối chiếu lại tên tác giả và năm với tài liệu trước khi nộp bài. Mục **Xem chi tiết** có thêm RIS và BibTeX.')
        elif field=='link' and (record_link:=format_opac_link(book)):
            lines.append(f'Liên kết biểu ghi: {record_link}')
        elif field=='summary' and (marc_summary:=clean_summary_text(book.get('marc',{}).get('summary'))):
            lines.append(f'**Tóm tắt nội dung:**\n{marc_summary}')
            checked_at=book['marc']['checked_at']
        elif field=='audience' and (marc_audience:=clean_summary_text(book.get('marc',{}).get('audience'))):
            lines.append(f'**Đối tượng đọc:**\n{marc_audience}')
            checked_at=book['marc']['checked_at']
        elif field=='summary' and (desc_content:=description_content(book)):
            lines.append(f'**Tóm tắt nội dung (theo mô tả biểu ghi):**\n{desc_content}\n\nĐây là phần mô tả trong biểu ghi. Mình chưa kiểm chứng toàn văn.')
            unconfirmed_summary=True
        else:
            missing.append(label)
        citation={'title':book['title'],'url':book['url'],'checked_at':checked_at}
        if citation not in sources:
            sources.append(citation)
    opening=f"“{book['title']}”"+(' '+', '.join(facts)+'.' if facts else '')
    if requested==['summary']:
        meta_parts=[]
        if (book.get('author') or '').strip():
            meta_parts.append(f"Tác giả: {book['author'].strip()}")
        if (book.get('year') or '').strip():
            meta_parts.append(f"Năm xuất bản: {book['year'].strip()}")
        if book.get('kind')=='digital':
            meta_parts.append('Dạng tài liệu: Tài liệu số')
        elif book.get('kind')=='books':
            meta_parts.append('Dạng tài liệu: Sách in')
        context_bullets=[]
        if meta_parts:
            context_bullets.append('• '+' · '.join(meta_parts))
        topics=clean_subjects(book)
        if topics:
            context_bullets.append('• Chủ đề: '+'; '.join(topics))
        if audience:=clean_summary_text(book.get('marc',{}).get('audience')):
            context_bullets.append('• Đối tượng đọc: '+audience)
        if context_bullets:
            lines.insert(0,'\n'.join(context_bullets))
    if missing:
        lines.append('Biểu ghi đang có chưa xác nhận '+', '.join(missing)+'. Bạn hãy mở nguồn gốc hoặc hỏi thư viện; mình không tự suy đoán thông tin này.')
    return '\n\n'.join([opening,*lines]),'needs_confirmation' if (missing or unconfirmed_summary) else 'answered',sources


def format_book_reply(book, attributes, *, note='', list_book_ids=None):
    attrs = [a for a in dict.fromkeys(attributes or []) if a != 'availability']
    record_link = format_opac_link(book)
    opac_id = book_opac_id(book)
    ident_parts = []
    if (book.get('author') or '').strip() and 'author' not in attrs:
        ident_parts.append(book['author'].strip())
    if (book.get('year') or '').strip() and 'year' not in attrs:
        ident_parts.append(f"năm {book['year'].strip()}")
    if opac_id:
        ident_parts.append(f'OPAC {opac_id}')
    if attrs:
        answer, status, sources = book_metadata(book, attrs)
        if ident_parts:
            first, sep, rest = answer.partition('\n\n')
            meta_line = ' · '.join(ident_parts)
            answer = f'{first}\n({meta_line})' + (f'{sep}{rest}' if sep else '')
        if 'link' not in attrs and record_link:
            answer += f'\n\nLiên kết biểu ghi: {record_link}'
    else:
        bullets = []
        if (book.get('author') or '').strip():
            bullets.append(f"• Tác giả: {book['author'].strip()}")
        if (book.get('year') or '').strip():
            bullets.append(f"• Năm xuất bản: {book['year'].strip()}")
        if pub := _extract_publisher(book):
            bullets.append(f'• Thông tin xuất bản: {pub}')
        if ddc := _extract_ddc(book):
            bullets.append(f'• Ký hiệu xếp giá / DDC tham khảo: {ddc}')
        if record_link:
            bullets.append(f'• Liên kết biểu ghi: {record_link}')
        answer = f"“{book['title']}”" + ('\n' + '\n'.join(bullets) if bullets else '')
        status = 'answered'
        sources = [{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}]
    if note:
        answer = f'{note}\n\n{answer}'
    return {
        **result(answer, status, sources=sources, mode='catalog'),
        'books': [book],
        'context_query': 'Tìm theo nhan đề ' + book['title'],
        'list_book_ids': list(dict.fromkeys(list_book_ids or [book['id']]))[:5],
    }


def format_edition_choices(books, *, intro=None, status='clarify'):
    choices = books[:5]
    main_titles = {normalize_catalog((b.get('title') or '').partition(':')[0]) for b in choices}
    years = [b['year'].strip() for b in choices if (b.get('year') or '').strip()]
    distinct_years = list(dict.fromkeys(years))
    if intro is None:
        if len(main_titles) == 1 and len(distinct_years) >= 2:
            intro = f'Mình tìm thấy {len(choices)} ấn bản cùng nhan đề (chưa tự chọn vì chưa nêu năm xuất bản):'
        else:
            intro = f'Mình tìm thấy {len(choices)} biểu ghi khớp điều kiện bạn nêu. Hãy chọn đúng ấn bản bên dưới:'
    lines = []
    for idx, book in enumerate(choices, 1):
        parts = []
        if (book.get('author') or '').strip():
            parts.append(book['author'].strip())
        if (book.get('year') or '').strip():
            parts.append(f"năm {book['year'].strip()}")
        if link := format_opac_link(book):
            parts.append(link)
        lines.append(f"{idx}. **{book['title']}**" + (f" — {' · '.join(parts)}" if parts else ''))
    if len(distinct_years) >= 2:
        examples = ' hoặc '.join(f'“bản {y}”' for y in distinct_years[:2])
        footer = f'Bạn muốn xem bản nào? Hãy nhắn {examples}, nêu mã OPAC (hoặc chọn theo thứ tự “Cuốn thứ nhất”, “Cuốn thứ hai”).'
        suggestions = [f'Bản {y}' for y in distinct_years[:3]]
    else:
        ordinal_labels = ('Cuốn thứ nhất', 'Cuốn thứ hai', 'Cuốn thứ ba', 'Cuốn thứ tư', 'Cuốn thứ năm')
        footer = 'Hãy chọn theo thứ tự, ví dụ “Cuốn thứ nhất”, “Cuốn thứ hai”, hoặc nêu mã OPAC để mình đối chiếu chi tiết.'
        suggestions = list(ordinal_labels[:min(len(choices), 3)])
    answer = f"{intro}\n\n" + '\n'.join(lines) + f'\n\n{footer}'
    sources = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in choices]
    return {
        **result(answer, status, sources=sources, suggestions=suggestions, mode='catalog'),
        'books': choices,
        'list_book_ids': [b['id'] for b in choices],
        'context_query': 'Tìm theo nhan đề ' + choices[0]['title'],
    }
