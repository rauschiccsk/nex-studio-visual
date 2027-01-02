"""DEV-1385 — a card that takes Tester's own account the way into the app is found after it, and the way in is given
back; what Tester cannot give back goes to the vendor of NEX Studio Visual, not to the Manažér.

02.01.2027, Orthodox Register 0.4.0: to leave one approved member in the management, a card took Tester's person out
of it. The app let the account in no more; only a card that failed asked the way in again, so eight minutes later the
run ended „Tester sa do aplikácie nedostane“ with a ticket for the Manažér — after 46 of 103 cards. Director: „Súhlasím,
založ tiket a oprav“, and of the words: „…nepíšme, že karta je pre človeka, ale niečo také, že pre opravu v novej
verzii.“
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from backend.api.routes import skusac as skusac_routes
from backend.db.models.cockpit_fault import CockpitFault
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import (
    FAILED,
    HUMAN,
    REASON_COCKPIT,
    REASON_DATA,
    REASON_TESTER,
    SkusacResult,
    SkusacRun,
)
from backend.db.models.uat_check import BROKEN, TESTED, UatCheck, UatTicket
from backend.services.skusac import accounts, entry, runner, tools
from backend.services.uat_triage import RULE_TESTER_LIMIT
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    FakeBrowser,
    _drive,
    wired,
)
from tests.test_DEV981_skusac_results_in_uat_checks import plane  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import DETAIL, ISDOC

APP_NAME = "Faktúry"
#: What the app's launch page says to an account the management does not hold — a sentence without its full stop.
NOT_A_MEMBER = "Tvoje konto nie je schváleným členom vedenia"
GIVE_BACK_HEADING = runner.GIVE_BACK_TASK.split("\n", 1)[0]


class _Taking(FakeBrowser):
    """The app as Orthodox Register 0.4.0: Tester's person is let in until the agent of the card ``takes`` runs, and
    again once a turn that gives the way in back has run — when ``gives_back``."""

    person = ""
    locked = False
    takes: Optional[str] = None
    gives_back = True
    seen: object = None
    turns = 0

    async def step(self, op, **params):
        turns = len(_Taking.seen.prompts)
        if turns > _Taking.turns:  # the first step of an agent's turn
            _Taking.turns = turns
            prompt = _Taking.seen.prompts[-1].prompt
            if GIVE_BACK_HEADING in prompt:
                _Taking.locked = _Taking.locked and not _Taking.gives_back
            elif _Taking.takes and f"## Karta: {_Taking.takes}" in prompt:
                _Taking.locked = True
        self.refused_with = NOT_A_MEMBER if _Taking.locked and self.window == _Taking.person else None
        return await super().step(op, **params)


def _arrange(wired, monkeypatch, *, takes=DETAIL, gives_back=True, locked=False) -> str:  # noqa: F811
    """The run's person, locked out by the card *takes* (or from the start); returns its username."""
    person = accounts.for_project(wired.db.get(Project, wired.customer.project_id).slug).person.username
    _Taking.person, _Taking.locked, _Taking.takes, _Taking.gives_back = person, locked, takes, gives_back
    _Taking.seen, _Taking.turns = wired.seen, 0
    monkeypatch.setattr(runner, "FencedBrowser", _Taking)
    return person


def _run(wired, mode: str) -> SkusacRun:  # noqa: F811
    wired.seen.mode = mode
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)
    wired.db.refresh(run)
    return run


def _results(db, run) -> dict[str, SkusacResult]:
    return {r.item: r for r in db.execute(select(SkusacResult).where(SkusacResult.run_id == run.id)).scalars()}


def _why(person: str) -> str:
    return entry.TICKET_REFUSED.format(app=APP_NAME, username=person, said=NOT_A_MEMBER)


