"""DEV-559 — Poradca agreeing with a plan that changes the database leaves the approval to the Manažér in a purple,
human sentence; the agreement does not try an approval only Ri may give.

30.11.2026 NEX DualBook 0.2.0, round 4 of its plan: Poradca „Návrh odporúčam schváliť“, the agreement tried the
approval, the cockpit refused it (only Ri approves the database) and the round ended red: „Odpoveď Poradcu sa nedala
použiť (Štruktúru databázy schvaľuje len Ri (SCHEMA_GOVERNANCE) …)“. The Director: „Nie je mi jasné … ako vlastne sa
vyriešilo.“ On the proposal: „Súhlasím“.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.db.models import agreement as rows
from backend.services import agreement, orchestrator, pipeline_publish
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _answered,
    _spec_closed,
    _state,
    _with_agreement,
    dispatched,
    poradca,
)

AGREES = "Návrh odporúčam schváliť. Audítor nemá nové nálezy.\n<dohoda>súhlas</dohoda>"
DISAGREES = "1. Chýba oprava dokladu.\n<dohoda>nesúhlas</dohoda>"


@pytest.fixture
def applied(monkeypatch):
    """The actions the agreement applies — recorded, never run here."""
    done: list[tuple[str, dict]] = []

    async def apply(db, version_id, action, payload, **_kw):
        done.append((action, payload))

    monkeypatch.setattr(pipeline_publish, "apply_and_publish", apply)
    return done


def _database(monkeypatch, changes: bool) -> None:
    found = SimpleNamespace(changes=["+ user_action_marks"]) if changes else None
    monkeypatch.setattr(orchestrator, "_schema_comparison", lambda db, version_id: found)


def _plan_closed(db, version) -> None:
    state = _state(db, version)
    state.current_stage, state.status, state.block_reason = "navrh", "awaiting_manazer", None
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="navrh",
        author="ai_agent",
        recipient="manazer",
        kind="gate_report",
        content="Plán stavby je hotový.",
    )
    db.flush()


async def _settled(db, version, answer: str):
    _with_agreement(db, version)
    record = agreement.start_if_wanted(db, version.id)
    assert record is not None
    await agreement.settle_in(db, _answered(db, record, answer))
    return db.get(rows.Agreement, record.id)


async def test_agreeing_with_a_plan_that_changes_the_database_leaves_the_approval_to_the_manazer(
    db_session,
    monkeypatch,
    poradca,  # noqa: F811
    applied,
):
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _database(monkeypatch, changes=True)

    record = await _settled(db_session, version, AGREES)

    assert (record.kind, record.outcome, record.reason) == (
        rows.KIND_PLAN,
        rows.MANAZER,
        agreement.SCHEMA_IS_THE_MANAZERS,
    )
    assert applied == [], "no approval only Ri may give is tried"
    assert agreement.current(db_session, version.id)["advice"] == "approve"
    topic = agreement.dialog(db_session, version.id)[-1]
    assert (topic["status"], topic["result"]) == ("manazer", agreement.SCHEMA_IS_THE_MANAZERS)


async def test_a_plan_without_a_database_change_is_approved_by_the_agreement(
    db_session,
    monkeypatch,
    poradca,  # noqa: F811
    applied,
):
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _database(monkeypatch, changes=False)

    record = await _settled(db_session, version, AGREES)

    assert record.outcome == rows.AGREED
    assert [action for action, _ in applied] == ["schvalit"]


async def test_disagreeing_still_returns_the_plan_whatever_it_does_to_the_database(
    db_session,
    monkeypatch,
    poradca,  # noqa: F811
    applied,
):
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _database(monkeypatch, changes=True)

    record = await _settled(db_session, version, DISAGREES)

    assert record.outcome == rows.RETURNED
    assert [action for action, _ in applied] == ["uprav"]


async def test_the_specification_is_approved_as_before(db_session, monkeypatch, poradca, applied):  # noqa: F811
    version = _seed_consultation(db_session)
    _spec_closed(db_session, version)
    _database(monkeypatch, changes=True)

    record = await _settled(db_session, version, AGREES)

    assert record.outcome == rows.AGREED
    assert [action for action, _ in applied] == ["approve_spec"]
