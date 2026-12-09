"""A change of the UAT test guide the Manažér cannot try now is recorded as postponed, with why (DEV-690).

09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV: Sprievodca stopped on its first change, which needs NEX DualBook 0.5.0 in
the customer's UAT, and offered only „Funguje“ and „Nefunguje“ — neither true. Director: „Súhlasím, založ tikety a
implementuj celý balík.“ The status gets a third value; a postponed change is not tried.

Revision ID: 177
Revises: 176
Create Date: 2026-12-09
"""

from typing import Sequence, Union

from alembic import op

revision: str = "177"
down_revision: Union[str, None] = "176"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_uat_checks_status", "uat_checks", type_="check")
    op.create_check_constraint("ck_uat_checks_status", "uat_checks", "status IN ('tested', 'broken', 'postponed')")


def downgrade() -> None:
    op.execute("DELETE FROM uat_checks WHERE status = 'postponed'")
    op.drop_constraint("ck_uat_checks_status", "uat_checks", type_="check")
    op.create_check_constraint("ck_uat_checks_status", "uat_checks", "status IN ('tested', 'broken')")
