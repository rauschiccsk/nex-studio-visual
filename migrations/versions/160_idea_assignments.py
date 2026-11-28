"""An idea can be moved to another account, and the move is kept (DEV-542).

**What happened.** 28.11.2026: the Director ran builds side by side under the accounts rausch, zoltan and alex; his
ideas were scattered among them and could not be moved — „nápady tiež sú porozhadzované medzi užívateľmi a nápady sa
nedajú presúvať“. The admin account now moves an idea (with its talk with Poradca) as it moves a project.

**What it changes.** Adds ``idea_assignments`` (idea, from, to, by whom, when).

**Downgrade** drops the table.

Revision ID: 160
Revises: 159
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "160"
down_revision: Union[str, None] = "159"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "idea_assignments",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("idea_id", sa.UUID(), sa.ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("to_user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("assigned_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_idea_assignments_idea", "idea_assignments", ["idea_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_idea_assignments_idea", table_name="idea_assignments")
    op.drop_table("idea_assignments")