def _turns(wired) -> list[str]:  # noqa: F811
    """What each agent's turn of the run was: a card's title, or the turn that gives the way in back."""
    found = []
    for call in wired.seen.prompts:
        if GIVE_BACK_HEADING in call.prompt:
            found.append("give back")
        else:
            found.append(next(t for t in (DETAIL, ISDOC) if f"## Karta: {t}" in call.prompt))
    return found


def _faults(db) -> list[CockpitFault]:
    return list(db.execute(select(CockpitFault)).scalars())


# --- a card that takes the way in ----------------------------------------------------------------------------------


def test_a_card_that_takes_the_persons_way_in_is_followed_by_a_turn_that_gives_it_back(wired, monkeypatch) -> None:  # noqa: F811
    person = _arrange(wired, monkeypatch)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == [DETAIL, "give back", ISDOC], "the next card only once the way in is back"
    found = _results(wired.db, run)
    assert {item: r.outcome for item, r in found.items()} == {DETAIL: TESTED, ISDOC: TESTED}
    give_back = wired.seen.prompts[1].prompt
    assert f"Tvoje konto `user` ({person}) sa do aplikácie nedostane: {_why(person)}" in give_back
    assert runner.GIVE_BACK_AFTER.format(card=DETAIL, said="Detail sa otvoril aj s PDF.") in give_back
    assert wired.seen.prompts[1].charter == runner.CHARTER.read_text(encoding="utf-8")
    assert run.usage["output_tokens"] == 15, "the turn's tokens are the run's"
    assert "give back" not in found, "the turn is not a card: it has no result"
    assert _faults(wired.db) == []


def test_a_failed_card_that_took_the_way_in_is_for_a_new_cockpit(wired, monkeypatch, plane) -> None:  # noqa: F811
    person = _arrange(wired, monkeypatch)

    run = _run(wired, "result")  # every card's agent records „nefunguje“

    assert run.status == RUN_DONE
    found = _results(wired.db, run)
    taken = found[DETAIL]
    assert (taken.outcome, taken.reason) == (HUMAN, REASON_TESTER)
    assert taken.said.startswith(runner.TAKEN_IN_CARD.format(username=person, why=_why(person)))
    assert "PDF sa neotvorilo" in taken.said, "what Tester wrote of the card stays"
    assert found[ISDOC].outcome == BROKEN, "a card after the way in came back is the app's as ever"
    broken = wired.db.execute(select(UatCheck).where(UatCheck.item == DETAIL)).scalars().all()
    assert broken == [], "never a „Nefunguje“ of the app for the card that took the way in"
    names = [issue["name"] for issue in plane.issues.values()]
    assert [n for n in names if ISDOC in n] and not [n for n in names if DETAIL in n], "a ticket for ISDOC only"


def test_a_way_in_that_does_not_come_back_ends_the_run_with_the_fault_for_the_vendor(wired, monkeypatch, plane) -> None:  # noqa: F811
    person = _arrange(wired, monkeypatch, gives_back=False)

    run = _run(wired, "works")

    assert (run.status, run.error) == (
        FAILED,
        runner.TAKEN.format(card=DETAIL, username=person, why=_why(person)),
    )
    assert _turns(wired) == [DETAIL, "give back"], "no card after it — every one would meet the locked door"
    assert list(_results(wired.db, run)) == [DETAIL], "the card itself was tried and keeps its result"
    assert wired.db.execute(select(UatTicket).where(UatTicket.item == runner.ENTRY_ITEM)).scalars().all() == []
    assert plane.issues == {}, "the Manažér has nothing to do in the app"
    [fault] = _faults(wired.db)
    assert (fault.kind, fault.version_id, fault.customer_id) == (RULE_TESTER_LIMIT, wired.version.id, wired.customer.id)
    assert fault.title == f"Tester UAT: {runner.TAKEN_FAULT} — karta „{DETAIL}“"
    assert fault.body.startswith(f"{run.error}\n\nKarta: „{DETAIL}“ z návodu verzie 0.2.0\nNEX Studio Visual: ")
    assert fault.body.endswith("Čo Tester zapísal: Detail sa otvoril aj s PDF.")


