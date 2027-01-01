"""DEV-1333 — an update of NEX Studio Visual pauses the work in flight at its boundary, and the cockpit resumes it.

Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu
pustiť.“ The pause lives in the database, not in the backend's ``/tmp`` (DEV-579): the backend the update starts reads
what the old one paused, and ends the pause itself. One row while an update is under way; none otherwise.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from backend.db.models.base import Base

#: The one row of an update under way.
ONE = 1


class UpdatePause(Base):
    """The update under way: since when nothing new starts, and until when the pause stands by itself — an update
    that died without withdrawing it (killed, the machine gone) does not keep the cockpit paused for ever."""

    __tablename__ = "cockpit_update_pauses"

    id = Column(Integer, primary_key=True, default=ONE)
    began_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text("now()"))
    expires_at = Column(TIMESTAMP(timezone=True), nullable=False)

    __table_args__ = (CheckConstraint("id = 1", name="ck_cockpit_update_pauses_one"),)


class VerificationCheckpoint(Base):
    """Where a Verifikácia that paused for an update stood: the release smoke it ran over *head_sha* and what it found
    (``{"ok", "detail", "acceptance": [ok, detail, skipped] | null}``). The round after the restart takes it instead of
    running the smoke again — once, and only over the same commit."""

    __tablename__ = "verification_checkpoints"

    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), primary_key=True)
    head_sha = Column(String(64), nullable=False)
    smoke = Column(JSONB, nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text("now()"))
