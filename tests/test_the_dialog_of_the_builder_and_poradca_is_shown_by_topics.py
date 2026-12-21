"""DEV-547 — Riadiace centrum shows the agreement of the Staviteľ and Poradca as topics with their rounds and the colour
each stands in.

Director 29.11.2026: „Vadí mi, že dialóg Staviteľa a Poradcu vôbec nie je pre človeka prehladne urobené. Má to byť
skutočne viditeľný dialóg - možno rozné farby by v tom pomohli. … ani nemusím prečítač presne text, ale už vidím, že
rádovo aká bola zmena“.
"""

from __future__ import annotations

from backend.db.models import agreement as rows
from backend.services import agreement
from tests.test_every_question_goes_to_poradca import _source  # noqa: F401
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    CARDS_ANSWER,
    _answered,
    _objection,
    _question,
    _spec_closed,
    _with_agreement,
    dispatched,
    poradca,
)


async def test_a_topic_goes_on_round_by_round_and_ends_in_its_colour(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    first = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    await agreement.settle_in(db_session, _answered(db_session, first, CARDS_ANSWER))
    state = db_session.query(agreement.PipelineState).filter_by(version_id=version.id).one()
    state.status, state.block_reason = "blocked", "decision_needed"
    _objection(db_session, version, objection="B1 nerieši dobropisy.")
    second = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    topics = agreement.dialog(db_session, version.id)

    assert len(topics) == 1
    topic = topics[0]
    assert (topic["kind"], topic["stage"], topic["status"], topic["result"]) == ("cards", "navrh", "poradca", None)
    assert topic["title"] == "Otázka 1? (a 1 ďalšie)"
    assert topic["seq"] == second.subject_seq, "the topic stands after the message its last round answers"
    assert [(t["round"], t["outcome"]) for t in topic["rounds"]] == [(1, rows.AGREED), (2, rows.ASKING)]
    first, again = topic["rounds"]
    # DEV-554: in a sentence for the Manažér; the whole text apart
    assert first["builder"] == "Otázka 1? Navrhujem: Voľba A1.\nOtázka 2? Navrhujem: Voľba A2."
    assert first["builder_detail"].startswith("Karta 1: Otázka 1? — navrhujem: Voľba A1")
    assert first["poradca"] == "Karta 1: Voľba B1\nKarta 2: Voľba A2"  # an answer without his sentence
    assert first["poradca_detail"].startswith("Posúdil som obe karty.\n\nKarta 1:\nvoľba: Voľba B1")
    assert "<posudok" not in first["poradca_detail"]
    assert again["builder"].startswith("Nesúhlasím s návrhom Poradcu: B1 nerieši dobropisy.")
    assert "(nesúhlasím s tvojím návrhom: B1 nerieši dobropisy.)" in again["builder_detail"]
    assert second.round == 2


async def test_a_new_topic_starts_with_round_one_and_each_ends_in_its_own_colour(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Má sa dobropis exportovať?\nDruhý riadok.")
    asked = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    await agreement.settle_in(db_session, _answered(db_session, asked, "<manazer>peniaze — cena dobropisu</manazer>"))
    _spec_closed(db_session, version)
    spec = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    await agreement.settle_in(db_session, _answered(db_session, spec, "1. Chýba X.\n<dohoda>nesúhlas</dohoda>"))

    topics = agreement.dialog(db_session, version.id)

    assert [(t["kind"], t["title"], t["status"]) for t in topics] == [
        ("question", "Má sa dobropis exportovať?", "manazer"),
        ("spec", "Špecifikácia", "stavitel"),
    ]
    reason = agreement.MANAZER_ONLY.format(why="Peniaze — cena dobropisu")
    assert (topics[0]["rounds"][0]["reason"], topics[0]["result"]) == (reason, reason)
    assert topics[0]["rounds"][0]["poradca"] == "Toto rozhoduje Manažér — Peniaze — cena dobropisu"
    spec = topics[1]["rounds"][0]
    assert (spec["builder"], spec["poradca"], spec["poradca_detail"]) == (
        agreement.CLOSED_WORDS["spec"],
        "1. Chýba X.",  # DEV-556: his own words, never „vraciam body“ — the result line says it went back
        "1. Chýba X.",
    )
    assert topics[1]["result"] == agreement.RETURNED_RESULT


def test_without_the_agreement_there_is_no_dialog(db_session):
    assert agreement.dialog(db_session, _seed_consultation(db_session).id) == []


def test_a_long_word_is_cut_where_the_conversation_carries_the_rest():
    assert agreement._short("x" * (agreement.DIALOG_TEXT_MAX + 50)).endswith("…")
    assert len(agreement._short("x" * (agreement.DIALOG_TEXT_MAX + 50))) == agreement.DIALOG_TEXT_MAX


def test_riadiace_centrum_reads_the_dialog(db_session, poradca):  # noqa: F811
    from backend.api.routes.pipeline import router
    from tests.test_the_builder_and_poradca_agree_by_themselves import _client, _owner

    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    shown = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline").get(
        f"/api/v1/pipeline/{version.id}/agreement/dialog"
    )

    assert shown.status_code == 200
    assert [(t["kind"], t["status"], len(t["rounds"])) for t in shown.json()] == [("cards", "poradca", 1)]


# ── DEV-554: the words of the dialog ──────────────────────────────────────────────────────────────────────────────


async def test_poradcas_sentence_for_the_manazer_is_what_the_dialog_says(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    said = "Súhlasím s druhou voľbou. Prvá by pokazila export dobropisov."
    await agreement.settle_in(
        db_session, _answered(db_session, record, f"<pre-manazera>\n{said}\n</pre-manazera>\n{CARDS_ANSWER}")
    )

    turn = agreement.dialog(db_session, version.id)[0]["rounds"][0]

    assert turn["poradca"] == said
    assert said not in turn["poradca_detail"] and "pre-manazera" not in turn["poradca_detail"]
    assert said not in agreement.plain(f"<pre-manazera>{said}</pre-manazera> Pre Staviteľa."), (
        "the Staviteľ reads his part"
    )


async def test_an_agreed_topic_ends_in_a_sentence_of_what_comes_of_it(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    await agreement.settle_in(db_session, _answered(db_session, record, CARDS_ANSWER))

    topic = agreement.dialog(db_session, version.id)[0]

    assert (topic["status"], topic["result"]) == ("agreed", "Dohodli sa — pokračuje sa podľa návrhu Poradcu.")


def test_the_staviteľs_question_is_said_by_its_first_paragraph_without_code():
    from types import SimpleNamespace

    message = SimpleNamespace(
        content="Môžem zjednodušiť `export.py`?\n\nPodrobnosti: funkcia `build_rows` na riadku 40…"
    )

    assert agreement._builder_words(message, rows.KIND_QUESTION, 1) == "Môžem zjednodušiť?"
    assert agreement._builder_words(message, rows.KIND_SPEC, 2).startswith("Zapracoval som tvoje body.")


def test_poradca_is_asked_for_the_sentence_in_every_round():
    for subject in (
        agreement.Subject(rows.KIND_QUESTION, 1, text="Smiem?", stage="programovanie"),
        agreement.Subject(rows.KIND_PLAN, 1, text="", stage="navrh"),
        agreement.Subject(rows.KIND_CARDS, 1, consultation={"decisions": []}, stage="navrh"),
    ):
        assert agreement.question_for(subject, 1, 5).endswith(agreement.HUMAN_HINT), subject.kind
    assert (
        "<pre-manazera>" in agreement.HUMAN_HINT and "bez ciest k súborom, kódu, čísiel riadkov" in agreement.HUMAN_HINT
    )


def test_the_charters_ask_for_human_words():
    from pathlib import Path

    templates = Path(__file__).resolve().parents[1] / "templates"
    advisor = " ".join((templates / "poradca-charter.md").read_text(encoding="utf-8").split())
    builder = " ".join((templates / "ai-agent-charter.md").read_text(encoding="utf-8").split())

    assert "každú odpoveď v dohode začni blokom `<pre-manazera>`" in advisor
    assert "**Otázku Poradcovi aj námietku začni jednou vetou pre Manažéra (DEV-554)**" in builder
