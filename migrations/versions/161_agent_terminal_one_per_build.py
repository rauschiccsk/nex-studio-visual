"""One break-glass console per build, not per person (DEV-537).

**What happened.** 28.11.2026: the Director ran builds side by side under three accounts, because the cockpit kept one
build per account. With one account and many builds, the console of the AI Agent was unique per (person, role) — the
second build's console would be refused.

**What it changes.** The partial unique index of active sessions becomes (user_id, role, project_slug).

**Downgrade** restores (user_id, role); it fails while a person has active consoles on two projects.

Revision ID: 161
Revises: 160
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "161"
down_revision: Union[str, None] = "160"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("uq_ats_user_role_active", table_name="agent_terminal_sessions")
    op.create_index(
        "uq_ats_user_role_project_active",
        "agent_terminal_sessions",
        ["user_id", "role", "project_slug"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_ats_user_role_project_active", table_name="agent_terminal_sessions")
    op.create_index(
        "uq_ats_user_role_active",
        "agent_terminal_sessions",
        ["user_id", "role"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
