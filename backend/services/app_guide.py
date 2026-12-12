"""DEV-536 — Sprievodca in an app on the template: what the manifest says and whether the template has it.

Sprievodca (nex-app-kit 0.24.0+, „Ako urobiť“ and the guiding step by step) is on unless the app's manifest says
``"guide": false``. DEV-737: whether the app has it is chosen once, when the project is founded — the field „Aplikácia
má Sprievodcu“ on Nový projekt, like AI; the template writes it, nothing changes it later. DEV-735 took away the
button on the project page: 11.12.2026 the Manažér pressed „Vypnúť Sprievodcu“ on NEX Finance's page, thinking it
stopped the running one. Director: „Budeme mať aj aplikácie bez sprievodcu. … nemá to byť tlačidlo ale má to byť
vlastnosť projektu (checkbox)“."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from backend.services import app_languages

#: The release of nex-app-kit that brings Sprievodca.
GUIDE_SINCE = "0.24.0"
#: DEV-737 — the release whose scaffold founds an app without Sprievodca (the value ``guide``).
FOUND_WITHOUT_SINCE = "0.35.0"
#: The manifest key; absent or ``true`` = on.
GUIDE_KEY = "guide"
MANIFEST = app_languages.MANIFEST
#: Where an app keeps its catalog of steps (the template's scaffold since 0.24.1) — read by the check before Overenie.
CATALOG_FILE = "frontend/src/guide.ts"


def is_on(manifest: dict) -> bool:
    """Sprievodca is on unless the manifest says ``false`` — the template's own rule."""
    return manifest.get(GUIDE_KEY) is not False


def kit_knows_guide(version: Optional[str]) -> bool:
    """Whether the release *version* of nex-app-kit has Sprievodca."""
    if not version:
        return False
    try:
        return app_languages._key(version) >= app_languages._key(GUIDE_SINCE)
    except ValueError:
        return False


def read_manifest(root: Path) -> dict:
    """The app's manifest — raises ``OSError``/``ValueError`` when it cannot be read."""
    data = json.loads((Path(root) / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("the manifest is no JSON object")
    return data
