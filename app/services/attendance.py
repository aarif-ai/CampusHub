"""Door attendance: entry and exit scans, time inside, and eligibility.

``record_attendance`` is the single place where a scan becomes attendance.
The browser only sends the raw scanned text, the event and the scan mode
(entry or exit); every decision is made here.

A student may go in and out several times. Each entry starts a *visit*;
the matching exit closes it. Time inside is the sum of all visits, clipped
to the event's start and end, so arriving early or staying late does not
add time. A certificate needs at least ``event.min_attendance_percent`` of
the event's duration.
"""
from datetime import datetime, time, timedelta

from sqlalchemy.exc import IntegrityError

from app import constants as C
from app.extensions import db
from app.models import Attendance, AttendanceVisit, Event, Registration
from app.services import achievements, audit, qr
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import fmt_date, fmt_datetime, fmt_time, now

SUCCESS = "success"
DUPLICATE = "duplicate"        # entry scan while already inside
NOT_INSIDE = "not_inside"      # exit scan while not inside
TOO_SOON = "too_soon"          # exit scan seconds after the entry
INVALID = "invalid"
WRONG_EVENT = "wrong_event"
CANCELLED = "cancelled"
NOT_OPEN = "not_open"


def _photo_url(student):
    from flask import url_for
    if student and student.profile and student.profile.photo:
        return url_for("main.avatar", filename=student.profile.photo)
    return None


def _result(status, message, registration=None, moment=None, direction=None):
    student = registration.student if registration else None
    return {
        "status": status,
        "ok": status == SUCCESS,
        "message": message,
        "direction": direction,
        "student_name": student.name if student else None,
        "student_initials": student.initials if student else None,
        "photo_url": _photo_url(student),
        "reg_code": registration.reg_code if registration else None,
        "scanned_at": fmt_datetime(moment) if moment else None,
    }


def format_duration(seconds) -> str:
    if seconds is None:
        return "-"
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _resolve(raw_value: str, event_id):
    """Validate the scan up to a confirmed registration of this event.
    Returns ``(registration, None)`` or ``(None, error_result)``."""
    raw_value = (raw_value or "").strip()
    if not raw_value or len(raw_value) > 500:
        return None, _result(INVALID, "Invalid QR code. Nothing was scanned.")

    event = db.session.get(Event, event_id) if isinstance(event_id, int) else None
    if event is None:
        return None, _result(INVALID, "This event could not be found.")
    if event.status != C.PUBLISHED:
        return None, _result(NOT_OPEN, "Attendance can only be recorded for published events.")

    # Scanned QR codes carry a signed token. Typed manual entries use the
    # printed registration ID; both are resolved to a registration code.
    if raw_value.startswith(qr.TOKEN_PREFIX):
        reg_code = qr.read_token(raw_value)
    else:
        reg_code = raw_value.upper()
    if not reg_code:
        return None, _result(INVALID, "Invalid QR code. It was not issued by CollegeHub.")

    registration = Registration.query.filter_by(reg_code=reg_code).first()
    if registration is None:
        return None, _result(INVALID, "Invalid QR code. No matching registration was found.")
    if registration.event_id != event.id:
        other = registration.event.title if registration.event else "another event"
        return None, _result(
            WRONG_EVENT,
            f"Wrong event. This registration is for '{other}', not '{event.title}'.",
            registration)
    if registration.student is None:
        return None, _result(INVALID, "Invalid registration: the student record is missing.")
    if not registration.is_confirmed:
        return None, _result(CANCELLED, "This registration was cancelled and is not valid.",
                             registration)
    return registration, None


def record_attendance(raw_value: str, event_id, scanner, mode: str = C.SCAN_ENTRY) -> dict:
    """Validate a scanned value and record an entry or an exit."""
    if mode not in C.SCAN_MODES:
        return _result(INVALID, "Choose Entry or Exit before scanning.")
    registration, error = _resolve(raw_value, event_id)
    if error:
        return error
    method = "qr" if raw_value.strip().startswith(qr.TOKEN_PREFIX) else "manual"
    if mode == C.SCAN_ENTRY:
        return _record_entry(registration, scanner, method)
    return _record_exit(registration, scanner, method)


