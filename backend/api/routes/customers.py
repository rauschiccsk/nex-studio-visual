"""REST router for the per-project Customers registry (v2.0.0, CR-V2-025).

Implements design §3.2 ("Zákazníci") — DEPLOY-1..3. The endpoint set straddles
two URL families, so (like the versions router) it is mounted with the bare
``/api/v1`` prefix in :mod:`backend.main`:

* ``GET    /projects/{slug}/customers``      → list a project's customers.
* ``POST   /projects/{slug}/customers``      → register a customer (the form).
* ``PATCH  /customers/{customer_id}``        → partial update / secret rotation.
* ``DELETE /customers/{customer_id}``        → delete (also removes its secret).

**Secret invariant (CLAUDE.md §4/§5, OQ-5).** The write payloads accept a
write-only ``secret`` that the service routes to the credentials store; no
endpoint ever returns the secret. ``CustomerRead`` exposes only ``has_secret``.
The router resolves a project by slug (matching the metrics router) so the
project-scoped FE pages can address customers by the pinned project's slug.
"""

from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.core import authz, uat_tester
from backend.core.errors import http_error
from backend.core.security import get_current_user, require_shu_or_above
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.session import get_db
from backend.schemas.customer import (
    CustomerCreate,
    CustomerLanguageOption,
    CustomerRead,
    CustomerSecretRead,
    CustomerSettingRead,
    CustomerSettingsContractRead,
    CustomerUpdate,
    ProdMachineRead,
)
from backend.schemas.dedo import DedoSettingsProposalDecision, DedoSettingsProposalView
from backend.services import app_languages, prod_machines
from backend.services import customer as customer_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Customers"])


def _to_read(customer: Customer, db: Session) -> CustomerRead:
    """Serialise a customer WITHOUT its secrets — only the ``has_secret`` flag and, for the app's
    ``@customer-secret`` settings, which of them have a value (DEV-72) and which have a PROD value of their own or are
    switched off in PROD (DEV-873)."""
    prod_secrets_set, prod_secrets_off = customer_service.prod_secret_setting_keys(db, customer)
    return CustomerRead(
        id=customer.id,
        project_id=customer.project_id,
        name=customer.name,
        slug=customer.slug,
        subdomain=customer.subdomain,
        integrations=customer.integrations,
        notes=customer.notes,
        prod_host=customer.prod_host or "",
        prod_machine=prod_machines.label(customer.prod_host),
        language=customer.language or "",
        has_secret=customer.credential_id is not None,
        settings=dict(customer.settings or {}),
        secret_settings_set=customer_service.secret_setting_keys(db, customer),
        settings_prod=dict(customer.settings_prod or {}),
        secret_settings_prod_set=prod_secrets_set,
        secret_settings_prod_off=prod_secrets_off,
        created_at=customer.created_at,
        updated_at=customer.updated_at,
    )


# ---------------------------------------------------------------------------
# Project-scoped endpoints
# ---------------------------------------------------------------------------


@router.get("/prod-machines", response_model=list[ProdMachineRead])
def list_prod_machines(current_user: User = Depends(get_current_user)) -> list[ProdMachineRead]:
    """DEV-274 — the machines a customer's PROD may run on, for the choice on the customer form."""
    offered = prod_machines.default()  # DEV-1000
    return [
        ProdMachineRead(value=value, label=label, default=value == offered) for value, label in prod_machines.choices()
    ]


