"""Event sessions: the schedule an event is proposed with and run by.

* The organizer lists sessions in the event form; the Department reviews them with
  the proposal (and in change requests once the event is live).
* On the day, the Logistics Team ticks each session: upcoming -> in progress
  -> done (or skipped). Actual times are recorded for planned-vs-actual.
* Live events: the organizer may adjust existing sessions directly (logged);
  adding or removing sessions needs a change request. The Department, the approver,
  may adjust, add or remove directly.
"""
from datetime import datetime

from app import constants as C
from app.extensions import db
from app.models import EventSession, User
from app.services import activity, audit
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import fmt_time, now

ROW_FIELDS = ("id", "title", "start", "end", "speaker", "location")


# ---------------------------------------------------------------------------
# Reading and validating rows
# ---------------------------------------------------------------------------
def rows_from_form(form) -> list[dict]:
    """Session rows from the editor (parallel ``session_*`` lists) or from a
    stored change request (``form["sessions"]``). Blank rows are dropped."""
    if hasattr(form, "getlist"):
        columns = {f: form.getlist(f"session_{f}") for f in ROW_FIELDS}
        count = max((len(v) for v in columns.values()), default=0)
        rows = [{f: (columns[f][i] if i < len(columns[f]) else "") for f in ROW_FIELDS}
                for i in range(count)]
    else:
        rows = list(form.get("sessions") or [])
    cleaned = []
    for row in rows:
        row = {f: str(row.get(f) or "").strip() for f in ROW_FIELDS}
        if any(row[f] for f in ROW_FIELDS if f != "id"):
            cleaned.append(row)
    return cleaned


def rows_from_event(event) -> list[dict]:
    return [{"id": str(s.id), "title": s.title, "start": s.start_time.strftime("%H:%M"),
             "end": s.end_time.strftime("%H:%M"), "speaker": s.speaker or "",
             "location": s.location or ""} for s in event.sessions]


def _time(value):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        return None


def validate_rows(rows: list[dict], event_start=None, event_end=None) -> tuple[list[dict], list[str]]:
    """Check session rows. Returns ``(clean_rows, errors)``; clean rows carry
    real ``time`` values and are sorted by start time."""
    errors: list[str] = []
    if len(rows) > C.MAX_SESSIONS:
        return [], [f"An event can have at most {C.MAX_SESSIONS} sessions."]
    clean = []
    for number, row in enumerate(rows, 1):
        title = row["title"]
        start, end = _time(row["start"]), _time(row["end"])
        label = f"Session {number}" + (f" ('{title}')" if title else "")
        if not 2 <= len(title) <= 160:
            errors.append(f"{label}: the title must be 2 to 160 characters.")
        if start is None or end is None:
            errors.append(f"{label}: enter a valid start and end time.")
            continue
        if end <= start:
            errors.append(f"{label}: the end time must be after the start time.")
            continue
        if event_start and event_end and (start < event_start or end > event_end):
            errors.append(f"{label}: must fall within the event time "
                          f"({fmt_time(event_start)} to {fmt_time(event_end)}).")
        if len(row["speaker"]) > 120 or len(row["location"]) > 120:
            errors.append(f"{label}: speaker and room are limited to 120 characters.")
        clean.append({"id": int(row["id"]) if row["id"].isdigit() else None,
                      "title": title, "start": start, "end": end,
                      "speaker": row["speaker"] or None, "location": row["location"] or None})
    clean.sort(key=lambda r: (r["start"], r["end"]))
    for before, after in zip(clean, clean[1:], strict=False):   # neighbouring pairs
        if after["start"] < before["end"]:
            errors.append(f"'{before['title']}' and '{after['title']}' overlap. "
                          "Sessions must not overlap.")
    return clean, errors


def readable(rows) -> str:
    """One line per session, for before/after comparisons.
    Accepts clean rows (``time`` values) or raw rows (strings)."""
    lines = []
    for r in rows:
        start, end = r["start"], r["end"]
        start = start.strftime("%H:%M") if hasattr(start, "strftime") else start
        end = end.strftime("%H:%M") if hasattr(end, "strftime") else end
        extra = " · ".join(x for x in (r.get("speaker"), r.get("location")) if x)
        lines.append(f"{start}-{end} {r['title']}" + (f" ({extra})" if extra else ""))
    return "\n".join(sorted(lines)) or "-"


