"""DEV-761 — the Príprava gets every change note of an upgrade whole, in a file beside the Zadanie.

15.12.2026: NEX Knowledge 1.3.0 rose from template 0.11.2 to 0.36.0. The brief carried the first 6 000 characters of the
notes, newest first. 0.26.0's „Pri povýšení: … Súbežný beh aplikácia zapne v backend/pyproject.toml“ began at the
11 279th character of 30 249, the Staviteľ never saw it, and NEX Knowledge ran its 1 415 tests one by one. Director:
„Súhlasím, založ tiket a oprav kokpit.“

The notes here are the template's real CHANGELOG.md at v0.36.0 (``tests/data``): the very jump of that day.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.services import library_upgrades, nexshared
from tests.test_the_priprava_hears_what_an_upgrade_brought import _repo

KIT_NOTES = (Path(__file__).parent / "data" / "nex_app_kit_changelog_v0_36_0.md").read_text(encoding="utf-8")
NOTES_REL = f"docs/specs/versions/v1.3.0/{library_upgrades.NOTES_FILE}"
STEPS = [("tag", "1.0.0")]
#: The step the Staviteľ of NEX Knowledge 1.3.0 never got.
PARALLEL_TESTS = (
    "**Pri povýšení:** poistky prídu s kitom samy. Súbežný beh aplikácia zapne v `backend/pyproject.toml` "
    "ako kostra —\n"
    '  `pytest-xdist` do závislostí `dev` a `addopts = "-n 8"`; jej `conftest.py` musí vedieť založiť chýbajúcu '
    "databázu\n"
    "  skúšok (kostra: `_ensure_database`)."
)


def _releases_between(text: str, old: tuple[int, ...], new: tuple[int, ...]) -> dict[str, str]:
    """``{version: body}`` of the notes in ``(old, new]``, cut by their headings."""
    pieces = re.split(r"(?m)^## v(\d+\.\d+\.\d+)[^\n]*\n", text)
    found = {}
    for version, body in zip(pieces[1::2], pieces[2::2]):
        if old < tuple(int(n) for n in version.split(".")) <= new:
            found[version] = body.strip()
    return found


RELEASES = _releases_between(KIT_NOTES, (0, 11, 2), (0, 36, 0))


@pytest.fixture
def jump(tmp_path, monkeypatch):
    """A project whose previous version was on template 0.11.2 and whose frame is on 0.36.0 — NEX Knowledge 1.3.0."""
    monkeypatch.setattr(nexshared, "fetch_changelog", lambda url: KIT_NOTES if "nex-app-kit" in url else "")
    return _repo(tmp_path / "p", before=("0.11.2", "0.35.0"), now=("0.36.0", "0.35.0"))


def test_the_case_is_the_one_of_that_day():
    assert len(RELEASES) == 39 and "0.26.0" in RELEASES
    assert PARALLEL_TESTS in RELEASES["0.26.0"]
    assert KIT_NOTES.index(PARALLEL_TESTS) > 6000, "the step lay beyond the old cut"


def test_the_file_beside_the_zadanie_carries_every_change_note_whole(jump):
    library_upgrades.brief_for(jump, STEPS, NOTES_REL)

    notes = (jump / NOTES_REL).read_text(encoding="utf-8")
    assert PARALLEL_TESTS in notes
    assert [version for version, body in RELEASES.items() if body not in notes] == []
    assert "## šablóna aplikácie nex-app-kit: z v0.11.2 na v0.36.0" in notes
    assert "## v0.11.2" not in notes and "### nex-app-kit v0.11.2" not in notes, "only the notes between the releases"


def test_the_brief_names_the_file_and_every_release_and_stays_short(jump):
    block = library_upgrades.brief_for(jump, STEPS, NOTES_REL)

    assert f"Celé zápisy zmien medzi týmito verziami sú v súbore {NOTES_REL}. Prečítaj ho celý" in block
    oldest_first = ", ".join(f"v{version}" for version in sorted(RELEASES, key=lambda v: tuple(map(int, v.split(".")))))
    assert f"- nex-app-kit: {oldest_first}" in block
    assert "Súbežný beh" not in block, "the notes ride in the file, not in the argument of claude -p"
    assert len(block.encode("utf-8")) < 4096


def test_a_file_that_cannot_be_written_is_said_so(jump):
    (jump / "docs").write_text("a file where the folder should be", encoding="utf-8")

    block = library_upgrades.brief_for(jump, STEPS, NOTES_REL)

    assert "Súbor so zápismi zmien sa NEX Studio Visual nepodarilo zapísať." in block
    assert "sú v súbore" not in block
    assert "- nex-app-kit: v0.12.0, " in block, "the releases are still named"


def test_a_path_out_of_the_project_is_never_written(jump):
    block = library_upgrades.brief_for(jump, STEPS, "../out-of-the-project.md")

    assert not (jump.parent / "out-of-the-project.md").exists()
    assert "Súbor so zápismi zmien sa NEX Studio Visual nepodarilo zapísať." in block


def test_the_zadanie_of_an_upgrade_only_version_carries_the_notes_whole(jump):
    text = library_upgrades.founding_brief(library_upgrades.upgrades(jump, STEPS))

    assert text is not None and PARALLEL_TESTS in text
