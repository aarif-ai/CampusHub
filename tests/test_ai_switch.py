"""The AI_ASSISTANT_ENABLED switch: off hides the assistant and blocks its URLs."""
import pytest

from app import constants as C
from app.config import BaseConfig
from tests.conftest import login, make_event


@pytest.fixture()
def assistant_off(app):
    app.config["AI_ASSISTANT_ENABLED"] = False


def test_assistant_is_off_by_default():
    assert BaseConfig.AI_ASSISTANT_ENABLED is False


def test_switched_off_urls_return_404(client, users, assistant_off):
    event = make_event(users["organizer"], C.PUBLISHED)
    login(client, users["student"])
    assert client.get("/student/assistant").status_code == 404
    resp = client.post(f"/api/events/{event.id}/ask", json={"question": "Where is the venue?"})
    assert resp.status_code == 404


def test_switched_off_pages_do_not_mention_it(client, users, assistant_off):
    event = make_event(users["organizer"], C.PUBLISHED)

    def check(*paths):
        for path in paths:
            page = client.get(path)
            text = page.get_data(as_text=True).lower()
            assert page.status_code == 200, path
            for word in ("assistant", "ai demo mode", "curious mind", "readable by ai"):
                assert word not in text, f"{word!r} on {path}"

    check("/", "/events", f"/events/{event.id}")
    login(client, users["student"])
    check("/student/", "/student/profile", f"/events/{event.id}")


def test_switched_off_organizer_documents_tab(client, users, assistant_off):
    event = make_event(users["organizer"], C.PUBLISHED)
    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{event.id}?tab=documents")
    text = page.get_data(as_text=True).lower()
    assert page.status_code == 200 and "upload official document" in text
    assert "assistant" not in text and "documents &amp; ai" not in text


def test_switched_on_shows_it(client, users):
    login(client, users["student"])
    assert "AI Event Assistant" in client.get("/student/").get_data(as_text=True)
    assert client.get("/student/assistant").status_code == 200
