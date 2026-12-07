"""CR-V2-014 — Verifikácia phase (the independent Auditor's END verification, replaces v1 gate_g).

Exercised against the REAL v2 branch DB (4-phase + 2-role CHECKs) so the FAIL / verdict / escalation / fix
branches insert against the LIVE constraints — a happy-path-only test would not catch a recipient='director'
or stage='gate_g' write the v2 CHECK rejects.

The Verifikácia round (``_run_verifikacia_round``) is the v2 form of v1 gate_g:

* **Release-acceptance against INTERNAL FIXTURES** — the engine runs the built app via ``_run_release_smoke``
  (an ephemeral isolated ``-p <slug>-smoke`` compose up/down), NEVER a customer instance / uat_provisioner /
  deploy.py (OQ-3/D6 — "Hotovo" = verified, not deployed). The boot + acceptance result is fed to the Auditor.
* **Auditor verdict turn** — the independent Auditor emits ONE ``kind=verdict`` (PASS/FAIL) with the
  adversarial spot-checks + explicit §4 hard-security verification; recorded ``author=auditor`` /
  ``recipient=manazer`` / ``stage=verifikacia`` (valid v2 tokens).
* **PASS** → the dial governs the end sign-off (``plna`` auto-signs-off to Hotovo through the recorded PASS
  verdict — no-silent-done invariant; ``po_kazdej_faze`` stops awaiting_manazer).
* **FAIL** → loop the fix back to the AI Agent (reset done tasks + re-enter Programovanie with the Auditor's
  proposed_fix threaded), bounded by ``AUDITOR_LOOP_MAX``, then escalate to the Manažér.
* A §4 credential leak → the Auditor FAILs it; a parse failure of the verdict → fail-CLOSED (blocked, never
  Hotovo).

``invoke_agent_with_parse_retry`` and ``_run_release_smoke`` are monkeypatched (no live ``claude`` / docker).
"""

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.db.models.foundation import User
from backend.db.models.pipeline import PARTICIPANT_VALUES, STAGE_VALUES, PipelineMessage, PipelineState
from backend.db.models.projects import Project
from backend.db.models.tasks import Epic, Feat, Task
from backend.db.models.versions import Version
from backend.services import orchestrator, release_note_writer
from backend.services.pipeline_status import ParseFailure, PipelineStatusBlock
from tests.version_numbers import unique_version_number

# (pytest ``asyncio_mode = auto`` — async tests run without an explicit mark.)


# ── fixtures ──────────────────────────────────────────────────────────────────


def _make_version(db_session, *, project_dial=None):
    user = User(
        username=f"u_{uuid.uuid4().hex[:8]}",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        password_hash="x",
        role="ri",
    )
    db_session.add(user)
    db_session.flush()
    project = Project(
        name=f"P {uuid.uuid4().hex[:8]}",
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="d",
        created_by=user.id,
        source_path=None,  # library/no-checkout → artifacts live in the DB audit trail
        miera_autonomie=project_dial,
    )
    db_session.add(project)
    db_session.flush()
    version = Version(project_id=project.id, version_number=unique_version_number())
    db_session.add(version)
    db_session.flush()
    return version, project


def _seed_verifikacia(
    db_session, version_id, *, build_dial=None, iteration=0, is_regate=False, flow_type="new_version"
):
    state = PipelineState(
        version_id=version_id,
        flow_type=flow_type,
        current_stage="verifikacia",
        current_actor="auditor",
        status="agent_working",
        next_action="working",
        miera_autonomie=build_dial,
        iteration=iteration,
        is_regate=is_regate,
    )
    db_session.add(state)
    db_session.flush()
    return state


def _seed_done_tasks(db_session, version, project, titles):
    """Seed ONE epic + ONE feat + a Task per title, all ``done`` (a build that completed Programovanie)."""
    epic = Epic(project_id=project.id, version_id=version.id, number=1, title="Foundation", status="done")
    db_session.add(epic)
    db_session.flush()
    feat = Feat(epic_id=epic.id, number=1, title="Schema", status="done")
    db_session.add(feat)
    db_session.flush()
    tasks = []
    for i, title in enumerate(titles, start=1):
        t = Task(feat_id=feat.id, number=i, title=title, task_type="backend", status="done")
        db_session.add(t)
        tasks.append(t)
    db_session.flush()
    return epic, feat, tasks


def _msgs(db_session, version_id):
    return (
        db_session.execute(
            select(PipelineMessage).where(PipelineMessage.version_id == version_id).order_by(PipelineMessage.seq.asc())
        )
        .scalars()
        .all()
    )


def _tasks(db_session, version_id):
    return (
        db_session.execute(
            select(Task)
            .join(Feat, Feat.id == Task.feat_id)
            .join(Epic, Epic.id == Feat.epic_id)
            .where(Epic.version_id == version_id)
        )
        .scalars()
        .all()
    )


# ── stubs ─────────────────────────────────────────────────────────────────────


def _verdict_pass(findings=None):
    return PipelineStatusBlock(
        stage="verifikacia",
        kind="verdict",
        summary="Verzia overená — acceptance + spot-checky + §4 čisté.",
        awaiting="manazer",
        verdict=True,
        findings=findings or [],
    )


def _verdict_fail(findings, proposed_fix="Oprav výpočet DPH pri reverse-charge a doplň test."):
    return PipelineStatusBlock(
        stage="verifikacia",
        kind="verdict",
        summary="Verifikácia FAIL.",
        awaiting="manazer",
        verdict=False,
        findings=findings,
        proposed_fix=proposed_fix,
    )


def _stub_auditor(monkeypatch, audit_block):
    """Make ``invoke_agent_with_parse_retry`` answer the Auditor verifikacia turn with *audit_block*, capturing
    the prompt. The real ``invoke_agent`` would record the verdict message; the round runner ALSO records the
    canonical verdict message, so the stub returns the block WITHOUT recording (avoids a duplicate)."""
    captured = {}

    async def _fake(db, *, version_id, role, stage, prompt, **_kw):
        captured["role"] = role
        captured["stage"] = stage
        captured["prompt"] = prompt
        captured["recipient"] = _kw.get("recipient")
        return audit_block

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _fake)
    return captured


def _stub_smoke(monkeypatch, *, boot_ok=True, acc=(True, "release acceptance PASS — 12 assertions", False)):
    """Stub ``_run_release_smoke`` (no docker). Returns ((boot_ok, detail), acceptance|None) like the real one
    (acceptance is None when boot failed). Captures the (slug, version) it was called with."""
    seen = {}

    async def _fake(project_slug, version_label, coverage_req=(0, 0), *_a, **_k):
        seen["slug"] = project_slug
        seen["version"] = version_label
        seen["coverage_req"] = coverage_req
        if not boot_ok:
            return (False, "up exit 1: boot failed"), None
        return (True, "app booted + responds"), acc

    monkeypatch.setattr(orchestrator, "_run_release_smoke", _fake)
    return seen


def _ban_deploy_calls(monkeypatch):
    """Belt-and-suspenders for "release smoke runs WITHOUT provisioning any customer instance": blow up if the
    Verifikácia path ever calls a deploy / uat_provisioner entry point."""

    def _boom(*_a, **_k):
        raise AssertionError("Verifikácia must NOT touch a customer instance (uat_provisioner/deploy)")

    monkeypatch.setattr(orchestrator.uat_provisioner, "provision_uat", _boom)
    if hasattr(orchestrator, "_run_uat_deploy"):

        async def _aboom(*_a, **_k):
            raise AssertionError("Verifikácia must NOT call _run_uat_deploy")

        monkeypatch.setattr(orchestrator, "_run_uat_deploy", _aboom)


def _stub_critique(monkeypatch, *, verdict=None, corrected_scope="", why="preverené"):
    """CR-V2-058 Part B: stub the independent fix-critic's NARROWED invoke (``_invoke_fix_critique``) so tests
    never hit real ``claude``. ``verdict=None`` models FAIL-OPEN (the critic could not be parsed → no
    fix_critique record → the card demotes accept_fix); a concrete verdict returns a :class:`FixCritique`.
    Captures the proposed_fix it was handed so a test can assert the critic saw the Auditor's fix."""
    from backend.services.pipeline_status import FixCritique

    captured = {}

    async def _fake(db, state, *, verdict_msg, metrics, on_event=None):
        captured["called"] = True
        captured["proposed_fix"] = (verdict_msg.payload or {}).get("proposed_fix")
        if verdict is None:
            return None
        return FixCritique(verdict=verdict, corrected_scope=corrected_scope, why=why)

    monkeypatch.setattr(orchestrator, "_invoke_fix_critique", _fake)
    return captured


# ── the verdict brief (DESIGN-BEARING) ────────────────────────────────────────


async def test_verifikacia_brief_is_release_acceptance_internal_fixtures_security(db_session, monkeypatch):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    cap = _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    p = cap["prompt"]
    assert cap["role"] == orchestrator.AUDITOR_ROLE and cap["stage"] == "verifikacia"
    assert cap["recipient"] == "manazer"
    assert "RELEASE-ACCEPTANCE" in p  # behavioural pillar
    assert "INTERNÝM FIXTÚRAM" in p  # internal fixtures, not a customer instance
    assert "READ + RUN-ONLY" in p  # independence
    assert "§4 HARD-SECURITY" in p  # explicit §4 verification
    assert "REFUTUJ, NEPOTVRDZUJ" in p  # CR-V2-053: refute-don't-confirm
    assert "NEGATÍVNE / BEZPEČNOSTNÉ OVERENIE" in p  # CR-V2-053: unconditional negative/safety mandate
    assert "kind=verdict" in p
    # the engine smoke result was fed into the brief
    assert "Engine release smoke" in p and "interné fixtúry" in p


async def test_verifikacia_brief_depth_is_dial_independent(db_session, monkeypatch):
    # CR-V2-053: the END verification depth is FIXED — the same deep, adversarial, refute-don't-confirm brief
    # regardless of the Miera autonómie dial (the old down-scaling at low autonomy is removed). The dial
    # governs WHERE the build stops for approval, NOT how hard the release gate is checked.
    hi, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, hi.id)
    cap_hi = _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    await orchestrator.run_dispatch(db_session, hi.id)

    lo, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, lo.id)
    cap_lo = _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    await orchestrator.run_dispatch(db_session, lo.id)

    # identical brief at both dial ends (no dial-conditional depth text); both carry the refute + negative mandate
    assert cap_hi["prompt"] == cap_lo["prompt"]
    for needle in ("REFUTUJ, NEPOTVRDZUJ", "NEGATÍVNE / BEZPEČNOSTNÉ OVERENIE", "rovnaká PLNÁ hĺbka VŽDY"):
        assert needle in cap_hi["prompt"]
    # the removed dial-conditional wording is gone
    assert "DÔKLADNÚ" not in cap_hi["prompt"] and "ZAMERANÚ" not in cap_lo["prompt"]


async def test_verifikacia_brief_enumerates_declared_coverage(db_session, monkeypatch):
    # CR-V2-053: the Auditor brief names the EXACT declared safety properties (risky ops) to run + reject, so
    # the negative-test mandate is concrete, not abstract.
    version, _ = _make_version(db_session, project_dial="plna")
    _rec_navrh_gate_report(
        db_session,
        version.id,
        flagship_features=["Peppol export"],
        safety_properties=[{"name": "read_only blocks writes", "risky_op": "cat x > y under read_only"}],
    )
    _seed_verifikacia(db_session, version.id)
    cap = _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    p = cap["prompt"]
    assert "Deklarované pokrytie z Návrhu" in p
    assert "read_only blocks writes" in p and "cat x > y under read_only" in p
    assert "Peppol export" in p


