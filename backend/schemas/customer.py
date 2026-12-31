"""Pydantic schemas for the Customers domain (v2.0.0, CR-V2-025).

Mirrors :mod:`backend.db.models.customers.Customer` — the per-project customer
registry (design §3.2). Field names / max lengths match the SQLAlchemy model so
``CustomerRead.model_validate(customer_orm_instance)`` round-trips cleanly.

**Secret handling is the load-bearing invariant here (CLAUDE.md §4/§5, OQ-5).**
``CustomerCreate`` / ``CustomerUpdate`` ACCEPT a one-shot ``secret`` field
(write-only) which the service hands straight to the credentials store; it is
NEVER persisted in a ``customers`` column. ``CustomerRead`` deliberately has
**no** ``secret`` field — it exposes only a ``has_secret`` boolean derived from
``credential_id``, so the secret value can never be echoed back over the API,
into a log, or into a response model dump.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Deploy-safe identifiers — the form must refuse what the deploy path refuses
# ---------------------------------------------------------------------------
#
# ``backend.services.deploy._customer_dir_slug`` derives a customer's instance
# DIRECTORY / Traefik host / instance slug from ``(subdomain or slug).strip().lower()``
# and hands it to ``uat_provisioner.validate_uat_slug``, which enforces
# ``^[a-z0-9][a-z0-9-]*$``. Until this validator existed, only a length limit
# guarded the form: ``andros s.r.o.`` / ``andros_sk`` / ``andros.sk`` were accepted
# happily and blew up days later as a FAILED DEPLOY — far from the person who typed
# them, with nothing on screen tying the failure back to the form. The SAME pattern
# is therefore enforced here, at the form, where the mistake is made and fixable.
_INSTANCE_LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _instance_label_message(field_label: str) -> str:
    """The Slovak rule text shown to the person (surfaces as the 422 ``detail``).

    States what IS allowed — a bare "invalid" would leave them guessing.
    """
    return (
        f"{field_label} smie obsahovať len malé písmená a-z, číslice 0-9 a spojovník (-) "
        f"a musí začínať písmenom alebo číslicou (napr. „andros-sk“). "
        f"Medzery, bodky, podčiarkovníky ani diakritika povolené nie sú."
    )


def _normalize_instance_label(value: str, field_label: str) -> str:
    """Trim + lowercase, then enforce the deploy pattern on the result.

    Normalisation is deliberate and mirrors :func:`deploy._customer_dir_slug`
    (``.strip().lower()``): what is stored is then exactly what the deploy path
    will use, so the two can never drift, the ``(project_id, …)`` uniqueness checks
    compare canonical values, and a legacy mixed-case row (e.g. ``ANDROS``) stays
    EDITABLE through the form instead of becoming a dead end.

    Raises:
        ValueError: with the Slovak rule text, when the normalised value still
            carries a character the deploy path cannot use.
    """
    normalized = value.strip().lower()
    if not _INSTANCE_LABEL_RE.match(normalized):
        raise ValueError(_instance_label_message(field_label))
    return normalized


#: DEV-873 — how a customer's own PROD values are written; the same for Create and Update.
_SETTINGS_PROD_DESCRIPTION = (
    "DEV-873: the customer's own PROD values of the settings the app marks @customer, {VARIABLE: value}, merged into "
    "the stored ones: a value is the PROD value; an empty value switches the setting off in PROD; null takes the PROD "
    "value away (PROD then has the same value as UAT). Variables not given keep what they have."
)
_SECRET_SETTINGS_PROD_DESCRIPTION = (
    "DEV-873: write-only PROD values of the settings the app marks @customer-secret, merged like settings_prod (an "
    "empty value = switched off in PROD, null = the same as UAT). Kept in the credentials store, never returned."
)


class CustomerCreate(BaseModel):
    """Payload for registering a new customer via the form (design §3.2).

    Internal apps register **ICC s.r.o.** through this same payload — there is
    no internal/external branch. ``project_id`` is supplied by the route path,
    not the body. The optional ``secret`` is write-only: the service writes it
    to the credentials store and records only the resulting ``credential_id``;
    it is never stored on the customer row and never returned.
    """

    name: str = Field(..., min_length=1, max_length=255, description="Customer name, e.g. 'ICC s.r.o.'.")
    slug: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="URL-safe customer slug, unique within the project. Pattern: ^[a-z0-9][a-z0-9-]*$.",
    )
    subdomain: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Customer URL host label (e.g. 'andros'). Pattern: ^[a-z0-9][a-z0-9-]*$.",
    )
    integrations: Optional[dict[str, Any]] = Field(
        default=None,
        description="Per-customer external systems config (non-secret). Secrets go to the secret field.",
    )
    notes: Optional[str] = Field(default=None, description="Optional free-text note.")
    prod_host: Optional[str] = Field(
        default=None,
        description="DEV-274: the machine the customer's PROD runs on — an ssh name from the cockpit's list of "
        "machines (settings.prod_machines); empty or omitted = this machine. DEV-1000: the form offers the default "
        "machine (settings.default_prod_machine, marked in /prod-machines) and sends it.",
    )
    language: Optional[str] = Field(
        default=None,
        description="DEV-395: the language the customer's installations start in — one of the project's languages; "
        "empty = the app's main language. Omitted = unchanged.",
    )
    secret: Optional[str] = Field(
        default=None,
        description=(
            "Write-only per-customer secret material. Handed to the credentials store; "
            "NEVER stored on the customer row and NEVER returned in any response."
        ),
    )
    settings: Optional[dict[str, str]] = Field(
        default=None,
        description=(
            "DEV-72: values of the settings the app marks @customer in its .env.example, {VARIABLE: value}. "
            "On update the map replaces the stored one; an empty value removes the setting."
        ),
    )
    secret_settings: Optional[dict[str, str]] = Field(
        default=None,
        description=(
            "DEV-72: write-only values of the settings the app marks @customer-secret. Kept in the credentials "
            "store, never returned. On update only the given non-empty values change; the others stay."
        ),
    )
    settings_prod: Optional[dict[str, Optional[str]]] = Field(default=None, description=_SETTINGS_PROD_DESCRIPTION)
    secret_settings_prod: Optional[dict[str, Optional[str]]] = Field(
        default=None, description=_SECRET_SETTINGS_PROD_DESCRIPTION
    )

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, v: str) -> str:
        return _normalize_instance_label(v, "Skratka")

    @field_validator("subdomain")
    @classmethod
    def _validate_subdomain(cls, v: Optional[str]) -> Optional[str]:
        # A blank / whitespace-only subdomain is NOT a valid host label — it is "not set".
        # (Whitespace-only is truthy in ``(subdomain or slug)``, so it would otherwise reach
        # the deploy path as an EMPTY instance dir.) Normalise it to None → falls back to slug.
        if v is None or not v.strip():
            return None
        return _normalize_instance_label(v, "Subdoména")


class CustomerUpdate(BaseModel):
    """Partial update for an existing customer.

    ``id`` / ``project_id`` / ``created_at`` / ``updated_at`` are immutable.
    Supplying ``secret`` rotates the per-customer credentials-store content
    (write-only, never persisted on the row, never echoed back).
    """

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    slug: Optional[str] = Field(default=None, min_length=1, max_length=100)
    subdomain: Optional[str] = Field(default=None, max_length=255)
    integrations: Optional[dict[str, Any]] = Field(default=None)
    notes: Optional[str] = Field(default=None)
    prod_host: Optional[str] = Field(
        default=None,
        description="DEV-274: the machine the customer's PROD runs on — an ssh name from the cockpit's list of "
        "machines (settings.prod_machines); empty = this machine. Omitted = unchanged.",
    )
    language: Optional[str] = Field(
        default=None,
        description="DEV-395: the language the customer's installations start in — one of the project's languages; "
        "empty = the app's main language. Omitted = unchanged.",
    )
    secret: Optional[str] = Field(
        default=None,
        description="Write-only — rotates the stored per-customer secret. Never persisted on the row / echoed.",
    )
    settings: Optional[dict[str, str]] = Field(
        default=None,
        description=(
            "DEV-72: values of the settings the app marks @customer in its .env.example, {VARIABLE: value}. "
            "On update the map replaces the stored one; an empty value removes the setting."
        ),
    )
    secret_settings: Optional[dict[str, str]] = Field(
        default=None,
        description=(
            "DEV-72: write-only values of the settings the app marks @customer-secret. Kept in the credentials "
            "store, never returned. On update only the given non-empty values change; the others stay."
        ),
    )
    settings_prod: Optional[dict[str, Optional[str]]] = Field(default=None, description=_SETTINGS_PROD_DESCRIPTION)
    secret_settings_prod: Optional[dict[str, Optional[str]]] = Field(
        default=None, description=_SECRET_SETTINGS_PROD_DESCRIPTION
    )

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, v: Optional[str]) -> Optional[str]:
        # ``None`` = field omitted from the PATCH ("leave unchanged"), not a value to validate.
        #
        # Lenient here, unlike create. The deploy path validates the DERIVED label
        # ``(subdomain or slug)``, not the two fields separately, so a customer registered before
        # this rule — slug ``icc.sk`` with subdomain ``icc`` — deploys perfectly well today.
        # Rejecting its slug on edit would block every unrelated change (fixing a typo in the name)
        # on a row that is not broken, and the form resends the existing slug on every save.
        # Collisions and deploy-safety of the EFFECTIVE label are enforced in ``customer_service``,
        # where both values are known after the merge.
        if v is None:
            return None
        return v.strip().lower()

    @field_validator("subdomain")
    @classmethod
    def _validate_subdomain(cls, v: Optional[str]) -> Optional[str]:
        # Blank → None = "leave unchanged" (PATCH semantics), never an empty instance dir.
        if v is None or not v.strip():
            return None
        return _normalize_instance_label(v, "Subdoména")


class CustomerRead(BaseModel):
    """Serialised customer row. Carries NO secret material.

    ``has_secret`` is derived from ``credential_id`` (non-NULL) so the UI can
    show whether a secret is recorded WITHOUT ever transmitting it. The raw
    ``credential_id`` is intentionally omitted from the public read shape — the
    secret is reachable only through the separate ``ri``-gated credentials API,
    not via the customer registry.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    slug: str
    subdomain: Optional[str] = None
    integrations: Optional[dict[str, Any]] = None
    notes: Optional[str] = None
    prod_host: str = Field(
        default="", description="DEV-274: the machine the customer's PROD runs on; empty = this one."
    )
    prod_machine: str = Field(default="", description="DEV-274: that machine as the screen names it (ANDROS, MAGER).")
    language: str = Field(default="", description="DEV-395: the installations' first language; empty = the main one.")
    has_secret: bool = Field(default=False, description="True iff a per-customer secret is recorded in the store.")
    settings: dict[str, str] = Field(default_factory=dict, description="DEV-72: the @customer values.")
    secret_settings_set: list[str] = Field(
        default_factory=list, description="DEV-72: the @customer-secret variables that have a value (names only)."
    )
    settings_prod: dict[str, str] = Field(
        default_factory=dict,
        description="DEV-873: the customer's own PROD values of @customer settings; an empty value = switched off in "
        "PROD. A variable not here has the same value in PROD as in UAT.",
    )
    secret_settings_prod_set: list[str] = Field(
        default_factory=list,
        description="DEV-873: the @customer-secret variables with a PROD value of their own stored (names only).",
    )
    secret_settings_prod_off: list[str] = Field(
        default_factory=list, description="DEV-873: the @customer-secret variables switched off in PROD (names only)."
    )
    created_at: datetime
    updated_at: datetime


