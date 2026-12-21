"""DEV-701 (was DEV-559) — Poradca agreeing with a plan that changes the database approves it by the agreement, as any
other plan; the engine writes the structure into the Knowledge Base.

30.11.2026 NEX DualBook 0.2.0 (DEV-559): the agreement tried an approval only Ri could give, and the round ended red;
the cockpit then left every such plan to the Manažér. 09.12.2026 the Director: „Chcem zmeniť pravidlo, ktoré hovorí, že
štruktúru databáz musí schváliť manažér. … Ak staviteľ a Poradca sa dohodnú, podľa nového pravidla netreba žiadať
schválenie od manažéra.“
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
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    assert record is not None
    await agreement.settle_in(db, _answered(db, record, answer))
    return db.get(rows.Agreement, record.id)


async def test_agreeing_with_a_plan_that_changes_the_database_approves_it_by_the_agreement(
    db_session,
    monkeypatch,
    poradca,  # noqa: F811
    applied,
):
    version = _seed_consultation(db_session)
    _plan_closed(db_session, version)
    _database(monkeypatch, changes=True)

    record = await _settled(db_session, version, AGREES)

    assert (record.kind, record.outcome) == (rows.KIND_PLAN, rows.AGREED)
    assert [action for action, _ in applied] == ["schvalit"]
    assert applied[0][1]["via"] == agreement.VIA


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
