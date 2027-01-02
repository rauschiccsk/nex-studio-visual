"""DEV-1067 — Tester first gets into the app the way a person does; at a closed door it stops with one cause.

29.12.2026, Chat Desk 0.2.0 at Tibor's: the first run never got into the app — „Spustiť“ in NEX Manager ended on the
app's page „Aplikácia ešte nie je prepojená s NEX Managerom“ — and still went through all 59 cards in 45 minutes: 52
„Nefunguje“ and 52 tickets, one of them true. Director, approving the package 6.3.0: „Súhlasím“.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import FAILED, SkusacResult, SkusacRun
from backend.db.models.uat_check import UatCheck, UatTicket
from backend.services.skusac import accounts, entry, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    ACCOUNTS,
    APP,
    APP_HOST,
    MANAGER,
    PASSWORDS,
    FakeBrowser,
    _drive,
    wired,
)
from tests.test_DEV981_skusac_results_in_uat_checks import plane  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import DETAIL

NOT_LINKED = "Aplikácia ešte nie je prepojená s NEX Managerom. Povedz o tom správcovi aplikácie."
APP_NAME = "Faktúry"


def _run(wired, mode: str = "result") -> SkusacRun:  # noqa: F811
    wired.seen.mode = mode
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)
    wired.db.refresh(run)
    return run


def _results(db, run) -> list[SkusacResult]:
    return list(db.execute(select(SkusacResult).where(SkusacResult.run_id == run.id)).scalars())


def _entry_links(db) -> list[UatTicket]:
    return list(db.execute(select(UatTicket).where(UatTicket.item == runner.ENTRY_ITEM)).scalars())


def _why(wired) -> str:  # noqa: F811
    """Why the run's administrator is not let in — DEV-1126: the run's own account, of the project it tries."""
    said = "Aplikácia ešte nie je prepojená s NEX Managerom. Povedz o tom správcovi aplikácie"  # its own full stop off
    username = accounts.for_project(wired.db.get(Project, wired.customer.project_id).slug).admin.username
    return entry.TICKET_REFUSED.format(app=APP_NAME, username=username, said=said)


def _closed_sentence(wired) -> str:  # noqa: F811
    """The run's one cause, met before the first card."""
    return entry.CLOSED.format(why=_why(wired))


# --- a run at a closed door ----------------------------------------------------------------------------------------


def test_an_app_that_does_not_open_ends_the_run_with_one_cause_and_one_ticket(wired, plane) -> None:  # noqa: F811
    FakeBrowser.refused_with = NOT_LINKED

    run = _run(wired)

    [link] = _entry_links(wired.db)
    assert (run.status, run.error) == (
        FAILED,
        f"{_closed_sentence(wired)} {runner.ENTRY_TICKET_SAID.format(identifier=link.plane_identifier)}",
    )
    assert _results(wired.db, run) == [], "no card was tried, so no card has a result"
    assert wired.seen.prompts == [], "no card's agent ran"
    assert wired.db.execute(select(UatCheck)).scalars().all() == [], "no card is red"
    [issue] = plane.issues.values()
    assert issue["name"] == runner.ENTRY_TICKET_TITLE.format(customer="MÁGERSTAV", version="0.2.0")
    assert _closed_sentence(wired) in issue["description_html"]
    assert len(FakeBrowser.made) == 1 and FakeBrowser.made[0].closed, "one browser, the entry check's, closed"


def test_a_second_run_at_the_same_closed_door_files_no_second_ticket(wired, plane) -> None:  # noqa: F811
    FakeBrowser.refused_with = NOT_LINKED
    _run(wired)

    again = _run(wired)

    [link] = _entry_links(wired.db)
    assert (
        again.error == f"{_closed_sentence(wired)} {runner.ENTRY_TICKET_SEEN.format(identifier=link.plane_identifier)}"
    )
    assert len(plane.issues) == 1


def test_a_run_that_gets_in_closes_the_ticket_of_the_closed_door(wired, plane) -> None:  # noqa: F811
    FakeBrowser.refused_with = NOT_LINKED
    _run(wired)
    FakeBrowser.refused_with = None

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    [link] = _entry_links(wired.db)
    assert link.followed_at is not None
    [issue] = plane.issues.values()
    assert issue["state"] == "s-cancelled"
    [comment] = [c["comment_html"] for c in plane.comments[issue["id"]]]
    assert "Tester UAT sa do aplikácie u zákazníka MÁGERSTAV vo verzii 0.2.0 dostal " in comment
    assert len(_results(wired.db, run)) == 2, "and then it tried the cards"


