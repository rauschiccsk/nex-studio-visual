"""What a PROD deploy did not get into Plane is finished later by the cockpit (DEV-1344).

01.01.2027 NEX Legal Watch 1.0.0 went to PROD at ICC s.r.o. and its page said nine times „Plane je práve preťažený
(príliš veľa požiadaviek) — skús to o chvíľu znova“: four tickets stayed In Review and five version labels stayed, and
nothing would ever try again but another PROD deploy. Six PROD deploys since 23.12.2026 left such work, all for Plane's
429. Director: „Súhlasím, založ tikety a oprav“. A deploy event keeps what is left (``plane_due_at``,
``plane_attempts``, ``plane_left``) and the Plane-follow loop finishes it. The PROD deploys recorded with such
sentences are made due now, with the labels and the fast fix's ticket their sentences name; the tickets left are read
from the version's links.

Revision ID: 203
Revises: 202
Create Date: 2027-01-01
"""

import json
import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

revision: str = "203"
down_revision: Union[str, None] = "202"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: The sentences a PROD deploy said when Plane did not take its work (``version_tickets.close_deployed``,
#: ``version_labels.tidy``, ``deploy._close_version_tickets``, ``plane_tickets.FIX_MOVES``) — as they stood before
#: 6.16.2.
UNDONE = re.compile(
    r"^(Tiket \S+ sa po nasadení na PROD neuzavrel"
    r"|Tikety verzie \S+ sa (do 2 minút )?neuzavreli"
    r"|Štítok „[^“]+“ sa v Plane nezmazal"
    r"|Štítky verzií .+ sa v Plane (do minúty )?nezmazali"
    r"|Tiket \S+ rýchlej opravy sa po nasadení na PROD neuzavrel)"
)
ONE_LABEL = re.compile(r"^Štítok „([^“]+)“ sa v Plane nezmazal")
LABELS = re.compile(r"^Štítky verzií (.+?) sa v Plane (?:do minúty )?nezmazali")
FIX = re.compile(r"^Tiket (\S+) rýchlej opravy sa po nasadení na PROD neuzavrel")


def left_of(warnings: list) -> dict | None:
    """What the sentences of one deploy say is left in Plane — ``None`` when they say nothing was."""
    undone = [w for w in warnings if isinstance(w, str) and UNDONE.match(w)]
    if not undone:
        return None
    labels: set[str] = set()
    fix = None
    for sentence in undone:
        if one := ONE_LABEL.match(sentence):
            labels.add(one.group(1))
        elif many := LABELS.match(sentence):
            labels.update(name.strip() for name in many.group(1).split(", ") if name.strip())
        elif found := FIX.match(sentence):
            fix = found.group(1)
    return {"labels": sorted(labels), "fix": fix, "said": [], "closed": [], "deleted": []}


def upgrade() -> None:
    op.add_column("deploy_events", sa.Column("plane_due_at", TIMESTAMP(timezone=True), nullable=True))
    op.add_column("deploy_events", sa.Column("plane_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("deploy_events", sa.Column("plane_left", JSONB, nullable=True))
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, warnings FROM deploy_events WHERE environment = 'prod' AND event_type = 'deploy' "
            "AND status = 'ok' AND jsonb_array_length(warnings) > 0"
        )
    ).all()
    for event_id, warnings in rows:
        left = left_of(list(warnings or []))
        if left is None:
            continue
        bind.execute(
            sa.text("UPDATE deploy_events SET plane_due_at = now(), plane_left = CAST(:left AS jsonb) WHERE id = :id"),
            {"left": json.dumps(left, ensure_ascii=False), "id": event_id},
        )


def downgrade() -> None:
    op.drop_column("deploy_events", "plane_left")
    op.drop_column("deploy_events", "plane_attempts")
    op.drop_column("deploy_events", "plane_due_at")
