"""The watch of a project's main branch no longer tells Telegram — the messages it kept to retry go (DEV-704).

09.12.2026 the Director: „Kikpit posiela mi Telegram správu, keď CI je fail. Táto správa pre mňa je irelevantná,
pretože aj tak kikpit to opraví, takže zrušme.“ The watch still remembers the newest finished run of each workflow (the
red mark of the repository tab); the column of messages Telegram refused (``undelivered``) has nothing to hold.

Revision ID: 179
Revises: 178
Create Date: 2026-12-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "179"
down_revision: Union[str, None] = "178"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("project_ci_watch", "undelivered")


def downgrade() -> None:
    op.add_column(
        "project_ci_watch",
        sa.Column("undelivered", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
