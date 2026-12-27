"""The subject inside a book request, however it is worded.

"Thầy yêu cầu tìm tài liệu X", "có cuốn nào nói về X không ạ", "mai em thi X, có sách nào không" and "do you have books on X" all ask
for books about X. `plain_request` rewrites them as "Tìm sách về X", so every wording runs the same search. Words are compared with
their accents: without them "máy" reads as "mấy" and "hàng không" ends in "không".
"""
import re
import unicodedata

from .rag_service import normalize


def _fold(text):
    return unicodedata.normalize('NFD', text.replace('đ', 'd').replace('Đ', 'D')).encode('ascii', 'ignore').decode()


def _words(text):
    """The words of a space-separated list, "_" standing for a space, with and without their accents."""
    typed = [word.replace('_', ' ') for word in text.split()]
    return sorted({*typed, *map(_fold, typed)}, key=len, reverse=True)


def _any(text):
    return '(?:' + '|'.join(map(re.escape, _words(text))) + ')'


def _splits(phrase, words):
    """Whether other entries of the list spell the phrase one after another."""
    return any(phrase == word or phrase.startswith(f'{word} ') and _splits(phrase[len(word) + 1:], words) for word in words)


def _run_of(text):
    """A list that is repeated. "Tìm kiếm" next to "tìm" and "kiếm" could be read in two ways, which doubles the work at every repetition."""
    words = _words(text)
    return '(?:' + '|'.join(re.escape(word) for word in words if not _splits(word, [other for other in words if other != word])) + ')'


# --- Words that make a message a question about a book, a loan or the library instead of a subject. ---
_NO_SUBJECT = re.compile(
    r'\b(?:nào|mấy|gì|(?:do|của|bởi|là|có) ai|ai (?:viết|biên soạn|là|đang|đã|dịch|xuất bản)|sao(?! (?:chép|lưu))|bao nhiêu|bao lâu|ở đâu|thế nào|tác giả|xuất bản|isbn|nội dung(?! số)|tóm tắt|giá (?:bao|mấy|tiền)|năm (?:nay|nào|mấy|\d{4})|cơ sở \d|cs ?\d|'
    r'thứ (?:hai|ba|tư|năm|sáu|bảy|\d)|chủ nhật|hôm nay|ngày mai|mở cửa|(?:lễ|tết)$|phí (?:trễ|phạt|quá hạn)|phạt|(?:quá|trễ) hạn|mượn|trả (?:sách|lại|ở|trễ|hạn|muộn|cho)|gia hạn|'
    r'thẻ(?: (?:thư viện|bạn đọc|sinh viên))?$|wifi|tài khoản|mật khẩu|cuốn|quyển|thư viện(?! (?:số|học|điện tử))|opac|sinh viên|giảng viên|về nhà|ở nhà|số \d|này|đó|kia|ấy)(?!\w)', re.IGNORECASE)
_NO_SUBJECT_PLAIN = re.compile(
    r'\b(?:nao|may (?:cuon|quyen|gio|ngay|ban|lan|tang|phi)|gi|(?:do|cua|boi) ai|ai (?:viet|bien soan|la|dang|da|dich|xuat ban)|bao nhieu|bao lau|o dau|the nao|lam sao|tac gia|xuat ban|isbn|noi dung(?! so)|tom tat|gia (?:bao|may|tien)|nam (?:nay|nao|may|\d{4})|co so \d|cs ?\d|'
    r'thu (?:hai|ba|tu|nam|sau|bay|\d)|chu nhat|hom nay|ngay mai|mo cua|(?:le|tet|sao|do)$|phi (?:tre|phat|qua han)|(?:qua|tre) han|muon|tra (?:sach|lai|o|tre|han|cho)|gia han|'
    r'the(?: (?:thu vien|ban doc|sinh vien))?$|wifi|tai khoan|mat khau|cuon|quyen|thu vien(?! (?:so|hoc|dien tu))|opac|sinh vien|giang vien|ve nha|o nha|so \d|nay|kia|ay)\b')


