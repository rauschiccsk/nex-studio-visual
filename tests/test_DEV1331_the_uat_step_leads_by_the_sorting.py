"""DEV-1331 — the journey's UAT step leads by the sorting of the cards after Tester UAT: before a run it says to run
Tester, while one runs that there is nothing to do, after it one sentence counting the cards per group with the one
first step, and „akceptuj“ once nothing holds the acceptance (:mod:`backend.services.uat_next_step`,
:func:`backend.services.journeys.derive`, :func:`backend.services.journeys.view_of`).

Director 01.01.2027: „Založím projekt, kokpit pekne vedie ma až do UAT testov. Potom však podľa výsledkov testov ja
neviem ako pokračovať.“
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from backend.db.models.customers import Customer
from backend.db.models.journeys import KIND_CHANGE_APP, Journey
from backend.db.models.skusac import (
    HUMAN,
    REASON_DATA,
    REASON_JUDGEMENT,
    REASON_TIME,
    RUNNING,
    UNFINISHED,
    SkusacResult,
)
from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.uat_check import TESTED
from backend.services import journeys, uat_next_step
from backend.services.journeys import WAITS_AGENT, WAITS_MANAZER, Facts, derive
from backend.services.uat_next_step import (
    RUN_ENDED,
    RUN_LIVE,
    RUN_NONE,
    STEP_AGENT,
    STEP_CONFIRM,
    STEP_NEW_VERSION,
    STEP_OUTSIDE,
    STEP_PERSON,
    Standing,
    StandingCard,
)
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    ARRIVED,
    DETAIL,
    EXPORT,
    ISDOC,
    _deployed,
)
from tests.test_DEV1325_a_removed_card_is_not_carried import _world
from tests.test_DEV1331_the_latest_run_is_sorted import _record, _run

ON_UAT = Facts(
    kind=KIND_CHANGE_APP,
    project_slug="nex-finance",
    project_name="NEX Finance",
    version_id=None,
    version_number="0.3.0",
    version_status="done",
    stage="done",
    build_status="done",
    uat_deployed=True,
)
AT = Standing(customer="MÁGERSTAV", version_number="0.3.0", run=RUN_ENDED, ready=False)


def _on_uat() -> Facts:
    import uuid

    return replace(ON_UAT, version_id=uuid.uuid4())


def _card(title, group, step, *tickets, version="0.3.0") -> StandingCard:
    return StandingCard(title=title, group=group, step=step, tickets=tickets, version_number=version)


# ── the sentence of the UAT step ─────────────────────────────────────────────────────────────────────────────────────


def test_without_the_sorting_the_uat_step_says_what_it_said() -> None:
    assert derive(_on_uat()).sentence.startswith("Na záložke UAT spusti Testera UAT — vyskúša karty verzie sám")


def test_before_any_run_the_uat_step_says_to_run_tester_at_the_customer() -> None:
    view = derive(_on_uat(), replace(AT, run=RUN_NONE))

    assert view.sentence == (
        "Na záložke UAT spusti Testera UAT u zákazníka MÁGERSTAV — vyskúša karty verzie 0.3.0 sám a pri každej, ktorá "
        "neprejde, povie prečo a čo ďalej."
    )
    assert (view.current, view.waits, view.target.path) == ("uat", WAITS_MANAZER, "/uat")


def test_while_a_run_is_live_there_is_nothing_to_do() -> None:
    view = derive(_on_uat(), replace(AT, run=RUN_LIVE, cards=(_card(EXPORT, 3, STEP_PERSON),)))

    assert view.sentence == (
        "Tester UAT práve skúša karty verzie 0.3.0 u zákazníka MÁGERSTAV. Nemusíš nič robiť — ozvem sa, keď skončí."
    )
    assert (view.waits, view.target.path) == (WAITS_AGENT, "/uat")


def test_when_nothing_holds_the_acceptance_the_step_says_accept() -> None:
    view = derive(_on_uat(), replace(AT, ready=True))

    assert view.sentence == (
        "Všetky karty verzie 0.3.0 u zákazníka MÁGERSTAV sú vyskúšané — akceptuj verziu tlačidlom „Akceptovať“."
    )
    assert (view.current, view.waits) == ("uat", WAITS_MANAZER)


def test_after_a_run_one_sentence_counts_the_cards_per_group_and_names_the_first_step() -> None:
    cards = (
        _card("Export do CSV", 1, STEP_NEW_VERSION, "DEV-11"),
        _card("Detail faktúry", 3, STEP_PERSON, version="0.2.0"),
        _card("Import z banky", 4, STEP_OUTSIDE),
        _card("Tlač", 5, STEP_PERSON),
        _card("Zoznam", 2, STEP_NEW_VERSION, "DEV-12"),
        _card("Hľadanie", None, STEP_AGENT),
    )

    view = derive(_on_uat(), replace(AT, cards=cards))

    assert view.sentence == (
        "Po Testerovi UAT u zákazníka MÁGERSTAV: skúška pre človeka 1, chyba NEX Studio Visual 1, mimo aplikácie 1, "
        "chyba aplikácie 1, chýba príprava 1, posudzuje agent 1. Začni kartou „Detail faktúry“ z verzie 0.2.0: "
        "vyskúšaj ju podľa jej krokov a zapíš „Vyskúšané“ alebo „Nefunguje“."
    )
    assert (view.waits, view.target.path) == (WAITS_MANAZER, "/uat")


# ── the order of the first step ──────────────────────────────────────────────────────────────────────────────────────


def _first(*cards, untried=()) -> str:
    sentence, _idle = uat_next_step.standing_sentence(replace(AT, cards=cards, untried=untried))
    return sentence.split(". ", 1)[1]


def test_cards_left_untried_are_a_new_run_first_since_a_new_run_sorts_every_card_anew() -> None:
    assert _first(_card("A", None, STEP_CONFIRM), untried=("B",)) == (
        "Začni tým, že spustíš Testera UAT znova — nevyskúšané karty vyskúša a všetky zaradí nanovo."
    )


def test_the_agents_verdict_is_confirmed_before_any_other_step() -> None:
    assert _first(_card("A", 3, STEP_PERSON), _card("B", 4, STEP_CONFIRM)) == (
        "Začni kartou „B“: potvrď skupinu, ktorú navrhol agent, alebo vyber inú."
    )


def test_a_persons_test_comes_before_a_card_the_cockpit_left_for_a_person() -> None:
    assert _first(_card("Tlač", 5, STEP_PERSON), _card("Vzhľad", 3, STEP_PERSON)).startswith("Začni kartou „Vzhľad“")


def test_a_persons_test_comes_before_the_cards_outside_the_app() -> None:
    assert _first(_card("Banka", 4, STEP_OUTSIDE), _card("Tlač", 5, STEP_PERSON)).startswith("Začni kartou „Tlač“")


def test_the_cards_outside_the_app_come_before_the_new_version() -> None:
    assert _first(_card("Export", 1, STEP_NEW_VERSION, "DEV-1"), _card("Banka", 4, STEP_OUTSIDE)) == (
        "Začni kartou „Banka“: rozhodni alebo nastav, čo treba u zákazníka — alebo ju označ „Vyskúša sa v PROD“ a "
        "napíš prečo."
    )


def test_the_new_version_comes_last_with_every_ticket_once() -> None:
    assert _first(
        _card("Export", 1, STEP_NEW_VERSION, "DEV-1"),
        _card("Zoznam", 2, STEP_NEW_VERSION, "DEV-2"),
        _card("Detail", 2, STEP_NEW_VERSION, "DEV-2"),
    ) == ("Založ novú verziu s tiketmi DEV-1, DEV-2 — tlačidlo je pri kartách na stránke UAT.")


def test_a_fault_of_the_app_without_its_ticket_is_the_ticket_first() -> None:
    assert _first(_card("Zoznam", 2, STEP_NEW_VERSION, "DEV-2"), _card("Export", 1, STEP_NEW_VERSION)) == (
        "Začni kartou „Export“: priprav tiket „Nefunguje v UAT“ — chybu opraví nová verzia."
    )


def test_only_the_agent_left_means_nothing_to_do() -> None:
    view = derive(_on_uat(), replace(AT, cards=(_card("Hľadanie", None, STEP_AGENT),)))

    assert view.sentence.endswith(
        "Agent ešte posudzuje karty, ktoré Tester nezaradil. Nemusíš nič robiť — ozvem sa, keď skončí."
    )
    assert view.waits == WAITS_AGENT


# ── the journey reads the sorting of the customer the UAT step leads to ──────────────────────────────────────────────


@pytest.fixture
def on_uat(project):  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    _, _root, owner, *_rest = project
    journey = Journey(user_id=owner.id, kind=KIND_CHANGE_APP, project_id=v030.project_id, version_id=v030.id)
    db.add(journey)
    db.flush()
    return db, customer, v020, v030, journey


def test_the_journey_counts_the_groups_of_the_latest_run(on_uat) -> None:
    db, customer, v020, v030, journey = on_uat
    run = _run(
        db,
        customer,
        v030,
        [(EXPORT, HUMAN, REASON_DATA), (DETAIL, UNFINISHED, REASON_TIME), (ISDOC, SKUSAC_TESTED, None)],
    )
    tried = db.query(SkusacResult).filter_by(run_id=run.id, item=ISDOC).one()
    _record(db, customer, v020, ISDOC, TESTED, result=tried.id)

    view = journeys.view_of(db, journey)

    assert view.sentence == (
        "Po Testerovi UAT u zákazníka MÁGERSTAV: chyba NEX Studio Visual 1, chýba príprava 1. Začni kartou "
        f"„{DETAIL}“ z verzie 0.2.0: vyskúšaj ju podľa jej krokov a zapíš „Vyskúšané“ alebo „Nefunguje“."
    )
    assert (view.current, view.waits, view.target.path) == ("uat", WAITS_MANAZER, "/uat")


def test_the_journey_says_tester_runs_while_its_run_is_live(on_uat) -> None:
    db, customer, _v020, v030, journey = on_uat
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_JUDGEMENT), (DETAIL, None, None)], status=RUNNING)

    view = journeys.view_of(db, journey)

    assert view.sentence.startswith("Tester UAT práve skúša karty verzie 0.3.0 u zákazníka MÁGERSTAV.")
    assert view.waits == WAITS_AGENT


def test_the_journey_leads_to_the_first_customer_of_the_uat_page_whose_uat_runs_the_version(on_uat) -> None:
    """The UAT page lists the customers newest first and opens the first not accepted — the journey leads there too."""
    db, customer, _v020, v030, journey = on_uat
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)])
    newer = Customer(project_id=customer.project_id, name="ICC s.r.o.", slug="icc", created_at=ARRIVED)
    elsewhere = Customer(
        project_id=customer.project_id, name="TIBOR", slug="tibor", created_at=ARRIVED + timedelta(days=1)
    )
    db.add_all([newer, elsewhere])
    db.flush()
    customer.created_at = ARRIVED - timedelta(days=30)
    _deployed(db, newer, "0.3.0", ARRIVED + timedelta(hours=2))
    _deployed(db, elsewhere, "0.1.1", ARRIVED + timedelta(hours=2))

    view = journeys.view_of(db, journey)

    assert view.sentence.startswith("Na záložke UAT spusti Testera UAT u zákazníka ICC s.r.o."), (
        "TIBOR is newer, but its UAT does not run 0.3.0"
    )
