from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import llm_service
from app.services.document_import import parse_uploaded_files, DocumentImportError
from app.services.study import variants


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("ENABLE_VECTORS", "false")
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={"X-Requested-With": "LibraryAssistant"}) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Study Reader",
                "email": "study@example.test",
                "password": "Test-study-123456",
            },
        )
        assert reg.status_code == 201
        with app.state.db() as db:
            bid = db.execute("""INSERT INTO books(title,source_url,checked_at,published)
                VALUES('Python căn bản','https://example.org/python','2026-01-01',1)""").lastrowid
        yield client, bid


def test_private_shelf(reader):
    client, bid = reader
    url = f"/api/shelf/{bid}"
    assert client.put(url, json={"collection": "   "}).status_code == 422
    assert (
        client.put(url, json={"collection": "Đồ án", "note": "đọc chương 3"}).json()[0][
            "id"
        ]
        == bid
    )
    assert client.get("/api/export").json()["study_shelf"][0]["note"] == "đọc chương 3"
    assert (
        client.put(url, json={"collection": "Ôn thi"}).json()[0]["collection"]
        == "Ôn thi"
    )
    assert client.delete(url).json() == []
    assert client.put(url, json={"collection": "Đồ án"}).status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/shelf").status_code == 401
    client.post(
        "/api/auth/register",
        json={
            "name": "Another Reader",
            "email": "other@example.test",
            "password": "Test-study-123456",
        },
    )
    assert client.get("/api/shelf").json() == []
    assert client.delete(url).json() == []
    with client.app.state.db() as db:
        assert db.execute("SELECT count(*) FROM study_shelf").fetchone()[0] == 1


def test_plan_and_research(reader):
    client, bid = reader
    assert "trí tuệ nhân tạo" in [s.lower() for s in variants("AI")]
    for message in ["Lộ trình học Python 8 tuần", "Tìm tài liệu cho đồ án Python"]:
        data = client.post("/api/chat", json={"message": message}).json()
        assert data["sources"] and bid in [b["id"] for b in data["books"]], data
    assert (
        client.post("/api/chat", json={"message": "Tìm sách về Java"}).json()["status"]
        == "clarify"
    )


def test_tasks_and_drafts(reader, monkeypatch):
    client, _ = reader
    assert client.get("/api/admin/tasks").status_code == 403
    with client.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")
    data = client.get("/api/admin/tasks").json()
    uid = data["staff"][0]["id"]
    t = client.post(
        "/api/admin/tasks",
        json={"title": "Xác minh", "deadline": "2027-01-01", "owner": uid},
    ).json()
    url = f"/api/admin/tasks/{t['id']}/close"
    assert client.post(url, json={"resolution": "Đã duyệt"}).status_code == 200
    assert client.post(url, json={"resolution": "Lặp"}).status_code == 409
    monkeypatch.setattr(llm_service, "provider_name", lambda: "ollama")
    monkeypatch.setattr(
        llm_service, "_generate", lambda *a: {"answer": "Giờ mở cửa là khi nào?"}
    )
    response = client.post(
        "/api/admin/draft-question", json={"answer": "Thư viện mở cửa vào buổi sáng."}
    )
    assert response.json() == {"question": "Giờ mở cửa là khi nào?", "published": False}


def test_draft_question_schema_and_echo(monkeypatch):
    import httpx
    import json

    source = "Bạn đọc mượn sách tại quầy."
    question = "Bạn đọc mượn sách ở đâu?"
    replies = iter([question, source.upper().rstrip(".") + "?"])

    def respond(request):
        payload = json.loads(request.content)
        assert payload["format"]["required"] == ["question"]
        assert source.casefold() in payload["messages"][-1]["content"].casefold()
        content = json.dumps({"question": next(replies)})
        return httpx.Response(200, json={"message": {"content": content}})

    monkeypatch.setattr(llm_service, "provider_name", lambda: "ollama")
    monkeypatch.setattr(
        llm_service, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(respond))
    )
    assert llm_service.suggest_question(source) == question
    assert llm_service.suggest_question(source.lower()) is None


def test_more_formats():
    buf = BytesIO()
    with ZipFile(buf, "w") as f:
        f.writestr("[Content_Types].xml", "<types/>")
        f.writestr("ppt/presentation.xml", "<p/>")
        f.writestr(
            "ppt/slides/slide1.xml",
            '<p xmlns:a="urn:a"><a:t>Nội quy</a:t><a:t>Giữ trật tự trong thư viện.</a:t></p>',
        )
    defaults = {
        "source_url": "https://example.org/reading",
        "source_title": "Hướng dẫn",
    }
    for name, raw in [
        ("slides.pptx", buf.getvalue()),
        ("guide.md", "# Nội quy\nGiữ trật tự trong thư viện.".encode()),
        ("guide.txt", "Giữ trật tự trong thư viện.".encode()),
    ]:
        result = parse_uploaded_files(
            [(name, raw)], target="knowledge", defaults=defaults
        )
        assert "Giữ trật tự" in result["items"][0]["data"]["answer"]
    result = parse_uploaded_files(
        [("guide.csv", b"Heading,source_url\nBook A,https://example.org/a")],
        target="books",
        defaults={"column_map": "Heading=title"},
    )
    assert result["items"][0]["data"]["title"] == "Book A"
    with pytest.raises(DocumentImportError):
        parse_uploaded_files(
            [("guide.csv", b"Heading")],
            target="books",
            defaults={"column_map": "Heading=unknown"},
        )


def test_topic_updates(reader):
    c, _ = reader
    assert (
        c.put("/api/topics", json={"topic": "cung ung", "follow": True}).status_code
        == 200
    )
    with c.app.state.db() as db:
        db.execute("""INSERT INTO books(title,source_url,checked_at,published)
            VALUES('Chuỗi cung ứng','https://example.org/scm','2026-01-01',1)""")
    assert c.get("/api/study-updates").json()["news"][0]["title"] == "Chuỗi cung ứng"
    assert (
        c.put("/api/topics", json={"topic": "cung ung", "follow": False}).status_code
        == 200
    )
    assert not c.get("/api/study-updates").json()["news"]
