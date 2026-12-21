"""DEV-571 — a build that stands on another project of the cockpit: the ticket for that project with one click, the wait
seen on both sides, and the build going on once that project delivered.

01.12.2026 NEX Finance 0.1.0 stopped in Programovanie because the description of NEX DualBook's interface lacked the
fields of four endpoints. Director: „Vznikol problém, že treba doplniť niečo di projektu NEX DualBook. Ako budeme
riešiť takéto prípady?“ — and on the proposal: „Áno súhlasím, presne takú predstavu som mal aj ja.“
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from backend.config.settings import settings
from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.pipeline import PipelineState
from backend.db.models.poradca import DONE, PoradcaConversation, PoradcaMessage
from backend.db.models.project_wait import DELIVERED, DROPPED, PROPOSED, RESUMED, WAITING, ProjectWait
from backend.db.models.projects import Project
from backend.db.models.version_tickets import VersionTicket
from backend.db.models.versions import Version
from backend.services import (
    action_labels,
    agreement,
    build_reminders,
    orchestrator,
    pipeline_runner,
    plane_tickets,
    project_wait,
    standing,
)
from backend.services.orchestrator import OrchestratorError
from backend.services.poradca import handoff, tickets
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_a_waiting_build_reminds_the_manazer import LINK, NOW, Telegram, _build
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import (  # noqa: F401
    _answered,
    _client,
    _messages,
    _owner,
    _question,
    _spec_closed,
    _state,
    _with_agreement,
    dispatched,
    poradca,
)

QUESTION = "Úloha 9.1.1 čaká na popis od strany NEX DualBook — polia /stock-value nie sú popísané."
TITLE = "Popis rozhrania pre NEX Finance: /stock-value"
WANTED = "Doplniť mená polí, identifikátor skladu, stránkovanie a príklad odpovede."


def _answer(slug: str, way: str = "rychla-oprava") -> str:
    return (
        "<pre-manazera>NEX DualBook musí doplniť popis rozhrania, inak sa úloha nedá dokončiť.</pre-manazera>\n"
        "Zastaviť sa bolo správne — polia /stock-value v popise rozhrania nie sú.\n"
        f'<tiket-projektu projekt="{slug}" druh="poziadavka" cesta="{way}">{TITLE}\n{WANTED}</tiket-projektu>'
    )


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _setup(db, *, agreed: bool = True):
    """A build of project P blocked on the Staviteľ's question, and the project NEX DualBook it stands on."""
    version = _seed_consultation(db)
    owner = _owner(db, version)
    owner.first_name = "Zoltán"
    target = Project(
        name="NEX DualBook",
        slug=f"nex-dualbook-{uuid.uuid4().hex[:6]}",
        type="standard",
        auth_mode="password",
        description="d",
        created_by=owner.id,
        owner_id=owner.id,
    )
    db.add(target)
    db.flush()
    _question(db, version, QUESTION)
    if agreed:
        _with_agreement(db, version)
    return version, owner, target


async def _prepared(db, version, target) -> Agreement:
    record = agreement.start_if_wanted(db, version.id, poradca_problems=[])
    await agreement.settle_in(db, _answered(db, record, _answer(target.slug)))
    return db.get(Agreement, record.id)


def _wait(db, version) -> ProjectWait:
    return db.execute(select(ProjectWait).where(ProjectWait.version_id == version.id)).scalar_one()


async def _filed(db, version, owner) -> dict:
    await orchestrator.apply_action(db, version_id=version.id, action="poziadat_projekt", payload={}, acting_user=owner)
    db.flush()


def _carrier(db, target, wait: ProjectWait, *, stage: str) -> Version:
    """The version of NEX DualBook the Manažér put the ticket into, its build in ``stage``."""
    version = Version(project_id=target.id, version_number="0.2.1")
    db.add(version)
    db.flush()
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="fast_fix",
            current_stage=stage,
            current_actor="ai_agent",
            status="done" if stage == "done" else "agent_working",
            next_action="",
        )
    )
    db.add(
        VersionTicket(
            version_id=version.id,
            plane_issue_id=wait.plane_issue_id,
            plane_identifier=wait.plane_identifier,
            title=wait.title,
        )
    )
    db.flush()
    return version