# ── PASS: the dial governs the end sign-off ───────────────────────────────────


async def test_pass_new_version_stops_for_signoff_even_at_plna(db_session, monkeypatch):
    # A (Director 2026-06-30): a new_version PASS STOPS at the Verifikácia end for the Manažér's final
    # sign-off ('schvalit' → Hotovo), even at plná — NEVER an auto-Hotovo. The PASS is on record
    # (no-silent-done still holds); Hotovo now needs the Manažér's explicit confirmation (mandatory gate).
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass(findings=["pozn.: zváž rate-limit"]))
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage == "verifikacia" and state.status == "awaiting_manazer"
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].author == "auditor" and verdicts[-1].recipient == "manazer"
    assert verdicts[-1].stage == "verifikacia" and verdicts[-1].payload["verdict"] == "PASS"


async def test_pass_fast_fix_auto_signs_off_to_hotovo(db_session, monkeypatch):
    # fast_fix keeps its zero-approval lane: a PASS auto-signs-off to Hotovo (terminal) at plná THROUGH the
    # recorded PASS verdict (no-silent-done invariant). Deploy is OUT — Hotovo means verified, not deployed.
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, flow_type="fast_fix")
    _stub_auditor(monkeypatch, _verdict_pass(findings=["pozn.: zváž rate-limit"]))
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage == "done" and state.status == "done"
    assert "Nasadenie je samostatná akcia" in state.next_action
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    # ICCINT-50: the finish must land on the VERSION too, not only on the pipeline row. This lane signs off
    # with nobody watching, so it was the one that kept leaving versions ``active`` — seven of them on
    # nex-productcatalogs, each showing in the overview as if it had never been built.
    db_session.refresh(version)
    assert version.status == "done", "rýchla oprava dobehla, ale verzia sa tvári ako nezačatá"


async def test_pass_under_stopping_dial_awaits_manazer_sign_off(db_session, monkeypatch):
    # po_kazdej_faze + PASS → the dial stops the end schvaľovací bod; the Manažér signs off (schvalit → Hotovo).
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage == "verifikacia" and state.status == "awaiting_manazer"
    assert "Verifikácia PASS" in state.next_action
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    # NOT yet Hotovo — the PASS-then-sign-off split
    assert state.status != "done"


# ── FAIL: the bounded fix↔re-verify loop (THE GATE) ───────────────────────────


async def test_fail_loops_targeted_fix_and_gates_new_version(db_session, monkeypatch):
    # A+B (Director 2026-06-30): an injected behavioural FAIL → the build does NOT reach Hotovo; it loops a
    # TARGETED fix back to the AI Agent (re-enter Programovanie). B: the already-done plan tasks STAY done and
    # ONE fix task is materialized (NO whole-build reset). A: a new_version STOPS (paused) for the Manažér to
    # confirm the fix re-run ('Pokračovať') — never an unattended auto re-dispatch. Even at plná.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1", "T2"])
    fail = _verdict_fail(["DPH pri reverse-charge sa počíta zle (acceptance 2/12 FAIL)."])
    _stub_auditor(monkeypatch, fail)
    _stub_smoke(monkeypatch, acc=(False, "release_smoke_test.sh exit 1: 2 of 12 failed", False))
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    # re-entered Programovanie (NOT Hotovo), counter bumped — but GATED for the Manažér via a Decision Card
    # (CR-V2-058 Part A: blocked/decision_needed + a deliberated card, NOT the old blind 'paused').
    assert state.current_stage == "programovanie"
    assert state.iteration == 1
    assert state.status == "blocked" and state.block_reason == "decision_needed"
    # B: the original plan tasks STAY done (no whole-build re-run); a single targeted fix task is added (todo)
    all_tasks = _tasks(db_session, version.id)
    assert all(t.status == "done" for t in all_tasks if t.id in {dt.id for dt in done_tasks})
    fix_tasks = [t for t in all_tasks if t.id not in {dt.id for dt in done_tasks}]
    assert len(fix_tasks) == 1 and fix_tasks[0].status == "todo"
    # the FAIL verdict landed with VALID v2 tokens (the live CHECK accepted it)
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].author == "auditor" and verdicts[-1].recipient == "manazer"
    assert verdicts[-1].payload["verdict"] == "FAIL" and verdicts[-1].payload["findings"]
    # CR-V2-058 Part A: the FAIL surfaced as a Decision Card (source=verifikacia_fix, key verifikacia_fix_next);
    # runtime_floor_red here skipped the critic → no positive fix_critique → 'Usmerniť opravu' (guide) is the
    # recommended option, and 'Spustiť pripravenú opravu' (accept_fix) is NOT offered (§2 invariant).
    cards = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"]
    assert cards and cards[-1].author == "system" and cards[-1].recipient == "manazer"
    consult = cards[-1].payload["consultation"]
    assert consult["source"] == "verifikacia_fix"
    opts = consult["decisions"][0]["options"]
    assert consult["decisions"][0]["key"] == "verifikacia_fix_next"
    assert [o for o in opts if o.get("recommended")][0]["id"] == "fix_it"  # v4.0.12: non-expert one-click
    assert "accept_fix" not in {o["id"] for o in opts}
    # the fix scope is readable for the re-run brief
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope is not None and "DPH" in scope and "Verifikácia FAIL" in scope
    # NOT yet verified
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


def test_fix_scope_threads_technical_detail(db_session):
    """v4.0.46 (loop-breaker): the engine-verified smoke reason (``payload.technical_detail``) is threaded
    into the AI-Agent fix brief AS THE LEAD. Without it the Agent saw only the plain finding ("Aplikácia sa
    nespustila") + a generic proposed_fix, could not locate the cause, "fixed" an unrelated unit test, and
    the SAME smoke failed again → an endless fix↔re-verify loop (the nex-websites release-notes case)."""
    version, _ = _make_version(db_session, project_dial="plna")
    detail = "Aktualizácie chýba: /api/v1/release-notes neobsahuje verziu v0.1.0 (vrátené: žiadne)"
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="Aplikácia sa nespustila — skúška po spustení zlyhala",
        payload={
            "verdict": "FAIL",
            "findings": ["Aplikácia sa nespustila — skúška po spustení zlyhala"],
            "proposed_fix": "Zisti a oprav dôvod, prečo sa aplikácia nespustí (docker compose up), a over znova.",
            "technical_detail": detail,
        },
    )
    db_session.flush()
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope is not None
    assert detail in scope  # the CONCRETE reason reaches the Agent (was dropped before v4.0.46)
    assert "Konkrétny dôvod zlyhania" in scope  # surfaced as the lead, not buried
    assert "Verifikácia FAIL" in scope  # heading preserved


async def test_fail_then_fix_reaches_hotovo_fast_fix(db_session, monkeypatch):
    # THE FULL LOOP on the fast_fix zero-approval lane: FAIL → AI Agent fixes (Programovanie re-run, stubbed)
    # → Auditor re-verifies PASS → reaches Hotovo, auto-chained (a new_version GATES each transition for the
    # Manažér — A; fast_fix is the auto path that drives the loop end-to-end without stops).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0, flow_type="fast_fix")
    _seed_done_tasks(db_session, version, project, ["T1"])
    # round 1: FAIL → loop to Programovanie
    _stub_auditor(monkeypatch, _verdict_fail(["behaviorálne zlyhanie"]))
    _stub_smoke(monkeypatch, acc=(False, "1 of 5 failed", False))
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage == "programovanie" and state.iteration == 1

    # Simulate the AI Agent fixing (the Programovanie round is its own CR; here jump the state back to a
    # settled Verifikácia as the auto-chain would after the re-run completes), then re-verify PASS.
    state.current_stage = "verifikacia"
    state.current_actor = "auditor"
    state.status = "agent_working"
    db_session.flush()
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch, acc=(True, "5 assertions", False))
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage == "done" and state.status == "done"
    assert orchestrator._verifikacia_passed(db_session, version.id) is True


async def test_fail_at_loop_max_escalates_to_manazer(db_session, monkeypatch):
    # The bounded loop: a still-failing build at the AUDITOR_LOOP_MAX-th round STOPS + surfaces an operator
    # DECISION (CR-V2-054) — never an infinite loop, never a silent done. block_reason=decision_needed so the
    # DecisionCardStack renders it as a card (explanation + recommendation + one action).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=orchestrator.AUDITOR_LOOP_MAX)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["stále zlyháva"]))
    _stub_smoke(monkeypatch, acc=(False, "still failing", False))
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.status == "blocked" and state.block_reason == "decision_needed"  # CR-V2-054: a Decision Card
    assert state.current_stage == "verifikacia"  # did NOT loop back — escalated
    assert f"{orchestrator.AUDITOR_LOOP_MAX}" in state.next_action and "Decision Card" in state.next_action
    # the escalation is a kind=consultation (source=verifikacia_fail) the DecisionCardStack renders
    cards = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"]
    assert cards and cards[-1].author == "system" and cards[-1].recipient == "manazer"
    consult = cards[-1].payload["consultation"]
    assert consult["source"] == "verifikacia_fail"
    assert cards[-1].payload.get("auditor_loop_exhausted") is True
    # the recommended action is to guide the fix (routes to the AI Agent, not the Auditor)
    opts = consult["decisions"][0]["options"]
    assert [o for o in opts if o.get("recommended")][0]["id"] == "guide_fix"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


# ── §4 credential leak → FAIL ─────────────────────────────────────────────────


async def test_credential_leak_is_flagged_as_fail(db_session, monkeypatch):
    # A §4 hard-security failure (credential in code) is a FAIL verdict — it must NOT reach Hotovo, even at plná.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id)
    _seed_done_tasks(db_session, version, project, ["T1"])
    leak = _verdict_fail(
        ["§4 PORUŠENIE: hardkódovaný DB heslo v backend/config.py:12 — credential v zdrojáku."],
        proposed_fix="Presuň heslo do .env a načítaj cez env var; nikdy v zdrojáku.",
    )
    _stub_auditor(monkeypatch, leak)
    _stub_smoke(monkeypatch)
    _stub_critique(monkeypatch)  # green smoke + FAIL → the Part B critic fires; stub it (fail-open) — no live claude
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage != "done", "a §4 credential leak must not reach Hotovo"
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "FAIL"
    assert any("§4" in f["text"] for f in verdicts[-1].payload["findings"])
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


# ── fail-closed on a bad verdict ──────────────────────────────────────────────


async def test_absent_verdict_is_fail_closed(db_session, monkeypatch):
    # A verdict block WITHOUT an explicit verdict=true is treated as FAIL (mirrors _verifikacia_passed).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id)
    _seed_done_tasks(db_session, version, project, ["T1"])
    no_verdict = PipelineStatusBlock(
        stage="verifikacia", kind="verdict", summary="nejasné", awaiting="manazer", findings=["?"]
    )  # verdict defaults to None → not True → FAIL
    _stub_auditor(monkeypatch, no_verdict)
    _stub_smoke(monkeypatch)
    _stub_critique(monkeypatch)  # green smoke + FAIL → the Part B critic fires; stub it (fail-open)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.current_stage != "done"  # did NOT auto-sign-off
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "FAIL"


