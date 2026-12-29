"""A deploy's sentences that are only information, kept apart from its warnings (DEV-992).

Information says what NEX Studio Visual did by itself, or left out on purpose while the installation runs — the
Manažér has nothing to do; ``warnings`` keeps what the Manažér has to do or what does not work. The deploy screen
draws the two apart. Events recorded before carry ``[]`` and every sentence in ``warnings``.

Revision ID: 188
Revises: 187
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "188"
down_revision: Union[str, None] = "187"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "deploy_events",
        sa.Column("information", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("deploy_events", "information")
