"""The agreement of the Staviteľ and Poradca settles a change of the database structure too (DEV-701).

09.12.2026 the Director: „Chcem zmeniť pravidlo, ktoré hovorí, že štruktúru databáz musí schváliť manažér. … Ak
staviteľ a Poradca sa dohodnú, podľa nového pravidla netreba žiadať schválenie od manažéra.“ A stop on a database
change in Programovanie (``schema_approval``) is a kind of agreement of its own.

Revision ID: 178
Revises: 177
Create Date: 2026-12-09
"""

from typing import Sequence, Union

from alembic import op

revision: str = "178"
down_revision: Union[str, None] = "177"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_agreements_kind", "agreements", type_="check")
    op.create_check_constraint(
        "ck_agreements_kind", "agreements", "kind IN ('cards', 'question', 'spec', 'plan', 'schema')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM agreements WHERE kind = 'schema'")
    op.drop_constraint("ck_agreements_kind", "agreements", type_="check")
    op.create_check_constraint("ck_agreements_kind", "agreements", "kind IN ('cards', 'question', 'spec', 'plan')")
