"""Event sessions: proposing a schedule, Department review, live adjustments,
event-day progress by the Logistics Team and the completion rule."""
from datetime import datetime, time, timedelta

import pytest
from werkzeug.datastructures import MultiDict

from app import constants as C
from app.extensions import db
from app.models import Event, EventSession, Notification
from app.services import event_changes
from app.services import events as event_service
from app.services import sessions as svc
from app.services.errors import ServiceError
from app.utils import now
from tests.conftest import login, make_event


def rows(*items):
    """items: (start, end, title[, id])"""
    out = []
    for item in items:
        start, end, title = item[:3]
        out.append({"id": str(item[3]) if len(item) > 3 else "", "title": title,
                    "start": start, "end": end, "speaker": "", "location": ""})
    return out


def session_form(base: dict, schedule: list[dict]) -> MultiDict:
    form = MultiDict(base)
    for row in schedule:
        for key in svc.ROW_FIELDS:
            form.add(f"session_{key}", row[key])
    return form


def add_sessions(event, *items):
    for start, end, title in items:
        event.sessions.append(EventSession(title=title, start_time=start, end_time=end))
    db.session.commit()
    return event.sessions


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def test_valid_rows_are_sorted():
    clean, errors = svc.validate_rows(rows(("11:00", "12:00", "Talk"), ("10:00", "11:00", "Opening")),
                                      time(10), time(12))
    assert errors == []
    assert [r["title"] for r in clean] == ["Opening", "Talk"]


@pytest.mark.parametrize("schedule,fragment", [
    (rows(("10:00", "11:00", "A long one"), ("10:30", "11:30", "Overlaps")), "overlap"),
    (rows(("09:00", "10:30", "Too early")), "within the event time"),
    (rows(("11:00", "10:00", "Backwards")), "end time must be after"),
    (rows(("10:00", "", "No end")), "valid start and end"),
    (rows(("10:00", "11:00", "X")), "title must be"),
])
def test_invalid_rows(schedule, fragment):
    _clean, errors = svc.validate_rows(schedule, time(10), time(12))
    assert any(fragment in e for e in errors), errors


def test_blank_rows_are_ignored():
    form = MultiDict([("session_id", ""), ("session_title", ""), ("session_start", ""),
                      ("session_end", ""), ("session_speaker", ""), ("session_location", "")])
    assert svc.rows_from_form(form) == []


def test_too_many_sessions():
    many = rows(*[("10:00", "10:01", f"S{i:02d}") for i in range(C.MAX_SESSIONS + 1)])
    _clean, errors = svc.validate_rows(many)
    assert "at most" in errors[0]


# ---------------------------------------------------------------------------
# Proposal
# ---------------------------------------------------------------------------
def test_organizer_proposes_event_with_sessions(client, users):
    day = now().date() + timedelta(days=10)
    base = {"title": "Robotics Bootcamp", "description": "Learn to build and program a small robot.",
            "category": "Workshop", "venue": "Lab 3", "event_date": day.isoformat(),
            "start_time": "10:00", "end_time": "13:00", "capacity": "30",
            "registration_deadline": f"{(day - timedelta(days=1)).isoformat()}T09:00",
            "action": "submit"}
    login(client, users["organizer"])
    resp = client.post("/organizer/events/new", data=session_form(
        base, rows(("11:00", "13:00", "Build session"), ("10:00", "11:00", "Basics talk"))))
    assert resp.status_code == 302
    event = Event.query.filter_by(title="Robotics Bootcamp").one()
    assert event.status == C.SUBMITTED
    assert [s.title for s in event.sessions] == ["Basics talk", "Build session"]
    # The Department sees the proposed schedule when reviewing.
    client.post("/logout")
    login(client, users["faculty"])
    assert b"Build session" in client.get(f"/department/events/{event.id}/review").data


def test_overlapping_sessions_rejected_in_form(client, users):
    event = make_event(users["organizer"])
    login(client, users["organizer"])
    base = event_service.event_form_values(event) | {"action": "draft"}
    resp = client.post(f"/organizer/events/{event.id}/edit", data=session_form(
        base, rows(("10:00", "11:00", "First"), ("10:30", "11:30", "Second"))))
    assert resp.status_code == 400 and b"overlap" in resp.data
    assert event.sessions == []


