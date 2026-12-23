"""Bounded conversational references. Never feed profile notes to a model or transaction."""

import re
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from .advanced_search import advanced_answer
from .asked_subject import books_in_language
from .assistant import MAX_MODEL_MESSAGE_CHARS
from .book_replies import book_metadata
from .catalog import (
    book_attributes,
    book_position,
    public_book,
    public_books_by_ids,
    search_local,
)
from .knowledge import today
from .opening_hours import (
    HOURS_DAY,
    asks_library_hours,
    campus_query,
    requested_campuses,
)
from .rag_service import normalize
from .replies import is_courtesy, result

MAX_ID = 9223372036854775807
MAX_LABEL_CHARS = 120
MAX_SHELVES = 8
MAX_SHELF_IDS = 5
MAX_FIRST_IDS = 5
MAX_SERVICES = 5
MAX_PROFILE_PROJECTS = 6
MAX_PROFILE_PINS = 10
MAX_PROFILE_FAVORITES = 20
MAX_PROFILE_JSON_CHARS = 16384
MAX_SAFE_ECHO_INPUT_CHARS = 4096
MAX_SAFE_ECHO_CHARS = 240
MAX_HISTORY_SCAN = 40
MAX_HISTORY_HOURS_LOOKBACK = 8
MAX_TURN_CHARS = 1000
MAX_RAW_POOL_SCAN = 50

Id = Annotated[int, Field(strict=True, gt=0, le=MAX_ID)]
Label = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=MAX_LABEL_CHARS, pattern=r"^[^\r\n]*$"
    ),
]
ServiceLabel = Literal[
    "Gia hạn", "Mượn trả", "Phí quá hạn", "Tài khoản", "Tra cứu OPAC"
]
_SERVICE_LABELS = frozenset(
    ("Gia hạn", "Mượn trả", "Phí quá hạn", "Tài khoản", "Tra cứu OPAC")
)
_CONTROL_WS_RE = re.compile(r"[\r\n\t\x00-\x1f\x7f]+")


def _is_valid_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_ID


def _clean_label(value: object, *, max_length: int = MAX_LABEL_CHARS) -> str:
    text = _CONTROL_WS_RE.sub(" ", str(value or "")).strip()
    return text[:max_length].strip()


def _extract_ids(
    values, *, limit: int = MAX_SHELF_IDS, scan_limit: int = MAX_RAW_POOL_SCAN
) -> list[int]:
    if not isinstance(values, (list, tuple)):
        return []
    out: list[int] = []
    seen: set[int] = set()
    for idx, item in enumerate(values):
        if idx >= scan_limit:
            break
        if _is_valid_id(item) and item not in seen:
            seen.add(item)
            out.append(item)
            if len(out) >= limit:
                break
    return out


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(default=False, strict=True)
    major: Label = ""
    interests: Label = ""
    thesis: Label = ""
    code: Label = ""
    goal: Label = ""
    projects: list[Label] = Field(default_factory=list, max_length=MAX_PROFILE_PROJECTS)
    pins: list[Label] = Field(default_factory=list, max_length=MAX_PROFILE_PINS)
    favorite_ids: list[Id] = Field(default_factory=list, max_length=MAX_PROFILE_FAVORITES)
    expires: date | None = None

    @model_validator(mode="after")
    def _dedupe_favorites(self):
        if self.favorite_ids:
            deduped = list(dict.fromkeys(self.favorite_ids))
            if len(deduped) != len(self.favorite_ids):
                self.favorite_ids = deduped
        return self

    def public_fields(self):
        return self.model_dump(
            exclude={"goal", "projects", "pins", "favorite_ids", "expires"}
        ) | self.model_dump(exclude_defaults=True)


class Shelf(BaseModel):
    topic: Label
    ids: list[Id] = Field(min_length=1, max_length=MAX_SHELF_IDS)
    selected: Id | None = None

    @model_validator(mode="after")
    def _normalize_shelf(self):
        deduped = list(dict.fromkeys(self.ids))
        if len(deduped) != len(self.ids):
            self.ids = deduped
        if self.selected is not None and self.selected not in self.ids:
            self.selected = None
        return self


