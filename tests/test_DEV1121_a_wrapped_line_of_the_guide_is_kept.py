"""DEV-1121 — a line of the UAT guide without a prefix continues the field above it; nothing of a card is lost.

30.12.2026 Tester UAT tried NEX Manager 1.12.1 at TIBOR. The card „Tlačidlo „Vymazať“ v potvrdení vymazania modulu“ of
1.10.0 has its „Očakávané“ on two lines — the agent hard-wraps the guide at about 120 characters — and the parser kept
only lines that start with a known prefix or a step number. Tester got „… v Nastaveniach. Po“ and wrote: „Text karty je
v zadaní odrezaný („Po…“), takže zvyšok vety som nevedel overiť.“ The size check of a card measured the cut text too, so
wrapping got a long card past it. Measured in all 125 guides in /opt/projects: 122 cards, 436 lost lines.
"""

from __future__ import annotations

from backend.services import uat_guide

#: The card as NEX Manager has it (docs/specs/versions/v1.10.0/UAT_SKUSKA.md), word for word.
DELETE_BUTTON = (
    "## Tlačidlo „Vymazať“ v potvrdení vymazania modulu\n"
    "Obrazovka: Moduly\n"
    "1. Otvor Moduly a pri ľubovoľnej aplikácii klikni na ikonu koša.\n"
    "2. Pozri tlačidlo **Vymazať** v okne potvrdenia a potom klikni na **Zrušiť**.\n"
    "Očakávané: Tlačidlo „Vymazať“ je červené podľa zvolenej témy a rovnaké ako tlačidlá vymazania v Nastaveniach. Po\n"
    "„Zrušiť“ aplikácia ostane v zozname.\n"
    "Zákazník: rovnaké pre všetkých\n"
)

#: A card with a wrapped step and a wrapped „Očakávané“ — NEX Manager 1.7.0, word for word (the step indented by the
#: agent, as Markdown continues a list item).
LANGUAGE_OF_ANOTHER = (
    "## Správca mení jazyk inému človeku\n"
    "Obrazovka: Nastavenia → záložka Používatelia\n"
    "Testovacie údaje: skúšobný účet\n"
    "1. Ako správca otvor **Nastavenia** a záložku **Používatelia**.\n"
    "2. Pozri sa na stĺpec **Jazyk** pri skúšobnom účte.\n"
    "3. Pri skúšobnom účte klikni na ikonu ceruzky (**Upraviť**).\n"
    "4. V poli **Jazyk** vyber **Magyar** a klikni **Uložiť**. Okno úpravy sa bez e-mailu nedá uložiť — ak skúšobný\n"
    "   účet e-mail nemá, vyplň ho priamo v tomto okne.\n"
    "5. V druhom prehliadači sa prihlás za skúšobný účet (alebo stránku obnov, ak už si prihlásený).\n"
    "Očakávané: Po kroku 4 je v riadku skúšobného účtu hneď **Magyar**, bez obnovenia stránky. "
    "Po kroku 5 vidí skúšobný\n"
    "účet NEX Manager po maďarsky.\n"
)


def test_a_wrapped_expectation_is_read_whole():
    (card,) = uat_guide.parse(DELETE_BUTTON).sections
    assert card.expected == [
        "Tlačidlo „Vymazať“ je červené podľa zvolenej témy a rovnaké ako tlačidlá vymazania v Nastaveniach. Po "
        "„Zrušiť“ aplikácia ostane v zozname."
    ]
    assert card.same_for_all is True


def test_a_wrapped_step_and_a_wrapped_expectation_are_read_whole_and_nothing_moves_to_another_field():
    (card,) = uat_guide.parse(LANGUAGE_OF_ANOTHER).sections
    assert card.steps == [
        "Ako správca otvor **Nastavenia** a záložku **Používatelia**.",
        "Pozri sa na stĺpec **Jazyk** pri skúšobnom účte.",
        "Pri skúšobnom účte klikni na ikonu ceruzky (**Upraviť**).",
        "V poli **Jazyk** vyber **Magyar** a klikni **Uložiť**. Okno úpravy sa bez e-mailu nedá uložiť — ak skúšobný "
        "účet e-mail nemá, vyplň ho priamo v tomto okne.",
        "V druhom prehliadači sa prihlás za skúšobný účet (alebo stránku obnov, ak už si prihlásený).",
    ]
    assert card.expected == [
        "Po kroku 4 je v riadku skúšobného účtu hneď **Magyar**, bez obnovenia stránky. Po kroku 5 vidí skúšobný účet "
        "NEX Manager po maďarsky."
    ]
    assert (card.title, card.screen, card.data) == (
        "Správca mení jazyk inému človeku",
        "Nastavenia → záložka Používatelia",
        "skúšobný účet",
    )


