"""Metadata filters and a bounded, query-local TF-IDF reranker."""

import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache

from .catalog import (
    _normalized_metadata,
    clean_subjects,
    clean_summary_text,
    extract_opac_item_id,
    normalize_catalog,
    parse_book_criteria,
    public_books_by_ids,
    search_books_with_status,
    warehouse_description,
)
from .circulation import attach_circulation, public_available_stock
from .nearest_question import worded_as
from .rag_service import normalize
from .reading_need import left_out


def field(book, labels):
    match = re.search(
        r"(?im)^[ \t]*(?:" + labels + r")[ \t]*:[ \t]*([^\r\n]+)",
        book.get("description") or "",
    )
    return match[1].strip() if match else ""


def _language(book):
    explicit = field(book, "Ngôn ngữ|Ngôn ngữ tài liệu|Language")
    subjects = book.get("subjects") or ""
    # Key by content so corrections take effect even when the book ID is unchanged.
    if len(explicit) + len(subjects) > 512:
        return _parse_language(explicit, subjects)
    return _cached_language(explicit, subjects)


def _parse_language(explicit, subjects):
    lang = normalize(explicit)
    if lang:
        vi = bool(re.search(r"\b(?:tieng viet|vie|vietnamese|vi)\b", lang))
        en = bool(re.search(r"\b(?:tieng anh|eng|english|en)\b", lang))
    else:
        tags = [normalize(tag) for tag in subjects.split(";")]
        vi = any(
            re.fullmatch(r"(?:(?:ebook|tc|kl|lv) )?tieng viet|tv .+", t) for t in tags
        )
        en = any(
            re.fullmatch(r"(?:(?:ebook|tc|kl|lv) )?tieng anh|ta .+", t) for t in tags
        )
    return ("vi" if vi else "") + ("en" if en else "")


_cached_language = lru_cache(maxsize=4096)(_parse_language)


def _campus(book):
    campus = field(book, "Cơ sở")
    return "Cơ sở " + campus if campus else field(book, "Kho|Vị trí|Địa điểm|Nơi lưu trữ")


def _publisher(book):
    return field(book, "Thông tin xuất bản|Nhà xuất bản|NXB")


def _subject(book):
    return (book.get("subjects") or "") + " " + ((book.get("marc") or {}).get("subjects") or "")


def _material(book):
    return " ".join((field(book, "Loại tài liệu|Dạng tài liệu"), book["title"], book.get("subjects") or ""))


def metadata(book):
    return {
        "language": _language(book),
        "publisher": _publisher(book),
        "shelf": field(book, "Ký hiệu xếp giá|Vị trí kệ|Kệ sách|Số xếp giá"),
        "campus": _campus(book),
        "subject": _subject(book),
        "material": _material(book),
    }


_TEXT_FIELDS = {
    "author": lambda book: book.get("author") or "",
    "publisher": _publisher,
    "subject": _subject,
    "material": _material,
}


def filter_records(state, rows, filters):
    return filter_records_with_stock(state, rows, filters)[0]


def filter_records_with_stock(state, rows, filters):
    # Prepare the query once. Only extract fields required by active filters.
    language = filters.get("language")
    campus = filters.get("campus")
    campus_pattern = (
        re.compile(r"\b(?:co so |cs ?)" + re.escape(str(campus)) + r"\b")
        if campus else None
    )
    terms = [
        (extract, f" {normalize_catalog(filters[key])} ")
        for key, extract in _TEXT_FIELDS.items()
        if filters.get(key)
    ]
    if not (language or campus_pattern or terms):
        out = list(rows)
    else:
        out = []
        for book in rows:
            if language and language not in _language(book):
                continue
            if campus_pattern and not campus_pattern.search(normalize(_campus(book))):
                continue
            if terms and any(
                term not in f" {_normalized_metadata(extract(book))} "
                for extract, term in terms
            ):
                continue
            out.append(book)
    if filters.get("available"):
        if not state.settings.circulation:
            return [], {}
        stock = public_available_stock(state.db, out, state.settings)
        return [book for book in out if book.get("kind") == "books" and book.get("id") in stock], stock
    return out, None