# ── the block ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_project_ticket_names_the_other_project_and_the_staviter_reads_it_without_the_block():
    proposal = handoff.ticket_proposal(_answer("nex-dualbook"))

    assert (proposal.kind, proposal.project_slug, proposal.title, proposal.description) == (
        "project",
        "nex-dualbook",
        TITLE,
        WANTED,
    )
    assert (proposal.work_kind, proposal.way) == ("change", "fast_fix")
    assert (
        handoff.ticket_proposal(
            '<tiket-projektu druh="oprava" cesta="verzia">Oprava X\nčo</tiket-projektu>'
        ).project_slug
        is None
    )
    assert agreement.plain(_answer("nex-dualbook")) == (
        "Zastaviť sa bolo správne — polia /stock-value v popise rozhrania nie sú."
    )


def test_poradca_is_told_how_to_name_another_project_in_a_question_only():
    question = agreement.question_for(agreement.Subject(rows.KIND_QUESTION, 1, text="?", stage="programovanie"), 1, 5)
    spec = agreement.question_for(agreement.Subject(rows.KIND_SPEC, 1, text="", stage="priprava"), 1, 5)

    assert agreement.OTHER_PROJECT_HINT in question and agreement.OTHER_PROJECT_HINT not in spec
    assert '<tiket-projektu projekt="slug toho projektu"' in agreement.OTHER_PROJECT_HINT


# ── the agreement prepares the ticket ─────────────────────────────────────────────────────────────────────────────


async def test_poradca_naming_another_project_prepares_its_ticket_and_the_build_stands_on_it(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
):
    version, _owner_, target = _setup(db_session)

    record = await _prepared(db_session, version, target)

    state = _state(db_session, version)
    wait = _wait(db_session, version)
    sentence = (
        "Staviteľ potrebuje, aby projekt NEX DualBook niečo doplnil — Poradca pripravil tiket „Popis rozhrania pre NEX "
        "Finance: /stock-value“. Stlač „Požiadať NEX DualBook o doplnenie“: tiket vznikne v projekte NEX DualBook a "
        "stavba počká, kým bude jeho verzia s týmto tiketom hotová; potom pokračuje sama."
    )
    assert (state.status, state.block_reason) == ("blocked", "other_project")
    assert (record.outcome, record.reason) == (rows.MANAZER, sentence)
    assert action_labels.state_sentence(db_session, state) == sentence
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == sentence
    assert (wait.status, wait.target_project_id, wait.title, wait.description) == (PROPOSED, target.id, TITLE, WANTED)
    assert (wait.work_kind, wait.way, wait.plane_issue_id) == ("change", "fast_fix", None)
    # nothing is filed and nothing answered before the Manažér's click
    assert plane.issues == {} and dispatched == []
    assert "tiket-projektu" not in _messages(db_session, version, author="poradca", recipient="ai_agent")[-1].content


@pytest.mark.parametrize("slug", ["own", "unknown"])
async def test_a_ticket_for_the_own_project_or_one_the_cockpit_does_not_lead_is_no_wait(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
    slug,
):
    version, _owner_, _target = _setup(db_session)
    own = db_session.get(Project, version.project_id).slug
    record = agreement.start_if_wanted(db_session, version.id, poradca_problems=[])

    await agreement.settle_in(db_session, _answered(db_session, record, _answer(own if slug == "own" else "nikde")))

    assert db_session.get(Agreement, record.id).outcome == rows.AGREED
    assert _state(db_session, version).block_reason is None and len(dispatched) == 1
    assert db_session.execute(select(ProjectWait)).scalars().all() == []


async def test_the_board_offers_the_ticket_named_for_the_project_and_the_answer(
    db_session,
    poradca,  # noqa: F811
    plane,
):
    from backend.api.routes.pipeline import router

    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    client = _client(db_session, owner, router, "/api/v1/pipeline")

    board = client.get(f"/api/v1/pipeline/{version.id}").json()

    assert board["available_actions"] == ["answer", "poziadat_projekt"]
    assert board["action_labels"]["poziadat_projekt"] == "Požiadať NEX DualBook o doplnenie"
    assert "uprav" not in board["action_labels"]
    assert board["project_wait"] == {
        "status": "proposed",
        "project_name": "NEX DualBook",
        "project_slug": target.slug,
        "title": TITLE,
        "identifier": None,
        "url": None,
        "in_version": None,
        "delivered_version": None,
        "by_itself": True,
    }


# ── one click files it ────────────────────────────────────────────────────────────────────────────────────────────


