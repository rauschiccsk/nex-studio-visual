"""A card Tester UAT could not try says the kind of reason; missing data file „Chýba príprava v UAT“ (DEV-1129).

30.12.2026 Tester UAT left 60 cards „Pre človeka“, most for test data, a file or a connection UAT lacked; a broken card
files „Nefunguje v UAT“ (DEV-981), these kept their reason in the result's text only and never reached the project's
fast fix. Director: „Poďme analyzovať čo máme a ideme implementovať pretože čas ide a my nejako stojíme na mieste.“ A
result for a person now keeps the kind of its reason, and a ticket of UAT says what it reports — a change that does not
work, or one whose preparation is missing; the tickets filed so far all reported a broken change.

Revision ID: 192
Revises: 191
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "192"
down_revision: Union[str, None] = "191"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("skusac_results", sa.Column("reason", sa.String(length=12), nullable=True))
    op.create_check_constraint(
        "ck_skusac_results_reason",
        "skusac_results",
        "reason IS NULL OR reason IN ('data', 'connection', 'device', 'other')",
    )
    op.add_column(
        "uat_tickets", sa.Column("kind", sa.String(length=12), nullable=False, server_default=sa.text("'broken'"))
    )
    op.create_check_constraint("ck_uat_tickets_kind", "uat_tickets", "kind IN ('broken', 'preparation')")


def downgrade() -> None:
    op.drop_constraint("ck_uat_tickets_kind", "uat_tickets", type_="check")
    op.drop_column("uat_tickets", "kind")
    op.drop_constraint("ck_skusac_results_reason", "skusac_results", type_="check")
    op.drop_column("skusac_results", "reason")
