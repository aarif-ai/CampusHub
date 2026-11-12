"""Student queries: a student writes to the Organizing Committee, the
Organizer replies, and the Department watches over every conversation.

Who may do what
---------------
* **Student** (verified or not): raise a query at any time, reply in their
  own threads, mark them resolved, report a thread to the Department.
* **Organizer**: read and answer every query, mark it resolved, report it.
* **Department**: read everything but never reply. It can warn either side,
  suspend a conversation (read-only for both sides), restore it, and block
  a student from raising new queries.

Nothing is ever deleted: the threads are the Department's oversight record.
"""
import uuid
from datetime import timedelta
from pathlib import Path

from flask import current_app
from PIL import Image, UnidentifiedImageError
from sqlalchemy import or_

from app import constants as C
from app.extensions import db
from app.models import (
    Certificate, Event, QueryMessage, QueryModeration, Registration, StudentQuery, User,
)
from app.services import audit
from app.services.errors import ServiceError
from app.services.notifications import notify
from app.utils import now


# ---------------------------------------------------------------------------
# People and permissions
# ---------------------------------------------------------------------------
def _organizer():
    return User.query.filter_by(role=C.ORGANIZER).first()


def _department():
    return User.query.filter_by(role=C.FACULTY, account_status=C.ACCOUNT_ACTIVE).all()


def can_view(query: StudentQuery, user) -> bool:
    if user.role == C.STUDENT:
        return query.student_id == user.id
    return user.role in (C.ORGANIZER, C.FACULTY)


def can_reply(query: StudentQuery, user) -> bool:
    """The student who owns the thread and the Organizer may write in it,
    unless the Department suspended it. The Department never replies."""
    if query.is_suspended:
        return False
    return (user.role == C.STUDENT and query.student_id == user.id) or user.role == C.ORGANIZER


def link_for(query: StudentQuery, user) -> str:
    area = {C.STUDENT: "student", C.ORGANIZER: "organizer", C.FACULTY: "department"}[user.role]
    return f"/{area}/queries/{query.id}"


def cannot_raise_reason(student) -> str | None:
    """Why ``student`` cannot raise a new query right now, or None if they can."""
    if student.role != C.STUDENT:
        return "Only students can raise a query."
    if student.queries_blocked_at is not None:
        return ("The Department has stopped you from raising new queries. "
                "Your existing conversations are still available.")
    since = now() - timedelta(hours=24)
    recent = StudentQuery.query.filter(StudentQuery.student_id == student.id,
                                       StudentQuery.created_at >= since).count()
    if recent >= C.QUERY_MAX_PER_DAY:
        return (f"You can raise at most {C.QUERY_MAX_PER_DAY} queries in 24 hours. "
                "Please continue in one of your existing queries.")
    return None


def linkable_events(student) -> list[Event]:
    """Events the student can attach a query to: the ones they registered for."""
    return (Event.query.join(Registration, Registration.event_id == Event.id)
            .filter(Registration.student_id == student.id)
            .order_by(Event.event_date.desc()).all())


# ---------------------------------------------------------------------------
# Attachments (private folder, one image or PDF per message)
# ---------------------------------------------------------------------------
def attachment_directory() -> Path:
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / "query-attachments"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def attachment_path(message: QueryMessage) -> Path | None:
    if not message.attachment_file:
        return None
    path = attachment_directory() / message.attachment_file
    return path if path.is_file() else None


def _save_attachment(file_storage) -> tuple[str, str] | tuple[None, None]:
    """Validate and store an upload. Returns ``(stored name, original name)``."""
    if file_storage is None or not file_storage.filename:
        return None, None
    original = file_storage.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
    extension = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if extension not in C.QUERY_ATTACHMENT_EXTENSIONS:
        raise ServiceError("Attach an image (PNG, JPG, WEBP) or a PDF.", "validation")
    data = file_storage.read()
    if not data:
        raise ServiceError("The attached file is empty.", "validation")
    if len(data) > C.QUERY_ATTACHMENT_MB * 1024 * 1024:
        raise ServiceError(f"The attachment can be at most {C.QUERY_ATTACHMENT_MB} MB.",
                           "validation")
    if extension == "pdf":
        if not data.startswith(b"%PDF-"):
            raise ServiceError("This file does not look like a real PDF.", "validation")
    else:
        from io import BytesIO
        try:
            Image.open(BytesIO(data)).verify()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
            raise ServiceError("This file does not look like a real image.", "validation")
    stored = f"{uuid.uuid4().hex}.{extension}"
    (attachment_directory() / stored).write_bytes(data)
    return stored, original