async def test_one_click_files_the_ticket_in_the_other_projects_module_and_the_build_waits(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
):
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)

    await _filed(db_session, version, owner)

    issue = next(iter(plane.issues.values()))
    identifier = f"DEV-{issue['sequence_id']}"
    assert plane.modules == [{"id": "m1", "name": "NEX DualBook"}] and plane.module_issues == {"m1": [issue["id"]]}
    assert issue["name"] == TITLE and sorted(issue["labels"]) == ["l-change", "l-task", "l-zoltan"]
    task_line = f"Čaká na to: P {version.version_number} — fáza Programovanie. Keď bude verzia projektu NEX DualBook"
    assert WANTED in issue["description_html"] and task_line in issue["description_html"]
    assert "Návrh: do rýchlej opravy." in issue["description_html"]
    wait = _wait(db_session, version)
    assert (wait.status, wait.plane_identifier) == (WAITING, identifier)
    assert db_session.get(PoradcaMessage, wait.poradca_message_id).plane_identifier == identifier
    sentence = (
        f"Stavba čaká na projekt NEX DualBook — tiket {identifier} „{TITLE}“. V projekte NEX DualBook ho na karte "
        "„Plane tikety“ zaraď do verzie alebo rýchlej opravy. Keď bude tá verzia hotová, Staviteľ pokračuje sám."
    )
    state = _state(db_session, version)
    assert (state.status, state.block_reason) == ("blocked", "other_project")
    assert action_labels.state_sentence(db_session, state) == sentence
    assert _messages(db_session, version, author="system", recipient="manazer")[-1].content == sentence
    assert dispatched == []
    with pytest.raises(OrchestratorError, match=f"Tiket {identifier} pre projekt NEX DualBook je už založený."):
        await _filed(db_session, version, owner)
    assert len(plane.issues) == 1


async def test_the_board_while_waiting_offers_only_the_answer(db_session, poradca, plane):  # noqa: F811
    from backend.api.routes.pipeline import router

    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)
    client = _client(db_session, owner, router, "/api/v1/pipeline")

    board = client.get(f"/api/v1/pipeline/{version.id}").json()

    assert board["available_actions"] == ["answer"]
    assert (board["project_wait"]["status"], board["project_wait"]["identifier"]) == ("waiting", "DEV-1")


async def test_without_a_responsible_person_nothing_is_filed(db_session, poradca, plane):  # noqa: F811
    version, owner, target = _setup(db_session)
    owner.first_name = None
    await _prepared(db_session, version, target)

    with pytest.raises(OrchestratorError) as refused:
        await _filed(db_session, version, owner)

    assert str(refused.value) == project_wait.NO_RESPONSIBLE
    assert plane.issues == {} and _wait(db_session, version).status == PROPOSED


async def test_the_other_projects_tab_names_the_waiting_build_and_the_strip_the_project(
    db_session,
    poradca,  # noqa: F811
    plane,
):
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    own = db_session.get(Project, version.project_id)

    assert _standing(db_session, owner, own).waits_on is None  # the ticket is the Manažér's click yet
    await _filed(db_session, version, owner)

    found = plane_tickets.project_tickets(db_session, gateway_for(plane), target, closed=False)
    assert [(t.identifier, t.waited_by) for t in found.tickets] == [("DEV-1", f"P {version.version_number}")]
    assert _standing(db_session, owner, own).waits_on == "NEX DualBook"


def _standing(db, owner, project):
    mine = next(p for p in standing.project_standing(db, owner) if p.project_id == project.id)
    return mine.open_versions[0]


# ── the other project delivers ────────────────────────────────────────────────────────────────────────────────────


async def test_once_the_version_with_the_ticket_is_done_the_build_goes_on_by_itself(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
):
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)
    wait = _wait(db_session, version)
    _carrier(db_session, target, wait, stage="done")

    await pipeline_runner.settle_project_waits(db_session)

    answer = (
        f"Projekt NEX DualBook doplnil, na čo si čakal: verzia 0.2.1 je hotová (tiket DEV-1 „{TITLE}“). Jeho "
        f"dokumentácia je len na čítanie v `/opt/project-docs/{target.slug}/` — prečítaj si, čo pribudlo, a pokračuj "
        "v úlohe podľa zadania."
    )
    told = _messages(db_session, version, author="system", recipient="manazer")[-1]
    assert told.content == (
        "Projekt NEX DualBook doplnil, na čo stavba čakala — verzia 0.2.1 je hotová (tiket DEV-1). Staviteľ "
        "pokračuje v úlohe."
    )
    resumed = _messages(db_session, version, kind="answer")[-1]
    assert (resumed.author, resumed.content) == ("system", answer)
    assert dispatched == [f"Na tvoju otázku odpovedá NEX Studio Visual: {answer}"]
    assert _state(db_session, version).status == "agent_working"
    assert _wait(db_session, version).status == RESUMED


