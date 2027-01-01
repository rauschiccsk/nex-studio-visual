"""Tester UAT says who answers a card that did not pass, and keeps the writes its guard refused (DEV-1331).

Director 01.01.2027: „Sprievodca bude musieť rozlíšiť, čo bude riešiť založením novej verzie a čo opravou kokpitu“. The
kind of reason „other“ is split at the source — a judgement that belongs to a person, a state UAT cannot make,
something outside the app, the Tester's own tool — and the runner records its own kinds, also on an unfinished card: a
fault on the cockpit's side, the time that ran out, the Manažér who stopped the run. „other“ stays readable in the
results recorded before. The writes the guard of Tester's browser refused were noted and never kept; now each card keeps
them, since a step the cockpit forbade is the cockpit's to answer.

Revision ID: 198
Revises: 197
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "198"
down_revision: Union[str, None] = "197"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BEFORE = ("data", "connection", "device", "account", "other")
_NOW = (*_BEFORE, "judgement", "state", "outside", "tester", "cockpit", "time", "stopped")


def _check(reasons: tuple[str, ...]) -> str:
    return "reason IS NULL OR reason IN (" + ", ".join(f"'{r}'" for r in reasons) + ")"


def upgrade() -> None:
    op.drop_constraint("ck_skusac_results_reason", "skusac_results", type_="check")
    op.create_check_constraint("ck_skusac_results_reason", "skusac_results", _check(_NOW))
    op.add_column("skusac_results", sa.Column("refused", JSONB, nullable=True))


def downgrade() -> None:
    # The kinds the schema before does not know: a card for a person goes back to „other“, an unfinished one to none.
    known = ", ".join(f"'{r}'" for r in _BEFORE)
    op.execute(
        "UPDATE skusac_results SET reason = CASE WHEN outcome = 'human' THEN 'other' ELSE NULL END "
        f"WHERE reason IS NOT NULL AND reason NOT IN ({known})"
    )
    op.drop_column("skusac_results", "refused")
    op.drop_constraint("ck_skusac_results_reason", "skusac_results", type_="check")
    op.create_check_constraint("ck_skusac_results_reason", "skusac_results", _check(_BEFORE))
