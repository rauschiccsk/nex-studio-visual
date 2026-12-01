"""A build that waits on another project of the cockpit (DEV-571).

**What happened.** 01.12.2026 NEX Finance 0.1.0 stopped in Programovanie: the description of NEX DualBook's interface
lacked the fields of four of its endpoints. The cockpit could read the other project's documentation (DEV-413) and
Poradca could propose a ticket for the build's own project (DEV-119), but nothing tied the two builds together — the
waiting build did not know what it waited on, the other project did not know anyone waited, and nothing moved the build
on once the other project delivered. Director: „Ako budeme riešiť takéto prípady?“ — „Áno súhlasím…“

**What it changes.**

* ``project_waits`` — the build, the question it stopped with, the ticket for the other project (prepared by Poradca,
  founded by the Manažér's click) and the version of that project that delivered it. At most one open wait a build.
* ``pipeline_state.block_reason`` += ``'other_project'`` — the build stands on the other project, not on the Manažér:
  the screen offers the ticket, then shows what it waits on, then „Pokračovať“.

**Downgrade** rewrites any ``other_project`` block back to ``agent_question`` (the question it was) and drops the table.

Revision ID: 166
Revises: 165
Create Date: 2026-12-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "166"
down_revision: Union[str, None] = "165"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_REASON_OLD = (
    "agent_question,decision_needed,agent_error,system_error,parse_exhaustion,framework_issue,check_failed,"
    "schema_approval"
)
_REASON_NEW = f"{_REASON_OLD},other_project"


def _in_list(csv: str) -> str:
    return ", ".join(f"'{v}'" for v in csv.split(","))


def _set_reason(values_csv: str) -> None:
    op.execute("ALTER TABLE pipeline_state DROP CONSTRAINT IF EXISTS ck_pipeline_state_block_reason")
    op.execute(
        f"ALTER TABLE pipeline_state ADD CONSTRAINT ck_pipeline_state_block_reason "
        f"CHECK (block_reason IS NULL OR block_reason IN ({_in_list(values_csv)}))"
    )


def upgrade() -> None:
    _set_reason(_REASON_NEW)
    op.create_table(
        "project_waits",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "target_project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject_seq", sa.BigInteger(), nullable=True),
        sa.Column(
            "poradca_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("work_kind", sa.String(10), nullable=True),
        sa.Column("way", sa.String(10), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="proposed"),
        sa.Column("plane_issue_id", sa.String(64), nullable=True),
        sa.Column("plane_identifier", sa.String(32), nullable=True),
        sa.Column("plane_url", sa.String(500), nullable=True),
        sa.Column(
            "delivered_version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("delivered_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("resumed_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('proposed', 'waiting', 'delivered', 'resumed', 'dropped')", name="ck_project_waits_status"
        ),
    )
    op.create_index("ix_project_waits_version_id", "project_waits", ["version_id"])
    op.create_index("ix_project_waits_plane_issue_id", "project_waits", ["plane_issue_id"])
    op.create_index(
        "uq_project_waits_open",
        "project_waits",
        ["version_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('proposed', 'waiting', 'delivered')"),
    )


def downgrade() -> None:
    op.execute("UPDATE pipeline_state SET block_reason = 'agent_question' WHERE block_reason = 'other_project'")
    _set_reason(_REASON_OLD)
    op.drop_index("uq_project_waits_open", table_name="project_waits")
    op.drop_index("ix_project_waits_plane_issue_id", table_name="project_waits")
    op.drop_index("ix_project_waits_version_id", table_name="project_waits")
    op.drop_table("project_waits")