def test_a_run_whose_manazer_is_gone_says_why_there_is_no_ticket(wired, plane) -> None:  # noqa: F811
    FakeBrowser.refused_with = NOT_LINKED
    wired.seen.mode = "result"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    run.started_by = None
    wired.db.flush()

    _drive(run.id)

    wired.db.refresh(run)
    assert run.error == f"{_closed_sentence(wired)} {runner.NO_MANAZER}"
    assert plane.issues == {}


class _ClosingBrowser(FakeBrowser):
    """The door is open for the run's entry check and closes before the first card's agent is done."""

    def __init__(self, hosts, run=None, guard=None, engine="chromium"):
        super().__init__(hosts, run, guard, engine)
        if len(FakeBrowser.made) > 1:
            self.refused_with = NOT_LINKED


def test_a_door_that_closes_during_the_run_stops_it_without_a_red_card(wired, plane, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(runner, "FencedBrowser", _ClosingBrowser)

    run = _run(wired)  # the card's agent records „nefunguje“ — and then the door is found closed

    [link] = _entry_links(wired.db)
    # DEV-1385 — met after a card, the sentence names the card.
    closed = entry.CLOSED_AFTER.format(card=DETAIL, why=_why(wired))
    assert (run.status, run.error) == (
        FAILED,
        f"{closed} {runner.ENTRY_TICKET_SAID.format(identifier=link.plane_identifier)}",
    )
    assert len(wired.seen.prompts) == 1, "the second card was not started"
    assert _results(wired.db, run) == [], "the card that met the closed door has no result"
    assert wired.db.execute(select(UatCheck)).scalars().all() == [], "and is not red"
    assert [i["name"] for i in plane.issues.values()] == [
        runner.ENTRY_TICKET_TITLE.format(customer="MÁGERSTAV", version="0.2.0")
    ], "no ticket „Nefunguje v UAT“ for the card"
    assert run.usage["output_tokens"] == 5, "what the card spent is still the run's"


def test_every_card_asks_the_way_in_after_it(wired) -> None:  # noqa: F811
    """DEV-1385 — a card that works asks too: asked after a failed card only, a card that took Tester's account the way
    in passed unseen (Orthodox Register 0.4.0, 02.01.2027). Director: „Súhlasím, založ tiket a oprav“."""
    run = _run(wired, "works")

    assert run.status == RUN_DONE
    _entry_browser, *cards = FakeBrowser.made
    launch = ("click", {"selector": f"#{entry.LAUNCH_BUTTON}"})
    assert [b.steps.count(launch) for b in cards] == [2, 2], "both accounts, after each of the two cards"


# --- the way in ----------------------------------------------------------------------------------------------------


DOOR_MANAGER = accounts.Door(MANAGER, dict(PASSWORDS))
DOOR_APP = accounts.Door(APP, dict(PASSWORDS))


def test_the_way_in_follows_how_the_app_signs_in() -> None:
    doors = [DOOR_MANAGER, DOOR_APP]
    assert entry.way("NEX Inbox", "nex-inbox", "token", doors, APP, MANAGER) == entry.Way(
        "NEX Inbox", APP, DOOR_MANAGER, "nex-inbox"
    )
    assert entry.way("Faktúry", "faktury", "password", doors, APP, MANAGER) == entry.Way("Faktúry", APP, DOOR_APP)
    assert entry.way("NEX Manager", "nex-manager", "token", [DOOR_MANAGER], MANAGER, MANAGER) == entry.Way(
        "NEX Manager", MANAGER, DOOR_MANAGER
    )
    assert entry.way("NEX Inbox", "nex-inbox", "token", [], APP, None).door is None


class _Scripted:
    """A browser whose answers a test writes: the sign-in, NEX Manager's launch request, the page after it and the
    template's „who is signed in“."""

    def __init__(self, *, signed_in=True, launch=None, landed=f"{APP}/", who=None, page="") -> None:
        self.signed_in, self.launch, self.landed, self.page = signed_in, launch or {"status": 200}, landed, page
        self.who = who
        self.window = None
        self.steps: list[tuple[str, dict]] = []

    def hide(self, *values) -> None:
        return None

    async def step(self, op, **params):
        self.steps.append((op, params))
        if op == "window":
            self.window = params["name"]
        if op == "wait" and params.get("state") == "detached":
            return {"ok": self.signed_in, "error": None if self.signed_in else "Timeout 10000ms exceeded."}
        if op == "read":
            return {"ok": True, "text": self.page} if params.get("selector") is None else {"ok": False}
        if op == "click" and params.get("selector") == f"#{entry.LAUNCH_BUTTON}":
            return {"ok": True, "url": self.landed}
        if op == "evaluate":
            expression = params["expression"]
            if "module-launch" in expression:
                return {"ok": True, "result": json.dumps(self.launch)}
            who = self.who or {"status": 200, "username": self.window, "host": APP_HOST}
            return {"ok": True, "result": json.dumps(who)}
        return {"ok": True, "url": MANAGER}


WAY = entry.Way(APP_NAME, APP, DOOR_MANAGER, "faktury")


def _closed(browser, way=WAY):
    import asyncio

    return asyncio.run(entry.closed(browser, way, ACCOUNTS))


def test_both_accounts_get_in_through_nex_manager() -> None:
    browser = _Scripted()

    assert _closed(browser) is None
    windows = [p["name"] for op, p in browser.steps if op == "window"]
    assert windows == ACCOUNTS.usernames, "the administrator and the person, each in a window of its own"
    assert [op for op, _ in browser.steps].count("click") == 2 * 2, "the sign-in's and the launch form's, twice"


def test_a_refused_sign_in_quotes_the_page() -> None:
    said = _closed(_Scripted(signed_in=False, page="Prihlásenie\n  Nesprávne meno alebo heslo."))

    why = entry.SIGN_IN_FAILED.format(
        where="NEX Managera zákazníka", username=ACCOUNTS.admin.username, said="Prihlásenie Nesprávne meno alebo heslo"
    )
    assert said == entry.CLOSED.format(why=why)


def test_nex_manager_that_will_not_launch_the_app_is_said_with_its_answer() -> None:
    launch = {"status": 403, "said": "Na spustenie tejto aplikácie nemáš oprávnenie."}

    said = _closed(_Scripted(launch=launch))

    why = entry.LAUNCH_REFUSED.format(
        app=APP_NAME, username=ACCOUNTS.admin.username, status=403, said=launch["said"].rstrip(".")
    )
    assert said == entry.CLOSED.format(why=why)


def test_a_page_in_front_of_the_app_is_quoted_whole() -> None:
    """Not the template's launch page — a proxy's answer, with no sentence of the app: the whole page is quoted."""
    said = _closed(_Scripted(landed=f"{APP}{entry.LAUNCH_PATH}", page="502 Bad Gateway"))

    why = entry.TICKET_REFUSED.format(app=APP_NAME, username=ACCOUNTS.admin.username, said="502 Bad Gateway")
    assert said == entry.CLOSED.format(why=why)


@pytest.mark.parametrize(
    "who",
    [
        {"status": 200, "username": ACCOUNTS.admin.username, "host": "uat-magerstav-manager.icc.sk"},  # NEX Manager's
        {"status": 401, "username": None, "host": APP_HOST},  # the app signed nobody in
        {"status": 200, "username": "niekto-iny", "host": APP_HOST},  # someone else
    ],
)
def test_in_means_the_app_itself_names_the_account(who) -> None:
    said = _closed(_Scripted(who=who))

    why = entry.NOT_IN.format(app=APP_NAME, username=ACCOUNTS.admin.username, host=who["host"], status=who["status"])
    assert said == entry.CLOSED.format(why=why)


def test_an_app_without_a_door_is_said_before_any_step() -> None:
    browser = _Scripted()

    assert _closed(browser, entry.Way(APP_NAME, APP, None, "faktury")) == entry.CLOSED.format(why=entry.NO_DOOR)
    assert browser.steps == []


def test_an_app_with_its_own_password_is_signed_in_to_and_asked_without_a_launch() -> None:
    browser = _Scripted()

    assert _closed(browser, entry.Way(APP_NAME, APP, DOOR_APP)) is None
    assert ("click", {"selector": f"#{entry.LAUNCH_BUTTON}"}) not in browser.steps
    assert [p["url"] for op, p in browser.steps if op == "open"] == [APP, APP]
