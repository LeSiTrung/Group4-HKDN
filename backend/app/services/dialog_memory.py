"""Bounded conversational references. Never feed profile notes to a model or transaction."""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .advanced_search import advanced_answer
from .assistant import (
    HOURS_DAY,
    MAX_MODEL_MESSAGE_CHARS,
    _campus_query,
    asks_library_hours,
    book_metadata,
    is_courtesy,
    requested_campuses,
    result,
)
from .catalog import (
    book_attributes,
    book_position,
    public_book,
    public_books_by_ids,
    search_local,
)
from .knowledge import today
from .rag_service import normalize

Id = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=120, pattern=r"^[^\r\n]*$")
]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(default=False, strict=True)
    major: Label = ""
    interests: Label = ""
    thesis: Label = ""
    code: Label = ""
    goal: Label = ""
    projects: list[Label] = Field(default_factory=list, max_length=6)
    pins: list[Label] = Field(default_factory=list, max_length=10)
    favorite_ids: list[Id] = Field(default_factory=list, max_length=20)
    expires: date | None = None

    def public_fields(self):
        return self.model_dump(
            exclude={"goal", "projects", "pins", "favorite_ids", "expires"}
        ) | self.model_dump(exclude_defaults=True)


class Shelf(BaseModel):
    topic: Label
    ids: list[Id] = Field(min_length=1, max_length=5)
    selected: Id | None = None


class Summary(BaseModel):
    shelves: list[Shelf] = Field(default_factory=list, max_length=8)
    first_ids: list[Id] = Field(default_factory=list, max_length=5)
    active: Literal["books", "hours", "other"] = "other"
    campus: Literal["1", "2", "3"] | None = None
    day: Label = ""
    services: list[
        Literal["Gia hạn", "Mượn trả", "Phí quá hạn", "Tài khoản", "Tra cứu OPAC"]
    ] = Field(default_factory=list, max_length=5)
    thesis: Label = ""
    code: Label = ""


def profile_for(db, user_id, *, prune: bool = True):
    row = db.execute(
        "SELECT profile FROM reader_memory WHERE user_id=?", (user_id,)
    ).fetchone()
    profile = Profile.model_validate_json(row[0]) if row else Profile()
    if profile.expires and profile.expires < today():
        if prune:
            db.execute(
                "DELETE FROM reader_memory WHERE user_id=? AND profile=?", (user_id, row[0])
            )
        return Profile()
    return profile


_RECAP = re.compile(
    r"(?:hay )?(?:tom tat|nhac lai)(?: giup (?:toi|minh|em))? (?:cuoc (?:tro chuyen|hoi thoai)|nhung gi (?:toi|minh|em) da hoi)(?: nay)?"
)
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)\)")
_RAW_SCHEME_RE = re.compile(r"https?://", re.IGNORECASE)


def _safe_echo(value: str) -> str:
    """Prevent untrusted user memory fields from rendering clickable links in assistant replies."""
    text = str(value or "")
    for _ in range(8):
        updated = _MARKDOWN_LINK_RE.sub(lambda match: match.group(1), text)
        updated = _RAW_SCHEME_RE.sub(" ", updated)
        if updated == text:
            break
        text = updated
    text = text.replace("://", " : // ")
    return text.replace("[", "(").replace("]", ")")


def _recap(state, summary):
    lines = []
    ids = [bid for shelf in summary.shelves for bid in shelf.ids]
    available = public_books_by_ids(state.db, ids)
    for shelf in summary.shelves:
        selected = (
            available.get(shelf.selected) if shelf.selected in shelf.ids else None
        )
        if selected:
            lines.append("Sách đã chọn — " + selected["title"])
        else:
            titles = [available[i]["title"] for i in shelf.ids if i in available]
            if titles:
                lines.append("Danh sách đã xem — " + " · ".join(titles[:2]))
    if summary.services:
        lines.append("Dịch vụ đã hỏi — " + ", ".join(summary.services))
    if summary.campus:
        lines.append("Đã hỏi lịch phục vụ cơ sở " + summary.campus)
    if summary.thesis:
        lines.append("Đề tài — " + _safe_echo(summary.thesis))
    if summary.code:
        lines.append("Mã đề tài — " + _safe_echo(summary.code))
    if not lines:
        return result(
            "Chưa có sách, dịch vụ hoặc đề tài để tóm tắt trong cuộc trò chuyện này.",
            "clarify",
        )
    return result(
        "Các nội dung mình còn ghi nhận trong cuộc trò chuyện này\n\n• "
        + "\n• ".join(lines)
    )


