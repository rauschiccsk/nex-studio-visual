"""A person's colour theme, kept with their layout (DEV-643).

06.12.2026: beside light and dark, each person chooses a colour theme of nex-shared — „Základná“ (the colours as they
were) or „Živá“ — beside the light/dark switch in the top bar and in Moje konto. Empty = „Základná“. The Director: „aby
okrem v Nastaveniach bolo možné vybrať theme aj vedľa režimu hore“.

Revision ID: 174
Revises: 173
Create Date: 2026-12-06

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "174"
down_revision: Union[str, None] = "173"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_layouts", sa.Column("theme", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("user_layouts", "theme")
