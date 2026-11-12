"""Event feedback: students who attended rate the event once it is over.

* Only students with recorded attendance can give feedback, once per event,
  after the event has ended. Submitted feedback is final.
* The Organizer sees averages and comments without names; the Department
  also sees who wrote each one.
* ``Event.feedback_required`` (on for new events) makes feedback a condition
  for downloading the certificate. The Organizer can switch it off.
"""
from app import constants as C
from app.extensions import db
from app.models import EventFeedback, Registration
from app.services import audit
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import now


def _attended_registration(student, event):
    registration = Registration.query.filter_by(student_id=student.id, event_id=event.id,
                                                status=C.REG_CONFIRMED).first()
    return registration if registration is not None and registration.attendance else None


def existing(student, event):
    return EventFeedback.query.filter_by(student_id=student.id, event_id=event.id).first()


def cannot_give_reason(student, event) -> str | None:
    """Why ``student`` cannot give feedback for ``event`` now, or None."""
    if student.role != C.STUDENT:
        return "Only students give event feedback."
    if event.status not in (C.PUBLISHED, C.COMPLETED):
        return "Feedback is not open for this event."
    if event.status != C.COMPLETED and now() < event.end_datetime:
        return "Feedback opens when the event ends."
    if _attended_registration(student, event) is None:
        return "Only students who attended the event can give feedback."
    if existing(student, event) is not None:
        return "You have already given feedback for this event. Thank you!"
    return None


def parse_form(form) -> tuple[dict, dict]:
    """Return ``(data, errors)`` from the submitted feedback form."""
    data, errors = {}, {}
    for key, label in C.FEEDBACK_QUESTIONS:
        raw = (form.get(key) or "").strip()
        if raw == "na" and key in C.FEEDBACK_OPTIONAL:
            data[key] = None
            continue
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value not in C.FEEDBACK_SCALE:
            errors[key] = f"Rate '{label}' from 1 to 5."
        data[key] = value
    comment = (form.get("comment") or "").strip()
    if len(comment) > C.FEEDBACK_MAX_COMMENT:
        errors["comment"] = f"Keep the comment under {C.FEEDBACK_MAX_COMMENT} characters."
    data["comment"] = comment or None
    return data, errors


def submit(student, event, form) -> EventFeedback:
    reason = cannot_give_reason(student, event)
    if reason:
        raise ServiceError(reason, "not_allowed")
    data, errors = parse_form(form)
    if errors:
        raise ServiceError(" ".join(errors.values()), "validation")
    feedback = EventFeedback(
        event_id=event.id, student_id=student.id, comment=data["comment"],
        **{f"rating_{key}": data[key] for key, _label in C.FEEDBACK_QUESTIONS})
    db.session.add(feedback)
    db.session.commit()
    return feedback


def certificate_blocked(certificate) -> bool:
    """True when this certificate can only be downloaded after feedback."""
    event = certificate.event
    return bool(event.feedback_required) and existing(certificate.student, event) is None


def set_required(event, actor, required: bool) -> None:
    if actor.role != C.ORGANIZER or event.organizer_id != actor.id:
        raise ServiceError("Only the event's organizer can change this setting.", "forbidden")
    if bool(event.feedback_required) == bool(required):
        return
    event.feedback_required = bool(required)
    audit.record(actor, "event.feedback_required" if required else "event.feedback_optional",
                 reason=f"Event #{event.id} '{event.title}'")
    db.session.commit()


def invite_attendees(event) -> int:
    """Ask every attendee for feedback (called when the event is completed).
    The caller commits."""
    registrations = (Registration.query.filter_by(event_id=event.id, status=C.REG_CONFIRMED)
                     .all())
    sent = 0
    for registration in registrations:
        if registration.attendance is None or existing(registration.student, event):
            continue
        extra = " It is needed to download your certificate." if event.feedback_required else ""
        notify(registration.student,
               f"How was '{event.title}'? Please share your feedback.{extra}",
               f"/student/events/{event.id}/feedback")
        sent += 1
    return sent


def summary(event) -> dict:
    """Averages, distribution, response rate and comments for one event."""
    items = EventFeedback.query.filter_by(event_id=event.id) \
        .order_by(EventFeedback.id.desc()).all()
    attended = (Registration.query.filter_by(event_id=event.id, status=C.REG_CONFIRMED)
                .filter(Registration.attendance.has()).count())
    averages = {}
    for key, _label in C.FEEDBACK_QUESTIONS:
        values = [f.rating(key) for f in items if f.rating(key) is not None]
        averages[key] = round(sum(values) / len(values), 1) if values else None
    overall_values = [f.overall_exact for f in items]
    distribution = dict.fromkeys(C.FEEDBACK_SCALE, 0)
    for value in overall_values:
        distribution[max(1, min(5, int(value + 0.5)))] += 1
    return {
        "items": items,
        "count": len(items),
        "attended": attended,
        "response_rate": round(len(items) * 100 / attended) if attended else 0,
        "averages": averages,
        "overall": round(sum(overall_values) / len(overall_values), 1) if items else None,
        "distribution": distribution,
        "comments": [f for f in items if f.comment],
    }


def average_for(event):
    """Overall average rating for one event (None without feedback)."""
    items = EventFeedback.query.filter_by(event_id=event.id).all()
    return round(sum(f.overall_exact for f in items) / len(items), 1) if items else None
