"""Write every registered system setting, as the API gives it to a fresh install, for the frontend guard (DEV-1110).

30.12.2026 9 of the 33 settings stood in no named section of Nastavenia → Systém — „Tester UAT — behy naraz“ among
them — because the page sorted them by a hand-kept list of key prefixes. The frontend guard
(``frontend/src/__tests__/pages/test_DEV1110_every_setting_is_drawn_in_its_section.test.tsx``) draws the real page from
every row written here and asks whether a setting was left out of the section it names. The rows come from
:func:`backend.services.system_setting.registered` itself, never from a copy;
``tests/test_DEV1110_every_setting_has_its_section.py`` fails when the committed file no longer matches the registry.

Usage::

    poetry run python -m backend.scripts.dump_system_settings \
        frontend/src/__tests__/fixtures/system-settings.generated.json

With no argument (or ``-``) the rows are written to stdout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from backend.services.system_setting import registered

#: Where the frontend guard reads the rows (relative to the repository root).
OUTPUT = "frontend/src/__tests__/fixtures/system-settings.generated.json"


def render() -> str:
    rows = [setting.model_dump(mode="json") for setting in registered()]
    return json.dumps(rows, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> None:
    out = argv[1] if len(argv) > 1 else "-"
    text = render()
    if out == "-":
        sys.stdout.write(text)
    else:
        Path(out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv)