def _clean_body(body: str | None) -> str:
    body = (body or "").strip()
    if len(body) < 2:
        raise ServiceError("Please write your message.", "validation")
    if len(body) > C.QUERY_MAX_MESSAGE_CHARS:
        raise ServiceError(f"Messages can be at most {C.QUERY_MAX_MESSAGE_CHARS} characters.",
                           "validation")
    return body


# ---------------------------------------------------------------------------
# Student and Organizer actions
# ---------------------------------------------------------------------------
def create_query(student, subject: str, category: str, body: str, event_id=None,
                 attachment=None) -> StudentQuery:
    reason = cannot_raise_reason(student)
    if reason:
        raise ServiceError(reason, "forbidden")
    subject = (subject or "").strip()
    if not 4 <= len(subject) <= 160:
        raise ServiceError("Give your query a short subject (4 to 160 characters).", "validation")
    if category not in C.QUERY_CATEGORIES:
        raise ServiceError("Choose what your query is about.", "validation")
    body = _clean_body(body)
    event = None
    if event_id:
        event = next((e for e in linkable_events(student) if e.id == event_id), None)
        if event is None:
            raise ServiceError("You can only link a query to an event you registered for.",
                               "validation")
    stored, original = _save_attachment(attachment)

    moment = now()
    query = StudentQuery(
        code=f"Q-TMP-{uuid.uuid4().hex[:10]}", student_id=student.id,
        event_id=event.id if event else None, category=category, subject=subject,
        status=C.QUERY_OPEN, created_at=moment, last_message_at=moment, awaiting_since=moment,
        organizer_unread=True, student_unread=False,
    )
    db.session.add(query)
    db.session.flush()
    query.code = f"Q-{moment.year}-{query.id:04d}"      # e.g. Q-2026-0042
    db.session.add(QueryMessage(query_id=query.id, author_id=student.id, body=body,
                                attachment_file=stored, attachment_name=original,
                                created_at=moment))
    organizer = _organizer()
    if organizer is not None:
        notify(organizer, f"New query {query.code} from {student.name}: {subject}",
               f"/organizer/queries/{query.id}")
    db.session.commit()
    return query


def awaiting_organizer_answer(query: StudentQuery) -> bool:
    """True while the student's latest message has no reply from the Organizer
    (including a new query nobody has answered yet)."""
    last = query.messages[-1] if query.messages else None
    return last is not None and last.author.role != C.ORGANIZER


def post_message(query: StudentQuery, author, body: str, attachment=None,
                 resolve_after: bool = False) -> QueryMessage:
    """Add a message. With ``resolve_after`` the Organizer answers and closes
    the query in one step (one notification for the student)."""
    if query.is_suspended:
        raise ServiceError("This conversation was suspended by the Department, so no new "
                           "messages can be added.", "suspended")
    if not can_reply(query, author):
        raise ServiceError("You cannot reply in this conversation.", "forbidden")
    body = _clean_body(body)
    stored, original = _save_attachment(attachment)
    moment = now()
    message = QueryMessage(query_id=query.id, author_id=author.id, body=body,
                           attachment_file=stored, attachment_name=original, created_at=moment)
    db.session.add(message)
    query.last_message_at = moment
    query.resolved_at = None
    if author.role == C.ORGANIZER:
        query.status = C.QUERY_RESOLVED if resolve_after else C.QUERY_ANSWERED
        query.resolved_at = moment if resolve_after else None
        query.first_response_at = query.first_response_at or moment
        query.awaiting_since = None
        query.student_unread, query.organizer_unread = True, False
        notify(query.student,
               f"The Organizing Committee replied to your query {query.code}"
               + (" and marked it resolved." if resolve_after else "."),
               f"/student/queries/{query.id}")
    else:
        query.status = C.QUERY_OPEN            # a reply from the student reopens it
        query.awaiting_since = query.awaiting_since or moment
        query.organizer_unread, query.student_unread = True, False
        organizer = _organizer()
        if organizer is not None:
            notify(organizer, f"{author.name} replied in query {query.code}.",
                   f"/organizer/queries/{query.id}")
    db.session.commit()
    return message


