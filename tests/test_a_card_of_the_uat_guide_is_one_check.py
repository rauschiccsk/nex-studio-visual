"""DEV-689 — a card of the UAT test guide is one thing to check: one screen, a few steps, a short „Očakávané“.

09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV, the first change in Sprievodca: five screens in six steps and an
„Očakávané“ of five sentences. The Director: „…podľa mňa je to prekomplikované z hľadiska toho, že príliš veľa vecí
treba kontrolovať pri tejto úlohe.“ — „Príliš veľa úloh je tu na jednej karte.“ A difference of two words was lost in
it: the screen said „podľa Nastavení“ where the card wanted „podľa NEX DualBook“, and „Funguje“ was pressed. The rule
the agent writes the guide by gave the shape and no size; the verification checked only that steps and an outcome were
there.
Director: „Súhlasím, založ tiket do balíka.“
"""

from __future__ import annotations

import pytest

from backend.services import uat_guide

#: The card as NEX Finance 0.2.0 has it (docs/specs/versions/v0.2.0/UAT_SKUSKA.md), word for word.
FINANCE_CARD = (
    "## Začiatok evidencie sa nastaví sám podľa NEX DualBook\n"
    "Obrazovka: Stav načítania, Nastavenia → Systém → NEX Finance, Ručné údaje, Výkazy, Záznam zmien\n"
    "Testovacie údaje: UAT NEX DualBook toho istého zákazníka (eviduje od 01.12.2026, skúšobné faktúry v decembri "
    "2026)\n"
    "1. Otvorte `https://<adresa-inštalácie>/sync` (**Stav načítania**), kliknite **Načítať teraz** a počkajte, kým "
    "stav "
    "povie „v poriadku“.\n"
    "2. Pozrite riadok **Začiatok evidencie v NEX DualBook** v karte NEX DualBook.\n"
    "3. Otvorte **Nastavenia** → **Systém** → **NEX Finance** a pozrite položku **Začiatok evidencie v NEX "
    "DualBook**.\n"
    "4. Otvorte **Ručné údaje** a pozrite vetu nad výberom roka.\n"
    "5. Otvorte **Výkazy**, pri výkaze **Výsledok prevádzok** kliknite **Vytvoriť teraz**, vyberte rok 2026, kliknite "
    "**Vytvoriť** a po skončení **Otvoriť výkaz**.\n"
    "6. Otvorte **Záznam zmien**.\n"
    "Očakávané: Stav načítania ukazuje „december 2026 — podľa NEX DualBook“. Položka v Nastaveniach má jedinú možnosť "
    "„12/2026 · NEX DualBook“ a jej popis hovorí, že keď začiatok posiela NEX DualBook, platí jeho. Ručné údaje "
    "hovoria "
    "„Začiatok evidencie: december 2026 — podľa NEX DualBook“. Výkaz za december 2026 obsahuje decembrové skúšobné "
    "faktúry. V Zázname zmien je zápis „začiatok evidencie zmenený podľa NEX DualBook“ **len vtedy**, keď sa uložený "
    "začiatok pred načítaním od NEX DualBook líšil — na UAT MÁGERSTAV bol začiatok už ručne nastavený na 12/2026, "
    "takže "
    "tam zápis nevznikne a nie je to chyba.\n"
    "Zákazník: závisí — začiatok evidencie aj faktúry sú z NEX DualBook toho zákazníka\n"
)

#: The same change as one thing to check — what the rule asks for.
ONE_CHECK = (
    "## Začiatok evidencie v Stave načítania\n"
    "Obrazovka: Stav načítania → karta NEX DualBook\n"
    "1. Otvorte **Stav načítania**.\n"
    "2. Kliknite **Načítať teraz**.\n"
    "3. Počkajte, kým stav povie „v poriadku“.\n"
    "4. Pozrite riadok **Začiatok evidencie v NEX DualBook**.\n"
    "Očakávané: Riadok ukazuje „december 2026 — podľa NEX DualBook“. Pri ňom nie je odkaz Zmeniť v Nastaveniach.\n"
    "Zákazník: závisí — začiatok evidencie je z NEX DualBook toho zákazníka\n"
)


