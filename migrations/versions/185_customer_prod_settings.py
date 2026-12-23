"""A customer setting may have its own value for PROD (DEV-873).

A customer's settings were kept once and the same value went to UAT and to PROD. NEX DualBook for MÁGERSTAV has twelve
addresses of NEX Genesis servers that exist only next to UAT; a PROD deploy would have got them too. The plain PROD
values live on the customer row (an empty one = the setting switched off in PROD); the secret ones in the credentials
store, the row keeping only a pointer — like the base values of DEV-72 (migration 116). No PROD value = the same value
as in UAT, so every existing customer keeps what it has.

Revision ID: 185
Revises: 184
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "185"
down_revision: Union[str, None] = "184"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("settings_prod", JSONB, nullable=True))
    op.add_column("customers", sa.Column("settings_prod_credential_id", UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_customers_settings_prod_credential_id",
        "customers",
        "credentials",
        ["settings_prod_credential_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_customers_settings_prod_credential_id", "customers", type_="foreignkey")
    op.drop_column("customers", "settings_prod_credential_id")
    op.drop_column("customers", "settings_prod")
