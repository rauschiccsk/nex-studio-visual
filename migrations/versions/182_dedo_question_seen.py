"""The question remembers when Dedo got it — the bell or his queue brought it (DEV-767).

16.12.2026 the Director, on the bell instead of a watcher that looks every few minutes: „Súhlasím, založ tikety a urob
zvonček“. The card tells the Manažér whether Dedo has the question; the bell never rings a seen question again.

Revision ID: 182
Revises: 181
Create Date: 2026-12-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "182"
down_revision: Union[str, None] = "181"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("dedo_questions", sa.Column("seen_by_dedo_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("dedo_questions", "seen_by_dedo_at")
