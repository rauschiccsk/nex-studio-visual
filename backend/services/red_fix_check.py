"""DEV-942 — a task fixing the red main branch ends only when the checks that were red pass on the Staviteľ's commit.

26.–28.12.2026, Shopping Assistant 0.1.0: the release acceptance (the workflow Release acceptance, 27 phases) runs only
on GitHub, in Docker, and the Staviteľ cannot run it in Programovanie. It fixed blind, the run of the main branch showed
the next failure, and every phase cost one round on GitHub and one „Vrátiť Staviteľovi na opravu“ of the Manažér — five
rounds in two days, 4 phases of 27 passing. Director 28.12.2026: „Súhlasím“ (the plan: the Staviteľ runs the release
acceptance itself during the fix).

When a task starts on a red main branch (DEV-260), the cockpit — the Staviteľ may not push (DEV-173, DEV-179) — sends
the Staviteľ's commit to a side branch of its own, starts there exactly the workflows that were red, waits for them and
answers: passed, failed with what broke (the workflow, its failed step and the telling lines of the job's log — the
Staviteľ gets them in the same task as its next attempt), or cannot say why (the task then goes on and the run of the
main branch decides, as before). The side branch is deleted afterwards.

The wait is the workflow's own: as long as its jobs may run by their `timeout-minutes` plus a wait for the runner — a
fixed 45 minutes gave up on Shopping Assistant's release acceptance (150 minutes allowed) while it was still running.
A run the cockpit no longer waits for is cancelled on GitHub: left running, it held one of the project's two runners and
the CI of the main branch queued behind it (28.12.2026).
"""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional

import httpx
import yaml

from backend.config.settings import settings
from backend.core.offload import BlockingWorkTimedOut, run_blocking
from backend.core.test_seam import for_tests
from backend.services import ci_runs, git_push
from backend.services.github_validation import GITHUB_API_BASE, github_headers

logger = logging.getLogger(__name__)

#: The side branches the cockpit checks a fix on — never the main branch, never a red proof's.
BRANCH_PREFIX = "fix-check/"
#: How long a push, a start of a workflow and a question to GitHub may take.
GIT_TIMEOUT_SECONDS = 60
GITHUB_TIMEOUT_SECONDS = 30
#: The telling lines of a failed job's log the Staviteľ gets: at most this many, each at most this long.
EXCERPT_LINES = 40
EXCERPT_LINE_CHARS = 300
#: What a line says when it tells what broke — test runners, assertions, compilers and GitHub's own error marker.
_TELLING = re.compile(
    r"ASSERTION FAILED|AssertionError|\bFAILED\b|\bFAIL\b|\bERROR\b|Error:|##\[error\]|^E\s{2,}|✗|×|\bfailed\b"
)
#: What a line says when a test run itself gives its verdict — these are never pushed out by noise around them.
_DECISIVE = re.compile(r"ASSERTION FAILED|AssertionError|\bFAILED\b|^E\s{2,}|✗")
#: Every run of digits — lines that differ only in them (process numbers, ports, times) are one line repeated.
_DIGITS = re.compile(r"\d+")
#: GitHub's own limit for a job whose `timeout-minutes` says none (or says it by an expression).
GITHUB_DEFAULT_JOB_MINUTES = 360
#: GitHub's timestamp in front of every line of a job's log.
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")


@dataclass(frozen=True)
class Outcome:
    """What the checks said about the fix — exactly one of the three holds."""

    #: Every workflow that was red passed on the fix.
    passed: bool = False
    #: The sentence for the Staviteľ when a workflow is still red — its next attempt starts from it.
    failure: Optional[str] = None
    #: Why the cockpit could not say — the task then goes on and the run of the main branch decides.
    unknown: Optional[str] = None


def branch_for(version_number: str, task_label: str, sha: str) -> str:
    """The fix's own side branch — one per version, task and commit, so a re-run never meets another one's runs."""
    return f"{BRANCH_PREFIX}v{version_number}-task-{task_label}-{sha[:12]}"


