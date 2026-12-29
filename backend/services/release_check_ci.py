"""DEV-991 — the project's release check (``release_smoke_test.sh``) as the project's own workflows run it.

Verifikácia ran the release check itself under one number for every project, written in the code (15 min). Shopping
Assistant's check takes ~108 min — its orders and restarts wait in real time — so even a faultless version could never
pass, although the same check on the same commit was green in the project's workflow on GitHub (limit 150 min). The
cockpit even saw that run, and then ran the check again, and the Auditor a third time.

Two answers, both read from the project, never from a list in the cockpit:

* :func:`limit_seconds` — how long the cockpit lets the check run: what the project's workflow that runs it allows it
  (the step's ``timeout-minutes``, else its job's); a project with no such workflow gets the cockpit's default.
* :func:`green_run` — a run of such a workflow that passed on exactly the commit being verified: Verifikácia takes its
  result and output (the coverage of checks is judged from it as from its own run) instead of running the check again.
  Only a run whose every job passed and whose output carries the check's count of assertions is taken — a skipped job
  or a run that never reached the check is no proof, and then the cockpit runs the check itself.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional

import yaml

logger = logging.getLogger(__name__)

#: The project's release check, as Verifikácia runs it from the project's root.
RELEASE_CHECK_SCRIPT = "release_smoke_test.sh"
#: How many runs of one workflow on one commit are asked for — re-runs and manual starts, never hundreds.
RUNS_PER_COMMIT = 20
#: The check's count of assertions — a log without it never reached the check (or the check asserted nothing).
_ASSERTIONS_RUN = re.compile(r"\bASSERTIONS_RUN=(\d+)")

#: The seam that asks GitHub: a ``gh`` command → ``(returncode, output)``; never raises (the orchestrator's publish
#: step).
Ask = Callable[[list[str]], Awaitable[tuple[int, str]]]


@dataclass(frozen=True)
class CheckJob:
    """A job of the project's workflow with a step that runs the release check."""

    workflow_file: str
    job: str
    #: The step's ``timeout-minutes``, else the job's; None when neither names one.
    minutes: Optional[int]


@dataclass(frozen=True)
class TakenRun:
    """A run on GitHub that passed the release check on the verified commit — its output stands for the cockpit's."""

    workflow: str
    number: int
    url: str
    output: str


def _minutes(value: object) -> Optional[int]:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def _runs_the_check(step: object) -> bool:
    return isinstance(step, dict) and RELEASE_CHECK_SCRIPT in str(step.get("run") or "")


def check_jobs(project_root: Path) -> list[CheckJob]:
    """Every job of the project's workflows (``.github/workflows/*.yml|*.yaml``) with a step that runs the check."""
    folder = project_root / ".github" / "workflows"
    if not folder.is_dir():
        return []
    found: list[CheckJob] = []
    for path in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            continue
        jobs = doc.get("jobs") if isinstance(doc, dict) else None
        if not isinstance(jobs, dict):
            continue
        for name, job in jobs.items():
            steps = job.get("steps") if isinstance(job, dict) else None
            for step in steps if isinstance(steps, list) else []:
                if _runs_the_check(step):
                    minutes = _minutes(step.get("timeout-minutes")) or _minutes(job.get("timeout-minutes"))
                    found.append(CheckJob(workflow_file=path.name, job=str(name), minutes=minutes))
    return found


def limit_seconds(project_root: Path, default: int) -> int:
    """How long the release check may run: the longest limit a workflow of the project gives it, else *default*."""
    limits = [job.minutes * 60 for job in check_jobs(project_root) if job.minutes]
    return max(limits) if limits else default


async def _json(ask: Ask, command: list[str]) -> Optional[object]:
    rc, out = await ask(command)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


async def green_run(project_root: Path, repo: str, sha: str, ask: Ask) -> Optional[TakenRun]:
    """The newest run on *sha* of a workflow that runs the release check, in which every job passed and the check
    said how many assertions it ran — None when there is none, or GitHub cannot say (the cockpit then runs the check
    itself; not knowing is never a pass)."""
    for workflow_file in sorted({job.workflow_file for job in check_jobs(project_root)}):
        runs = await _json(
            ask,
            [
                "gh", "run", "list", "-R", repo, "--workflow", workflow_file, "--commit", sha,
                "--limit", str(RUNS_PER_COMMIT),
                "--json", "databaseId,number,headSha,conclusion,url,workflowName",
            ],
        )  # fmt: skip
        passed = [
            r
            for r in (runs if isinstance(runs, list) else [])
            if isinstance(r, dict) and r.get("headSha") == sha and r.get("conclusion") == "success"
        ]
        for run in sorted(passed, key=lambda r: int(r.get("number") or 0), reverse=True):
            run_id = str(run.get("databaseId") or "")
            if not run_id:
                continue
            view = await _json(ask, ["gh", "run", "view", run_id, "-R", repo, "--json", "jobs"])
            jobs = view.get("jobs") if isinstance(view, dict) else None
            if (
                not isinstance(jobs, list)
                or not jobs
                or any(not isinstance(j, dict) or j.get("conclusion") != "success" for j in jobs)
            ):
                continue
            rc, log = await ask(["gh", "run", "view", run_id, "-R", repo, "--log"])
            if rc != 0 or not _ASSERTIONS_RUN.search(log):
                continue
            logger.info("release check taken from GitHub run %s (%s) on %s", run_id, workflow_file, sha[:7])
            return TakenRun(
                workflow=str(run.get("workflowName") or workflow_file),
                number=int(run.get("number") or 0),
                url=str(run.get("url") or ""),
                output=log,
            )
    return None