def is_no_subject(typed):
    """Whether the words ask about a book, a loan or the library."""
    if typed.isascii():
        return bool(_NO_SUBJECT_PLAIN.search(normalize(typed)))
    return bool(_NO_SUBJECT.search(unicodedata.normalize('NFC', typed)))


# --- The parts of a request. ---
_NOUN = _any('sách giáo_trình tài_liệu bài_giảng')
_COPY = _any('cuốn quyển')
_LEAD_WORDS = (
    'dạ vâng ạ à ơi xin chào hello hi alo ad admin bot bạn shop thư_viện tv trường uth ở_đây bên_mình bên kho em e mình tôi tớ tui con cháu cho hỏi biết có còn những các vài một hai ba mấy nhiều ít số '
    'cuốn quyển tìm_kiếm tìm kiếm tra_cứu tra giúp hộ giùm dùm liệt_kê danh_sách danh_mục xem đọc cần muốn đang có_thể hãy vui_lòng nhờ thêm lấy thầy cô giáo_viên giảng_viên cô_giáo thầy_giáo bảo yêu_cầu kêu dặn '
    'phải hiện hiện_nay hiện_tại tại của trong hệ_thống tất_cả toàn_bộ đầy_đủ thử giờ là với đưa gửi kể_tên tên thông_tin nhóm')
_LEAD = _run_of(_LEAD_WORDS)
_SUGGEST = _any('gợi_ý giới_thiệu tư_vấn đề_xuất nên_đọc')
_PRAISE = _any('hay tốt nổi_tiếng đáng_đọc nên_đọc bổ_ích chất_lượng hay_nhất phù_hợp')
_ABOUT = _run_of('về nói_về viết_về bàn_về đề_cập_đến liên_quan_đến liên_quan_tới liên_quan chủ_đề lĩnh_vực')
# "Sách học máy" is about machine learning, "sách học kế toán" is not about learning.
_STUDY = r'(?:để\s+|de\s+|tự\s+|tu\s+)?(?:học|hoc)(?!\s+(?:máy|may|sâu|sau|tăng cường|tang cuong|thuật|thuat|thuyết|thuyet|phần|phan|viện|vien|sinh|phí|phi|kỳ|ky|tập|tap|đường|duong|chế|che|vị|vi|bạ|ba|liệu|lieu)\b)'
# "Sách giúp mình hiểu X" is about X.
_HELPS = r'(?:giúp|giup)\s+(?:(?:em|mình|minh|tôi|toi|bạn|ban)\s+)?(?:hiểu|hieu|học|hoc|nắm|nam|làm chủ|lam chu)(?:\s+(?:rõ|ro|sâu|sau|thêm|them|vững|vung|được|duoc))*'
# "Tham khảo cho ngành X" is read one way only: as "tham khảo cho", then "ngành".
_FIELD = rf'(?:{_any("bộ_môn cho_môn của_môn môn ngành chuyên_ngành thuộc_ngành cho_ngành tham_khảo_cho học_tập")}|{_any("tham_khảo")}(?!\s+cho\s))'
_TAIL = re.compile(
    r'\s+(?:(?:thư viện|thu vien|bên mình|ben minh|trường|truong) (?:có|co) (?:không|khong|ko|k)|(?<!hàng )(?<!chân )(?<!hang )(?:không|khong|ko|k|hông|hong|hok)|ạ|a|nhé|nhe|nha|nhỉ|(?<!thiếu )(?<!thieu )(?<!hài )(?<!bệnh )(?<!benh )nhi|vậy|(?<!nợ )(?<!cho )(?<!vốn )vay|(?<!đường )(?<!duong )(?:đi|di)|với|(?<!con )(?<!loài )(?<!loai )voi|(?:thì|thi) (?:sao|thế nào|the nao)|có không|co khong|'
    r'(?:để|de) (?:tham khảo|tham khao|đọc|doc|học|hoc|ôn thi|on thi|ôn tập|on tap|làm bài|lam bai|nghiên cứu|nghien cuu|tự học|tu hoc|làm đồ án|lam do an|viết bài|viet bai)(?: thêm| them)?|'
    r'(?:(?:cho |dành cho )?(?:sinh viên |sinh vien |sv )?(?:năm|nam) (?:nhất|nhat|cuối|cuoi)|(?:cho |dành cho )?(?:sinh viên|sinh vien|sv) (?:năm|nam) (?:hai|ba|tư|tu|[1-5]))|(?:giúp|giup|hộ|ho|giùm|gium|dùm|dum|cho)(?: (?:em|mình|minh|tôi|toi|e))?(?: (?:với|voi))?|(?:được|duoc)(?=$)|(?:tốt |tot |giỏi |gioi |kỹ |ky |sâu |sau )?(?:hơn|hon)|(?:cho |thật )?(?:dễ hiểu|de hieu)|ad|(?:bạn|ban|ad|admin|bot|shop|thư viện|thu vien) (?:ơi|oi)|(?:ad|admin|bạn|ban|bot|nhờ ad|nho ad) (?:gợi ý|goi y|giới thiệu|gioi thieu|tư vấn|tu van|tìm|tim)|please)$', re.IGNORECASE)
