"""DEV-991 — the release check runs as long as its project says, and a run that passed on GitHub on exactly the verified
commit is not run a second time.

29.12.2026 Shopping Assistant 0.1.0 stood in Verifikácia. Its release check takes ~108 min; the cockpit ran it under
15 min written in its code, so even a faultless version could never pass — although the project's workflow „Release
acceptance“ (limit 150 min) had passed the same check on the same commit two hours before, and the cockpit saw it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services import orchestrator
from tests.test_a_service_that_keeps_crashing_fails_the_launch_check import MIGRATE_DONE, UP, _Docker, _stack
from tests.test_the_release_check_runs_where_it_belongs import _script

#: The real check — the suite's conftest says „no checks“ for every project so that nothing asks the real GitHub.
HAS_CI = orchestrator._project_has_ci
SHA = "fad0add5c0ffee5c0ffee5c0ffee5c0ffee5c0ff"
WORKFLOW = """name: Release acceptance
on:
  push:
    branches: [main]
jobs:
  acceptance:
    runs-on: andros-ubuntu-shopping-assistant
    timeout-minutes: 150
    steps:
      - uses: actions/checkout@v6
      - name: Release acceptance
        run: bash release_smoke_test.sh
"""
#: GitHub's log of the job: every line starts with the job, the step and the time.
LOG = "\n".join(
    f"acceptance\tRelease acceptance\t2026-12-29T06:1{n}:00Z {line}"
    for n, line in enumerate(
        [
            "FEATURE_RAN=order-confirmation",
            "ASSERTIONS_RUN=67",
            "FEATURE_ASSERTIONS_RUN=8",
            "NEGATIVE_ASSERTIONS_RUN=21",
        ]
    )
)
GREEN = {"status": "completed", "conclusion": "success", "headSha": SHA}


def _run_on_github(number: int, **overrides) -> dict:
    return {
        "databaseId": 52449001000 + number,
        "number": number,
        "workflowName": "Release acceptance",
        "url": f"https://github.com/rauschiccsk/aa/actions/runs/{52449001000 + number}",
        **GREEN,
        **overrides,
    }


class _GitHub:
    """Stands in for git and gh behind the publish step; remembers every command it was asked."""

    def __init__(self, runs: list[dict], *, jobs=None, log: str = LOG, changed: str = "", listing_rc: int = 0):
        self.runs, self.log, self.changed, self.listing_rc = runs, log, changed, listing_rc
        self.jobs = jobs if jobs is not None else [{"name": "acceptance", "conclusion": "success"}]
        self.asked: list[list[str]] = []

    async def step(self, cmd: list[str], timeout: int) -> tuple[int, str]:
        self.asked.append(cmd)
        if cmd[0] == "git" and "status" in cmd:
            return 0, self.changed
        if cmd[0] == "git" and "remote.origin.url" in cmd:
            return 0, "https://github.com/rauschiccsk/aa.git\n"
        if cmd[:3] == ["gh", "run", "list"]:
            return self.listing_rc, json.dumps(self.runs)
        if cmd[:3] == ["gh", "run", "view"] and "jobs" in cmd:
            return 0, json.dumps({"jobs": self.jobs})
        if cmd[:3] == ["gh", "run", "view"] and "--log" in cmd:
            return 0, self.log
        raise AssertionError(f"unexpected command: {cmd}")


class _Script:
    """The cockpit's own run of the check — counted, so a test sees whether it ran."""

    def __init__(self, rc: int = 1, out: str = "ASSERTION FAILED (orders): run by the cockpit\n"):
        self.rc, self.out, self.calls = rc, out, 0

    async def run(self, script, env):
        self.calls += 1
        return self.rc, self.out


def _project(monkeypatch, tmp_path: Path, github: _GitHub, script: _Script) -> None:
    project = tmp_path / "aa"
    (project / ".github" / "workflows").mkdir(parents=True)
    (project / ".github" / "workflows" / "release-smoke.yml").write_text(WORKFLOW)
    (project / "release_smoke_test.sh").write_text("#!/bin/sh\n")
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(orchestrator, "_project_has_ci", HAS_CI)
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: SHA)
    monkeypatch.setattr(orchestrator, "_run_publish_step", github.step)
    monkeypatch.setattr(orchestrator, "_run_acceptance_script", script.run)
    monkeypatch.setattr(orchestrator, "_compose_smoke_step", _Docker([*UP, MIGRATE_DONE]).step)


@pytest.mark.asyncio
async def test_a_green_run_on_the_verified_commit_is_taken_and_the_check_is_not_run_again(monkeypatch, tmp_path):
    github, script = _GitHub([_run_on_github(5), _run_on_github(7)]), _Script()
    _project(monkeypatch, tmp_path, github, script)

    ok, detail, skipped = await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (8, 21))

    assert script.calls == 0
    assert (ok, skipped) == (True, False)
    assert detail == (
        "release acceptance PASS — 67 assertions (8 feature / 21 negative; declared 8 feature / 21 safety) — "
        "výsledok prevzatý z behu „Release acceptance“ #7 na GitHube na tom istom commite "
        "(https://github.com/rauschiccsk/aa/actions/runs/52449001007); NEX Studio Visual skúšku znova nespúšťalo"
    )
    assert ["gh", "run", "view", "52449001007", "-R", "rauschiccsk/aa", "--log"] in github.asked
    assert orchestrator.release_acceptance_log("aa").read_text(encoding="utf-8") == LOG


