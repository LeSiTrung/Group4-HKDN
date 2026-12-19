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
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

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

_NONSPACING_MARKS = dict.fromkeys(
    code for code in range(0x110000) if unicodedata.category(chr(code)) in ("Mn", "Cf")
)
_NON_NORM_CHAR_RE = re.compile(r"[^a-z0-9+# ]")
_FOUR_DIGIT_YEAR_RE = re.compile(r"\b\d{4}\b")
_DSPACE_ISO_DATE_RE = re.compile(r"^(\d{4})(?:-\d{2}(?:-\d{2})?)?$")
_ISBN_PREFIX_RE = re.compile(r"^\s*isbn(?:[- ]?(?:10|13))?\s*[:#]?\s*", re.IGNORECASE)
_ISBN_TRAILING_QUALIFIER_RE = re.compile(r"\s*[\(\[].*$")
_ISBN_CLEAN_RE = re.compile(r"[\s\-–—.]+")
_ISBN10_RE = re.compile(r"^\d{9}[\dX]$")
_ISBN13_RE = re.compile(r"^97[89]\d{10}$")

# URL validation patterns (static only, no network calls).
_UNSAFE_URL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f\\<>]")
_WHITESPACE_RE = re.compile(r"\s")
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

# Physical vs digital classification signals.
_DIGITAL_URL_RE = re.compile(
    r"(?:(?:dspace|thuvienso)\.ut\.edu\.vn|/dspace(?:/|$)|/handle/\d+/\d+|/bitstream/"
    r"|\.(?:pdf|epub|mobi|djvu|azw3)(?:$|[?#]))",
    re.IGNORECASE,
)
_DIGITAL_TEXT_RE = re.compile(
    r"(?:\bebooks?\b|\be-books?\b|\be-journals?\b|\belectronic\s+resources?\b"
    r"|\bonline\s+resources?\b|\bdigital\s+(?:copy|edition|resource)\b"
    r"|\bfull[- ]?text\s+online\b|\.(?:pdf|epub)\b"
    r"|tài\s+liệu\s+số|sách\s+điện\s+tử|đọc\s+trực\s+tuyến"
    r"|tải\s+toàn\s+văn|toàn\s+văn\s+điện\s+tử|tài\s+liệu\s+điện\s+tử"
    r"|bản\s+điện\s+tử|tạp\s+chí\s+điện\s+tử)",
    re.IGNORECASE,
)
_DIGITAL_MATERIAL_RE = re.compile(
    r"(?:tài\s+liệu\s+số|sách\s+điện\s+tử|báo\s*/\s*tạp\s+chí\s+điện\s+tử"
    r"|tạp\s+chí\s+điện\s+tử|tài\s+liệu\s+điện\s+tử"
    r"|\bebooks?\b|\be-books?\b|\belectronic\b|\bonline\b|\bdigital\b|\bpdf\b|\bepub\b)",
    re.IGNORECASE,
)
_MARC_856_ONLINE_TEXT_RE = re.compile(
    r"(?:toàn\s+văn|đọc\s+trực\s+tuyến|tải\s+(?:về|toàn\s+văn)|tài\s+liệu\s+số"
    r"|\bfull[- ]?text\b|\bonline\b|\belectronic\b|\bebooks?\b|\bpdf\b|\bepub\b)",
    re.IGNORECASE,
)
_PHYSICAL_MATERIAL_RE = re.compile(
    r"(?:sách\s+truyền\s+thống|sách\s+giấy|bản\s+in|sách\s+in"
    r"|\bprint(?:ed)?\s+books?\b|\bhardcover\b|\bpaperback\b|bìa\s+cứng|bìa\s+mềm)",
    re.IGNORECASE,
)
_PHYSICAL_TEXT_RE = re.compile(
    r"(?:bản\s+in\b|sách\s+giấy|sách\s+truyền\s+thống|ký\s+hiệu\s+xếp\s+giá"
    r"|vị\s+trí\s+kệ|kệ\s+sách|kho\s+mượn|bản\s+rỗi|\bprint\s+only\b|\bprint\s+copy\b"
    r"|\bshelf\s+location\b|\bcall\s+number\b)",
    re.IGNORECASE,
)
_MARC_300_PHYSICAL_RE = re.compile(
    r"(?:\b\d+\s*(?:tr\.|trang|p\.|pages|v\.|tập|vol\.)|\b\d+\s*cm\b)",
    re.IGNORECASE,
)
_MARC_300_DIGITAL_RE = re.compile(
    r"(?:\bonline\s+resource\b|\belectronic\s+resource\b|tài\s+liệu\s+điện\s+tử|tài\s+liệu\s+số)",
    re.IGNORECASE,
)
_OPAC_HOST_RE = re.compile(r"opacthuvien\.ut\.edu\.vn", re.IGNORECASE)

