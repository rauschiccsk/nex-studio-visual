"""DEV-627 — the checks of red proofs start one at a time, when nothing else runs or waits on the project's GitHub.

03.12.2026, NEX Inbox 2.0.0: the cockpit started a proof's checks right after its task, on the runners of the main
branch; the checks of two proofs took them 17:40–18:50 UTC while the CI of the build's last commit waited, and the
Manažér saw „Čaká na kontroly na GitHube“ for an hour. Director: „Súhlasím“.

Real git repositories (a bare one plays GitHub); what GitHub runs is told by a stand-in of ``ci_runs.busy``.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.db.models.proof_dispatch import ProofDispatch
from backend.services import ci_runs, orchestrator, proof_dispatch
from tests.test_a_red_proof_reaches_github_through_the_cockpit import _commit, _git, _proof, project  # noqa: F401


@pytest.fixture
def github(monkeypatch) -> dict:
    """What the project's GitHub runs now: ``True`` busy, ``False`` idle, ``None`` cannot say."""
    now = {"busy": True}

    async def _busy(repo, *, timeout):
        return now["busy"]

    monkeypatch.setattr(ci_runs, "busy", _busy)
    return now


def _waiting(db) -> list[tuple[str, str]]:
    rows = db.execute(select(ProofDispatch).where(ProofDispatch.dispatched_at.is_(None))).scalars()
    return sorted((r.branch, r.sha) for r in rows)


async def test_the_proof_goes_to_github_at_once_and_its_check_waits(project, github, db_session):  # noqa: F811
    work, origin, started = project
    sha = _proof(work, "proof/red-72.1.2")

    assert await orchestrator._push_after_task(work, db_session) is None

    assert _git(origin, "rev-parse", "refs/heads/proof/red-72.1.2") == sha
    assert started == []
    assert _waiting(db_session) == [("proof/red-72.1.2", sha)]


@pytest.mark.parametrize("busy", [True, None], ids=["runs or waits", "cannot say"])
async def test_nothing_starts_while_the_projects_github_is_not_idle(project, github, db_session, busy):  # noqa: F811
    work, _origin, started = project
    _proof(work, "proof/red-72.1.2")
    await orchestrator._push_after_task(work, db_session)
    github["busy"] = busy

    await proof_dispatch.follow_once(db_session)

    assert started == []


async def test_once_idle_the_oldest_starts_alone_and_the_next_one_waits_for_it(project, github, db_session):  # noqa: F811
    work, _origin, started = project
    first = _proof(work, "proof/red-72.1.2")
    await orchestrator._push_after_task(work, db_session)
    second = _proof(work, "proof/red-72.2.1")
    await orchestrator._push_after_task(work, db_session)
    github["busy"] = False

    await proof_dispatch.follow_once(db_session)

    assert started == [("ci.yml", "proof/red-72.1.2")]
    assert _waiting(db_session) == [("proof/red-72.2.1", second)]
    github["busy"] = True  # the first proof's check runs now
    await proof_dispatch.follow_once(db_session)
    assert started == [("ci.yml", "proof/red-72.1.2")]
    github["busy"] = False
    await proof_dispatch.follow_once(db_session)
    await proof_dispatch.follow_once(db_session)
    assert started == [("ci.yml", "proof/red-72.1.2"), ("ci.yml", "proof/red-72.2.1")], "each proof starts once"
    assert first != second


async def test_a_newer_commit_of_the_branch_replaces_its_proof_that_has_not_started(project, github, db_session):  # noqa: F811
    work, _origin, started = project
    _proof(work, "proof/red-72.1.2")
    await orchestrator._push_after_task(work, db_session)
    _git(work, "checkout", "-q", "proof/red-72.1.2")
    newer = _commit(work, "second.txt", f"{ci_runs.PROOF_MARK} the second variant (do not merge)")
    _git(work, "checkout", "-q", "main")
    await orchestrator._push_after_task(work, db_session)

    assert _waiting(db_session) == [("proof/red-72.1.2", newer)]
    github["busy"] = False
    await proof_dispatch.follow_once(db_session)
    await proof_dispatch.follow_once(db_session)
    assert started == [("ci.yml", "proof/red-72.1.2")]