async def test_parse_failure_is_fail_closed_blocked(db_session, monkeypatch):
    # Verifikácia IS the release gate: an unparseable verdict must NEVER reach Hotovo → blocked, visible note,
    # tokens metered. (Unlike the upfront review's fail-OPEN early net.)
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id)
    pf = ParseFailure(
        "auditor returned no parseable verdict", usage={"input_tokens": 7, "output_tokens": 2, "model": "m"}
    )
    _stub_auditor(monkeypatch, pf)
    _stub_smoke(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.status == "blocked" and state.block_reason == "agent_error"
    assert state.current_stage == "verifikacia"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False
    # the failure is visible (system→manazer) + the tokens are metered (NOT a director note)
    notes = [
        m
        for m in _msgs(db_session, version.id)
        if m.author == "system" and m.recipient == "manazer" and "nepodarilo spracovať" in m.content
    ]
    assert notes and notes[-1].payload and notes[-1].payload.get("usage")


# ── release smoke runs WITHOUT provisioning a customer instance ────────────────


async def test_release_smoke_runs_against_internal_fixtures_no_customer(db_session, monkeypatch):
    # The CR invariant: the Verifikácia path runs the smoke against INTERNAL FIXTURES — it never provisions /
    # deploys to a customer instance. _ban_deploy_calls asserts no uat_provisioner/deploy is reached; the smoke
    # is called with the project slug + version (the ephemeral -p <slug>-smoke stack, asserted by the stub).
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    seen = _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    assert seen["slug"] == project.slug  # smoke ran against the project's own compose (internal fixture)
    assert seen["version"] == version.version_number
    # the smoke outcome is recorded as a system→manazer note (durable Verifikácia artifact), valid v2 tokens
    smoke_notes = [m for m in _msgs(db_session, version.id) if m.payload and m.payload.get("smoke")]
    assert smoke_notes and smoke_notes[-1].author == "system" and smoke_notes[-1].recipient == "manazer"
    assert smoke_notes[-1].stage == "verifikacia"


def test_no_uat_provisioner_or_deploy_in_verifikacia_source():
    # Grep-assert (CR verification): no uat_provisioner / deploy.py call reachable from the Verifikácia path
    # functions. The smoke uses an ephemeral -p <slug>-smoke compose, never a customer instance.
    import ast
    import inspect

    src = inspect.getsource(orchestrator._run_verifikacia_round)
    src += inspect.getsource(orchestrator._settle_verifikacia_verdict)
    src += inspect.getsource(orchestrator._verifikacia_directive)
    tree = ast.parse("\n".join(line for line in src.splitlines()))
    banned = {"provision_uat", "_run_uat_deploy", "_fast_fix_auto_deploy", "_release_auto_uat_deploy"}
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            called.add(name)
    assert not (called & banned), f"Verifikácia path must not call {called & banned}"


# ── the manual verdict path (apply_action) matches the autonomous one ──────────


async def test_manual_verdict_fail_creates_targeted_fix_and_gates(db_session, monkeypatch):
    # The Manažér's manual verdict (apply_action) shares _settle_verifikacia_verdict with the autonomous round:
    # a manual FAIL on a new_version creates ONE targeted fix task (done stays done — B) and GATES the re-run
    # via the Decision Card (CR-V2-058 Part A), the same downstream effect as the autonomous path.
    # The MANUAL path runs NO critic (§6) → no fix_critique → the card recommends 'guide' (accept_fix hidden).
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    state.status = "awaiting_manazer"  # settled at the Verifikácia stop, the Manažér acts
    db_session.flush()
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    new_state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="verdict", payload={"verdict": "FAIL"}
    )
    assert new_state.current_stage == "programovanie" and new_state.iteration == 1
    assert new_state.status == "blocked" and new_state.block_reason == "decision_needed"
    # B: the original plan task STAYS done; ONE targeted fix task is added (todo) — no whole-build reset.
    all_tasks = _tasks(db_session, version.id)
    assert all(t.status == "done" for t in all_tasks if t.id in {dt.id for dt in done_tasks})
    fix_tasks = [t for t in all_tasks if t.id not in {dt.id for dt in done_tasks}]
    assert len(fix_tasks) == 1 and fix_tasks[0].status == "todo"
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].author == "auditor" and verdicts[-1].payload["verdict"] == "FAIL"
    # the manual path recorded NO fix_critique (§6) → the card recommends guide, not accept_fix
    cards = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"]
    consult = cards[-1].payload["consultation"]
    assert consult["source"] == "verifikacia_fix"
    opts = consult["decisions"][0]["options"]
    assert [o for o in opts if o.get("recommended")][0]["id"] == "fix_it"  # v4.0.12: non-expert one-click
    assert "accept_fix" not in {o["id"] for o in opts}


async def test_manual_verdict_pass_settles_for_sign_off(db_session, monkeypatch):
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id)
    state.status = "awaiting_manazer"
    db_session.flush()
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: None)
    new_state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="verdict", payload={"verdict": "PASS"}
    )
    assert new_state.status == "awaiting_manazer" and "Verifikácia PASS" in new_state.next_action
    assert orchestrator._verifikacia_passed(db_session, version.id) is True


# ── the auto_chain bound includes AUDITOR_LOOP_MAX (R-AUTOCHAIN finalized) ─────


def test_auto_chain_bound_budgets_auditor_loop_max(db_session):
    version, _ = _make_version(db_session)
    bound = orchestrator.auto_chain_limit(db_session, version.id)
    # len(STAGE_ORDER) monotonic advance + 2 phase steps per Auditor FAIL round, up to AUDITOR_LOOP_MAX rounds.
    assert bound == len(orchestrator.STAGE_ORDER) + 2 * orchestrator.AUDITOR_LOOP_MAX
    # a full 5-round Auditor loop (Verifikácia FAIL → Programovanie → Verifikácia, ×AUDITOR_LOOP_MAX) plus the
    # monotonic advance does NOT exceed the bound → it never mis-trips the runner backstop.
    monotonic = len(orchestrator.STAGE_ORDER)
    full_loop = 2 * orchestrator.AUDITOR_LOOP_MAX
    assert monotonic + full_loop <= bound


# ── LANDMINE belt-and-suspenders: only valid v2 tokens in the live path ────────


async def test_no_invalid_v2_tokens_written_anywhere_in_path(db_session, monkeypatch):
    # The live Verifikácia FAIL path writes ONLY valid v2 participant/stage tokens (auditor/system/manazer;
    # verifikacia) — never director/coordinator/gate_e/gate_g/build/release. Exercises the FAIL branch (the
    # one most likely to leak a v1 token) against the live DB CHECK.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["x"]))
    _stub_smoke(monkeypatch, acc=(False, "fail", False))
    await orchestrator.run_dispatch(db_session, version.id)
    for m in _msgs(db_session, version.id):
        assert m.author in PARTICIPANT_VALUES, m.author
        assert m.recipient in PARTICIPANT_VALUES, m.recipient
        assert m.stage in STAGE_VALUES, m.stage


# ── CR-V2-050: fail-closed hard-gate — the runtime floor OVERRIDES the Auditor LLM verdict ─────────────
# The NEX Agents dogfood defect: the Auditor emitted PASS while the release evidence was red. DONE must be
# reality (a green smoke/acceptance), never a self-reported string. A red boot smoke, or an acceptance leg that
# RAN but did not pass, floors the verdict to FAIL regardless of what the Auditor says — autonomous AND manual.


async def test_red_acceptance_floors_auditor_pass_to_fail(db_session, monkeypatch):
    # THE core dogfood: Auditor says PASS, but the acceptance leg RAN and FAILED → the engine floors it to FAIL.
    # A red smoke can NEVER coexist with a green gate. Loops the targeted fix (does NOT reach Hotovo).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_pass(findings=["vyzerá to dobre"]))  # LLM PASS — over-claim
    _stub_smoke(monkeypatch, acc=(False, "release_smoke_test.sh exit 1: 2 of 12 failed", False))  # red floor
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    # the recorded verdict is FAIL with the engine-override marker (audit trail), NOT the LLM's PASS
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "FAIL"
    assert verdicts[-1].payload.get("engine_override") == "runtime_floor_red"
    assert any("ENGINE OVERRIDE" in f["text"] for f in verdicts[-1].payload["findings"])
    # did NOT reach Hotovo — looped the targeted fix back to Programovanie (paused for the Manažér on new_version)
    assert state.current_stage == "programovanie" and state.iteration == 1
    assert orchestrator._verifikacia_passed(db_session, version.id) is False
    # the override is a readable fix scope for the re-run brief (fix loop is not left without a brief)
    assert orchestrator._latest_verifikacia_fix_scope(db_session, version.id) is not None
    fix_tasks = [t for t in _tasks(db_session, version.id) if t.id not in {dt.id for dt in done_tasks}]
    # ICCINT-115: the Auditor's ``findings`` are a REPORT, not a defect list, so they no longer fan out into
    # one task apiece. This very test showed why: its two "findings" were the engine's override sentence and
    # the Auditor's ``"vyzerá to dobre"`` — so the old assertion demanded that a COMPLIMENT materialise as a
    # fix task. (Live: NEX Manager 1.2.1 turned a seven-sentence report into seven rounds.) One FAIL → ONE
    # task, and the brief must still carry the override reason — otherwise the agent is sent to fix a
    # verdict it cannot see the cause of.
    assert len(fix_tasks) == 1, "Audítorovo hlásenie sa opäť rozpadlo na úlohu za vetu"
    assert "ENGINE OVERRIDE" in (fix_tasks[0].description or ""), "zo zadania vypadol dôvod prebitia verdiktu"
    assert (fix_tasks[0].description or "").strip() != "vyzerá to dobre", "pochvala sa stala zadaním opravy"
    assert all(t.status == "todo" for t in fix_tasks)
    # …and they all hang under ONE round of ONE fix epic, not one epic apiece.
    assert len({t.feat_id for t in fix_tasks}) == 1


async def test_red_boot_settles_honest_boot_fail_ahead_of_auditor(db_session, monkeypatch):
    # release-smoke-boot-and-batch-fixes.md B: a boot-FAIL (the app never even came up) is a DECISIVE product
    # FAIL — it settles a clean Verifikácia FAIL carrying the boot reason ("Aplikácia sa nespustila — …") AHEAD of the
    # Auditor turn, independent of whether the Auditor could emit a parseable verdict. (Before B the Auditor
    # still ran and its PASS was floored to FAIL with engine_override=runtime_floor_red; now the boot-FAIL
    # short-circuits the Auditor entirely.) The Auditor PASS stub stays as a REGRESSION GUARD: were the Auditor
    # still consulted, the marker would be runtime_floor_red, not boot_fail — so the assertion below would fail.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch, boot_ok=False)  # boot red → acceptance None
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "FAIL"
    assert verdicts[-1].payload.get("engine_override") == "boot_fail"
    # v4.0.47: the finding is the HONEST headline — a stack that never came up ("up exit …") is framed as a
    # startup failure ("aplikácia sa nespustila …"), no longer a hardcoded "Aplikácia sa nespustila —" prefix.
    assert "nespustila" in verdicts[-1].content.lower()
    assert state.current_stage != "done"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


async def test_skip_acceptance_does_not_floor_pass(db_session, monkeypatch):
    # A SKIP is NOT red: an acceptance leg that did not run (no coverage) does not floor a PASS under CR-050 —
    # the floor is for RAN-but-FAILED only. (CR-051 will separately turn missing coverage into a FAIL.) This
    # guards the floor against over-blocking a genuine boot-green PASS.
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch, acc=(False, "acceptance skipped — no fixtures", True))  # skipped=True → not red
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "PASS"
    assert "engine_override" not in verdicts[-1].payload
    assert state.status == "awaiting_manazer"  # settled for the end sign-off (no floor)
    assert orchestrator._verifikacia_passed(db_session, version.id) is True


async def test_green_smoke_preserves_auditor_pass(db_session, monkeypatch):
    # Regression guard: a genuinely green smoke + acceptance leaves the Auditor's PASS intact (the floor only
    # bites on red evidence — it does not turn every build into a FAIL).
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)  # default: boot ok, acc=(True, ..., False) — green
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "PASS"
    assert "engine_override" not in verdicts[-1].payload
    assert state.status == "awaiting_manazer"


