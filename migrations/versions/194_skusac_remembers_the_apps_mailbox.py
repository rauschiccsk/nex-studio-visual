"""Tester UAT remembers the mailbox an app's UAT installation downloads (DEV-1286).

31.12.2026 NEX Inbox 2.5.2 at MÁGERSTAV: a card of Tester found the mailbox on the app's mail-settings screen, sent an
invoice there and passed; twenty minutes later, in the same run, the next card did not find it, sent its file to an
address the app does not download and two cards stayed undone. Director on the proposal that Tester remembers the
address it once delivered to in the installation and the next cards use it by themselves: „Súhlasím“.

Revision ID: 194
Revises: 193
Create Date: 2026-12-31
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "194"
down_revision: Union[str, None] = "193"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "skusac_mailboxes",
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("skusac_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("skusac_mailboxes")
