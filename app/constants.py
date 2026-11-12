"""Shared constants: roles, statuses, categories, default checklists."""

# --- Roles -------------------------------------------------------------
STUDENT = "student"
ORGANIZER = "organizer"
LOGISTICS = "logistics"
FACULTY = "faculty"

ROLES = (STUDENT, ORGANIZER, LOGISTICS, FACULTY)
ROLE_LABELS = {
    STUDENT: "Student",
    ORGANIZER: "Organizer",
    LOGISTICS: "Logistics",
    FACULTY: "Department",
}

# Roles that exist exactly once in the whole system (enforced by partial
# unique indexes in the database and again in services/accounts.py).
SINGLETON_ROLES = (ORGANIZER, LOGISTICS)

# --- Account status (can the person sign in?) ---------------------------
ACCOUNT_ACTIVE = "ACTIVE"
ACCOUNT_INACTIVE = "INACTIVE"
ACCOUNT_SUSPENDED = "SUSPENDED"
ACCOUNT_STATUSES = (ACCOUNT_ACTIVE, ACCOUNT_INACTIVE, ACCOUNT_SUSPENDED)

# --- Verification status (is the student a verified member?) ------------
# Kept completely separate from the account status above.
VERIFY_PENDING = "PENDING"
VERIFY_VERIFIED = "VERIFIED"
VERIFY_REJECTED = "REJECTED"
VERIFY_SUSPENDED = "SUSPENDED"
VERIFICATION_STATUSES = (VERIFY_PENDING, VERIFY_VERIFIED, VERIFY_REJECTED, VERIFY_SUSPENDED)
VERIFICATION_LABELS = {
    VERIFY_PENDING: "Verification pending",
    VERIFY_VERIFIED: "Verified member",
    VERIFY_REJECTED: "Not verified",
    VERIFY_SUSPENDED: "Suspended",
}

# --- Audit log actions ----------------------------------------------------
AUDIT_ACTIONS = {
    "student.verified": "Student verified",
    "student.rejected": "Student rejected",
    "student.correction_requested": "Profile correction requested",
    "student.suspended": "Student suspended",
    "student.reinstated": "Student reinstated",
    "student.resubmitted": "Student resubmitted profile",
    "organizer.password_set": "Organizer password changed",
    "organizer.password_reset": "Organizer password reset",
    "organizer.activated": "Organizer activated",
    "organizer.deactivated": "Organizer deactivated",
    "organizer.updated": "Organizer username/email updated",
    "logistics.password_set": "Logistics password changed",
    "logistics.password_reset": "Logistics password reset",
    "logistics.activated": "Logistics activated",
    "logistics.deactivated": "Logistics deactivated",
    "logistics.updated": "Logistics username/email updated",
    "event.change_requested": "Event change requested",
    "event.change_approved": "Event change approved",
    "event.change_rejected": "Event change rejected",
    "event.change_withdrawn": "Event change withdrawn",
    "event.schedule_changed": "Event schedule adjusted",
    "session.status_changed": "Session status updated",
    "attendance.exit_entered": "Missing exit time entered",
    "certificate_template.submitted": "Certificate template submitted",
    "certificate_template.approved": "Certificate template approved",
    "certificate_template.rejected": "Certificate template rejected",
    "signature.updated": "E-signature uploaded",
}

# --- Event lifecycle ---------------------------------------------------
DRAFT = "draft"
SUBMITTED = "submitted"
APPROVED = "approved"
PUBLISHED = "published"
REJECTED = "rejected"
COMPLETED = "completed"

EVENT_STATUSES = (DRAFT, SUBMITTED, APPROVED, REJECTED, PUBLISHED, COMPLETED)
# Statuses students and the public may see.
PUBLIC_STATUSES = (PUBLISHED, COMPLETED)
# The organizer edits these directly; the Department reviews the latest version.
DIRECT_EDIT_STATUSES = (DRAFT, SUBMITTED, REJECTED)
# Edits to a live event go through a Department-approved change request.
CHANGE_REQUEST_EVENT_STATUSES = (APPROVED, PUBLISHED)
# Events that occupy their venue for clash detection.
VENUE_BOOKING_STATUSES = (SUBMITTED, APPROVED, PUBLISHED)

