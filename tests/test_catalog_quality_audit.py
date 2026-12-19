"""Comprehensive tests for scripts/audit_catalog_quality.py.

Follows TDD & quality-engineering practices:
- Synthetic tmp_path fixtures across catalog.json, OPAC JSONL, OPAC MARC, DSpace, and SQLite.
- Covers every check category aligned with Security > Accuracy > Speed priorities.
- Verifies zero false positives on valid Vietnamese UTF-8 (NFC and NFD).
- Proves strict read-only immutability (SHA-256 unchanged) and zero network/socket calls.
- Includes read-only smoke tests on tracked repository sample data under data/.
"""

from __future__ import annotations

import ast
import hashlib
import json
import socket
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest
from app.database.connection import Store
from app.services.catalog import BookInput, save_book

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "audit_catalog_quality.py"
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_catalog_quality as audit


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _clean_catalog_record(**overrides):
    base = {
        "id": "1967",
        "title": "10 năm Olympic cơ học toàn quốc 1989 - 1998",
        "author": "GS. TS. Đào Huy Bích (Chủ biên)",
        "year": "1998",
        "kind": "books",
        "subjects": "Cơ học; kỹ thuật tàu thủy; Olympic cơ học",
        "description": "Giới thiệu các kỳ thi Olympic cơ học từ 1989 - 1998.",
        "source_url": "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967",
        "checked_at": "2026-10-28",
        "published": True,
    }
    base.update(overrides)
    return base


def _clean_opac_listing(identifier: str = "5712", **overrides):
    base = {
        "id": identifier,
        "title": "Giáo trình Lập trình Python cơ bản",
        "fields": {
            "Tác giả": ["Nguyễn Văn An"],
            "Thông tin xuất bản": ["Hà Nội: NXB Giáo dục, 2022"],
            "Từ khóa": ["Tin học; Python"],
            "Dạng tài liệu": ["Sách truyền thống"],
            "Chỉ số Phân loại thập phân Dewey": ["005.133"],
            "Ký hiệu": ["KS123"],
        },
        "source_url": f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={identifier}",
        "fetched_at": "2026-11-01T18:00:00+00:00",
        "categories": ["1"],
    }
    base.update(overrides)
    return base


