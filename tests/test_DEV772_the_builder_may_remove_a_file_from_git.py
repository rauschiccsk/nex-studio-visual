"""DEV-772 — the Staviteľ may remove a tracked file with ``git rm``; the work-destroying commands stay denied.

Orthodox Typikon 1.3.0 stopped three times on „Permission to use Bash with command git rm … has been denied.“ (tasks
9.1.1, 19.2.1 and 22.1.1 — the fonts the specification removes). The deny came with the profile of v2.0.0 (CR-V2-007,
26.06.2026) beside ``git push`` and ``git reset --hard``; a file removed with ``git rm`` comes back from the history,
and a plain removal was never denied. The Director, 17.12.2026: „Áno, povoľ git rm“ — the other denies stay.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.services import create_project_postscaffold

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def _deny(template: str) -> list[str]:
    return json.loads((TEMPLATES / template).read_text(encoding="utf-8"))["permissions"]["deny"]


def test_the_builder_may_remove_a_tracked_file():
    assert not [rule for rule in _deny("ai-agent-settings.json") if rule.startswith("Bash(git rm")]


def test_the_commands_that_destroy_work_stay_denied_to_the_builder():
    assert {
        "Bash(git push:*)",
        "Bash(git push --force:*)",
        "Bash(git push --no-verify:*)",
        "Bash(git reset --hard:*)",
    } <= set(_deny("ai-agent-settings.json"))


def test_the_auditor_who_only_reads_still_may_not_remove():
    assert "Bash(git rm:*)" in _deny("auditor-settings.json")


def test_every_project_gets_the_profile_at_the_builder_s_next_session(tmp_path):
    """The cockpit writes the role's profile before each new session (DEV-196), so no project keeps the old deny."""
    root = tmp_path / "orthodox-typikon"
    (root / ".claude" / "agents" / "ai-agent").mkdir(parents=True)
    (root / ".claude" / "agents" / "ai-agent" / "settings.json").write_text(
        '{"permissions": {"deny": ["Bash(git rm:*)"]}}', encoding="utf-8"
    )

    create_project_postscaffold.refresh_v2_agent_charters(root, "orthodox-typikon")

    written = json.loads((root / ".claude" / "agents" / "ai-agent" / "settings.json").read_text(encoding="utf-8"))
    assert "Bash(git rm:*)" not in written["permissions"]["deny"]
    assert "Bash(git reset --hard:*)" in written["permissions"]["deny"]
