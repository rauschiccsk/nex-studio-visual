"""DEV-538 — a Sprievodca's journey in the cockpit: a new application or a change of one, from the idea to PROD.

The journey keeps only what links the work together — whose it is, which kind, and the idea, project and version it
went through. Where each step stands is never stored: the cockpit reads it from its own records every time (the idea's
outcome, the build's phase, the deploys), so the journey cannot drift from what really happened.

DEV-1331 — every version has its journey, one at most: it is made with the version (or the journey waiting for it takes
the version) and ends with it, in PROD or cancelled with it."""

from sqlalchemy import TIMESTAMP, CheckConstraint, Column, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID

from backend.db.models.base import Base, UUIDMixin

KIND_NEW_APP = "new_app"
KIND_CHANGE_APP = "change_app"
KINDS = (KIND_NEW_APP, KIND_CHANGE_APP)


class Journey(Base, UUIDMixin):
    __tablename__ = "journeys"
    __table_args__ = (
        CheckConstraint(f"kind IN ('{KIND_NEW_APP}', '{KIND_CHANGE_APP}')", name="ck_journeys_kind"),
        Index("ix_journeys_user", "user_id", "created_at"),
        # DEV-1331: a version has one journey — the Sprievodca leads it from its founding to PROD.
        Index("ux_journeys_version", "version_id", unique=True, postgresql_where=text("version_id IS NOT NULL")),
    )

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(16), nullable=False)
    idea_id = Column(UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="SET NULL"), nullable=True)
    #: A change: the application chosen at the start; a new application: the project its idea founded.
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="SET NULL"), nullable=True)
    finished_at = Column(TIMESTAMP(timezone=True), nullable=True)
    cancelled_at = Column(TIMESTAMP(timezone=True), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