def _record_entry(registration, scanner, method) -> dict:
    student, event = registration.student, registration.event
    attendance = registration.attendance
    if attendance is not None and attendance.open_visit is not None:
        since = attendance.open_visit.entry_at
        return _result(DUPLICATE, f"{student.name} is already inside (since {fmt_time(since)}). "
                       "Use Exit mode when they leave.", registration, since, C.SCAN_ENTRY)

    moment = now()
    first = attendance is None
    if first:
        attendance = Attendance(
            registration_id=registration.id, event_id=event.id, student_id=student.id,
            scanned_by_id=scanner.id if scanner else None, method=method, scanned_at=moment)
        db.session.add(attendance)
    db.session.add(AttendanceVisit(attendance=attendance, entry_at=moment, entry_method=method,
                                   entry_by_id=scanner.id if scanner else None))
    try:
        db.session.flush()
        if first:
            notify(student, f"Attendance recorded for '{event.title}'. Thank you for coming!",
                   f"/student/registrations/{registration.id}")
            achievements.evaluate_student(student)
        db.session.commit()
    except IntegrityError:
        # Two scans raced: the unique constraints let only one through.
        db.session.rollback()
        return _result(DUPLICATE, f"Duplicate scan. {student.name} was already checked in.",
                       registration, None, C.SCAN_ENTRY)

    if first:
        return _result(SUCCESS, f"Checked in: {student.name}.", registration, moment, C.SCAN_ENTRY)
    visit_number = len(attendance.visits)
    return _result(SUCCESS, f"Welcome back: {student.name} (entry {visit_number}).",
                   registration, moment, C.SCAN_ENTRY)


def _record_exit(registration, scanner, method) -> dict:
    student = registration.student
    attendance = registration.attendance
    if attendance is None:
        return _result(NOT_INSIDE, f"{student.name} has not checked in, so there is nothing "
                       "to check out. Use Entry mode.", registration, None, C.SCAN_EXIT)
    visit = attendance.open_visit
    if visit is None:
        last = attendance.visits[-1].exit_at if attendance.visits else None
        when = f" Last exit: {fmt_time(last)}." if last else ""
        return _result(NOT_INSIDE, f"{student.name} is not inside.{when} Use Entry mode if "
                       "they are coming back in.", registration, last, C.SCAN_EXIT)

    moment = now()
    if moment - visit.entry_at < timedelta(minutes=C.MIN_VISIT_MINUTES):
        return _result(TOO_SOON, f"{student.name} checked in at {fmt_time(visit.entry_at)}, "
                       f"less than {C.MIN_VISIT_MINUTES} minutes ago. Was this scan a mistake?",
                       registration, visit.entry_at, C.SCAN_EXIT)
    visit.exit_at = moment
    visit.exit_method = method
    visit.exit_by_id = scanner.id if scanner else None
    db.session.commit()
    total = student_attendance(registration)["seconds"]
    return _result(SUCCESS, f"Checked out: {student.name}. Time inside so far: "
                   f"{format_duration(total)}.", registration, moment, C.SCAN_EXIT)


# ---------------------------------------------------------------------------
# Time inside and eligibility
# ---------------------------------------------------------------------------
def _clipped_seconds(visits, start: datetime, end: datetime, until: datetime) -> int:
    """Seconds of ``visits`` inside the event window. An open visit counts
    up to ``until`` (now, for a live event)."""
    total = 0
    for visit in visits:
        stay_end = visit.exit_at or until
        overlap = (min(stay_end, end) - max(visit.entry_at, start)).total_seconds()
        total += max(0, overlap)
    return int(total)


def student_attendance(registration, at: datetime | None = None) -> dict:
    """Attendance figures for one registration at moment ``at`` (default now)."""
    event = registration.event
    at = at or now()
    attendance = registration.attendance
    start, end = event.start_datetime, event.end_datetime
    event_seconds = max(int((end - start).total_seconds()), 1)
    row = {"registration": registration, "student": registration.student,
           "attendance": attendance, "visits": [], "seconds": None, "percent": None,
           "first_entry": None, "last_exit": None, "state": C.ATT_ABSENT, "open_visit": None}
    if attendance is None:
        return row
    visits = list(attendance.visits)
    row["visits"] = visits
    if not visits:                     # checked in before exit scans existed
        row["state"] = C.ATT_LEGACY
        return row

    seconds = _clipped_seconds(visits, start, end, min(at, end))
    row.update(seconds=seconds, percent=round(seconds * 100 / event_seconds, 1),
               first_entry=visits[0].entry_at,
               last_exit=max((v.exit_at for v in visits if v.exit_at), default=None),
               open_visit=attendance.open_visit)
    if row["open_visit"] is not None:
        ended = event.status == C.COMPLETED or at > end
        row["state"] = C.ATT_EXIT_MISSING if ended else C.ATT_INSIDE
    elif seconds * 100 >= event.min_attendance_percent * event_seconds:
        row["state"] = C.ATT_ELIGIBLE       # integer maths: no rounding surprises
    else:
        row["state"] = C.ATT_BELOW
    return row


