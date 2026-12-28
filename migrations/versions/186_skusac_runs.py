"""Skúšač UAT — its runs over a version's cards at a customer, and the result of each card with evidence (DEV-980).

28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu“. A run is one version at
one customer; a result keeps what happened, a quote from the screen and a screenshot, and is deleted with its run.

Revision ID: 186
Revises: 185
Create Date: 2026-12-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

revision: str = "186"
down_revision: Union[str, None] = "185"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "skusac_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", UUID(as_uuid=True), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("started_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("cards", JSONB, nullable=False),
        sa.Column("current", sa.Text, nullable=True),
        sa.Column("steps", JSONB, nullable=False),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("usage", JSONB, nullable=True),
        sa.Column("started_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("finished_at", TIMESTAMP(timezone=True), nullable=True),
        *_stamps(),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed', 'stopped')", name="ck_skusac_runs_status"
        ),
    )
    op.create_index("ix_skusac_runs_customer_version", "skusac_runs", ["customer_id", "version_id"])
    op.create_table(
        "skusac_results",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("skusac_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item", sa.Text, nullable=False),
        sa.Column("outcome", sa.String(12), nullable=False),
        sa.Column("said", sa.Text, nullable=False),
        sa.Column("quote", sa.Text, nullable=True),
        sa.Column("screenshot", sa.LargeBinary, nullable=True),
        sa.Column("url", sa.Text, nullable=True),
        sa.Column("steps", sa.Integer, nullable=False, server_default="0"),
        sa.Column("seconds", sa.Float, nullable=True),
        sa.Column("usage", JSONB, nullable=True),
        *_stamps(),
        sa.CheckConstraint("outcome IN ('tested', 'broken', 'human', 'unfinished')", name="ck_skusac_results_outcome"),
        sa.UniqueConstraint("run_id", "item", name="uq_skusac_results_item"),
    )


def downgrade() -> None:
    op.drop_table("skusac_results")
    op.drop_index("ix_skusac_runs_customer_version", table_name="skusac_runs")
    op.drop_table("skusac_runs")