def test_the_card_of_nex_finance_is_too_big_and_the_check_says_what_and_by_how_much():
    assert uat_guide.problems(FINANCE_CARD) == [
        "zmena „Začiatok evidencie sa nastaví sám podľa NEX DualBook“ je na jednu kartu priveľká — obrazovky: 5 "
        "(najviac 1), kroky: 6 (najviac 4), vety v „Očakávané“: 5 (najviac 2), znaky v „Očakávané“: 592 (najviac 300); "
        "rozdeľ ju na viac zmien, každú s jednou obrazovkou a jedným výsledkom",
        # DEV-749 — the real card has test data and no word how to get them; DEV-1075 — the finding names the data
        # program too, the third way.
        "zmena „Začiatok evidencie sa nastaví sám podľa NEX DualBook“ má „Testovacie údaje:“, ale nepovie, ako ich "
        "pripraviť — doplň riadky „Príprava: …“ (kroky na obrazovkách aplikácie, tlačidlá presne ako na obrazovke), "
        "„Súbor: skuska/…“ (súbor zo skúšobnej sady verzie) alebo „Príprava údajov: skuska/….py“ (stav, ktorý "
        "obrazovky nevytvoria)",
    ]


def test_one_check_on_one_screen_passes():
    assert uat_guide.problems(ONE_CHECK) == []


@pytest.mark.parametrize(
    ("edit", "said"),
    [
        (
            ("Obrazovka: Stav načítania → karta NEX DualBook", "Obrazovka: Stav načítania, Výkazy"),
            "obrazovky: 2 (najviac 1)",
        ),
        (
            ("Obrazovka: Stav načítania → karta NEX DualBook", "Obrazovka: Stav načítania; Výkazy"),
            "obrazovky: 2 (najviac 1)",
        ),
        (("4. Pozrite", "4. Zavrite okno.\n5. Pozrite"), "kroky: 5 (najviac 4)"),
        (
            ("Zmeniť v Nastaveniach.", "Zmeniť v Nastaveniach. Výkaz je za december."),
            "vety v „Očakávané“: 3 (najviac 2)",
        ),
        (
            ("Zmeniť v Nastaveniach.", "Zmeniť v Nastaveniach.\nOčakávané: Výkaz je za december."),
            "vety v „Očakávané“: 3",
        ),
        (("Pri ňom nie je", "Pri ňom" + " veľmi" * 40 + " nie je"), "znaky v „Očakávané“: 336 (najviac 300)"),
    ],
)
def test_each_bound_is_checked_by_itself(edit, said):
    found = uat_guide.problems(ONE_CHECK.replace(*edit))

    assert len(found) == 1 and said in found[0]


@pytest.mark.parametrize(
    "sentence",
    [
        "Výkaz má dátum 1. 1. 2026 a sumu 1 000,00 €.",
        "Doklad č. 5 je v zozname.",
        "Firma MÁGERSTAV s.r.o. je v hlavičke.",
        "Stav povie „v poriadku.“",
        "Je tam s.r.o. Bratislava.",
        "Zobrazí sa doklad, napr. Faktúra a jej stav.",
    ],
)
def test_a_date_a_number_or_an_abbreviation_is_not_a_sentence_of_its_own(sentence):
    assert uat_guide.sentences(sentence) == 1


def test_the_agent_is_told_the_bounds_the_check_holds_it_to():
    rule = uat_guide.BRIEF_RULE

    assert f"najviac {uat_guide.MAX_SCREENS} obrazovka" in rule
    assert f"najviac {uat_guide.MAX_STEPS} kroky" in rule
    assert f"najviac v {uat_guide.MAX_EXPECTED_SENTENCES} krátkych vetách" in rule
    assert f"najviac {uat_guide.MAX_EXPECTED_CHARS} znakov" in rule
    assert "rozdeľ" in rule
