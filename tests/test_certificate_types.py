"""Certificate types: Participation for eligible attendees, hand-picked
Appreciation / Merit / custom awards, revoking, and how each one is shown."""
import io

import pytest
from pypdf import PdfReader
from sqlalchemy.exc import IntegrityError

from app import constants as C
from app.extensions import db
from app.models import Certificate, EventActivity, Notification, Registration
from app.models import VolunteerApplication, VolunteerOpportunity
from app.services import certificates as certs
from app.services.errors import ServiceError
from app.services.registration import generate_reg_code
from tests.conftest import attend, login, make_event, make_user


def pdf_text(data: bytes) -> str:
    return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


@pytest.fixture()
def done(users):
    """A completed event: student attended fully, student2 registered but
    stayed only briefly, and a third student only volunteered."""
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1, feedback_required=False)
    for student, stay in ((users["student"], None), (users["student2"], (0, 10))):
        reg = Registration(reg_code=generate_reg_code(event.id), student_id=student.id,
                           event_id=event.id)
        db.session.add(reg)
        db.session.commit()
        attend(reg) if stay is None else attend(reg, stay)
    helper = make_user(C.STUDENT, "Vera Volunteer")
    role = VolunteerOpportunity(event_id=event.id, title="Registration desk",
                                description="Help at the desk.", created_by_id=users["organizer"].id)
    db.session.add(role)
    db.session.flush()
    db.session.add(VolunteerApplication(opportunity_id=role.id, student_id=helper.id,
                                        status=C.APP_APPROVED, assignment="Front desk"))
    db.session.commit()
    event.helper = helper
    return event


def ids(*people):
    return [str(p.id) for p in people]


# ---------------------------------------------------------------------------
# Choosing who gets what
# ---------------------------------------------------------------------------
def test_candidates_are_registrants_and_volunteers(users, done):
    rows = certs.award_candidates(done)
    names = [r["student"].name for r in rows]
    assert names[0] == "Vera Volunteer"                         # volunteers listed first
    assert set(names) == {"Vera Volunteer", "Sara Student", "Omar Student"}
    assert rows[0]["volunteer"] == "Front desk"


def test_participation_still_follows_attendance(users, done):
    assert certs.issue_certificates(done, users["organizer"]) == 1     # only Sara (full stay)
    cert = Certificate.query.one()
    assert cert.cert_type == C.CERT_PARTICIPATION and cert.student_id == users["student"].id


def test_merit_and_appreciation_go_to_the_chosen_students(users, done):
    certs.issue_certificates(done, users["organizer"])
    made, skipped = certs.issue_awards(done, users["organizer"], ids(users["student"]),
                                       C.CERT_MERIT, "securing First Prize")
    assert (made, skipped) == (1, [])
    made, _ = certs.issue_awards(done, users["organizer"], ids(done.helper, users["student2"]),
                                 C.CERT_APPRECIATION)
    assert made == 2
    sara = Certificate.query.filter_by(student_id=users["student"].id).all()
    assert sorted(c.cert_type for c in sara) == [C.CERT_MERIT, C.CERT_PARTICIPATION]
    merit = next(c for c in sara if c.cert_type == C.CERT_MERIT)
    assert merit.title == "Certificate of Merit" and merit.achievement == "securing First Prize"
    note = Notification.query.filter_by(user_id=users["student"].id).order_by(
        Notification.id.desc()).first()
    assert "awarded a Certificate of Merit" in note.message
    trail = EventActivity.query.filter_by(event_id=done.id, action=C.ACT_CERTIFICATES_ISSUED).all()
    assert any("Merit certificate: Sara Student (securing First Prize)" in a.note for a in trail)


