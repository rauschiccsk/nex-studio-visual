"""DEV-1336 — the graduation to 1.0.0 moves what declares the version (its release notes and its UAT guide) and
copies the rest of the version folder, so the other documents are under both numbers; a graduation that moved only
the notes, or (6.15.0) the whole folder, or (6.15.1) copied the guide, is completed when the cockpit starts, and the
graduated version's cards and what was tried are found under its new number.

01.01.2027, NEX DualBook at MÁGERSTAV s.r.o.: the acceptance that opened the first PROD graduated 0.9.3 to 1.0.0 and
moved only ``RELEASE_NOTES*.md`` to ``docs/specs/versions/v1.0.0``; ``CHANGES.md``, ``UAT_SKUSKA.md`` and the test set
``skuska/`` stayed under v0.9.3. The app's own tests read the newest version folder and failed on the graduation commit,
so the cockpit rightly stopped the PROD deploy; the UAT page at 1.0.0 said the version had no test guide and
„otestované 0 z 2“. Director, on fixing the move in the cockpit: „Súhlasím“. 6.15.0 moved the whole folder, and
NEX DualBook's tests that read the test set of 0.9.3 by its number (``v0.9.3/skuska/sprievodca_dph.py``) failed on the
completing commit; 6.15.1 copied everything but the notes, and its guard of replaced cards found the guide's
„Nahrádza:“ line under both numbers — a card replaced twice.
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
from datetime import date
from pathlib import Path

import pytest

from backend.db.models.uat_check import TESTED, UatCheck
from backend.services import claude_agent, uat_checks
from backend.services import deploy as deploy_service
from backend.services.skusac import runner as skusac_runner
from tests.test_deploy_service import _deploy, _FakeRunner, _make_customer, _make_project, _make_user, _make_version

VERSIONS = Path("docs") / "specs" / "versions"
CARD_A = "Kniha faktúr sa otvorí"
CARD_B = "Faktúra sa vytlačí"


def _card(title: str) -> str:
    return (
        f"## {title}\nObrazovka: Prehľad\n1. Otvor obrazovku.\nOčakávané: otvorí sa.\nZákazník: rovnaké pre všetkých\n"
    )


#: The folder of 0.9.3 as the build left it — notes in two languages, the change list, the guide and its test set with a
#: subfolder. The note's changes are not the guide's card titles: a page that falls back to the note counts none tried.
FOLDER = {
    "RELEASE_NOTES.md": "## v0.9.3 — Opravy\n\n- Nový vzhľad knihy faktúr.\n- Tlač faktúr.\n",
    "RELEASE_NOTES.hu.md": "## v0.9.3 — Javítások\n\n- A számlakönyv új kinézete.\n- Számlák nyomtatása.\n",
    "CHANGES.md": "# Zmeny\n\n## v0.9.3\n\n- Kniha faktúr\n- Tlač\n",
    "UAT_SKUSKA.md": _card(CARD_A) + "\n" + _card(CARD_B),
    "skuska/faktury.csv": "cislo;suma\n1;10\n",
    "skuska/programy/priprav.py": "print('pripravené')\n",
}
DATES = {"v0.9.2": "2026-12-20", "v0.9.3": "2026-12-30"}
NOTES = ("RELEASE_NOTES.md", "RELEASE_NOTES.hu.md")
#: What declares the version — an app must find it once, under the new number.
DECLARATIONS = (*NOTES, "UAT_SKUSKA.md")
#: What stays under the old number after the graduation — everything but the declarations.
KEPT = {name: text for name, text in FOLDER.items() if name not in DECLARATIONS}
#: The folder under the new number after the graduation — everything, the notes headed by the new number.
GRADUATED = {
    name: text.replace("## v0.9.3 —", "## v1.0.0 —", 1) if name in NOTES else text for name, text in FOLDER.items()
}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


def _tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}


def _headed(text: str) -> str:
    return text.replace("## v0.9.3 —", "## v1.0.0 —", 1)


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _unpublished_work(work: Path) -> None:
    """A commit of the project's own work that is not on ``origin`` yet."""
    (work / "backend.py").write_text("WORK = 1\n", encoding="utf-8")
    _git(work, "add", "backend.py")
    _git(work, "commit", "-q", "-m", "feat: unpublished work")


def _origin_head(origin: Path) -> str:
    return _git(origin, "rev-parse", "main")


