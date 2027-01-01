"""DEV-1331 — after Tester UAT every card that did not pass goes into one of five groups by one rule, with why.

Director 01.01.2027: „Sprievodca bude musieť rozlíšiť, čo bude riešiť založením novej verzie a čo opravou kokpitu“.
The rule (:func:`backend.services.uat_triage.classify`) reads the facts of one card and nothing else — a test for each
group, for the order in which they are tried, for what is not sorted, and the run of NEX DualBook 0.9.1 at MÁGERSTAV
of 01.01.2027 as it would be sorted now.
"""

from __future__ import annotations

import pytest

from backend.db.models.skusac import (
    BROKEN,
    HUMAN,
    REASON_ACCOUNT,
    REASON_COCKPIT,
    REASON_CONNECTION,
    REASON_DATA,
    REASON_DEVICE,
    REASON_JUDGEMENT,
    REASON_OTHER,
    REASON_OUTSIDE,
    REASON_STATE,
    REASON_STOPPED,
    REASON_TESTER,
    REASON_TIME,
    TESTED,
    UNFINISHED,
)
from backend.db.models.uat_check import POSTPONED
from backend.services import uat_triage as T
from backend.services.uat_triage import CardFacts, classify

CARD = "Sprievodca prevedie uzávierkou DPH až po podanie"


def _facts(**given) -> CardFacts:
    return CardFacts(item=CARD, title=CARD, **given)


def _sorted(**given) -> tuple:
    verdict = classify(_facts(**given))
    return None if verdict is None else (verdict.group, verdict.rule, verdict.needs_agent)


# --- each group ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        # 1 — a fault of the app
        ({"record": BROKEN, "by_person": True, "note": "Tlačidlo nereaguje."}, (1, T.RULE_PERSON_BROKEN)),
        ({"record": BROKEN, "outcome": BROKEN, "said": "Chyba 500."}, (1, T.RULE_TESTER_BROKEN)),
        # 2 — missing preparation
        ({"outcome": HUMAN, "reason": REASON_DATA}, (2, T.RULE_PREPARATION)),
        ({"outcome": HUMAN, "reason": REASON_STATE}, (2, T.RULE_PREPARATION)),
        ({"outcome": HUMAN, "reason": REASON_ACCOUNT}, (2, T.RULE_PREPARATION)),
        # 3 — a person's test
        ({"outcome": HUMAN, "reason": REASON_JUDGEMENT}, (3, T.RULE_JUDGEMENT)),
        ({"outcome": HUMAN, "reason": REASON_DEVICE}, (3, T.RULE_DEVICE)),
        # 4 — outside the app
        ({"outcome": HUMAN, "reason": REASON_CONNECTION}, (4, T.RULE_CONNECTION)),
        ({"outcome": HUMAN, "reason": REASON_OUTSIDE}, (4, T.RULE_OUTSIDE)),
        ({"waiting": "čaká na NEX Manager 1.12.0 v UAT — teraz tam beží 1.11.2"}, (4, T.RULE_WAITS)),
        ({"record": POSTPONED, "by_person": True, "note": "Poštový server nie je nastavený."}, (4, T.RULE_POSTPONED)),
        # 5 — a fault of the cockpit
        ({"in_guide": False, "outcome": HUMAN, "reason": REASON_DATA}, (5, T.RULE_NOT_IN_GUIDE)),
        (
            {"outcome": HUMAN, "reason": REASON_DATA, "refused": ("PUT /api/v1/auth/me/language",)},
            (5, T.RULE_REFUSED_WRITE),
        ),
        ({"outcome": UNFINISHED, "reason": REASON_COCKPIT}, (5, T.RULE_COCKPIT_ERROR)),
        ({"outcome": HUMAN, "reason": REASON_COCKPIT}, (5, T.RULE_COCKPIT_ERROR)),
        ({"outcome": UNFINISHED, "reason": REASON_TIME}, (5, T.RULE_OUT_OF_TIME)),
        ({"outcome": HUMAN, "reason": REASON_TESTER}, (5, T.RULE_TESTER_LIMIT)),
    ],
)
def test_each_group_has_its_rule(given, expected) -> None:
    verdict = classify(_facts(**given))

    assert (verdict.group, verdict.rule) == expected
    assert verdict.why and not verdict.needs_agent
    assert verdict.why.endswith("."), "one sentence for the Manažér"


