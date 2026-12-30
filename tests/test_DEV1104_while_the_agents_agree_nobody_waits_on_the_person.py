"""DEV-1104 — while the Staviteľ and Poradca agree on where the build stopped, the build is no stop and waits on nobody.

30.12.2026, NEX DualBook 0.8.3 in Príprava, the Director: „momentálne v projekte ide komunikácia agentov ale na hornej
lište je červený krížik, čo je také vystrašujúce a zmätúce, prosím zmeniť ikonu počas takej komunikácie na niečo, čo
hovorí o tom že agenti komunikujú“. The Staviteľ stopped (``blocked``), the agreement took the stop at once (DEV-540) —
and the strip „Rozpracované“, the board of Projekty and Riadiace centrum read the bare state: „zastavená“, counted in
„čaká na teba“, „Agent sa pýta“ in red, above the blue bar „Poradca posudzuje … Staviteľ a Poradca sa dohodnú sami“.

The standing and the state now say the agreement runs, read from the round the agreement bar reads
(:func:`agreement.assessing` — the same lookup as ``GET /pipeline/{version_id}/agreement``). Every stop the agreement
takes is walked: the cards, a question, a change of the database, the Špecifikácia, the plan.
"""

from __future__ import annotations

import pytest

from backend.api.routes.pipeline import _board
from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.services import agreement, orchestrator, standing
from tests.test_a_plan_that_changes_the_database_is_approved_by_the_agreement import _plan_closed
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401 — the fixture is used by name
    _owner,
    _question,
    _spec_closed,
    _state,
    _with_agreement,
    poradca,
)


def _cards(db, version) -> None:
    """The seed already stands on the cards of a consultation."""


def _asked(db, version) -> None:
    _question(db, version, "Má sa dobropis exportovať so zápornou sumou?")


def _schema(db, version) -> None:
    """DEV-701 — the Staviteľ stopped on a change of the database structure in Programovanie."""
    state = _state(db, version)
    state.current_stage, state.block_reason = "programovanie", "schema_approval"
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="question",
        content="Pridať stĺpec email do tabuľky users.",
    )
    db.flush()


#: Every stop the agreement takes (``agreement.subject_of``).
STOPS = {"cards": _cards, "question": _asked, "schema": _schema, "spec": _spec_closed, "plan": _plan_closed}


def _stopped(db, stop: str):
    version = _seed_consultation(db)
    STOPS[stop](db, version)
    return version


def _build_of(db, version):
    """The build as the strip „Rozpracované“ shows it."""
    [tab] = [t for t in standing.strip(db, _owner(db, version)) if t.version_id == version.id]
    return tab.build


def _waits_on_the_person(db, version) -> bool:
    return standing._waits_on_person(_build_of(db, version))


@pytest.mark.parametrize("stop", list(STOPS))
def test_without_the_agreement_the_stop_waits_on_the_person(db_session, poradca, stop):  # noqa: F811
    version = _stopped(db_session, stop)

    build = _build_of(db_session, version)

    assert build.agreement_running is False
    assert _waits_on_the_person(db_session, version)
    assert _board(db_session, version.id, limit=0).state.agreement_running is False


@pytest.mark.parametrize("stop", list(STOPS))
def test_while_the_agents_agree_the_build_says_so_and_waits_on_nobody(db_session, poradca, stop):  # noqa: F811
    version = _stopped(db_session, stop)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    assert record is not None and record.outcome == rows.ASKING

    build = _build_of(db_session, version)

    assert build.status in ("blocked", "awaiting_manazer")
    assert build.agreement_running is True
    assert not _waits_on_the_person(db_session, version)
    # Riadiace centrum reads the same: the state the board and every live frame send out.
    assert _board(db_session, version.id, limit=0).state.agreement_running is True


@pytest.mark.parametrize("outcome", [rows.MANAZER, rows.ESCALATED, rows.FAILED, rows.COCKPIT])
def test_once_the_round_leaves_the_stop_to_the_manazer_it_waits_on_him_again(
    db_session,
    poradca,  # noqa: F811
    outcome,
):
    version = _stopped(db_session, "question")
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    db_session.get(Agreement, record.id).outcome = outcome
    db_session.flush()

    build = _build_of(db_session, version)

    assert build.agreement_running is False
    assert _waits_on_the_person(db_session, version)
    assert _board(db_session, version.id, limit=0).state.agreement_running is False


def test_while_the_agents_agree_the_project_goes_with_the_work_not_before_the_waiting(db_session, poradca):  # noqa: F811
    """„Kde stojíme“ puts the projects waiting on a person first — a build the agents settle is not one of them."""
    agreeing = _stopped(db_session, "question")
    _with_agreement(db_session, agreeing)
    agreement.start_if_wanted(db_session, agreeing.id, poradca_problems=[])
    owner = _owner(db_session, agreeing)

    [project] = [p for p in standing.project_standing(db_session, owner) if p.open_versions]
    [build] = project.open_versions

    assert build.agreement_running is True
    assert standing._rank(project)[0] == standing._ORDER["agent_working"]
