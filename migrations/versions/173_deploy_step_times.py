"""A deploy's record keeps when it started and ended and how long each of its steps took (DEV-644).

06.12.2026, the PROD deploy of Orthodox Hermenia 2.1.0: the page said the same sentence for 45 minutes. The Director:
„Určite môžeme nejako odhadnúť objem práce a zobraziť prehľadne s indikátorom?“ The usual time of a step is told from
these columns. Records from before stay without them — nothing is guessed back.

Revision ID: 173
Revises: 172
Create Date: 2026-12-06

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "173"
down_revision: Union[str, None] = "172"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("deploy_events", sa.Column("started_at", postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("deploy_events", sa.Column("finished_at", postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column(
        "deploy_events",
        sa.Column("steps", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column("deploy_events", sa.Column("images", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("deploy_events", "images")
    op.drop_column("deploy_events", "steps")
    op.drop_column("deploy_events", "finished_at")
    op.drop_column("deploy_events", "started_at")