def _clean_dspace_snapshot(
    identifier: str = "0009688f-12f3-4902-9b95-7a31e878ee77",
    *,
    metadata_overrides: dict | None = None,
    wrapper_overrides: dict | None = None,
    record_overrides: dict | None = None,
):
    metadata = {
        "dc.contributor.author": [
            {"value": "Trần Minh Quân"},
            {"value": "GVHD: TS. Lê Thị Hoa"},
        ],
        "dc.date.issued": [{"value": "2024-05-10"}],
        "dc.subject": [{"value": "Công nghệ thông tin"}],
        "creativework.keywords": [{"value": "Hệ thống thư viện"}],
        "dc.type": [{"value": "Khóa luận tốt nghiệp"}],
        "dc.description.abstract": [
            {"value": "Nghiên cứu xây dựng hệ thống hỗ trợ tra cứu học liệu số."}
        ],
    }
    if metadata_overrides:
        metadata.update(metadata_overrides)
    record = {
        "uuid": identifier,
        "name": "Nghiên cứu hệ thống tra cứu học liệu số UTH",
        "type": "item",
        "inArchive": True,
        "withdrawn": False,
        "discoverable": True,
        "metadata": metadata,
    }
    if record_overrides:
        record.update(record_overrides)
    snapshot = {
        "source_url": f"https://thuvienso.ut.edu.vn/items/{identifier}",
        "fetched_at": "2026-10-31T10:00:00+00:00",
        "sha256": hashlib.sha256(
            json.dumps(
                record, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest(),
        "record": record,
    }
    if wrapper_overrides:
        snapshot.update(wrapper_overrides)
    return snapshot


def _clean_opac_marc_snapshot(
    identifier: str = "8801", *, marc=None, **wrapper_overrides
):
    marc_rows = marc or [
        {"tag": "020", "value": "__\t$a978-604-0-12345-6"},
        {"tag": "082", "value": "__\t$a624.2"},
        {"tag": "100", "value": "1_\t$aPhạm Quang Hải"},
        {"tag": "245", "value": "10\t$aKỹ thuật cầu đường bộ /$cPhạm Quang Hải"},
        {"tag": "260", "value": "__\t$aTP.HCM :$bNXB Xây dựng,$c2021"},
        {"tag": "300", "value": "__\t$a320 tr. ;$c24 cm"},
        {
            "tag": "520",
            "value": "__\t$aTrình bày nguyên lý thiết kế cầu đường hiện đại.",
        },
        {"tag": "650", "value": "__\t$aCầu đường$xThiết kế"},
        {
            "tag": "856",
            "value": "42\t$uhttps://opacthuvien.ut.edu.vn/covers/8801.jpg$3Ảnh bìa",
        },
    ]
    record = {"id": identifier, "marc": marc_rows}
    snapshot = {
        "source_url": f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={identifier}",
        "fetched_at": "2026-10-29T02:00:00+00:00",
        "categories": ["1"],
        "sha256": hashlib.sha256(
            json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "record": record,
    }
    snapshot.update(wrapper_overrides)
    return snapshot


# ---------------------------------------------------------------------------
# 1. Clean Records & Zero False Positives (Vietnamese NFC + NFD, All Schemas)
# ---------------------------------------------------------------------------


def test_clean_vietnamese_nfc_and_nfd_produce_zero_findings(tmp_path):
    nfc_title = "Quản trị chuỗi cung ứng cảng biển – Thực tiễn “XÃ” & KH&CN"
    nfd_title = unicodedata.normalize(
        "NFD", "Kỹ thuật điều khiển tự động tàu thủy hiện đại"
    )
    records = [
        _clean_catalog_record(
            id="1",
            title=nfc_title,
            author="PGS. TS. Nguyễn Thị Ánh Tuyết",
            year="2025",
            kind="books",
            subjects="Logistics; Cảng biển; Tiếng Việt đủ dấu: ă â đ ê ô ơ ư Ă Â Đ Ê Ô Ơ Ư",
            description="Sách tham khảo dành cho sinh viên ngành vận tải biển.\nCó mục lục và phụ lục.\tBản chuẩn.",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=101",
        ),
        _clean_catalog_record(
            id="2",
            title=nfd_title,
            author=unicodedata.normalize("NFD", "TS. Hoàng Đình Dũng"),
            year="2026",
            kind="digital",
            subjects=unicodedata.normalize("NFD", "Tự động hóa; Điều khiển tàu thủy"),
            description=unicodedata.normalize(
                "NFD", "Tài liệu điện tử đọc trực tuyến trên kho số UTH."
            ),
            source_url="https://thuvienso.ut.edu.vn/items/11111111-2222-3333-4444-555555555555",
        ),
        _clean_catalog_record(
            id="3",
            title="Lập trình C++ cho kỹ sư giao thông",
            author="Lê Minh Tâm",
            year=2024,
            kind="books",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=103",
        ),
        _clean_catalog_record(
            id="4",
            title="Lập trình C# cho kỹ sư giao thông",
            author="Lê Minh Tâm",
            year="1450",
            kind="books",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=104",
        ),
    ]
    path = tmp_path / "clean_catalog.json"
    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)

    assert report["summary"]["total_records"] == 4
    assert report["summary"]["clean_records"] == 4
    assert report["summary"]["affected_records"] == 0
    assert report["summary"]["total_findings"] == 0
    assert report["summary"]["pass_rate_pct"] == 100.0
    assert report["findings"] == []


@pytest.mark.parametrize(
    "clean_title",
    [
        "Tạp chí «Đánh giá» hàng hải",
        "Quy hoạch giao thông XÃ–PHƯỜNG đô thị",
        "Nghiên cứu “XÃ” hội học hiện đại",
    ],
)
def test_clean_vietnamese_guillemets_and_uppercase_endash_no_false_positive(
    tmp_path, clean_title
):
    path = tmp_path / "clean_punct.json"
    path.write_text(
        json.dumps([_clean_catalog_record(title=clean_title)], ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    assert report["summary"]["total_findings"] == 0
    assert report["findings"] == []


@pytest.mark.parametrize("wrapper_key", ["books", "records", "items", "catalog"])
def test_wrapped_json_containers_supported(tmp_path, wrapper_key):
    path = tmp_path / f"wrapped_{wrapper_key}.json"
    path.write_text(
        json.dumps({wrapper_key: [_clean_catalog_record()]}, ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    assert report["summary"]["total_records"] == 1
    assert report["summary"]["total_findings"] == 0


def test_clean_opac_jsonl_marc_dspace_and_sqlite_fixtures(tmp_path):
    # OPAC JSONL with both physical (category 1) and digital (category 32 + Dewey) listings.
    opac_path = tmp_path / "catalog-listings.jsonl"
    opac_rows = [
        _clean_opac_listing("5712"),
        _clean_opac_listing(
            "5713",
            title="Tài liệu học tập Khoa học dữ liệu",
            fields={
                "Tác giả": ["Trần Thu Hà"],
                "Thông tin xuất bản": ["TP.HCM, 2023"],
                "Từ khóa": ["Khoa học dữ liệu"],
                "Dạng tài liệu": ["Tài liệu số"],
                "Chỉ số Phân loại thập phân Dewey": ["006.312"],
            },
            categories=["32"],
        ),
    ]
    opac_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in opac_rows) + "\n",
        encoding="utf-8",
    )

    # OPAC MARC snapshot JSON.
    marc_path = tmp_path / "8801.json"
    marc_path.write_text(
        json.dumps(_clean_opac_marc_snapshot("8801"), ensure_ascii=False),
        encoding="utf-8",
    )

    # DSpace snapshot JSON.
    dspace_path = tmp_path / "0009688f-12f3-4902-9b95-7a31e878ee77.json"
    dspace_path.write_text(
        json.dumps(_clean_dspace_snapshot(), ensure_ascii=False), encoding="utf-8"
    )

    # SQLite fixture using real Store schema (books + book_marc + books_discovery).
    db_path = tmp_path / "catalog.sqlite3"
    store = Store(db_path)
    with store.connect() as db:
        saved = save_book(
            db,
            BookInput(
                title="Cơ sở thiết kế đường ô tô",
                author="Võ Văn Hùng",
                year="2020",
                kind="books",
                subjects="Đường ô tô; Hạ tầng giao thông",
                description="Giáo trình thiết kế hình học đường bộ.",
                source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9001",
                checked_at="2026-10-28",
                published=True,
            ),
        )
        db.execute(
            "INSERT INTO book_marc(book_id, source_url, checked_at, snapshot_sha256, subjects, summary, audience) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                saved["id"],
                saved["source_url"],
                "2026-10-29",
                "a" * 64,
                "Giao thông — Đường bộ",
                "Tài liệu thiết kế tuyến đường ô tô.",
                "Sinh viên kỹ thuật xây dựng công trình giao thông.",
            ),
        )
    db_sha_before = _sha256(db_path)

    report = audit.audit_inputs(
        [opac_path, marc_path, dspace_path, db_path], current_year=2026
    )

    assert _sha256(db_path) == db_sha_before
    assert report["summary"]["total_records"] == 5
    assert report["summary"]["total_findings"] == 0
    assert report["summary"]["schemas_detected"] == {
        "dspace_snapshot": 1,
        "opac_listing": 2,
        "opac_marc": 1,
        "sqlite_catalog": 1,
    }


# ---------------------------------------------------------------------------
# 2. Duplicate Detection (ISBN-10/13, Vietnamese Title+Author, source_url)
# ---------------------------------------------------------------------------


def test_duplicate_isbn_normalization_and_isbn10_to_isbn13_matching(tmp_path):
    records = [
        _clean_catalog_record(
            id="b1",
            title="Cấu trúc dữ liệu và giải thuật",
            author="Nguyễn Văn A",
            isbn="ISBN 978-604-0-12345-6 (bìa mềm)",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1",
        ),
        _clean_catalog_record(
            id="b2",
            title="Cấu trúc dữ liệu (Ấn bản 2)",
            author="Trần Thị B",
            isbn="ISBN-13: 978 604 0 12345 6",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=2",
        ),
        _clean_catalog_record(
            id="b3",
            title="Introduction to Algorithms",
            author="Thomas Cormen",
            isbn="0-306-40615-2",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=3",
        ),
        _clean_catalog_record(
            id="b4",
            title="Introduction to Algorithms (13-digit edition)",
            author="T. H. Cormen",
            isbn="978-0-306-40615-7",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=4",
        ),
        _clean_catalog_record(
            id="b5",
            title="Kỹ thuật phần mềm A",
            author="Lê C",
            isbn="1-234-56789-X",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5",
        ),
        _clean_catalog_record(
            id="b6",
            title="Kỹ thuật phần mềm B",
            author="Phạm D",
            isbn="ISBN-10: 123456789x",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=6",
        ),
    ]
    path = tmp_path / "dup_isbn.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    isbn_findings = [f for f in report["findings"] if f["rule"] == "duplicate_isbn"]

    assert len(isbn_findings) == 3
    assert {f["record_id"] for f in isbn_findings} == {"b2", "b4", "b6"}
    assert report["summary"]["speed_metrics"]["duplicate_bloat_records"] == 3


def test_duplicate_vietnamese_title_author_and_duplicate_source_url(tmp_path):
    nfd_title = unicodedata.normalize("NFD", "giáo   trình cơ học lý thuyết!")
    records = [
        _clean_catalog_record(
            id="t1",
            title="Giáo trình Cơ học lý thuyết",
            author="GS. TS. Đào Huy Bích",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=501",
        ),
        _clean_catalog_record(
            id="t2",
            title=nfd_title,
            author="GS.TS. Dao Huy Bich",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=502",
        ),
        _clean_catalog_record(
            id="t3",
            title="Tài liệu khác nhưng trùng URL",
            author="Tác giả khác",
            source_url="HTTPS://OPACTHUVIEN.UT.EDU.VN:443/opac/ODetail.aspx?intItemId=501",
        ),
    ]
    path = tmp_path / "dup_ta_url.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    rules = {(f["record_id"], f["rule"]) for f in report["findings"]}

    assert ("t2", "duplicate_title_author") in rules
    assert ("t3", "duplicate_source_url") in rules


def test_cross_schema_marc_and_dspace_isbn_duplicates_and_blank_author_no_false_dup(
    tmp_path,
):
    marc_path = tmp_path / "marc.json"
    marc_snap = _clean_opac_marc_snapshot("8801")
    marc_snap["record"]["marc"][0]["value"] = "__\t$a978-604-0-12345-6 :$c50.000đ"
    marc_path.write_text(
        json.dumps(marc_snap, ensure_ascii=False),
        encoding="utf-8",
    )
    assert audit.normalize_isbn("978-604-0-12345-6 :") == "9786040123456"

    dspace_path = tmp_path / "dspace.json"
    dspace_path.write_text(
        json.dumps(
            _clean_dspace_snapshot(
                metadata_overrides={
                    "dc.identifier.isbn": [{"value": "ISBN-13: 9786040123456"}],
                }
            ),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    blank_authors = tmp_path / "blank_authors.json"
    blank_authors.write_text(
        json.dumps(
            [
                _clean_catalog_record(
                    id="ba1",
                    title="Tài liệu kỹ thuật chung",
                    author="",
                    source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=601",
                ),
                _clean_catalog_record(
                    id="ba2",
                    title="Tài liệu kỹ thuật chung",
                    author="",
                    source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=602",
                ),
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = audit.audit_inputs(
        [marc_path, dspace_path, blank_authors], current_year=2026
    )
    rules = [f["rule"] for f in report["findings"]]
    assert "duplicate_isbn" in rules
    assert "duplicate_title_author" not in rules


# ---------------------------------------------------------------------------
# 3. Missing Critical Fields & Year Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "missing_field,expected_rule",
    [
        ("title", "missing_title"),
        ("author", "missing_author"),
        ("year", "missing_year"),
        ("source_url", "missing_source_url"),
        ("kind", "missing_kind"),
    ],
)
def test_missing_each_critical_field(tmp_path, missing_field, expected_rule):
    record = _clean_catalog_record(**{missing_field: ""})
    path = tmp_path / f"missing_{missing_field}.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    rules = [f["rule"] for f in report["findings"]]
    assert expected_rule in rules


@pytest.mark.parametrize(
    "bad_year,expected_subrule",
    [
        ("202a", "non_numeric_or_malformed"),
        ("2020-2021", "non_numeric_or_malformed"),
        ("N/A", "non_numeric_or_malformed"),
        ("٢٠٢٠", "non_numeric_or_malformed"),
        (True, "non_numeric_or_malformed"),
        ("1449", "implausible_range"),
        ("2099", "implausible_range"),
    ],
)
def test_invalid_and_implausible_years(tmp_path, bad_year, expected_subrule):
    path = tmp_path / "bad_year.json"
    path.write_text(
        json.dumps([_clean_catalog_record(year=bad_year)], ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    year_findings = [f for f in report["findings"] if f["rule"] == "invalid_year"]
    assert len(year_findings) == 1
    assert year_findings[0]["subrule"] == expected_subrule


def test_dspace_advisor_only_author_triggers_missing_author(tmp_path):
    snap = _clean_dspace_snapshot(
        metadata_overrides={
            "dc.contributor.author": [{"value": "GVHD: PGS. TS. Nguyễn Văn X"}],
        }
    )
    path = tmp_path / "dspace_advisor_only.json"
    path.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    assert any(f["rule"] == "missing_author" for f in report["findings"])


# ---------------------------------------------------------------------------
# 4. Static URL Format & Security Validation (Zero Network Calls)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url,expected_rule,expected_priority",
    [
        ("javascript:alert(1)", "unsafe_url", "security"),
        ("data:text/html,<script>alert(1)</script>", "unsafe_url", "security"),
        ("file:///etc/passwd", "unsafe_url", "security"),
        ("ftp://opacthuvien.ut.edu.vn/file.pdf", "unsafe_url", "security"),
        ("https://user:pass@opacthuvien.ut.edu.vn/opac/1", "unsafe_url", "security"),
        ("http://localhost:8000/opac/1", "unsafe_url", "security"),
        ("http://127.0.0.1/opac/1", "unsafe_url", "security"),
        ("http://169.254.169.254/latest/meta-data/", "unsafe_url", "security"),
        ("http://192.168.1.50/opac/1", "unsafe_url", "security"),
        ("https://opacthuvien.ut.edu.vn/book\x07", "unsafe_url", "security"),
        ("/opac/ODetail.aspx?intItemId=1", "malformed_url", "accuracy"),
        (
            "opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1",
            "malformed_url",
            "accuracy",
        ),
        ("https:///missing-host", "malformed_url", "accuracy"),
        ("https://opacthuvien.ut.edu.vn/book with spaces", "malformed_url", "accuracy"),
        ("N/A", "malformed_url", "accuracy"),
        ("https://placeholder", "malformed_url", "accuracy"),
        ("https://intranet/book", "malformed_url", "accuracy"),
        ("https://bad..ut.edu.vn/book", "malformed_url", "accuracy"),
        ("https://opacthuvien.ut.edu.vn:99999/book", "malformed_url", "accuracy"),
        ("https://opacthuvien.ut.edu.vn:abc/book", "malformed_url", "accuracy"),
        ("https://opacthuvien.ut.edu.vn:/book", "malformed_url", "accuracy"),
        ("https://[2001:4860:4860::8888]:/book", "malformed_url", "accuracy"),
        ("https://999.999.999.999/book", "malformed_url", "accuracy"),
        ("https://1.2.3.456/book", "malformed_url", "accuracy"),
        ("https://08.08.08.08/book", "malformed_url", "accuracy"),
    ],
)
def test_static_url_security_and_format_validation(
    tmp_path, bad_url, expected_rule, expected_priority
):
    path = tmp_path / "bad_url.json"
    path.write_text(
        json.dumps([_clean_catalog_record(source_url=bad_url)], ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    url_findings = [f for f in report["findings"] if f["category"] == "urls"]
    assert len(url_findings) == 1
    assert url_findings[0]["rule"] == expected_rule
    assert url_findings[0]["priority"] == expected_priority


@pytest.mark.parametrize(
    "dangerous_url,expected_subrule",
    [
        # Credentials in URL
        ("https://user:pass@opac.ut.edu.vn/book/1", "embedded_credentials"),
        ("https://user@opac.ut.edu.vn/book/1", "embedded_credentials"),
        ("https://@opac.ut.edu.vn/book/1", "embedded_credentials"),
        # Dangerous schemes & obfuscations
        ("javascript:alert(1)", "unsafe_scheme"),
        ("JaVaScRiPt:alert(1)", "unsafe_scheme"),
        (" javascript:alert(1)", "unsafe_scheme"),
        ("java\tscript:alert(1)", "unsafe_scheme"),
        ("java\nscript:alert(1)", "unsafe_scheme"),
        ("\u00a0javascript:alert(1)", "unsafe_scheme"),
        ("java\u200bscript:alert(1)", "unsafe_scheme"),
        ("data:text/html,<script>alert(1)</script>", "unsafe_scheme"),
        ("data:text/html;base64,PHNjcmlwdD4=", "unsafe_scheme"),
        ("vbscript:msgbox(1)", "unsafe_scheme"),
        (" vbscript:msgbox(1)", "unsafe_scheme"),
        ("file:///etc/passwd", "unsafe_scheme"),
        ("ftp://opacthuvien.ut.edu.vn/file.pdf", "unsafe_scheme"),
        # Protocol-relative URLs
        ("//evil.example/book/1", "protocol_relative"),
        ("//opac.ut.edu.vn/book/1", "protocol_relative"),
        # HTTP downgrade
        ("http://opac.ut.edu.vn/book/1", "insecure_http"),
        ("http://dspace.ut.edu.vn/handle/123/456", "insecure_http"),
        # Punycode IDN hostnames
        ("https://xn--opac-ut-99a.edu.vn/book/1", "punycode_host"),
        ("https://xn--80ak6aa92e.com/book/1", "punycode_host"),
        ("https://XN--80AK6AA92E.COM/book/1", "punycode_host"),
        # Mixed-script / non-ASCII homograph lookalike hostnames
        ("https://op\u0430c.ut.edu.vn/book/1", "homograph_host"),
        ("https://dspac\u0435.ut.edu.vn/handle/1/2", "homograph_host"),
        # Lookalike / subdomain-spoofed library domains impersonating UTH/LIC
        ("https://opac.ut.edu.vn.evil.com/book/1", "spoofed_library_domain"),
        ("https://ut-edu-vn.com/book/1", "spoofed_library_domain"),
        ("https://dspace-ut.edu.vn.attacker.org/handle/1", "spoofed_library_domain"),
        ("https://opac-ut.edu.vn/book/1", "spoofed_library_domain"),
        ("https://uth.edu.vn.evil.org/book/1", "spoofed_library_domain"),
        # Private / loopback / link-local / SSRF hosts (including IPv6 & obfuscated IPv4)
        ("https://localhost/book/1", "private_or_local_host"),
        ("https://opac.local/book/1", "private_or_local_host"),
        ("https://catalog.internal/book/1", "private_or_local_host"),
        ("https://127.0.0.1/book/1", "private_or_local_ip"),
        ("https://169.254.169.254/latest/meta-data/", "private_or_local_ip"),
        ("https://10.0.0.1/book/1", "private_or_local_ip"),
        ("https://100.64.0.1/book/1", "private_or_local_ip"),
        ("https://[::1]/book/1", "private_or_local_ip"),
        ("https://[::ffff:127.0.0.1]/book/1", "private_or_local_ip"),
        ("https://2130706433/book/1", "private_or_local_ip"),
        ("https://0x7f000001/book/1", "private_or_local_ip"),
        ("https://0177.0.0.1/book/1", "private_or_local_ip"),
        # Obfuscated public IPv4 literals (decimal / hex / octal)
        ("https://134744072/book/1", "obfuscated_ip"),
        ("https://16777216/book/1", "obfuscated_ip"),
        ("https://0x08080808/book/1", "obfuscated_ip"),
    ],
)
def test_round2_dangerous_url_security_matrix_all_detected(
    tmp_path, dangerous_url, expected_subrule
):
    path = tmp_path / "danger_url.json"
    path.write_text(
        json.dumps(
            [_clean_catalog_record(source_url=dangerous_url)], ensure_ascii=False
        ),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    url_findings = [f for f in report["findings"] if f["category"] == "urls"]
    assert len(url_findings) == 1
    assert url_findings[0]["rule"] == "unsafe_url"
    assert url_findings[0]["subrule"] == expected_subrule
    assert url_findings[0]["priority"] == "security"
    assert report["summary"]["by_priority"]["security"] >= 1
    assert report["summary"]["by_subrule"][f"unsafe_url:{expected_subrule}"] == 1


@pytest.mark.parametrize(
    "valid_https_url,kind",
    [
        ("https://opac.ut.edu.vn/opac/ODetail.aspx?intItemId=1967", "books"),
        ("https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1967", "books"),
        ("https://lib.ut.edu.vn/catalog/book/123", "books"),
        ("https://dspace.ut.edu.vn/handle/123456789/456", "digital"),
        (
            "https://thuvienso.ut.edu.vn/items/0009688f-12f3-4902-9b95-7a31e878ee77",
            "digital",
        ),
        ("https://lic.ut.edu.vn/tai-nguyen-thong-tin-thu-vien/", "books"),
        ("https://ut.edu.vn/gioi-thieu/", "books"),
        ("https://uth.edu.vn/library?q=giao+trinh&page=2#results", "books"),
        (
            "https://opacthuvien.ut.edu.vn:443/opac/ODetail.aspx?intItemId=501#top",
            "books",
        ),
        (
            "https://lic.ut.edu.vn/wp-content/uploads/2022/10/1.-HD-su-dung-thu-vien.pdf",
            "digital",
        ),
        (
            "https://dspace.ut.edu.vn/bitstream/123/456/1/Gi%C3%A1o%20tr%C3%ACnh.pdf",
            "digital",
        ),
        # Legitimate external academic & university URLs (must not false-positive as spoofed)
        ("https://doi.org/10.1007/978-3-030-12345-6", "books"),
        ("https://link.springer.com/book/10.1007/978-3-030-12345-6", "books"),
        ("https://ieeexplore.ieee.org/document/9000001", "books"),
        ("https://utexas.edu/library", "books"),
        ("https://uth.tmc.edu/library", "books"),
        ("https://lib.ut.edu/book/1", "books"),
        ("https://lib.uth.edu/book/1", "books"),
        ("https://dspace.ut.edu/handle/1/2", "digital"),
        ("https://thuvienso.hcmut.edu.vn/handle/123/456", "digital"),
        ("https://opac.vnulib.edu.vn/record/100", "books"),
    ],
)
def test_round2_valid_library_https_urls_zero_false_positives(
    tmp_path, valid_https_url, kind
):
    path = tmp_path / "valid_url.json"
    path.write_text(
        json.dumps(
            [_clean_catalog_record(source_url=valid_https_url, kind=kind)],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    assert report["summary"]["total_findings"] == 0
    assert report["findings"] == []


@pytest.mark.parametrize(
    "malformed_ipv6_url",
    [
        "http://[invalid/book/1",
        "https://[invalid:80/book/1",
        "https://[::1/book/1",
        "https://[invalid]/book/1",
        "https://[::1]]/book/1",
    ],
)
def test_malformed_ipv6_bracket_urls_do_not_crash_audit(tmp_path, malformed_ipv6_url):
    assert audit.normalize_url_for_dedup(malformed_ipv6_url) is None

    path = tmp_path / "bad_ipv6.json"
    path.write_text(
        json.dumps(
            [_clean_catalog_record(source_url=malformed_ipv6_url)],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    url_findings = [f for f in report["findings"] if f["category"] == "urls"]
    assert len(url_findings) == 1
    assert url_findings[0]["rule"] == "malformed_url"
    assert url_findings[0]["subrule"] == "invalid_hostname"


def test_normalize_url_for_dedup_strips_empty_trailing_question_mark(tmp_path):
    assert (
        audit.normalize_url_for_dedup("https://opac.ut.edu.vn/book/1?")
        == "https://opac.ut.edu.vn/book/1"
    )
    assert (
        audit.normalize_url_for_dedup("https://opac.ut.edu.vn/book/1/?")
        == "https://opac.ut.edu.vn/book/1"
    )
    assert (
        audit.normalize_url_for_dedup("https://opac.ut.edu.vn/book/1?id=5")
        == "https://opac.ut.edu.vn/book/1?id=5"
    )
    assert (
        audit.normalize_url_for_dedup("https://opac.ut.edu.vn//")
        == "https://opac.ut.edu.vn/"
    )

    path = tmp_path / "dup_qmark.json"
    path.write_text(
        json.dumps(
            [
                _clean_catalog_record(
                    id="q1",
                    title="Tài liệu A",
                    author="Tác giả A",
                    source_url="https://opac.ut.edu.vn/book/1",
                ),
                _clean_catalog_record(
                    id="q2",
                    title="Tài liệu B",
                    author="Tác giả B",
                    source_url="https://opac.ut.edu.vn/book/1?",
                ),
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report = audit.audit_inputs([path], current_year=2026)
    assert any(
        f["record_id"] == "q2" and f["rule"] == "duplicate_source_url"
        for f in report["findings"]
    )


def test_marc_856_url_is_audited_for_security_and_format(tmp_path):
    snap = _clean_opac_marc_snapshot(
        "8802",
        marc=[
            {"tag": "100", "value": "1_\t$aNguyễn Văn K"},
            {"tag": "245", "value": "10\t$aAn toàn thông tin"},
            {"tag": "260", "value": "__\t$aHà Nội,$c2023"},
            {"tag": "300", "value": "__\t$a200 tr. ;$c24 cm"},
            {"tag": "856", "value": "42\t$ujavascript:alert(1)$3Liên kết lỗi"},
        ],
    )
    path = tmp_path / "marc_bad_url.json"
    path.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    assert any(
        f["field"] == "marc.856"
        and f["rule"] == "unsafe_url"
        and f["priority"] == "security"
        for f in report["findings"]
    )


# ---------------------------------------------------------------------------
# 5. Physical vs Digital Misclassification & Invalid Kind
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "record_overrides,expected_subrule",
    [
        (
            {
                "kind": "books",
                "source_url": "https://dspace.ut.edu.vn/handle/123456789/42",
            },
            "books_with_digital_signals",
        ),
        (
            {
                "kind": "books",
                "source_url": "https://opacthuvien.ut.edu.vn/files/giao-trinh.pdf",
            },
            "books_with_digital_signals",
        ),
        (
            {
                "kind": "books",
                "description": "Tài liệu số đọc trực tuyến dạng ebook electronic resource.",
            },
            "books_with_digital_signals",
        ),
        (
            {
                "kind": "books",
                "marc": [
                    {"tag": "245", "value": "10\t$aGiáo trình mạng máy tính"},
                    {
                        "tag": "856",
                        "value": "40\t$uhttps://library.ut.edu.vn/read/55$yĐọc trực tuyến",
                    },
                ],
            },
            "books_with_digital_signals",
        ),
        (
            {
                "kind": "digital",
                "material_type": "Sách truyền thống",
                "call_number": "KS-005.133-N3",
                "description": "Bản in sách giấy phục vụ đọc tại kho mượn.",
                "source_url": "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=777",
            },
            "digital_with_physical_signals",
        ),
    ],
)
def test_kind_mismatch_both_directions(tmp_path, record_overrides, expected_subrule):
    path = tmp_path / "kind_mismatch.json"
    path.write_text(
        json.dumps([_clean_catalog_record(**record_overrides)], ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    km = [f for f in report["findings"] if f["rule"] == "kind_mismatch"]
    assert len(km) == 1
    assert km[0]["subrule"] == expected_subrule


def test_invalid_kind_and_unknown_opac_category(tmp_path):
    cat_path = tmp_path / "invalid_kind.json"
    cat_path.write_text(
        json.dumps([_clean_catalog_record(kind="ebook_pdf")], ensure_ascii=False),
        encoding="utf-8",
    )

    opac_path = tmp_path / "unknown_cat.jsonl"
    opac_path.write_text(
        json.dumps(_clean_opac_listing("990", categories=["999"]), ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )

    report = audit.audit_inputs([cat_path, opac_path], current_year=2026)
    invalid_kinds = [f for f in report["findings"] if f["rule"] == "invalid_kind"]
    assert len(invalid_kinds) == 2


def test_print_book_about_digital_libraries_has_zero_kind_mismatch_false_positive(
    tmp_path,
):
    record = _clean_catalog_record(
        id="phys1",
        title="Thiết kế hệ thống tài liệu số và ebook trong thư viện đại học",
        material_type="Sách truyền thống",
        call_number="025.04-N3",
        description="Bản in sách giấy hướng dẫn xây dựng thư viện điện tử.",
        kind="books",
    )
    path = tmp_path / "print_about_digital.json"
    path.write_text(json.dumps([record], ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    assert report["summary"]["total_findings"] == 0


# ---------------------------------------------------------------------------
# 6. Encoding / Mojibake / Control Characters / Surrogates / HTML Entities
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "corrupt_text,expected_subrule,expected_priority",
    [
        ("Giáo trình \ufffd học máy", "replacement_char", "accuracy"),
        ("GiÃ¡o trÃ¬nh Tiáº¿ng Viá»‡t Ä‘iá»‡n tá»­", "mojibake", "accuracy"),
        ("ThÆ° viá»‡n sá»‘ â€œUTHâ€", "mojibake", "accuracy"),
        ("CÃ”NG NGHá»† Ã” TÃ”", "mojibake", "accuracy"),
        ("Bản quyền Â© 2026", "mojibake", "accuracy"),
        ("Nhan đề chứa ký tự\x00ẩn", "control_char", "accuracy"),
        ("Nhan đề chứa bell\x07và del\x7f", "control_char", "accuracy"),
        ("Nghiên cứu &amp; phát triển&#273;&nbsp;học liệu", "html_entity", "security"),
        ("Lập trình &lt;Python&gt; &#x1EC7;", "html_entity", "security"),
    ],
)
def test_encoding_mojibake_control_chars_and_html_entities(
    tmp_path, corrupt_text, expected_subrule, expected_priority
):
    path = tmp_path / "encoding_bad.json"
    path.write_text(
        json.dumps([_clean_catalog_record(title=corrupt_text)], ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    enc = [
        f
        for f in report["findings"]
        if f["rule"] == "encoding_error" and f["subrule"] == expected_subrule
    ]
    assert len(enc) >= 1
    assert enc[0]["priority"] == expected_priority


def test_lone_surrogate_detected_and_safely_written_to_json_and_md(tmp_path):
    # JSON escape \uD800 produces a real Python lone surrogate when loaded.
    raw_json = (
        '[{"id":"sur1","title":"Nhan đề lỗi \\uD800 surrogate","author":"Nguyễn A",'
        '"year":"2024","kind":"books",'
        '"source_url":"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=888"}]'
    )
    in_path = tmp_path / "surrogate.json"
    in_path.write_text(raw_json, encoding="utf-8")
    json_out = tmp_path / "report.json"
    md_out = tmp_path / "report.md"

    rc = audit.main(
        [
            "--input",
            str(in_path),
            "--json-out",
            str(json_out),
            "--md-out",
            str(md_out),
            "--format",
            "json",
        ]
    )
    assert rc == 0

    parsed = json.loads(json_out.read_text(encoding="utf-8"))
    assert any(
        f["rule"] == "encoding_error" and f["subrule"] == "lone_surrogate"
        for f in parsed["findings"]
    )
    md_text = md_out.read_text(encoding="utf-8")
    assert "\\ud800" in md_text


def test_corrupt_utf8_bytes_and_malformed_jsonl_line_handled_gracefully(tmp_path):
    bad_utf8 = tmp_path / "bad_bytes.json"
    bad_utf8.write_bytes(
        b'[{"title":"Caf\xe9","author":"A","year":"2024","kind":"books","source_url":"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1"}]'
    )

    bad_jsonl = tmp_path / "bad_lines.jsonl"
    bad_jsonl.write_text(
        json.dumps(_clean_opac_listing("10"), ensure_ascii=False) + "\n{broken json\n",
        encoding="utf-8",
    )

    report = audit.audit_inputs([bad_utf8, bad_jsonl], current_year=2026)
    subrules = {f["subrule"] for f in report["findings"]}
    assert "invalid_utf8_bytes" in subrules
    assert "invalid_json_line" in subrules
    # Invariant: clean_records + affected_records == total_records even with parse errors.
    assert (
        report["summary"]["clean_records"] + report["summary"]["affected_records"]
        == report["summary"]["total_records"]
    )


def test_invalid_json_file_reports_zero_pass_rate(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{bad", encoding="utf-8")

    report = audit.audit_inputs([broken], current_year=2026)
    assert report["summary"]["total_records"] == 0
    assert report["summary"]["total_findings"] == 1
    assert report["summary"]["pass_rate_pct"] == 0.0
    assert report["findings"][0]["rule"] == "parse_error"

    empty = tmp_path / "empty.json"
    empty.write_text("[]", encoding="utf-8")
    empty_report = audit.audit_inputs([empty], current_year=2026)
    assert empty_report["summary"]["total_records"] == 0
    assert empty_report["summary"]["total_findings"] == 0
    assert empty_report["summary"]["pass_rate_pct"] == 100.0


# ---------------------------------------------------------------------------
# 7. Speed Hygiene & Dirty vs Clean Before/After Benchmark
# ---------------------------------------------------------------------------


def test_speed_hygiene_and_dirty_vs_clean_before_after(tmp_path):
    dirty = [
        _clean_catalog_record(
            id="d1",
            title="Sách " + "A" * 520,
            description="<p>Metadata được đọc trực tiếp từ bản ghi OPAC.</p> Nội dung chính.",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=301",
        ),
        _clean_catalog_record(
            id="d2",
            title="Sách trùng lặp",
            author="Nguyễn B",
            isbn="978-604-0-99999-1",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=302",
        ),
        _clean_catalog_record(
            id="d3",
            title="Sách trùng lặp",
            author="Nguyễn B",
            isbn="9786040999991",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=302",
        ),
    ]
    dirty_path = tmp_path / "dirty.json"
    dirty_path.write_text(json.dumps(dirty, ensure_ascii=False), encoding="utf-8")

    before = audit.audit_inputs([dirty_path], current_year=2026)
    assert before["summary"]["by_priority"]["speed"] == 3
    assert before["summary"]["speed_metrics"]["dirty_text_records"] == 1
    assert before["summary"]["speed_metrics"]["duplicate_bloat_records"] == 1
    assert before["summary"]["speed_metrics"]["elapsed_ms"] >= 0.0

    # Cleaned equivalent: truncated title, stripped boilerplate/HTML, deduplicated.
    cleaned = [
        _clean_catalog_record(
            id="d1",
            title="Sách kỹ thuật chuẩn hóa",
            description="Nội dung chính đã làm sạch.",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=301",
        ),
        _clean_catalog_record(
            id="d2",
            title="Sách đã khử trùng lặp",
            author="Nguyễn B",
            isbn="978-604-0-99999-1",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=302",
        ),
    ]
    clean_path = tmp_path / "cleaned.json"
    clean_path.write_text(json.dumps(cleaned, ensure_ascii=False), encoding="utf-8")

    after = audit.audit_inputs([clean_path], current_year=2026)
    assert after["summary"]["total_findings"] == 0
    assert after["summary"]["pass_rate_pct"] == 100.0


def test_audit_throughput_on_200_synthetic_records(tmp_path):
    records = [
        _clean_catalog_record(
            id=f"perf-{i}",
            title=f"Giáo trình Kỹ thuật giao thông tập {i}",
            author=f"Tác giả số {i}",
            year=str(2000 + (i % 26)),
            isbn=f"978-604-0-{i:05d}-0",
            source_url=f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={10000 + i}",
        )
        for i in range(200)
    ]
    path = tmp_path / "perf200.json"
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

    report = audit.audit_inputs([path], current_year=2026)
    assert report["summary"]["total_records"] == 200
    assert report["summary"]["total_findings"] == 0
    assert report["summary"]["speed_metrics"]["elapsed_ms"] > 0
    assert report["summary"]["speed_metrics"]["records_per_second"] > 500


def test_sqlite_books_left_join_book_marc_without_discovery_view(tmp_path):
    """Verify read-only LEFT JOIN book_marc extracts ISBN, call number, MARC 856 URLs, and summary errors."""
    db_path = tmp_path / "marc_join.sqlite3"
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE books (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                year TEXT NOT NULL,
                kind TEXT NOT NULL,
                subjects TEXT NOT NULL,
                description TEXT NOT NULL,
                source_url TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                published INTEGER NOT NULL
            );
            CREATE TABLE book_marc (
                book_id INTEGER PRIMARY KEY,
                source_url TEXT NOT NULL,
                subjects TEXT NOT NULL,
                summary TEXT NOT NULL,
                audience TEXT NOT NULL,
                isbn TEXT NOT NULL DEFAULT '',
                call_number TEXT NOT NULL DEFAULT '',
                marc_json TEXT NOT NULL DEFAULT ''
            );
            """
        )
        marc_1 = json.dumps(
            [
                {"tag": "020", "value": "__\t$a978-604-0-55555-1"},
                {"tag": "090", "value": "__\t$a624.2$bN3"},
            ],
            ensure_ascii=False,
        )
        marc_2 = json.dumps(
            [
                {"tag": "020", "value": "__\t$a9786040555551"},
                {
                    "tag": "856",
                    "value": "42\t$uhttp://opac.ut.edu.vn/legacy/2$3Liên kết HTTP",
                },
            ],
            ensure_ascii=False,
        )
        conn.execute(
            "INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                1,
                "Kỹ thuật giao thông đô thị",
                "Nguyễn Văn M",
                "2022",
                "books",
                "Giao thông",
                "Giáo trình chuyên ngành.",
                "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1",
                "2026-10-28",
                1,
            ),
        )
        conn.execute(
            "INSERT INTO book_marc VALUES (?,?,?,?,?,?,?,?)",
            (
                1,
                "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1",
                "Đô thị — Quy hoạch",
                "Tóm tắt có ký tự điều khiển\x14ẩn.",
                "",
                "",
                "",
                marc_1,
            ),
        )
        conn.execute(
            "INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                2,
                "Kỹ thuật giao thông đô thị tập 2",
                "Trần Văn N",
                "2023",
                "digital",
                "Giao thông",
                "Tài liệu chuyên khảo.",
                "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=2",
                "2026-10-28",
                1,
            ),
        )
        conn.execute(
            "INSERT INTO book_marc VALUES (?,?,?,?,?,?,?,?)",
            (
                2,
                "https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=2",
                "Giao thông",
                "Nội dung chuẩn.",
                "",
                "",
                "KS-624.2-T2",
                marc_2,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    sha_before = _sha256(db_path)
    report = audit.audit_inputs([db_path], current_year=2026)

    assert _sha256(db_path) == sha_before
    rules_subrules = {
        (f["record_id"], f["rule"], f["subrule"]) for f in report["findings"]
    }
    assert ("1", "encoding_error", "control_char") in rules_subrules
    assert ("2", "duplicate_isbn", "normalized_isbn_collision") in rules_subrules
    assert ("2", "unsafe_url", "insecure_http") in rules_subrules
    assert ("2", "kind_mismatch", "digital_with_physical_signals") in rules_subrules


def test_ground_truth_synthetic_sensitivity_and_specificity(tmp_path):
    """Planted-defect benchmark verifying 100% sensitivity on defects & 100% specificity on clean rows."""
    clean_records = [
        _clean_catalog_record(
            id=f"clean-{i}",
            title=f"Giáo trình Hàng hải và Logistics tập {i}",
            author=f"TS. Tác Giả Số {i}",
            year=str(2000 + (i % 26)),
            kind="books" if i % 2 == 0 else "digital",
            isbn=f"978-604-1-{i:05d}-{(i % 9)}",
            source_url=(
                f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={20000 + i}"
                if i % 2 == 0
                else f"https://thuvienso.ut.edu.vn/items/00000000-0000-4000-8000-{i:012d}"
            ),
        )
        for i in range(100)
    ]
    planted_defects = [
        # Security URL defects
        _clean_catalog_record(
            id="def-cred",
            title="Sách lỗi credentials",
            author="Tác giả D1",
            source_url="https://user:pass@opac.ut.edu.vn/book/1",
        ),
        _clean_catalog_record(
            id="def-xss",
            title="Sách lỗi scheme XSS",
            author="Tác giả D2",
            source_url=" javascript:alert(1)",
        ),
        _clean_catalog_record(
            id="def-proto",
            title="Sách lỗi protocol relative",
            author="Tác giả D3",
            source_url="//evil.example/book/1",
        ),
        _clean_catalog_record(
            id="def-http",
            title="Sách lỗi HTTP downgrade",
            author="Tác giả D4",
            source_url="http://opac.ut.edu.vn/book/4",
        ),
        _clean_catalog_record(
            id="def-puny",
            title="Sách lỗi punycode",
            author="Tác giả D5",
            source_url="https://xn--opac-ut-99a.edu.vn/book/5",
        ),
        _clean_catalog_record(
            id="def-homo",
            title="Sách lỗi homograph",
            author="Tác giả D6",
            source_url="https://op\u0430c.ut.edu.vn/book/6",
        ),
        _clean_catalog_record(
            id="def-spoof",
            title="Sách lỗi spoofed domain",
            author="Tác giả D7",
            source_url="https://opac.ut.edu.vn.evil.com/book/7",
        ),
        _clean_catalog_record(
            id="def-ssrf",
            title="Sách lỗi SSRF",
            author="Tác giả D8",
            source_url="https://169.254.169.254/latest/meta-data/",
        ),
        # Accuracy defects (duplicates, missing/invalid fields, kind mismatch, encoding)
        _clean_catalog_record(
            id="def-dup-isbn",
            title="Sách trùng ISBN",
            author="Tác giả D9",
            isbn="9786041000000",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90009",
        ),
        _clean_catalog_record(
            id="def-dup-ta",
            title="Giáo trình Hàng hải và Logistics tập 0",
            author="TS. Tac Gia So 0",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90010",
        ),
        _clean_catalog_record(
            id="def-dup-url",
            title="Sách trùng URL",
            author="Tác giả D11",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=20000",
        ),
        _clean_catalog_record(
            id="def-missing-author",
            title="Sách thiếu tác giả",
            author="",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90012",
        ),
        _clean_catalog_record(
            id="def-bad-year",
            title="Sách sai năm xuất bản",
            author="Tác giả D13",
            year="2099",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90013",
        ),
        _clean_catalog_record(
            id="def-kind",
            title="Sách phân loại sai",
            author="Tác giả D14",
            kind="books",
            source_url="https://dspace.ut.edu.vn/handle/123456789/90014",
        ),
        _clean_catalog_record(
            id="def-moji",
            title="GiÃ¡o trÃ¬nh mojibake",
            author="Tác giả D15",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90015",
        ),
        _clean_catalog_record(
            id="def-entity",
            title="Sách chứa &amp; HTML entity",
            author="Tác giả D16",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90016",
        ),
        # Speed defect
        _clean_catalog_record(
            id="def-speed",
            title="Sách chứa HTML bẩn",
            author="Tác giả D17",
            description="<p>Nội dung có thẻ HTML thô.</p>",
            source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=90017",
        ),
    ]
    path = tmp_path / "ground_truth.json"
    path.write_text(
        json.dumps(clean_records + planted_defects, ensure_ascii=False),
        encoding="utf-8",
    )

    report = audit.audit_inputs([path], current_year=2026)
    flagged_ids = {f["record_id"] for f in report["findings"]}
    clean_ids = {r["id"] for r in clean_records}
    defect_ids = {r["id"] for r in planted_defects}

    # 100% specificity: ZERO clean records flagged
    assert flagged_ids.isdisjoint(clean_ids)
    # 100% sensitivity: ALL 17 planted defective records flagged
    assert defect_ids <= flagged_ids
    assert report["summary"]["clean_records"] == 100
    assert report["summary"]["affected_records"] == len(planted_defects)


def test_sqlite_streaming_equivalence_and_throughput_regression(tmp_path):
    """Verify streaming SQLite audit matches non-streaming load_inputs() identically & stays fast."""
    db_path = tmp_path / "perf1000.sqlite3"
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE books (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                year TEXT NOT NULL,
                kind TEXT NOT NULL,
                subjects TEXT NOT NULL,
                description TEXT NOT NULL,
                source_url TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                published INTEGER NOT NULL
            );
            CREATE TABLE book_marc (
                book_id INTEGER PRIMARY KEY,
                source_url TEXT NOT NULL,
                subjects TEXT NOT NULL,
                summary TEXT NOT NULL,
                audience TEXT NOT NULL
            );
            """
        )
        book_rows = [
            (
                i + 1,
                f"Giáo trình Kỹ thuật hàng hải tập {i}",
                "" if i % 50 == 0 else f"Tác giả {i % 200}",
                "" if i % 100 == 0 else str(2000 + (i % 26)),
                "books" if i % 2 == 0 else "digital",
                "Hàng hải; Vận tải biển",
                "Bản in sách giấy." if i % 2 == 0 else "Tài liệu số đọc trực tuyến.",
                (
                    f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={50000 + i}"
                    if i % 2 == 0
                    else f"https://thuvienso.ut.edu.vn/items/00000000-0000-4000-8000-{i:012d}"
                ),
                "2026-10-28",
                1,
            )
            for i in range(1000)
        ]
        marc_rows = [
            (
                i + 1,
                f"https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={50000 + i}",
                "Hàng hải — Tàu thủy",
                f"Tóm tắt nội dung quyển {i}.",
                "",
            )
            for i in range(0, 1000, 2)
        ]
        conn.executemany("INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?)", book_rows)
        conn.executemany("INSERT INTO book_marc VALUES (?,?,?,?,?)", marc_rows)
        conn.commit()
    finally:
        conn.close()

    sha_before = _sha256(db_path)
    report = audit.audit_inputs([db_path], current_year=2026)
    assert _sha256(db_path) == sha_before
    assert report["summary"]["total_records"] == 1000
    assert report["summary"]["speed_metrics"]["records_per_second"] > 1500

    # Cross-check streaming audit_inputs() against batch load_inputs() + _check_duplicates().
    records, _, _, parse_findings = audit.load_inputs([db_path])
    batch_findings = list(parse_findings)
    for rec in records:
        batch_findings.extend(audit._check_missing_fields(rec, current_year=2026))
        batch_findings.extend(audit._check_urls(rec))
        batch_findings.extend(audit._check_kind_classification(rec))
        batch_findings.extend(audit._check_encoding_and_entities(rec))
        batch_findings.extend(audit._check_speed_hygiene(rec))
    batch_findings.extend(audit._check_duplicates(records))
    assert len(batch_findings) == report["summary"]["total_findings"]


def test_sqlite_wal_mode_read_only_creates_zero_wal_or_shm_sidecars(tmp_path):
    """Opening a quiescent WAL-mode SQLite DB read-only must NOT create -wal/-shm files."""
    db_path = tmp_path / "wal_readonly.sqlite3"
    store = Store(db_path)
    with store.connect() as db:
        save_book(
            db,
            BookInput(
                title="Giáo trình Cảng biển hiện đại",
                author="TS. Lê Văn P",
                year="2024",
                kind="books",
                source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=7001",
                checked_at="2026-10-28",
                published=True,
            ),
        )
    # Confirm WAL mode header bytes (2, 2) and clean checkpoint with no sidecars.
    header = db_path.read_bytes()[:20]
    assert header[18:20] == b"\x02\x02"
    wal_path = Path(f"{db_path}-wal")
    shm_path = Path(f"{db_path}-shm")
    assert not wal_path.exists()
    assert not shm_path.exists()
    sha_before = _sha256(db_path)

    report = audit.audit_inputs([db_path], current_year=2026)

    assert report["summary"]["total_records"] == 1
    assert report["summary"]["total_findings"] == 0
    assert _sha256(db_path) == sha_before
    assert not wal_path.exists(), "Read-only audit must not create -wal sidecar"
    assert not shm_path.exists(), "Read-only audit must not create -shm sidecar"


# ---------------------------------------------------------------------------
# 8. Strict Read-Only & Zero-Network Security Guarantees
# ---------------------------------------------------------------------------


def test_zero_network_imports_and_zero_socket_calls(tmp_path, monkeypatch):
    # Static AST audit: script must never import network/HTTP/subprocess clients.
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    forbidden_modules = {
        "socket",
        "httpx",
        "requests",
        "urllib.request",
        "http",
        "http.client",
        "subprocess",
    }
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert imported.isdisjoint(forbidden_modules), (
        f"Forbidden network/process imports found: {imported & forbidden_modules}"
    )

    # Runtime guard: forbid any socket creation during audit execution.
    def _forbid_network(*args, **kwargs):
        raise AssertionError(
            "Network/socket call is strictly forbidden in catalog audit"
        )

    monkeypatch.setattr(socket, "socket", _forbid_network)
    monkeypatch.setattr(socket, "create_connection", _forbid_network)

    fixture = tmp_path / "net_guard.json"
    fixture.write_text(
        json.dumps(
            [
                _clean_catalog_record(),
                _clean_catalog_record(id="2", source_url="http://127.0.0.1/ssrf"),
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    sha_before = _sha256(fixture)

    report = audit.audit_inputs([fixture], current_year=2026)

    assert _sha256(fixture) == sha_before
    assert report["provenance"]["read_only"] is True
    assert report["provenance"]["network_calls"] == 0
    assert any(f["rule"] == "unsafe_url" for f in report["findings"])


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_cli_refuses_to_overwrite_input_or_sqlite_companions(tmp_path, suffix, capsys):
    db_path = tmp_path / "books.sqlite3"
    store = Store(db_path)
    with store.connect() as db:
        save_book(
            db,
            BookInput(
                title="Sách kiểm thử",
                author="Tác giả A",
                year="2024",
                kind="books",
                source_url="https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1",
                checked_at="2026-10-28",
                published=True,
            ),
        )
    target = Path(str(db_path) + suffix)
    if suffix:
        target.write_bytes(b"companion-bytes")
    before = _sha256(target)

    rc = audit.main(["--input", str(db_path), "--json-out", str(target)])
    assert rc == 2
    assert _sha256(target) == before
    assert "must not overwrite" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# 9. CLI Output Modes & Real Repo Sample Data Smoke Tests (Read-Only)
# ---------------------------------------------------------------------------


def test_cli_formats_and_fail_on_exit_codes(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
            [_clean_catalog_record(source_url="javascript:alert(1)")],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    json_out = tmp_path / "out.json"
    md_out = tmp_path / "out.md"

    rc_none = audit.main(
        [
            "--input",
            str(bad),
            "--format",
            "both",
            "--json-out",
            str(json_out),
            "--md-out",
            str(md_out),
        ]
    )
    stdout = capsys.readouterr().out
    assert rc_none == 0
    assert "# Catalog Quality Audit Report" in stdout
    assert "```json" in stdout
    assert (
        json.loads(json_out.read_text(encoding="utf-8"))["summary"]["total_findings"]
        == 1
    )
    assert "unsafe_url" in md_out.read_text(encoding="utf-8")

    rc_fail = audit.main(["--input", str(bad), "--format", "json", "--fail-on", "high"])
    assert rc_fail == 1
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["summary"]["by_severity"]["high"] == 1


def test_real_repo_catalog_sample_smoke_read_only():
    catalog_path = REPO_ROOT / "data" / "faq" / "catalog.json"
    sha_before = _sha256(catalog_path)

    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert _sha256(catalog_path) == sha_before

    report = json.loads(proc.stdout)
    assert report["provenance"]["read_only"] is True
    assert report["provenance"]["network_calls"] == 0
    assert report["provenance"]["dataset_scope"] == "repo_sample_data"
    assert "27,969" in report["provenance"]["scope_note"]
    assert report["summary"]["total_records"] == 1
    assert report["summary"]["clean_records"] == 1
    assert report["summary"]["total_findings"] == 0


def test_real_repo_data_dir_and_lic_manifest_read_only():
    data_dir = REPO_ROOT / "data"
    manifest_path = data_dir / "documents" / "lic-source-manifest-2026-10-31.json"
    manifest_sha_before = _sha256(manifest_path)

    dir_report = audit.audit_inputs([data_dir], current_year=2026)
    assert dir_report["summary"]["total_records"] == 1
    assert dir_report["summary"]["total_findings"] == 0
    assert len(dir_report["provenance"]["skipped_files"]) == 6

    manifest_report = audit.audit_inputs([manifest_path], current_year=2026)
    assert _sha256(manifest_path) == manifest_sha_before
    assert manifest_report["summary"]["total_records"] == 32
    assert manifest_report["summary"]["clean_records"] == 30
    assert manifest_report["summary"]["affected_records"] == 2
    assert manifest_report["summary"]["by_category"]["encoding"] == 0
    assert manifest_report["summary"]["by_rule"] == {"missing_title": 2}
