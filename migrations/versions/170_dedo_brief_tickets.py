"""Dedo's brief carries the DEV tickets it was written from (DEV-623).

03.12.2026, at the review of the DEV tickets: a version founded from Dedo's brief had no ticket put in — the brief had
no room for one — so the cockpit never moved its tickets (In Progress, In Review at Hotovo, Done at PROD); the briefs of
NEX DualBook, NEX Finance and NEX Legal Watch and the fixes DEV-586 and DEV-587 were moved by hand. Director: „Začni
riešiť tretiu príčinu neporiadku.“

The briefs from before carry none.

Revision ID: 170
Revises: 169
Create Date: 2026-12-03

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "170"
down_revision: Union[str, None] = "169"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "dedo_project_proposal",
        sa.Column("tickets", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("dedo_project_proposal", "tickets")