def unique_topic_match(question, books):
    """Require every topic keyword in one title; do not choose among editions."""
    opening = re.split(r"[.?!;\n]", question, maxsplit=1)[0]
    match = re.search(r"\b(?:tai lieu|bai bao|nghien cuu|sach) ve (.+)", normalize_catalog(opening))
    if not match:
        return None
    words = set(match[1].split()) - {"va", "o", "tai", "cua", "ve", "cho", "theo"}
    if len(words) < 5:
        return None
    hits = [book for book in books if words.issubset(normalize_catalog(book["title"]).split())]
    return hits[0] if len(hits) == 1 else None


def beginner_evidence(book):
    text = normalize(
        book["title"] + " " + ((book.get("marc") or {}).get("audience") or "")
    )
    if re.search(r"\b(?:nang cao|advanced|chuyen sau)\b", text):
        return ""
    return (
        "nhan đề hoặc đối tượng đọc nêu mức nhập môn"
        if re.search(
            r"\b(?:nhap mon|co ban|dai cuong|moi hoc|beginner|introduction|fundamentals)\b",
            text,
        )
        else ""
    )


def rerank(query, rows, beginner=False, recent=False, major=""):
    """Score only the first 40 results. Keep exact titles and stable ties."""
    top = rows[:40]
    if not top:
        return []
    q = normalize_catalog(query)
    words = set(q.split())
    docs = [
        Counter(
            normalize_catalog(
                " ".join(
                    [b["title"]] * 3
                    + [
                        b.get("subjects") or "",
                        ((b.get("marc") or {}).get("summary") or "")[:900],
                    ]
                )
            ).split()
        )
        for b in top
    ]
    df = Counter(t for d in docs for t in d)
    weights = {t: 1 + math.log((1 + len(top)) / (1 + df[t])) for t in words}

    def score(i):
        b, doc = top[i], docs[i]
        title = normalize_catalog(b["title"])
        hits = sum(weights[t] * (1 + math.log(doc[t])) for t in words if doc[t])
        lexical = hits / (1 + math.log(1 + sum(doc.values())))
        preferred = int(beginner and bool(beginner_evidence(b)))
        return (
            title == q,
            q in title,
            preferred,
            bool(major and major in normalize_catalog(b.get("subjects") or "")),
            int(b.get("year") or 0) if recent else 0,
            lexical + 0.6 * int(q in title) + 1 / (i + 1),
        )

    return [top[i] for i in sorted(range(len(top)), key=score, reverse=True)] + rows[
        40:
    ]


def _distinct(rows, limit):
    """Avoid repeating the same edition in brief recommendations."""
    seen, choices = set(), []
    for book in rows:
        key = (
            normalize_catalog(book["title"]),
            normalize_catalog(book.get("author") or ""),
            book.get("year"),
        )
        if key not in seen:
            seen.add(key)
            choices.append(book)
            if len(choices) >= limit:
                break
    return choices


def _source(b):
    return {"title": b["title"], "url": b["source_url"], "checked_at": b["checked_at"]}


def _describe(book, *, comparison=False):
    info = metadata(book)
    circ = book.get("circulation") or {}
    copies = "chưa xác nhận"
    if book.get("kind") == "digital":
        copies = "tài liệu số, xem quyền truy cập tại nguồn"
    elif circ and not circ.get("stock_default", True):
        copies = f"{circ['available']} bản theo kho địa phương"
    marc = book.get("marc") or {}
    summary = (
        clean_summary_text(marc.get("summary") or "") or "; ".join(clean_subjects(book))
    )
    fields = [
        ("Tác giả", book.get("author")),
        ("Năm xuất bản", book.get("year")),
        ("Nội dung / chủ đề", summary[:300]),
        ("Đối tượng", marc.get("audience")),
        ("Kệ", info["shelf"]),
        ("Tình trạng", copies),
    ]
    if comparison:
        languages = {"vi": "Tiếng Việt", "en": "Tiếng Anh", "vien": "Tiếng Việt và tiếng Anh"}
        fields[2:2] = [
            ("Ngôn ngữ", languages.get(info["language"])),
            ("Ấn bản", field(book, "Lần xuất bản|Ấn bản|Edition|Lần tái bản")),
            ("Dạng tài liệu", "Tài liệu số" if book.get("kind") == "digital" else "Sách giấy"),
        ]
    if book.get("kind") == "digital":  # a digital document has no shelf to confirm
        fields = [field for field in fields if field[0] != "Kệ"]
    return "\n".join(f"• {key} — {value or 'chưa xác nhận'}" for key, value in fields)


