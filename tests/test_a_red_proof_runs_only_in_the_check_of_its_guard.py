"""DEV-626 — a red proof runs only in the check its guard turns red in, and the tab judges it by that check alone.

03.12.2026: the cockpit started every hand-startable check on a proof branch (DEV-173). NEX Inbox #65.1.2, #65.2.1 and
#65.2.2 (02.12.2026): the guard is in CI and CI went red as planned, but the release gate ran too, passed, and the tab
said „Dôkaz prešiel — mal byť červený“ — a false alarm; 23 such in 30 days on NEX Inbox. Orthodox Typikon #12.1.1: a
proof for the release gate ran only CI, which passed — the proof never ran where its guard is. Director: „Súhlasím“.

The proof names its check by a line „Proof-Workflow: <file>“ in its commit; without it the project's CI (ci.yml).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import ci_runs, orchestrator
from tests.test_a_red_proof_reaches_github_through_the_cockpit import _git, _proof, _publish, project  # noqa: F401
from tests.test_the_repository_tab_shows_the_ci_runs import _run

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "ai-agent-charter.md"
GATE_PROOF = (
    "proof(red): the release smoke test without SP-20 lets the forbidden write through (TASK #12.1.1)\n\n"
    "Proof-Workflow: release-smoke.yml\n"
)
CI_PROOF = "proof(red): the month without `processed` fails test_processed_counts_as_done (TASK #65.2.2)\n\nbody"
RELEASE = ".github/workflows/release-smoke.yml"
CI = ".github/workflows/ci.yml"
DISPATCHABLE = "on:\n  workflow_dispatch:\njobs: {}\n"


def _judged(message: str, path: str | None, conclusion: str) -> tuple[str, str]:
    extra = {"path": path} if path is not None else {}
    run = ci_runs.run_from_github(_run(7, conclusion=conclusion, branch="proof/red-1", message=message, **extra))
    return run.state, run.state_label


@pytest.mark.parametrize(
    ("message", "path", "conclusion", "judged"),
    [
        (GATE_PROOF, RELEASE, "failure", ("proof", "Dôkaz — červené podľa plánu")),
        (GATE_PROOF, RELEASE, "success", ("proof_passed", "Dôkaz prešiel — mal byť červený")),
        (GATE_PROOF, CI, "success", ("proof_elsewhere", "Dôkaz — stráž je v inej kontrole")),
        (CI_PROOF, CI, "failure", ("proof", "Dôkaz — červené podľa plánu")),
        # the false alarm of 02.12.2026: no line, the release gate passed beside the red CI
        (CI_PROOF, RELEASE, "success", ("proof_elsewhere", "Dôkaz — stráž je v inej kontrole")),
        (CI_PROOF, None, "success", ("proof_passed", "Dôkaz prešiel — mal byť červený")),
    ],
)
def test_the_tab_judges_a_proof_by_the_check_of_its_guard(message, path, conclusion, judged):
    assert _judged(message, path, conclusion) == judged


@pytest.mark.parametrize(
    ("message", "named"),
    [
        (GATE_PROOF, "release-smoke.yml"),
        ("proof(red): x\n\nproof-workflow:   .github/workflows/release-smoke.yml  \n", "release-smoke.yml"),
        (CI_PROOF, "ci.yml"),
        ("proof(red): a sentence that ends with Proof-Workflow: release-smoke.yml", "ci.yml"),
        ("proof(red): x\n\nThe check is named by Proof-Workflow: release-smoke.yml", "ci.yml"),
    ],
)
def test_the_proof_names_its_check_by_its_own_line(message, named):
    assert ci_runs.proof_workflow(message) == named


def _gate(work: Path) -> None:
    (work / ".github" / "workflows" / "release-smoke.yml").write_text(DISPATCHABLE, encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "ci: the release gate")


async def test_a_proof_starts_only_the_check_it_names(project, db_session):  # noqa: F811
    work, _origin, started = project
    _gate(work)
    _proof(work, "proof/red-12.1.1", subject=GATE_PROOF)

    assert await _publish(work, db_session) is None

    assert started == [("release-smoke.yml", "proof/red-12.1.1")]


async def test_a_proof_without_the_line_starts_the_ci_alone(project, db_session):  # noqa: F811
    work, _origin, started = project
    _gate(work)
    _proof(work, "proof/red-65.2.2", subject=CI_PROOF)

    assert await _publish(work, db_session) is None

    assert started == [("ci.yml", "proof/red-65.2.2")]


async def test_a_check_the_project_cannot_start_by_hand_is_said_and_nothing_starts(project, db_session):  # noqa: F811
    work, origin, started = project
    sha = _proof(work, "proof/red-web", subject="proof(red): the web without its check\n\nProof-Workflow: web.yml\n")

    why = await _publish(work, db_session)

    assert why == (
        "červený dôkaz na vetve proof/red-web menuje kontrolu web.yml, ktorú projekt nemá alebo sa nedá spustiť "
        "ručne — jeho kontrola sa nespustila"
    )
    assert started == []
    assert _git(origin, "rev-parse", "refs/heads/proof/red-web") == sha, "the proof itself still reached GitHub"


def test_the_agent_is_told_the_line_in_the_brief_and_in_the_charter():
    assert f"{ci_runs.PROOF_WORKFLOW_KEY}:" in orchestrator.PUSH_RULE
    assert f"{ci_runs.PROOF_WORKFLOW_KEY}:" in CHARTER.read_text(encoding="utf-8")
