"""The oversight role is shown as "Department" everywhere.

Internally the role is still stored as ``faculty`` (no data migration needed);
these tests pin down what people see and where the pages live.
"""
import re

from app import constants as C
from app.models import Notification
from app.services import events as event_service
from tests.conftest import login, make_event

# The event field "Faculty coordinator" names a person and keeps its name;
# "Fiona Faculty" / "faculty_acct7" are the test user's own name and username.
_ALLOWED = re.compile(r"Faculty coordinator|faculty coordinator|Fiona Faculty|faculty_acct\d+")


def _visible_text(response) -> str:
    html = response.get_data(as_text=True)
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", html)          # drop tags, URLs and attributes
    return _ALLOWED.sub(" ", text)


def test_role_label_is_department(users):
    assert users["faculty"].role == "faculty"          # stored value is unchanged
    assert users["faculty"].role_label == "Department"
    assert C.ROLE_LABELS[C.FACULTY] == "Department"


def test_department_pages_live_under_department(client, users):
    login(client, users["faculty"])
    for path in ("/department/", "/department/proposals", "/department/events",
                 "/department/announcements", "/department/clubs",
                 "/department/organizer-account"):
        assert client.get(path).status_code == 200, path


def test_old_faculty_urls_redirect(client, users):
    login(client, users["faculty"])
    resp = client.get("/faculty/proposals")
    assert resp.status_code == 301
    assert resp.headers["Location"].endswith("/department/proposals")
    resp = client.get("/faculty/events?status=PUBLISHED")
    assert resp.headers["Location"].endswith("/department/events?status=PUBLISHED")
    assert client.get("/faculty/", follow_redirects=True).status_code == 200
    # A form posted to an old address keeps its method and data.
    assert client.post("/faculty/organizer-account").status_code == 308


def test_old_urls_do_not_leak_past_the_role_check(client, users):
    login(client, users["student"])
    assert client.get("/faculty/proposals", follow_redirects=True).status_code == 403


def test_pages_never_say_faculty(client, users):
    organizer, faculty = users["organizer"], users["faculty"]
    event = make_event(organizer, status=C.SUBMITTED, faculty_coordinator="Dr. Rao")

    for path in ("/", "/login", "/register", "/forgot-password", "/events"):
        assert "aculty" not in _visible_text(client.get(path)), path

    login(client, faculty)
    for path in ("/department/", "/department/proposals", f"/department/events/{event.id}/review",
                 "/department/events", "/department/organizer-account", "/account/signature"):
        text = _visible_text(client.get(path))
        assert "aculty" not in text, path
    assert "Department" in _visible_text(client.get("/department/"))
    client.post("/logout")

    login(client, organizer)
    for path in ("/organizer/", "/organizer/events", f"/organizer/events/{event.id}",
                 f"/organizer/events/{event.id}/edit", "/organizer/events/new",
                 f"/organizer/events/{event.id}/certificate-template"):
        assert "aculty" not in _visible_text(client.get(path)), path
    client.post("/logout")

    login(client, users["student"])
    for path in ("/student/", "/student/announcements"):
        assert "aculty" not in _visible_text(client.get(path)), path


def test_notifications_point_to_department_pages(app, users):
    event = make_event(users["organizer"])
    event_service.change_status(event, C.SUBMITTED, users["organizer"])
    note = Notification.query.filter_by(user_id=users["faculty"].id).one()
    assert note.link == f"/department/events/{event.id}/review"
    assert "aculty" not in note.message


def test_rejection_message_mentions_department(app, users):
    event = make_event(users["organizer"], status=C.SUBMITTED)
    event_service.change_status(event, C.REJECTED, users["faculty"], "Venue is not available.")
    note = Notification.query.filter_by(user_id=users["organizer"].id).one()
    assert "Department remarks" in note.message


def test_academic_department_field_is_labelled_clearly(client, users):
    login(client, users["organizer"])
    page = client.get("/organizer/events/new").get_data(as_text=True)
    assert "Academic department (optional)" in page
    assert C.EVENT_FIELD_LABELS["department"] == "Academic department"
