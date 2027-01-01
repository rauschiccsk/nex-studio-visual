"""DEV-354 — what an upgrade of the app template or nex-shared brought, told to the Príprava of the version.

10.11.2026, NEX Knowledge 1.1.0: the Manažér accepted the newer template (0.9.0 → 0.11.2) and nex-shared (0.29.0 →
0.35.0) when founding the version; the cockpit wrote a commit with the new numbers and nothing else. The first
Špecifikácia said „bez povýšenia“ and that the template's tables do not change, though the template's migration
kit_0002 drops the uniqueness of the e-mail; the release notes and the UAT guide did not mention the upgrade either. It
was put right only after the Manažér sent the Špecifikácia back. Director, on the ticket: „Súhlasím“; on doing it now:
„súhlasím“.

What the version brings is read where it is written: the pins of the frame (``frontend/package.json``) at the state
the previous finished version delivered (:func:`delivery_statement.resolve_base` — its sign-off, its PASS commit or
its tag) against the pins now, and the packages' change notes between the two releases. A first version, a version
without an upgrade, a project without the frame: nothing.

DEV-761 — the change notes are handed whole, in a file beside the Zadanie (:data:`NOTES_FILE`); the brief names the
releases and the file. Until 15.12.2026 the brief carried the first 6 000 characters of each package's notes, newest
first. NEX Knowledge 1.3.0 rose from template 0.11.2 to 0.36.0: 30 249 characters, and 0.26.0's „Pri povýšení: …
Súbežný beh aplikácia zapne v backend/pyproject.toml“ began at the 11 279th. The Staviteľ never saw it, and NEX
Knowledge ran its 1 415 tests one by one. A bigger cap would only move the cut: the brief rides as one argument of
``claude -p`` (at most 128 KiB in Linux) and the two change logs alone were 87 KB on that day, growing every week.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from backend.services import app_kit, app_template, delivery_statement, nexshared

_PIN = re.compile(r"#v(\d+\.\d+\.\d+)$")
FRAME = "frontend/package.json"
#: The packages an upgrade at founding moves — how the brief names each, and where its change notes live.
PACKAGES: tuple[tuple[str, str, str], ...] = (
    (app_template.KIT_PACKAGE, "šablóna aplikácie nex-app-kit", app_kit.CHANGELOG_RAW_URL),
    (nexshared.PACKAGE, "nex-shared", nexshared.CHANGELOG_RAW_URL),
)
#: The file beside the Zadanie (``docs/specs/versions/v<N>/``) that carries every change note of the upgrade, whole.
NOTES_FILE = "library-upgrade-notes.md"
HEADING = "POVÝŠENIE KNIŽNÍC PRI ZALOŽENÍ VERZIE"
#: When the reading did not finish in time — the agent is told where to look instead of hearing nothing.
UNKNOWN = (
    f"\n\n{HEADING}: či verzia nesie povýšenie šablóny aplikácie či nex-shared, NEX Studio Visual nezistilo. Pozri v "
    "gite commity „chore(deps): bump“ od poslednej verzie; ak nejaký je, Špecifikácia uvedie, čo z povýšenia verzia "
    "dotiahne."
)


@dataclass(frozen=True)
class Upgrade:
    package: str
    label: str
    old: str
    new: str
    changes: list[dict]


def _pins(package_json: Optional[str]) -> dict[str, str]:
    try:
        dependencies = (json.loads(package_json or "") or {}).get("dependencies") or {}
    except (ValueError, AttributeError):
        return {}
    pins = {}
    for name, _label, _url in PACKAGES:
        match = _PIN.search(str(dependencies.get(name) or ""))
        if match:
            pins[name] = match.group(1)
    return pins


def _at(repo: Path, commit: str, rel: str) -> Optional[str]:
    try:
        done = subprocess.run(
            ["git", "-C", str(repo), "show", f"{commit}:{rel}"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def upgrades(
    repo: Path, steps: list[delivery_statement.BaseStep], *, changelog: Optional[Callable[[str], str]] = None
) -> list[Upgrade]:
    """The packages whose pin rose since the previous finished version — with the change notes in between."""
    read_changes = changelog or nexshared.fetch_changelog
    base = delivery_statement.resolve_base(repo, steps, "HEAD")
    if base is None:
        return []
    before = _pins(_at(repo, base, FRAME))
    try:
        now = _pins((repo / FRAME).read_text(encoding="utf-8"))
    except OSError:
        return []
    found = []
    for name, label, url in PACKAGES:
        old, new = before.get(name), now.get(name)
        if old and new and nexshared._key(new) > nexshared._key(old):
            changes = nexshared.parse_changelog_sections(read_changes(url), old, new)
            found.append(Upgrade(name, label, old, new, changes))
    return found


def _changes(upgrade: Upgrade) -> str:
    """Every change note between the two releases, newest first — whole, never cut (DEV-761)."""
    if not upgrade.changes:
        return f"Zápisy zmien {upgrade.package} sa nepodarilo načítať — prečítaj CHANGELOG.md v jeho repozitári."
    return "\n\n".join(_release_note(upgrade.package, entry) for entry in upgrade.changes)


def _release_note(package: str, entry: dict) -> str:
    """DEV-1330 — one release for the Staviteľ: its technical text whole and, when the release says it, what the app
    adds („Aplikácia doplní“); the sentences for the Manažér are not his."""
    head = f"### {package} v{entry['version']}"
    if entry.get("manager") is None:
        return f"{head}\n{entry['body']}"
    return f"{head}\nAplikácia doplní: {entry['app_adds'] or nexshared.ADDS_NOTHING}\n\n{entry['technical']}"


def notes_document(found: list[Upgrade]) -> str:
    """The file beside the Zadanie (:data:`NOTES_FILE`): what moved, and every change note in between, whole."""
    parts = [
        "# Zápisy zmien povýšených knižníc\n\n"
        "Zapísalo NEX Studio Visual pri Príprave verzie: celé zápisy zmien každej povýšenej knižnice medzi verziou, z "
        "ktorej sa povyšuje, a verziou, na ktorú sa povyšuje, od najnovšej. Nič nie je skrátené."
    ]
    parts += [f"## {u.label}: z v{u.old} na v{u.new}\n\n{_changes(u)}" for u in found]
    return "\n\n".join(parts) + "\n"


def write_notes(repo: Path, notes_rel: str, found: list[Upgrade]) -> bool:
    """Put :func:`notes_document` at ``notes_rel`` in the repo; ``False`` when it could not be written there."""
    path = repo / notes_rel
    text = notes_document(found)
    try:
        path.resolve().relative_to(repo.resolve())
        if not (path.is_file() and path.read_text(encoding="utf-8") == text):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    except (OSError, ValueError):
        return False
    return True


def _releases(upgrade: Upgrade) -> str:
    if not upgrade.changes:
        return f"- {upgrade.package}: zápisy zmien sa nepodarilo načítať — prečítaj CHANGELOG.md v jeho repozitári"
    return f"- {upgrade.package}: " + ", ".join(f"v{entry['version']}" for entry in reversed(upgrade.changes))


def brief_block(found: list[Upgrade], notes_rel: Optional[str]) -> str:
    """What the Príprava brief says about the upgrade — nothing when there is none. The notes themselves are in the
    file ``notes_rel`` (:func:`write_notes`); ``None`` when it could not be written, and the brief says where to read
    instead. The brief stays short whatever the jump: it names the releases, never carries their notes."""
    if not found:
        return ""
    moved = "\n".join(f"- {u.label}: z v{u.old} na v{u.new}" for u in found)
    releases = "\n".join(_releases(u) for u in found)
    if notes_rel:
        where = (
            f"Celé zápisy zmien medzi týmito verziami sú v súbore {notes_rel}. Prečítaj ho celý, aj keď je dlhý — nič "
            "v ňom nie je skrátené. Čo zápisy od aplikácie žiadajú („Pri povýšení: …“, „po povýšení treba …“), patrí "
            "do plánu úloh."
        )
    else:
        where = (
            "Súbor so zápismi zmien sa NEX Studio Visual nepodarilo zapísať. Prečítaj CHANGELOG.md každej knižnice v "
            "jej repozitári, celý rozsah verzií nižšie."
        )
    return (
        f"\n\n{HEADING} (schválil ho Manažér):\n{moved}\n{where}\n"
        "Špecifikácia pri každej verzii zo zoznamu nižšie uvedie, čo z nej táto verzia dotiahne (nové pravidlá "
        "kontraktu šablóny, migrácie jej tabuliek, kroky pri povýšení, zmeny rozhrania), alebo prečo nič, a čo sa "
        "zmení pre ľudí (poznámky k verzii, návod na skúšku v UAT). Nepíš, že verzia je bez povýšenia.\n"
        f"Verzie v rozsahu, od najstaršej:\n{releases}"
    )


def brief_for(repo: Path, steps: list[delivery_statement.BaseStep], notes_rel: str) -> str:
    """The Príprava's upgrade brief; writes the whole change notes to ``notes_rel`` first."""
    found = upgrades(repo, steps)
    if not found:
        return ""
    return brief_block(found, notes_rel if write_notes(repo, notes_rel, found) else None)


