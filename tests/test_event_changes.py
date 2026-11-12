"""Editing events after submission: direct edits, Department-approved change
requests for live events, and venue/time clash detection."""
from datetime import time, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import constants as C
from app.extensions import db
from app.models import EventChangeRequest, Notification, Registration
from app.services import event_changes as changes
from app.services import events as event_service
from app.services.errors import ServiceError
from app.services.registration import register_student
from app.utils import now
from tests.conftest import login, make_event


def edit_form(event, **over):
    data = event_service.event_form_values(event)
    data.update(over)
    return data


def request_change(event, organizer, **over):
    form = edit_form(event, **over)
    _data, errors = changes.validate(event, form)
    assert errors == {}
    return changes.submit_change_request(event, organizer, form)


@pytest.fixture()
def live(users):
    """A published event with one registered student."""
    event = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    registration = register_student(users["student"], event)
    return event, registration


# ---------------------------------------------------------------------------
# Direct edits
# ---------------------------------------------------------------------------
def test_submitted_event_is_edited_directly_and_stays_submitted(client, users):
    event = make_event(users["organizer"], status=C.SUBMITTED)
    login(client, users["organizer"])
    resp = client.post(f"/organizer/events/{event.id}/edit",
                       data=edit_form(event, title="Updated Workshop Title", action="save"))
    assert resp.status_code == 302
    db.session.refresh(event)
    assert event.title == "Updated Workshop Title"
    assert event.status == C.SUBMITTED
    assert Notification.query.filter_by(user_id=users["faculty"].id).count() == 1


