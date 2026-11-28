"""The agreement of the Staviteľ and Poradca replaces the batch review (DEV-540).

**What happened.** 28.11.2026 the Director: „Na 99% tieto odpovede schvaľujem. … považujem moje klikanie za úplne
zbytočné.“ The Staviteľ and Poradca now settle the Staviteľ's questions, the Špecifikácia and the plan between
themselves in rounds; the Manažér is asked only when they do not agree, or when a decision is only his. The batch
review (DEV-483) — Poradca's summary the Manažér approved with one click — goes: „aby sme nemali v projekte nevyužitý
kód môžeme to odstrániť.“

**What it changes.** ``agreements`` holds each round (what the Staviteľ stopped on, Poradca's answer, what came of it).
``pipeline_message`` gets ``poradca`` as a participant — his answers stand in Riadiace centrum beside the Staviteľ's
(„v riadiacom centre by som chcel vidieť obsah ich rozhovoru“), as Dedo's do (migration 088).
``users.batch_review`` becomes ``users.agreement`` with its values — the accounts that had the fast path have the
agreement; the others (learners) keep deciding one by one. ``batch_reviews`` is dropped: it held only the reviews of
open card rounds.

**Downgrade** brings back the empty ``batch_reviews``, the column's old name, drops Poradca's build messages and the
participant, and drops ``agreements``.

Revision ID: 163
Revises: 162
Create Date: 2026-11-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "163"
down_revision: Union[str, None] = "162"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PARTICIPANTS_NEW = "ai_agent,auditor,manazer,system,dedo,poradca"
_PARTICIPANTS_OLD = "ai_agent,auditor,manazer,system,dedo"


def _set_participants(values_csv: str) -> None:
    values = ", ".join(f"'{v}'" for v in values_csv.split(","))
    for column in ("author", "recipient"):
        op.execute(f"ALTER TABLE pipeline_message DROP CONSTRAINT IF EXISTS ck_pipeline_message_{column}")
        op.execute(
            f"ALTER TABLE pipeline_message ADD CONSTRAINT ck_pipeline_message_{column} CHECK ({column} IN ({values}))"
        )


def upgrade() -> None:
    _set_participants(_PARTICIPANTS_NEW)
    op.create_table(
        "agreements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("subject_seq", sa.BigInteger(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "answer_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("outcome", sa.String(10), nullable=False, server_default="asking"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("version_id", "kind", "subject_seq", name="uq_agreements_version_kind_subject"),
        sa.CheckConstraint("kind IN ('cards', 'question', 'spec', 'plan')", name="ck_agreements_kind"),
        sa.CheckConstraint(
            "outcome IN ('asking', 'agreed', 'returned', 'manazer', 'escalated', 'failed')",
            name="ck_agreements_outcome",
        ),
    )
    op.create_index("ix_agreements_version_id", "agreements", ["version_id"])
    op.alter_column("users", "batch_review", new_column_name="agreement")
    op.drop_index("ix_batch_reviews_version_id", table_name="batch_reviews")
    op.drop_table("batch_reviews")


def downgrade() -> None:
    op.execute("DELETE FROM pipeline_message WHERE author = 'poradca' OR recipient = 'poradca'")
    _set_participants(_PARTICIPANTS_OLD)
    op.create_table(
        "batch_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("consultation_seq", sa.BigInteger(), nullable=False),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "answer_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("created_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("version_id", "consultation_seq", name="uq_batch_reviews_version_seq"),
    )
    op.create_index("ix_batch_reviews_version_id", "batch_reviews", ["version_id"])
    op.alter_column("users", "agreement", new_column_name="batch_review")
    op.drop_index("ix_agreements_version_id", table_name="agreements")
    op.drop_table("agreements")