def test_one_of_each_type_per_student(users, done):
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_MERIT, "First Prize")
    made, skipped = certs.issue_awards(done, users["organizer"], ids(users["student"]),
                                       C.CERT_MERIT, "Best poster")
    assert made == 0 and skipped == ["Sara Student"]
    # The database refuses a second active one too.
    db.session.add(Certificate(cert_code="CERT-DUP-1", student_id=users["student"].id,
                               event_id=done.id, cert_type=C.CERT_MERIT))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_custom_awards_are_separate_by_name(users, done):
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_CUSTOM,
                       award_name="Best Speaker Award")
    made, _ = certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_CUSTOM,
                                 award_name="Best Team Player")
    assert made == 1
    titles = sorted(c.title for c in Certificate.query.all())
    assert titles == ["Best Speaker Award", "Best Team Player"]


@pytest.mark.parametrize("cert_type,achievement,award_name,message", [
    (C.CERT_MERIT, "", "", "what the Merit certificate is for"),
    (C.CERT_CUSTOM, "", "", "Name the award"),
    (C.CERT_PARTICIPATION, "", "", "Choose Appreciation"),
    (C.CERT_APPRECIATION, "x" * 121, "", "under 120"),
])
def test_award_validation(users, done, cert_type, achievement, award_name, message):
    with pytest.raises(ServiceError) as error:
        certs.issue_awards(done, users["organizer"], ids(users["student"]), cert_type,
                           achievement, award_name)
    assert message in error.value.message


def test_awards_only_for_people_involved_and_completed_events(users, done):
    outsider = make_user(C.STUDENT, "Ola Outsider")
    with pytest.raises(ServiceError):
        certs.issue_awards(done, users["organizer"], ids(outsider), C.CERT_APPRECIATION)
    with pytest.raises(ServiceError):
        certs.issue_awards(done, users["organizer"], [], C.CERT_APPRECIATION)
    with pytest.raises(ServiceError):
        certs.issue_awards(done, users["logistics"], ids(users["student"]), C.CERT_APPRECIATION)
    live = make_event(users["organizer"], C.PUBLISHED)
    with pytest.raises(ServiceError):
        certs.issue_awards(live, users["organizer"], ids(users["student"]), C.CERT_APPRECIATION)


# ---------------------------------------------------------------------------
# Revoking and reissuing
# ---------------------------------------------------------------------------
def test_revoke_then_reissue(client, users, done):
    certs.issue_certificates(done, users["organizer"])
    cert = Certificate.query.one()
    with pytest.raises(ServiceError):
        certs.revoke(cert, users["organizer"], "no")                    # reason required
    with pytest.raises(ServiceError):
        certs.revoke(cert, users["student"], "Not allowed to revoke.")
    certs.revoke(cert, users["organizer"], "Issued before attendance was corrected.")
    assert cert.is_revoked and cert.revoked_by_id == users["organizer"].id
    assert "was revoked" in Notification.query.filter_by(user_id=users["student"].id).order_by(
        Notification.id.desc()).first().message

    page = client.get(f"/verify/{cert.cert_code}").get_data(as_text=True)
    assert "Certificate revoked" in page and "Certificate verified" not in page

    assert certs.issue_certificates(done, users["organizer"]) == 1      # reissued with a new ID
    fresh = Certificate.query.filter_by(revoked_at=None).one()
    assert fresh.cert_code != cert.cert_code


def test_revoked_certificates_cannot_be_downloaded(client, users, done):
    certs.issue_certificates(done, users["organizer"])
    cert = Certificate.query.one()
    certs.revoke(cert, users["faculty"], "Duplicate of another certificate.")   # Department too
    login(client, users["student"])
    page = client.get("/student/certificates").get_data(as_text=True)
    assert "Revoked" in page and "Duplicate of another certificate." in page
    resp = client.get(f"/student/certificates/{cert.id}/download")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/student/certificates")


def test_revoking_participation_unlocks_attendance_edits(users, done):
    from app.services import attendance as att
    certs.issue_certificates(done, users["organizer"])
    reg = Registration.query.filter_by(student_id=users["student"].id).one()
    assert att.edit_locked_reason(reg) is not None
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_APPRECIATION)
    certs.revoke(Certificate.query.filter_by(cert_type=C.CERT_PARTICIPATION).one(),
                 users["organizer"], "Attendance needs correcting first.")
    assert att.edit_locked_reason(reg) is None      # an Appreciation award does not lock it