# --- Event change requests ------------------------------------------------
CR_PENDING = "pending"
CR_APPROVED = "approved"
CR_REJECTED = "rejected"
CR_WITHDRAWN = "withdrawn"
CHANGE_REQUEST_STATUSES = (CR_PENDING, CR_APPROVED, CR_REJECTED, CR_WITHDRAWN)
CHANGE_REQUEST_LABELS = {
    CR_PENDING: "Awaiting Department approval",
    CR_APPROVED: "Approved",
    CR_REJECTED: "Rejected",
    CR_WITHDRAWN: "Withdrawn",
}
# Editable event fields, in display order, with their labels.
EVENT_FIELD_LABELS = {
    "title": "Title",
    "description": "Description",
    "category": "Category",
    "club_id": "Club",
    "department": "Academic department",
    "faculty_coordinator": "Faculty coordinator",
    "contact_info": "Contact information",
    "eligibility": "Eligibility",
    "sessions": "Schedule",
    "rules": "Rules",
    "venue": "Venue",
    "event_date": "Date",
    "start_time": "Start time",
    "end_time": "End time",
    "capacity": "Capacity",
    "registration_deadline": "Registration deadline",
    "min_attendance_percent": "Attendance needed for certificate",
}
# Changes registered students and the Logistics Team must hear about.
EVENT_LOGISTICS_FIELDS = ("venue", "event_date", "start_time", "end_time", "capacity", "sessions")

# --- Event sessions (the schedule) -------------------------------------------
SESSION_UPCOMING = "upcoming"
SESSION_IN_PROGRESS = "in_progress"
SESSION_DONE = "done"
SESSION_SKIPPED = "skipped"
SESSION_STATUSES = (SESSION_UPCOMING, SESSION_IN_PROGRESS, SESSION_DONE, SESSION_SKIPPED)
SESSION_LABELS = {
    SESSION_UPCOMING: "Upcoming",
    SESSION_IN_PROGRESS: "In progress",
    SESSION_DONE: "Done",
    SESSION_SKIPPED: "Skipped",
}
SESSION_FINISHED = (SESSION_DONE, SESSION_SKIPPED)
# Which status a session may move to next (Logistics ticks; "upcoming" undoes).
SESSION_TRANSITIONS = {
    SESSION_UPCOMING: (SESSION_IN_PROGRESS, SESSION_DONE, SESSION_SKIPPED),
    SESSION_IN_PROGRESS: (SESSION_DONE, SESSION_SKIPPED, SESSION_UPCOMING),
    SESSION_DONE: (SESSION_IN_PROGRESS, SESSION_UPCOMING),
    SESSION_SKIPPED: (SESSION_UPCOMING,),
}
MAX_SESSIONS = 30

# --- Certificate templates -------------------------------------------------------
TPL_DRAFT = "draft"
TPL_PENDING = "pending"
TPL_APPROVED = "approved"
TPL_REJECTED = "rejected"
TEMPLATE_STATUSES = (TPL_DRAFT, TPL_PENDING, TPL_APPROVED, TPL_REJECTED)
TEMPLATE_STATUS_LABELS = {
    TPL_DRAFT: "Draft (not submitted)",
    TPL_PENDING: "Awaiting Department approval",
    TPL_APPROVED: "Approved",
    TPL_REJECTED: "Changes requested",
}
CERTIFICATE_TITLES = (
    "Certificate of Participation", "Certificate of Appreciation",
    "Certificate of Achievement", "Certificate of Volunteering", "Certificate of Merit",
)
# The only placeholders certificate wording may use (plain text replacement).
CERTIFICATE_PLACEHOLDERS = {
    "student_name": "the student's full name",
    "event_title": "the event title",
    "event_date": "the event date, e.g. 14 November 2026",
    "venue": "the venue",
    "club": "the hosting club (or CollegeHub)",
    "achievement": "what the student is recognised for, e.g. securing First Prize",
    "award_name": "the name of a custom award, e.g. Best Speaker Award",
}
# Colour themes: (label, primary, accent)
CERTIFICATE_THEMES = {
    "navy_gold": ("Navy and gold", "#12263f", "#a67c2d"),
    "maroon": ("Maroon and gold", "#6d1a2b", "#b8892f"),
    "forest": ("Forest green", "#1f4d3a", "#9c7a2c"),
    "royal": ("Royal blue", "#1d3f8f", "#c08a2e"),
    "charcoal": ("Charcoal and silver", "#2d3138", "#7b8592"),
}
SIGNATORY_SELF = "self"          # the organizer's own e-signature
SIGNATORY_FACULTY = "faculty"    # a Department member's own e-signature
SIGNATORY_EXTERNAL = "external"  # e.g. HOD or Principal: image uploaded by the organizer
SIGNATORY_KINDS = (SIGNATORY_SELF, SIGNATORY_FACULTY, SIGNATORY_EXTERNAL)
MAX_SIGNATORIES = 3
DEFAULT_CERTIFICATE_CONFIG = {
    "title": "Certificate of Participation",
    "intro": "This is to certify that",
    "body": "has successfully participated in {event_title}, held on {event_date} at {venue}.",
    "theme": "navy_gold",
    "logo_left": None, "logo_right": None, "background": None,
    "signatories": [],
}

