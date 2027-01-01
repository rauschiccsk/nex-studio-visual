"""DEV-1330 — the offer of an upgrade tells the Manažér in plain words what changes, whether the app's behaviour changes
and what the app itself adds; the technical text stays for the developer and the Staviteľ.

01.01.2027, NEX Legal Watch: the offer of nex-app-kit 0.42.3 → 0.43.0 showed the Manažér the kit's changelog as it is,
with ``[nové]`` ``[API]``, ``terms``, ``kit_0010`` and „pojmy si doplnia vo frontend/src/guide.ts“. Director: „popis
povýšenia ani pre mňa nie je pochopiteľný, hoci som autor systému.“ Every release section of nex-app-kit and nex-shared
now opens with three lines — „Pre Manažéra“, „Mení správanie“, „Aplikácia doplní“ — and the cockpit reads them.

The changelogs here are the libraries' real CHANGELOG.md as they were published that day (``tests/data``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import library_upgrades, nexshared

DATA = Path(__file__).parent / "data"
KIT = (DATA / "nex_app_kit_changelog_v0_43_0_head.md").read_text(encoding="utf-8")
SHARED = (DATA / "nex_shared_changelog_v0_58_0_head.md").read_text(encoding="utf-8")
#: What the ticket says the Manažér reads for the upgrade of NEX Legal Watch.
GUIDE_EXPLAINS = (
    "Sprievodca vie vysvetliť, čo znamená pojem v aplikácii, a prehľad Sprievodcu ukáže prejdené kroky. V odpovediach "
    "ľuďom už nepíše interné mená krokov."
)


def _entry(text: str, version: str) -> dict:
    (found,) = [e for e in nexshared.parse_changelog_sections(text, None, None) if e["version"] == version]
    return found


# ── one release ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_release_with_the_block_gives_the_manazer_his_sentences_and_the_developer_the_rest():
    entry = _entry(KIT, "0.43.0")

    assert entry["manager"] == GUIDE_EXPLAINS
    assert entry["changes_behavior"] == "yes"
    assert entry["app_adds"] == "vlastné pojmy pre Sprievodcu"
    assert entry["technical"].startswith("Skúška UAT NEX Knowledge 1.6.4 ICC")
    assert "Pre Manažéra:" not in entry["technical"] and "Mení správanie:" not in entry["technical"]
    assert "`kit_0010`" in entry["technical"], "the technical text is whole"
    assert entry["body"].startswith("Pre Manažéra: "), "the whole section stays as it was"


def test_a_release_that_adds_nothing_and_keeps_the_behaviour_says_so():
    entry = _entry(SHARED, "0.58.0")

    assert (entry["changes_behavior"], entry["app_adds"]) == ("no", None)
    assert entry["technical"].startswith("- `[nové]` **Sivé „Uložiť“ povie dôvod")


def test_a_release_without_the_block_says_nothing_for_the_manazer():
    entry = _entry(KIT, "0.42.2")

    assert (entry["manager"], entry["changes_behavior"], entry["app_adds"]) == (None, "unknown", None)
    assert entry["technical"] == entry["body"]


@pytest.mark.parametrize(
    "opening",
    [
        "Pre Manažéra: Niečo sa zmení.\nMení správanie: áno\n",  # a line missing
        "Pre Manažéra: Niečo sa zmení.\nMení správanie: možno\nAplikácia doplní: nič\n",  # neither áno nor nie
        "Mení správanie: áno\nPre Manažéra: Niečo sa zmení.\nAplikácia doplní: nič\n",  # out of order
        "Pre Manažéra:\nMení správanie: nie\nAplikácia doplní: nič\n",  # empty
    ],
)
def test_a_block_that_is_not_whole_counts_as_none(opening):
    entry = _entry(f"## v1.0.0\n{opening}\n- `[oprava]` jedna\n", "1.0.0")

    assert (entry["manager"], entry["changes_behavior"]) == (None, "unknown")
    assert entry["technical"] == entry["body"]


# ── the upgrade as a whole ────────────────────────────────────────────────────────────────────────────────────────


def test_the_upgrade_of_nex_legal_watch_changes_behaviour_and_asks_for_the_terms():
    entries = nexshared.parse_changelog_sections(KIT, "0.42.2", "0.43.0")

    assert nexshared.upgrade_summary(entries, "0.43.0") == {
        "changes_behavior": True,
        "undescribed": [],
        "app_adds": [{"version": "0.43.0", "text": "vlastné pojmy pre Sprievodcu"}],
    }


def test_an_upgrade_of_releases_that_all_keep_the_behaviour_does_not_change_it():
    entries = nexshared.parse_changelog_sections(SHARED, "0.57.0", "0.58.0")

    assert nexshared.upgrade_summary(entries, "0.58.0")["changes_behavior"] is False


def test_a_release_that_does_not_say_counts_as_one_that_changes_behaviour():
    entries = nexshared.parse_changelog_sections(KIT, "0.42.1", "0.42.2")

    assert nexshared.upgrade_summary(entries, "0.42.2") == {
        "changes_behavior": True,
        "undescribed": ["0.42.2"],
        "app_adds": [],
    }


def test_an_upgrade_whose_notes_could_not_be_read_counts_as_one_that_changes_behaviour():
    assert nexshared.upgrade_summary([], "0.43.0")["changes_behavior"] is True


def test_the_status_carries_the_summary_of_the_offer(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package-lock.json").write_text(
        '{"packages": {"node_modules/nex-shared": {"version": "0.57.0"}}}', encoding="utf-8"
    )

    status = nexshared.status_for_source(str(tmp_path), tags=["0.57.0", "0.58.0"], changelog_text=SHARED)

    assert status["summary"] == {"changes_behavior": False, "undescribed": [], "app_adds": []}
    assert status["changelog"][0]["manager"].startswith("Aplikácia môže pri sivom tlačidle Uložiť")


# ── the Staviteľ ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_staviteľ_gets_the_technical_text_and_what_the_app_adds():
    upgrade = library_upgrades.Upgrade(
        "nex-app-kit",
        "šablóna aplikácie nex-app-kit",
        "0.42.3",
        "0.43.0",
        nexshared.parse_changelog_sections(KIT, "0.42.3", "0.43.0"),
    )

    notes = library_upgrades.notes_document([upgrade])

    technical = _entry(KIT, "0.43.0")["technical"]
    assert f"### nex-app-kit v0.43.0\nAplikácia doplní: vlastné pojmy pre Sprievodcu\n\n{technical}" in notes
    assert GUIDE_EXPLAINS not in notes, "the sentences for the Manažér are not the Staviteľ's"


def test_a_release_that_adds_nothing_tells_the_staviteľ_so():
    upgrade = library_upgrades.Upgrade(
        "nex-shared", "nex-shared", "0.57.0", "0.58.0", nexshared.parse_changelog_sections(SHARED, "0.57.0", "0.58.0")
    )

    assert "### nex-shared v0.58.0\nAplikácia doplní: nič\n\n- `[nové]`" in library_upgrades.notes_document([upgrade])


# ── the two offers the screen reads ───────────────────────────────────────────────────────────────────────────────


def test_both_offers_carry_the_block_and_the_summary(client, db_session, tmp_path, monkeypatch):
    from backend.services import app_kit
    from backend.tests.test_nexshared_endpoints import _seed_frontend
    from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user

    _seed_frontend(tmp_path, "0.57.0")
    monkeypatch.setattr(nexshared, "list_remote_tags", lambda *a, **k: ["0.57.0", "0.58.0"])
    monkeypatch.setattr(nexshared, "fetch_changelog", lambda *a, **k: SHARED)
    kit_entries = nexshared.parse_changelog_sections(KIT, "0.42.3", "0.43.0")
    kit_status = {"current": "0.42.3", "latest": "0.43.0", "behind": 1, "up_to_date": False, "parts": []}
    monkeypatch.setattr(
        app_kit,
        "status_for_source",
        lambda _path: {
            **kit_status,
            "changelog": kit_entries,
            "summary": nexshared.upgrade_summary(kit_entries, "0.43.0"),
        },
    )
    user = _make_user(db_session)
    project = _make_project(db_session, user)
    project.template, project.source_path = "nsv-standard", str(tmp_path)
    db_session.commit()

    shared = client.get(f"/api/v1/projects/{project.id}/nexshared-status", headers=_bearer(user)).json()
    kit = client.get(f"/api/v1/projects/{project.id}/app-kit-status", headers=_bearer(user)).json()

    assert shared["summary"] == {"changes_behavior": False, "undescribed": [], "app_adds": []}
    assert shared["changelog"][0]["changes_behavior"] == "no"
    assert kit["summary"]["changes_behavior"] is True
    assert kit["summary"]["app_adds"] == [{"version": "0.43.0", "text": "vlastné pojmy pre Sprievodcu"}]
    assert kit["changelog"][0]["manager"] == GUIDE_EXPLAINS
