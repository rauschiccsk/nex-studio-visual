"""A fault of the cockpit Poradca finds in the agreement — the ticket, the pause, and the answer read back (DEV-549).

The Director 29.11.2026: „…keď Poradca zistí, problém kokpitu tak nech to vysvetlí aj Staviteľovi, že našli sme
problém, čo nie je chyba aplikácie, ale vývojového prostredia … Poradca spraví pre teba tiket, ty prečítaš. 1. Ak je to
skutočne úprava spravíš to a nasadíš (za ten čas kokpit čaká na teba). 2. Napíšeš do tiketu presne čo sa udialo a čo
majú agenti spraviť. 3. Ak oprava nebola potrebná, tak napíšeš pokyn čo agenti majú spraviť. 4. Na obrazovke v kokpite
bude tlačidlo "Prečítaj odpoveď v tikete". … pri chybe kokpitu sa pozastaví vývoj, ide najprv oprava a potom
pokračujeme.“

The way, end to end:

* Poradca's answer in a round carries ``<tiket-nsv>`` (:func:`proposed`) — his explanation for the Staviteľ stands
  around it. :func:`stop_for_the_fix` files the ticket in the module NEX Studio Visual (the same founding as „Založiť
  tiket“ under a Poradca answer, DEV-119), tells the Staviteľ, and stops the build on ``framework_issue`` — the block
  only our technical team clears (ICCINT-13) — with the ticket on the block's notice.
* The technical team fixes and deploys, or decides no fix is needed, and CLOSES the ticket with a comment signed by a
  Dedo: what happened and what the agents are to do. A ticket still open has no answer, however many comments it
  has — a cockpit ticket goes Done only in PROD.
* „Prečítaj odpoveď v tikete“ (:func:`read_the_answer`) reads that comment, releases the build through the one way
  out of the block (:func:`dedo_unblock.unblock_framework_issue`, the comment as the reason the Staviteľ reads) and
  the build goes on. The Manažér cannot release the build without the team's written answer — the decision of
  ICCINT-13 stands; he only no longer waits for Dedo to press it.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import agreement as rows
from backend.db.models.agreement import Agreement
from backend.db.models.pipeline import PipelineMessage, PipelineState
from backend.services import action_labels

logger = logging.getLogger(__name__)

#: The type of the ticket — the cockpit should have worked and did not.
TICKET_TYPE = "Bug"
#: A comment of the technical team: every text a Dedo writes into the register starts with his name.
TEAM_SIGNATURE = re.compile(r"^\s*\w+ Dedo\s*[—–-]")
#: What the Staviteľ reads beside Poradca's explanation.
TO_BUILDER = (
    "Našli sme chybu NEX Studio Visual, nie aplikácie — vývoj sa pozastaví, kým ju náš technický tím neopraví{ticket}. "
    "Keď v tikete odpovie, prečítam ti jeho odpoveď a pokračuješ podľa nej."
)
#: What the Manažér reads on the block — the button named by its action (DEV-373), the name filled in as drawn.
TO_MANAZER = (
    "Poradca našiel chybu NEX Studio Visual, nie aplikácie, a založil tiket {identifier}. Vývoj počká na opravu — "
    "najprv oprava, potom pokračujeme. Keď technický tím v tikete odpovie, stlač "
    + action_labels.press("precitat_odpoved")
    + "."
)
#: The build's sentence while it waits on the ticket — the board offers only that button then.
NEXT_ACTION = (
    "Vývoj čaká na opravu NEX Studio Visual (tiket {identifier}). Keď technický tím v tikete odpovie, stlač "
    + action_labels.press("precitat_odpoved")
    + "."
)
NOT_FILED = (
    "Poradca našiel chybu NEX Studio Visual, nie aplikácie; tiket sa založiť nepodarilo ({why}). Náš technický tím je "
    "upozornený a stavbu pustí, keď chybu opraví."
)
#: How the round ends in the dialog of the Staviteľ and Poradca.
REASON = "Chyba NEX Studio Visual — tiket {identifier}; vývoj čaká na opravu."
REASON_NOT_FILED = "Chyba NEX Studio Visual — tiket sa založiť nepodarilo ({why}); vývoj čaká na opravu."
#: „Prečítaj odpoveď v tikete“ before there is one.
NO_TICKET = "Táto stavba nečaká na tiket NEX Studio Visual — odpoveď niet kde prečítať."
NO_ANSWER = (
    "Tiket {identifier} ešte nemá odpoveď — stojí v stĺpci „{state}“. Odpoveď bude, keď ho technický tím uzavrie s "
    "komentárom."
)
#: Poradca's word in the conversation when he read it.
READ = "Prečítal som odpoveď technického tímu v tikete {identifier} — pokračuješ podľa nej."


def proposed(content: str) -> bool:
    """Whether Poradca's answer says the Staviteľ stands on a fault of the cockpit (a ``<tiket-nsv>`` block)."""
    from backend.services.poradca.handoff import ticket_proposal

    proposal = ticket_proposal(content)
    return proposal is not None and proposal.kind == "nsv"