def _personal(text, q, summary, profile):
    code = re.search(
        r"\bmã đề tài(?: của (?:tôi|mình|em))? là ([a-z0-9_-]{2,32})(?=[.!?,\s]|$)",
        text,
        re.IGNORECASE,
    )
    thesis = re.search(
        r"\b(?:làm|viết) (?:khóa luận|khoá luận|đồ án) về ([^.!?;\n]{2,120})(?=[.!?;\n]|$)",
        text,
        re.IGNORECASE,
    )
    if (code or thesis) and re.search(r"\b(?:hay nho|ghi nho|nho giup|hay luu)\b", q):
        if thesis:
            cleaned_thesis = _safe_echo(thesis[1].strip())[:120]
            summary.thesis = cleaned_thesis
            summary.code = ""
        if code and code[1].lower() not in ("gi", "bao"):
            summary.code = code[1]
        return result(
            "Mình đã ghi nhận trong cuộc trò chuyện này. Để dùng ở cuộc trò chuyện khác, hãy lưu trong Tài khoản → Trí nhớ cá nhân."
        )
    if re.fullmatch(
        r"(?:hay )?(?:quen|xoa) (?:ma )?de tai(?: cua (?:toi|minh|em))?", q
    ):
        summary.thesis = summary.code = ""
        return result(
            "Đã bỏ đề tài khỏi tóm tắt cuộc trò chuyện. Tin nhắn cũ và hồ sơ trong Tài khoản vẫn giữ nguyên."
        )
    if re.search(r"\b(?:gi|nao|bao nhieu|nhac lai|con nho)\b", q) and re.search(
        r"\b(?:cua (?:toi|minh|em)|(?:toi|minh|em) (?:dang |vua )?(?:hoc|lam|noi|quan tam|thich))\b",
        q,
    ):
        for pattern, key, label in (
            (r"ma de tai", "code", "Mã đề tài"),
            (r"de tai|khoa luan|do an", "thesis", "Đề tài"),
            (r"nganh", "major", "Ngành học"),
            (r"so thich|quan tam", "interests", "Chủ đề quan tâm"),
        ):
            if (
                re.search(r"\b(?:" + pattern + r")\b", q)
                and re.search(r"\b(?:toi|minh|em)\b", q)
                and not re.search(r"\b(?:tim|goi y|sach|muon|tra cuu|nguoi khac)\b", q)
            ):
                value = getattr(summary, key, "") or (
                    getattr(profile, key, "") if profile.enabled else ""
                )
                if value:
                    return result(f"{label} bạn đã cung cấp là {_safe_echo(value)}.")
                return result(
                    "Mình chưa có thông tin này. Bạn có thể cập nhật trong Tài khoản → Trí nhớ cá nhân.",
                    "clarify",
                )
    return None


def _recall_book(state, q, summary):
    explicit = explicit_return(q)
    attrs = book_attributes(q)
    if "availability" in attrs or re.search(
        r"\b(?:muon|tra sach|gia han|dat truoc)\b", q
    ):
        return None
    if not explicit and (
        summary.active != "books"
        or not attrs
        or not re.fullmatch(
            r"(?:(?:vay|the|con|cuon|quyen|sach|nay|do|ay|tai lieu) )*"
            r"(?:xuat ban nam nao|nam xuat ban|tac gia|do ai viet|ai viet|isbn|tom tat|tac gia la ai)",
            q,
        )
    ):
        return None
    shelves = summary.shelves
    if not shelves or not (attrs or re.search(r"\b(?:sach|cuon|quyen|tai lieu)\b", q)):
        return None
    named = [s for s in shelves if s.topic and f" {s.topic} " in f" {q} "]
    if named:
        shelf = max(named, key=lambda s: len(s.topic))
    elif re.search(r"\b(?:luc dau|ban dau)\b", q):
        shelf = next((s for s in shelves if s.ids == summary.first_ids), None)
        if not shelf:
            return result(
                "Danh sách đầu không còn trong tóm tắt. Bạn cho mình biết lại nhan đề nhé.",
                "clarify",
            )
    else:
        if re.search(
            r"\b(?:cuon|sach|quyen) (?!thu |luc |truoc |do |nay |dau |so )\w+ thu ", q
        ):
            return result(
                "Mình chưa xác định được danh sách bạn muốn quay lại. Hãy cho mình biết tên sách.",
                "clarify",
            )
        shelf = shelves[0]
    pos = book_position(q)
    if not pos:
        ordinal = re.search(r"\bthu (nhat|hai|ba|tu|nam|[1-5])\b", q)
        if ordinal:
            pos = book_position("cuon thu " + ordinal[1])
    chosen = shelf.ids[pos - 1] if pos and 1 <= pos <= len(shelf.ids) else None
    if pos is None:
        chosen = shelf.selected if shelf.selected in shelf.ids else None
    book = public_book(state.db, chosen) if chosen else None
    if not book:
        return result(
            "Bạn hãy chọn lại thứ tự hoặc nhan đề sách để mình kiểm tra đúng tài liệu đang công bố.",
            "clarify",
        )
    if attrs:
        answer, status, sources = book_metadata(book, attrs)
    else:
        answer, status, sources = f"Bạn đã chọn “{book['title']}”.", "answered", []
    return {
        **result(answer, status, sources, mode="catalog"),
        "books": [book],
        "list_book_ids": shelf.ids,
        "context_query": "Tìm sách " + shelf.topic,
    }


