"""Door attendance: entry and exit scans, time inside, missing exits and
the certificate threshold."""
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app import constants as C
from app.extensions import db
from app.models import AttendanceVisit, AuditLog, Certificate
from app.services import attendance as att
from app.services import certificates as certs
from app.services import qr
from app.services.errors import ServiceError
from app.models import Registration
from app.services.registration import generate_reg_code
from tests.conftest import attend, login, make_event


def register_student(student, event):
    """Register directly: the normal flow (rightly) refuses past events and
    passed deadlines, which these tests need."""
    reg = Registration(reg_code=generate_reg_code(event.id), student_id=student.id,
                       event_id=event.id)
    db.session.add(reg)
    db.session.commit()
    return reg


def scan(reg, users, mode):
    return att.record_attendance(qr.make_token(reg.reg_code), reg.event_id, users["logistics"], mode)


@pytest.fixture()
def live(users):
    """A published event running all day today, with one registration."""
    event = make_event(users["organizer"], C.PUBLISHED, days_ahead=0,
                       start_time=time(0, 0), end_time=time(23, 59))
    return event, register_student(users["student"], event)


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
def test_entry_exit_and_reentry(users, live):
    event, reg = live
    first = scan(reg, users, C.SCAN_ENTRY)
    assert first["status"] == att.SUCCESS and first["direction"] == "entry"
    assert event.inside_count == 1 and event.attended_count == 1

    assert scan(reg, users, C.SCAN_ENTRY)["status"] == att.DUPLICATE      # already inside
    assert scan(reg, users, C.SCAN_EXIT)["status"] == att.TOO_SOON        # accidental re-scan

    reg.attendance.visits[0].entry_at -= timedelta(minutes=30)
    db.session.commit()
    out = scan(reg, users, C.SCAN_EXIT)
    assert out["status"] == att.SUCCESS and "Checked out" in out["message"]
    assert event.inside_count == 0
    assert scan(reg, users, C.SCAN_EXIT)["status"] == att.NOT_INSIDE      # already out

    back = scan(reg, users, C.SCAN_ENTRY)
    assert back["status"] == att.SUCCESS and "Welcome back" in back["message"]
    assert len(reg.attendance.visits) == 2 and event.attended_count == 1


def test_exit_without_entry_and_bad_mode(users, live):
    _event, reg = live
    assert scan(reg, users, C.SCAN_EXIT)["status"] == att.NOT_INSIDE
    assert scan(reg, users, "sideways")["status"] == att.INVALID


def test_only_one_open_visit_in_the_database(users, live):
    _event, reg = live
    attendance = attend(reg, (0, None))
    db.session.add(AttendanceVisit(attendance=attendance, entry_at=datetime.now()))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_scan_endpoint_reports_counts_and_photo_field(client, users, live):
    event, reg = live
    login(client, users["logistics"])
    resp = client.post("/logistics/scan", json={"event_id": event.id, "mode": "entry",
                                                "value": qr.make_token(reg.reg_code)})
    data = resp.get_json()
    assert resp.status_code == 200 and data["inside"] == 1 and "photo_url" in data
    resp = client.post("/logistics/scan", json={"event_id": event.id, "mode": "exit",
                                                "value": qr.make_token(reg.reg_code)})
    assert resp.status_code == 409 and resp.get_json()["status"] == att.TOO_SOON
    page = client.get(f"/logistics/events/{event.id}/scan").data
    assert b"Inside now" in page and b"mode-exit" in page


# ---------------------------------------------------------------------------
# Time inside
# ---------------------------------------------------------------------------
@pytest.fixture()
def finished(users):
    """A completed 10:00-12:00 event (120 minutes, 75% = 90 minutes)."""
    event = make_event(users["organizer"], C.COMPLETED, days_ahead=-1,
                       start_time=time(10, 0), end_time=time(12, 0))
    return event


def state_of(reg):
    return att.student_attendance(reg)


@pytest.mark.parametrize("stays,minutes,state", [
    (((0, 90),), 90, C.ATT_ELIGIBLE),                 # exactly 75%
    (((0, 89),), 89, C.ATT_BELOW),                    # just under
    (((-30, 60), (80, 150)), 100, C.ATT_ELIGIBLE),    # early arrival and late stay are clipped
    (((0, 40), (50, 90)), 80, C.ATT_BELOW),           # breaks are not counted
])
def test_time_inside_is_clipped_and_summed(users, finished, stays, minutes, state):
    reg = register_student(users["student"], finished)
    attend(reg, *stays)
    row = state_of(reg)
    assert row["seconds"] == minutes * 60 and row["state"] == state


