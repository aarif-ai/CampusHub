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
    notification links follow the pages to /department/."""
    from flask_migrate import downgrade, upgrade
    from app.models import Notification, User
    upgrade(revision="0005")
    demo = User(name="Demo", username="collegehub_faculty", role="faculty",
                email="faculty@demo.collegehub.test", is_demo=True)
    real = User(name="Real", username="collegehub_faculty2", role="faculty",
                email="real@college.example")
    for user in (demo, real):
        user.set_password("Passw0rd!x")
    db.session.add_all([demo, real])
    db.session.flush()
    db.session.add_all([
        Notification(user_id=demo.id, message="old", link="/faculty/events/3/review"),
        Notification(user_id=demo.id, message="other", link="/organizer/events/3"),
    ])
    db.session.commit()
    db.session.remove()

    upgrade()

    assert User.query.filter_by(username="collegehub_department").one().email == \
        "department@demo.collegehub.test"
    assert User.query.filter_by(username="collegehub_faculty2").count() == 1   # untouched
    assert sorted(n.link for n in Notification.query.all()) == \
        ["/department/events/3/review", "/organizer/events/3"]
    db.session.remove()

    downgrade(revision="0005")
    assert User.query.filter_by(username="collegehub_faculty").count() == 1
    assert Notification.query.filter_by(link="/faculty/events/3/review").count() == 1
