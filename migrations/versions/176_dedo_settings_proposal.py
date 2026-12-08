"""Values of a customer's settings Dedo proposes, taken by the Manažér with one click (DEV-673).

08.12.2026 Dedo handed twelve addresses of the NEX Genesis servers as a table and the Manažér copied them one by one.
Director: „Navrhni niečo aby som to nemusel takto po jednom copy-paste prenášať.“ — „Súhlasím, implementuj DEV-672 a
DEV-673.“ At most one open proposal per customer, held by a partial unique index.

Revision ID: 176
Revises: 175
Create Date: 2026-12-08
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "176"
down_revision: Union[str, None] = "175"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dedo_settings_proposal",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "customer_id",
            UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("settings", JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("resolved_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('proposed', 'applied', 'rejected', 'superseded')",
            name="ck_dedo_settings_proposal_status",
        ),
    )
    op.create_index("ix_dedo_settings_proposal_customer_id", "dedo_settings_proposal", ["customer_id"])
    op.create_index(
        "uq_dedo_settings_proposal_open",
        "dedo_settings_proposal",
        ["customer_id"],
        unique=True,
        postgresql_where=sa.text("status = 'proposed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_dedo_settings_proposal_open", table_name="dedo_settings_proposal")
    op.drop_index("ix_dedo_settings_proposal_customer_id", table_name="dedo_settings_proposal")
    op.drop_table("dedo_settings_proposal")
