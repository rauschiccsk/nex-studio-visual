"""Dedo's bell rings for a fault of NEX Studio Visual too, not only for an agent's question (DEV-1388).

02.01.2027: a card Tester cannot do with its own tool becomes a fault the cockpit sends to its vendor — on this
installation a ticket in DEV for Andros Dedo — but his bell rang only for an agent's question; he learned of the fault
only when he looked. Director: „Súhlasím, založ tiket…“ and „Implementuj balík tiketov kokpitu.“

``cockpit_faults.dedo_got_at`` — when Dedo got the fault by his bell. The faults sent before are his already (they are
tickets in DEV he has read), so they take their sent time; the bell brings only those sent from now on.

Revision ID: 206
Revises: 205
Create Date: 2027-01-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision: str = "206"
down_revision: Union[str, None] = "205"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cockpit_faults", sa.Column("dedo_got_at", TIMESTAMP(timezone=True), nullable=True))
    op.execute("UPDATE cockpit_faults SET dedo_got_at = sent_at WHERE status = 'sent'")


def downgrade() -> None:
    op.drop_column("cockpit_faults", "dedo_got_at")
