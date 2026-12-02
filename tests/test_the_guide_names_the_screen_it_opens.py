"""DEV-596 — Sprievodca's button says which screen it opens; „Pokračovať“ stays the build's own word.

Director 02.12.2026, on the bar in Riadiace centrum while the Staviteľ was coding NEX Inbox 2.0.0: „Chlapci hlásili,
že na pravej strane je tlačidlo "Pokračovať" je to mätúce. Toto tlačidlo malo by byť zobrazené len vtedy ak skutočne
má zmysel - teraz je tam stále.“ The bar's button only opens the step's screen, while Riadiace centrum's own
„Pokračovať“ runs the build on (``action_labels.CONTINUE_LABEL``). On the fix: „Súhlasím, urob tiket…“.
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest

from backend.services import action_labels
from backend.services.journeys import Facts, derive

VERSION_ID = uuid.UUID("11111111-2222-4333-8444-555555555555")
NEW = Facts(kind="new_app")
FOUNDED = replace(
    NEW,
    idea_title="Orthodox Register",
    idea_state="founded",
    project_slug="orthodox-register",
    project_name="Orthodox Register",
    version_id=VERSION_ID,
    version_number="0.1.0",
    version_status="active",
)
CHANGE = Facts(kind="change_app", project_slug="nex-manager", project_name="NEX Manager")


@pytest.mark.parametrize(
    ("facts", "label"),
    [
        (NEW, "Otvoriť Projektanta"),
        (replace(NEW, idea_state="brief_ready"), "Otvoriť Projektanta"),
        (CHANGE, "Otvoriť Projektanta"),
        (replace(FOUNDED, version_id=None, version_number=None), "Otvoriť projekt Orthodox Register"),
        (replace(CHANGE, idea_state="added"), "Otvoriť Novú verziu"),
        (replace(FOUNDED, version_status="planned"), "Otvoriť verziu 0.1.0"),
        (replace(FOUNDED, stage="programovanie", build_status="awaiting_manazer"), "Otvoriť Riadiace centrum"),
        (replace(FOUNDED, stage="done", build_status="done", version_status="done"), "Otvoriť UAT"),
        (replace(FOUNDED, version_status="done", uat_deployed=True, accepted=True), "Otvoriť PROD"),
    ],
    ids=[
        "no idea",
        "brief ready",
        "a change talks",
        "founded without a version",
        "a change founds its version",
        "version planned",
        "building",
        "to uat",
        "to prod",
    ],
)
def test_every_step_names_the_screen_its_button_opens(facts, label):
    assert derive(facts).target.label == label


def test_the_guide_never_says_the_builds_continue():
    """Every state with a screen — the button never borrows the build's „Pokračovať“."""
    states = [
        NEW,
        CHANGE,
        replace(FOUNDED, version_status="planned"),
        *(
            replace(FOUNDED, stage=stage, build_status=status)
            for stage in ("priprava", "vizual", "verifikacia")
            for status in ("agent_working", "awaiting_manazer", "blocked", "paused")
        ),
        replace(FOUNDED, version_status="done", uat_deployed=True),
    ]
    labels = {derive(facts).target.label for facts in states}
    assert action_labels.CONTINUE_LABEL not in labels
    assert all(label.startswith("Otvoriť ") for label in labels)
