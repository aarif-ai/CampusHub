"""Event feedback: who can give it, the summary each role sees, and the
optional rule that feedback comes before the certificate download."""
import pytest

from app import constants as C
from app.extensions import db
from app.models import Certificate, EventFeedback, Notification, Registration
from app.services import events as event_service
from app.services import feedback
from app.services.errors import ServiceError
from app.services.registration import generate_reg_code
from tests.conftest import attend, login, make_event

GOOD = {"content": "5", "speakers": "4", "venue": "3", "organisation": "4",
        "comment": "Great hands-on session; the room was too warm."}


def registered(event, student, attended=True):
    reg = Registration(reg_code=generate_reg_code(event.id), student_id=student.id,
                       event_id=event.id)
    db.session.add(reg)
    db.session.commit()
    if attended:
        attend(reg)
    return reg


@pytest.fixture()
def past(users):
    """A completed event attended by student, missed by student2."""
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    registered(event, users["student"])
    registered(event, users["student2"], attended=False)
    return event


def certify(event, student):
    certificate = Certificate(cert_code=f"CERT-FB-{student.id}", student_id=student.id,
                              event_id=event.id)
    db.session.add(certificate)
    db.session.commit()
    return certificate


# ---------------------------------------------------------------------------
# Who can give feedback
# ---------------------------------------------------------------------------
def test_an_attendee_gives_feedback_once(users, past):
    entry = feedback.submit(users["student"], past, GOOD)
    assert (entry.rating_content, entry.rating_speakers, entry.rating_venue,
            entry.rating_organisation) == (5, 4, 3, 4)
    assert entry.overall == 4.0
    with pytest.raises(ServiceError) as error:
        feedback.submit(users["student"], past, GOOD)
    assert "already given" in error.value.message


def test_only_attendees_can_give_feedback(users, past):
    assert "Only students who attended" in feedback.cannot_give_reason(users["student2"], past)
    for staff in ("organizer", "faculty"):
        assert feedback.cannot_give_reason(users[staff], past) is not None


def test_feedback_opens_when_the_event_ends(users):
    live = make_event(users["organizer"], C.PUBLISHED, days_ahead=3)
    registered(live, users["student"])
    assert "opens when the event ends" in feedback.cannot_give_reason(users["student"], live)


def test_speakers_may_be_skipped_but_other_questions_are_required(users, past):
    with pytest.raises(ServiceError):
        feedback.submit(users["student"], past, {**GOOD, "venue": ""})
    with pytest.raises(ServiceError):
        feedback.submit(users["student"], past, {**GOOD, "content": "9"})
    with pytest.raises(ServiceError):
        feedback.submit(users["student"], past, {**GOOD, "venue": "na"})   # only speakers
    entry = feedback.submit(users["student"], past, {**GOOD, "speakers": "na"})
    assert entry.rating_speakers is None and entry.overall == 4.0


def test_comment_length_is_limited(users, past):
    with pytest.raises(ServiceError):
        feedback.submit(users["student"], past,
                        {**GOOD, "comment": "x" * (C.FEEDBACK_MAX_COMMENT + 1)})


def test_the_feedback_page(client, users, past):
    login(client, users["student"])
    page = client.get(f"/student/events/{past.id}/feedback").get_data(as_text=True)
    assert "Content and topics" in page and "No speakers" in page
    resp = client.post(f"/student/events/{past.id}/feedback", data={"content": "5"})
    assert resp.status_code == 400 and "Rate &#39;Venue" in resp.get_data(as_text=True)
    client.post(f"/student/events/{past.id}/feedback", data=GOOD)
    assert EventFeedback.query.count() == 1
    assert "Thank you for your feedback" in client.get(
        f"/student/events/{past.id}/feedback").get_data(as_text=True)
    client.post("/logout")
    login(client, users["student2"])
    page = client.get(f"/student/events/{past.id}/feedback").get_data(as_text=True)
    assert "Only students who attended" in page and 'name="content"' not in page
    client.post(f"/student/events/{past.id}/feedback", data=GOOD)
    assert EventFeedback.query.count() == 1


