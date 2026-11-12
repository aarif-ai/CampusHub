"""certificate types, awards and revocation

Existing certificates become "participation" certificates. The old rule
"one certificate per student per event" becomes "one ACTIVE certificate per
student, event, type and award name", so a student can hold Participation
and Merit for the same event, and a revoked certificate can be reissued.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-12 20:40:00
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

FK = 'fk_certificates_revoked_by_id_users'
TYPES = "cert_type IN ('participation', 'appreciation', 'merit', 'custom')"


def upgrade():
    with op.batch_alter_table('certificates', schema=None) as batch_op:
        batch_op.add_column(sa.Column('cert_type', sa.String(length=20), nullable=False,
                                      server_default='participation'))
        batch_op.add_column(sa.Column('award_name', sa.String(length=80), nullable=False,
                                      server_default=''))
        batch_op.add_column(sa.Column('achievement', sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column('revoked_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('revoked_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('revoke_reason', sa.Text(), nullable=True))
        batch_op.create_foreign_key(FK, 'users', ['revoked_by_id'], ['id'])
        batch_op.create_check_constraint('ck_certificates_type', TYPES)
        batch_op.drop_constraint('uq_certificate_student_event', type_='unique')
        batch_op.create_index('uq_certificates_active',
                              ['student_id', 'event_id', 'cert_type', 'award_name'], unique=True,
                              sqlite_where=sa.text('revoked_at IS NULL'),
                              postgresql_where=sa.text('revoked_at IS NULL'))


def downgrade():
    # Only one certificate per student and event can survive: keep the
    # active participation certificates and drop everything else.
    op.execute("DELETE FROM certificates WHERE cert_type <> 'participation' "
               "OR revoked_at IS NOT NULL")
    with op.batch_alter_table('certificates', schema=None) as batch_op:
        batch_op.drop_index('uq_certificates_active',
                            sqlite_where=sa.text('revoked_at IS NULL'),
                            postgresql_where=sa.text('revoked_at IS NULL'))
        batch_op.create_unique_constraint('uq_certificate_student_event', ['student_id', 'event_id'])
        batch_op.drop_constraint('ck_certificates_type', type_='check')
        batch_op.drop_constraint(FK, type_='foreignkey')
        batch_op.drop_column('revoke_reason')
        batch_op.drop_column('revoked_by_id')
        batch_op.drop_column('revoked_at')
        batch_op.drop_column('achievement')
        batch_op.drop_column('award_name')
        batch_op.drop_column('cert_type')
