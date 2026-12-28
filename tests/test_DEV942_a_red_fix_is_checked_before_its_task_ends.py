"""DEV-942 — a task fixing the red main branch ends only when the checks that were red pass on the Staviteľ's commit.

26.–28.12.2026, Shopping Assistant 0.1.0: the release acceptance runs only on GitHub; the Staviteľ fixed blind and every
phase of 27 cost one round on the main branch and one „Vrátiť Staviteľovi na opravu“ — five rounds in two days. Now the
cockpit runs the red workflows on the fix's own side branch inside the task and hands a red answer back as the next
attempt.
"""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone

import pytest

from backend.db.models.pipeline import PipelineMessage
from backend.db.models.tasks import Task
from backend.services import ci_runs, git_push, orchestrator, red_fix_check
from tests.test_a_task_does_not_start_on_a_red_main_branch import FIX_FIRST, _build, _stub

REPO = "rauschiccsk/shopping-assistant"
SHA = "c" * 40
BRANCH = "fix-check/v0.1.0-task-12.6.1-cccccccccccc"
LOG = (
    "2026-12-26T18:14:31.0000000Z ── phase approval\n"
    "2026-12-26T18:14:31.9712810Z ASSERTION FAILED (recipe): the cart of shop-a.test empty did not happen "
    "within 300 s\n"
    "2026-12-26T18:14:32.0000000Z worker-1 | GET /health 200 OK\n"
    "2026-12-26T18:14:32.1000000Z worker-1 | callback?token=abc ASSERTION FAILED nothing to see\n"
    "2026-12-26T18:14:55.6741969Z ##[error]Process completed with exit code 1.\n"
)


def _run(
    state,
    *,
    workflow="Release acceptance",
    file="release-smoke.yml",
    branch=BRANCH,
    sha=SHA,
    n=1,
    step=None,
    subject=None,
):
    when = datetime(2026, 12, 28, 10, n % 60, tzinfo=timezone.utc)
    return ci_runs.Run(
        id=n,
        number=n,
        attempt=1,
        workflow=workflow,
        subject=subject or "fix(acceptance): the recipe phase (TASK #12.6.1)",
        event="workflow_dispatch",
        state=state,
        state_label=state,
        branch=branch,
        sha=sha,
        actor="nex-studio",
        created_at=when,
        started_at=when,
        updated_at=when,
        url=f"https://github.com/{REPO}/actions/runs/{n}",
        failed_step=step,
        workflow_file=file,
    )


#: The build of the red-main tests is at task #35.2.2 of 1.5.0 — the red run is of its task #35.2.1.
RED_ON_MAIN = _run(
    ci_runs.FAILURE,
    branch="main",
    sha="a" * 40,
    n=100,
    step="acceptance › Release acceptance",
    subject="x (TASK #35.2.1)",
)


@pytest.fixture
def github(monkeypatch):
    """GitHub as the cockpit sees it: pushes, starts, the runs it lists in turn, the logs it gives."""
    seen: dict = {
        "pushes": [],
        "starts": [],
        "answers": [],
        "asked": 0,
        "slept": 0,
        "clock": 0.0,
        "cancelled": [],
        "minutes": None,
    }

    def _push(root, *args, timeout):
        seen["pushes"].append(args)
        return subprocess.CompletedProcess(args, seen.get("push_rc", 0), "", seen.get("push_err", ""))

    async def _listing(repo, *, timeout, fresh=False):
        seen["asked"] += 1
        runs = seen["answers"].pop(0) if len(seen["answers"]) > 1 else seen["answers"][0]
        return ci_runs.Listing(repo=repo, runs=list(runs))

    async def _log(repo, run):
        return LOG

    async def _sleep(seconds):
        seen["slept"] += 1
        seen["clock"] += seconds

    monkeypatch.setattr(git_push, "push", _push)
    monkeypatch.setattr(ci_runs, "listing", _listing)
    monkeypatch.setattr(red_fix_check, "_job_log", _log)

    async def _cancel(repo, run):
        seen["cancelled"].append(run.id)

    monkeypatch.setattr(red_fix_check, "_clock", lambda: seen["clock"])
    monkeypatch.setattr(red_fix_check, "_cancel", _cancel)
    monkeypatch.setattr(red_fix_check, "_workflow_minutes", lambda root, sha, file: seen["minutes"])
    seen["sleep"] = _sleep
    return seen