def resolve(query: StudentQuery, actor) -> None:
    if not can_reply(query, actor):
        raise ServiceError("You cannot change this conversation.", "forbidden")
    if query.status == C.QUERY_RESOLVED:
        raise ServiceError("This query is already resolved.", "invalid_state")
    if actor.role == C.ORGANIZER and awaiting_organizer_answer(query):
        # The student must never see "Resolved" on a message nobody answered.
        raise ServiceError("Reply to the student's latest message before marking the query "
                           "resolved. Use Send and mark resolved to do both at once.",
                           "reply_required")
    query.status = C.QUERY_RESOLVED
    query.resolved_at = now()
    query.awaiting_since = None
    if actor.role == C.ORGANIZER:
        query.student_unread = True
        notify(query.student, f"Your query {query.code} was marked resolved. Reply in it if "
               "you still need help.", f"/student/queries/{query.id}")
    else:
        query.organizer_unread = False
    db.session.commit()


def mark_read(query: StudentQuery, user) -> None:
    """Clear the 'new reply' marker for whoever opened the thread."""
    if user.role == C.STUDENT and query.student_id == user.id and query.student_unread:
        query.student_unread = False
        db.session.commit()
    elif user.role == C.ORGANIZER and query.organizer_unread:
        query.organizer_unread = False
        db.session.commit()


def report(query: StudentQuery, actor, reason: str) -> None:
    """Either side can flag a conversation for the Department."""
    is_party = (actor.role == C.STUDENT and query.student_id == actor.id) \
        or actor.role == C.ORGANIZER
    if not is_party:
        raise ServiceError("You cannot report this conversation.", "forbidden")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Please say briefly what is wrong.", "validation")
    if query.is_reported:
        raise ServiceError("This conversation is already with the Department.", "invalid_state")
    other = _organizer() if actor.role == C.STUDENT else query.student
    query.reported_at = now()
    db.session.add(QueryModeration(query_id=query.id, actor_id=actor.id,
                                   target_id=other.id if other else None,
                                   action=C.MOD_REPORTED, reason=reason[:1000]))
    for member in _department():
        notify(member, f"Query {query.code} was reported by {actor.name} ({actor.role_label}).",
               f"/department/queries/{query.id}")
    db.session.commit()


# ---------------------------------------------------------------------------
# Department moderation
# ---------------------------------------------------------------------------
def _require_department(actor) -> None:
    if actor.role != C.FACULTY:
        raise ServiceError("Only the Department moderates conversations.", "forbidden")


def _required_reason(reason: str | None) -> str:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Please give a reason.", "reason_required")
    return reason[:1000]


def _targets(query: StudentQuery, about: str) -> list:
    if about not in (C.ABOUT_STUDENT, C.ABOUT_ORGANIZER, C.ABOUT_BOTH):
        raise ServiceError("Choose who this is about.", "validation")
    people = []
    if about in (C.ABOUT_STUDENT, C.ABOUT_BOTH):
        people.append(query.student)
    if about in (C.ABOUT_ORGANIZER, C.ABOUT_BOTH):
        people.append(_organizer())
    return [p for p in people if p is not None]


def _record(query, actor, action, reason, targets=(None,)) -> None:
    for target in targets:
        db.session.add(QueryModeration(
            query_id=query.id if query is not None else None, actor_id=actor.id,
            target_id=target.id if target is not None else None, action=action, reason=reason))
    audit.record(actor, f"query.{action}",
                 reason=f"{query.code if query is not None else 'Queries'}: {reason or '-'}")