async def test_a_start_github_refuses_is_tried_again_a_few_times_then_left(project, github, db_session, monkeypatch):  # noqa: F811
    work, _origin, started = project
    _proof(work, "proof/red-72.1.2")
    await orchestrator._push_after_task(work, db_session)
    tries: list = []
    monkeypatch.setattr(orchestrator, "_start_ci", lambda root, workflow, branch: tries.append(branch) or "HTTP 422")
    github["busy"] = False

    warnings = await proof_dispatch.follow_once(db_session)
    for _ in range(proof_dispatch.MAX_ATTEMPTS + 2):
        await proof_dispatch.follow_once(db_session)

    assert len(tries) == proof_dispatch.MAX_ATTEMPTS
    assert warnings and warnings[0].endswith("kontrola ci.yml dôkazu na vetve proof/red-72.1.2 sa nespustila: HTTP 422")
    row = db_session.execute(select(ProofDispatch)).scalar_one()
    assert (row.dispatched_at, row.attempts, row.problem) == (None, proof_dispatch.MAX_ATTEMPTS, "HTTP 422")


def test_the_ci_watch_starts_the_proofs_that_wait(monkeypatch):
    """The CI watch loop of the app's life cycle runs the start of the proofs' checks."""
    import time

    from fastapi.testclient import TestClient

    from backend.config.settings import settings
    from backend.main import app
    from backend.services import ci_watch, pipeline_runner

    passes: list = []

    async def _nothing(db):
        return []

    async def _pass(db):
        passes.append(db)
        return []

    monkeypatch.setattr(ci_watch, "watch_once", _nothing)
    monkeypatch.setattr(pipeline_runner, "settle_ci_waits", _nothing)
    monkeypatch.setattr(pipeline_runner, "settle_project_waits", _nothing)
    monkeypatch.setattr(proof_dispatch, "follow_once", _pass)
    monkeypatch.setattr(settings, "ci_watch_enabled", True)
    with TestClient(app):
        deadline = time.monotonic() + 5
        while not passes and time.monotonic() < deadline:
            time.sleep(0.05)

    assert passes, "the CI watch does not start the proofs' checks"


# ── what GitHub answers ─────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def actions(monkeypatch) -> dict:
    """GitHub's list of runs as it answers; ``status`` other than 200 refuses."""
    import httpx

    from backend.config.settings import settings

    monkeypatch.setattr(settings, "github_token", "test-token")
    now = {"status": 200, "runs": [], "asked": []}
    real = httpx.AsyncClient

    def _answer(request):
        now["asked"].append(str(request.url))
        if now["status"] != 200:
            return httpx.Response(now["status"], json={"message": "no"})
        return httpx.Response(200, json={"workflow_runs": now["runs"]})

    monkeypatch.setattr(ci_runs.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(_answer), **kw))
    return now


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting", "requested", "pending"])
async def test_a_run_that_has_not_completed_makes_github_busy(actions, status):
    actions["runs"] = [{"status": "completed"}, {"status": status}]

    assert await ci_runs.busy("rauschiccsk/nex-inbox", timeout=5) is True
    assert actions["asked"] and "/repos/rauschiccsk/nex-inbox/actions/runs" in actions["asked"][0]


async def test_only_completed_runs_leave_github_idle(actions):
    actions["runs"] = [{"status": "completed"}, {"status": "completed"}]

    assert await ci_runs.busy("rauschiccsk/nex-inbox", timeout=5) is False


async def test_a_github_that_cannot_say_is_never_idle(actions, monkeypatch):
    from backend.config.settings import settings

    actions["status"] = 403
    assert await ci_runs.busy("rauschiccsk/nex-inbox", timeout=5) is None
    assert await ci_runs.busy(None, timeout=5) is None
    monkeypatch.setattr(settings, "github_token", "")
    actions["status"] = 200
    assert await ci_runs.busy("rauschiccsk/nex-inbox", timeout=5) is None
