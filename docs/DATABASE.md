# Database guide

SQLAlchemy models live in `app/models.py`. SQLite is used locally; the same models run on PostgreSQL (tested on PostgreSQL 16).

## Entity relationships

```
User ─┬─< Event (organizer_id)              Event ─┬─< EventDocument
      ├─< Event (reviewed_by_id)                   ├─< Registration ──1 Attendance
      ├─1 StudentProfile                           ├─< LogisticsTask
      ├─< Notification                             ├─< VolunteerOpportunity ─< VolunteerApplication >─ User
      └─< UserAchievement >─ Achievement           ├─< Announcement
Club ─< Event                                      └─< Certificate >─ User (student)
```

## Tables

| Table | Purpose | Key constraints |
|-------|---------|-----------------|
| `users` | All four roles in one table (`role` column) | `username` and `email` unique; `role`, `account_status` and `verification_status` validated by CHECK constraints; a student must have a verification status, staff must not; **partial unique indexes allow only one Organizer and one Logistics row** |
| `student_profiles` | Student details: photo, phone, department, branch, semester, section, optional student ID, skills, interests, bio, links | one per user (`user_id` unique); `enrollment_no` optional, unique when present |
| `audit_logs` | Who did what to whom, when and why | actor, target, action, reason, timestamp; written for verification decisions and staff account changes |
| `clubs` | Communities that host events | `name` unique |
| `events` | The event and its lifecycle `status` | index on (`status`, `event_date`); status validated; `min_attendance_percent` (1-100, default 75) is the certificate threshold |
| `event_sessions` | The schedule: one row per session, with Logistics progress | `status` upcoming / in_progress / done / skipped (CHECK); CHECK `start_time < end_time`; `actual_start` / `actual_end` recorded on the day; deleted with the event |
| `certificate_templates` | An event's custom certificate design | one per event (`event_id` unique); `status` draft / pending / approved / rejected (CHECK); `config` = working copy (JSON), `approved_config` = last approved design |
| `event_change_requests` | Organizer edits to approved/published events, waiting for the Department | `status` pending / approved / rejected / withdrawn (CHECK); **partial unique index: at most one pending request per event**; `proposed` (JSON form values) and `changes` (JSON before/after) |
| `event_activities` | The activity trail: one row per step of the review (submitted, opened for review, approved, remarks read ...). Rows are only added, never edited | `action` is one of `constants.ACTIVITY`; `note` holds remarks; index on (`event_id`, `action`); deleted with the event |
| `student_queries` | One conversation a student raised with the Organizing Committee | `code` unique (`Q-2026-0042`); `status` open / answered / resolved (CHECK); `awaiting_since` and `first_response_at` drive the response-time figures; `reported_at` and `suspended_at` are the moderation flags; `event_id` optional |
| `query_messages` | The messages of a conversation, with at most one private attachment each | deleted only with the conversation |
| `query_moderation` | Reports, warnings, suspensions, restores and blocks, with the person each one is about | `target_id` gives the per-person record |
| `certificates` (types) | Since migration 0011 each certificate has a `cert_type` (participation / appreciation / merit / custom, CHECK), `award_name` (custom awards), `achievement` ("awarded for"), and `revoked_at` / `revoked_by_id` / `revoke_reason` | **partial unique index `uq_certificates_active`: one active certificate per student, event, type and award name** (revoked ones do not count, so a certificate can be reissued) |
| `event_feedback` | One attendee's ratings of an event (content, speakers, venue, organisation, 1-5) and an optional comment | unique (`student_id`, `event_id`); CHECK 1-5 on each rating, `rating_speakers` may be NULL (no speakers); deleted with the event. `events.feedback_required` (default on for new events, off for events that existed before) gates the certificate download |
| `event_documents` | Uploaded official PDFs | `stored_filename` unique; `extracted_text` holds the PDF text with `[[Page N]]` markers |
| `registrations` | A student's registration | **unique (`student_id`, `event_id`)**; `reg_code` unique |
| `attendances` | That a student came at all (first check-in) | **`registration_id` unique**: one row per registration |
| `attendance_visits` | Every stay inside: entry time and exit time | **partial unique index: one open visit (no exit) per attendance**, so a student cannot be "inside" twice; CHECK exit ≥ entry; `exit_method` = qr / manual / corrected (entered later by the organizer, with `exit_reason`) / edited (added by the organizer); `edited_at`, `edited_by_id`, `edit_reason` record the last organizer correction (full history in `audit_logs`) |
| `logistics_tasks` | Event-day checklist | status: pending / in_progress / completed |
| `volunteer_opportunities` / `volunteer_applications` | Volunteer roles and applications | unique (`opportunity_id`, `student_id`) |
| `certificates` | Issued certificates | unique (`student_id`, `event_id`); `cert_code` unique; `template_snapshot` (JSON) freezes the approved design used, `NULL` = default design |
| `announcements` | Messages with an audience | audience: all / students / organizers / logistics |
| `notifications` | In-app notifications | per user, `is_read` |
| `achievements` / `user_achievements` | Achievement definitions and awards | unique (`user_id`, `achievement_id`) |

