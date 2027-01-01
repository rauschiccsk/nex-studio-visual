"""The cards the Manažér marked „Vyskúša sa v PROD“ — tried at the deployment to PROD, not in UAT (DEV-1331).

Director 01.01.2027: „ok“ to: „Manažér smie kartu, ktorá v UAT nejde vyskúšať pre vec mimo aplikácie (skupina 4), a len
takú, označiť ‚Vyskúša sa v PROD‘, vždy s dôvodom; karta sa presunie medzi skúšky pri nasadení do PROD, tam sa naozaj
vyskúša a pri zlyhaní z nej vznikne tiket“. One row per customer, version and card, with why and who marked it; taken
back, the row goes.

Revision ID: 202
Revises: 201
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID

revision: str = "202"
down_revision: Union[str, None] = "201"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "uat_prod_moves",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", UUID(as_uuid=True), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("moved_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(btrim(reason)) > 0", name="ck_uat_prod_moves_reason"),
        sa.UniqueConstraint("customer_id", "version_id", "item", name="uq_uat_prod_moves_card"),
    )


def downgrade() -> None:
    op.drop_table("uat_prod_moves")