class Summary(BaseModel):
    shelves: list[Shelf] = Field(default_factory=list, max_length=MAX_SHELVES)
    first_ids: list[Id] = Field(default_factory=list, max_length=MAX_FIRST_IDS)
    active: Literal["books", "hours", "other"] = "other"
    campus: Literal["1", "2", "3"] | None = None
    day: Label = ""
    services: list[ServiceLabel] = Field(default_factory=list, max_length=MAX_SERVICES)
    thesis: Label = ""
    code: Label = ""

    @model_validator(mode="after")
    def _normalize_summary(self):
        if self.first_ids:
            deduped_first = list(dict.fromkeys(self.first_ids))
            if len(deduped_first) != len(self.first_ids):
                self.first_ids = deduped_first
        if self.services:
            deduped_services = list(dict.fromkeys(self.services))
            if len(deduped_services) != len(self.services):
                self.services = deduped_services
        return self


_EMPTY_PROFILE = Profile()


def compact_summary(
    summary: Summary | None, *, max_shelves: int = MAX_SHELVES
) -> Summary:
    """Return a strictly bounded, sanitized copy of a dialog Summary with no aliased lists."""
    if not isinstance(summary, Summary):
        return Summary()
    shelf_limit = max(0, min(int(max_shelves), MAX_SHELVES))
    shelves: list[Shelf] = []
    raw_shelves = summary.shelves if isinstance(summary.shelves, (list, tuple)) else ()
    for shelf in raw_shelves[:shelf_limit]:
        if not isinstance(shelf, Shelf):
            continue
        ids = _extract_ids(shelf.ids, limit=MAX_SHELF_IDS)
        if not ids:
            continue
        selected = (
            shelf.selected
            if _is_valid_id(shelf.selected) and shelf.selected in ids
            else None
        )
        shelves.append(
            Shelf(topic=_clean_label(shelf.topic), ids=ids, selected=selected)
        )
    first_ids = _extract_ids(summary.first_ids, limit=MAX_FIRST_IDS)
    active = summary.active if summary.active in ("books", "hours", "other") else "other"
    campus = summary.campus if summary.campus in ("1", "2", "3") else None
    raw_services = summary.services if isinstance(summary.services, (list, tuple)) else ()
    services: list[ServiceLabel] = []
    seen_services: set[str] = set()
    for item in raw_services[:MAX_RAW_POOL_SCAN]:
        if item in _SERVICE_LABELS and item not in seen_services:
            seen_services.add(item)
            services.append(item)
            if len(services) >= MAX_SERVICES:
                break
    return Summary(
        shelves=shelves,
        first_ids=first_ids,
        active=active,
        campus=campus,
        day=_clean_label(summary.day),
        services=services,
        thesis=_clean_label(summary.thesis),
        code=_clean_label(summary.code),
    )


def decode_profile(raw) -> Profile:
    if not isinstance(raw, (str, bytes, bytearray)) or len(raw) > MAX_PROFILE_JSON_CHARS:
        return Profile()
    try:
        return Profile.model_validate_json(raw)
    except (ValidationError, ValueError):
        return Profile()


def profile_for(db, user_id, *, prune: bool = True):
    row = db.execute(
        "SELECT profile FROM reader_memory WHERE user_id=?", (user_id,)
    ).fetchone()
    if not row:
        return Profile()
    raw = row[0]
    profile = decode_profile(raw)
    if profile.expires and profile.expires < today():
        if prune:
            db.execute(
                "DELETE FROM reader_memory WHERE user_id=? AND profile=?", (user_id, raw)
            )
        return Profile()
    return profile