def _start(seen, why=None):
    def start(root, workflow, branch):
        seen["starts"].append((workflow, branch))
        return why

    return start


async def _prove(seen, *, why=None):
    return await red_fix_check.prove(
        orchestrator.claude_agent.PROJECTS_ROOT / "shopping-assistant",
        REPO,
        SHA,
        [RED_ON_MAIN],
        BRANCH,
        start=_start(seen, why),
        sleep=seen["sleep"],
    )


# ── the check itself ──────────────────────────────────────────────────────────────────────────────────────────────


async def test_the_red_workflow_runs_on_the_fix_and_its_pass_is_the_answer(github):
    github["answers"] = [[], [_run(ci_runs.RUNNING)], [_run(ci_runs.SUCCESS)]]

    outcome = await _prove(github)

    assert outcome == red_fix_check.Outcome(passed=True)
    assert github["pushes"][0] == ("origin", f"{SHA}:refs/heads/{BRANCH}")
    assert github["starts"] == [("release-smoke.yml", BRANCH)]
    assert github["pushes"][-1] == ("origin", "--delete", BRANCH), "the side branch does not stay on GitHub"


async def test_a_red_answer_tells_the_workflow_its_step_and_the_lines_that_broke(github):
    github["answers"] = [[_run(ci_runs.FAILURE, step="acceptance › Release acceptance")]]

    outcome = await _prove(github)

    assert outcome.passed is False and outcome.unknown is None
    assert outcome.failure == (
        "NEX Studio Visual spustilo na GitHube kontroly, ktoré boli na hlavnej vetve červené, na tvojom commite: "
        "kontrola „Release acceptance“ na tvojom commite stále padá v časti „acceptance › Release acceptance“ "
        f"(https://github.com/{REPO}/actions/runs/1). Riadky zo záznamu behu:\n```\n"
        "ASSERTION FAILED (recipe): the cart of shop-a.test empty did not happen within 300 s\n"
        "##[error]Process completed with exit code 1.\n```\n"
        "Oprav príčinu a odovzdaj úlohu znova — kontroly sa spustia znova, kým neprejdú."
    )
    assert github["pushes"][-1] == ("origin", "--delete", BRANCH)


async def test_runs_of_another_branch_or_commit_are_not_its_answer(github):
    github["answers"] = [
        [_run(ci_runs.SUCCESS, branch="main", n=3), _run(ci_runs.SUCCESS, sha="d" * 40, n=2), _run(ci_runs.RUNNING)],
        [_run(ci_runs.FAILURE)],
    ]

    outcome = await _prove(github)

    assert outcome.failure is not None
    assert github["asked"] == 2


async def test_a_check_that_does_not_end_in_time_cannot_say(github, monkeypatch):
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_timeout_seconds", 120)
    github["answers"] = [[_run(ci_runs.RUNNING)]]

    outcome = await _prove(github)

    assert outcome == red_fix_check.Outcome(unknown="kontrola na vedľajšej vetve nedobehla do 2 min")
    assert github["pushes"][-1] == ("origin", "--delete", BRANCH)


async def test_a_check_given_up_is_cancelled_on_github_so_it_does_not_hold_a_runner(github, monkeypatch):
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_timeout_seconds", 120)
    github["answers"] = [[_run(ci_runs.RUNNING, n=7)]]

    await _prove(github)

    assert github["cancelled"] == [7]


async def test_only_the_run_still_going_is_cancelled_when_the_check_is_given_up(github, monkeypatch):
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_timeout_seconds", 120)
    red_ci = _run(ci_runs.FAILURE, workflow="CI", file="ci.yml", branch="main", sha="a" * 40, n=101)
    github["answers"] = [[_run(ci_runs.SUCCESS, workflow="CI", file="ci.yml", n=5), _run(ci_runs.RUNNING, n=7)]]

    outcome = await red_fix_check.prove(
        orchestrator.claude_agent.PROJECTS_ROOT / "shopping-assistant",
        REPO,
        SHA,
        [red_ci, RED_ON_MAIN],
        BRANCH,
        start=_start(github),
        sleep=github["sleep"],
    )

    assert outcome.unknown == "kontrola na vedľajšej vetve nedobehla do 2 min"
    assert github["cancelled"] == [7]


async def test_a_check_with_a_verdict_cancels_nothing(github):
    github["answers"] = [[_run(ci_runs.FAILURE, n=7)]]

    await _prove(github)

    assert github["cancelled"] == []


