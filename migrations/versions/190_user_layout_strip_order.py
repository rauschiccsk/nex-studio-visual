"""The order a person put the projects of the strip „Rozpracované“ in — kept per account (DEV-1090).

30.12.2026 the Director: „Na hornej lište, kde sú záložky rozpracovaných projektov, chcel by som aby bolo možné
drag-and-drp spôsobom presúvať projekty.“ The order belongs to the person's screen layout: the same in every window
and on every computer. A list of project ids, also of projects away from the strip now (their version runs on PROD),
so a project coming back with a new version takes its place again; ``NULL`` = nothing moved yet, the strip keeps the
order the versions were founded in (DEV-699).

Revision ID: 190
Revises: 189
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "190"
down_revision: Union[str, None] = "189"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_layouts", sa.Column("strip_order", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_layouts", "strip_order")