def warn(query: StudentQuery, actor, about: str, reason: str) -> None:
    """A formal warning: a step short of suspending the conversation."""
    _require_department(actor)
    reason = _required_reason(reason)
    targets = _targets(query, about)
    _record(query, actor, C.MOD_WARNED, reason, targets)
    query.reported_at = None
    for person in targets:
        notify(person, f"The Department issued a warning about query {query.code}: {reason}"[:300],
               link_for(query, person))
    db.session.commit()


def suspend(query: StudentQuery, actor, reason: str, about: str = C.ABOUT_BOTH,
            share_reason: bool = False) -> None:
    """Make the conversation read-only for the student and the Organizer."""
    _require_department(actor)
    if query.is_suspended:
        raise ServiceError("This conversation is already suspended.", "invalid_state")
    reason = _required_reason(reason)
    targets = _targets(query, about)
    query.suspended_at = now()
    query.suspended_by_id = actor.id
    query.suspension_reason = reason
    query.suspension_reason_shared = bool(share_reason)
    query.reported_at = None
    query.awaiting_since = None
    _record(query, actor, C.MOD_SUSPENDED, reason, targets)
    message = f"The conversation {query.code} was suspended by the Department."
    if share_reason:
        message += f" Reason: {reason}"
    for person in (query.student, _organizer()):
        if person is not None:
            notify(person, message[:300], link_for(query, person))
    db.session.commit()


def restore(query: StudentQuery, actor, reason: str | None = None) -> None:
    _require_department(actor)
    if not query.is_suspended:
        raise ServiceError("This conversation is not suspended.", "invalid_state")
    query.suspended_at = None
    query.suspended_by_id = None
    query.suspension_reason = None
    query.suspension_reason_shared = False
    if query.status == C.QUERY_OPEN:
        query.awaiting_since = now()        # the wait starts again from the restore
    _record(query, actor, C.MOD_RESTORED, (reason or "").strip()[:1000] or None)
    for person in (query.student, _organizer()):
        if person is not None:
            notify(person, f"The conversation {query.code} was restored by the Department. "
                   "You can reply again.", link_for(query, person))
    db.session.commit()


def review_report(query: StudentQuery, actor, note: str | None = None) -> None:
    """The Department looked at a reported conversation and found nothing to act on."""
    _require_department(actor)
    if not query.is_reported:
        raise ServiceError("This conversation is not reported.", "invalid_state")
    query.reported_at = None
    _record(query, actor, C.MOD_REPORT_REVIEWED, (note or "").strip()[:1000] or None)
    db.session.commit()


def block_student(student, actor, reason: str, query: StudentQuery | None = None) -> None:
    """Stop a student from raising NEW queries. Existing threads stay usable."""
    _require_department(actor)
    if student.role != C.STUDENT:
        raise ServiceError("Only students can be blocked from raising queries.", "validation")
    if student.queries_blocked_at is not None:
        raise ServiceError("This student is already blocked from raising queries.",
                           "invalid_state")
    reason = _required_reason(reason)
    student.queries_blocked_at = now()
    _record(query, actor, C.MOD_BLOCKED, reason, (student,))
    notify(student, "The Department has stopped you from raising new queries. "
           "Your existing conversations are still available.", "/student/queries")
    db.session.commit()


def unblock_student(student, actor, query: StudentQuery | None = None) -> None:
    _require_department(actor)
    if student.queries_blocked_at is None:
        raise ServiceError("This student is not blocked.", "invalid_state")
    student.queries_blocked_at = None
    _record(query, actor, C.MOD_UNBLOCKED, None, (student,))
    notify(student, "You can raise queries again.", "/student/queries")
    db.session.commit()


# ---------------------------------------------------------------------------
# Lists, counters and context
# ---------------------------------------------------------------------------
def for_student(student) -> list[StudentQuery]:
    return (StudentQuery.query.filter_by(student_id=student.id)
            .order_by(StudentQuery.last_message_at.desc()).all())