async def test_a_long_workflow_is_waited_for_as_long_as_its_own_limit_allows(github, monkeypatch):
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_timeout_seconds", 2700)
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_queue_seconds", 900)
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_poll_seconds", 30.0)
    github["minutes"] = 150
    github["answers"] = [[_run(ci_runs.RUNNING)]] * 200 + [[_run(ci_runs.SUCCESS)]]  # the verdict after 100 min

    outcome = await _prove(github)

    assert outcome == red_fix_check.Outcome(passed=True)
    assert github["cancelled"] == []


async def test_a_long_workflow_is_given_up_after_its_own_limit_and_the_wait_for_a_runner(github, monkeypatch):
    monkeypatch.setattr(red_fix_check.settings, "red_fix_check_queue_seconds", 900)
    github["minutes"] = 150
    github["answers"] = [[_run(ci_runs.RUNNING)]]

    outcome = await _prove(github)

    assert outcome == red_fix_check.Outcome(unknown="kontrola na vedľajšej vetve nedobehla do 165 min")


async def test_a_workflow_that_does_not_start_cancels_the_one_started_before_it(github):
    red_ci = _run(ci_runs.FAILURE, workflow="CI", file="ci.yml", branch="main", sha="a" * 40, n=101)
    github["answers"] = [[_run(ci_runs.RUNNING, workflow="CI", file="ci.yml", n=5)]]

    def start(root, workflow, branch):
        github["starts"].append((workflow, branch))
        return "Workflow does not have 'workflow_dispatch' trigger" if workflow == "release-smoke.yml" else None

    outcome = await red_fix_check.prove(
        orchestrator.claude_agent.PROJECTS_ROOT / "shopping-assistant",
        REPO,
        SHA,
        [red_ci, RED_ON_MAIN],
        BRANCH,
        start=start,
        sleep=github["sleep"],
    )

    assert outcome.unknown is not None and "Release acceptance" in outcome.unknown
    assert github["cancelled"] == [5]


def test_a_workflow_is_as_long_as_its_longest_chain_of_jobs():
    text = (
        "on: push\n"
        "jobs:\n"
        "  build: {runs-on: x, timeout-minutes: 10}\n"
        "  test: {runs-on: x, needs: build, timeout-minutes: 20}\n"
        "  lint: {runs-on: x, timeout-minutes: 5}\n"
    )

    assert red_fix_check.job_minutes(text) == 30


def test_a_job_naming_no_limit_has_githubs_limit():
    assert red_fix_check.job_minutes("jobs:\n  a: {runs-on: x}\n") == red_fix_check.GITHUB_DEFAULT_JOB_MINUTES
    assert red_fix_check.job_minutes("jobs:\n  a: {timeout-minutes: '${{ inputs.t }}'}\n") == 360


def test_a_text_that_is_no_workflow_has_no_limit():
    assert red_fix_check.job_minutes("jobs: [") is None
    assert red_fix_check.job_minutes("name: x\n") is None


