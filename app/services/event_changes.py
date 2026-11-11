"""Department-approved changes to approved or published events.

Flow::

    organizer edits a live event ──> pending change request (event untouched)
        ├── faculty approve  ──> changed fields updated in place, people notified
        ├── faculty reject   ──> event untouched, organizer sees the remarks
        └── organizer withdraws

Only the event's own fields change on approval. Registrations, QR tickets,
attendance, logistics tasks, volunteers, documents and announcements are
separate rows linked by ``event_id``; they are never deleted or recreated.
"""
from datetime import date, datetime

from app import constants as C
from app.extensions import db
from app.models import Club, EventChangeRequest, Registration, User
from app.services import activity, audit
from app.services import events as event_service
from app.services import sessions as session_service
from app.services.accounts import managed_account
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import fmt_date, fmt_datetime, fmt_time, now

# Plain event columns; the schedule ("sessions") is a list handled separately.
FIELDS = tuple(f for f in C.EVENT_FIELD_LABELS if f != "sessions")


# ---------------------------------------------------------------------------
# Comparing old and new values
# ---------------------------------------------------------------------------
def _clean(form) -> dict:
    """Keep only the editable fields, as stripped strings, plus the schedule."""
    proposed = {field: str(form.get(field) or "").strip() for field in FIELDS}
    proposed["sessions"] = session_service.rows_from_form(form)
    return proposed


def _readable(field: str, value: str) -> str:
    """Turn a raw form value into what a person expects to read."""
    if not value:
        return "-"
    try:
        if field == "club_id":
            club = db.session.get(Club, int(value))
            return club.name if club else value
        if field == "event_date":
            return fmt_date(date.fromisoformat(value))
        if field in ("start_time", "end_time"):
            return fmt_time(datetime.strptime(value, "%H:%M").time())
        if field == "registration_deadline":
            return fmt_datetime(datetime.strptime(value, "%Y-%m-%dT%H:%M"))
    except ValueError:
        pass
    return value


def compute_changes(event, proposed: dict) -> dict:
    """``{field: [old, new]}`` for every field whose value differs."""
    current = event_service.event_form_values(event)
    changes = {
        field: [_readable(field, current[field]), _readable(field, proposed[field])]
        for field in FIELDS
        if current[field].strip() != proposed[field]
    }
    # Requests made before schedules existed carry no "sessions": leave them alone.
    if "sessions" in proposed:
        old = session_service.readable(session_service.rows_from_event(event))
        new = session_service.readable(proposed["sessions"])
        if old != new:
            changes["sessions"] = [old, new]
    return changes


def validate(event, form) -> tuple[dict, dict]:
    """Validate a proposed edit. Returns ``(clean_data, errors)``."""
    data, errors = event_service.parse_event_form(form)
    if not errors:
        errors.update(event_service.live_edit_errors(event, data))
    has_schedule = hasattr(form, "getlist") or "sessions" in form
    if has_schedule:
        clean, problems = session_service.validate_rows(
            session_service.rows_from_form(form), data.get("start_time"), data.get("end_time"))
        if not clean and event.sessions:
            problems.append("An event needs at least one session.")
        if problems:
            errors["sessions"] = " ".join(problems)
        data["sessions"] = clean
    return data, errors


# ---------------------------------------------------------------------------
# Organizer actions
# ---------------------------------------------------------------------------
def submit_change_request(event, actor, form, new_image=None, note=None) -> EventChangeRequest:
    """Create the event's pending change request, or update it if one exists.

    ``form`` must already have passed :func:`validate`.
    """
    if not event_service.can_request_change(event, actor):
        raise ServiceError("Only the organizer of an approved or published event can "
                           "request changes to it.", "forbidden")
    proposed = _clean(form)
    changes = compute_changes(event, proposed)
    pending = event.pending_change_request
    if not changes and not new_image and not (pending and pending.new_image):
        raise ServiceError("Nothing was changed, so there is nothing to send for approval.",
                           "no_changes")

    note = (note or "").strip()[:1000] or None
    if pending is None:
        pending = EventChangeRequest(event=event, requested_by_id=actor.id,
                                     proposed=proposed, changes=changes, note=note,
                                     new_image=new_image)
        db.session.add(pending)
        verb = "requested"
    else:
        pending.proposed = proposed
        pending.changes = changes
        pending.note = note
        if new_image:
            pending.new_image = new_image
        verb = "updated"

    labels = ", ".join(pending.changed_labels)
    audit.record(actor, "event.change_requested", reason=f"Event #{event.id} '{event.title}': {labels}")
    activity.log(event, actor,
                 C.ACT_CHANGE_REQUESTED if verb == "requested" else C.ACT_CHANGE_UPDATED, labels)
    for faculty in User.query.filter_by(role=C.FACULTY, account_status=C.ACCOUNT_ACTIVE).all():
        notify(faculty, f"Change {verb} for '{event.title}': {labels}",
               "/department/proposals")
    db.session.commit()
    return pending


