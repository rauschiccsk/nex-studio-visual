"""An update of NEX Studio Visual pauses the work in flight at its boundary and the cockpit resumes it (DEV-1333).

Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu
pustiť.“ The update announced itself by a file in the old backend's ``/tmp`` (DEV-579), which the new backend never
sees; now the pause is a row here, which the new backend ends. A run of Tester UAT stops at a card's boundary as
``paused``, with the time it spent, and goes on from its next card after the restart; a Verifikácia keeps the release
smoke it ran before it paused, so the round after the restart does not run it again over the same commit.

Revision ID: 196
Revises: 195
Create Date: 2027-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

revision: str = "196"
down_revision: Union[str, None] = "195"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STATUSES_BEFORE = "status IN ('queued', 'running', 'done', 'failed', 'stopped')"
_STATUSES = "status IN ('queued', 'running', 'paused', 'done', 'failed', 'stopped')"


def upgrade() -> None:
    op.create_table(
        "cockpit_update_pauses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("began_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_cockpit_update_pauses_one"),
    )
    op.create_table(
        "verification_checkpoints",
        sa.Column("version_id", UUID(as_uuid=True), sa.ForeignKey("versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("head_sha", sa.String(64), nullable=False),
        sa.Column("smoke", JSONB, nullable=False),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.add_column("skusac_runs", sa.Column("spent_seconds", sa.Float(), nullable=True))
    op.drop_constraint("ck_skusac_runs_status", "skusac_runs", type_="check")
    op.create_check_constraint("ck_skusac_runs_status", "skusac_runs", _STATUSES)


def downgrade() -> None:
    # A run paused when the schema goes back could never go on — it is closed as a restart closes one.
    op.execute(
        "UPDATE skusac_runs SET status = 'failed', error = 'Beh prerušil reštart NEX Studio Visual — výsledky kariet, "
        "ktoré stihol, ostávajú; spusti ho znovu.', current = NULL, finished_at = now() WHERE status = 'paused'"
    )
    op.drop_constraint("ck_skusac_runs_status", "skusac_runs", type_="check")
    op.create_check_constraint("ck_skusac_runs_status", "skusac_runs", _STATUSES_BEFORE)
    op.drop_column("skusac_runs", "spent_seconds")
    op.drop_table("verification_checkpoints")
    op.drop_table("cockpit_update_pauses")