# These describe the copy, point at a list or start another kind of question.
_NOT_FIRST = re.compile(
    r'^(?:(?:nâng cao|nang cao|cơ bản|co ban|căn bản|can ban|chuyên sâu|chuyen sau|từ đầu|tu dau|nhập môn|nhap mon|bán|ban)$|giấy|giay|in|số|so|mới|moi|cũ|cu|online|ebook|pdf|điện tử(?! (?:công|số|cơ|tương))|dien tu|này|nay|đó|do|kia|ấy|khác|khac|để|de|cho|của|cua|do|còn|con|đã|đang|bị|bi|được|duoc|là|nên|nen|tiếng \w+|tieng \w+|xuất bản|xuat ban|'
    r'(?:em|mình|minh|tôi|toi|tớ|bạn|ban)(?=\s)|không|khong|ko|k|ạ|a|với|voi|nhé|nhe|đi|di(?! )|hay|miễn phí|mien phi|trong|ngoài|mà|ma|theo|qua(?! trinh)|nhất|nhat|dành|danh|bằng|bang|thì|thi(?! (?:công|cong|trường|truong))|hoặc|đầu tiên|dau tien|cuối|trên|dưới|đọc|doc|về|ve|từ|tu(?! \w+ \w)|tại|ở|o|dễ|de hieu|phù hợp|phu hop|\d+)(?=\s|$)', re.IGNORECASE)
_ASKED = re.compile(
    rf'^\s*(?:(?P<suggest>{_SUGGEST})\s+|{_LEAD}\s+)*?(?:(?P<noun>{_NOUN})(?:\s+(?:gì|gi|nào|nao))?|(?P<copy>{_COPY})(?:\s+(?:gì|gi|nào|nao))?(?=\s+(?:(?:hay|tốt|tot)\s+)?{_ABOUT}\s))'
    rf'(?P<between>(?:\s+(?:{_ABOUT}|{_FIELD}|{_PRAISE}|{_STUDY}|{_HELPS}|{_any("thêm")}))*)\s+(?P<topic>\S.*)$', re.IGNORECASE)