def test_a_failed_card_whose_way_in_does_not_come_back_is_one_fault_for_the_vendor(wired, monkeypatch, plane) -> None:  # noqa: F811
    _arrange(wired, monkeypatch, gives_back=False)

    run = _run(wired, "result")

    assert run.status == FAILED
    assert _results(wired.db, run)[DETAIL].reason == REASON_TESTER
    [fault] = _faults(wired.db)
    assert fault.title == f"Tester UAT: {runner.TAKEN_FAULT} — karta „{DETAIL}“", "the sorting of the cards adds none"


def test_a_way_in_the_put_back_after_the_card_gives_back_needs_no_turn(wired, monkeypatch) -> None:  # noqa: F811
    """The way in is asked once what the card changed is put back (DEV-1289: the personal data of Tester's accounts)."""
    _arrange(wired, monkeypatch)

    def put_back(container, before, run_accounts):
        _Taking.locked = False
        return ""

    monkeypatch.setattr(runner.personal_state, "put_back", put_back)

    run = _run(wired, "works")

    assert run.status == RUN_DONE
    assert _turns(wired) == [DETAIL, ISDOC]


# --- a person locked out before the first card ---------------------------------------------------------------------


def test_a_person_locked_out_when_the_run_starts_is_given_the_way_in_back_first(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch, takes=None, locked=True)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == ["give back", DETAIL, ISDOC]
    assert runner.GIVE_BACK_BEFORE in wired.seen.prompts[0].prompt


def test_a_person_the_run_cannot_let_in_at_its_start_is_the_managers_closed_door(wired, monkeypatch, plane) -> None:  # noqa: F811
    person = _arrange(wired, monkeypatch, takes=None, locked=True, gives_back=False)

    run = _run(wired, "works")

    [link] = wired.db.execute(select(UatTicket).where(UatTicket.item == runner.ENTRY_ITEM)).scalars().all()
    closed = entry.CLOSED.format(why=_why(person))
    assert (run.status, run.error) == (
        FAILED,
        f"{closed} {runner.ENTRY_TICKET_SAID.format(identifier=link.plane_identifier)}",
    )
    assert _turns(wired) == ["give back"]
    assert _faults(wired.db) == [], "who took the way in is not known — it is no fault of a card"


# --- what the Manažér reads ----------------------------------------------------------------------------------------


def _read(outcome: str, reason: Optional[str]):
    row = {
        "id": "00000000-0000-0000-0000-000000000001",
        "item": DETAIL,
        "outcome": outcome,
        "said": "…",
        "has_screenshot": False,
        "steps": 1,
        "created_at": "2027-01-02T10:00:00Z",
        "reason": reason,
    }
    return skusac_routes._result_read(row)


def test_a_card_for_the_cockpit_is_not_a_card_for_a_person() -> None:
    assert [
        _read(HUMAN, REASON_TESTER).for_cockpit,
        _read(HUMAN, REASON_COCKPIT).for_cockpit,
        _read(HUMAN, REASON_DATA).for_cockpit,
        _read(BROKEN, None).for_cockpit,
    ] == [True, True, False, False]
    assert _read(HUMAN, REASON_TESTER).reason_said == "na opravu v novej verzii NEX Studio Visual"
    assert tools.REASON_SAID[REASON_TESTER] == "na opravu v novej verzii NEX Studio Visual"


def test_the_charter_tells_tester_to_give_its_account_the_way_in_back() -> None:
    charter = runner.CHARTER.read_text(encoding="utf-8")
    assert "**Prístup svojho konta si nevezmeš natrvalo.**" in charter
    assert "hneď\n  po skúške mu prístup správcom vráť" in charter
    assert "karta ide na opravu v novej verzii NEX Studio Visual" in charter
