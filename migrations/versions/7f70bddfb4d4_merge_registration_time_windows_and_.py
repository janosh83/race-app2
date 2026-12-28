"""merge registration time windows and race contact

Revision ID: 7f70bddfb4d4
Revises: a9d4e2b7c1f3, d2a4b6c8e0f1
Create Date: 2026-12-28 11:48:23.079606

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '7f70bddfb4d4'
down_revision = ('a9d4e2b7c1f3', 'd2a4b6c8e0f1')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
