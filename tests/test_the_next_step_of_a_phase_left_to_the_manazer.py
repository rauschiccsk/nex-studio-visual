"""DEV-556, DEV-557 — a Špecifikácia or a plan the agreement left to the Manažér says what comes next: Poradca's own
words (never a sentence of what came of it), his advice — send it back with his points, or approve it — and the brief
„Vrátiť Staviteľovi s bodmi Poradcu“ sends.

30.11.2026 NEX DualBook 0.2.0: Poradca did not recommend the plan („Návrh zatiaľ neodporúčam schváliť …“), the
Auditor found nothing blocking, the plan changes the database (Ri approves). The dialog wrote for Poradca „Nesúhlasím —
vraciam body na doplnenie“ although nothing went back, and the screen offered „Schváliť plán“. The Director: „ešte
stále nie je mi jasné, aký je ďaľší krok.“ On the proposal: „Súhlasím, a hneď implemetuj“.
"""

from __future__ import annotations

from backend.db.models import agreement as rows
from backend.services import agreement
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _answered,
    _client,
    _owner,
    _spec_closed,
    _with_agreement,
    dispatched,
    poradca,
)

FIRST = "Špecifikáciu zatiaľ neodporúčam schváliť. Takmer všetko sedí, ale chýba cena licencie po roku."
DETAIL = "S čím som porovnával:\n- Zadanie 0.2.0 (`customer-requirements.md`)."


async def _left_to_the_manazer(db, version, verdict: str):
    _with_agreement(db, version)
    _spec_closed(db, version)
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    answer = f"{FIRST}\n\n{DETAIL}\n<manazer>peniaze — cena licencie po roku</manazer>\n<dohoda>{verdict}</dohoda>"
    await agreement.settle_in(db, _answered(db, record, answer))
    return db.get(rows.Agreement, record.id)


async def test_poradca_not_recommending_it_advises_the_return_with_his_points(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    record = await _left_to_the_manazer(db_session, version, "nesúhlas")

    shown = agreement.current(db_session, version.id)

    assert record.outcome == rows.MANAZER
    assert (shown["advice"], shown["advice_words"]) == ("return", FIRST)
    assert shown["return_brief"] == agreement.RETURN_BRIEF.format(what="Špecifikáciu", points=f"{FIRST}\n\n{DETAIL}")
    assert "<manazer>" not in shown["return_brief"] and "<dohoda>" not in shown["return_brief"]


async def test_poradca_agreeing_advises_the_approval_and_sends_nothing_back(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    await _left_to_the_manazer(db_session, version, "súhlas")

    shown = agreement.current(db_session, version.id)

    assert (shown["advice"], shown["advice_words"], shown.get("return_brief")) == ("approve", FIRST, None)


async def test_the_dialog_says_his_first_paragraph_never_that_he_returned_it(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    await _left_to_the_manazer(db_session, version, "nesúhlas")

    turn = agreement.dialog(db_session, version.id)[-1]["rounds"][-1]

    assert turn["poradca"] == FIRST
    assert "vraciam" not in turn["poradca"]


async def test_a_phase_that_went_back_or_through_has_no_advice(db_session, poradca, dispatched):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    _spec_closed(db_session, version)
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])
    await agreement.settle_in(db_session, _answered(db_session, record, f"{FIRST}\n<dohoda>nesúhlas</dohoda>"))

    returned = db_session.get(rows.Agreement, record.id)
    assert returned.outcome == rows.RETURNED
    assert agreement._advice(returned, f"{FIRST}\n<dohoda>nesúhlas</dohoda>") == {}
    shown = agreement.current(db_session, version.id)
    assert shown is None or shown.get("advice") is None


async def test_the_cards_get_no_advice_of_a_phase(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _with_agreement(db_session, version)
    agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert agreement.current(db_session, version.id).get("advice") is None


async def test_riadiace_centrum_reads_the_advice(db_session, poradca, dispatched):  # noqa: F811
    from backend.api.routes.pipeline import router

    version = _seed_consultation(db_session)
    await _left_to_the_manazer(db_session, version, "nesúhlas")

    shown = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline").get(
        f"/api/v1/pipeline/{version.id}/agreement"
    )

    assert shown.status_code == 200
    body = shown.json()
    assert (body["advice"], body["advice_words"]) == ("return", FIRST)
    assert body["return_brief"].startswith("Poradca Špecifikáciu neodporučil schváliť.")