def founding_brief(found: list[Upgrade]) -> Optional[str]:
    """DEV-440 — the Zadanie of a version that upgrades the frame's libraries, written by the cockpit so the Manažér
    only approves it. Director 20.11.2026: „keď robím len povýšenie a nič iné a schválim to tak aby som ešte nemusel
    niečo dopisovať do zadania, veď úloha je jasná“. ``None`` without an upgrade.

    DEV-498: it never excludes other work — since DEV-492 tickets go into a version after it is founded, and the
    Staviteľ gets them in Príprava with this Zadanie. 22.11.2026 „Žiadna iná zmena … nepatrí“ stood against the three
    tickets of Orthodox Hermenia 1.2.0; the Director: „dopisovanie čísla tiketov z mojej strany je nezmyseľná práca.“"""
    if not found:
        return None
    moved = "\n".join(f"- {u.label}: z v{u.old} na v{u.new}" for u in found)
    notes = "\n\n".join(_changes(u) for u in found)
    return (
        "# Povýšenie knižníc rámu aplikácie\n\n"
        f"Verzia prináša povýšenie, ktoré Manažér prijal pri jej zakladaní:\n{moved}\n\n"
        "Tikety, ktoré Manažér do verzie zaradí, sú tiež jej súčasťou — Staviteľ ich dostane v Príprave spolu s týmto "
        "zadaním.\n\n"
        f"## Čo povýšenie prináša (zápisy zmien knižníc)\n\n{notes}\n\n"
        "## Hotové, keď\n\n"
        "- Aplikácia sa postaví a prejde všetkými kontrolami s novými verziami knižníc.\n"
        "- Zmeny zo zápisov vyššie, ktoré sa aplikácie týkajú, platia v UAT; vlastné skúšky aplikácie ostanú zelené.\n"
        "- Ak povýšenie niečo v aplikácii rozbije, oprava patrí do tejto verzie a poznámky k vydaniu ju opíšu.\n"
    )