def test_submitting_without_sessions_adds_one_covering_the_event(users):
    event = make_event(users["organizer"])
    event_service.change_status(event, C.SUBMITTED, users["organizer"])
    assert [(s.title, s.start_time, s.end_time) for s in event.sessions] == \
        [(C.DEFAULT_SESSION_TITLE, event.start_time, event.end_time)]


# ---------------------------------------------------------------------------
# Live events: change requests and direct adjustments
# ---------------------------------------------------------------------------
def test_adding_a_session_to_a_live_event_needs_approval(users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    (opening,) = add_sessions(event, (time(10), time(11), "Opening"))
    form = session_form(event_service.event_form_values(event),
                        rows(("10:00", "11:00", "Opening", opening.id), ("11:00", "12:00", "Panel")))
    _data, errors = event_changes.validate(event, form)
    assert errors == {}
    request_ = event_changes.submit_change_request(event, users["organizer"], form)
    assert "sessions" in request_.changes and "Panel" in request_.changes["sessions"][1]
    assert len(event.sessions) == 1                      # untouched until approved

    event_changes.approve_change_request(request_, users["faculty"])
    assert [s.title for s in event.sessions] == ["Opening", "Panel"]
    assert event.sessions[0].id == opening.id            # same row, not recreated


def test_change_request_cannot_remove_a_started_session(users):
    event = make_event(users["organizer"], status=C.PUBLISHED, days_ahead=0,
                       start_time=time(0, 0), end_time=time(23, 59))
    first, _second = add_sessions(event, (time(0, 0), time(1, 0), "First"),
                                  (time(1, 0), time(2, 0), "Second"))
    svc.set_status(first, C.SESSION_IN_PROGRESS, users["logistics"])
    form = session_form(event_service.event_form_values(event), rows(("01:00", "02:00", "Second", _second.id)))
    request_ = event_changes.submit_change_request(event, users["organizer"], form)
    with pytest.raises(ServiceError):
        event_changes.approve_change_request(request_, users["faculty"])
    assert len(db.session.get(Event, event.id).sessions) == 2


def test_old_change_requests_without_a_schedule_leave_sessions_alone(users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    add_sessions(event, (time(10), time(12), "Everything"))
    proposed = event_service.event_form_values(event) | {"venue": "Hall 9"}
    request_ = event_changes.EventChangeRequest(event=event, requested_by_id=users["organizer"].id,
                                                proposed=proposed, changes={"venue": ["a", "b"]})
    db.session.add(request_)
    db.session.commit()
    event_changes.approve_change_request(request_, users["faculty"])
    assert event.venue == "Hall 9" and [s.title for s in event.sessions] == ["Everything"]


def test_organizer_adjusts_times_directly_but_cannot_add(users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    (talk,) = add_sessions(event, (time(10), time(11), "Talk"))
    form = session_form({}, rows(("10:15", "11:15", "Talk", talk.id)))
    assert svc.update_live_schedule(event, users["organizer"], form) is True
    assert talk.start_time == time(10, 15)
    assert Notification.query.filter_by(user_id=users["faculty"].id).count() == 1

    form = session_form({}, rows(("10:15", "11:15", "Talk", talk.id), ("11:15", "12:00", "Extra")))
    with pytest.raises(ServiceError) as exc:
        svc.update_live_schedule(event, users["organizer"], form)
    assert exc.value.code == "needs_approval"


def test_faculty_can_add_and_remove_directly(client, users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    (talk,) = add_sessions(event, (time(10), time(11), "Talk"))
    login(client, users["faculty"])
    resp = client.post(f"/department/events/{event.id}/schedule/edit",
                       data=session_form({}, rows(("11:00", "12:00", "Workshop"))))
    assert resp.status_code == 302
    assert [s.title for s in db.session.get(Event, event.id).sessions] == ["Workshop"]
    assert Notification.query.filter_by(user_id=users["organizer"].id).count() == 1


# ---------------------------------------------------------------------------
# Event-day progress
# ---------------------------------------------------------------------------
@pytest.fixture()
def today_event(users):
    event = make_event(users["organizer"], status=C.PUBLISHED, days_ahead=0,
                       start_time=time(0, 0), end_time=time(23, 59))
    add_sessions(event, (time(0, 0), time(1, 0), "Morning"), (time(1, 0), time(2, 0), "Later"))
    return event


def test_logistics_moves_sessions_through_the_day(users, today_event):
    morning = today_event.sessions[0]
    svc.set_status(morning, C.SESSION_IN_PROGRESS, users["logistics"])
    assert morning.actual_start is not None and morning.actual_end is None
    assert today_event.session_progress["current"] is morning
    svc.set_status(morning, C.SESSION_DONE, users["logistics"])
    assert morning.actual_end is not None
    progress = today_event.session_progress
    assert (progress["finished"], progress["percent"]) == (1, 50)


def test_invalid_transitions_and_roles(users, today_event):
    later = today_event.sessions[1]
    with pytest.raises(ServiceError):
        svc.set_status(later, C.SESSION_UPCOMING, users["logistics"])   # already upcoming
    for role in ("organizer", "faculty", "student"):
        with pytest.raises(ServiceError):
            svc.set_status(later, C.SESSION_IN_PROGRESS, users[role])


def test_undo_clears_actual_times(users, today_event):
    morning = today_event.sessions[0]
    svc.set_status(morning, C.SESSION_DONE, users["logistics"])
    svc.set_status(morning, C.SESSION_UPCOMING, users["logistics"])
    assert (morning.status, morning.actual_start, morning.actual_end) == (C.SESSION_UPCOMING, None, None)


def test_no_ticking_before_the_event_day_or_for_unpublished(users):
    future = make_event(users["organizer"], status=C.PUBLISHED, days_ahead=3)
    (s,) = add_sessions(future, (time(10), time(11), "Talk"))
    with pytest.raises(ServiceError):
        svc.set_status(s, C.SESSION_IN_PROGRESS, users["logistics"])
    approved = make_event(users["organizer"], status=C.APPROVED, days_ahead=0)
    (s2,) = add_sessions(approved, (time(10), time(11), "Talk"))
    with pytest.raises(ServiceError):
        svc.set_status(s2, C.SESSION_IN_PROGRESS, users["logistics"])


def test_completion_waits_for_every_session(users, today_event):
    with pytest.raises(ServiceError) as exc:
        event_service.change_status(today_event, C.COMPLETED, users["organizer"])
    assert exc.value.code == "sessions_open" and "Morning" in exc.value.message
    morning, later = today_event.sessions
    svc.set_status(morning, C.SESSION_DONE, users["logistics"])
    svc.set_status(later, C.SESSION_SKIPPED, users["logistics"])
    event_service.change_status(today_event, C.COMPLETED, users["organizer"])
    assert today_event.status == C.COMPLETED


def test_timing_flags(users):
    event = make_event(users["organizer"], status=C.PUBLISHED)
    (s,) = add_sessions(event, (time(10), time(11), "Talk"))
    start = datetime.combine(event.event_date, time(10))
    assert s.timing_state(start + timedelta(minutes=3)) is None
    assert s.timing_state(start + timedelta(minutes=10)) == "late_start"
    s.status = C.SESSION_IN_PROGRESS
    assert s.timing_state(start + timedelta(minutes=70)) == "overrunning"


def test_pages_show_the_schedule(client, users, today_event):
    login(client, users["logistics"])
    page = client.get(f"/logistics/events/{today_event.id}").data
    assert b"Session progress" in page and b"Start" in page
    resp = client.post(f"/logistics/sessions/{today_event.sessions[0].id}/status",
                       data={"status": C.SESSION_IN_PROGRESS})
    assert resp.status_code == 302
    client.post("/logout")
    login(client, users["organizer"])
    assert b"Now:" in client.get(f"/organizer/events/{today_event.id}?tab=schedule").data
    client.post("/logout")
    login(client, users["faculty"])
    assert b"Schedule and progress" in client.get(f"/department/events/{today_event.id}/report").data
    assert b"Morning" in client.get(f"/events/{today_event.id}").data
