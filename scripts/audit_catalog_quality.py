"""Strictly read-only catalog quality auditor for UTH Library metadata.

Supports local catalog JSON arrays/wrappers, OPAC listing JSONL, OPAC MARC
snapshots, DSpace item snapshots, LIC source manifests, and read-only SQLite
catalogs (opened via ``?mode=ro`` + ``PRAGMA query_only = ON``).

Makes zero network, socket, HTTP, or write calls against input sources.
Every check maps explicitly to the three engineering priorities:
1. SECURITY  - read-only guarantees, unsafe URL schemes/hosts, unescaped HTML entities.
2. ACCURACY  - duplicates, missing/invalid critical fields, malformed URLs,
               physical-vs-digital misclassification, encoding/mojibake errors.
3. SPEED     - duplicate bloat, missing filter fields, dirty/oversized text,
               and measured audit runtime.
"""

from __future__ import annotations

import argparse
import hashlib
import html.entities
import ipaddress
import json
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

TOOL_NAME = "audit_catalog_quality"
TOOL_VERSION = "1.0.0"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = REPO_ROOT / "data" / "faq" / "catalog.json"

ALLOWED_KINDS = frozenset({"books", "digital"})
OPAC_DIGITAL_CATEGORIES = frozenset({"32", "11-7"})
OPAC_PHYSICAL_CATEGORIES = frozenset({"1", "3", "9", "10", "23", "36"})
OPAC_ALL_CATEGORIES = OPAC_DIGITAL_CATEGORIES | OPAC_PHYSICAL_CATEGORIES

MIN_PLAUSIBLE_YEAR = 1450
SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}

# Field size limits aligned with backend/app/services/catalog.py BookInput.
BOOK_FIELD_LIMITS = {
    "title": 500,
    "author": 300,
    "subjects": 1000,
    "description": 8000,
    "source_url": 1000,
}

# Advisory prefixes filtered in backend/app/services/dspace_catalog.py.
_ADVISOR_PREFIX_RE = re.compile(
    r"^(?:gvhd|cbhd|nguoi huong dan|huong dan khoa hoc)(?:\s|:|$)",
    re.IGNORECASE,
)

_NONSPACING_MARKS: dict[int, None] | None = None


def _get_nonspacing_marks() -> dict[int, None]:
    global _NONSPACING_MARKS
    if _NONSPACING_MARKS is None:
        _NONSPACING_MARKS = dict.fromkeys(
            code
            for code in range(0x110000)
            if unicodedata.category(chr(code)) in ("Mn", "Cf")
        )
    return _NONSPACING_MARKS


def _build_vn_fast_translate() -> dict[int, str | None]:
    table: dict[int, str | None] = {}
    # Fold ASCII uppercase -> lowercase and non-alnum (except +, #, space) -> space.
    for code in range(128):
        ch = chr(code)
        if "A" <= ch <= "Z":
            table[code] = ch.lower()
        elif not (("a" <= ch <= "z") or ("0" <= ch <= "9") or ch in "+# "):
            table[code] = " "
    # Precomposed Vietnamese + common Latin letters directly to ASCII lowercase.
    vn_groups = (
        ("a", "àáảãạăằắẳẵặâầấẩẫậÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬ"),
        ("d", "đĐ"),
        ("e", "èéẻẽẹêềếểễệÈÉẺẼẸÊỀẾỂỄỆ"),
        ("i", "ìíỉĩịÌÍỈĨỊ"),
        ("o", "òóỏõọôồốổỗộơờớởỡợÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"),
        ("u", "ùúủũụưừứửữựÙÚỦŨỤƯỪỨỬỮỰ"),
        ("y", "ỳýỷỹỵỲÝỶỸỴ"),
    )
    for base, chars in vn_groups:
        for ch in chars:
            table[ord(ch)] = base
    # Delete combining diacritical marks (U+0300..U+036F) so NFD Vietnamese hits the fast path.
    for code in range(0x0300, 0x0370):
        table[code] = None
    # Common non-ASCII punctuation/whitespace mapped directly to space.
    for ch in "\u00a0\u2013\u2014\u2018\u2019\u201c\u201d\u00ab\u00bb\u2026":
        table[ord(ch)] = " "
    return table


_VN_FAST_TRANSLATE = _build_vn_fast_translate()
_NON_NORM_CHAR_RE = re.compile(r"[^a-z0-9+# ]")
_FOUR_DIGIT_YEAR_RE = re.compile(r"\b[0-9]{4}\b")
_DSPACE_ISO_DATE_RE = re.compile(r"^([0-9]{4})(?:-[0-9]{2}(?:-[0-9]{2})?)?$")
_ISBN_PREFIX_RE = re.compile(r"^isbn(?:[- ]?(?:10|13))?\s*[:#]?\s*", re.IGNORECASE)
_ISBN_CLEAN_RE = re.compile(r"[\s\-–—.]+")
_ISBN10_RE = re.compile(r"^[0-9]{9}[0-9X]$")
_ISBN13_RE = re.compile(r"^97[89][0-9]{10}$")

# URL validation patterns (static only, no network calls).
_UNSAFE_URL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f\\<>]")
_UNSAFE_OR_SPACE_ASCII_RE = re.compile(r"[\x00-\x20\x7f\\<>]")
_BIDI_CONTROL_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069\u061c]")
_CONFUSABLE_URL_DELIM_RE = re.compile(r"[。．｡：／＠＼＜＞？＃％]")
_PCT_CONTROL_RE = re.compile(r"%(?:0[0-9a-fA-F]|1[0-9a-fA-F]|7[fF])")
_WHITESPACE_RE = re.compile(r"\s")
_SCHEME_PROBE_STRIP_RE = re.compile(
    r"[\x00-\x20\x7f\s\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]+"
)
_SCHEME_PREFIX_RE = re.compile(r"^([a-z][a-z0-9+.-]*):")
_INVISIBLE_ONLY_RE = re.compile(r"^[\s\u00ad\u061c\u200b-\u200f\u2060\ufeff]+$")
_INVISIBLE_CHARS = frozenset("\u00ad\u061c\u200b\u200c\u200d\u200e\u200f\u2060\ufeff")
_IPV6_NAT64_WK_NET = ipaddress.IPv6Network("64:ff9b::/96")
_IPV6_NAT64_LOCAL_NET = ipaddress.IPv6Network("64:ff9b:1::/48")
_DANGEROUS_URL_SCHEMES = frozenset(
    {
        "javascript",
        "vbscript",
        "data",
        "file",
        "blob",
        "filesystem",
        "jar",
        "view-source",
        "ftp",
        "ftps",
        "gopher",
        "ldap",
        "ldaps",
        "dict",
        "smb",
    }
)
_PLACEHOLDER_URLS = frozenset(
    {
        "n/a",
        "na",
        "none",
        "null",
        "tbd",
        "todo",
        "unknown",
        "placeholder",
        "#",
        "-",
        "...",
        "http://...",
        "https://...",
        "http://placeholder",
        "https://placeholder",
        "about:blank",
    }
)
_HOSTNAME_LABEL_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE
)
_UNSAFE_HOST_SUFFIXES = (".localhost", ".local", ".internal")
_OFFICIAL_LIBRARY_DOMAINS = ("ut.edu.vn", "uth.edu.vn")
_SPOOFED_LIBRARY_HOST_RE = re.compile(
    r"(?:"
    r"(?:^|[.-])uth?\.edu\.vn[.-]"
    r"|(?:^|[.-])uth?[.-]edu[.-]vn(?:$|[.-])"
    r"|(?:^|[.-])uth?edu\.vn$"
    r"|(?:^|[.-])(?:opac|opacthuvien|dspace|thuvienso|lic|lib)[.-]uth?\.edu\.vn$"
    r"|(?:^|[.-])opacthuvien(?:[.-]|$)"
    r"|(?:^|[.-])(?:opac|dspace|thuvienso|lic|lib)-uth?\.(?:com|net|org|info|xyz|vn|edu\.vn)$"
    r"|(?:^|[.-])uth?-(?:opac|dspace|thuvienso|lic|lib)(?:[.-]|$)"
    r")"
)
_OBFUSCATED_IPV4_PART_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|[0-9]+)$")

# Physical vs digital classification signals (lowercase patterns matched against .lower() for speed).
_DIGITAL_URL_LOWER_RE = re.compile(
    r"(?:(?:dspace|thuvienso)\.ut\.edu\.vn|/dspace(?:/|$)|/handle/\d+/\d+|/bitstream/"
    r"|\.(?:pdf|epub|mobi|djvu|azw3)(?:$|[?#]))"
)
_DIGITAL_TEXT_LOWER_RE = re.compile(
    r"(?:\bebooks?\b|\be-books?\b|\be-journals?\b|\belectronic\s+resources?\b"
    r"|\bonline\s+resources?\b|\bdigital\s+(?:copy|edition|resource)\b"
    r"|\bfull[- ]?text\s+online\b|\.(?:pdf|epub)\b"
    r"|tài\s+liệu\s+số|sách\s+điện\s+tử|đọc\s+trực\s+tuyến"
    r"|tải\s+toàn\s+văn|toàn\s+văn\s+điện\s+tử|tài\s+liệu\s+điện\s+tử"
    r"|bản\s+điện\s+tử|tạp\s+chí\s+điện\s+tử)"
)
# Literal-prefixed targeted regexes for fast C Boyer-Moore prefix skipping (100% equivalent to above).
_DIG_TAI_LIEU_RE = re.compile(r"tài\s+liệu\s+(?:số|điện\s+tử)")
_DIG_SACH_DT_RE = re.compile(r"sách\s+điện\s+tử")
_DIG_BAN_DT_RE = re.compile(r"bản\s+điện\s+tử")
_DIG_TOAN_VAN_DT_RE = re.compile(r"toàn\s+văn\s+điện\s+tử")
_DIG_TAP_CHI_DT_RE = re.compile(r"tạp\s+chí\s+điện\s+tử")
_DIG_DOC_TRUC_TUYEN_RE = re.compile(r"đọc\s+trực\s+tuyến")
_DIG_TAI_TOAN_VAN_RE = re.compile(r"tải\s+toàn\s+văn")
_DIG_EN_RE = re.compile(
    r"(?:\bebooks?\b|\be-books?\b|\be-journals?\b|\belectronic\s+resources?\b"
    r"|\bonline\s+resources?\b|\bdigital\s+(?:copy|edition|resource)\b"
    r"|\bfull[- ]?text\s+online\b|\.(?:pdf|epub)\b)"
)
_DIGITAL_MATERIAL_LOWER_RE = re.compile(
    r"(?:tài\s+liệu\s+số|sách\s+điện\s+tử|báo\s*/\s*tạp\s+chí\s+điện\s+tử"
    r"|tạp\s+chí\s+điện\s+tử|tài\s+liệu\s+điện\s+tử"
    r"|\bebooks?\b|\be-books?\b|\belectronic\b|\bonline\b|\bdigital\b|\bpdf\b|\bepub\b)"
)
_MARC_856_ONLINE_TEXT_LOWER_RE = re.compile(
    r"(?:toàn\s+văn|đọc\s+trực\s+tuyến|tải\s+(?:về|toàn\s+văn)|tài\s+liệu\s+số"
    r"|\bfull[- ]?text\b|\bonline\b|\belectronic\b|\bebooks?\b|\bpdf\b|\bepub\b)"
)
_PHYSICAL_MATERIAL_LOWER_RE = re.compile(
    r"(?:sách\s+truyền\s+thống|sách\s+giấy|bản\s+in|sách\s+in"
    r"|\bprint(?:ed)?\s+books?\b|\bhardcover\b|\bpaperback\b|bìa\s+cứng|bìa\s+mềm)"
)
_PHYSICAL_TEXT_LOWER_RE = re.compile(
    r"(?:bản\s+in\b|sách\s+giấy|sách\s+truyền\s+thống|ký\s+hiệu\s+xếp\s+giá"
    r"|vị\s+trí\s+kệ|kệ\s+sách|kho\s+mượn|bản\s+rỗi|\bprint\s+only\b|\bprint\s+copy\b"
    r"|\bshelf\s+location\b|\bcall\s+number\b)"
)
_PHYS_BAN_IN_RE = re.compile(r"bản\s+in\b")
_PHYS_BAN_ROI_RE = re.compile(r"bản\s+rỗi")
_PHYS_SACH_GIAY_RE = re.compile(r"sách\s+giấy")
_PHYS_SACH_TT_RE = re.compile(r"sách\s+truyền\s+thống")
_PHYS_XEP_GIA_RE = re.compile(r"ký\s+hiệu\s+xếp\s+giá")
_PHYS_VI_TRI_KE_RE = re.compile(r"vị\s+trí\s+kệ")
_PHYS_KE_SACH_RE = re.compile(r"kệ\s+sách")
_PHYS_KHO_MUON_RE = re.compile(r"kho\s+mượn")
_PHYS_EN_RE = re.compile(
    r"(?:\bprint\s+only\b|\bprint\s+copy\b|\bshelf\s+location\b|\bcall\s+number\b)"
)
_MARC_300_PHYSICAL_LOWER_RE = re.compile(
    r"(?:\b\d+\s*(?:tr\.|trang|p\.|pages|v\.|tập|vol\.)|\b\d+\s*cm\b)"
)
_MARC_300_DIGITAL_LOWER_RE = re.compile(
    r"(?:\bonline\s+resource\b|\belectronic\s+resource\b|tài\s+liệu\s+điện\s+tử|tài\s+liệu\s+số)"
)
_OPAC_HOST_LOWER_RE = re.compile(r"opacthuvien\.ut\.edu\.vn")

# Encoding / mojibake / control characters / unescaped HTML entities.
# Carefully constructed to guarantee ZERO false positives on valid Vietnamese NFC & NFD.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f]")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_BAD_CODEPOINT_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f\ufffd\ud800-\udfff\u202a-\u202e\u2066-\u2069\u061c]"
)
_UNSAFE_DISPLAY_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f\ud800-\udfff]"
)
_CP1252_EXTRA = "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ"
_CP1252_SAFE_AFTER_A_TILDE = "€‚ƒ„†‡ˆ‰Š‹ŒŽ‘“•˜™š›œžŸ"
_MOJIBAKE_RE = re.compile(
    r"(?:"
    r"á[º»][\u0080-\u00bf" + re.escape(_CP1252_EXTRA) + r"]"
    r"|â(?:€|\x80)"
    r"|[ÂÄÆ][\u0080-\u00bf" + re.escape(_CP1252_EXTRA) + r"]"
    r"|Ã[\u0080-\u00bf" + re.escape(_CP1252_SAFE_AFTER_A_TILDE) + r"]"
    r"|Ã[”’](?=[A-Za-zÀ-ỹĐ])"
    r"|Ð[\u0080-\u00bf]"
    r"|Ñ[\u0080-\u00bf]"
    r")"
)
_HTML_NAMED_ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9]{1,31});")
_HTML_NUMERIC_ENTITY_RE = re.compile(r"&#(?:[0-9]{1,7}|[xX][0-9a-fA-F]{1,6});")

# Speed hygiene: boilerplate / HTML markup that forces expensive runtime sanitization.
_SNAPSHOT_DISCLAIMER_LOWER_RE = re.compile(
    r"(?:metadata được đọc trực tiếp từ bản ghi|đây là bản chụp thông tin thư mục)"
)
_RAW_HTML_TAG_RE = re.compile(
    r"</?(?:p|br|div|span|script|style|table|tr|td|ul|ol|li|strong|em|a|b|i|h[1-6])\b[^<>]{0,512}>",
    re.IGNORECASE,
)
_ASCII_FOUR_DIGIT_YEAR_RE = re.compile(r"[0-9]{4}")

# MARC line / subfield parser.
_MARC_LINE_RE = re.compile(r"^([0-9_ ])([0-9_ ])[\t ]+(.*)$")
_MARC_SUBFIELD_RE = re.compile(r"\$([a-z0-9])([^$]*)")


@dataclass(slots=True)
class NormalizedRecord:
    """Canonical in-memory projection of any supported catalog record."""

    record_index: int
    record_id: str
    source_file: str
    schema: str
    title: str | None = None
    author: str | None = None
    year: Any = None
    kind: str | None = None
    kind_explicit: bool = False
    source_url: str | None = None
    extra_urls: list[tuple[str, str]] = field(default_factory=list)
    isbns: list[str] = field(default_factory=list)
    subjects: str = ""
    description: str = ""
    material_type: str = ""
    call_number: str = ""
    holdings: str = ""
    categories: list[str] = field(default_factory=list)
    marc_fields: list[dict[str, str]] = field(default_factory=list)
    text_fields: dict[str, str] = field(default_factory=dict)
    is_catalog_book: bool = True
    raw_status: str = ""