async def test_manual_pass_override_cannot_cross_red_floor(db_session, monkeypatch):
    # The manual path (apply_action verdict): a Manažér PASS-override cannot cross a red floor either. The floor
    # is recomputed from the recorded release evidence; the EFFECTIVE verdict recorded is FAIL (so the fix loop's
    # _latest_verifikacia_fix_scope can never read a PASS while the settle takes the FAIL branch).
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    state.status = "awaiting_manazer"
    db_session.flush()
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    # record the canonical release-evidence the autonomous round would have written: boot green, acceptance RED
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="system",
        recipient="manazer",
        kind="notification",
        content="Release smoke — boot PASS",
        payload={"phase": "verifikacia", "smoke": {"pass": True, "detail": "booted"}},
    )
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="system",
        recipient="manazer",
        kind="notification",
        content="Release acceptance — FAIL",
        payload={
            "phase": "verifikacia",
            "release_acceptance": {"pass": False, "detail": "2 of 12 failed", "skipped": False},
        },
    )
    db_session.flush()
    new_state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="verdict", payload={"verdict": "PASS"}
    )
    # the manual PASS was floored to FAIL → the fix loop, not the sign-off
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    # DEV-236: the content is a sentence that says why; the verdict is in the payload
    assert verdicts[-1].content == orchestrator.MANUAL_PASS_FLOORED_TEXT and verdicts[-1].payload["verdict"] == "FAIL"
    assert verdicts[-1].payload.get("engine_override") == "runtime_floor_red"
    # CR-V2-058 Part A: the floored FAIL re-enters Programovanie behind a Decision Card (blocked/decision_needed)
    assert new_state.current_stage == "programovanie"
    assert new_state.status == "blocked" and new_state.block_reason == "decision_needed"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False
    fix_tasks = [t for t in _tasks(db_session, version.id) if t.id not in {dt.id for dt in done_tasks}]
    assert len(fix_tasks) == 1 and fix_tasks[0].status == "todo"


async def test_latest_runtime_floor_red_reads_recorded_evidence(db_session):
    # Unit-level guard on the helper the manual path uses: it reads the LATEST recorded smoke/acceptance and
    # returns red iff boot failed OR acceptance ran-but-failed; a SKIP or no-evidence is not red.
    version, _ = _make_version(db_session)
    _seed_verifikacia(db_session, version.id)
    # no evidence on record → floor clear
    assert orchestrator._latest_runtime_floor_red(db_session, version.id) is False

    def _rec(payload):
        orchestrator._record_message(
            db_session,
            version_id=version.id,
            stage="verifikacia",
            author="system",
            recipient="manazer",
            kind="notification",
            content="evidence",
            payload={"phase": "verifikacia", **payload},
        )
        db_session.flush()

    _rec({"smoke": {"pass": True, "detail": "ok"}})
    _rec({"release_acceptance": {"pass": True, "detail": "12/12", "skipped": False}})
    assert orchestrator._latest_runtime_floor_red(db_session, version.id) is False  # green
    _rec({"release_acceptance": {"pass": False, "detail": "no fixtures", "skipped": True}})
    assert orchestrator._latest_runtime_floor_red(db_session, version.id) is False  # SKIP is not red
    _rec({"release_acceptance": {"pass": False, "detail": "2/12 failed", "skipped": False}})
    assert orchestrator._latest_runtime_floor_red(db_session, version.id) is True  # ran-but-failed → red
    _rec({"smoke": {"pass": False, "detail": "boot exit 1"}})
    assert orchestrator._latest_runtime_floor_red(db_session, version.id) is True  # boot red → red


# ── CR-V2-051: spec-derived risk-floored oracle — the declared coverage feeds the acceptance floor ─────


def _rec_navrh_gate_report(db_session, version_id, *, flagship_features=None, safety_properties=None):
    """Record the Návrh gate_report the AI Agent closes the design with, carrying the declared flagship
    features + safety properties (CR-V2-052 populates these; here seeded directly to exercise the reader)."""
    payload = {"phase": "navrh", "plan": {"epics": []}}
    if flagship_features is not None:
        payload["flagship_features"] = flagship_features
    if safety_properties is not None:
        payload["safety_properties"] = safety_properties
    orchestrator._record_message(
        db_session,
        version_id=version_id,
        stage="navrh",
        author="ai_agent",
        recipient="manazer",
        kind="gate_report",
        content="Návrh hotový",
        payload=payload,
    )
    db_session.flush()


async def test_declared_release_coverage_reads_navrh_declaration(db_session):
    version, _ = _make_version(db_session)
    # no design on record → (0, 0), the graceful degradation to the anti-empty floor
    assert orchestrator._declared_release_coverage(db_session, version.id) == (0, 0)
    _rec_navrh_gate_report(
        db_session,
        version.id,
        flagship_features=["PDF→Peppol export", "supplier auto-match"],
        safety_properties=[{"name": "read_only blocks writes", "risky_op": "cat x > y"}],
    )
    assert orchestrator._declared_release_coverage(db_session, version.id) == (2, 1)


async def test_declared_coverage_flows_into_release_smoke(db_session, monkeypatch):
    # The engine reads the Návrh declaration and threads the coverage requirement into the release smoke — so
    # the oracle floors the acceptance against what the design promised (2 flagship features, 1 safety property).
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _rec_navrh_gate_report(
        db_session,
        version.id,
        flagship_features=["export", "match"],
        safety_properties=[{"name": "authz", "risky_op": "cross-tenant read"}],
    )
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    seen = _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    assert seen["coverage_req"] == (2, 1)  # declared coverage reached the oracle


# ── obs-2 Part B Part 2: the pre-smoke release-note write breaks the SECOND-version deadlock ────────────────


async def test_verifikacia_writes_release_note_to_disk_before_smoke(db_session, monkeypatch, tmp_path):
    # THE regression (per-app-changelog-part2-gate.md): the 2a gate requires the booted app to SERVE the
    # completing version's note, which must be BAKED into the smoke image (built from disk) BEFORE the smoke.
    # The note is otherwise committed only at PASS — AFTER the smoke — so for a 2nd version the served list
    # would carry the prior releases but never the completing one → 2a can never pass → the PASS-time commit
    # never runs → DEADLOCK. The round now writes the note to DISK before the smoke; assert (a) the write ran
    # BEFORE the smoke and (b) the completing version's note is on disk next to the prior release.
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    # the "second version" premise — a prior release already baked on disk
    prior = tmp_path / project.slug / "docs" / "specs" / "versions" / "v0.9.0"
    prior.mkdir(parents=True)
    (prior / "RELEASE_NOTES.md").write_text("## v0.9.0\n\n- Prvé vydanie.\n", encoding="utf-8")

    order: list[str] = []
    real_write = release_note_writer.write_release_note

    def _spy_write(db, version_id, proj_root):
        result = real_write(db, version_id, proj_root)
        order.append("write")
        return result

    monkeypatch.setattr(release_note_writer, "write_release_note", _spy_write)

    async def _fake_smoke(slug, version_label, coverage_req=(0, 0), *_a, **_k):
        order.append("smoke")
        return (True, "app booted + responds"), (True, "acc ok", False)

    monkeypatch.setattr(orchestrator, "_run_release_smoke", _fake_smoke)
    _seed_verifikacia(db_session, version.id)
    _stub_auditor(monkeypatch, _verdict_pass())
    _ban_deploy_calls(monkeypatch)

    await orchestrator.run_dispatch(db_session, version.id)

    # (a) the note was written to disk BEFORE the smoke (the pre-smoke bake — not just the PASS-time commit)
    assert order[0] == "write" and "smoke" in order and order.index("write") < order.index("smoke")
    # (b) the completing version's note is on disk next to the prior release → the baked image would serve it
    bare = orchestrator._bare_version(version.version_number)
    note = tmp_path / project.slug / "docs" / "specs" / "versions" / f"v{bare}" / "RELEASE_NOTES.md"
    assert note.is_file()
    assert orchestrator._verifikacia_passed(db_session, version.id) is True


# ── CR-V2-054: operator gate actionable — uprav routes to the AI Agent (fixer), escalation = Decision Card ──


async def test_uprav_at_verifikacia_routes_to_ai_agent_fix_loop(db_session, monkeypatch):
    # THE dogfood bug fix: an 'Uprav' at Verifikácia is a FIX directive → it must reach the AI Agent (fixer)
    # and re-enter the fix loop, NOT the Auditor (finder, current_actor) which would just re-confirm.
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    state.status = "awaiting_manazer"
    db_session.flush()
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    new_state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="uprav",
        payload={"comment": "Oprav read_only preset — blokuj cat s presmerovaním a find -delete."},
    )
    # re-entered Programovanie targeting the AI Agent (the fixer), gated for the Manažér
    assert new_state.current_stage == "programovanie" and new_state.current_actor == "ai_agent"
    assert new_state.status == "paused"
    # the operator's comment reached the AI Agent (manazer→ai_agent return) — NOT the Auditor
    returns = [m for m in _msgs(db_session, version.id) if m.kind == "return" and m.stage == "verifikacia"]
    assert returns and returns[-1].author == "manazer" and returns[-1].recipient == "ai_agent"
    assert "read_only" in returns[-1].content
    # a targeted fix task carries the operator's directive as its brief; the done plan task stays done
    fix_tasks = [t for t in _tasks(db_session, version.id) if t.id not in {dt.id for dt in done_tasks}]
    assert len(fix_tasks) == 1 and fix_tasks[0].status == "todo"
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope is not None and "pokynu Manažéra" in scope and "read_only" in scope


async def test_latest_fix_scope_prefers_operator_directive_over_auditor_fail(db_session):
    # When a manager directive is the most recent verifikacia message, it wins over the Auditor FAIL it answers —
    # and since DEV-100 (Director 13.10.2026 approved) it wins ALONGSIDE the findings, not by dropping them: the note
    # on NEX Inbox 1.8.0 named points the agent then did not have.
    # The full path: tests/test_a_managers_note_keeps_the_auditors_findings.py.
    version, _ = _make_version(db_session)
    _seed_verifikacia(db_session, version.id)
    # older Auditor FAIL verdict
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="FAIL",
        payload={"verdict": "FAIL", "findings": ["staré nálezy"], "phase": "verifikacia"},
    )
    db_session.flush()
    assert "staré nálezy" in orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    # newer Manažér directive → takes precedence
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="manazer",
        recipient="ai_agent",
        kind="return",
        content="Zameraj sa na scoping na firmu.",
        payload={"phase": "verifikacia", "manazer_fix_directive": True},
    )
    db_session.flush()
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert "pokynu Manažéra" in scope and "scoping na firmu" in scope and "staré nálezy" in scope
    assert scope.index("staré nálezy") < scope.index("scoping na firmu"), "the directive comes last and wins"


async def test_escalation_decision_card_guide_fix_routes_to_ai_agent(db_session, monkeypatch):
    # Deciding the verifikacia_fail escalation card with 'guide_fix' + a free-text instruction routes to the
    # AI-Agent fix loop (not a re-dispatch of the Auditor).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=orchestrator.AUDITOR_LOOP_MAX)
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["stále zlyháva"]))
    _stub_smoke(monkeypatch, acc=(False, "still failing", False))
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: None)  # plna auto-dispatch → no-op
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.status == "blocked" and state.block_reason == "decision_needed"
    # the operator picks guide_fix + types the fix instruction
    new_state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={
            "decision_key": "verifikacia_fail_next",
            "option_id": "guide_fix",
            "free_text": "Doplň negatívny test na write-under-read_only.",
        },
    )
    assert new_state.current_stage == "programovanie" and new_state.current_actor == "ai_agent"
    fix_tasks = [t for t in _tasks(db_session, version.id) if t.id not in {dt.id for dt in done_tasks}]
    assert len(fix_tasks) == 1 and fix_tasks[0].status == "todo"
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope is not None and "negatívny test" in scope


