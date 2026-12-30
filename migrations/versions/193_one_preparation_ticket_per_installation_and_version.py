"""One ticket „Chýba príprava v UAT“ per installation and version; Tester's own account is a reason (DEV-1270).

30.12.2026 between 20:53 and 22:15 Tester UAT filed 123 tickets „Chýba príprava v UAT“ in DEV, one per card (DEV-1139
to DEV-1266) — 83 of them in Orthodox Register, where every card had one cause: Tester's accounts waited for the
approval of the eparchy's management, so it saw only the overview. Director: „Súhlasím“ — one run files at most one
ticket, the 123 are replaced by summary tickets. A ticket now lists many cards, a row per card, each card once; the
row says which version's run found the card unprepared and what it lacks. A card for a person may now say that
Tester's own account cannot do it.

Revision ID: 193
Revises: 192
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "193"
down_revision: Union[str, None] = "192"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_uat_tickets_plane_issue_id", "uat_tickets", type_="unique")
    op.create_unique_constraint("uq_uat_tickets_issue_item", "uat_tickets", ["plane_issue_id", "item"])
    op.add_column(
        "uat_tickets",
        sa.Column(
            "tried_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column("uat_tickets", sa.Column("lacks", sa.Text(), nullable=True))
    op.drop_constraint("ck_skusac_results_reason", "skusac_results", type_="check")
    op.create_check_constraint(
        "ck_skusac_results_reason",
        "skusac_results",
        "reason IS NULL OR reason IN ('data', 'connection', 'device', 'account', 'other')",
    )


def downgrade() -> None:
    op.execute("UPDATE skusac_results SET reason = 'other' WHERE reason = 'account'")
    op.drop_constraint("ck_skusac_results_reason", "skusac_results", type_="check")
    op.create_check_constraint(
        "ck_skusac_results_reason",
        "skusac_results",
        "reason IS NULL OR reason IN ('data', 'connection', 'device', 'other')",
    )
    op.drop_column("uat_tickets", "lacks")
    op.drop_column("uat_tickets", "tried_version_id")
    # Before DEV-1270 a ticket was one card's: of a ticket listing many, the card that filed it stays.
    op.execute(
        """
        DELETE FROM uat_tickets t USING uat_tickets first
        WHERE t.plane_issue_id = first.plane_issue_id AND t.id <> first.id
          AND (t.created_at, t.id) > (first.created_at, first.id)
        """
    )
    op.drop_constraint("uq_uat_tickets_issue_item", "uat_tickets", type_="unique")
    op.create_unique_constraint("uq_uat_tickets_plane_issue_id", "uat_tickets", ["plane_issue_id"])
