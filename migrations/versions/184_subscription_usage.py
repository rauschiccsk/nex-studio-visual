"""The last measured state of the Claude subscription's limit, for the bar in the top bar (DEV-830).

21.12.2026 the Director: „Chcem to umiestniť v NSV v pravo hore pred menom prihláseného užívateľa“ — and
on the proposal of the bar with the white line, the colours and „Prekontroluj teraz“: „Súhlasím“.

Revision ID: 184
Revises: 183
Create Date: 2026-12-21
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "184"
down_revision: Union[str, None] = "183"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "subscription_usage",
        sa.Column("window", sa.String(40), primary_key=True),
        sa.Column("utilization", sa.Float(), nullable=False),
        sa.Column("resets_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", sa.String(40), nullable=True),
        sa.Column("measured_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("subscription_usage")
