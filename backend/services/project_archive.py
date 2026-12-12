"""DEV-703 — a project that will not be developed for a long time is archived, and brought back with one click.

09.12.2026 the Director: „Chcel by som niečo navrhnúť do kokpitu, aby sa dali označiť aplikácie, ktoré dlhšiu dobu
nebudeme vyvíjať. … aby zbytočne neskomplikovali nás zoznam aplikácii…“ — on the proposal to use the project's own
archived state instead of an account „Archive“: „Súhlasím“.

* **Archived = not developed, not switched off.** The project keeps its owner; its installations at the customers stay
  on the Inštalácie page and can be deployed; the strip of work in progress, the CI watch and the CI runner leave it.
* **Nothing is built on it.** No new version, no fast fix, no action of a build and no agent turn — each says how to
  bring the project back.
* **Archived only at rest.** While an agent works on one of its versions or one of its installations is being
  deployed, the project is not archived — the reason says what to wait for.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import deploy_progress

ARCHIVED = "archived"
ACTIVE = "active"

ALREADY = "Projekt je už archivovaný."
NOT_ARCHIVED = "Projekt nie je archivovaný."
AGENT_WORKS = (
    "Na verzii {version} práve pracuje agent — archivovať projekt môžeš, keď práca skončí alebo ju pozastavíš."
)
DEPLOY_RUNS = "Práve beží nasadenie projektu — archivovať ho môžeš, keď nasadenie skončí."
IS_ARCHIVED = (
    "Projekt {name} je archivovaný — nevyvíja sa. Ak na ňom chceš pracovať, vráť ho z archívu: Projekty → {name} → "
    "Vrátiť z archívu."
)


def worked_on():
    """DEV-738 — the clause of a project that is worked on: the strip of work in progress, the reminder of a waiting
    build — one rule where a build of an archived (or paused) project waits on nobody. 12.12.2026 NEX ProductCatalogs,
    archived, still reminded the Director of its version 0.1.1 waiting since 05.09.2026 (97 days)."""
    return Project.status == ACTIVE


def is_archived(project: Optional[Project]) -> bool:
    return project is not None and project.status == ARCHIVED


def working_version(db: Session, project: Project) -> Optional[str]:
    """The number of a version of the project an agent works on right now, or ``None``."""
    return db.execute(
        select(Version.version_number)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project.id, PipelineState.status == "agent_working")
        .limit(1)
    ).scalar_one_or_none()


def refusal_to_archive(db: Session, project: Project) -> Optional[str]:
    """Why the project cannot be archived now, or ``None``."""
    if is_archived(project):
        return ALREADY
    version = working_version(db, project)
    if version is not None:
        return AGENT_WORKS.format(version=version)
    if deploy_progress.runs_for_project(project.slug):
        return DEPLOY_RUNS
    return None


def refusal_to_restore(project: Project) -> Optional[str]:
    return None if is_archived(project) else NOT_ARCHIVED


def archive(db: Session, project: Project) -> None:
    """Archive the project — raises :class:`ValueError` with the reason when it cannot be archived now."""
    refused = refusal_to_archive(db, project)
    if refused:
        raise ValueError(refused)
    project.status = ARCHIVED
    db.flush()


def restore(db: Session, project: Project) -> None:
    """Bring the project back from the archive — as it was, its unfinished version included."""
    refused = refusal_to_restore(project)
    if refused:
        raise ValueError(refused)
    project.status = ACTIVE
    db.flush()


def work_refusal(project: Optional[Project]) -> Optional[str]:
    """Why nothing may be built on the project — it is archived — or ``None``."""
    return IS_ARCHIVED.format(name=project.name) if is_archived(project) else None


def work_refusal_of_version(db: Session, version_id) -> Optional[str]:
    version = db.get(Version, version_id)
    return work_refusal(db.get(Project, version.project_id)) if version is not None else None