@dataclass(slots=True)
class Finding:
    """Single structured audit finding."""

    record_index: int
    record_id: str
    source_file: str
    schema: str
    title: str
    field: str
    category: str
    rule: str
    subrule: str
    priority: str
    severity: str
    reason: str
    value_preview: str = ""
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_index": self.record_index,
            "record_id": _sanitize_utf8(self.record_id),
            "source_file": _sanitize_utf8(self.source_file),
            "schema": self.schema,
            "title": _safe_display(self.title, limit=160),
            "field": _sanitize_utf8(self.field),
            "category": self.category,
            "rule": self.rule,
            "subrule": self.subrule,
            "priority": self.priority,
            "severity": self.severity,
            "reason": _sanitize_utf8(self.reason),
            "value_preview": _safe_display(self.value_preview, limit=140),
            "details": _sanitize_json_value(self.details) if self.details else {},
        }


def _sanitize_utf8(value: Any) -> str:
    """Escape lone surrogates and control characters without truncating."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    if not _UNSAFE_DISPLAY_RE.search(text):
        return text
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            out.append(f"\\u{code:04x}")
        elif (
            (code < 0x20 and ch not in ("\t", "\n", "\r"))
            or code == 0x7F
            or 0x80 <= code <= 0x9F
        ):
            out.append(f"\\x{code:02x}")
        else:
            out.append(ch)
    return "".join(out)


def _sanitize_json_value(value: Any) -> Any:
    """Recursively ensure all strings inside Finding.details are UTF-8 serializable."""
    if isinstance(value, str):
        return _sanitize_utf8(value)
    if isinstance(value, dict):
        return {_sanitize_utf8(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_json_value(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_json_value(item) for item in value]
    return value


def _safe_display(value: Any, *, limit: int = 160) -> str:
    """Convert any text into UTF-8-safe preview without crashing on surrogates/control chars."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    cleaned = _sanitize_utf8(text)
    if len(cleaned) > limit:
        return cleaned[: limit - 3] + "..."
    return cleaned


