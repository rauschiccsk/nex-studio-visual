"""DEV-825 — the check of the UAT guide knows the labels the frame draws from the app's manifest.

20.12.2026 NEX Knowledge 1.5.0: the check stopped the card „Nastavenie vrátené na pôvodnú hodnotu je znova
predvolené“ for „Báza vedomostí“ — the label of a settings category in ``frontend/app.manifest.json``, which the
settings panel of the template shows as the category's card. ``src/app.ts`` imports the manifest from beside ``src``;
the check read only ``src`` and the libraries, so the Staviteľ would have had to rename a label the screen has.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.services import uat_guide

#: The card as NEX Knowledge 1.5.0 has it (UAT_SKUSKA.md), word for word.
CARD = (
    "## Nastavenie vrátené na pôvodnú hodnotu je znova predvolené\n"
    "Obrazovka: Nastavenia → Báza vedomostí\n"
    "Príprava: Prihlás sa ako správca a pozri, že pri nastavení „Najväčší súbor“ je napísané „Predvolená hodnota.“\n"
    "1. Otvor **Nastavenia** a klikni **Báza vedomostí**.\n"
    "2. Pri nastavení „Najväčší súbor“ zmeň hodnotu o 1 a klikni **Uložiť**.\n"
    "3. Vráť pôvodnú hodnotu a klikni **Uložiť**.\n"
    "Očakávané: Pri nastavení je znova napísané „Predvolená hodnota.“, nie „Zmenené“.\n"
    "Zákazník: rovnaké pre všetkých\n"
)
#: The texts of the card the app's own code holds — all but the category's label.
SOURCE = 'export const t = ["Nastavenia", "Najväčší súbor", "Uložiť", "Predvolená hodnota.", "Zmenené"];\n'
MANIFEST = {
    "settings": {"categories": [{"id": "knowledge", "label": "Báza vedomostí", "prefixes": ["knowledge_"]}]},
    "nav": [{"label": "Hľadanie", "path": "/search"}],
}
MISSING = (
    "zmena „Nastavenie vrátené na pôvodnú hodnotu je znova predvolené“ menuje „Báza vedomostí“, ale taký nápis "
    "obrazovky aplikácie nemajú — napíš ho presne tak, ako je na obrazovke"
)


def _repo(root: Path, *, app_ts: str, front: str = "frontend", manifest_at: str = "frontend/app.manifest.json") -> Path:
    (root / "frontend" / "src").mkdir(parents=True)
    (root / "frontend" / "package.json").write_text("{}")
    (root / "frontend" / "src" / "texts.ts").write_text(SOURCE)
    (root / front / "src").mkdir(parents=True, exist_ok=True)
    (root / front / "src" / "app.ts").write_text(app_ts)
    manifest = root / manifest_at
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(MANIFEST, ensure_ascii=False))
    return root


def test_a_card_naming_a_settings_category_of_the_manifest_passes(tmp_path):
    repo = _repo(tmp_path, app_ts='import data from "../app.manifest.json";\nexport const app = data;\n')

    assert uat_guide.problems(CARD, texts=uat_guide.screen_texts(repo)) == []


def test_the_public_web_s_own_manifest_counts_too(tmp_path):
    repo = _repo(
        tmp_path,
        app_ts='const m = await import("../app.manifest.json");\n',
        front="web",
        manifest_at="web/app.manifest.json",
    )

    assert uat_guide.problems(CARD, texts=uat_guide.screen_texts(repo)) == []


def test_a_file_beside_the_sources_that_no_screen_imports_is_no_screen(tmp_path):
    repo = _repo(tmp_path, app_ts="export const app = {};\n")

    assert uat_guide.problems(CARD, texts=uat_guide.screen_texts(repo)) == [MISSING]


def test_an_import_leading_out_of_the_project_is_not_read(tmp_path):
    repo = _repo(
        tmp_path / "repo",
        app_ts='import data from "../../../app.manifest.json";\n',
        manifest_at="../app.manifest.json",
    )

    assert (tmp_path / "app.manifest.json").is_file()
    assert uat_guide.problems(CARD, texts=uat_guide.screen_texts(repo)) == [MISSING]
