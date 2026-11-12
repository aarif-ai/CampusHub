"""organizer corrections to door attendance

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-12 19:30:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

FK = 'fk_attendance_visits_edited_by_id_users'


def upgrade():
    with op.batch_alter_table('attendance_visits', schema=None) as batch_op:
        batch_op.add_column(sa.Column('edited_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('edited_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('edit_reason', sa.Text(), nullable=True))
        batch_op.create_foreign_key(FK, 'users', ['edited_by_id'], ['id'])


def downgrade():
    with op.batch_alter_table('attendance_visits', schema=None) as batch_op:
        batch_op.drop_constraint(FK, type_='foreignkey')
        batch_op.drop_column('edit_reason')
        batch_op.drop_column('edited_by_id')
        batch_op.drop_column('edited_at')