_RECAP = re.compile(
    r"(?:hay )?(?:tom tat|nhac lai)(?: giup (?:toi|minh|em))? (?:cuoc (?:tro chuyen|hoi thoai)|nhung gi (?:toi|minh|em) da hoi)(?: nay)?"
)
_MARKDOWN_LINK_RE = re.compile(r"\[([^\[\]\n]*)\]\(([^()\s]+)\)")
_RAW_SCHEME_RE = re.compile(r"(?:https?|ftp|file)://", re.IGNORECASE)
_CODE_RE = re.compile(
    r"\bmã đề tài(?: của (?:tôi|mình|em))? là ([a-z0-9_-]{2,32})(?=[.!?,\s]|$)",
    re.IGNORECASE,
)
_THESIS_RE = re.compile(
    r"\b(?:làm|viết) (?:khóa luận|khoá luận|đồ án) về ([^.!?;\n]{2,120})(?=[.!?;\n]|$)",
    re.IGNORECASE,
)
_REMEMBER_CUE = re.compile(r"\b(?:hay nho|ghi nho|nho giup|hay luu)\b")
_FORGET_THESIS_RE = re.compile(
    r"(?:hay )?(?:quen|xoa) (?:ma )?de tai(?: cua (?:toi|minh|em))?"
)
_ASK_PERSONAL_CUE = re.compile(r"\b(?:gi|nao|bao nhieu|nhac lai|con nho)\b")
_SELF_REF_CUE = re.compile(
    r"\b(?:cua (?:toi|minh|em)|(?:toi|minh|em) (?:dang |vua )?(?:hoc|lam|noi|quan tam|thich))\b"
)
_SELF_PRONOUN_RE = re.compile(r"\b(?:toi|minh|em)\b")
_NON_PERSONAL_SEARCH_RE = re.compile(
    r"\b(?:tim|goi y|sach|muon|tra cuu|nguoi khac|tham khao|tai lieu|(?:thi|nen|can) (?:doc|xem|nop|lam|trinh bay)|o dau|the nao|bao gio|khi nao)\b"
)
_PERSONAL_FIELDS = (
    (re.compile(r"\b(?:ma de tai)\b"), "code", "Mã đề tài"),
    (re.compile(r"\b(?:de tai|khoa luan|do an)\b"), "thesis", "Đề tài"),
    (re.compile(r"\b(?:nganh)\b"), "major", "Ngành học"),
    (re.compile(r"\b(?:so thich|quan tam)\b"), "interests", "Chủ đề quan tâm"),
)
_CIRCULATION_CUE_RE = re.compile(r"\b(?:muon|tra sach|gia han|dat truoc)\b")
_IMPLICIT_BOOK_ATTR_RE = re.compile(
    r"(?:(?:vay|the|con|cuon|quyen|sach|nay|do|ay|tai lieu) )*"
    r"(?:xuat ban nam nao|nam xuat ban|tac gia|do ai viet|ai viet|isbn|tom tat|tac gia la ai)"
)
_BOOK_WORD_RE = re.compile(r"\b(?:sach|cuon|quyen|tai lieu)\b")
_INITIAL_LIST_RE = re.compile(r"\b(?:luc dau|ban dau)\b")
_UNKNOWN_NAMED_SHELF_RE = re.compile(
    r"\b(?:cuon|sach|quyen) (?!thu |luc |truoc |do |nay |dau |so )\w+ thu "
)
_ORDINAL_RE = re.compile(r"\bthu (nhat|hai|ba|tu|nam|[1-5])\b")
_HOURS_CUE_RE = re.compile(
    r"\b(?:mo cua|dong cua|con mo|co mo|mo khong|mo chua|phuc vu|lam viec)\b"
)
_THERE_CUE_RE = re.compile(r"\b(?:o do|cho do|tai do|co so do|ben do)\b")
_PROFILE_VIEW_RE = re.compile(
    r"(?:nhac lai |xem |cho toi xem )?(?:muc tieu hoc tap|ghi chu da ghim|cac de tai|sach da ghim|tri nho ca nhan)(?: cua toi)?(?: la gi)?"
)
_PROJECT_SEARCH_RE = re.compile(r"(?:tim|goi y) sach cho de tai (?:thu |so )?([1-6])")
_PROFILE_SEARCH_RE = re.compile(
    r"(?:hay )?(?:goi y|tim) (?:sach|tai lieu) (?:theo|cho|ve|phu hop voi) (?:nganh(?: hoc)?|so thich|de tai|muc tieu hoc tap) cua (?:toi|minh|em)"
)
_HOURS_FOLLOWUP_RE = re.compile(
    r"(?:(?:con|vay|the) )?(?:(?:"
    + HOURS_DAY
    + r"|hom nay|ngay mai) )?(?:luc )?(?:\d{1,2} (?:gio|h) )?"
    r"(?:co mo(?: cua)? khong|thi sao|co phuc vu khong)"
)
_HOURS_TIME_HINT_RE = re.compile(r"\b(?:thu|chu nhat|gio|hom nay|ngay mai|h)\b")
_HOURS_DAY_RE = re.compile(r"\b(?:" + HOURS_DAY + r"|hom nay|ngay mai)\b")
_LATE_FEE_RE = re.compile(r"\btra tre\b")
_DIGIT_RE = re.compile(r"\d")
_LATE_FEE_EXCLUDE_RE = re.compile(
    r"\b(?:so sanh|doi chieu|tung muc|moi muc|tuong ung|hai muc|ca hai|lien thu vien|mltv)\b"
)
_EXPLICIT_RETURN_RE = re.compile(
    r"\b(?:quay lai|tro lai|luc dau|ban dau|truoc do|luc nay|da tim)\b"
)
_SERVICE_PATTERNS: tuple[tuple[re.Pattern[str], ServiceLabel], ...] = (
    (re.compile(r"\b(?:gia han)\b"), "Gia hạn"),
    (re.compile(r"\b(?:muon sach|tra sach)\b"), "Mượn trả"),
    (re.compile(r"\b(?:qua han|tra tre)\b"), "Phí quá hạn"),
    (re.compile(r"\b(?:mat khau|dang nhap)\b"), "Tài khoản"),
    (re.compile(r"\b(?:opac)\b"), "Tra cứu OPAC"),
)
_TOPIC_PREFIX_RE = re.compile(
    r"^(?:tim |goi y |cho toi |sach |tai lieu |ve |theo nhan de )+"
)
_HOURS_CONTEXT_RE = re.compile(r"\b(?:co so|thu|chu nhat|mo cua|gio)\b")
_PROFILE_LABELS = {
    "muc tieu hoc tap": "Mục tiêu",
    "ghi chu da ghim": "Ghi chú",
    "cac de tai": "Các đề tài",
    "sach da ghim": "Sách đã ghim",
}


