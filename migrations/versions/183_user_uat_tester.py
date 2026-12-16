"""An account may be a „UAT tester“ — it tries UAT and records what it found, nothing else (DEV-769).

16.12.2026 the Director, on testing all of UAT by Dedo now and by an agent of the cockpit later: „Chcel by som však aby
sme opravili kokpit tak, aby si mohol plnohodnotne otestovať celý UAT.“ — and on the role: „Súhlasím, založ tikety a
začni rolou UAT tester.“

Revision ID: 183
Revises: 182
Create Date: 2026-12-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "183"
down_revision: Union[str, None] = "182"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("uat_tester", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "uat_tester")
