"""The place of a waiting run of Tester UAT in the queue, which the admin may change (DEV-1112).

30.12.2026, while Tester UAT was started at 13 installations, the Director: „Pri tom indikátore malú ikonku, ktorý
otvorí zoznam testov, tie ktoré už bežia a tie ktoré čakajú. V tomto zozname, aby som mohol meniť poradie čakajúcich
testov.“ and „Nie, poradie môže meniť len admin“. The waiting runs raced for a free place every few seconds; the order
now lies here and the queue starts the first waiting run in it whose customer is free. A run gets the place after the
last one when it is recorded; the runs waiting at the time of this migration keep the order they were started in.

Revision ID: 191
Revises: 190
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "191"
down_revision: Union[str, None] = "190"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("skusac_runs", sa.Column("queue_position", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE skusac_runs SET queue_position = ordered.place
        FROM (
            SELECT id, ROW_NUMBER() OVER (ORDER BY created_at) AS place FROM skusac_runs WHERE status = 'queued'
        ) AS ordered
        WHERE skusac_runs.id = ordered.id
        """
    )


def downgrade() -> None:
    op.drop_column("skusac_runs", "queue_position")
