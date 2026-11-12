"""The organizer corrects door attendance: change, add or remove any entry
and exit, with a reason, an audit trail and a notice for the student."""
from datetime import timedelta

import pytest

from app import constants as C
from app.extensions import db
from app.models import Attendance, AuditLog, Certificate, EventActivity, Notification, Registration
from app.services import attendance as att
from app.services.errors import ServiceError
from app.services.registration import generate_reg_code
from tests.conftest import attend, login, make_event

REASON = "Scanner clock was wrong at the door."


@pytest.fixture()
def done(users):
    """A completed event (yesterday, 10:00-12:00) and a confirmed registration."""
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1)
    reg = Registration(reg_code=generate_reg_code(event.id), student_id=users["student"].id,
                       event_id=event.id)
    db.session.add(reg)
    db.session.commit()
    return event, reg


def at(event, minutes):
    return event.start_datetime + timedelta(minutes=minutes)


def form_time(moment):
    return moment.strftime("%Y-%m-%dT%H:%M")


def state(reg):
    db.session.refresh(reg)
    return att.student_attendance(reg)


def test_editing_a_visit_changes_time_inside_and_eligibility(users, done):
    event, reg = done
    attend(reg, (0, 60))                                   # 1h of 2h: below 75%
    assert state(reg)["state"] == C.ATT_BELOW
    visit = reg.attendance.visits[0]
    att.edit_visit(visit, users["organizer"], at(event, 0), at(event, 115), REASON)

    row = state(reg)
    assert row["seconds"] == 115 * 60 and row["state"] == C.ATT_ELIGIBLE
    assert visit.is_edited and visit.edited_by_id == users["organizer"].id
    assert visit.edit_reason == REASON
    # Oversight: audit log, activity trail (seen by the Department), student told.
    assert AuditLog.query.filter_by(action="attendance.visit_edited").count() == 1
    entry = EventActivity.query.filter_by(event_id=event.id,
                                          action=C.ACT_ATTENDANCE_EDITED).one()
    assert "Sara Student" in entry.note and REASON in entry.note
    note = Notification.query.filter_by(user_id=users["student"].id).order_by(
        Notification.id.desc()).first()
    assert "corrected your attendance" in note.message


def test_filling_a_missing_checkout_marks_who_entered_it(users, done):
    event, reg = done
    attend(reg, (0, None))
    assert state(reg)["state"] == C.ATT_EXIT_MISSING
    visit = reg.attendance.visits[0]
    att.edit_visit(visit, users["organizer"], visit.entry_at, at(event, 120), REASON)
    assert visit.exit_method == "corrected" and visit.exit_by_id == users["organizer"].id
    assert state(reg)["state"] == C.ATT_ELIGIBLE


def test_adding_a_visit_for_a_student_who_was_not_scanned(users, done):
    event, reg = done
    assert reg.attendance is None
    att.add_visit(reg, users["organizer"], at(event, 5), at(event, 118), "Came in by the side door.")
    row = state(reg)
    assert row["state"] == C.ATT_ELIGIBLE and len(row["visits"]) == 1
    visit = row["visits"][0]
    assert visit.entry_method == "edited" and visit.entry_by_id == users["organizer"].id
    assert reg.attendance.method == "edited" and reg.attendance.scanned_at == at(event, 5)


def test_adding_a_second_visit_adds_up(users, done):
    event, reg = done
    attend(reg, (0, 50))
    att.add_visit(reg, users["organizer"], at(event, 60), at(event, 110), REASON)
    assert state(reg)["seconds"] == 100 * 60


def test_removing_visits(users, done):
    event, reg = done
    attend(reg, (0, 50), (60, 110))
    first, second = reg.attendance.visits
    att.remove_visit(first, users["organizer"], "Duplicate scan by mistake.")
    assert state(reg)["seconds"] == 50 * 60
    # Removing the only visit left: the student did not attend after all.
    att.remove_visit(second, users["organizer"], "Wrong student was scanned.")
    db.session.expire_all()
    assert Attendance.query.filter_by(registration_id=reg.id).count() == 0
    assert state(reg)["state"] == C.ATT_ABSENT


@pytest.mark.parametrize("entry,exit_,message", [
    (0, -10, "after the check-in"),
    (0, 0, "after the check-in"),
    (-24 * 60, 30, "event day"),
    (0, None, "check-out time is required"),
])
def test_invalid_times_are_refused(users, done, entry, exit_, message):
    event, reg = done
    attend(reg, (0, 60))
    visit = reg.attendance.visits[0]
    with pytest.raises(ServiceError) as error:
        att.edit_visit(visit, users["organizer"], at(event, entry),
                       at(event, exit_) if exit_ is not None else None, REASON)
    assert message in error.value.message
    assert state(reg)["seconds"] == 60 * 60                 # unchanged


def test_future_times_are_refused(users):
    event = make_event(users["organizer"], C.PUBLISHED, days_ahead=0)
    reg = Registration(reg_code=generate_reg_code(event.id), student_id=users["student"].id,
                       event_id=event.id)
    db.session.add(reg)
    db.session.commit()
    future = event.start_datetime.replace(hour=23, minute=58)
    with pytest.raises(ServiceError):
        att.add_visit(reg, users["organizer"], future, None, REASON)


