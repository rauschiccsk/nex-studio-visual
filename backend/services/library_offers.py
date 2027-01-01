"""The upgrades of nex-app-kit and nex-shared a project is offered, and their acceptance — one way for every door.

The two upgrade buttons (``POST /projects/{id}/app-kit-upgrade`` and ``…/nexshared-upgrade``, DEV-253 and #3) and the
founding of a proposed version (DEV-1329: the proposal takes the offered upgrades the Manažér kept and founds nothing
when one fails) read the offers and move the pins with the same steps, so the doors never part. A refusal carries the
HTTP status and the sentence for the Manažér; nothing is left half-applied (the services restore the files they
touched).
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import app_kit, nexshared, project_surfaces
from backend.services.deploy import AGENT_WORKING_STATUS

NO_TEMPLATE = "Projekt nie je založený na šablóne aplikácie — nex-app-kit v ňom nie je čo povýšiť."
NO_SOURCE = "Projekt nemá zdrojovú cestu."
AGENT_AT_WORK = (
    "Agent práve pracuje na verzii {number} — šablónu povýš, keď dokončí ťah (súbory rámu by mu zmenili pod rukami)."
)
KIT_FAILED = "Povýšenie šablóny sa nepodarilo dokončiť — {problem}. Rám ani server sa nezmenili."
#: Since the lockfile step exists, this covers far more than a bad pin: npm unreachable, the resolver failing, or the
#: lockfile not actually reaching the target. Saying "neplatná verzia" for a network blip sent the Manager looking for
#: a typo that was not there.
NEXSHARED_FAILED = (
    "Povýšenie sa nepodarilo dokončiť — verzia knižnice sa nezapísala do zámku závislostí, takže by sa zostavovala "
    "pôvodná. V projekte sa nič nezmenilo. Skús to znova; ak to potrvá, over dostupnosť GitHubu."
)


class UpgradeRefused(Exception):
    """The upgrade did not happen — ``status_code`` for the route, the message for the Manažér."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


#: The packages as the founding takes them — the template first: its upgrade moves nex-shared to its own pin.
APP_KIT = "nex-app-kit"
NEX_SHARED = nexshared.PACKAGE
LABELS = {APP_KIT: "šablóna aplikácie nex-app-kit", NEX_SHARED: "nex-shared"}


def nexshared_status(project: Project) -> dict:
    """The nex-shared status of *project* with each frontend by the name the Manažér knows it (DEV-161: Administrácia /
    Web, not its directory) — the prompt's and the version proposal's one reading."""
    if not project.source_path:
        return {"current": None, "latest": None, "behind": 0, "up_to_date": False, "changelog": [], "frontends": []}
    surfaces = project_surfaces.surfaces_of(project)
    found = nexshared.status_for_source(project.source_path, directories=tuple(s.directory for s in surfaces))
    labels = {s.directory: s.label for s in surfaces}
    found["frontends"] = [{**f, "label": labels[f["directory"]]} for f in found["frontends"]]
    return found


def offered(project: Project) -> list[dict]:
    """DEV-1329 — every upgrade the project is behind on: ``{package, label, current, target, changelog, summary}``,
    the template first. Nothing for a side that cannot be read (never a false offer)."""
    statuses = []
    if project.template and project.source_path:
        statuses.append((APP_KIT, app_kit.status_for_source(project.source_path)))
    statuses.append((NEX_SHARED, nexshared_status(project)))
    return [
        {
            "package": package,
            "label": LABELS[package],
            "current": found["current"],
            "target": found["latest"],
            "changelog": found.get("changelog") or [],
            "summary": found.get("summary") or nexshared.upgrade_summary([], found["latest"]),
        }
        for package, found in statuses
        if found.get("behind", 0) > 0 and found.get("current") and found.get("latest")
    ]


def accept(db: Session, project: Project, package: str, target_version: str) -> bool:
    """Accept the upgrade of *package* — :func:`accept_app_kit` or :func:`accept_nexshared`."""
    if package == APP_KIT:
        return accept_app_kit(db, project, target_version)
    return accept_nexshared(project, target_version)


def agent_at_work(db: Session, project: Project) -> Optional[str]:
    """The number of the project's version an agent is at work on now, or ``None`` (DEV-395/DEV-400: the kit's files
    are rewritten and committed only while no agent is at work in the checkout — they would change under its hands)."""
    return db.execute(
        select(Version.version_number)
        .join(PipelineState, PipelineState.version_id == Version.id)
        .where(Version.project_id == project.id, PipelineState.status == AGENT_WORKING_STATUS)
        .limit(1)
    ).scalar_one_or_none()


def refuse_while_an_agent_works(db: Session, project: Project) -> None:
    """Raise :class:`UpgradeRefused` (409) while an agent works on a version of the project."""
    working = agent_at_work(db, project)
    if working is not None:
        raise UpgradeRefused(409, AGENT_AT_WORK.format(number=working))


def accept_app_kit(db: Session, project: Project, target_version: str) -> bool:
    """DEV-253: move the project's nex-app-kit to *target_version* — the frame and the server together, one commit.
    Returns whether the commit went through (``False``: the files moved but are unsaved). Raises
    :class:`UpgradeRefused` when nothing moved."""
    if not project.template or not project.source_path:
        raise UpgradeRefused(400, NO_TEMPLATE)
    refuse_while_an_agent_works(db, project)
    # DEV-414: the step that failed and what it found — not one sentence for every cause.
    problem = app_kit.upgrade_problem(project.source_path, target_version, project.template)
    if problem is not None:
        raise UpgradeRefused(400, KIT_FAILED.format(problem=problem))
    return app_kit.commit_upgrade(project.source_path, target_version, project.slug)


def accept_nexshared(project: Project, target_version: str) -> bool:
    """#3: rewrite the app's nex-shared pin to *target_version* in every frontend (DEV-161) and commit it. Returns
    whether the commit went through. Raises :class:`UpgradeRefused` when nothing moved."""
    if not project.source_path:
        raise UpgradeRefused(400, NO_SOURCE)
    directories = project_surfaces.frontend_directories(project.type)
    if not nexshared.upgrade_source_pin(project.source_path, target_version, directories=directories):
        raise UpgradeRefused(400, NEXSHARED_FAILED)
    return nexshared.commit_pin_upgrade(project.source_path, target_version, directories=directories)
