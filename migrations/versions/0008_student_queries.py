"""student queries with Department moderation

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-12 01:50:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'student_queries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('student_id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=True),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('subject', sa.String(length=160), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_message_at', sa.DateTime(), nullable=False),
        sa.Column('awaiting_since', sa.DateTime(), nullable=True),
        sa.Column('first_response_at', sa.DateTime(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('student_unread', sa.Boolean(), nullable=False),
        sa.Column('organizer_unread', sa.Boolean(), nullable=False),
        sa.Column('reported_at', sa.DateTime(), nullable=True),
        sa.Column('suspended_at', sa.DateTime(), nullable=True),
        sa.Column('suspended_by_id', sa.Integer(), nullable=True),
        sa.Column('suspension_reason', sa.Text(), nullable=True),
        sa.Column('suspension_reason_shared', sa.Boolean(), nullable=False),
        sa.CheckConstraint("status IN ('open', 'answered', 'resolved')",
                           name='ck_student_queries_status'),
        sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['student_id'], ['users.id']),
        sa.ForeignKeyConstraint(['suspended_by_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('student_queries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_student_queries_code'), ['code'], unique=True)
        batch_op.create_index(batch_op.f('ix_student_queries_event_id'), ['event_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_student_queries_student_id'), ['student_id'], unique=False)
        batch_op.create_index('ix_student_queries_status_last', ['status', 'last_message_at'], unique=False)

    op.create_table(
        'query_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('attachment_file', sa.String(length=80), nullable=True),
        sa.Column('attachment_name', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['author_id'], ['users.id']),
        sa.ForeignKeyConstraint(['query_id'], ['student_queries.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('query_messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_query_messages_query_id'), ['query_id'], unique=False)

    op.create_table(
        'query_moderation',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=True),
        sa.Column('actor_id', sa.Integer(), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=20), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.ForeignKeyConstraint(['query_id'], ['student_queries.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['target_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('query_moderation', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_query_moderation_query_id'), ['query_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_query_moderation_target_id'), ['target_id'], unique=False)

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('queries_blocked_at', sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('queries_blocked_at')
    with op.batch_alter_table('query_moderation', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_query_moderation_target_id'))
        batch_op.drop_index(batch_op.f('ix_query_moderation_query_id'))
    op.drop_table('query_moderation')
    with op.batch_alter_table('query_messages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_query_messages_query_id'))
    op.drop_table('query_messages')
    with op.batch_alter_table('student_queries', schema=None) as batch_op:
        batch_op.drop_index('ix_student_queries_status_last')
        batch_op.drop_index(batch_op.f('ix_student_queries_student_id'))
        batch_op.drop_index(batch_op.f('ix_student_queries_event_id'))
        batch_op.drop_index(batch_op.f('ix_student_queries_code'))
    op.drop_table('student_queries')