async def test_escalation_decision_card_hold_stays_blocked(db_session, monkeypatch):
    # Choosing 'hold' (no free text) leaves the build blocked — the operator can steer later.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=orchestrator.AUDITOR_LOOP_MAX)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["stále zlyháva"]))
    _stub_smoke(monkeypatch, acc=(False, "still failing", False))
    await orchestrator.run_dispatch(db_session, version.id)
    new_state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={"decision_key": "verifikacia_fail_next", "option_id": "hold"},
    )
    assert new_state.current_stage == "verifikacia" and new_state.status == "blocked"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


# ── CR-V2-055: re-judge on escalation — a fix directive invalidates a prior PASS ──────────────────────


def _rec_verdict(db_session, version_id, verdict):
    orchestrator._record_message(
        db_session,
        version_id=version_id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content=verdict,
        payload={"verdict": verdict, "phase": "verifikacia"},
    )
    db_session.flush()


async def test_pass_is_stale_after_a_fix_directive_until_re_judged(db_session):
    # CR-V2-055: a prior Auditor PASS can NO LONGER sign off once a fix is directed after it — a fresh
    # adversarial re-run must produce a new PASS. This makes "re-judge on escalation" a hard invariant.
    version, _ = _make_version(db_session)
    _seed_verifikacia(db_session, version.id)
    _rec_verdict(db_session, version.id, "PASS")
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    # an operator fix directive (Uprav / escalation Decision Card → manazer→ai_agent return) lands AFTER it
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="manazer",
        recipient="ai_agent",
        kind="return",
        content="Doplň chýbajúci negatívny test.",
        payload={"phase": "verifikacia", "manazer_fix_directive": True},
    )
    db_session.flush()
    # the PASS is now STALE — Hotovo is blocked until a fresh Auditor PASS
    assert orchestrator._verifikacia_passed(db_session, version.id) is False
    # a fresh Auditor re-run PASS re-opens Hotovo
    _rec_verdict(db_session, version.id, "PASS")
    assert orchestrator._verifikacia_passed(db_session, version.id) is True


async def test_uprav_at_verifikacia_makes_prior_pass_stale(db_session):
    # End-to-end with CR-V2-054: an 'Uprav' at Verifikácia (routes to the AI-Agent fix loop) invalidates the
    # prior PASS — Hotovo can't be signed off on the stale PASS.
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    state.status = "awaiting_manazer"
    db_session.flush()
    _rec_verdict(db_session, version.id, "PASS")
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    await orchestrator.apply_action(db_session, version_id=version.id, action="uprav", payload={"comment": "Oprav X."})
    assert orchestrator._verifikacia_passed(db_session, version.id) is False  # re-judge pending


# ── CR-V2-056: reality-anchored verified — a PASS binds the commit SHA + recomputes ───────────────────


async def test_pass_binds_verified_sha_and_recomputes(db_session, monkeypatch):
    # CR-V2-056: an autonomous PASS stamps verified_sha (HEAD at PASS time) into the verdict payload; then
    # version_verified RECOMPUTES — verified at that HEAD, un-verified once HEAD moves (the frozen-PASS fix).
    version, _ = _make_version(db_session, project_dial="po_kazdej_faze")
    _seed_verifikacia(db_session, version.id)
    monkeypatch.setattr(orchestrator, "_repo_head", lambda _root: "sha-at-pass")
    monkeypatch.setattr(orchestrator, "_git_tag_version", lambda *a, **k: None)  # no real git in tests
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    assert verdicts[-1].payload["verdict"] == "PASS"
    assert verdicts[-1].payload["verified_sha"] == "sha-at-pass"  # bound to the commit it verified
    # recompute against live HEAD: verified at the PASS commit, NOT verified once HEAD drifts past it
    assert orchestrator.version_verified(db_session, version.id, head="sha-at-pass") == (True, "sha_match")
    assert orchestrator.version_verified(db_session, version.id, head="moved-head") == (False, "sha_drift")


# ── CR-V2-058: deliberated Verifikácia-FAIL card + adversarial fix-critique ───────────────────────────
# Part A = a deliberated Decision Card on the FIRST FAIL (not only exhaustion). Part B = an independent
# fix-critic that pre-vets the Auditor's proposed_fix; the §2 invariant ("Spustiť pripravenú opravu" is only
# recommended when a POSITIVE critique exists) is enforced BY CONSTRUCTION inside _build_fix_consultation.


def _rec_fail_verdict(db, version_id, *, proposed_fix="Oprav X.", findings=("zlyhanie",)):
    """Record a canonical Verifikácia FAIL verdict (author=auditor→manazer) — the fix-scope + card source."""
    orchestrator._record_message(
        db,
        version_id=version_id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="FAIL",
        payload={"verdict": "FAIL", "phase": "verifikacia", "proposed_fix": proposed_fix, "findings": list(findings)},
    )
    db.flush()


def _rec_fix_critique(db, version_id, *, verdict, corrected_scope="", why="prečo"):
    """Record an append-only fix_critique note (author=auditor→manazer) exactly as _run_fix_critique would."""
    orchestrator._record_message(
        db,
        version_id=version_id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="notification",
        content=f"Preverenie — {verdict}",
        payload={
            "phase": "verifikacia",
            "fix_critique": {"verdict": verdict, "corrected_scope": corrected_scope, "why": why},
        },
    )
    db.flush()


def _one_recommended(consult):
    opts = consult.decisions[0].options
    return [o for o in opts if o.recommended]


# ── §9 THE deterministic safe-default gate — no positive critique ⇒ accept_fix NOT recommended ────────


def test_card_invariant_deterministic_safe_default(db_session):
    # THE §2 invariant, deterministically (NOT "the LLM always catches it"): the card-builder recommends
    # 'accept_fix' IFF a POSITIVE (accept/narrow) fix_critique is on record; a missing OR reject critique
    # falls back to 'guide' — and 'accept_fix' is not even offered (skrytá). Exactly ONE recommended always.
    for crit_verdict, expect_accept_recommended in [
        (None, False),  # NO critique (fail-open / engine-red skip / manual path) → guide, accept_fix hidden
        ("reject", False),  # a refuted fix → guide, accept_fix hidden
        ("accept", True),  # vetted → accept_fix offered + recommended
        ("narrow", True),  # vetted with tightened scope → accept_fix offered + recommended
    ]:
        version, _ = _make_version(db_session, project_dial="plna")
        state = _seed_verifikacia(db_session, version.id, iteration=1)
        _rec_fail_verdict(db_session, version.id, proposed_fix="pre-push hook", findings=["push gate neplatí"])
        if crit_verdict is not None:
            _rec_fix_critique(db_session, version.id, verdict=crit_verdict, corrected_scope="", why="dôvod")
        consult = orchestrator._build_fix_consultation(db_session, version.id, state)
        opt_ids = {o.id for o in consult.decisions[0].options}
        recommended = _one_recommended(consult)
        # exactly one recommended, ALWAYS (the builder self-asserts too)
        assert len(recommended) == 1, (crit_verdict, [o.id for o in recommended])
        if expect_accept_recommended:
            assert "accept_fix" in opt_ids and recommended[0].id == "accept_fix", crit_verdict
        else:
            assert "accept_fix" not in opt_ids, crit_verdict  # never a one-click un-vetted SPECIFIC scope
            # v4.0.12 (Tibor/Nazar lens): the recommended forward action is the non-expert one-click 'fix_it'
            # (route the Auditor's findings to the fixer + re-verify), NOT 'guide' (write a directive).
            assert recommended[0].id == "fix_it", crit_verdict
            assert "fix_it" in opt_ids and "guide" in opt_ids, crit_verdict
        # guide + hold are always present; source/key are the distinct verifikacia_fix pair
        assert {"guide", "hold"} <= opt_ids
        assert consult.source == "verifikacia_fix" and consult.decisions[0].key == "verifikacia_fix_next"


def test_card_builder_reject_surfaces_why_and_hides_accept(db_session):
    # A reject critique (the fake-boundary case): the card demotes accept_fix (hidden) and surfaces the
    # critic's WHY in the explanation so the Manažér sees why the Auditor's fix is untrustworthy.
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_fail_verdict(db_session, version.id, proposed_fix="pridaj pre-push hook", findings=["push gate"])
    _rec_fix_critique(
        db_session,
        version.id,
        verdict="reject",
        why="pre-push hook obíde full_auto agent cez --no-verify; koreň je default write_commit.",
    )
    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    assert "accept_fix" not in {o.id for o in consult.decisions[0].options}
    assert _one_recommended(consult)[0].id == "fix_it"  # v4.0.12: reject → still a non-expert one-click
    assert "--no-verify" in consult.decisions[0].explanation  # the critic's reason is on the card


# ── ICCINT-131: karta po engine override ──────────────────────────────────────────────────────────────
#
# Zmerané 14.09.2026 na NEX Inbox v1.5.0, 9. kolo opráv. Porovnanie ôsmej a deviatej karty, doslova
# z evidencie:
#
#   8. kolo   „Aplikácia je v poriadku — chyba je v jednej novej skúške. Nedozvie sa, kam sa má pozrieť…“
#   9. kolo   „FAIL“
#
# Deviate zlyhanie neprišlo od Audítora, ale od enginu (červené zostavenie projektu). Vtedy niet
# Audítorovej vety, ktorou by sa dala karta začať, a ``_latest_verifikacia_manager_lead`` vzala
# ``content`` verdiktu — ktorý je v tomto prípade doslova reťazec „FAIL“.
#
# Dôvod pritom BOL ZNÁMY a stál v technickom detaile tej istej karty. Do časti pre Manažéra sa
# nedostal — a tri ponúkané možnosti boli všetky nesprávne, lebo príčina nebola v kóde.


def _rec_engine_override_verdict(db, version_id, *, ci_detail="CI zlyhalo (postup CI, beh 34882715876, failure)"):
    """Zlyhanie, ktoré NEohlásil Auditor, ale engine — presne ako ho zapisuje ICCINT-64."""
    orchestrator._record_message(
        db,
        version_id=version_id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="FAIL",
        payload={
            "phase": "verifikacia",
            "verdict": "FAIL",
            "engine_override": "ci_red",
            "ci": ci_detail,
            "findings": [
                f"ENGINE OVERRIDE (ICCINT-64): {ci_detail} — verzia sa nedá vyhlásiť za overenú, "
                "kým sú kontroly projektu červené."
            ],
        },
    )
    db.flush()


def test_a_card_never_opens_with_a_verdict_token(db_session):
    """„FAIL“ nie je veta pre človeka. Karta ňou začínala vždy, keď zlyhanie ohlásil engine a nie
    Auditor — teda práve vtedy, keď Manažér najviac potrebuje vedieť, čo sa deje."""
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_engine_override_verdict(db_session, version.id)

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    explanation = consult.decisions[0].explanation

    prve_slovo = explanation.strip().split("\n", 1)[0].strip()
    assert prve_slovo.upper() not in ("FAIL", "PASS"), f"karta začína znakom verdiktu: {prve_slovo!r}"


def test_an_engine_override_card_says_the_cause_is_outside_the_code(db_session):
    """Príčina bola známa — stála v technickom detaile. Manažér ju v časti pre seba nevidel, a tak
    si vybral z troch možností, z ktorých ani jedna nemohla pomôcť."""
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_engine_override_verdict(db_session, version.id)

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    explanation = consult.decisions[0].explanation

    assert "zostavenie" in explanation.lower(), f"karta nepovie, že ide o zostavenie: {explanation[:200]}"
    assert "34882715876" in explanation, "karta nemenuje beh, v ktorom sa to dá pozrieť"
    assert "nie je v kóde" in explanation.lower() or "mimo kódu" in explanation.lower(), (
        f"karta nepovie, že príčina leží mimo kódu: {explanation[:300]}"
    )


