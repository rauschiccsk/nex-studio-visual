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

import re
import subprocess
from collections.abc import Collection
from dataclasses import dataclass, field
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
    "Testovacie údaje: <čo zadať alebo použiť> (len keď treba)\n"
    "1. <krok — kam kliknúť, čo zadať; tlačidlá presne tak, ako sú na obrazovke>\n"
    "2. <ďalší krok>\n"
    "Očakávané: <čo sa má stať>\n"
    "Zákazník: rovnaké pre všetkých | závisí — <prečo>\n"
    "Predpoklad: <meno inej aplikácie, ako ho má NEX Studio Visual> <najnižšia verzia> (len keď zmena potrebuje inú "
    "aplikáciu v UAT toho istého zákazníka, napríklad `Predpoklad: NEX DualBook 0.5.0`)\n"
    "Kedy: pri nasadení (len keď sa zmena dá vyskúšať iba v okamihu nasadenia — napríklad hodnota, ktorú si treba "
    "zapísať pred nasadením a porovnať po ňom; v UAT už verzia beží, NEX Studio Visual ju ponúkne pri nasadení "
    "na PROD)\n"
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

    @property
    def at_deploy(self) -> bool:
        """The change is tried at the moment of a deployment — the guide says „Kedy: pri nasadení“, or (a guide without
        the line) its title, steps or expectation tie it to the deployment."""
        said = (self.when or "").casefold()
        if said:
            return said.startswith(AT_DEPLOY)
        asked = (self.title, *self.steps)
        return any(_BEFORE_DEPLOY_RE.search(text) or _PRODUCTION_RE.search(text) for text in asked)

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


def parse(text: str) -> Guide:
    guide = Guide()
    current: Optional[Section] = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(NOTHING_PREFIX):
            guide.nothing_to_test = line[len(NOTHING_PREFIX) :].strip() or None
            continue
        heading = SECTION_RE.match(line)
        if heading:
            current = Section(title=heading.group(1))
            guide.sections.append(current)
            continue
        if current is None:
            continue
        step = STEP_RE.match(line)
        if step:
            current.steps.append(step.group(1))
        elif line.startswith(EXPECTED_PREFIX):
            current.expected.append(line[len(EXPECTED_PREFIX) :].strip())
        elif line.startswith(SCREEN_PREFIX):
            current.screen = line[len(SCREEN_PREFIX) :].strip() or None
        elif line.startswith(DATA_PREFIX):
            current.data = line[len(DATA_PREFIX) :].strip() or None
        elif line.startswith(CUSTOMER_PREFIX):
            current.customer = line[len(CUSTOMER_PREFIX) :].strip() or None
        elif line.startswith(PREREQUISITE_PREFIX):
            current.requires = line[len(PREREQUISITE_PREFIX) :].strip() or None
        elif line.startswith(WHEN_PREFIX):
            current.when = line[len(WHEN_PREFIX) :].strip() or None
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


def problems(text: Optional[str], known_apps: Optional[Collection[str]] = None) -> list[str]:
    """Why the guide is not good enough to test from — ``[]`` when it is. ``None`` = the file is missing. *known_apps* —
    the names of the cockpit's projects a „Predpoklad:“ may name (DEV-690); ``None`` does not check them."""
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
    return out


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


def for_commit(repo: Path, version_number: str, sha: Optional[str]) -> VersionGuide:
    """The guide of the commit that was verified (``sha``); its release note's changes when it has none.

    The note is read as the project has it NOW, and only then as the verified commit had it: a version's note is
    corrected after the version (DEV-97 — Career Asistent 0.1.1 shipped its agent brief as the note), and the
    corrected text is the one to test by. The guide stays the verified commit's — it describes that code."""
    if not sha:
        return VersionGuide(source=NONE)
    text = read_at(repo, sha, relative_path(version_number))
    if text is not None:
        return VersionGuide(source=GUIDE, guide=parse(text))
    note = (version_notes_dir(Path("."), version_number) / "RELEASE_NOTES.md").as_posix().removeprefix("./")
    now = read_at(repo, "HEAD", note)
    changes = release_note_changes(now if now is not None else read_at(repo, sha, note))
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
