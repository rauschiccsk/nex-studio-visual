"""The cards a run of Skúšač UAT put off to a later time and comes back to (DEV-1088).

29.12.2026, NEX Finance at MÁGERSTAV: the card „E-maily s výkazmi a skúšobný e-mail“ could not check that a person
taken out of Vedenie gets no e-mail — that shows only at the next run of the schedule, on a whole hour, and a card has
15 minutes. A card may now put its last check off; the run keeps it here — when, what it checks then and the labels of
the app's settings left changed meanwhile — so the UAT page can say so. Runs recorded before carry ``[]``.

Revision ID: 189
Revises: 188
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "189"
down_revision: Union[str, None] = "188"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "skusac_runs",
        sa.Column("come_backs", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("skusac_runs", "come_backs")
