"""rename the Faculty role to Department (data only)

The role is still stored as ``faculty``; only what people see changed. This
migration moves existing data to the new names:

* the seeded demo account ``collegehub_faculty`` becomes
  ``collegehub_department`` (real accounts are never touched)
* links inside old notifications point to ``/department/...``

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-11 22:40:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

OLD_USER, NEW_USER = "collegehub_faculty", "collegehub_department"
OLD_MAIL, NEW_MAIL = "faculty@demo.collegehub.test", "department@demo.collegehub.test"


def _rename_demo_account(old_user, new_user, old_mail, new_mail):
    bind = op.get_bind()
    taken = bind.execute(
        sa.text("SELECT COUNT(*) FROM users WHERE username = :u OR email = :e"),
        {"u": new_user, "e": new_mail},
    ).scalar()
    if taken:
        return  # the new name is already in use: leave everything as it is
    bind.execute(
        sa.text("UPDATE users SET username = :new_user WHERE username = :old_user "
                "AND is_demo = :demo AND role = 'faculty'"),
        {"new_user": new_user, "old_user": old_user, "demo": True},
    )
    bind.execute(
        sa.text("UPDATE users SET email = :new_mail WHERE email = :old_mail "
                "AND is_demo = :demo AND role = 'faculty'"),
        {"new_mail": new_mail, "old_mail": old_mail, "demo": True},
    )


def _move_links(old_prefix, new_prefix):
    op.get_bind().execute(
        sa.text("UPDATE notifications SET link = :new || SUBSTR(link, :cut) "
                "WHERE link LIKE :pattern"),
        {"new": new_prefix, "cut": len(old_prefix) + 1, "pattern": old_prefix + "%"},
    )


def upgrade():
    _rename_demo_account(OLD_USER, NEW_USER, OLD_MAIL, NEW_MAIL)
    _move_links("/faculty/", "/department/")


def downgrade():
    _rename_demo_account(NEW_USER, OLD_USER, NEW_MAIL, OLD_MAIL)
    _move_links("/department/", "/faculty/")
