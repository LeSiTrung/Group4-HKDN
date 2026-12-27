"""Grounded reading plans. Never infer a book's contents or availability."""

import re
import unicodedata

from .catalog import normalize_catalog, search_books_with_status

_SHORT_AMBIGUOUS_TOPICS = frozenset({"ai", "it"})
_CS_CONTEXT_RE = re.compile(
    r"\b(?:lap trinh|code|coding|phan mem|may tinh|du lieu|hoc may|hoc sau|"
    r"machine learning|deep learning|llm|nlp|cntt|cong nghe|thong tin|mang|"
    r"an toan|python|java|thuat toan|he thong|ung dung|mo hinh|ky thuat|"
    r"chatbot|rag|data|software|computer)\b"
)

TOPICS = {
    "Trí tuệ nhân tạo": ("artificial intelligence", "ai", "trí tuệ nhân tạo"),
    "Học máy": ("machine learning", "học máy"),
    "Lập trình hướng đối tượng": (
        "object oriented programming",
        "oop",
        "lập trình hướng đối tượng",
    ),
    "Công nghệ thông tin": (
        "cntt",
        "it",
        "information technology",
        "công nghệ thông tin",
    ),
    "Quản trị chuỗi cung ứng": (
        "supply chain",
        "chuỗi cung ứng",
        "supply chain management",
    ),
    "Logistics": ("logistics", "quản trị logistics"),
    "Python": ("python",),
    "Java": ("java",),
    "Truy xuất tăng cường sinh": (
        "rag",
        "retrieval augmented generation",
        "truy xuất tăng cường sinh",
    ),
}


def _find_topic_match(word, q, nfc, has_cs_context):
    norm_word = normalize_catalog(word)
    if norm_word not in _SHORT_AMBIGUOUS_TOPICS:
        return re.search(r"\b" + re.escape(norm_word) + r"\b", q)
    if re.search(r"\b" + norm_word.upper() + r"\b", nfc):
        return re.search(r"\b" + re.escape(norm_word) + r"\b", q)
    # Reject accented "ít"/"ái" and require CS context plus non-pronoun/quantifier framing for lowercase "ai"/"it".
    if has_cs_context and re.search(r"\b" + norm_word + r"\b", nfc.lower()):
        guard = (
            r"(?<!\bcho )(?<!\bcua )(?<!\bla )(?<!\bco )(?<!\bvoi )(?<!\bhoi )(?<!\bkhong )\bai\b"
            if norm_word == "ai"
            else r"(?<!\bmot )(?<!\brat )(?<!\bqua )(?<!\bcon )\bit\b(?! (?:nhat|nhieu|khi|ton|hon)\b)"
        )
        return re.search(guard, q)
    return None


def variants(text):
    nfc = unicodedata.normalize("NFC", text or "").strip()
    q = normalize_catalog(nfc)
    if q in _SHORT_AMBIGUOUS_TOPICS and (nfc.lower() != q or nfc != nfc.upper()):
        return []
    for title, terms in TOPICS.items():
        if any(normalize_catalog(t) == q for t in terms):
            return [
                t
                for t in dict.fromkeys([title, *terms])
                if len(t) > 3 and normalize_catalog(t) != q
            ][:2]
    return []


_EXERCISES = re.compile(
    r"^(?:(?:hay|ban|giup|ho|cho|em|minh|toi|muon|can|nho) )*(?:tao|soan|ra|lam|viet|dat)(?: (?:giup|ho|cho|em|minh|toi|cac|mot|vai|nhung|bo|\d{1,2}))*"
    r" (?:cau hoi|cau trac nghiem|trac nghiem|bai tap|de|flashcard|the|quiz)(?: (?:on tap|on thi|on|trac nghiem|tu luan|kiem tra|thi thu))*(?: (?:mon|ve|cho|cua|hoc phan))+ (?P<topic>\S.*)$"
)


def nfc_words(text):
    return unicodedata.normalize("NFC", text).strip(" .,;:?!").split()


