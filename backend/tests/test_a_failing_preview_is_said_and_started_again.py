"""DEV-567 — a live preview that answers its app with an error is „failing“, with Vite's sentence: not „still being
prepared“; the end of the Staviteľ's turn starts it again, and the vizuál is not approved over it.

30.11.2026 NEX DualBook 0.2.0: the preview started at 15:13:52, the Staviteľ reinstalled the libraries under it at
15:14–15:15 and the running Vite lost ``@babel/core``; ``/src/main.tsx`` answered 500 „Cannot find package
'/app/node_modules/@babel/core/index.js' …“ for an hour while the strip said „Náhľad sa pripravuje dlhšie než
zvyčajne“. Director: „Tvorba náhladu je pravdepodobne zaseknutý.“
"""

from __future__ import annotations

import subprocess

import pytest

from backend.services import orchestrator, vizual_sandbox
from backend.services.orchestrator import OrchestratorError
from tests.test_orchestrator_v2_vizual import _make_version, _seed_state

VITE = "Cannot find package '/app/node_modules/@babel/core/index.js' imported from /app/node_modules/@vitejs/x.js"


def _probe(monkeypatch, *, exit_code: int, said: str = "") -> None:
    """``docker inspect`` says the preview runs; the readiness probe (``docker exec``) ends with ``exit_code``."""

    def _run(argv, **_):
        if argv[1] == "inspect":
            return subprocess.CompletedProcess(argv, 0, "true\n", "")
        if argv[1] == "exec":
            return subprocess.CompletedProcess(argv, exit_code, said, "")
        raise AssertionError(f"unexpected docker call {argv}")

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)


# ── the sandbox tells a failing preview from one that prepares ──────────────────────────────


def test_a_preview_whose_app_answers_with_an_error_is_failing_with_vite_s_sentence(monkeypatch) -> None:
    _probe(monkeypatch, exit_code=vizual_sandbox.PROBE_FAILING_EXIT, said=VITE)

    assert vizual_sandbox.preview_state("nex-dualbook") == {"state": "failing", "url": None, "reason": VITE}


def test_the_sentence_comes_without_colours_and_cut_to_a_readable_length(monkeypatch) -> None:
    _probe(monkeypatch, exit_code=vizual_sandbox.PROBE_FAILING_EXIT, said="\x1b[31m" + "x" * 900 + "\x1b[39m")

    reason = vizual_sandbox.preview_state("nex-dualbook")["reason"]

    assert reason == "x" * 300


def test_a_failing_preview_that_says_nothing_is_still_failing(monkeypatch) -> None:
    _probe(monkeypatch, exit_code=vizual_sandbox.PROBE_FAILING_EXIT, said="")

    assert vizual_sandbox.preview_state("nex-dualbook") == {"state": "failing", "url": None, "reason": "HTTP 500"}


def test_one_that_does_not_answer_yet_is_still_preparing(monkeypatch) -> None:
    _probe(monkeypatch, exit_code=1)

    assert vizual_sandbox.preview_state("nex-dualbook") == {"state": "starting", "url": None, "reason": None}


def test_the_probe_asks_for_the_entry_module_and_ends_failing_only_on_its_500() -> None:
    """The probe runs in the preview's Node — what it does is read from its text: the entry module's 500 with Vite's
    error object ends it with the failing exit, anything else not ready yet."""
    probe = vizual_sandbox._READY_PROBE

    assert "if(r.status!==500)process.exit(1)" in probe
    assert f"process.exit({vizual_sandbox.PROBE_FAILING_EXIT})" in probe
    assert "const error = " in probe and "JSON.parse(e[1]).message" in probe


# ── the cockpit says it and starts it again ───────────────────────────────────────────


def _failing(monkeypatch, spins: list[str]) -> None:
    states = iter(["failing"])

    def _state(slug, *, private=False):
        state = next(states, "running")
        return {
            "state": state,
            "url": f"https://vizual-{slug}.isnex.eu" if state == "running" else None,
            "reason": VITE if state == "failing" else None,
        }

    def _spin(slug, frontend_path=None, *, private=False, fresh=False):
        spins.append(slug)
        return f"https://vizual-{slug}.isnex.eu"

    monkeypatch.setattr(vizual_sandbox, "preview_state", _state)
    monkeypatch.setattr(vizual_sandbox, "preview_is_current", lambda slug: True)
    monkeypatch.setattr(vizual_sandbox, "spin_up", _spin)


@pytest.mark.asyncio
async def test_in_the_vizual_step_a_failing_preview_is_said_with_its_reason(db_session, monkeypatch) -> None:
    version, _ = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    spins: list[str] = []
    _failing(monkeypatch, spins)

    seen = await orchestrator.vizual_preview(db_session, version.id)

    assert seen == {"needed": True, "state": "failing", "url": None, "reason": VITE}
    assert spins == [], "only the end of the turn starts it on its own"


@pytest.mark.asyncio
async def test_the_end_of_the_stavitels_turn_starts_a_failing_preview_again(db_session, monkeypatch) -> None:
    version, project = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    spins: list[str] = []
    _failing(monkeypatch, spins)

    seen = await orchestrator.vizual_preview(db_session, version.id, turn_over=True)

    assert spins == [project.slug]
    assert seen["state"] == "running"


@pytest.mark.asyncio
async def test_the_vizual_is_not_approved_over_a_failing_preview(db_session, monkeypatch) -> None:
    version, _ = _make_version(db_session)
    state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    state.status = "awaiting_manazer"
    db_session.flush()
    _failing(monkeypatch, [])

    with pytest.raises(OrchestratorError) as caught:
        await orchestrator.apply_action(db_session, version_id=version.id, action="schvalit")

    assert str(caught.value) == orchestrator.VIZUAL_PREVIEW_FAILING
    assert state.current_stage == "vizual" and state.pending_vizual_signoff is not True