@pytest.fixture
def deploy_log(caplog, monkeypatch):
    """What the deploy service logs — ``backend.main`` detaches the ``backend`` logger from the root, where caplog
    listens."""
    monkeypatch.setattr(logging.getLogger("backend"), "propagate", True)
    caplog.set_level(logging.INFO, logger=deploy_service.__name__)
    return caplog


def _project_with_0_9_3(db_session, monkeypatch, tmp_path):
    """A project whose 0.9.3 was checked with its whole folder committed, on ``main`` and on ``origin``."""
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects_root)
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    work = projects_root / project.slug
    versions = work / VERSIONS
    _write(versions / "v0.9.2", {"RELEASE_NOTES.md": "## v0.9.2\n\n- Staršia verzia.\n"})
    _write(versions / "v0.9.3", FOLDER)
    (versions / "release-dates.json").write_text(json.dumps(DATES, indent=2) + "\n", encoding="utf-8")
    version = _make_version(db_session, project, "0.9.3")  # commits the folder — the checked code
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "main")
    return user, project, version, work, origin


async def _graduated_at_acceptance(db_session, monkeypatch, tmp_path, *, tried=()):
    """0.9.3 on the customer's UAT, the cards *tried* recorded there, then accepted — the acceptance that opens the
    first PROD graduates it to 1.0.0."""
    user, project, version, work, origin = _project_with_0_9_3(db_session, monkeypatch, tmp_path)
    checked = _git(work, "rev-parse", "HEAD")
    customer = _make_customer(db_session, project)
    await _deploy(db_session, customer, version_number="0.9.3", environment="uat", actor=user, runner=_FakeRunner())
    for item in tried:
        db_session.add(UatCheck(customer_id=customer.id, version_id=version.id, item=item, status=TESTED))
    db_session.flush()
    await asyncio.to_thread(deploy_service.accept, db_session, customer.id, "0.9.3", user.id)
    assert (version.version_number, version.graduated_from) == ("1.0.0", "0.9.3")
    return project, version, customer, work, origin, checked


# ---------------------------------------------------------------------------
# 1. The graduation moves the notes and the guide and copies the rest of the folder
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dev1336_graduation_moves_the_notes_and_the_guide_and_copies_every_other_file_of_the_version(
    db_session, monkeypatch, tmp_path
):
    _project, version, _customer, work, origin, checked = await _graduated_at_acceptance(
        db_session, monkeypatch, tmp_path
    )
    versions = work / VERSIONS

    assert _tree(versions / "v1.0.0") == GRADUATED, "every file; only the notes' headings name the new number"
    assert _tree(versions / "v0.9.3") == KEPT, "the app's tests that name 0.9.3's test set read it there; no guide"
    assert _tree(versions / "v0.9.2") == {"RELEASE_NOTES.md": "## v0.9.2\n\n- Staršia verzia.\n"}
    dates = json.loads((versions / "release-dates.json").read_text(encoding="utf-8"))
    assert dates == {"v0.9.2": "2026-12-20", "v1.0.0": date.today().isoformat()}
    assert _git(work, "rev-list", "--count", f"{checked}..HEAD") == "1", "one commit"
    assert (
        _git(work, "log", "-1", "--format=%s")
        == "docs(release-notes): graduate v0.9.3 to v1.0.0 - notes and UAT guide move, the rest stays under both"
    )
    assert sorted(_git(work, "show", "--no-renames", "--name-only", "--format=", "HEAD").split()) == sorted(
        [f"docs/specs/versions/v1.0.0/{name}" for name in FOLDER]
        + [f"docs/specs/versions/v0.9.3/{name}" for name in DECLARATIONS]
        + ["docs/specs/versions/release-dates.json"]
    )
    assert _git(work, "status", "--porcelain") == ""
    assert version.graduation_commit == _git(work, "rev-parse", "HEAD") == _origin_head(origin)


# ---------------------------------------------------------------------------
# 2. An unfinished graduation is completed at the cockpit's start
# ---------------------------------------------------------------------------


