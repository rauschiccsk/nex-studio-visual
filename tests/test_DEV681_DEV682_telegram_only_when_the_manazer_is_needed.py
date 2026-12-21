"""DEV-681, DEV-682 — the Telegram calls the Manažér only when the next step is his: not while Poradca assesses the
stop with the Staviteľ, not while GitHub runs the checks — and it does call him when either of them leaves it to him.

08.12.2026, 16:15–17:45 UTC, NEX Finance 0.2.0 and NEX DualBook 0.4.0: eleven nudges „si na rade“, six of them to a
screen with nothing to press — five stops Poradca settled within two minutes, one end of Programovanie the cockpit
waited on GitHub for and then stepped to Verifikácia by itself. When the checks ended and the step was his, nothing
came. Director: „Upravme Telegram hlásenia tak aby to hlásenie prišlo mne len ak skutočne je potrebné aby som išiel k
počítaču. … hlásenie potrebujem vtedy ak už daná úloha je hotová, napríklad dostanem hlásenie a potom ešte 10-15 minút
čakám na CI GitHub.“ — „Súhlasím, implementuj DEV-681 až DEV-684.“
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.pipeline import PipelineState
from backend.db.models.poradca import FAILED
from backend.db.models.projects import Project
from backend.services import agreement, build_reminders, notify, orchestrator, pipeline_runner
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401 — the fixtures
    CARDS_ANSWER,
    _answered,
    _owner,
    _question,
    _with_agreement,
    dispatched,
    poradca,
)

CHAT = "chat-manazer"


@pytest.fixture
def telegram(monkeypatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []

    async def send(message: str, chat_id: str) -> bool:
        sent.append((message, chat_id))
        return True

    monkeypatch.setattr(notify, "send_telegram", send)
    return sent


def _stop(db, **state) -> tuple:
    """A build stopped on cards; nobody has its board open, its owner has a Telegram."""
    version = _seed_consultation(db)
    _owner(db, version).telegram_chat_id = CHAT
    db.get(Project, version.project_id).name = f"P {uuid.uuid4().hex[:8]}"  # several builds in one test
    found = db.execute(select(PipelineState).where(PipelineState.version_id == version.id)).scalar_one()
    for name, value in state.items():
        setattr(found, name, value)
    db.flush()
    return version, found


# ── DEV-681: the stop Poradca assesses ───────────────────────────────────────────────────────────────────────────────


async def test_a_stop_without_the_agreement_tells_the_manazer_at_once(db_session, telegram):
    version, state = _stop(db_session)

    await pipeline_runner._maybe_notify(db_session, version.id, state)

    assert [chat for _, chat in telegram] == [CHAT]
    assert "si na rade" in telegram[0][0]


@pytest.mark.usefixtures("poradca")
async def test_a_stop_handed_to_poradca_tells_nobody_yet(db_session, telegram):
    version, state = _stop(db_session)
    _with_agreement(db_session, version)
    assert agreement.start_if_wanted(db_session, version.id, poradca_problems=[]).outcome == rows.ASKING

    await pipeline_runner._maybe_notify(db_session, version.id, state)

    assert telegram == []


@pytest.mark.usefixtures("poradca", "dispatched")
async def test_when_they_agree_the_build_goes_on_and_nobody_is_told(db_session, telegram):
    version, _ = _stop(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, CARDS_ANSWER))

    assert db_session.get(Agreement, record.id).outcome == rows.AGREED
    assert telegram == []


@pytest.mark.usefixtures("poradca", "dispatched")
async def test_a_decision_only_the_manazer_makes_tells_him_when_the_round_ends(db_session, telegram):
    version, _ = _stop(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Môžem zmazať staré faktúry zákazníka?")
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(
        db_session, _answered(db_session, record, "<manazer>mazanie — staré faktúry zákazníka.</manazer>")
    )

    assert db_session.get(Agreement, record.id).outcome == rows.MANAZER
    assert [chat for _, chat in telegram] == [CHAT]
    assert "si na rade" in telegram[0][0]


@pytest.mark.usefixtures("poradca", "dispatched")
async def test_an_answer_poradca_could_not_give_tells_the_manazer(db_session, telegram):
    version, _ = _stop(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, "", status=FAILED))

    assert db_session.get(Agreement, record.id).outcome == rows.FAILED
    assert [chat for _, chat in telegram] == [CHAT]


def test_only_the_outcomes_that_leave_the_stop_to_the_manazer_call_him():
    assert set(agreement.MANAZERS_TURN) == {rows.MANAZER, rows.ESCALATED, rows.FAILED}
    assert set(rows.OUTCOMES) - set(agreement.MANAZERS_TURN) == {rows.ASKING, rows.AGREED, rows.RETURNED, rows.COCKPIT}


# ── DEV-682: the checks on GitHub ────────────────────────────────────────────────────────────────────────────────────


async def test_a_build_waiting_for_its_checks_tells_nobody(db_session, telegram):
    version, state = _stop(
        db_session,
        status="awaiting_manazer",
        block_reason=None,
        current_stage="programovanie",
        ci_pending_since=datetime.now(timezone.utc),
    )

    await pipeline_runner._maybe_notify(db_session, version.id, state)

    assert telegram == []


@pytest.fixture
def checks_ended(db_session, monkeypatch):
    """The CI watcher's pass: GitHub finished the checks of the build ``ended`` holds; the step after them is
    ``stepped`` (True — the agreement stepped to Verifikácia by itself)."""
    ended: dict = {"state": None, "stepped": False}
    turns: list = []

    async def settle(db, *, on_message=None):
        ended["state"].ci_pending_since = None
        return [ended["state"]]

    async def step(db, version_id):
        return ended["stepped"]

    async def broadcast(*args, **kwargs):
        return None

    monkeypatch.setattr(orchestrator, "settle_ci_waits", settle)
    monkeypatch.setattr(agreement, "step_to_verification", step)
    monkeypatch.setattr(pipeline_runner, "_broadcast_state", broadcast)
    monkeypatch.setattr(pipeline_runner, "schedule_dispatch", lambda version_id, *a, **k: turns.append(version_id))
    ended["turns"] = turns
    return ended


def _end_of_programovanie(db) -> tuple:
    return _stop(
        db,
        status="awaiting_manazer",
        block_reason=None,
        current_stage="programovanie",
        ci_pending_since=datetime.now(timezone.utc) - timedelta(minutes=12),
    )


async def test_the_checks_ended_and_the_step_is_the_manazers_he_is_told_then(db_session, telegram, checks_ended):
    version, state = _end_of_programovanie(db_session)
    await pipeline_runner._maybe_notify(db_session, version.id, state)
    assert telegram == []  # the stop that began the wait
    checks_ended["state"] = state

    await pipeline_runner.settle_ci_waits(db_session)

    assert [chat for _, chat in telegram] == [CHAT]
    assert "si na rade" in telegram[0][0]


async def test_the_checks_ended_and_the_cockpit_goes_on_by_itself_nobody_is_told(db_session, telegram, checks_ended):
    _, state = _end_of_programovanie(db_session)
    checks_ended["state"], checks_ended["stepped"] = state, True

    await pipeline_runner.settle_ci_waits(db_session)

    assert telegram == []


async def test_the_checks_sent_the_build_back_to_work_nobody_is_told(db_session, telegram, checks_ended):
    version, state = _end_of_programovanie(db_session)
    checks_ended["state"] = state
    state.status = "agent_working"
    db_session.flush()

    await pipeline_runner.settle_ci_waits(db_session)

    assert telegram == [] and checks_ended["turns"] == [version.id]


# ── the reminder after days: the same rule ───────────────────────────────────────────────────────────────────────────


@pytest.mark.usefixtures("poradca")
async def test_the_reminder_skips_a_build_that_waits_for_its_checks_or_for_poradca(db_session):
    now = datetime.now(timezone.utc)
    long_ago = now - timedelta(days=30)
    sent: list[tuple[str, str]] = []

    async def send(message: str, chat_id: str) -> bool:
        sent.append((message, chat_id))
        return True

    on_github, _ = _stop(db_session, awaiting_director_since=long_ago, ci_pending_since=long_ago)
    with_poradca, _ = _stop(db_session, awaiting_director_since=long_ago)
    _with_agreement(db_session, with_poradca)
    agreement.start_if_wanted(db_session, with_poradca.id, poradca_problems=[])
    waiting, _ = _stop(db_session, awaiting_director_since=long_ago)

    await build_reminders.remind_once(db_session, now=now, send=send)

    reminded = {
        db_session.execute(select(PipelineState).where(PipelineState.version_id == v.id)).scalar_one().last_reminder_at
        is not None
        for v in (on_github, with_poradca)
    }
    assert reminded == {False}
    assert (
        db_session.execute(select(PipelineState).where(PipelineState.version_id == waiting.id))
        .scalar_one()
        .last_reminder_at
        == now
    )
