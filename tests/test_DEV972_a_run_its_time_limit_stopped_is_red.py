"""DEV-972 — a run on GitHub that its own workflow's time limit stopped is a failure, not a cancelled run.

28.12.2026 Shopping Assistant 0.1.0: the workflow Release acceptance (``timeout-minutes: 150``) ran 13:10:33 → 15:40:54
and GitHub ended it ``cancelled`` with „The operation was canceled.“ — exactly like a run someone cancels by hand. The
cockpit does not count a cancelled run, so the gate after Programovanie said „Kontroly na GitHube po Programovaní
prešli: CI zelené (postup Secrets, postup CI)“. The Auditor then ran the same test itself, waited for it almost two
hours and was stopped by its own limit without a verdict.

Pinned here: a cancelled run with a job that ran its whole limit is red and the sentence names the workflow and the
limit; a run cancelled earlier stays what it was; the gate after Programovanie reads it the same way.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from backend.services import ci_status

REPO = "rauschiccsk/shopping-assistant"
RUN_ID = 52301825964
WORKFLOW = """name: Release acceptance
on: [push]
jobs:
  acceptance:
    runs-on: [self-hosted]
    timeout-minutes: 150
    steps:
      - run: ./release_smoke_test.sh
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture()
def project(tmp_path) -> tuple[Path, str]:
    root = tmp_path / "shopping-assistant"
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "release-smoke.yml").write_text(WORKFLOW, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")
    return root, _git(root, "rev-parse", "HEAD")


def _rows(acceptance_conclusion: str = "cancelled") -> list[dict]:
    return [
        {"workflowName": "Secrets", "status": "completed", "conclusion": "success", "databaseId": RUN_ID - 111},
        {"workflowName": "CI", "status": "completed", "conclusion": "success", "databaseId": RUN_ID - 4},
        {
            "workflowName": "Release acceptance",
            "status": "completed",
            "conclusion": acceptance_conclusion,
            "databaseId": RUN_ID,
        },
    ]


def _github(sha: str, finished: str):
    """GitHub's answers about the run and its jobs; ``git`` runs for real on the project."""

    async def run(command: list[str]) -> tuple[int, str]:
        if command[:2] == ["gh", "api"] and command[2] == f"repos/{REPO}/actions/runs/{RUN_ID}":
            return 0, json.dumps({"path": ".github/workflows/release-smoke.yml", "head_sha": sha})
        if command[:2] == ["gh", "api"] and command[2] == f"repos/{REPO}/actions/runs/{RUN_ID}/jobs":
            job = {
                "name": "acceptance",
                "conclusion": "cancelled",
                "started_at": "2026-12-28T13:10:33Z",
                "completed_at": finished,
            }
            return 0, json.dumps({"jobs": [job]})
        if command[0] == "git":
            done = subprocess.run(command, capture_output=True, text=True, check=False)
            return done.returncode, done.stdout + done.stderr
        raise AssertionError(f"unexpected question: {command}")

    return run


@pytest.mark.asyncio
async def test_a_run_its_time_limit_stopped_is_red_and_says_so(project) -> None:
    root, sha = project
    rows = await ci_status.mark_time_limited(_rows(), REPO, root, _github(sha, "2026-12-28T15:40:54Z"))

    assert ci_status.verdikt(rows) == (
        "red",
        f"CI zlyhalo (postup Release acceptance, beh {RUN_ID}, zastavil ho časový limit postupu 150 min)",
    )


@pytest.mark.asyncio
async def test_a_run_cancelled_before_its_limit_stays_cancelled(project) -> None:
    root, sha = project
    rows = await ci_status.mark_time_limited(_rows(), REPO, root, _github(sha, "2026-12-28T13:13:40Z"))

    assert rows == _rows()
    assert ci_status.verdikt(rows)[0] == "green"


@pytest.mark.asyncio
async def test_the_gate_after_programovanie_reads_the_time_limited_run_as_red(monkeypatch, project) -> None:
    from backend.services import orchestrator

    root, sha = project
    github = _github(sha, "2026-12-28T15:40:54Z")

    async def step(command, _timeout):
        if "remote.origin.url" in command:
            return 0, f"https://github.com/{REPO}.git"
        if command[:3] == ["gh", "run", "list"]:
            return 0, json.dumps(_rows())
        return await github(command)

    async def no_waiting(_seconds):
        return None

    monkeypatch.setattr(orchestrator, "_repo_head", lambda _root: sha)
    monkeypatch.setattr(orchestrator, "_project_has_ci", lambda _root: True)
    monkeypatch.setattr(orchestrator, "_run_publish_step", step)
    monkeypatch.setattr(orchestrator.asyncio, "sleep", no_waiting)

    state, detail = await orchestrator._ci_status_for_head(root, patient=False)

    assert (state, detail) == (
        "red",
        f"CI zlyhalo (postup Release acceptance, beh {RUN_ID}, zastavil ho časový limit postupu 150 min)",
    )


@pytest.mark.asyncio
async def test_the_screen_and_poradca_read_it_the_same_way(monkeypatch, project) -> None:
    """The build line and Poradca ask through :func:`ci_status._behy_z_githubu` — the same rule as the gate."""
    import asyncio

    root, sha = project
    github = _github(sha, "2026-12-28T15:40:54Z")

    def ask(command, cwd=None):
        if command[:3] == ["gh", "run", "list"]:
            return 0, json.dumps(_rows())
        return asyncio.run(github(command))

    monkeypatch.setattr(ci_status, "_bez_cakania", ask)

    rows, failure = await ci_status._behy_z_githubu(root, REPO, sha)

    assert failure is None
    assert ci_status.verdikt(rows)[0] == "red"


@pytest.mark.asyncio
async def test_spustit_kontroly_znova_runs_the_time_limited_run_again(db_session, monkeypatch) -> None:
    """In Verifikácia the gate stops a passed Auditor on the time-limited run, and „Spustiť kontroly znova“ runs that
    run again — what the gate saw as red is what is run again."""
    from backend.services import orchestrator
    from tests.test_red_checks_can_be_run_again_from_the_cockpit import (
        _auditor_that_writes,
        _ban_deploy_calls,
        _choose,
        _GitHub,
        _make_version,
        _options,
        _seed_verifikacia,
        _stub_smoke,
        _verdict_pass,
    )

    repo = "rauschiccsk/nex-demo"
    rows = [
        {"status": "completed", "conclusion": "success", "databaseId": 41, "workflowName": "CI", "headBranch": "main"},
        {
            "status": "completed",
            "conclusion": "cancelled",
            "databaseId": RUN_ID,
            "workflowName": "Release acceptance",
            "headBranch": "main",
        },
    ]
    github = _GitHub(monkeypatch, rows)
    plain_step = github.step

    async def step(cmd, timeout):
        if cmd[:2] == ["gh", "api"] and cmd[2] == f"repos/{repo}/actions/runs/{RUN_ID}":
            return 0, json.dumps({"path": ".github/workflows/release-smoke.yml", "head_sha": github.head})
        if cmd[:2] == ["gh", "api"] and cmd[2] == f"repos/{repo}/actions/runs/{RUN_ID}/jobs":
            job = {
                "name": "acceptance",
                "conclusion": "cancelled",
                "started_at": "2026-12-28T13:10:33Z",
                "completed_at": "2026-12-28T15:40:54Z",
            }
            return 0, json.dumps({"jobs": [job]})
        if cmd[0] == "git" and "show" in cmd:
            return 0, WORKFLOW
        return await plain_step(cmd, timeout)

    monkeypatch.setattr(orchestrator, "_run_publish_step", step)
    version, _project = _make_version(db_session)
    _seed_verifikacia(db_session, version.id)
    _auditor_that_writes(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)

    assert (state.status, state.block_reason) == ("blocked", "decision_needed")
    assert "rerun_ci" in _options(db_session, version.id)
    await _choose(db_session, version.id, "rerun_ci")
    assert github.reruns == [["gh", "run", "rerun", str(RUN_ID), "--failed", "-R", repo]]