# ---------------------------------------------------------------------------
# Writing sessions
# ---------------------------------------------------------------------------
def sync_sessions(event, clean_rows: list[dict], allow_add_remove: bool = True) -> bool:
    """Make ``event.sessions`` match ``clean_rows`` (matched by id).
    Does not commit. Returns True if anything changed."""
    existing = {s.id: s for s in event.sessions}
    keep = {r["id"] for r in clean_rows if r["id"] is not None}
    unknown = keep - existing.keys()
    if unknown:
        raise ServiceError("The schedule contains a session from another event.", "invalid")
    removed = [s for sid, s in existing.items() if sid not in keep]
    added = [r for r in clean_rows if r["id"] is None]
    if (removed or added) and not allow_add_remove:
        raise ServiceError("Adding or removing sessions on a live event needs Department "
                           "approval. Use Request changes.", "needs_approval")
    started = [s.title for s in removed if s.status != C.SESSION_UPCOMING]
    if started:
        raise ServiceError("Sessions that have started cannot be removed: "
                           + ", ".join(started) + ".", "invalid")

    changed = bool(removed or added)
    for session in removed:
        event.sessions.remove(session)
    for row in clean_rows:
        values = dict(title=row["title"], start_time=row["start"], end_time=row["end"],
                      speaker=row["speaker"], location=row["location"])
        if row["id"] is None:
            event.sessions.append(EventSession(**values))
            continue
        session = existing[row["id"]]
        for key, value in values.items():
            if getattr(session, key) != value:
                setattr(session, key, value)
                changed = True
    return changed


def ensure_default_session(event) -> None:
    """An event submitted without a schedule gets one session spanning it."""
    if not event.sessions:
        event.sessions.append(EventSession(title=C.DEFAULT_SESSION_TITLE,
                                           start_time=event.start_time,
                                           end_time=event.end_time))


def can_adjust_live(event, actor) -> bool:
    is_owner = actor.role == C.ORGANIZER and event.organizer_id == actor.id
    return (is_owner or actor.role == C.FACULTY) and \
        event.status in C.CHANGE_REQUEST_EVENT_STATUSES


def update_live_schedule(event, actor, form) -> bool:
    """Direct schedule adjustment on an approved/published event."""
    if not can_adjust_live(event, actor):
        raise ServiceError("You cannot adjust this event's schedule.", "forbidden")
    clean, errors = validate_rows(rows_from_form(form), event.start_time, event.end_time)
    if errors:
        raise ServiceError(" ".join(errors), "invalid")
    if not clean:
        raise ServiceError("An event needs at least one session.", "invalid")
    before = readable(rows_from_event(event))
    changed = sync_sessions(event, clean, allow_add_remove=actor.role == C.FACULTY)
    if not changed:
        db.session.rollback()
        return False
    db.session.flush()
    after = readable(rows_from_event(event))
    audit.record(actor, "event.schedule_changed",
                 reason=f"Event #{event.id} '{event.title}':\n{before}\n->\n{after}")
    activity.log(event, actor, C.ACT_SCHEDULE_ADJUSTED)
    message = f"Schedule of '{event.title}' adjusted by {actor.name}."
    if actor.role == C.FACULTY:
        notify(event.organizer, message, f"/organizer/events/{event.id}?tab=schedule")
    else:
        for faculty in User.query.filter_by(role=C.FACULTY, account_status=C.ACCOUNT_ACTIVE).all():
            notify(faculty, message, f"/department/events/{event.id}/report")
    db.session.commit()
    return True


# ---------------------------------------------------------------------------
# Event-day progress (Logistics)
# ---------------------------------------------------------------------------
def can_tick(event, actor) -> bool:
    return (actor.role == C.LOGISTICS and event.status == C.PUBLISHED
            and now().date() >= event.event_date)


def set_status(session, target: str, actor) -> EventSession:
    event = session.event
    if actor.role != C.LOGISTICS:
        raise ServiceError("Only the Logistics Team updates session progress.", "forbidden")
    if event.status != C.PUBLISHED:
        raise ServiceError("Session progress is tracked for published events only.",
                           "invalid_state")
    if now().date() < event.event_date:
        raise ServiceError("Sessions can be updated from the day of the event.", "invalid_state")
    if target not in C.SESSION_TRANSITIONS.get(session.status, ()):
        raise ServiceError(f"A session that is {session.status_label.lower()} cannot become "
                           f"{C.SESSION_LABELS.get(target, target).lower()}.", "invalid_state")

    moment = now()
    if target == C.SESSION_IN_PROGRESS:
        session.actual_start = session.actual_start if session.status == C.SESSION_DONE \
            else moment
        session.actual_end = None
    elif target == C.SESSION_DONE:
        session.actual_end = moment
    elif target == C.SESSION_UPCOMING:
        session.actual_start = session.actual_end = None
    elif target == C.SESSION_SKIPPED:
        session.actual_end = None

    previous = session.status_label
    session.status = target
    session.updated_by_id = actor.id
    audit.record(actor, "session.status_changed",
                 reason=f"Event #{event.id} '{event.title}': '{session.title}' "
                        f"{previous} -> {session.status_label}")
    db.session.commit()
    return session


def unfinished_titles(event) -> list[str]:
    return [s.title for s in event.sessions if not s.is_finished]