def test_every_field_goes_on_in_its_next_line_and_a_prefix_without_a_value_takes_it_from_there():
    (card,) = uat_guide.parse(
        "## Faktúra od skúšobného dodávateľa\n"
        "Obrazovka: Doklady →\n"
        "Prijaté faktúry\n"
        "Testovacie údaje: faktúra skúšobného dodávateľa\n"
        "s dvoma riadkami\n"
        "Príprava: V Nastaveniach zapni\n"
        "**Kontrolu DPH**.\n"
        "Príprava:\n"
        "Nahraj faktúru zo súboru.\n"
        "Súbor: skuska/faktura.pdf\n"
        "1. Otvor faktúru.\n"
        "Očakávané: Faktúra má\n"
        "dva riadky.\n"
        "Zákazník: závisí — faktúry\n"
        "zákazníka\n"
        "Nahrádza: Faktúra od dodávateľa sa otvorí\n"
        "(0.2.0)\n"
    ).sections
    assert card.screen == "Doklady → Prijaté faktúry"
    assert card.data == "faktúra skúšobného dodávateľa s dvoma riadkami"
    assert card.preparation == ["V Nastaveniach zapni **Kontrolu DPH**.", "Nahraj faktúru zo súboru."]
    assert card.files == ["skuska/faktura.pdf"]
    assert card.expected == ["Faktúra má dva riadky."]
    assert card.customer_reason == "faktúry zákazníka"
    assert card.replaced == [("Faktúra od dodávateľa sa otvorí", "0.2.0")]


def test_the_line_saying_there_is_nothing_to_try_goes_on_too():
    guide = uat_guide.parse("Nie je čo skúšať: verzia mení len\nskúšky vydania.\n")
    assert guide.nothing_to_test == "verzia mení len skúšky vydania."


def test_a_paragraph_after_a_blank_line_is_no_part_of_the_line_above():
    """NEX Manager 1.12.1 word for word: after a blank line, a note of how to clean up stands under „Nahrádza:“ —
    joined to it, the replacement would no longer read and the replaced card of 1.12.0 would come back."""
    (card,) = uat_guide.parse(
        "## Vlastníci v detaile skupiny na počítači\n"
        "Obrazovka: Skupiny → detail skupiny\n"
        "1. Pozri časti Členovia a Vlastníci.\n"
        "Očakávané: V časti Členovia je prihlasovacie meno vo vlastnom stĺpci.\n"
        "Zákazník: rovnaké pre všetkých\n"
        "Nahrádza: Vlastníci v detaile skupiny na počítači (1.12.0)\n"
        "\n"
        "Na konci skúšky odober Gabrielu zo skupiny (pri vlastníkoch aj členoch **Odobrať**) a v Nastaveniach "
        "v záložke **Používatelia** ju vymaž.\n"
    ).sections
    assert card.replaced == [("Vlastníci v detaile skupiny na počítači", "1.12.0")]
    assert card.customer == "rovnaké pre všetkých"


def test_a_heading_is_one_line_and_names_the_card():
    (card,) = uat_guide.parse("## Uloženie faktúry\nmimo karty\n1. Ulož faktúru.\nOčakávané: Uložená.\n").sections
    assert card.title == "Uloženie faktúry"
    assert card.steps == ["Ulož faktúru."]


def test_the_size_check_measures_the_whole_expectation_so_wrapping_does_not_get_a_long_card_past_it():
    first = (
        "Tlačidlo „Vymazať“ je červené podľa zvolenej témy a rovnaké ako tlačidlá vymazania v Nastaveniach, v Skupinách"
    )
    rest = " a v detaile používateľa, kde sa ukáže aj pri vymazaní člena skupiny, pri vymazaní celej skupiny a pri"
    more = " vymazaní pridelenia aplikácie, a po kliknutí na tlačidlo „Zrušiť“ aplikácia ostane v zozname modulov."
    assert len(first) <= uat_guide.MAX_EXPECTED_CHARS < len(first + rest + more)
    guide = (
        "## Tlačidlo „Vymazať“ v potvrdení vymazania modulu\n"
        "Obrazovka: Moduly\n"
        "1. Otvor Moduly a pri ľubovoľnej aplikácii klikni na ikonu koša.\n"
        f"Očakávané: {first}\n"
        f"{rest.strip()}\n"
        f"{more.strip()}\n"
        "Zákazník: rovnaké pre všetkých\n"
    )
    assert uat_guide.problems(guide) == [
        "zmena „Tlačidlo „Vymazať“ v potvrdení vymazania modulu“ je na jednu kartu priveľká — znaky v „Očakávané“: "
        f"{len(first + rest + more)} (najviac {uat_guide.MAX_EXPECTED_CHARS}); rozdeľ ju na viac zmien, každú s jednou "
        "obrazovkou a jedným výsledkom"
    ]
    assert uat_guide.problems(DELETE_BUTTON) == []