def test_an_engine_override_card_offers_the_action_that_fits_its_cause(db_session):
    """R16 z NEX Inboxu: akcia sa ponúka tam, kde môže uspieť. Pri červenom zostavení je „nechaj to
    opraviť“ nesprávny nástroj — v kóde niet čo opravovať. Správna akcia existuje
    (``overit_bez_opravy``), len bola v pruhu, ktorý Manažér nemá dôvod hľadať."""
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_engine_override_verdict(db_session, version.id)

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    options = consult.decisions[0].options
    opt_ids = {o.id for o in options}

    assert "overit_bez_opravy" in opt_ids, f"chýba akcia, ktorá na túto príčinu sedí: {sorted(opt_ids)}"
    assert _one_recommended(consult)[0].id == "overit_bez_opravy", (
        "pri červenom zostavení je opakované overenie tá správna cesta, nie ďalšie kolo opráv"
    )
    assert len([o for o in options if o.recommended]) == 1


def test_a_bare_fail_verdict_without_an_engine_override_still_gets_a_sentence(db_session):
    """Prípad, ktorý stráž na znak verdiktu naozaj chráni — a ktorý mi prvá verzia skúšok minula.

    Pri engine override kartu aj tak vedie vlastná veta o zostavení, takže tá stráž tam nie je vidieť.
    Holý „FAIL“ však vie prísť aj od Auditora, ktorý plain zhrnutie nenapísal — a vtedy je jediné,
    čo medzi Manažérom a slovom „FAIL“ stojí, práve ona. Zmerané mutáciou: bez tejto skúšky stráž
    prešla aj vypnutá.
    """
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_fail_verdict(db_session, version.id)  # pomocník zapisuje content="FAIL", ako to robí engine

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    prve = consult.decisions[0].explanation.strip().split("\n", 1)[0].strip()

    assert prve.upper() != "FAIL", "karta začína holým znakom verdiktu aj bez engine override"
    assert len(prve.split()) >= 4, f"úvod karty nie je veta: {prve!r}"


def test_an_ordinary_auditor_fail_is_untouched(db_session):
    """Poistka, aby sa z opravy jednej vetvy nestala zmena všetkých. Bežné zlyhanie od Auditora má
    ponuku aj odporúčanie ako dovtedy — opakované overenie tam nemá čo robiť, kód JE pokazený."""
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_fail_verdict(db_session, version.id, proposed_fix="Oprav zaokrúhľovanie.", findings=["DPH sedí zle"])

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    opt_ids = {o.id for o in consult.decisions[0].options}

    assert "overit_bez_opravy" not in opt_ids
    assert _one_recommended(consult)[0].id == "fix_it"


@pytest.mark.asyncio
async def test_choosing_the_reverify_option_actually_reverifies(db_session, monkeypatch):
    """Voľba na karte musí robiť to, čo sľubuje. Bez vlastnej vetvy by prepadla do „usmerniť“ a
    poslala by AI Agentovi text „Znova over bez opravy“ ako POKYN NA OPRAVU — teda presne to kolo,
    ktorému sa mala vyhnúť. A karta by pritom vyzerala, že funguje."""
    version, _ = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_engine_override_verdict(db_session, version.id)
    state.current_stage = "programovanie"
    state.status = "blocked"
    state.block_reason = "decision_needed"
    db_session.flush()

    poslane = {}

    async def _nikdy_k_agentovi(db, st, *, comment, auto_dispatch=False):
        poslane["comment"] = comment
        return st

    monkeypatch.setattr(orchestrator, "_route_manazer_fix_to_ai_agent", _nikdy_k_agentovi)
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: None)

    consult = orchestrator._build_fix_consultation(db_session, version.id, state)
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="consultation",
        content=consult.intro,
        payload={"consultation": consult.model_dump(mode="json"), "phase": "verifikacia"},
    )
    db_session.flush()

    novy = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={
            "decision_key": "verifikacia_fix_next",
            "option_id": "overit_bez_opravy",
            "label": "Znova over bez opravy",
        },
    )

    assert not poslane, f"voľba skončila u AI Agenta ako pokyn na opravu: {poslane}"
    assert novy.current_stage == "verifikacia", "overenie sa nespustilo"
    assert novy.is_regate is True


# ── §9 corrected_scope precedence in the fix brief ────────────────────────────────────────────────────


def test_latest_fix_scope_prefers_corrected_scope(db_session):
    # A narrow critique's corrected_scope REPLACES the Auditor's raw proposed_fix in the fix brief (so the
    # materialized fix task carries the VETTED scope); a later manazer 'return' still wins (higher seq).
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=1)
    _rec_fail_verdict(db_session, version.id, proposed_fix="RAW_SCOPE", findings=["f"])
    _rec_fix_critique(db_session, version.id, verdict="narrow", corrected_scope="NARROWED_SCOPE", why="zúž")
    scope = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope is not None and "NARROWED_SCOPE" in scope and "RAW_SCOPE" not in scope
    # a subsequent manazer directive (return) takes precedence over the critic-corrected scope
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="manazer",
        recipient="ai_agent",
        kind="return",
        content="Použi default write_commit, nie hook.",
        payload={"phase": "verifikacia", "manazer_fix_directive": True},
    )
    db_session.flush()
    scope2 = orchestrator._latest_verifikacia_fix_scope(db_session, version.id)
    assert scope2 is not None and "write_commit" in scope2


def test_latest_fix_critique_ignores_stale_prior_round(db_session):
    # _latest_fix_critique returns the critique ONLY when it is NEWER than the latest FAIL verdict: a prior
    # round's critique that predates THIS round's verdict is stale → None (so the card safe-defaults to guide).
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=2)
    # round 1: verdict + a positive critique
    _rec_fail_verdict(db_session, version.id, proposed_fix="fix1", findings=["a"])
    _rec_fix_critique(db_session, version.id, verdict="accept", why="ok")
    assert (orchestrator._latest_fix_critique(db_session, version.id) or {}).get("verdict") == "accept"
    # round 2: a FRESH FAIL verdict with NO critique (fail-open) → the prior accept is now stale → None
    _rec_fail_verdict(db_session, version.id, proposed_fix="fix2", findings=["b"])
    assert orchestrator._latest_fix_critique(db_session, version.id) is None


# ── §9 the full autonomous FAIL flow with the critic (Part A + B end-to-end) ──────────────────────────


async def test_fail_with_positive_critique_recommends_accept_and_uses_corrected_scope(db_session, monkeypatch):
    # Autonomous new_version FAIL + green smoke → the critic fires (Part B). A 'narrow' critique → the card
    # OFFERS + recommends accept_fix, records the fix_critique (append-only, author=auditor), and the fix task
    # carries the CORRECTED scope (Part B read-precedence).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _, _, done_tasks = _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["DPH zle"], proposed_fix="RAW_FIX"))
    _stub_smoke(monkeypatch)  # green → NOT floored → critic runs
    cap = _stub_critique(monkeypatch, verdict="narrow", corrected_scope="ZÚŽENÝ_FIX", why="zúž na modul X")
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert cap.get("called") and cap.get("proposed_fix") == "RAW_FIX"  # the critic saw the Auditor's fix
    assert state.status == "blocked" and state.block_reason == "decision_needed"
    # the fix_critique is an append-only auditor→manazer note
    crit_notes = [m for m in _msgs(db_session, version.id) if m.payload and m.payload.get("fix_critique")]
    assert crit_notes and crit_notes[-1].author == "auditor" and crit_notes[-1].recipient == "manazer"
    assert crit_notes[-1].payload["fix_critique"]["verdict"] == "narrow"
    # the card recommends accept_fix (positive critique)
    consult = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"][-1].payload["consultation"]
    rec = [o for o in consult["decisions"][0]["options"] if o.get("recommended")]
    assert rec and rec[0]["id"] == "accept_fix"
    # the materialized fix task carries the CORRECTED scope, not the raw proposed_fix
    fix_task = [t for t in _tasks(db_session, version.id) if t.id not in {dt.id for dt in done_tasks}][0]
    assert "ZÚŽENÝ_FIX" in (fix_task.description or "")


async def test_fail_open_critic_parsefail_still_builds_card_with_guide(db_session, monkeypatch):
    # Fail-open (§5): the critic could not be parsed → NO fix_critique record → the card is STILL built (never
    # a return to a 'paused' one-click), with accept_fix hidden + guide recommended.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["behaviorálne zlyhanie"]))
    _stub_smoke(monkeypatch)  # green → critic runs
    _stub_critique(monkeypatch, verdict=None)  # fail-open: no critique returned
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert state.status == "blocked" and state.block_reason == "decision_needed"
    assert not [m for m in _msgs(db_session, version.id) if m.payload and m.payload.get("fix_critique")]
    consult = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"][-1].payload["consultation"]
    opts = consult["decisions"][0]["options"]
    assert "accept_fix" not in {o["id"] for o in opts}
    assert [o for o in opts if o.get("recommended")][0]["id"] == "fix_it"  # v4.0.12: non-expert one-click


async def test_critic_skipped_when_runtime_floor_red(db_session, monkeypatch):
    # D4: an engine-red FAIL (acceptance RAN + failed) is the mechanical truth — no proposed_fix to vet → the
    # critic is SKIPPED (no fix_critique record). The card is still built (guide recommended).
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["x"]))
    _stub_smoke(monkeypatch, acc=(False, "2 of 12 failed", False))  # red floor
    cap = _stub_critique(monkeypatch, verdict="accept")  # would recommend accept IF called — must NOT be called
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert not cap.get("called")  # critic skipped on the engine-red floor
    assert state.status == "blocked" and state.block_reason == "decision_needed"
    consult = [m for m in _msgs(db_session, version.id) if m.kind == "consultation"][-1].payload["consultation"]
    assert [o for o in consult["decisions"][0]["options"] if o.get("recommended")][0]["id"] == "fix_it"


async def test_fast_fix_fail_runs_no_critic_and_no_card(db_session, monkeypatch):
    # §6 D3: the fast_fix lane is UNCHANGED — no critic, no card, its bounded auto fix-loop just re-dispatches.
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0, flow_type="fast_fix")
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["x"]))
    _stub_smoke(monkeypatch)  # green — but fast_fix never runs the critic regardless
    cap = _stub_critique(monkeypatch, verdict="accept")
    _ban_deploy_calls(monkeypatch)
    state = await orchestrator.run_dispatch(db_session, version.id)
    assert not cap.get("called")  # fast_fix: no critic
    assert not [m for m in _msgs(db_session, version.id) if m.kind == "consultation"]  # no card
    assert state.current_stage == "programovanie" and state.iteration == 1


# ── §9 the decide loop on the verifikacia_fix card (accept_fix / guide / hold) ────────────────────────


async def _blocked_on_fix_card(db_session, monkeypatch, *, critique="accept"):
    """Drive an autonomous new_version FAIL to a verifikacia_fix Decision Card; return (version, project)."""
    version, project = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    _stub_auditor(monkeypatch, _verdict_fail(["zlyhanie"], proposed_fix="FIX"))
    _stub_smoke(monkeypatch)
    _stub_critique(monkeypatch, verdict=critique, why="ok")
    _ban_deploy_calls(monkeypatch)
    await orchestrator.run_dispatch(db_session, version.id)
    return version, project


