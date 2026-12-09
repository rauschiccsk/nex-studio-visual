"""DEV-698 — an app's conversation with an agent comes from the template, so renaming and deleting it is everywhere:
the Staviteľ is told to build it from ``nex-app-kit`` and the Auditor holds the version to it.

09.12.2026 the Director: „…nedá sa premenovať alebo zrušiť rozhovor. Chcel by som, aby sme to urobili tak, že všade
kde bude rozhovor tieto funkcie budú automaticky pridané.“
"""

from __future__ import annotations

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _rule(charter: str, head: str) -> str:
    text = (TEMPLATES / charter).read_text(encoding="utf-8")
    start = text.index(head)
    return " ".join(text[start : text.index("\n  - " if charter.startswith("auditor") else "\n- ", start + 1)].split())


def test_the_staviter_builds_the_conversation_from_the_template():
    rule = _rule("ai-agent-charter.md", "**Rozhovor s agentom — štandard ICC (DEV-698).**")

    for part in (
        "Každý rozhovor sa dá premenovať aj zmazať.",
        "ConversationList",
        "ChatMessage",
        "conversation_routes",
        "nex-app-kit v0.33.0",
        "vlastný nestavaj",
        "na staršej verzii postav v projekte",
    ):
        assert part in rule, part


def test_the_auditor_fails_a_conversation_of_its_own():
    rule = _rule("auditor-charter.md", "**Rozhovor s agentom — štandard ICC (DEV-698):**")

    for part in (
        "ConversationList",
        "conversation_routes",
        "premenovať aj zmazať (len svoj)",
        "farbu tlačidla",
        "na staršom kite je **FAIL** rozhovor, ktorý sa premenovať alebo zmazať nedá",
    ):
        assert part in rule, part
