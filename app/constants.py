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
