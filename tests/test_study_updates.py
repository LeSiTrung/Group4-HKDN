from io import BytesIO
from zipfile import ZipFile

import pytest
from app.main import create_app
from app.services import llm_service
from app.services.document_import import DocumentImportError, parse_uploaded_files
from app.services.study import variants
from fastapi.testclient import TestClient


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
    import json

    import httpx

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
        llm_service,
        "_http_client",
        lambda: httpx.Client(transport=httpx.MockTransport(respond)),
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


def test_mail_subscription(reader, monkeypatch):
    import re

    from app.services import study_mail

    c, _ = reader

    def change(action, code=""):
        return c.put("/api/study-mail", json={"action": action, "code": code})

    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert change("request").status_code == 503
    sent = []

    class Mailbox:
        def __init__(self, host, port, **kwargs):
            assert host == "smtp.test" and port == 465

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, *args):
            pass

        def send_message(self, msg, to_addrs):
            assert to_addrs == ["study@example.test"]
            sent.append(msg.get_content())

    monkeypatch.setattr(study_mail.smtplib, "SMTP_SSL", Mailbox)
    for key in ["HOST", "USER", "PASSWORD", "FROM"]:
        monkeypatch.setenv("SMTP_" + key, "smtp.test")
    monkeypatch.setenv("SMTP_PORT", "465")
    assert change("request").json() == {"enabled": False}
    assert change("request").status_code == 429
    code = re.search(r"\d{6}", sent[0]).group()
    assert change("confirm", "wrong").status_code == 422
    assert change("confirm", code).json() == {"enabled": True}
    assert change("confirm", code).status_code == 422
    assert (
        c.put("/api/topics", json={"topic": "python", "follow": True}).status_code
        == 200
    )
    with c.app.state.db() as db:
        db.execute("""INSERT INTO books(title,source_url,checked_at,published)
            VALUES('Python mới','https://example.org/new','2026-01-01',1)""")
    for _ in range(2):
        study_mail.deliver(c.app.state.db)
    assert len(sent) == 2 and "Python mới" in sent[1] and "căn bản" not in sent[1]
    assert change("disable").json() == {"enabled": False}
    assert c.get("/api/study-updates").json()["mail_enabled"] is False


def test_review_scope_and_identical_answers(monkeypatch):
    from app.services.review_pairs import assess

    monkeypatch.setattr(llm_service, "provider_name", lambda: "ollama")
    monkeypatch.setattr(
        llm_service, "_generate", lambda *args: pytest.fail("unneeded model call")
    )
    rule = {"question": "Sinh viên mượn sách bao lâu?", "answer": "10 ngày"}
    assert assess([rule, dict(rule, answer="10 NGÀY")]) == "COMPATIBLE"
    assert assess([rule, dict(rule, answer="Thời hạn là 10 ngày.")]) == "COMPATIBLE"
    assert assess([rule, dict(rule, answer="14 ngày")]) == "CONFLICT"
    assert assess([rule, dict(rule, answer="Giảng viên mượn 30 ngày")]) == "UNKNOWN"


def test_semantic_review(reader, monkeypatch):
    c, _ = reader
    with c.app.state.db() as db:
        ids = [
            db.execute(
                """INSERT INTO knowledge(title,question,answer,category,source_url,source_title,checked_at,status,published)
            VALUES('Thử',?,?,'rules','https://example.org','test','2026-01-01','verified',1)""",
                (q, a),
            ).lastrowid
            for q, a in [
                ("Sinh viên được mượn sách bao lâu?", "10 ngày"),
                (
                    "Thời hạn mượn sách của SV là gì?",
                    "Thư viện quy định hạn mượn là 14 ngày.",
                ),
            ]
        ]
    url = f"/api/admin/tasks/compare/{ids[0]}/{ids[1]}"
    assert c.post(url).status_code == 403
    with c.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")
    result = c.get("/api/admin/tasks").json()
    assert any({a["id"], b["id"]} == set(ids) for a, b in result["similar"])
    assert c.post(url).status_code == 503
    monkeypatch.setattr(llm_service, "provider_name", lambda: "ollama")
    monkeypatch.setattr(llm_service, "_generate", lambda *args: {"answer": "CONFLICT"})
    assert c.post(url).json() == {"label": "CONFLICT"}
    with c.app.state.db() as db:
        db.execute("UPDATE knowledge SET published=0 WHERE id=?", (ids[0],))
    assert c.post(url).status_code == 404


def test_personalized_and_review_queue(reader):
    c, bid = reader
    path = "/api/study-recommendations"
    field = {"field": "Công nghệ thông tin"}
    assert c.get(path, params={"field": "unknown"}).status_code == 422
    c.put("/api/topics", json={"topic": "Python", "follow": True})
    with c.app.state.db() as db:
        db.execute(
            "INSERT INTO books(title,source_url,checked_at) VALUES('Python riêng','https://example.org/private','2026-01-01')"
        )
    matches = c.get(path, params=field).json()
    assert [m["id"] for m in matches] == [bid] and matches[0]["topic"]
    assert c.put(f"/api/shelf/{bid}", json={"collection": "Đọc"}).status_code == 200
    assert c.get(path, params=field).json() == []
    url = "/api/admin/tasks/renew-review"
    assert c.post(url).status_code == 403
    with c.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")
        db.execute("UPDATE knowledge SET valid_until='2020-01-01' WHERE published=1")
    assert c.post(url).json()["created"] > 0
    assert c.post(url).json()["created"] == 0
    assert c.get("/api/admin/status").json()["overview"]["reader_demand"] == []


