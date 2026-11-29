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
    first = agreement.start_if_wanted(db_session, version.id)
    await agreement.settle_in(db_session, _answered(db_session, first, CARDS_ANSWER))
    state = db_session.query(agreement.PipelineState).filter_by(version_id=version.id).one()
    state.status, state.block_reason = "blocked", "decision_needed"
    _objection(db_session, version, objection="B1 nerieši dobropisy.")
    second = agreement.start_if_wanted(db_session, version.id)

    topics = agreement.dialog(db_session, version.id)

    assert len(topics) == 1
    topic = topics[0]
    assert (topic["kind"], topic["stage"], topic["status"]) == ("cards", "navrh", "poradca")
    assert topic["title"] == "Otázka 1? (a 1 ďalšie)"
    assert [(t["round"], t["outcome"]) for t in topic["rounds"]] == [(1, rows.AGREED), (2, rows.ASKING)]
    assert topic["rounds"][0]["builder"].startswith("Karta 1: Otázka 1? — navrhujem: Voľba A1")
    assert "A1 by rozbila export." in topic["rounds"][0]["poradca"]
    assert "(nesúhlasím s tvojím návrhom: B1 nerieši dobropisy.)" in topic["rounds"][1]["builder"]
    assert second.round == 2


async def test_a_new_topic_starts_with_round_one_and_each_ends_in_its_own_colour(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _question(db_session, version, "Má sa dobropis exportovať?\nDruhý riadok.")
    asked = agreement.start_if_wanted(db_session, version.id)
    await agreement.settle_in(db_session, _answered(db_session, asked, "<manazer>peniaze — cena dobropisu</manazer>"))
    _spec_closed(db_session, version)
    spec = agreement.start_if_wanted(db_session, version.id)
    await agreement.settle_in(db_session, _answered(db_session, spec, "1. Chýba X.\n<dohoda>nesúhlas</dohoda>"))

    topics = agreement.dialog(db_session, version.id)

    assert [(t["kind"], t["title"], t["status"]) for t in topics] == [
        ("question", "Má sa dobropis exportovať?", "manazer"),
        ("spec", "Špecifikácia", "stavitel"),
    ]
    assert topics[0]["rounds"][0]["reason"] == agreement.MANAZER_ONLY.format(why="Peniaze — cena dobropisu")
    assert topics[1]["rounds"][0]["poradca"] == "1. Chýba X."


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
    agreement.start_if_wanted(db_session, version.id)

    shown = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline").get(
        f"/api/v1/pipeline/{version.id}/agreement/dialog"
    )

    assert shown.status_code == 200
    assert [(t["kind"], t["status"], len(t["rounds"])) for t in shown.json()] == [("cards", "poradca", 1)]
