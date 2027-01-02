"""A fault of NEX Studio Visual knows the version of NEX Studio Visual that fixes it, and when it came (DEV-1395).

02.01.2027 the Director: „chcel by som, aby tiket na chybu NSV by sa zmenil v momente, keď už začneš pracovať nad daným
tiketom s informáciou, v ktorej verzie bude problém odstránený, taktiež zmeniť kartu, keď nová verzia bude vydaná.“

``cockpit_faults.fix_version`` — the version the fault's ticket carries as its label „Verzia: NEX Studio Visual X.Y.Z“
(the label every ticket of a version carries, DEV-935), read by the Plane-follow loop; ``fix_released_at`` — when this
cockpit first ran that version (or a later one). Nothing existing is changed: a fault sent before has no version yet.

Revision ID: 207
Revises: 206
Create Date: 2027-01-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision: str = "207"
down_revision: Union[str, None] = "206"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cockpit_faults", sa.Column("fix_version", sa.String(32), nullable=True))
    op.add_column("cockpit_faults", sa.Column("fix_released_at", TIMESTAMP(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("cockpit_faults", "fix_released_at")
    op.drop_column("cockpit_faults", "fix_version")