def _graduated_the_old_way(db_session, monkeypatch, tmp_path):
    """NEX DualBook on 01.01.2027: 0.9.3 renamed to 1.0.0 and only its notes moved (headed, the day moved), committed
    and pushed — the rest of the folder left under v0.9.3."""
    user, project, version, work, origin = _project_with_0_9_3(db_session, monkeypatch, tmp_path)
    versions = work / VERSIONS
    (versions / "v1.0.0").mkdir()
    for name in NOTES:
        (versions / "v1.0.0" / name).write_text(_headed(FOLDER[name]), encoding="utf-8")
        (versions / "v0.9.3" / name).unlink()
    moved_dates = {"v0.9.2": "2026-12-20", "v1.0.0": "2026-12-31"}
    (versions / "release-dates.json").write_text(json.dumps(moved_dates, indent=2) + "\n", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "docs(release-notes): graduate notes to v1.0.0")
    _git(work, "push", "-q", "origin", "main")
    version.graduated_from, version.version_number = "0.9.3", "1.0.0"
    version.status, version.release_date = "released", date(2026, 12, 31)
    version.graduation_commit = _git(work, "rev-parse", "HEAD")
    db_session.flush()
    return project, version, work, origin


def test_dev1336_an_unfinished_graduation_is_completed_committed_and_published_once(
    db_session, monkeypatch, tmp_path, deploy_log
):
    _project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    before = _git(work, "rev-parse", "HEAD")
    dates_before = (work / VERSIONS / "release-dates.json").read_text(encoding="utf-8")

    completed = deploy_service.complete_graduations(db_session)

    versions = work / VERSIONS
    assert completed == [f"{_project.slug} 1.0.0"]
    assert _tree(versions / "v1.0.0") == GRADUATED
    assert _tree(versions / "v0.9.3") == KEPT
    assert (versions / "release-dates.json").read_text(encoding="utf-8") == dates_before
    assert _git(work, "rev-list", "--count", f"{before}..HEAD") == "1"
    assert _git(work, "status", "--porcelain") == ""
    head = _git(work, "rev-parse", "HEAD")
    assert _origin_head(origin) == head, "published — the app's CI runs on it"
    assert version.graduation_commit == head, "the first PROD builds the commit with the whole folder"

    # The second start finds nothing to complete: no commit, nothing of the project's pushed in its name, nothing said.
    _unpublished_work(work)
    unpublished = _git(work, "rev-parse", "HEAD")
    deploy_log.clear()

    assert deploy_service.complete_graduations(db_session) == []
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]
    assert _git(work, "rev-parse", "HEAD") == unpublished
    assert _origin_head(origin) == head
    assert version.graduation_commit == head


def test_dev1336_a_graduated_version_without_leftovers_is_not_touched(db_session, monkeypatch, tmp_path, deploy_log):
    """A graduation that moved everything (or whose old folder is gone) — no commit, no push, the commit PROD builds
    stays."""
    _project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    _git(work, "rm", "-q", "-r", str(VERSIONS / "v0.9.3"))
    _git(work, "commit", "-q", "-m", "docs: the old folder removed by hand")
    _git(work, "push", "-q", "origin", "main")
    _unpublished_work(work)
    head, published, recorded = _git(work, "rev-parse", "HEAD"), _origin_head(origin), version.graduation_commit

    assert deploy_service.complete_graduations(db_session) == []
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (head, published)
    assert version.graduation_commit == recorded
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


def _graduated_by_6_15_0(db_session, monkeypatch, tmp_path, *, subject: str, notes_before: bool = True):
    """NEX DualBook after NEX Studio Visual 6.15.0 started: the rest of 0.9.3's folder moved to v1.0.0 by a commit with
    *subject* — the old folder gone. Without *notes_before* 6.15.0 graduated the version itself and that commit moved
    the notes too."""
    if notes_before:
        project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    else:
        _user, project, version, work, origin = _project_with_0_9_3(db_session, monkeypatch, tmp_path)
        version.graduated_from, version.version_number = "0.9.3", "1.0.0"
        version.status, version.release_date = "released", date(2026, 12, 31)
    _write(work / VERSIONS / "v1.0.0", GRADUATED)
    _git(work, "rm", "-q", "-r", str(VERSIONS / "v0.9.3"))
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", subject)
    _git(work, "push", "-q", "origin", "main")
    version.graduation_commit = _git(work, "rev-parse", "HEAD")
    db_session.flush()
    return project, version, work, origin