def _safe_echo(value: str, *, max_length: int = MAX_SAFE_ECHO_CHARS) -> str:
    """Prevent untrusted user memory fields from rendering clickable links in assistant replies."""
    text = str(value or "")
    if len(text) > MAX_SAFE_ECHO_INPUT_CHARS:
        text = text[:MAX_SAFE_ECHO_INPUT_CHARS]
    text = _CONTROL_WS_RE.sub(" ", text)
    for _ in range(8):
        updated = _MARKDOWN_LINK_RE.sub(lambda match: match.group(1), text)
        if updated == text:
            break
        text = updated
    for _ in range(8):
        updated = _RAW_SCHEME_RE.sub(" ", text)
        if updated == text:
            break
        text = updated
    text = text.replace("://", " : // ")
    text = text.replace("[", "(").replace("]", ")")
    if max_length > 0 and len(text) > max_length:
        text = text[:max_length].rstrip()
    return text


def _recap(state, summary):
    lines = []
    ids = list(dict.fromkeys(bid for shelf in summary.shelves for bid in shelf.ids))
    available = public_books_by_ids(state.db, ids) if ids else {}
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
    if _REMEMBER_CUE.search(q):
        code = _CODE_RE.search(text)
        thesis = _THESIS_RE.search(text)
        if code or thesis:
            if thesis:
                cleaned_thesis = _clean_label(_safe_echo(thesis[1]))
                if cleaned_thesis:
                    summary.thesis = cleaned_thesis
                    summary.code = ""
            if code and code[1].lower() not in ("gi", "bao"):
                summary.code = _clean_label(code[1])
            return result(
                "Mình đã ghi nhận trong cuộc trò chuyện này. Để dùng ở cuộc trò chuyện khác, hãy lưu trong Tài khoản → Trí nhớ cá nhân."
            )
    if _FORGET_THESIS_RE.fullmatch(q):
        summary.thesis = summary.code = ""
        return result(
            "Đã bỏ đề tài khỏi tóm tắt cuộc trò chuyện. Tin nhắn cũ và hồ sơ trong Tài khoản vẫn giữ nguyên."
        )
    if _ASK_PERSONAL_CUE.search(q) and _SELF_REF_CUE.search(q):
        has_self = bool(_SELF_PRONOUN_RE.search(q))
        is_search = bool(_NON_PERSONAL_SEARCH_RE.search(q))
        if has_self and not is_search:
            for pattern, key, label in _PERSONAL_FIELDS:
                if pattern.search(q):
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
    if "availability" in attrs or _CIRCULATION_CUE_RE.search(q):
        return None
    if not explicit and (
        summary.active != "books"
        or not attrs
        or not _IMPLICIT_BOOK_ATTR_RE.fullmatch(q)
    ):
        return None
    shelves = summary.shelves
    if not shelves or not (attrs or _BOOK_WORD_RE.search(q)):
        return None
    named = [s for s in shelves if s.topic and f" {s.topic} " in f" {q} "]
    if named:
        shelf = max(named, key=lambda s: len(s.topic))
    elif _INITIAL_LIST_RE.search(q):
        shelf = next((s for s in shelves if s.ids == summary.first_ids), None)
        if not shelf:
            return result(
                "Danh sách đầu không còn trong tóm tắt. Bạn cho mình biết lại nhan đề nhé.",
                "clarify",
            )
    else:
        if _UNKNOWN_NAMED_SHELF_RE.search(q):
            return result(
                "Mình chưa xác định được danh sách bạn muốn quay lại. Hãy cho mình biết tên sách.",
                "clarify",
            )
        shelf = shelves[0]
    pos = book_position(q)
    if not pos:
        ordinal = _ORDINAL_RE.search(q)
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
        "list_book_ids": list(shelf.ids),
        "context_query": "Tìm sách " + shelf.topic,
    }


