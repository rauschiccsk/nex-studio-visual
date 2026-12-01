"""The project a talk with Projektant changes, from its start (DEV-580).

**What happened.** 01.12.2026 the Director talked with Projektant about a new version of NEX Inbox, on a Sprievodca
journey „Úprava existujúceho projektu“ he had started with NEX Inbox chosen. The screen named NEX Inbox nowhere but in
the talk's own name, and the menu kept NEX Finance pinned: the talk had no project until its outcome gave it one, and
the journey did not hand its project over. Director: „na tejto obrazovke nie je na prvý pohľad (intuitívne) vidno, že
ktorou aplikáciou pracujem“ — the proposal: „Súhlasím“.

**What it changes.** ``ideas.project_id`` — the existing project the talk changes; ``NULL`` is a new project. An open
talk that belongs to a journey „Úprava existujúceho projektu“ gets that journey's project — the Manažér chose it when
he started the journey.

**Downgrade** drops the column.

Revision ID: 167
Revises: 166
Create Date: 2026-12-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "167"
down_revision: Union[str, None] = "166"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ideas",
        sa.Column("project_id", UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
    )
    op.execute(
        """
        UPDATE ideas SET project_id = journeys.project_id
        FROM journeys
        WHERE journeys.idea_id = ideas.id
          AND journeys.kind = 'change_app'
          AND journeys.project_id IS NOT NULL
          AND journeys.cancelled_at IS NULL
          AND ideas.outcome IS NULL
          AND ideas.deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("ideas", "project_id")
