"""DEV-1331 — Tester UAT says who answers a card that did not pass, and the cockpit keeps the writes its guard refused.

Director 01.01.2027: „Sprievodca bude musieť rozlíšiť, čo bude riešiť založením novej verzie a čo opravou kokpitu“. From
25.12.2026 Tester left 159 cards „Pre človeka“ without a reason and 33 „iné“ — whose they were to answer, Dedo decided
in the conversation. Now the agent gives a kind that says it (the app's test set, a person, the world outside the app,
the Tester's own tool), the runner records its own kinds on a card it could not finish, a state UAT cannot make and
Tester's own account file the ticket „Chýba príprava v UAT“ as missing data do, and every card keeps what the guard of
its browser refused.
"""

from __future__ import annotations

import asyncio

import pytest

from backend.config.settings import settings
from backend.db.models.skusac import (
    FAILED,
    HUMAN,
    REASON_ACCOUNT,
    REASON_COCKPIT,
    REASON_JUDGEMENT,
    REASON_OUTSIDE,
    REASON_STATE,
    REASON_STOPPED,
    REASON_TESTER,
    REASON_TIME,
    REASONS,
    STOPPED,
    TESTED,
    UNFINISHED,
    SkusacResult,
)
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import agent, browser, runner, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import FakeBrowser, _call, _card, _drive, _results, wired  # noqa: F401
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import EXPORT
from tests.test_DEV1002_skusac_leaves_the_environment_as_it_was import MANAGER_HOST
from tests.test_DEV1119_the_uat_ticket_names_the_version_tried import world  # noqa: F401 — used by name
from tests.test_DEV1270_one_preparation_ticket_per_installation_and_version import _issues, _section
from tests.test_DEV1299_tester_switches_its_own_language import _Proc

# --- what the agent says ---------------------------------------------------------------------------------------------

#: The kinds the split of „ine“ brought, as the agent writes them.
NEW_WORDS = {"posudenie": REASON_JUDGEMENT, "stav": REASON_STATE, "mimo": REASON_OUTSIDE, "tester": REASON_TESTER}


def test_the_agent_gives_a_kind_that_says_who_answers_the_card_and_no_other_any_more() -> None:
    _card_session, _browser, by_name = _card()
    enum = by_name["record_result"].input_schema["properties"]["reason"]["enum"]

    assert "ine" not in enum and set(NEW_WORDS) <= set(enum)
    for word, kind in NEW_WORDS.items():
        card, _browser, tools_ = _card()
        _call(tools_["record_result"], result="pre_cloveka", said="Prečo.", reason=word)
        assert (card.result.outcome, card.result.reason) == (HUMAN, kind), word
    card, _browser, tools_ = _card()
    with pytest.raises(ToolError, match="reason"):
        _call(tools_["record_result"], result="pre_cloveka", said="Iný dôvod.", reason="ine")
    assert card.result is None


def test_the_charter_and_the_tool_name_every_kind_the_agent_can_give_and_no_other() -> None:
    charter = runner.CHARTER.read_text(encoding="utf-8")
    _card_session, _browser, by_name = _card()
    description = by_name["record_result"].description

    for word in tools.REASONS:
        assert f"`{word}` — " in charter, word
        assert f"{word} = " in description, word
    assert "`ine`" not in charter and "ine = " not in description


def test_the_manazer_reads_every_kind_in_words_the_old_other_too() -> None:
    assert set(tools.REASON_SAID) == set(REASONS)


# --- the preparation ticket ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("reason", [REASON_STATE, REASON_ACCOUNT])
def test_a_state_uat_cannot_make_and_the_testers_account_file_the_preparation_ticket(world, reason) -> None:  # noqa: F811
    db, _customer, _v020, v030, run, fake = world
    row = SkusacResult(run_id=run.id, item=EXPORT, outcome=HUMAN, said="Výpadok NEX Managera sa v UAT navodiť nedá.")
    row.reason = reason
    db.add(row)
    db.flush()

    runner._into_uat(db, run.id, row, _section(EXPORT), v030.id)

    [issue] = _issues(fake)
    assert issue["name"] == "Chýba príprava v UAT — MÁGERSTAV, verzia 0.3.0"
    assert row.ticket == f"DEV-{issue['sequence_id']}"