## Users: two separate statuses

| Column | Values | Meaning |
|--------|--------|---------|
| `account_status` | `ACTIVE`, `INACTIVE`, `SUSPENDED` | May this account sign in? Inactive/suspended users are signed out immediately |
| `verification_status` | `PENDING`, `VERIFIED`, `REJECTED`, `SUSPENDED` (students only) | Is this student a Verified CollegeHub Member? |

Other user columns: `password_hash` (scrypt, never shown or logged), `must_change_password`, `verification_reason`, `verification_correction`, `verified_at`, `verified_by_id`, `is_demo`.

The "exactly one Organizer / Logistics" rule is enforced by the database, not only by code:

```
CREATE UNIQUE INDEX uq_users_single_organizer ON users (role) WHERE role = 'organizer';
CREATE UNIQUE INDEX uq_users_single_logistics ON users (role) WHERE role = 'logistics';
```

(Partial unique indexes work on SQLite and PostgreSQL.) A second insert fails even if two requests race.

Event `status` values: `DRAFT`, `SUBMITTED`, `APPROVED`, `REJECTED`, `PUBLISHED`, `COMPLETED`. Events also store department, faculty coordinator, eligibility, schedule, rules and contact details.

## Cascades

Deleting an **event** deletes its documents, registrations, attendance, tasks, opportunities, certificates and announcements (`cascade="all, delete-orphan"`). Deleting a **user** deletes their profile, notifications and achievements. In practice organizers can only delete *draft* events, which have none of these children.

## Timestamps

All timestamps are naive datetimes in college time (`APP_TIMEZONE`, default `Asia/Kolkata`) produced by `app.utils.now()`. Using one convention avoids mixing timezone-aware and naive values in comparisons such as "is the deadline past?".

## Migrating to PostgreSQL

1. Create an empty database and set `DATABASE_URL=postgresql://user:password@host/dbname` (the legacy `postgres://` prefix is rewritten automatically).
2. Run `flask --app wsgi init-db`. It applies the Alembic migrations in `migrations/` and creates every table.
3. Optionally load demo data with `flask --app wsgi seed` (it also brings the schema up to date first).

## Migrations

The schema is managed with Flask-Migrate (Alembic). Each change to `app/models.py` comes with a migration file in `migrations/versions/`, so existing databases are **altered in place and keep their data**. `flask --app wsgi init-db` is the single command that brings any database up to date:

| Database | What `init-db` does |
|---|---|
| Empty | Runs every migration (creates the tables) |
| Created before migrations existed (by `db.create_all()`) | Marks it as the baseline revision `0001`, keeps the data, then runs newer migrations |
| Already migrated | Runs only the pending migrations (nothing if up to date) |

`flask --app wsgi seed --reset` drops every table (including Alembic's `alembic_version`) and rebuilds the schema from the migrations. Use it only on demo databases. See the Developer Manual for how to write a migration.
