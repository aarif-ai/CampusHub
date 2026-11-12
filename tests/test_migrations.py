"""Migrations must build exactly the schema the models describe.

If a model changes without a matching migration, ``test_migrations_match_models``
fails: run ``flask --app wsgi db migrate -m "describe the change"``, review the
generated file in ``migrations/versions/`` and commit it with the model change.
"""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app import config as app_config
from app import create_app
from app.cli import BASELINE_REVISION, reset_database, upgrade_database
from app.extensions import db


@pytest.fixture()
def file_app(tmp_path, monkeypatch):
    """An app on a real SQLite file: migrations need a persistent database,
    which the in-memory test database is not."""
    class FileDbConfig(app_config.TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migrations.db'}"

    monkeypatch.setitem(app_config.CONFIGS, "migration_test", FileDbConfig)
    app = create_app("migration_test")
    app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")
    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


def _version():
    with db.engine.connect() as conn:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def test_app_start_does_not_create_tables(file_app):
    # Tables come only from migrations, never from create_app().
    assert inspect(db.engine).get_table_names() == []


def test_migrations_match_models(file_app):
    upgrade_database()
    with db.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), db.metadata)
    assert diff == [], f"Models changed without a migration: {diff}"


def test_upgrade_is_repeatable(file_app):
    upgrade_database()
    first = _version()
    upgrade_database()
    assert _version() == first


def test_existing_database_is_stamped_and_keeps_data(file_app):
    from flask_migrate import upgrade
    from app.models import Club
    # Recreate a database made before migrations existed: exactly the
    # baseline schema, without Alembic's version table.
    upgrade(revision=BASELINE_REVISION)
    with db.engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    db.session.add(Club(name="Legacy Club"))
    db.session.commit()

    message = upgrade_database()

    assert "Existing database" in message
    assert _version() != BASELINE_REVISION      # newer migrations were applied too
    assert Club.query.filter_by(name="Legacy Club").count() == 1


def test_reset_rebuilds_an_empty_schema(file_app):
    from app.models import Club
    upgrade_database()
    db.session.add(Club(name="Temporary"))
    db.session.commit()

    reset_database()

    assert Club.query.count() == 0
    assert _version() is not None


def test_baseline_revision_exists():
    from pathlib import Path
    versions = Path(__file__).resolve().parent.parent / "migrations" / "versions"
    assert any(p.name.startswith(f"{BASELINE_REVISION}_") for p in versions.glob("*.py"))


def test_department_rename_moves_demo_account_and_links(file_app):
    """0006: the seeded Faculty login becomes the Department login and old
    notification links follow the pages to /department/.

    Rows are written with plain SQL, not the models: the models describe the
    newest schema, which an older revision does not have yet."""
    from flask_migrate import downgrade, upgrade
    upgrade(revision="0005")

    def scalar(sql, **params):
        with db.engine.connect() as conn:
            return conn.execute(text(sql), params).scalar()

    add_user = text(
        "INSERT INTO users (username, name, email, password_hash, role, account_status, "
        "must_change_password, correction_requested, is_demo, created_at) "
        "VALUES (:username, 'Someone', :email, 'x', 'faculty', 'ACTIVE', :no, :no, :demo, "
        "'2026-01-01 00:00:00')")
    add_note = text(
        "INSERT INTO notifications (user_id, message, link, is_read, created_at) "
        "VALUES (:user, 'note', :link, :no, '2026-01-01 00:00:00')")
    with db.engine.begin() as conn:
        conn.execute(add_user, {"username": "collegehub_faculty", "no": False, "demo": True,
                                "email": "faculty@demo.collegehub.test"})
        conn.execute(add_user, {"username": "collegehub_faculty2", "no": False, "demo": False,
                                "email": "real@college.example"})
        demo_id = conn.execute(
            text("SELECT id FROM users WHERE username = 'collegehub_faculty'")).scalar()
        for link in ("/faculty/events/3/review", "/organizer/events/3"):
            conn.execute(add_note, {"user": demo_id, "link": link, "no": False})

    upgrade(revision="0006")

    assert scalar("SELECT email FROM users WHERE username = 'collegehub_department'") == \
        "department@demo.collegehub.test"
    assert scalar("SELECT COUNT(*) FROM users WHERE username = 'collegehub_faculty2'") == 1
    with db.engine.connect() as conn:
        links = sorted(row[0] for row in conn.execute(text("SELECT link FROM notifications")))
    assert links == ["/department/events/3/review", "/organizer/events/3"]

    downgrade(revision="0005")
    assert scalar("SELECT COUNT(*) FROM users WHERE username = 'collegehub_faculty'") == 1
    assert scalar("SELECT COUNT(*) FROM notifications "
                  "WHERE link = '/faculty/events/3/review'") == 1


def test_existing_certificates_become_participation(file_app):
    """0011: old certificates keep working as Participation certificates."""
    from flask_migrate import downgrade, upgrade
    upgrade(revision="0010")
    with db.engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO users (username, name, email, password_hash, role, account_status, "
            "must_change_password, correction_requested, is_demo, verification_status, "
            "created_at) VALUES ('old.student', 'Old', 'old@x.test', 'x', 'student', 'ACTIVE', "
            ":no, :no, :no, 'VERIFIED', '2026-01-01 00:00:00')"), {"no": False})
        conn.execute(text(
            "INSERT INTO events (title, description, category, venue, event_date, start_time, "
            "end_time, capacity, registration_deadline, status, organizer_id, created_at, "
            "updated_at, min_attendance_percent, feedback_required) VALUES ('Old', 'An old event.', "
            "'Workshop', 'Hall', '2026-01-02', '10:00:00', '12:00:00', 10, '2026-01-01 09:00:00', "
            "'completed', 1, '2026-01-01 00:00:00', '2026-01-01 00:00:00', 75, :no)"), {"no": False})
        conn.execute(text(
            "INSERT INTO certificates (cert_code, student_id, event_id, issued_at) "
            "VALUES ('CERT-OLD-1', 1, 1, '2026-01-03 00:00:00')"))

    upgrade(revision="0011")
    with db.engine.connect() as conn:
        row = conn.execute(text("SELECT cert_type, award_name, revoked_at FROM certificates")).one()
    assert tuple(row) == ("participation", "", None)

    downgrade(revision="0010")
    with db.engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM certificates")).scalar() == 1
