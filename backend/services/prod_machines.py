"""The machines a customer's PROD may run on, and how each is named on screen (DEV-274).

Where the cockpit deploys PROD is ``customers.prod_host``: empty = this machine, otherwise the cockpit reaches the
machine with ``DOCKER_HOST=ssh://<name>``. On 31.10.2026 only MÁGERSTAV had it set — written straight into the
database — and the Director decided that ICC's production belongs on MAGER too, which nobody could set from the
cockpit. The list of machines lives in the settings (one place); this module only reads it.
"""

from __future__ import annotations

from typing import Optional

from backend.config.settings import ProdMachine, settings


def choices() -> list[tuple[str, str]]:
    """``(value, label)`` for every machine PROD may run on — this machine first, as the empty value."""
    return [("", settings.this_machine.label), *((value, m.label) for value, m in settings.prod_machines.items())]


def default() -> str:
    """DEV-1000 — the machine a new customer's PROD is offered on (``settings.default_prod_machine``). Raises
    ``ValueError`` when the setting names a machine the cockpit does not know — a default nobody can deploy to."""
    return check(settings.default_prod_machine)


def label(prod_host: Optional[str]) -> str:
    """How the machine of ``prod_host`` is named on screen; an unknown one is shown by its name, never hidden."""
    if not prod_host:
        return settings.this_machine.label
    known = settings.prod_machines.get(prod_host)
    return known.label if known else prod_host


def check(prod_host: Optional[str]) -> str:
    """The value to store — ``""`` for this machine. Raises ``ValueError`` for a machine the cockpit does not know."""
    value = (prod_host or "").strip()
    if value and value not in settings.prod_machines:
        known = ", ".join(lbl for _v, lbl in choices())
        raise ValueError(f"Ostrý stroj „{value}“ NEX Studio Visual nepozná — na výber je: {known}.")
    return value


def machine(prod_host: Optional[str]) -> Optional[ProdMachine]:
    """The machine of ``prod_host`` with its routing (DEV-275); ``None`` for this machine. Raises ``ValueError`` for a
    machine the cockpit does not know — an installation there could be neither named nor routed."""
    value = check(prod_host)
    return settings.prod_machines[value] if value else None
