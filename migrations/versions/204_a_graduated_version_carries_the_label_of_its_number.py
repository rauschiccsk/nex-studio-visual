"""A graduated version's Plane label is settled once (DEV-1346); a finished deploy keeps no JSON null (DEV-1347).

01.01.2027, after NEX Studio Visual 6.16.2 finished in Plane what PROD deploys had left: the labels of the versions
graduated to 1.0.0 stayed under the number before (NEX DualBook 0.9.3, NEX Legal Watch 0.3.1, NEX Finance 0.7.2, and
Chat Desk 0.2.1 on two open tickets), and the six deploys finished kept the JSON value null in ``plane_left``, while the
deploys that never left anything have it empty. Director: „Súhlasím, oprav DEV-1346 a DEV-1347“.

``versions.graduation_label_at`` — when the Plane-follow loop settled the version's old label; empty for every version
now, so the loop settles each version graduated before too. ``plane_left`` kept as JSON null is emptied.

Revision ID: 204
Revises: 203
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision: str = "204"
down_revision: Union[str, None] = "203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: DEV-1347 — what 6.16.2 kept as the JSON value null is an empty column, as with the deploys that never left anything.
EMPTY_JSON_NULL = "UPDATE deploy_events SET plane_left = NULL WHERE jsonb_typeof(plane_left) = 'null'"


def upgrade() -> None:
    op.add_column("versions", sa.Column("graduation_label_at", TIMESTAMP(timezone=True), nullable=True))
    op.execute(EMPTY_JSON_NULL)


def downgrade() -> None:
    op.drop_column("versions", "graduation_label_at")
