# CollegeHub

**The college event, student engagement and operations platform** for the University of Kashmir, North Campus.

CollegeHub runs the whole life of a campus event in one place: proposal, Department review, publication, registration, QR tickets, entry and exit scanning at the door, the event-day schedule, logistics, feedback and verifiable certificates. Students can ask a document-grounded **AI Event Assistant** that never guesses, raise **queries** with the organizing team, volunteer and collect achievements.

> Python · Flask · Jinja2 · Bootstrap 5 · vanilla JavaScript · SQLAlchemy · SQLite / PostgreSQL. No React, no TypeScript, no Docker. Every front-end asset is self-hosted.

---

## Contents

1. [Why CollegeHub](#1-why-collegehub)
2. [Roles](#2-roles)
3. [Features](#3-features)
4. [Technology](#4-technology)
5. [Architecture](#5-architecture)
6. [Project structure](#6-project-structure)
7. [Getting started](#7-getting-started)
8. [Configuration](#8-configuration)
9. [Database and demo data](#9-database-and-demo-data)
10. [Demo accounts](#10-demo-accounts)
11. [Testing and code quality](#11-testing-and-code-quality)
12. [Deployment](#12-deployment)
13. [Documentation](#13-documentation)
14. [Limitations and future scope](#14-limitations-and-future-scope)
15. [Author](#15-author)

---

## 1. Why CollegeHub

Most campus events still run on WhatsApp groups, paper forms and spreadsheets. Proposals are not tracked, attendance is on paper and easy to fake, logistics are remembered on the morning of the event, certificates take weeks, and students keep asking the same questions. CollegeHub replaces all of that with one platform where every step is recorded, checked on the server and visible to the people who need it.

## 2. Roles

There are exactly four roles, each with its own workspace.

| Role | What they do |
|------|--------------|
| **Student** | Discover and register for events, show a QR ticket, ask the AI assistant, give feedback, raise queries, collect certificates and achievements, volunteer |
| **Organizer** (one account) | Verify students, propose and run events, answer student queries, correct attendance, issue certificates and awards, manage the Logistics account |
| **Logistics Team** (one account) | Work the event-day checklist, tick off sessions, scan students in and out at the door |
| **Department** | Institutional oversight: review and approve proposals, changes and certificate designs, monitor events, moderate student queries, manage the Organizer account |

**Hierarchy:** Department → the one Organizer account → the one Logistics account. Students register themselves and are verified by the Organizer. There is no separate "admin" role. (Internally the Department role is stored as `faculty`; everything people see says Department.)

## 3. Features

### Events from proposal to completion
- **Lifecycle**: Draft → Submitted → Approved / Rejected → Published → Completed. Every transition is checked on the server: who may make it and from which state.
- **Session schedule** in the proposal; on the day the Logistics Team marks each session in progress, done or skipped, with planned-versus-actual times.
- **Changes to live events** go to the Department as a change request with a before/after table. Registrations, tickets and attendance are never touched.
- **Venue clash warnings** when two events book the same venue at overlapping times.
- **Activity trail**: one timeline per event of every review step. The Organizer is told the moment the Department opens a proposal ("under review") and at every decision, and the Department sees when its remarks were read.

### Registration and attendance
- Unique registration IDs (e.g. `CH-2026-004-7K2QX`) with duplicate, deadline and capacity checks. The event row is locked while a seat is taken, so the last seat cannot be sold twice.
- **Signed QR tickets.** The door scanner records every **entry and exit**, adds up the time spent inside the event window, and a database constraint stops a student from being "inside" twice.
- **Attendance corrections**: the Organizer can change any check-in or check-out, add a missed visit or remove a mistaken scan, always with a reason. Each record shows who scanned each time; every change is audited, shown to the Department and sent to the student.

### Certificates
- **Participation** certificates for every verified attendee who stayed at least the event's threshold (75% by default).
- **Appreciation, Merit and custom awards** (e.g. *Best Speaker Award*) that the Organizer gives to chosen students, with what they were awarded for. Volunteers are suggested first.
- **Custom designs**: colour theme, logos, background and up to three e-signatures, with wording for each certificate type. The Department approves a design before it is used, and each certificate keeps the design it was issued with.
- **Public verification** by QR code or ID, from the certificate or the site footer. Certificates can be **revoked** with a reason; the verification page then says so.

### Feedback and queries
- **Event feedback**: attendees rate content, speakers, venue and organisation from 1 to 5 and can comment. The Organizer sees averages, the spread and anonymous comments; the Department sees names. Feedback can be required before the certificate download (on for new events).
- **Student queries**: any student can write to the Organizing Committee at any time (certificate, registration, attendance, event information, other) with a query number and an optional image or PDF. The Organizer answers from an inbox that shows the student's registration, time inside and certificates for the linked event, and must answer before marking a query resolved.
- **Department moderation**: the Department reads every conversation but never replies. It can send a warning, suspend a conversation (read-only for both sides), restore it, or stop a student from raising new queries, and it sees overdue queries and average response times.

### AI Event Assistant
Answers only from the official event listing and uploaded PDFs, cites the file and page, and says "I couldn't find that" instead of guessing. Works offline with no API key (extractive mode) or with Anthropic or any OpenAI-compatible model. Each user can ask up to 20 questions per 10 minutes.

### Accounts and security
- Member verification (approve, reject with reason, request corrections, suspend), password reset by e-mail, staff passwords managed by their manager with a forced change.
- Hashed passwords, CSRF protection, role checks on every route and again in the services, safe file uploads, login throttling, security headers and friendly error pages.

### Also included
Volunteering, announcements, achievements, notifications, per-role dashboards and analytics, CSV exports, and a mobile-friendly design with a bottom navigation bar for students.

## 4. Technology

| Layer | Choice |
|-------|--------|
| Backend | Python 3.10+, Flask 3, Flask-SQLAlchemy, Flask-Migrate (Alembic), Flask-Login, Flask-WTF |
| Database | SQLite locally; PostgreSQL in production (psycopg 3). Tested on both |
| Front end | Jinja2, Bootstrap 5.3, Bootstrap Icons, Inter and Bricolage Grotesque fonts, a custom CSS design system, vanilla JavaScript. All self-hosted under `app/static/vendor/` |
| QR | `qrcode` to generate, `html5-qrcode` to scan with the browser camera |
| PDF | `reportlab` for certificates, `pypdf` to read uploaded documents, Pillow for images |
| AI | Optional provider via environment variables; offline mode needs nothing |
| E-mail | Resend, with SMTP as a fallback |
| Quality | `pytest` (450 tests), `ruff`, GitHub Actions CI |

## 5. Architecture

```
Browser ──► Flask routes (app/routes/*) ──► Services (app/services/*) ──► SQLAlchemy models ──► SQLite / PostgreSQL
              thin: read input,               every business rule,
              check the role, render          validation and permission
              ▼
        Jinja templates (app/templates) + static CSS/JS (app/static)
```

Routes stay thin. Rules such as "who may approve this", "is this scan valid" or "can this query be resolved" live in services, so they are tested without a browser. Schema changes ship as migrations. See `docs/ARCHITECTURE.md` and `docs/DEVELOPER_MANUAL.md`.

## 6. Project structure

```
campushub/
├── app/
│   ├── __init__.py          # application factory, error handlers, security headers
│   ├── config.py            # configuration from environment variables
│   ├── constants.py         # roles, statuses, labels, certificate types, ...
│   ├── models.py            # all database models
│   ├── decorators.py        # role_required, verified_required
│   ├── cli.py               # flask init-db, seed, create-department
│   ├── seed.py              # realistic demo data
│   ├── routes/              # main, auth, student, organizer, faculty (Department), logistics, api
│   ├── services/            # events, registration, attendance, sessions, certificates, feedback,
│   │   └── ai/              #   queries, activity, accounts, verification, documents, ...
│   ├── templates/           # layouts, partials, macros, one folder per role
│   └── static/              # css/app.css, js/, img/, vendor/ (Bootstrap, icons, fonts, QR library)
├── migrations/              # Alembic migrations 0001-0011
├── tests/                   # pytest suite
├── docs/                    # manuals, demo script and checklists
├── .github/                 # CI workflow, issue and PR templates
├── requirements.txt         # what the server needs
├── requirements-dev.txt     # plus pytest, pytest-xdist and ruff
├── ruff.toml
└── wsgi.py                  # production entry point
```

## 7. Getting started

```bash
git clone https://github.com/aarif-ai/CampusHub.git campushub
cd campushub
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt    # or requirements.txt to run only
cp .env.example .env                   # Windows: copy .env.example .env
flask --app wsgi init-db
flask --app wsgi seed
flask --app wsgi run --debug
```

Open <http://127.0.0.1:5000>. The QR **camera** works on `localhost` or HTTPS only (a browser rule); typing the registration ID always works as a fallback.

> **Moved the project folder?** A virtual environment cannot be moved. Delete `.venv` and create it again with the commands above.

## 8. Configuration

Settings come from environment variables, read from `.env`. Generate a secret key with `python -c "import secrets; print(secrets.token_hex(32))"`.

| Variable | Meaning |
|----------|---------|
| `APP_ENV` | `development`, `production` or `testing` |
| `SECRET_KEY` | Required in production. Signs sessions and QR tickets |
| `DATABASE_URL` | Empty = SQLite file in `instance/`. Or `postgresql://user:pass@host/db` |
| `UPLOAD_FOLDER`, `MAX_UPLOAD_MB` | Where uploads are stored, and the size limit |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL`, `AI_BASE_URL` | Optional. Leave `AI_API_KEY` empty for offline mode |
| `RESEND_API_KEY`, `MAIL_FROM` | E-mail through Resend (preferred) |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD` | SMTP fallback |
| `RESET_TOKEN_MAX_AGE` | Seconds a password-reset link stays valid (default 3600) |
| `DEMO_SHOW_RESET_LINK` | `1` shows the reset link on screen. Development only |
| `DEMO_PASSWORD` | Password of every seeded demo account. Change it before seeding anything public |
| `DEMO_FACULTY_USERNAME`, `DEMO_ORGANIZER_USERNAME`, `DEMO_LOGISTICS_USERNAME` | Optional overrides of the seeded staff usernames |

Never commit `.env`; it is git-ignored.

## 9. Database and demo data

The schema is managed by migrations in `migrations/`.

```bash
flask --app wsgi init-db          # create or upgrade; safe to run after every git pull
flask --app wsgi seed             # add demo data (skipped if already present)
flask --app wsgi seed --reset     # wipe everything, then seed again
```

`init-db` applies only the migrations your database is missing and keeps your data; a database made before migrations existed is upgraded in place.

The demo data has 1 Department, 1 Organizer and 1 Logistics account, 12 students in every verification state, 6 clubs, 8 events across the whole lifecycle, registrations with entry and exit times, schedules, logistics checklists, volunteers, Participation, Merit and Appreciation certificates, feedback, student queries, announcements, achievements, an activity trail and two official PDFs for the AI assistant.

On a real deployment there is no seeded Department account. Create the first one from the command line (the password is prompted, never stored):

```bash
flask --app wsgi create-department --username dept_example --email department@your-college.example --name "Dr. Example"
```

The Department then creates the Organizer account, and the Organizer creates the Logistics account.

## 10. Demo accounts

All demo accounts are fictional, use the reserved `demo.collegehub.test` domain and share the password in `DEMO_PASSWORD`. Log in with the username or the e-mail.

| Role | Username |
|------|----------|
| Department | `collegehub_department` |
| Organizer | `collegehub_org` |
| Logistics | `collegehub_logistics` |
| Student, verified | `aisha.khan`, `rayyan.dar`, `mehak.lone`, `umar.sheikh`, `hiba.mir`, `tariq.ganai`, `insha.nabi`, `faizan.yousuf` |
| Student, pending | `naveed.rashid`, `student.one` |
| Student, rejected (correction requested) | `sumaira.hamid` |
| Student, suspended | `irfan.peer` |

Good places to start: as `collegehub_org`, open **Intro to Machine Learning Workshop** (attendance, certificates, feedback, activity) and **Student queries**; as `collegehub_department`, open **Event proposals** and **Student queries**; as `aisha.khan`, open **Certificates** and **Help & queries**.

## 11. Testing and code quality

```bash
python -m pytest -q -n auto                                  # 450 tests, in-memory SQLite
TEST_DATABASE_URL=postgresql://... python -m pytest -q       # the same tests on PostgreSQL (empty database)
ruff check app tests migrations                              # lint
```

GitHub Actions runs `ruff` and the full test suite on every push and pull request. A test also checks that the migrations build exactly the schema the models describe. See `docs/TESTING_CHECKLIST.md` for the manual checklist.

## 12. Deployment

See `docs/DEPLOYMENT_MANUAL.md`. In short: start command `flask --app wsgi init-db && gunicorn wsgi:app --workers 2 --timeout 60`, and set `APP_ENV=production`, `SECRET_KEY` and `DATABASE_URL`. `init-db` applies pending migrations on every deploy.

## 13. Documentation

| Document | For |
|----------|-----|
| `docs/USER_MANUAL.md` | Everyone: how each role uses CollegeHub |
| `docs/DEVELOPER_MANUAL.md` | Developers: services, routes, rules and conventions |
| `docs/ARCHITECTURE.md` | The overall design and the permission model |
| `docs/DATABASE.md` | Every table, constraint and migration |
| `docs/DEPLOYMENT_MANUAL.md` | Running locally and on Render |
| `docs/GITHUB_MANUAL.md` | Branches, pull requests and reviews |
| `docs/DEMO_SCRIPT.md` | A 10-minute guided demo |
| `docs/TESTING_CHECKLIST.md`, `docs/SUBMISSION_CHECKLIST.md` | Manual testing and final submission |

## 14. Limitations and future scope

**Limitations**
- The offline AI mode is extractive: it quotes the best matching official sentences using keywords and synonyms and does not understand paraphrase. With an API key the model reads the same retrieved text, and its answer is still checked against it.
- Scanned PDFs without a text layer cannot be read by the assistant (the upload page warns the Organizer).
- Login, password-reset and AI-question limits are kept in memory, per server process.
- On free hosting, uploaded files are lost when the server restarts. Extracted PDF text is stored in the database, so the assistant keeps working.
- Verification relies on the Organizer's judgement of a student's profile; there is no link to a college registry (by design).

**Future scope**: e-mail for important notifications, waitlists for full events, calendar export, semantic search for the assistant, AI summaries of feedback, object storage for uploads, and a shared store (Redis) for rate limits when running several servers.

## 15. Author

Designed and built by **Aarif Mushtaq**, B.Tech Artificial Intelligence and Data Science, University of Kashmir (North Campus).

*Made with love by Aarif Mushtaq.* The credit appears in the site footer and at the bottom of every signed-in page.
