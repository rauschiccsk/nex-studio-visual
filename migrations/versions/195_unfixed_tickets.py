"""A ticket a finished version did not fix leaves the version (DEV-1291).

31.12.2026 NEX Knowledge: 1.6.1 was to fix DEV-881; Tester UAT found its card broken on 1.6.2 twice and wrote both
results to the same ticket, which stayed the finished version's — „Nová verzia“ did not offer it and the PROD deploy
of 1.6.2 would have closed it. The record keeps which version did not fix which ticket, where and by whom it was found,
and when Plane was told. Director: „súhlasím“.

Revision ID: 195
Revises: 194
Create Date: 2026-12-31
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "195"
down_revision: Union[str, None] = "194"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "unfixed_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("plane_issue_id", sa.String(64), nullable=False),
        sa.Column("plane_identifier", sa.String(32), nullable=False),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tried_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("found_by", sa.String(200), nullable=False),
        sa.Column("told_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_unfixed_tickets_version_id", "unfixed_tickets", ["version_id"])


def downgrade() -> None:
    op.drop_index("ix_unfixed_tickets_version_id", table_name="unfixed_tickets")
    op.drop_table("unfixed_tickets")