# --- the kinds only the runner records -------------------------------------------------------------------------------


def test_a_card_out_of_its_time_is_recorded_so(wired, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "skusac_card_seconds", 1)
    wired.seen.mode = "slow"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert {(r.outcome, r.reason) for r in _results(wired.db, run.id).values()} == {(UNFINISHED, REASON_TIME)}


def test_a_card_past_the_runs_time_is_recorded_so(wired, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "skusac_run_seconds", -1)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert {(r.outcome, r.reason) for r in _results(wired.db, run.id).values()} == {(UNFINISHED, REASON_TIME)}


def test_a_session_that_ends_without_a_result_is_the_cockpits(wired) -> None:  # noqa: F811
    wired.seen.mode = "quiet"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert {(r.outcome, r.said, r.reason) for r in _results(wired.db, run.id).values()} == {
        (UNFINISHED, runner.NO_RESULT, REASON_COCKPIT)
    }


def test_a_card_whose_agent_container_cannot_be_prepared_is_the_cockpits(wired, monkeypatch) -> None:  # noqa: F811
    def unavailable(token):
        raise agent.AgentUnavailable("priečinok karty sa nedá pripraviť")

    monkeypatch.setattr(agent, "prepare_run_dir", unavailable)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    wired.db.refresh(run)
    assert run.status == FAILED
    [result] = _results(wired.db, run.id).values()
    assert (result.outcome, result.reason) == (UNFINISHED, REASON_COCKPIT)


def test_a_card_the_manazer_stopped_is_recorded_so(wired, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "skusac_card_seconds", 60)
    wired.seen.mode = "slow"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    async def go():
        runner.launch(run.id)
        for _ in range(200):
            if wired.seen.prompts:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        assert await runner.stop(run.id) is True
        for _ in range(100):
            if run.id not in runner._live:
                break
            await asyncio.sleep(0.05)

    asyncio.run(go())
    wired.db.refresh(run)
    assert run.status == STOPPED
    assert {(r.said, r.reason) for r in _results(wired.db, run.id).values()} == {(runner.STOPPED_CARD, REASON_STOPPED)}


# --- the writes the guard refused ------------------------------------------------------------------------------------


def test_the_fenced_browser_keeps_every_write_its_guard_refused() -> None:
    fenced = browser.FencedBrowser([MANAGER_HOST])

    async def steps() -> list[dict]:
        said = []
        for refused in (["POST /api/v1/modules"], [], ["PUT /api/v1/groups/7"]):
            fenced._proc = _Proc({"ok": True, **({"refused_writes": refused} if refused else {})})
            said.append(await fenced.step("click", selector="text=Uložiť"))
        return said

    asyncio.run(steps())

    assert fenced.refused_writes == ["POST /api/v1/modules", "PUT /api/v1/groups/7"]


class _GuardedBrowser(FakeBrowser):
    """A card's browser whose guard refused writes to the customer's NEX Manager — one of them twice."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.refused_writes = ["POST /api/v1/modules", "PUT /api/v1/groups/7", "POST /api/v1/modules"]


def test_a_cards_result_keeps_the_writes_the_guard_refused_each_once(wired, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(runner, "FencedBrowser", _GuardedBrowser)
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    found = _results(wired.db, run.id).values()
    assert {(r.outcome, tuple(r.refused)) for r in found} == {
        (TESTED, ("POST /api/v1/modules", "PUT /api/v1/groups/7"))
    }


def test_a_card_whose_guard_refused_nothing_keeps_nothing(wired) -> None:  # noqa: F811
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert {r.refused for r in _results(wired.db, run.id).values()} == {None}