def resolve(state, text, history, summary, profile):
    """Return a direct answer or a narrowed question for the normal retrieval path."""
    if not isinstance(text, str) or len(text) > MAX_MODEL_MESSAGE_CHARS:
        return None, text
    if not isinstance(summary, Summary):
        summary = Summary()
    recent_history = (
        history[-MAX_HISTORY_SCAN:] if isinstance(history, (list, tuple)) else ()
    )
    q = normalize(text)
    if _RECAP.fullmatch(q):
        return _recap(state, summary), text
    # Resolve before updating the summary so the next weekday keeps the same campus.
    _hours_cue = asks_library_hours(q) or bool(_HOURS_CUE_RE.search(q))
    if (
        _hours_cue
        and requested_campuses(campus_query(text)) == set()
        and _THERE_CUE_RE.search(q)
    ):
        for turn in reversed(recent_history[-MAX_HISTORY_HOURS_LOOKBACK:]):
            if not isinstance(turn, dict) or turn.get("role") != "user":
                continue
            turn_content = str(turn.get("content") or "")[:MAX_TURN_CHARS]
            previous = normalize(turn_content)
            if is_courtesy(previous):
                continue
            branches = requested_campuses(campus_query(turn_content))
            if branches and len(branches) == 1:
                return None, f"Thư viện cơ sở {next(iter(branches))} {text}"
            break
        if summary.active == "hours" and summary.campus:
            return None, f"Thư viện cơ sở {summary.campus} {text}"
        return result("Bạn muốn xem giờ phục vụ ở cơ sở 1, 2 hay 3?", "clarify"), text
    # "Cho em 2 sách tiếng Anh về X" asks for the same as "tìm 2 cuốn sách tiếng Anh về X".
    advanced = advanced_answer(state, books_in_language(text) or text, recent_history, summary)
    if advanced:
        return advanced, text
    active_profile = (
        profile if isinstance(profile, Profile) and profile.enabled else _EMPTY_PROFILE
    )
    if _PROFILE_VIEW_RE.fullmatch(q):
        if not active_profile.enabled:
            return result(
                "Trí nhớ cá nhân đang tắt. Bạn có thể bật trong Tài khoản.", "clarify"
            ), text
        target = next((v for k, v in _PROFILE_LABELS.items() if k in q), None)
        values = [
            ("Mục tiêu", _safe_echo(active_profile.goal)),
            ("Ngành", _safe_echo(active_profile.major)),
            ("Quan tâm", _safe_echo(active_profile.interests)),
            ("Đề tài", _safe_echo(active_profile.thesis)),
            ("Mã đề tài", _safe_echo(active_profile.code)),
            ("Các đề tài", " · ".join(_safe_echo(item) for item in active_profile.projects)),
            ("Ghi chú", " · ".join(_safe_echo(item) for item in active_profile.pins)),
        ]
        if target in (None, "Sách đã ghim"):
            books = (
                public_books_by_ids(state.db, active_profile.favorite_ids)
                if active_profile.favorite_ids
                else {}
            )
            values.append(
                ("Sách đã ghim", " · ".join(b["title"] for b in books.values()))
            )
        lines = [f"{k} — {v}" for k, v in values if v and (not target or k == target)]
        return result("\n".join(lines) or "Chưa có thông tin đã lưu cho mục này."), text
    project = _PROJECT_SEARCH_RE.fullmatch(q)
    if project and int(project[1]) > len(active_profile.projects):
        return result("Chưa có đề tài ở vị trí này trong hồ sơ.", "clarify"), text
    personal = _personal(text, q, summary, active_profile)
    if personal:
        return personal, text
    if project or _PROFILE_SEARCH_RE.fullmatch(q):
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
        and _HOURS_FOLLOWUP_RE.fullmatch(q)
        and _HOURS_TIME_HINT_RE.search(q)
    ):
        branch = f" cơ sở {summary.campus}" if summary.campus else ""
        day = "" if _HOURS_DAY_RE.search(q) else summary.day
        return None, "Thư viện" + branch + " mở cửa " + day + " " + text
    if (
        _LATE_FEE_RE.search(q)
        and "bao nhieu tien" in q
        and len(q.split()) <= 10
        and not _DIGIT_RE.search(q)
        and not _LATE_FEE_EXCLUDE_RE.search(q)
    ):
        return None, "Phí quá hạn là bao nhiêu?"
    if (
        not recent_history
        or explicit_return(q)
        or not any(isinstance(t, dict) and t.get("book_ids") for t in recent_history)
    ):
        return _recall_book(state, q, summary), text
    return None, text


