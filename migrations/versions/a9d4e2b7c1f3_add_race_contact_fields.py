"""add race contact email and note

Shown in the registration email instead of contact details written into
the templates. RaceTranslation gets a translated note; the email address
is the same in every language.

Revision ID: a9d4e2b7c1f3
Revises: f3a8c5d1e7b2
Create Date: 2026-12-26 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a9d4e2b7c1f3'
down_revision = 'f3a8c5d1e7b2'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('race') as batch_op:
        batch_op.add_column(sa.Column('contact_email', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('contact_note', sa.String(length=255), nullable=True))
    with op.batch_alter_table('race_translation') as batch_op:
        batch_op.add_column(sa.Column('contact_note', sa.String(length=255), nullable=True))


def downgrade():
    with op.batch_alter_table('race_translation') as batch_op:
        batch_op.drop_column('contact_note')
    with op.batch_alter_table('race') as batch_op:
        batch_op.drop_column('contact_note')
        batch_op.drop_column('contact_email')
