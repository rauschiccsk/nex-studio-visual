"""The notes „Kde sme skončili“ end — their table goes (DEV-605).

Director 02.12.2026, on Riadiace centrum: „…či je niečo čo nenesie úžitočné informácie a len zbytočne komplikuje
obrazovku.“ — on ending the notes with the field at „Pozastaviť“ and their line in Prehľad: „Súhlasím…“. One note was
ever written (Author Asistent 0.1.0, 26.10.2026: „Čakáme na novú verziu kokpitu.“ — kept in ticket DEV-605); nothing
writes or reads the table any more. Dropping it was the Director's own decision.

Revision ID: 168
Revises: 167
Create Date: 2026-12-02

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "168"
down_revision: Union[str, None] = "167"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_version_notes_version_id", table_name="version_notes")
    op.drop_table("version_notes")


def downgrade() -> None:
    """The table as migration 134 made it — empty: the dropped note lives in ticket DEV-605."""
    op.create_table(
        "version_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")
        ),
    )
    op.create_index("ix_version_notes_version_id", "version_notes", ["version_id"])
