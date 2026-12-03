"""A ticket „Nefunguje v UAT“ remembers the change of the test guide it reports (DEV-624).

02.12.2026, Orthodox Typikon: four tickets „Nefunguje v UAT“ were filed while UAT still ran 1.1.0; in 1.1.1 the same
changes were tried again and marked „Vyskúšané“ — the tickets stayed open (DEV-591 to DEV-594, closed by hand on
03.12.2026): the ticket knew only its name and text. Director, on closing such a ticket once its change works:
„Súhlasím“.

Tickets filed before this migration have no row: they are not closed by it.

Revision ID: 171
Revises: 170
Create Date: 2026-12-03

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "171"
down_revision: Union[str, None] = "170"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "uat_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("plane_issue_id", sa.String(64), nullable=False),
        sa.Column("plane_identifier", sa.String(32), nullable=False),
        sa.Column("filed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("followed_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("plane_issue_id", name="uq_uat_tickets_plane_issue_id"),
    )


def downgrade() -> None:
    op.drop_table("uat_tickets")
