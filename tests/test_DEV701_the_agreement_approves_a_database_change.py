"""DEV-701 — a change of the database structure is approved by the agreement of the Staviteľ and Poradca, as anything
else they agree on; the Manažér is told, and a change that throws customer data away stays his.

09.12.2026 the Director: „Chcem zmeniť pravidlo, ktoré hovorí, že štruktúru databáz musí schváliť manažér. Databáza je
vždy kvalitne navrhnutá, za posledný rok ani raz nebolo, že by som neschválil, preto táto operácia sa stáva zbytočná.
Ak staviteľ a Poradca sa dohodnú, podľa nového pravidla netreba žiadať schválenie od manažéra.“
"""

from __future__ import annotations

import pytest

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.services import agreement, orchestrator, pipeline_publish
from backend.services.orchestrator import OrchestratorError
from tests.test_database_schema_approval import CHANGED, SCHEMA, _awaiting_navrh, _blocked_on_schema, _git, _user
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_orchestrator_v2_verifikacia import _msgs
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401 — the fixtures
    _answered,
    _state,
    _with_agreement,
    poradca,
)

CHANGE = "Pridať stĺpec email do tabuľky users — zákazník chce posielať výkazy e-mailom."


# ── the engine takes the agreement's approval ────────────────────────────────────────────────────────────────────────


async def test_the_agreement_approves_the_schema_stop_the_kb_holds_it_and_the_agent_goes_on(
    db_session, monkeypatch, tmp_path
):
    version, project, kb = _blocked_on_schema(db_session, monkeypatch, tmp_path)

    state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="schvalit_schemu", payload={"via": agreement.VIA}, acting_user=None
    )

    assert (kb / "projects" / project.slug / "DATABASE_SCHEMAS.md").read_text(encoding="utf-8") == CHANGED
    assert state.status == "agent_working" and state.block_reason is None
    answer = [m for m in _msgs(db_session, version.id) if m.kind == "answer"][-1]
    assert answer.author == "poradca" and "Pokračuj" in answer.content
    told = [m.content for m in _msgs(db_session, version.id) if m.recipient == "manazer"]
    assert any(orchestrator.SCHEMA_APPROVED_BY_AGREEMENT in text for text in told)


async def test_a_person_cannot_claim_the_agreement_s_approval(db_session, monkeypatch, tmp_path):
    version, _project, _kb = _blocked_on_schema(db_session, monkeypatch, tmp_path)

    with pytest.raises(OrchestratorError):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="schvalit_schemu",
            payload={"via": agreement.VIA},
            acting_user=_user(db_session, "ha"),
        )

    assert orchestrator._get_state(db_session, version.id).block_reason == "schema_approval"


async def test_the_agreement_approves_a_navrh_that_changes_the_schema_and_the_kb_holds_it(
    db_session, monkeypatch, tmp_path
):
    version, project, kb = _awaiting_navrh(db_session, monkeypatch, tmp_path, schema=SCHEMA)

    state = await orchestrator.apply_action(
        db_session, version_id=version.id, action="schvalit", payload={"via": agreement.VIA}, acting_user=None
    )

    assert (kb / "projects" / project.slug / "DATABASE_SCHEMAS.md").read_text(encoding="utf-8") == SCHEMA
    assert "dohoda Staviteľa a Poradcu" in _git(kb, "log", "-1", "--format=%s")
    assert state.current_stage == "vizual"


# ── the agreement takes the schema stop ──────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def applied(monkeypatch):
    done: list[tuple[str, dict]] = []

    async def apply(db, version_id, action, payload, **_kw):
        done.append((action, payload))

    monkeypatch.setattr(pipeline_publish, "apply_and_publish", apply)
    return done


def _schema_stop(db, version) -> None:
    state = _state(db, version)
    state.current_stage, state.status, state.block_reason = "programovanie", "blocked", "schema_approval"
    orchestrator._record_message(
        db,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="question",
        content=CHANGE,
    )
    db.flush()


async def _settled(db, version, answer: str) -> Agreement:
    _with_agreement(db, version)
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    assert record is not None
    await agreement.settle_in(db, _answered(db, record, answer))
    return db.get(Agreement, record.id)


@pytest.mark.usefixtures("poradca")
def test_a_schema_stop_goes_to_poradca_with_the_change(db_session, poradca):  # noqa: F811
    version = _seed_consultation(db_session)
    _schema_stop(db_session, version)
    _with_agreement(db_session, version)

    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    assert record.kind == rows.KIND_SCHEMA
    question = poradca[0][1]
    assert CHANGE in question and "<dohoda>súhlas</dohoda>" in question and "mazanie" in question


@pytest.mark.usefixtures("poradca")
async def test_poradca_agreeing_approves_the_change(db_session, applied):
    version = _seed_consultation(db_session)
    _schema_stop(db_session, version)

    record = await _settled(db_session, version, "Stĺpec je správne navrhnutý.\n<dohoda>súhlas</dohoda>")

    assert (record.kind, record.outcome) == (rows.KIND_SCHEMA, rows.AGREED)
    assert applied == [("schvalit_schemu", {"via": agreement.VIA})]


@pytest.mark.usefixtures("poradca")
async def test_poradca_disagreeing_returns_the_change_with_why(db_session, applied):
    version = _seed_consultation(db_session)
    _schema_stop(db_session, version)

    record = await _settled(db_session, version, "1. Stĺpec email nemá index.\n<dohoda>nesúhlas</dohoda>")

    assert record.outcome == rows.RETURNED
    [(action, payload)] = applied
    assert action == "answer" and payload["via"] == agreement.VIA
    assert "Stĺpec email nemá index." in payload["text"]


@pytest.mark.usefixtures("poradca")
async def test_a_change_that_throws_customer_data_away_stays_the_manazer_s(db_session, applied):
    version = _seed_consultation(db_session)
    _schema_stop(db_session, version)

    record = await _settled(
        db_session, version, "<manazer>mazanie — zmena zahodí stĺpec poznámok s údajmi zákazníka.</manazer>"
    )

    assert record.outcome == rows.MANAZER and applied == []


def test_poradca_is_told_the_database_is_his_topic_save_data_deletion():
    assert "nie je to zmena štruktúry databázy" not in agreement.MANAZER_TOPICS
    assert "zmenu štruktúry databázy posúď sám" in agreement.MANAZER_TOPICS
