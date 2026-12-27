"""Lists of books: by topic, language, year, author or copies left."""

import re
import unicodedata
from itertools import zip_longest

from .book_replies import (
    extract_conversation_slots,
    format_book_reply,
    format_edition_choices,
)
from .book_wording import (
    LANGUAGES,
    in_language,
    language_skill,
    parse_exact_topic,
    parse_language_request,
    parse_language_study,
    parse_two_topics,
)
from .catalog import (
    is_book_request,
    normalize_catalog,
    public_book,
    public_books_by_ids,
    search_local,
)
from .circulation import attach_circulation, locally_managed_book_ids, reads_on_site
from .followup import (
    WHICH_BOOK,
    Refinement,
    missing_subject,
    names_this_book,
    read_dated_search,
    wants_to_borrow,
)
from .named_title import (
    bare_topic_books,
    count_titles,
    exactly_named,
    find_titles,
    language_books,
    named_books,
    parse_count_question,
    periodicals_last,
    subject_first,
    titled_books,
)
from .publication_year import period_label
from .rag_service import normalize
from .reader_help import topic_for
from .reading_need import LEFT_OUT_NAMES, is_left_out
from .replies import OPAC_HOME_URL, result
from .topic_request import (
    NOTHING_NAMED,
    book_year,
    closeness,
    find_stock_books,
    is_kind,
    names_topic,
    origin_note,
    parse_stock_request,
    search_topic,
)

_LIST_NEWEST = re.compile(
    r'(?:(?:vay|the|con|trong (?:do|so do|danh sach(?: nay)?)|thi) )*(?:(?:sach|cuon|quyen|tai lieu|ban)(?: nao)? )?'
    r'(?:(?:la|ra|xuat ban|co nam) )*(?P<order>moi|cu|gan day) nhat(?: (?:la )?(?:cuon|quyen|sach)(?: nao)?| vay| the| a)*'
)
_LIST_AVAILABLE = re.compile(
    r'(?:(?:vay|the|con|trong (?:do|so do|danh sach(?: nay)?)|may|nhung|cac|thi) )*(?:(?:sach|cuon|quyen|tai lieu)(?: (?:nao|nay|do|tren))* )?'
    r'(?:con (?:sach|ban|khong|muon duoc|cuon nao)|muon duoc)(?: (?:nao|khong|vay|a|de muon|muon duoc))*'
)


def author_matches(name, books):
    # Viết and Việt share an index key. Credits strengthen a match but do not prove identity.
    if name.isascii() or len(name.split()) < 2:
        return books
    spelled = re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, name.split())) + r'(?!\w)', re.IGNORECASE)
    ranked = []
    for book in books:
        author = book['author'] or ''
        match = spelled.search(author)
        if not match:
            continue
        editor = re.match(r'\s*\(?chủ biên\b', author[match.end():], re.IGNORECASE)
        academic = re.search(r'\b(?:PGS|GS|TS|ThS|GVC)[. ]+$', author[:match.start()], re.IGNORECASE)
        ranked.append(((not editor, not academic), book))
    if not ranked:
        return books
    # Let different works precede repeated copies or editions of the same title.
    first, rest = {}, []
    for _, book in sorted(ranked, key=lambda pair: pair[0]):
        title = normalize_catalog(book['title'])
        if title in first:
            rest.append(book)
        else:
            first[title] = book
    return [*first.values(), *rest]


def just_named(books, previous):
    """The books "cuốn nào mới nhất" pointed at, while the screen still shows the entire list. Keeps ties."""
    order = _LIST_NEWEST.fullmatch(previous)
    years = [book_year(b) for b in books if book_year(b)]
    if not order or not years:
        return books
    target = (min if order['order'] == 'cu' else max)(years)
    return [b for b in books if book_year(b) == target]


