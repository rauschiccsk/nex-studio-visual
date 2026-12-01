"""DEV-576 — the app is NEX Studio Visual to everyone who reads it: never „kokpit“, never the old „NEX Studio“.

Director 01.12.2026: „chcel by som aby v aplikácii nepoužívali pojem "Kokpit" - toto je len pre nás tu v developmente,
v aplikácii mábyť všade pomenovanie "NEX Studio Visual". Keď už budeme meniť tak poprosím aj v prihlasovacom okinku
Doplniť tento názov, teraz je tam "NEX Studio" a toto je názov starej verzie nášho vývojového prostredia.“

The rule is read from what exists — every sentence of the backend, every file an agent or a generated project gets,
every version's notes on the Aktualizácie tab and the name the browser and the phone show — not from a list of places
renamed once. Code names stay as they are (``cockpit``, in English); conversations already stored keep what was said.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from backend.services import create_project_postscaffold, release_note_writer

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TEMPLATES = ROOT / "templates"
RELEASE_NOTES = ROOT / "docs" / "specs" / "versions"
NAME = "NEX Studio Visual"

#: The working name of development in any form, and the previous product's name in any form not followed by „Visual“.
OLD_NAME = re.compile(r"(?i:kokpit)|NEX Studi\w*\b(?! Visual)")

#: The one sentence of the agents' rules that names the old words — to forbid them.
NAME_RULE = (
    "- **Aplikácia, v ktorej pracuješ, sa volá NEX Studio Visual.** Tak ju menuj v každom texte pre ľudí — v odpovedi, "
    "v otázke, v dokumentácii; slovo „kokpit“ ani starý názov „NEX Studio“ nepoužívaj."
)

#: Values, not sentences (DEV-576): the kind of the cockpit's own entries in the machine's port ledger, which the ledger
#: carries and the code reads back, and the signatures older versions put into projects' skills and release notes, which
#: must still be recognised there. None of them is ever shown to a person.
KEPT = {
    "kokpit",
    "\n    druh: kokpit\n    porty: {backend: ",
    r"^\s+druh:\s*kokpit\s*$",
    *create_project_postscaffold.PREVIOUS_SKILL_MARKERS,
    release_note_writer.PREVIOUS_GENERATED_MARKER,
    release_note_writer.LEGACY_GENERATED_MARKER,
}

#: Agents' rules that carry :data:`NAME_RULE` — the Staviteľ and Audítor share the base, the Poradca has its own two.
RULED = ("agent-shared-base.md", "poradca-charter.md", "poradca-ideas-charter.md")


def _sentences(path: Path) -> list[str]:
    """Every string a module says — docstrings and comments are the code's own notes, not what a person reads."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
    ]


def _lines_saying_it(path: Path) -> list[str]:
    return [
        f"{path.relative_to(ROOT)}:{number}"
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if OLD_NAME.search(line) and line != NAME_RULE
    ]


def test_no_sentence_of_the_backend_uses_an_old_name():
    said = {
        f"{path.relative_to(ROOT)}: {text[:100]!r}"
        for path in BACKEND.rglob("*.py")
        if "tests" not in path.parts
        for text in _sentences(path)
        if OLD_NAME.search(text) and text not in KEPT
    }
    assert said == set()


def test_every_kept_value_is_still_in_the_backend():
    """A kept value nobody reads any more is an exception without a reason — it goes."""
    sentences = {text for path in BACKEND.rglob("*.py") if "tests" not in path.parts for text in _sentences(path)}
    assert KEPT - sentences == set()


def test_nothing_an_agent_or_a_generated_project_gets_uses_an_old_name():
    # node_modules is the dead-code gate's vendored tooling (third-party code), __pycache__ is Python's own.
    files = [p for p in TEMPLATES.rglob("*") if p.is_file() and not {"node_modules", "__pycache__"} & set(p.parts)]
    assert len(files) > 20
    said = [line for path in sorted(files) for line in _lines_saying_it(path)]
    assert said == []


def test_no_version_note_on_the_updates_tab_uses_an_old_name():
    notes = sorted(RELEASE_NOTES.glob("v*/RELEASE_NOTES.md"))
    assert len(notes) > 250
    said = [line for path in notes for line in _lines_saying_it(path)]
    assert said == []


def test_the_browser_and_the_phone_name_the_app_so():
    page = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    manifest = json.loads((ROOT / "frontend" / "public" / "manifest.webmanifest").read_text(encoding="utf-8"))

    assert f"<title>{NAME}</title>" in page
    assert (manifest["name"], manifest["short_name"]) == (NAME, NAME)


def test_every_agent_is_told_the_name_and_the_words_it_replaces():
    for name in RULED:
        assert NAME_RULE in (TEMPLATES / name).read_text(encoding="utf-8").splitlines(), name


def test_the_rule_sees_each_form_of_the_old_names():
    """A pattern that matches nothing is green in a burning house."""
    for sentence in (
        "Kokpit sa aktualizuje",
        "v kokpite",
        "chyba kokpitu",
        "postavené kokpitom",
        "KOKPIT",
        "NEX Studio má chybu",
        "NEX Studio 5.8.0 · ICC",
        "bootstrapped by NEX Studio Create Project",
        "NEX Studio's engine",
        "NEX Studia",
    ):
        assert OLD_NAME.search(sentence), sentence
    for sentence in (NAME, "NEX Studio Visual má chybu", "the cockpit's engine", "nex-studio-visual"):
        assert not OLD_NAME.search(sentence), sentence


def test_a_skill_an_older_version_marked_is_still_the_cockpits():
    """Without this, a retired skill an older version wrote would stay in the project for ever."""
    older = f"---\nname: retired\n---\n\n{create_project_postscaffold.PREVIOUS_SKILL_MARKERS[0]}\n"

    assert create_project_postscaffold.is_cockpit_skill(older)
    assert NAME in create_project_postscaffold.COCKPIT_SKILL_MARKER
    assert not create_project_postscaffold.is_cockpit_skill("---\nname: own\n---\n\nThe project's own skill.\n")


def test_a_release_note_an_older_version_signed_is_still_rewritten():
    """Without this, every note an older version generated would look written by hand and the generator would stop."""
    body = "# v1.0.0\n\n- Nová verzia."
    older = (
        f"{body}\n\n{release_note_writer.PREVIOUS_GENERATED_MARKER} Odtlačok tela: "
        f"{release_note_writer._fingerprint(body)}. Keď do textu siahneš, odtlačok prestane sedieť. -->\n"
    )

    assert release_note_writer._is_ours(older, body)
    assert not release_note_writer._is_ours(older.replace("Nová verzia", "Vlastný text"), body)
    assert NAME in release_note_writer.GENERATED_MARKER
