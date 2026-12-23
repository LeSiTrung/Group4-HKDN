import io
from datetime import timedelta

import openpyxl
import pytest
from app.main import create_app
from app.services.advanced_search import advanced_answer, rerank
from app.services.assistant import _grounded_answer
from app.services.catalog import BookInput, save_book
from app.services.document_import import _locate_pdf_answers, parse_uploaded_files
from app.services.knowledge import today
from fastapi.testclient import TestClient


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    with TestClient(
        create_app(tmp_path, testing=True),
        headers={"X-Requested-With": "LibraryAssistant"},
    ) as client:
        with client.app.state.db() as db:
            for i, (name, year, lang) in enumerate(
                [
                    ("Quản lý kho nâng cao", "2023", "Việt"),
                    ("Quản lý kho nhập môn", "2021", "Việt"),
                    ("Quản lý kho đại cương", "2019", "Việt"),
                    ("Quản lý kho handbook", "2025", "Anh"),
                ]
            ):
                save_book(
                    db,
                    BookInput(
                        title=name,
                        year=year,
                        author="Nguyễn Văn Bình",
                        subjects="Logistics",
                        description=f"Ngôn ngữ: Tiếng {lang}\nNhà xuất bản: UTH\nCơ sở: 2\nVị trí kệ: K{i}\nLoại tài liệu: Giáo trình",
                        source_url=f"https://lic.ut.edu.vn/record/{i}",
                        checked_at=today(),
                        published=True,
                    ),
                )
        assert (
            client.post(
                "/api/auth/register",
                json={
                    "email": "study@example.test",
                    "name": "Reader",
                    "password": "memory-test-password-123",
                },
            ).status_code
            == 201
        )
        yield client