# Encoding / mojibake / control characters / unescaped HTML entities.
# Carefully constructed to guarantee ZERO false positives on valid Vietnamese NFC & NFD.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f]")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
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
_HTML_NUMERIC_ENTITY_RE = re.compile(r"&#(?:\d{1,7}|[xX][0-9a-fA-F]{1,6});")

# Speed hygiene: boilerplate / HTML markup that forces expensive runtime sanitization.
_SNAPSHOT_DISCLAIMER_RE = re.compile(
    r"(?:Metadata được đọc trực tiếp từ bản ghi|Đây là bản chụp thông tin thư mục)",
    re.IGNORECASE,
)
_RAW_HTML_TAG_RE = re.compile(
    r"</?(?:p|br|div|span|script|style|table|tr|td|ul|ol|li|strong|em|a|b|i|h[1-6])\b[^>]*>",
    re.IGNORECASE,
)

# MARC line / subfield parser.
_MARC_LINE_RE = re.compile(r"^([0-9_ ])([0-9_ ])[\t ]+(.*)$")
_MARC_SUBFIELD_RE = re.compile(r"\$([a-z0-9])([^$]*)")


@dataclass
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


@dataclass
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
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_index": self.record_index,
            "record_id": self.record_id,
            "source_file": self.source_file,
            "schema": self.schema,
            "title": _safe_display(self.title, limit=160),
            "field": self.field,
            "category": self.category,
            "rule": self.rule,
            "subrule": self.subrule,
            "priority": self.priority,
            "severity": self.severity,
            "reason": self.reason,
            "value_preview": _safe_display(self.value_preview, limit=140),
            "details": self.details,
        }


def _safe_display(value: Any, *, limit: int = 160) -> str:
    """Convert any text into UTF-8-safe preview without crashing on surrogates/control chars."""
    if value is None:
        return ""
    text = str(value)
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
    cleaned = "".join(out)
    if len(cleaned) > limit:
        return cleaned[: limit - 3] + "..."
    return cleaned