def test_the_why_of_a_wait_and_a_postponement_says_the_cards_own_reason() -> None:
    waits = classify(_facts(waiting="čaká na NEX Manager 1.12.0 v UAT — teraz tam beží 1.11.2"))
    postponed = classify(_facts(record=POSTPONED, by_person=True, note="Poštový server nie je nastavený."))

    assert waits.why == "Karta teraz čaká: čaká na NEX Manager 1.12.0 v UAT — teraz tam beží 1.11.2."
    assert postponed.why == "Skúšku odložil človek: Poštový server nie je nastavený."


# --- the order -------------------------------------------------------------------------------------------------------


def test_a_persons_nefunguje_is_the_apps_whatever_the_tester_met() -> None:
    assert _sorted(record=BROKEN, by_person=True, outcome=UNFINISHED, reason=REASON_TIME) == (
        1,
        T.RULE_PERSON_BROKEN,
        False,
    )


def test_a_write_the_guard_refused_is_the_cockpits_even_when_the_tester_found_the_app_broken() -> None:
    assert _sorted(record=BROKEN, outcome=BROKEN, refused=("POST /api/v1/modules",)) == (
        5,
        T.RULE_REFUSED_WRITE,
        False,
    )


def test_a_card_the_test_set_lacks_never_leaves_for_prod_by_a_wait_or_a_postponement() -> None:
    """Director 01.01.2027 on „Vyskúša sa v PROD“: only a card outside the app; one with missing preparation holds the
    acceptance — so missing preparation comes before the wait and the postponement."""
    assert _sorted(outcome=HUMAN, reason=REASON_DATA, record=POSTPONED, by_person=True, note="Neskôr.") == (
        2,
        T.RULE_PREPARATION,
        False,
    )
    assert _sorted(outcome=HUMAN, reason=REASON_STATE, waiting="čaká na deň 1. 2. 2027") == (
        2,
        T.RULE_PREPARATION,
        False,
    )


def test_a_person_test_comes_before_outside_the_app() -> None:
    assert _sorted(outcome=HUMAN, reason=REASON_DEVICE, record=POSTPONED, by_person=True, note="Neskôr.") == (
        3,
        T.RULE_DEVICE,
        False,
    )


def test_a_postponement_beats_an_old_result_the_agent_would_judge() -> None:
    assert _sorted(outcome=HUMAN, reason=REASON_OTHER, record=POSTPONED, by_person=True, note="Neskôr.") == (
        4,
        T.RULE_POSTPONED,
        False,
    )


# --- what is not sorted, and what the agent judges --------------------------------------------------------------------


@pytest.mark.parametrize(
    "given",
    [
        {"record": TESTED, "outcome": TESTED},
        {"record": TESTED, "by_person": True, "outcome": HUMAN, "reason": REASON_DATA},
        {"still_tried": True, "outcome": HUMAN, "reason": REASON_DATA},
        {},
        {"outcome": UNFINISHED, "reason": REASON_STOPPED},
    ],
    ids=["green", "a persons green", "the live run still tries it", "nothing found yet", "the run was stopped"],
)
def test_a_card_with_nothing_to_sort_gets_no_group(given) -> None:
    assert classify(_facts(**given)) is None


@pytest.mark.parametrize(
    "given",
    [
        {"outcome": HUMAN, "reason": REASON_OTHER},
        {"outcome": HUMAN, "reason": None},
        {"outcome": UNFINISHED, "reason": None},
    ],
    ids=["old other", "old for a person without a kind", "old unfinished without a kind"],
)
def test_an_old_result_without_a_kind_goes_to_the_agent(given) -> None:
    verdict = classify(_facts(**given))

    assert (verdict.group, verdict.rule, verdict.needs_agent) == (None, T.RULE_OLD_RESULT, True)