def study_answer(state, text):
    from .advanced_search import _present, beginner_evidence, rerank
    from .replies import result

    q = normalize_catalog(text)
    if any(ch in text for ch in ('“', '”', '"')):
        return None
    if re.fullmatch(r"(?:tim|cho (?:toi|minh) tim) (?:sach|tai lieu) ve java", q):
        return result(
            "Bạn cần Java nhập môn, hướng đối tượng hay phát triển ứng dụng web?",
            "clarify",
            suggestions=[
                "Tìm sách Java cơ bản",
                "Tìm sách Java hướng đối tượng",
                "Tìm sách Java Spring Boot",
            ],
        )
    seeking_topic = re.search(
        r"\b(?:bi|chua biet chon|goi y|xin y tuong|tu van chon|kho chon|chua co) (?:y tuong |chon )?de tai\b"
        r"(?: (?:tot nghiep|khoa luan|do an|luan van|nghien cuu|nganh|ve|mon))* (?P<subject>.+?)(?: qua| voi| a)*$", q
    )
    research = bool(seeking_topic or re.search(
        r"\b(?:lam|viet) (?:khoa luan|do an|luan van) (?:tot nghiep )?ve .+ (?:nen|can) (?:tham khao|doc) (?:sach|tai lieu)\b", q
    )) or bool(
        re.search(r"\b(?:do an|khoa luan|nghien cuu)\b", q)
        and re.search(r"\b(?:tim|goi y|de xuat|can|xin|tra cuu)\b.{0,45}\btai lieu\b", q)
        and not re.search(
            r"\b(?:tom tat|tac gia|nam xuat ban|noi dung cua|o dau|nhu the nao|the nao|lam sao|cach tim|cach tra cuu)\b",
            q,
        )
    )
    exercises = _EXERCISES.match(q)
    if exercises:
        topic = " ".join(nfc_words(text)[-len(exercises["topic"].split()):])
        return result(
            "**Mình chưa tự soạn câu hỏi ôn tập cho một môn.** Bạn có hai cách:\n\n"
            f"- Tìm sách bài tập hoặc câu hỏi ôn tập về **{topic}** trong danh mục.\n"
            "- Mở **Góc học tập**, chọn **Đọc tệp riêng** và tải bài giảng của bạn lên. Website tạo thẻ ôn tập từ tệp đó.",
            suggestions=[f"Tìm sách bài tập {topic}", f"Lộ trình học {topic} 4 tuần"],
        )
    if not research and not re.search(
        r"\b(?:lo trinh|ke hoach (?:tu )?(?:hoc|on)|muon hoc .+ trong \d+ (?:tuan|thang))\b", q
    ):
        return None
    if re.search(r"\b(?:gia han|phi phat|quy dinh|gio mo cua)\b", q):
        return None
    nfc = unicodedata.normalize("NFC", text)
    has_cs_context = bool(_CS_CONTEXT_RE.search(q))
    matches = [
        (m.start(), title)
        for title, words in TOPICS.items()
        for word in words
        if (m := _find_topic_match(word, q, nfc, has_cs_context))
    ]
    topics = list(dict.fromkeys(title for _, title in sorted(matches)))
    dynamic_topic = False
    if not topics:
        if research and not seeking_topic:
            # Let the general catalog/recommendation pipeline handle research topics outside the curated list.
            return None
        dyn_raw = (
            re.search(
                r"(?:lộ trình|lo trinh|kế hoạch|ke hoach)\s+(?:tự\s+|tu\s+)?(?:học|hoc|ôn thi|on thi|ôn tập|on tap|ôn|on)\s+(?:(?:về|ve|môn|mon)\s+)?(?!trong\s+\d)(.+?)"
                r"(?:\s+trong\s+\d{1,4}\s+(?:ngày|ngay|tuần|tuan|tháng|thang)|\s+\d{1,4}\s+(?:ngày|ngay|tuần|tuan|tháng|thang)|[?!.]*$)",
                text,
                re.IGNORECASE,
            )
            or re.search(
                r"(?:muốn|muon)\s+(?:học|hoc)\s+(?:về\s+|ve\s+)?(.+?)\s+trong\s+\d{1,4}\s+(?:tuần|tuan|tháng|thang)\b",
                text,
                re.IGNORECASE,
            )
        )
        extracted_display = dyn_raw[1].strip(" ,.;:?!\"'") if dyn_raw else ""
        if seeking_topic:
            words = nfc_words(text)
            start = len(q[:seeking_topic.start("subject")].split())
            extracted_display = " ".join(words[start:start + len(seeking_topic["subject"].split())])
        extracted = normalize_catalog(extracted_display)
        _stop_tokens = frozenset({"trong", "tuan", "thang", "co", "ban", "nang", "cao", "tu", "dau", "cho", "nguoi", "moi"})
        extracted_tokens = extracted.split()
        has_topic_token = any(not tok.isdigit() and tok not in _stop_tokens for tok in extracted_tokens)
        if extracted and 2 <= len(extracted) <= 120 and has_topic_token:
            topics = [extracted_display]
            dynamic_topic = True
        else:
            return result(
                "Bạn muốn học chủ đề nào? Hãy ghi rõ chủ đề và thời gian dự kiến.",
                "clarify",
                suggestions=["Lộ trình học Python 8 tuần", "Kế hoạch học Logistics 4 tuần"],
            )
    goal = topics[-1]
    duration = re.search(r"\b(\d{1,4}) (ngay|tuan|thang)\b", q)
    unit, length = "Tuần", int(duration[1]) * (4 if duration[2] == "thang" else 1) if duration else 6
    if duration and (duration[2] == "ngay" or length < 3):
        unit, length = "Ngày", length if duration[2] == "ngay" else length * 7
    if not research and not 3 <= length <= (52 if unit == "Tuần" else 60):
        return result(
            "Bạn chọn khoảng từ 3 ngày đến 52 tuần để mình chia thành ba giai đoạn nhé.", "clarify"
        )
    exam = bool(re.search(r"\bke hoach on\b|\bon (?:thi|tap)\b", q))
    intro = ["Gợi ý học tập cá nhân, không phải chương trình chính thức của UTH."]
    if research:
        intro.append(
            f"Chủ đề nghiên cứu: {goal}. Xác định câu hỏi, so sánh phương pháp và ghi lại giới hạn từng nguồn."
        )
    else:
        a, b = length // 3, 2 * length // 3

        def span(start, end):
            return f"{unit} {start}" if start == end else f"{unit} {start}–{end}"

        first = "Python" if "Python" in topics else goal
        intro.extend(
            [
                f"{span(1, a)}: ôn nền tảng {first}, lập bảng thuật ngữ.",
                f"{span(a + 1, b)}: giải bài tập {goal} theo từng chương và ghi lại lỗi sai."
                if exam
                else f"{span(a + 1, b)}: thực hành {goal} qua hai bài tập và ghi lại kết quả.",
                f"{span(b + 1, length)}: làm bài tổng hợp có bấm giờ, xem lại các lỗi đã ghi."
                if exam
                else f"{span(b + 1, length)}: làm một dự án nhỏ về {goal}, đối chiếu và trích dẫn tài liệu.",
            ]
        )
    keywords = list(dict.fromkeys([goal, *variants(goal)]))
    if goal == "Truy xuất tăng cường sinh":
        keywords.append("RAG")
    if "Python" in topics and goal != "Python":
        keywords.insert(0, "Python")
    intro.append("Từ khóa tra cứu: " + " · ".join(keywords))
    selected = {}
    for keyword in keywords:
        rows, _ = search_books_with_status(state, keyword, "all")
        kw_re = re.compile(
            r"(?<![\w+#])" + re.escape(normalize_catalog(keyword)) + r"(?![\w+#])"
        )
        matches = [
            b
            for b in rows[:40]
            if kw_re.search(normalize_catalog(b["title"]))
        ]
        if dynamic_topic and not research and not matches:
            matches = rows[:10]
        for book in rerank(keyword, matches, beginner=not research)[:2]:
            selected.setdefault(book["id"], book)
    books = list(selected.values())[:5]
    if not books:
        if seeking_topic:
            from .reader_help import CONTACT_LINES
            return result(
                f"Mình chưa thấy nhan đề khớp rõ với chủ đề này. Bạn thử thu hẹp từ khóa hoặc hỏi thư viện:\n{CONTACT_LINES}",
                "needs_confirmation",
                sources=[{"title": "LIC UTH — Liên hệ", "url": "https://lic.ut.edu.vn/lien-he/", "checked_at": None}],
            )
        return result(
            "\n\n".join(intro + ["Chưa có nhan đề khớp rõ để giới thiệu."]),
            "needs_confirmation",
        )
    intro.append(
        "Tài liệu có nhan đề khớp từ khóa. "
        + " ".join(
            f"Mục {i} có dấu hiệu phù hợp cho người mới."
            for i, book in enumerate(books, 1)
            if beginner_evidence(book)
        )
    )
    return _present(state, books, "\n\n".join(intro), list(selected)[:5])