def chat(client, message, cid=None):
    response = client.post(
        "/api/chat", json={"message": message, "conversation_id": cid}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_comparing_digital_documents_hides_record_type_and_shelf(reader):
    with reader.app.state.db() as db:
        for title, kind_tag in (("Mô hình học máy cho cầu", "Article"), ("Học máy dự đoán tàu cập cảng", "Thesis")):
            save_book(
                db,
                BookInput(
                    title=title,
                    author="Lê Thị Hoa",
                    year="2024",
                    kind="digital",
                    subjects=f"Học máy; {kind_tag}",
                    source_url=f"https://digital.lic.ut.edu.vn/{kind_tag}",
                    checked_at=today(),
                    published=True,
                ),
            )
    listing = chat(reader, "Tìm tài liệu về học máy")
    assert len(listing["books"]) == 2, listing
    answer = chat(reader, "So sánh cuốn số 1 và cuốn số 2", listing["conversation_id"])["answer"]
    assert answer.count("Nội dung / chủ đề — Học máy\n") == 2, answer
    assert "Article" not in answer and "Thesis" not in answer and "Kệ —" not in answer
    assert answer.count("Tình trạng — tài liệu số") == 2


def test_filter_and_compare(reader):
    assert advanced_answer(reader.app.state, "Gợi ý sách Tiếng Việt", [], None) is None
    listing = chat(
        reader,
        "Tôi là sinh viên năm nhất ngành Logistics, muốn tìm 3 cuốn sách tiếng Việt về quản lý kho, ưu tiên sách mới từ năm 2020, cho biết tác giả, vị trí kệ và hiện còn sách hay không?",
    )
    assert [b["year"] for b in listing["books"]] == ["2021", "2023"], listing
    assert "K1" in listing["answer"] and "chưa xác nhận" in listing["answer"]
    cid = listing["conversation_id"]
    comparison = chat(
        reader,
        "So sánh cuốn thứ nhất và cuốn thứ hai, cuốn nào phù hợp hơn với người mới học?",
        cid,
    )
    assert len(comparison["books"]) == 2 and "Ưu tiên" in comparison["answer"], (
        comparison
    )
    assert len(comparison["sources"]) == 2
    assert (
        chat(reader, "So sánh cuốn thứ nhất và cuốn thứ ba", cid)["status"] == "clarify"
    )
    assert (
        chat(reader, "Tìm sách tiếng Việt về quản lý kho từ năm 2030")["status"]
        == "not_found"
    )
    relaxed = chat(
        reader, "Tìm sách tiếng Việt về quản lý kho ưu tiên sách mới từ năm 2030"
    )
    assert "ấn bản cũ hơn" in relaxed["answer"] and relaxed["books"]


def test_catalog_filters_and_rerank(reader):
    filters = {
        "q": "quản lý kho",
        "year_from": 2020,
        "campus": "2",
        "language": "vi",
        "material": "giao trinh",
        "subject": "Logistics",
        "author": "nguyen van",
        "publisher": "uth",
        "rerank": True,
    }
    data = reader.get("/api/catalog", params=filters).json()
    assert data["total"] == 2, data
    assert (
        reader.get("/api/catalog", params={**filters, "campus": "1"}).json()["total"]
        == 0
    )
    assert (
        reader.get("/api/catalog", params={**filters, "available": True}).json()[
            "total"
        ]
        == 0
    )
    assert (
        reader.get("/api/catalog", params={**filters, "source": "opac"}).status_code
        == 422
    )
    assert rerank("quản lý kho nhập môn", data["items"])[0]["year"] == "2021"
    with reader.app.state.db() as db:
        db.execute(
            "INSERT INTO catalog_stock(book_id,total_copies) VALUES (?,?)",
            (data["items"][0]["id"], 2),
        )
    available = chat(reader, "Tìm sách tiếng Việt về quản lý kho còn có thể mượn")
    assert len(available["books"]) == 1 and "2 bản" in available["answer"]


def test_reader_profile_search_and_expiration(reader, monkeypatch):
    listing = chat(reader, "Tìm sách quản lý kho")
    cid = listing["conversation_id"]
    chat(reader, "Quên mật khẩu OPAC thì làm sao?", cid)
    assert (
        reader.get("/api/conversations", params={"q": "quen mat khau"}).json()[0]["id"]
        == cid
    )
    bid = listing["books"][0]["id"]
    assert reader.post(f"/api/memory/books/{bid}").status_code == 409
    day = today()
    values = {
        "goal": "Tốt nghiệp",
        "pins": ["Ôn tập"],
        "projects": ["Python", "Quản lý kho"],
        "enabled": True,
        "expires": day.isoformat(),
    }
    assert reader.put("/api/memory", json=values).status_code == 200
    assert reader.post(f"/api/memory/books/{bid}").status_code == 200
    assert reader.get("/api/memory").json()["favorites"][0]["id"] == bid
    assert "Tốt nghiệp" in chat(reader, "Mục tiêu học tập của tôi là gì?")["answer"]
    assert chat(reader, "Tìm sách cho đề tài số 2")["books"]
    assert "Ôn tập" in chat(reader, "Xem ghi chú đã ghim")["answer"]
    monkeypatch.setattr(
        "app.services.dialog_memory.today", lambda: day + timedelta(days=1)
    )
    assert not reader.get("/api/memory").json()["enabled"]
    with reader.app.state.db() as db:
        assert not db.execute("SELECT * FROM reader_memory").fetchall()


def test_excel_source_span():
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "Quy định"
    sheet.append(["Câu hỏi", "Nội dung trả lời"])
    sheet.append(["Câu hỏi mẫu?", "Câu trả lời mẫu."])
    stream = io.BytesIO()
    wb.save(stream)
    preview = parse_uploaded_files(
        [("test.xlsx", stream.getvalue())],
        target="knowledge",
        defaults={"source_url": "https://lic.ut.edu.vn/test.xlsx"},
    )
    assert "Quy định · A2:B2" in preview["items"][0]["data"]["source_title"]


def test_pdf_span_and_numeric_grounding():
    text = "Phòng đọc thử nghiệm mở từ 08:00 đến 16:00 vào thứ Hai."
    opac = "Nhập nhan đề vào ô tra cứu OPAC."
    assert not _grounded_answer(
        text + "\n\n" + opac,
        [{"answer": text}, {"answer": opac}],
        "Tra cứu OPAC thế nào?",
    )
    assert not _grounded_answer(
        text, [{"answer": text}], "Thư viện có bán vé xem phim không?"
    )
    assert _grounded_answer(text, [{"answer": text}], "Thứ Hai phòng đọc mở khi nào?")
    assert _grounded_answer(
        text, [{"answer": text, "aliases": ["Lịch phục vụ"]}], "Lịch phục vụ?"
    )
    records = [{"answer": "Mượn tối đa\n\n15 ngày."}, {"answer": "Xem OPAC."}]
    _locate_pdf_answers(
        records,
        [(False, "Mượn tối đa", 2), (False, "15 ngày.", 3), (False, "Xem OPAC.", 4)],
    )
    assert [rec["_origin"] for rec in records] == ["Trang 2–3", "Trang 4"]
    assert _grounded_answer("Mượn tối đa 15 ngày.\n\nXem OPAC.", records)
    assert not _grounded_answer("5 ngày.", records)
    assert not _grounded_answer("Mượn tối đa 20 ngày.", records)
    assert not _grounded_answer("Mượn tối đa 15 ngày.\n\nMiễn phí.", records)
    assert not _grounded_answer("được mượn.", [{"answer": "Không được mượn."}])


def test_warehouse_description_and_comparison_order(reader):
    with reader.app.state.db() as db:
        for i in range(3):
            save_book(
                db,
                BookInput(
                    title=f"Warehouse layout and order picking {i}",
                    description="Language: English",
                    subjects="Logistics",
                    source_url=f"https://lic.ut.edu.vn/layout/{i}",
                    checked_at=today(),
                    published=True,
                ),
            )
    question = "Tôi không nhớ tên sách, chỉ nhớ sách nói về cách bố trí hàng hóa trong kho để giảm thời gian lấy hàng"
    catalog = reader.get(
        "/api/catalog", params={"q": question, "field": "smart", "source": "local"}
    ).json()
    assert catalog["total"] == 3
    first = chat(reader, question)
    assert len(first["books"]) == 3
    reply = chat(
        reader, "So sánh cuốn thứ nhất và cuốn thứ ba", first["conversation_id"]
    )
    assert "3. " + first["books"][2]["title"] in reply["answer"]
    assert (
        chat(reader, "Tìm sách tiếng Việt về cách sắp xếp hàng trong kho để soạn hàng")[
            "status"
        ]
        == "not_found"
    )


def test_invalid_pins_do_not_overwrite_memory(reader):
    assert reader.put(
        "/api/memory", json={"enabled": True, "goal": "Logistics"}
    ).is_success
    assert (
        reader.put(
            "/api/memory", json={"enabled": True, "favorite_ids": [9999999]}
        ).status_code
        == 422
    )
    assert reader.get("/api/memory").json()["goal"] == "Logistics"
