"""Routing checks for questions whose subject can be mistaken for a library rule."""

import pytest
from app.main import create_app
from app.services.assistant import answer_question
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def state(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp("guide"), testing=True)
    with TestClient(app):
        yield app.state


@pytest.mark.parametrize(
    "question,topic",
    [
        ("Wi-Fi ở phòng đọc có tên mạng nào?", "wifi"),
        ("In 2 mặt tại thư viện có đắt không?", "không có máy in"),
        ("Thư viện có cho mượn sạc điện thoại không?", "mượn sạc"),
    ],
)
def test_facility_requires_confirmation(state, question, topic):
    reply = answer_question(state, question)
    assert reply["status"] == "needs_confirmation"
    assert topic in reply["answer"].lower()


def test_opac_lookup_and_return_are_distinct(state):
    lookup = answer_question(state, "Huong dan tra sach tren OPAC")
    assert lookup["status"] == "answered"
    assert "OPAC" in lookup["answer"]
    assert "quầy mượn" not in lookup["answer"]
    for question in ("Cách trả sách đã mượn trên OPAC", "Cach tra sach tai quay"):
        reply = answer_question(state, question)
        assert "quầy" in reply["answer"].lower()