# --- Door attendance (entry / exit scans) -------------------------------------
SCAN_ENTRY = "entry"
SCAN_EXIT = "exit"
SCAN_MODES = (SCAN_ENTRY, SCAN_EXIT)
DEFAULT_MIN_ATTENDANCE_PERCENT = 75
# An exit scan this soon after the entry is treated as an accidental re-scan.
MIN_VISIT_MINUTES = 2
# How an entry or exit was recorded, as shown beside each time.
VISIT_METHOD_LABELS = {
    "qr": "QR scan",
    "manual": "ID typed at the door",
    "corrected": "entered later by the organizer",
    "edited": "added by the organizer",
}
# Per-student attendance state, as shown to the organizer and the Department.
ATT_ABSENT = "absent"              # registered, never checked in
ATT_INSIDE = "inside"              # checked in, event still running
ATT_EXIT_MISSING = "exit_missing"  # still "inside" after the event ended
ATT_ELIGIBLE = "eligible"          # enough time inside for a certificate
ATT_BELOW = "below"                # attended, but under the threshold
ATT_LEGACY = "legacy"              # checked in before exit scans existed
ATTENDANCE_STATE_LABELS = {
    ATT_ABSENT: "Did not attend",
    ATT_INSIDE: "Inside now",
    ATT_EXIT_MISSING: "Exit missing",
    ATT_ELIGIBLE: "Eligible",
    ATT_BELOW: "Below threshold",
    ATT_LEGACY: "Checked in (no exit record)",
}
ATTENDANCE_STATE_TONES = {
    ATT_ABSENT: "neutral", ATT_INSIDE: "info", ATT_EXIT_MISSING: "warning",
    ATT_ELIGIBLE: "success", ATT_BELOW: "danger", ATT_LEGACY: "success",
}
DEFAULT_SESSION_TITLE = "Main programme"
# Minutes past the planned start before a session counts as starting late.
SESSION_LATE_GRACE_MINUTES = 5

STATUS_LABELS = {
    DRAFT: "Draft",
    SUBMITTED: "Pending approval",
    APPROVED: "Approved",
    PUBLISHED: "Published",
    REJECTED: "Rejected",
    COMPLETED: "Completed",
}

# --- Events ------------------------------------------------------------
CATEGORIES = (
    "Workshop",
    "Seminar",
    "Hackathon",
    "Cultural",
    "Sports",
    "Competition",
    "Career",
    "Community",
)
CATEGORY_ICONS = {
    "Workshop": "bi-tools",
    "Seminar": "bi-mic",
    "Hackathon": "bi-code-slash",
    "Cultural": "bi-music-note-beamed",
    "Sports": "bi-trophy",
    "Competition": "bi-award",
    "Career": "bi-briefcase",
    "Community": "bi-people",
}

# --- Registration / attendance ----------------------------------------
REG_CONFIRMED = "confirmed"
REG_CANCELLED = "cancelled"

# --- Logistics ---------------------------------------------------------
TASK_PENDING = "pending"
TASK_IN_PROGRESS = "in_progress"
TASK_COMPLETED = "completed"
TASK_STATUSES = (TASK_PENDING, TASK_IN_PROGRESS, TASK_COMPLETED)
TASK_LABELS = {
    TASK_PENDING: "Pending",
    TASK_IN_PROGRESS: "In progress",
    TASK_COMPLETED: "Completed",
}

# (title, area, default assignee team)
DEFAULT_TASKS = (
    ("Venue booked and prepared", "Venue", "Venue team"),
    ("Projector tested", "Equipment", "AV team"),
    ("Microphone tested", "Equipment", "AV team"),
    ("Speakers tested", "Equipment", "AV team"),
    ("Seating arranged", "Seating", "Venue team"),
    ("Refreshments confirmed", "Refreshments", "Catering team"),
    ("Registration desk set up", "Registration desk", "Desk team"),
    ("Internet connectivity checked", "Equipment", "IT team"),
    ("Power supply and extensions checked", "Equipment", "Electrical team"),
    ("Volunteers briefed", "Volunteers", "Volunteer lead"),
    ("Certificates prepared", "Certificates", "Organizer"),
)