@pytest.mark.asyncio
async def test_the_coverage_of_a_taken_run_is_judged_like_the_cockpits_own(monkeypatch, tmp_path):
    thin = LOG.replace("FEATURE_ASSERTIONS_RUN=8", "FEATURE_ASSERTIONS_RUN=0")
    _project(monkeypatch, tmp_path, _GitHub([_run_on_github(7)], log=thin), _Script())
    ok_taken, detail_taken, _ = await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (8, 21))

    monkeypatch.setattr(orchestrator, "_run_publish_step", _GitHub([]).step)
    monkeypatch.setattr(orchestrator, "_run_acceptance_script", _Script(0, thin).run)
    ok_own, detail_own, _ = await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (8, 21))

    assert (ok_taken, ok_own) == (False, False)
    assert detail_taken.startswith(detail_own + " — výsledok prevzatý z behu „Release acceptance“ #7")


@pytest.mark.parametrize(
    "github",
    [
        pytest.param(_GitHub([_run_on_github(7, headSha="0" * 40)]), id="a run on another commit"),
        pytest.param(_GitHub([_run_on_github(7, conclusion="failure")]), id="a red run"),
        pytest.param(_GitHub([_run_on_github(7, status="in_progress", conclusion="")]), id="a run still going"),
        pytest.param(
            _GitHub([_run_on_github(7)], jobs=[{"name": "acceptance", "conclusion": "skipped"}]), id="a skipped job"
        ),
        pytest.param(_GitHub([_run_on_github(7)], log="acceptance\tSet up job\tnothing ran\n"), id="no count"),
        pytest.param(_GitHub([_run_on_github(7)], listing_rc=1), id="github cannot answer"),
    ],
)
@pytest.mark.asyncio
async def test_no_proof_of_a_passed_check_on_github_and_the_cockpit_runs_it_itself(monkeypatch, tmp_path, github):
    script = _Script()
    _project(monkeypatch, tmp_path, github, script)

    ok, detail, _ = await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (8, 21))

    assert script.calls == 1
    assert ok is False
    assert detail == "release_smoke_test.sh exit 1: ASSERTION FAILED (orders): run by the cockpit"


@pytest.mark.asyncio
async def test_a_changed_work_tree_is_never_matched_with_a_run_on_github(monkeypatch, tmp_path):
    github, script = _GitHub([_run_on_github(7)], changed=" M backend/app/orders.py\n"), _Script()
    _project(monkeypatch, tmp_path, github, script)

    await orchestrator._run_release_acceptance(_stack(tmp_path), "aa", (8, 21))

    assert script.calls == 1
    assert [cmd for cmd in github.asked if cmd[0] == "gh"] == []


def _workflow(tmp_path: Path, text: str, name: str = "release-smoke.yml") -> Path:
    folder = tmp_path / "projekt" / ".github" / "workflows"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)
    return tmp_path / "projekt"


@pytest.mark.parametrize(
    ("workflows", "limit"),
    [
        pytest.param({"release-smoke.yml": WORKFLOW}, 150 * 60, id="the job's limit"),
        pytest.param(
            {"release-smoke.yml": WORKFLOW.replace("run: bash", "timeout-minutes: 120\n        run: bash")},
            120 * 60,
            id="the step's own limit before the job's",
        ),
        pytest.param({"release-smoke.yml": WORKFLOW.replace("    timeout-minutes: 150\n", "")}, 900, id="no limit"),
        pytest.param({"ci.yml": WORKFLOW.replace("bash release_smoke_test.sh", "pytest")}, 900, id="not the check"),
        pytest.param({}, 900, id="no workflow"),
    ],
)
def test_the_check_may_run_as_long_as_the_project_s_workflow_lets_it(tmp_path, workflows, limit):
    from backend.services import release_check_ci

    project = tmp_path / "projekt"
    project.mkdir()
    for name, text in workflows.items():
        _workflow(tmp_path, text, name)

    assert release_check_ci.limit_seconds(project, 900) == limit


@pytest.mark.asyncio
async def test_the_cockpit_runs_the_check_under_its_project_s_limit_or_the_default_from_the_settings(
    monkeypatch, tmp_path
):
    limits: list[int] = []

    async def _guarded(proc, guard, limit):
        limits.append(limit)
        await proc.wait()
        return 0, ""

    monkeypatch.setattr(orchestrator, "_await_guarded", _guarded)
    monkeypatch.setattr(orchestrator.settings, "release_acceptance_timeout_seconds", 600)
    script = _script(tmp_path, "true\n")

    await orchestrator._run_acceptance_script(script, {"SMOKE_PROJECT": "x"})
    _workflow(tmp_path, WORKFLOW)
    await orchestrator._run_acceptance_script(script, {"SMOKE_PROJECT": "x"})

    assert limits == [600, 150 * 60]
