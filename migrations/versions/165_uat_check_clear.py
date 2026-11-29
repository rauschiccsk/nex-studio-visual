"""A change tried in UAT records whether it was clear to the person (DEV-550).

**What happened.** 29.11.2026 the Director: „zakomponujme do našej práce intuitívnosť a prehľadosť práce s našími
aplikáciami pre zákazníka ako jeden z najdôležitejších faktorov.“ The UAT walkthrough (DEV-539) asked only whether a
change works; whether the person knew what to do without an explanation was asked nowhere.

**What it changes.** ``uat_checks.clear``: after „Funguje“ the walkthrough asks „Bolo to pre teba jasné?“ — ``true``
yes, ``false`` not quite (the note says what was unclear), ``NULL`` not asked (a broken change, or recorded before).

**Downgrade** drops the column.

Revision ID: 165
Revises: 164
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "165"
down_revision: Union[str, None] = "164"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("uat_checks", sa.Column("clear", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("uat_checks", "clear")