# --- Volunteering ------------------------------------------------------
APP_PENDING = "pending"
APP_APPROVED = "approved"
APP_REJECTED = "rejected"

# --- Announcements -----------------------------------------------------
AUDIENCES = ("all", "students", "organizers", "logistics")
AUDIENCE_LABELS = {
    "all": "Everyone",
    "students": "Students",
    "organizers": "Organizers",
    "logistics": "Logistics Team",
}

# --- Achievements (code, title, description, icon) --------------------
ACHIEVEMENTS = (
    ("first_step", "First Step", "Registered for your first event.", "bi-flag"),
    ("showing_up", "Showing Up", "Checked in at an event with your QR code.", "bi-qr-code-scan"),
    ("regular", "Regular", "Attended three or more events.", "bi-calendar-check"),
    ("certified", "Certified", "Earned a certificate of participation.", "bi-patch-check"),
    ("volunteer", "Volunteer", "Approved as an event volunteer.", "bi-hand-thumbs-up"),
    ("curious_mind", "Curious Mind", "Asked the AI Event Assistant a question.", "bi-chat-square-text"),
    ("profile_ready", "Profile Ready", "Completed your student profile.", "bi-person-check"),
)

DEPARTMENTS = (
    "Computer Science & Engineering",
    "Artificial Intelligence & Data Science",
    "Electronics & Communication",
    "Mechanical Engineering",
    "Civil Engineering",
    "Management Studies",
    "Humanities",
)

# --- Student username pattern ---------------------------------------------
# firstname.lastname, lowercase letters only, optional two-digit suffix
# (01-99) added when the plain name is already taken.
USERNAME_PATTERN = r"^[a-z]{2,24}\.[a-z]{2,24}(0[1-9]|[1-9][0-9])?$"
USERNAME_EXAMPLE = "firstname.lastname"
# Staff accounts are provisioned by the hierarchy, not self-service.
STAFF_USERNAME_PATTERN = r"^[a-z][a-z0-9_]{2,29}$"

BRANCHES = (
    "B.Tech", "M.Tech", "BBA", "MBA", "B.A.", "M.A.", "B.Sc.", "M.Sc.", "Other",
)

# (value, label) pairs for <select> fields in templates
DEPARTMENT_OPTIONS = tuple((d, d) for d in DEPARTMENTS)
BRANCH_OPTIONS = tuple((b, b) for b in BRANCHES)
SEMESTER_OPTIONS = tuple((str(n), f"Semester {n}") for n in range(1, 9))
CATEGORY_OPTIONS = tuple((c, c) for c in CATEGORIES)
AUDIENCE_OPTIONS = tuple((k, AUDIENCE_LABELS[k]) for k in AUDIENCES)
TASK_STATUS_OPTIONS = tuple((k, TASK_LABELS[k]) for k in TASK_STATUSES)

# --- Event activity trail -----------------------------------------------------
# Every step of an event's review is recorded once and shown as one timeline
# to the Organizer and the Department.
ACT_SUBMITTED = "proposal.submitted"
ACT_WITHDRAWN = "proposal.withdrawn"
ACT_REVIEW_OPENED = "proposal.review_opened"
ACT_APPROVED = "proposal.approved"
ACT_REJECTED = "proposal.rejected"
ACT_PUBLISHED = "event.published"
ACT_COMPLETED = "event.completed"
ACT_CHANGE_REQUESTED = "change.requested"
ACT_CHANGE_UPDATED = "change.updated"
ACT_CHANGE_WITHDRAWN = "change.withdrawn"
ACT_CHANGE_OPENED = "change.review_opened"
ACT_CHANGE_APPROVED = "change.approved"
ACT_CHANGE_REJECTED = "change.rejected"
ACT_TEMPLATE_SUBMITTED = "template.submitted"
ACT_TEMPLATE_OPENED = "template.review_opened"
ACT_TEMPLATE_APPROVED = "template.approved"
ACT_TEMPLATE_REJECTED = "template.rejected"
ACT_SCHEDULE_ADJUSTED = "schedule.adjusted"
ACT_CERTIFICATES_ISSUED = "certificates.issued"
ACT_REMARKS_SEEN = "remarks.seen"
ACT_ATTENDANCE_EDITED = "attendance.edited"
ACT_CERTIFICATE_REVOKED = "certificate.revoked"

