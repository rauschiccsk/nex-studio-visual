"""Deterministic per-version ``RELEASE_NOTES.md`` writer — the AUTHORING half of
the *Aktualizácie* changelog (Part 1 of ``docs/specs/per-app-changelog-standard.md``).

NEX Studio — **not** the AI agent — owns the plain-language note. At build
completion it (re)generates the note for the completing version from the
control-plane DB and commits it into the generated app's repo, so the app's own
:mod:`backend.services.release_notes` endpoint (``GET /api/v1/release-notes``,
the SERVING half) reads the image-baked file. This removes the agent-dependence
that dropped the note in the flagship v3 app (nex-payables).

Altitude + honesty (design §1):

* **Epics are the user-facing feature level.** The note bullets come from each
  Epic's ``plain_description`` (already jargon-free manager-facing prose), NEVER
  from Tasks (too granular) — falling back to the Epic ``title`` when the plain
  description is absent.
* **No internal codes.** ``CR-…``/``EPIC-…``/``BUG-…``/``FEAT-…``/``TASK-…`` and
  file names never surface — :func:`_strip_codes` defensively scrubs them from
  the (rare) title-fallback path; ``plain_description`` is clean by construction.

Immutability (design §3): a version already ``released`` is a historical record —
:func:`write_release_note` refuses to regenerate it. NEX Studio is the source of
truth for every NOT-yet-released version and overwrites any stale placeholder.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.projects import Project
from backend.db.models.tasks import Epic
from backend.db.models.versions import Version

logger = logging.getLogger(__name__)

#: Internal work-item codes that must NEVER surface in a user-facing note. Matches
#: e.g. ``CR-NS-001``, ``EPIC-3``, ``BUG-12``, ``FEAT-4``, ``TASK-7``. Applied only
#: as defence on the title-fallback path — ``plain_description`` is jargon-free.
_CODE_RE = re.compile(r"\b(?:CR|EPIC|FEAT|TASK|BUG)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b")

#: The internal fix-loop Epic marker (== ``orchestrator._VERIFIKACIA_FIX_TITLE``): each Verifikácia-FAIL round
#: spawns a fresh Epic with THIS title. It is INTERNAL churn (a re-verify fix cycle), NOT a user-facing feature
#: — it must NEVER appear in the changelog. Including it caused a recurring RELEASE_NOTES drift: one duplicate
#: "- Oprava po Verifikácii" bullet per round → the bundled-notes test fails → another round → another Epic →
#: worse (a structural loop that blocked EVERY Verifikácia). A test pins this equal to the orchestrator marker
#: so the two can never silently diverge.
#: Title of the internal post-Verifikácia fix Epic — :func:`orchestrator._ensure_verifikacia_fix_task`
#: creates it under exactly this name and imports the constant FROM HERE. Defined in this module because it
#: is a leaf (models only) and the orchestrator already depends on it: ONE definition, imported by the
#: creator, so creator and skip can never disagree again.
#:
#: ICCINT-53 — they DID disagree, and it cost six release rounds. ICCINT-39 renamed the epic to the plural
#: "Opravy po Verifikácii" (one epic now holds every round); this skip kept the singular "Oprava po
#: Verifikácii", which is the TASK title defined six lines away in the orchestrator. The skip therefore never
#: matched, and the internal fix-loop epic landed in the CUSTOMER changelog once per round. nex-productcatalogs
#: blocked its own release on it six rounds running and the AI Agent could not fix it: NEX Studio OWNS the
#: note and regenerated the churn back after every hand edit. A skip keyed on a duplicated string is a skip
#: that silently stops working — hence the behavioural test that drives the real creation path.
VERIFIKACIA_FIX_EPIC_TITLE = "Opravy po Verifikácii"


def _strip_codes(text: str) -> str:
    """Remove internal work-item codes + tidy the residual whitespace/punctuation."""
    cleaned = _CODE_RE.sub("", text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" -–—:\t")


def _bare(version_number: str) -> str:
    """Version number without a leading ``v`` (``"v1.0.0"`` and ``"1.0.0"`` → ``"1.0.0"``)."""
    return version_number[1:] if version_number.startswith("v") else version_number


def version_notes_dir(proj_root: Path, version_number: str) -> Path:
    """The per-version notes directory ``<root>/docs/specs/versions/v<N>``.

    Mirrors the layout :mod:`backend.services.release_notes` globs and
    ``orchestrator._version_spec_rel`` writes the rest of the version spec into.
    Normalises the ``v`` prefix so a graduated number that already carries it
    (the first PROD version was ``v1.0.0`` until DEV-170) does not yield a ``vv1.0.0`` dir.
    """
    return Path(proj_root) / "docs" / "specs" / "versions" / f"v{_bare(version_number)}"


def _note_epics(db: Session, version: Version) -> list[tuple[Epic, str]]:
    """The Epics the note is made of (ordered by number), each with its bullet in Slovak.

    ``plain_description`` is the user-facing prose; fall back to the ``title``
    (code-stripped) when it is null/blank. Epics that carry neither are skipped.
    """
    epics = db.execute(select(Epic).where(Epic.version_id == version.id).order_by(Epic.number)).scalars().all()
    made_of: list[tuple[Epic, str]] = []
    for epic in epics:
        # Skip the internal re-verify fix-loop Epics — they are churn, not user-facing changelog entries, and
        # including them caused a recurring RELEASE_NOTES drift that blocked every Verifikácia (one duplicate
        # bullet per fix round). The version's REAL features stay; the fix cycles never touch the changelog.
        if (epic.title or "").strip() == VERIFIKACIA_FIX_EPIC_TITLE:
            continue
        text = (epic.plain_description or "").strip()
        if not text:
            text = _strip_codes((epic.title or "").strip())
        if text:
            made_of.append((epic, text))
    return made_of


def _epic_bullets(db: Session, version: Version) -> list[str]:
    """One plain-language bullet per Epic (ordered by number), in Slovak."""
    return [text for _epic, text in _note_epics(db, version)]


#: DEV-418: the language the Epics' ``plain_description`` is written in — the cockpit's. Their
#: ``plain_translations`` carry it into the app's other languages.
SOURCE_LANGUAGE = "sk"


def translation_languages(languages: Sequence[str] | None) -> tuple[str, ...]:
    """DEV-418: the app's languages an Epic's plain description is translated into — every one but Slovak."""
    return tuple(code for code in (languages or (SOURCE_LANGUAGE,)) if code != SOURCE_LANGUAGE)


def _translated_bullets(db: Session, version: Version, language: str) -> list[str] | None:
    """The note's bullets in ``language`` — ``None`` when an Epic of the note has no translation into it: a note
    half in one language is not said; the app then says the main one (nex-app-kit: a missing translation falls
    back to the main file)."""
    bullets: list[str] = []
    for epic, _text in _note_epics(db, version):
        translated = str((epic.plain_translations or {}).get(language) or "").strip()
        if not translated:
            return None
        bullets.append(translated)
    return bullets or None


def _signed(lines: list[str]) -> str:
    # Podpis na konci nesie ODTLAČOK tela (ICCINT-116): pri ďalšom behu sa podľa neho pozná nielen to,
    # že text je náš, ale aj to, že sa ho odvtedy nikto nedotkol. Holá značka to rozlíšiť nevedela.
    telo = "\n".join(lines)
    return "\n".join([*lines, "", _marker_for(telo)]) + "\n"


def render_release_note_in(db: Session, version: Version, language: str) -> str | None:
    """DEV-418: the note of *version* in ``language`` — Slovak from ``plain_description`` (:func:`render_release_note`),
    any other language from the Epics' translations, headed by the version number alone (the version's name is
    Slovak; the app shows the number from the heading). ``None`` when a translation is missing."""
    if language == SOURCE_LANGUAGE:
        return render_release_note(db, version)
    bullets = _translated_bullets(db, version, language)
    if bullets is None:
        return None
    return _signed([f"## v{_bare(version.version_number)}", "", *(f"- {b}" for b in bullets)])


def render_release_note(db: Session, version: Version) -> str:
    """Render the plain-language Slovak note markdown for *version*.

    Mirrors the scaffold template: an ``## v<N> — <name>`` H2 heading and plain
    bullets from the Epics. No internal codes, no Task dump, no date in the heading (the endpoint
    sources the date from the DB).
    """
    heading = f"## v{_bare(version.version_number)}"
    name = (version.name or "").strip()
    if name:
        heading += f" — {name}"

    lines = [heading, ""]

    bullets = _epic_bullets(db, version)
    if bullets:
        lines.extend(f"- {b}" for b in bullets)
    else:
        # Never emit an empty note — a version with no Epics still ships one honest line.
        lines.append("- Nová verzia.")
    return _signed(lines)


#: Podpis, ktorým sa generovaná poznámka priznáva (ICCINT-96). Bez neho sa nedá odlíšiť text, ktorý
#: sme vyrobili my, od textu, ktorý niekto napísal — a práve to rozlíšenie rozhoduje, či sa smie prepísať.
GENERATED_MARKER = "<!-- Túto poznámku vygenerovalo NEX Studio Visual z evidencie úloh."

#: DEV-576: the beginning of the signature before the app was called NEX Studio Visual everywhere. Notes on the
#: projects' disks still carry it; their body is read past it, so the generator keeps rewriting them (newly signed).
PREVIOUS_GENERATED_MARKER = "<!-- Túto poznámku vygenerovalo NEX Studio z evidencie úloh."

#: Starý podpis bez odtlačku (do ICCINT-116). Poznámky s ním ležia po diskoch projektov a musia sa
#: naďalej rozoznať — inak by v nich generátor navždy stíchol.
LEGACY_GENERATED_MARKER = (
    "<!-- Túto poznámku vygenerovalo NEX Studio z evidencie úloh. "
    "Keď ju prepíšeš vlastným textom, NEX Studio ju už nebude prepisovať. -->"
)

#: Odtlačok TELA poznámky, zapísaný do podpisu (ICCINT-116). Podľa neho sa pozná text, ktorý sme
#: napísali my A NIKTO SA HO ODVTEDY NEDOTKOL — na rozdiel od holej značky, ktorú stačilo nechať stáť.
_FINGERPRINT_RE = re.compile(r"Odtlačok tela: ([0-9a-f]{12})\.")


def _strip_marker(text: str) -> str:
    """Text bez podpisového riadka — telo, o ktorom odtlačok hovorí."""
    return "\n".join(
        line for line in text.splitlines() if GENERATED_MARKER not in line and PREVIOUS_GENERATED_MARKER not in line
    )


def _fingerprint(text: str) -> str:
    return hashlib.sha256(_strip_marker(text).strip().encode("utf-8")).hexdigest()[:12]


def _marker_for(body: str) -> str:
    """Podpis vrátane odtlačku tela.

    ⚠️ **Text podpisu nesmie sľubovať niečo iné, než kód robí** (ICCINT-116). Starý znel „keď ju
    prepíšeš vlastným textom, NEX Studio ju už nebude prepisovať“ — lenže kód sa pýtal len na
    PRÍTOMNOSŤ značky, takže v skutočnosti žiadal „vymaž môj podpis“. Kto sa riadil tou vetou,
    stráž tým porazil. Odteraz je pravdivá: siahnuť do textu STAČÍ.
    """
    return (
        f"{GENERATED_MARKER} Odtlačok tela: {_fingerprint(body)}. "
        "Keď do textu siahneš, odtlačok prestane sedieť a NEX Studio Visual ho už neprepíše — "
        "podpis mazať netreba. -->"
    )


def _is_ours(existing: str, freshly_rendered: str) -> bool:
    """Je text na disku náš (generovaný), alebo ho niekto napísal?

    Tri prípady, ktoré považujeme za náš:

    * nesie náš podpis — jednoznačné;
    * je zhodný s tým, čo by generátor napísal teraz — teda sme ho napísali my, len ešte bez podpisu
      (poznámky spred tejto zmeny);
    * je prázdny alebo je to zárodok zo šablóny — nie je čo chrániť.

    Všetko ostatné je **cudzí text a nesiaha sa naň**. Keď si nie sme istí, radšej nezapíšeme:
    prepísať cudziu prácu je nenapraviteľné, nezapísať našu je len nepohodlie, o ktorom sa navyše
    povie nahlas.
    """
    text = existing.strip()
    if not text:
        return True
    odtlacok = _FINGERPRINT_RE.search(existing)
    if odtlacok:
        # Podpis s odtlačkom: náš je len text, ktorého telo sa zhoduje s tým, čo sme podpísali.
        # Ponechaný podpis nad prepísaným telom teda UŽ NESTAČÍ — presne to porazilo ICCINT-96.
        return odtlacok.group(1) == _fingerprint(existing)
    # Starý podpis bez odtlačku, alebo žiadny: platí pôvodné pravidlo — náš je ten, čo sa do písmena
    # zhoduje s tým, čo by generátor napísal teraz. Bezpečné v oboch smeroch: nedotknutú starú
    # poznámku obnoví, do upravenej nesiahne.
    return _strip_marker(existing).strip() == _strip_marker(freshly_rendered).strip()


#: DEV-258: where an app on the template (nex-app-kit) reads the day each version came out (``{"v1.4.2": "…"}``).
RELEASE_DATES = "release-dates.json"


def record_release_dates(proj_root: Path, days: dict[str, date]) -> Path | None:
    """DEV-258 — the day each version of a project on the app template came out, in
    ``docs/specs/versions/release-dates.json``: nex-app-kit's Aktualizácie read it, and without it every version stood
    there without a date. *days* (version number → day) is the cockpit's record (``orchestrator._release_days``) and
    replaces what is written for those versions — a day written ahead or guessed while building does not stand; a
    version the record does not know keeps its day, and a file the cockpit cannot read is left as it is. Returns the
    file when it changed, else ``None``."""
    file = Path(proj_root) / "docs" / "specs" / "versions" / RELEASE_DATES
    try:
        dates = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    except (OSError, ValueError):
        return None
    if not isinstance(dates, dict):
        return None
    recorded = {version_notes_dir(proj_root, number).name: day.isoformat() for number, day in days.items()}
    if all(dates.get(key) == day for key, day in recorded.items()):
        return None
    dates.update(recorded)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(dates, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return file


def move_release_date(proj_root: Path, old_number: str, target: str, day: date) -> Path | None:
    """DEV-307 — the version renamed at a first PROD (graduation, DEV-170) stands in ``release-dates.json`` under its
    new number, with the day it came out; the old number goes with it. A project without the file (not on the app
    template) or with one the cockpit cannot read is left as it is. Returns the file when it changed, else ``None``."""
    file = Path(proj_root) / "docs" / "specs" / "versions" / RELEASE_DATES
    try:
        dates = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None
    except (OSError, ValueError):
        return None
    if not isinstance(dates, dict):
        return None
    moved = {k: v for k, v in dates.items() if k != version_notes_dir(proj_root, old_number).name}
    moved[version_notes_dir(proj_root, target).name] = day.isoformat()
    if moved == dates:
        return None
    file.write_text(json.dumps(moved, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return file


def write_release_note(db: Session, version_id, proj_root: Path) -> Path | None:
    """(Re)generate + write the note for *version_id* under *proj_root*.

    Returns the written path, or ``None`` when nothing was written — the version does not exist, it is
    already ``released`` (immutable historical record: NEVER regenerated), **or the note on disk was
    written by somebody else** (ICCINT-96).

    ⚠️ **Prečo generátor ustupuje.** Zmerané 09.09.2026 na NEX Manager 1.1.0: agent napísal zákaznícku
    poznámku (2129 znakov), Manažér schválil fázu — a NEX Studio ju v tej istej sekunde prepísalo svojím
    zoznamom z evidencie (631 znakov) a nechalo v pracovnom strome nezapísanú. Nezávislá previerka to
    našla ako rozrobenú prácu a stavbu **dvakrát** zablokovala; agent to poslušne vrátil a pri ďalšej
    bráne sa to prepísalo znova. Agent bojoval s kokpitom a vyhrať nemohol.

    Director 09.09.2026: *„generátor má ustúpiť, keď si projekt poznámky napísal sám.“* Generovaný
    zoznam je záchranná sieť pre projekt, ktorý si poznámky nepíše — nie pán nad textom, ktorý niekto
    napísal naschvál.
    """
    version = db.get(Version, version_id)
    if version is None:
        return None
    if version.status == "released":
        return None

    notes_dir = version_notes_dir(proj_root, version.version_number)
    notes_dir.mkdir(parents=True, exist_ok=True)
    path = notes_dir / "RELEASE_NOTES.md"
    rendered = _main_note(db, version)

    if path.is_file():
        try:
            existing = path.read_text(encoding="utf-8")
        except OSError:
            existing = ""
        if not _is_ours(existing, rendered):
            # Ticho by tu bolo vlastnou pascou: nikto by nevedel, prečo sa poznámka neaktualizovala.
            logger.info(
                "RELEASE_NOTES.md pre %s si projekt napísal sám — negenerujem ho a nechávam tak (ICCINT-96)",
                version.version_number,
            )
            return None

    path.write_text(rendered, encoding="utf-8")
    return path


def _languages_of(db: Session, version: Version) -> tuple[str, ...]:
    """The languages the version's app speaks, the main one first (``projects.languages``, DEV-395)."""
    found = db.execute(select(Project.languages).where(Project.id == version.project_id)).scalar_one_or_none()
    return tuple(found or (SOURCE_LANGUAGE,))