def test_indexed_recommendations_keep_word_boundaries_and_current_state(reader):
    c, bid = reader
    path = "/api/study-recommendations"
    field = {"field": "Kỹ thuật ô tô"}
    with c.app.state.db() as db:
        for i, (title, subjects) in enumerate(
            [
                ("Động_cơ diesel", ""),
                ("Tài liệu", "Động cơ"),
                ("Chuyển động", "Cơ bản"),
                ("Động cơm", ""),
            ]
        ):
            db.execute(
                "INSERT INTO books(title,subjects,source_url,checked_at,published) VALUES(?,?,?,'2026-01-01',1)",
                (title, subjects, f"https://example.org/auto/{i}"),
            )
    assert [r["title"] for r in c.get(path, params=field).json()] == [
        "Động_cơ diesel",
        "Tài liệu",
    ]
    with c.app.state.db() as db:
        db.execute("UPDATE books SET published=0 WHERE title='Động_cơ diesel'")
        db.execute("UPDATE books SET subjects='' WHERE title='Tài liệu'")
        db.execute("UPDATE books SET title='Động cơ mới' WHERE id=?", (bid,))
    assert [r["id"] for r in c.get(path, params=field).json()] == [bid]


def test_topic_follow_idempotent_at_limit(reader):
    c, _ = reader

    def follow(name):
        return c.put("/api/topics", json={"topic": name, "follow": True}).status_code

    assert follow("---") == 422
    assert follow("Hàng hải") == 200
    for i in range(9):
        assert follow(f"Python {i}") == 200
    assert follow("HANG HAI") == 200
    assert follow("Khác") == 422
    assert len(c.get("/api/study-updates").json()["topics"]) == 10

@pytest.mark.own_database
@pytest.mark.parametrize("postgres_feed", [False, True], ids=["sqlite", "postgres-query-shape"])
def test_news_batches_topics_and_preserves_fresh_top_three(reader, monkeypatch, postgres_feed):
    """Two sources per topic, separate caps, and no per-topic round trips."""
    from contextlib import contextmanager
    from datetime import timedelta

    from app.services.knowledge import today

    client, _ = reader
    topics = [f'study keyword {i}' for i in range(10)]
    for topic in topics:
        assert client.put('/api/topics', json={'topic': topic, 'follow': True}).status_code == 200
    factory = client.app.state.db
    with factory() as db:
        db.execute("UPDATE followed_topics SET followed_on='2025-01-01'")
        for ti, topic in enumerate(topics):
            for rank in range(5):
                title = f'{topic} {rank}'
                db.execute("INSERT INTO books(title,source_url,checked_at,published) VALUES(?,?,?,?)",
                           (title, f'https://example.test/{ti}/{rank}', '2025-01-01', rank != 4))
                db.execute("""INSERT INTO knowledge(title,question,answer,category,source_url,source_title,
                           checked_at,status,published,valid_until) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           (title, 'q', 'a', 'library', 'https://example.test/guide', 'guide',
                            f'2025-02-0{rank+1}', 'verified', 1,
                            (today()-timedelta(days=1)).isoformat() if rank == 4 else None))
    statements = []

    @contextmanager
    def traced():
        with factory() as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(client.app.state, 'db', traced)
    if postgres_feed:
        # Run the generated SQL shape over identical SQLite data. PostgreSQL's actual
        # connection, pipeline and timings are validated separately with a disposable DB.
        from app.api import study
        real_news = study._topic_news

        def run_pg_shape(db, rows, day, normalize):
            db.create_function("strpos", 2, lambda value, needle: value.find(needle) + 1)
            db.create_function("fold_catalog", 1, normalize)
            class FeedConnection:
                postgres = True
                execute = db.execute
            return real_news(FeedConnection(), rows, day, normalize)

        monkeypatch.setattr(study, "_topic_news", run_pg_shape)
    response = client.get('/api/study-updates')
    assert response.status_code == 200
    data = response.json()
    assert set(data['topics']) == set(topics)
    assert data['news'] == [
        {'topic': topic, 'title': f'{topic} {rank}', **({'knowledge': True} if kind == 'guide' else {})}
        for topic in data['topics'] for kind in ('book', 'guide') for rank in (3, 2, 1)
    ]
    feed_reads = [s for s in statements if 'study_text(title)' in s.lower() or 'fold_catalog(title)' in s.lower()]
    assert len(feed_reads) == (2 if postgres_feed else 20)
    with factory() as db:
        db.execute('UPDATE books SET published=FALSE WHERE title=?', (f'{topics[0]} 3',))
    next_response = client.get('/api/study-updates').json()
    assert {'topic': topics[0], 'title': f'{topics[0]} 3'} not in next_response['news']
    assert {'topic': topics[0], 'title': f'{topics[0]} 0'} in next_response['news']
