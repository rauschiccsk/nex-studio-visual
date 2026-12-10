"""What the cockpit last saw on a project's main branch on GitHub — the red mark of the repository tab (DEV-85).

One row per project: the branch watched and the newest finished run of each workflow on it, kept in the database so a
restart or a deploy of the cockpit starts where it was. Until DEV-704 a failed run and the return to green were also
told on Telegram; 09.12.2026 the Director: „Táto správa pre mňa je irelevantná, pretože aj tak kikpit to opraví, takže
zrušme.“ — the red branch goes back to the agent before its next task (DEV-260, DEV-706) and the version waits for
green CI at the end of Programovanie (DEV-261).
"""

from __future__ import annotations

from sqlalchemy import Column, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.db.models.base import Base, TimestampMixin


class ProjectCiWatch(Base, TimestampMixin):
    __tablename__ = "project_ci_watch"

    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    branch = Column(String(255), nullable=False)
    #: ``{workflow: {run_id, attempt, number, state, subject, failed_step, url}}`` — the newest finished run of each.
    runs = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