_PAPER = _any('đồ_án khóa_luận khoá_luận luận_văn luận_án tiểu_luận đề_tài bài_tập_lớn báo_cáo nghiên_cứu_khoa_học nckh')
_STUDYING = re.compile(
    rf'^\s*(?:{_run_of(_LEAD_WORDS + " mai ngày_mai tuần_sau sắp định cũng")}\s+)*?(?:(?P<new>{_any("mới bắt_đầu mới_bắt_đầu")})\s+)?'
    rf'(?P<verb>{_STUDY}|{_any("môn ngành")}|{_any("thi ôn_thi ôn_tập tìm_hiểu nghiên_cứu tìm_hiểu_thêm đọc_về")}(?:\s+{_any("cuối_kỳ giữa_kỳ cuối_kì giữa_kì hết_môn kết_thúc_môn lại")})*|{_any("làm viết")}\s+{_PAPER}(?:\s+{_any("tốt_nghiệp thực_tập môn_học môn")})?)'
    rf'(?:\s+(?:{_ABOUT}|{_FIELD}|{_STUDY}|{_any("đề_tài thêm")}))*\s+(?P<topic>\S.*?)'
    rf'(?P<ask>(?:\s*,\s*|\s+(?={_any("thì nên cần có muốn phải mà để xin cho gợi_ý giới_thiệu tìm đọc")}\s))(?:(?:{_any("thì nên cần có muốn phải mà để xin cho em mình tôi tìm đọc mua xem ôn ôn_tập học luyện tham_khảo gợi_ý giới_thiệu giúp với vài một mấy số ít những cuốn quyển ad thư_viện dùng")})\s+)*'
    rf'(?:{_NOUN}|{_COPY}|{_any("đọc_gì xem_gì đọc_cái_gì bắt_đầu_từ_đâu bắt_đầu_thế_nào")})(?:\s+{_any("gì nào tham_khảo liên_quan phù_hợp hay để học đọc không ạ nhé với giúp em mình cho tốt được vậy")})*)?\s*$', re.IGNORECASE)
_ONLY_SUBJECT = re.compile(rf'^\s*(?:(?=(?:\w+\s+){{0,6}}?{_any("hỏi hỏi_thêm thông_tin")}\s+{_any("về")}\s)(?:{_LEAD}\s+)+)?{_any("chủ_đề đề_tài về")}(?:\s+{_any("về")})?\s+(?P<topic>\S.*)$', re.IGNORECASE)
# "Hỏi về học bổng" is for another office, not for a book.
_OTHER_OFFICE = re.compile(rf'(?<!\w){_any("lịch_thi điểm_thi điểm_số học_bổng ký_túc_xá ktx tuyển_sinh thời_khóa_biểu thời_tiết tỷ_giá học_vụ")}(?!\w)', re.IGNORECASE)
# Without a word for books, anything the library itself offers is not a subject.
_LIBRARY_FIRST = _any('ở tại trong online bài nhóm khuya đến tới tối đâu cách ban_đêm một_mình chung lại thêm')
_LIBRARY = _any(
    'thư_viện mượn trả phí_trễ phí_phạt phạt thẻ quy_định nội_quy giờ lịch_nghỉ lịch_làm wifi phòng_đọc phòng_học chỗ_ngồi máy_in photo in_ấn tài_khoản mật_khẩu đăng_ký đăng_nhập website web_này chatbot '
    'opac dspace địa_chỉ liên_hệ thủ_thư ebook tài_liệu về_nhà ở_nhà trường_mình trường_uth học_phí luận_văn khóa_luận đồ_án quầy gửi_xe số_điện_thoại hướng_dẫn tập_huấn trễ_hạn quá_hạn gia_hạn')
_ABOUT_LIBRARY = re.compile(rf'^{_LIBRARY_FIRST}\b|\b(?:{_LIBRARY}|(?<!chính )(?<!chinh )(?:sách|sach)|cơ sở \d|co so \d)(?!\w)', re.IGNORECASE)

_EN_NOUN = r'(?:books?|textbooks?|documents?|materials?|ebooks?|thes[ei]s|papers?)'
_ENGLISH = re.compile(
    rf'^\s*(?:(?:any|some|the|all|new|good|find|show|give|me|i|we|need|want|looking|search|for|to|read|do|does|you|have|has|got|are|is|there|library|please|can|could|get|a|few|suggest|recommend)\s+)*'
    rf'(?:{_EN_NOUN}\s+(?:about|on|for|regarding|related to|in)\s+(?P<topic>\S.*?)|(?P<before>\S.*?)\s+{_EN_NOUN})(?:\s+(?:please|available|here))*\s*[?.!]*$', re.IGNORECASE)
