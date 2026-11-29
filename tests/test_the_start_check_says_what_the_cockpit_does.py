"""DEV-551 — while the cockpit itself checks the app in Verifikácia, the live activity says what it does; it never says
an agent is starting before one runs.

29.11.2026 Orthodox Hermenia 2.0.0: „Znova overiť bez opravy“ at 19:42 — the cockpit built the app's images for about
11 minutes, started it, ran the release test, and the Auditor had not started yet; all that time the screen said
„Agent štartuje…“. The Director: „už niekoľko minút vypisuje len to že agent sa štartuje, prekontroluj či všetko je
v poriadku.“
"""

from __future__ import annotations

import contextlib
import inspect
import uuid

from backend.services import orchestrator, pipeline_runner
from tests.test_orchestrator_v2_verifikacia import (
    _ban_deploy_calls,
    _make_version,
    _seed_verifikacia,
    _stub_auditor,
    _verdict_pass,
)

EVERY_STEP = [
    orchestrator.SMOKE_STEP_BUILD,
    orchestrator.SMOKE_STEP_BOOT,
    orchestrator.SMOKE_STEP_UPDATES,
    orchestrator.SMOKE_STEP_ACCEPTANCE,
    orchestrator.SMOKE_STEP_REHEARSAL,
]


def _stand_ins(monkeypatch, *, boot_ok=True, compose=True):
    """The start check's own legs without Docker — each says when it ran."""
    ran: list[str] = []

    def target(slug):
        return ("compose.yml", {}, None) if compose else (None, {}, (True, "no docker-compose.yml — SKIP"))

    @contextlib.asynccontextmanager
    async def stack(slug, compose_path, roles):
        ran.append("stack up")
        yield object()

    async def boot(stack_):
        ran.append("boot")
        return (True, "booted") if boot_ok else (False, "up exit 1")

    async def updates(stack_, root, version):
        ran.append("updates")
        return True, ""

    async def acceptance(stack_, slug, coverage, declared, note):
        ran.append("acceptance")
        return True, "release acceptance PASS — 5 assertions", False

    async def rehearse(slug, version):
        ran.append("rehearsal")
        return True, "inštalácia sa postavila"

    monkeypatch.setattr(orchestrator, "_smoke_compose_target", target)
    monkeypatch.setattr(orchestrator, "_boot_smoke_stack", stack)
    monkeypatch.setattr(orchestrator, "_boot_leg", boot)
    monkeypatch.setattr(orchestrator, "_run_aktualizacie_gate", updates)
    monkeypatch.setattr(orchestrator, "_run_release_acceptance", acceptance)
    monkeypatch.setattr(orchestrator.deploy_rehearsal, "rehearse", rehearse)
    return ran


async def test_each_step_of_the_start_check_is_told_before_it_runs(monkeypatch):
    ran = _stand_ins(monkeypatch)
    told: list[str] = []

    async def step(line):
        told.append(line)
        ran.append(f"told: {line}")

    await orchestrator._run_release_smoke("ukazka", "1.0.0", (0, 0), on_step=step)

    assert told == EVERY_STEP
    assert ran.index(f"told: {orchestrator.SMOKE_STEP_BUILD}") < ran.index("stack up")
    assert ran.index(f"told: {orchestrator.SMOKE_STEP_ACCEPTANCE}") < ran.index("acceptance")
    assert ran.index(f"told: {orchestrator.SMOKE_STEP_REHEARSAL}") < ran.index("rehearsal")


async def test_a_failed_start_tells_only_the_steps_that_ran(monkeypatch):
    _stand_ins(monkeypatch, boot_ok=False)
    told: list[str] = []

    async def step(line):
        told.append(line)

    await orchestrator._run_release_smoke("ukazka", "1.0.0", (0, 0), on_step=step)

    assert told == [orchestrator.SMOKE_STEP_BUILD, orchestrator.SMOKE_STEP_BOOT]


async def test_without_a_compose_file_nothing_is_built_and_nothing_is_told(monkeypatch):
    _stand_ins(monkeypatch, compose=False)
    told: list[str] = []

    async def step(line):
        told.append(line)

    await orchestrator._run_release_smoke("ukazka", "1.0.0", (0, 0), on_step=step)

    assert told == []


async def test_verifikacia_tells_the_screen_the_steps_and_then_that_the_auditor_starts(db_session, monkeypatch):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _ban_deploy_calls(monkeypatch)
    order: list[str] = []
    captured = _stub_auditor(monkeypatch, _verdict_pass())
    auditor = orchestrator.invoke_agent_with_parse_retry

    async def audit(*a, **k):
        order.append("auditor runs")
        return await auditor(*a, **k)

    async def smoke(slug, version_label, coverage_req=(0, 0), *_a, on_step=orchestrator._no_step, **_k):
        await on_step(orchestrator.SMOKE_STEP_BUILD)
        return (True, "app booted + responds"), (True, "release acceptance PASS — 12 assertions", False)

    async def on_event(evt):
        if evt.get("type") == orchestrator.COCKPIT_STEP:
            order.append(evt["line"])

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", audit)
    monkeypatch.setattr(orchestrator, "_run_release_smoke", smoke)

    await orchestrator.run_dispatch(db_session, version.id, on_event)

    assert order == [orchestrator.SMOKE_STEP_BUILD, orchestrator.SMOKE_STEP_AUDITOR, "auditor runs"]
    assert captured["role"] == orchestrator.AUDITOR_ROLE


def test_the_check_of_a_conversation_build_tells_its_steps_too():
    source = inspect.getsource(orchestrator._run_conversation_kontrola_round)

    assert "on_step=cockpit_steps(on_event)" in source


async def test_the_live_activity_takes_a_step_as_the_cockpits(monkeypatch):
    sent: list[dict] = []

    async def broadcast(version_id, frame):
        sent.append(frame)

    monkeypatch.setattr(pipeline_runner.registry, "broadcast", broadcast)
    callback = pipeline_runner._activity_callback(uuid.uuid4(), "verifikacia", orchestrator.AUDITOR_ROLE)

    await callback({"type": orchestrator.COCKPIT_STEP, "line": orchestrator.SMOKE_STEP_BUILD})

    assert sent == [
        {
            "type": "agent_activity",
            "stage": "verifikacia",
            "actor": orchestrator.AUDITOR_ROLE,
            "kind": "cockpit",
            "line": orchestrator.SMOKE_STEP_BUILD,
        }
    ]


async def test_without_a_screen_a_step_goes_nowhere():
    await orchestrator.cockpit_steps(None)("nič")  # no screen, no error
