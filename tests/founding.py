"""Founding a version in a test the way „Nová verzia“ founds it (DEV-1329).

Since DEV-1329 one door founds a version from the screen: ``POST /projects/{id}/versions/found-proposed``. The test asks
the cockpit's proposal (``POST /projects/{id}/version-proposal``), takes it and gives a reason for every field it
chooses differently — as the person does when he presses „Zmeniť“. A test whose subject is not the proposal founds with
:func:`found` and names only what it needs (the number, a fast fix, the work kind, the tickets).
"""

from __future__ import annotations

from typing import Any, Optional

REGULAR = "version"
FAST_FIX = "fast_fix"
#: The reason a test gives for a field it chooses differently from the proposal.
REASON = "Skúška zakladá verziu, ktorú potrebuje."


def ask(
    client,
    project_id,
    *,
    headers: Optional[dict] = None,
    ticket_ids=(),
    intent: str = "",
    major: bool = False,
    accepted_upgrades=(),
) -> Any:
    """The cockpit's proposal for *project_id* — the response, as the page receives it. *accepted_upgrades* — the
    upgrades marked (DEV-1367: none unless the test marks them)."""
    body = {
        "ticket_ids": list(ticket_ids),
        "intent": intent,
        "major": major,
        "accepted_upgrades": list(accepted_upgrades),
    }
    return client.post(f"/api/v1/projects/{project_id}/version-proposal", headers=headers, json=body)


def found(
    client,
    project_id,
    *,
    headers: Optional[dict] = None,
    number: Optional[str] = None,
    kind: str = REGULAR,
    work_kind: Optional[str] = None,
    ticket_ids=(),
    intent: str = "",
    major: bool = False,
    accepted_upgrades=(),
    **founding: Any,
) -> Any:
    """Found a version of *project_id* as proposed, with *number*, *kind* and *work_kind* where the test chooses them.

    The proposal's refusal (auth, an archived project, Plane) is returned as it is — nothing was founded. ``founding``
    carries the rest of the page's fields: ``name``, ``target_date``, ``replace_existing``, ``based_on``."""
    proposed = ask(
        client,
        project_id,
        headers=headers,
        ticket_ids=ticket_ids,
        intent=intent,
        major=major,
        accepted_upgrades=accepted_upgrades,
    )
    if proposed.status_code != 200:
        return proposed
    proposal = proposed.json()
    # The number the cockpit proposes for the kind chosen — a fast fix patches the last finished version.
    proposed_number = (proposal["fast_fix_number"] or {}).get("value") if kind == FAST_FIX else None
    if kind == REGULAR:
        proposed_number = proposal["regular_number"]["value"]
    # A project without a finished version has no fast fix number — the server says so; the test asks anyway.
    number = number or proposed_number or proposal["regular_number"]["value"]
    chosen = {
        "kind": kind,
        "version_number": number,
        "work_kind": work_kind or proposal["work_kind"]["value"],
    }
    offered = {
        "kind": proposal["kind"]["value"],
        "version_number": proposed_number,
        "work_kind": proposal["work_kind"]["value"],
    }
    reasons = {field: REASON for field, value in offered.items() if chosen[field] != value}
    body = {
        "ticket_ids": list(ticket_ids),
        "intent": intent,
        "major": major,
        "accepted_upgrades": list(accepted_upgrades),
        "chosen": chosen,
        "reasons": reasons,
        **founding,
    }
    return client.post(f"/api/v1/projects/{project_id}/versions/found-proposed", headers=headers, json=body)


def found_directly(
    client,
    project_id,
    *,
    number: str,
    headers: Optional[dict] = None,
    kind: str = REGULAR,
    work_kind: str = "change",
    ticket_ids=(),
    **founding: Any,
) -> Any:
    """``POST …/versions/found-proposed`` without asking the proposal first — for a refusal the founding itself must
    give (an archived project, unsaved work, a foreign caller) even when no proposal was read."""
    body = {
        "ticket_ids": list(ticket_ids),
        "intent": "",
        "major": False,
        "accepted_upgrades": [],
        "chosen": {"kind": kind, "version_number": number, "work_kind": work_kind},
        "reasons": dict.fromkeys(("kind", "version_number", "work_kind"), REASON),
        **founding,
    }
    return client.post(f"/api/v1/projects/{project_id}/versions/found-proposed", headers=headers, json=body)
