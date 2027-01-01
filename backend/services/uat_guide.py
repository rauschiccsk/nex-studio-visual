"""What to try in UAT — the test guide the AI Agent writes beside a version, and what the UAT tab shows (DEV-90).

12.10.2026 the Director: „V záložke UAT by som privýtal súhrn toho čo mám otestovať v novej verzii.“
The release notes say what changed, never how to try it, so he dug it out of the documentation.

The agent writes ``docs/specs/versions/v<N>/UAT_SKUSKA.md`` while it builds — every task that changes what a user
sees or does adds its steps (the rule is in each task's brief, :data:`BRIEF_RULE`, so a running build gets it too).
The verification stage checks the guide mechanically (:func:`problems`), like the English-code check: missing or without
steps, the version does not pass and the agent completes it in the fix. The UAT tab reads the guide of the commit
that was verified; a version from before the rule shows the changes of its release notes instead.

One shape, read by everybody — the brief shows it to the agent (:data:`BRIEF_RULE`), the check and the tab parse
it: a ``##`` heading per change as a user names it, then the screen (:data:`SCREEN_PREFIX`), optional test data
(:data:`DATA_PREFIX`), numbered steps and what has to happen (:data:`EXPECTED_PREFIX`). A version that changes
nothing a user can try says so in one line instead (:data:`NOTHING_PREFIX` and why).

DEV-340 — one guide serves every customer, so it never writes a customer's address out: it writes a placeholder
(:data:`PLACEHOLDERS`) and the UAT tab puts the full address of the customer being tried in its place, as a link.
10.11.2026 Author Asistent 1.0.1 told the Manažér „https://<adresa-inštalácie>/api/v1/health“ and left the address to
him, while the cockpit knew TATA's; Career Asistent 1.1.0 wrote ICC's address out, wrong for any other customer.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import zipfile
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from backend.services.release_note_writer import version_notes_dir

FILE_NAME = "UAT_SKUSKA.md"
GIT_TIMEOUT_S = 15

SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
STEP_RE = re.compile(r"^\d+[.)]\s+(.+?)\s*$")
SCREEN_PREFIX = "Obrazovka:"
DATA_PREFIX = "Testovacie údaje:"
EXPECTED_PREFIX = "Očakávané:"
NOTHING_PREFIX = "Nie je čo skúšať:"
#: DEV-634 — whether trying the change depends on the customer: the same code at every customer is tried once (its
#: „Vyskúšané“ counts at every other customer of the version), one that depends on the customer — its data, the
#: settings of its installation, its connections, the transfer of its old records — is tried at each. 05.12.2026 NEX
#: Manager 1.8.0 at three customers: 2 of its 8 changes depended on the customer. The Director: „…čo by sme urobili
#: takto, ak tam už budeme mať 50+. Preto pre ďaľšie firmy ponúkať len to čo skutočne závisí od zákazníka.“
CUSTOMER_PREFIX = "Zákazník:"
#: DEV-690 — a change that needs another app of the cockpit in the same customer's UAT, in a version at least:
#: „Predpoklad: NEX DualBook 0.5.0“. Sprievodca lets it wait until that version runs there.
PREREQUISITE_PREFIX = "Predpoklad:"
#: The app, then its version as Slovak writes it: „0.5.0“, „od verzie 0.5.0“, „vo verzii 0.5.0 alebo novšej“, „(0.5.0)“,
#: „aspoň v0.5.0“, „0.5“.
_PREREQUISITE_RE = re.compile(
    r"^(?P<app>.+?)[\s(]+(?:(?:od|vo|aspoň|najmenej)\s+)*(?:verzi[aeiu]\s+|v)?(?P<version>\d+\.\d+(?:\.\d+)?)\b"
)
SAME_FOR_ALL = "rovnaké pre všetkých"
DEPENDS = "závisí"
#: DEV-727 — a change tried only at the moment of a deployment (a value noted before it and compared after it):
#: „Kedy: pri nasadení“. In UAT the version already runs, so Sprievodca offers it at the deployment to PROD.
#: 11.12.2026 NEX Inbox 1.12.0 at MÁGERSTAV — „Ešte pred nasadením 1.12.0 si … poznač…“ in a UAT running 2.1.0; the
#: Director: „…absolútne nie je jasné čo máme robiť.“
WHEN_PREFIX = "Kedy:"
AT_DEPLOY = "pri nasadení"
#: A guide without the line says it by what it asks to do: something „pred nasadením“ (before the deployment — gone
#: in UAT, where the version runs), or a check on the production installation („ostrá inštalácia“). „Po nasadení
#: otvor…“ alone, or „ako pred nasadením“ in the expectation, is an ordinary change — 11.12.2026 that reading marked
#: NEX Inbox 1.12.0's changes 6, 8 and 14, which the Manažér tries in UAT.
_BEFORE_DEPLOY_RE = re.compile(r"\bpred\s+nasaden", re.IGNORECASE)
_PRODUCTION_RE = re.compile(r"\bostr\w*\s+inštaláci", re.IGNORECASE)
#: DEV-749 — a change tried only when an installation is updated from an older version („Pred aktualizáciou…“): like
#: a deployment, gone in a UAT that already runs the version. 14.12.2026 NEX DualBook 0.4.0, its change 66.
AT_UPDATE = "pri aktualizácii"
_BEFORE_UPDATE_RE = re.compile(r"\bpred\s+aktualizáci", re.IGNORECASE)
#: DEV-749 — a change that can be tried only from a day on („Kedy: od 1. 1. 2027“ — a VAT closing of December exists
#: only once December is over). Sprievodca lets it wait until that day. 14.12.2026 NEX DualBook: 8 such cards said
#: nothing.
_FROM_RE = re.compile(r"^od\s+(?P<day>\d{1,2})\.\s*(?P<month>\d{1,2})\.\s*(?P<year>\d{4})\b")

#: DEV-749 — how the test data comes about: one line per step the Manažér does on the screens before step 1 (of this
#: app or another app of the cockpit), buttons named as on the screen. 14.12.2026 NEX Inbox 1.12.0, change 10 of 71:
#: its steps began with „find the invoice with NIB-032“, and only its line of test data said the admin had to switch the
#: AI tool's sign-in off — on no screen at all. 50 of the 71 cards of that test had test data and not one said how to
#: get it. The Director: „Postup musí byť systematický a vykonateľný.“
PREPARATION_PREFIX = "Príprava:"
#: DEV-751 — a file of the version's test set the card uses (an invoice in PDF, an e-invoice, a bank statement, a file
#: to import), kept beside the guide in :data:`TEST_SET_DIR` and offered for download by the UAT tab.
FILE_PREFIX = "Súbor:"
TEST_SET_DIR = "skuska"
#: DEV-1075 — test data no screen can make (a VAT period already over while the UAT ledger starts this month, a bank
#: movement without its pair, an invoice from NEX Genesis with a warning): a Python program of the test set that NEX
#: Studio Visual runs in the app's UAT backend before the card (:mod:`backend.services.skusac.data_program`).
#: 29.12.2026 NEX DualBook 0.8.2 at MÁGERSTAV: seven cards of the VAT closing ended „Pre človeka“.
PROGRAM_PREFIX = "Príprava údajov:"
PROGRAM_SUFFIX = ".py"
_FILE_RE = re.compile(rf"^{TEST_SET_DIR}/(?!.*\.\.)[^\s\\]+$")
#: DEV-750 — a change of this version that changes what a card of an older version describes: „Nahrádza: <nadpis>
#: (<verzia>)“. The UAT tab does not offer the replaced card as one to try. 14.12.2026 NEX DualBook: „Správa“ became
#: „Firma a evidencia“, „Zmeniť“ and „Odstrániť“ a pencil and a bin, three colour themes went — the old cards stayed.
REPLACES_PREFIX = "Nahrádza:"
#: DEV-750 — the project's note of replacements for versions already released, whose verified guides no longer change:
#: „## <prečo>“ and „Nahrádza: <nadpis> (<verzia>)“ lines, read as the project has it now.
SUPPLEMENT_PATH = "docs/specs/UAT_NAHRADY.md"
_REPLACES_RE = re.compile(r"^(?P<title>.+?)\s*\((?:verzia\s+)?v?(?P<version>\d+\.\d+\.\d+)\)\s*$")
#: DEV-749 — what the Manažér cannot do on any screen: a server, its configuration, its log, its database. Such a
#: check belongs to the release gate, never to a card. „Prevodný príkaz“ (a payment order) is no command line.
_OFF_SCREEN_RE = re.compile(
    r"(?<!\w)(?:terminál\w*|príkazov\w+\s+riad\w*|kontajner\w*|docker\w*|premenn\w+\s+prostredia|záznam\w*\s+servera"
    r"|log\w*\s+servera|na\s+serveri|\.env\b|SSH|SQL|prihlásen\w*\s+(?:nástroja\s+)?AI|dočasne\s+nedostupn\w*)",
    re.IGNORECASE,
)
#: DEV-749 — a button, a tab or a menu item the card names after the verb that uses it, quoted („…“) or bold (**…**).
_NAMED_RE = re.compile(
    r"(?:tlačidl\w*|klikn\w*(?:\s+na)?|stlač\w*|zvoľ\w*|vyber\w*|záložk\w*|položk\w*|paneli\s+otvor\w*)\s+(?:na\s+)?"
    r"(?:„(?P<quoted>[^“”„]{2,60})[“”]|\*\*(?P<bold>[^*]{2,60})\*\*)",
    re.IGNORECASE,
)

#: DEV-340 — the placeholder the guide writes for an address of the installation, by frontend (``""`` is the
#: installation's main address, the others a Web project's frontends — :mod:`project_surfaces`). The first one is the
#: shape Author Asistent's agent came to by itself.
PLACEHOLDERS = {"": "<adresa-inštalácie>", "admin": "<adresa-administrácie>", "web": "<adresa-webu>"}
_ADDRESS_RULE = (
    "Adresu aplikácie nepíš natvrdo — návod je jeden pre všetkých zákazníkov: píš `https://"
    + PLACEHOLDERS[""]
    + "` a za ňu cestu (napríklad `https://"
    + PLACEHOLDERS[""]
    + "/api/v1/health`), v projekte s administráciou a webom `https://"
    + PLACEHOLDERS["admin"]
    + "` a `https://"
    + PLACEHOLDERS["web"]
    + "`. Panel UAT na to miesto dosadí celú adresu zákazníka, u ktorého Manažér skúša, ako odkaz. "
)

#: DEV-689 — a card is one thing to check. 09.12.2026 NEX Finance 0.2.0, the first change in Sprievodca: five screens in
#: six steps and an „Očakávané“ of five sentences; a difference of two words was lost in it and „Funguje“ was pressed.
#: The Director: „Príliš veľa úloh je tu na jednej karte.“ The brief tells the agent these bounds and the verification
#: holds the guide to them (:func:`problems`) — one source for both.
MAX_SCREENS = 1
MAX_STEPS = 4
MAX_EXPECTED_SENTENCES = 2
MAX_EXPECTED_CHARS = 300
#: The end of a sentence: its mark, closing quotes, then a capital (after an opening quote) or the end of the text — so
#: a date (1. 1. 2026), a number (č. 5) or an abbreviation before a small letter (s.r.o. je) ends none.
_SENTENCE_END_RE = re.compile(r"[.!?…][“”\"»)]*(?=\s+[„\"«(]?[A-ZÁÄČĎÉÍĹĽŇÓÔŔŠŤÚÝŽ]|\s*$)")
_SCREEN_SPLIT_RE = re.compile(r"[,;]")
#: An abbreviation's period ends no sentence, before a capital too („napr. Faktúra“, „s.r.o. Bratislava“).
_ABBREVIATION_RE = re.compile(
    r"\b(?:napr|resp|tzn|tj|atď|č|spol|ul|ing|mgr|obr|tab|kap|cca|s\.\s?r\.\s?o|a\.\s?s|t\.\s?j)\.", re.IGNORECASE
)
_CARD_RULE = (
    f"Každá zmena je jedna vec na kontrolu: najviac {MAX_SCREENS} obrazovka (cesta k nej cez „→“ je stále jedna), "
    f"najviac {MAX_STEPS} kroky a „Očakávané“ najviac v {MAX_EXPECTED_SENTENCES} krátkych vetách (najviac "
    f"{MAX_EXPECTED_CHARS} znakov) — jeden výsledok, ktorý Manažér uvidí. Zmenu, ktorá sa ukáže na viacerých "
    "obrazovkách, rozdeľ na viac zmien, každú s vlastným nadpisom; výnimky pre konkrétneho zákazníka do „Očakávané“ "
    "nepíš. "
)

#: The rule every Programovanie task brief carries (new version and fast fix alike). The path is filled in.
BRIEF_RULE = (
    "NÁVOD NA SKÚŠKU V UAT (DEV-90): Manažér skúša verziu v UAT podľa súboru `{path}`. Keď táto úloha mení to, čo "
    "používateľ vidí alebo robí, doplň do neho (založ ho, keď ešte nie je) zmenu presne v tomto tvare, po slovensky "
    "a bez technického žargónu:\n"
    "## <zmena tak, ako ju pomenuje používateľ>\n"
    "Obrazovka: <kde to nájde — jedna obrazovka>\n"
    "Testovacie údaje: <čo karta potrebuje> (len keď treba)\n"
    "Príprava: <ako to Manažér pripraví — jeden krok na obrazovke tejto alebo inej aplikácie NEX Studio Visual, "
    "tlačidlá presne ako na obrazovke> (riadok na každý krok; povinné, keď má karta Testovacie údaje)\n"
    "Súbor: skuska/<meno súboru> (súbor zo skúšobnej sady verzie — faktúra v PDF, eFaktúra, výpis z banky, súbor na "
    "import; ulož ho vedľa návodu do priečinka `skuska/`, len so skúšobnými stranami a PDF s nápisom „SKÚŠOBNÝ "
    "DOKLAD“; NEX Studio Visual ho Manažérovi ponúkne na stiahnutie)\n"
    "Príprava údajov: skuska/<meno>.py (len keď karta potrebuje stav, ktorý sa na obrazovkách vytvoriť nedá — "
    "napríklad evidencia od už skončeného obdobia DPH, pohyb na výpise bez páru, doklad z NEX Genesis s upozornením: "
    "program v Pythone vedľa návodu v `skuska/`, ktorý NEX Studio Visual spustí v backende inštalácie UAT pred kartou "
    "ako súbor, z pracovného priečinka backendu, s celou skúšobnou sadou verzie vedľa seba (`__file__` aj súbory v "
    '`skuska/` platia ako pri vlastnej skúške) a na vstupe (stdin) dostane JSON `{{"card": "<nadpis karty>"}}`; '
    "stav pripraví kódom aplikácie, dá sa spustiť opakovane, posledným riadkom výstupu po slovensky povie, čo "
    "pripravil, a keď ho pripraviť nevie, skončí chybou)\n"
    "1. <krok — kam kliknúť, čo zadať; tlačidlá presne tak, ako sú na obrazovke>\n"
    "2. <ďalší krok>\n"
    "Očakávané: <čo sa má stať>\n"
    "Zákazník: rovnaké pre všetkých | závisí — <prečo>\n"
    "Predpoklad: <meno inej aplikácie, ako ho má NEX Studio Visual> <najnižšia verzia> (len keď zmena potrebuje inú "
    "aplikáciu v UAT toho istého zákazníka, napríklad `Predpoklad: NEX DualBook 0.5.0`)\n"
    "Kedy: pri nasadení | pri aktualizácii | od <d. m. rrrr> (len keď sa zmena dá vyskúšať iba v okamihu nasadenia — "
    "napríklad hodnota, ktorú si treba zapísať pred nasadením a porovnať po ňom —, iba pri aktualizácii zo staršej "
    "verzie, alebo až od určitého dňa, napríklad uzávierka DPH za december `Kedy: od 1. 1. 2027`; NEX Studio Visual "
    "ju dovtedy odloží)\n"
    "Nahrádza: <nadpis karty staršej verzie> (<jej verzia>) (len keď táto úloha mení obrazovku, slovo alebo "
    "tlačidlo, ktoré opisuje karta staršej verzie — NEX Studio Visual starú kartu potom neponúkne; kartu už vydanej "
    "verzie, ktorá prestala platiť bez tvojej zmeny, zapíš do `docs/specs/UAT_NAHRADY.md` ako „## <prečo>“ a pod ním "
    "„Nahrádza: <nadpis> (<verzia>)“)\n"
    "Karta musí byť vykonateľná na obrazovkách: nič, čo Manažér neurobí na obrazovke (server, terminál, premenná "
    "prostredia, záznam servera, databáza), do návodu nepíš — také overenie patrí do skúšky vydania. Stav, ktorý UAT "
    "nemá a obrazovky ho nevytvoria, priprav riadkom `Príprava údajov:`; `Kedy: od …` napíš, len keď ho nepripraví ani "
    "program — karta s podmienkou, ktorú UAT nesplní, to musí povedať už v návode. Tlačidlá, "
    "záložky a položky píš presne tak, ako ich ukazuje obrazovka, na ktorej sú — Verifikácia ich porovná s textami "
    "aplikácie. "
    + _ADDRESS_RULE
    + _CARD_RULE
    + "Pri každej zmene povedz riadkom `Zákazník:`, či jej skúška závisí od zákazníka: `rovnaké pre všetkých`, keď je "
    "to ten istý kód a to isté správanie u každého zákazníka (Manažér ju vyskúša raz, u ostatných sa počíta ako "
    "overená), alebo `závisí — <prečo>`, keď výsledok závisí od jeho údajov, nastavenia jeho inštalácie, jeho "
    "prepojení či prenosu jeho starých záznamov (vyskúša ju u každého). "
    + "Najdôležitejšie zmeny daj navrch. Keď úloha nemení nič, čo by sa dalo vyskúšať, súbor nemeň; keď celá verzia "
    "nemení nič viditeľné, napíš doň jediný riadok `Nie je čo skúšať: <prečo>`. Verifikácia návod skontroluje — "
    "bez neho verzia neprejde."
)


@dataclass
class Section:
    title: str
    screen: Optional[str] = None
    data: Optional[str] = None
    steps: list[str] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)
    #: DEV-634 — the line :data:`CUSTOMER_PREFIX` as written, ``None`` without it.
    customer: Optional[str] = None
    #: DEV-690 — the line :data:`PREREQUISITE_PREFIX` as written, ``None`` without it.
    requires: Optional[str] = None
    #: DEV-727 — the line :data:`WHEN_PREFIX` as written, ``None`` without it.
    when: Optional[str] = None
    #: DEV-749 — the lines :data:`PREPARATION_PREFIX`, in order.
    preparation: list[str] = field(default_factory=list)
    #: DEV-751 — the lines :data:`FILE_PREFIX`: paths in the version's test set, relative to the guide's directory.
    files: list[str] = field(default_factory=list)
    #: DEV-750 — the lines :data:`REPLACES_PREFIX` as written.
    replaces: list[str] = field(default_factory=list)
    #: DEV-1075 — the lines :data:`PROGRAM_PREFIX`: programs of the version's test set that prepare the card's data.
    programs: list[str] = field(default_factory=list)

    @property
    def at_deploy(self) -> bool:
        """The change is tried at the moment of a deployment — the guide says „Kedy: pri nasadení“ (or, DEV-749, „Kedy:
        pri aktualizácii“), or (a guide without the line) its title or steps tie it to the deployment or the update."""
        said = (self.when or "").casefold()
        if said:
            return said.startswith(AT_DEPLOY) or said.startswith(AT_UPDATE)
        asked = (self.title, *self.steps)
        return any(
            _BEFORE_DEPLOY_RE.search(text) or _PRODUCTION_RE.search(text) or _BEFORE_UPDATE_RE.search(text)
            for text in asked
        )

    @property
    def available_from(self) -> Optional[date]:
        """DEV-749 — the day from which the change can be tried („Kedy: od 1. 1. 2027“), ``None`` when the guide names
        none (or a day that does not exist — :func:`problems` says so)."""
        found = _FROM_RE.match((self.when or "").strip().casefold())
        if not found:
            return None
        try:
            return date(int(found.group("year")), int(found.group("month")), int(found.group("day")))
        except ValueError:
            return None

    @property
    def replaced(self) -> list[tuple[str, str]]:
        """DEV-750 — ``(title, version)`` of each older card this change replaces; a line in another shape is left out
        here and named by :func:`problems`."""
        return [(m.group("title").strip(), m.group("version")) for m in map(_REPLACES_RE.match, self.replaces) if m]

    @property
    def prerequisite(self) -> Optional[tuple[str, str]]:
        """``(the app, the least version)`` the change needs in the customer's UAT — ``None`` without the line or when
        it names no version."""
        found = _PREREQUISITE_RE.match(self.requires or "")
        return (found.group("app").strip(), found.group("version")) if found else None

    @property
    def same_for_all(self) -> Optional[bool]:
        """``True`` the same at every customer (tried once), ``False`` it depends on the customer (tried at each),
        ``None`` the guide does not say — a guide from before DEV-634: tried at each, never skipped on a guess."""
        said = (self.customer or "").casefold()
        if said.startswith(SAME_FOR_ALL):
            return True
        if said.startswith(DEPENDS):
            return False
        return None

    @property
    def customer_reason(self) -> Optional[str]:
        """Why the change depends on the customer — what follows „závisí“."""
        if self.same_for_all is not False or self.customer is None:
            return None
        return self.customer[len(DEPENDS) :].strip(" —–-:,") or None


@dataclass
class Guide:
    sections: list[Section] = field(default_factory=list)
    #: The line (:data:`NOTHING_PREFIX`) saying the version changes nothing a user can try — and why.
    nothing_to_test: Optional[str] = None


def path_for(repo: Path, version_number: str) -> Path:
    return version_notes_dir(repo, version_number) / FILE_NAME


def relative_path(version_number: str) -> str:
    return path_for(Path("."), version_number).as_posix().removeprefix("./")


#: DEV-1121 — the field a line wrote, so that a line without a prefix of its own can go on with it: who holds it, its
#: name, and whether its prefix came without a value (the value then starts on the next line).
_Above = tuple[object, str, bool]


def _continue(above: _Above, line: str) -> _Above:
    """DEV-1121 — *line*, which has no prefix of its own, goes on with the field the line above wrote, joined with a
    space: the last step, the last „Očakávané“, the line „Testovacie údaje:“ … The agent hard-wraps the guide at about
    120 characters, so one sentence lies on two lines. 30.12.2026 Tester UAT got the „Očakávané“ of NEX Manager 1.10.0
    cut at „Po“ — „Text karty je v zadaní odrezaný („Po…“), takže zvyšok vety som nevedel overiť.“ — and the size check
    (:func:`_too_big`) measured the cut text; 122 cards in 5 projects had lost 436 lines."""
    holder, name, fresh = above
    value = getattr(holder, name)
    if not isinstance(value, list):
        setattr(holder, name, f"{value} {line}" if value else line)
    elif fresh or not value:
        value.append(line)
    else:
        value[-1] = f"{value[-1]} {line}" if value[-1] else line
    return holder, name, False


def parse(text: str) -> Guide:
    """The guide's sections. DEV-1121 — a line without a prefix continues the field above it (:func:`_continue`); a
    blank line ends the field, as it ends a paragraph in Markdown — the paragraph after it is no part of the line above
    (NEX Manager 1.12.1 writes „Na konci skúšky odober Gabrielu…“ under its „Nahrádza:“ after a blank line, and joined
    to it the replacement would no longer read). A heading is one line — it names the card, and is never continued."""
    guide = Guide()
    current: Optional[Section] = None
    above: Optional[_Above] = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            above = None
            continue
        if line.startswith(NOTHING_PREFIX):
            guide.nothing_to_test = line[len(NOTHING_PREFIX) :].strip() or None
            above = (guide, "nothing_to_test", False)
            continue
        heading = SECTION_RE.match(line)
        if heading:
            current = Section(title=heading.group(1))
            guide.sections.append(current)
            above = None
            continue
        if current is None:
            if above is not None:
                above = _continue(above, line)
            continue
        step = STEP_RE.match(line)
        if step:
            current.steps.append(step.group(1))
            above = (current, "steps", False)
        elif line.startswith(EXPECTED_PREFIX):
            current.expected.append(line[len(EXPECTED_PREFIX) :].strip())
            above = (current, "expected", False)
        elif line.startswith(SCREEN_PREFIX):
            current.screen = line[len(SCREEN_PREFIX) :].strip() or None
            above = (current, "screen", False)
        elif line.startswith(DATA_PREFIX):
            current.data = line[len(DATA_PREFIX) :].strip() or None
            above = (current, "data", False)
        elif line.startswith(CUSTOMER_PREFIX):
            current.customer = line[len(CUSTOMER_PREFIX) :].strip() or None
            above = (current, "customer", False)
        elif line.startswith(PREREQUISITE_PREFIX):
            current.requires = line[len(PREREQUISITE_PREFIX) :].strip() or None
            above = (current, "requires", False)
        elif line.startswith(WHEN_PREFIX):
            current.when = line[len(WHEN_PREFIX) :].strip() or None
            above = (current, "when", False)
        elif line.startswith(PROGRAM_PREFIX):
            said = line[len(PROGRAM_PREFIX) :].strip().strip("`")
            if said:
                current.programs.append(said)
            above = (current, "programs", not said)
        elif line.startswith(PREPARATION_PREFIX):
            said = line[len(PREPARATION_PREFIX) :].strip()
            if said:
                current.preparation.append(said)
            above = (current, "preparation", not said)
        elif line.startswith(FILE_PREFIX):
            said = line[len(FILE_PREFIX) :].strip().strip("`")
            if said:
                current.files.append(said)
            above = (current, "files", not said)
        elif line.startswith(REPLACES_PREFIX):
            said = line[len(REPLACES_PREFIX) :].strip()
            if said:
                current.replaces.append(said)
            above = (current, "replaces", not said)
        elif above is not None:
            above = _continue(above, line)
    return guide


def sentences(text: str) -> int:
    """How many sentences *text* has (:data:`_SENTENCE_END_RE`); a text without a closing mark is one."""
    text = _ABBREVIATION_RE.sub(lambda m: m.group(0)[:-1], text.strip())
    if not text:
        return 0
    return max(1, len(_SENTENCE_END_RE.findall(text)))


def screens(screen: Optional[str]) -> int:
    """How many screens the line „Obrazovka: …“ names — a path through a menu („Nastavenia → Systém“) is one."""
    return len([part for part in _SCREEN_SPLIT_RE.split(screen or "") if part.strip()])


def _too_big(s: Section) -> Optional[str]:
    """DEV-689 — what makes the card more than one thing to check, ``None`` when it is one."""
    expected = " ".join(s.expected)
    over = [
        (what, count, bound)
        for what, count, bound in (
            ("obrazovky", screens(s.screen), MAX_SCREENS),
            ("kroky", len(s.steps), MAX_STEPS),
            ("vety v „Očakávané“", sum(sentences(e) for e in s.expected), MAX_EXPECTED_SENTENCES),
            ("znaky v „Očakávané“", len(expected), MAX_EXPECTED_CHARS),
        )
        if count > bound
    ]
    if not over:
        return None
    said = ", ".join(f"{what}: {count} (najviac {bound})" for what, count, bound in over)
    return (
        f"zmena „{s.title}“ je na jednu kartu priveľká — {said}; rozdeľ ju na viac zmien, každú s jednou obrazovkou a "
        "jedným výsledkom"
    )


def _prerequisite_problem(s: Section, known_apps: Optional[Collection[str]]) -> Optional[str]:
    """DEV-690 — a line „Predpoklad:“ the cockpit cannot read, or one naming an app it does not know (*known_apps*, the
    projects of the cockpit; ``None`` = not checked): either way the change would not wait and Sprievodca would stop on
    it again."""
    if s.requires is None:
        return None
    need = s.prerequisite
    if need is None:
        return (
            f"zmena „{s.title}“ má „{PREREQUISITE_PREFIX}“, z ktorého NEX Studio Visual nevyčíta aplikáciu a verziu — "
            f"tvar je „{PREREQUISITE_PREFIX} NEX DualBook 0.5.0“"
        )
    if known_apps is not None and need[0].casefold() not in {app.casefold() for app in known_apps}:
        return (
            f"zmena „{s.title}“ má v „{PREREQUISITE_PREFIX}“ aplikáciu „{need[0]}“, ktorú NEX Studio Visual nepozná — "
            "napíš jej meno tak, ako ho má NEX Studio Visual"
        )
    return None


def _when_problem(s: Section) -> Optional[str]:
    """DEV-749 — a line „Kedy:“ the cockpit cannot read: the change would neither wait nor be offered right."""
    said = (s.when or "").strip()
    low = said.casefold()
    if not said or low.startswith(AT_DEPLOY) or low.startswith(AT_UPDATE) or s.available_from is not None:
        return None
    return (
        f"zmena „{s.title}“ má „{WHEN_PREFIX} {said}“, ktorému NEX Studio Visual nerozumie — tvar je „{WHEN_PREFIX} "
        f"{AT_DEPLOY}“, „{WHEN_PREFIX} {AT_UPDATE}“ alebo „{WHEN_PREFIX} od 1. 1. 2027“"
    )


def _preparation_problem(s: Section) -> Optional[str]:
    """DEV-749 — test data the card needs without a word how to get them: the Manažér stands at a card he cannot do."""
    if not s.data or s.preparation or s.files or s.programs:
        return None
    return (
        f"zmena „{s.title}“ má „{DATA_PREFIX}“, ale nepovie, ako ich pripraviť — doplň riadky „{PREPARATION_PREFIX} …“ "
        f"(kroky na obrazovkách aplikácie, tlačidlá presne ako na obrazovke), „{FILE_PREFIX} {TEST_SET_DIR}/…“ "
        f"(súbor zo skúšobnej sady verzie) alebo „{PROGRAM_PREFIX} {TEST_SET_DIR}/…{PROGRAM_SUFFIX}“ (stav, ktorý "
        "obrazovky nevytvoria)"
    )


def _off_screen_problem(s: Section) -> Optional[str]:
    """DEV-749 — a step the Manažér cannot do on any screen (a server, its configuration, log or database)."""
    for text in (s.data or "", *s.preparation, *s.steps):
        found = _OFF_SCREEN_RE.search(text)
        if found:
            return (
                f"zmena „{s.title}“ chce krok mimo obrazovky aplikácie („{found.group(0)}“) — Manažér ho neurobí; také "
                "overenie patrí do skúšky vydania, nie do návodu"
            )
    return None


def _file_problems(s: Section, has_file: Optional[Callable[[str], bool]]) -> list[str]:
    """DEV-751 — a file of the test set in a shape the cockpit cannot offer, or one the set does not have."""
    out = []
    for path in s.files:
        if not _FILE_RE.match(path):
            out.append(
                f"zmena „{s.title}“ má „{FILE_PREFIX} {path}“ — súbor patrí do sady verzie: "
                f"„{FILE_PREFIX} {TEST_SET_DIR}/<meno>“"
            )
        elif has_file is not None and not has_file(path):
            out.append(
                f"zmena „{s.title}“ chce súbor „{path}“, ktorý v skúšobnej sade verzie nie je — pridaj ho vedľa návodu"
            )
    for path in s.programs:
        if not _FILE_RE.match(path) or not path.endswith(PROGRAM_SUFFIX):
            out.append(
                f"zmena „{s.title}“ má „{PROGRAM_PREFIX} {path}“ — program patrí do sady verzie: "
                f"„{PROGRAM_PREFIX} {TEST_SET_DIR}/<meno>{PROGRAM_SUFFIX}“"
            )
        elif has_file is not None and not has_file(path):
            out.append(
                f"zmena „{s.title}“ chce program „{path}“, ktorý v skúšobnej sade verzie nie je — pridaj ho vedľa "
                "návodu"
            )
    return out


def _replaces_problems(s: Section) -> list[str]:
    """DEV-750 — a line „Nahrádza:“ the cockpit cannot read: the old card would still be offered."""
    return [
        f"zmena „{s.title}“ má „{REPLACES_PREFIX} {said}“ — tvar je „{REPLACES_PREFIX} <nadpis karty> (<verzia>)“, "
        f"napríklad „{REPLACES_PREFIX} Správa sa otvorí (0.2.0)“"
        for said in s.replaces
        if not _REPLACES_RE.match(said)
    ]


def named(text: str) -> list[str]:
    """DEV-749 — the buttons, tabs and menu items *text* names after the verb that uses them, as written; a path through
    a menu („Nastavenia → Systém“) gives each of its parts."""
    out = []
    for found in _NAMED_RE.finditer(text):
        for part in (found.group("quoted") or found.group("bold") or "").split("→"):
            name = part.strip().rstrip(".…:,;").strip()
            if name:
                out.append(name)
    return out


#: DEV-773 — the back link nex-app-kit draws above a page's title: „← <the previous screen's title>“.
_BACK_ARROW = "←"


def _on_screen(name: str, texts: Collection[str]) -> bool:
    """Whether *name* is a text of the app's screens — whole, or the start of one (a count or a value may follow:
    „Prevziať vybrané (N)“ is „Prevziať vybrané ({n})“ in the code). „← Obrady“ is the back link to the screen
    „Obrady“ (DEV-773)."""
    if name.startswith(_BACK_ARROW):
        name = name[len(_BACK_ARROW) :].strip()
    head = name.split(" (")[0].strip()
    if not head or head in texts:
        return True
    return any(text.startswith(head) for text in texts)


def _name_problems(s: Section, texts: Optional[Collection[str]]) -> list[str]:
    """DEV-749 — a button the card names that the app's screens do not have under that name. 14.12.2026 NEX Inbox: the
    hint at NIB-032 and its card sent the Manažér to „Skúsiť znova“, the invoice's screen had „Vyriešiť“."""
    if texts is None:
        return []
    missing: list[str] = []
    for text in (*s.preparation, *s.steps):
        for name in named(text):
            if name not in missing and not _on_screen(name, texts):
                missing.append(name)
    return [
        f"zmena „{s.title}“ menuje „{name}“, ale taký nápis obrazovky aplikácie nemajú — napíš ho presne tak, ako je "
        "na obrazovke"
        for name in missing
    ]