@router.get("/projects/{slug}/customers", response_model=list[CustomerRead])
@uat_tester.tester_may  # DEV-929 — the window of the UAT settings reads the customer; secrets come only as names
def list_customers(
    slug: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[CustomerRead]:
    """Return every customer registered for the project ``slug`` (newest first)."""
    # v4.0.35: owner-or-admin — a Junior sees only their OWN project's customers.
    project = authz.assert_project_slug_access(db, current_user, slug)
    rows = customer_service.list_customers(db, project.id)
    return [_to_read(row, db) for row in rows]


@router.get("/projects/{slug}/customer-settings", response_model=CustomerSettingsContractRead)
@uat_tester.tester_may  # DEV-929 — what the app asks of the customer, for the window of the UAT settings
def customer_settings_contract(
    slug: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CustomerSettingsContractRead:
    """DEV-72: what the project asks of each customer — the settings its ``.env.example`` marks ``@customer`` /
    ``@customer-secret`` / ``@public-url``, read from the working tree the deploy renders from."""
    project = authz.assert_project_slug_access(db, current_user, slug)
    from backend.services import claude_agent, env_contract

    contract = env_contract.for_project(claude_agent.PROJECTS_ROOT / project.slug)
    return CustomerSettingsContractRead(
        settings=[
            CustomerSettingRead(
                key=s.key,
                kind=s.kind,
                required=s.required,
                label=s.label,
                group=s.group,
                hint=s.hint,
                labelled=s.labelled,
                uat_bank=s.uat_bank,
            )
            for s in contract.settings
        ],
        problems=list(contract.problems),
        legacy_admin=env_contract.declares_legacy_admin(claude_agent.PROJECTS_ROOT / project.slug),
        # DEV-395: the language the customer's installations start in is offered only where there is a choice.
        languages=(
            [CustomerLanguageOption(code=c, label=app_languages.name_of(c)) for c in project.languages]
            if project.template and app_languages.is_multilingual(project.languages)
            else []
        ),
    )


@router.post(
    "/projects/{slug}/customers",
    response_model=CustomerRead,
    status_code=status.HTTP_201_CREATED,
)
def create_customer(
    slug: str,
    payload: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> CustomerRead:
    """Register a customer through the form (design §3.2).

    v4.0.35: was owner-or-admin → now owner-or-admin (the creator, or an ``ri`` lead, may add customers to their OWN
    project). ``ha`` is NOT privileged for this write; a Junior touching another user's project gets 403.

    Internal apps register **ICC s.r.o.** through this same endpoint — one code
    path, no internal/external branch. A supplied ``secret`` is written to the
    credentials store; the response never echoes it back.
    """
    project = authz.assert_project_slug_access(db, current_user, slug)
    try:
        customer = customer_service.create(db, project.id, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(customer)
    return _to_read(customer, db)


# ---------------------------------------------------------------------------
# Customer-scoped endpoints
# ---------------------------------------------------------------------------


@router.get("/customers/{customer_id}/secrets/{key}", response_model=CustomerSecretRead)
def reveal_customer_secret(
    customer_id: UUID,
    key: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CustomerSecretRead:
    """DEV-437 — one stored secret of the customer, for the eye on the customer card. Only the Administrator (the
    ``admin`` account): the Director, 19.11.2026, „toto bude mať len Administrátor“. Every showing is recorded; the
    create, update and list answers still never carry a secret."""
    customer = authz.assert_customer_access(db, current_user, customer_id)
    if not authz.is_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Uložené tajomstvo zobrazí len Administrátor."
        )
    try:
        value = customer_service.reveal_secret(db, customer, key, current_user)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    logger.info("customer secret shown: customer=%s key=%s user=%s", customer.id, key, current_user.username)
    return CustomerSecretRead(key=key, value=value)


@router.patch("/customers/{customer_id}", response_model=CustomerRead)
@uat_tester.tester_may  # DEV-929 — narrowed below to the UAT values of the plain settings
def update_customer(
    customer_id: UUID,
    payload: CustomerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> CustomerRead:
    """Partially update a customer / rotate its secret.

    v4.0.35: was owner-or-admin → now owner-or-admin (the owner, or an ``ri`` lead, may edit a customer under their
    OWN project; ``ha`` not privileged for this write); a Junior touching another user's project gets 403.

    A supplied ``secret`` overwrites the stored credentials-store content; the
    response never echoes it back.
    """
    # v4.0.35: ownership gate (owner-or-admin) before any mutation.
    authz.assert_customer_access(db, current_user, customer_id)
    if uat_tester.is_tester(current_user):
        return _update_uat_settings_as_tester(db, current_user, customer_id, payload)
    try:
        customer = customer_service.update(db, customer_id, payload)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    db.refresh(customer)
    return _to_read(customer, db)


#: DEV-929 — what a UAT tester hears when its edit reaches past the UAT values of the plain settings.
TESTER_SETTINGS_ONLY = (
    "Konto s prístupom len do UAT mení v karte zákazníka len hodnoty nastavení pre UAT — tajné kódy, hodnoty pre PROD "
    "a údaje zákazníka mení Manažér."
)


def _update_uat_settings_as_tester(
    db: Session, current_user: User, customer_id: UUID, payload: CustomerUpdate
) -> CustomerRead:
    """DEV-929 — a UAT tester may change only ``settings`` (the plain values its UAT installation gets); PROD keeps
    what it had (:func:`customer_service.update_uat_settings`). Every other field of the card stays the Manažér's."""
    others = sorted(f for f in payload.model_fields_set - {"settings"} if getattr(payload, f) is not None)
    if others or payload.settings is None:
        raise uat_tester.refuse(TESTER_SETTINGS_ONLY)
    try:
        customer, changed = customer_service.update_uat_settings(db, customer_id, payload.settings)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    # Who changed what — the variables, never their values.
    logger.info(
        "customer UAT settings changed by a UAT-only account: customer=%s user=%s variables=%s",
        customer.id,
        current_user.username,
        ",".join(changed) or "-",
    )
    db.refresh(customer)
    return _to_read(customer, db)


@router.delete(
    "/customers/{customer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_customer(
    customer_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> Response:
    """Delete a customer and its stored secret (if any).

    v4.0.35: was owner-or-admin → now owner-or-admin (the owner, or an ``ri`` lead, may delete a customer under their
    OWN project; ``ha`` not privileged for this write); a Junior touching another user's project gets 403.
    """
    # v4.0.35: ownership gate (owner-or-admin) before the delete.
    authz.assert_customer_access(db, current_user, customer_id)
    try:
        customer_service.delete(db, customer_id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── DEV-673: settings of the customer Dedo proposes — the Manažér takes them with one click ─────────────────────────


def _settings_proposal_view(db: Session, row) -> DedoSettingsProposalView:
    """The open proposal as the Manažér decides on it: each setting's name in the app's words, today's value and the
    proposed one."""
    from backend.schemas.dedo import DedoSettingsProposalItem

    customer = db.get(Customer, row.customer_id)
    declared = customer_service.project_contract(db, customer.project_id).settings
    labels = {s.key: s.label for s in declared}
    # In the order the form shows them — the app's .env.example (a JSONB object keeps no order of its own).
    order = {s.key: n for n, s in enumerate(declared)}
    current = customer.settings or {}
    return DedoSettingsProposalView(
        id=row.id,
        customer_id=row.customer_id,
        created_at=row.created_at,
        items=[
            DedoSettingsProposalItem(key=k, label=labels.get(k, k), current=current.get(k, ""), proposed=v)
            for k, v in sorted(row.settings.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[0]))
        ],
    )


def _decided(action, db: Session, current_user: User, customer_id: UUID, proposal_id: UUID):
    from backend.services import dedo_settings_proposal as proposals

    authz.assert_customer_access(db, current_user, customer_id)
    try:
        result = action(db, customer_id=customer_id, proposal_id=proposal_id, user=current_user)
        db.commit()
    except proposals.SettingsProposalNotFound as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except proposals.SettingsProposalError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise http_error(exc) from exc
    return result


@router.get("/customers/{customer_id}/dedo-settings-proposal")
def get_dedo_settings_proposal(
    customer_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> Optional[DedoSettingsProposalView]:
    """DEV-673 — the values Dedo proposes for this customer, or ``null`` when he proposes none."""
    from backend.services import dedo_settings_proposal as proposals

    authz.assert_customer_access(db, current_user, customer_id)
    row = proposals.open_for_customer(db, customer_id)
    return _settings_proposal_view(db, row) if row is not None else None


@router.post("/customers/{customer_id}/dedo-settings-proposal/apply", response_model=CustomerRead)
def apply_dedo_settings_proposal(
    customer_id: UUID,
    payload: DedoSettingsProposalDecision,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> CustomerRead:
    """DEV-673 — „Použiť“: the proposed values join the customer's settings, under the Manažér's account."""
    from backend.services import dedo_settings_proposal as proposals

    customer = _decided(proposals.apply, db, current_user, customer_id, payload.proposal_id)
    db.refresh(customer)
    return _to_read(customer, db)


@router.post(
    "/customers/{customer_id}/dedo-settings-proposal/reject",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def reject_dedo_settings_proposal(
    customer_id: UUID,
    payload: DedoSettingsProposalDecision,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_shu_or_above),
) -> Response:
    """DEV-673 — „Zamietnuť“: nothing of the customer changes."""
    from backend.services import dedo_settings_proposal as proposals

    _decided(proposals.reject, db, current_user, customer_id, payload.proposal_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