_ENGLISH_QUESTION = re.compile(r'\b(?:how|what|when|where|who|why|which|borrow|return|renew|this|that|these|your|my|many|much|long|sach|tai lieu|ve|check|out|late)\b', re.IGNORECASE)
_VIETNAMESE = re.compile(r'\b(?:cach|tai|doc|mo|xem|muon|tim|co|khong|ko|lam|sao|nao|gi|minh|em|toi|cho|cua|nhu|duoc|dau|chi|huong|dan|giup|cac|nhung|la|thi|ma|de|duong|link|trang)\b', re.IGNORECASE)
# "Sách nào dày nhất" compares books. It names no subject.
_COMPARES = re.compile(r'^(?:dày|day|mỏng|mong|đắt|dat|rẻ|re|mắc|mac|cũ|cu|cổ|co|xưa|xua|mới|moi|hay|tốt|tot|nặng|nang|to|lớn|lon|nhỏ|nho|dài|dai|ngắn|ngan|khó|kho|dễ|de|nhiều trang|nhieu trang|ít trang|it trang|đắt tiền|dat tien|lâu đời|lau doi|lâu năm|lau nam)\s+(?:nhất|nhat)(?!\w)', re.IGNORECASE)
_PAPER_ONLY = re.compile(r'\b(?:thư viện|thu vien|sinh viên|sinh vien|giảng viên|giang vien)\b', re.IGNORECASE)
_LANGUAGE = re.compile(r'(?:tiếng|tieng) (?:anh|nhật|nhat|trung|hàn|han|pháp|phap|đức|duc|nga|việt|viet)(?: (?:n[1-5]|[abc][12]|cơ bản|co ban|giao tiếp|giao tiep|nâng cao|nang cao|sơ cấp|so cap|cho người mới.*))*$', re.IGNORECASE)
_BORROW_ABOUT = re.compile(
    r'^(?P<lead>.*?\b(?:mượn|muon)(?:\s+(?:vài|vai|một|mot|mấy|may|cuốn|cuon|quyển|quyen|\d))*\s+(?:sách|sach|tài liệu|tai lieu|giáo trình|giao trinh))\s+(?:nói\s+|viết\s+)?(?:về|ve)\s+(?!(?:nhà|nha|để|de|đọc|doc|không|khong|được|duoc|ko|k|mấy|bao|thì|trễ|tre)\b)(?P<topic>\S.*)$', re.IGNORECASE)

_BORROW_COUNT = re.compile(r'(?<=\w)\s+(?:\d{1,2}|hai|ba|bốn|bon|một|mot|vài|vai|mấy|may)\s+(?:(?:cuốn|cuon|quyển|quyen)\s+)?(?=(?:sách|sach|tài liệu|tai lieu|giáo trình|giao trinh)$)', re.IGNORECASE)
_BORROW_SOME = re.compile(
    r'^(?P<lead>(?:\w+\s+){0,5}?(?:mượn|muon))\s+(?:\d{1,2}|hai|ba|bốn|bon|một|mot|vài|vai|mấy|may)\s+(?:cuốn|cuon|quyển|quyen)\s+(?:nói\s+|viết\s+)?(?:về|ve)\s+'
    r'(?!(?:nhà|nha|để|de|đọc|doc|không|khong|được|duoc|ko|k|mấy|bao|thì|trễ|tre)\b)(?P<topic>\S.*)$', re.IGNORECASE)


def bare_subject(topic, paper=False):
    """The subject without the closing words, or an empty string when it is no subject. A paper may be about the library itself."""
    # The leading space lets a closing word that stands alone ("lấy sách giùm") go as well.
    topic = f" {topic.strip(' .,?!~…')}"
    while tail := _TAIL.search(topic):
        topic = topic[:tail.start()].rstrip(' ,')
    topic = topic.strip(' ,')
    if re.search(r'(?i)\s(?:còn|con)(?:\s+(?:bản|ban|sách|sach|hàng|hang|cuốn|cuon|mượn|muon|nhiều|nhieu|nữa|nua))*$', topic):
        # "Sách X còn không" asks about copies.
        return ''
    if not 2 <= len(topic) <= 120 or len(topic.split()) > 18 or re.search(r'[,;:?!]\s', topic) or (_NOT_FIRST.match(topic) and not _LANGUAGE.match(topic)) or _COMPARES.match(topic) or is_no_subject(_PAPER_ONLY.sub('', topic) if paper else topic):
        return ''
    return topic