# ---------------------------------------------------------------------------
# Certificates
# ---------------------------------------------------------------------------
def test_certificate_download_waits_for_feedback(client, users, past):
    certificate = certify(past, users["student"])
    assert past.feedback_required                     # on by default for new events
    login(client, users["student"])
    assert "Give feedback to download" in client.get("/student/certificates").get_data(as_text=True)
    resp = client.get(f"/student/certificates/{certificate.id}/download")
    assert resp.status_code == 302 and resp.headers["Location"].endswith(
        f"/student/events/{past.id}/feedback")

    resp = client.post(f"/student/events/{past.id}/feedback", data=GOOD)
    assert resp.headers["Location"].endswith("/student/certificates")
    resp = client.get(f"/student/certificates/{certificate.id}/download")
    assert resp.status_code == 200 and resp.mimetype == "application/pdf"


def test_organizer_can_turn_the_requirement_off(client, users, past):
    certificate = certify(past, users["student"])
    login(client, users["organizer"])
    client.post(f"/organizer/events/{past.id}/feedback-setting", data={"required": "0"})
    assert past.feedback_required is False
    client.post("/logout")
    login(client, users["student"])
    assert client.get(f"/student/certificates/{certificate.id}/download").status_code == 200


def test_only_the_organizer_changes_the_setting(users, past):
    with pytest.raises(ServiceError):
        feedback.set_required(past, users["faculty"], False)


# ---------------------------------------------------------------------------
# Invitations and summaries
# ---------------------------------------------------------------------------
def test_completing_the_event_invites_attendees_only(users):
    event = make_event(users["organizer"], C.PUBLISHED, days_ahead=-1)
    registered(event, users["student"])
    registered(event, users["student2"], attended=False)
    event_service.change_status(event, C.COMPLETED, users["organizer"])

    def asked(student):
        return Notification.query.filter(Notification.user_id == student.id,
                                         Notification.message.like("How was%")).count()
    assert asked(users["student"]) == 1 and asked(users["student2"]) == 0
    note = Notification.query.filter(Notification.message.like("How was%")).one()
    assert note.link == f"/student/events/{event.id}/feedback"
    assert "needed to download your certificate" in note.message


def test_summary_figures(users, past):
    from tests.conftest import make_user
    third = make_user(C.STUDENT, "Tara Third")
    registered(past, third)
    feedback.submit(users["student"], past, GOOD)                       # overall 4.0
    feedback.submit(third, past, {"content": "2", "speakers": "na", "venue": "2",
                                  "organisation": "3", "comment": ""})  # overall 2.3
    data = feedback.summary(past)
    assert data["count"] == 2 and data["attended"] == 2 and data["response_rate"] == 100
    assert data["averages"] == {"content": 3.5, "speakers": 4.0, "venue": 2.5,
                                "organisation": 3.5}
    assert data["overall"] == 3.2
    assert data["distribution"][4] == 1 and data["distribution"][2] == 1
    assert len(data["comments"]) == 1


def test_organizer_sees_it_anonymously_and_the_department_with_names(client, users, past):
    feedback.submit(users["student"], past, GOOD)
    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{past.id}?tab=feedback").get_data(as_text=True)
    assert "the room was too warm" in page and "Sara Student" not in page
    client.post("/logout")
    login(client, users["faculty"])
    page = client.get(f"/department/events/{past.id}/report").get_data(as_text=True)
    assert "the room was too warm" in page and "Sara Student" in page


def test_feedback_is_deleted_with_its_event(users):
    event = make_event(users["organizer"], C.DRAFT, days_ahead=-1)
    registered(event, users["student"])
    db.session.add(EventFeedback(event_id=event.id, student_id=users["student"].id,
                                 rating_content=4, rating_venue=4, rating_organisation=4))
    db.session.commit()
    event_service.delete_event(event, users["organizer"])
    assert EventFeedback.query.count() == 0
