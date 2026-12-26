# CampusHub

A web app that runs a campus event from the first proposal to the certificate. I built it for the University of Kashmir, North Campus, where events are mostly run on WhatsApp groups, paper forms and spreadsheets.

The app was first called CollegeHub. The demo usernames and a few internal names still use it.

## Who uses it

| Role | What they do |
|---|---|
| Student | Registers for events, shows a QR ticket, gives feedback, downloads certificates |
| Organizer (one account) | Verifies students, proposes and runs events, corrects attendance, issues certificates |
| Logistics (one account) | Scans students in and out, works through the event-day checklist |
| Department | Approves or rejects proposals, changes and certificate designs |

In the code, the Department role is still stored as `faculty`.

## What it does

- **Event approval.** An event goes Draft → Submitted → Approved or Rejected → Published → Completed. A rejected event can go back to Draft. The server checks who can make each move.
- **Registration.** Checks for duplicates, deadlines and capacity. The event row is locked while a seat is taken, so the last seat can't be given to two people.
- **QR attendance.** Tickets carry a signed token, so an edited code fails. The scanner records every entry and exit and adds up the time a student spent inside.
- **Certificates.** Verified students who stayed for at least 75% of the event (the default) get a PDF. Its QR code opens a public page that shows whether the certificate is real.
- **Feedback and questions.** Students rate events and send questions to the organizer. The Department can read the conversations and step in.

There is also an AI Event Assistant that is meant to answer questions from an event's PDFs. It isn't finished, so it's switched off by default. Set `AI_ASSISTANT_ENABLED=1` in `.env` to try it.

## How it's built

Python, Flask, SQLAlchemy, Alembic, Jinja2, Bootstrap 5 and plain JavaScript. It uses SQLite on a laptop and PostgreSQL in production.

```text
Browser -> routes (app/routes) -> services (app/services) -> models (app/models.py) -> database
```

Routes read the request and check the role. The rules live in the services, which means I can test them without a browser.

Some rules are enforced by the database as well as by the Python code. Two scans arriving together can both pass a check in Python, so a constraint stops a student from being "inside" twice. Partial unique indexes do the same job for "only one Organizer account" and "only one Logistics account".

I designed and built this on my own with AI assistance (Claude). Some commits list Claude as a co-author.

## Run it

Needs Python 3.10 or newer.

```bash
git clone https://github.com/aarif-ai/CampusHub.git
cd CampusHub
python -m venv .venv
.venv\Scripts\activate             # Linux or macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env             # Linux or macOS: cp .env.example .env
flask --app wsgi init-db
flask --app wsgi seed
flask --app wsgi run --debug
```

Open http://127.0.0.1:5000. The seeded accounts are made up, and they all use the `DEMO_PASSWORD` value from your `.env` file.

| Role | Username |
|---|---|
| Department | `collegehub_department` |
| Organizer | `collegehub_org` |
| Logistics | `collegehub_logistics` |
| Student | `aarif.mushtaq` |

The QR camera only works on localhost or HTTPS, because browsers block it elsewhere. You can always type the registration ID instead.

Settings are explained in `.env.example`. Before putting the app online, set your own `SECRET_KEY` and `DEMO_PASSWORD`. The steps are in the [deployment manual](docs/DEPLOYMENT_MANUAL.md).

## Tests

```bash
python -m pytest -q -n auto
ruff check app tests migrations
```

There are more than 350 test functions, which pytest runs as over 450 cases because some repeat with different inputs. GitHub Actions runs the tests and the linter on every push and pull request.

## Known limits

- It isn't deployed at the moment.
- The AI assistant finds text by keywords, so it misses questions worded differently from the document. It can't read scanned PDFs.
- Login limits are kept in memory, so they reset when the server restarts.
- On free hosting, uploaded files are lost when the server restarts.
- Student verification depends on the Organizer. There is no link to the college's records.

## More documentation

[User manual](docs/USER_MANUAL.md) · [Developer manual](docs/DEVELOPER_MANUAL.md) · [Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [Demo script](docs/DEMO_SCRIPT.md)

## Author

Aarif Mushtaq, B.Tech AI and Data Science, University of Kashmir, North Campus. [Portfolio](https://aarif-mushtaq.netlify.app) · [LinkedIn](https://www.linkedin.com/in/aarif-mushtaq-167708398)