@pytest.mark.parametrize("notes_before", [True, False], ids=["notes-moved-before", "6.15.0-moved-the-notes-too"])
def test_dev1336_what_6_15_0_moved_out_of_the_old_folder_comes_back_once(
    db_session, monkeypatch, tmp_path, deploy_log, notes_before
):
    project, version, work, origin = _graduated_by_6_15_0(
        db_session,
        monkeypatch,
        tmp_path,
        subject="docs(release-notes): graduate the version folder v0.9.3 to v1.0.0",
        notes_before=notes_before,
    )
    before = _git(work, "rev-parse", "HEAD")

    assert deploy_service.complete_graduations(db_session) == [f"{project.slug} 1.0.0"]

    versions = work / VERSIONS
    assert _tree(versions / "v0.9.3") == KEPT, "the notes and the guide are the new number's alone"
    assert _tree(versions / "v1.0.0") == GRADUATED
    assert _git(work, "rev-list", "--count", f"{before}..HEAD") == "1"
    assert _git(work, "status", "--porcelain") == ""
    head = _git(work, "rev-parse", "HEAD")
    assert _origin_head(origin) == head
    assert version.graduation_commit == head

    _unpublished_work(work)
    unpublished = _git(work, "rev-parse", "HEAD")
    deploy_log.clear()
    assert deploy_service.complete_graduations(db_session) == []
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (unpublished, head)


def _graduated_by_6_15_1(db_session, monkeypatch, tmp_path, *, guide_under_0_9_3: str):
    """A graduation 6.15.1 finished: everything under v1.0.0, everything but the notes under v0.9.3 too — the guide
    there is *guide_under_0_9_3*."""
    project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    _write(work / VERSIONS / "v1.0.0", GRADUATED)
    _write(work / VERSIONS / "v0.9.3", {**KEPT, "UAT_SKUSKA.md": guide_under_0_9_3})
    _git(work, "add", "-A")
    _git(
        work,
        "commit",
        "-q",
        "-m",
        "docs(release-notes): graduate v0.9.3 to v1.0.0 - the notes move, the documents stay",
    )
    _git(work, "push", "-q", "origin", "main")
    version.graduation_commit = _git(work, "rev-parse", "HEAD")
    db_session.flush()
    return project, version, work, origin


def test_dev1336_a_guide_left_as_a_copy_under_the_old_number_is_removed_once(
    db_session, monkeypatch, tmp_path, deploy_log
):
    """NEX DualBook after 6.15.1: the guide under both numbers — its „Nahrádza:“ line replaced a card twice."""
    project, version, work, origin = _graduated_by_6_15_1(
        db_session, monkeypatch, tmp_path, guide_under_0_9_3=FOLDER["UAT_SKUSKA.md"]
    )
    before = _git(work, "rev-parse", "HEAD")

    assert deploy_service.complete_graduations(db_session) == [f"{project.slug} 1.0.0"]

    versions = work / VERSIONS
    assert _tree(versions / "v0.9.3") == KEPT
    assert _tree(versions / "v1.0.0") == GRADUATED
    assert _git(work, "rev-list", "--count", f"{before}..HEAD") == "1"
    assert _git(work, "show", "--name-only", "--format=", "HEAD").split() == [
        "docs/specs/versions/v0.9.3/UAT_SKUSKA.md"
    ]
    assert _git(work, "status", "--porcelain") == ""
    head = _git(work, "rev-parse", "HEAD")
    assert (_origin_head(origin), version.graduation_commit) == (head, head)

    _unpublished_work(work)
    unpublished = _git(work, "rev-parse", "HEAD")
    deploy_log.clear()
    assert deploy_service.complete_graduations(db_session) == []
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (unpublished, head)


def test_dev1336_a_guide_under_the_old_number_that_differs_is_kept(db_session, monkeypatch, tmp_path, deploy_log):
    """A guide the old folder holds that is not the new one's copy is someone's text — never removed."""
    _project, version, work, origin = _graduated_by_6_15_1(
        db_session, monkeypatch, tmp_path, guide_under_0_9_3=_card("Iná karta")
    )
    _unpublished_work(work)
    head, published, recorded = _git(work, "rev-parse", "HEAD"), _origin_head(origin), version.graduation_commit

    assert deploy_service.complete_graduations(db_session) == []
    assert (work / VERSIONS / "v0.9.3" / "UAT_SKUSKA.md").read_text(encoding="utf-8") == _card("Iná karta")
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (head, published)
    assert version.graduation_commit == recorded
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


