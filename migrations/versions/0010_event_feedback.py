"""event feedback

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-12 19:45:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'event_feedback',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=False),
        sa.Column('student_id', sa.Integer(), nullable=False),
        sa.Column('rating_content', sa.Integer(), nullable=False),
        sa.Column('rating_speakers', sa.Integer(), nullable=True),
        sa.Column('rating_venue', sa.Integer(), nullable=False),
        sa.Column('rating_organisation', sa.Integer(), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('rating_content BETWEEN 1 AND 5', name='ck_feedback_content'),
        sa.CheckConstraint('rating_speakers IS NULL OR rating_speakers BETWEEN 1 AND 5',
                           name='ck_feedback_speakers'),
        sa.CheckConstraint('rating_venue BETWEEN 1 AND 5', name='ck_feedback_venue'),
        sa.CheckConstraint('rating_organisation BETWEEN 1 AND 5',
                           name='ck_feedback_organisation'),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['student_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('student_id', 'event_id', name='uq_feedback_student_event'),
    )
    with op.batch_alter_table('event_feedback', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_event_feedback_event_id'), ['event_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_event_feedback_student_id'), ['student_id'], unique=False)

    # Existing events get False, so certificates students can already
    # download stay downloadable; the app turns it on for new events.
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.add_column(sa.Column('feedback_required', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('events', schema=None) as batch_op:
        batch_op.drop_column('feedback_required')
    with op.batch_alter_table('event_feedback', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_event_feedback_student_id'))
        batch_op.drop_index(batch_op.f('ix_event_feedback_event_id'))
    op.drop_table('event_feedback')