def list_overview(state, q, shown, attributes, user, previous=""):
    """Answer a question about the whole list on screen instead of asking which book was meant."""
    newest = _LIST_NEWEST.fullmatch(q)
    authors = re.fullmatch(r'(?:(?:cua |ten )?tac gia(?: la ai| nao| ten gi)?|(?:cua|do) ai|ai (?:viet|bien soan))(?: vay| a| the)?', q)
    copies = re.fullmatch(r'(?:hien |vay |the )*con (?:may|bao nhieu) (?:ban|cuon|quyen)(?: sach| de muon| vay| a)*', q)
    available = getattr(state.settings, 'circulation', False) and (copies or set(attributes) == {'availability'} and _LIST_AVAILABLE.fullmatch(q))
    if not newest and not available and not authors:
        return None
    by_id = public_books_by_ids(state.db, shown)
    books = [by_id[row_id] for row_id in shown if row_id in by_id]
    if len(books) < 2:
        return None
    if copies or authors:
        books = just_named(books, previous)
    common = {'books': books, 'list_book_ids': [book['id'] for book in books]}
    cite = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books]
    if authors:
        lines = [f'{n}. **{b["title"]}** — {b["author"] or "chưa ghi tác giả"}' for n, b in enumerate(books, 1)]
        return {**result('\n'.join(lines), sources=cite, mode='catalog'), **common}
    if newest:
        years = [(int(match[0]), number, book) for number, book in enumerate(books, 1)
                 if (match := re.search(r'\b(?:19|20)\d{2}\b', book['year'] or ''))]
        if not years:
            return {**result('Các biểu ghi này chưa ghi năm xuất bản, nên mình chưa so sánh được.', 'needs_confirmation', cite,
                             mode='catalog'), **common}
        oldest = newest['order'] == 'cu'
        year = (min if oldest else max)(item[0] for item in years)
        chosen = [(number, book) for value, number, book in years if value == year]
        lines = [f'**{"Cũ" if oldest else "Mới"} nhất trong danh sách là {"các cuốn" if len(chosen) > 1 else "cuốn"} xuất bản năm {year}:**', '']
        lines += [f'- Cuốn số {number}: {book["title"]}' for number, book in chosen]
        if len(years) < len(books):
            lines += ['', f'{len(books) - len(years)} cuốn chưa ghi năm xuất bản nên không được so sánh.']
        number = chosen[0][0]
        return {**result('\n'.join(lines), 'answered', cite, [f'Tóm tắt cuốn số {number}', f'Mượn cuốn số {number}'], 'catalog'), **common}
    books, lines, first, unconfirmed = _stock_lines(state, books, user)
    return {**result('\n'.join(lines), 'needs_confirmation' if unconfirmed else 'answered', cite,
                     [f'Mượn cuốn số {first}'] if first else [], 'catalog'),
            'books': books, 'list_book_ids': common['list_book_ids']}


def _stock_lines(state, books, user):
    """One line per book saying whether it can be borrowed, and the number of the first one that can."""
    with state.db() as db:
        books = attach_circulation(db, books, state.settings, user['id'] if user else None)
        managed = locally_managed_book_ids(db, [b['id'] for b in books if b['kind'] != 'digital'])
    lines, first, unconfirmed = [], None, False
    for number, book in enumerate(books, 1):
        # Editions of a textbook share one title, so the year tells them apart.
        year = re.search(r'\b(?:19|20)\d{2}\b', book['year'] or '')
        name = f'{number}. **{book["title"]}**' + (f' ({year[0]})' if year else '')
        if book['kind'] == 'digital':
            lines.append(f'{name}: tài liệu trực tuyến, không cần mượn bản giấy.')
            continue
        if reads_on_site(book):
            lines.append(f'{name}: chỉ đọc tại thư viện, không cho mượn về.')
            continue
        stock = book['circulation']
        if stock['available'] and first is None:
            first = number
        if book['id'] in managed:
            lines.append(f'{name}: còn {stock["available"]}/{stock["total_copies"]} bản.')
        else:
            unconfirmed = True
            lines.append(f'{name}: '
                         + ('đăng ký được trên website.' if stock['available'] else 'đã đủ lượt đăng ký, tạm thời chưa mượn được.'))
    if unconfirmed:
        lines += ['', 'Với sách chưa ghi số bản, bạn hỏi thủ thư hoặc xem tại kệ để biết chắc còn sách.']
    return books, lines, first, unconfirmed


def stock_reply(state, question, user):
    """Answer "sách X còn không" with the copies of X, not with titles that share a word."""
    topic = parse_stock_request(question) if getattr(state.settings, 'circulation', False) else ''
    if not topic:
        return None
    printed, digital, close = find_stock_books(state, topic)
    books = printed or (digital if close else [])
    context = {'context_query': f'Tìm sách {topic}'}
    if not books:
        return {**result(f'Mình chưa thấy sách nào về **{topic}** trong danh mục của website. '
                         'Bạn thử tên ngắn hơn, hoặc tìm trực tiếp trên OPAC.', 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}],
                         [f'Tìm sách {topic}'], 'catalog'), 'books': [], **context}
    context['list_book_ids'] = [book['id'] for book in books]
    cite = [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books]
    if not printed:
        return {**result(f'Mình chỉ thấy bản đọc trực tuyến về **{topic}**, không thấy sách giấy. '
                         'Bạn mở được từ thẻ tài liệu, tùy quyền truy cập của tài khoản.', 'answered', cite, ['Tóm tắt cuốn số 1'] if len(books) > 1 else [], 'catalog'), 'books': books, **context}
    books, lines, first, unconfirmed = _stock_lines(state, books, user)
    ready = sum(book['circulation']['available'] > 0 and not reads_on_site(book) for book in books)
    if not close:
        lead = f'Mình chưa thấy cuốn nào có tên chứa “{topic}”. Đây là các cuốn gần nhất:'
    elif not ready:
        lead = f'**Hiện chưa có cuốn nào về {topic} mượn về được.**'
    elif ready == len(books):
        lead = f'**{"Bạn đăng ký mượn được cuốn này." if ready == 1 else f"Bạn đăng ký mượn được cả {ready} cuốn về {topic} dưới đây."}**'
    else:
        lead = f'**Bạn đăng ký mượn được {ready} trong {len(books)} cuốn về {topic} dưới đây.**'
    return {**result('\n'.join([lead, '', *lines]), 'needs_confirmation' if unconfirmed else 'answered', cite,
                     [f'Mượn cuốn số {first}'] if first else [], 'catalog'), 'books': books, **context}


