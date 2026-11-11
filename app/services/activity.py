"""The activity trail: one timeline per event.

Every step of the Department's review is written down here: a proposal,
a change request or a certificate design being submitted, opened for
review, approved or sent back. The Organizer and the Department both see
the timeline, and the Organizer is told as each step happens.

``log`` only adds the entry to the current session; the caller commits, so
an action and its trail entry are saved together (or not at all).
"""
from app import constants as C
from app.extensions import db
from app.models import EventActivity, User
from app.services.notifications import notify

_OPENED_MESSAGE = {
    C.REVIEW_PROPOSAL: "Your proposal '{title}' is now under review by {name} (Department).",
    C.REVIEW_CHANGE: "Your requested changes to '{title}' are now under review by {name} "
                     "(Department).",
    C.REVIEW_TEMPLATE: "The certificate design for '{title}' is now under review by {name} "
                       "(Department).",
}
_WITHDRAWN_MESSAGE = {
    C.REVIEW_PROPOSAL: "The proposal '{title}' was withdrawn by the organizer while you were "
                       "reviewing it.",
    C.REVIEW_CHANGE: "The requested changes to '{title}' were withdrawn by the organizer while "
                     "you were reviewing them.",
}


def log(event, actor, action: str, note: str | None = None) -> EventActivity:
    """Add one entry to ``event``'s trail (the caller commits)."""
    entry = EventActivity(
        event_id=event.id, actor_id=actor.id if actor is not None else None,
        action=action, note=(note or "").strip()[:1000] or None,
    )
    db.session.add(entry)
    return entry


def timeline(event, limit: int = 100) -> list[EventActivity]:
    """Newest first."""
    return (EventActivity.query.filter_by(event_id=event.id)
            .order_by(EventActivity.id.desc()).limit(limit).all())


def _latest(event, actions):
    return (EventActivity.query
            .filter(EventActivity.event_id == event.id, EventActivity.action.in_(actions))
            .order_by(EventActivity.id.desc()).first())


def _opened_since_last_submission(event, kind: str):
    """Query of the 'opened for review' entries of the current round of review."""
    opened, submissions, _decisions = C.REVIEW_KINDS[kind]
    query = EventActivity.query.filter_by(event_id=event.id, action=opened)
    last_submission = _latest(event, submissions)
    if last_submission is not None:
        query = query.filter(EventActivity.id > last_submission.id)
    return query


def under_review(event, kind: str = C.REVIEW_PROPOSAL):
    """The entry of whoever first opened the current submission, or ``None``
    while nobody in the Department has looked at it yet."""
    return _opened_since_last_submission(event, kind).order_by(EventActivity.id).first()


def mark_review_opened(event, reviewer, kind: str = C.REVIEW_PROPOSAL) -> bool:
    """Record that ``reviewer`` opened something that is waiting for review
    and tell the Organizer. Happens once per reviewer per submission, however
    often the page is opened. Returns True when it was recorded now."""
    if reviewer.role != C.FACULTY:
        return False
    if _opened_since_last_submission(event, kind).filter_by(actor_id=reviewer.id).first():
        return False
    log(event, reviewer, C.REVIEW_KINDS[kind][0])
    notify(event.organizer,
           _OPENED_MESSAGE[kind].format(title=event.title, name=reviewer.name),
           f"/organizer/events/{event.id}?tab=activity")
    db.session.commit()
    return True


def notify_reviewers_of_withdrawal(event, kind: str) -> None:
    """Tell everyone who had opened the current submission that the Organizer
    took it back. Call before logging the withdrawal (the caller commits)."""
    reviewer_ids = {entry.actor_id for entry in _opened_since_last_submission(event, kind)}
    for reviewer in User.query.filter(User.id.in_(reviewer_ids)).all() if reviewer_ids else []:
        notify(reviewer, _WITHDRAWN_MESSAGE[kind].format(title=event.title),
               "/department/proposals")


def unread_remarks(event):
    """The latest Department decision that came with remarks and that the
    Organizer has not opened yet, or ``None``."""
    decision = (EventActivity.query
                .filter(EventActivity.event_id == event.id,
                        EventActivity.action.in_(C.DECISION_ACTIONS),
                        EventActivity.note.isnot(None))
                .order_by(EventActivity.id.desc()).first())
    if decision is None:
        return None
    seen = (EventActivity.query
            .filter(EventActivity.event_id == event.id,
                    EventActivity.action == C.ACT_REMARKS_SEEN,
                    EventActivity.id > decision.id).first())
    return None if seen else decision


def mark_remarks_seen(event, organizer) -> bool:
    """Read receipt: the Organizer opened the event after the Department left
    remarks. Recorded once per decision. Returns True when recorded now."""
    if organizer.role != C.ORGANIZER or event.organizer_id != organizer.id:
        return False
    if unread_remarks(event) is None:
        return False
    log(event, organizer, C.ACT_REMARKS_SEEN)
    db.session.commit()
    return True
