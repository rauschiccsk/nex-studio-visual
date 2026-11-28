"""DEV-542 — who moved an idea to whom.

An idea belongs to its author (``ideas.author_id``) and so does its talk with Poradca. 28.11.2026 the Director worked
under several accounts to run builds side by side, and his ideas were scattered among them with no way to gather
them; the admin account now moves an idea, and this keeps how it moved — an event, never rewritten."""

from sqlalchemy import TIMESTAMP, Column, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import UUID

from backend.db.models.base import Base, UUIDMixin


class IdeaAssignment(Base, UUIDMixin):
    """One move of an idea — from whom, to whom, who did it."""

    __tablename__ = "idea_assignments"
    __table_args__ = (Index("ix_idea_assignments_idea", "idea_id", "created_at"),)

    idea_id = Column(UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False)
    from_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    to_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    #: Only the admin account moves an idea, and which one did must be seen.
    assigned_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
