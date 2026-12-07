"""Every app only in Tailscale, named in icc.sk — the project's choice of a public name goes (DEV-658).

07.12.2026: the Director could not open the UAT of NEX Inbox 2.0.0 — the cockpit had named it publicly in isnex.eu
because the project's „Prístup len zo súkromnej siete (Tailscale)“ (DEV-42) was off, as it was by default for 9 of 16
projects. The Director: „Súhlasím, všetko pod icc.sk, pokračuj.“ So the name of an installation or Vizuál preview
depends only on the machine it runs on (``settings.this_machine``), and the per-project choice is dropped.

Revision ID: 175
Revises: 174
Create Date: 2026-12-07

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "175"
down_revision: Union[str, None] = "174"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("projects", "private_network")


def downgrade() -> None:
    # Back to DEV-42 as every project stands now: in the private network.
    op.add_column(
        "projects", sa.Column("private_network", sa.Boolean(), nullable=False, server_default=sa.text("true"))
    )