def withdraw_change_request(request_, actor) -> None:
    event = request_.event
    if actor.role != C.ORGANIZER or event.organizer_id != actor.id:
        raise ServiceError("You cannot withdraw this change request.", "forbidden")
    if request_.status != C.CR_PENDING:
        raise ServiceError("Only a pending change request can be withdrawn.", "invalid_state")
    request_.status = C.CR_WITHDRAWN
    audit.record(actor, "event.change_withdrawn", reason=f"Event #{event.id} '{event.title}'")
    activity.notify_reviewers_of_withdrawal(event, C.REVIEW_CHANGE)
    activity.log(event, actor, C.ACT_CHANGE_WITHDRAWN)
    db.session.commit()


# ---------------------------------------------------------------------------
# Department decisions
# ---------------------------------------------------------------------------
def _require_reviewable(request_, actor) -> None:
    if actor.role != C.FACULTY:
        raise ServiceError("Only the Department can approve or reject event changes.", "forbidden")
    if request_.status != C.CR_PENDING:
        raise ServiceError("This change request has already been decided.", "invalid_state")
    if request_.event.status not in C.CHANGE_REQUEST_EVENT_STATUSES:
        raise ServiceError("The event is no longer approved or published, so this change "
                           "cannot be applied. Reject it instead.", "invalid_state")


def approve_change_request(request_, actor, remarks: str | None = None):
    """Apply the proposed values to the live event, in place."""
    _require_reviewable(request_, actor)
    event = request_.event

    # Re-check now: time has passed and registrations may have grown since
    # the request was made (e.g. the new date may now be in the past).
    data, errors = validate(event, request_.proposed)
    if errors:
        raise ServiceError("This change can no longer be applied: "
                           + " ".join(dict.fromkeys(errors.values())), "invalid_change")

    changes = compute_changes(event, dict(request_.proposed))
    try:
        for field in changes:
            if field != "sessions":
                setattr(event, field, data[field])
        if "sessions" in changes:
            session_service.sync_sessions(event, data["sessions"], allow_add_remove=True)
    except ServiceError:
        db.session.rollback()
        raise
    if request_.new_image:
        event.image = request_.new_image

    request_.changes = changes          # freeze what was actually applied
    request_.status = C.CR_APPROVED
    request_.reviewed_by_id = actor.id
    request_.reviewed_at = now()
    request_.faculty_remarks = (remarks or "").strip()[:1000] or None

    labels = ", ".join(request_.changed_labels) or "no fields"
    audit.record(actor, "event.change_approved", reason=f"Event #{event.id} '{event.title}': {labels}")
    activity.log(event, actor, C.ACT_CHANGE_APPROVED, request_.faculty_remarks)
    notify(event.organizer,
           f"Your changes to '{event.title}' were approved by {actor.name} and are now live.",
           f"/organizer/events/{event.id}")

    if changes and event.status == C.PUBLISHED:
        details = []
        for field in ("venue", "event_date", "start_time", "end_time"):
            if field in changes:
                details.append(f"{C.EVENT_FIELD_LABELS[field]}: {changes[field][1]}")
        summary = "; ".join(details) or labels
        students = (User.query.join(Registration, Registration.student_id == User.id)
                    .filter(Registration.event_id == event.id,
                            Registration.status == C.REG_CONFIRMED).all())
        for student in students:
            notify(student, f"'{event.title}' was updated ({summary}). Your registration "
                   "and QR ticket are still valid.", f"/events/{event.id}")

    if any(field in changes for field in C.EVENT_LOGISTICS_FIELDS):
        notify(managed_account(C.LOGISTICS),
               f"'{event.title}' changed: {labels}. Please check the checklist.",
               f"/logistics/events/{event.id}")

    db.session.commit()
    return event


def reject_change_request(request_, actor, remarks: str) -> None:
    _require_reviewable(request_, actor)
    remarks = (remarks or "").strip()
    if not remarks:
        raise ServiceError("Please add remarks explaining why the change was rejected.",
                           "remarks_required")
    event = request_.event
    request_.status = C.CR_REJECTED
    request_.reviewed_by_id = actor.id
    request_.reviewed_at = now()
    request_.faculty_remarks = remarks[:1000]
    audit.record(actor, "event.change_rejected", reason=f"Event #{event.id} '{event.title}': {remarks}")
    activity.log(event, actor, C.ACT_CHANGE_REJECTED, remarks)
    notify(event.organizer, f"Your changes to '{event.title}' were rejected by {actor.name}. "
           "The event is unchanged; see the Department remarks.", f"/organizer/events/{event.id}")
    db.session.commit()


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
def pending_requests():
    return (EventChangeRequest.query.filter_by(status=C.CR_PENDING)
            .order_by(EventChangeRequest.created_at.asc()).all())


def proposed_clashes(request_) -> list:
    """Venue/time clashes the event would have if this request were approved."""
    data, _errors = event_service.parse_event_form(request_.proposed)
    return event_service.find_clashes(data.get("venue"), data.get("event_date"),
                                      data.get("start_time"), data.get("end_time"),
                                      exclude_event_id=request_.event_id)
