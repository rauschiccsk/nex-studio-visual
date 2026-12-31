"""DEV-1288 — while a card put off holds what it changed in the app, every other card of the run is told what and till
when, so it puts itself off rather than writing down missing preparation.

31.12.2026, NEX Legal Watch 0.2.2 at ICC: „Nočná kontrola a varovania“ switched off both sources of regulations and was
put off till the night run; meanwhile „Predpis, ktorý sa nepodarilo posúdiť, je v chybách behu“ met „Nie je zapnutý
žiadny zdroj.“ and wrote down missing preparation in UAT.
"""

from __future__ import annotations

from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    FakeBrowser,
    _drive,
    wired,
)
from tests.test_DEV1088_skusac_comes_back_to_a_card_put_off import (  # noqa: F401 — the fixture is used by name
    _start,
    later,
)
from tests.test_uat_checks import DETAIL, ISDOC

HEADING = "## Čo drží odložená karta"


def test_another_card_is_told_what_the_card_put_off_holds_and_till_when(later) -> None:  # noqa: F811
    seen = later.seen.later
    run = _start(later)

    _drive(run.id)

    first, other, finishing = seen.prompts
    assert f"## Karta: {ISDOC}" in other
    held = runner.HELD_CARD.format(card=DETAIL, at="00:05", held="Server pošty (SMTP)")
    assert runner.HELD_TEXT.format(cards=held) in other
    assert "odlož ju nástrojom come_back na čas po návrate tej karty" in other
    # The card put off is never told it holds itself — before it is put off, nor when it is finished.
    assert HEADING not in first and HEADING not in finishing


AT = "2026-12-29T23:05:00+00:00"  # 00:05 on the local clock


def test_only_other_cards_that_hold_something_are_named() -> None:
    marks = [
        {"card": DETAIL, "at": AT, "check": "x", "settings": ["Server pošty (SMTP)", "Odosielateľ e-mailov"]},
        {"card": "Rozvrh o polnoci", "at": "2026-12-29T23:20:00+00:00", "check": "y", "settings": []},
        {"card": ISDOC, "at": AT, "check": "z", "settings": ["Jazyk"]},
    ]

    said = runner.held_text(marks, ISDOC)

    assert said == runner.HELD_TEXT.format(
        cards="- karta „{}“, vráti sa o 00:05: Server pošty (SMTP), Odosielateľ e-mailov".format(DETAIL)
    )


def test_a_run_with_no_card_holding_anything_says_nothing() -> None:
    assert runner.held_text([], ISDOC) == ""
    assert runner.held_text([{"card": DETAIL, "at": AT, "check": "x", "settings": []}], ISDOC) == ""
    assert runner.held_text([{"card": DETAIL, "at": AT, "check": "x", "settings": ["Jazyk"]}], DETAIL) == ""
