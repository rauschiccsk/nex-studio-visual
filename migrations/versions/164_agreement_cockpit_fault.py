"""A round of the agreement can end in a fault of the cockpit (DEV-549).

**What happened.** 29.11.2026 Orthodox Hermenia 2.0.0: twice Poradca found that the Staviteľ stood on a fault of the
cockpit, not of the application (DEV-545, DEV-546); the Director filed both tickets by hand and the build waited on a
card that advised fixing the application. The Director: „…keď Poradca zistí, problém kokpitu tak nech to vysvetlí aj
Staviteľovi … Poradca spraví pre teba tiket … za ten čas kokpit čaká … pri chybe kokpitu sa pozastaví vývoj, ide
najprv oprava a potom pokračujeme.“

**What it changes.** ``agreements.outcome`` gets ``cockpit``: Poradca found a fault of the cockpit, the cockpit filed
the ticket and the build waits for the fix.

**Downgrade** turns such rounds into ``failed`` (the Manažér decides, as before) and drops the value.

Revision ID: 164
Revises: 163
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "164"
down_revision: Union[str, None] = "163"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OUTCOMES_OLD = "('asking', 'agreed', 'returned', 'manazer', 'escalated', 'failed')"
_OUTCOMES_NEW = "('asking', 'agreed', 'returned', 'manazer', 'escalated', 'failed', 'cockpit')"


def upgrade() -> None:
    op.drop_constraint("ck_agreements_outcome", "agreements", type_="check")
    op.create_check_constraint("ck_agreements_outcome", "agreements", f"outcome IN {_OUTCOMES_NEW}")


def downgrade() -> None:
    op.execute("UPDATE agreements SET outcome = 'failed' WHERE outcome = 'cockpit'")
    op.drop_constraint("ck_agreements_outcome", "agreements", type_="check")
    op.create_check_constraint("ck_agreements_outcome", "agreements", f"outcome IN {_OUTCOMES_OLD}")