_FILE = _any('ebook e-book pdf epub bản_mềm file_mềm sách_điện_tử tài_liệu_số tài_liệu_điện_tử file_pdf bản_pdf file_sách')
_FILE_OF = re.compile(
    rf'^\s*(?:{_LEAD}\s+)*?{_FILE}\s+(?:(?:{_ABOUT}|{_any("của file")})\s+)*(?:{_NOUN}\s+)?(?:(?:{_ABOUT}|{_FIELD})\s+)*(?P<topic>\S.*)$', re.IGNORECASE)
_FILE_USE = re.compile(r'^(?:thôi|thoi|nữa|nua|khác|khac|có|co|tải|tai|đọc|doc|mở|mo|xem|dùng|dung|hay|in|tiếng|tieng|bị|bi|lỗi|loi|nghĩa|sách|sach|thư viện|thu vien|cho phép|xuống|xuong|về máy|ve may)(?!\w)', re.IGNORECASE)


def wanted_file(question):
    """The subject of "pdf giáo trình X" and "ebook X", which ask for the digital documents, or an empty string."""
    text = unicodedata.normalize('NFC', question).strip()
    match = None if len(text) > 160 or re.search(r'["“”«»\n]|://|[.?!;]\s+\S', text) else _FILE_OF.match(text)
    topic = bare_subject(match['topic']) if match else ''
    return '' if _FILE_USE.match(topic) or _ABOUT_LIBRARY.search(topic) else topic


# "Sách của Philip Kotler về marketing" puts the writer first. A name is written with capitals.
_WRITER_FIRST = re.compile(
    rf'^\s*(?:{_LEAD}\s+)*?(?P<noun>{_NOUN})\s+(?i:của|cua|do)\s+(?:(?i:tác giả|tac gia)\s+)?(?P<name>(?:[^\W\d_a-zà-ỹ]\S*\s+){{1,5}}?)(?:(?i:viết|viet)\s+)?(?i:về|ve|nói về)\s+(?P<topic>\S.*)$')


def english_subject(text):
    """"Any books on X" is about X."""
    match = None if _ENGLISH_QUESTION.search(text) else _ENGLISH.match(text)
    # "Cách tải ebook" is Vietnamese with one English word.
    if not match or (match['before'] and (not match['before'].isascii() or _VIETNAMESE.search(match['before']))):
        return ''
    return match['topic'] or match['before']


def asked_subject(text):
    """(subject, noun, whether advice is wanted, whether "về" was said) or None."""
    text = unicodedata.normalize('NFC', text)
    match = _ASKED.match(text)
    if match:
        between = match['between'].lower()
        noun = (match['noun'] or 'sách').lower()
        topic = bare_subject(match['topic'])
        # Books to learn from are advice: an introduction comes before a thesis.
        advice = bool(match['suggest']) or bool(re.search(r'(?:học|hoc|hiểu|hieu|nắm|làm chủ|lam chu)(?!\s+(?:tập|tap)\b)', between))
        return (topic, noun, advice, bool(between.strip()) or bool(match['copy'])) if topic else None
    return None


# "Còn sách X không" asks about copies and "tai sach X" about a download.
_KEPT_OR_FILE = re.compile(r'\b(?:còn|con|tải|tai)\s+(?:sách|sach|cuốn|cuon|quyển|quyen|giáo trình|giao trinh|tài liệu|tai lieu)\b', re.IGNORECASE)


def names_books(question):
    """Whether the message is only "sách X" or "giáo trình X", which needs no rewriting."""
    plain = plain_request(question)
    return bool(plain) and normalize(plain) == f'tim {normalize(question)}'