def _present(state, books, intro, ids, *, beginner=False, comparison=False):
    from .replies import result

    current = public_books_by_ids(state.db, [b["id"] for b in books])
    if any(
        b["id"] not in current
        or any(b.get(k) != v for k, v in current[b["id"]].items())
        for b in books
    ):
        return result(
            "Biểu ghi vừa thay đổi. Hãy tra cứu lại trước khi đối chiếu.",
            "needs_confirmation",
        )
    books = [current[b["id"]] for b in books]
    if state.settings.circulation:
        with state.db() as db:
            books = attach_circulation(db, books, state.settings)
    lines = [intro]
    for b in books:
        lines.append(
            f"{ids.index(b['id']) + 1}. {b['title']}\n"
            + _describe(b, comparison=comparison)
        )
    if beginner:
        matches = [b["title"] for b in books if beginner_evidence(b)]
        lines.append(
            "Ưu tiên cho người mới học theo nhan đề hoặc đối tượng đọc — "
            + "; ".join(matches)
            if matches
            else "Chưa có đủ căn cứ để chọn cuốn phù hợp hơn cho người mới học."
        )
    return {
        **result(
            "\n\n".join(lines), sources=[_source(b) for b in books], mode="catalog"
        ),
        "books": books,
        "list_book_ids": ids[:5],
    }


def _positions(q):
    names = {
        "nhat": 1,
        "dau": 1,
        "mot": 1,
        "hai": 2,
        "ba": 3,
        "tu": 4,
        "bon": 4,
        "nam": 5,
    }
    values = re.findall(
        r"\b(?:thu |so |cuon |quyen |va |voi )(\d+|nhat|dau|mot|hai|ba|tu|bon|nam)\b", q
    )
    return list(
        dict.fromkeys(int(v) if v.isdigit() else names[v] for v in values if len(v) < 5)
    )


