"""Pydantic schemas for system_settings (ICC-wide runtime config).

Mirrors :mod:`backend.db.models.system_settings.SystemSetting`. Keys
are short snake_case identifiers (``github_org``, …), values are
free-form text — keep richer types in a dedicated column when they
appear rather than squeezing them through serialisation here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# Mirrors ``ck_system_settings_value_type`` (migration 034).
SystemSettingValueType = Literal["string", "int", "float", "bool"]


class SystemSettingCategoryRead(BaseModel):
    """DEV-1110 — the section of Nastavenia → Systém a setting belongs to, declared beside the setting itself.

    The page used to sort settings into sections by a hand-kept list of key prefixes; a setting whose prefix nobody
    added was drawn in no named section (9 of 33 on 30.12.2026, „Tester UAT — behy naraz“ among them). The page now
    draws the sections from this — registry metadata, never stored per-row."""

    id: str = Field(..., description="Stable id of the section — the page puts it in its address (?kategoria=…).")
    label: str = Field(..., description="Human Slovak name of the section (its tab).")
    description: str = Field(default="", description="One or two Slovak sentences shown under the section's name.")
    position: int = Field(..., description="Order of the section on the page — the lowest first.")


class SystemSettingRead(BaseModel):
    """Serialised representation of a single system_settings row.

    ``value`` carries the effective value — either a stored override
    or the service-layer default when the DB has no row yet.
    """

    model_config = ConfigDict(from_attributes=True)

    key: str = Field(..., max_length=100)
    value: str
    label: str = Field(
        default="",
        description=("Human Slovak name shown as the setting's title — registry metadata, never stored per-row."),
    )
    unit: str = Field(
        default="",
        description=(
            "Optional unit suffix hint rendered after the editor (e.g. sekúnd, € / hod) — "
            "registry metadata, may be empty."
        ),
    )
    value_type: SystemSettingValueType = Field(
        default="string",
        description=(
            "Runtime type of ``value``. Service helpers cast against "
            "this hint; the UI uses it for type-aware input widgets."
        ),
    )
    description: Optional[str] = None
    category: Optional[SystemSettingCategoryRead] = Field(
        default=None,
        description=(
            "DEV-1110 — the section of the Settings page the setting is drawn in, from the registry. ``None`` only "
            "for a stored row no registered setting knows (inserted by hand) — the page shows those apart."
        ),
    )
    updated_at: Optional[datetime] = None
    updated_by: Optional[UUID] = None
    updated_by_username: Optional[str] = Field(
        default=None,
        description=(
            "Username of the user who last edited — resolved via join. NULL when the value is a service-layer default."
        ),
    )
    is_default: bool = Field(
        default=False,
        description=(
            "True when the value is the service-layer default — no row exists in the system_settings table yet."
        ),
    )


class SystemSettingUpdate(BaseModel):
    """Payload for PATCH /system-settings/{key}.

    Only the value is mutable from the UI — ``key`` is the identity
    column, and ``description`` / ``updated_at`` / ``updated_by`` are
    server-managed.
    """

    #: No ``min_length``: for several settings the EMPTY string is a documented, meaningful state, and
    #: requiring one character made those states unreachable from the UI that is supposed to manage
    #: them. ``template_init_script_path=""`` means "filesystem bootstrap off" and
    #: ``reserved_port_ranges=""`` means "no ranges declared" (``reserved_ranges_status()`` reports
    #: ``configured=False`` for exactly that value) — both are how the registry documents itself, and
    #: both were rejected with a validation error. Per-setting meaning belongs to the setting, not to a
    #: blanket rule on the envelope.
    value: str = Field(...)