async def test_decide_accept_fix_resumes_same_task_no_second_bump(db_session, monkeypatch):
    # D6: 'accept_fix' resumes the ALREADY-materialized fix task (no 2nd task, no 2nd iteration bump); the
    # build goes agent_working in Programovanie.
    version, project = await _blocked_on_fix_card(db_session, monkeypatch, critique="accept")
    before = _tasks(db_session, version.id)
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: setattr(st, "status", "agent_working"))
    state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={"decision_key": "verifikacia_fix_next", "option_id": "accept_fix"},
    )
    assert state.status == "agent_working" and state.current_stage == "programovanie"
    assert state.iteration == 1  # NO second bump
    assert len(_tasks(db_session, version.id)) == len(before)  # NO second fix task


async def test_decide_guide_routes_to_ai_agent(db_session, monkeypatch):
    # 'guide' with free text routes the operator's fix brief to the AI Agent (fixer) + resets the loop.
    version, project = await _blocked_on_fix_card(db_session, monkeypatch, critique="reject")
    state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={"decision_key": "verifikacia_fix_next", "option_id": "guide", "free_text": "Použi default X."},
    )
    assert state.current_stage == "programovanie" and state.current_actor == "ai_agent"
    assert state.iteration == 0  # human steer resets the bounded loop
    returns = [m for m in _msgs(db_session, version.id) if m.kind == "return" and m.stage == "verifikacia"]
    assert returns and returns[-1].author == "manazer" and returns[-1].recipient == "ai_agent"
    assert "default X" in returns[-1].content


async def test_decide_rejects_unoffered_accept_fix_on_guide_only_card(db_session, monkeypatch):
    # CR-V2-058 SECURITY (review must-fix): on a GUIDE-ONLY card (reject critique → accept_fix hidden BY
    # CONSTRUCTION), a FORGED/replayed decide POST with option_id=accept_fix must be REJECTED server-side —
    # the enforcement can't live only in card-build (FE hiding), else an API client one-clicks the UN-VETTED
    # fix (the exact footgun the CR exists to prevent).
    version, project = await _blocked_on_fix_card(db_session, monkeypatch, critique="reject")
    # if the guard is missing, _begin_dispatch would flip agent_working — prove it is NEVER reached.
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: setattr(st, "status", "agent_working"))
    with pytest.raises(orchestrator.OrchestratorError, match="Neponúknutá možnosť"):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="decide",
            payload={"decision_key": "verifikacia_fix_next", "option_id": "accept_fix"},
        )
    st = orchestrator._get_state(db_session, version.id)
    assert st.status == "blocked" and st.block_reason == "decision_needed"  # un-vetted fix did NOT dispatch


async def test_decide_hold_reblocks_without_dead_end(db_session, monkeypatch):
    # 'hold' re-blocks WITHOUT consuming the card — the card stays the action surface (no dead-end); a later
    # 'accept_fix' on the SAME card still works (the latest answer wins).
    version, project = await _blocked_on_fix_card(db_session, monkeypatch, critique="accept")
    state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={"decision_key": "verifikacia_fix_next", "option_id": "hold"},
    )
    assert state.status == "blocked" and state.block_reason == "decision_needed"  # still the action surface
    assert "decide" in orchestrator.determine_available_actions(state)  # the card is still resolvable
    # later: accept_fix on the SAME card resumes the fix
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: setattr(st, "status", "agent_working"))
    state = await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="decide",
        payload={"decision_key": "verifikacia_fix_next", "option_id": "accept_fix"},
    )
    assert state.status == "agent_working"


# ── §9 the critic directive covers the anti-patterns (permission model + hook/--no-verify) ────────────


def test_fix_critique_directive_covers_fake_boundary_antipatterns(db_session):
    version, _ = _make_version(db_session, project_dial="plna")
    verdict_msg = orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="FAIL",
        payload={"verdict": "FAIL", "phase": "verifikacia", "proposed_fix": "pre-push hook", "findings": ["push gate"]},
    )
    db_session.flush()
    brief = orchestrator._fix_critique_directive(db_session, version.id, verdict_msg=verdict_msg)
    # the fixer's permission model (else the critic catches a fake boundary only by luck)
    assert "bypassPermissions" in brief and "full_auto" in brief
    # the concrete anti-patterns
    assert "--no-verify" in brief and "hook" in brief
    assert "enforced-by-construction" in brief or "vynúten" in brief.lower()
    # refute, don't confirm — aimed at the CURE, and the Auditor's proposed_fix is in the brief
    assert "REFUTUJ" in brief and "pre-push hook" in brief
    # constrained to the FixCritique fence + fields
    assert "<<<TASK_PLAN_JSON>>>" in brief and "verdict" in brief and "corrected_scope" in brief


def test_verifikacia_directive_covers_fake_boundary_antipatterns(db_session):
    # CR-V2-059 (defense-in-depth): the Auditor's END verdict now carries the SAME fake-boundary rigor as the
    # fix-critic — so a fake IMPLEMENTED boundary (a pre-push hook the unattended full_auto agent skips via
    # --no-verify) is caught at the Auditor's PASS gate, not only by the critic at proposal time.
    version, _ = _make_version(db_session)
    brief = orchestrator._verifikacia_directive(db_session, version.id, flow_type="new_version")
    assert "bypassPermissions" in brief and "full_auto" in brief
    assert "--no-verify" in brief and "hook" in brief
    assert "ADVERSARIÁLNY BYPASS" in brief  # must test the bypass, not only the compliant negative path
    assert "FALOŠN" in brief  # a bypassable boundary is FALSE → FAIL


# ── ICCINT-64: the project's own CI is the second floor under a PASS ──────────


def _fake_ci(monkeypatch, *, status="completed", conclusion="success", rows=None):
    """Fake the ONE subprocess seam the CI floor uses — never `git`/`gh` themselves."""
    payload = rows if rows is not None else [{"status": status, "conclusion": conclusion, "databaseId": 42}]
    # ICCINT-70: the floor short-circuits on a project with no workflows, and these fixtures have no repo on
    # disk. Say the project HAS checks, so what is under test stays the verdict logic.
    monkeypatch.setattr(orchestrator, "_project_has_ci", lambda root: True)

    async def fake_step(cmd, timeout):
        if "config" in cmd:
            return 0, "https://github.com/rauschiccsk/nex-demo.git\n"
        return 0, json.dumps(payload)

    monkeypatch.setattr(orchestrator, "_run_publish_step", fake_step)


async def _pass_verdict(db_session, monkeypatch):
    version, project = _make_version(db_session, project_dial="po_kazdej_faze")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    state.status = "awaiting_manazer"
    db_session.flush()
    _seed_done_tasks(db_session, version, project, ["T1"])
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "deadbeefcafe")
    await orchestrator.apply_action(db_session, version_id=version.id, action="verdict", payload={"verdict": "PASS"})
    verdicts = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"]
    return verdicts[-1]


# ── ICCINT-70: the floor must WAIT for the run it just caused ────────────────


def _no_ci_waiting(monkeypatch):
    """Collapse the wait so the tests measure the LOGIC, not the clock."""
    monkeypatch.setattr(orchestrator, "CI_RUN_APPEAR_INTERVAL", 0)
    monkeypatch.setattr(orchestrator, "CI_RUN_FINISH_INTERVAL", 0)


def _ci_answers(monkeypatch, answers, *, has_ci=True):
    """Fake GitHub answering DIFFERENTLY each time it is asked — the whole point of ICCINT-70 is what
    happens between the first answer and the last. ``answers`` is a list of row-lists."""
    monkeypatch.setattr(orchestrator, "_project_has_ci", lambda root: has_ci)
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "deadbeefcafe")
    asked = []

    async def fake_step(cmd, timeout):
        if "config" in cmd:
            return 0, "https://github.com/rauschiccsk/nex-demo.git\n"
        asked.append(1)
        return 0, json.dumps(answers[min(len(asked) - 1, len(answers) - 1)])

    monkeypatch.setattr(orchestrator, "_run_publish_step", fake_step)
    return asked


@pytest.mark.asyncio
async def test_it_waits_for_a_run_that_has_not_registered_yet(monkeypatch):
    """The 12-millisecond bug, measured on 07.09.2026: the engine pushed at 03:09:29,960 and asked GitHub at
    03:09:29,972. The run appeared at 03:09:30 and FAILED ten minutes later — while the version had already
    passed as verified. Asking once cannot be right when we caused the push ourselves."""
    _no_ci_waiting(monkeypatch)
    asked = _ci_answers(
        monkeypatch,
        [[], [], [{"status": "completed", "conclusion": "failure", "databaseId": 42}]],
    )

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red", "beh, ktorý sa objavil o chvíľu neskôr, musí verziu zraziť"
    assert "42" in detail
    assert len(asked) >= 3, "engine sa musí spýtať znova, nie sa uspokojiť s prvým 'zatiaľ nič'"


@pytest.mark.asyncio
async def test_it_waits_for_a_run_that_is_still_in_flight(monkeypatch):
    """A queued run is not evidence of health. 0.1.7's run was still queued when the engine looked."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(
        monkeypatch,
        [
            [{"status": "queued", "conclusion": None, "databaseId": 42}],
            [{"status": "in_progress", "conclusion": None, "databaseId": 42}],
            [{"status": "completed", "conclusion": "failure", "databaseId": 42}],
        ],
    )

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red", "rozbehnutý beh sa musí dočkať konca, nie prejsť ako neznámy"
    assert "42" in detail


@pytest.mark.asyncio
async def test_a_project_without_workflows_is_not_waited_on(monkeypatch):
    """No workflow means nothing to wait FOR. Two minutes of delay on every verdict of a CI-less project
    would be pure cost, and the answer would still be the same ``unknown``."""
    _no_ci_waiting(monkeypatch)
    asked = _ci_answers(monkeypatch, [[]], has_ci=False)

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "unknown"
    assert "nemá nastavené kontroly" in detail
    assert asked == [], "GitHubu sa netreba pýtať na projekt, ktorý kontroly nemá"


@pytest.mark.asyncio
async def test_giving_up_on_a_run_that_never_appears_says_so_plainly(monkeypatch):
    """Genuine ignorance still passes — a gate that stops on ignorance gets routed around — but the record
    must say WHICH ignorance, so it can never be mistaken for 'the checks were green'."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(monkeypatch, [[]])

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "unknown"
    assert "neobjavil" in detail, "musí byť poznať, že sme čakali a nedočkali sa"


# ── ICCINT-129: ONE commit, SEVERAL workflows — the gate must read them all ──
#
# Measured on nex-inbox 14.09.2026. Every commit there triggers two workflows, ``CI`` and
# ``Release smoke gate``. The gate asked GitHub with ``--limit 1``, got whichever run had registered
# last, and judged the commit on that one alone:
#
#   5fb85a6   CI=failure   smoke=success   → picked smoke   → "CI zelené" → version declared DONE
#   06e5d0d   CI=failure   smoke=success   → picked CI      → "CI zlyhalo" → correctly blocked
#
# Same code, two commits apart, opposite outcome. A coin toss decided whether a red build shipped.
# One of the failing tests was guarding a badge that had silently vanished from the error queue —
# the gate looked straight past it.