def _merge_key(line: str) -> str:
    """Lines with the same key are one line repeated. A verdict line is merged only with the very same line — two
    failed tests may differ only in a digit (``test_1``, ``test_2``) and each must keep its name."""
    return line if _DECISIVE.search(line) else _DIGITS.sub("#", line)


def _collapsed(lines: list[str]) -> list[tuple[str, int]]:
    """The lines with those that differ only in digits merged (:func:`_merge_key`): the first one stays in its place,
    with how many times the same line came."""
    counts: dict[str, int] = {}
    for line in lines:
        key = _merge_key(line)
        counts[key] = counts.get(key, 0) + 1
    seen: set[str] = set()
    result = []
    for line in lines:
        key = _merge_key(line)
        if key in seen:
            continue
        seen.add(key)
        result.append((line, counts[key]))
    return result


def excerpt(log: str) -> str:
    """The telling lines of a job's log for the Staviteľ, without GitHub's timestamps. Lines differing only in digits
    are merged (` (×N)`) so a flood of one repeated message cannot push the cause out. The lines that carry a test
    verdict (:data:`_DECISIVE`) are always chosen — the last :data:`EXCERPT_LINES` of them at most — and the rest of
    the :data:`EXCERPT_LINES` slots go to the last other telling lines; all in the log's order. When no line tells, the
    log's last lines. A line naming a token never leaves the cockpit."""
    lines = [_STAMP.sub("", raw).rstrip() for raw in log.splitlines()]
    collapsed = _collapsed([line for line in lines if line.strip() and "token=" not in line.lower()])
    # The line is judged as it was in the log — the ` (×N)` suffix is ours and says nothing about the line.
    telling = [n for n, (line, _) in enumerate(collapsed) if _TELLING.search(line)]
    if not telling:
        chosen = list(range(len(collapsed)))[-EXCERPT_LINES:]
    else:
        decisive = [n for n in telling if _DECISIVE.search(collapsed[n][0])][-EXCERPT_LINES:]
        others = [n for n in telling if not _DECISIVE.search(collapsed[n][0])]
        room = EXCERPT_LINES - len(decisive)
        chosen = sorted(decisive + (others[-room:] if room > 0 else []))
    # A long line is cut before the count is added, so the count always stays.
    return "\n".join(
        collapsed[n][0][:EXCERPT_LINE_CHARS] + (f" (×{collapsed[n][1]})" if collapsed[n][1] > 1 else "") for n in chosen
    )


def _failure_sentence(failed: list[ci_runs.Run], excerpts: dict[int, str]) -> str:
    parts = []
    for run in failed:
        where = f" v časti „{run.failed_step}“" if run.failed_step else ""
        part = f"kontrola „{run.workflow}“ na tvojom commite stále padá{where} ({run.url})"
        if excerpts.get(run.id):
            part += f". Riadky zo záznamu behu:\n```\n{excerpts[run.id]}\n```"
        parts.append(part)
    return (
        "NEX Studio Visual spustilo na GitHube kontroly, ktoré boli na hlavnej vetve červené, na tvojom commite: "
        + "; ".join(parts)
        + "\nOprav príčinu a odovzdaj úlohu znova — kontroly sa spustia znova, kým neprejdú."
    )


@for_tests
async def _job_log(repo: str, run: ci_runs.Run) -> str:
    """The log of the run's first failed job — empty when GitHub does not give it."""
    try:
        async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT_SECONDS, follow_redirects=True) as client:
            jobs = await client.get(
                f"{GITHUB_API_BASE}/repos/{repo}/actions/runs/{run.id}/attempts/{run.attempt}/jobs",
                params={"per_page": 100},
                headers=github_headers(),
            )
            if jobs.status_code != 200:
                return ""
            failed = [j for j in jobs.json().get("jobs") or [] if j.get("conclusion") == "failure"]
            if not failed:
                return ""
            log = await client.get(
                f"{GITHUB_API_BASE}/repos/{repo}/actions/jobs/{failed[0]['id']}/logs", headers=github_headers()
            )
            return log.text if log.status_code == 200 else ""
    except (httpx.HTTPError, ValueError, KeyError):
        return ""


