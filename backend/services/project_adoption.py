"""DEV-493 — a project the cockpit took over (``projects.adopted``) rather than founded.

At a takeover the cockpit skips CI, branch protection and the trial start on purpose — the project keeps its own
(ICCINT-85). The project page used to show that under „Čo sa pri zakladaní nedokončilo“ in warning colours, for good,
although nothing was left unfinished; the Director asked what it meant (23.11.2026, NEX Inbox). The page now says it
as information, names the project's own checks, and the Manažér can acknowledge it. On a project the cockpit founded
the record of unfinished steps stays until someone finishes them (ICCINT-88)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml
from sqlalchemy.orm import Session

from backend.db.models.projects import Project

logger = logging.getLogger(__name__)

WORKFLOWS = Path(".github") / "workflows"
NOT_ADOPTED = (
    "Záznam o krokoch, ktoré sa pri založení nedokončili, platí, kým sa nedorobia — pri projekte, ktorý kokpit "
    "založil, sa nepotvrdzuje."
)


def own_workflows(source_path: Optional[str]) -> list[str]:
    """The names of the project's own GitHub workflows (their ``name:``, else the file name), in file order."""
    if not source_path:
        return []
    folder = Path(source_path) / WORKFLOWS
    names: list[str] = []
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            logger.info("workflow %s could not be read", path)
            data = None
        name = data.get("name") if isinstance(data, dict) else None
        names.append(name if isinstance(name, str) and name.strip() else path.stem)
    return names


def acknowledge(db: Session, project: Project) -> None:
    """The Manažér has read what the takeover skipped — the record goes. Raises ``ValueError`` for a founded project."""
    if not project.adopted:
        raise ValueError(NOT_ADOPTED)
    project.setup_warnings = []
    db.flush()
