"""DEV-548 — the Staviteľ consults Poradca on every question, the cards of Verifikácia and Vizuál too; only a fixed list
of topics is the Manažér's, named on the card, and he approves what the two recommend.

29.11.2026, after cockpit 5.0.0: the agreement ran five times (NEX DualBook 0.2.0) and four times Poradca left the
question to the Manažér in the first round — a change of behaviour the Specification describes, a change of the
database structure; the cards of Verifikácia never went to Poradca. The Director: „Staviteľ každú otázku konzuľtuje s
poradcom. … V prípade, že sa jedná o otázku, ktorú musí schváliť Manažér budeme používať fialovú farbu, prosím vždy
uviesť krátko aj príčinu prečo danú otázku musí schváliť Manažér. Nech je tam tlačídlo "Schváliť".“
"""

from __future__ import annotations

import pytest

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.services import agreement
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _answered,
    _messages,
    _question,
    _spec_closed,
    _state,
    _with_agreement,
    dispatched,
    poradca,
)


def _source(db, version, source: str, options: list[dict] | None = None) -> None:
    message = _messages(db, version, kind="consultation")[-1]
    decisions = message.payload["consultation"]["decisions"]
    if options is not None:
        decisions = [{**decisions[0], "options": options}]
    message.payload = {"consultation": {**message.payload["consultation"], "source": source, "decisions": decisions}}
    db.flush()


@pytest.mark.parametrize("source", ["vizual_conflict", "verifikacia_fix", "verifikacia_fail"])
def test_the_cards_of_verifikacia_and_vizual_go_to_poradca_too(db_session, poradca, source):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _source(db_session, version, source)

    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert record is not None and record.kind == rows.KIND_CARDS and len(poradca) == 1


def test_the_topics_of_the_manazer_are_a_fixed_list_read_from_the_first_word():
    assert agreement.manazer_reason("peniaze — mení sa cena licencie") == ("peniaze", "Peniaze — mení sa cena licencie")
    assert agreement.manazer_reason("Prístupy: kto smie mazať záznamy")[0] == "pristupy"
    assert agreement.manazer_reason("pravidlá - zľava, ktorú Špecifikácia nemá")[0] == "pravidla"
    for not_his in ("Mení sa správanie zapísané v Špecifikácii", "Návrh mení štruktúru databázy", "", "—"):
        assert agreement.manazer_reason(not_his) is None, not_his


async def test_a_card_poradca_leaves_to_the_manazer_without_a_topic_of_the_list_he_decides_himself(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    answer = (
        '<posudok karta="1">\nvoľba: Voľba B1\nprečo: Lepšie.\npokyn: —\nmanažér: Mení sa správanie zo Špecifikácie\n'
        '</posudok>\n<posudok karta="2">\nvoľba: Voľba A2\nprečo: Stačí.\npokyn: —\nmanažér: peniaze — cena\n</posudok>'
    )

    await agreement.settle_in(db_session, _answered(db_session, record, answer))

    decided = [
        m.payload["consultation_decision"]["key"]
        for m in _messages(db_session, version, author="poradca", kind="answer")
    ]
    assert decided == ["d1"]
    done = db_session.get(Agreement, record.id)
    assert (done.outcome, done.reason) == (
        rows.MANAZER,
        agreement.CARDS_FOR_MANAZER.format(list="karta 2 (Peniaze — cena)"),
    )
    shown = agreement.current(db_session, version.id)
    assert [(p["number"], p["category"]) for p in shown["proposals"]] == [(1, None), (2, "peniaze")]


async def test_poradca_proposing_to_hold_a_verifikacia_card_leaves_it_to_the_manazer(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _source(
        db_session,
        version,
        "verifikacia_fix",
        options=[
            {"id": "fix_it", "label": "Nechaj to opraviť", "recommended": True},
            {"id": "hold", "label": "Zatiaľ podržať (rozhodnem neskôr)"},
        ],
    )
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(
        db_session,
        _answered(
            db_session,
            record,
            '<posudok karta="1">\nvoľba: Zatiaľ podržať (rozhodnem neskôr)\nprečo: Chyba kokpitu.\n'
            "pokyn: —\n</posudok>",
        ),
    )

    done = db_session.get(Agreement, record.id)
    assert (done.outcome, done.reason) == (
        rows.MANAZER,
        agreement.CARDS_FOR_MANAZER.format(list=f"karta 1 ({agreement.HOLD})"),
    )
    assert _messages(db_session, version, author="poradca", kind="answer") == [] and dispatched == []


async def test_a_question_left_to_the_manazer_needs_a_topic_of_the_list(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Môžem zmeniť štruktúru tabuľky faktúr?")
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, "<manazer>Mení štruktúru databázy.</manazer>"))

    done = db_session.get(Agreement, record.id)
    assert (done.outcome, done.reason) == (
        rows.FAILED,
        agreement.WITHOUT_TOPIC.format(why="Mení štruktúru databázy."),
    )
    assert dispatched == []


async def test_a_specification_left_to_the_manazer_without_a_topic_goes_by_poradcas_verdict(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
):
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _spec_closed(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(
        db_session,
        _answered(
            db_session,
            record,
            "Pokrýva zadanie.\n<manazer>Mení správanie zo Špecifikácie</manazer>\n<dohoda>súhlas</dohoda>",
        ),
    )

    assert db_session.get(Agreement, record.id).outcome == rows.AGREED
    assert _state(db_session, version).current_stage == "navrh"


def test_poradca_is_told_the_list_and_what_is_not_on_it():
    question = agreement.question_for(
        agreement.Subject(rows.KIND_QUESTION, 1, text="Smiem pridať stĺpec?", stage="programovanie"), 1, 5
    )

    for word in ("rozsah", "pravidla", "peniaze", "mazanie", "pristupy"):
        assert word in question
    assert "štruktúry databázy" in question


def test_both_charters_know_that_every_question_goes_to_poradca_and_the_list_of_the_manazer():
    from pathlib import Path

    templates = Path(__file__).resolve().parents[1] / "templates"
    builder = (templates / "ai-agent-charter.md").read_text(encoding="utf-8")
    advisor = (templates / "poradca-charter.md").read_text(encoding="utf-8")

    assert "aj karty Verifikácie a Vizuálu" in builder and "aj na karty Verifikácie a Vizuálu" in advisor
    for topic in agreement.MANAZER_CATEGORIES:
        assert f"`{topic}`" in advisor, topic
    # DEV-701 (09.12.2026, the Director: „Ak staviteľ a Poradca sa dohodnú, podľa nového pravidla netreba žiadať
    # schválenie od manažéra.“) — a change of the database structure is Poradca's to assess, not the Manažér's.
    assert "Zmenu štruktúry databázy posudzuješ ty" in advisor and "`<manazer>téma — prečo</manazer>`" in advisor