def _file_sha256(path: Path) -> str:
    """Compute SHA-256 of a file strictly read-only."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def normalize_vietnamese_text(text: str) -> str:
    """Normalize Vietnamese text for duplicate comparison.

    Handles NFC/NFD composition differences, Vietnamese ``đ``/``Đ``,
    diacritics folding, case folding, punctuation stripping (while keeping
    ``+`` and ``#`` so C/C++/C# stay distinct), and whitespace collapse.
    """
    if not text:
        return ""
    folded = text.translate(_VN_FAST_TRANSLATE)
    if folded.isascii():
        return " ".join(folded.split())
    lowered = unicodedata.normalize("NFD", folded.lower()).translate(
        _get_nonspacing_marks()
    )
    return " ".join(_NON_NORM_CHAR_RE.sub(" ", lowered).split())


@lru_cache(maxsize=1024)
def _normalize_vietnamese_cached(text: str) -> str:
    return normalize_vietnamese_text(text)


def _extract_isbn_core(raw: str) -> str | None:
    """Linear-time ISBN extraction (strict ASCII digits, strips prefixes and qualifiers)."""
    if not isinstance(raw, str):
        return None
    stripped = raw.lstrip()
    if not stripped:
        return None
    # Bound prefix scan to avoid unnecessary work on huge hostile strings.
    prefix_match = _ISBN_PREFIX_RE.match(stripped[:32])
    if prefix_match:
        stripped = stripped[prefix_match.end() :]
    # Strip trailing qualifiers starting at '(', '[', or ':' (e.g., '(pbk.)', '[bìa mềm]', ': 50.000đ') in O(N).
    cut = len(stripped)
    for delim in ("(", "[", ":"):
        pos = stripped.find(delim, 0, cut)
        if pos != -1 and pos < cut:
            cut = pos
    cleaned = stripped[:cut].rstrip(":;, \t\r\n")
    if not cleaned or len(cleaned) > 64:
        return None
    cleaned = _ISBN_CLEAN_RE.sub("", cleaned).upper()
    if _ISBN13_RE.fullmatch(cleaned) or _ISBN10_RE.fullmatch(cleaned):
        return cleaned
    return None


def is_valid_isbn_check_digit(raw: str) -> bool:
    """Return True if ``raw`` is a syntactically valid ISBN-10 or ISBN-13 with a valid check digit."""
    core = _extract_isbn_core(raw)
    if core is None:
        return False
    if len(core) == 13:
        total = sum(
            int(digit) * (1 if idx % 2 == 0 else 3)
            for idx, digit in enumerate(core[:12])
        )
        return (10 - (total % 10)) % 10 == int(core[12])
    total = sum(
        (10 if digit == "X" else int(digit)) * (10 - idx)
        for idx, digit in enumerate(core)
    )
    return total % 11 == 0


def normalize_isbn(raw: str) -> str | None:
    """Normalize an ISBN-10 or ISBN-13 string into canonical form.

    Strips prefixes (``ISBN``, ``ISBN-10``, ``ISBN-13``), parenthetical/ISBD
    qualifiers (``(pbk.)``, ``[hardcover]``, ``: 50.000đ``), hyphens, spaces,
    and dots. Rejects non-ASCII digits and converts ISBN-10 into its canonical
    ISBN-13 equivalent (``978`` + 9-digit core + EAN-13 check digit).
    """
    cleaned = _extract_isbn_core(raw)
    if cleaned is None:
        return None
    if len(cleaned) == 13:
        return cleaned
    core = "978" + cleaned[:9]
    total = sum(
        int(digit) * (1 if idx % 2 == 0 else 3) for idx, digit in enumerate(core)
    )
    check = (10 - (total % 10)) % 10
    return f"{core}{check}"


def _extract_isbns_from_value(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        for part in re.split(r"[;,\n]+", value):
            part = part.strip()
            if part:
                found.append(part)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                found.extend(_extract_isbns_from_value(item))
            elif isinstance(item, dict) and isinstance(item.get("value"), str):
                found.extend(_extract_isbns_from_value(item["value"]))
    return found


def normalize_url_for_dedup(url: str) -> str | None:
    """Normalize a syntactically valid HTTP(S) URL for duplicate detection."""
    if not isinstance(url, str):
        return None
    stripped = url.strip()
    if not stripped:
        return None
    if stripped.startswith("https://") and "@" not in stripped and "#" not in stripped:
        # Zero-copy fast path for standard https://host/path?query without userinfo, port, brackets, or fragment.
        slash = stripped.find("/", 8)
        qmark = stripped.find("?", 8)
        if (
            slash > 8
            and (qmark == -1 or slash < qmark)
            and stripped.find(":", 8, slash) == -1
            and stripped.find("[", 8, slash) == -1
            and stripped.find("]", 8, slash) == -1
        ):
            raw_host = stripped[8:slash]
            host_is_lower = raw_host.islower()
            if qmark == -1:
                needs_path_strip = slash < len(stripped) - 1 and stripped.endswith("/")
                if host_is_lower and not needs_path_strip:
                    return stripped
                host = raw_host if host_is_lower else raw_host.lower()
                path = (
                    stripped[slash:].rstrip("/") or "/"
                    if needs_path_strip
                    else stripped[slash:]
                )
                return f"https://{host}{path}"
            empty_query = qmark == len(stripped) - 1
            needs_path_strip = qmark - slash > 1 and stripped[qmark - 1] == "/"
            if host_is_lower and not empty_query and not needs_path_strip:
                return stripped
            host = raw_host if host_is_lower else raw_host.lower()
            path = (
                stripped[slash:qmark].rstrip("/") or "/"
                if needs_path_strip
                else stripped[slash:qmark]
            )
            query = "" if empty_query else stripped[qmark:]
            return f"https://{host}{path}{query}"
    try:
        parsed = urlsplit(stripped)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    raw_netloc = parsed.netloc
    if not raw_netloc:
        return None
    if (
        ":" not in raw_netloc
        and "@" not in raw_netloc
        and "[" not in raw_netloc
        and "]" not in raw_netloc
    ):
        host = raw_netloc.lower()
        netloc = host
    else:
        try:
            host = parsed.hostname
            port = parsed.port
        except ValueError:
            return None
        if not host:
            return None
        host = host.lower()
        netloc = host
        if port is not None and not (
            (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
        ):
            netloc = f"{host}:{port}"
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/") or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{scheme}://{netloc}{path}{query}"


def _parse_marc_value(raw_value: str) -> tuple[str, str, list[tuple[str, str]]]:
    match = _MARC_LINE_RE.match(raw_value)
    if match:
        ind1, ind2, body = match.groups()
    else:
        ind1, ind2, body = "_", "_", raw_value
    subfields = [
        (code, val.strip())
        for code, val in _MARC_SUBFIELD_RE.findall(body)
        if val.strip()
    ]
    return ind1, ind2, subfields


def _clean_isbd_title(text: str) -> str:
    cleaned = text.strip()
    end = len(cleaned)
    while end > 0 and (cleaned[end - 1] in "/:;" or cleaned[end - 1].isspace()):
        end -= 1
    return cleaned[:end]


def _collect_text_fields(mapping: dict[str, Any], prefix: str = "") -> dict[str, str]:
    collected: dict[str, str] = {}
    for key, value in mapping.items():
        field_name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, str) and value:
            collected[field_name] = value
        elif isinstance(value, list):
            parts = [item for item in value if isinstance(item, str) and item]
            if parts:
                collected[field_name] = " ; ".join(parts)
    return collected


def _normalize_catalog_dict(
    row: dict[str, Any],
    *,
    index: int,
    source_file: str,
    schema: str = "catalog_json",
) -> NormalizedRecord:
    raw_id = row.get("id") or row.get("book_id") or row.get("uuid")
    record_id = (
        str(raw_id) if raw_id is not None and str(raw_id).strip() else f"record-{index}"
    )

    title = row.get("title")
    author = row.get("author")
    year = row.get("year")
    source_url = row.get("source_url")
    extra_urls: list[tuple[str, str]] = []
    if source_url is None and "url" in row:
        source_url = row.get("url")
    elif (
        isinstance(row.get("url"), str)
        and row.get("url")
        and row.get("url") != source_url
    ):
        extra_urls.append(("url", row["url"]))

    kind = row.get("kind")
    kind_explicit = kind is not None and str(kind).strip() != ""
    material_type = str(row.get("material_type") or row.get("format") or "")
    if not kind_explicit and material_type.strip():
        kind = material_type
        kind_explicit = True

    subjects = str(row.get("subjects") or "")
    description = str(row.get("description") or "")
    call_number = str(
        row.get("call_number")
        or row.get("shelf_location")
        or row.get("marc_call_number")
        or ""
    )
    holdings = str(row.get("holdings") or "")

    isbns: list[str] = []
    for key in ("isbn", "isbn10", "isbn13", "isbns", "marc_isbn"):
        if key in row:
            isbns.extend(_extract_isbns_from_value(row[key]))

    marc_source_url = row.get("marc_source_url")
    if (
        isinstance(marc_source_url, str)
        and marc_source_url.strip()
        and marc_source_url != source_url
    ):
        extra_urls.append(("book_marc.source_url", marc_source_url))

    marc_fields: list[dict[str, str]] = []
    raw_marc = row.get("marc")
    if (
        raw_marc is None
        and isinstance(row.get("marc_json"), str)
        and row["marc_json"].strip()
    ):
        try:
            raw_marc = json.loads(row["marc_json"])
        except json.JSONDecodeError:
            raw_marc = None
    if isinstance(raw_marc, list):
        for entry in raw_marc:
            if (
                isinstance(entry, dict)
                and isinstance(entry.get("tag"), str)
                and isinstance(entry.get("value"), str)
            ):
                marc_fields.append({"tag": entry["tag"], "value": entry["value"]})
                if entry["tag"] == "020":
                    _, _, subs = _parse_marc_value(entry["value"])
                    isbns.extend(val for code, val in subs if code == "a")
                elif entry["tag"] == "856":
                    _, _, subs = _parse_marc_value(entry["value"])
                    for code, val in subs:
                        if code == "u":
                            extra_urls.append(("marc.856", val))
                elif entry["tag"] in ("050", "090"):
                    _, _, subs = _parse_marc_value(entry["value"])
                    joined_call = " ".join(
                        val for code, val in subs if code in ("a", "b")
                    )
                    if joined_call:
                        call_number = "; ".join(
                            filter(None, (call_number, joined_call))
                        )
    elif isinstance(raw_marc, dict):
        if isinstance(raw_marc.get("subjects"), str) and raw_marc["subjects"]:
            subjects = "; ".join(filter(None, (subjects, raw_marc["subjects"])))
        if isinstance(raw_marc.get("summary"), str) and raw_marc["summary"]:
            description = "\n".join(filter(None, (description, raw_marc["summary"])))

    # SQLite books_discovery / book_marc companion MARC columns.
    if isinstance(row.get("marc_subjects"), str) and row["marc_subjects"]:
        subjects = "; ".join(filter(None, (subjects, row["marc_subjects"])))
    if isinstance(row.get("marc_summary"), str) and row["marc_summary"]:
        description = "\n".join(filter(None, (description, row["marc_summary"])))

    text_fields: dict[str, str] = {}
    for key in (
        "title",
        "author",
        "subjects",
        "description",
        "material_type",
        "format",
        "call_number",
        "shelf_location",
        "holdings",
        "marc_subjects",
        "marc_summary",
        "marc_audience",
    ):
        val = row.get(key)
        if isinstance(val, str) and val:
            text_fields[key] = val
    for idx_m, entry in enumerate(marc_fields):
        text_fields[f"marc[{idx_m}].{entry['tag']}"] = entry["value"]

    return NormalizedRecord(
        record_index=index,
        record_id=record_id,
        source_file=source_file,
        schema=schema,
        title=title
        if isinstance(title, str)
        else (None if title is None else str(title)),
        author=author
        if isinstance(author, str)
        else (None if author is None else str(author)),
        year=year,
        kind=kind if isinstance(kind, str) else (None if kind is None else str(kind)),
        kind_explicit=kind_explicit,
        source_url=source_url
        if isinstance(source_url, str)
        else (None if source_url is None else str(source_url)),
        extra_urls=extra_urls,
        isbns=isbns,
        subjects=subjects,
        description=description,
        material_type=material_type,
        call_number=call_number,
        holdings=holdings,
        marc_fields=marc_fields,
        text_fields=text_fields,
    )


def _normalize_opac_listing(
    row: dict[str, Any], *, index: int, source_file: str
) -> NormalizedRecord:
    raw_id = row.get("id")
    record_id = (
        str(raw_id) if raw_id is not None and str(raw_id).strip() else f"opac-{index}"
    )
    fields_map = row.get("fields") if isinstance(row.get("fields"), dict) else {}

    def field_values(key: str) -> list[str]:
        vals = fields_map.get(key, [])
        if isinstance(vals, str):
            return [vals.strip()] if vals.strip() else []
        if isinstance(vals, list):
            return [str(v).strip() for v in vals if isinstance(v, str) and v.strip()]
        return []

    def joined(key: str) -> str:
        return "; ".join(dict.fromkeys(field_values(key)))

    author = (
        row.get("author") if isinstance(row.get("author"), str) else joined("Tác giả")
    )
    publication = joined("Thông tin xuất bản")
    years = sorted(set(_FOUR_DIGIT_YEAR_RE.findall(publication)))
    if "year" in row and row["year"] not in (None, ""):
        year: Any = row["year"]
    elif len(years) == 1:
        year = years[0]
    elif len(years) > 1:
        year = "-".join(years)
    else:
        year = ""

    material_type = joined("Dạng tài liệu")
    dewey = joined("Chỉ số Phân loại thập phân Dewey")
    call_number = "; ".join(
        filter(
            None,
            (
                joined("Ký hiệu"),
                joined("Ký hiệu xếp giá"),
                joined("Xếp giá"),
                str(row.get("call_number") or ""),
            ),
        )
    )
    holdings = "; ".join(
        filter(
            None,
            (
                joined("Thông tin xếp giá"),
                joined("Vị trí kệ"),
                str(row.get("holdings") or ""),
            ),
        )
    )
    subjects = joined("Từ khóa")
    description = "\n".join(
        f"{label}: {val}"
        for label, val in (
            ("Thông tin xuất bản", publication),
            ("Dạng tài liệu", material_type),
            ("Chỉ số Phân loại thập phân Dewey", dewey),
        )
        if val
    )
    if isinstance(row.get("description"), str) and row["description"].strip():
        description = "\n".join(filter(None, (description, row["description"].strip())))

    categories = (
        [str(c) for c in row.get("categories", [])]
        if isinstance(row.get("categories"), list)
        else []
    )
    kind = row.get("kind")
    kind_explicit = kind is not None and str(kind).strip() != ""
    if not kind_explicit and categories:
        if any(c in OPAC_DIGITAL_CATEGORIES for c in categories):
            kind = "digital"
            kind_explicit = True
        elif any(c in OPAC_PHYSICAL_CATEGORIES for c in categories):
            kind = "books"
            kind_explicit = True
        else:
            kind = ",".join(categories)
            kind_explicit = True

    isbns: list[str] = []
    for key in ("ISBN", "isbn", "Mã ISBN"):
        isbns.extend(_extract_isbns_from_value(fields_map.get(key)))
    for key in ("isbn", "isbn10", "isbn13", "isbns"):
        if key in row:
            isbns.extend(_extract_isbns_from_value(row[key]))

    text_fields: dict[str, str] = {}
    if isinstance(row.get("title"), str) and row["title"]:
        text_fields["title"] = row["title"]
    text_fields.update(_collect_text_fields(fields_map, prefix="fields"))

    return NormalizedRecord(
        record_index=index,
        record_id=record_id,
        source_file=source_file,
        schema="opac_listing",
        title=row.get("title") if isinstance(row.get("title"), str) else None,
        author=author,
        year=year,
        kind=kind if isinstance(kind, str) else (None if kind is None else str(kind)),
        kind_explicit=kind_explicit,
        source_url=row.get("source_url")
        if isinstance(row.get("source_url"), str)
        else None,
        isbns=isbns,
        subjects=subjects,
        description=description,
        material_type=material_type,
        call_number=call_number,
        holdings=holdings,
        categories=categories,
        text_fields=text_fields,
    )


def _normalize_opac_marc(
    snapshot: dict[str, Any], *, index: int, source_file: str
) -> NormalizedRecord:
    record = (
        snapshot.get("record") if isinstance(snapshot.get("record"), dict) else snapshot
    )
    raw_id = record.get("id") or snapshot.get("id")
    record_id = (
        str(raw_id) if raw_id is not None and str(raw_id).strip() else f"marc-{index}"
    )
    marc_raw = record.get("marc") if isinstance(record.get("marc"), list) else []

    marc_fields: list[dict[str, str]] = []
    title_parts: list[str] = []
    authors: list[str] = []
    fallback_author = ""
    years: list[str] = []
    isbns: list[str] = []
    subjects: list[str] = []
    summaries: list[str] = []
    extra_urls: list[tuple[str, str]] = []
    call_numbers: list[str] = []
    physical_desc: list[str] = []
    text_fields: dict[str, str] = {}

    for idx_m, entry in enumerate(marc_raw):
        if not isinstance(entry, dict):
            continue
        tag = str(entry.get("tag") or "").strip()
        value = entry.get("value")
        if not tag or not isinstance(value, str):
            continue
        marc_fields.append({"tag": tag, "value": value})
        text_fields[f"marc[{idx_m}].{tag}"] = value
        _, _, subfields = _parse_marc_value(value)

        if tag == "245":
            a_b = [val for code, val in subfields if code in ("a", "b")]
            if a_b:
                title_parts.append(_clean_isbd_title(" ".join(a_b)))
            c_vals = [val for code, val in subfields if code == "c"]
            if c_vals and not fallback_author:
                fallback_author = _clean_isbd_title(c_vals[0])
        elif tag in ("100", "110", "700"):
            for code, val in subfields:
                if code == "a":
                    cleaned = val.rstrip(" ,./")
                    if cleaned and cleaned not in authors:
                        authors.append(cleaned)
        elif tag in ("260", "264"):
            for code, val in subfields:
                if code == "c":
                    years.extend(_FOUR_DIGIT_YEAR_RE.findall(val))
        elif tag == "020":
            for code, val in subfields:
                if code == "a":
                    isbns.append(val)
        elif tag in ("650", "653"):
            allowed = "axyzv" if tag == "650" else "a"
            text = (" — " if tag == "650" else " ").join(
                val for code, val in subfields if code in allowed
            )
            if text and text not in subjects:
                subjects.append(text)
        elif tag == "520":
            for code, val in subfields:
                if code == "a" and val not in summaries:
                    summaries.append(val)
        elif tag == "856":
            for code, val in subfields:
                if code == "u":
                    extra_urls.append(("marc.856", val))
        elif tag in ("090", "050"):
            joined_call = " ".join(val for code, val in subfields if code in ("a", "b"))
            if joined_call:
                call_numbers.append(joined_call)
        elif tag == "300":
            joined_phys = " ".join(
                val for code, val in subfields if code in ("a", "b", "c")
            )
            if joined_phys:
                physical_desc.append(joined_phys)

    title = (
        record.get("title")
        if isinstance(record.get("title"), str)
        else (title_parts[0] if title_parts else None)
    )
    author = (
        record.get("author")
        if isinstance(record.get("author"), str)
        else ("; ".join(authors) if authors else fallback_author)
    )
    unique_years = sorted(set(years))
    if "year" in record and record["year"] not in (None, ""):
        year: Any = record["year"]
    elif len(unique_years) == 1:
        year = unique_years[0]
    elif len(unique_years) > 1:
        year = "-".join(unique_years)
    else:
        year = ""

    categories = (
        [str(c) for c in (snapshot.get("categories") or record.get("categories") or [])]
        if isinstance(snapshot.get("categories") or record.get("categories"), list)
        else []
    )
    kind = (
        snapshot.get("kind") if snapshot.get("kind") is not None else record.get("kind")
    )
    material_type = str(
        snapshot.get("material_type") or record.get("material_type") or ""
    )
    kind_explicit = kind is not None and str(kind).strip() != ""
    if not kind_explicit and categories:
        if any(c in OPAC_DIGITAL_CATEGORIES for c in categories):
            kind = "digital"
            kind_explicit = True
        elif any(c in OPAC_PHYSICAL_CATEGORIES for c in categories):
            kind = "books"
            kind_explicit = True
    if not kind_explicit and material_type.strip():
        kind = material_type
        kind_explicit = True

    source_url = (
        snapshot.get("source_url")
        if isinstance(snapshot.get("source_url"), str)
        else record.get("source_url")
    )
    description = "\n".join(filter(None, (*summaries, *physical_desc)))
    if isinstance(title, str) and title:
        text_fields["title"] = title
    if isinstance(author, str) and author:
        text_fields["author"] = author

    return NormalizedRecord(
        record_index=index,
        record_id=record_id,
        source_file=source_file,
        schema="opac_marc",
        title=title,
        author=author,
        year=year,
        kind=kind if isinstance(kind, str) else (None if kind is None else str(kind)),
        kind_explicit=kind_explicit,
        source_url=source_url if isinstance(source_url, str) else None,
        extra_urls=extra_urls,
        isbns=isbns,
        subjects="; ".join(subjects),
        description=description,
        material_type=material_type,
        call_number="; ".join(call_numbers),
        marc_fields=marc_fields,
        text_fields=text_fields,
    )


def _normalize_dspace_snapshot(
    snapshot: dict[str, Any], *, index: int, source_file: str
) -> NormalizedRecord:
    record = (
        snapshot.get("record") if isinstance(snapshot.get("record"), dict) else snapshot
    )
    raw_id = record.get("uuid") or record.get("id") or snapshot.get("uuid")
    record_id = (
        str(raw_id) if raw_id is not None and str(raw_id).strip() else f"dspace-{index}"
    )
    metadata = (
        record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    )

    def meta_values(key: str) -> list[str]:
        rows = metadata.get(key, [])
        if not isinstance(rows, list):
            return []
        values: list[str] = []
        for entry in rows:
            if (
                isinstance(entry, dict)
                and isinstance(entry.get("value"), str)
                and entry["value"].strip()
            ):
                values.append(entry["value"].strip())
            elif isinstance(entry, str) and entry.strip():
                values.append(entry.strip())
        return list(dict.fromkeys(values))

    title = record.get("name")
    if not isinstance(title, str) or not title.strip():
        dc_titles = meta_values("dc.title")
        title = (
            dc_titles[0] if dc_titles else (title if isinstance(title, str) else None)
        )

    authors: list[str] = []
    for raw_author in meta_values("dc.contributor.author"):
        for part in raw_author.split(";"):
            candidate = part.strip()
            if candidate and not _ADVISOR_PREFIX_RE.match(
                normalize_vietnamese_text(candidate)
            ):
                authors.append(candidate)
    author = "; ".join(dict.fromkeys(authors))

    raw_dates = meta_values("dc.date.issued")
    parsed_years: list[str] = []
    invalid_dates: list[str] = []
    for raw_date in raw_dates:
        match = _DSPACE_ISO_DATE_RE.fullmatch(raw_date)
        if match:
            parsed_years.append(match.group(1))
        else:
            invalid_dates.append(raw_date)
    unique_years = sorted(set(parsed_years))
    if invalid_dates:
        year: Any = invalid_dates[0]
    elif len(unique_years) == 1:
        year = unique_years[0]
    elif len(unique_years) > 1:
        year = "/".join(unique_years)
    else:
        year = ""

    subject_keys = [
        key
        for key in metadata
        if key == "dc.subject"
        or key.startswith("dc.subject.")
        or key == "creativework.keywords"
    ]
    subjects = "; ".join(
        dict.fromkeys(
            val for key in [*subject_keys, "dc.type"] for val in meta_values(key)
        )
    )
    description = "\n".join(meta_values("dc.description.abstract"))
    material_type = "; ".join(meta_values("dc.type"))

    isbns: list[str] = []
    isbns.extend(meta_values("dc.identifier.isbn"))
    for ident in meta_values("dc.identifier"):
        if "isbn" in ident.lower():
            isbns.append(ident)

    source_url = (
        snapshot.get("source_url")
        if isinstance(snapshot.get("source_url"), str)
        else record.get("source_url")
    )
    extra_urls: list[tuple[str, str]] = []
    for uri in meta_values("dc.identifier.uri"):
        if uri != source_url:
            extra_urls.append(("dc.identifier.uri", uri))

    raw_kind = (
        snapshot.get("kind") if snapshot.get("kind") is not None else record.get("kind")
    )
    if raw_kind is not None:
        kind: str | None = str(raw_kind)
    else:
        kind = "digital"

    call_number = "; ".join(
        meta_values("dc.identifier.callnumber") + meta_values("uth.callnumber")
    )
    text_fields: dict[str, str] = {}
    if isinstance(title, str) and title:
        text_fields["title"] = title
    for key in sorted(metadata):
        vals = meta_values(key)
        if vals:
            text_fields[f"metadata.{key}"] = " ; ".join(vals)

    return NormalizedRecord(
        record_index=index,
        record_id=record_id,
        source_file=source_file,
        schema="dspace_snapshot",
        title=title,
        author=author,
        year=year,
        kind=kind,
        kind_explicit=True,
        source_url=source_url if isinstance(source_url, str) else None,
        extra_urls=extra_urls,
        isbns=isbns,
        subjects=subjects,
        description=description,
        material_type=material_type,
        call_number=call_number,
        text_fields=text_fields,
    )


def _normalize_lic_manifest_entry(
    entry: dict[str, Any], *, index: int, source_file: str
) -> NormalizedRecord:
    url = entry.get("url") if isinstance(entry.get("url"), str) else None
    title = entry.get("title") if isinstance(entry.get("title"), str) else None
    status = str(entry.get("status") or "")
    text_fields: dict[str, str] = {}
    for key in ("title", "error", "use"):
        val = entry.get(key)
        if isinstance(val, str) and val:
            text_fields[key] = val
    return NormalizedRecord(
        record_index=index,
        record_id=f"source-{index}",
        source_file=source_file,
        schema="lic_manifest",
        title=title,
        source_url=url,
        text_fields=text_fields,
        is_catalog_book=False,
        raw_status=status,
    )


def _is_opac_listing_row(row: dict[str, Any]) -> bool:
    return isinstance(row.get("fields"), dict) and ("categories" in row or "id" in row)


def _is_opac_marc_snapshot(obj: dict[str, Any]) -> bool:
    if isinstance(obj.get("marc"), list):
        return True
    record = obj.get("record")
    return isinstance(record, dict) and isinstance(record.get("marc"), list)


def _is_dspace_snapshot(obj: dict[str, Any]) -> bool:
    if isinstance(obj.get("metadata"), dict) and (
        "uuid" in obj or obj.get("type") == "item"
    ):
        return True
    record = obj.get("record")
    return isinstance(record, dict) and isinstance(record.get("metadata"), dict)


def _is_faq_records(rows: list[Any]) -> bool:
    dicts = [r for r in rows if isinstance(r, dict)]
    if not dicts:
        return False
    sample = dicts[0]
    return (
        "question" in sample
        and "answer" in sample
        and "author" not in sample
        and "kind" not in sample
    )


def _is_lic_manifest(obj: dict[str, Any]) -> bool:
    return isinstance(obj.get("sources"), list) and (
        "sitemap_locations" in obj or "opac" in obj
    )


def _read_text_with_encoding_check(
    path: Path,
    source_label: str,
    parse_findings: list[Finding],
) -> str:
    raw_bytes = path.read_bytes()
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        parse_findings.append(
            Finding(
                record_index=-1,
                record_id=path.name,
                source_file=source_label,
                schema="raw_file",
                title="",
                field="file_bytes",
                category="encoding",
                rule="encoding_error",
                subrule="invalid_utf8_bytes",
                priority="accuracy",
                severity="high",
                reason=f"File contains invalid UTF-8 byte sequence at offset {exc.start}: {exc.reason}",
                details={"byte_offset": exc.start},
            )
        )
        return raw_bytes.decode("utf-8", errors="replace")


_SQLITE_BOOK_COLUMNS = (
    "id",
    "book_id",
    "uuid",
    "title",
    "author",
    "year",
    "kind",
    "source_url",
    "url",
    "material_type",
    "format",
    "subjects",
    "description",
    "call_number",
    "shelf_location",
    "holdings",
    "isbn",
    "isbn10",
    "isbn13",
    "isbns",
)


def _build_sqlite_catalog_query(db: sqlite3.Connection, source_label: str) -> str:
    """Select the richest read-only catalog query (LEFT JOIN book_marc when present)."""
    objects = {
        (row[0], row[1])
        for row in db.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view')"
        )
    }
    if ("table", "books") in objects:
        book_cols = {
            row[1] for row in db.execute("PRAGMA table_info(books)").fetchall()
        }
        selected_book_cols = [
            f"b.{col}" for col in _SQLITE_BOOK_COLUMNS if col in book_cols
        ]
        book_select = ", ".join(selected_book_cols) if selected_book_cols else "b.*"
        if ("table", "book_marc") in objects:
            marc_cols = {
                row[1] for row in db.execute("PRAGMA table_info(book_marc)").fetchall()
            }
            if "book_id" in marc_cols:
                extra_selects: list[str] = []
                col_aliases = (
                    ("subjects", "marc_subjects"),
                    ("summary", "marc_summary"),
                    ("audience", "marc_audience"),
                    ("source_url", "marc_source_url"),
                    ("isbn", "marc_isbn"),
                    ("call_number", "marc_call_number"),
                )
                for col_name, alias in col_aliases:
                    if col_name in marc_cols:
                        extra_selects.append(f"m.{col_name} AS {alias}")
                for raw_col in ("marc_json", "raw_marc", "marc"):
                    if raw_col in marc_cols:
                        extra_selects.append(f"m.{raw_col} AS marc_json")
                        break
                select_clause = book_select + (
                    ", " + ", ".join(extra_selects) if extra_selects else ""
                )
                return (
                    f"SELECT {select_clause} FROM books b "
                    "LEFT JOIN book_marc m ON m.book_id = b.id "
                    "ORDER BY b.id"
                )
    if ("view", "books_discovery") in objects:
        return "SELECT * FROM books_discovery ORDER BY id"
    if ("table", "books") in objects:
        return f"SELECT {book_select} FROM books b ORDER BY b.id"
    raise ValueError(
        f"SQLite database {source_label} has no 'books' table or 'books_discovery' view."
    )


def _sqlite_readonly_uri(path: Path) -> str:
    """Build strictly read-only SQLite URI avoiding WAL/SHM sidecar creation when no active WAL exists."""
    resolved = path.resolve()
    wal_path = Path(f"{resolved}-wal")
    has_non_empty_wal = wal_path.exists() and wal_path.stat().st_size > 0
    if has_non_empty_wal:
        return f"{resolved.as_uri()}?mode=ro"
    return f"{resolved.as_uri()}?mode=ro&immutable=1"


def _iter_sqlite_catalog(path: Path, source_label: str) -> Iterator[NormalizedRecord]:
    """Stream catalog rows from SQLite strictly read-only (``?mode=ro[&immutable=1]`` + ``query_only``)."""
    uri = _sqlite_readonly_uri(path)
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only = ON")
        query = _build_sqlite_catalog_query(db, source_label)
        cursor = db.execute(query)
        col_idx = {desc[0]: pos for pos, desc in enumerate(cursor.description or ())}

        i_id = col_idx.get("id")
        i_book_id = col_idx.get("book_id")
        i_uuid = col_idx.get("uuid")
        i_title = col_idx.get("title")
        i_author = col_idx.get("author")
        i_year = col_idx.get("year")
        i_kind = col_idx.get("kind")
        i_source_url = col_idx.get("source_url")
        i_url = col_idx.get("url")
        i_material_type = col_idx.get("material_type")
        i_format = col_idx.get("format")
        i_subjects = col_idx.get("subjects")
        i_description = col_idx.get("description")
        i_call_number = col_idx.get("call_number")
        i_shelf_location = col_idx.get("shelf_location")
        i_marc_call_number = col_idx.get("marc_call_number")
        i_holdings = col_idx.get("holdings")
        i_marc_subjects = col_idx.get("marc_subjects")
        i_marc_summary = col_idx.get("marc_summary")
        i_marc_source_url = col_idx.get("marc_source_url")
        i_marc_json = col_idx.get("marc_json")
        isbn_indices = tuple(
            col_idx[k]
            for k in ("isbn", "isbn10", "isbn13", "isbns", "marc_isbn")
            if k in col_idx
        )
        text_field_cols = tuple(
            (key, col_idx[key])
            for key in (
                "title",
                "author",
                "subjects",
                "description",
                "material_type",
                "format",
                "call_number",
                "shelf_location",
                "holdings",
                "marc_subjects",
                "marc_summary",
                "marc_audience",
            )
            if key in col_idx
        )

        # Fast path when schema matches the standard books + optional book_marc table
        # (no extra url/material/call_number/holdings/isbn/marc_json columns).
        standard_fast_path = (
            i_id is not None
            and i_title is not None
            and i_author is not None
            and i_year is not None
            and i_kind is not None
            and i_source_url is not None
            and i_subjects is not None
            and i_description is not None
            and i_url is None
            and i_material_type is None
            and i_format is None
            and i_call_number is None
            and i_shelf_location is None
            and i_marc_call_number is None
            and i_holdings is None
            and i_marc_json is None
            and not isbn_indices
        )

        idx = 0
        if standard_fast_path:
            empty_list: list[Any] = []
            i_marc_audience = col_idx.get("marc_audience")
            while True:
                batch = cursor.fetchmany(256)
                if not batch:
                    break
                for row in batch:
                    raw_id = row[i_id]
                    if raw_id is None:
                        record_id = f"record-{idx}"
                    elif type(raw_id) is int:
                        record_id = str(raw_id)
                    else:
                        rid_s = str(raw_id)
                        record_id = rid_s if rid_s.strip() else f"record-{idx}"

                    raw_title = row[i_title]
                    raw_author = row[i_author]
                    year = row[i_year]
                    raw_kind = row[i_kind]
                    raw_source_url = row[i_source_url]

                    title = (
                        raw_title
                        if type(raw_title) is str or raw_title is None
                        else str(raw_title)
                    )
                    author = (
                        raw_author
                        if type(raw_author) is str or raw_author is None
                        else str(raw_author)
                    )
                    kind = (
                        raw_kind
                        if type(raw_kind) is str or raw_kind is None
                        else str(raw_kind)
                    )
                    source_url = (
                        raw_source_url
                        if type(raw_source_url) is str or raw_source_url is None
                        else str(raw_source_url)
                    )

                    raw_subjects = row[i_subjects]
                    subjects = (
                        raw_subjects
                        if type(raw_subjects) is str
                        else ("" if raw_subjects is None else str(raw_subjects))
                    )
                    raw_desc = row[i_description]
                    description = (
                        raw_desc
                        if type(raw_desc) is str
                        else ("" if raw_desc is None else str(raw_desc))
                    )

                    text_fields: dict[str, str] = {}
                    if type(raw_title) is str and raw_title:
                        text_fields["title"] = raw_title
                    if type(raw_author) is str and raw_author:
                        text_fields["author"] = raw_author
                    if type(raw_subjects) is str and raw_subjects:
                        text_fields["subjects"] = raw_subjects
                    if type(raw_desc) is str and raw_desc:
                        text_fields["description"] = raw_desc

                    extra_urls: list[tuple[str, str]] = empty_list
                    if i_marc_source_url is not None:
                        msu = row[i_marc_source_url]
                        if (
                            type(msu) is str
                            and msu
                            and msu != source_url
                            and msu.strip()
                        ):
                            extra_urls = [("book_marc.source_url", msu)]

                    if i_marc_subjects is not None:
                        ms = row[i_marc_subjects]
                        if type(ms) is str and ms:
                            text_fields["marc_subjects"] = ms
                            subjects = f"{subjects}; {ms}" if subjects else ms
                    if i_marc_summary is not None:
                        msum = row[i_marc_summary]
                        if type(msum) is str and msum:
                            text_fields["marc_summary"] = msum
                            description = (
                                f"{description}\n{msum}" if description else msum
                            )
                    if i_marc_audience is not None:
                        maud = row[i_marc_audience]
                        if type(maud) is str and maud:
                            text_fields["marc_audience"] = maud

                    yield NormalizedRecord(
                        record_index=idx,
                        record_id=record_id,
                        source_file=source_label,
                        schema="sqlite_catalog",
                        title=title,
                        author=author,
                        year=year,
                        kind=kind,
                        kind_explicit=bool(kind and kind.strip()),
                        source_url=source_url,
                        extra_urls=extra_urls,
                        isbns=empty_list,
                        subjects=subjects,
                        description=description,
                        material_type="",
                        call_number="",
                        holdings="",
                        marc_fields=empty_list,
                        text_fields=text_fields,
                    )
                    idx += 1
            return

        while True:
            batch = cursor.fetchmany(256)
            if not batch:
                break
            for row in batch:
                raw_id = (
                    (row[i_id] if i_id is not None else None)
                    or (row[i_book_id] if i_book_id is not None else None)
                    or (row[i_uuid] if i_uuid is not None else None)
                )
                record_id = (
                    str(raw_id)
                    if raw_id is not None and str(raw_id).strip()
                    else f"record-{idx}"
                )

                raw_title = row[i_title] if i_title is not None else None
                raw_author = row[i_author] if i_author is not None else None
                year = row[i_year] if i_year is not None else None
                raw_source_url = row[i_source_url] if i_source_url is not None else None
                raw_url = row[i_url] if i_url is not None else None
                extra_urls = []
                if raw_source_url is None and i_url is not None:
                    raw_source_url = raw_url
                elif isinstance(raw_url, str) and raw_url and raw_url != raw_source_url:
                    extra_urls.append(("url", raw_url))

                raw_kind = row[i_kind] if i_kind is not None else None
                kind_explicit = raw_kind is not None and str(raw_kind).strip() != ""
                raw_mat = (
                    (row[i_material_type] if i_material_type is not None else None)
                    or (row[i_format] if i_format is not None else None)
                    or ""
                )
                material_type = raw_mat if isinstance(raw_mat, str) else str(raw_mat)
                if not kind_explicit and material_type.strip():
                    raw_kind = material_type
                    kind_explicit = True

                raw_subjects = row[i_subjects] if i_subjects is not None else ""
                subjects = (
                    raw_subjects
                    if isinstance(raw_subjects, str)
                    else str(raw_subjects or "")
                )
                raw_desc = row[i_description] if i_description is not None else ""
                description = (
                    raw_desc if isinstance(raw_desc, str) else str(raw_desc or "")
                )

                raw_call = (
                    (row[i_call_number] if i_call_number is not None else None)
                    or (row[i_shelf_location] if i_shelf_location is not None else None)
                    or (
                        row[i_marc_call_number]
                        if i_marc_call_number is not None
                        else None
                    )
                    or ""
                )
                call_number = raw_call if isinstance(raw_call, str) else str(raw_call)
                raw_holdings = row[i_holdings] if i_holdings is not None else ""
                holdings = (
                    raw_holdings
                    if isinstance(raw_holdings, str)
                    else str(raw_holdings or "")
                )

                isbns: list[str] = []
                for pos in isbn_indices:
                    val = row[pos]
                    if val:
                        isbns.extend(_extract_isbns_from_value(val))

                if i_marc_source_url is not None:
                    msu = row[i_marc_source_url]
                    if isinstance(msu, str) and msu.strip() and msu != raw_source_url:
                        extra_urls.append(("book_marc.source_url", msu))

                marc_fields: list[dict[str, str]] = []
                if i_marc_json is not None:
                    raw_mj = row[i_marc_json]
                    if isinstance(raw_mj, str) and raw_mj.strip():
                        try:
                            parsed_marc = json.loads(raw_mj)
                        except json.JSONDecodeError:
                            parsed_marc = None
                        if isinstance(parsed_marc, list):
                            for entry in parsed_marc:
                                if (
                                    isinstance(entry, dict)
                                    and isinstance(entry.get("tag"), str)
                                    and isinstance(entry.get("value"), str)
                                ):
                                    tag = entry["tag"]
                                    val = entry["value"]
                                    marc_fields.append({"tag": tag, "value": val})
                                    if tag == "020":
                                        _, _, subs = _parse_marc_value(val)
                                        isbns.extend(
                                            v for code, v in subs if code == "a"
                                        )
                                    elif tag == "856":
                                        _, _, subs = _parse_marc_value(val)
                                        for code, v in subs:
                                            if code == "u":
                                                extra_urls.append(("marc.856", v))
                                    elif tag in ("050", "090"):
                                        _, _, subs = _parse_marc_value(val)
                                        joined_call = " ".join(
                                            v for code, v in subs if code in ("a", "b")
                                        )
                                        if joined_call:
                                            call_number = "; ".join(
                                                filter(None, (call_number, joined_call))
                                            )
                        elif isinstance(parsed_marc, dict):
                            if (
                                isinstance(parsed_marc.get("subjects"), str)
                                and parsed_marc["subjects"]
                            ):
                                subjects = "; ".join(
                                    filter(None, (subjects, parsed_marc["subjects"]))
                                )
                            if (
                                isinstance(parsed_marc.get("summary"), str)
                                and parsed_marc["summary"]
                            ):
                                description = "\n".join(
                                    filter(None, (description, parsed_marc["summary"]))
                                )

                if i_marc_subjects is not None:
                    ms = row[i_marc_subjects]
                    if isinstance(ms, str) and ms:
                        subjects = f"{subjects}; {ms}" if subjects else ms
                if i_marc_summary is not None:
                    msum = row[i_marc_summary]
                    if isinstance(msum, str) and msum:
                        description = f"{description}\n{msum}" if description else msum

                text_fields = {}
                for key, pos in text_field_cols:
                    val = row[pos]
                    if isinstance(val, str) and val:
                        text_fields[key] = val
                if marc_fields:
                    for idx_m, entry in enumerate(marc_fields):
                        text_fields[f"marc[{idx_m}].{entry['tag']}"] = entry["value"]

                yield NormalizedRecord(
                    record_index=idx,
                    record_id=record_id,
                    source_file=source_label,
                    schema="sqlite_catalog",
                    title=raw_title
                    if isinstance(raw_title, str)
                    else (None if raw_title is None else str(raw_title)),
                    author=raw_author
                    if isinstance(raw_author, str)
                    else (None if raw_author is None else str(raw_author)),
                    year=year,
                    kind=raw_kind
                    if isinstance(raw_kind, str)
                    else (None if raw_kind is None else str(raw_kind)),
                    kind_explicit=kind_explicit,
                    source_url=raw_source_url
                    if isinstance(raw_source_url, str)
                    else (None if raw_source_url is None else str(raw_source_url)),
                    extra_urls=extra_urls,
                    isbns=isbns,
                    subjects=subjects,
                    description=description,
                    material_type=material_type,
                    call_number=call_number,
                    holdings=holdings,
                    marc_fields=marc_fields,
                    text_fields=text_fields,
                )
                idx += 1


def load_sqlite_catalog(
    path: Path, source_label: str
) -> tuple[list[NormalizedRecord], str]:
    """Read catalog rows from SQLite strictly read-only (``?mode=ro`` + ``query_only``)."""
    return list(_iter_sqlite_catalog(path, source_label)), "sqlite_catalog"


def load_jsonl_catalog(
    path: Path,
    source_label: str,
    parse_findings: list[Finding],
) -> tuple[list[NormalizedRecord], str]:
    """Load OPAC JSONL or generic catalog JSONL strictly read-only."""
    text = _read_text_with_encoding_check(path, source_label, parse_findings)
    records: list[NormalizedRecord] = []
    detected_schema = "opac_listing"
    for line_idx, raw_line in enumerate(text.splitlines()):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            parse_findings.append(
                Finding(
                    record_index=line_idx,
                    record_id=f"line-{line_idx + 1}",
                    source_file=source_label,
                    schema="jsonl",
                    title="",
                    field="line",
                    category="encoding",
                    rule="parse_error",
                    subrule="invalid_json_line",
                    priority="accuracy",
                    severity="high",
                    reason=f"Malformed JSON on line {line_idx + 1}: {exc.msg}",
                    value_preview=stripped[:100],
                )
            )
            continue
        if not isinstance(obj, dict):
            parse_findings.append(
                Finding(
                    record_index=line_idx,
                    record_id=f"line-{line_idx + 1}",
                    source_file=source_label,
                    schema="jsonl",
                    title="",
                    field="line",
                    category="missing_fields",
                    rule="parse_error",
                    subrule="non_object_record",
                    priority="accuracy",
                    severity="high",
                    reason=f"Expected JSON object on line {line_idx + 1}, got {type(obj).__name__}.",
                )
            )
            continue
        if _is_opac_listing_row(obj):
            records.append(
                _normalize_opac_listing(obj, index=line_idx, source_file=source_label)
            )
            detected_schema = "opac_listing"
        elif _is_opac_marc_snapshot(obj):
            records.append(
                _normalize_opac_marc(obj, index=line_idx, source_file=source_label)
            )
            detected_schema = "opac_marc"
        elif _is_dspace_snapshot(obj):
            records.append(
                _normalize_dspace_snapshot(
                    obj, index=line_idx, source_file=source_label
                )
            )
            detected_schema = "dspace_snapshot"
        else:
            records.append(
                _normalize_catalog_dict(
                    obj, index=line_idx, source_file=source_label, schema="catalog_json"
                )
            )
            detected_schema = "catalog_json"
    return records, detected_schema


def _normalize_record_list(
    rows: list[Any],
    *,
    source_label: str,
    parse_findings: list[Finding],
) -> tuple[list[NormalizedRecord], str]:
    records: list[NormalizedRecord] = []
    detected_schema = "catalog_json"
    for idx, item in enumerate(rows):
        if not isinstance(item, dict):
            parse_findings.append(
                Finding(
                    record_index=idx,
                    record_id=f"record-{idx}",
                    source_file=source_label,
                    schema="catalog_json",
                    title="",
                    field="record",
                    category="missing_fields",
                    rule="parse_error",
                    subrule="non_object_record",
                    priority="accuracy",
                    severity="high",
                    reason=f"Expected object at index {idx}, got {type(item).__name__}.",
                )
            )
            continue
        if _is_opac_listing_row(item):
            records.append(
                _normalize_opac_listing(item, index=idx, source_file=source_label)
            )
            detected_schema = "opac_listing"
        elif _is_opac_marc_snapshot(item):
            records.append(
                _normalize_opac_marc(item, index=idx, source_file=source_label)
            )
            detected_schema = "opac_marc"
        elif _is_dspace_snapshot(item):
            records.append(
                _normalize_dspace_snapshot(item, index=idx, source_file=source_label)
            )
            detected_schema = "dspace_snapshot"
        else:
            records.append(
                _normalize_catalog_dict(
                    item, index=idx, source_file=source_label, schema="catalog_json"
                )
            )
    return records, detected_schema


def load_json_file(
    path: Path,
    source_label: str,
    parse_findings: list[Finding],
    *,
    from_directory_scan: bool = False,
) -> tuple[list[NormalizedRecord], str, str | None]:
    """Load a JSON file; returns ``(records, schema, skip_reason)``."""
    text = _read_text_with_encoding_check(path, source_label, parse_findings)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        parse_findings.append(
            Finding(
                record_index=-1,
                record_id=path.name,
                source_file=source_label,
                schema="json",
                title="",
                field="file",
                category="encoding",
                rule="parse_error",
                subrule="invalid_json",
                priority="accuracy",
                severity="high",
                reason=f"Malformed JSON file: {exc.msg} (line {exc.lineno}, col {exc.colno})",
            )
        )
        return [], "invalid_json", None

    if isinstance(payload, list):
        if _is_faq_records(payload):
            return (
                [],
                "faq_json",
                "FAQ knowledge pack (question/answer schema, not bibliographic catalog)",
            )
        records, schema = _normalize_record_list(
            payload, source_label=source_label, parse_findings=parse_findings
        )
        return records, schema, None

    if isinstance(payload, dict):
        if _is_opac_marc_snapshot(payload):
            return (
                [_normalize_opac_marc(payload, index=0, source_file=source_label)],
                "opac_marc",
                None,
            )
        if _is_dspace_snapshot(payload):
            return (
                [
                    _normalize_dspace_snapshot(
                        payload, index=0, source_file=source_label
                    )
                ],
                "dspace_snapshot",
                None,
            )
        if _is_opac_listing_row(payload):
            return (
                [_normalize_opac_listing(payload, index=0, source_file=source_label)],
                "opac_listing",
                None,
            )
        # OPAC paginated listing snapshot wrapper: {"record": {"page": 1, "records": [...]}}
        inner = payload.get("record")
        if isinstance(inner, dict) and isinstance(inner.get("records"), list):
            records, schema = _normalize_record_list(
                inner["records"],
                source_label=source_label,
                parse_findings=parse_findings,
            )
            return records, schema, None
        # Wrapped catalog object: {"books": [...]} / {"records": [...]} / {"items": [...]}
        for container_key in ("books", "records", "items", "catalog", "data"):
            if isinstance(payload.get(container_key), list):
                if _is_faq_records(payload[container_key]):
                    return (
                        [],
                        "faq_json",
                        "FAQ knowledge pack (question/answer schema, not bibliographic catalog)",
                    )
                records, schema = _normalize_record_list(
                    payload[container_key],
                    source_label=source_label,
                    parse_findings=parse_findings,
                )
                return records, schema, None
        if _is_lic_manifest(payload):
            if from_directory_scan:
                return (
                    [],
                    "lic_manifest",
                    "LIC webpage provenance manifest (not bibliographic catalog)",
                )
            entries = [
                _normalize_lic_manifest_entry(row, index=idx, source_file=source_label)
                for idx, row in enumerate(payload["sources"])
                if isinstance(row, dict)
            ]
            return entries, "lic_manifest", None
        # Pack integrity manifest (e.g., catalog-listings-manifest.json)
        if set(payload.keys()) >= {"records", "bytes", "sha256"} and isinstance(
            payload.get("records"), int
        ):
            return [], "pack_manifest", "Pack checksum manifest (not catalog records)"
        # Single bare catalog record dict
        return (
            [_normalize_catalog_dict(payload, index=0, source_file=source_label)],
            "catalog_json",
            None,
        )

    return (
        [],
        "unsupported_json",
        f"Unsupported top-level JSON type: {type(payload).__name__}",
    )


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def load_inputs(
    input_paths: list[Path],
) -> tuple[
    list[NormalizedRecord], list[dict[str, Any]], list[dict[str, str]], list[Finding]
]:
    """Discover and load all catalog inputs strictly read-only."""
    all_records: list[NormalizedRecord] = []
    source_files: list[dict[str, Any]] = []
    skipped_files: list[dict[str, str]] = []
    parse_findings: list[Finding] = []

    expanded: list[tuple[Path, bool]] = []
    for raw_path in input_paths:
        path = Path(raw_path)
        if not path.exists():
            raise FileNotFoundError(f"Input path does not exist: {path}")
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() in (
                    ".json",
                    ".jsonl",
                    ".ndjson",
                    ".sqlite3",
                    ".sqlite",
                    ".db",
                ):
                    expanded.append((child, True))
        else:
            expanded.append((path, False))

    for file_path, from_dir in expanded:
        label = _display_path(file_path)
        suffix = file_path.suffix.lower()
        sha256 = _file_sha256(file_path)

        if suffix in (".sqlite3", ".sqlite", ".db"):
            records, schema = load_sqlite_catalog(file_path, label)
            all_records.extend(records)
            source_files.append(
                {
                    "path": label,
                    "schema": schema,
                    "records": len(records),
                    "sha256": sha256,
                }
            )
        elif suffix in (".jsonl", ".ndjson"):
            records, schema = load_jsonl_catalog(file_path, label, parse_findings)
            all_records.extend(records)
            source_files.append(
                {
                    "path": label,
                    "schema": schema,
                    "records": len(records),
                    "sha256": sha256,
                }
            )
        elif suffix == ".json":
            records, schema, skip_reason = load_json_file(
                file_path, label, parse_findings, from_directory_scan=from_dir
            )
            if skip_reason is not None:
                skipped_files.append(
                    {"path": label, "schema": schema, "reason": skip_reason}
                )
            else:
                all_records.extend(records)
                source_files.append(
                    {
                        "path": label,
                        "schema": schema,
                        "records": len(records),
                        "sha256": sha256,
                    }
                )
        else:
            skipped_files.append(
                {
                    "path": label,
                    "schema": "unsupported",
                    "reason": f"Unsupported extension: {suffix}",
                }
            )

    return all_records, source_files, skipped_files, parse_findings


# ---------------------------------------------------------------------------
# Audit Checks (Security -> Accuracy -> Speed)
# ---------------------------------------------------------------------------


def _is_effectively_blank(value: str | None) -> bool:
    if not value:
        return True
    stripped = value.strip()
    if not stripped:
        return True
    if stripped[0] not in _INVISIBLE_CHARS:
        return False
    return bool(_INVISIBLE_ONLY_RE.fullmatch(stripped))


def _check_missing_fields(
    record: NormalizedRecord,
    *,
    current_year: int,
    out: list[Finding] | None = None,
) -> list[Finding]:
    findings: list[Finding] = out if out is not None else []
    title_str = (record.title or "").strip()

    if _is_effectively_blank(record.title):
        if record.schema == "lic_manifest" and record.raw_status == "failed":
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title="",
                    field="title",
                    category="missing_fields",
                    rule="missing_title",
                    subrule="manifest_failed_source",
                    priority="accuracy",
                    severity="medium",
                    reason="Manifest source failed collection and has no title.",
                )
            )
        else:
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title="",
                    field="title",
                    category="missing_fields",
                    rule="missing_title",
                    subrule="blank_or_null",
                    priority="accuracy",
                    severity="high",
                    reason="Critical field 'title' is missing or blank.",
                )
            )

    if _is_effectively_blank(record.source_url):
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field="source_url",
                category="missing_fields",
                rule="missing_source_url",
                subrule="blank_or_null",
                priority="accuracy",
                severity="high",
                reason="Critical field 'source_url' is missing or blank (breaks grounded citation).",
            )
        )

    if not record.is_catalog_book:
        return findings

    if _is_effectively_blank(record.author):
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field="author",
                category="missing_fields",
                rule="missing_author",
                subrule="blank_or_null",
                priority="accuracy",
                severity="medium",
                reason="Critical field 'author' is missing or blank.",
            )
        )

    # Year validation: required, 4-digit ASCII integer, plausible range [1450, current_year + 1].
    raw_year = record.year
    if raw_year is None or (
        isinstance(raw_year, str) and _is_effectively_blank(raw_year)
    ):
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field="year",
                category="missing_fields",
                rule="missing_year",
                subrule="blank_or_null",
                priority="accuracy",
                severity="medium",
                reason="Critical field 'year' is missing or blank.",
            )
        )
    else:
        max_year = current_year + 1
        parsed_year: int | None = None
        if isinstance(raw_year, bool):
            parsed_year = None
        elif isinstance(raw_year, int):
            parsed_year = raw_year
        elif isinstance(raw_year, str):
            stripped_y = raw_year.strip()
            if len(stripped_y) == 4 and stripped_y.isascii() and stripped_y.isdigit():
                parsed_year = int(stripped_y)
        if parsed_year is None:
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
                    field="year",
                    category="missing_fields",
                    rule="invalid_year",
                    subrule="non_numeric_or_malformed",
                    priority="accuracy",
                    severity="medium",
                    reason=f"Field 'year' must be a 4-digit integer, got {raw_year!r}.",
                    value_preview=str(raw_year),
                )
            )
        elif parsed_year < MIN_PLAUSIBLE_YEAR or parsed_year > max_year:
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
                    field="year",
                    category="missing_fields",
                    rule="invalid_year",
                    subrule="implausible_range",
                    priority="accuracy",
                    severity="medium",
                    reason=f"Field 'year' ({parsed_year}) is outside plausible range [{MIN_PLAUSIBLE_YEAR}, {max_year}].",
                    value_preview=str(raw_year),
                    details={
                        "year": parsed_year,
                        "min_year": MIN_PLAUSIBLE_YEAR,
                        "max_year": max_year,
                    },
                )
            )

    if _is_effectively_blank(record.kind):
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field="kind",
                category="missing_fields",
                rule="missing_kind",
                subrule="blank_or_null",
                priority="accuracy",
                severity="medium",
                reason="Critical field 'kind' / material type is missing or blank.",
            )
        )

    return findings


def _is_non_public_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped
        if mapped is not None and _is_non_public_ip(mapped):
            return True
        sixtofour = ip.sixtofour
        if sixtofour is not None and _is_non_public_ip(sixtofour):
            return True
        teredo = ip.teredo
        if teredo is not None and (
            _is_non_public_ip(teredo[0]) or _is_non_public_ip(teredo[1])
        ):
            return True
        # NAT64 local-use prefix (64:ff9b:1::/48) is always non-public.
        if ip in _IPV6_NAT64_LOCAL_NET:
            return True
        # NAT64 well-known prefix (64:ff9b::/96): check embedded IPv4 in low 32 bits.
        if ip in _IPV6_NAT64_WK_NET:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            if _is_non_public_ip(embedded):
                return True
        # Deprecated IPv4-compatible IPv6 (::/96, e.g. ::127.0.0.1) and SIIT (::ffff:0:0/96).
        hi96 = int(ip) >> 32
        if hi96 in (0, 0xFFFF0000):
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            if _is_non_public_ip(embedded):
                return True
    return False


def _parse_obfuscated_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """Detect decimal, hex, octal, or shorthand IPv4 literals (e.g. 2130706433, 0x7f000001, 0177.0.0.1)."""
    if not host or not host.isascii():
        return None
    parts = host.split(".")
    if not (1 <= len(parts) <= 4):
        return None
    if not all(_OBFUSCATED_IPV4_PART_RE.fullmatch(part) for part in parts):
        return None
    try:
        values: list[int] = []
        for part in parts:
            if part.startswith("0x"):
                values.append(int(part, 16))
            elif len(part) > 1 and part.startswith("0"):
                values.append(int(part, 8))
            else:
                values.append(int(part, 10))
    except ValueError:
        return None
    if len(values) == 1:
        num = values[0]
        if 0 <= num <= 0xFFFFFFFF:
            return ipaddress.IPv4Address(num)
        return None
    if any(v > 0xFF for v in values[:-1]):
        return None
    last_max = (1 << (8 * (5 - len(values)))) - 1
    if not (0 <= values[-1] <= last_max):
        return None
    addr = 0
    for idx, val in enumerate(values[:-1]):
        addr |= val << (8 * (3 - idx))
    addr |= values[-1]
    return ipaddress.IPv4Address(addr)


def _unicode_hostname_scripts(host: str) -> list[str]:
    scripts: set[str] = set()
    for ch in host:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            if name:
                scripts.add(name.split()[0])
    return sorted(scripts)


def _is_official_library_host(host: str) -> bool:
    return any(
        host == domain or host.endswith("." + domain)
        for domain in _OFFICIAL_LIBRARY_DOMAINS
    )


@lru_cache(maxsize=4096)
def _classify_hostname(
    raw_hostname: str,
) -> tuple[str, str, str, str, tuple[tuple[str, Any], ...]] | None:
    """Validate hostname for SSRF, homograph, punycode, syntax, and domain spoofing."""
    if ".." in raw_hostname:
        return (
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{raw_hostname}' contains consecutive dots.",
            (("hostname", raw_hostname),),
        )
    host = (
        raw_hostname[:-1].lower()
        if raw_hostname.endswith(".")
        else raw_hostname.lower()
    )
    if not host:
        return (
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{raw_hostname}' is empty.",
            (("hostname", raw_hostname),),
        )

    # IPv6 zone IDs (e.g., fe80::1%eth0 or fe80::1%25eth0) always reference a local interface.
    if "%" in host:
        if ":" in host:
            base_v6 = host.split("%", 1)[0]
            try:
                ipaddress.IPv6Address(base_v6)
            except ValueError:
                pass
            else:
                return (
                    "unsafe_url",
                    "ipv6_zone_id",
                    "security",
                    f"URL hostname '{raw_hostname}' contains an IPv6 zone identifier (local interface SSRF risk).",
                    (("hostname", raw_hostname),),
                )
        if any(tok in host for tok in ("%40", "%2f", "%5c", "%00", "%0a", "%0d")):
            return (
                "unsafe_url",
                "encoded_host_delimiter",
                "security",
                f"URL hostname '{raw_hostname}' contains percent-encoded delimiter or control characters.",
                (("hostname", raw_hostname),),
            )

    if host == "localhost" or host.endswith(_UNSAFE_HOST_SUFFIXES):
        return (
            "unsafe_url",
            "private_or_local_host",
            "security",
            f"URL points to local/internal host '{host}' (SSRF/non-public link).",
            (("hostname", host),),
        )

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if _is_non_public_ip(ip):
            return (
                "unsafe_url",
                "private_or_local_ip",
                "security",
                f"URL points to non-public/SSRF IP address '{host}'.",
                (("hostname", host),),
            )
        return None

    obf_ip = _parse_obfuscated_ipv4(host)
    if obf_ip is not None:
        if _is_non_public_ip(obf_ip):
            return (
                "unsafe_url",
                "private_or_local_ip",
                "security",
                f"URL uses obfuscated non-public/SSRF IP address '{host}' (resolves to {obf_ip}).",
                (("hostname", host), ("resolved_ip", str(obf_ip))),
            )
        return (
            "unsafe_url",
            "obfuscated_ip",
            "security",
            f"URL uses obfuscated numeric/hex/octal IP address '{host}' (resolves to {obf_ip}).",
            (("hostname", host), ("resolved_ip", str(obf_ip))),
        )

    if not host.isascii():
        # Check if normalizing IDNA dot equivalents reveals a private/SSRF IP (e.g. 127。0。0。1).
        if any(dot in host for dot in ("。", "．", "｡")):
            norm_dots = host.replace("。", ".").replace("．", ".").replace("｡", ".")
            norm_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
            try:
                norm_ip = ipaddress.ip_address(norm_dots)
            except ValueError:
                norm_ip = _parse_obfuscated_ipv4(norm_dots)
            if norm_ip is not None and _is_non_public_ip(norm_ip):
                return (
                    "unsafe_url",
                    "private_or_local_ip",
                    "security",
                    f"URL uses fullwidth/IDNA dot confusable IP '{raw_hostname}' (resolves to {norm_ip}).",
                    (("hostname", raw_hostname), ("resolved_ip", str(norm_ip))),
                )
        scripts = _unicode_hostname_scripts(host)
        return (
            "unsafe_url",
            "homograph_host",
            "security",
            f"URL hostname '{raw_hostname}' contains non-ASCII/homograph characters (scripts: {', '.join(scripts) or 'non-ASCII'}), risking IDN spoofing.",
            (
                ("hostname", raw_hostname),
                ("scripts", scripts),
                ("mixed_script", len(scripts) > 1),
            ),
        )

    if len(host) > 253:
        return (
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname exceeds RFC 1035 maximum length of 253 characters ({len(host)}).",
            (("hostname_length", len(host)),),
        )

    labels = host.split(".")
    puny_labels = [label for label in labels if label.startswith("xn--")]
    if puny_labels:
        try:
            decoded_host = host.encode("ascii").decode("idna")
        except UnicodeError:
            decoded_host = ""
        return (
            "unsafe_url",
            "punycode_host",
            "security",
            f"URL hostname '{host}' uses punycode IDN label(s) ({', '.join(puny_labels)}), risking homograph spoofing.",
            (
                ("hostname", host),
                ("punycode_labels", puny_labels),
                ("decoded_host", decoded_host),
            ),
        )

    if "." not in host:
        return (
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{raw_hostname}' is not a valid public domain.",
            (("hostname", raw_hostname),),
        )
    if (
        any(not _HOSTNAME_LABEL_RE.fullmatch(label) for label in labels)
        or len(labels[-1]) < 2
        or labels[-1].isdigit()
    ):
        return (
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{raw_hostname}' contains invalid labels.",
            (("hostname", raw_hostname),),
        )

    if not _is_official_library_host(host) and _SPOOFED_LIBRARY_HOST_RE.search(host):
        return (
            "unsafe_url",
            "spoofed_library_domain",
            "security",
            f"URL hostname '{host}' impersonates a UTH/LIC library domain via lookalike or subdomain spoofing.",
            (("hostname", host),),
        )

    return None


def _validate_single_url(
    record: NormalizedRecord,
    *,
    field_name: str,
    raw_url: str,
    out: list[Finding] | None = None,
) -> list[Finding]:
    """Static-only URL security & format checks (zero network calls)."""
    findings: list[Finding] = out if out is not None else []
    if _is_effectively_blank(raw_url):
        return findings

    # Fast path for clean ASCII https://host/path URLs (no alternation regex, zero closure allocation).
    if (
        raw_url.startswith("https://")
        and raw_url.isascii()
        and not _UNSAFE_OR_SPACE_ASCII_RE.search(raw_url)
        and ("%" not in raw_url or not _PCT_CONTROL_RE.search(raw_url))
    ):
        rest = raw_url[8:]
        slash = rest.find("/")
        if slash > 0:
            candidate_netloc = rest[:slash]
            if (
                "@" not in candidate_netloc
                and ":" not in candidate_netloc
                and "?" not in candidate_netloc
                and "#" not in candidate_netloc
                and "[" not in candidate_netloc
                and "]" not in candidate_netloc
                and candidate_netloc.lower() != "placeholder"
            ):
                host_issue = _classify_hostname(candidate_netloc)
                if host_issue is not None:
                    rule, subrule, priority, reason, detail_pairs = host_issue
                    findings.append(
                        Finding(
                            record_index=record.record_index,
                            record_id=record.record_id,
                            source_file=record.source_file,
                            schema=record.schema,
                            title=(record.title or "").strip(),
                            field=field_name,
                            category="urls",
                            rule=rule,
                            subrule=subrule,
                            priority=priority,
                            severity="high",
                            reason=reason,
                            value_preview=raw_url,
                            details=dict(detail_pairs),
                        )
                    )
                return findings

    def add(
        rule: str,
        subrule: str,
        priority: str,
        reason: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=(record.title or "").strip(),
                field=field_name,
                category="urls",
                rule=rule,
                subrule=subrule,
                priority=priority,
                severity="high",
                reason=reason,
                value_preview=raw_url,
                details=details,
            )
        )

    # Fast-path guard: standard http(s):// prefixes cannot be obfuscated dangerous schemes.
    if not raw_url.startswith(("https://", "http://")):
        # Bounded NFKC probe catches fullwidth/bidi-obfuscated schemes (e.g. ｊａｖａｓｃｒｉｐｔ：, \u202ejavascript:).
        prefix_window = raw_url[:128]
        if not prefix_window.isascii():
            prefix_window = unicodedata.normalize("NFKC", prefix_window)
        scheme_probe = _SCHEME_PROBE_STRIP_RE.sub("", prefix_window).lower()
        scheme_match = _SCHEME_PREFIX_RE.match(scheme_probe)
        if scheme_match:
            probed_scheme = scheme_match.group(1)
            if probed_scheme in _DANGEROUS_URL_SCHEMES:
                obfuscated = not raw_url.lower().startswith(f"{probed_scheme}:")
                add(
                    "unsafe_url",
                    "unsafe_scheme",
                    "security",
                    f"URL uses disallowed/dangerous scheme '{probed_scheme}:'"
                    + (
                        " (obfuscated with whitespace/control/confusable characters)"
                        if obfuscated
                        else ""
                    )
                    + " (only https permitted).",
                    details={"scheme": probed_scheme, "obfuscated": obfuscated},
                )
                return findings

    if _UNSAFE_URL_CHARS_RE.search(raw_url):
        add(
            "unsafe_url",
            "control_or_unsafe_chars",
            "security",
            "URL contains raw control characters or unsafe delimiters (<, >, \\).",
        )
        return findings

    if not raw_url.isascii() and _BIDI_CONTROL_RE.search(raw_url):
        add(
            "unsafe_url",
            "bidi_control_char",
            "security",
            "URL contains Unicode bidirectional override/isolate control characters (spoofing risk).",
        )
        return findings

    if "%" in raw_url:
        pct_match = _PCT_CONTROL_RE.search(raw_url)
        if pct_match:
            add(
                "unsafe_url",
                "encoded_control_char",
                "security",
                f"URL contains percent-encoded control character '{pct_match.group(0)}' (CRLF/null-byte injection risk).",
                details={"sequence": pct_match.group(0)},
            )
            return findings

    if not raw_url.isascii() and _CONFUSABLE_URL_DELIM_RE.search(raw_url):
        # Check if fullwidth dot hostname resolves to a non-public IP first for accurate subrule.
        if raw_url.startswith(("https://", "http://")):
            try:
                p_conf = urlsplit(raw_url)
                if p_conf.hostname:
                    host_issue = _classify_hostname(p_conf.hostname)
                    if host_issue is not None and host_issue[0] == "unsafe_url":
                        rule, subrule, priority, reason, detail_pairs = host_issue
                        add(rule, subrule, priority, reason, details=dict(detail_pairs))
                        return findings
            except ValueError:
                pass
        add(
            "unsafe_url",
            "confusable_delimiter",
            "security",
            "URL contains fullwidth or Unicode confusable delimiter characters (spoofing/parser-differential risk).",
        )
        return findings

    if not raw_url.startswith(("https://", "http://")):
        stripped_url = raw_url.strip()
        if stripped_url.startswith("//"):
            add(
                "unsafe_url",
                "protocol_relative",
                "security",
                "URL is protocol-relative ('//...'), allowing scheme downgrade or unintended host resolution.",
                details={"subtype": "protocol_relative"},
            )
            return findings

    if _WHITESPACE_RE.search(raw_url):
        add(
            "malformed_url",
            "contains_whitespace",
            "accuracy",
            "URL contains unencoded whitespace characters.",
        )
        return findings

    lowered = raw_url.lower()
    if lowered in _PLACEHOLDER_URLS:
        add(
            "malformed_url",
            "placeholder_url",
            "accuracy",
            f"URL is a placeholder value ({raw_url!r}).",
        )
        return findings

    # Relative path check before urlsplit.
    if raw_url.startswith(("/", "./", "../", "?")):
        add(
            "malformed_url",
            "relative_url",
            "accuracy",
            "URL is relative instead of an absolute https URL.",
        )
        return findings

    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        add(
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            "URL contains malformed IPv6 brackets or invalid authority syntax.",
        )
        return findings
    scheme = parsed.scheme.lower()
    if not scheme:
        add(
            "malformed_url",
            "missing_scheme",
            "accuracy",
            "URL is missing an https scheme.",
        )
        return findings

    if scheme not in ("http", "https"):
        add(
            "unsafe_url",
            "unsafe_scheme",
            "security",
            f"URL uses disallowed/unsafe scheme '{scheme}:' (only https permitted).",
            details={"scheme": scheme, "obfuscated": False},
        )
        return findings

    raw_netloc = parsed.netloc
    if not raw_netloc:
        add(
            "malformed_url",
            "missing_host",
            "accuracy",
            "URL is missing a valid hostname/netloc.",
        )
        return findings

    if "@" in raw_netloc:
        try:
            has_password = parsed.password is not None
        except ValueError:
            has_password = ":" in raw_netloc.rsplit("@", 1)[0]
        add(
            "unsafe_url",
            "embedded_credentials",
            "security",
            "URL contains embedded user credentials.",
            details={"has_password": has_password},
        )
        return findings

    if ":" not in raw_netloc and "[" not in raw_netloc and "]" not in raw_netloc:
        raw_hostname = raw_netloc
    else:
        try:
            raw_hostname = parsed.hostname
        except ValueError:
            add(
                "malformed_url",
                "invalid_hostname",
                "accuracy",
                "URL contains malformed IPv6 brackets or invalid hostname.",
            )
            return findings
        if not raw_hostname:
            add(
                "malformed_url",
                "missing_host",
                "accuracy",
                "URL is missing a valid hostname/netloc.",
            )
            return findings
        # Port syntax & range check (urlsplit.port raises ValueError on bad ports).
        try:
            port = parsed.port
        except ValueError:
            add(
                "malformed_url",
                "invalid_port",
                "accuracy",
                "URL contains a non-numeric or out-of-range port.",
            )
            return findings
        if port is not None and not (1 <= port <= 65535):
            add(
                "malformed_url",
                "invalid_port",
                "accuracy",
                f"URL port {port} is outside 1..65535.",
            )
            return findings
        # Catch empty port like 'https://host:/path' or 'https://[::1]:/path'
        if raw_netloc.endswith(":"):
            add(
                "malformed_url",
                "empty_port",
                "accuracy",
                "URL ends hostname with empty port colon ':'.",
            )
            return findings

    host_issue = _classify_hostname(raw_hostname)
    if host_issue is not None:
        rule, subrule, priority, reason, detail_pairs = host_issue
        add(rule, subrule, priority, reason, details=dict(detail_pairs))
        return findings

    if scheme == "http":
        host = raw_hostname.lower().rstrip(".")
        add(
            "unsafe_url",
            "insecure_http",
            "security",
            f"URL uses unencrypted 'http://' transport on '{host}' (HTTP downgrade risk; use 'https://').",
            details={"scheme": "http", "hostname": host},
        )
        return findings

    return findings


def _check_urls(
    record: NormalizedRecord, *, out: list[Finding] | None = None
) -> list[Finding]:
    findings: list[Finding] = out if out is not None else []
    if record.source_url and not _is_effectively_blank(record.source_url):
        _validate_single_url(
            record, field_name="source_url", raw_url=record.source_url, out=findings
        )
    if record.extra_urls:
        for field_name, extra_url in record.extra_urls:
            _validate_single_url(
                record, field_name=field_name, raw_url=extra_url, out=findings
            )
    return findings


def _marc_856_has_fulltext_signal(marc_fields: list[dict[str, str]]) -> bool:
    for entry in marc_fields:
        if entry["tag"] != "856":
            continue
        _, ind2, subfields = _parse_marc_value(entry["value"])
        if ind2 == "2":
            # Indicator 2 = '2' is a related resource (e.g., cover/TOC), not full text.
            continue
        urls = [val for code, val in subfields if code == "u"]
        labels = " ".join(val for code, val in subfields if code in ("y", "z", "3"))
        if ind2 in ("0", "1") and urls:
            return True
        if any(_DIGITAL_URL_LOWER_RE.search(url.lower()) for url in urls):
            return True
        if labels and _MARC_856_ONLINE_TEXT_LOWER_RE.search(labels.lower()):
            return True
    return False


def _marc_has_physical_signal(marc_fields: list[dict[str, str]]) -> bool:
    for entry in marc_fields:
        tag = entry["tag"]
        if tag not in ("090", "050", "300"):
            continue
        _, _, subfields = _parse_marc_value(entry["value"])
        joined = " ".join(val for _, val in subfields)
        if tag in ("090", "050") and joined:
            return True
        if tag == "300" and joined:
            joined_lower = joined.lower()
            if _MARC_300_PHYSICAL_LOWER_RE.search(
                joined_lower
            ) and not _MARC_300_DIGITAL_LOWER_RE.search(joined_lower):
                return True
    return False


def _has_digital_url_cue(url_lower: str) -> bool:
    if (
        "dspace" in url_lower
        or "thuvienso" in url_lower
        or "/handle/" in url_lower
        or "/bitstream/" in url_lower
        or ".pdf" in url_lower
        or ".epub" in url_lower
        or ".mobi" in url_lower
        or ".djvu" in url_lower
        or ".azw3" in url_lower
    ):
        return bool(_DIGITAL_URL_LOWER_RE.search(url_lower))
    return False


def _has_digital_text_cue(text_lower: str) -> bool:
    if "tài" in text_lower and ("số" in text_lower or "điện" in text_lower):
        if "tài liệu số" in text_lower or "tài liệu điện tử" in text_lower:
            return True
        if "liệu" in text_lower and _DIG_TAI_LIEU_RE.search(text_lower):
            return True
    if "điện" in text_lower and "tử" in text_lower:
        if (
            "sách điện tử" in text_lower
            or "bản điện tử" in text_lower
            or "toàn văn điện tử" in text_lower
            or "tạp chí điện tử" in text_lower
        ):
            return True
        if "sách" in text_lower and _DIG_SACH_DT_RE.search(text_lower):
            return True
        if "bản" in text_lower and _DIG_BAN_DT_RE.search(text_lower):
            return True
        if (
            "toàn" in text_lower
            and "văn" in text_lower
            and _DIG_TOAN_VAN_DT_RE.search(text_lower)
        ):
            return True
        if (
            "tạp" in text_lower
            and "chí" in text_lower
            and _DIG_TAP_CHI_DT_RE.search(text_lower)
        ):
            return True
    if (
        "tuyến" in text_lower
        and "đọc" in text_lower
        and (
            "đọc trực tuyến" in text_lower or _DIG_DOC_TRUC_TUYEN_RE.search(text_lower)
        )
    ):
        return True
    if (
        "tải" in text_lower
        and "toàn" in text_lower
        and "văn" in text_lower
        and ("tải toàn văn" in text_lower or _DIG_TAI_TOAN_VAN_RE.search(text_lower))
    ):
        return True
    if (
        "ebook" in text_lower
        or "e-book" in text_lower
        or "e-journal" in text_lower
        or ".pdf" in text_lower
        or ".epub" in text_lower
        or ("electronic" in text_lower and "resource" in text_lower)
        or (
            "online" in text_lower
            and ("resource" in text_lower or "full" in text_lower)
        )
        or (
            "digital" in text_lower
            and (
                "copy" in text_lower
                or "edition" in text_lower
                or "resource" in text_lower
            )
        )
    ):
        return bool(_DIG_EN_RE.search(text_lower))
    return False


def _has_physical_text_cue(text_lower: str) -> bool:
    if "sách" in text_lower:
        if "sách truyền thống" in text_lower or "sách giấy" in text_lower:
            return True
        if "giấy" in text_lower and _PHYS_SACH_GIAY_RE.search(text_lower):
            return True
        if (
            "truyền" in text_lower
            and "thống" in text_lower
            and _PHYS_SACH_TT_RE.search(text_lower)
        ):
            return True
    if "bản" in text_lower:
        if "in" in text_lower and _PHYS_BAN_IN_RE.search(text_lower):
            return True
        if "rỗi" in text_lower and (
            "bản rỗi" in text_lower or _PHYS_BAN_ROI_RE.search(text_lower)
        ):
            return True
    if (
        "xếp" in text_lower
        and "giá" in text_lower
        and ("ký hiệu xếp giá" in text_lower or _PHYS_XEP_GIA_RE.search(text_lower))
    ):
        return True
    if "kệ" in text_lower and (
        "vị trí kệ" in text_lower
        or "kệ sách" in text_lower
        or _PHYS_VI_TRI_KE_RE.search(text_lower)
        or _PHYS_KE_SACH_RE.search(text_lower)
    ):
        return True
    if (
        "mượn" in text_lower
        and "kho" in text_lower
        and ("kho mượn" in text_lower or _PHYS_KHO_MUON_RE.search(text_lower))
    ):
        return True
    if (
        ("print" in text_lower and ("only" in text_lower or "copy" in text_lower))
        or ("shelf" in text_lower and "location" in text_lower)
        or ("call" in text_lower and "number" in text_lower)
    ):
        return bool(_PHYS_EN_RE.search(text_lower))
    return False


def _check_kind_classification(
    record: NormalizedRecord, *, out: list[Finding] | None = None
) -> list[Finding]:
    findings: list[Finding] = out if out is not None else []
    if not record.is_catalog_book:
        return findings
    raw_kind = (record.kind or "").strip()
    if not raw_kind or _is_effectively_blank(raw_kind):
        return findings

    normalized_kind = raw_kind.lower()
    if normalized_kind not in ALLOWED_KINDS:
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=(record.title or "").strip(),
                field="kind",
                category="kind_classification",
                rule="invalid_kind",
                subrule="disallowed_value",
                priority="accuracy",
                severity="high",
                reason=f"Field 'kind' value {raw_kind!r} is outside allowed catalog types {sorted(ALLOWED_KINDS)}.",
                value_preview=raw_kind,
            )
        )
        return findings

    source_url = (record.source_url or "").strip()
    source_url_lower = source_url.lower()
    has_digital_url = bool(
        source_url_lower and _has_digital_url_cue(source_url_lower)
    ) or (
        bool(record.extra_urls)
        and any(_has_digital_url_cue(u.lower()) for _, u in record.extra_urls if u)
    )
    has_digital_category = bool(record.categories) and any(
        c in OPAC_DIGITAL_CATEGORIES for c in record.categories
    )
    mat_lower = record.material_type.lower() if record.material_type else ""
    has_digital_material = bool(
        mat_lower and _DIGITAL_MATERIAL_LOWER_RE.search(mat_lower)
    )
    has_marc_856_online = (
        _marc_856_has_fulltext_signal(record.marc_fields)
        if record.marc_fields
        else False
    )

    if normalized_kind == "digital":
        if (
            has_digital_url
            or has_digital_category
            or has_digital_material
            or has_marc_856_online
        ):
            return findings

        has_physical_material = bool(
            mat_lower and _PHYSICAL_MATERIAL_LOWER_RE.search(mat_lower)
        )
        has_physical_holdings = bool(
            record.call_number.strip() or record.holdings.strip()
        )
        combined_lower = (
            f"{record.title or ''} {record.subjects} {record.description} {record.material_type}"
        ).lower()
        has_physical_text = bool(
            combined_lower and _has_physical_text_cue(combined_lower)
        )
        has_marc_physical = (
            _marc_has_physical_signal(record.marc_fields)
            if record.marc_fields
            else False
        )
        has_physical_category = bool(record.categories) and all(
            c in OPAC_PHYSICAL_CATEGORIES for c in record.categories
        )

        physical_reasons: list[str] = []
        if has_physical_material:
            physical_reasons.append(
                f"print-only material_type ({record.material_type!r})"
            )
        if has_physical_holdings:
            physical_reasons.append("physical call number / shelf holdings")
        if has_physical_text:
            physical_reasons.append("print-only text cue (bản in/sách giấy/xếp giá)")
        if has_marc_physical:
            physical_reasons.append("MARC print carrier/call number")
        if has_physical_category and _OPAC_HOST_LOWER_RE.search(source_url_lower):
            physical_reasons.append(
                f"OPAC print category ({','.join(record.categories)})"
            )

        if physical_reasons:
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=(record.title or "").strip(),
                    field="kind",
                    category="kind_classification",
                    rule="kind_mismatch",
                    subrule="digital_with_physical_signals",
                    priority="accuracy",
                    severity="high",
                    reason="Record labeled kind='digital' shows strong physical-print-only signals without digital backing: "
                    + "; ".join(physical_reasons)
                    + ".",
                    value_preview=raw_kind,
                    details={"signals": physical_reasons},
                )
            )
        return findings

    # normalized_kind == "books"
    digital_reasons: list[str] = []
    if has_digital_url:
        digital_reasons.append("digital/DSpace/file URL")
    if has_digital_category:
        digital_reasons.append(f"OPAC digital category ({','.join(record.categories)})")
    if has_digital_material:
        digital_reasons.append(f"digital material_type ({record.material_type!r})")

    combined_lower = (
        f"{record.title or ''} {record.subjects} {record.description} {record.material_type}"
    ).lower()
    has_digital_text = bool(combined_lower and _has_digital_text_cue(combined_lower))

    if has_marc_856_online or has_digital_text:
        has_any_physical = (
            bool(mat_lower and _PHYSICAL_MATERIAL_LOWER_RE.search(mat_lower))
            or bool(record.call_number.strip() or record.holdings.strip())
            or (
                _marc_has_physical_signal(record.marc_fields)
                if record.marc_fields
                else False
            )
            or bool(combined_lower and _has_physical_text_cue(combined_lower))
        )
        if has_marc_856_online and not has_any_physical:
            digital_reasons.append(
                "MARC 856 full-text/online access without physical signal"
            )
        if has_digital_text and not has_any_physical:
            digital_reasons.append(
                "strong digital text cue (ebook/tài liệu số/đọc trực tuyến/electronic resource)"
            )

    if digital_reasons:
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=(record.title or "").strip(),
                field="kind",
                category="kind_classification",
                rule="kind_mismatch",
                subrule="books_with_digital_signals",
                priority="accuracy",
                severity="high",
                reason="Record labeled kind='books' (physical) shows strong digital signals: "
                + "; ".join(digital_reasons)
                + ".",
                value_preview=raw_kind,
                details={"signals": digital_reasons},
            )
        )

    return findings


def _find_mojibake(text: str) -> str | None:
    if text.isascii():
        return None
    if (
        "áº" not in text
        and "á»" not in text
        and "â€" not in text
        and "â\x80" not in text
        and "Ã" not in text
        and "Â" not in text
        and "Ä" not in text
        and "Æ" not in text
        and "Ð" not in text
        and "Ñ" not in text
    ):
        return None
    match = _MOJIBAKE_RE.search(text)
    if match:
        return match.group(0)
    # Catch CP1252 mojibake of uppercase Ô ('Ã”') or Ò ('Ã’') when not closing a valid Vietnamese quote like “XÃ”.
    if "Ã" in text:
        for seq, opener in (("Ã”", "“"), ("Ã’", "‘")):
            pos = text.find(seq)
            if pos != -1 and opener not in text[:pos]:
                return seq
    return None


def _find_html_entities(text: str) -> list[str]:
    if "&" not in text:
        return []
    found: list[str] = []
    for match in _HTML_NAMED_ENTITY_RE.finditer(text):
        name = match.group(1)
        if f"{name};" in html.entities.html5:
            found.append(match.group(0))
    for match in _HTML_NUMERIC_ENTITY_RE.finditer(text):
        found.append(match.group(0))
    return list(dict.fromkeys(found))


def _check_encoding_and_entities(
    record: NormalizedRecord, *, out: list[Finding] | None = None
) -> list[Finding]:
    findings: list[Finding] = out if out is not None else []
    text_fields = record.text_fields
    extra_url = (
        record.source_url
        if record.source_url and "source_url" not in text_fields
        else None
    )
    if not text_fields and not extra_url:
        return findings

    # Single record-level pre-screen avoids per-field regex/substring scans on >90% of clean records.
    if extra_url:
        joined = (
            "\n".join(text_fields.values()) + "\n" + extra_url
            if text_fields
            else extra_url
        )
    else:
        joined = "\n".join(text_fields.values())

    has_bad = bool(_BAD_CODEPOINT_RE.search(joined))
    has_amp = "&" in joined
    has_moji = (not joined.isascii()) and (
        "áº" in joined
        or "á»" in joined
        or "â€" in joined
        or "â\x80" in joined
        or "Ã" in joined
        or "Â" in joined
        or "Ä" in joined
        or "Æ" in joined
        or "Ð" in joined
        or "Ñ" in joined
    )
    if not (has_bad or has_amp or has_moji):
        return findings

    title_str: str | None = None
    items: list[tuple[str, str]] = list(text_fields.items())
    if extra_url:
        items.append(("source_url", extra_url))

    for field_name, text in items:
        if not text:
            continue
        if has_bad and _BAD_CODEPOINT_RE.search(text):
            if title_str is None:
                title_str = (record.title or "").strip()
            if "\ufffd" in text:
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="replacement_char",
                        priority="accuracy",
                        severity="high",
                        reason=f"Field '{field_name}' contains Unicode replacement character U+FFFD (REPLACEMENT CHARACTER).",
                        value_preview=text,
                    )
                )

            if _SURROGATE_RE.search(text):
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="lone_surrogate",
                        priority="accuracy",
                        severity="high",
                        reason=f"Field '{field_name}' contains lone UTF-16 surrogate code point(s).",
                        value_preview=text,
                    )
                )

            ctrl_match = _CONTROL_CHAR_RE.search(text)
            if ctrl_match:
                code = ord(ctrl_match.group(0))
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="control_char",
                        priority="accuracy",
                        severity="high",
                        reason=f"Field '{field_name}' contains non-printable control character U+{code:04X}.",
                        value_preview=text,
                        details={"codepoint": f"U+{code:04X}"},
                    )
                )

            bidi_match = _BIDI_CONTROL_RE.search(text)
            if bidi_match:
                code = ord(bidi_match.group(0))
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="bidi_control_char",
                        priority="security",
                        severity="high",
                        reason=f"Field '{field_name}' contains Unicode bidi override/isolate control character U+{code:04X} (spoofing risk).",
                        value_preview=text,
                        details={"codepoint": f"U+{code:04X}"},
                    )
                )

        if has_moji:
            moji_seq = _find_mojibake(text)
            if moji_seq:
                if title_str is None:
                    title_str = (record.title or "").strip()
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="mojibake",
                        priority="accuracy",
                        severity="high",
                        reason=f"Field '{field_name}' contains likely UTF-8/Latin-1/CP1252 mojibake sequence {moji_seq!r}.",
                        value_preview=text,
                        details={"sequence": moji_seq},
                    )
                )

        if has_amp and "&" in text:
            entities = _find_html_entities(text)
            if entities:
                if title_str is None:
                    title_str = (record.title or "").strip()
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="encoding",
                        rule="encoding_error",
                        subrule="html_entity",
                        priority="security",
                        severity="medium",
                        reason=f"Field '{field_name}' contains unescaped HTML entity/entities: {', '.join(entities[:5])}.",
                        value_preview=text,
                        details={"entities": entities[:10]},
                    )
                )

    return findings


def _check_speed_hygiene(
    record: NormalizedRecord, *, out: list[Finding] | None = None
) -> list[Finding]:
    """Flag catalog data anomalies that force runtime sanitization or bloat candidate scans."""
    findings: list[Finding] = out if out is not None else []
    if not record.is_catalog_book:
        return findings
    title_str: str | None = None

    title_val = record.title or ""
    author_val = record.author or ""
    subjects_val = record.subjects
    desc_val = record.description
    url_val = record.source_url or ""

    if (
        len(title_val) > BOOK_FIELD_LIMITS["title"]
        or len(author_val) > BOOK_FIELD_LIMITS["author"]
        or len(subjects_val) > BOOK_FIELD_LIMITS["subjects"]
        or len(desc_val) > BOOK_FIELD_LIMITS["description"]
        or len(url_val) > BOOK_FIELD_LIMITS["source_url"]
    ):
        for field_name, val, max_len in (
            ("title", title_val, BOOK_FIELD_LIMITS["title"]),
            ("author", author_val, BOOK_FIELD_LIMITS["author"]),
            ("subjects", subjects_val, BOOK_FIELD_LIMITS["subjects"]),
            ("description", desc_val, BOOK_FIELD_LIMITS["description"]),
            ("source_url", url_val, BOOK_FIELD_LIMITS["source_url"]),
        ):
            if len(val) > max_len:
                if title_str is None:
                    title_str = title_val.strip()
                findings.append(
                    Finding(
                        record_index=record.record_index,
                        record_id=record.record_id,
                        source_file=record.source_file,
                        schema=record.schema,
                        title=title_str,
                        field=field_name,
                        category="speed_hygiene",
                        rule="speed_oversized_field",
                        subrule="exceeds_book_input_limit",
                        priority="speed",
                        severity="low",
                        reason=f"Field '{field_name}' length ({len(val)}) exceeds BookInput limit ({max_len}), bloating FTS/embedding chunks.",
                        value_preview=val,
                        details={"length": len(val), "limit": max_len},
                    )
                )

    for field_name, val in (("description", desc_val), ("subjects", subjects_val)):
        if not val:
            continue
        if (
            len(val) >= 33
            and ("bản " in val or "Bản " in val or "BẢN " in val)
            and _SNAPSHOT_DISCLAIMER_LOWER_RE.search(val.lower())
        ):
            if title_str is None:
                title_str = title_val.strip()
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
                    field=field_name,
                    category="speed_hygiene",
                    rule="speed_dirty_text",
                    subrule="snapshot_boilerplate",
                    priority="speed",
                    severity="low",
                    reason=f"Field '{field_name}' contains snapshot disclaimer boilerplate requiring runtime regex stripping.",
                    value_preview=val,
                )
            )
        if "<" in val and ">" in val and _RAW_HTML_TAG_RE.search(val):
            if title_str is None:
                title_str = title_val.strip()
            findings.append(
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
                    field=field_name,
                    category="speed_hygiene",
                    rule="speed_dirty_text",
                    subrule="raw_html_markup",
                    priority="speed",
                    severity="low",
                    reason=f"Field '{field_name}' contains raw HTML tags polluting FTS5 tokens and requiring sanitization.",
                    value_preview=val,
                )
            )

    return findings


_blake2b = hashlib.blake2b


def _pack_record_ref(record_id: str, record_index: int) -> int | tuple[str, int]:
    """Pack canonical non-negative integer record_id + record_index into one compact int."""
    if (
        0 <= record_index < (1 << 30)
        and record_id
        and (
            ("1" <= record_id[0] <= "9" or record_id == "0")
            and record_id.isascii()
            and record_id.isdigit()
        )
    ):
        rid = int(record_id)
        if rid < (1 << 32):
            return (record_index << 32) | rid
    return (record_id, record_index)


def _unpack_record_ref(ref: int | tuple[str, int]) -> tuple[str, int]:
    if isinstance(ref, int):
        return str(ref & 0xFFFFFFFF), ref >> 32
    return ref


def _digest_key(text: str) -> bytes:
    """128-bit BLAKE2b digest for compact, collision-safe streaming dedup keys."""
    if text.isascii():
        return _blake2b(text.encode("ascii"), digest_size=16).digest()
    return _blake2b(text.encode("utf-8", "surrogatepass"), digest_size=16).digest()


class _DuplicateTracker:
    """Memory-efficient streaming duplicate tracker storing 128-bit digests and packed refs."""

    __slots__ = ("isbn_first", "ta_first", "url_first")

    def __init__(self) -> None:
        self.isbn_first: dict[str, int | tuple[str, int]] = {}
        self.ta_first: dict[bytes, int | tuple[str, int]] = {}
        self.url_first: dict[bytes, int | tuple[str, int]] = {}

    def clear(self) -> None:
        self.isbn_first.clear()
        self.ta_first.clear()
        self.url_first.clear()

    def check_record(
        self, rec: NormalizedRecord, *, out: list[Finding] | None = None
    ) -> list[Finding]:
        findings: list[Finding] = out if out is not None else []
        title_str: str | None = None
        rec_ref: int | tuple[str, int] | None = None

        # 1. Duplicate normalized ISBN-10 / ISBN-13.
        if rec.isbns:
            seen_in_record: set[str] = set()
            for raw_isbn in rec.isbns:
                norm = normalize_isbn(raw_isbn)
                if not norm or norm in seen_in_record:
                    continue
                seen_in_record.add(norm)
                first = self.isbn_first.get(norm)
                if first is None:
                    if rec_ref is None:
                        rec_ref = _pack_record_ref(rec.record_id, rec.record_index)
                    self.isbn_first[norm] = rec_ref
                else:
                    first_id, first_idx = _unpack_record_ref(first)
                    if title_str is None:
                        title_str = (rec.title or "").strip()
                    findings.append(
                        Finding(
                            record_index=rec.record_index,
                            record_id=rec.record_id,
                            source_file=rec.source_file,
                            schema=rec.schema,
                            title=title_str,
                            field="isbn",
                            category="duplicates",
                            rule="duplicate_isbn",
                            subrule="normalized_isbn_collision",
                            priority="accuracy",
                            severity="high",
                            reason=f"Normalized ISBN '{norm}' duplicates record '{first_id}' (index {first_idx}).",
                            value_preview=raw_isbn,
                            details={
                                "normalized_isbn": norm,
                                "duplicate_of_id": first_id,
                                "duplicate_of_index": first_idx,
                            },
                        )
                    )

        # 2. Duplicate normalized (title, author).
        if rec.is_catalog_book and rec.title and rec.author:
            norm_title = normalize_vietnamese_text(rec.title)
            if norm_title:
                norm_author = _normalize_vietnamese_cached(rec.author)
                if norm_author:
                    ta_key = _digest_key(f"{norm_title}\x00{norm_author}")
                    first = self.ta_first.get(ta_key)
                    if first is None:
                        if rec_ref is None:
                            rec_ref = _pack_record_ref(rec.record_id, rec.record_index)
                        self.ta_first[ta_key] = rec_ref
                    else:
                        first_id, first_idx = _unpack_record_ref(first)
                        if title_str is None:
                            title_str = (rec.title or "").strip()
                        findings.append(
                            Finding(
                                record_index=rec.record_index,
                                record_id=rec.record_id,
                                source_file=rec.source_file,
                                schema=rec.schema,
                                title=title_str,
                                field="title+author",
                                category="duplicates",
                                rule="duplicate_title_author",
                                subrule="normalized_title_author_collision",
                                priority="accuracy",
                                severity="medium",
                                reason=f"Normalized title+author ('{norm_title}' / '{norm_author}') duplicates record '{first_id}' (index {first_idx}).",
                                value_preview=f"{rec.title} — {rec.author}",
                                details={
                                    "normalized_title": norm_title,
                                    "normalized_author": norm_author,
                                    "duplicate_of_id": first_id,
                                    "duplicate_of_index": first_idx,
                                },
                            )
                        )

        # 3. Duplicate normalized source_url.
        if rec.source_url:
            norm_url = normalize_url_for_dedup(rec.source_url)
            if norm_url:
                url_key = _digest_key(norm_url)
                first = self.url_first.get(url_key)
                if first is None:
                    if rec_ref is None:
                        rec_ref = _pack_record_ref(rec.record_id, rec.record_index)
                    self.url_first[url_key] = rec_ref
                else:
                    first_id, first_idx = _unpack_record_ref(first)
                    if title_str is None:
                        title_str = (rec.title or "").strip()
                    findings.append(
                        Finding(
                            record_index=rec.record_index,
                            record_id=rec.record_id,
                            source_file=rec.source_file,
                            schema=rec.schema,
                            title=title_str,
                            field="source_url",
                            category="duplicates",
                            rule="duplicate_source_url",
                            subrule="normalized_url_collision",
                            priority="accuracy",
                            severity="high",
                            reason=f"Source URL '{norm_url}' duplicates record '{first_id}' (index {first_idx}).",
                            value_preview=rec.source_url,
                            details={
                                "normalized_url": norm_url,
                                "duplicate_of_id": first_id,
                                "duplicate_of_index": first_idx,
                            },
                        )
                    )

        return findings


def _check_duplicates(records: list[NormalizedRecord]) -> list[Finding]:
    tracker = _DuplicateTracker()
    findings: list[Finding] = []
    for rec in records:
        tracker.check_record(rec, out=findings)
    return findings


def _infer_dataset_scope(
    input_paths: list[Path], explicit_scope: str | None
) -> tuple[str, str]:
    if explicit_scope:
        return explicit_scope, f"Custom dataset scope: {explicit_scope}."
    data_dir = (REPO_ROOT / "data").resolve()
    resolved_inputs = [Path(p).resolve() for p in input_paths]
    all_under_repo_data = all(
        p == data_dir or data_dir in p.parents for p in resolved_inputs
    )
    if all_under_repo_data:
        return (
            "repo_sample_data",
            "Auditing tracked repository sample/seed data under data/ — NOT the ~27,969-book local production SQLite catalog (22,401 OPAC + 5,568 DSpace).",
        )
    return (
        "external_or_runtime_dataset",
        "Auditing user-supplied catalog fixture or local runtime dataset (strictly read-only).",
    )


def _expand_input_paths(input_paths: list[Path]) -> list[tuple[Path, bool]]:
    expanded: list[tuple[Path, bool]] = []
    for raw_path in input_paths:
        path = Path(raw_path)
        if not path.exists():
            raise FileNotFoundError(f"Input path does not exist: {path}")
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() in (
                    ".json",
                    ".jsonl",
                    ".ndjson",
                    ".sqlite3",
                    ".sqlite",
                    ".db",
                ):
                    expanded.append((child, True))
        else:
            expanded.append((path, False))
    return expanded


def audit_inputs(
    input_paths: list[Path],
    *,
    dataset_scope: str | None = None,
    current_year: int | None = None,
) -> dict[str, Any]:
    """Run the full read-only catalog quality audit and return structured JSON dict."""
    started = time.perf_counter()
    now = datetime.now(UTC)
    ref_year = current_year if current_year is not None else now.year

    expanded = _expand_input_paths(input_paths)
    unique_input_files = len({p.resolve() for p, _ in expanded}) == len(expanded)
    source_files: list[dict[str, Any]] = []
    skipped_files: list[dict[str, str]] = []
    findings: list[Finding] = []
    dup_tracker = _DuplicateTracker()
    schemas_counter: Counter[str] = Counter()
    affected_keys: set[tuple[str, int, str]] | None = (
        None if unique_input_files else set()
    )
    affected_records_count = 0
    total_records = 0

    def _audit_stream(
        record_iter: Iterator[NormalizedRecord], tracker: _DuplicateTracker
    ) -> int:
        nonlocal total_records, affected_records_count
        file_count = 0
        for rec in record_iter:
            file_count += 1
            total_records += 1
            schemas_counter[rec.schema] += 1
            before_len = len(findings)
            _check_missing_fields(rec, current_year=ref_year, out=findings)
            _check_urls(rec, out=findings)
            _check_kind_classification(rec, out=findings)
            _check_encoding_and_entities(rec, out=findings)
            _check_speed_hygiene(rec, out=findings)
            tracker.check_record(rec, out=findings)
            if len(findings) > before_len:
                if affected_keys is None:
                    affected_records_count += 1
                else:
                    affected_keys.add(
                        (rec.source_file, rec.record_index, rec.record_id)
                    )
        return file_count

    for file_path, from_dir in expanded:
        label = _display_path(file_path)
        suffix = file_path.suffix.lower()
        sha256 = _file_sha256(file_path)

        if suffix in (".sqlite3", ".sqlite", ".db"):
            count = _audit_stream(_iter_sqlite_catalog(file_path, label), dup_tracker)
            source_files.append(
                {
                    "path": label,
                    "schema": "sqlite_catalog",
                    "records": count,
                    "sha256": sha256,
                }
            )
        elif suffix in (".jsonl", ".ndjson"):
            file_parse_findings: list[Finding] = []
            records, schema = load_jsonl_catalog(file_path, label, file_parse_findings)
            findings.extend(file_parse_findings)
            count = _audit_stream(iter(records), dup_tracker)
            source_files.append(
                {
                    "path": label,
                    "schema": schema,
                    "records": count,
                    "sha256": sha256,
                }
            )
        elif suffix == ".json":
            file_parse_findings = []
            records, schema, skip_reason = load_json_file(
                file_path, label, file_parse_findings, from_directory_scan=from_dir
            )
            findings.extend(file_parse_findings)
            if skip_reason is not None:
                skipped_files.append(
                    {"path": label, "schema": schema, "reason": skip_reason}
                )
            else:
                count = _audit_stream(iter(records), dup_tracker)
                source_files.append(
                    {
                        "path": label,
                        "schema": schema,
                        "records": count,
                        "sha256": sha256,
                    }
                )
        else:
            skipped_files.append(
                {
                    "path": label,
                    "schema": "unsupported",
                    "reason": f"Unsupported extension: {suffix}",
                }
            )

    # Release streaming deduplication state and caches BEFORE serializing findings to minimize peak RAM.
    dup_tracker.clear()
    del dup_tracker
    _normalize_vietnamese_cached.cache_clear()

    # Deterministic ordering for reproducible reports and tests.
    findings.sort(
        key=lambda item: (
            item.source_file,
            item.record_index,
            -SEVERITY_ORDER.get(item.severity, 0),
            item.category,
            item.rule,
            item.field,
        )
    )

    if affected_keys is None:
        affected_records = affected_records_count
    else:
        affected_records = len(affected_keys)
        affected_keys.clear()
    clean_records = total_records - affected_records
    pass_rate_pct = (
        round((clean_records / total_records) * 100.0, 2)
        if total_records
        else (0.0 if findings else 100.0)
    )

    by_severity = {"high": 0, "medium": 0, "low": 0}
    by_priority = {"security": 0, "accuracy": 0, "speed": 0}
    by_category = {
        "duplicates": 0,
        "missing_fields": 0,
        "urls": 0,
        "kind_classification": 0,
        "encoding": 0,
        "speed_hygiene": 0,
    }
    by_rule: Counter[str] = Counter()
    by_subrule: Counter[str] = Counter()
    missing_filter_rules = frozenset(
        {
            "missing_year",
            "invalid_year",
            "missing_kind",
            "invalid_kind",
            "missing_author",
        }
    )

    # Convert Finding objects to dicts in-place so objects are freed as dicts are built.
    total_findings = len(findings)
    finding_dicts: list[Any] = findings
    if unique_input_files:
        duplicate_bloat_count = 0
        missing_filter_count = 0
        dirty_text_count = 0
        last_dup_key: tuple[str, int, str] | None = None
        last_miss_key: tuple[str, int, str] | None = None
        last_dirty_key: tuple[str, int, str] | None = None
        for idx_f in range(total_findings):
            item = finding_dicts[idx_f]
            by_severity[item.severity] = by_severity.get(item.severity, 0) + 1
            by_priority[item.priority] = by_priority.get(item.priority, 0) + 1
            by_category[item.category] = by_category.get(item.category, 0) + 1
            by_rule[item.rule] += 1
            by_subrule[f"{item.rule}:{item.subrule}"] += 1
            if item.category == "duplicates":
                rec_key = (item.source_file, item.record_index, item.record_id)
                if rec_key != last_dup_key:
                    last_dup_key = rec_key
                    duplicate_bloat_count += 1
            elif item.category == "speed_hygiene":
                rec_key = (item.source_file, item.record_index, item.record_id)
                if rec_key != last_dirty_key:
                    last_dirty_key = rec_key
                    dirty_text_count += 1
            if item.rule in missing_filter_rules:
                rec_key = (item.source_file, item.record_index, item.record_id)
                if rec_key != last_miss_key:
                    last_miss_key = rec_key
                    missing_filter_count += 1
            finding_dicts[idx_f] = item.to_dict()
    else:
        duplicate_bloat_keys: set[tuple[str, int, str]] = set()
        missing_filter_keys: set[tuple[str, int, str]] = set()
        dirty_text_keys: set[tuple[str, int, str]] = set()
        for idx_f in range(total_findings):
            item = finding_dicts[idx_f]
            by_severity[item.severity] = by_severity.get(item.severity, 0) + 1
            by_priority[item.priority] = by_priority.get(item.priority, 0) + 1
            by_category[item.category] = by_category.get(item.category, 0) + 1
            by_rule[item.rule] += 1
            by_subrule[f"{item.rule}:{item.subrule}"] += 1
            if item.category == "duplicates":
                duplicate_bloat_keys.add(
                    (item.source_file, item.record_index, item.record_id)
                )
            elif item.category == "speed_hygiene":
                dirty_text_keys.add(
                    (item.source_file, item.record_index, item.record_id)
                )
            if item.rule in missing_filter_rules:
                missing_filter_keys.add(
                    (item.source_file, item.record_index, item.record_id)
                )
            finding_dicts[idx_f] = item.to_dict()
        duplicate_bloat_count = len(duplicate_bloat_keys)
        missing_filter_count = len(missing_filter_keys)
        dirty_text_count = len(dirty_text_keys)
        duplicate_bloat_keys.clear()
        missing_filter_keys.clear()
        dirty_text_keys.clear()

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    records_per_second = (
        round(total_records / (elapsed_ms / 1000.0), 1) if elapsed_ms > 0 else 0.0
    )

    scope_label, scope_note = _infer_dataset_scope(input_paths, dataset_scope)
    schemas_detected = dict(sorted(schemas_counter.items()))

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "recorded_at": now.isoformat(),
        "provenance": {
            "read_only": True,
            "network_calls": 0,
            "dataset_scope": scope_label,
            "scope_note": scope_note,
            "source_files": source_files,
            "skipped_files": skipped_files,
        },
        "summary": {
            "total_records": total_records,
            "clean_records": clean_records,
            "affected_records": affected_records,
            "total_findings": total_findings,
            "pass_rate_pct": pass_rate_pct,
            "by_severity": by_severity,
            "by_priority": by_priority,
            "by_category": by_category,
            "by_rule": dict(sorted(by_rule.items())),
            "by_subrule": dict(sorted(by_subrule.items())),
            "schemas_detected": schemas_detected,
            "speed_metrics": {
                "elapsed_ms": elapsed_ms,
                "records_per_second": records_per_second,
                "duplicate_bloat_records": duplicate_bloat_count,
                "duplicate_bloat_pct": round(
                    (duplicate_bloat_count / total_records) * 100.0, 2
                )
                if total_records
                else 0.0,
                "missing_filter_field_records": missing_filter_count,
                "dirty_text_records": dirty_text_count,
            },
        },
        "findings": finding_dicts,
    }


def _md_cell(value: Any, *, limit: int = 120) -> str:
    text = _safe_display(value, limit=limit)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    """Render an audit report dict into a readable GitHub-Flavored Markdown summary."""
    prov = report["provenance"]
    summary = report["summary"]
    speed = summary["speed_metrics"]
    lines: list[str] = [
        "# Catalog Quality Audit Report",
        "",
        "## Provenance & Scope",
        f"- **Tool:** `{report['tool']}` v{report['version']}",
        f"- **Recorded At (UTC):** `{report['recorded_at']}`",
        f"- **Read-Only Mode:** `{str(prov['read_only']).lower()}` (network calls: `{prov['network_calls']}`)",
        f"- **Dataset Scope:** `{prov['dataset_scope']}`",
        f"- **Scope Note:** {prov['scope_note']}",
        "",
        "### Source Files Audited",
    ]
    if prov["source_files"]:
        lines.extend(
            [
                "| File | Schema | Records | SHA-256 (prefix) |",
                "| --- | --- | ---: | --- |",
            ]
        )
        for src in prov["source_files"]:
            lines.append(
                f"| `{_md_cell(src['path'])}` | `{src['schema']}` | {src['records']} | `{src['sha256'][:16]}` |"
            )
    else:
        lines.append("- None")

    if prov["skipped_files"]:
        lines.extend(["", "### Skipped Non-Catalog Files"])
        for skipped in prov["skipped_files"]:
            lines.append(
                f"- `{skipped['path']}` (`{skipped['schema']}`): {skipped['reason']}"
            )

    lines.extend(
        [
            "",
            "## Summary",
            "| Metric | Value |",
            "| --- | ---: |",
            f"| Total Records | {summary['total_records']} |",
            f"| Clean Records | {summary['clean_records']} |",
            f"| Affected Records | {summary['affected_records']} |",
            f"| Clean Pass Rate | {summary['pass_rate_pct']:.2f}% |",
            f"| Total Findings | {summary['total_findings']} |",
            f"| Audit Runtime | {speed['elapsed_ms']:.3f} ms |",
            "",
            "## Breakdown by Priority (Security > Accuracy > Speed)",
            "| Priority | Findings | Focus |",
            "| --- | ---: | --- |",
            f"| 1. Security | {summary['by_priority']['security']} | Read-only isolation, unsafe URL schemes/hosts, unescaped HTML entities |",
            f"| 2. Accuracy | {summary['by_priority']['accuracy']} | Duplicates, missing/invalid fields, malformed URLs, kind mismatch, encoding/mojibake |",
            f"| 3. Speed | {summary['by_priority']['speed']} | Oversized fields, dirty boilerplate/HTML markup; duplicate bloat = {speed['duplicate_bloat_records']} ({speed['duplicate_bloat_pct']:.2f}%), missing filter fields = {speed['missing_filter_field_records']} |",
            "",
            "## Breakdown by Category & Severity",
            "| Category | Findings |",
            "| --- | ---: |",
        ]
    )
    for cat, count in summary["by_category"].items():
        lines.append(f"| `{cat}` | {count} |")

    lines.extend(
        [
            "",
            f"- **By Severity:** high=`{summary['by_severity']['high']}`, medium=`{summary['by_severity']['medium']}`, low=`{summary['by_severity']['low']}`",
        ]
    )
    if summary["by_rule"]:
        rule_parts = ", ".join(
            f"`{rule}`={count}" for rule, count in summary["by_rule"].items()
        )
        lines.append(f"- **By Rule:** {rule_parts}")

    lines.extend(["", "## Findings"])
    if not report["findings"]:
        lines.append("No data quality findings detected.")
    else:
        lines.extend(
            [
                "| # | Record ID | Title | Field | Rule | Priority | Severity | Reason |",
                "| ---: | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for item in report["findings"]:
            lines.append(
                "| {idx} | `{rid}` | {title} | `{fld}` | `{rule}` | {prio} | {sev} | {reason} |".format(
                    idx=item["record_index"],
                    rid=_md_cell(item["record_id"], limit=40),
                    title=_md_cell(item["title"], limit=60),
                    fld=_md_cell(item["field"], limit=32),
                    rule=item["rule"],
                    prio=item["priority"],
                    sev=item["severity"],
                    reason=_md_cell(item["reason"], limit=140),
                )
            )
    return "\n".join(lines) + "\n"


def _ensure_safe_output_path(output_path: Path, input_paths: list[Path]) -> None:
    """Prevent accidental overwrite of any input file or SQLite companion file."""
    target = output_path.resolve()
    protected: set[Path] = set()
    for raw in input_paths:
        resolved = Path(raw).resolve()
        if resolved.is_dir():
            if resolved in target.parents or target == resolved:
                raise ValueError(
                    f"Output path '{output_path}' must not be inside input directory '{raw}'."
                )
        else:
            protected.add(resolved)
            for suffix in ("-wal", "-shm", "-journal"):
                protected.add(Path(str(resolved) + suffix).resolve())
    if target in protected:
        raise ValueError(
            f"Output path '{output_path}' must not overwrite an input or SQLite companion file."
        )


def _should_fail(report: dict[str, Any], fail_on: str) -> bool:
    if fail_on == "none":
        return False
    if fail_on == "any":
        return report["summary"]["total_findings"] > 0
    threshold = SEVERITY_ORDER[fail_on]
    return any(
        SEVERITY_ORDER.get(f["severity"], 0) >= threshold for f in report["findings"]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Strictly read-only catalog quality auditor (Security > Accuracy > Speed)."
    )
    parser.add_argument(
        "--input",
        nargs="+",
        type=Path,
        default=[DEFAULT_INPUT],
        help=f"Input catalog file(s) or directory(ies) (default: {_display_path(DEFAULT_INPUT)}).",
    )
    parser.add_argument(
        "--format",
        choices=("json", "markdown", "both"),
        default="markdown",
        help="Stdout output format (default: markdown).",
    )
    parser.add_argument(
        "--json-out", type=Path, help="Write machine-readable JSON report to this path."
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="Write human-readable Markdown summary to this path.",
    )
    parser.add_argument(
        "--dataset-scope",
        type=str,
        default=None,
        help="Optional explicit provenance scope label.",
    )
    parser.add_argument(
        "--fail-on",
        choices=("none", "high", "medium", "low", "any"),
        default="none",
        help="Exit with status 1 if findings at/above this severity exist (default: none).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        for out_path in (args.json_out, args.md_out):
            if out_path is not None:
                _ensure_safe_output_path(out_path, args.input)
        report = audit_inputs(args.input, dataset_scope=args.dataset_scope)
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        print(f"Audit failed: {error}", file=sys.stderr)
        return 2

    json_text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    md_text = render_markdown(report)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json_text, encoding="utf-8")
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md_text, encoding="utf-8")

    if args.format == "json":
        sys.stdout.write(json_text)
    elif args.format == "markdown":
        sys.stdout.write(md_text)
    else:
        sys.stdout.write(md_text)
        sys.stdout.write("\n---\n\n```json\n")
        sys.stdout.write(json_text)
        sys.stdout.write("```\n")

    return 1 if _should_fail(report, args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main())