async def stop_for_the_fix(db: Session, state: PipelineState, record: Agreement, answer: Any) -> None:
    """File the ticket, tell the Staviteľ and stop the build until the fix; the round ends ``cockpit``.

    A ticket Plane refuses does not keep the build going: the block and the escalation to the technical team stand
    either way — only the button has nothing to read then, and the team releases the build itself."""
    from backend.db.models.projects import Project
    from backend.db.models.versions import Version
    from backend.services import orchestrator, pipeline_publish, plane_tickets
    from backend.services.pipeline_ws import registry
    from backend.services.poradca import tickets
    from backend.services.poradca.handoff import ticket_proposal

    before = pipeline_publish.message_ids(db, state.version_id)
    proposal = ticket_proposal(answer.content)
    ticket: Optional[dict[str, str]] = None
    why = ""
    try:
        version = db.get(Version, state.version_id)
        project = db.get(Project, version.project_id) if version is not None else None
        owner = None
        if project is not None:
            from backend.core.authz import project_owner_id
            from backend.db.models.foundation import User

            owner = db.get(User, project_owner_id(project))
        filed, _ = tickets.found(
            db,
            plane_tickets.gateway(),
            answer.id,
            owner,
            title=proposal.title,
            description=proposal.description,
            ticket_type=TICKET_TYPE,
            work_kind=None,
            way=None,
            responsible=None,
        )
        ticket = {"identifier": filed.plane_identifier, "url": filed.plane_url}
    except Exception as exc:  # Plane down, no person, refused — the pause and the escalation stand anyway
        logger.warning("version %s: the cockpit's ticket could not be filed: %s", state.version_id, exc)
        why = str(exc)[:160] or type(exc).__name__

    orchestrator._record_message(
        db,
        version_id=state.version_id,
        stage=state.current_stage,
        author="poradca",
        recipient="ai_agent",
        kind="notification",
        content=TO_BUILDER.format(ticket=f" (tiket {ticket['identifier']})" if ticket else ""),
        payload={"cockpit_fault": True, **({"ticket": ticket} if ticket else {})},
    )
    dedo_message = proposal.title + (f"\n\n{proposal.description}" if proposal.description else "")
    if ticket:
        dedo_message += f"\n\nTiket: {ticket['identifier']} {ticket['url']}"
    await orchestrator._block_for_dedo(
        db,
        state,
        dedo_message=dedo_message,
        stage=state.current_stage,
        notice=TO_MANAZER.format(identifier=ticket["identifier"]) if ticket else NOT_FILED.format(why=why),
        ticket=ticket,
    )
    if ticket:
        state.next_action = NEXT_ACTION.format(identifier=ticket["identifier"])
    record.outcome = rows.COCKPIT
    record.reason = REASON.format(identifier=ticket["identifier"]) if ticket else REASON_NOT_FILED.format(why=why)
    db.commit()
    await registry.broadcast(
        state.version_id,
        {"type": "state_changed", "state": action_labels.read_state(db, state).model_dump(mode="json")},
    )
    await pipeline_publish.announce(db, state.version_id, before)


