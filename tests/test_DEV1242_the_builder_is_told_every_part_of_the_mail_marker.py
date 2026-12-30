"""DEV-1242 — the Staviteľ is told the marker ``@uat-mail`` and every part NEX Studio Visual reads (DEV-1128).

30.12.2026 the paragraph did not fit under the ceiling of the agents' instructions and was left out, so no app would
use the marker by itself. Director: „…navrhujem zvýšenie stropu na 70 tisíc, a v žiadnom prípade nie skracovať
pravidlá.“ The parts come from the code that reads them, so a part added there must be explained here too.
"""

from __future__ import annotations

from pathlib import Path

from backend.services import env_contract

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "ai-agent-charter.md"


def test_the_builder_is_told_the_marker_and_each_of_its_parts():
    text = CHARTER.read_text(encoding="utf-8")

    assert f"# @{env_contract.UAT_MAIL}: <časť>" in text
    assert [part for part in env_contract.UAT_MAIL_PARTS if f"`{part}`" not in text] == []
