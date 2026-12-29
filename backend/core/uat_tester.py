"""The „UAT tester“ account — it tries UAT and records what it found, and nothing else (DEV-769).

16.12.2026 the Director wants all of UAT tried by Dedo now and by an agent of the cockpit later, while he checks PROD
himself; Dedo gets his own account in the cockpit and in the UAT NEX Managers. The cockpit knew only the owner of a
project (who may do everything on it) and the ``admin`` account (everything everywhere), so an account that tests
would have had to be an admin — with the deployment to PROD and the acceptance in its hands.

How the boundary holds:

* A route a tester may use says so itself — :func:`tester_may` on the endpoint. Every other route that knows its user
  refuses a tester in :func:`backend.core.security.get_current_user`, BEFORE its body runs: a new route is closed to a
  tester until somebody marks it, so the boundary cannot be left behind by a route nobody thought of.
* A WebSocket never accepts a tester (:func:`backend.core.security.verify_ws_token`).
* Inside a marked route the project check lets a tester through (:func:`backend.core.authz.authorize_created_by`) — the
  marked routes only read UAT and record what was tried there. ``authz.is_owner_or_admin`` stays false for a tester,
  so everything the screen offers from it (Nasadiť, Akceptovať) stays closed.
* The few writes a tester makes are narrowed where they are made: a UAT check only „Vyskúšané“ or „Nefunguje“ (never
  over a change the Manažér postponed; only its own record taken back), a ticket only „Nefunguje v UAT“, a password
  only its own, a deploy only to UAT (DEV-929), and on the customer's card only the UAT values of the plain settings —
  PROD keeps what it had, secrets and the rest of the card stay the Manažér's (DEV-929).

DEV-929 — 25.12.2026 the Director widened the role to the whole of UAT: „Súhlasím, chcem aby v UAT si mal právo všetko
robiť. UAT je len testovcie prostredie.“ The acceptance stays closed (it opens PROD, which the Director checks) and so
do the secrets (keys are entered by the Director himself).

The list of marked routes is a guard, not documentation: ``tests/test_DEV769_a_uat_tester_only_tries_uat.py`` names
every one of them and fails on any route marked without the Director's decision written next to it.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, TypeVar

from fastapi import HTTPException, status

#: The mark :func:`tester_may` leaves on an endpoint.
ATTRIBUTE = "uat_tester_may"

REFUSED = "Konto s prístupom len do UAT smie len skúšať v UAT — ostatné robí Manažér."

_Endpoint = TypeVar("_Endpoint", bound=Callable[..., Any])


def is_tester(user: object) -> bool:
    """True for an account the admin made a UAT tester."""
    return bool(getattr(user, "uat_tester", False))


def tester_may(endpoint: _Endpoint) -> _Endpoint:
    """Mark a route a UAT tester may use; put it right under the route decorator. The endpoint itself is unchanged."""
    setattr(endpoint, ATTRIBUTE, True)
    return endpoint


def may_use(endpoint: Optional[Callable[..., Any]]) -> bool:
    """Whether ``endpoint`` is marked for a tester."""
    return bool(getattr(endpoint, ATTRIBUTE, False))


def refuse_outside_uat(user: object, endpoint: Optional[Callable[..., Any]]) -> None:
    """Refuse a tester on a route that is not marked for one — 403 with what the account is for."""
    if is_tester(user) and not may_use(endpoint):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=REFUSED)


def refuse(detail: str) -> HTTPException:
    """The 403 of a narrowed write — said in the words of what the tester may not do."""
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