class CustomerSecretRead(BaseModel):
    """DEV-437 — one stored customer secret, shown to the Administrator on demand."""

    key: str
    value: str


class CustomerSettingRead(BaseModel):
    """One setting an app marks in its ``.env.example`` (DEV-72)."""

    key: str
    # DEV-164: every kind ``env_contract`` reads — one missing here answered the customer form with a 500 (22.10.2026).
    #: DEV-585: ``app_url`` / ``app_secret`` — links the cockpit writes from another app of the same customer.
    kind: Literal[
        "customer", "customer_secret", "public_url", "public_url_admin", "public_ingress", "app_url", "app_secret"
    ]
    required: bool
    label: str
    #: DEV-672 — the group it stands in (``@group``) and its sentence (``@hint``); empty when the app names none.
    group: str = ""
    hint: str = ""
    #: DEV-672 — ``False`` when the app gave no name of its own and ``label`` is the variable.
    labelled: bool = True
    #: DEV-1073 — the part of the test bank of UAT the cockpit writes into it in UAT (``@uat-bank``); empty for any
    #: other. The customer's value then holds only in PROD.
    uat_bank: str = ""


class CustomerLanguageOption(BaseModel):
    """DEV-395 — a language a customer's installations may start in."""

    code: str
    label: str


class CustomerSettingsContractRead(BaseModel):
    """What a project asks of each customer, read from its ``.env.example`` (DEV-72)."""

    settings: list[CustomerSettingRead]
    problems: list[str] = Field(default_factory=list, description="Markers that mean nothing (misspelt, misplaced).")
    legacy_admin: bool = Field(
        description="The app takes its admin password from ADMIN_INITIAL_PASSWORD (Inicializačné heslo administrátora)."
    )
    languages: list[CustomerLanguageOption] = Field(
        default_factory=list,
        description="DEV-395: the languages the app speaks, the main one first — empty for an app that speaks Slovak "
        "alone (nothing to choose).",
    )


class ProdMachineRead(BaseModel):
    """DEV-274: one machine a customer's PROD may run on — ``value`` is what ``prod_host`` stores ("" = this one)."""

    value: str
    label: str
    #: DEV-1000 — the machine a new customer's form offers first (``settings.default_prod_machine``).
    default: bool = False
