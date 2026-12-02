"""``/versions/{version_id}/notes`` — „Kde sme skončili“: why the development stands and what next (DEV-151).

Written by everyone who may work on the project (the owner and the admin, as the version itself) — the note at a pause
in Plán úloh; a note carries its author and time and stays in the history. No agent reads these — they are no
instruction for the build. DEV-600: the list of notes is read nowhere any more — the row „Kde sme skončili“ left
Riadiace centrum (Director 02.12.2026: „Poznámky odtiaľ nevypisujeme, takže celý riadok môže ísť preč.“); Prehľad and
Poradca read the newest one (:func:`version_notes.latest`).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.core import authz
from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.session import get_db
from backend.schemas.version_note import VersionNoteCreate, VersionNoteRead
from backend.services import version_notes

router = APIRouter(tags=["Kde sme skončili"])


@router.post("/versions/{version_id}/notes", response_model=VersionNoteRead, status_code=status.HTTP_201_CREATED)
def add_version_note(
    version_id: UUID,
    body: VersionNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> VersionNoteRead:
    """A new note — one to three sentences; the older ones stay."""
    authz.assert_version_access(db, current_user, version_id)
    note = version_notes.add(db, version_id, current_user, body.text)
    db.commit()
    return note