def attendance_summary(event, at: datetime | None = None) -> dict:
    """Every confirmed registration with its attendance, plus counts."""
    registrations = (Registration.query.filter_by(event_id=event.id, status=C.REG_CONFIRMED)
                     .order_by(Registration.created_at).all())
    rows = [student_attendance(r, at) for r in registrations]
    counts = {state: 0 for state in C.ATTENDANCE_STATE_LABELS}
    for row in rows:
        counts[row["state"]] += 1
    return {
        "rows": rows, "counts": counts,
        "registered": len(rows),
        "checked_in": len(rows) - counts[C.ATT_ABSENT],
        "eligible": counts[C.ATT_ELIGIBLE] + counts[C.ATT_LEGACY],
        "threshold": event.min_attendance_percent,
    }


# ---------------------------------------------------------------------------
# Missing exits (entered by the organizer after the event)
# ---------------------------------------------------------------------------
def set_missing_exit(visit, actor, exit_at: datetime | None, reason: str) -> AttendanceVisit:
    """Close a visit whose exit was never scanned. Logged in the audit trail."""
    attendance = visit.attendance
    event = attendance.event
    if actor.role != C.ORGANIZER or event.organizer_id != actor.id:
        raise ServiceError("Only the event's organizer can enter missing exit times.", "forbidden")
    if event.status not in (C.PUBLISHED, C.COMPLETED):
        raise ServiceError("Exit times can only be entered for published or completed events.",
                           "invalid_state")
    if visit.exit_at is not None:
        raise ServiceError("This visit already has an exit time.", "invalid_state")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Give a short reason (at least 5 characters), e.g. "
                           "'Left with the group at the end, exit not scanned'.", "reason_required")
    if exit_at is None:
        raise ServiceError("Enter a valid exit time.", "invalid")
    latest = min(max(event.end_datetime, visit.entry_at), now())
    if exit_at < visit.entry_at or exit_at > latest:
        raise ServiceError(f"The exit time must be between the entry ({fmt_datetime(visit.entry_at)}) "
                           f"and {fmt_datetime(latest)}.", "invalid")
    visit.exit_at = exit_at
    visit.exit_method = "corrected"
    visit.exit_by_id = actor.id
    visit.exit_reason = reason[:1000]
    audit.record(actor, "attendance.exit_entered", attendance.student,
                 f"Event #{event.id} '{event.title}': exit {fmt_datetime(exit_at)} "
                 f"(entered {fmt_time(visit.entry_at)}). {reason}")
    db.session.commit()
    return visit


# ---------------------------------------------------------------------------
# Corrections by the organizer: change, add or remove any entry and exit
# ---------------------------------------------------------------------------
def edit_locked_reason(registration) -> str | None:
    """Why this student's attendance can no longer be changed, or None."""
    from app.models import Certificate
    issued = Certificate.query.filter_by(student_id=registration.student_id,
                                         event_id=registration.event_id,
                                         cert_type=C.CERT_PARTICIPATION, revoked_at=None).first()
    if issued is not None:
        return ("A participation certificate has already been issued to this student for "
                "this event, so their attendance is locked. Revoke it on the Certificates tab "
                "first if the attendance really needs correcting.")
    return None


def _require_editor(registration, actor) -> None:
    event = registration.event
    if actor.role != C.ORGANIZER or event.organizer_id != actor.id:
        raise ServiceError("Only the event's organizer can correct attendance.", "forbidden")
    if event.status not in (C.PUBLISHED, C.COMPLETED):
        raise ServiceError("Attendance can only be corrected for published or completed events.",
                           "invalid_state")
    if not registration.is_confirmed:
        raise ServiceError("This registration was cancelled.", "invalid_state")
    locked = edit_locked_reason(registration)
    if locked:
        raise ServiceError(locked, "locked")


def _clean_reason(reason: str | None) -> str:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Give a short reason for the change (at least 5 characters).",
                           "reason_required")
    return reason[:500]


def _describe(entry_at, exit_at) -> str:
    return f"{fmt_time(entry_at)} to {fmt_time(exit_at) if exit_at else 'no check-out'}"


