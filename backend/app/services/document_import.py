"""Safe multi-format document and spreadsheet import (DOCX, PDF, XLSX, CSV, JSON) for admin workflows."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import posixpath
import re
import struct
import unicodedata
import xml.etree.ElementTree as ET
import zlib
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit
from zipfile import BadZipFile, LargeZipFile, ZipFile

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError, PyPdfError
from pypdf.generic import ArrayObject

from . import ocr_service
from .catalog import BookInput
from .content_guard import ai_instruction
from .knowledge import KnowledgeInput, today


def knowledge_key(question, url):
    # Keep accents and page fragments. They can distinguish unrelated sources.
    text = unicodedata.normalize("NFC", " ".join(question.split())).lower()
    return text, url


MAX_FILES_PER_REQUEST = 10
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
MAX_PDF_PAGES = 150
MAX_PDF_PAGE_CHARS = 100_000
MAX_PDF_TOTAL_CHARS = 1_500_000
MAX_XLSX_SHEETS = 20
MAX_XLSX_COLS = 64
MAX_JSON_WARNINGS = 20
MAX_ITEMS_PER_BATCH = 200
MAX_SECTION_ANSWER_CHARS = 10_000
MAX_BOOK_DESC_CHARS = 7_500

SUPPORTED_EXTENSIONS = frozenset({'.docx', '.pdf', '.xlsx', '.csv', '.json', '.txt', '.md', '.pptx'})
LEGACY_EXTENSIONS = {
    '.xls': 'Định dạng .xls cũ chưa được hỗ trợ; vui lòng mở bằng Excel và lưu lại dưới dạng .xlsx hoặc .csv rồi tải lên.',
    '.doc': 'Định dạng .doc cũ chưa được hỗ trợ; vui lòng lưu lại dưới dạng .docx hoặc .pdf rồi tải lên.',
}

_W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
_W_P = f'{{{_W_NS}}}p'
_W_TBL = f'{{{_W_NS}}}tbl'
_W_TR = f'{{{_W_NS}}}tr'
_W_TC = f'{{{_W_NS}}}tc'
_W_T = f'{{{_W_NS}}}t'
_W_TAB = f'{{{_W_NS}}}tab'
_W_BR = f'{{{_W_NS}}}br'
_W_CR = f'{{{_W_NS}}}cr'
_W_PSTYLE = f'{{{_W_NS}}}pStyle'
_W_VAL = f'{{{_W_NS}}}val'

_CONTROL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_MULTI_BLANK_RE = re.compile(r'\n{3,}')
_ENTITY_DECL_RE = re.compile(rb'<!\s*(?:DOCTYPE|ENTITY)\b', re.IGNORECASE)
_QUESTION_PREFIX_RE = re.compile(
    r'^(?:câu\s*hỏi|cau\s*hoi|hỏi|hoi|q)\s*(?:\d+)?\s*[:.\-–]\s*(.+)$',
    re.IGNORECASE,
)
_ANSWER_PREFIX_RE = re.compile(
    r'^(?:câu\s*trả\s*lời|cau\s*tra\s*loi|trả\s*lời|tra\s*loi|đáp|dap|a)\s*(?:\d+)?\s*[:.\-–]\s*(.*)$',
    re.IGNORECASE,
)
_SECTION_HEADING_RE = re.compile(
    r'^(?:(?:chương|chuong|điều|dieu|mục|muc|phần|phan)\s+[ivxlcdm0-9]+(?:\.\d+)*\b'
    r'|(?:[ivxlcdm]+\.|\d+(?:\.\d+){0,2}\.?)\s+\S+)',
    re.IGNORECASE,
)
_BOOK_KEY_RE = re.compile(
    r'^(nhan\s*đề|nhan\s*de|tên\s*sách|ten\s*sach|tên\s*tài\s*liệu|ten\s*tai\s*lieu|tiêu\s*đề|tieu\s*de|title'
    r'|tác\s*giả|tac\s*gia|author'
    r'|năm(?:\s*xuất\s*bản|\s*xb)?|nam(?:\s*xuat\s*ban|\s*xb)?|year'
    r'|loại(?:\s*tài\s*liệu)?|loai(?:\s*tai\s*lieu)?|kind|type'
    r'|chủ\s*đề|chu\s*de|từ\s*khóa|tu\s*khoa|subjects?'
    r'|mô\s*tả|mo\s*ta|tóm\s*tắt|tom\s*tat|description|summary'
    r'|url(?:\s*nguồn|\s*biểu\s*ghi)?|link|liên\s*kết|lien\s*ket|source_url'
    r'|ngày\s*đối\s*chiếu|ngay\s*doi\s*chieu|checked_at)\s*[:：]\s*(.*)$',
    re.IGNORECASE,
)
_BIB_LINE_RE = re.compile(
    r'^(?:\d+[.)]\s+|[-*•–]\s+)(.+?)(?:\s+[-–—]\s+([^()]+?))?(?:\s*\((\d{4})\))?(?:\s+(https://\S+))?\s*$'
)
_GUIDE_SHEET_NAMES = frozenset({'huong dan', 'guide', 'instructions', 'readme', 'ghi chu', 'note', 'notes'})

KNOWLEDGE_HEADER_MAP = {
    'title': 'title',
    'tieu de': 'title',
    'ten muc': 'title',
    'ten bai': 'title',
    'muc': 'title',
    'question': 'question',
    'cau hoi': 'question',
    'cau hoi chinh': 'question',
    'cau hoi thuong gap': 'question',
    'hoi': 'question',
    'faq': 'question',
    'noi dung cau hoi': 'question',
    'aliases': 'aliases',
    'alias': 'aliases',
    'cau hoi tuong duong': 'aliases',
    'cach hoi khac': 'aliases',
    'cau hoi phu': 'aliases',
    'keywords': 'keywords',
    'keyword': 'keywords',
    'tu khoa': 'keywords',
    'tag': 'keywords',
    'tags': 'keywords',
    'answer': 'answer',
    'cau tra loi': 'answer',
    'tra loi': 'answer',
    'giai dap': 'answer',
    'dap': 'answer',
    'noi dung': 'answer',
    'noi dung tra loi': 'answer',
    'noi dung chi tiet': 'answer',
    'huong dan': 'answer',
    'chi tiet': 'answer',
    'category': 'category',
    'danh muc': 'category',
    'nhom': 'category',
    'phan loai': 'category',
    'linh vuc': 'category',
    'source title': 'source_title',
    'source_title': 'source_title',
    'ten nguon': 'source_title',
    'ten tai lieu': 'source_title',
    'nguon': 'source_title',
    'tai lieu nguon': 'source_title',
    'source': 'source_title',
    'source url': 'source_url',
    'source_url': 'source_url',
    'url': 'source_url',
    'url nguon': 'source_url',
    'duong dan nguon': 'source_url',
    'link': 'source_url',
    'lien ket': 'source_url',
    'duong dan': 'source_url',
    'link nguon': 'source_url',
    'checked at': 'checked_at',
    'checked_at': 'checked_at',
    'ngay doi chieu': 'checked_at',
    'ngay kiem tra': 'checked_at',
    'ngay cap nhat': 'checked_at',
    'ngay duyet': 'checked_at',
    'status': 'status',
    'trang thai': 'status',
    'trang thai kiem duyet': 'status',
    'kiem duyet': 'status',
    'published': 'published',
    'xuat ban': 'published',
    'cong bo': 'published',
    'hien thi': 'published',
    'valid from': 'valid_from',
    'valid_from': 'valid_from',
    'hieu luc tu': 'valid_from',
    'tu ngay': 'valid_from',
    'ap dung tu': 'valid_from',
    'valid until': 'valid_until',
    'valid_until': 'valid_until',
    'hieu luc den': 'valid_until',
    'den ngay': 'valid_until',
    'het han': 'valid_until',
    'verified by': 'verified_by',
    'verified_by': 'verified_by',
    'nguoi xac minh': 'verified_by',
    'don vi xac minh': 'verified_by',
    'nguoi duyet': 'verified_by',
    'xac minh': 'verified_by',
}

BOOK_HEADER_MAP = {
    'title': 'title',
    'ten an pham': 'title',
    'nhan de chinh': 'title',
    'ten giao trinh': 'title',
    'tac gia chinh': 'author',
    'nam phat hanh': 'year',
    'publication year': 'year',
    'duong dan nguon': 'source_url',
    'duong dan bieu ghi': 'source_url',
    'duong dan opac': 'source_url',
    'duong dan dspace': 'source_url',
    'url opac': 'source_url',
    'url dspace': 'source_url',
    'link opac': 'source_url',
    'link dspace': 'source_url',
    'link bieu ghi': 'source_url',
    'tu khoa chu de': 'subjects',
    'chu de tu khoa': 'subjects',
    'tom tat noi dung': 'description',
    'loai an pham': 'kind',
    'phan loai tai lieu': 'kind',
    'nhan de': 'title',
    'ten sach': 'title',
    'ten tai lieu': 'title',
    'tieu de': 'title',
    'sach': 'title',
    'author': 'author',
    'authors': 'author',
    'tac gia': 'author',
    'chu bien': 'author',
    'bien soan': 'author',
    'year': 'year',
    'nam': 'year',
    'nam xuat ban': 'year',
    'nam xb': 'year',
    'kind': 'kind',
    'type': 'kind',
    'loai': 'kind',
    'loai tai lieu': 'kind',
    'dang tai lieu': 'kind',
    'dinh dang': 'kind',
    'subjects': 'subjects',
    'subject': 'subjects',
    'chu de': 'subjects',
    'tu khoa': 'subjects',
    'linh vuc': 'subjects',
    'mon hoc': 'subjects',
    'description': 'description',
    'summary': 'description',
    'mo ta': 'description',
    'tom tat': 'description',
    'noi dung': 'description',
    'gioi thieu': 'description',
    'source url': 'source_url',
    'source_url': 'source_url',
    'url': 'source_url',
    'url nguon': 'source_url',
    'url bieu ghi': 'source_url',
    'link': 'source_url',
    'lien ket': 'source_url',
    'duong dan': 'source_url',
    'opac': 'source_url',
    'dspace': 'source_url',
    'checked at': 'checked_at',
    'checked_at': 'checked_at',
    'ngay doi chieu': 'checked_at',
    'ngay ra soat': 'checked_at',
    'ngay kiem tra': 'checked_at',
    'ngay cap nhat': 'checked_at',
    'published': 'published',
    'xuat ban': 'published',
    'cong bo': 'published',
    'hien thi': 'published',
}


class DocumentImportError(ValueError):
    """Raised for malformed or disallowed uploaded documents."""


def _fold_ascii(text: str) -> str:
    lowered = str(text or '').strip().lower().replace('đ', 'd')
    decomposed = unicodedata.normalize('NFD', lowered)
    return ''.join(ch for ch in decomposed if not unicodedata.combining(ch))


def _norm_header(value: Any) -> str:
    folded = _fold_ascii(str(value or ''))
    cleaned = re.sub(r'[^a-z0-9_]+', ' ', folded).strip()
    return re.sub(r'\s+', ' ', cleaned)


def _clean_text(value: Any) -> str:
    if value is None:
        return ''
    text = str(value).replace('\r\n', '\n').replace('\r', '\n')
    text = _CONTROL_RE.sub('', text)
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')]
    return _MULTI_BLANK_RE.sub('\n\n', '\n'.join(lines)).strip()


def _slugify(value: str, max_len: int = 32) -> str:
    folded = _fold_ascii(value)
    slug = re.sub(r'[^a-z0-9]+', '-', folded).strip('-')
    return (slug[:max_len].strip('-') or 'tai-lieu')


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(int(value)) if math.isfinite(value) else default
    folded = _fold_ascii(str(value)).strip()
    if folded in {'1', 'true', 'yes', 'y', 'co', 'on', 'da xuat ban', 'xuat ban', 'cong bo', 'x'}:
        return True
    if folded in {'0', 'false', 'no', 'n', 'khong', 'off', 'nhap', 'ban nhap', 'draft', 'chua'}:
        return False
    return default


def _parse_date_str(value: Any, default_iso: str | None = None) -> str | None:
    if value is None or value == '':
        return default_iso
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    if not raw:
        return default_iso
    iso_match = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})', raw)
    if iso_match:
        y, m, d = (int(iso_match.group(i)) for i in (1, 2, 3))
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return raw
    vn_match = re.match(r'^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$', raw)
    if vn_match:
        d, m, y = (int(vn_match.group(i)) for i in (1, 2, 3))
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return raw
    return raw


def _parse_list(value: Any, *, max_items: int, pattern: str = r'[;\n,]+') -> list[str]:
    if value is None or value == '':
        return []
    if isinstance(value, list):
        raw_items = [str(item) for item in value]
    else:
        raw_items = re.split(pattern, str(value))
    seen: set[str] = set()
    out: list[str] = []
    for part in raw_items:
        cleaned = _clean_text(part)
        if not cleaned:
            continue
        cleaned = cleaned[:500]
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
        if len(out) >= max_items:
            break
    return out


_STRUCTURED_DATE_RE = re.compile(
    r'^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?'
    r'|\d{1,2}[-/]\d{1,2}[-/]\d{4})$'
)


def _parse_structured_date(value: Any, default_iso: str | None = None) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default_iso
        if not _STRUCTURED_DATE_RE.fullmatch(stripped):
            return stripped
    return _parse_date_str(value, default_iso)


def _parse_status(value: Any, default: str = 'needs_confirmation', *, structured: bool = False) -> str:
    folded = _fold_ascii(str(value or '')).strip()
    if not folded:
        return default
    if folded in {'verified', 'da xac minh', 'xac minh'}:
        return 'verified'
    if folded in {'reviewed_public', 'reviewed public', 'da duyet', 'da duyet nguon cong khai', 'nguon cong khai', 'public'}:
        return 'reviewed_public'
    if folded in {'needs_confirmation', 'needs confirmation', 'can xac nhan', 'nhap', 'draft'}:
        return 'needs_confirmation'
    if structured and _clean_text(value):
        return _clean_text(value)[:80]
    return default


def _parse_kind(value: Any, default: str = 'books', *, structured: bool = False) -> str:
    if structured and _clean_text(value):
        key = _norm_header(value)
        if key in {
            'digital', 'tai lieu so', 'tai lieu so toan van', 'ebook', 'e book', 'ebook toan van',
            'dien tu', 'sach dien tu', 'tai lieu dien tu', 'tai lieu dien tu toan van',
            'giao trinh dien tu', 'luan van dien tu', 'dspace', 'so hoa', 'truc tuyen',
            'pdf', 'so', 'toan van',
        }:
            return 'digital'
        if key in {
            'books', 'book', 'sach', 'sach in', 'sach truyen thong', 'in', 'giay', 'sach giay',
            'truyen thong', 'sach in loai khac', 'tai lieu in', 'ban in', 'print',
            'luan an luan van', 'luan van', 'luan an', 'khoa luan', 'bao tap chi',
            'tap chi', 'an pham dinh ky', 'cd rom', 'cdrom', 'phim', 'giao trinh', 'bai giang',
        }:
            return 'books'
        return _clean_text(value)[:80]
    folded = _fold_ascii(str(value or '')).strip()
    if not folded:
        return default
    if any(token in folded for token in ('digital', 'tai lieu so', 'ebook', 'dien tu', 'dspace', 'so hoa', 'truc tuyen')):
        return 'digital'
    if any(token in folded for token in ('book', 'sach', 'in', 'giay', 'truyen thong')):
        return 'books'
    return default


def _parse_year(value: Any) -> str:
    if value is None or value == '':
        return ''
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        value = int(value)
    raw = str(value).strip()
    match = re.fullmatch(r'(?:[Nn]ăm\s+)?([0-9]{4})(?:\.0+)?', raw)
    return match.group(1) if match else raw[:80]


def _append_url_fragment(base_url: str, fragment: str, *, replace: bool = False) -> str:
    raw = str(base_url or '').strip()
    if not raw:
        return ''
    try:
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return raw
        if parts.fragment and not replace:
            return raw
        return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, fragment))
    except ValueError:
        return raw


_RELS_UNSAFE_RE = re.compile(rb'TargetMode\s*=\s*["\']External["\']', re.IGNORECASE)
_PDF_ERRORS = (PyPdfError, KeyError, TypeError, ValueError, RecursionError, zlib.error)
_MAX_PDF_SHARED_STREAM_REFS = 5
_MAX_PDF_TINY_STREAM_BYTES = 128
_MAX_PDF_TINY_STREAM_REFS = 500
_MAX_PDF_PAGE_CONTENT_REFS = 64


def _has_unsafe_rels(member_name: str, member_bytes: bytes, names: set[str]) -> bool:
    if _RELS_UNSAFE_RE.search(member_bytes) or (b'\x00' in member_bytes and _RELS_UNSAFE_RE.search(member_bytes.replace(b'\x00', b''))):
        return True
    try:
        root = ET.fromstring(member_bytes)
    except ET.ParseError:
        return True
    norm_member = member_name.replace('\\', '/').lstrip('/')
    parent = posixpath.dirname(norm_member)
    owner_dir = posixpath.dirname(parent) if posixpath.basename(parent).lower() == '_rels' else parent
    for elem in root.iter():
        attrs = {k.rsplit('}', 1)[-1].lower(): v for k, v in elem.attrib.items()}
        if attrs.get('targetmode', '').strip().lower() == 'external':
            return True
        target = (attrs.get('target') or '').strip()
        if not target:
            continue
        # openpyxl writes worksheet references from the root of the OOXML package.
        if (
            member_name == 'xl/_rels/workbook.xml.rels'
            and re.fullmatch(r'/xl/worksheets/sheet[0-9]+\.xml', target)
            and target[1:] in names
        ):
            continue
        decoded = unquote(target)
        if '\x00' in decoded or target.startswith(('/', '\\')) or decoded.startswith(('/', '\\')):
            return True
        first_seg = decoded.replace('\\', '/').split('/', 1)[0]
        if ':' in first_seg:
            return True
        joined = posixpath.join(owner_dir, decoded.replace('\\', '/')) if owner_dir else decoded.replace('\\', '/')
        resolved = posixpath.normpath(joined)
        if resolved == '..' or resolved.startswith(('../', '/')):
            return True
    return False


def _looks_like_xml(sample: bytes) -> bool:
    if not sample:
        return False
    probe = sample[:512]
    if probe.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff', b'\xff\xfe', b'\xfe\xff', b'\xef\xbb\xbf')):
        probe = probe.lstrip(b'\xff\xfe\xef\xbb\xbf\x00')
    if b'\x00' in probe:
        probe = probe.replace(b'\x00', b'')
    return probe.lstrip().startswith(b'<')


def _contains_unsafe_xml_decl(raw: bytes) -> bool:
    if _ENTITY_DECL_RE.search(raw):
        return True
    return b'\x00' in raw and bool(_ENTITY_DECL_RE.search(raw.replace(b'\x00', b'')))


def _validate_zip_archive(raw: bytes, required_members: set[str], label: str) -> None:
    max_xml_bytes = 12 * 1024 * 1024
    chunk_size = 64 * 1024
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise DocumentImportError(f'Tệp {label} chứa quá nhiều thành phần bên trong ({len(infos)}).')
            declared_uncompressed = sum(max(0, info.file_size) for info in infos)
            if declared_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise DocumentImportError(f'Tệp {label} có dung lượng giải nén vượt ngưỡng an toàn (40 MiB).')
            names = {info.filename for info in infos}
            if not required_members.issubset(names):
                raise DocumentImportError(f'Tệp {label} không đúng cấu trúc chuẩn.')
            actual_total = 0
            for info in infos:
                lower = info.filename.lower()
                is_rels = lower.endswith('.rels')
                is_xml = lower.endswith(('.xml', '.rels'))
                if is_xml and info.file_size > max_xml_bytes:
                    raise DocumentImportError(f'Thành phần XML trong tệp {label} quá lớn.')
                member_total = 0
                xml_chunks: list[bytes] | None = [] if is_xml else None
                with archive.open(info, 'r') as stream:
                    while True:
                        chunk = stream.read(chunk_size)
                        if not chunk:
                            break
                        if member_total == 0 and not is_xml and _looks_like_xml(chunk):
                            # Catch non-.xml OOXML relationship targets (e.g. sheet1.dat) parsed by openpyxl/XML readers.
                            is_xml = True
                            xml_chunks = []
                        member_total += len(chunk)
                        actual_total += len(chunk)
                        if actual_total > MAX_ZIP_UNCOMPRESSED_BYTES:
                            raise DocumentImportError(f'Tệp {label} có dung lượng giải nén vượt ngưỡng an toàn (40 MiB).')
                        if is_xml:
                            if member_total > max_xml_bytes:
                                raise DocumentImportError(f'Thành phần XML trong tệp {label} quá lớn.')
                            xml_chunks.append(chunk)
                if xml_chunks is not None:
                    member_bytes = b''.join(xml_chunks)
                    if _contains_unsafe_xml_decl(member_bytes):
                        raise DocumentImportError(f'Tệp {label} chứa khai báo XML không an toàn.')
                    if is_rels and _has_unsafe_rels(info.filename, member_bytes, names):
                        raise DocumentImportError(f'Tệp {label} chứa liên kết nội bộ không hợp lệ.')
    except DocumentImportError:
        raise
    except (BadZipFile, LargeZipFile, RuntimeError, ValueError, EOFError, struct.error, zlib.error) as exc:
        raise DocumentImportError(f'Tệp {label} bị lỗi hoặc không đúng định dạng.') from exc


def _decode_text_bytes(raw: bytes) -> str:
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        try:
            return raw.decode('utf-16')
        except UnicodeDecodeError as exc:
            raise DocumentImportError('Tệp UTF-16 không hợp lệ. Hãy lưu lại dưới dạng UTF-8.') from exc
    for encoding in ('utf-8-sig', 'utf-8', 'cp1258', 'cp1252'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')


def _header_field(cell, header_map):
    norm = _norm_header(cell)
    if not norm:
        return None
    if norm in header_map:
        return header_map[norm]
    # Avoid broad suffix matching that turns "Mã sách" into title or "Nhà xuất bản" into published.
    plain = re.sub(r'\s*[(\[].*?[)\]]\s*$', '', str(cell)[:256].rstrip(' *'))
    key = re.sub(r' (bat buoc|khong bat buoc|tuy chon|https|yyyy|dd mm yyyy)$', '', _norm_header(plain))
    return header_map.get(key) or header_map.get(key.replace('_', ' '))


def _map_headers(row: list[Any], header_map: dict[str, str]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for idx, cell in enumerate(row):
        field = _header_field(cell, header_map)
        if field and field != 'ignore' and field not in mapping.values():
            mapping[idx] = field
    return mapping


def _extract_tabular_rows(
    rows: list[list[Any]],
    header_map: dict[str, str],
    origin_prefix: str,
    layouts: list | None = None,
    *,
    allow_single_title: bool = False,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    candidates = [(idx, _map_headers(row, header_map)) for idx, row in enumerate(rows[:10])
                  if any(_clean_text(value) for value in row)]
    if not candidates:
        return []
    header_idx, col_map = next(
        ((idx, fields) for idx, fields in candidates if len(fields) >= 2),
        max(candidates, key=lambda pair: (len(pair[1]), sum(1 for v in rows[pair[0]] if _clean_text(v)) >= 2)),
    )
    if layouts is not None:
        columns = []
        for pos, value in enumerate(rows[header_idx]):
            label = _clean_text(value)
            if not label:
                continue
            mapped = _header_field(value, header_map)
            sample = ''
            for data_row in rows[header_idx + 1 : header_idx + 20]:
                if pos < len(data_row):
                    text = _clean_text(data_row[pos])
                    if text:
                        sample = (text[:59] + '…') if len(text) > 60 else text
                        break
            columns.append({
                'name': label[:120], 'key': _norm_header(label)[:120], 'position': openpyxl.utils.get_column_letter(pos + 1),
                'field': col_map.get(pos), 'duplicate': bool(mapped and mapped != 'ignore' and pos not in col_map),
                'ignored': mapped == 'ignore', 'editable': bool(_norm_header(label)) and len(label) <= 120 and '=' not in label and '\n' not in label,
                'sample': sample,
            })
        layouts.append({'sheet': origin_prefix, 'row': header_idx + 1, 'columns': columns})
    if len(col_map) < 2 and not (allow_single_title and 'title' in col_map.values()):
        return []

    records: list[dict[str, Any]] = []
    for row_num, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(cell is not None and str(cell).strip() for cell in row):
            continue
        record: dict[str, Any] = {'_origin': f'{origin_prefix} · dòng {row_num}'}
        left, right = min(col_map)+1, max(col_map)+1
        record['_range'] = (f'{origin_prefix} · {openpyxl.utils.get_column_letter(left)}{row_num}:'
                            f'{openpyxl.utils.get_column_letter(right)}{row_num}')
        for col_idx, field in col_map.items():
            if col_idx < len(row):
                record[field] = row[col_idx]
        records.append(record)
    return records


def _read_xlsx_records(
    raw: bytes,
    filename: str,
    header_map: dict[str, str],
    layouts: list | None = None,
    *,
    allow_single_title: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    _validate_zip_archive(raw, {'[Content_Types].xml', 'xl/workbook.xml'}, f'Excel ({filename})')
    warnings: list[str] = []
    records: list[dict[str, Any]] = []
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, ET.ParseError, KeyError, TypeError, ValueError, OverflowError, OSError, zlib.error) as exc:
        raise DocumentImportError(f'{filename}: không thể đọc tệp Excel (tệp bị lỗi hoặc cấu trúc XML không hợp lệ).') from exc
    try:
        sheet_names = list(wb.sheetnames)
        if len(sheet_names) > MAX_XLSX_SHEETS:
            warnings.append(f'{filename}: tệp có {len(sheet_names)} trang tính; chỉ đọc {MAX_XLSX_SHEETS} trang tính đầu tiên.')
            sheet_names = sheet_names[:MAX_XLSX_SHEETS]
        for sheet_name in sheet_names:
            if _norm_header(sheet_name) in _GUIDE_SHEET_NAMES and len(wb.sheetnames) > 1:
                continue
            sheet = wb[sheet_name]
            if layouts is not None and (sheet.max_column or 0) > MAX_XLSX_COLS:
                warnings.append(f'{filename} ({sheet_name}): chỉ đọc {MAX_XLSX_COLS} cột đầu tiên.')
            sheet_rows: list[list[Any]] = []
            for row in sheet.iter_rows(
                values_only=True,
                max_row=MAX_ITEMS_PER_BATCH + 20,
                max_col=MAX_XLSX_COLS,
            ):
                sheet_rows.append(list(row))
                if len(sheet_rows) >= MAX_ITEMS_PER_BATCH + 20:
                    warnings.append(f'{filename} ({sheet_name}): chỉ đọc tối đa {MAX_ITEMS_PER_BATCH} dòng dữ liệu đầu tiên.')
                    break
            extracted = _extract_tabular_rows(
                sheet_rows, header_map, sheet_name, layouts, allow_single_title=allow_single_title,
            )
            if extracted:
                records.extend(extracted)
                if len(records) >= MAX_ITEMS_PER_BATCH + 20:
                    records = records[:MAX_ITEMS_PER_BATCH + 20]
                    break
    except (ET.ParseError, KeyError, TypeError, ValueError, OverflowError, OSError, zlib.error) as exc:
        raise DocumentImportError(f'{filename}: lỗi khi đọc dữ liệu trang tính Excel.') from exc
    finally:
        wb.close()
    if not records:
        warnings.append(
            f'{filename}: không nhận diện được dòng tiêu đề cột hợp lệ. Hãy dùng tệp mẫu Excel hoặc kiểm tra tên cột.'
        )
    return records, warnings


def _read_csv_records(
    raw: bytes,
    filename: str,
    header_map: dict[str, str],
    layouts: list | None = None,
    *,
    strict_cols: bool = False,
    allow_single_title: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    text = _decode_text_bytes(raw)
    if '\x00' in text:
        raise DocumentImportError(f'{filename}: tệp CSV chứa ký tự NUL không hợp lệ.')
    # Excel may prepend a delimiter directive. Replace it with a blank line to retain row numbers.
    directive = re.match(r'^sep=([,;\t|])\r?\n', text, re.IGNORECASE)
    if directive:
        text = '\n' + text[directive.end():]
    sample = text[:4096]
    delimiter = ','
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t|')
        delimiter = dialect.delimiter
    except csv.Error:
        first = next((line for line in sample.splitlines() if line.strip()), '')
        delimiter = max(',;\t|', key=first.count)
    if directive:
        delimiter = directive.group(1)
    rows: list[list[Any]] = []
    warnings: list[str] = []
    wide_warned = False
    reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=layouts is not None)
    try:
        for row in reader:
            if layouts is not None and any(cell.strip() for cell in row[MAX_XLSX_COLS:]):
                if strict_cols:
                    raise DocumentImportError(f'{filename}: chỉ hỗ trợ tối đa {MAX_XLSX_COLS} cột. Hãy bỏ các cột không dùng.')
                if not wide_warned:
                    warnings.append(f'{filename}: tệp có nhiều hơn {MAX_XLSX_COLS} cột; chỉ đọc {MAX_XLSX_COLS} cột đầu tiên.')
                    wide_warned = True
            rows.append(row[:MAX_XLSX_COLS])
            if len(rows) >= MAX_ITEMS_PER_BATCH + 20:
                break
    except csv.Error as exc:
        raise DocumentImportError(f'{filename}: tệp CSV bị lỗi cú pháp.') from exc
    records = _extract_tabular_rows(
        rows, header_map, 'CSV', layouts, allow_single_title=allow_single_title,
    )
    if layouts and records:
        header_row = layouts[0]['row']
        width = len(rows[header_row - 1])
        if width < MAX_XLSX_COLS:
            for number, row in enumerate(rows[header_row:], start=header_row + 1):
                if any(cell.strip() for cell in row) and len(row) > width and any(cell.strip() for cell in row[width:]):
                    raise DocumentImportError(
                        f'{filename} · dòng {number}: có {len(row)} cột thay vì {width}. '
                        'Kiểm tra dấu phân cách và đặt nội dung chứa dấu phân cách trong dấu ngoặc kép.'
                    )
    if not records:
        warnings.append(f'{filename}: không tìm thấy dòng tiêu đề cột hợp lệ trong tệp CSV.')
    return records, warnings


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f'Unsupported JSON constant: {token}')


def _read_json_records(raw: bytes, filename: str) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        parsed = json.loads(_decode_text_bytes(raw), parse_constant=_reject_json_constant)
    except (ValueError, RecursionError) as exc:
        raise DocumentImportError(f'{filename}: tệp JSON không hợp lệ.') from exc
    if isinstance(parsed, dict) and isinstance(parsed.get('items'), list):
        parsed = parsed['items']
    if not isinstance(parsed, list):
        raise DocumentImportError(f'{filename}: tệp JSON phải là danh sách mảng các bản ghi.')
    records: list[dict[str, Any]] = []
    warnings: list[str] = []
    skipped_non_dict = 0
    max_scan = MAX_ITEMS_PER_BATCH + 20
    if len(parsed) > max_scan:
        warnings.append(f'{filename}: tệp có {len(parsed)} phần tử; chỉ đọc tối đa {max_scan} phần tử đầu tiên.')
    for idx, entry in enumerate(parsed[:max_scan], start=1):
        if isinstance(entry, dict):
            records.append({**entry, '_origin': f'JSON #{idx}'})
        else:
            skipped_non_dict += 1
            if len(warnings) < MAX_JSON_WARNINGS:
                warnings.append(f'{filename}: bỏ qua phần tử #{idx} không phải đối tượng JSON.')
    if skipped_non_dict > MAX_JSON_WARNINGS:
        warnings.append(f'{filename}: còn {skipped_non_dict - MAX_JSON_WARNINGS} phần tử khác không phải đối tượng JSON đã bị bỏ qua.')
    return records, warnings


def _docx_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    for node in p_elem.iter():
        if node.tag == _W_T and node.text:
            parts.append(node.text)
        elif node.tag == _W_TAB:
            parts.append('\t')
        elif node.tag in (_W_BR, _W_CR):
            parts.append('\n')
    return _clean_text(''.join(parts))


def _docx_is_heading(p_elem: ET.Element) -> bool:
    for node in p_elem.iter(_W_PSTYLE):
        val = (node.attrib.get(_W_VAL) or '').strip().lower()
        if any(token in val for token in ('heading', 'title', 'subtitle', 'tieude', 'tieu_de')):
            return True
    return False


def _read_docx_elements(raw: bytes, filename: str) -> tuple[list[tuple[bool, str]], list[list[list[str]]]]:
    _validate_zip_archive(raw, {'[Content_Types].xml', 'word/document.xml'}, f'Word ({filename})')
    with ZipFile(io.BytesIO(raw)) as archive:
        xml_bytes = archive.read('word/document.xml')
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise DocumentImportError(f'{filename}: không thể đọc nội dung XML của tệp Word.') from exc

    body = root.find(f'{{{_W_NS}}}body')
    if body is None:
        return [], []

    paragraphs: list[tuple[bool, str]] = []
    tables: list[list[list[str]]] = []
    for child in body:
        if child.tag == _W_P:
            text = _docx_paragraph_text(child)
            if text:
                paragraphs.append((_docx_is_heading(child), text))
        elif child.tag == _W_TBL:
            table_rows: list[list[str]] = []
            for tr in child.findall(_W_TR):
                row_cells: list[str] = []
                for tc in tr.findall(_W_TC):
                    cell_lines = [_docx_paragraph_text(p) for p in tc.findall(_W_P)]
                    row_cells.append('\n'.join(line for line in cell_lines if line).strip())
                if any(row_cells):
                    table_rows.append(row_cells)
            if table_rows:
                tables.append(table_rows)
    return paragraphs, tables


def _split_long_answer(title: str, question: str, answer: str, origin: str, page: int | None = None) -> list[dict[str, Any]]:
    cleaned = _clean_text(answer)
    if not cleaned:
        return []
    if len(cleaned) <= MAX_SECTION_ANSWER_CHARS:
        return [{'title': title[:200], 'question': question[:500], 'answer': cleaned, '_origin': origin, '_page': page}]
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0
    for para in cleaned.split('\n\n'):
        if len(para) > MAX_SECTION_ANSWER_CHARS:
            if buf:
                chunks.append('\n\n'.join(buf))
                buf, buf_len = [], 0
            for start in range(0, len(para), MAX_SECTION_ANSWER_CHARS):
                chunks.append(para[start:start + MAX_SECTION_ANSWER_CHARS].strip())
            continue
        extra = len(para) + (2 if buf else 0)
        if buf and buf_len + extra > MAX_SECTION_ANSWER_CHARS:
            chunks.append('\n\n'.join(buf))
            buf, buf_len = [para], len(para)
        else:
            buf.append(para)
            buf_len += extra
    if buf:
        chunks.append('\n\n'.join(buf))
    total = len(chunks)
    out = []
    for idx, chunk in enumerate(chunks, start=1):
        suffix = f' (Phần {idx}/{total})' if total > 1 else ''
        out.append({
            'title': (title[:200 - len(suffix)] + suffix),
            'question': (question[:500 - len(suffix)] + suffix),
            'answer': chunk,
            '_origin': f'{origin} · phần {idx}/{total}' if total > 1 else origin,
            '_page': page,
        })
    return out


def _extract_qa_blocks(lines: list[tuple[bool, str, int | None]]) -> list[dict[str, Any]]:
    """Extract explicit Q&A pairs like 'Câu hỏi: ...' / 'Trả lời: ...'."""
    records: list[dict[str, Any]] = []
    cur_q: str | None = None
    cur_a: list[str] = []
    cur_page: int | None = None
    in_answer = False

    def flush():
        nonlocal cur_q, cur_a, cur_page, in_answer
        if cur_q and any(part.strip() for part in cur_a):
            answer = '\n\n'.join(part for part in cur_a if part.strip())
            origin = f'Trang {cur_page}' if cur_page else f'Hỏi đáp #{len(records) + 1}'
            records.extend(_split_long_answer(cur_q, cur_q, answer, origin, cur_page))
        cur_q, cur_a, cur_page, in_answer = None, [], None, False

    for _is_head, text, page in lines:
        for raw_line in text.split('\n'):
            line = raw_line.strip()
            if not line:
                continue
            q_match = _QUESTION_PREFIX_RE.match(line)
            if q_match:
                flush()
                cur_q = q_match.group(1).strip()
                cur_page = page
                in_answer = False
                continue
            a_match = _ANSWER_PREFIX_RE.match(line)
            if a_match and cur_q is not None:
                in_answer = True
                rest = a_match.group(1).strip()
                if rest:
                    cur_a.append(rest)
                continue
            if cur_q is not None:
                if in_answer:
                    cur_a.append(line)
                else:
                    cur_q = f'{cur_q} {line}'.strip()
    flush()
    return records


def _looks_like_heading(is_styled_heading: bool, text: str) -> bool:
    if is_styled_heading:
        return True
    first_line = text.split('\n', 1)[0].strip()
    if len(first_line) < 4 or len(first_line) > 180 or '\n' in text:
        return False
    if _SECTION_HEADING_RE.match(first_line):
        return True
    return bool(first_line.endswith('?') and len(first_line) <= 160)


def _extract_knowledge_from_blocks(
    blocks: list[tuple[bool, str, int | None]],
    file_stem: str,
) -> list[dict[str, Any]]:
    if not blocks:
        return []
    qa_records = _extract_qa_blocks(blocks)
    if qa_records:
        return qa_records

    sections: list[tuple[str, list[str], int | None]] = []
    cur_title: str | None = None
    cur_body: list[str] = []
    cur_page: int | None = None

    for is_head, text, page in blocks:
        if _looks_like_heading(is_head, text):
            if cur_title and cur_body:
                sections.append((cur_title, cur_body, cur_page))
                cur_body = []
            elif cur_title and not cur_body:
                # Consecutive heading (e.g. Chapter -> Article): fold parent heading or advance
                cur_title = f'{cur_title} — {text}' if len(cur_title) + len(text) < 160 else text
                cur_page = page if cur_page is None else cur_page
                continue
            cur_title = text.strip()
            cur_page = page
        else:
            if cur_title is None:
                cur_title = file_stem
                cur_page = page
            cur_body.append(text)
    if cur_title and cur_body:
        sections.append((cur_title, cur_body, cur_page))

    if len(sections) >= 2 or (len(sections) == 1 and sections[0][0] != file_stem):
        out: list[dict[str, Any]] = []
        for idx, (sec_title, body_parts, page) in enumerate(sections, start=1):
            answer = '\n\n'.join(body_parts)
            origin = f'Trang {page}' if page else f'Mục {idx}'
            out.extend(_split_long_answer(sec_title, sec_title, answer, origin, page))
        if out:
            return out

    full_text = '\n\n'.join(text for _, text, _ in blocks)
    first_page = next((page for _, _, page in blocks if page is not None), None)
    origin = f'Trang {first_page}' if first_page else 'Toàn văn'
    return _split_long_answer(file_stem, file_stem, full_text, origin, first_page)


def _extract_books_from_blocks(
    blocks: list[tuple[bool, str, int | None]],
    file_stem: str,
    pdf_meta: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    if not blocks:
        return []

    # 1. Structured Key: Value blocks (Nhan đề: ..., Tác giả: ...)
    kv_records: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    last_field: str | None = None
    for _is_head, text, page in blocks:
        for raw_line in text.split('\n'):
            line = raw_line.strip()
            if not line:
                continue
            match = _BOOK_KEY_RE.match(line)
            if match:
                field = BOOK_HEADER_MAP.get(_norm_header(match.group(1)))
                val = match.group(2).strip()
                if field == 'title' and current.get('title'):
                    kv_records.append(current)
                    current = {}
                if field:
                    current[field] = f'{current[field]}\n{val}'.strip() if current.get(field) else val
                    current.setdefault('_origin', f'Trang {page}' if page else f'Mục #{len(kv_records) + 1}')
                    current.setdefault('_page', page)
                    last_field = field
                continue
            if last_field and current:
                current[last_field] = f'{current[last_field]}\n{line}'.strip()
    if current.get('title'):
        kv_records.append(current)
    if kv_records:
        return kv_records

    # 2. Bibliography / numbered or bulleted list lines (e.g., "1. Giáo trình Python - Nguyễn Văn A (2024)")
    bib_records: list[dict[str, Any]] = []
    all_lines = ((line.strip(), page) for _, text, page in blocks for line in text.split('\n') if line.strip())
    for idx, (line, page) in enumerate(all_lines, start=1):
        if len(line) > 360:
            continue
        match = _BIB_LINE_RE.match(line)
        if match:
            title_part = match.group(1).strip(' .;,-')
            author_part = (match.group(2) or '').strip(' .;,-')
            year_part = match.group(3) or ''
            url_part = (match.group(4) or '').strip(' .,;)')
            if len(title_part) >= 4:
                bib_records.append({
                    'title': title_part[:500],
                    'author': author_part[:300],
                    'year': year_part,
                    'source_url': url_part,
                    '_origin': f'Dòng {idx}',
                    '_page': page,
                })
    if len(bib_records) >= 2:
        return bib_records

    # 3. Fallback: single catalog draft per uploaded document using PDF/DOCX metadata + excerpt
    meta = pdf_meta or {}
    full_text = '\n\n'.join(text for _, text, _ in blocks)
    first_heading = next((text for is_head, text, _ in blocks if is_head and len(text) <= 250), '')
    title = (meta.get('title') or first_heading or file_stem)[:500]
    return [{
        'title': title,
        'author': (meta.get('author') or '')[:300],
        'subjects': (meta.get('subject') or '')[:1000],
        'description': full_text[:MAX_BOOK_DESC_CHARS],
        '_origin': 'Toàn văn tệp',
        '_whole_document': True,
    }]


def _read_docx_records(
    raw: bytes,
    filename: str,
    target: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    paragraphs, tables = _read_docx_elements(raw, filename)
    header_map = KNOWLEDGE_HEADER_MAP if target == 'knowledge' else BOOK_HEADER_MAP
    warnings: list[str] = []
    records: list[dict[str, Any]] = []

    used_tables = 0
    for t_idx, table in enumerate(tables, start=1):
        extracted = _extract_tabular_rows(table, header_map, f'Bảng {t_idx}')
        if extracted:
            records.extend(extracted)
            used_tables += 1

    if used_tables == 0:
        blocks: list[tuple[bool, str, int | None]] = [(is_head, text, None) for is_head, text in paragraphs]
        # Append any non-tabular table text cleanly so policy tables in DOCX aren't lost.
        for table in tables:
            row_lines = [' | '.join(cell for cell in row if cell) for row in table]
            table_text = '\n'.join(line for line in row_lines if line)
            if table_text:
                blocks.append((False, table_text, None))
        stem = Path(filename).stem.replace('_', ' ').replace('-', ' ').strip() or 'Tài liệu Word'
        if target == 'knowledge':
            records = _extract_knowledge_from_blocks(blocks, stem)
        else:
            records = _extract_books_from_blocks(blocks, stem)
    if not records:
        warnings.append(f'{filename}: không trích xuất được nội dung văn bản từ tệp Word.')
    return records, warnings


def _likely_partial_scan(page, text):
    """Sparse text over a large image often represents a page number or header."""
    if len(text.split()) >= 18 or len(text) >= 140:
        return False
    try:
        objects = page.get('/Resources', {}).get_object().get('/XObject')
        if objects:
            for ref in objects.get_object().values():
                image = ref.get_object()
                if (image.get('/Subtype') == '/Image' and int(image.get('/Width', 0)) >= 400
                        and int(image.get('/Height', 0)) >= 400):
                    return True
    except (AttributeError, TypeError, ValueError, PdfReadError):
        return False
    return False


def _locate_pdf_answers(records, blocks):
    """Anchor ordered answer chunks to PDF text, preserving section origins on misses."""
    from bisect import bisect_right

    starts, pages, parts = [], [], []
    offset = 0
    for _, text, page in blocks:
        part = ' '.join(text.split())
        if not part:
            continue
        starts.append(offset)
        pages.append(page)
        parts.append(part)
        offset += len(part) + 1
    document = ' '.join(parts)
    cursor = 0
    for rec in records:
        chunk = ' '.join(rec['answer'].split())
        if not chunk:
            continue
        start = document.find(chunk, cursor)
        if start < 0:
            continue
        cursor = start + len(chunk)
        first = pages[bisect_right(starts, start) - 1]
        last = pages[bisect_right(starts, cursor - 1) - 1]
        rec['_page'], rec['_page_end'] = first, last
        rec['_origin'] = f'Trang {first}' + (f'–{last}' if last != first else '')


def _pdf_content_refs(page_obj: Any) -> list[Any]:
    if not (hasattr(page_obj, 'raw_get') and '/Contents' in page_obj):
        return []
    try:
        contents = page_obj.raw_get('/Contents')
    except _PDF_ERRORS:
        return []
    if isinstance(contents, ArrayObject):
        return list(contents)
    if contents is not None and hasattr(contents, 'get_object'):
        try:
            resolved = contents.get_object()
        except _PDF_ERRORS:
            return [contents]
        if isinstance(resolved, ArrayObject):
            return list(resolved)
    return [contents] if contents is not None else []


def _is_tiny_pdf_stream(ref: Any) -> bool:
    try:
        obj = ref.get_object() if hasattr(ref, 'get_object') else ref
        raw_data = getattr(obj, '_data', None)
        if not isinstance(raw_data, (bytes, bytearray)):
            return False
        if not raw_data:
            return True
        flt = obj.get('/Filter') if hasattr(obj, 'get') else None
        if not flt:
            return len(raw_data) <= _MAX_PDF_TINY_STREAM_BYTES
        if str(flt) == '/FlateDecode' and len(raw_data) <= _MAX_PDF_TINY_STREAM_BYTES:
            sample = zlib.decompressobj().decompress(bytes(raw_data), _MAX_PDF_TINY_STREAM_BYTES + 1)
            return len(sample) <= _MAX_PDF_TINY_STREAM_BYTES
    except Exception:  # noqa: BLE001
        return False
    return False


def _read_pdf_records(
    raw: bytes,
    filename: str,
    target: str,
    *,
    enable_ocr: bool = True,
    checkpoint=None,
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    if not raw.startswith(b'%PDF-'):
        raise DocumentImportError(f'{filename}: tệp không đúng định dạng PDF.')
    try:
        reader = PdfReader(io.BytesIO(raw))
        is_encrypted = reader.is_encrypted
    except _PDF_ERRORS as exc:
        raise DocumentImportError(f'{filename}: không thể đọc tệp PDF (tệp có thể bị hỏng).') from exc

    warnings: list[str] = []
    ocr_meta: dict[str, Any] = {'ocr_pages': 0, 'ocr_engine': 'none', 'needs_ocr_pages': 0}
    if is_encrypted:
        try:
            if not reader.decrypt(''):
                warnings.append(f'{filename}: tệp PDF được đặt mật khẩu bảo vệ nên không thể trích xuất văn bản.')
                return [], warnings, ocr_meta
        except Exception:  # noqa: BLE001
            warnings.append(f'{filename}: tệp PDF bị mã hóa, không thể trích xuất văn bản.')
            return [], warnings, ocr_meta

    try:
        total_pages = len(reader.pages)
    except _PDF_ERRORS as exc:
        raise DocumentImportError(f'{filename}: không thể đọc danh sách trang của tệp PDF.') from exc
    page_limit = min(total_pages, MAX_PDF_PAGES)
    if total_pages > MAX_PDF_PAGES:
        warnings.append(f'{filename}: tệp có {total_pages} trang; chỉ trích xuất {MAX_PDF_PAGES} trang đầu.')

    page_texts: dict[int, str] = {}
    blank_pages: list[int] = []
    total_extracted_chars = 0
    stream_ref_counts: dict[tuple[int, int], int] = {}
    stream_tiny_cache: dict[tuple[int, int], bool] = {}
    truncated_pdf_text = False
    for page_no in range(1, page_limit + 1):
        try:
            page_obj = reader.pages[page_no - 1]
        except _PDF_ERRORS as exc:
            raise DocumentImportError(f'{filename}: không thể đọc trang {page_no} của tệp PDF.') from exc
        # Detect PDF shared-stream decompression bombs where many pages point to the same /Contents object.
        content_refs = _pdf_content_refs(page_obj)
        if len(content_refs) > _MAX_PDF_PAGE_CONTENT_REFS:
            truncated_pdf_text = True
            break
        stream_bomb = False
        for contents_ref in content_refs:
            ref_id = getattr(contents_ref, 'idnum', None)
            ref_gen = getattr(contents_ref, 'generation', None)
            if isinstance(ref_id, int) and isinstance(ref_gen, int):
                key = (ref_id, ref_gen)
                is_tiny = stream_tiny_cache.get(key)
                if is_tiny is None:
                    is_tiny = _is_tiny_pdf_stream(contents_ref)
                    stream_tiny_cache[key] = is_tiny
                ref_limit = _MAX_PDF_TINY_STREAM_REFS if is_tiny else _MAX_PDF_SHARED_STREAM_REFS
                stream_ref_counts[key] = stream_ref_counts.get(key, 0) + 1
                if stream_ref_counts[key] > ref_limit:
                    truncated_pdf_text = True
                    stream_bomb = True
                    break
        if stream_bomb:
            break
        try:
            raw_text = page_obj.extract_text() or ''
        except Exception:  # noqa: BLE001
            raw_text = ''
        if len(raw_text) > MAX_PDF_PAGE_CHARS:
            raw_text = raw_text[:MAX_PDF_PAGE_CHARS]
            truncated_pdf_text = True
        cleaned = _clean_text(raw_text)
        if cleaned:
            remaining_budget = MAX_PDF_TOTAL_CHARS - total_extracted_chars
            if remaining_budget <= 0:
                truncated_pdf_text = True
                break
            if len(cleaned) > remaining_budget:
                cleaned = cleaned[:remaining_budget]
                truncated_pdf_text = True
            page_texts[page_no] = cleaned
            total_extracted_chars += len(cleaned)
            if truncated_pdf_text and total_extracted_chars >= MAX_PDF_TOTAL_CHARS:
                break
        if not cleaned or _likely_partial_scan(page_obj, cleaned):
            blank_pages.append(page_no)
    if truncated_pdf_text:
        warnings.append(f'{filename}: nội dung văn bản trích xuất vượt ngưỡng an toàn và đã được giới hạn.')

    partial = set(page_texts).intersection(blank_pages)
    ocr_meta['partial_pages'] = len(partial)
    if partial:
        warnings.append(f'{filename}: {len(partial)} trang có ảnh lớn nhưng ít chữ. Hãy đối chiếu với PDF gốc.')
    ocr_recovered_pages: set[int] = set()
    if blank_pages:
        status_info = ocr_service.ocr_status()
        if enable_ocr and status_info['configured']:
            ocr_result = ocr_service.ocr_pdf_pages(raw, blank_pages, checkpoint=checkpoint)
            ocr_meta['ocr_engine'] = ocr_result['engine']
            for page_no, ocr_text in ocr_result['texts'].items():
                cleaned_ocr = _clean_text(ocr_text)
                if page_no in partial:
                    original = page_texts[page_no]
                    if len(cleaned_ocr.split()) <= len(original.split()):
                        continue
                    if not original.isdigit() and original.casefold() not in cleaned_ocr.casefold():
                        cleaned_ocr = original + '\n' + cleaned_ocr
                if cleaned_ocr:
                    page_texts[page_no] = cleaned_ocr
                    ocr_recovered_pages.add(page_no)
            ocr_meta['ocr_pages'] = len(ocr_recovered_pages)
            if ocr_result['warning']:
                warnings.append(f'{filename}: {ocr_result["warning"]}')
            unresolved = len(blank_pages) - len(ocr_recovered_pages)
            ocr_meta['needs_ocr_pages'] = unresolved
            if unresolved > 0:
                warnings.append(
                    f'{filename}: còn {unresolved}/{page_limit} trang không có lớp văn bản đầy đủ sau khi chạy OCR.'
                )
        else:
            ocr_meta['needs_ocr_pages'] = len(blank_pages)
            if enable_ocr and not status_info['configured']:
                warnings.append(
                    f'{filename}: có {len(blank_pages)}/{page_limit} trang không có lớp văn bản. {status_info["detail"]}'
                )
            else:
                warnings.append(
                    f'{filename}: có {len(blank_pages)}/{page_limit} trang không có lớp văn bản (có thể là ảnh quét/scan cần bật OCR).'
                )

    blocks: list[tuple[bool, str, int | None]] = []
    for page_no in range(1, page_limit + 1):
        cleaned = page_texts.get(page_no)
        if not cleaned:
            continue
        for para in cleaned.split('\n\n'):
            for subline in para.split('\n'):
                sub = subline.strip()
                if sub:
                    blocks.append((False, sub, page_no))

    pdf_meta: dict[str, str] = {}
    try:
        meta = getattr(reader, 'metadata', None)
        if meta:
            for key, attr in (('title', 'title'), ('author', 'author'), ('subject', 'subject')):
                val = getattr(meta, attr, None)
                if isinstance(val, str) and val.strip():
                    pdf_meta[key] = _clean_text(val)
    except _PDF_ERRORS as exc:
        raise DocumentImportError(f'{filename}: không thể đọc siêu dữ liệu của tệp PDF.') from exc

    stem = Path(filename).stem.replace('_', ' ').replace('-', ' ').strip() or 'Tài liệu PDF'
    if target == 'knowledge':
        records = _extract_knowledge_from_blocks(blocks, stem)
        _locate_pdf_answers(records, blocks)
    else:
        records = _extract_books_from_blocks(blocks, stem, pdf_meta=pdf_meta)

    if ocr_recovered_pages:
        for rec in records:
            first = rec.get('_page') or 0
            if rec.get('_whole_document') or any(first <= p <= rec.get('_page_end', first) for p in ocr_recovered_pages):
                rec['_origin'] = f"{rec.get('_origin') or 'PDF'} (OCR)"

    if not records and not warnings:
        warnings.append(f'{filename}: không trích xuất được nội dung văn bản từ tệp PDF.')
    return records, warnings, ocr_meta


_FIELD_NAMES = {
    'title': 'Nhan đề', 'author': 'Tác giả', 'year': 'Năm xuất bản', 'kind': 'Loại tài liệu', 'subjects': 'Chủ đề',
    'description': 'Mô tả', 'source_url': 'URL nguồn', 'checked_at': 'Ngày đối chiếu', 'question': 'Câu hỏi',
    'answer': 'Nội dung trả lời', 'category': 'Danh mục', 'source_title': 'Tên nguồn', 'status': 'Trạng thái kiểm duyệt',
    'aliases': 'Câu hỏi tương đương', 'keywords': 'Từ khóa', 'verified_by': 'Người xác minh',
    'valid_from': 'Hiệu lực từ', 'valid_until': 'Hiệu lực đến', 'published': 'Xuất bản',
}


def _vietnamese_error(err, field) -> str:
    """Library staff read these next to the row, so the built-in English text of Pydantic is replaced."""
    name, kind = _FIELD_NAMES.get(field, 'Mục này'), str(err.get('type', ''))
    if kind == 'value_error':
        return str(err.get('msg', 'Dữ liệu không hợp lệ')).removeprefix('Value error, ').strip()
    if kind in ('missing', 'string_too_short') or err.get('input') in (None, ''):
        return f'{name} không được để trống.'
    if kind in ('string_too_long', 'too_long'):
        return f'{name} dài quá {err.get("ctx", {}).get("max_length", "mức cho phép")}{" mục" if kind == "too_long" else " ký tự"}.'
    if field == 'year':
        return 'Năm xuất bản phải gồm 4 chữ số hoặc để trống.'
    if kind == 'literal_error':
        return f'{name} không nằm trong các lựa chọn cho phép.'
    if kind.startswith('date'):
        return f'{name} không đúng dạng ngày.'
    return f'{name} không hợp lệ.'


def _format_validation_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for err in exc.errors():
        loc = '.'.join(str(part) for part in err.get('loc', ()) if part != '__root__')
        msg = _vietnamese_error(err, loc.split('.')[0])
        messages.append(f'{loc}: {msg}' if loc else msg)
    return messages


def parse_uploaded_files(
    files: list[tuple[str, bytes]],
    *,
    target: str,
    defaults: dict[str, Any],
    existing_knowledge_keys: set[tuple[str, str]] | None = None,
    existing_book_urls: set[str] | None = None,
    progress=None,
) -> dict[str, Any]:
    """Parse 1..10 uploaded files into validated preview records without writing to DB."""
    if not files:
        raise DocumentImportError('Vui lòng chọn ít nhất một tệp để nhập.')
    if len(files) > MAX_FILES_PER_REQUEST:
        raise DocumentImportError(f'Mỗi lần tải lên tối đa {MAX_FILES_PER_REQUEST} tệp.')

    default_date = _parse_date_str(defaults.get('checked_at'), today().isoformat()) or today().isoformat()
    default_source_url = str(defaults.get('source_url') or '').strip()
    default_source_title = _clean_text(defaults.get('source_title') or '')
    default_category = _clean_text(defaults.get('category') or 'general')[:50] or 'general'
    default_status = _parse_status(defaults.get('status'), 'needs_confirmation')
    default_published = _parse_bool(defaults.get('published'), False)
    default_verified_by = _clean_text(defaults.get('verified_by') or '') or None
    default_kind = _parse_kind(defaults.get('kind'), 'books')
    enable_ocr = _parse_bool(defaults.get('enable_ocr'), True)

    header_map = KNOWLEDGE_HEADER_MAP if target == 'knowledge' else BOOK_HEADER_MAP
    if defaults.get('column_map'):
        allowed = set(header_map.values()) | {'ignore'}
        header_map = header_map.copy()
        for line in defaults['column_map'].splitlines():
            if not line.strip():
                continue
            name, _, field = line.partition('=')
            if not _norm_header(name) or field.strip() not in allowed:
                raise DocumentImportError('Ánh xạ cột không hợp lệ: ' + line[:80])
            header_map[_norm_header(name)] = field.strip()
    file_summaries: list[dict[str, Any]] = []
    overall_warnings: list[str] = []
    raw_items: list[tuple[str, str, dict[str, Any]]] = []

    for position, (filename, raw) in enumerate(files):
        if progress:
            progress(position)
        safe_name = Path(filename or 'upload').name
        ext = Path(safe_name).suffix.lower()
        if len(raw) > MAX_FILE_BYTES:
            raise DocumentImportError(f'{safe_name}: dung lượng tệp vượt quá giới hạn 10 MiB.')
        if not raw:
            file_summaries.append({'filename': safe_name, 'format': ext.lstrip('.') or 'unknown', 'extracted': 0, 'warnings': ['Tệp trống.']})
            continue
        if ext in LEGACY_EXTENSIONS:
            raise DocumentImportError(f'{safe_name}: {LEGACY_EXTENSIONS[ext]}')
        if ext not in SUPPORTED_EXTENSIONS:
            raise DocumentImportError(
                f'{safe_name}: chưa hỗ trợ định dạng "{ext or "không rõ"}". Hỗ trợ: .docx, .pdf, .xlsx, .csv, .json, .pptx, .txt, .md.'
            )

        layouts = [] if ext in ('.xlsx', '.csv') else None
        ocr_meta: dict[str, Any] = {}
        if ext in ('.md', '.txt', '.pptx'):
            blocks = []
            if ext == '.pptx':
                _validate_zip_archive(raw, {'[Content_Types].xml', 'ppt/presentation.xml'}, safe_name)
                with ZipFile(io.BytesIO(raw)) as archive:
                    slides = sorted((int(m[1]), name) for name in archive.namelist()
                                    if (m := re.fullmatch(r'ppt/slides/slide(\d{1,5})\.xml', name)))
                    for number, name in slides:
                        try:
                            slide = ET.fromstring(archive.read(name))
                        except ET.ParseError as exc:
                            raise DocumentImportError(f'{safe_name}: không đọc được slide {number}.') from exc
                        lines = [el.text.strip() for el in slide.iter() if el.tag.endswith('}t') and el.text and el.text.strip()]
                        if lines:
                            blocks.extend([(True, f'Slide {number} · {lines[0]}', None),
                                           (False, ' '.join(lines[1:] or lines), None)])
            else:
                for line in _decode_text_bytes(raw).splitlines():
                    if line.strip():
                        blocks.append((line.startswith('#'), line.lstrip('# ').strip(), None))
            extract = _extract_knowledge_from_blocks if target == 'knowledge' else _extract_books_from_blocks
            recs = extract(blocks, Path(safe_name).stem)
            warns = [] if recs else [f'{safe_name}: không tìm thấy văn bản có thể nhập.']
        elif ext == '.xlsx':
            recs, warns = _read_xlsx_records(
                raw, safe_name, header_map, layouts, allow_single_title=target == 'books',
            )
        elif ext == '.csv':
            recs, warns = _read_csv_records(
                raw, safe_name, header_map, layouts,
                strict_cols=target == 'books', allow_single_title=target == 'books',
            )
        elif ext == '.json':
            recs, warns = _read_json_records(raw, safe_name)
        elif ext == '.docx':
            recs, warns = _read_docx_records(raw, safe_name, target)
        else:
            def checkpoint(position=position):
                progress(position)
            recs, warns, ocr_meta = _read_pdf_records(raw, safe_name, target, enable_ocr=enable_ocr,
                                                      checkpoint=checkpoint if progress else None)

        file_summaries.append({
            'filename': safe_name,
            'format': ext.lstrip('.'),
            'extracted': len(recs),
            **({'layouts': layouts} if layouts else {}),
            'warnings': warns,
            **ocr_meta,
        })
        overall_warnings.extend(warns)
        for rec in recs:
            raw_items.append((safe_name, ext, rec))

    truncated = False
    if len(raw_items) > MAX_ITEMS_PER_BATCH:
        truncated = True
        overall_warnings.append(
            f'Tổng số mục trích xuất ({len(raw_items)}) vượt giới hạn {MAX_ITEMS_PER_BATCH} mục/lần nhập; chỉ giữ {MAX_ITEMS_PER_BATCH} mục đầu tiên.'
        )
        raw_items = raw_items[:MAX_ITEMS_PER_BATCH]

    preview_items: list[dict[str, Any]] = []
    seen_book_urls: set[str] = set()
    existing_k = {knowledge_key(*pair) for pair in existing_knowledge_keys or ()}
    seen_k = set()
    existing_b = existing_book_urls or set()

    for idx, (safe_name, ext, rec) in enumerate(raw_items, start=1):
        origin = str(rec.get('_origin') or f'Mục #{idx}')
        page_no = rec.get('_page')
        stem = Path(safe_name).stem.replace('_', ' ').replace('-', ' ').strip() or safe_name

        if target == 'knowledge':
            question = _clean_text(rec.get('question') or rec.get('title') or '')[:500]
            title = _clean_text(rec.get('title') or question or stem)[:200]
            answer = _clean_text(rec.get('answer') or '')[:12000]
            source_url = str(rec.get('source_url') or default_source_url).strip()
            if not rec.get('source_url') and source_url and ext == '.pdf' and isinstance(page_no, int):
                source_url = _append_url_fragment(source_url, f'page={page_no}')
            source_title = _clean_text(rec.get('source_title') or default_source_title or stem)[:200]
            locator = ''
            if ext == '.xlsx' and rec.get('_range'):
                locator = 'Trang tính '+rec['_range']
            elif ext in ('.docx', '.pptx', '.md', '.txt'):
                locator = origin if origin.startswith('Bảng ') else f'{origin} · {title}'
            elif ext == '.pdf' and isinstance(page_no, int):
                locator = f'Trang {page_no}'
                if rec.get('_page_end', page_no) > page_no:
                    locator += f"–{rec['_page_end']}"
            if locator:
                suffix = ' · '+locator[:120]
                source_title = source_title[:200-len(suffix)]+suffix
            category = _clean_text(rec.get('category') or default_category)[:50] or 'general'
            checked_at = _parse_structured_date(rec.get('checked_at'), default_date) or default_date
            status = _parse_status(rec.get('status'), default_status, structured=ext in ('.csv', '.xlsx', '.json'))
            publish_cell = rec.get('published')
            # A spreadsheet cannot turn on publication when the operator selected drafts.
            published = default_published and (not _clean_text(publish_cell) or _parse_bool(str(publish_cell)))
            valid_from = _parse_structured_date(rec.get('valid_from'), None)
            valid_until = _parse_structured_date(rec.get('valid_until'), None)
            verified_by = _clean_text(rec.get('verified_by') or default_verified_by or '')[:100] or None
            aliases = _parse_list(rec.get('aliases'), max_items=30, pattern=r'[;\n]+')
            keywords = _parse_list(rec.get('keywords'), max_items=40)

            payload = {
                'title': title,
                'question': question,
                'aliases': aliases,
                'keywords': keywords,
                'answer': answer,
                'category': category,
                'source_url': source_url,
                'source_title': source_title,
                'checked_at': checked_at,
                'status': status,
                'published': published,
                'valid_from': valid_from,
                'valid_until': valid_until,
                'verified_by': verified_by,
            }
            errors: list[str] = []
            try:
                validated = KnowledgeInput.model_validate(payload)
                payload = validated.model_dump(mode='json')
            except ValidationError as exc:
                errors = _format_validation_errors(exc)

            if status not in ('reviewed_public', 'needs_confirmation', 'verified'):
                errors = [error for error in errors if not error.startswith('status:')]
                errors.append(f'status: Trạng thái “{status[:32]}” không hợp lệ (chọn Cần xác nhận, Đã duyệt nguồn công khai hoặc Đã xác minh).')
            if any(error.startswith('checked_at:') for error in errors):
                errors = [error for error in errors if not error.startswith('checked_at:')]
                errors.append(f'checked_at: Ngày đối chiếu “{str(checked_at)[:32]}” không hợp lệ hoặc ở tương lai.')
            if any(error.startswith('valid_from:') for error in errors):
                errors = [error for error in errors if not error.startswith('valid_from:')]
                errors.append(f'valid_from: Ngày hiệu lực từ “{str(valid_from)[:32]}” không hợp lệ.')
            if any(error.startswith('valid_until:') for error in errors):
                errors = [error for error in errors if not error.startswith('valid_until:')]
                errors.append(f'valid_until: Ngày hiệu lực đến “{str(valid_until)[:32]}” không hợp lệ.')

            key = knowledge_key(payload['question'], payload['source_url'])
            duplicate = not errors and (key in existing_k or key in seen_k)
            if not errors:
                seen_k.add(key)
            preview_items.append({
                'index': idx,
                'source_file': safe_name,
                'origin': origin,
                'valid': not errors,
                'errors': errors,
                'duplicate': duplicate,
                'already_saved': not errors and key in existing_k,
                'ai_instruction': ai_instruction(payload),
                'data': payload,
            })
        else:
            for field, limit, label in [('title', 500, 'Nhan đề'), ('author', 300, 'Tác giả'),
                                        ('subjects', 1000, 'Chủ đề'), ('description', 8000, 'Mô tả')]:
                if ext in ('.csv', '.xlsx', '.json') and len(_clean_text(rec.get(field))) > limit:
                    raise DocumentImportError(f'{safe_name} · {origin}: {label} vượt {limit} ký tự. '
                                              'Hãy rút gọn trong tệp để tránh mất dữ liệu.')
            title = _clean_text(rec.get('title') or '')[:500]
            author = _clean_text(rec.get('author') or '')[:300]
            year = _parse_year(rec.get('year'))
            kind = _parse_kind(rec.get('kind'), default_kind, structured=ext in ('.csv', '.xlsx', '.json'))
            subjects = _clean_text(rec.get('subjects') or '')[:1000]
            description = _clean_text(rec.get('description') or '')[:8000]
            raw_url = str(rec.get('source_url') or '').strip()
            if raw_url:
                source_url = raw_url
            elif default_source_url:
                if len(raw_items) == 1:
                    source_url = default_source_url
                else:
                    digest = hashlib.sha256(f'{safe_name}:{idx}:{title}'.encode()).hexdigest()[:8]
                    source_url = _append_url_fragment(default_source_url, f'{_slugify(stem, 20)}-{idx}-{digest}', replace=True)
            else:
                source_url = ''
            checked_at = _parse_structured_date(rec.get('checked_at'), default_date) or default_date
            publish_cell = rec.get('published')
            # A spreadsheet cannot turn on publication when the operator selected drafts.
            published = default_published and (not _clean_text(publish_cell) or _parse_bool(str(publish_cell)))

            payload = {
                'title': title,
                'author': author,
                'year': year,
                'kind': kind,
                'subjects': subjects,
                'description': description,
                'source_url': source_url,
                'checked_at': checked_at,
                'published': published,
            }
            errors = []
            try:
                validated = BookInput.model_validate(payload)
                payload = validated.model_dump(mode='json')
            except ValidationError as exc:
                errors = _format_validation_errors(exc)

            if year and not re.fullmatch('[0-9]{4}', year):
                errors = [error for error in errors if not error.startswith('year:')]
                errors.append('year: Năm xuất bản phải gồm 4 chữ số hoặc để trống.')
            if kind not in ('digital', 'books'):
                errors = [error for error in errors if not error.startswith('kind:')]
                errors.append('kind: Chọn sách in hoặc tài liệu số.')
            if any(error.startswith('checked_at:') for error in errors):
                errors = [error for error in errors if not error.startswith('checked_at:')]
                errors.append(f'checked_at: Ngày đối chiếu “{checked_at[:32]}” không hợp lệ hoặc ở tương lai.')

            if payload['source_url'] and payload['source_url'] in seen_book_urls:
                errors.append('source_url: URL biểu ghi bị trùng lặp trong cùng lô nhập.')
            elif payload['source_url']:
                seen_book_urls.add(payload['source_url'])

            duplicate = payload['source_url'] in existing_b if payload['source_url'] else False
            preview_items.append({
                'index': idx,
                'source_file': safe_name,
                'origin': origin,
                'valid': not errors,
                'errors': errors,
                'duplicate': duplicate,
                'data': payload,
            })

    valid_count = sum(1 for item in preview_items if item['valid'])
    duplicate_count = sum(1 for item in preview_items if item['duplicate'])
    return {
        'target': target,
        'files': file_summaries,
        'items': preview_items,
        'warnings': overall_warnings,
        'truncated': truncated,
        'summary': {
            'total': len(preview_items),
            'valid': valid_count,
            'invalid': len(preview_items) - valid_count,
            'duplicates': duplicate_count,
        },
    }


def _style_header_row(ws, headers: list[str], widths: list[int]) -> None:
    fill = PatternFill(start_color='006A71', end_color='006A71', fill_type='solid')
    font = Font(bold=True, color='FFFFFF')
    ws.append(headers)
    for col_idx, width in enumerate(widths, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width
    ws.freeze_panes = 'A2'


def _save_workbook_bytes(wb: openpyxl.Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_knowledge_template_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'KhoTriThuc'
    headers = [
        'Tiêu đề', 'Câu hỏi', 'Câu hỏi tương đương', 'Từ khóa', 'Nội dung trả lời',
        'Danh mục', 'Tên nguồn', 'URL nguồn', 'Ngày đối chiếu', 'Trạng thái',
        'Xuất bản', 'Hiệu lực từ', 'Hiệu lực đến', 'Người xác minh',
    ]
    widths = [28, 36, 32, 24, 52, 16, 26, 38, 16, 20, 12, 14, 14, 22]
    _style_header_row(ws, headers, widths)
    stamp = today().isoformat()
    ws.append([
        'Hướng dẫn làm thẻ thư viện',
        'Làm sao để đăng ký thẻ thư viện UTH?',
        'Cấp thẻ bạn đọc mới; Mở tài khoản thư viện',
        'thẻ thư viện, đăng ký thẻ, bạn đọc',
        'Sinh viên UTH sử dụng thẻ sinh viên tích hợp để vào phòng đọc và mượn tài liệu tại Trung tâm Thông tin - Thư viện.',
        'support',
        'Trung tâm Thông tin - Thư viện UTH',
        'https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/',
        stamp,
        'needs_confirmation',
        'Không',
        '',
        '',
        '',
    ])
    ws.append([
        'Quy định đặt phòng học nhóm',
        'Sinh viên có thể đặt phòng học nhóm ở đâu?',
        'Đăng ký phòng tự học; Mượn phòng thảo luận',
        'phòng học nhóm, đặt phòng, không gian học tập',
        'Liên hệ quầy phục vụ bạn đọc tại cơ sở tương ứng hoặc xem thông báo mới nhất trên cổng thông tin LIC.',
        'resources',
        'Thông báo dịch vụ LIC',
        'https://lic.ut.edu.vn/',
        stamp,
        'reviewed_public',
        'Không',
        '',
        '',
        '',
    ])
    for row in ws.iter_rows(min_row=2, max_row=3):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)

    guide = wb.create_sheet('Hướng dẫn')
    _style_header_row(guide, ['Cột', 'Bắt buộc', 'Ghi chú định dạng'], [24, 14, 64])
    guide_rows = [
        ('Tiêu đề', 'Có', 'Tối đa 200 ký tự. Nếu để trống sẽ tự lấy từ Câu hỏi.'),
        ('Câu hỏi', 'Có', 'Câu hỏi chính bạn đọc thường hỏi (tối đa 500 ký tự).'),
        ('Câu hỏi tương đương', 'Không', 'Các cách hỏi khác, phân tách bằng dấu chấm phẩy (;) hoặc xuống dòng.'),
        ('Từ khóa', 'Không', 'Các từ khóa tìm kiếm, phân tách bằng dấu phẩy (,) hoặc chấm phẩy (;).'),
        ('Nội dung trả lời', 'Có', 'Nội dung chính xác từ nguồn thư viện (tối đa 12.000 ký tự).'),
        ('Danh mục', 'Không', 'Ví dụ: opac, hours, fees, policy, renewal, resources, support, general.'),
        ('Tên nguồn', 'Có*', 'Tên tài liệu/trang web đối chiếu. Có thể điền mặc định trong hộp thoại tải tệp.'),
        ('URL nguồn', 'Có*', 'Bắt buộc đường dẫn https://... hợp lệ. Có thể điền mặc định trong hộp thoại tải tệp.'),
        ('Ngày đối chiếu', 'Có*', 'Định dạng YYYY-MM-DD hoặc DD/MM/YYYY, không lớn hơn ngày hiện tại.'),
        ('Trạng thái', 'Không', 'needs_confirmation (Cần xác nhận), reviewed_public (Đã duyệt), hoặc verified (Đã xác minh).'),
        ('Xuất bản', 'Không', 'Có / Không (mặc định: Không — lưu dưới dạng bản nháp để rà soát).'),
        ('Hiệu lực từ / đến', 'Tùy chọn', 'Bắt buộc khi Trạng thái = verified và Danh mục thuộc hours / fees / policy.'),
        ('Người xác minh', 'Tùy chọn', 'Bắt buộc khi Trạng thái = verified.'),
    ]
    for g_row in guide_rows:
        guide.append(list(g_row))
    for row in guide.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    return _save_workbook_bytes(wb)


def build_books_template_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'DanhMucTaiLieu'
    headers = [
        'Nhan đề', 'Tác giả', 'Năm xuất bản', 'Loại tài liệu',
        'Chủ đề', 'Mô tả', 'URL nguồn', 'Ngày đối chiếu', 'Xuất bản',
    ]
    widths = [38, 26, 14, 18, 28, 48, 42, 16, 12]
    _style_header_row(ws, headers, widths)
    stamp = today().isoformat()
    ws.append([
        'Giáo trình Nhập môn Trí tuệ Nhân tạo',
        'Nguyễn Văn A',
        '2025',
        'Sách in',
        'Trí tuệ nhân tạo; Học máy; Công nghệ thông tin',
        'Giới thiệu các thuật toán tìm kiếm, biểu diễn tri thức và học máy cơ bản dành cho sinh viên đại học.',
        'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=999001',
        stamp,
        'Không',
    ])
    ws.append([
        'Nghiên cứu tối ưu hóa chuỗi cung ứng cảng biển',
        'Trần Thị B',
        '2025',
        'Tài liệu số',
        'Logistics; Cảng biển; Luận văn',
        'Luận văn thạc sĩ lưu trữ toàn văn trên hệ thống Thư viện số DSpace UTH.',
        'https://thuvienso.ut.edu.vn/items/sample-uuid-0001',
        stamp,
        'Không',
    ])
    for row in ws.iter_rows(min_row=2, max_row=3):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)

    guide = wb.create_sheet('Hướng dẫn')
    _style_header_row(guide, ['Cột', 'Bắt buộc', 'Ghi chú định dạng'], [24, 14, 64])
    guide_rows = [
        ('Nhan đề', 'Có', 'Tên tài liệu/sách (tối đa 500 ký tự).'),
        ('Tác giả', 'Không', 'Tên tác giả hoặc chủ biên (tối đa 300 ký tự).'),
        ('Năm xuất bản', 'Không', '4 chữ số (ví dụ: 2025), để trống nếu chưa rõ.'),
        ('Loại tài liệu', 'Không', 'Nhập "Sách in" / "Sách truyền thống" (books) hoặc "Tài liệu số" / "Tài liệu số (Toàn văn)" (digital). Hỗ trợ cả nhãn OPAC (Luận án, luận văn; Báo tạp chí; CD-ROM). Mặc định: Sách in.'),
        ('Chủ đề', 'Không', 'Các chủ đề/từ khóa phân tách bằng dấu chấm phẩy (;).'),
        ('Mô tả', 'Không', 'Tóm tắt hoặc mô tả từ nguồn đối chiếu (tối đa 8.000 ký tự).'),
        ('URL nguồn', 'Có*', 'URL https://... duy nhất cho từng biểu ghi (OPAC/DSpace). Nếu bỏ trống, hệ thống tự gắn định danh từ URL mặc định.'),
        ('Ngày đối chiếu', 'Có*', 'Định dạng YYYY-MM-DD hoặc DD/MM/YYYY, không ở tương lai.'),
        ('Xuất bản', 'Không', 'Có / Không (mặc định: Không — bản nháp chờ duyệt).'),
    ]
    for g_row in guide_rows:
        guide.append(list(g_row))
    for row in guide.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    return _save_workbook_bytes(wb)


def _safe_excel_cell(value: Any) -> Any:
    if isinstance(value, str) and value:
        stripped = value.lstrip(' \t\r\n')
        if value[0] in ('=', '+', '-', '@', '\t', '\r', '\n') or (stripped and stripped[0] in ('=', '+', '-', '@')):
            return "'" + value
    return value


def export_knowledge_xlsx(rows: list[dict[str, Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'KhoTriThuc'
    headers = [
        'ID', 'Tiêu đề', 'Câu hỏi', 'Câu hỏi tương đương', 'Từ khóa', 'Nội dung trả lời',
        'Danh mục', 'Tên nguồn', 'URL nguồn', 'Ngày đối chiếu', 'Trạng thái',
        'Xuất bản', 'Hiệu lực từ', 'Hiệu lực đến', 'Người xác minh',
    ]
    widths = [8, 28, 36, 30, 24, 52, 16, 26, 38, 16, 20, 12, 14, 14, 22]
    _style_header_row(ws, headers, widths)
    for row in rows:
        aliases = '; '.join(row.get('aliases') or []) if isinstance(row.get('aliases'), list) else str(row.get('aliases') or '')
        keywords = ', '.join(row.get('keywords') or []) if isinstance(row.get('keywords'), list) else str(row.get('keywords') or '')
        ws.append([
            row.get('id'),
            _safe_excel_cell(row.get('title', '')),
            _safe_excel_cell(row.get('question', '')),
            _safe_excel_cell(aliases),
            _safe_excel_cell(keywords),
            _safe_excel_cell(row.get('answer', '')),
            _safe_excel_cell(row.get('category', '')),
            _safe_excel_cell(row.get('source_title', '')),
            _safe_excel_cell(row.get('source_url', '')),
            row.get('checked_at', ''),
            row.get('status', ''),
            'Có' if row.get('published') else 'Không',
            row.get('valid_from') or '',
            row.get('valid_until') or '',
            _safe_excel_cell(row.get('verified_by') or ''),
        ])
    for excel_row in ws.iter_rows(min_row=2):
        for cell in excel_row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    return _save_workbook_bytes(wb)


def export_books_xlsx(rows: list[dict[str, Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'DanhMucTaiLieu'
    headers = [
        'ID', 'Nhan đề', 'Tác giả', 'Năm', 'Loại', 'Chủ đề',
        'Mô tả', 'URL nguồn', 'Ngày đối chiếu', 'Xuất bản', 'Số bản kho',
    ]
    widths = [8, 40, 26, 8, 14, 28, 44, 38, 14, 12, 12]
    _style_header_row(ws, headers, widths)
    for row in rows:
        ws.append([
            row.get('id'),
            _safe_excel_cell(row.get('title', '')),
            _safe_excel_cell(row.get('author', '')),
            _safe_excel_cell(row.get('year', '')),
            'Tài liệu số' if row.get('kind') == 'digital' else 'Sách in',
            _safe_excel_cell(row.get('subjects', '')),
            _safe_excel_cell(row.get('description', '')),
            _safe_excel_cell(row.get('source_url') or row.get('url') or ''),
            row.get('checked_at', ''),
            'Có' if row.get('published') else 'Không',
            row.get('stock_total_copies', ''),
        ])
    for excel_row in ws.iter_rows(min_row=2):
        for cell in excel_row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    return _save_workbook_bytes(wb)