def _newest_per_workflow(runs: list[ci_runs.Run], branch: str, sha: str) -> dict[str, ci_runs.Run]:
    newest: dict[str, ci_runs.Run] = {}
    for run in runs:  # GitHub lists the newest first
        if run.branch == branch and run.sha == sha:
            newest.setdefault(run.workflow, run)
    return newest


@for_tests
def _clock() -> float:
    return time.monotonic()


async def prove(
    project_root: Path,
    repo: Optional[str],
    sha: str,
    reds: list[ci_runs.Run],
    branch: str,
    *,
    start: Callable[[Path, str, str], Optional[str]],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Outcome:
    """Run the workflows of *reds* on *sha* sent to *branch* and wait for their answer (:class:`Outcome`). *start* is
    the cockpit's one way to start a workflow on a branch (``orchestrator._start_ci``). Never raises."""
    if not repo:
        return Outcome(unknown=ci_runs.NO_REPOSITORY)
    files = {run.workflow: run.workflow_file for run in reds}
    missing = sorted(name for name, file in files.items() if not file)
    if missing:
        return Outcome(unknown="GitHub nepovedal, v ktorom súbore je kontrola " + ", ".join(f"„{m}“" for m in missing))
    pushed = await asyncio.to_thread(
        git_push.push, project_root, "origin", f"{sha}:refs/heads/{branch}", timeout=GIT_TIMEOUT_SECONDS
    )
    if pushed.returncode != 0:
        return Outcome(unknown=f"commit sa na vedľajšiu vetvu nedostal: {pushed.stderr.strip() or 'git push zlyhal'}")
    try:
        limits = [await asyncio.to_thread(_workflow_minutes, project_root, sha, file) for file in files.values()]
        for name, file in files.items():
            try:
                why = await run_blocking(start, project_root, file, branch, cap=GIT_TIMEOUT_SECONDS + 10)
            except BlockingWorkTimedOut:
                why = f"GitHub do {GIT_TIMEOUT_SECONDS} s neodpovedal"
            if why:
                # A workflow started before this one would run on for nothing and hold a runner.
                await _cancel_unfinished(repo, sha, branch)
                return Outcome(unknown=f"kontrola „{name}“ sa na vedľajšej vetve nespustila: {why}")
        return await _wait(repo, sha, branch, sorted(files), _wait_seconds(limits), sleep)
    finally:
        removed = await asyncio.to_thread(
            git_push.push, project_root, "origin", "--delete", branch, timeout=GIT_TIMEOUT_SECONDS
        )
        if removed.returncode != 0:
            logger.warning("the fix-check branch %s stayed on GitHub: %s", branch, removed.stderr.strip()[:300])


def job_minutes(workflow_text: str) -> Optional[int]:
    """How long a run of the workflow may take by its own words: the longest chain of its jobs along `needs`, each job
    as long as its `timeout-minutes` (GitHub's :data:`GITHUB_DEFAULT_JOB_MINUTES` when it names none). None when the
    text is no workflow."""
    try:
        doc = yaml.safe_load(workflow_text)
    except yaml.YAMLError:
        return None
    jobs = doc.get("jobs") if isinstance(doc, dict) else None
    if not isinstance(jobs, dict) or not jobs:
        return None

    def own(job: object) -> int:
        value = job.get("timeout-minutes") if isinstance(job, dict) else None
        return int(value) if isinstance(value, (int, float)) and value > 0 else GITHUB_DEFAULT_JOB_MINUTES

    def chain(name: str, seen: frozenset[str]) -> int:
        job = jobs[name]
        needs = job.get("needs") if isinstance(job, dict) else None
        before = [needs] if isinstance(needs, str) else needs if isinstance(needs, list) else []
        longest = max((chain(n, seen | {name}) for n in before if n in jobs and n not in seen), default=0)
        return own(job) + longest

    return max(chain(name, frozenset()) for name in jobs)


@for_tests
def _workflow_minutes(project_root: Path, sha: str, file: str) -> Optional[int]:
    """:func:`job_minutes` of the workflow *file* as it is in the commit *sha* — None when git cannot show it."""
    try:
        shown = subprocess.run(
            ["git", "-C", str(project_root), "show", f"{sha}:.github/workflows/{file}"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return job_minutes(shown.stdout) if shown.returncode == 0 else None


def _wait_seconds(limits: list[Optional[int]]) -> int:
    """How long to wait for the checks: the longest of them by its own limit plus a wait for the runner — the fixed
    :attr:`settings.red_fix_check_timeout_seconds` when a limit cannot be read."""
    if not limits or any(minutes is None for minutes in limits):
        return settings.red_fix_check_timeout_seconds
    return max(m for m in limits if m is not None) * 60 + settings.red_fix_check_queue_seconds


@for_tests
async def _cancel(repo: str, run: ci_runs.Run) -> None:
    """Ask GitHub to cancel *run* — a refusal is only logged: the branch is deleted anyway."""
    try:
        async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT_SECONDS) as client:
            answer = await client.post(
                f"{GITHUB_API_BASE}/repos/{repo}/actions/runs/{run.id}/cancel", headers=github_headers()
            )
        if answer.status_code not in (202, 409):  # 409: it has ended meanwhile
            logger.warning("GitHub did not cancel the fix-check run %s: %s", run.url, answer.status_code)
    except httpx.HTTPError as exc:
        logger.warning("GitHub did not cancel the fix-check run %s: %s", run.url, exc)


async def _cancel_unfinished(repo: str, sha: str, branch: str, runs: Optional[dict[str, ci_runs.Run]] = None) -> None:
    """Cancel every run of the side branch that has not ended — the cockpit no longer waits for it."""
    if runs is None:
        listing = await ci_runs.listing(repo, timeout=GITHUB_TIMEOUT_SECONDS, fresh=True)
        runs = _newest_per_workflow(listing.runs if not listing.error else [], branch, sha)
    for run in runs.values():
        if run.state in (ci_runs.RUNNING, ci_runs.WAITING):
            await _cancel(repo, run)


async def _wait(
    repo: str,
    sha: str,
    branch: str,
    workflows: list[str],
    wait_seconds: int,
    sleep: Callable[[float], Awaitable[None]],
) -> Outcome:
    deadline = _clock() + wait_seconds
    while True:
        listing = await ci_runs.listing(repo, timeout=GITHUB_TIMEOUT_SECONDS, fresh=True)
        runs = _newest_per_workflow(listing.runs if not listing.error else [], branch, sha)
        done = {name: run for name, run in runs.items() if run.state not in (ci_runs.RUNNING, ci_runs.WAITING)}
        if all(name in done for name in workflows):
            failed = [done[name] for name in workflows if done[name].state != ci_runs.SUCCESS]
            if not failed:
                return Outcome(passed=True)
            if all(run.state == ci_runs.CANCELLED for run in failed):
                return Outcome(unknown="kontrola na vedľajšej vetve bola zrušená")
            logs = await asyncio.gather(*(_job_log(repo, run) for run in failed))
            return Outcome(failure=_failure_sentence(failed, {run.id: excerpt(log) for run, log in zip(failed, logs)}))
        if _clock() >= deadline:
            await _cancel_unfinished(repo, sha, branch, runs)
            return Outcome(unknown=f"kontrola na vedľajšej vetve nedobehla do {wait_seconds // 60} min")
        await sleep(settings.red_fix_check_poll_seconds)
