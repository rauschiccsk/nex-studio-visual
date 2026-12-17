"""DEV-773 — the check of the UAT guide reads the texts the frame draws as the screen shows them.

17.12.2026 Orthodox Typikon 1.3.0: the check stopped three cards for „Ako urobiť“ and three for „Prehľad“ although
both are on the screen — the left panel of nex-app-kit 0.39.0 draws them. The kit's built bundle keeps every letter
outside ASCII as an escape („Ako urobi\\u0165“), so the check, reading the bundle's strings as written, never found
them; the Staviteľ would have had to rename them and the card would no longer match the screen. The browser's own
confirmation window („OK“, „Zrušiť“) and the back arrow above a page's title („← <previous screen>“) were stopped too.
"""

from __future__ import annotations

from pathlib import Path

from backend.services import uat_guide

#: As esbuild writes the kit's bundle: letters outside ASCII escaped, a pair of escapes for a sign beyond the BMP.
KIT_BUNDLE = (
    'var e={"kit.place.howTo":"Ako urobi\\u0165","kit.nav.overview":"Preh\\u013Ead",'
    '"kit.done":"\\uD83D\\uDE00 Hotovo","kit.next":"\\u{1F642} \\u010Ealej","kit.lines":"Riadok\\nďalší",'
    "\"kit.quote\":'Povie \\'áno\\'',kit:`Ulo\\u017Ei\\u0165`};"
)

#: A card as Orthodox Typikon 1.3.0 has it (UAT_SKUSKA.md, „Sprievodca vedie k súboru Časy“), shortened.
CARD = (
    "## Sprievodca vedie k súboru Časy\n"
    "Obrazovka: Ako urobiť\n"
    "1. V ľavom paneli otvor „Ako urobiť“ a napíš cieľ.\n"
    "2. Klikni na „Prehľad“ a potom klikni na „← Obrady“.\n"
    "Očakávané: Sprievodca ukáže prvý krok.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


def _repo(tmp_path: Path, *, source: str = 'const t = "Obrady";\n') -> Path:
    src = tmp_path / "frontend" / "src"
    src.mkdir(parents=True)
    (tmp_path / "frontend" / "package.json").write_text('{"dependencies": {"nex-app-kit": "github:x#v0.39.0"}}')
    (src / "RitesPage.tsx").write_text(source)
    dist = tmp_path / "frontend" / "node_modules" / "nex-app-kit" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.js").write_text(KIT_BUNDLE)
    return tmp_path


def test_the_bundle_s_escaped_letters_are_read_as_the_screen_shows_them(tmp_path):
    texts = uat_guide.screen_texts(_repo(tmp_path))

    assert {"Ako urobiť", "Prehľad", "😀 Hotovo", "🙂 Ďalej", "Riadok ďalší", "Povie 'áno'", "Uložiť"} <= texts
    assert not [t for t in texts if "\\u" in t]


def test_a_card_naming_the_frame_s_texts_passes_as_on_the_screen(tmp_path):
    texts = uat_guide.screen_texts(_repo(tmp_path))

    assert uat_guide.problems(CARD, texts=texts) == []


def test_the_back_arrow_names_the_previous_screen_and_a_screen_the_app_has_not_is_still_named(tmp_path):
    texts = uat_guide.screen_texts(_repo(tmp_path))
    card = CARD.replace("„← Obrady“", "„← Kalendár“")

    assert uat_guide.problems(card, texts=texts) == [
        "zmena „Sprievodca vedie k súboru Časy“ menuje „← Kalendár“, ale taký nápis obrazovky aplikácie nemajú — "
        "napíš ho presne tak, ako je na obrazovke"
    ]


def test_the_browser_s_confirmation_buttons_are_on_the_screen_only_where_the_app_asks_by_the_browser(tmp_path):
    asks = 'if (!window.confirm("Stiahnuť obrad znova?")) return;\nconst t = "Obrady";\n'
    card = CARD.replace("2. Klikni na „Prehľad“", "2. Stlač „OK“ a klikni na „Prehľad“")

    with_dialog = uat_guide.screen_texts(_repo(tmp_path / "a", source=asks))
    without = uat_guide.screen_texts(_repo(tmp_path / "b"))

    assert {"OK", "Zrušiť"} <= with_dialog
    assert uat_guide.problems(card, texts=with_dialog) == []
    assert "OK" not in without
    assert any("menuje „OK“" in p for p in uat_guide.problems(card, texts=without))
