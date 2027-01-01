"""The decisions about the group of a card after Tester UAT the rule could not make alone (DEV-1331).

Director 01.01.2027 on the plan: the cards are sorted by fixed rules first; the agent's judgement only for the rest —
the results recorded before Tester said the kind of its reason — always with the evidence of the run and confirmed by
a person. A row keeps the agent's verdict (unconfirmed until a person confirms it) or a person's choice of another
group, with why; it belongs to the run whose result it judged.

Revision ID: 199
Revises: 198
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

revision: str = "199"
down_revision: Union[str, None] = "198"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "uat_card_decisions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", UUID(as_uuid=True), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("skusac_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("group", sa.Integer(), nullable=False),
        sa.Column("rule", sa.String(32), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.String(8), nullable=False),
        sa.Column("confirmed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confirmed_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('"group" BETWEEN 1 AND 5', name="ck_uat_card_decisions_group"),
        sa.CheckConstraint("decided_by IN ('rule', 'agent', 'person')", name="ck_uat_card_decisions_decided_by"),
        sa.CheckConstraint(
            "decided_by <> 'person' OR override_reason IS NOT NULL", name="ck_uat_card_decisions_override_why"
        ),
        sa.UniqueConstraint(
            "customer_id", "version_id", "item", "run_id", "decided_by", name="uq_uat_card_decisions_card"
        ),
    )
    op.create_index(
        "ix_uat_card_decisions_customer_version", "uat_card_decisions", ["customer_id", "version_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_uat_card_decisions_customer_version", table_name="uat_card_decisions")
    op.drop_table("uat_card_decisions")
