"""Flask CLI commands: ``flask init-db``, ``flask seed`` and account set-up.

The schema is owned by Alembic migrations in ``migrations/``. ``init-db`` is
the one command that brings any database up to date, and it is safe to run on
every deploy (Render's start command runs it before gunicorn).
"""
import click
from flask_migrate import stamp, upgrade
from sqlalchemy import inspect, text

from app.extensions import db

# The first migration describes the schema that existed before migrations were
# introduced. Databases created back then by ``db.create_all()`` are stamped
# with it instead of having their tables created a second time.
BASELINE_REVISION = "0001"


def upgrade_database() -> str:
    """Bring the database to the latest migration. Returns what was done.

    * empty database          -> every migration runs (tables are created)
    * pre-migration database  -> stamped as the baseline, then newer
                                 migrations run (existing data is kept)
    * migrated database       -> only pending migrations run
    """
    tables = set(inspect(db.engine).get_table_names())
    note = ""
    if "alembic_version" not in tables and "users" in tables:
        stamp(revision=BASELINE_REVISION)
        note = "Existing database detected and marked as the baseline schema. "
    upgrade()
    return note + "Database schema is up to date."


def reset_database() -> None:
    """Drop every table, including Alembic's version table, then rebuild."""
    db.drop_all()
    with db.engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    upgrade()


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create or upgrade the database schema (safe to repeat)."""
        click.echo(upgrade_database())

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Drop all tables first (deletes data).")
    def seed(reset):
        """Fill the database with realistic demo data."""
        from app.seed import seed_demo_data
        if reset:
            reset_database()
        else:
            upgrade_database()
        summary = seed_demo_data()
        click.echo(summary)


def register_account_cli(app):
    """Provision the staff accounts that students can never create."""

    @app.cli.command("create-department")
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="Full name")
    @click.password_option()
    def create_department(username, email, name, password):
        """Create a Department account (not available through the website)."""
        _create_department_account(username, email, name, password)

    # Old name of the command, kept so existing notes and scripts still work.
    @app.cli.command("create-faculty", hidden=True)
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="Full name")
    @click.password_option()
    def create_faculty(username, email, name, password):
        """Old name of ``create-department``."""
        _create_department_account(username, email, name, password)

    def _create_department_account(username, email, name, password):
        from app import constants as C
        from app.models import User
        from app.services import accounts
        username = username.strip().lower()
        email = accounts.normalise_email(email)
        problem = (accounts._staff_username_problem(username) or accounts.email_problem(email)
                   or accounts.password_problem(password))
        if problem:
            raise click.ClickException(problem)
        user = User(username=username, email=email, name=name.strip(), role=C.FACULTY)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Department account '{username}' created.")
