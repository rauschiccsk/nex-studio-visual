"""DEV-749 — a card of the UAT guide is doable step by step on the screens: how to get the test data is part of its
steps, nothing asks for a server, a card waits for the day it can be tried, and the buttons it names are on the screens.

14.12.2026 NEX Inbox at MÁGERSTAV, change 10 of 71 (version 1.12.0): its steps began with „find the invoice with
NIB-032“ — and only the line of test data said the admin had to switch the AI tool's sign-in off, on no screen at all.
50 of the 71 cards had test data and none said how to get it; NEX DualBook had 8 cards possible only after the VAT
closing of December and one only „before the update“; the hint at NIB-032 named „Skúsiť znova“ where the screen had
„Vyriešiť“.
The Director: „Postup musí byť systematický a vykonateľný.“ — „Súhlasím, doplň tiket a priprav skúšku.“ —
„Súhlasím, doplň kontrolu do DEV-749.“
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from backend.services import uat_guide

#: NEX Inbox 1.12.0, change 10 — as docs/specs/versions/v1.12.0/UAT_SKUSKA.md has it.
CARD_10 = (
    "## Pri faktúre je vidieť, akú chybu ohlásil nástroj AI\n"
    "Obrazovka: Faktúry → detail faktúry\n"
    "Testovacie údaje: faktúra, pri ktorej čítanie skončilo chybou nástroja AI (v zozname s kódom NIB-032). V "
    "testovacej inštalácii ju vyrobíš tak, že správca dočasne zneplatní prihlásenie nástroja AI a pošle do schránky "
    "novú faktúru len v PDF.\n"
    "1. V ľavom paneli otvor „Front kontroly“ a nájdi faktúru s kódom NIB-032.\n"
    "2. Klikni na ňu a pozri časť s chybou v detaile faktúry.\n"
    "3. Po skúške nech správca vráti prihlásenie nástroja AI a v detaile faktúry klikni na „Skúsiť znova“.\n"
    "Očakávané: v detaile je veta „Nástroj AI vrátil chybu:“ a za ňou skutočná hláška nástroja.\n"
    "Zákazník: rovnaké pre všetkých\n"
)
#: A card done right: the data comes from a step on a screen or from the test set.
GOOD = (
    "## Dobropis sa prepojí s pôvodnou faktúrou\n"
    "Obrazovka: Faktúry → detail faktúry\n"
    "Testovacie údaje: faktúra a dobropis k nej\n"
    "Príprava: Pošli e-mailom do schránky inštalácie faktúru zo sady.\n"
    "Súbor: skuska/28a-faktura.xml\n"
    "1. Otvor dobropis a klikni na „Pôvodná faktúra“.\n"
    "Očakávané: otvorí sa pôvodná faktúra.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


def _problems(card: str, **kwargs) -> list[str]:
    return uat_guide.problems(card, **kwargs)


# ── how the data comes about ────────────────────────────────────────────────────────────────────────────────────────


def test_test_data_without_a_word_how_to_get_them_stops_the_card():
    found = _problems(CARD_10)

    assert any(
        p.startswith("zmena „Pri faktúre je vidieť, akú chybu ohlásil nástroj AI“ má „Testovacie údaje:“, ale nepovie")
        for p in found
    )


@pytest.mark.parametrize(
    "how",
    ["Príprava: V Dodávateľoch klikni na „Pridať dodávateľa“.\n", "Súbor: skuska/10-faktura.pdf\n"],
)
def test_a_preparation_step_or_a_file_of_the_set_says_how(how):
    card = GOOD.replace("Príprava: Pošli e-mailom do schránky inštalácie faktúru zo sady.\n", "").replace(
        "Súbor: skuska/28a-faktura.xml\n", ""
    )
    card = card.replace("1. Otvor", how + "1. Otvor")

    assert _problems(card) == []


def test_the_preparation_and_the_files_are_read_in_order():
    (section,) = uat_guide.parse(GOOD).sections

    assert section.preparation == ["Pošli e-mailom do schránky inštalácie faktúru zo sady."]
    assert section.files == ["skuska/28a-faktura.xml"]


# ── nothing off the screens ─────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "line",
    [
        "Príprava: Správca dočasne zneplatní prihlásenie nástroja AI.",
        "Príprava: V termináli spusti skript.",
        "Príprava: Nastav premennú prostredia NEX_ENVIRONMENT.",
        "1. Požiadaj Poradcu, aby zo záznamu servera spočítal odpovede.",
        "Príprava: Uprav súbor .env a reštartuj aplikáciu.",
        "Príprava: Zastav kontajner NEX DualBook.",
        "Príprava: NEX DualBook je dočasne nedostupný.",
    ],
)
def test_a_step_the_manager_cannot_do_on_a_screen_stops_the_card(line):
    card = GOOD.replace("1. Otvor dobropis", line + "\n1. Otvor dobropis")

    assert any("chce krok mimo obrazovky aplikácie" in p for p in _problems(card))


@pytest.mark.parametrize(
    "line",
    ["1. V Prevodných príkazoch klikni na „Nový príkaz“.", "1. Pozri stav servera NEX Genesis na Prehľade."],
)
def test_a_payment_order_or_a_server_seen_on_a_screen_is_no_step_off_the_screens(line):
    card = GOOD.replace("1. Otvor dobropis a klikni na „Pôvodná faktúra“.", line)

    assert not any("mimo obrazovky" in p for p in _problems(card))


def test_the_card_10_of_nex_inbox_is_refused_for_the_sign_in_switched_off():
    """The off-screen step was in the test data — the Manažér would still have nothing to do it with."""
    assert any("(„prihlásenie nástroja AI“)" in p for p in _problems(CARD_10))


# ── when ────────────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("when", "available_from", "at_deploy"),
    [
        ("Kedy: od 1. 1. 2027", date(2027, 1, 1), False),
        ("Kedy: od 1.2.2027 — po uzávierke januára", date(2027, 2, 1), False),
        ("Kedy: pri aktualizácii", None, True),
        ("Kedy: pri nasadení", None, True),
    ],
)
def test_the_day_a_change_can_be_tried_from_and_the_update_are_read(when, available_from, at_deploy):
    (section,) = uat_guide.parse(GOOD + when + "\n").sections

    assert (section.available_from, section.at_deploy) == (available_from, at_deploy)
    assert _problems(GOOD + when + "\n") == []


def test_a_change_asking_for_something_before_the_update_is_tried_at_the_update():
    """NEX DualBook 0.4.0, change 66 „Pred aktualizáciou…“ — the parser of the cockpit did not see it."""
    card = GOOD.replace("1. Otvor dobropis", "1. Pred aktualizáciou si poznač počet dokladov.\n2. Otvor dobropis")
    (section,) = uat_guide.parse(card).sections

    assert section.at_deploy is True


@pytest.mark.parametrize("when", ["Kedy: v januári", "Kedy: od 31. 2. 2027", "Kedy: keď bude uzávierka"])
def test_a_when_the_cockpit_cannot_read_is_named(when):
    assert any("ktorému NEX Studio Visual nerozumie" in p for p in _problems(GOOD + when + "\n"))


# ── the files of the test set ───────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["10-faktura.pdf", "skuska/../../.env", "/etc/passwd", "skuska/a b.pdf"])
def test_a_file_outside_the_test_set_is_refused(path):
    card = GOOD.replace("Súbor: skuska/28a-faktura.xml", f"Súbor: {path}")

    assert any("súbor patrí do sady verzie" in p for p in _problems(card))


def test_a_file_the_set_does_not_have_is_named_and_one_it_has_passes():
    assert any("v skúšobnej sade verzie nie je" in p for p in _problems(GOOD, has_file=lambda name: False))
    assert _problems(GOOD, has_file=lambda name: name == "skuska/28a-faktura.xml") == []


# ── the buttons are named as on the screens ─────────────────────────────────────────────────────────────────────────


def test_a_button_the_screens_do_not_have_is_named():
    texts = {"Front kontroly", "Vyriešiť", "Áno, znovu spracovať"}

    assert (
        "zmena „Pri faktúre je vidieť, akú chybu ohlásil nástroj AI“ menuje „Skúsiť znova“, ale taký nápis obrazovky "
        "aplikácie nemajú — napíš ho presne tak, ako je na obrazovke" in uat_guide.problems(CARD_10, texts=texts)
    )


def test_quoted_and_bold_names_and_each_part_of_a_menu_path_are_checked():
    text = "Otvor „Nastavenia → Systém“, klikni na **Načítať teraz** a stlač „Prevziať vybrané (N)“."

    assert uat_guide.named("klikni na " + text) == ["Načítať teraz", "Prevziať vybrané (N)"]
    assert uat_guide.named("V ľavom paneli otvor „Nastavenia → Systém“.") == ["Nastavenia", "Systém"]
    card = GOOD.replace("1. Otvor dobropis a klikni na „Pôvodná faktúra“.", "1. " + text)
    texts = {"Pôvodná faktúra", "Načítať teraz", "Prevziať vybrané ({n})"}

    assert uat_guide.problems(card, texts=texts) == []
    assert any("menuje „Načítať teraz“" in p for p in uat_guide.problems(card, texts=texts - {"Načítať teraz"}))


def test_without_the_texts_of_the_screens_no_button_is_named_on_a_guess():
    assert not any("menuje" in p for p in uat_guide.problems(CARD_10, texts=None))


def _repo(tmp_path: Path, *, kit_dist: bool) -> Path:
    src = tmp_path / "frontend" / "src"
    src.mkdir(parents=True)
    (tmp_path / "frontend" / "package.json").write_text('{"dependencies": {"nex-app-kit": "github:x#v0.38.0"}}')
    (src / "InvoiceDetail.tsx").write_text(
        "export const A = () => (\n  <Button onClick={retry}>\n    Vyriešiť\n  </Button>\n);\n"
        'const t = "Front kontroly";\n'
        "const n = `Prevziať vybrané (${count})`;\n"
    )
    (src / "InvoiceDetail.test.tsx").write_text('const x = "Iba v skúške";\n')
    if kit_dist:
        dist = tmp_path / "frontend" / "node_modules" / "nex-app-kit" / "dist"
        dist.mkdir(parents=True)
        (dist / "index.js").write_text('var e={"kit.guiding.newGoal":"Nový cieľ"};')
    return tmp_path


def test_the_texts_of_the_screens_come_from_the_sources_and_the_frame_libraries(tmp_path):
    texts = uat_guide.screen_texts(_repo(tmp_path, kit_dist=True))

    assert {"Vyriešiť", "Front kontroly", "Prevziať vybrané (${count})", "Nový cieľ"} <= texts
    assert "Iba v skúške" not in texts


def test_a_frame_library_that_is_not_there_to_read_checks_no_name(tmp_path):
    assert uat_guide.screen_texts(_repo(tmp_path, kit_dist=False)) is None
    assert uat_guide.screen_texts(tmp_path / "bez-frontendu") is None


# ── the brief teaches it ────────────────────────────────────────────────────────────────────────────────────────────


def test_every_task_brief_teaches_the_preparation_the_files_the_day_the_replacement_and_the_screens():
    rule = uat_guide.BRIEF_RULE.format(path="docs/specs/versions/v1.0.0/UAT_SKUSKA.md")

    for line in ("Príprava:", "Súbor: skuska/", "Kedy: pri nasadení | pri aktualizácii | od", "Nahrádza:"):
        assert line in rule
    assert "Karta musí byť vykonateľná na obrazovkách" in rule


async def test_the_verification_names_a_button_the_apps_screens_do_not_have(db_session, monkeypatch, tmp_path):
    """The verification hands the check the texts of the app's screens — the case of NIB-032: „Skúsiť znova“ named,
    „Vyriešiť“ on the screen."""
    from backend.services import orchestrator
    from tests.test_uat_shows_what_to_try import _msgs, _verify

    card = GOOD.replace(
        "1. Otvor dobropis a klikni na „Pôvodná faktúra“.", "1. V detaile faktúry klikni na „Skúsiť znova“."
    )
    version = _verify(
        db_session,
        monkeypatch,
        tmp_path,
        lambda v: {
            uat_guide.relative_path(v.version_number): card,
            "frontend/package.json": '{"name": "app"}\n',
            "frontend/src/InvoiceDetail.tsx": "export const A = () => <button>Vyriešiť</button>;\n",
        },
    )

    await orchestrator.run_dispatch(db_session, version.id)

    verdict = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"][-1]
    assert verdict.payload["verdict"] == "FAIL"
    assert "menuje „Skúsiť znova“, ale taký nápis obrazovky aplikácie nemajú" in verdict.payload["findings"][-1]["text"]


def test_the_auditor_judges_what_the_mechanics_cannot_see():
    charter = (Path(__file__).resolve().parents[1] / "templates" / "auditor-charter.md").read_text(encoding="utf-8")

    assert "**Návod na skúšku je vykonateľný (DEV-749, DEV-751)**" in charter
    assert "nie na obrazovke, kam karta Manažéra posiela" in charter
    assert "jeden stav\n  pod dvoma menami" in charter