async def test_a_version_not_done_yet_delivers_nothing_and_continuing_says_where_the_ticket_stands(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
):
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)

    with pytest.raises(OrchestratorError, match="tiket DEV-1 nie je zaradený do žiadnej verzie\\.$"):
        await orchestrator.apply_action(
            db_session, version_id=version.id, action="pokracovat", payload={}, acting_user=owner
        )
    _carrier(db_session, target, _wait(db_session, version), stage="programovanie")
    await pipeline_runner.settle_project_waits(db_session)

    assert _wait(db_session, version).status == WAITING and dispatched == []
    with pytest.raises(OrchestratorError) as refused:
        await orchestrator.apply_action(
            db_session, version_id=version.id, action="pokracovat", payload={}, acting_user=owner
        )
    assert str(refused.value) == (
        "Projekt NEX DualBook ešte nedoplnil, na čo stavba čaká — tiket DEV-1 je vo verzii 0.2.1, ktorá ešte nie je "
        "hotová."
    )


async def test_without_the_agreement_the_manazer_continues_with_one_click(
    db_session,
    poradca,  # noqa: F811
    dispatched,  # noqa: F811
    plane,
):
    from backend.api.routes.pipeline import router

    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)
    owner.agreement = False
    _carrier(db_session, target, _wait(db_session, version), stage="done")

    await pipeline_runner.settle_project_waits(db_session)

    state = _state(db_session, version)
    assert _wait(db_session, version).status == DELIVERED and dispatched == []
    assert action_labels.state_sentence(db_session, state) == (
        "Projekt NEX DualBook doplnil, na čo stavba čakala — verzia 0.2.1 je hotová (tiket DEV-1). Stlač "
        "„Pokračovať“ a Staviteľ pokračuje v úlohe."
    )
    board = _client(db_session, owner, router, "/api/v1/pipeline").get(f"/api/v1/pipeline/{version.id}").json()
    assert (
        board["available_actions"] == ["answer", "pokracovat"] and board["action_labels"]["pokracovat"] == "Pokračovať"
    )

    await orchestrator.apply_action(
        db_session, version_id=version.id, action="pokracovat", payload={}, acting_user=owner
    )

    resumed = _messages(db_session, version, kind="answer")[-1]
    assert resumed.author == "manazer" and resumed.content.startswith("Projekt NEX DualBook doplnil, na čo si čakal")
    assert orchestrator.dispatch_directive(db_session, version.id, "pokracovat", {}, "programovanie") == (
        f"Na tvoju otázku odpovedá NEX Studio Visual: {resumed.content}"
    )
    assert _state(db_session, version).status == "agent_working"


# ── the Manažér keeps the decision ───────────────────────────────────────────────────────────────────────────────


async def test_answering_the_question_himself_ends_the_wait(db_session, poradca, dispatched, plane):  # noqa: F811
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)

    await orchestrator.apply_action(
        db_session,
        version_id=version.id,
        action="answer",
        payload={"text": "Nečakaj, urob to bez zásob."},
        acting_user=owner,
    )

    assert _wait(db_session, version).status == DROPPED
    assert project_wait.waited_by(db_session, ["i1"]) == {}


async def test_a_build_that_moved_on_otherwise_drops_its_wait_on_the_next_pass(db_session, poradca, plane):  # noqa: F811
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)
    await _filed(db_session, version, owner)
    _state(db_session, version).status = "agent_working"
    db_session.flush()

    # the other project's tab stops naming it at once — not only after the pass
    assert project_wait.waited_by(db_session, ["i1"]) == {}
    await pipeline_runner.settle_project_waits(db_session)

    assert _wait(db_session, version).status == DROPPED


async def test_a_message_typed_while_waiting_answers_the_question(db_session, poradca, dispatched, plane):  # noqa: F811
    version, owner, target = _setup(db_session)
    await _prepared(db_session, version, target)

    relayed = await orchestrator.relay_manazer_message(db_session, version_id=version.id, text="Urob to inak.")

    assert relayed.action == "answer" and _wait(db_session, version).status == DROPPED


# ── without the agreement: „Založiť tiket“ under Poradca's answer ────────────────────────────────────────────────


