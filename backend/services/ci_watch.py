"""DEV-85 — the cockpit watches the main branch of every project: the repository tab is marked red while the newest
finished run of a workflow on it is red.

* **The main branch is the branch the cockpit pushes** — the one its checkout of the project is on (DEV-96), read from
  git, never assumed to be ``main``.
* **Per workflow.** A commit starts a run of every workflow (NEX Inbox: CI and the release gate); each is followed on
  its own — the newest finished run of each workflow on the branch.
* **Kept in the database** (:class:`ProjectCiWatch`), so a restart or a deploy of the cockpit starts where it was.
* **No extra questions to GitHub.** The runs come from :func:`ci_runs.listing`, the answer the repository tab shares.

DEV-704 — until 09.12.2026 a failed run and the return to green were also told on Telegram. The Director: „Táto správa
pre mňa je irelevantná, pretože aj tak kikpit to opraví, takže zrušme.“ The red branch goes back to the agent before
its next task (DEV-260, DEV-706) and the version waits for green CI at the end of Programovanie (DEV-261); the watch
tells nobody, it only marks the tab.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.project_ci_watch import ProjectCiWatch
from backend.db.models.projects import Project
from backend.services import ci_runs, claude_agent, system_setting

logger = logging.getLogger(__name__)

_FINISHED = (ci_runs.SUCCESS, ci_runs.FAILURE, ci_runs.CANCELLED, ci_runs.OTHER)


def checkout_branch(project_root: Path) -> Optional[str]:
    """The branch the cockpit's checkout of the project is on — the branch it pushes; ``None`` when unknown."""
    try:
        r = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    branch = r.stdout.strip()
    return branch if r.returncode == 0 and branch and branch != "HEAD" else None


def newest_finished(runs: list[ci_runs.Run], branch: str) -> dict[str, ci_runs.Run]:
    """``{workflow: its newest finished run on branch}`` — ``runs`` come newest first, as GitHub lists them."""
    found: dict[str, ci_runs.Run] = {}
    for run in runs:
        if run.branch == branch and run.state in _FINISHED and run.workflow not in found:
            found[run.workflow] = run
    return found


def remembered(run: ci_runs.Run) -> dict:
    return {
        "run_id": run.id,
        "attempt": run.attempt,
        "number": run.number,
        "state": run.state,
        "subject": run.subject,
        "failed_step": run.failed_step,
        "url": run.url,
    }


def failing(row: Optional[ProjectCiWatch]) -> list[dict]:
    """The workflows whose newest finished run on the main branch is red — the red mark of the repository tab."""
    if row is None:
        return []
    return [{"workflow": w, **r} for w, r in sorted((row.runs or {}).items()) if r.get("state") == ci_runs.FAILURE]


async def watch_project(db: Session, project: Project, *, timeout: float) -> None:
    """Look at one project's main branch and remember the newest finished run of each workflow on it."""
    repo = ci_runs.repo_of(project.repo_url)
    root = claude_agent.PROJECTS_ROOT / project.slug
    branch = await asyncio.to_thread(checkout_branch, root)
    if not repo or not branch:
        return
    # A GitHub that does not answer gives no runs or the ones already seen — either way the mark stays as it was.
    found = await ci_runs.listing(repo, timeout=timeout)
    newest = {w: remembered(r) for w, r in newest_finished(found.runs, branch).items()}
    row = db.get(ProjectCiWatch, project.id)
    if row is None:
        row = ProjectCiWatch(project_id=project.id, branch=branch, runs={})
        db.add(row)
    if row.branch != branch:
        # The checkout moved to another branch: what was seen on the old one says nothing about the new one.
        row.branch, row.runs = branch, {}
    row.runs = {**(row.runs or {}), **newest}
    db.flush()


async def watch_once(db: Session) -> None:
    """One look at every active project with a repository. A failure of one project never stops the others."""
    timeout = system_setting.get_int(db, "github_api_timeout_seconds")
    projects = db.execute(
        select(Project).where(Project.repo_url.isnot(None), Project.status == "active").order_by(Project.slug)
    ).scalars()
    for project in list(projects):
        try:
            await watch_project(db, project, timeout=timeout)
            db.commit()
        except Exception:  # noqa: BLE001 — one project's trouble must not silence the others
            db.rollback()
            logger.exception("CI watch of %s failed", project.slug)
