"""DEV-260 — the next task of a build does not start on a main branch the version's own tasks left red.

03.11.2026, NEX Manager 1.5.0: task #35.2.1 committed a test file that failed the backend's format check; the main
branch stayed red through task #35.2.2 until task #36.1.1 fixed it, sent back by the CI gate at Verifikácia (DEV-261).
The rule „every task leaves the main branch green“ was a sentence in the task's brief, and nothing made it hold. The
cockpit pushes the branch after every task (DEV-96) and reads GitHub's runs (``ci_runs.listing``, the source the
repository tab and ``ci_watch`` share), so it knows: when the newest run of a workflow on the main branch finished red
on a commit of this version's tasks, the agent's next turn fixes the branch first and then goes on with the plan.

A run of another version's commit or a planned red proof on a side branch does not stop anything — the gate at
Verifikácia stays for what this one does not see.

DEV-706 — NEX Inbox 2.1.0, 09.12.2026: seven red runs in a row on the main branch, handed to the agent once. A run still
going masked the red one under it as „the fix on its way“, but the cockpit pushes after every task and a CI run takes
12–34 minutes, so at the start of a task the run going is nearly always the push of the task before — a task that never
heard of the red. Now the newest FINISHED run of each workflow decides, and the build remembers which red runs it has
handed over (the run's address and attempt in the message's payload), so a red is handed over once and the red of its
fix anew. When GitHub cannot be read, the cockpit asks once more past its remembered answer, and when it still cannot,
the build says so — never silently. Director 09.12.2026: „…musí byť nejaký problém.“ „Súhlasím“.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.pipeline import PipelineMessage
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import ci_runs, ci_watch

#: The states that judge a commit; a run going, waiting or cancelled says nothing about it.
JUDGED = (ci_runs.SUCCESS, ci_runs.FAILURE)
#: How long the cockpit waits before asking GitHub a second time.
RETRY_PAUSE_SECONDS = 5.0
#: The payload keys of the build's message that hands a red over: the runs' addresses, and their address with attempt.
TOLD_URLS = "red_main_branch"
TOLD_RUNS = "red_runs"
#: The payload key of the build's message that says the branch could not be read.
UNKNOWN = "red_main_branch_unknown"


def red_runs(runs: list[ci_runs.Run], branch: str) -> list[ci_runs.Run]:
    """Per workflow, the newest FINISHED run on *branch* — kept when it finished red. *runs* come newest first
    (GitHub's order). A run still going masks nothing (DEV-706); a newer green one ends the red."""
    newest: dict[str, ci_runs.Run] = {}
    for run in runs:
        if run.branch == branch and run.state in JUDGED:
            newest.setdefault(run.workflow, run)
    return [run for run in newest.values() if run.state == ci_runs.FAILURE]


def run_key(run: ci_runs.Run) -> str:
    """One attempt of one run — a re-run of a red run is a new attempt, and a new red."""
    return f"{run.url}#{run.attempt}"


def handed_over(db: Session, version_id: uuid.UUID) -> set[str]:
    """The red runs this version's build has already handed to the agent. A message written before DEV-706 carries
    only the run's address — its first attempt."""
    told: set[str] = set()
    rows = db.execute(
        select(PipelineMessage.payload).where(
            PipelineMessage.version_id == version_id,
            PipelineMessage.author == "system",
            PipelineMessage.kind == "notification",
        )
    ).scalars()
    for payload in rows:
        if not isinstance(payload, dict) or not payload.get(TOLD_URLS):
            continue
        keys = payload.get(TOLD_RUNS)
        told.update(keys if keys else (f"{url}#1" for url in payload[TOLD_URLS]))
    return told


@dataclass
class Reds:
    """What the main branch says before a task: the red runs to hand over, or why it could not be read."""

    found: list[tuple[ci_runs.Run, ci_runs.TaskLink]] = field(default_factory=list)
    unknown: Optional[str] = None


def fix_first_brief(reds: list[tuple[ci_runs.Run, ci_runs.TaskLink]]) -> str:
    """What the agent reads before its task: which check of which task failed, and that the fix comes first."""
    lines = [
        f"- úloha #{link.label} ({link.title}): kontrola „{run.workflow}“"
        + (f" zlyhala v časti „{run.failed_step}“" if run.failed_step else " zlyhala")
        + (f" — {run.url}" if run.url else "")
        for run, link in reds
    ]
    return (
        "Hlavná vetva projektu je po úlohách tejto verzie červená:\n"
        + "\n".join(lines)
        + "\n\nSkôr než začneš úlohu plánu nižšie, oprav hlavnú vetvu: spusti kontrolu, ktorá zlyhala (a rýchle "
        "kontroly projektu, ktoré sa tu dajú spustiť — formát, lint, skúšky), oprav príčinu a opravu commitni "
        "samostatne. Potom pokračuj úlohou plánu nižšie — správu na konci ťahu odovzdávaš za ňu."
    )


async def reds_of_version(db: Session, version_id: uuid.UUID, project_root: Path, *, timeout: float) -> Reds:
    """The red runs on the project's main branch whose commit is one of this version's tasks and that the build has
    not handed over yet, each with its task. Nothing when the project has no repository or branch; ``unknown`` when
    GitHub cannot be read even when asked again — the gate at Verifikácia still stands, and the build says so."""
    version = db.get(Version, version_id)
    project = db.get(Project, version.project_id) if version else None
    repo = ci_runs.repo_of(project.repo_url) if project else None
    if not repo:
        return Reds()
    branch = await asyncio.to_thread(ci_watch.checkout_branch, project_root)
    if not branch:
        return Reds()
    listing = await ci_runs.listing(repo, timeout=timeout)
    if listing.error:
        await asyncio.sleep(RETRY_PAUSE_SECONDS)
        listing = await ci_runs.listing(repo, timeout=timeout, fresh=True)
    if listing.error:
        return Reds(unknown=listing.error)  # an old answer may show a red the agent already fixed — no stop on it
    told = handed_over(db, version_id)
    reds = [run for run in red_runs(listing.runs, branch) if run_key(run) not in told]
    labels = {label for run in reds if (label := ci_runs.task_label(run.subject))}
    links = ci_runs.task_links(db, project.id, labels)
    return Reds(
        found=[
            (run, links[label])
            for run in reds
            if (label := ci_runs.task_label(run.subject)) in links and links[label].version_id == version_id
        ]
    )