def ticket_of(db: Session, version_id: uuid.UUID) -> Optional[dict[str, str]]:
    """The ticket the build waits on — on the notice of its latest stop on a fault of the cockpit; ``None`` when the
    build is not stopped so, or its stop has no ticket (the team releases it itself then)."""
    state = db.execute(select(PipelineState).where(PipelineState.version_id == version_id)).scalar_one_or_none()
    if state is None or not (state.status == "blocked" and state.block_reason == "framework_issue"):
        return None
    notice = db.execute(
        select(PipelineMessage)
        .where(
            PipelineMessage.version_id == version_id,
            PipelineMessage.payload["framework_issue"].astext == "true",
        )
        .order_by(PipelineMessage.seq.desc())
        .limit(1)
    ).scalar_one_or_none()
    ticket = (notice.payload or {}).get("ticket") if notice is not None else None
    return ticket if isinstance(ticket, dict) and ticket.get("identifier") else None


@dataclass(frozen=True)
class TicketAnswer:
    identifier: str
    url: str
    #: The column the ticket stands in, as Plane names it.
    state: str
    #: The technical team's answer — its newest signed comment once the ticket is closed; ``None`` until then.
    answer: Optional[str]


def answer_of(gateway: Any, identifier: str) -> TicketAnswer:
    """What the ticket says now. Raises :class:`~backend.services.plane_gateway.PlaneError` with a sentence for a
    person when Plane does not give it."""
    from backend.services.plane_gateway import html_to_paragraphs
    from backend.services.plane_tickets import CLOSED_GROUPS

    issue, comments = gateway.ticket_by_identifier(identifier)
    name, group = gateway.state_names().get(issue.get("state"), ("", ""))
    signed = [
        text
        for text in (html_to_paragraphs(c.get("comment_html", "")).strip() for c in comments)
        if TEAM_SIGNATURE.match(text)
    ]
    return TicketAnswer(
        identifier=identifier,
        url=gateway.ticket_url(issue),
        state=name,
        answer=signed[-1] if group in CLOSED_GROUPS and signed else None,
    )


def read_the_answer(db: Session, state: PipelineState) -> None:
    """„Prečítaj odpoveď v tikete“: Poradca reads the team's answer and the build is released with it — the caller
    goes on (``pokracovat``). Raises ``OrchestratorError`` with the sentence for the Manažér when there is nothing to
    read yet; nothing is written then."""
    from backend.services import dedo_unblock, orchestrator, plane_tickets
    from backend.services.dedo_message import DedoMessageError
    from backend.services.plane_gateway import PlaneError

    ticket = ticket_of(db, state.version_id)
    if ticket is None:
        raise orchestrator.OrchestratorError(NO_TICKET)
    try:
        found = answer_of(plane_tickets.gateway(), ticket["identifier"])
    except PlaneError as exc:
        raise orchestrator.OrchestratorError(str(exc)) from exc
    if found.answer is None:
        raise orchestrator.OrchestratorError(NO_ANSWER.format(identifier=found.identifier, state=found.state))
    orchestrator._record_message(
        db,
        version_id=state.version_id,
        stage=state.current_stage,
        author="poradca",
        recipient="ai_agent",
        kind="notification",
        content=READ.format(identifier=found.identifier),
        payload={"cockpit_fault": True, "ticket": ticket, "answer_read": True},
    )
    try:
        dedo_unblock.unblock_framework_issue(
            db,
            version_id=state.version_id,
            reason=found.answer,
            payload_extra={"dedo_transport": "ticket", "ticket": found.identifier},
        )
    except DedoMessageError as exc:
        raise orchestrator.OrchestratorError(str(exc)) from exc
