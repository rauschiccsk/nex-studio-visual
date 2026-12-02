"""DEV-617 — a turn that outlived an update of NEX Studio Visual is recorded with its time, its price and its task.

02.12.2026 NEX Inbox 2.0.0: four turns of the Staviteľ outlived an update (DEV-577) — tasks #65.2.2, #66.2.1, #67.1.1
and #67.2.1, about two hours of work. The cockpit only waited for each to end and wrote neither its time nor its price:
the plan measured 6.2 h of work for 8.3 h, said „zostáva asi 9 h 10 min“ where the real pace left about 12 h, and
Náklady missed the turns. Director: „Súhlasím“.

The turn's time runs from its container's start to its end; its price is the difference of the session totals before
and after it in the session record — the same reading as for any turn (ICCINT-168), the total before it taken from
the record, since the backend that began the turn and held that total is gone.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from backend.db.models.orchestrator import OrchestratorSession
from backend.db.models.pipeline import PipelineState
from backend.services import build_sandbox, claude_agent, orchestrator, pipeline_metrics, turn_survival, usage_ledger
from backend.services.usage_ledger import EMPTY_STATE
from tests.test_a_turn_outlives_an_update import _working, dispatched, git_quiet, same_session  # noqa: F401
from tests.test_orchestrator_v2_dispatch_lifecycle import _msgs
from tests.test_slovak_without_diacritics_is_caught_in_the_task import _build, _git, _task
from tests.test_usage_ledger import T0, _msg, _state, _write

STARTED = T0 + timedelta(hours=2)
ENDED = STARTED + timedelta(minutes=29, seconds=30)
BEFORE = {"claude_opus_5_5": (100, 500, 10_000, 1_000, 1.0)}
AFTER = {"claude_opus_5_5": (160, 3_817, 90_000, 4_000, 3.5)}


def _record(path) -> None:
    """A session record: an earlier turn and its total, then the turn that outlived the update and its total."""
    _write(path, _msg("earlier", STARTED - timedelta(minutes=40)), _state(**BEFORE))
    _write(path, _msg("survived-1", STARTED + timedelta(minutes=1)), _msg("survived-2", ENDED - timedelta(minutes=1)))
    _write(path, _state(**AFTER), {"type": "last-prompt"})


def test_the_session_total_before_a_turn_is_read_from_the_record(tmp_path):
    path = tmp_path / "s.jsonl"
    _record(path)

    assert usage_ledger.cost_state_before(path, STARTED).models == {
        "claude-opus-5-5": (100, 500, 10_000, 1_000, 0, 1.0)
    }
    assert usage_ledger.cost_state_before(path, STARTED - timedelta(hours=1)) == EMPTY_STATE
    assert usage_ledger.cost_state_before(tmp_path / "none.jsonl", STARTED) == EMPTY_STATE


async def test_the_start_of_a_turn_is_read_from_its_container(monkeypatch):
    asked: list[tuple[str, ...]] = []

    async def _docker(*args: str) -> tuple[int, str]:
        asked.append(args)
        return 0, "2026-10-06T10:00:00.123456789Z\n"

    monkeypatch.setattr(turn_survival, "_docker", _docker)
    turn = turn_survival.LiveTurn(container="nex-build-x", slug="x", token="t", version_id=uuid.uuid4())

    assert await turn_survival.started_at(turn) == STARTED + timedelta(microseconds=123456)
    assert asked == [("inspect", "--format", "{{.State.StartedAt}}", "nex-build-x")]

    async def _gone(*args: str) -> tuple[int, str]:
        return 1, ""

    monkeypatch.setattr(turn_survival, "_docker", _gone)
    assert await turn_survival.started_at(turn) is None


async def test_the_turn_is_recorded_on_its_task_with_its_time_and_price(db_session, monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    monkeypatch.setattr(build_sandbox, "_host_session_dir", lambda container_project_dir: str(sessions))
    version, work = _build(db_session, projects)
    session_id = uuid.uuid4()
    project_slug = work.name
    db_session.add(OrchestratorSession(project_slug=project_slug, role="ai_agent", claude_session_id=session_id))
    task = _task(db_session, version)
    task.status, task.baseline_sha = "in_progress", _git(work, "rev-parse", "HEAD")
    db_session.flush()
    _record(sessions / f"{session_id}.jsonl")

    orchestrator.settle_after_surviving_turn(db_session, version.id, ran=(STARTED, ENDED))

    spent = pipeline_metrics.aggregate_usage_by_task(db_session, version.id)[str(task.id)]
    assert spent.duration_seconds == pytest.approx((ENDED - STARTED).total_seconds())
    assert (spent.input_tokens, spent.output_tokens) == (60, 3_317)
    settled = _msgs(db_session, version.id)[-1]
    assert settled.content.startswith("Staviteľ dokončil ťah, ktorý bežal počas aktualizácie NEX Studio Visual")
    assert settled.payload["task_id"] == str(task.id)
    state = db_session.query(PipelineState).filter_by(version_id=version.id).one()
    assert state.status == "awaiting_manazer"


async def test_a_turn_whose_start_is_unknown_is_settled_as_before(db_session, monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    version, _work = _build(db_session, projects)

    orchestrator.settle_after_surviving_turn(db_session, version.id)

    settled = _msgs(db_session, version.id)[-1]
    assert "timing" not in settled.payload and "usage" not in settled.payload


@pytest.mark.usefixtures("git_quiet", "same_session", "dispatched")
async def test_the_turn_that_ends_hands_its_start_and_end_to_the_settling(db_session, monkeypatch):
    version = _working(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})
    monkeypatch.setattr(turn_survival, "_wait", AsyncMock())
    monkeypatch.setattr(turn_survival, "_follow", AsyncMock())
    monkeypatch.setattr(turn_survival, "release", AsyncMock())
    monkeypatch.setattr(turn_survival, "started_at", AsyncMock(return_value=STARTED))
    settled: list = []
    settle = orchestrator.settle_after_surviving_turn

    def _settle(db, version_id, *, ran=None):
        settled.append(ran)
        return settle(db, version_id, ran=ran)

    monkeypatch.setattr(orchestrator, "settle_after_surviving_turn", _settle)
    turn = turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", version.id)

    await asyncio.gather(*turn_survival.start([turn], []))

    assert len(settled) == 1 and settled[0][0] == STARTED and settled[0][1] > STARTED