def test_visits_cannot_overlap(users, done):
    event, reg = done
    attend(reg, (0, 50), (60, 110))
    second = reg.attendance.visits[1]
    with pytest.raises(ServiceError) as error:
        att.edit_visit(second, users["organizer"], at(event, 40), at(event, 110), REASON)
    assert error.value.code == "overlap"
    with pytest.raises(ServiceError):
        att.add_visit(reg, users["organizer"], at(event, 20), at(event, 30), REASON)


def test_a_reason_is_required_and_no_op_edits_are_refused(users, done):
    event, reg = done
    attend(reg, (0, 60))
    visit = reg.attendance.visits[0]
    with pytest.raises(ServiceError):
        att.edit_visit(visit, users["organizer"], at(event, 0), at(event, 90), " ok ")
    with pytest.raises(ServiceError) as error:
        att.edit_visit(visit, users["organizer"], visit.entry_at, visit.exit_at, REASON)
    assert error.value.code == "no_changes"


def test_only_the_events_organizer_can_correct(users, done):
    event, reg = done
    attend(reg, (0, 60))
    visit = reg.attendance.visits[0]
    for who in ("faculty", "logistics", "student"):
        with pytest.raises(ServiceError):
            att.edit_visit(visit, users[who], at(event, 0), at(event, 90), REASON)


def test_attendance_is_locked_once_a_certificate_is_issued(users, done):
    event, reg = done
    attend(reg, (0, 120))
    db.session.add(Certificate(cert_code="CERT-LOCK-1", student_id=users["student"].id,
                               event_id=event.id))
    db.session.commit()
    visit = reg.attendance.visits[0]
    with pytest.raises(ServiceError) as error:
        att.edit_visit(visit, users["organizer"], at(event, 0), at(event, 30), REASON)
    assert error.value.code == "locked"


def test_drafts_cannot_have_attendance_edited(users):
    event = make_event(users["organizer"], C.APPROVED)
    reg = Registration(reg_code=generate_reg_code(event.id), student_id=users["student"].id,
                       event_id=event.id)
    db.session.add(reg)
    db.session.commit()
    with pytest.raises(ServiceError):
        att.add_visit(reg, users["organizer"], at(event, 0), at(event, 60), REASON)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
def test_edit_page_shows_who_checked_in_and_out(client, users, done):
    event, reg = done
    attendance = attend(reg, (0, 100))
    visit = attendance.visits[0]
    visit.entry_by_id = visit.exit_by_id = users["logistics"].id
    visit.exit_method = "qr"
    db.session.commit()
    login(client, users["organizer"])
    listing = client.get(f"/organizer/events/{event.id}?tab=attendance").get_data(as_text=True)
    assert f"/organizer/events/{event.id}/attendance/{reg.id}" in listing
    page = client.get(f"/organizer/events/{event.id}/attendance/{reg.id}").get_data(as_text=True)
    assert "Check-in" in page and "Check-out" in page
    assert page.count("by Leo Logistics (Logistics)") == 2


def test_edit_add_and_remove_through_the_page(client, users, done):
    event, reg = done
    attend(reg, (0, 60))
    visit_id = reg.attendance.visits[0].id
    url = f"/organizer/events/{event.id}/attendance/{reg.id}"
    login(client, users["organizer"])

    client.post(url, data={"action": "save", "visit_id": visit_id, "reason": REASON,
                           "entry_at": form_time(at(event, 0)), "exit_at": form_time(at(event, 45))})
    assert state(reg)["seconds"] == 45 * 60
    client.post(url, data={"action": "add", "reason": REASON,
                           "entry_at": form_time(at(event, 50)), "exit_at": form_time(at(event, 120))})
    assert state(reg)["seconds"] == 115 * 60
    page = client.get(url).get_data(as_text=True)
    assert "Edited by Olive Organizer" in page and "added by the organizer" in page

    resp = client.post(url, data={"action": "save", "visit_id": visit_id, "reason": REASON,
                                  "entry_at": "rubbish", "exit_at": ""}, follow_redirects=True)
    assert "valid check-in time" in resp.get_data(as_text=True)

    client.post(url, data={"action": "remove", "visit_id": visit_id, "reason": REASON})
    assert state(reg)["seconds"] == 70 * 60


def test_other_people_cannot_open_the_edit_page(client, users, done):
    event, reg = done
    attend(reg, (0, 60))
    url = f"/organizer/events/{event.id}/attendance/{reg.id}"
    for who in ("student", "faculty", "logistics"):
        login(client, users[who])
        assert client.get(url).status_code == 403
        client.post("/logout")


def test_a_visit_from_another_registration_is_refused(client, users, done):
    event, reg = done
    other = Registration(reg_code=generate_reg_code(event.id), student_id=users["student2"].id,
                         event_id=event.id)
    db.session.add(other)
    db.session.commit()
    attend(other, (0, 60))
    login(client, users["organizer"])
    resp = client.post(f"/organizer/events/{event.id}/attendance/{reg.id}",
                       data={"action": "remove", "visit_id": other.attendance.visits[0].id,
                             "reason": REASON})
    assert resp.status_code == 404
    assert len(other.attendance.visits) == 1
