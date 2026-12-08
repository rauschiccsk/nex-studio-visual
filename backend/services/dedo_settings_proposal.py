"""DEV-673 — values of a customer's settings Dedo proposes; the Manažér takes them with one click or turns them down.

08.12.2026 Dedo handed twelve addresses of the NEX Genesis servers for NEX DualBook at MÁGERSTAV as a table and the
Manažér copied them one by one into Zákazníci → Upraviť zákazníka. Director: „Navrhni niečo aby som to nemusel takto po
jednom copy-paste prenášať.“ — on the proposal (Dedo proposes, the Manažér takes it with one click, secrets never this
way): „Súhlasím, založ tikety.“ — „Súhlasím, implementuj DEV-672 a DEV-673.“

The twin of :mod:`backend.services.dedo_project_proposal` for a customer's settings. ⚠️ A proposal never changes
anything by itself: the values reach the customer only by the Manažér's click, under his account, through the same
update the customer form makes (:func:`backend.services.customer.update`, with its check of what the app declares).
Only the plain settings the app marks ``@customer``; a secret (``@customer-secret``) is refused — the Manažér enters it
himself, as the security rule of ICC wants.
"""

from __future__ import annotations

import uuid
from typing import Mapping, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.dedo_proposal import APPLIED, PROPOSED, REJECTED, SUPERSEDED, DedoSettingsProposal
from backend.db.models.foundation import User
from backend.schemas.customer import CustomerUpdate
from backend.services import customer as customer_service
from backend.services import env_contract

#: What happened to a proposal the Manažér acts on that is no longer open — said, not „it does not work“.
GONE_REASON = {
    APPLIED: "Tento návrh už bol použitý.",
    REJECTED: "Tento návrh bol medzitým zamietnutý.",
    SUPERSEDED: "Dedo medzitým navrhol novšie hodnoty; tento návrh už neplatí.",
}


class SettingsProposalError(ValueError):
    """The proposal cannot be written or acted on — 409 at the edge."""


class SettingsProposalNotFound(LookupError):
    """No such customer, or no such proposal at this customer — 404 at the edge."""


def refusals(contract: env_contract.Contract, settings: Mapping[str, object]) -> list[str]:
    """Why values may not be proposed — one sentence per variable, in the order given; ``[]`` = all may."""
    declared = {s.key: s.kind for s in contract.settings}
    said = []
    for key, value in settings.items():
        kind = declared.get(key)
        if kind == env_contract.CUSTOMER_SECRET:
            said.append(f"{key} je tajomstvo — tajomstvá zadáva Manažér sám, Dedo ich nenavrhuje")
        elif kind != env_contract.CUSTOMER:
            said.append(f"{key} aplikácia od zákazníka nepýta")
        elif not isinstance(value, str) or not value.strip():
            said.append(f"{key} nemá hodnotu")
    return said


def record(db: Session, *, customer_id: uuid.UUID, settings: Mapping[str, object]) -> DedoSettingsProposal:
    """Dedo's proposal for the customer; an older open one is superseded (nobody decided it)."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise SettingsProposalNotFound(f"Zákazník {customer_id} neexistuje.")
    if not settings:
        raise SettingsProposalError("Návrh nemá žiadne nastavenie.")
    refused = refusals(customer_service.project_contract(db, customer.project_id), settings)
    if refused:
        raise SettingsProposalError("Návrh sa nezapísal: " + "; ".join(refused) + ".")
    for older in db.scalars(
        select(DedoSettingsProposal).where(
            DedoSettingsProposal.customer_id == customer_id, DedoSettingsProposal.status == PROPOSED
        )
    ):
        older.status = SUPERSEDED
    db.flush()
    row = DedoSettingsProposal(
        customer_id=customer_id, settings={k: str(v).strip() for k, v in settings.items()}, status=PROPOSED
    )
    db.add(row)
    db.flush()
    return row


def open_for_customer(db: Session, customer_id: uuid.UUID) -> Optional[DedoSettingsProposal]:
    """The proposal waiting for the Manažér; ``None`` when there is none (at most one — a unique index holds it)."""
    return db.execute(
        select(DedoSettingsProposal).where(
            DedoSettingsProposal.customer_id == customer_id, DedoSettingsProposal.status == PROPOSED
        )
    ).scalar_one_or_none()


def _the_open_one(db: Session, customer_id: uuid.UUID, proposal_id: uuid.UUID) -> DedoSettingsProposal:
    """The proposal the Manažér had in front of him — still open, at this customer — or the sentence why not."""
    row = db.get(DedoSettingsProposal, proposal_id)
    if row is None or row.customer_id != customer_id:
        raise SettingsProposalNotFound("Taký návrh pri tomto zákazníkovi nie je.")
    if row.status != PROPOSED:
        raise SettingsProposalError(GONE_REASON[row.status])
    return row


def apply(db: Session, *, customer_id: uuid.UUID, proposal_id: uuid.UUID, user: User) -> Customer:
    """„Použiť“ — the proposed values join the customer's settings (the others stay) through the customer update."""
    row = _the_open_one(db, customer_id, proposal_id)
    customer = db.get(Customer, customer_id)
    # The app may have changed since Dedo proposed — what it no longer asks for is said, not stored.
    refused = refusals(customer_service.project_contract(db, customer.project_id), row.settings)
    if refused:
        raise SettingsProposalError("Návrh sa nedá použiť: " + "; ".join(refused) + ".")
    merged = {**(customer.settings or {}), **row.settings}
    customer = customer_service.update(db, customer_id, CustomerUpdate(settings=merged))
    row.status = APPLIED
    row.resolved_by = user.id
    db.flush()
    return customer


def reject(db: Session, *, customer_id: uuid.UUID, proposal_id: uuid.UUID, user: User) -> DedoSettingsProposal:
    """„Zamietnuť“ — nothing of the customer changes."""
    row = _the_open_one(db, customer_id, proposal_id)
    row.status = REJECTED
    row.resolved_by = user.id
    db.flush()
    return row
