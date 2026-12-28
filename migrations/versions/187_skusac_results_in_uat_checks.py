"""Skúšač UAT's result in the record of UAT checks, with its evidence; a broken card's ticket (DEV-981).

A result of Skúšač is recorded where a person's is — the acceptance, the strips and the board read it the same way — and
points at the result that carries what happened, the quote and the screenshot. A broken card files the ticket
„Nefunguje v UAT“; the result keeps its identifier, or why it was not filed.

Revision ID: 187
Revises: 186
Create Date: 2026-12-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "187"
down_revision: Union[str, None] = "186"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("uat_checks", sa.Column("skusac_result_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_uat_checks_skusac_result_id",
        "uat_checks",
        "skusac_results",
        ["skusac_result_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_uat_checks_skusac_result_id", "uat_checks", ["skusac_result_id"])
    op.add_column("skusac_results", sa.Column("ticket", sa.String(32), nullable=True))
    op.add_column("skusac_results", sa.Column("ticket_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("skusac_results", "ticket_error")
    op.drop_column("skusac_results", "ticket")
    op.drop_index("ix_uat_checks_skusac_result_id", table_name="uat_checks")
    op.drop_constraint("fk_uat_checks_skusac_result_id", "uat_checks", type_="foreignkey")
    op.drop_column("uat_checks", "skusac_result_id")