def test_the_limit_is_read_from_the_workflow_in_the_commit(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "release-smoke.yml").write_text("jobs:\n  a: {timeout-minutes: 150}\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
    sha = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout

    assert red_fix_check._workflow_minutes(tmp_path, sha.strip(), "release-smoke.yml") == 150
    assert red_fix_check._workflow_minutes(tmp_path, sha.strip(), "missing.yml") is None


async def test_a_workflow_that_does_not_start_cannot_say(github):
    github["answers"] = [[]]

    outcome = await _prove(github, why="Workflow does not have 'workflow_dispatch' trigger")

    assert outcome == red_fix_check.Outcome(
        unknown="kontrola „Release acceptance“ sa na vedľajšej vetve nespustila: "
        "Workflow does not have 'workflow_dispatch' trigger"
    )
    assert github["pushes"][-1] == ("origin", "--delete", BRANCH)


async def test_a_commit_that_does_not_reach_github_cannot_say(github):
    github["push_rc"], github["push_err"] = 1, "could not read Username"
    github["answers"] = [[]]

    outcome = await _prove(github)

    assert outcome == red_fix_check.Outcome(unknown="commit sa na vedľajšiu vetvu nedostal: could not read Username")
    assert github["starts"] == []


def test_the_excerpt_keeps_the_telling_lines_without_timestamps_and_never_a_token():
    assert red_fix_check.excerpt(LOG) == (
        "ASSERTION FAILED (recipe): the cart of shop-a.test empty did not happen within 300 s\n"
        "##[error]Process completed with exit code 1."
    )


def test_a_log_with_no_telling_line_gives_its_last_lines():
    log = "".join(f"2026-12-28T10:00:00Z line {chr(97 + i // 26)}{chr(97 + i % 26)}\n" for i in range(60))

    assert red_fix_check.excerpt(log).splitlines() == [
        f"line {chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(20, 60)
    ]


def test_a_flood_of_lines_that_differ_only_in_numbers_does_not_push_out_the_real_cause():
    flood = "".join(
        f"2026-12-28T11:15:{i % 60:02d}Z frontend-1  | 2026/12/28 11:15:41 [emerg] {i}#{i}: io_setup() failed "
        "(11: Resource temporarily unavailable)\n"
        for i in range(100, 180)
    )
    log = (
        "2026-12-28T11:10:00Z ── phase daily\n"
        "2026-12-28T11:10:01Z worker-1 | GET /health 200 OK\n"
        "2026-12-28T11:15:30Z ASSERTION FAILED (daily): the allowed cart left the obstacle robots_cart\n"
        "2026-12-28T11:15:31Z ASSERTION FAILED: phase daily (see the sentence above)\n"
        "2026-12-28T11:15:32Z --- the test mode's logs (the run failed) ---\n"
        + flood
        + "2026-12-28T11:16:00Z ##[error]Process completed with exit code 1.\n"
    )

    assert red_fix_check.excerpt(log).splitlines() == [
        "ASSERTION FAILED (daily): the allowed cart left the obstacle robots_cart",
        "ASSERTION FAILED: phase daily (see the sentence above)",
        "--- the test mode's logs (the run failed) ---",
        "frontend-1  | 2026/12/28 11:15:41 [emerg] 100#100: io_setup() failed (11: Resource temporarily unavailable)"
        " (×80)",
        "##[error]Process completed with exit code 1.",
    ]


def test_decisive_lines_are_always_kept_even_when_many_other_telling_lines_follow():
    log = (
        "AssertionError: the first decisive line\n"
        "FAILED tests/test_x.py::test_y - the second decisive line\n"
        + "".join(f"compile Error: distinct problem {chr(97 + i // 26)}{chr(97 + i % 26)}\n" for i in range(60))
    )

    lines = red_fix_check.excerpt(log).splitlines()

    assert len(lines) == red_fix_check.EXCERPT_LINES
    assert lines[:2] == [
        "AssertionError: the first decisive line",
        "FAILED tests/test_x.py::test_y - the second decisive line",
    ]
    assert lines[2:] == [
        f"compile Error: distinct problem {chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(22, 60)
    ]


def test_a_log_with_no_telling_line_collapses_lines_that_differ_only_in_numbers():
    log = "".join(f"2026-12-28T10:00:00Z step {i} done in {i * 7} ms\n" for i in range(30)) + "the end\n"

    assert red_fix_check.excerpt(log).splitlines() == ["step 0 done in 0 ms (×30)", "the end"]


def test_two_failed_tests_differing_only_in_a_digit_keep_both_names():
    log = (
        "2026-12-28T10:00:00Z FAILED tests/test_cart.py::test_case_1 - assert 1 == 2\n"
        "2026-12-28T10:00:01Z FAILED tests/test_cart.py::test_case_2 - assert 1 == 2\n"
        "2026-12-28T10:00:02Z FAILED tests/test_cart.py::test_case_2 - assert 1 == 2\n"
    )

    assert red_fix_check.excerpt(log).splitlines() == [
        "FAILED tests/test_cart.py::test_case_1 - assert 1 == 2",
        "FAILED tests/test_cart.py::test_case_2 - assert 1 == 2 (×2)",
    ]


def test_a_long_repeated_line_keeps_its_count():
    long_line = "worker | [emerg] 69#69: io_setup() failed " + "x" * 400
    log = "".join(f"2026-12-28T10:00:00Z {long_line.replace('69', str(n))}\n" for n in range(60, 65))

    (only,) = red_fix_check.excerpt(log).splitlines()
    assert only.endswith(" (×5)")
    assert len(only) == red_fix_check.EXCERPT_LINE_CHARS + len(" (×5)")


# ── the task ──────────────────────────────────────────────────────────────────────────────────────────────────────


def _messages(db_session, version_id, key=None, kind=None):
    rows = db_session.query(PipelineMessage).filter(PipelineMessage.version_id == version_id).all()
    return [
        m.content
        for m in sorted(rows, key=lambda m: m.created_at)
        if (key is None or (m.payload or {}).get("red_fix_check") == key) and (kind is None or m.kind == kind)
    ]


def _task_status(db_session, title="Úloha 35.2.2"):
    return db_session.query(Task).filter(Task.title == title).one().status


@pytest.fixture
def proofs(monkeypatch):
    seen: dict = {"calls": [], "answers": []}

    async def _prove(root, repo, sha, reds, branch, *, start, sleep=None):
        seen["calls"].append({"repo": repo, "sha": sha, "reds": reds, "branch": branch, "start": start})
        return seen["answers"].pop(0)

    monkeypatch.setattr(red_fix_check, "prove", _prove)
    return seen


async def test_a_fix_still_red_on_github_goes_back_to_the_staviteľ_in_the_same_task(db_session, monkeypatch, proofs):
    version_id = _build(db_session)
    seen = _stub(monkeypatch, [RED_ON_MAIN])
    proofs["answers"] = [
        red_fix_check.Outcome(failure="kontrola „Release acceptance“ stále padá"),
        red_fix_check.Outcome(passed=True),
    ]

    await orchestrator.run_dispatch(db_session, version_id)

    assert len(seen["prompts"]) == 2, "the second attempt of the same task"
    assert seen["prompts"][0].startswith(FIX_FIRST)
    assert "kontrola „Release acceptance“ stále padá" in seen["prompts"][1]
    assert _messages(db_session, version_id, kind="return") == [
        "Self-check 1/5 (úloha #2): kontrola „Release acceptance“ stále padá"
    ]
    assert _messages(db_session, version_id, key="passed") == [
        "Oprava úlohy #35.2.2 prešla na GitHube kontrolou „Release acceptance“."
    ]
    assert (
        _messages(db_session, version_id, key="started")
        == [
            "Opravu úlohy #35.2.2 overuje NEX Studio Visual na GitHube kontrolou „Release acceptance“ skôr, než ju "
            "uzná — výsledok dostane Staviteľ hneď v tej istej úlohe."
        ]
        * 2
    )
    assert _task_status(db_session) == "done"


async def test_the_check_runs_the_red_workflows_on_the_staviteľs_commit_of_the_project(db_session, monkeypatch, proofs):
    version_id = _build(db_session)
    _stub(monkeypatch, [RED_ON_MAIN])
    proofs["answers"] = [red_fix_check.Outcome(passed=True)]

    await orchestrator.run_dispatch(db_session, version_id)

    (call,) = proofs["calls"]
    assert call["repo"] == "rauschiccsk/nex-demo"
    assert call["sha"] == "b" * 40
    assert call["reds"] == [RED_ON_MAIN]
    assert call["branch"] == f"fix-check/v1.5.0-task-35.2.2-{'b' * 12}"
    assert call["start"] is orchestrator._start_ci


async def test_a_check_that_cannot_say_lets_the_task_end_and_tells_the_manazer(db_session, monkeypatch, proofs):
    version_id = _build(db_session)
    seen = _stub(monkeypatch, [RED_ON_MAIN])
    proofs["answers"] = [red_fix_check.Outcome(unknown="kontrola na vedľajšej vetve nedobehla do 45 min")]

    await orchestrator.run_dispatch(db_session, version_id)

    assert len(seen["prompts"]) == 1
    assert _messages(db_session, version_id, key="unknown") == [
        "Opravu úlohy #35.2.2 sa nepodarilo overiť na GitHube ešte v úlohe (kontrola na vedľajšej vetve nedobehla do "
        "45 min) — o nej rozhodne beh na hlavnej vetve."
    ]
    assert _task_status(db_session) == "done"


async def test_a_task_on_a_green_main_branch_is_not_checked(db_session, monkeypatch, proofs):
    version_id = _build(db_session)
    _stub(monkeypatch, [_run(ci_runs.SUCCESS, branch="main", n=100, subject="x (TASK #35.2.1)")])

    await orchestrator.run_dispatch(db_session, version_id)

    assert proofs["calls"] == []
    assert _task_status(db_session) == "done"


def test_a_run_knows_the_file_its_workflow_is_started_by():
    run = ci_runs.run_from_github(
        {"id": 7, "name": "Release acceptance", "path": ".github/workflows/release-smoke.yml", "head_branch": "main"}
    )

    assert (run.workflow, run.workflow_file) == ("Release acceptance", "release-smoke.yml")