# "Cho em 5 tài liệu tham khảo về X" names X and how many to show. The number is no word of a title.
_COUNTED = re.compile(
    rf'^\s*(?:(?:(?P<suggest>{_SUGGEST})|{_LEAD}|top|(?:thầy|cô|giảng viên) (?:giao|yêu cầu)(?= tìm ))\s+)*?(?P<count>\d{{1,2}}|hai|ba|bốn|bon)\s+(?:(?P<copy>{_COPY})\s+)?(?:(?P<noun>{_NOUN})\s+)?(?:khác nhau\s+(?=về ))?(?:(?:để\s+|de\s+)?{_any("tham_khảo")}\s+)?(?:(?P<praise>{_PRAISE})\s+(?:(?:nhất|nhat)\s+)?(?={_ABOUT}\s))?'
    rf'(?P<about>(?:(?:{_ABOUT}|{_FIELD})\s+)*)(?P<topic>\S.*)$', re.IGNORECASE)
_NUMBERS = {'hai': 2, 'ba': 3, 'bon': 4}
_HELD = re.compile(
    r'(?:(?:em|mình|minh|tôi|toi|tui|bị|bi|đang|dang|đã|da|chưa|chua) )*(?:trễ|tre|muộn|quá hạn|qua han|hết hạn|het han|trả|tra|mượn|muon|gia hạn|gia han|mất|mat|hỏng|hong|rách|rach|ướt|uot|quên|quen|đăng ký|dang ky|đặt|dat|giữ|giu|cùng|cung|một lần|mot lan)(?!\w)',
    re.IGNORECASE)
_IN_LANGUAGE = re.compile(r'(?:tiếng|tieng) (?:anh|nhật|nhat|trung|hàn|han|pháp|phap|đức|duc|nga) (?:về|ve) ', re.IGNORECASE)


def counted_books(question):
    """"Tìm 5 cuốn sách về X" for a message that asks for that many books about X, or None."""
    text = unicodedata.normalize('NFC', question).strip()
    asked = None if len(text) > 200 or re.search(r'["“”«»\n]|://|[.?!;]\s+\S', text) else _COUNTED.match(text)
    if not asked or not (asked['copy'] or asked['noun']):
        return None
    language = _IN_LANGUAGE.match(asked['topic'])
    topic = bare_subject(asked['topic'][language.end():] if language else asked['topic'])
    topic = f'{language[0]}{topic}' if language and topic else topic
    count = _NUMBERS.get(_fold(asked['count'].lower())) or int(asked['count'])
    # "2 cuốn trễ 10 ngày" is about books they have.
    if not asked['about'].strip() and (_HELD.match(asked['topic']) or not asked.start('count') and not asked['noun']):
        return None
    if not topic or not 1 <= count <= 20 or _ABOUT_LIBRARY.search(topic) or _PAPER_ONLY.search(topic) or _fold(topic.lower()) in ('giong nhau', 'khac nhau'):
        return None
    verb, copies, about = ('Gợi ý' if asked['suggest'] or asked['praise'] else 'Tìm'), 'cuốn', ' về ' if asked['about'].strip() else ' '
    if text.isascii():
        verb, copies, about = _fold(verb), _fold(copies), _fold(about)
    return f'{verb} {count} {copies} {(asked["noun"] or ("sach" if text.isascii() else "sách")).lower()}{about}{topic}'


_COMPARE = re.compile(
    rf'^\s*(?:{_LEAD}\s+)*?(?:so sánh|so sanh|đối chiếu|doi chieu)\s+(?:(?:giúp|giup|hộ|ho|cho|em|mình|minh|tôi|toi|các|cac|mấy|may|những|nhung|vài|vai)\s+)*(?:(?P<count>[2-5]|hai|ba|bốn|bon)\s+)?'
    rf'(?=(?:{_COPY}|{_NOUN})\s)(?:{_COPY}\s+)?(?:(?P<noun>{_NOUN})\s+)?(?P<about>{_ABOUT}\s+)?(?P<topic>\S.*)$', re.IGNORECASE)