# ---------------------------------------------------------------------------
# PDFs, pages and wording
# ---------------------------------------------------------------------------
def test_each_type_prints_its_own_title_and_wording(users, done):
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_MERIT,
                       "securing First Prize")
    certs.issue_awards(done, users["organizer"], ids(done.helper), C.CERT_APPRECIATION)
    merit = Certificate.query.filter_by(cert_type=C.CERT_MERIT).one()
    text = pdf_text(certs.certificate_pdf(merit, "https://example.test/verify"))
    assert "Certificate of Merit" in text and "securing First Prize" in text
    thanks = Certificate.query.filter_by(cert_type=C.CERT_APPRECIATION).one()
    text = pdf_text(certs.certificate_pdf(thanks, "https://example.test/verify"))
    assert "Certificate of Appreciation" in text and C.CERT_DEFAULT_ACHIEVEMENT in text


def test_custom_wording_in_the_design_is_used(users, done):
    design = {**C.DEFAULT_CERTIFICATE_CONFIG,
              "types": {C.CERT_MERIT: {"title": "Certificate of Excellence",
                                       "body": "for {achievement}, {event_title}."}}}
    cert = Certificate(cert_code="CERT-X-1", student_id=users["student"].id, event_id=done.id,
                       cert_type=C.CERT_MERIT, achievement="topping the leaderboard",
                       template_snapshot=design)
    db.session.add(cert)
    db.session.commit()
    assert cert.title == "Certificate of Excellence"
    assert "topping the leaderboard" in pdf_text(certs.certificate_pdf(cert, "https://x.test"))


def test_verification_shows_type_and_achievement(client, users, done):
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_MERIT,
                       "securing First Prize")
    cert = Certificate.query.one()
    page = client.get(f"/verify/{cert.cert_code}").get_data(as_text=True)
    assert "Certificate verified" in page and "Certificate of Merit" in page
    assert "securing First Prize" in page


def test_preview_of_each_type(client, users, done):
    login(client, users["organizer"])
    for t in C.CERT_TYPES:
        resp = client.get(f"/organizer/events/{done.id}/certificate-template/preview.pdf?type={t}")
        assert resp.status_code == 200 and resp.mimetype == "application/pdf"
    text = pdf_text(client.get(
        f"/organizer/events/{done.id}/certificate-template/preview.pdf?type=custom").data)
    assert "Best Speaker Award" in text


def test_the_certificates_tab_and_routes(client, users, done):
    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{done.id}?tab=certificates").get_data(as_text=True)
    assert "Appreciation, merit and other awards" in page and "Vera Volunteer" in page
    client.post(f"/organizer/events/{done.id}/awards",
                data={"cert_type": "merit", "achievement": "securing Second Prize",
                      "student_ids": [str(users["student2"].id)]})
    cert = Certificate.query.one()
    assert cert.student_id == users["student2"].id and cert.cert_type == C.CERT_MERIT
    page = client.get(f"/organizer/events/{done.id}?tab=certificates").get_data(as_text=True)
    assert "securing Second Prize" in page and cert.cert_code in page
    client.post(f"/organizer/certificates/{cert.id}/revoke", data={"reason": "Wrong student."})
    assert cert.is_revoked
    client.post("/logout")
    login(client, users["student"])
    assert client.post(f"/organizer/events/{done.id}/awards",
                       data={"cert_type": "merit", "achievement": "x",
                             "student_ids": [str(users["student"].id)]}).status_code == 403


def test_department_sees_and_can_revoke(client, users, done):
    certs.issue_awards(done, users["organizer"], ids(users["student"]), C.CERT_APPRECIATION)
    cert = Certificate.query.one()
    login(client, users["faculty"])
    page = client.get(f"/department/events/{done.id}/report").get_data(as_text=True)
    assert "Issued certificates (1)" in page and cert.cert_code in page
    client.post(f"/department/certificates/{cert.id}/revoke", data={"reason": "Not approved."})
    assert cert.is_revoked