def test_states_absent_inside_missing_legacy(users, finished, live):
    absent = register_student(users["student2"], finished)
    assert state_of(absent)["state"] == C.ATT_ABSENT

    _event, inside = live
    attend(inside, (0, None))
    assert state_of(inside)["state"] == C.ATT_INSIDE

    missing = register_student(users["student"], finished)
    attend(missing, (0, None))
    assert state_of(missing)["state"] == C.ATT_EXIT_MISSING


def test_threshold_is_per_event(users, finished):
    finished.min_attendance_percent = 50
    reg = register_student(users["student"], finished)
    attend(reg, (0, 60))
    assert state_of(reg)["state"] == C.ATT_ELIGIBLE


# ---------------------------------------------------------------------------
# Missing exits and certificates
# ---------------------------------------------------------------------------
def test_missing_exit_blocks_certificates_until_entered(users, finished):
    stayed = register_student(users["student"], finished)
    attend(stayed, (0, None))                          # never scanned out
    left_early = register_student(users["student2"], finished)
    attend(left_early, (0, 30))

    with pytest.raises(ServiceError) as exc:
        certs.issue_certificates(finished, users["organizer"])
    assert exc.value.code == "exit_missing"

    visit = stayed.attendance.open_visit
    att.set_missing_exit(visit, users["organizer"], finished.end_datetime,
                         "Left with everyone at the end; exit not scanned")
    assert visit.exit_method == "corrected"
    assert AuditLog.query.filter_by(action="attendance.exit_entered").count() == 1

    assert certs.issue_certificates(finished, users["organizer"]) == 1
    assert Certificate.query.one().student_id == users["student"].id   # not the early leaver


@pytest.mark.parametrize("who,exit_minutes,reason,code", [
    ("organizer", 60, "", "reason_required"),
    ("organizer", -10, "Valid reason here", "invalid"),       # before the entry
    ("organizer", 200, "Valid reason here", "invalid"),       # after the event ended
    ("logistics", 60, "Valid reason here", "forbidden"),
    ("faculty", 60, "Valid reason here", "forbidden"),
])
def test_missing_exit_rules(users, finished, who, exit_minutes, reason, code):
    reg = register_student(users["student"], finished)
    attend(reg, (0, None))
    visit = reg.attendance.open_visit
    with pytest.raises(ServiceError) as exc:
        att.set_missing_exit(visit, users[who], finished.start_datetime + timedelta(minutes=exit_minutes),
                             reason)
    assert exc.value.code == code
    assert visit.exit_at is None


def test_legacy_check_ins_still_get_certificates(users, finished):
    from app.models import Attendance
    reg = register_student(users["student"], finished)
    db.session.add(Attendance(registration_id=reg.id, event_id=finished.id,
                              student_id=reg.student_id, scanned_at=finished.start_datetime))
    db.session.commit()
    assert state_of(reg)["state"] == C.ATT_LEGACY
    assert certs.issue_certificates(finished, users["organizer"]) == 1


# ---------------------------------------------------------------------------
# Pages and form
# ---------------------------------------------------------------------------
def test_attendance_tab_csv_and_exit_form(client, users, finished):
    reg = register_student(users["student"], finished)
    attend(reg, (0, None))
    login(client, users["organizer"])
    page = client.get(f"/organizer/events/{finished.id}?tab=attendance").data
    assert b"Exit missing" in page and b"Save exit" in page
    visit = reg.attendance.open_visit
    resp = client.post(f"/organizer/visits/{visit.id}/exit", data={
        "exit_at": finished.end_datetime.strftime("%Y-%m-%dT%H:%M"),
        "reason": "Exit was not scanned at the door"})
    assert resp.status_code == 302 and visit.exit_at == finished.end_datetime
    csv_text = client.get(f"/organizer/events/{finished.id}/attendance.csv").data.decode()
    assert "Time inside" in csv_text and "2h 00m" in csv_text and "Eligible" in csv_text


def test_faculty_report_shows_time_inside(client, users, finished):
    attend(register_student(users["student"], finished), (0, 100))
    login(client, users["faculty"])
    page = client.get(f"/department/events/{finished.id}/report").data
    assert b"1h 40m" in page and b"Eligible" in page


def test_threshold_field_is_validated():
    from werkzeug.datastructures import MultiDict
    from app.services.events import parse_event_form
    data, errors = parse_event_form(MultiDict({"min_attendance_percent": ""}))
    assert data["min_attendance_percent"] == C.DEFAULT_MIN_ATTENDANCE_PERCENT
    _data, errors = parse_event_form(MultiDict({"min_attendance_percent": "0"}))
    assert "min_attendance_percent" in errors