def _main_note(db: Session, version: Version) -> str:
    """DEV-418: the note of ``RELEASE_NOTES.md`` — in the app's main language, else (a translation missing, or an
    app whose main language is Slovak) in Slovak, as before."""
    return render_release_note_in(db, version, _languages_of(db, version)[0]) or render_release_note(db, version)


def write_translated_notes(db: Session, version_id, proj_root: Path) -> list[Path]:
    """DEV-418: (re)write the note in each of the app's other languages beside ``RELEASE_NOTES.md`` —
    ``RELEASE_NOTES.<language>.md``, which nex-app-kit 0.16.0 says to a person reading in that language — and remove
    one of ours that a translation no longer covers (the app then says the main note). Returns every path written or
    removed, for the same commit as the main note.

    The rules of the main note hold: a ``released`` version is never touched, and neither is a file somebody wrote
    (ICCINT-96). Call it only when the main note is ours — a note the project wrote is not translated from the Epics.
    17.11.2026: the notes the cockpit wrote were Slovak only; Director, on writing the translations with the plan:
    „Súhlasím“."""
    version = db.get(Version, version_id)
    if version is None or version.status == "released":
        return []
    languages = _languages_of(db, version)
    main_in_its_language = render_release_note_in(db, version, languages[0]) is not None
    notes_dir = version_notes_dir(proj_root, version.version_number)
    touched: list[Path] = []
    for language in languages[1:]:
        path = notes_dir / f"RELEASE_NOTES.{language}.md"
        # The main note fell back to Slovak — a Slovak file beside it would only repeat it.
        said_by_main = language == SOURCE_LANGUAGE and not main_in_its_language
        rendered = None if said_by_main else render_release_note_in(db, version, language)
        try:
            existing = path.read_text(encoding="utf-8") if path.is_file() else None
        except OSError:
            continue
        if existing is not None and not _is_ours(existing, rendered or ""):
            logger.info("%s pre %s si projekt napísal sám — nechávam ho (DEV-418)", path.name, version.version_number)
            continue
        if rendered is None:
            if existing is not None:
                path.unlink()
                touched.append(path)
            continue
        notes_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered, encoding="utf-8")
        touched.append(path)
    return touched
