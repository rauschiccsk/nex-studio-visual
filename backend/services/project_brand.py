"""DEV-718 — a project's abbreviation and colour are data of the project, the same on every screen.

10.12.2026 the Director (projects as cards, like Plane): „Karty projektu chcem mať farebné prehľadné …“ — on the
proposal of an abbreviation and a colour kept by the project: „Súhlasím“. The abbreviations he set (NIB, NMG, CAS, ORG,
FIN, NHD) were known only to Dedo's workplace; now the project carries them, and the cockpit shows them on the card, the
list, the strip of work in progress, the left panel and the installations.

* **Abbreviation** — 2 to 5 capital letters or digits, unique among the projects; founding suggests one from the
  name's words (NEX Team Calendar → NTC), the owner or the admin changes it in the project's settings.
* **Colour** — a key of :data:`PALETTE`: the accent and the six category colours of nex-shared, readable in every theme
  and mode; a new project gets the colour fewest projects have.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db.models.projects import Project

#: The colours a project may have — keys the frontend maps onto nex-shared tokens (lib/projectBrand.ts).
PALETTE = ("accent", "category-1", "category-2", "category-3", "category-4", "category-5", "category-6")
ABBREVIATION = re.compile(r"^[A-Z0-9]{2,5}$")
#: The abbreviations the Director set (rule projects-and-scope „Skratky projektov“), given at the migration.
DIRECTORS_ABBREVIATIONS = {
    "nex-inbox": "NIB",
    "nex-manager": "NMG",
    "career-asistent": "CAS",
    "orthodox-register": "ORG",
    "nex-finance": "FIN",
    "nex-helpdesk": "NHD",
}
BAD_ABBREVIATION = "Skratka má 2 až 5 veľkých písmen alebo číslic (napr. NIB)."
TAKEN = "Skratku {abbreviation} už má projekt {name}."
BAD_COLOUR = "Farba projektu musí byť jedna z farieb palety."


def normalised(abbreviation: str) -> str:
    return abbreviation.strip().upper()


def problem_of(db: Session, abbreviation: Optional[str], *, project_id: Optional[UUID] = None) -> Optional[str]:
    """Why *abbreviation* cannot be a project's, or ``None``; another project's is taken, the project's own is not."""
    if abbreviation is None:
        return None
    if not ABBREVIATION.match(abbreviation):
        return BAD_ABBREVIATION
    query = select(Project.name).where(func.upper(Project.abbreviation) == abbreviation)
    if project_id is not None:
        query = query.where(Project.id != project_id)
    holder = db.execute(query.limit(1)).scalar_one_or_none()
    return TAKEN.format(abbreviation=abbreviation, name=holder) if holder else None


def suggested(db: Session, name: str) -> Optional[str]:
    """The first letters of the name's words (NEX Team Calendar → NTC), a digit added while it is taken; ``None``
    when the name gives fewer than two letters."""
    letters = "".join(word[0] for word in re.findall(r"[A-Za-z0-9]+", name)).upper()[:4]
    if len(letters) < 2:
        letters = re.sub(r"[^A-Za-z0-9]", "", name).upper()[:3]
    if len(letters) < 2:
        return None
    for candidate in [letters] + [f"{letters}{n}" for n in range(2, 10)]:
        if problem_of(db, candidate) is None:
            return candidate
    return None


def free_colour(db: Session) -> str:
    """The palette colour fewest projects have (the first of them in the palette's order)."""
    used = Counter(c for c in db.execute(select(Project.color)).scalars() if c in PALETTE)
    return min(PALETTE, key=lambda colour: (used[colour], PALETTE.index(colour)))