def test_dev1336_a_file_the_old_folder_lost_otherwise_is_not_brought_back(
    db_session, monkeypatch, tmp_path, deploy_log
):
    """Only what 6.15.0's graduation took goes back — a folder someone removed for another reason stays removed."""
    _project, version, work, origin = _graduated_by_6_15_0(
        db_session, monkeypatch, tmp_path, subject="docs: the old folder of 0.9.3 is not needed"
    )
    _unpublished_work(work)
    head, published, recorded = _git(work, "rev-parse", "HEAD"), _origin_head(origin), version.graduation_commit

    assert deploy_service.complete_graduations(db_session) == []
    assert not (work / VERSIONS / "v0.9.3").exists()
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (head, published)
    assert version.graduation_commit == recorded
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


def test_dev1336_an_archived_project_is_left_as_it_is(db_session, monkeypatch, tmp_path, deploy_log):
    """A project the Director archived is deployed no more — its repository is not written to nor pushed."""
    project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    project.status = "archived"
    db_session.flush()
    head, published, recorded = _git(work, "rev-parse", "HEAD"), _origin_head(origin), version.graduation_commit

    assert deploy_service.complete_graduations(db_session) == []
    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (head, published)
    assert sorted(_tree(work / VERSIONS / "v0.9.3")) == sorted(n for n in FOLDER if n not in NOTES)
    assert version.graduation_commit == recorded
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


def test_dev1336_a_version_never_graduated_is_not_looked_at(db_session, monkeypatch, tmp_path, deploy_log):
    """A version that never graduated has no old folder of its own — an older version's folder beside it is that
    version's, and nothing is moved, committed, pushed or reported."""
    _user, _project, version, work, origin = _project_with_0_9_3(db_session, monkeypatch, tmp_path)
    version.status = "released"
    db_session.flush()
    _unpublished_work(work)
    head, published = _git(work, "rev-parse", "HEAD"), _origin_head(origin)

    assert deploy_service.complete_graduations(db_session) == []

    assert (_git(work, "rev-parse", "HEAD"), _origin_head(origin)) == (head, published)
    assert _tree(work / VERSIONS / "v0.9.3") == FOLDER
    assert version.graduation_commit is None
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


# ---------------------------------------------------------------------------
# 3. The UAT page, Tester and the acceptance find the graduated version's cards
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dev1336_uat_progress_of_a_graduated_version_counts_what_was_tried_under_the_old_number(
    db_session, monkeypatch, tmp_path
):
    project, _version, customer, _work, _origin, _checked = await _graduated_at_acceptance(
        db_session, monkeypatch, tmp_path, tried=(CARD_A, CARD_B)
    )

    found = uat_checks.acceptance_progress(db_session, customer, project, "1.0.0")

    assert found is not None
    assert (found.items, found.tested) == ([CARD_A, CARD_B], 2), "the guide of 0.9.3's checked commit, both tried"


@pytest.mark.asyncio
async def test_dev1336_the_acceptance_asked_by_the_old_number_reads_the_graduated_version(
    db_session, monkeypatch, tmp_path
):
    """DEV-449 — a screen may still name 0.9.3; the acceptance's count is the graduated version's, not none."""
    project, _version, customer, _work, _origin, _checked = await _graduated_at_acceptance(
        db_session, monkeypatch, tmp_path, tried=(CARD_A,)
    )

    found = uat_checks.acceptance_progress(db_session, customer, project, "0.9.3")

    assert found is not None
    assert (found.items, found.tested, found.untested) == ([CARD_A, CARD_B], 1, [CARD_B])


@pytest.mark.asyncio
async def test_dev1336_tester_finds_the_graduated_versions_cards_and_test_set(db_session, monkeypatch, tmp_path):
    _project, version, customer, _work, _origin, checked = await _graduated_at_acceptance(
        db_session, monkeypatch, tmp_path, tried=(CARD_A,)
    )

    cards = skusac_runner.cards_to_try(db_session, customer, version)

    assert [s.title for s in cards.sections] == [CARD_B]
    assert cards.sha == checked
    assert cards.file_reader(CARD_B)("skuska/faktury.csv") == FOLDER["skuska/faktury.csv"].encode()
    assert cards.test_set(CARD_B)() == {
        name: text.encode() for name, text in FOLDER.items() if name.startswith("skuska/")
    }