def _check_times(event, entry_at, exit_at, others) -> None:
    """Validate one visit against the event day, the clock and the student's
    other visits. ``others`` excludes the visit being edited."""
    if entry_at is None:
        raise ServiceError("Enter a valid check-in time.", "invalid")
    day_start = datetime.combine(event.event_date, time.min)
    day_end = day_start + timedelta(days=1)
    moment = now()
    if not day_start <= entry_at < day_end:
        raise ServiceError(f"Times must be on the event day, {fmt_date(event.event_date)}.",
                           "invalid")
    if entry_at > moment:
        raise ServiceError("The check-in time cannot be in the future.", "invalid")
    if exit_at is not None:
        if exit_at <= entry_at:
            raise ServiceError("The check-out must be after the check-in.", "invalid")
        if exit_at > moment:
            raise ServiceError("The check-out time cannot be in the future.", "invalid")
        if exit_at >= day_end:
            raise ServiceError(f"Times must be on the event day, {fmt_date(event.event_date)}.",
                               "invalid")
    else:
        if event.status == C.COMPLETED or moment > event.end_datetime:
            raise ServiceError("The event has ended, so a check-out time is required.", "invalid")
        if any(o.exit_at is None for o in others):
            raise ServiceError("The student is already inside on another visit. Only one visit "
                               "can be without a check-out.", "invalid")
    far = datetime.max
    for other in others:
        if entry_at < (other.exit_at or far) and (exit_at or far) > other.entry_at:
            raise ServiceError("This overlaps another visit ("
                               + _describe(other.entry_at, other.exit_at) + ").", "overlap")


def _after_change(registration, actor, summary: str, reason: str, action: str) -> None:
    """Audit log, the event's activity trail and a notice for the student."""
    from app.services import activity
    event, student = registration.event, registration.student
    attendance = registration.attendance
    if attendance is not None and attendance.visits:
        attendance.scanned_at = min(v.entry_at for v in attendance.visits)
    audit.record(actor, action, student,
                 f"Event #{event.id} '{event.title}': {summary}. Reason: {reason}")
    activity.log(event, actor, C.ACT_ATTENDANCE_EDITED, f"{student.name}: {summary}. {reason}")
    notify(student, f"The organizer corrected your attendance for '{event.title}': {summary}.",
           f"/student/registrations/{registration.id}")
    db.session.commit()


def edit_visit(visit, actor, entry_at, exit_at, reason: str) -> AttendanceVisit:
    registration = visit.attendance.registration
    _require_editor(registration, actor)
    reason = _clean_reason(reason)
    if entry_at == visit.entry_at and exit_at == visit.exit_at:
        raise ServiceError("Nothing was changed.", "no_changes")
    others = [v for v in visit.attendance.visits if v.id != visit.id]
    _check_times(registration.event, entry_at, exit_at, others)

    before = _describe(visit.entry_at, visit.exit_at)
    if exit_at is not None and visit.exit_at is None:   # a missing check-out is filled in
        visit.exit_method, visit.exit_by_id = "corrected", actor.id
    visit.entry_at, visit.exit_at = entry_at, exit_at
    visit.edited_at, visit.edited_by_id, visit.edit_reason = now(), actor.id, reason
    _after_change(registration, actor, f"visit changed from {before} to "
                  f"{_describe(entry_at, exit_at)}", reason, "attendance.visit_edited")
    return visit


def add_visit(registration, actor, entry_at, exit_at, reason: str) -> AttendanceVisit:
    """Record a visit the scanner missed (e.g. the student came in through
    another door). Creates the attendance record if the student had none."""
    _require_editor(registration, actor)
    reason = _clean_reason(reason)
    attendance = registration.attendance
    _check_times(registration.event, entry_at, exit_at,
                 list(attendance.visits) if attendance is not None else [])
    first = attendance is None
    if first:
        attendance = Attendance(
            registration_id=registration.id, event_id=registration.event_id,
            student_id=registration.student_id, scanned_by_id=actor.id, method="edited",
            scanned_at=entry_at)
        db.session.add(attendance)
    moment = now()
    visit = AttendanceVisit(
        attendance=attendance, entry_at=entry_at, exit_at=exit_at,
        entry_method="edited", entry_by_id=actor.id,
        exit_method="edited" if exit_at else None, exit_by_id=actor.id if exit_at else None,
        edited_at=moment, edited_by_id=actor.id, edit_reason=reason)
    db.session.add(visit)
    db.session.flush()
    if first:
        achievements.evaluate_student(registration.student)
    _after_change(registration, actor, f"visit added ({_describe(entry_at, exit_at)})",
                  reason, "attendance.visit_added")
    return visit


def remove_visit(visit, actor, reason: str) -> None:
    """Delete a visit that should not exist (e.g. a mistaken scan). Removing
    the only visit marks the student as not attended."""
    attendance = visit.attendance
    registration = attendance.registration
    _require_editor(registration, actor)
    reason = _clean_reason(reason)
    summary = f"visit removed ({_describe(visit.entry_at, visit.exit_at)})"
    attendance.visits.remove(visit)
    db.session.delete(visit)
    if not attendance.visits:
        db.session.delete(attendance)
        summary += "; now marked as not attended"
    db.session.flush()
    _after_change(registration, actor, summary, reason, "attendance.visit_removed")
