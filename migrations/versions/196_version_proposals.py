"""What the cockpit proposed for a new version, what the person chose and why he changed it (DEV-1329).

01.01.2027 NEX Legal Watch: the Dedo proposed a fast fix 0.2.5 without the upgrade, the right one was a regular version
0.3.0 with nex-app-kit 0.43.0 — and without the Dedo the Manažér decides alone. Director: „Musíme otočiť pohľad.
Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna alebo rýchla oprava.“ The row keeps the
proposal, the choice and the reason for every field the person changed; the version's page shows it.

Revision ID: 196
Revises: 195
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "196"
down_revision: Union[str, None] = "195"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "version_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("proposed", postgresql.JSONB(), nullable=False),
        sa.Column("chosen", postgresql.JSONB(), nullable=False),
        sa.Column("overrides", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_version_proposals_version_id", "version_proposals", ["version_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_version_proposals_version_id", table_name="version_proposals")
    op.drop_table("version_proposals")