def resolve(state, text, history, summary, profile):
    """Return a direct answer or a narrowed question for the normal retrieval path."""
    if len(text) > MAX_MODEL_MESSAGE_CHARS:
        return None, text
    q = normalize(text)
    if _RECAP.fullmatch(q):
        return _recap(state, summary), text
    # Resolve before updating the summary so the next weekday keeps the same campus.
    _hours_cue = asks_library_hours(q) or bool(
        re.search(r"\b(?:mo cua|dong cua|con mo|co mo|mo khong|mo chua|phuc vu|lam viec)\b", q)
    )
    if (_hours_cue and requested_campuses(_campus_query(text)) == set()
            and re.search(r"\b(?:o do|cho do|tai do|co so do|ben do)\b", q)):
        for turn in reversed((history or [])[-8:]):
            if turn['role'] != 'user':
                continue
            previous = normalize(turn['content'])
            if is_courtesy(previous):
                continue
            branches = requested_campuses(_campus_query(turn['content']))
            if branches and len(branches) == 1:
                return None, f"Thư viện cơ sở {next(iter(branches))} {text}"
            break
        if summary.active == "hours" and summary.campus:
            return None, f"Thư viện cơ sở {summary.campus} {text}"
        return result("Bạn muốn xem giờ phục vụ ở cơ sở 1, 2 hay 3?", "clarify"), text
    advanced = advanced_answer(state, text, history, summary)
    if advanced:
        return advanced, text
    if re.fullmatch(
        r"(?:nhac lai |xem |cho toi xem )?(?:muc tieu hoc tap|ghi chu da ghim|cac de tai|sach da ghim|tri nho ca nhan)(?: cua toi)?(?: la gi)?",
        q,
    ):
        if not profile.enabled:
            return result(
                "Trí nhớ cá nhân đang tắt. Bạn có thể bật trong Tài khoản.", "clarify"
            ), text
        values = [
            ("Mục tiêu", _safe_echo(profile.goal)),
            ("Ngành", _safe_echo(profile.major)),
            ("Quan tâm", _safe_echo(profile.interests)),
            ("Đề tài", _safe_echo(profile.thesis)),
            ("Mã đề tài", _safe_echo(profile.code)),
            ("Các đề tài", " · ".join(_safe_echo(item) for item in profile.projects)),
            ("Ghi chú", " · ".join(_safe_echo(item) for item in profile.pins)),
        ]
        books = public_books_by_ids(state.db, profile.favorite_ids)
        values.append(("Sách đã ghim", " · ".join(b["title"] for b in books.values())))
        labels = {
            "muc tieu hoc tap": "Mục tiêu",
            "ghi chu da ghim": "Ghi chú",
            "cac de tai": "Các đề tài",
            "sach da ghim": "Sách đã ghim",
        }
        target = next((v for k, v in labels.items() if k in q), None)
        lines = [f"{k} — {v}" for k, v in values if v and (not target or k == target)]
        return result("\n".join(lines) or "Chưa có thông tin đã lưu cho mục này."), text
    active_profile = profile if profile.enabled else Profile()
    project = re.fullmatch(r"(?:tim|goi y) sach cho de tai (?:thu |so )?([1-6])", q)
    if project and int(project[1]) > len(active_profile.projects):
        return result("Chưa có đề tài ở vị trí này trong hồ sơ.", "clarify"), text
    personal = _personal(text, q, summary, active_profile)
    if personal:
        return personal, text
    if project or re.fullmatch(
        r"(?:hay )?(?:goi y|tim) (?:sach|tai lieu) (?:theo|cho|ve|phu hop voi) (?:nganh(?: hoc)?|so thich|de tai|muc tieu hoc tap) cua (?:toi|minh|em)",
        q,
    ):
        topic = (
            active_profile.projects[int(project[1]) - 1]
            if project
            else active_profile.goal
            if "muc tieu" in q
            else (summary.thesis or active_profile.thesis)
            if "de tai" in q
            else active_profile.major
            if "nganh" in q
            else active_profile.interests
        )
        if topic:
            books = search_local(state.db, topic)[:5]
            if not books:
                return result(
                    "Chưa thấy sách phù hợp với thông tin bạn đã lưu. Hãy thử từ khóa cụ thể hơn.",
                    "not_found",
                ), text
            return {
                **result(
                    f"Mình đã dùng chủ đề “{_safe_echo(topic)}” bạn cung cấp để tra cứu.",
                    mode="catalog",
                ),
                "books": books,
                "list_book_ids": [b["id"] for b in books],
            }, text
        return result(
            "Bạn muốn tìm sách theo chủ đề nào? Bạn có thể lưu chủ đề trong Tài khoản.",
            "clarify",
        ), text
    if (
        summary.active == "hours"
        and re.fullmatch(
            r"(?:(?:con|vay|the) )?(?:(?:"
            + HOURS_DAY
            + r"|hom nay|ngay mai) )?(?:luc )?(?:\d{1,2} (?:gio|h) )?"
            r"(?:co mo(?: cua)? khong|thi sao|co phuc vu khong)",
            q,
        )
        and re.search(r"\b(?:thu|chu nhat|gio|hom nay|ngay mai|h)\b", q)
    ):
        branch = f" cơ sở {summary.campus}" if summary.campus else ""
        day = (
            ""
            if re.search(r"\b(?:" + HOURS_DAY + r"|hom nay|ngay mai)\b", q)
            else summary.day
        )
        return None, "Thư viện" + branch + " mở cửa " + day + " " + text
    if (
        re.search(r"\btra tre\b", q)
        and "bao nhieu tien" in q
        and len(q.split()) <= 10
        and not re.search(r"\d", q)
        and not re.search(
            r"\b(?:so sanh|doi chieu|tung muc|moi muc|tuong ung|hai muc|ca hai|lien thu vien|mltv)\b",
            q,
        )
    ):
        return None, "Phí quá hạn là bao nhiêu?"
    if not history or explicit_return(q) or not any(t.get("book_ids") for t in history):
        return _recall_book(state, q, summary), text
    return None, text


