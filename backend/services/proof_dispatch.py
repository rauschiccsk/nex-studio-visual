"""The checks of red proofs start one at a time, when nothing else runs or waits on the project's GitHub (DEV-627).

03.12.2026, NEX Inbox 2.0.0: the cockpit started the checks of a red proof right after its task, on the same runners as
the main branch; the checks of two proofs took them 17:40–18:50 UTC while the CI of the build's last commit waited, and
the Manažér saw „Čaká na kontroly na GitHube“ for an hour. Director: „Súhlasím“.

After a task the proof branch goes to GitHub at once and its check is written here (:func:`record`). The CI watch loop
starts the oldest waiting proof of a project when nothing runs or waits on its GitHub (:func:`follow_once`) — one per
pass, so the next waits until that one is done. A newer commit of the same proof branch replaces its older one that
has not started; a proof starts once; a start GitHub refuses is tried again, up to :data:`MAX_ATTEMPTS`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.projects import Project
from backend.db.models.proof_dispatch import ProofDispatch
from backend.services import ci_runs

#: How many refused starts a proof is given before it is left alone (the branch gone, the check removed).
MAX_ATTEMPTS = 3
#: How long a question to GitHub, and the start of a check, may take.
GITHUB_TIMEOUT_SECONDS = 30
START_CAP_SECONDS = 60


def record(db: Session, project_id: uuid.UUID, proofs: list[tuple[str, str, str]]) -> None:
    """The proofs ``(branch, commit, check)`` just sent to GitHub wait for their check."""
    for branch, sha, workflow in proofs:
        waiting = db.execute(
            select(ProofDispatch).where(
                ProofDispatch.project_id == project_id,
                ProofDispatch.branch == branch,
                ProofDispatch.dispatched_at.is_(None),
                ProofDispatch.sha != sha,
            )
        ).scalars()
        for older in waiting:
            db.delete(older)
        known = db.execute(
            select(ProofDispatch.id).where(
                ProofDispatch.project_id == project_id, ProofDispatch.branch == branch, ProofDispatch.sha == sha
            )
        ).first()
        if known is None:
            db.add(ProofDispatch(project_id=project_id, branch=branch, sha=sha, workflow=workflow))
    if proofs:
        db.flush()


async def follow_once(db: Session) -> list[str]:
    """One pass: for every project with a waiting proof whose GitHub has nothing running or waiting, start its oldest
    proof's check — the sentences of the starts GitHub refused."""
    from backend.core.offload import BlockingWorkTimedOut, run_blocking
    from backend.services import claude_agent, orchestrator

    rows = db.execute(
        select(ProofDispatch, Project)
        .join(Project, Project.id == ProofDispatch.project_id)
        .where(ProofDispatch.dispatched_at.is_(None), ProofDispatch.attempts < MAX_ATTEMPTS)
        .order_by(ProofDispatch.created_at, ProofDispatch.branch)
    ).all()
    warnings: list[str] = []
    seen: set[uuid.UUID] = set()
    for proof, project in rows:
        if project.id in seen:
            continue
        seen.add(project.id)
        if await ci_runs.busy(ci_runs.repo_of(project.repo_url), timeout=GITHUB_TIMEOUT_SECONDS) is not False:
            continue
        try:
            why = await run_blocking(
                orchestrator._start_ci,
                claude_agent.PROJECTS_ROOT / project.slug,
                proof.workflow,
                proof.branch,
                cap=START_CAP_SECONDS,
            )
        except BlockingWorkTimedOut:
            why = f"GitHub do {START_CAP_SECONDS} s neodpovedal"
        if why:
            proof.attempts += 1
            proof.problem = why
            warnings.append(
                f"{project.name}: kontrola {proof.workflow} dôkazu na vetve {proof.branch} sa nespustila: {why}"
            )
        else:
            proof.dispatched_at = datetime.now(timezone.utc)
            proof.problem = None
    db.commit()
    return warnings
