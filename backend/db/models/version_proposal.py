"""DEV-1329 — what the cockpit proposed when a version was founded, what the person chose and why he changed it.

Director 01.01.2027: „Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna alebo rýchla oprava.“ The
person confirms the proposal with one click; a field he changes needs a reason, which the version's page shows. One row
per founded version, written once.
"""

from sqlalchemy import Column, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from backend.db.models.base import Base, UUIDMixin


class VersionProposal(Base, UUIDMixin):
    __tablename__ = "version_proposals"

    version_id = Column(
        UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    #: The proposal as the cockpit computed it at the founding (``version_proposal.Proposal.as_dict``).
    proposed = Column(JSONB, nullable=False)
    #: What the version was founded with: ``{kind, version_number, work_kind, upgrades}``.
    chosen = Column(JSONB, nullable=False)
    #: Every field the person changed: ``[{field, proposed, chosen, reason}]`` — empty when he confirmed the proposal.
    overrides = Column(JSONB, nullable=False, server_default="[]")
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