def _run(workflow, conclusion, run_id, *, status="completed"):
    return {"status": status, "conclusion": conclusion, "databaseId": run_id, "workflowName": workflow}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "order",
    [
        pytest.param(("smoke_first"), id="green-run-listed-first"),
        pytest.param(("red_first"), id="red-run-listed-first"),
    ],
)
async def test_a_red_workflow_beside_a_green_one_is_red_in_either_order(monkeypatch, order):
    """BOTH orderings, because the bug WAS the ordering. GitHub does not promise which run comes back
    first, so a gate that judges by position is right only by luck — and on 5fb85a6 the luck ran out."""
    _no_ci_waiting(monkeypatch)
    red = _run("CI", "failure", 34869173177)
    green = _run("Release smoke gate", "success", 34869175048)
    rows = [green, red] if order == "smoke_first" else [red, green]
    _ci_answers(monkeypatch, [rows])

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red", "zlyhaný postup nesmie prejsť len preto, že ho GitHub vymenoval druhý"
    assert "34869173177" in detail, "hlásenie musí menovať beh, ktorý zlyhal"
    # NIE `"CI" in detail` — to slovo je v hlásení („CI zlyhalo…“) aj bez mena postupu, takže by
    # taká stráž nikdy nespadla. Zmerané: mutácia, ktorá meno postupu z hlásenia odstránila, ju prešla.
    assert "postup CI" in detail, "a POSTUP — inak sa cudzí postup vydáva za 'CI', ako 14.09.2026"


@pytest.mark.asyncio
async def test_a_finished_failure_does_not_wait_for_a_sibling_still_running(monkeypatch):
    """A completed failure is already the answer. Waiting for the other workflow would only delay a
    verdict that cannot change — and on a slow workflow it would time out into ``unknown``, which
    does NOT block. A red that decays into a pass is worse than no gate."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(
        monkeypatch,
        [[_run("CI", "failure", 11), _run("Release smoke gate", None, 12, status="in_progress")]],
    )

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red"
    assert "11" in detail


@pytest.mark.asyncio
async def test_a_skipped_workflow_beside_a_success_is_still_green(monkeypatch):
    """Guard against a regression THIS fix could introduce. While only one run was read, a
    ``skipped`` run was mostly invisible; reading them all makes it visible — and 'anything that is
    not success is red' would turn a workflow whose jobs were all skipped by their own conditions
    into a false alarm. A skipped run is not evidence of breakage."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(
        monkeypatch,
        [[_run("CI", "success", 21), _run("Deploy", "skipped", 22)]],
    )

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "green", f"preskočený postup nie je zlyhanie — {detail}"


@pytest.mark.asyncio
async def test_it_waits_for_every_workflow_to_finish_not_just_the_first(monkeypatch):
    """The second workflow is the one that fails here. If the gate stops waiting as soon as the run it
    happens to read first is complete, the failure lands after the verdict — which is exactly how a
    green gate and a red repository coexisted for three days."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(
        monkeypatch,
        [
            [_run("CI", "success", 31), _run("Release smoke gate", None, 32, status="queued")],
            [_run("CI", "success", 31), _run("Release smoke gate", None, 32, status="in_progress")],
            [_run("CI", "success", 31), _run("Release smoke gate", "failure", 32)],
        ],
    )

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red", "rozbehnutý druhý postup sa musí dočkať konca"
    assert "32" in detail


@pytest.mark.asyncio
async def test_a_run_without_a_workflow_name_still_reports_its_number(monkeypatch):
    """``workflowName`` is a field we ask for, not one we control. If GitHub ever omits it the gate
    must still name the run — a verdict nobody can trace back to a build is not a verdict."""
    _no_ci_waiting(monkeypatch)
    _ci_answers(monkeypatch, [[{"status": "completed", "conclusion": "failure", "databaseId": 77}]])

    state, detail = await orchestrator._ci_status_for_head(Path("/tmp/x"))

    assert state == "red"
    assert "77" in detail


@pytest.mark.asyncio
async def test_a_red_ci_floors_a_pass(db_session, monkeypatch):
    """The gap ICCINT-64 is about: nex-productcatalogs ran four days with red CI while the engine passed TWO
    versions as verified and one went to UAT. NEX Studio HAD this check in v1 and lost it when v2 moved deploy
    out of the pipeline — the function stayed in the file, called by nobody, so the code looked guarded."""
    _fake_ci(monkeypatch, conclusion="failure")

    last = await _pass_verdict(db_session, monkeypatch)

    assert last.payload["verdict"] == "FAIL", "červené CI musí zraziť PASS"
    assert last.content.startswith("Verifikácia neprešla pre kontroly projektu na GitHube")  # DEV-236
    assert last.payload.get("engine_override") == "ci_red"
    assert "42" in str(last.payload.get("ci")), "Manažér musí vidieť, ktorý beh padol"


@pytest.mark.asyncio
async def test_a_red_ci_floors_the_AUTONOMOUS_pass_too(db_session, monkeypatch):
    """The half-fix ICCINT-64 shipped as v4.13.0: the CI floor sat in ``apply_action`` — the MANUAL verdict —
    and the AUTONOMOUS round, which is how most versions actually pass, walked straight past it. 0.1.6 of
    nex-productcatalogs passed on 07.09.2026 with a verdict carrying no CI evidence at all. This drives the
    shared choke point the way the autonomous round does: the PASS is ALREADY recorded, then the settle runs."""
    _fake_ci(monkeypatch, conclusion="failure")
    # WITHOUT this the floor never even asks GitHub: _ci_status_for_head bails at an unresolvable HEAD and
    # returns ``unknown``, which by design never blocks — the test would then pass without testing anything.
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "deadbeefcafe")
    version, project = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="PASS",
        payload={"verdict": "PASS", "phase": "verifikacia"},
    )

    settled = await orchestrator._settle_verifikacia_verdict(db_session, state, verdict="PASS")

    assert settled.status != "awaiting_manazer", "červené CI nesmie pustiť ani autonómny PASS na podpis"
    last = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"][-1]
    assert last.payload.get("engine_override") == "ci_red"
    assert "42" in str(last.payload.get("ci")), "Manažér musí vidieť, ktorý beh padol"
    # The floor must land in the VERDICT, not just the state: the Hotovo gate reads the latest verdict payload,
    # so a PASS left standing would sign the version off however hard the settle blocks the state.
    assert orchestrator._verifikacia_passed(db_session, version.id) is False


@pytest.mark.asyncio
async def test_a_red_ci_stops_the_fast_fix_auto_sign_off(db_session, monkeypatch):
    """End-to-end down the path 0.1.6 actually took: fast_fix + plná dial, where a PASS auto-signs off to
    Hotovo with nobody watching and no Manažér ever sees the verdict. Red CI must end that run somewhere OTHER
    than Hotovo. (Measured: this one is held by the recorded override verdict — the sign-off gate reads the
    latest verdict — not by the round's branch. It is here because the auto-sign-off lane is the one where a
    silent Hotovo is actually reachable, so it needs its own guard rather than an argument about why it holds.)"""
    _fake_ci(monkeypatch, conclusion="failure")
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "deadbeefcafe")
    version, _ = _make_version(db_session, project_dial="plna")
    _seed_verifikacia(db_session, version.id, flow_type="fast_fix")
    _stub_auditor(monkeypatch, _verdict_pass())
    _stub_smoke(monkeypatch)
    _ban_deploy_calls(monkeypatch)

    state = await orchestrator.run_dispatch(db_session, version.id)

    assert state.current_stage != "done" and state.status != "done", "červené CI nesmie skončiť tichým Hotovo"
    assert orchestrator._verifikacia_passed(db_session, version.id) is False, "brána na Hotovo musí ostať zavretá"


@pytest.mark.asyncio
async def test_a_green_ci_lets_the_AUTONOMOUS_pass_through(db_session, monkeypatch):
    _fake_ci(monkeypatch, conclusion="success")
    # WITHOUT this the floor never even asks GitHub: _ci_status_for_head bails at an unresolvable HEAD and
    # returns ``unknown``, which by design never blocks — the test would then pass without testing anything.
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "deadbeefcafe")
    version, project = _make_version(db_session, project_dial="plna")
    state = _seed_verifikacia(db_session, version.id, iteration=0)
    _seed_done_tasks(db_session, version, project, ["T1"])
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="verifikacia",
        author="auditor",
        recipient="manazer",
        kind="verdict",
        content="PASS",
        payload={"verdict": "PASS", "phase": "verifikacia"},
    )

    settled = await orchestrator._settle_verifikacia_verdict(db_session, state, verdict="PASS")

    assert settled.status == "awaiting_manazer"
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
    notes = [m for m in _msgs(db_session, version.id) if m.kind == "notification" and "ci" in (m.payload or {})]
    assert notes, "zelené CI sa musí zapísať ako dôkaz — 0.1.6 nemala v protokole ani stopu po kontrole"
    assert "42" in str(notes[-1].payload["ci"]), "dôkaz musí menovať KTORÝ beh bol zelený, nie len že sa čosi zisťovalo"


@pytest.mark.asyncio
async def test_a_green_ci_lets_the_pass_through(db_session, monkeypatch):
    _fake_ci(monkeypatch, conclusion="success")

    last = await _pass_verdict(db_session, monkeypatch)

    assert last.payload["verdict"] == "PASS"  # DEV-236: the content is a sentence, the verdict is in the payload
    assert last.payload.get("engine_override") is None


@pytest.mark.asyncio
async def test_an_undeterminable_ci_never_blocks(db_session, monkeypatch):
    """Genuine ignorance still passes: a gate that stops on ignorance is one people learn to route around.

    ⚠️ ICCINT-70 changed what counts as ignorance. This test used to pass on the FIRST "no run yet" — which
    is what let a red 0.1.7 through, because right after our own push there is never a run yet. Now it only
    passes after the engine has waited the run out and STILL has nothing."""
    _no_ci_waiting(monkeypatch)
    _fake_ci(monkeypatch, rows=[])

    last = await _pass_verdict(db_session, monkeypatch)

    assert last.payload["verdict"] == "PASS"  # DEV-236: the content is a sentence, the verdict is in the payload
    assert last.payload.get("engine_override") is None


@pytest.mark.asyncio
async def test_a_ci_that_never_finishes_in_the_wait_leaves_the_version_waiting(db_session, monkeypatch):
    """A run still going after the wait used to pass „bez jeho výsledku“ — NEX Inbox 1.10.1 got Hotovo that way on
    23.10.2026 while its CI was failing. DEV-201 (Director: „Áno, súhlasím, implementuj DEV-201“): the PASS stands but
    does not count, the version waits for the run (tests/test_a_version_waits_for_its_ci.py) — and the record says so,
    never silent as for green."""
    _no_ci_waiting(monkeypatch)
    _fake_ci(monkeypatch, status="in_progress", conclusion=None)

    last = await _pass_verdict(db_session, monkeypatch)

    assert last.payload["verdict"] == "PASS"  # DEV-236: the content is a sentence, the verdict is in the payload
    assert orchestrator._verifikacia_passed(db_session, last.version_id) is False, (
        "beh, ktorý ešte beží, nič nepotvrdil"
    )
    # DEV-663: the wait is recorded once — the turn's announcement, or the hand-off to the watcher when there was none.
    notes = [m for m in _msgs(db_session, last.version_id) if (m.payload or {}).keys() & {"ci_pending", "ci_waiting"}]
    assert len(notes) == 1, "o kontrolách musí ostať zápis aj vtedy, keď sa výsledku zatiaľ nedočkáme — práve jeden"
    assert notes[0].content.startswith(("Čaká sa na kontroly projektu", "Kontroly projektu ešte bežia")), (
        "zápis musí povedať, že sa na výsledok čaká — nie mlčať ako pri zelenom"
    )


def test_the_remote_url_is_read_in_both_shapes():
    assert orchestrator._repo_full_from_remote("https://github.com/rauschiccsk/nex-demo.git") == "rauschiccsk/nex-demo"
    assert orchestrator._repo_full_from_remote("git@github.com:rauschiccsk/nex-demo.git") == "rauschiccsk/nex-demo"
    assert orchestrator._repo_full_from_remote("https://gitlab.com/x/y.git") is None