#: DEV-749 — a string the app's code holds: a quoted literal, a template, or the text between two tags.
_LITERAL_RE = re.compile(
    r"\"((?:[^\"\\\n]|\\.){2,200})\"|'((?:[^'\\\n]|\\.){2,200})'|`([^`]{2,200})`|>([^<>{}]{2,200})<"
)
_SCREEN_SOURCES = (".ts", ".tsx", ".js", ".mjs", ".json")
#: DEV-773 — an escape in a JavaScript string: esbuild writes every letter outside ASCII so („Ako urobi\u0165“).
_ESCAPE_RE = re.compile(r"\\(u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.S)
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
#: DEV-773 — the browser draws its own confirmation window for ``window.confirm`` / ``alert`` / ``prompt``; its buttons
#: as Chromium names them in Slovak (sk.pak of Chromium 1248, measured 17.12.2026: both whole texts).
_BROWSER_DIALOG_RE = re.compile(r"\b(?:window\.)?(?:confirm|alert|prompt)\(")
BROWSER_DIALOG_BUTTONS = ("OK", "Zrušiť")


def _unescape(said: str) -> str:
    """A JavaScript string literal's text as the screen shows it — escapes resolved, a surrogate pair made one sign."""
    if "\\" not in said:
        return said

    def one(found: re.Match) -> str:
        e = found.group(1)
        if e[0] == "u" and len(e) > 1:
            return chr(int(e[2:-1] if e[1] == "{" else e[1:], 16))
        if e[0] == "x" and len(e) == 3:
            return chr(int(e[1:], 16))
        return _SIMPLE_ESCAPES.get(e, e)

    text = _ESCAPE_RE.sub(one, said)
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _strings(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = list(BROWSER_DIALOG_BUTTONS) if _BROWSER_DIALOG_RE.search(text) else []
    for found in _LITERAL_RE.finditer(text):
        quoted = next((g for g in found.groups()[:3] if g is not None), None)
        said = _unescape(quoted) if quoted is not None else (found.group(4) or "")
        said = " ".join(said.split())
        if said:
            out.append(said)
    return out


#: DEV-825 — a relative import in a source of the screens (``from "../app.manifest.json"``, ``import("./x")``).
_RELATIVE_IMPORT_RE = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["'](\.{1,2}/[^"'\n]+)["']""")


def _imported_beside(path: Path, roots: list[Path], repo: Path) -> list[Path]:
    """DEV-825 — the files of the app *path* imports from outside the screens' sources: the frame draws the left panel,
    the categories of the settings and the AI roles from ``frontend/app.manifest.json``, which ``src/app.ts`` imports.
    20.12.2026 NEX Knowledge 1.5.0: the check stopped a card for „Báza vedomostí“, the label of a settings category the
    panel shows from the manifest."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found: list[Path] = []
    for match in _RELATIVE_IMPORT_RE.finditer(text):
        target = Path(os.path.normpath(path.parent / match.group(1)))
        if (
            target.suffix in _SCREEN_SOURCES
            and target.is_relative_to(repo)
            and not any(target.is_relative_to(root) for root in roots)
            and target.is_file()
        ):
            found.append(target)
    return found


def screen_texts(repo: Path) -> Optional[set[str]]:
    """DEV-749 — the texts the app's screens can show: the strings of its frontends' sources and of the libraries the
    frame comes from (nex-app-kit, nex-shared), with the app's own locale files and the files of the app its sources
    import from beside them — its manifest (DEV-825). ``None`` when they cannot all be read — the check then names
    nothing rather than a button it only failed to find."""
    frontend = repo / "frontend"
    if not (frontend / "src").is_dir():
        return None
    own = [frontend / "src", repo / "web" / "src"]
    roots = list(own)
    try:
        package = (frontend / "package.json").read_text(encoding="utf-8")
    except OSError:
        return None
    for library in ("nex-app-kit", "nex-shared"):
        if f'"{library}"' in package:
            dist = frontend / "node_modules" / library / "dist"
            if not dist.is_dir():
                return None
            roots.append(dist)
    texts: set[str] = set()
    beside: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix in _SCREEN_SOURCES and ".test." not in path.name and "__tests__" not in path.parts:
                texts.update(_strings(path))
                if root in own:
                    beside.update(_imported_beside(path, roots, repo))
    for path in sorted(beside):
        texts.update(_strings(path))
    return texts


def problems(
    text: Optional[str],
    known_apps: Optional[Collection[str]] = None,
    *,
    has_file: Optional[Callable[[str], bool]] = None,
    texts: Optional[Collection[str]] = None,
) -> list[str]:
    """Why the guide is not good enough to test from — ``[]`` when it is. ``None`` = the file is missing. *known_apps* —
    the names of the cockpit's projects a „Predpoklad:“ may name (DEV-690); ``None`` does not check them. *has_file*
    (DEV-751) — whether the version's test set has a file; *texts* (DEV-749) — the texts of the app's screens
    (:func:`screen_texts`); ``None`` does not check them."""
    if text is None:
        return ["chýba"]
    guide = parse(text)
    if guide.nothing_to_test and not guide.sections:
        return []
    if not guide.sections:
        return ["nemá ani jednu zmenu (## nadpis) ani riadok „Nie je čo skúšať: …“"]
    out = []
    for s in guide.sections:
        missing = [what for what, has in (("kroky", s.steps), ("„Očakávané: …“", s.expected)) if not has]
        if missing:
            out.append(f"zmena „{s.title}“ nemá {' ani '.join(missing)}")
        if s.same_for_all is None:
            out.append(
                f"zmena „{s.title}“ nehovorí, či závisí od zákazníka (riadok „{CUSTOMER_PREFIX} {SAME_FOR_ALL}“ "
                f"alebo „{CUSTOMER_PREFIX} {DEPENDS} — prečo“)"
            )
        elif s.same_for_all is False and s.customer_reason is None:
            out.append(f"zmena „{s.title}“ nehovorí, prečo závisí od zákazníka („{CUSTOMER_PREFIX} {DEPENDS} — prečo“)")
        too_big = _too_big(s)
        if too_big:
            out.append(too_big)
        prerequisite = _prerequisite_problem(s, known_apps)
        if prerequisite:
            out.append(prerequisite)
        for found in (_when_problem(s), _preparation_problem(s), _off_screen_problem(s)):
            if found:
                out.append(found)
        out.extend(_file_problems(s, has_file))
        out.extend(_replaces_problems(s))
        out.extend(_name_problems(s, texts))
    return out


def test_set_dir(repo: Path, version_number: str) -> Path:
    """DEV-751 — where the version's test set lies: beside its guide."""
    return path_for(repo, version_number).parent / TEST_SET_DIR


def read_worktree(repo: Path, version_number: str) -> Optional[str]:
    """The guide as the working tree has it now — what the verification stage checks (no git, no process)."""
    path = path_for(repo, version_number)
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except OSError:
        return None


def read_at(repo: Path, ref: str, rel_path: str) -> Optional[str]:
    """A file as commit ``ref`` has it; ``None`` when it is not there or git cannot answer."""
    try:
        done = subprocess.run(
            ["git", "-C", str(repo), "show", f"{ref}:{rel_path}"],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace")


_BULLET_RE = re.compile(r"^\s*[-*]\s+(.+?)\s*$")


def release_note_changes(text: Optional[str]) -> list[str]:
    """The changes a release note lists (its bullets), as plain text — the fallback for a version without a guide."""
    out = []
    for line in (text or "").splitlines():
        m = _BULLET_RE.match(line)
        if m:
            out.append(re.sub(r"\*\*(.+?)\*\*", r"\1", m.group(1)))
    return out


GUIDE = "guide"
RELEASE_NOTES = "release_notes"
NONE = "none"


@dataclass
class VersionGuide:
    """What the UAT tab shows for one version: its guide, or (older version) the changes of its release note."""

    source: str
    guide: Guide = field(default_factory=Guide)
    changes: list[str] = field(default_factory=list)


def test_set_file(repo: Path, version_number: str, sha: Optional[str], name: str) -> Optional[bytes]:
    """DEV-751 — a file of the version's test set (``skuska/<meno>``) as the verified commit has it; ``None`` when the
    name is outside the set, the version is not verified, or the commit has no such file."""
    if not _FILE_RE.match(name):
        return None
    return repo_file(repo, sha, (Path(relative_path(version_number)).parent / name).as_posix())


def repo_file(repo: Path, sha: Optional[str], rel: str) -> Optional[bytes]:
    """The file *rel* of the repository as the commit *sha* has it; ``None`` without a commit, or when it has no
    such file."""
    if not sha:
        return None
    try:
        done = subprocess.run(
            ["git", "-C", str(repo), "show", f"{sha}:{rel}"], capture_output=True, timeout=GIT_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def test_set_archive(repo: Path, version_number: str, sha: Optional[str]) -> Optional[bytes]:
    """DEV-751 — the whole test set of the version (a zip of ``skuska/``) as the verified commit has it; ``None`` when
    the version has none."""
    if not sha:
        return None
    rel = (Path(relative_path(version_number)).parent / TEST_SET_DIR).as_posix()
    try:
        listed = subprocess.run(
            ["git", "-C", str(repo), "ls-tree", "-r", "--name-only", sha, "--", rel],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
        if listed.returncode != 0 or not listed.stdout.strip():
            return None
        done = subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=zip", sha, "--", rel],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def test_set_files(repo: Path, version_number: str, sha: Optional[str]) -> dict[str, bytes]:
    """DEV-1309 — every file of the version's test set as the commit *sha* has it, by its name beside the guide
    (``skuska/<meno>``) — what a program of the set finds around itself when it runs; empty when there is none."""
    archive = test_set_archive(repo, version_number, sha)
    if archive is None:
        return {}
    beside = Path(relative_path(version_number)).parent.as_posix() + "/"
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        return {
            item.filename.removeprefix(beside): files.read(item)
            for item in files.infolist()
            if not item.is_dir() and item.filename.startswith(beside)
        }


def number_at(repo: Path, sha: Optional[str], version_number: str, earlier: Optional[str] = None) -> str:
    """DEV-1336 — the number the version's guide (and its test set beside it) lies under in commit *sha*: its own, or
    *earlier* — the number it carried before its first-PROD graduation (``Version.graduated_from``) — when the commit
    is from before the graduation moved the folder. The verified commit of a graduated version always is: 01.01.2027
    the UAT page of NEX DualBook 1.0.0 said its guide was never written and counted none of the five cards tried under
    0.9.3."""
    if not sha or not earlier or earlier == version_number:
        return version_number
    if (
        read_at(repo, sha, relative_path(version_number)) is None
        and read_at(repo, sha, relative_path(earlier)) is not None
    ):
        return earlier
    return version_number


def _note_path(version_number: str) -> str:
    return (version_notes_dir(Path("."), version_number) / "RELEASE_NOTES.md").as_posix().removeprefix("./")


def for_commit(repo: Path, version_number: str, sha: Optional[str], *, earlier: Optional[str] = None) -> VersionGuide:
    """The guide of the commit that was verified (``sha``); its release note's changes when it has none.

    The note is read as the project has it NOW, and only then as the verified commit had it: a version's note is
    corrected after the version (DEV-97 — Career Asistent 0.1.1 shipped its agent brief as the note), and the
    corrected text is the one to test by. The guide stays the verified commit's — it describes that code.

    DEV-1336 — *earlier*: the number the version carried before its graduation; the verified commit has the guide and
    the note under it (:func:`number_at`)."""
    if not sha:
        return VersionGuide(source=NONE)
    number = number_at(repo, sha, version_number, earlier)
    text = read_at(repo, sha, relative_path(number))
    if text is not None:
        return VersionGuide(source=GUIDE, guide=parse(text))
    now = read_at(repo, "HEAD", _note_path(version_number))
    if now is None:
        now = read_at(repo, sha, _note_path(version_number))
    if now is None and earlier:
        now = read_at(repo, sha, _note_path(earlier))
    changes = release_note_changes(now)
    return VersionGuide(source=RELEASE_NOTES if changes else NONE, changes=changes)


def addresses(by_frontend: dict[str, str]) -> dict[str, str]:
    """DEV-340 — what each placeholder of the guide stands for at one customer's installation; ``by_frontend`` is
    :func:`deploy.uat_addresses` (``""`` the main address, then each frontend by its surface name)."""
    return {PLACEHOLDERS[name]: url for name, url in by_frontend.items() if name in PLACEHOLDERS}


def admin_login(contract_settings: list, values: dict, legacy_admin: bool) -> Optional[str]:
    """How the customer's first admin signs in to UAT — the e-mail the manager entered, never a password.

    ``contract_settings`` are the app's customer settings (:mod:`env_contract`); the one naming an admin's e-mail
    carries the login. An app on the legacy ``ADMIN_INITIAL_PASSWORD`` signs in as ``admin``."""
    for setting in contract_settings:
        key = setting.key.upper()
        if "ADMIN" in key and "EMAIL" in key and values.get(setting.key):
            return str(values[setting.key])
    return "admin" if legacy_admin else None