def title_list(state, books):
    total, books = len(books), books[:5]
    return {**result(listing_answer(books, total), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=borrow_suggestions(state, books) if len(books) > 1 else ['Tóm tắt cuốn này', 'Trích dẫn cuốn này theo APA'], mode='catalog'),
            'books': books, 'list_book_ids': [b['id'] for b in books], 'context_query': 'Tìm theo nhan đề ' + books[0]['title']}


def titled_reply(state, question, user):
    """Answer "tóm tắt cuốn X" or "có bao nhiêu cuốn về X" when the catalogue holds X."""
    topic = parse_count_question(question)
    if topic:
        dated = dated_reply(state, question)
        if dated:
            return dated
        held = count_titles(state, topic)
        books = held[:5]
        printed = sum(book['kind'] != 'digital' for book in held)
        if not held:
            return {**result(f'Mình chưa thấy tài liệu nào về **{topic}** trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {topic}'], 'catalog'), 'books': [], 'unsure': 'books'}
        return {**result(f'**Danh mục có {len(held):,} nhan đề ghi “{topic}” trong tên hoặc chủ đề**'.replace(',', '.')
                         + f', gồm {printed} sách giấy và {len(held) - printed} tài liệu số.\n\n'
                         'Đây là số nhan đề, không phải số bản sách trên kệ.' + (' Dưới đây là 5 tài liệu đầu.' if len(held) > 5 else ''),
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=[f'Tìm sách {topic}', f'Sách {topic} mới nhất'], mode='catalog'),
                'books': books, 'context_query': f'Tìm sách {topic}'}
    attribute, books = titled_books(state, question)
    if not books:
        return None
    if attribute == 'availability':
        if not getattr(state.settings, 'circulation', False):
            return None
        books = sorted(books, key=lambda book: (book['kind'] == 'digital', reads_on_site(book)))[:5]
        books, lines, first, unconfirmed = _stock_lines(state, books, user)
        return {**result('\n'.join([f'Mình tìm thấy {len(books)} tài liệu trùng tên bạn hỏi:' if len(books) > 1 else 'Tình trạng cuốn bạn hỏi:', '', *lines]),
                         'needs_confirmation' if unconfirmed else 'answered',
                         [{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         [f'Mượn cuốn số {first}'] if first else [], 'catalog'),
                'books': books, 'list_book_ids': [b['id'] for b in books], 'context_query': 'Tìm theo nhan đề ' + books[0]['title']}
    if len(books) == 1:
        return format_book_reply(books[0], [attribute])
    return format_edition_choices(books)


def _language_reply(state, question, shown=()):
    study = parse_language_study(question)
    if not study:
        return None
    language, level = study
    skill = language_skill(question)
    books, unsure = language_books(state, language, level, shown, skill) if skill else [], ''
    if not books:
        books = language_books(state, language, level, shown)
    if not books and level:
        books = language_books(state, language, '', shown)
        unsure = f'Mình chưa thấy cuốn nào ghi rõ là {language} {level}. '
    if not books:
        return None
    lead = f'{unsure}Đây là {min(len(books), 5)} cuốn học **{language}**{"" if unsure else " " + level if level else ""}. '
    return {**title_list(state, books), 'answer': lead + listing_answer(books[:5], len(books)).split('. ', 1)[1],
            'context_query': f'Tìm sách học {language}'}


def filtered_topic_reply(state, question):
    """Books in one language, or books on two subjects named together."""
    study = _language_reply(state, question)
    if study:
        return study
    exact = parse_exact_topic(question)
    if exact:
        topic, kind = exact
        found = named_books(state, f'truyện {topic}' if kind == 'truyện' else topic) or named_books(state, topic)
        if not found and kind != 'truyện':
            return None
        books = found[:5]
        if not books:
            return {**result(f'Danh mục trên website chưa có truyện nào tên **{topic}**. Thư viện chủ yếu lưu tài liệu học tập và nghiên cứu.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], ['Tìm sách tiểu thuyết'], 'catalog'), 'books': []}
        return {**result(listing_answer(books, len(found)), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                         suggestions=borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}
    wanted = parse_language_request(question)
    if wanted:
        topic, language = wanted
        found = search_topic(state, topic)[0]
        close = [book for book in found if names_topic(topic, [book])]
        found = periodicals_last(question, [book for book in close if in_language(book, language)])
        name = LANGUAGES[language]
        books = found[:5]
        if not books and not close:
            return {**result(f'Mình chưa thấy tài liệu {name} nào về **{topic}** trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {topic}'], 'catalog'), 'books': []}
        if not books:
            books = periodicals_last(question, close)[:5]
            return {**result(f'Mình chưa thấy tài liệu {name} nào về **{topic}** trong danh mục của website. Dưới đây là tài liệu về {topic} khi bỏ điều kiện ngôn ngữ. Một số biểu ghi chưa ghi rõ ngôn ngữ.',
                             sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                             suggestions=borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}
        lead = listing_answer(books, len(found)).replace('tài liệu phù hợp', f'tài liệu {name} phù hợp', 1)
    else:
        topics = parse_two_topics(question)
        phrase = normalize_catalog(' và '.join(topics))
        either = re.search(r'\s(?:hoặc|hoac|hay là)\s', question, re.IGNORECASE)
        if not topics or not either and any(phrase in normalize_catalog(book['title']) for book in search_local(state.db, ' '.join(topics), fuzzy=False)[:40]) or exactly_named(state, question):
            return None
        lists = []
        for topic in topics:
            rows = search_topic(state, topic)[0]
            lists.append(periodicals_last(question, [book for book in rows if names_topic(topic, [book])]))
        if sum(map(bool, lists)) < 2:
            return None
        books = []
        for row in zip_longest(*lists):
            books += [book for book in row if book and book['id'] not in [b['id'] for b in books]]
        found, books, topic = books, books[:LISTED], topics[0]
        missing = [name for name, rows in zip(topics, lists, strict=True) if not rows]
        lead = f'Mình tìm riêng từng chủ đề: {", ".join(f"**{name}**" for name in topics)}. ' + listing_answer(books, len(found))
        if missing:
            lead += f' Chưa thấy tài liệu về {", ".join(missing)}.'
    return {**result(lead, sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}


LISTED = 5


_AVAILABLE_LABEL = 'còn bản cho mượn theo kho website'


def _matching(rows, wanted, stock):
    """Keep the topic fixed. A fallback must still satisfy every other condition."""
    from .advanced_search import field

    checks = []
    if wanted.available:
        checks.append((_AVAILABLE_LABEL, lambda b: b['id'] in stock))
    if wanted.language:
        checks.append((LANGUAGES[wanted.language], lambda b: in_language(b, wanted.language)))
    if wanted.words:
        checks.append((wanted.label, lambda b: is_kind(b, wanted.label, wanted.words)
                       or normalize_catalog(wanted.label) in normalize_catalog(field(b, 'Loại tài liệu|Dạng tài liệu'))))
    if wanted.since or wanted.until:
        checks.append((period_label(wanted.since, wanted.until),
                       lambda b: (wanted.since or 1) <= book_year(b) <= (wanted.until or 9999)))
    if wanted.kind in ('digital', 'books'):
        checks.append(('tài liệu số' if wanted.kind == 'digital' else 'sách giấy', lambda b: b['kind'] == wanted.kind))
    limits = [label for label, _ in checks]
    if wanted.kind in ('books', 'digital'):
        limits.insert(0, limits.pop())
    if wanted.newest:
        limits.append('mới nhất trước')
    alternatives = {}
    exact = []
    for book in rows:
        missed = [label for label, fits in checks if not fits(book)]
        if not missed:
            exact.append(book)
        elif len(missed) == 1:
            alternatives.setdefault(missed[0], []).append(book)
    if not exact and not wanted.more and (len(checks) >= 2 or wanted.available or wanted.words):
        for label, _ in checks:
            if label in alternatives:
                limits.remove(label)
                return alternatives[label], limits, label
    return exact, limits, ''


def refined_reply(state, wanted):
    """Run the last search again with every filter typed since: "chỉ sách giấy", "từ năm 2020", "còn cuốn nào khác"."""
    if wanted.kind == 'all' and not (wanted.available or wanted.since or wanted.until or wanted.language or wanted.newest or wanted.words or wanted.without or wanted.within):
        study = _language_reply(state, f'sách {wanted.topic} {wanted.level}'.strip(), wanted.shown if wanted.more else ())
        if study:
            return study
    found, status, _ = search_topic(state, wanted.topic)
    close = [book for book in found if names_topic(wanted.topic, [book])]
    strict = wanted.available or wanted.language or wanted.since or wanted.until or wanted.kind != 'all'
    found = periodicals_last(wanted.topic, subject_first(wanted.topic, close if strict else close or found[:20]))
    limits = []
    if wanted.kind == 'loan':
        found = [book for book in found if book['kind'] == 'books' and not reads_on_site(book)]
        limits.append('mượn về nhà được')
    if wanted.within:
        found = [book for book in found if book['id'] in wanted.within]
        limits.append(f'NXB {wanted.publisher}')
    if wanted.without:
        found = [book for book in found if not is_left_out(book, wanted.without)]
        limits += [LEFT_OUT_NAMES[kind] for kind in wanted.without if kind in LEFT_OUT_NAMES and not wanted.language]
    if wanted.other:
        limits.append(f'không gồm {wanted.other}')
        found = [book for book in found if not names_topic(wanted.other, [{'title': book['title']}])]
    from .circulation import public_available_stock
    stock = public_available_stock(state.db, found, state.settings) if wanted.available and state.settings.circulation else {}
    found, applied, dropped = _matching(found, wanted, stock)
    limits.extend(applied)
    name = wanted.label if wanted.label and dropped != wanted.label else 'tài liệu'
    if name in limits:
        limits.remove(name)
    if wanted.level:
        easy = re.compile(r'\b(?:nhap mon|can ban|co ban|dai cuong|can thiet|(?:nguoi|moi|hoc) (?:moi )?bat dau|bat dau (?:hoc|voi|tu)|gioi thieu|introduction|beginners?|basics?|fundamentals?|essentials?|first|starting out)\b')
        hard = re.compile(r'\b(?:nang cao|chuyen sau|advanced|expert|professional)\b')
        pattern = hard if 'nâng cao' in wanted.level else easy
        fitting = [book for book in (found if close else []) if pattern.search(normalize_catalog(book['title']))]
        # A summary that mentions the topic is not enough here: "cơ bản" may describe another subject.
        fitting = [book for book in fitting if names_topic(wanted.topic, [{'title': book['title']}])] or fitting
        found = fitting or found
    # A shelf label such as "TV Logistics" also covers statistics and securities. Books naming the topic go first.
    titled = {book['id'] for book in found if names_topic(wanted.topic, [{'title': book['title']}])}
    if (wanted.language or wanted.other) and titled:
        # A broad shelf tag alone is not evidence for a language edition of the requested subject.
        found = [book for book in found if book['id'] in titled]
    if wanted.newest:
        found = sorted(found, key=book_year, reverse=True)
    if strict or wanted.newest:
        found = sorted(found, key=lambda book: book['id'] not in titled)
    distinct, titles = [], set()
    for book in found:
        key = (normalize_catalog(book['title']), book['kind'])
        if key not in titles:
            titles.add(key)
            distinct.append(book)
    left = [book for book in distinct if book['id'] not in wanted.shown] if wanted.more else distinct
    books, context = left[:min(wanted.count, LISTED) or LISTED], {'context_query': f'Tìm sách {wanted.topic}', '_filtered_topic': wanted.topic}
    limit = f' ({", ".join(limits)})' if limits else ''
    if not books:
        opening = (f'Bạn đã xem hết tài liệu về **{wanted.topic}**{limit} trong danh mục của website.' if wanted.more and distinct else
                   f'Mình chưa thấy tài liệu nào về **{wanted.topic}**{limit} trong danh mục của website.')
        return {**result(f'{opening} Bạn thử bỏ bớt điều kiện, đổi từ khóa, hoặc tìm trực tiếp trên OPAC.',
                         'needs_confirmation' if status else 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], [f'Tìm sách {wanted.topic}'], 'catalog'), 'books': [], **context}
    order = ' khác' if wanted.more else ' mới nhất' if wanted.newest and wanted.label else ''
    level = f' {wanted.level}' if wanted.level else ''
    if wanted.level and not fitting:
        lead = (f'Mình chưa thấy cuốn nào về **{wanted.topic}** ghi rõ là {wanted.level}. Dưới đây là {len(books)} {name} cùng chủ đề{limit}. '
                'Bạn xem mục lục, hoặc hỏi giảng viên cuốn hợp với môn học.')
    else:
        lead = f'Đây là {len(books)} {name}{order} về **{wanted.topic}**{level}{limit}.'
    if wanted.available and dropped != _AVAILABLE_LABEL and stock:
        lead += ' ' + ', '.join(f"Cuốn {i}: {stock[b['id']][0] - stock[b['id']][1]} bản" for i, b in enumerate(books, 1)) + '.'
    named = sum(book['id'] in titled for book in books)
    if (strict or wanted.newest) and not wanted.level and named < len(books):
        lead += (f' {named} cuốn đầu có chủ đề trong nhan đề, các cuốn sau chỉ cùng chuyên ngành.' if named else
                 ' Nhan đề không nêu chủ đề này, thư viện xếp sách vào chuyên ngành đó.')
    if dropped:
        reason = ('Kho website chưa xác nhận có bản rỗi phù hợp.' if dropped == _AVAILABLE_LABEL else
                  f'Mình chưa thấy biểu ghi nào về **{wanted.topic}** ghi là {dropped} theo các điều kiện này.'
                  if dropped == wanted.label else 'Chưa thấy đủ điều kiện.')
        lead = f'{reason} Mình bỏ bộ lọc **{dropped}**. {lead}'
    hint = listing_answer(books, len(left)).split('. ', 1)[1]
    return {**result(f'{lead} {hint}', 'needs_confirmation' if dropped == _AVAILABLE_LABEL else 'answered',
                     sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=[*borrow_suggestions(state, books), *(['Còn cuốn nào khác không?'] if len(left) > LISTED else [])], mode='catalog'),
            'books': books, 'list_book_ids': [book['id'] for book in books], **context}


def picked_reply(state, number, ids):
    """"Cuốn 3" on its own: name the book and offer what can be done with it."""
    if len(ids) < 2:
        return None
    if not 1 <= number <= len(ids):
        return result(f'Danh sách vừa rồi có {len(ids)} tài liệu, nên không có số {number}. Bạn chọn từ 1 đến {len(ids)}, hoặc nhắn “còn cuốn nào khác không” để xem thêm.',
                      'clarify', suggestions=['Còn cuốn nào khác không?', 'Tóm tắt cuốn số 1'])
    book = public_book(state.db, ids[number - 1])
    if not book:
        return None
    facts = [f'tác giả {book["author"]}' if book['author'] else '', f'xuất bản năm {book["year"]}' if book['year'] else '',
             'tài liệu số' if book['kind'] == 'digital' else 'sách giấy, chỉ đọc tại thư viện' if reads_on_site(book) else 'sách giấy']
    can_borrow = book['kind'] != 'digital' and not reads_on_site(book) and getattr(state.settings, 'circulation', False)
    return {**result(f'Bạn đã chọn “{book["title"]}”: {", ".join(filter(None, facts))}. Bạn muốn xem tóm tắt, trích dẫn{" hay đăng ký mượn" if can_borrow else ""}?',
                     sources=[{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}],
                     suggestions=['Tóm tắt cuốn này', *(['Mượn cuốn này'] if can_borrow else []), 'Trích dẫn cuốn này theo APA'], mode='catalog'),
            'books': [book], 'list_book_ids': list(ids)}


def reading_reply(state, book_id, history):
    """Whether the book under discussion can be read on screen."""
    book = public_book(state.db, book_id)
    if not book:
        return None
    if book['kind'] == 'digital':
        answer = f'**Được, “{book["title"]}” là tài liệu số.** Bạn mở liên kết nguồn bên dưới để đọc. Thư viện số có thể yêu cầu đăng nhập, và mỗi tài liệu có quyền xem riêng.'
    else:
        answer = (f'**Chưa có bản đọc trực tuyến.** “{book["title"]}” là sách giấy' + (', chỉ đọc tại thư viện.' if reads_on_site(book) else ', bạn đăng ký mượn rồi nhận tại quầy.')
                  + ' Muốn đọc ngay trên máy, bạn tìm tài liệu số cùng chủ đề.')
    kept = extract_conversation_slots(history)['active_list_book_ids']
    can_borrow = book['kind'] != 'digital' and not reads_on_site(book) and getattr(state.settings, 'circulation', False)
    return {**result(answer, sources=[{'title': book['title'], 'url': book['url'], 'checked_at': book['checked_at']}],
                     suggestions=['Mượn cuốn này'] if can_borrow else ['Vì sao thư viện số chỉ hiện thông tin mà không đọc được toàn văn?'] if book['kind'] == 'digital' else [], mode='catalog'),
            'books': [book], 'list_book_ids': kept if book_id in kept else [book_id]}


def nothing_found(typed, searched):
    """No record fits. Name what was searched for and give the reader the next steps."""
    if names_this_book(typed):
        return {**result(WHICH_BOOK, 'clarify', suggestions=['Tìm sách kế toán', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'], mode='catalog'), 'books': []}
    topic = missing_subject(typed)
    by = 'của' if re.search(r'(?<!\w)(?:của|cua|tác giả|tac gia)(?!\w)', unicodedata.normalize('NFC', typed), re.IGNORECASE) else 'về'
    opening = f'Mình chưa thấy tài liệu nào {by} **{topic}** trong danh mục trên website.' if topic else 'Mình chưa thấy tài liệu phù hợp trong danh mục trên website.'
    return {**result(f'{opening} Điều này không chứng minh thư viện không có sách.\n\n'
                     '- Bạn nhập **tên/tác giả** cụ thể hơn, hoặc thử một chủ đề rộng hơn.\n'
                     '- Thư viện chưa có thì bạn có thể đề nghị bổ sung sách.\n\n'
                     'Bạn cần sách này cho môn học nào? Nhắn tên môn, mình tìm cuốn gần nhất.',
                     'not_found', [],
                     ['Không tìm thấy sách cần thì làm sao?', 'Sách mới nhất trong thư viện', 'Tôi muốn gặp thủ thư'], 'catalog'),
            'books': [], 'context_query': searched, 'unsure': 'books'}


def which_to_borrow(state, question, history):
    """"Mượn luôn" after a list, or with no book in sight: ask which one instead of searching for "luôn"."""
    if not wants_to_borrow(question) or not getattr(state.settings, 'circulation', False):
        return None
    last = next((turn for turn in reversed(history or []) if turn['role'] == 'assistant'), {})
    listed = (last.get('book_ids') or [])[:LISTED]
    if len(listed) == 1:
        return None
    held = public_books_by_ids(state.db, listed)
    books = [held[row_id] for row_id in listed if row_id in held]
    on_loan = [number for number, book in enumerate(books, 1) if book['kind'] != 'digital' and not reads_on_site(book)]
    if books and on_loan:
        return {**result('Bạn muốn mượn **cuốn số mấy** trong danh sách? Bạn nhắn “Mượn cuốn số ' + str(on_loan[0]) + '”, hoặc bấm **Đăng ký mượn** trên thẻ sách.', 'clarify',
                         suggestions=[f'Mượn cuốn số {number}' for number in on_loan[:3]], mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    if books:
        return {**result('Các tài liệu này không mượn về nhà được: bản số đọc trên máy, bản giấy chỉ đọc tại thư viện. Bạn cần sách mượn về thì nhắn “Mượn về được”, mình lọc lại.', 'clarify',
                         suggestions=['Mượn về được', 'Đọc online được không?'], mode='catalog'), 'books': books, 'list_book_ids': [book['id'] for book in books]}
    return result('Bạn muốn mượn **cuốn nào**? Bạn nhắn tên sách hoặc môn học, mình tìm rồi bạn bấm **Đăng ký mượn** ngay trên thẻ sách.', 'clarify',
                  suggestions=['Sách kế toán', 'Mượn sách trên website thế nào?', 'Tôi đang mượn những sách nào?'])


def isbn_reply(question):
    if not re.fullmatch(r'(?:(?:tim|kiem|sach|cuon|co|ma|so|tra cuu|toi|minh|em|muon|theo) )*isbn(?: \w{1,3}){0,2}(?: \d[\dx]*)+(?: khong| la (?:sach|cuon) (?:gi|nao))?', normalize_catalog(question)):
        return None
    return result('Danh mục trên website chưa lưu mã ISBN, nên mình không tìm theo mã này được. '
                  'Bạn gửi mình **tên sách** hoặc **tác giả**, hoặc nhập mã ISBN vào mục Tra cứu nâng cao của OPAC.', 'needs_confirmation',
                  [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], mode='catalog')


def names_a_subject(state, question, rows):
    """Whether a few words typed with accents stand side by side in several titles and in no question about the library."""
    words = question.strip(' .?!').split()
    if not 2 <= len(words) <= 4 or question.isascii() or is_book_request(question):
        return False
    phrase = f' {" ".join(words)} '.lower()
    if topic_for(normalize(question)) or any(phrase in f' {text.lower()} ' for row in rows for text in (row['question'], *row['aliases'])):
        return False
    return len(named_books(state, ' '.join(words))) >= 3


def bare_topic_reply(state, question):
    if len(question.split()) <= 4 and topic_for(f'thu vien co {normalize(question)} khong'):
        # "Máy lạnh" asks about the library, not for a book.
        return None
    question = re.sub(r'^\s*(?:tìm|tim|kiếm|kiem)\s+(?=(?:truyện|truyen|tiểu thuyết|tieu thuyet|thơ|tho)\b)', '', question, flags=re.IGNORECASE)
    topic, found = bare_topic_books(state, question)
    # "Trần Đăng Hưng" on its own is an author.
    found = found or (named_books(state, question.strip(' .?!'), author=True) if 2 <= len(question.split()) <= 5 else [])
    if not found:
        return None
    books = periodicals_last(question, found)[:5]
    return {**result(listing_answer(books, len(found)) + origin_note(topic), sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in books],
                     suggestions=borrow_suggestions(state, books), mode='catalog'), 'books': books, 'context_query': f'Tìm sách {topic}'}


def listing_answer(books, total):
    """Say what the list holds, so the reader can choose without opening every record."""
    print_count = sum(book['kind'] != 'digital' for book in books)
    digital_count = len(books) - print_count
    lead = f'Đây là {len(books)} tài liệu phù hợp nhất' if total > len(books) else f'Mình tìm được {len(books)} tài liệu phù hợp'
    if print_count and digital_count:
        lead += f', gồm {print_count} sách giấy và {digital_count} tài liệu số'
    years = [int(match[0]) for book in books if (match := re.search(r'\b(?:19|20)\d{2}\b', book['year'] or ''))]
    if len(years) > 1 and min(years) != max(years):
        lead += f', xuất bản từ {min(years)} đến {max(years)}'
    on_site = sum(reads_on_site(book) for book in books)
    hint = ('Các bản giấy này chỉ đọc tại thư viện. Bấm vào thẻ tài liệu để xem chi tiết.' if on_site and on_site == print_count else
            'Bấm vào thẻ sách để xem chi tiết hoặc đăng ký mượn.' if print_count else
            'Bấm vào thẻ tài liệu để xem chi tiết và điều kiện đọc trực tuyến.')
    return f'{lead}. {hint}'


def without_strays(topic, books):
    """When some of the first books name the topic, the Vietnamese ones that share no word with it are strays."""
    first = books[:40]
    if not 1 <= len(topic.split()) <= 12 or not names_topic(topic, first):
        return books
    return [book for book in first if book['title'].isascii() or closeness(topic, book) > 0] + books[40:]


def with_a_shared_word(topic, books):
    """The books that name some part of the topic, closest first. Statics is no answer to "sách tử vi", however near the vectors are."""
    shares = [(closeness(topic, book), book) for book in books]
    return [book for share, book in sorted(shares, key=lambda pair: -pair[0]) if share > 0]


def nearest_answer(topic, books):
    """No record names the topic: say so before showing what came closest."""
    return (f'{NOTHING_NAMED}**{topic}**. '
            f'Dưới đây là {len(books)} tài liệu gần nhất, có thể chưa đúng ý bạn. Bạn thử từ khóa khác hoặc tìm trực tiếp trên OPAC.')


def borrow_suggestions(state, books):
    suggestions = ['Tóm tắt cuốn số 1'] if len(books) > 1 else []
    number = next((n for n, book in enumerate(books, 1) if book['kind'] != 'digital' and not reads_on_site(book)), None)
    if number and getattr(state.settings, 'circulation', False):
        suggestions.append(f'Mượn cuốn số {number}')
    return suggestions


_ONLY_YEARS = re.compile(
    r'^(?:(?:co|con|cho|toi|minh|em|xem|tim|liet ke|goi y|nhung|cac|thu vien|danh muc|bao nhieu|may|muon|can|moi) )*'
    r'(?:cuon |quyen )?(?:sach|tai lieu|giao trinh|luan van|nhan de)(?: (?:nao|gi|moi|khong|a|duoc))*$')
_WRITTEN_BY = re.compile(
    r'^\s*(?:(?:tìm|tim|cho|em|mình|minh|tôi|toi|cần|can|có|co|các|cac|những|nhung|xem)\s+)*(?:cuốn\s+|cuon\s+)?(?:sách|sach|tài liệu|tai lieu|giáo trình|giao trinh)\s+'
    r'(?:của|cua|do|tác giả|tac gia)\s+(?:(?:tác giả|tac gia|thầy|thay|cô|co|gs|pgs|ts|ths)\.?\s+)*(?P<name>[^\W\d_]+(?:\s+[^\W\d_]+){1,5}?)(?:\s+(?:viết|viet|biên soạn|bien soan|không|khong|ạ))*\s*[?.!]*$', re.IGNORECASE)


def _dated_count(state, topic, period):
    """How many titles a period holds, on one topic or in the whole catalogue."""
    if topic:
        rows = [(book['kind'], book, 1) for book in count_titles(state, topic)]
    else:
        with state.db() as db:
            rows = [(row['kind'], dict(row), row['total']) for row in db.execute(
                'SELECT kind, year, COUNT(*) AS total FROM books_discovery WHERE published=TRUE GROUP BY kind, year').fetchall()]
    rows = [(kind, total) for kind, row, total in rows if (period.since or 1) <= book_year(row) <= (period.until or 9999)]
    total, digital = sum(amount for _, amount in rows), sum(amount for kind, amount in rows if kind == 'digital')
    label, about = period_label(period.since, period.until), f' về “{topic}”' if topic else ''
    if not total:
        return {**result(f'Mình chưa thấy tài liệu nào{about} xuất bản {label} trong danh mục của website.', 'not_found',
                         [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], mode='catalog'), 'books': []}
    everything, printed, online = (f'{number:,}'.replace(',', '.') for number in (total, total - digital, digital))
    example = f'Sách {topic or "logistics"} {label}'
    closing = ('Đây là số nhan đề, không phải số bản sách trên kệ.' if topic else
               f'Bạn nhắn thêm chủ đề hoặc môn học, ví dụ “{example}”, mình sẽ tìm trong số này.')
    return {**result(f'**Danh mục có {everything} nhan đề{about} xuất bản {label}**, gồm {printed} sách giấy và {online} tài liệu số.\n\n{closing}',
                     suggestions=[example], mode='catalog'), 'books': []}


def dated_reply(state, question):
    """"Sách python sau 2020", "có bao nhiêu sách logistics từ 2020 đến 2023", "sách xuất bản năm 2025"."""
    wanted, period = read_dated_search(question)
    if not period:
        return None
    counted = parse_count_question(period.rest)
    if counted or _ONLY_YEARS.match(normalize_catalog(period.rest)):
        return _dated_count(state, counted, period)
    held = f' {normalize_catalog(f"{wanted.topic if wanted else period.rest} {period.typed}")} '
    if any(held in f" {normalize_catalog(book['title'])} " for book in search_local(state.db, held.strip(), fuzzy=False)[:40]):
        # "Excel 2010" and "giai đoạn từ năm 2015 đến năm 2018" are parts of a title.
        return None
    author = _WRITTEN_BY.match(period.rest)
    if author:
        if period.since == period.until:
            # One exact year is a condition the record search already checks.
            return None
        books = [book for book in named_books(state, author['name'], author=True) if (period.since or 1) <= book_year(book) <= (period.until or 9999)]
        name, label = author['name'], period_label(period.since, period.until)
        if not books:
            return {**result(f'Mình chưa thấy tài liệu nào của **{name}** xuất bản {label} trong danh mục của website.', 'not_found',
                             [{'title': 'Mở OPAC thư viện', 'url': OPAC_HOME_URL, 'checked_at': None}], [f'Sách của tác giả {name}'], 'catalog'), 'books': []}
        shown = sorted(books, key=book_year, reverse=True)[:LISTED]
        return {**result(f'Đây là {len(shown)} tài liệu của **{name}** ({label}). {listing_answer(shown, len(books)).split(". ", 1)[1]}',
                         sources=[{'title': b['title'], 'url': b['url'], 'checked_at': b['checked_at']} for b in shown],
                         suggestions=borrow_suggestions(state, shown), mode='catalog'), 'books': shown, 'list_book_ids': [b['id'] for b in shown]}
    if not wanted and 2 <= len(period.rest.split()) <= 10 and find_titles(state, period.rest.strip(' ,.?!'), prefix=False):
        # "Luật giao thông đường bộ năm 2008": a title without the word "sách".
        wanted = Refinement(period.rest.strip(' ,.?!'), since=period.since, until=period.until)
    if not wanted:
        return None
    found = refined_reply(state, wanted)
    # A bare year that no such book has may be part of a name instead.
    return None if period.bare and not found['books'] else found
