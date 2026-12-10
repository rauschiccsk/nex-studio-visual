"""A project's abbreviation and colour are data of the project (DEV-718).

10.12.2026 the Director, on projects as cards: „Karty projektu chcem mať farebné prehľadné …“ — on the proposal:
„Súhlasím“.
The projects get the abbreviations the Director set (NIB, NMG, CAS, ORG, FIN, NHD); the others a suggestion from their
name's words; every project a colour of the palette, spread in the order the projects were founded.

Revision ID: 180
Revises: 179
Create Date: 2026-12-10
"""

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "180"
down_revision: Union[str, None] = "179"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen here: a migration must not change when the service does.
PALETTE = ("accent", "category-1", "category-2", "category-3", "category-4", "category-5", "category-6")
DIRECTORS = {
    "nex-inbox": "NIB",
    "nex-manager": "NMG",
    "career-asistent": "CAS",
    "orthodox-register": "ORG",
    "nex-finance": "FIN",
    "nex-helpdesk": "NHD",
}


def _initials(name: str) -> str:
    letters = "".join(word[0] for word in re.findall(r"[A-Za-z0-9]+", name)).upper()[:4]
    return letters if len(letters) >= 2 else re.sub(r"[^A-Za-z0-9]", "", name).upper()[:3]


def upgrade() -> None:
    op.add_column("projects", sa.Column("abbreviation", sa.String(5), nullable=True))
    op.add_column("projects", sa.Column("color", sa.String(16), nullable=True))
    op.create_index(
        "ux_projects_abbreviation",
        "projects",
        [sa.text("upper(abbreviation)")],
        unique=True,
        postgresql_where=sa.text("abbreviation IS NOT NULL"),
    )
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, slug, name FROM projects ORDER BY created_at, slug")).fetchall()
    taken = set(DIRECTORS.values())
    for index, (project_id, slug, name) in enumerate(rows):
        abbreviation = DIRECTORS.get(slug)
        if abbreviation is None:
            base = _initials(name or slug)
            for candidate in [base] + [f"{base}{n}" for n in range(2, 10)]:
                if len(candidate) >= 2 and candidate not in taken:
                    abbreviation = candidate
                    break
        if abbreviation:
            taken.add(abbreviation)
        bind.execute(
            sa.text("UPDATE projects SET abbreviation = :a, color = :c WHERE id = :id"),
            {"a": abbreviation, "c": PALETTE[index % len(PALETTE)], "id": project_id},
        )


def downgrade() -> None:
    op.drop_index("ux_projects_abbreviation", table_name="projects")
    op.drop_column("projects", "color")
    op.drop_column("projects", "abbreviation")