# code -> (label, Bootstrap icon, tone)
ACTIVITY = {
    ACT_SUBMITTED: ("Proposal submitted for review", "bi-send", "info"),
    ACT_WITHDRAWN: ("Proposal moved back to draft", "bi-arrow-counterclockwise", "neutral"),
    ACT_REVIEW_OPENED: ("Proposal opened for review", "bi-eye", "info"),
    ACT_APPROVED: ("Proposal approved", "bi-check-circle", "success"),
    ACT_REJECTED: ("Proposal rejected", "bi-x-circle", "danger"),
    ACT_PUBLISHED: ("Event published", "bi-broadcast", "success"),
    ACT_COMPLETED: ("Event marked completed", "bi-flag", "success"),
    ACT_CHANGE_REQUESTED: ("Changes requested by the organizer", "bi-pencil-square", "info"),
    ACT_CHANGE_UPDATED: ("Requested changes updated", "bi-pencil-square", "info"),
    ACT_CHANGE_WITHDRAWN: ("Requested changes withdrawn", "bi-arrow-counterclockwise", "neutral"),
    ACT_CHANGE_OPENED: ("Requested changes opened for review", "bi-eye", "info"),
    ACT_CHANGE_APPROVED: ("Requested changes approved", "bi-check-circle", "success"),
    ACT_CHANGE_REJECTED: ("Requested changes rejected", "bi-x-circle", "danger"),
    ACT_TEMPLATE_SUBMITTED: ("Certificate design submitted", "bi-award", "info"),
    ACT_TEMPLATE_OPENED: ("Certificate design opened for review", "bi-eye", "info"),
    ACT_TEMPLATE_APPROVED: ("Certificate design approved", "bi-check-circle", "success"),
    ACT_TEMPLATE_REJECTED: ("Changes asked for on the certificate design", "bi-chat-left-text", "danger"),
    ACT_SCHEDULE_ADJUSTED: ("Schedule adjusted", "bi-clock-history", "neutral"),
    ACT_CERTIFICATES_ISSUED: ("Certificates issued", "bi-patch-check", "success"),
    ACT_REMARKS_SEEN: ("Remarks read by the organizer", "bi-check2-all", "neutral"),
    ACT_ATTENDANCE_EDITED: ("Attendance corrected by the organizer", "bi-pencil-square", "warning"),
    ACT_CERTIFICATE_REVOKED: ("Certificate revoked", "bi-x-octagon", "danger"),
}
ACTIVITY_ACTIONS = tuple(ACTIVITY)

# What the Department reviews: kind -> (opened action, actions that start a
# new round of review, decisions that close it).
REVIEW_PROPOSAL = "proposal"
REVIEW_CHANGE = "change"
REVIEW_TEMPLATE = "template"
REVIEW_KINDS = {
    REVIEW_PROPOSAL: (ACT_REVIEW_OPENED, (ACT_SUBMITTED,), (ACT_APPROVED, ACT_REJECTED)),
    REVIEW_CHANGE: (ACT_CHANGE_OPENED, (ACT_CHANGE_REQUESTED, ACT_CHANGE_UPDATED),
                    (ACT_CHANGE_APPROVED, ACT_CHANGE_REJECTED)),
    REVIEW_TEMPLATE: (ACT_TEMPLATE_OPENED, (ACT_TEMPLATE_SUBMITTED,),
                      (ACT_TEMPLATE_APPROVED, ACT_TEMPLATE_REJECTED)),
}
# Decisions whose remarks the organizer is expected to read.
DECISION_ACTIONS = tuple(a for _o, _s, decisions in REVIEW_KINDS.values() for a in decisions)

# --- Student queries ----------------------------------------------------------
# A student writes to the Organizing Committee; the Organizer replies; the
# Department reads every thread and can moderate it, but never replies.
QUERY_OPEN = "open"            # waiting for the Organizer
QUERY_ANSWERED = "answered"    # the Organizer replied; waiting for the student
QUERY_RESOLVED = "resolved"
QUERY_STATUSES = (QUERY_OPEN, QUERY_ANSWERED, QUERY_RESOLVED)
QUERY_STATUS_LABELS = {
    QUERY_OPEN: "Open",
    QUERY_ANSWERED: "Answered",
    QUERY_RESOLVED: "Resolved",
}
QUERY_CATEGORIES = {
    "certificate": "Certificate",
    "registration": "Registration",
    "attendance": "Attendance",
    "event_info": "Event information",
    "other": "Other",
}
QUERY_CATEGORY_OPTIONS = tuple(QUERY_CATEGORIES.items())
QUERY_MAX_PER_DAY = 5              # new queries one student may raise in 24 hours
QUERY_MAX_MESSAGE_CHARS = 2000
QUERY_ATTACHMENT_MB = 5
QUERY_ATTACHMENT_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "pdf")
QUERY_OVERDUE_HOURS = 48           # an unanswered query older than this is overdue