def _file_sha256(path: Path) -> str:
    """Compute SHA-256 of a file strictly read-only."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_vietnamese_text(text: str) -> str:
    """Normalize Vietnamese text for duplicate comparison.

    Handles NFC/NFD composition differences, Vietnamese ``đ``/``Đ``,
    diacritics folding, case folding, punctuation stripping (while keeping
    ``+`` and ``#`` so C/C++/C# stay distinct), and whitespace collapse.
    """
    nfc = unicodedata.normalize("NFC", text)
    lowered = nfc.lower().replace("đ", "d")
    if not lowered.isascii():
        lowered = unicodedata.normalize("NFD", lowered).translate(_NONSPACING_MARKS)
    return " ".join(_NON_NORM_CHAR_RE.sub(" ", lowered).split())


def normalize_isbn(raw: str) -> str | None:
    """Normalize an ISBN-10 or ISBN-13 string into canonical form.

    Strips prefixes (``ISBN``, ``ISBN-10``, ``ISBN-13``), parenthetical
    qualifiers, hyphens, spaces, and dots. Converts ISBN-10 into its
    canonical ISBN-13 equivalent (``978`` + 9-digit core + EAN-13 check digit)
    so matching print/10-digit and 13-digit editions are detected as duplicates.
    """
    if not isinstance(raw, str):
        return None
    cleaned = _ISBN_PREFIX_RE.sub("", raw.strip())
    cleaned = _ISBN_TRAILING_QUALIFIER_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"[:;,\s]+$", "", cleaned)
    cleaned = _ISBN_CLEAN_RE.sub("", cleaned).upper()
    if _ISBN13_RE.fullmatch(cleaned):
        return cleaned
    if _ISBN10_RE.fullmatch(cleaned):
        core = "978" + cleaned[:9]
        total = sum(
            int(digit) * (1 if idx % 2 == 0 else 3) for idx, digit in enumerate(core)
        )
        check = (10 - (total % 10)) % 10
        return f"{core}{check}"
    return None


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
    stripped = url.strip()
    if not stripped:
        return None
    try:
        parsed = urlparse(stripped)
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    netloc = host
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        netloc = f"{host}:{port}"
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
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
    return re.sub(r"[\s/:;]+$", "", text.strip())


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
    call_number = str(row.get("call_number") or row.get("shelf_location") or "")
    holdings = str(row.get("holdings") or "")

    isbns: list[str] = []
    for key in ("isbn", "isbn10", "isbn13", "isbns"):
        if key in row:
            isbns.extend(_extract_isbns_from_value(row[key]))

    marc_fields: list[dict[str, str]] = []
    raw_marc = row.get("marc")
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
    elif isinstance(raw_marc, dict):
        if isinstance(raw_marc.get("subjects"), str) and raw_marc["subjects"]:
            subjects = "; ".join(filter(None, (subjects, raw_marc["subjects"])))
        if isinstance(raw_marc.get("summary"), str) and raw_marc["summary"]:
            description = "\n".join(filter(None, (description, raw_marc["summary"])))

    # SQLite books_discovery companion MARC columns.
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


def load_sqlite_catalog(
    path: Path, source_label: str
) -> tuple[list[NormalizedRecord], str]:
    """Read catalog rows from SQLite strictly read-only (``?mode=ro`` + ``query_only``)."""
    uri = f"{path.resolve().as_uri()}?mode=ro"
    records: list[NormalizedRecord] = []
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        objects = {
            (row["type"], row["name"])
            for row in db.execute(
                "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view')"
            )
        }
        if ("view", "books_discovery") in objects:
            rows = db.execute("SELECT * FROM books_discovery ORDER BY id").fetchall()
        elif ("table", "books") in objects:
            rows = db.execute("SELECT * FROM books ORDER BY id").fetchall()
        else:
            raise ValueError(
                f"SQLite database {source_label} has no 'books' table or 'books_discovery' view."
            )
        for idx, row in enumerate(rows):
            records.append(
                _normalize_catalog_dict(
                    dict(row),
                    index=idx,
                    source_file=source_label,
                    schema="sqlite_catalog",
                )
            )
    return records, "sqlite_catalog"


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


def _check_missing_fields(
    record: NormalizedRecord, *, current_year: int
) -> list[Finding]:
    findings: list[Finding] = []
    title_str = (record.title or "").strip()

    if not title_str:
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

    if not (record.source_url or "").strip():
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

    if not (record.author or "").strip():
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
    if raw_year is None or (isinstance(raw_year, str) and not raw_year.strip()):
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
            if re.fullmatch(r"[0-9]{4}", stripped_y):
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

    if not (record.kind or "").strip():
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


def _validate_single_url(
    record: NormalizedRecord,
    *,
    field_name: str,
    raw_url: str,
) -> list[Finding]:
    """Static-only URL security & format checks (zero network calls)."""
    findings: list[Finding] = []
    title_str = (record.title or "").strip()
    if not raw_url or not raw_url.strip():
        return findings

    def add(rule: str, subrule: str, priority: str, reason: str) -> None:
        findings.append(
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field=field_name,
                category="urls",
                rule=rule,
                subrule=subrule,
                priority=priority,
                severity="high",
                reason=reason,
                value_preview=raw_url,
            )
        )

    if _UNSAFE_URL_CHARS_RE.search(raw_url):
        add(
            "unsafe_url",
            "control_or_unsafe_chars",
            "security",
            "URL contains raw control characters or unsafe delimiters (<, >, \\).",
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

    # Relative path check before urlparse.
    if raw_url.startswith(("/", "./", "../", "?")):
        add(
            "malformed_url",
            "relative_url",
            "accuracy",
            "URL is relative instead of an absolute http(s) URL.",
        )
        return findings

    parsed = urlparse(raw_url)
    scheme = parsed.scheme.lower()
    if not scheme:
        add(
            "malformed_url",
            "missing_scheme",
            "accuracy",
            "URL is missing an http/https scheme.",
        )
        return findings

    if scheme not in ("http", "https"):
        add(
            "unsafe_url",
            "unsafe_scheme",
            "security",
            f"URL uses disallowed/unsafe scheme '{scheme}:' (only http/https permitted).",
        )
        return findings

    if not parsed.netloc or not parsed.hostname:
        add(
            "malformed_url",
            "missing_host",
            "accuracy",
            "URL is missing a valid hostname/netloc.",
        )
        return findings

    if parsed.username is not None or parsed.password is not None:
        add(
            "unsafe_url",
            "embedded_credentials",
            "security",
            "URL contains embedded user credentials.",
        )
        return findings

    # Port syntax & range check (urlparse.port raises ValueError on bad ports).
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
    # Catch empty port like 'https://host:/path'
    hostport = parsed.netloc.rsplit("@", 1)[-1]
    if not hostport.startswith("[") and hostport.endswith(":"):
        add(
            "malformed_url",
            "empty_port",
            "accuracy",
            "URL ends hostname with empty port colon ':'.",
        )
        return findings

    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith(_UNSAFE_HOST_SUFFIXES):
        add(
            "unsafe_url",
            "private_or_local_host",
            "security",
            f"URL points to local/internal host '{host}' (SSRF/non-public link).",
        )
        return findings

    # IP address literal check.
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            add(
                "unsafe_url",
                "private_or_local_ip",
                "security",
                f"URL points to non-public/SSRF IP address '{host}'.",
            )
            return findings
        return findings

    # Domain hostname syntax check.
    if "." not in host or ".." in parsed.hostname:
        add(
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{parsed.hostname}' is not a valid public domain.",
        )
        return findings
    labels = host.split(".")
    if (
        any(not _HOSTNAME_LABEL_RE.fullmatch(label) for label in labels)
        or len(labels[-1]) < 2
    ):
        add(
            "malformed_url",
            "invalid_hostname",
            "accuracy",
            f"URL hostname '{parsed.hostname}' contains invalid labels.",
        )
        return findings

    return findings


def _check_urls(record: NormalizedRecord) -> list[Finding]:
    findings: list[Finding] = []
    if record.source_url and record.source_url.strip():
        findings.extend(
            _validate_single_url(
                record, field_name="source_url", raw_url=record.source_url
            )
        )
    for field_name, extra_url in record.extra_urls:
        findings.extend(
            _validate_single_url(record, field_name=field_name, raw_url=extra_url)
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
        if any(_DIGITAL_URL_RE.search(url) for url in urls):
            return True
        if labels and _MARC_856_ONLINE_TEXT_RE.search(labels):
            return True
    return False


def _marc_has_physical_signal(marc_fields: list[dict[str, str]]) -> bool:
    for entry in marc_fields:
        tag = entry["tag"]
        _, _, subfields = _parse_marc_value(entry["value"])
        joined = " ".join(val for _, val in subfields)
        if tag in ("090", "050") and joined:
            return True
        if (
            tag == "300"
            and _MARC_300_PHYSICAL_RE.search(joined)
            and not _MARC_300_DIGITAL_RE.search(joined)
        ):
            return True
    return False


def _check_kind_classification(record: NormalizedRecord) -> list[Finding]:
    if not record.is_catalog_book:
        return []
    raw_kind = (record.kind or "").strip()
    if not raw_kind:
        return []

    title_str = (record.title or "").strip()
    normalized_kind = raw_kind.lower()
    if normalized_kind not in ALLOWED_KINDS:
        return [
            Finding(
                record_index=record.record_index,
                record_id=record.record_id,
                source_file=record.source_file,
                schema=record.schema,
                title=title_str,
                field="kind",
                category="kind_classification",
                rule="invalid_kind",
                subrule="disallowed_value",
                priority="accuracy",
                severity="high",
                reason=f"Field 'kind' value {raw_kind!r} is outside allowed catalog types {sorted(ALLOWED_KINDS)}.",
                value_preview=raw_kind,
            )
        ]

    source_url = (record.source_url or "").strip()
    all_urls = [source_url, *(u for _, u in record.extra_urls)]
    combined_text = " ".join(
        filter(
            None,
            (
                record.title or "",
                record.subjects,
                record.description,
                record.material_type,
            ),
        )
    )

    has_digital_url = any(_DIGITAL_URL_RE.search(u) for u in all_urls if u)
    has_digital_category = any(c in OPAC_DIGITAL_CATEGORIES for c in record.categories)
    has_digital_material = bool(_DIGITAL_MATERIAL_RE.search(record.material_type))
    has_digital_text = bool(_DIGITAL_TEXT_RE.search(combined_text))
    has_marc_856_online = _marc_856_has_fulltext_signal(record.marc_fields)

    has_physical_material = bool(_PHYSICAL_MATERIAL_RE.search(record.material_type))
    has_physical_text = bool(_PHYSICAL_TEXT_RE.search(combined_text))
    has_physical_holdings = bool(record.call_number.strip() or record.holdings.strip())
    has_marc_physical = _marc_has_physical_signal(record.marc_fields)
    has_physical_category = (
        bool(record.categories)
        and not has_digital_category
        and all(c in OPAC_PHYSICAL_CATEGORIES for c in record.categories)
    )
    has_any_physical = (
        has_physical_material
        or has_physical_text
        or has_physical_holdings
        or has_marc_physical
    )

    if normalized_kind == "books":
        digital_reasons: list[str] = []
        if has_digital_url:
            digital_reasons.append("digital/DSpace/file URL")
        if has_digital_category:
            digital_reasons.append(
                f"OPAC digital category ({','.join(record.categories)})"
            )
        if has_digital_material:
            digital_reasons.append(f"digital material_type ({record.material_type!r})")
        if has_marc_856_online and not has_any_physical:
            digital_reasons.append(
                "MARC 856 full-text/online access without physical signal"
            )
        if has_digital_text and not has_any_physical:
            digital_reasons.append(
                "strong digital text cue (ebook/tài liệu số/đọc trực tuyến/electronic resource)"
            )

        if digital_reasons:
            return [
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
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
            ]

    if normalized_kind == "digital":
        has_any_digital_backing = (
            has_digital_url
            or has_digital_category
            or has_digital_material
            or has_marc_856_online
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
        if has_physical_category and _OPAC_HOST_RE.search(source_url):
            physical_reasons.append(
                f"OPAC print category ({','.join(record.categories)})"
            )

        if physical_reasons and not has_any_digital_backing:
            return [
                Finding(
                    record_index=record.record_index,
                    record_id=record.record_id,
                    source_file=record.source_file,
                    schema=record.schema,
                    title=title_str,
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
            ]

    return []


def _find_mojibake(text: str) -> str | None:
    match = _MOJIBAKE_RE.search(text)
    if match:
        return match.group(0)
    # Catch CP1252 mojibake of uppercase Ô ('Ã”') or Ò ('Ã’') when not closing a valid Vietnamese quote like “XÃ”.
    for seq, opener in (("Ã”", "“"), ("Ã’", "‘")):
        pos = text.find(seq)
        if pos != -1 and opener not in text[:pos]:
            return seq
    return None


def _find_html_entities(text: str) -> list[str]:
    found: list[str] = []
    for match in _HTML_NAMED_ENTITY_RE.finditer(text):
        name = match.group(1)
        if f"{name};" in html.entities.html5:
            found.append(match.group(0))
    for match in _HTML_NUMERIC_ENTITY_RE.finditer(text):
        found.append(match.group(0))
    return list(dict.fromkeys(found))


def _check_encoding_and_entities(record: NormalizedRecord) -> list[Finding]:
    findings: list[Finding] = []
    title_str = (record.title or "").strip()

    # Include source_url too for HTML entities / control chars / surrogates.
    fields_to_scan = dict(record.text_fields)
    if record.source_url and "source_url" not in fields_to_scan:
        fields_to_scan["source_url"] = record.source_url

    for field_name, text in fields_to_scan.items():
        if not text:
            continue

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

        moji_seq = _find_mojibake(text)
        if moji_seq:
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

        entities = _find_html_entities(text)
        if entities:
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


def _check_speed_hygiene(record: NormalizedRecord) -> list[Finding]:
    """Flag catalog data anomalies that force runtime sanitization or bloat candidate scans."""
    if not record.is_catalog_book:
        return []
    findings: list[Finding] = []
    title_str = (record.title or "").strip()

    field_values = {
        "title": record.title or "",
        "author": record.author or "",
        "subjects": record.subjects,
        "description": record.description,
        "source_url": record.source_url or "",
    }
    for field_name, max_len in BOOK_FIELD_LIMITS.items():
        val = field_values[field_name]
        if len(val) > max_len:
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

    for field_name in ("description", "subjects"):
        val = field_values[field_name]
        if not val:
            continue
        if _SNAPSHOT_DISCLAIMER_RE.search(val):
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
        if _RAW_HTML_TAG_RE.search(val):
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


def _check_duplicates(records: list[NormalizedRecord]) -> list[Finding]:
    findings: list[Finding] = []

    # 1. Duplicate normalized ISBN-10 / ISBN-13.
    isbn_first: dict[str, NormalizedRecord] = {}
    for rec in records:
        seen_in_record: set[str] = set()
        for raw_isbn in rec.isbns:
            norm = normalize_isbn(raw_isbn)
            if not norm or norm in seen_in_record:
                continue
            seen_in_record.add(norm)
            if norm not in isbn_first:
                isbn_first[norm] = rec
            else:
                first = isbn_first[norm]
                findings.append(
                    Finding(
                        record_index=rec.record_index,
                        record_id=rec.record_id,
                        source_file=rec.source_file,
                        schema=rec.schema,
                        title=(rec.title or "").strip(),
                        field="isbn",
                        category="duplicates",
                        rule="duplicate_isbn",
                        subrule="normalized_isbn_collision",
                        priority="accuracy",
                        severity="high",
                        reason=f"Normalized ISBN '{norm}' duplicates record '{first.record_id}' (index {first.record_index}).",
                        value_preview=raw_isbn,
                        details={
                            "normalized_isbn": norm,
                            "duplicate_of_id": first.record_id,
                            "duplicate_of_index": first.record_index,
                        },
                    )
                )

    # 2. Duplicate normalized (title, author) — Vietnamese NFC/diacritics/case/punctuation/whitespace insensitive.
    ta_first: dict[tuple[str, str], NormalizedRecord] = {}
    for rec in records:
        if not rec.is_catalog_book:
            continue
        norm_title = normalize_vietnamese_text(rec.title or "")
        norm_author = normalize_vietnamese_text(rec.author or "")
        if not norm_title or not norm_author:
            continue
        key = (norm_title, norm_author)
        if key not in ta_first:
            ta_first[key] = rec
        else:
            first = ta_first[key]
            findings.append(
                Finding(
                    record_index=rec.record_index,
                    record_id=rec.record_id,
                    source_file=rec.source_file,
                    schema=rec.schema,
                    title=(rec.title or "").strip(),
                    field="title+author",
                    category="duplicates",
                    rule="duplicate_title_author",
                    subrule="normalized_title_author_collision",
                    priority="accuracy",
                    severity="medium",
                    reason=f"Normalized title+author ('{norm_title}' / '{norm_author}') duplicates record '{first.record_id}' (index {first.record_index}).",
                    value_preview=f"{rec.title} — {rec.author}",
                    details={
                        "normalized_title": norm_title,
                        "normalized_author": norm_author,
                        "duplicate_of_id": first.record_id,
                        "duplicate_of_index": first.record_index,
                    },
                )
            )

    # 3. Duplicate normalized source_url.
    url_first: dict[str, NormalizedRecord] = {}
    for rec in records:
        if not rec.source_url:
            continue
        norm_url = normalize_url_for_dedup(rec.source_url)
        if not norm_url:
            continue
        if norm_url not in url_first:
            url_first[norm_url] = rec
        else:
            first = url_first[norm_url]
            findings.append(
                Finding(
                    record_index=rec.record_index,
                    record_id=rec.record_id,
                    source_file=rec.source_file,
                    schema=rec.schema,
                    title=(rec.title or "").strip(),
                    field="source_url",
                    category="duplicates",
                    rule="duplicate_source_url",
                    subrule="normalized_url_collision",
                    priority="accuracy",
                    severity="high",
                    reason=f"Source URL '{norm_url}' duplicates record '{first.record_id}' (index {first.record_index}).",
                    value_preview=rec.source_url,
                    details={
                        "normalized_url": norm_url,
                        "duplicate_of_id": first.record_id,
                        "duplicate_of_index": first.record_index,
                    },
                )
            )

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

    records, source_files, skipped_files, parse_findings = load_inputs(input_paths)
    findings: list[Finding] = list(parse_findings)

    for rec in records:
        findings.extend(_check_missing_fields(rec, current_year=ref_year))
        findings.extend(_check_urls(rec))
        findings.extend(_check_kind_classification(rec))
        findings.extend(_check_encoding_and_entities(rec))
        findings.extend(_check_speed_hygiene(rec))

    findings.extend(_check_duplicates(records))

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

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    total_records = len(records)
    parsed_keys = {(r.source_file, r.record_index, r.record_id) for r in records}
    affected_keys = {
        (f.source_file, f.record_index, f.record_id)
        for f in findings
        if (f.source_file, f.record_index, f.record_id) in parsed_keys
    }
    affected_records = len(affected_keys)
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
    for item in findings:
        by_severity[item.severity] = by_severity.get(item.severity, 0) + 1
        by_priority[item.priority] = by_priority.get(item.priority, 0) + 1
        by_category[item.category] = by_category.get(item.category, 0) + 1
        by_rule[item.rule] += 1

    duplicate_bloat_keys = {
        (f.source_file, f.record_index, f.record_id)
        for f in findings
        if f.category == "duplicates"
    }
    missing_filter_keys = {
        (f.source_file, f.record_index, f.record_id)
        for f in findings
        if f.rule
        in (
            "missing_year",
            "invalid_year",
            "missing_kind",
            "invalid_kind",
            "missing_author",
        )
    }
    dirty_text_keys = {
        (f.source_file, f.record_index, f.record_id)
        for f in findings
        if f.category == "speed_hygiene"
    }
    records_per_second = (
        round(total_records / (elapsed_ms / 1000.0), 1) if elapsed_ms > 0 else 0.0
    )

    scope_label, scope_note = _infer_dataset_scope(input_paths, dataset_scope)
    schemas_detected = dict(sorted(Counter(r.schema for r in records).items()))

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
            "total_findings": len(findings),
            "pass_rate_pct": pass_rate_pct,
            "by_severity": by_severity,
            "by_priority": by_priority,
            "by_category": by_category,
            "by_rule": dict(sorted(by_rule.items())),
            "schemas_detected": schemas_detected,
            "speed_metrics": {
                "elapsed_ms": elapsed_ms,
                "records_per_second": records_per_second,
                "duplicate_bloat_records": len(duplicate_bloat_keys),
                "duplicate_bloat_pct": round(
                    (len(duplicate_bloat_keys) / total_records) * 100.0, 2
                )
                if total_records
                else 0.0,
                "missing_filter_field_records": len(missing_filter_keys),
                "dirty_text_records": len(dirty_text_keys),
            },
        },
        "findings": [item.to_dict() for item in findings],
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