def _side_answer(db, version, target) -> PoradcaMessage:
    owner = _owner(db, version)
    conversation = PoradcaConversation(
        project_id=version.project_id,
        version_id=version.id,
        author_id=owner.id,
        title="t",
        claude_session_id=uuid.uuid4(),
    )
    db.add(conversation)
    db.flush()
    answer = PoradcaMessage(
        conversation_id=conversation.id, author="poradca", content=_answer(target.slug, "verzia"), status=DONE
    )
    db.add(answer)
    db.flush()
    return answer


def test_zalozit_tiket_files_it_for_the_other_project_and_the_build_on_its_question_waits(db_session, plane):
    version, owner, target = _setup(db_session, agreed=False)
    answer = _side_answer(db_session, version, target)

    draft = tickets.draft(db_session, gateway_for(plane), answer, owner)
    assert (draft.target_project, draft.responsible, draft.way) == ("NEX DualBook", "Zoltán", "version")
    assert draft.context == [
        f"Stavba P {version.version_number} bude čakať, kým bude verzia projektu NEX DualBook s týmto tiketom hotová; "
        "potom pokračuje."
    ]
    assert tickets.waiting_build(db_session, answer) == version.id

    tickets.found(
        db_session,
        gateway_for(plane),
        answer.id,
        owner,
        title=draft.title,
        description=draft.description,
        ticket_type="Task",
        work_kind="change",
        way="version",
        responsible="Zoltán",
    )

    issue = next(iter(plane.issues.values()))
    assert plane.modules == [{"id": "m1", "name": "NEX DualBook"}]
    assert "Čaká na to: P" in issue["description_html"] and "Návrh: do ďalšej verzie." in issue["description_html"]
    wait = _wait(db_session, version)
    assert (wait.status, wait.plane_identifier, wait.poradca_message_id) == (WAITING, "DEV-1", answer.id)
    state = _state(db_session, version)
    assert (state.status, state.block_reason) == ("blocked", "other_project")
    assert action_labels.state_sentence(db_session, state).endswith("Keď bude tá verzia hotová, stlač „Pokračovať“.")


def test_a_ticket_for_another_project_while_the_build_asks_nothing_only_files_it(db_session, plane):
    version, owner, target = _setup(db_session, agreed=False)
    state = _state(db_session, version)
    state.status, state.block_reason = "awaiting_manazer", None
    db_session.flush()
    answer = _side_answer(db_session, version, target)

    assert tickets.draft(db_session, gateway_for(plane), answer, owner).context == []
    assert tickets.waiting_build(db_session, answer) is None
    tickets.found(
        db_session,
        gateway_for(plane),
        answer.id,
        owner,
        title=TITLE,
        description=WANTED,
        ticket_type="Task",
        work_kind="change",
        way="version",
        responsible="Zoltán",
    )

    issue = next(iter(plane.issues.values()))
    assert plane.modules == [{"id": "m1", "name": "NEX DualBook"}] and "Čaká na to" not in issue["description_html"]
    assert db_session.execute(select(ProjectWait)).scalars().all() == []


def test_a_ticket_for_a_project_the_cockpit_does_not_lead_is_refused(db_session, plane):
    version, owner, _target = _setup(db_session, agreed=False)
    answer = _side_answer(db_session, version, Project(slug="nikde"))

    with pytest.raises(handoff.HandoffRefused, match="Projekt „nikde“ NEX Studio Visual nevedie"):
        tickets.draft(db_session, gateway_for(plane), answer, owner)


# ── reminders ────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_a_build_waiting_on_another_project_is_not_reminded_but_a_ticket_to_found_is(db_session, monkeypatch):
    monkeypatch.setattr(settings, "app_public_url", "https://studio.icc.sk")
    for status in (WAITING, PROPOSED):
        state = _build(db_session, name=f"NEX Finance {status}", block_reason="other_project")
        project_id = db_session.get(Version, state.version_id).project_id
        db_session.add(ProjectWait(version_id=state.version_id, target_project_id=project_id, title="t", status=status))
    db_session.flush()
    telegram = Telegram()

    assert await build_reminders.remind_once(db_session, NOW, telegram) == 1
    assert telegram.sent == [
        (
            "🔔 Pripomienka: NEX Finance proposed 1.3.0 čaká na teba od 19.10. (3 dni) — stavba stojí na inom "
            f"projekte — treba založiť tiket alebo pokračovať. NEX Studio Visual{LINK}",
            "chat-zoltan",
        )
    ]