# What the Department (or a report) did to a thread or a person.
MOD_REPORTED = "reported"
MOD_REPORT_REVIEWED = "report_reviewed"
MOD_WARNED = "warned"
MOD_SUSPENDED = "suspended"
MOD_RESTORED = "restored"
MOD_BLOCKED = "blocked"
MOD_UNBLOCKED = "unblocked"
MODERATION_LABELS = {
    MOD_REPORTED: "Reported",
    MOD_REPORT_REVIEWED: "Report reviewed, no action needed",
    MOD_WARNED: "Warning issued",
    MOD_SUSPENDED: "Conversation suspended",
    MOD_RESTORED: "Conversation restored",
    MOD_BLOCKED: "Blocked from raising new queries",
    MOD_UNBLOCKED: "Allowed to raise queries again",
}
MODERATION_ACTIONS = tuple(MODERATION_LABELS)
# Who a warning or suspension is about.
ABOUT_STUDENT = "student"
ABOUT_ORGANIZER = "organizer"
ABOUT_BOTH = "both"
ABOUT_OPTIONS = ((ABOUT_STUDENT, "The student"), (ABOUT_ORGANIZER, "The Organizing Committee"),
                 (ABOUT_BOTH, "Both sides"))

# --- Event feedback -----------------------------------------------------------
# Students who attended rate the event once it is over. Each question is 1-5;
# "speakers" may be skipped for events without speakers.
FEEDBACK_QUESTIONS = (
    ("content", "Content and topics"),
    ("speakers", "Speakers and presenters"),
    ("venue", "Venue and arrangements"),
    ("organisation", "Organisation and timing"),
)
FEEDBACK_OPTIONAL = ("speakers",)
FEEDBACK_SCALE = {1: "Poor", 2: "Fair", 3: "Good", 4: "Very good", 5: "Excellent"}
FEEDBACK_MAX_COMMENT = 1000

# --- Certificate types --------------------------------------------------------
# Participation goes to every eligible attendee (attendance threshold). The
# Organizer hand-picks who gets the others. A student holds at most one
# active certificate of each type per event (one per name for custom awards).
CERT_PARTICIPATION = "participation"
CERT_APPRECIATION = "appreciation"
CERT_MERIT = "merit"
CERT_CUSTOM = "custom"
CERT_TYPES = (CERT_PARTICIPATION, CERT_APPRECIATION, CERT_MERIT, CERT_CUSTOM)
CERT_AWARD_TYPES = (CERT_APPRECIATION, CERT_MERIT, CERT_CUSTOM)   # hand-picked
CERT_TYPE_LABELS = {
    CERT_PARTICIPATION: "Participation",
    CERT_APPRECIATION: "Appreciation",
    CERT_MERIT: "Merit",
    CERT_CUSTOM: "Custom award",
}
CERT_TYPE_TONES = {CERT_PARTICIPATION: "info", CERT_APPRECIATION: "success",
                   CERT_MERIT: "warning", CERT_CUSTOM: "neutral"}
# Default wording of the hand-picked types. The Organizer may change it in the
# certificate design; the Department approves it with the rest of the design.
CERT_TYPE_DEFAULT_WORDING = {
    CERT_APPRECIATION: {
        "title": "Certificate of Appreciation",
        "body": "in appreciation of {achievement} at {event_title}, held on {event_date} "
                "at {venue}.",
    },
    CERT_MERIT: {
        "title": "Certificate of Merit",
        "body": "for {achievement} in {event_title}, held on {event_date} at {venue}.",
    },
    CERT_CUSTOM: {
        "title": "{award_name}",
        "body": "is honoured with the {award_name} at {event_title}, held on {event_date} "
                "at {venue}. {achievement}",
    },
}
# Used for {achievement} when an Appreciation certificate has none typed in.
CERT_DEFAULT_ACHIEVEMENT = "their valuable contribution"