def search(status: str = "", category: str = "", text: str = "", view: str = ""):
    """Query for the Organizer inbox and the Department list (not yet run)."""
    query = StudentQuery.query
    if status in C.QUERY_STATUSES:
        query = query.filter(StudentQuery.status == status)
    if category in C.QUERY_CATEGORIES:
        query = query.filter(StudentQuery.category == category)
    text = (text or "").strip()[:80]
    if text:
        like = f"%{text}%"
        query = query.join(User, User.id == StudentQuery.student_id).filter(
            or_(StudentQuery.subject.ilike(like), StudentQuery.code.ilike(like),
                User.name.ilike(like)))
    if view == "reported":
        query = query.filter(StudentQuery.reported_at.isnot(None))
    elif view == "suspended":
        query = query.filter(StudentQuery.suspended_at.isnot(None))
    elif view == "overdue":
        query = query.filter(*_overdue_filter())
    # Reported threads first, then the ones waiting longest, then the newest.
    return query.order_by(StudentQuery.reported_at.is_(None), StudentQuery.last_message_at.desc())


def _overdue_filter():
    cutoff = now() - timedelta(hours=C.QUERY_OVERDUE_HOURS)
    return (StudentQuery.status == C.QUERY_OPEN, StudentQuery.suspended_at.is_(None),
            StudentQuery.awaiting_since.isnot(None), StudentQuery.awaiting_since <= cutoff)


def unread_for(user) -> int:
    """The number shown beside the queries menu item for ``user``."""
    if user.role == C.STUDENT:
        return StudentQuery.query.filter_by(student_id=user.id, student_unread=True).count()
    if user.role == C.ORGANIZER:
        return StudentQuery.query.filter_by(organizer_unread=True) \
            .filter(StudentQuery.suspended_at.is_(None)).count()
    if user.role == C.FACULTY:
        return StudentQuery.query.filter(StudentQuery.reported_at.isnot(None)).count()
    return 0


def overview() -> dict:
    """Figures for the Department: how well queries are being answered."""
    answered = (db.session.query(StudentQuery.created_at, StudentQuery.first_response_at)
                .filter(StudentQuery.first_response_at.isnot(None)).all())
    hours = [(first - created).total_seconds() / 3600 for created, first in answered]
    return {
        "total": StudentQuery.query.count(),
        "open": StudentQuery.query.filter_by(status=C.QUERY_OPEN)
                .filter(StudentQuery.suspended_at.is_(None)).count(),
        "overdue": StudentQuery.query.filter(*_overdue_filter()).count(),
        "reported": StudentQuery.query.filter(StudentQuery.reported_at.isnot(None)).count(),
        "suspended": StudentQuery.query.filter(StudentQuery.suspended_at.isnot(None)).count(),
        "average_response_hours": round(sum(hours) / len(hours), 1) if hours else None,
    }


def linked_context(query: StudentQuery) -> dict | None:
    """What the Organizer needs beside a query about an event: the student's
    registration, attendance and certificate for that event."""
    if query.event is None:
        return None
    from app.services.attendance import format_duration, student_attendance
    registration = Registration.query.filter_by(student_id=query.student_id,
                                                event_id=query.event_id).first()
    row = student_attendance(registration) if registration is not None else None
    certificates = (Certificate.query.filter_by(student_id=query.student_id,
                                                event_id=query.event_id)
                    .order_by(Certificate.issued_at).all())
    return {
        "event": query.event,
        "registration": registration,
        "attendance": row,
        "time_inside": format_duration(row["seconds"]) if row and row["seconds"] is not None else None,
        "certificates": certificates,
    }


def moderation_counts(person) -> dict:
    """How often ``person`` has been reported, warned, suspended or blocked."""
    counts = {C.MOD_REPORTED: 0, C.MOD_WARNED: 0, C.MOD_SUSPENDED: 0, C.MOD_BLOCKED: 0}
    if person is None:
        return counts
    rows = (db.session.query(QueryModeration.action, db.func.count(QueryModeration.id))
            .filter(QueryModeration.target_id == person.id,
                    QueryModeration.action.in_(tuple(counts)))
            .group_by(QueryModeration.action).all())
    counts.update(dict(rows))
    return counts