def books_to_compare(question):
    """"Tìm 2 cuốn sách về X" for "so sánh 2 cuốn X", or None. Two titles or two list numbers are compared elsewhere."""
    asked = _COMPARE.match(unicodedata.normalize('NFC', question).strip())
    if not asked or re.search(r'(?i)(?<!\w)(?:và|va|với|voi|số|so|thứ|thu|đầu|dau|trên|tren)(?!\w)|\d', asked['topic']):
        return None
    return counted_books(f"tìm {asked['count'] or 2} cuốn {asked['noun'] or 'sách'} về {asked['topic']}")


def books_in_language(question):
    """The same wording, only when the books are to be in one language."""
    counted = counted_books(question)
    return counted if counted and _IN_LANGUAGE.search(counted) else None


def plain_request(question):
    """"Tìm sách về X" for any wording that asks for books about X, or None when the question is something else."""
    text = unicodedata.normalize('NFC', question).strip()
    if len(text) > 200 or re.search(r'["“”«»\n]|://|[.?!;]\s+\S', text):
        return None
    if _KEPT_OR_FILE.search(text):
        return None
    ascii_only = text.isascii()

    def say(accented):
        return _fold(accented) if ascii_only else accented

    writer = _WRITER_FIRST.match(text)
    if writer and bare_subject(writer['topic']):
        return f'{say("Tìm")} {writer["noun"].lower()} {bare_subject(writer["topic"])} {say("của tác giả")} {writer["name"].strip()}'
    borrow = _BORROW_ABOUT.match(text)
    if borrow and bare_subject(borrow['topic']):
        # How many they want is no word of a title: "mượn 2 cuốn sách về X" looks for X, not for "2".
        lead = _BORROW_COUNT.sub(' ', borrow['lead'])
        return f'{lead} {bare_subject(borrow["topic"])}'
    some = _BORROW_SOME.match(text)
    if some and bare_subject(some['topic']):
        return f'{some["lead"]} {say("sách")} {bare_subject(some["topic"])}'
    asked = asked_subject(text)
    if asked:
        topic, noun, advice, about = asked
        if _LANGUAGE.match(topic):
            return say('Sách học ') + topic if about or advice else None
        return say('Gợi ý sách về ') + topic if advice else say('Tìm ') + noun + (say(' về ') if about else ' ') + topic
    studying = _STUDYING.match(text)
    if studying:
        verb = normalize(studying['verb'])
        paper = verb.startswith(('lam', 'viet'))
        subject = studying['topic']
        if verb == 'doc ve':
            subject = re.sub(r'(?i)^(?:cách|cach)\s+', '', subject)
        topic = bare_subject(subject, paper)
        wants = bool(re.search(r'(?i)\b(?:muốn|muon|cần|can|định)\b', text[:studying.start('verb')]))
        # "Đang làm đồ án về X" can only be about X.
        silent = not studying['ask'] and not paper and (
            not (wants or verb.startswith('tim hieu')) or _ABOUT_LIBRARY.search(topic))
        if topic and not silent:
            if _LANGUAGE.match(topic):
                return say('Sách học ') + topic
            advice = 'hoc' in verb.split() or verb.startswith('tim hieu')
            return (say('Gợi ý sách về ') if advice else say('Tìm sách về ')) + topic + (say(' cho người mới bắt đầu') if studying['new'] else '')
        if verb.startswith('tim hieu') and not studying['ask'] and _ABOUT_LIBRARY.search(studying['topic']):
            # "Em muốn tìm hiểu về nội quy" asks for the rules.
            return studying['topic']
    only = _ONLY_SUBJECT.match(text)
    if only and (topic := bare_subject(only['topic'])) and not _ABOUT_LIBRARY.search(topic) and not _OTHER_OFFICE.search(topic):
        return say('Tìm sách về ') + topic
    english = english_subject(text)
    if english and bare_subject(english) and re.search(r'(?i)\b(?:books?|textbooks?|documents?|materials?|ebooks?|thes[ei]s|papers?)\b', text):
        return f'Tìm sách về {bare_subject(english)}'
    return None