def advanced_answer(state, text, history, summary):
    from .everyday import asks_copies_left
    from .replies import result
    from .study import study_answer
    plan = study_answer(state, text)
    if plan:
        return plan
    if extract_opac_item_id(text) or worded_as(text):
        # "Tìm sách theo nhà xuất bản được không" asks how to search, not for the books of a publisher.
        return None
    if asks_copies_left(text):
        return None
    if left_out(text):
        # "Không cần sách tiếng Anh, chỉ cần tiếng Việt" names both languages and wants one.
        return None
    q = normalize_catalog(text)
    # A resource licensing question can mention language and material type without
    # requesting a filtered catalog search. Let the reviewed resource guide handle it.
    if (re.search(r"\b(?:doab|doaj)\b", q)
            and re.search(r"\b(?:dang lai|chia se|dung lai|tai su dung|giay phep|ban quyen)\b", q)):
        return None
    beginner = bool(re.search(r"\b(?:moi hoc|moi bat dau|nam nhat|nhap mon)\b", q))
    first_two = (re.search(r"\b(?:so sanh|doi chieu|khac (?:nhau|gi)|diem khac)\b", q)
            and re.search(r"\b(?:hai|2) (?:cuon|quyen|sach|tai lieu)(?: sach)? dau(?: tien)?\b", q))
    if (("so sanh" in q or first_two)
            and not re.search(r"\b(?:muc phi|tien phat|phi qua han|phat tre|noi quy|quy dinh)\b", q)
            and (first_two or re.search(
                r"\b(?:(?:cuon|quyen) (?:thu|so|nay|do|dau|nao|\d+|nhat|mot|hai|ba|tu|bon|nam)|"
                r"thu (?:nhat|hai|ba|tu|nam|\d+)|sach so)\b",
                q,
            ))):
        positions = [1, 2] if first_two else _positions(q)
        pool = (
            summary.shelves[0].ids
            if summary.shelves and summary.active == "books"
            else []
        )
        if not pool and not summary.shelves:
            last = next((t for t in reversed(history) if t["role"] == "assistant"), {})
            pool = last.get("list_book_ids") or last.get("book_ids") or []
        if len(positions) < 2 or any(i < 1 or i > len(pool) for i in positions):
            return result(
                "Hãy chọn ít nhất hai số thứ tự khác nhau trong danh sách hiện tại để so sánh.",
                "clarify",
            )
        books = public_books_by_ids(state.db, pool)
        if any(pool[i - 1] not in books for i in positions):
            return result(
                "Có tài liệu không còn được công bố. Hãy tìm lại danh sách.", "clarify"
            )
        return _present(
            state,
            [books[pool[i - 1]] for i in positions],
            "Đối chiếu theo biểu ghi thư viện",
            pool,
            beginner=beginner,
            comparison=True,
        )
    from .followup import combined_search
    from .listing_replies import refined_reply

    if wanted := combined_search(text):
        return refined_reply(state, wanted)
    warehouse = warehouse_description(q)
    match = re.search(
        r"\b(?:tim|goi y|de xuat|can) (?:giup (?:toi|minh|em) )?(?:(\d{1,2}) )?(?:cuon |quyen )?(sach|tai lieu|giao trinh|luan van|khoa luan|ebook)\b(.*)",
        q,
    )
    from .book_wording import parse_language_study
    from .named_title import without_known_title

    if parse_language_study(text):
        # "Tìm sách học tiếng Anh": the language is the subject, not a filter.
        return None

    outside = normalize_catalog(without_known_title(state, text)) if '"' in text or "“" in text else q
    if not warehouse and (
        not match
        or not re.search(
            r"\b(?:tieng (?:viet|anh)|tu (?:nam )?\d{4}|den nam \d{4}|con co the muon|chi lay sach con|uu tien sach moi|nha xuat ban|tai co so [123]|chuyen nganh|cua tac gia)\b",
            match[3] if outside == q else outside,
        )
    ):
        return None
    major_match = re.search(
        r"\bnganh (.+?) (?=(?:toi |em |minh )?(?:muon |can )?(?:tim|goi y|de xuat)\b)",
        q,
    )
    major = major_match[1] if major_match else ""
    rest = match[3].strip() if match else q
    # A language by itself is also a catalog subject, e.g. "Gợi ý sách Tiếng Việt".
    if rest in ("tieng viet", "tieng anh"):
        return None
    if rest.startswith("cua tac gia ") and not re.search(
        r"\b(?:\d{4}|tieng viet|tieng anh|tai co so|nha xuat ban|chuyen nganh|uu tien|con co the muon)\b",
        rest,
    ):
        return None
    material = match[2] if match else ""
    # The ebook route can also explain access and unknown language metadata.
    if (
        material == "ebook"
        and not warehouse
        and not match[1]
        and not re.search(
            r"\b(?:\d{4}|tai co so|nha xuat ban|cua tac gia|chuyen nganh|uu tien)\b",
            rest,
        )
    ):
        return None
    if re.search(r"\b(?:ngoai tru|khong lay|loai tru|tru sach)\b", rest):
        if parse_book_criteria(text)["has_concrete"]:
            return None
        return result(
            "Bạn muốn giữ lại những loại tài liệu nào để mình lọc chính xác?", "clarify"
        )
    limit = min(5, int(match[1] or 5)) if match else 5
    if not limit:
        return result("Bạn muốn xem bao nhiêu cuốn (từ 1 đến 5)?", "clarify")

    def value(pattern):
        m = re.search(pattern, rest)
        return m[1] if m else ""

    language = value(r"tieng (viet|anh)\b")
    low = value(r"\btu (?:nam )?(\d{4})\b")
    high = value(r"\bden (?:nam )?(\d{4})\b")
    if low and high and low > high:
        return result(
            "Năm bắt đầu đang lớn hơn năm kết thúc. Bạn muốn tìm trong khoảng nào?",
            "clarify",
        )
    cuts = r"\b(?:uu tien|xuat ban|tu (?:nam )?\d{4}|den (?:nam )?\d{4}|tieng viet|tieng anh|cho biet|tac gia|nha xuat ban|tai co so|con co the muon|chi lay sach con|chuyen nganh|vi tri ke|hien con|danh cho|cho nguoi|sach giay|sach dien tu)\b"

    def segment(s):
        return (
            re.split(cuts, s, maxsplit=1)[0]
            .strip()
            .removesuffix(" cua")
            .removesuffix(" va")
            .strip()
        )

    text_nfc = unicodedata.normalize("NFC", text)
    has_diacritics = any(ord(c) > 127 and c.isalpha() for c in text_nfc)
    # Only split on accented "về" when input has diacritics (so "vẽ"/"vệ" stay intact), using a word boundary.
    if has_diacritics:
        q_about = normalize_catalog(
            re.sub(r"\bvề\b", " aboutsep ", text_nfc, flags=re.IGNORECASE)
        )
        match_about = (
            re.search(
                r"\b(?:tim|goi y|de xuat|can) (?:giup (?:toi|minh|em) )?(?:(\d{1,2}) )?(?:cuon |quyen )?(sach|tai lieu|giao trinh|luan van|khoa luan|ebook)\b(.*)",
                q_about,
            )
            if match
            else None
        )
        rest_about = match_about[3].strip() if match_about else q_about
        raw_topic = (
            re.split(r"\baboutsep ", rest_about, maxsplit=1)[-1]
            if re.search(r"\baboutsep ", rest_about)
            else re.sub(r"^tieng (viet|anh) *", "", rest)
        )
        topic = segment(re.sub(r"\baboutsep\b", "ve", raw_topic))
    else:
        topic = segment(
            re.split(r"\bve ", rest, maxsplit=1)[-1]
            if re.search(r"\bve ", rest)
            else re.sub(r"^tieng (viet|anh) *", "", rest)
        )
    filters = {
        "language": {"viet": "vi", "anh": "en"}.get(language),
        "campus": value(r"tai co so ([123])"),
        "material": material
        if material in ("giao trinh", "luan van", "khoa luan")
        else "",
        "available": bool(re.search(r"\b(?:con co the muon|chi lay sach con)\b", rest)),
    }
    for label, key in [
        ("nha xuat ban", "publisher"),
        ("chuyen nganh", "subject"),
        ("tac gia", "author"),
    ]:
        if label + " " in rest and (key != "author" or "cua tac gia " in rest):
            filters[key] = segment(rest.split(label + " ", 1)[1])
    if topic == "cua" and (filters.get("author") or filters.get("publisher") or filters.get("subject")):
        topic = ""
    topic = (
        warehouse
        or topic
        or filters.get("subject")
        or filters.get("author")
        or filters.get("publisher")
    )
    if not topic:
        return result(
            "Bạn muốn tìm sách về chủ đề nào để mình lọc theo các điều kiện trên?",
            "clarify",
        )
    kind = (
        "digital"
        if material == "ebook" or re.search(r"\b(?:sach|tai lieu) dien tu\b", q)
        else "books"
        if "giay" in rest
        else "all"
    )
    rows, _ = search_books_with_status(state, topic, kind)
    candidates = filter_records(state, rows, filters)
    rows = [
        b
        for b in candidates
        if (not low or b.get("year", "") >= low)
        and (not high or b.get("year") and b["year"] <= high)
    ]
    rows = _distinct(rerank(topic, rows, beginner, "uu tien" in rest, major), limit)
    if (
        not rows
        and low
        and re.search(
            r"\buu tien (?:sach )?(?:moi )?(?:xuat ban )?tu (?:nam )?\d{4}", rest
        )
    ):
        alternatives = [b for b in candidates if b.get("year") and b["year"] < low]
        if alternatives:
            older = _distinct(rerank(topic, alternatives, beginner, True, major), limit)
            return _present(
                state,
                older,
                f"Chưa thấy tài liệu đủ điều kiện từ năm {low}. Nếu bạn chấp nhận ấn bản cũ hơn, các tài liệu sau đáp ứng những bộ lọc còn lại.",
                [b["id"] for b in older],
                beginner=beginner,
            )
    if not rows:
        return result(
            "Chưa thấy biểu ghi đủ dữ liệu đáp ứng tất cả điều kiện. Bạn có thể bỏ bớt bộ lọc hoặc mở rộng khoảng năm.",
            "not_found",
            mode="catalog",
        )
    labels = [{"viet": "tiếng Việt", "anh": "tiếng Anh"}.get(language),
              f"từ năm {low}" if low else "", f"đến năm {high}" if high else "",
              "còn bản theo kho website" if filters["available"] else "",
              {"digital": "tài liệu số", "books": "bản in"}.get(kind)]
    applied = ", ".join(filter(None, labels))
    intro = f"Hiển thị {len(rows)} tài liệu đáp ứng các điều kiện đã nêu" + (f" ({applied})." if applied else ".")
    if warehouse:
        intro = "Các biểu ghi sau đề cập cả bố trí kho (warehouse layout) và soạn hàng (order picking)."
    return _present(state, rows, intro, [b["id"] for b in rows], beginner=beginner)