def explicit_return(q):
    return bool(
        re.search(
            r"\b(?:quay lai|tro lai|luc dau|ban dau|truoc do|luc nay|da tim)\b", q
        )
    )


def update(summary, question, reply):
    q = normalize(question[:1000])
    if _RECAP.fullmatch(q):
        return
    for pattern, label in (
        ("gia han", "Gia hạn"),
        ("muon sach|tra sach", "Mượn trả"),
        ("qua han|tra tre", "Phí quá hạn"),
        ("mat khau|dang nhap", "Tài khoản"),
        ("opac", "Tra cứu OPAC"),
    ):
        if re.search(r"\b(?:" + pattern + r")\b", q) and label not in summary.services:
            summary.services = [label, *summary.services[:4]]
    ids = [
        b["id"]
        for b in (reply.get("books") or [])[:5]
        if isinstance(b.get("id"), int) and not isinstance(b.get("id"), bool) and b["id"] > 0
    ]
    if ids and reply.get("mode") == "catalog":
        raw_pool = reply.get("list_book_ids") or ids
        pool = [
            x
            for x in raw_pool
            if isinstance(x, int) and not isinstance(x, bool) and x > 0
        ][:5] or ids
        previous = next(
            (
                s
                for s in summary.shelves
                if s.ids == pool
                or (
                    len(ids) == 1
                    and ids[0] in s.ids
                    and not q.startswith(("tim ", "goi y "))
                )
            ),
            None,
        )
        if previous:
            summary.shelves.remove(previous)
            shelf = previous
        else:
            topic = re.sub(
                r"^(?:tim |goi y |cho toi |sach |tai lieu |ve |theo nhan de )+", "", q
            )
            shelf = Shelf(topic=topic[:120], ids=pool)
        shelf.selected = ids[0] if len(ids) == 1 else None
        if not summary.first_ids:
            summary.first_ids = shelf.ids
        summary.shelves = [shelf, *summary.shelves[:7]]
        summary.active = "books"
    elif asks_library_hours(q) or (
        summary.active == "hours"
        and re.search(r"\b(?:co so|thu|chu nhat|mo cua|gio)\b", q)
    ):
        branches = requested_campuses(_campus_query(question[:1000]))
        if branches and len(branches) == 1:
            summary.campus = next(iter(branches))
        elif branches or summary.active != "hours":
            summary.campus = None
        day = re.search(r"\b(?:" + HOURS_DAY + r"|hom nay|ngay mai)\b", q)
        if day:
            summary.day = day[0]
        summary.active = "hours"
    elif not is_courtesy(q):
        summary.active = "other"
