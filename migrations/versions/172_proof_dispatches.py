"""Red proofs waiting for their check on GitHub (DEV-627).

03.12.2026, NEX Inbox 2.0.0: the checks of two red proofs took the project's runners 17:40–18:50 UTC while the CI of the
last commit of the build waited. The proof branch goes to GitHub at once; its check waits here and starts when nothing
else runs or waits on the project's GitHub. Director: „Súhlasím“.

Revision ID: 172
Revises: 171
Create Date: 2026-12-03

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "172"
down_revision: Union[str, None] = "171"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "proof_dispatches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("branch", sa.String(255), nullable=False),
        sa.Column("sha", sa.String(40), nullable=False),
        sa.Column("workflow", sa.String(255), nullable=False),
        sa.Column("dispatched_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("project_id", "branch", "sha", name="uq_proof_dispatches_branch_sha"),
    )
    op.create_index("ix_proof_dispatches_project_id", "proof_dispatches", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_proof_dispatches_project_id", table_name="proof_dispatches")
    op.drop_table("proof_dispatches")
