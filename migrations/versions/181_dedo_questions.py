"""An agent of the cockpit asks Dedo directly; his answer comes back into the conversation (DEV-714).

10.12.2026 the Director: „…ako projektant by mohol opýtať niečo do teba priamo a nie takýmto spôsobom.“ — „Súhlasím“.
A table of the questions and their answers, and a conversation's message may be Dedo's (author ``dedo``).

Revision ID: 181
Revises: 180
Create Date: 2026-12-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "181"
down_revision: Union[str, None] = "180"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_poradca_messages_author", "poradca_messages", type_="check")
    op.create_check_constraint(
        "ck_poradca_messages_author", "poradca_messages", "author IN ('human', 'poradca', 'dedo')"
    )
    op.create_table(
        "dedo_questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("poradca_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("asked_by", sa.String(16), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("measured", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_dedo_questions_conversation_id", "dedo_questions", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_dedo_questions_conversation_id", table_name="dedo_questions")
    op.drop_table("dedo_questions")
    op.execute("DELETE FROM poradca_messages WHERE author = 'dedo'")
    op.drop_constraint("ck_poradca_messages_author", "poradca_messages", type_="check")
    op.create_check_constraint("ck_poradca_messages_author", "poradca_messages", "author IN ('human', 'poradca')")
