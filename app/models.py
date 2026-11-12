"""Database models.

Entity overview (arrows are foreign keys):

    User ──< Event >── Club
    User ──1 StudentProfile
    User ──< AuditLog (actor / target)
    Event ──< EventDocument, LogisticsTask, VolunteerOpportunity,
              Announcement, Certificate, Registration
    Registration ──1 Attendance
    VolunteerOpportunity ──< VolunteerApplication >── User
    User ──< Notification, UserAchievement >── Achievement

Timestamps are naive college-local times (see ``app.utils.now``).
"""
from datetime import datetime, timedelta

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint, text
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from app import constants as C
from app.extensions import db
from app.utils import now


def _in_list(column, values):
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class User(UserMixin, db.Model):
    """Every account. ``role`` decides what the person may do.

    Two separate state fields (never mix them):

    * ``account_status``      - may this account sign in? (ACTIVE / INACTIVE / SUSPENDED)
    * ``verification_status`` - is this *student* a verified member?
      (PENDING / VERIFIED / REJECTED / SUSPENDED; ``NULL`` for staff roles)
    """
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in_list("role", C.ROLES), name="ck_users_role"),
        CheckConstraint(_in_list("account_status", C.ACCOUNT_STATUSES),
                        name="ck_users_account_status"),
        CheckConstraint(
            "verification_status IS NULL OR "
            + _in_list("verification_status", C.VERIFICATION_STATUSES),
            name="ck_users_verification_status"),
        CheckConstraint("role <> 'student' OR verification_status IS NOT NULL",
                        name="ck_users_student_has_verification"),
        # Exactly one official Organizer and one official Logistics account.
        Index("uq_users_single_organizer", "role", unique=True,
              sqlite_where=text("role = 'organizer'"),
              postgresql_where=text("role = 'organizer'")),
        Index("uq_users_single_logistics", "role", unique=True,
              sqlite_where=text("role = 'logistics'"),
              postgresql_where=text("role = 'logistics'")),
    )

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), nullable=False, unique=True, index=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    department = db.Column(db.String(120))
    account_status = db.Column(db.String(12), nullable=False, default=C.ACCOUNT_ACTIVE)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    # Organizer / Department e-signature image (private file, used on certificates).
    signature_file = db.Column(db.String(255))
    password_changed_at = db.Column(db.DateTime)

    verification_status = db.Column(db.String(12))
    verified_at = db.Column(db.DateTime)
    verified_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    verification_reason = db.Column(db.Text)      # rejection / correction / suspension note
    verification_updated_at = db.Column(db.DateTime)
    correction_requested = db.Column(db.Boolean, nullable=False, default=False)

    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    # Set when the Department stops a student from raising new queries.
    queries_blocked_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    verified_by = db.relationship("User", remote_side=[id], foreign_keys=[verified_by_id])
    profile = db.relationship(
        "StudentProfile", back_populates="user", uselist=False,
        cascade="all, delete-orphan",
    )
    notifications = db.relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan",
        order_by="Notification.created_at.desc()",
    )
    achievements = db.relationship(
        "UserAchievement", back_populates="user", cascade="all, delete-orphan",
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if self.account_status is None:
            self.account_status = C.ACCOUNT_ACTIVE
        # Students always start unverified; staff have no verification state.
        if self.verification_status is None and self.role == C.STUDENT:
            self.verification_status = C.VERIFY_PENDING

    @property
    def short_name(self):
        """First name for greetings, skipping titles such as Dr. or Prof."""
        titles = {"dr", "dr.", "prof", "prof.", "mr", "mr.", "ms", "ms.", "mrs", "mrs."}
        parts = [p for p in (self.name or "").split() if p.lower() not in titles]
        return parts[0] if parts else (self.name or "there")

    @validates("role")
    def _validate_role(self, _key, value):
        if value not in C.ROLES:
            raise ValueError(f"Invalid role: {value}")
        return value

    @validates("account_status")
    def _validate_account_status(self, _key, value):
        if value not in C.ACCOUNT_STATUSES:
            raise ValueError(f"Invalid account status: {value}")
        return value

    @validates("verification_status")
    def _validate_verification_status(self, _key, value):
        if value is not None and value not in C.VERIFICATION_STATUSES:
            raise ValueError(f"Invalid verification status: {value}")
        return value

    @validates("email")
    def _normalise_email(self, _key, value):
        return (value or "").strip().lower()

    @validates("username")
    def _normalise_username(self, _key, value):
        return (value or "").strip().lower()

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)
        self.password_changed_at = now()

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        """Session id = ``<id>.<password fingerprint>``.

        Changing or resetting the password changes the fingerprint, which
        signs out every other device that still holds the old session.
        """
        import hashlib
        fingerprint = hashlib.sha256((self.password_hash or "").encode()).hexdigest()[:12]
        return f"{self.id}.{fingerprint}"

    @property
    def is_active(self):  # Flask-Login hook: only ACTIVE accounts may sign in
        return self.account_status == C.ACCOUNT_ACTIVE

    @property
    def is_verified(self) -> bool:
        """True only for students the Organizer has approved (server-side truth)."""
        return self.role == C.STUDENT and self.verification_status == C.VERIFY_VERIFIED

    @property
    def verification_label(self) -> str:
        return C.VERIFICATION_LABELS.get(self.verification_status or "", "")

    @property
    def role_label(self) -> str:
        return C.ROLE_LABELS.get(self.role, self.role)

    @property
    def initials(self) -> str:
        parts = [p for p in self.name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    def has_role(self, *roles) -> bool:
        return self.role in roles

    def __repr__(self):
        return f"<User {self.username} ({self.role})>"


class StudentProfile(db.Model):
    __tablename__ = "student_profiles"
    __table_args__ = (
        CheckConstraint("semester IS NULL OR (semester >= 1 AND semester <= 8)",
                        name="ck_profile_semester"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    photo = db.Column(db.String(255))            # stored avatar filename
    phone = db.Column(db.String(20))
    branch = db.Column(db.String(60))
    semester = db.Column(db.Integer)
    section = db.Column(db.String(10))
    enrollment_no = db.Column(db.String(40), unique=True)   # optional
    skills = db.Column(db.String(255))
    interests = db.Column(db.String(255))
    bio = db.Column(db.Text)
    github_url = db.Column(db.String(200))
    linkedin_url = db.Column(db.String(200))
    portfolio_url = db.Column(db.String(200))
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    user = db.relationship("User", back_populates="profile")

    @property
    def is_complete(self) -> bool:
        """Enough information for the Organizer to review the student."""
        return bool(self.user and self.user.department and self.branch
                    and self.semester and self.phone and self.bio)

    @property
    def skill_list(self):
        return [x.strip() for x in (self.skills or "").split(",") if x.strip()]

    @property
    def interest_list(self):
        return [x.strip() for x in (self.interests or "").split(",") if x.strip()]

    @property
    def links(self):
        return [(label, url) for label, url in (
            ("GitHub", self.github_url), ("LinkedIn", self.linkedin_url),
            ("Portfolio", self.portfolio_url)) if url]


class AuditLog(db.Model):
    """Record of important administrative actions (who did what to whom)."""
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    target_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=now, index=True)

    actor = db.relationship("User", foreign_keys=[actor_id])
    target = db.relationship("User", foreign_keys=[target_id])

    @property
    def label(self) -> str:
        return C.AUDIT_ACTIONS.get(self.action, self.action)


class Club(db.Model):
    __tablename__ = "clubs"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    description = db.Column(db.String(300))
    category = db.Column(db.String(40))
    icon = db.Column(db.String(40), default="bi-people")
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    events = db.relationship("Event", back_populates="club")


class Event(db.Model):
    __tablename__ = "events"
    __table_args__ = (
        db.Index("ix_events_status_date", "status", "event_date"),
        CheckConstraint(_in_list("status", C.EVENT_STATUSES), name="ck_events_status"),
        CheckConstraint("min_attendance_percent BETWEEN 1 AND 100",
                        name="ck_events_min_attendance_percent"),
    )

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(40), nullable=False)
    venue = db.Column(db.String(160), nullable=False)
    event_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    registration_deadline = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default=C.DRAFT, index=True)
    image = db.Column(db.String(255))  # stored cover image filename
    faculty_remarks = db.Column(db.Text)

    # Extra event information (all optional)
    department = db.Column(db.String(120))
    faculty_coordinator = db.Column(db.String(120))
    eligibility = db.Column(db.String(300))
    schedule = db.Column(db.Text)
    rules = db.Column(db.Text)
    contact_info = db.Column(db.String(200))
    completed_at = db.Column(db.DateTime)
    # Share of the event's duration a student must spend inside to get a certificate.
    min_attendance_percent = db.Column(
        db.Integer, nullable=False, default=C.DEFAULT_MIN_ATTENDANCE_PERCENT,
        server_default=str(C.DEFAULT_MIN_ATTENDANCE_PERCENT))
    # Students must give feedback before they can download the certificate.
    # New events start with it on; events created before feedback existed
    # (server default) keep their certificates downloadable.
    feedback_required = db.Column(db.Boolean, nullable=False, default=True,
                                  server_default=db.false())

    organizer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    club_id = db.Column(db.Integer, db.ForeignKey("clubs.id"))
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.DateTime)
    submitted_at = db.Column(db.DateTime)
    published_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    organizer = db.relationship("User", foreign_keys=[organizer_id], backref="organized_events")
    reviewer = db.relationship("User", foreign_keys=[reviewed_by_id])
    club = db.relationship("Club", back_populates="events")
    registrations = db.relationship(
        "Registration", back_populates="event", cascade="all, delete-orphan",
    )
    documents = db.relationship(
        "EventDocument", back_populates="event", cascade="all, delete-orphan",
        order_by="EventDocument.uploaded_at.desc()",
    )
    tasks = db.relationship(
        "LogisticsTask", back_populates="event", cascade="all, delete-orphan",
        order_by="LogisticsTask.id",
    )
    opportunities = db.relationship(
        "VolunteerOpportunity", back_populates="event", cascade="all, delete-orphan",
    )
    certificates = db.relationship(
        "Certificate", back_populates="event", cascade="all, delete-orphan",
    )
    attendances = db.relationship(
        "Attendance", back_populates="event", cascade="all, delete-orphan",
    )
    announcements = db.relationship(
        "Announcement", back_populates="event", cascade="all, delete-orphan",
    )
    change_requests = db.relationship(
        "EventChangeRequest", back_populates="event", cascade="all, delete-orphan",
        order_by="EventChangeRequest.created_at.desc()",
    )
    certificate_template = db.relationship(
        "CertificateTemplate", back_populates="event", uselist=False,
        cascade="all, delete-orphan",
    )
    sessions = db.relationship(
        "EventSession", back_populates="event", cascade="all, delete-orphan",
        order_by="[EventSession.start_time, EventSession.id]",
    )
    feedback = db.relationship(
        "EventFeedback", back_populates="event", cascade="all, delete-orphan",
        order_by="EventFeedback.id.desc()",
    )
    activities = db.relationship(
        "EventActivity", back_populates="event", cascade="all, delete-orphan",
        order_by="EventActivity.id.desc()",
    )

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.EVENT_STATUSES:
            raise ValueError(f"Invalid event status: {value}")
        return value

    @property
    def pending_change_request(self):
        return next((r for r in self.change_requests if r.status == C.CR_PENDING), None)

    @property
    def session_progress(self) -> dict:
        """How far through its schedule the event is."""
        total = len(self.sessions)
        done = sum(1 for s in self.sessions if s.status == C.SESSION_DONE)
        skipped = sum(1 for s in self.sessions if s.status == C.SESSION_SKIPPED)
        current = next((s for s in self.sessions if s.status == C.SESSION_IN_PROGRESS), None)
        upcoming = next((s for s in self.sessions if s.status == C.SESSION_UPCOMING), None)
        finished = done + skipped
        return {
            "total": total, "done": done, "skipped": skipped, "finished": finished,
            "percent": round(finished * 100 / total) if total else 0,
            "current": current, "next": upcoming,
        }

    # ---- derived values -------------------------------------------------
    @property
    def status_label(self) -> str:
        return C.STATUS_LABELS[self.status]

    @property
    def icon(self) -> str:
        return C.CATEGORY_ICONS.get(self.category, "bi-calendar-event")

    @property
    def start_datetime(self) -> datetime:
        return datetime.combine(self.event_date, self.start_time)

    @property
    def end_datetime(self) -> datetime:
        return datetime.combine(self.event_date, self.end_time)

    @property
    def is_public(self) -> bool:
        return self.status in C.PUBLIC_STATUSES

    @property
    def is_past(self) -> bool:
        return now() > self.end_datetime

    @property
    def registered_count(self) -> int:
        return Registration.query.filter_by(
            event_id=self.id, status=C.REG_CONFIRMED
        ).count()

    @property
    def attended_count(self) -> int:
        """Students who checked in at least once."""
        return Attendance.query.filter_by(event_id=self.id).count()

    @property
    def inside_count(self) -> int:
        """Students inside right now (an entry scan without an exit yet)."""
        return (AttendanceVisit.query.join(Attendance)
                .filter(Attendance.event_id == self.id, AttendanceVisit.exit_at.is_(None))
                .count())

    @property
    def seats_left(self) -> int:
        return max(self.capacity - self.registered_count, 0)

    @property
    def fill_percent(self) -> int:
        """Share of seats taken, 0-100 (for the seats bar on event cards)."""
        return min(100, round(self.registered_count * 100 / self.capacity)) if self.capacity else 0

    @property
    def seats_label(self) -> str:
        left = self.seats_left
        if left == 0:
            return "Full"
        if left <= max(5, self.capacity // 7):
            return f"Almost full · {left} left"
        return f"{left} seats left"

    @property
    def countdown_label(self) -> str:
        """'Happening now', 'Today', 'Tomorrow', 'In 9 days' or 'Completed'."""
        moment = now()
        if self.status == C.COMPLETED or moment > self.end_datetime:
            return "Completed"
        if self.start_datetime <= moment:
            return "Happening now"
        days = (self.event_date - moment.date()).days
        return "Today" if days == 0 else "Tomorrow" if days == 1 else f"In {days} days"

    @property
    def is_full(self) -> bool:
        return self.registered_count >= self.capacity

    @property
    def readiness_percent(self) -> int:
        total = len(self.tasks)
        if total == 0:
            return 0
        done = sum(1 for t in self.tasks if t.status == C.TASK_COMPLETED)
        return round(done * 100 / total)

    def registration_block_reason(self):
        """Why students cannot register right now, or ``None`` if they can."""
        if self.status != C.PUBLISHED:
            return "This event is not open for registration."
        if now() > self.end_datetime:
            return "This event has already taken place."
        if now() > self.registration_deadline:
            return "The registration deadline has passed."
        if self.is_full:
            return "This event is full."
        return None

    @property
    def registration_open(self) -> bool:
        return self.registration_block_reason() is None

    def __repr__(self):
        return f"<Event {self.id} {self.title!r} {self.status}>"


class CertificateTemplate(db.Model):
    """An event's custom certificate design, approved by the Department.

    ``config`` is the organizer's working copy; ``approved_config`` is the
    last version the Department approved and the one certificates are issued with.
    """
    __tablename__ = "certificate_templates"
    __table_args__ = (
        CheckConstraint(_in_list("status", C.TEMPLATE_STATUSES),
                        name="ck_certificate_templates_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
                         nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default=C.TPL_DRAFT)
    config = db.Column(db.JSON, nullable=False)
    approved_config = db.Column(db.JSON)
    submitted_at = db.Column(db.DateTime)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.DateTime)
    faculty_remarks = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    event = db.relationship("Event", back_populates="certificate_template")
    reviewed_by = db.relationship("User")

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.TEMPLATE_STATUSES:
            raise ValueError(f"Invalid template status: {value}")
        return value

    @property
    def status_label(self) -> str:
        return C.TEMPLATE_STATUS_LABELS[self.status]


class EventSession(db.Model):
    """One block of an event's schedule, e.g. 10:30-12:00 Keynote.

    Planned times are part of the proposal the Department approves. On the day the
    Logistics Team moves each session through upcoming -> in progress -> done
    (or skipped), which records the actual start and end times.
    """
    __tablename__ = "event_sessions"
    __table_args__ = (
        CheckConstraint(_in_list("status", C.SESSION_STATUSES), name="ck_event_sessions_status"),
        CheckConstraint("start_time < end_time", name="ck_event_sessions_time_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    speaker = db.Column(db.String(120))
    location = db.Column(db.String(120))   # room within the venue, if different
    status = db.Column(db.String(20), nullable=False, default=C.SESSION_UPCOMING)
    actual_start = db.Column(db.DateTime)
    actual_end = db.Column(db.DateTime)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    event = db.relationship("Event", back_populates="sessions")
    updated_by = db.relationship("User")

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.SESSION_STATUSES:
            raise ValueError(f"Invalid session status: {value}")
        return value

    @property
    def status_label(self) -> str:
        return C.SESSION_LABELS[self.status]

    @property
    def is_finished(self) -> bool:
        return self.status in C.SESSION_FINISHED

    @property
    def planned_start(self) -> datetime:
        return datetime.combine(self.event.event_date, self.start_time)

    @property
    def planned_end(self) -> datetime:
        return datetime.combine(self.event.event_date, self.end_time)

    @staticmethod
    def _minutes(later, earlier):
        if later is None or earlier is None:
            return None
        return round((later - earlier).total_seconds() / 60)

    @property
    def start_delay(self):
        """Minutes the session started late (negative = early), or None."""
        return self._minutes(self.actual_start, self.planned_start)

    @property
    def end_delay(self):
        return self._minutes(self.actual_end, self.planned_end)

    def timing_state(self, at: datetime):
        """'late_start', 'overrunning' or None at the moment ``at``."""
        if self.status == C.SESSION_UPCOMING and \
                at > self.planned_start + timedelta(minutes=C.SESSION_LATE_GRACE_MINUTES):
            return "late_start"
        if self.status == C.SESSION_IN_PROGRESS and at > self.planned_end:
            return "overrunning"
        return None

    def __repr__(self):
        return f"<EventSession {self.id} {self.title!r} {self.status}>"


class EventChangeRequest(db.Model):
    """An organizer's proposed edit to an approved or published event.

    The live event is not touched until the Department approves; then only the changed
    fields are updated in place, so registrations, QR tickets, attendance,
    tasks and documents are never affected.
    """
    __tablename__ = "event_change_requests"
    __table_args__ = (
        CheckConstraint(_in_list("status", C.CHANGE_REQUEST_STATUSES),
                        name="ck_change_requests_status"),
        # At most one pending request per event (database-enforced).
        Index("uq_change_requests_one_pending", "event_id", unique=True,
              sqlite_where=text("status = 'pending'"),
              postgresql_where=text("status = 'pending'")),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    requested_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default=C.CR_PENDING)
    # Proposed values for every editable field, as submitted by the form.
    proposed = db.Column(db.JSON, nullable=False)
    # {field: [old, new]} readable values, frozen when requested or decided.
    changes = db.Column(db.JSON, nullable=False)
    new_image = db.Column(db.String(255))  # replacement cover image filename
    note = db.Column(db.Text)              # organizer's reason for the change
    faculty_remarks = db.Column(db.Text)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    event = db.relationship("Event", back_populates="change_requests")
    requested_by = db.relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.CHANGE_REQUEST_STATUSES:
            raise ValueError(f"Invalid change request status: {value}")
        return value

    @property
    def status_label(self) -> str:
        return C.CHANGE_REQUEST_LABELS[self.status]

    @property
    def changed_labels(self) -> list[str]:
        labels = [C.EVENT_FIELD_LABELS.get(f, f) for f in self.changes]
        if self.new_image:
            labels.append("Cover image")
        return labels

    def __repr__(self):
        return f"<EventChangeRequest {self.id} event={self.event_id} {self.status}>"


class EventDocument(db.Model):
    __tablename__ = "event_documents"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    uploader_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False, unique=True)
    file_path = db.Column(db.String(500), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    page_count = db.Column(db.Integer, default=0)
    # Text pulled from the PDF, with "[[Page N]]" markers. Used by the AI
    # assistant so the PDF does not need to be re-read for every question.
    extracted_text = db.Column(db.Text)
    uploaded_at = db.Column(db.DateTime, nullable=False, default=now)

    event = db.relationship("Event", back_populates="documents")
    uploader = db.relationship("User")

    @property
    def has_text(self) -> bool:
        return bool(self.extracted_text and self.extracted_text.strip())


class Registration(db.Model):
    __tablename__ = "registrations"
    __table_args__ = (
        UniqueConstraint("student_id", "event_id", name="uq_registration_student_event"),
    )

    id = db.Column(db.Integer, primary_key=True)
    reg_code = db.Column(db.String(40), nullable=False, unique=True, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    status = db.Column(db.String(20), nullable=False, default=C.REG_CONFIRMED)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    cancelled_at = db.Column(db.DateTime)

    student = db.relationship("User", backref="registrations")
    event = db.relationship("Event", back_populates="registrations")
    attendance = db.relationship(
        "Attendance", back_populates="registration", uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def is_confirmed(self) -> bool:
        return self.status == C.REG_CONFIRMED


class Attendance(db.Model):
    __tablename__ = "attendances"

    id = db.Column(db.Integer, primary_key=True)
    # unique=True is the database-level guard against duplicate attendance
    registration_id = db.Column(
        db.Integer, db.ForeignKey("registrations.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    scanned_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    method = db.Column(db.String(20), nullable=False, default="qr")
    scanned_at = db.Column(db.DateTime, nullable=False, default=now)

    registration = db.relationship("Registration", back_populates="attendance")
    event = db.relationship("Event", back_populates="attendances")
    student = db.relationship("User", foreign_keys=[student_id])
    scanned_by = db.relationship("User", foreign_keys=[scanned_by_id])
    visits = db.relationship(
        "AttendanceVisit", back_populates="attendance", cascade="all, delete-orphan",
        order_by="AttendanceVisit.entry_at",
    )

    @property
    def open_visit(self):
        return next((v for v in self.visits if v.exit_at is None), None)


class AttendanceVisit(db.Model):
    """One stay inside the venue: an entry scan and (later) its exit scan.

    ``Attendance`` marks that a student came at all (first check-in); visits
    record every entry and exit so the time spent inside can be added up.
    """
    __tablename__ = "attendance_visits"
    __table_args__ = (
        CheckConstraint("exit_at IS NULL OR exit_at >= entry_at", name="ck_visits_exit_after_entry"),
        # A student can be inside only once at a time (database-enforced).
        Index("uq_visits_one_open", "attendance_id", unique=True,
              sqlite_where=text("exit_at IS NULL"), postgresql_where=text("exit_at IS NULL")),
    )

    id = db.Column(db.Integer, primary_key=True)
    attendance_id = db.Column(
        db.Integer, db.ForeignKey("attendances.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    entry_at = db.Column(db.DateTime, nullable=False, default=now)
    exit_at = db.Column(db.DateTime)
    entry_method = db.Column(db.String(20), nullable=False, default="qr")
    exit_method = db.Column(db.String(20))   # qr / manual (typed ID) / corrected (entered later)
    entry_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    exit_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    exit_reason = db.Column(db.Text)          # required when an exit is entered later
    # Last correction by the organizer (the full history is in the audit log).
    edited_at = db.Column(db.DateTime)
    edited_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    edit_reason = db.Column(db.Text)

    attendance = db.relationship("Attendance", back_populates="visits")
    entry_by = db.relationship("User", foreign_keys=[entry_by_id])
    exit_by = db.relationship("User", foreign_keys=[exit_by_id])
    edited_by = db.relationship("User", foreign_keys=[edited_by_id])

    @property
    def is_corrected(self) -> bool:
        return self.exit_method == "corrected"

    @property
    def is_edited(self) -> bool:
        return self.edited_at is not None


class LogisticsTask(db.Model):
    __tablename__ = "logistics_tasks"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    area = db.Column(db.String(60), nullable=False, default="General")
    assigned_to = db.Column(db.String(120))
    status = db.Column(db.String(20), nullable=False, default=C.TASK_PENDING)
    notes = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    event = db.relationship("Event", back_populates="tasks")
    updated_by = db.relationship("User")

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.TASK_STATUSES:
            raise ValueError(f"Invalid task status: {value}")
        return value

    @property
    def status_label(self) -> str:
        return C.TASK_LABELS[self.status]


class VolunteerOpportunity(db.Model):
    __tablename__ = "volunteer_opportunities"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    slots = db.Column(db.Integer, nullable=False, default=5)
    is_open = db.Column(db.Boolean, nullable=False, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    event = db.relationship("Event", back_populates="opportunities")
    created_by = db.relationship("User")
    applications = db.relationship(
        "VolunteerApplication", back_populates="opportunity",
        cascade="all, delete-orphan", order_by="VolunteerApplication.created_at",
    )

    @property
    def approved_count(self) -> int:
        return sum(1 for a in self.applications if a.status == C.APP_APPROVED)

    @property
    def slots_left(self) -> int:
        return max(self.slots - self.approved_count, 0)


class VolunteerApplication(db.Model):
    __tablename__ = "volunteer_applications"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "student_id", name="uq_application_once"),
    )

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(
        db.Integer, db.ForeignKey("volunteer_opportunities.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    message = db.Column(db.String(400))
    assignment = db.Column(db.String(120))   # event responsibility once approved
    status = db.Column(db.String(20), nullable=False, default=C.APP_PENDING)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    decided_at = db.Column(db.DateTime)
    decided_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    opportunity = db.relationship("VolunteerOpportunity", back_populates="applications")
    student = db.relationship("User", foreign_keys=[student_id], backref="volunteer_applications")
    decided_by = db.relationship("User", foreign_keys=[decided_by_id])


class Certificate(db.Model):
    """An issued certificate. A student may hold several for one event (e.g.
    Participation and Merit) but at most one active certificate of each type
    (one per award name for custom awards). Revoked certificates are kept so
    the public verification page can say they were withdrawn."""
    __tablename__ = "certificates"
    __table_args__ = (
        CheckConstraint(_in_list("cert_type", C.CERT_TYPES), name="ck_certificates_type"),
        Index("uq_certificates_active", "student_id", "event_id", "cert_type", "award_name",
              unique=True, sqlite_where=text("revoked_at IS NULL"),
              postgresql_where=text("revoked_at IS NULL")),
    )

    id = db.Column(db.Integer, primary_key=True)
    cert_code = db.Column(db.String(40), nullable=False, unique=True, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    issued_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    issued_at = db.Column(db.DateTime, nullable=False, default=now)
    cert_type = db.Column(db.String(20), nullable=False, default=C.CERT_PARTICIPATION,
                          server_default=C.CERT_PARTICIPATION)
    award_name = db.Column(db.String(80), nullable=False, default="", server_default="")
    achievement = db.Column(db.String(160))
    revoked_at = db.Column(db.DateTime)
    revoked_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    revoke_reason = db.Column(db.Text)

    student = db.relationship("User", foreign_keys=[student_id], backref="certificates")
    revoked_by = db.relationship("User", foreign_keys=[revoked_by_id])
    event = db.relationship("Event", back_populates="certificates")
    issued_by = db.relationship("User", foreign_keys=[issued_by_id])
    # The approved template design frozen at issue time (None = default design),
    # so later template edits never change an issued certificate.
    template_snapshot = db.Column(db.JSON)

    @validates("cert_type")
    def _validate_type(self, _key, value):
        if value not in C.CERT_TYPES:
            raise ValueError(f"Unknown certificate type '{value}'")
        return value

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def type_label(self) -> str:
        if self.cert_type == C.CERT_CUSTOM and self.award_name:
            return self.award_name
        return C.CERT_TYPE_LABELS[self.cert_type]

    @property
    def title(self) -> str:
        """The heading printed on this certificate."""
        from app.utils import certificate_wording
        return certificate_wording(self.template_snapshot, self.cert_type,
                                   award_name=self.award_name)[0]


class Announcement(db.Model):
    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), index=True,
    )
    audience = db.Column(db.String(20), nullable=False, default="all")
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now, index=True)

    event = db.relationship("Event", back_populates="announcements")
    author = db.relationship("User")


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    message = db.Column(db.String(300), nullable=False)
    link = db.Column(db.String(300))
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    user = db.relationship("User", back_populates="notifications")


class Achievement(db.Model):
    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True)
    title = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(200), nullable=False)
    icon = db.Column(db.String(40), nullable=False, default="bi-award")


class UserAchievement(db.Model):
    __tablename__ = "user_achievements"
    __table_args__ = (
        UniqueConstraint("user_id", "achievement_id", name="uq_user_achievement"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    achievement_id = db.Column(
        db.Integer, db.ForeignKey("achievements.id", ondelete="CASCADE"), nullable=False,
    )
    awarded_at = db.Column(db.DateTime, nullable=False, default=now)

    user = db.relationship("User", back_populates="achievements")
    achievement = db.relationship("Achievement")


class EventActivity(db.Model):
    """One entry of an event's activity trail.

    Records each step of the review of a proposal, a change request or a
    certificate design (submitted, opened for review, approved, ...), who
    did it and any remarks. Entries are only ever added, never edited.
    """
    __tablename__ = "event_activities"
    __table_args__ = (
        Index("ix_event_activities_event_action", "event_id", "action"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text)       # remarks or a short detail, if any
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    event = db.relationship("Event", back_populates="activities")
    actor = db.relationship("User")

    @validates("action")
    def _validate_action(self, _key, value):
        if value not in C.ACTIVITY_ACTIONS:
            raise ValueError(f"Unknown activity '{value}'")
        return value

    @property
    def label(self) -> str:
        return C.ACTIVITY[self.action][0]

    @property
    def icon(self) -> str:
        return C.ACTIVITY[self.action][1]

    @property
    def tone(self) -> str:
        return C.ACTIVITY[self.action][2]


class StudentQuery(db.Model):
    """A question or complaint a student raises with the Organizing Committee.

    One row per conversation; the messages are ``QueryMessage`` rows. The
    Department can read every conversation and suspend it, which makes it
    read-only for both sides. Nothing is ever deleted.
    """
    __tablename__ = "student_queries"
    __table_args__ = (
        CheckConstraint(_in_list("status", C.QUERY_STATUSES), name="ck_student_queries_status"),
        Index("ix_student_queries_status_last", "status", "last_message_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True, index=True)   # Q-2026-0042
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="SET NULL"), index=True)
    category = db.Column(db.String(20), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(20), nullable=False, default=C.QUERY_OPEN)
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    last_message_at = db.Column(db.DateTime, nullable=False, default=now)
    # Since when the student has been waiting for a reply (None: not waiting).
    awaiting_since = db.Column(db.DateTime)
    first_response_at = db.Column(db.DateTime)
    resolved_at = db.Column(db.DateTime)
    student_unread = db.Column(db.Boolean, nullable=False, default=False)
    organizer_unread = db.Column(db.Boolean, nullable=False, default=True)
    # Moderation by the Department
    reported_at = db.Column(db.DateTime)          # flagged for the Department until it acts
    suspended_at = db.Column(db.DateTime)
    suspended_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    suspension_reason = db.Column(db.Text)
    suspension_reason_shared = db.Column(db.Boolean, nullable=False, default=False)

    student = db.relationship("User", foreign_keys=[student_id], backref="queries")
    event = db.relationship("Event")
    suspended_by = db.relationship("User", foreign_keys=[suspended_by_id])
    messages = db.relationship(
        "QueryMessage", back_populates="query_", cascade="all, delete-orphan",
        order_by="QueryMessage.id",
    )
    moderation = db.relationship(
        "QueryModeration", back_populates="query_", cascade="all, delete-orphan",
        order_by="QueryModeration.id.desc()",
    )

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in C.QUERY_STATUSES:
            raise ValueError(f"Unknown query status '{value}'")
        return value

    @validates("category")
    def _validate_category(self, _key, value):
        if value not in C.QUERY_CATEGORIES:
            raise ValueError(f"Unknown query category '{value}'")
        return value

    @property
    def status_label(self) -> str:
        return C.QUERY_STATUS_LABELS[self.status]

    @property
    def category_label(self) -> str:
        return C.QUERY_CATEGORIES[self.category]

    @property
    def is_suspended(self) -> bool:
        return self.suspended_at is not None

    @property
    def is_reported(self) -> bool:
        return self.reported_at is not None

    @property
    def waiting_hours(self):
        """Whole hours the student has been waiting for a reply, or None."""
        if self.awaiting_since is None or self.status != C.QUERY_OPEN:
            return None
        return int((now() - self.awaiting_since).total_seconds() // 3600)

    @property
    def is_overdue(self) -> bool:
        hours = self.waiting_hours
        return hours is not None and hours >= C.QUERY_OVERDUE_HOURS and not self.is_suspended

    def __repr__(self):
        return f"<StudentQuery {self.code} {self.status}>"


class QueryMessage(db.Model):
    """One message in a query thread, optionally with one attached file."""
    __tablename__ = "query_messages"

    id = db.Column(db.Integer, primary_key=True)
    query_id = db.Column(
        db.Integer, db.ForeignKey("student_queries.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    attachment_file = db.Column(db.String(80))     # stored name in the private folder
    attachment_name = db.Column(db.String(255))    # the name the sender gave it
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    query_ = db.relationship("StudentQuery", back_populates="messages")
    author = db.relationship("User")


class QueryModeration(db.Model):
    """Moderation history: reports, warnings, suspensions and blocks.

    ``target`` is the person the action is about, so the Department can see
    at a glance how often someone has been reported, warned or suspended.
    """
    __tablename__ = "query_moderation"

    id = db.Column(db.Integer, primary_key=True)
    query_id = db.Column(
        db.Integer, db.ForeignKey("student_queries.id", ondelete="CASCADE"), index=True,
    )
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    target_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    action = db.Column(db.String(20), nullable=False)
    reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    query_ = db.relationship("StudentQuery", back_populates="moderation")
    actor = db.relationship("User", foreign_keys=[actor_id])
    target = db.relationship("User", foreign_keys=[target_id])

    @validates("action")
    def _validate_action(self, _key, value):
        if value not in C.MODERATION_ACTIONS:
            raise ValueError(f"Unknown moderation action '{value}'")
        return value

    @property
    def label(self) -> str:
        return C.MODERATION_LABELS[self.action]


class EventFeedback(db.Model):
    """One student's ratings of an event they attended (one per student and
    event, final once submitted). Anonymous to the Organizer; the Department
    can see who wrote it."""
    __tablename__ = "event_feedback"
    __table_args__ = (
        UniqueConstraint("student_id", "event_id", name="uq_feedback_student_event"),
        CheckConstraint("rating_content BETWEEN 1 AND 5", name="ck_feedback_content"),
        CheckConstraint("rating_speakers IS NULL OR rating_speakers BETWEEN 1 AND 5",
                        name="ck_feedback_speakers"),
        CheckConstraint("rating_venue BETWEEN 1 AND 5", name="ck_feedback_venue"),
        CheckConstraint("rating_organisation BETWEEN 1 AND 5", name="ck_feedback_organisation"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    rating_content = db.Column(db.Integer, nullable=False)
    rating_speakers = db.Column(db.Integer)          # None: no speakers / not applicable
    rating_venue = db.Column(db.Integer, nullable=False)
    rating_organisation = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    event = db.relationship("Event", back_populates="feedback")
    student = db.relationship("User")

    def rating(self, key: str):
        return getattr(self, f"rating_{key}")

    @property
    def overall_exact(self) -> float:
        """Average of the questions this student answered (unrounded, for
        averaging across responses without rounding twice)."""
        values = [self.rating(k) for k, _label in C.FEEDBACK_QUESTIONS
                  if self.rating(k) is not None]
        return sum(values) / len(values)

    @property
    def overall(self) -> float:
        return round(self.overall_exact, 1)
