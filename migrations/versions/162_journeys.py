"""Sprievodca's journeys in the cockpit (DEV-538).

**What happened.** 28.11.2026 the Director: „…myšlienku Sprievodca čo sme urobili do našich aplikácii by sme
uplatnili aj v kokpite“ — a new application and a change of one, from Nápady to PROD, the cockpit leading from step to
step. The steps exist; nothing linked them.

**What it changes.** Adds ``journeys`` (whose, which kind, the idea, project and version it went through, finished or
cancelled). Where each step stands is read from the cockpit's records, never stored.

**Downgrade** drops the table.

Revision ID: 162
Revises: 161
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "162"
down_revision: Union[str, None] = "161"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "journeys",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("idea_id", sa.UUID(), sa.ForeignKey("ideas.id", ondelete="SET NULL"), nullable=True),
        sa.Column("project_id", sa.UUID(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version_id", sa.UUID(), sa.ForeignKey("versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("kind IN ('new_app', 'change_app')", name="ck_journeys_kind"),
    )
    op.create_index("ix_journeys_user", "journeys", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_journeys_user", table_name="journeys")
    op.drop_table("journeys")
