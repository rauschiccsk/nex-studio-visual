"""What Plane refused for its load when a version's ticket moved there is finished later (DEV-1384).

02.01.2027 the founding of NEX Team Calendar 0.5.1 with 7 tickets: the version had them, but Plane answered 429 to 13 of
the writes — DEV-1378 went to In Progress without the version's label, six tickets stayed in Todo without it. Director:
„Súhlasím, založ tiket a oprav.“

``plane_followups`` — the steps Plane refused, kept for the Plane-follow loop. Every ticket of a version not closed by
a PROD deploy gets one step „ensure_assigned“: the loop reads the ticket and, when the move into its version did not
happen (the ticket still in Todo or Backlog, or without the version's label), finishes it; a ticket built already only
gets the label it is missing — NEX Team Calendar 0.5.1 was built before this deploy, its tickets in In Review without
it. A ticket that did move is only read. Nothing existing is changed.

Revision ID: 205
Revises: 204
Create Date: 2027-01-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

revision: str = "205"
down_revision: Union[str, None] = "204"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Every ticket of a version not closed by a PROD deploy: each is read once, and finished where its move did not happen.
ENSURE_OPEN_LINKS = """
INSERT INTO plane_followups (id, plane_issue_id, plane_identifier, steps, due_at, attempts, created_at, updated_at)
SELECT gen_random_uuid(), t.plane_issue_id, t.plane_identifier,
       jsonb_build_array(jsonb_build_object('do', 'ensure_assigned', 'link', t.id::text)),
       now(), 0, now(), now()
FROM version_tickets t
JOIN versions v ON v.id = t.version_id
WHERE t.closed_at IS NULL
"""


def upgrade() -> None:
    op.create_table(
        "plane_followups",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("seq", sa.BigInteger, sa.Identity(), nullable=False, unique=True),
        sa.Column("plane_issue_id", sa.String(64), nullable=False),
        sa.Column("plane_identifier", sa.String(32), nullable=False),
        sa.Column("steps", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("due_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("attempts", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("finished_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("gave_up_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_plane_followups_plane_issue_id", "plane_followups", ["plane_issue_id"])
    op.execute(ENSURE_OPEN_LINKS)


def downgrade() -> None:
    op.drop_index("ix_plane_followups_plane_issue_id", table_name="plane_followups")
    op.drop_table("plane_followups")