def explicit_return(q):
    return bool(_EXPLICIT_RETURN_RE.search(q))


def update(summary, question, reply):
    if not isinstance(summary, Summary) or not isinstance(reply, dict):
        return
    q_text = str(question or "")[:MAX_TURN_CHARS]
    q = normalize(q_text)
    if _RECAP.fullmatch(q):
        return
    for pattern, label in _SERVICE_PATTERNS:
        if pattern.search(q):
            summary.services = [
                label,
                *(s for s in summary.services if s != label),
            ][:MAX_SERVICES]
    raw_books = reply.get("books")
    ids: list[int] = []
    if isinstance(raw_books, (list, tuple)):
        seen_ids: set[int] = set()
        for book in raw_books[:MAX_RAW_POOL_SCAN]:
            if isinstance(book, dict):
                bid = book.get("id")
                if _is_valid_id(bid) and bid not in seen_ids:
                    seen_ids.add(bid)
                    ids.append(bid)
                    if len(ids) >= MAX_SHELF_IDS:
                        break
    if ids and reply.get("mode") == "catalog":
        pool = _extract_ids(reply.get("list_book_ids"), limit=MAX_SHELF_IDS) or ids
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
        selected = ids[0] if len(ids) == 1 else None
        if previous is not None:
            shelf = Shelf(
                topic=_clean_label(previous.topic),
                ids=list(previous.ids),
                selected=selected,
            )
            remaining = [s for s in summary.shelves if s is not previous]
        else:
            topic = _clean_label(_TOPIC_PREFIX_RE.sub("", q))
            shelf = Shelf(topic=topic, ids=list(pool), selected=selected)
            remaining = list(summary.shelves)
        if not summary.first_ids:
            summary.first_ids = list(shelf.ids)
        summary.shelves = [shelf, *remaining[: MAX_SHELVES - 1]]
        summary.active = "books"
    elif asks_library_hours(q) or (
        summary.active == "hours" and _HOURS_CONTEXT_RE.search(q)
    ):
        branches = requested_campuses(campus_query(q_text))
        if branches and len(branches) == 1:
            summary.campus = next(iter(branches))
        elif branches or summary.active != "hours":
            summary.campus = None
        day = _HOURS_DAY_RE.search(q)
        if day:
            summary.day = _clean_label(day[0])
        summary.active = "hours"
    elif not is_courtesy(q):
        summary.active = "other"
