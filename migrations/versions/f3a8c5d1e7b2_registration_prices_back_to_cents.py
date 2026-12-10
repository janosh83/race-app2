"""store registration prices in cents again

a7c4e1b9d2f0 converted prices to whole units, but the frontend, the seed data
and (now) the payment code all treat registration_*_amount_cents as cents.
Values below 100 can only be whole units left by that migration (a price under
1 CZK/EUR is not a real price), so they are multiplied by 100. Values of 100
and more are ambiguous and left unchanged: check them in the admin UI.

Revision ID: f3a8c5d1e7b2
Revises: 2b6048cd2232
Create Date: 2026-12-10 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f3a8c5d1e7b2'
down_revision = '2b6048cd2232'
branch_labels = None
depends_on = None

PRICE_COLUMNS = (
    'registration_team_amount_cents',
    'registration_individual_amount_cents',
    'registration_driver_amount_cents',
    'registration_codriver_amount_cents',
)


def upgrade():
    connection = op.get_bind()
    for column in PRICE_COLUMNS:
        connection.execute(sa.text(
            f"UPDATE race SET {column} = {column} * 100 WHERE {column} < 100"
        ))


def downgrade():
    # Which rows were converted is not recorded, so there is nothing safe to undo.
    pass