def test_live_event_cannot_be_updated_directly(users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    with pytest.raises(ServiceError):
        event_service.update_event(event, users["organizer"], {"title": "Sneaky change"})


def test_completed_event_is_locked(client, users):
    event = make_event(users["organizer"], status=C.COMPLETED)
    login(client, users["organizer"])
    resp = client.post(f"/organizer/events/{event.id}/edit", data=edit_form(event, title="Too late now"))
    assert resp.status_code == 302
    assert EventChangeRequest.query.count() == 0
    assert not event_service.can_request_change(event, users["organizer"])


# ---------------------------------------------------------------------------
# Change requests
# ---------------------------------------------------------------------------
def test_change_request_leaves_live_event_untouched(client, users, live):
    event, _ = live
    login(client, users["organizer"])
    resp = client.post(f"/organizer/events/{event.id}/edit",
                       data=edit_form(event, venue="Main Auditorium", note="Hall under repair"))
    assert resp.status_code == 302
    db.session.refresh(event)
    assert event.venue == "Seminar Hall"            # unchanged until approved
    request_ = event.pending_change_request
    assert request_.changes == {"venue": ["Seminar Hall", "Main Auditorium"]}
    assert request_.note == "Hall under repair"
    assert Notification.query.filter_by(user_id=users["faculty"].id).count() == 1


def test_no_changes_is_refused(users, live):
    event, _ = live
    with pytest.raises(ServiceError) as exc:
        changes.submit_change_request(event, users["organizer"], edit_form(event))
    assert exc.value.code == "no_changes"


def test_editing_again_updates_the_single_pending_request(users, live):
    event, _ = live
    first = request_change(event, users["organizer"], venue="Main Auditorium")
    second = request_change(event, users["organizer"], venue="Open Air Theatre")
    assert first.id == second.id
    assert EventChangeRequest.query.filter_by(status=C.CR_PENDING).count() == 1
    assert second.changes["venue"][1] == "Open Air Theatre"


def test_database_allows_only_one_pending_request(users, live):
    event, _ = live
    request_change(event, users["organizer"], venue="Main Auditorium")
    db.session.add(EventChangeRequest(event_id=event.id, requested_by_id=users["organizer"].id,
                                      proposed={}, changes={}))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_capacity_cannot_drop_below_registrations(users, live):
    event, _ = live
    register_student(users["student2"], event)
    _data, errors = changes.validate(event, edit_form(event, capacity="1"))
    assert "capacity" in errors


def test_approval_updates_in_place_and_keeps_registrations(users, live):
    event, registration = live
    reg_code = registration.reg_code
    new_day = event.event_date + timedelta(days=2)
    request_ = request_change(event, users["organizer"], venue="Main Auditorium",
                              event_date=new_day.isoformat(),
                              registration_deadline=f"{new_day.isoformat()}T08:00")

    changes.approve_change_request(request_, users["faculty"], "Fine")

    db.session.refresh(event)
    assert (event.venue, event.event_date) == ("Main Auditorium", new_day)
    assert event.status == C.PUBLISHED
    assert request_.status == C.CR_APPROVED and request_.reviewed_by_id == users["faculty"].id
    # Registration row, code and QR identity are untouched.
    kept = db.session.get(Registration, registration.id)
    assert kept.reg_code == reg_code and kept.is_confirmed
    assert Registration.query.filter_by(event_id=event.id).count() == 1
    # Student and Logistics are told; the student is reassured the QR still works.
    student_note = Notification.query.filter_by(user_id=users["student"].id).order_by(
        Notification.id.desc()).first()
    assert "Main Auditorium" in student_note.message and "QR ticket" in student_note.message
    assert Notification.query.filter_by(user_id=users["logistics"].id).count() == 1


def test_rejection_needs_remarks_and_changes_nothing(users, live):
    event, _ = live
    request_ = request_change(event, users["organizer"], title="A Completely New Title")
    with pytest.raises(ServiceError):
        changes.reject_change_request(request_, users["faculty"], "  ")
    changes.reject_change_request(request_, users["faculty"], "Keep the original title")
    db.session.refresh(event)
    assert event.title == "Test Workshop Event"
    assert request_.status == C.CR_REJECTED


def test_only_faculty_can_decide(users, live):
    event, _ = live
    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    for role in ("organizer", "student", "logistics"):
        with pytest.raises(ServiceError):
            changes.approve_change_request(request_, users[role])


def test_approval_rechecks_the_proposal(users, live):
    event, _ = live
    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    # Time passes: the proposed date is now in the past.
    yesterday = (now().date() - timedelta(days=1)).isoformat()
    request_.proposed = {**request_.proposed, "event_date": yesterday,
                         "registration_deadline": f"{yesterday}T08:00"}
    db.session.commit()
    with pytest.raises(ServiceError) as exc:
        changes.approve_change_request(request_, users["faculty"])
    assert exc.value.code == "invalid_change"
    assert request_.status == C.CR_PENDING


def test_withdraw(client, users, live):
    event, _ = live
    request_change(event, users["organizer"], venue="Main Auditorium")
    login(client, users["organizer"])
    client.post(f"/organizer/events/{event.id}/change-request/withdraw")
    assert event.pending_change_request is None
    assert EventChangeRequest.query.one().status == C.CR_WITHDRAWN


def test_faculty_pages_and_decision_route(client, users, live):
    event, _ = live
    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    login(client, users["faculty"])
    inbox = client.get("/department/proposals").data
    assert b"Test Workshop Event" in inbox and b"Venue" in inbox
    page = client.get(f"/department/change-requests/{request_.id}")
    assert page.status_code == 200 and b"Seminar Hall" in page.data
    resp = client.post(f"/department/change-requests/{request_.id}/decide",
                       data={"decision": "approve"})
    assert resp.status_code == 302
    db.session.refresh(event)
    assert event.venue == "Main Auditorium"


def test_students_cannot_open_change_reviews(client, users, live):
    event, _ = live
    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    login(client, users["student"])
    assert client.get(f"/department/change-requests/{request_.id}").status_code == 403


# ---------------------------------------------------------------------------
# Clash detection
# ---------------------------------------------------------------------------
def test_overlapping_booking_at_same_venue_clashes(users):
    booked = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    found = event_service.find_clashes("  seminar   HALL ", booked.event_date,
                                       time(11, 0), time(13, 0))
    assert found == [booked]


@pytest.mark.parametrize("start,end", [(time(12, 0), time(14, 0)), (time(8, 0), time(10, 0))])
def test_back_to_back_slots_do_not_clash(users, start, end):
    booked = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    assert event_service.find_clashes("Seminar Hall", booked.event_date, start, end) == []


def test_other_venues_drafts_and_self_are_ignored(users):
    published = make_event(users["organizer"], status=C.PUBLISHED, venue="Seminar Hall")
    make_event(users["organizer"], status=C.DRAFT, venue="Seminar Hall")
    make_event(users["organizer"], status=C.REJECTED, venue="Seminar Hall")
    day = published.event_date
    assert event_service.find_clashes("Auditorium", day, time(10, 0), time(12, 0)) == []
    assert event_service.find_clashes("Seminar Hall", day, time(10, 0), time(12, 0),
                                      exclude_event_id=published.id) == []


def test_change_review_warns_about_proposed_clash(client, users, live):
    event, _ = live
    make_event(users["organizer"], status=C.APPROVED, venue="Main Auditorium",
               title="Robotics Talk Event", event_date=event.event_date)
    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    assert [e.title for e in changes.proposed_clashes(request_)] == ["Robotics Talk Event"]
    login(client, users["faculty"])
    assert b"Robotics Talk Event" in client.get(f"/department/change-requests/{request_.id}").data


def test_organizer_pages_show_pending_changes_and_history(client, users, live):
    event, _ = live
    login(client, users["organizer"])
    form_page = client.get(f"/organizer/events/{event.id}/edit")
    assert form_page.status_code == 200 and b"Send changes for approval" in form_page.data

    request_ = request_change(event, users["organizer"], venue="Main Auditorium")
    overview = client.get(f"/organizer/events/{event.id}").data
    assert b"Changes awaiting Department approval" in overview and b"Main Auditorium" in overview
    # The edit form re-opens the pending proposal, not the live values.
    assert b'value="Main Auditorium"' in client.get(f"/organizer/events/{event.id}/edit").data

    changes.reject_change_request(request_, users["faculty"], "Auditorium is booked")
    overview = client.get(f"/organizer/events/{event.id}").data
    assert b"Change history" in overview and b"Auditorium is booked" in overview
