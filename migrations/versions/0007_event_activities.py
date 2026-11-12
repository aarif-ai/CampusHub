"""event activity trail

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-11 23:10:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'event_activities',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=40), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('event_activities', schema=None) as batch_op:
        batch_op.create_index('ix_event_activities_event_action', ['event_id', 'action'], unique=False)
        batch_op.create_index(batch_op.f('ix_event_activities_event_id'), ['event_id'], unique=False)


def downgrade():
    with op.batch_alter_table('event_activities', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_event_activities_event_id'))
        batch_op.drop_index('ix_event_activities_event_action')
    op.drop_table('event_activities')
