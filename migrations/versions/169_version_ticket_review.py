"""A ticket of a built version goes to In Review — when its version was built, and when Plane was told (DEV-622).

03.12.2026, at the review of the DEV tickets: six tickets of versions built long before stood in In Progress, as if
someone still worked on them — the cockpit moved a version's tickets only when they went in (In Progress) and when
the version ran on PROD (Done). Director, on moving them to In Review once the build reaches Hotovo: „Súhlasím“.

Versions finished before this migration keep both columns empty: their tickets are not moved.

Revision ID: 169
Revises: 168
Create Date: 2026-12-03

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "169"
down_revision: Union[str, None] = "168"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("version_tickets", sa.Column("built_at", postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.add_column(
        "version_tickets", sa.Column("review_followed_at", postgresql.TIMESTAMP(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("version_tickets", "review_followed_at")
    op.drop_column("version_tickets", "built_at")
