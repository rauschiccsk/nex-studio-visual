"""DEV-990 — the Auditor knows how long his turn may run, and a turn the ceiling cuts off still ends with a verdict.

29.12.2026 the Auditor of Shopping Assistant 0.1.0 started a release check of ~108 min in a Verifikácia turn the ceiling
ends after 120 min (silence limit 1200 s × 6). At 08:20 the cockpit killed the turn and threw away all he had found:
no verdict, the build blocked with a button that would run the same two hours again.
"""

from __future__ import annotations

from backend.config.settings import settings
from backend.services import claude_agent, orchestrator
from backend.services.pipeline_status import ParseFailure
from tests import test_orchestrator_v2_verifikacia as V

TIMED_OUT = ParseFailure(reason="claude invocation failed: timed out", envelope_loss_kind="timeout")
CRASHED = ParseFailure(reason="claude invocation failed: exit 1", envelope_loss_kind="crash")


def _auditor_answers(monkeypatch, *answers):
    """The Auditor's turns answer *answers* in order; each call is recorded."""
    calls = []

    async def _turn(db, *, version_id, role, stage, prompt, **kw):
        calls.append({"role": role, "stage": stage, "prompt": prompt, **kw})
        return answers[len(calls) - 1]

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _turn)
    return calls


async def _verify(db_session, monkeypatch, *answers, flow_type="new_version"):
    version, _project = V._make_version(db_session)
    V._seed_verifikacia(db_session, version.id, flow_type=flow_type)
    calls = _auditor_answers(monkeypatch, *answers)
    V._stub_smoke(monkeypatch)
    V._ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    return version, state, calls


async def test_the_brief_tells_the_auditor_how_long_his_turn_may_run(db_session, monkeypatch):
    monkeypatch.setitem(orchestrator.STAGE_TIMEOUT, "verifikacia", 600)
    monkeypatch.setattr(claude_agent, "TURN_CEILING_MULTIPLIER", 3)

    _version, _state, calls = await _verify(db_session, monkeypatch, V._verdict_fail(["x"]))

    assert "ČAS: tento ťah smie bežať najviac 30 min" in calls[0]["prompt"]
    assert "ukončí ho aj ticho dlhšie než 10 min" in calls[0]["prompt"]


async def test_the_light_check_of_a_fast_fix_is_told_its_time_too(db_session, monkeypatch):
    _version, _state, calls = await _verify(db_session, monkeypatch, V._verdict_fail(["x"]), flow_type="fast_fix")

    assert calls[0]["prompt"].startswith("VERIFIKÁCIA — RÝCHLA OPRAVA")
    assert "ČAS: tento ťah smie bežať najviac" in calls[0]["prompt"]


async def test_a_turn_cut_off_by_the_ceiling_ends_with_a_verdict_from_what_he_found(db_session, monkeypatch):
    found = V._verdict_fail(["Po reštarte sa objednávka odoslala druhý raz."])

    version, state, calls = await _verify(db_session, monkeypatch, TIMED_OUT, found)

    assert len(calls) == 2
    after = calls[1]
    assert (after["role"], after["stage"]) == (orchestrator.AUDITOR_ROLE, "verifikacia")
    assert after["prompt"] == orchestrator.VERDICT_AFTER_CEILING_PROMPT
    assert after["timeout"] == settings.auditor_verdict_after_ceiling_seconds
    assert after["metrics"] is calls[0]["metrics"], "the killed turn's tokens are counted with the verdict"
    assert state.block_reason != "agent_error"
    messages = V._msgs(db_session, version.id)
    assert any(m.content.startswith("Auditorovi vypršal čas na overenie.") for m in messages)
    verdicts = [m for m in messages if m.kind == "verdict"]
    assert verdicts and verdicts[-1].payload["verdict"] == "FAIL"
    assert "Po reštarte sa objednávka odoslala druhý raz." in str(verdicts[-1].payload["findings"])


async def test_without_a_verdict_from_the_short_turn_either_the_build_is_blocked_as_before(db_session, monkeypatch):
    _version, state, calls = await _verify(db_session, monkeypatch, TIMED_OUT, TIMED_OUT)

    assert len(calls) == 2
    assert (state.status, state.block_reason) == ("blocked", "agent_error")


async def test_a_crashed_turn_is_not_taken_for_one_the_ceiling_cut_off(db_session, monkeypatch):
    version, state, calls = await _verify(db_session, monkeypatch, CRASHED)

    assert len(calls) == 1
    assert (state.status, state.block_reason) == ("blocked", "agent_error")
    assert not any(m.content.startswith("Auditorovi vypršal čas") for m in V._msgs(db_session, version.id))


def test_the_brief_says_the_ceiling_the_watchdogs_formula_gives(monkeypatch):
    monkeypatch.setattr(claude_agent, "TURN_CEILING_MULTIPLIER", 4)

    assert claude_agent.turn_ceiling_seconds(300) == 1200
    assert "najviac 80 min" in orchestrator._turn_time_rule("verifikacia")