def test_the_agent_never_gets_a_broken_card() -> None:
    assert not classify(_facts(record=BROKEN, outcome=BROKEN, reason=None)).needs_agent
    assert not classify(_facts(outcome=BROKEN, reason=REASON_OTHER)).needs_agent


# --- the real run ----------------------------------------------------------------------------------------------------

#: NEX DualBook 0.9.1 at MÁGERSTAV s.r.o., the run of Tester UAT of 01.01.2027 02:26–02:42 (DEV-1326): ten cards — the
#: nine of 0.9.1 and one carried from 0.2.0. Six passed. Two could not be prepared — an earlier card of the same run had
#: filed the period of VAT their programs prepare in. The bank card in Hungarian and English could not switch Tester's
#: language — DEV-1299 lets it now, so a run tries it. The window card needs a real screen under the browser.
DUALBOOK_091 = [
    ("0.9.1: Kniha dokladu v uzávierke DPH sa nemení", {"record": TESTED, "outcome": TESTED}),
    ("0.9.1: Obrazovka DPH s viacerými uzávierkami obdobia", {"record": TESTED, "outcome": TESTED}),
    ("0.9.1: Záznam podania priznania a kontrolného výkazu", {"record": TESTED, "outcome": TESTED}),
    (
        "0.9.1: Sprievodca prevedie uzávierkou DPH až po podanie",
        {
            "outcome": HUMAN,
            "reason": REASON_DATA,
            "said": "Údaje karty sa nepodarilo pripraviť (program skuska/sprievodca_dph.py skončil chybou: Obdobie "
            "01/2027 už je podané …), preto ju Tester neskúšal.",
        },
    ),
    (
        "0.9.1: Opravný pokladničný doklad vráti peniaze správnym smerom",
        {
            "outcome": HUMAN,
            "reason": REASON_DATA,
            "said": "Údaje karty sa nepodarilo pripraviť (program skuska/xml_bez_nevyriesenych.py skončil chybou: "
            "Obdobie 01/2027 už je podané — karta sa v ňom skúšať nedá.), preto ju Tester neskúšal.",
        },
    ),
    ("0.9.1: Číselníky: kód a mazanie druhov, druhy skladového príjmu a výdaja", {"record": TESTED, "outcome": TESTED}),
    ("0.9.1: Sprievodca prevedie zápisom dodávateľskej faktúry", {"record": TESTED, "outcome": TESTED}),
    ("0.9.1: Sprievodca pozná práve otvorený doklad", {"record": TESTED, "outcome": TESTED}),
    # DEV-1299 — Tester switches its own account's language now: the card passes.
    ("0.9.1: Banka bez nových výpisov po maďarsky a po anglicky", {"record": TESTED, "outcome": TESTED}),
    (
        "0.2.0: Okno z NEX Managera si pamätá polohu a veľkosť",
        {
            "outcome": HUMAN,
            "reason": REASON_DEVICE,
            "said": "Polohu a veľkosť okna overí len prehliadač na skutočnej obrazovke — prehliadač Testera beží bez "
            "nej.",
        },
    ),
]


def test_nex_dualbook_091_at_magerstav_two_cards_go_to_a_new_version_and_one_to_a_person() -> None:
    sorted_ = {
        item: classify(CardFacts(item=item, title=item.split(": ", 1)[1], **given)) for item, given in DUALBOOK_091
    }

    groups = {item: (v.group, v.rule) for item, v in sorted_.items() if v is not None}
    assert groups == {
        "0.9.1: Sprievodca prevedie uzávierkou DPH až po podanie": (2, T.RULE_PREPARATION),
        "0.9.1: Opravný pokladničný doklad vráti peniaze správnym smerom": (2, T.RULE_PREPARATION),
        "0.2.0: Okno z NEX Managera si pamätá polohu a veľkosť": (3, T.RULE_DEVICE),
    }
    assert sum(1 for v in sorted_.values() if v is None) == 7, "the seven that passed are not sorted"
    assert not any(v.needs_agent for v in sorted_.values() if v is not None), "no card of a new run needs the agent"
